"""How the two LDS of LDS Cloud hand files to each other, the computer's and its machine's.

One stream carries many files, however long each one turns out to be: a JSON header, blocks of
bytes, an empty block, then a JSON trailer that says how the file was read. An empty header ends
the stream, so one that was cut short is never taken for a complete one. Texts and databases travel
compressed (``z`` in the header); pictures, videos and weights as they are.
"""
import json
import struct
import zlib

BLOCK = 1024 * 1024
_MAX_BLOCK = 4 * BLOCK
_MAX_NOTE = 64 * 1024
_SIZE = struct.Struct('>I')
_PACKED = ('.db', '.sqlite', '.sqlite3', '.json', '.jsonl', '.txt', '.csv', '.log', '.yaml', '.yml', '.srt', '.md')
END = _SIZE.pack(0)


class Cut(Exception):
    """The stream stopped before its end, or is not one of ours."""


def compressible(path):
    return str(path).lower().endswith(_PACKED)


def note(value):
    raw = json.dumps(value, separators=(',', ':')).encode('ascii')
    return _SIZE.pack(len(raw)) + raw


def pack(header, blocks, trailer):
    """One file: ``blocks`` its bytes, ``trailer()`` what is known of it once they were all read."""
    yield note(header)
    for block in blocks:
        if block:
            sent = zlib.compress(block, 1) if header.get('z') else block
            yield _SIZE.pack(len(sent))
            yield sent
    yield END
    yield note(trailer())


class File:
    """One file of a stream: iterate over its blocks, then read its ``trailer``."""

    def __init__(self, stream, header):
        self.header, self.trailer, self._stream = header, None, stream

    def __iter__(self):
        while True:
            size = self._stream.size(_MAX_BLOCK + BLOCK)
            if not size:
                break
            block = self._stream.exactly(size)
            if self.header.get('z'):
                unpacked = zlib.decompressobj()
                try:
                    block = unpacked.decompress(block, _MAX_BLOCK)
                except zlib.error:
                    raise Cut('A block could not be read.') from None
                if unpacked.unconsumed_tail:
                    raise Cut('A block is too large.')
            yield block
        self.trailer = self._stream.note()
        if self.trailer is None:
            raise Cut('A file has no end.')


class Stream:
    def __init__(self, read):
        self._read = read

    def exactly(self, size):
        parts = []
        while size:
            part = self._read(size)
            if not part:
                raise Cut('The transfer stopped before its end.')
            parts.append(part)
            size -= len(part)
        return b''.join(parts)

    def size(self, limit):
        size, = _SIZE.unpack(self.exactly(_SIZE.size))
        if size > limit:
            raise Cut('The transfer is not readable.')
        return size

    def note(self):
        size = self.size(_MAX_NOTE)
        if not size:
            return None
        try:
            value = json.loads(self.exactly(size))
        except ValueError:
            value = None
        if not isinstance(value, dict):
            raise Cut('The transfer is not readable.')
        return value

    def __iter__(self):
        """The files, in order. Each one must be read to its end before the next."""
        while True:
            header = self.note()
            if header is None:
                return
            file = File(self, header)
            yield file
            if file.trailer is None:
                for _block in file:
                    pass
