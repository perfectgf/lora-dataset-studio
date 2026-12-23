"""A large file from the computer to the rented machine, in pieces that several connections bring at once.

One connection to a machine far away can crawl for a long time, and a cut loses all it carried. Here each
piece has a connection of its own and is sent again alone. The machine writes it at its place in the file,
and checks the whole file before anything reads it.
"""
import contextlib
import hashlib
import os
import re
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import channel, journal

API = '/api/cloud-machine/pieces'
TRIES = 8                     # for one piece
PAUSE = 5
KEPT = 24 * 3600              # a file whose last pieces never came


# ── on the machine ──────────────────────────────────────────────────────────

def _path(name):
    if not re.fullmatch(r'[0-9a-f]{16}', str(name)):
        raise ValueError('This is not a file the computer sends.')
    return journal.folder() / 'pieces' / name


def put(name, at, data):
    path = _path(name)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        for old in path.parent.iterdir():
            if time.time() - old.stat().st_mtime > KEPT:
                old.unlink(missing_ok=True)
        path.touch()
    with open(path, 'r+b') as out:
        out.seek(at)
        out.write(data)


@contextlib.contextmanager
def whole(name, sha256):
    """The file, open, once all its pieces are here. It is gone afterwards."""
    path = _path(name)
    try:
        with open(path, 'rb') as file:
            if _sha256(file) != sha256:
                raise ValueError('The file was damaged on its way to the machine.')
            file.seek(0)
            yield file
    except FileNotFoundError:
        raise ValueError('The file did not reach the machine.') from None
    finally:
        path.unlink(missing_ok=True)


def _sha256(file):
    digest = hashlib.sha256()
    for block in iter(lambda: file.read(1 << 20), b''):
        digest.update(block)
    return digest.hexdigest()


# ── on the computer ─────────────────────────────────────────────────────────

def send(link, path, progress):
    """Send a file. Returns what the machine finds it by, or None when its LDS is older and takes whole
    files only. ``progress(done, total)`` counts the bytes."""
    name, size, sent, over = secrets.token_hex(8), os.path.getsize(path), {}, threading.Event()
    if link.send(f'{API}?name={name}&at=0', [b''])[0] == 404:
        return None

    def one(at):
        with open(path, 'rb') as source:
            source.seek(at)
            data = source.read(channel.PIECE)

        def count(done):
            sent[at] = done
            progress(sum(list(sent.values())), size)
        for left in reversed(range(TRIES)):
            if over.is_set():
                return
            try:
                status, answer = link.send(f'{API}?name={name}&at={at}', [data], progress=count)
            except channel.ChannelError:
                status, answer = 0, None
            if status == 200:
                return
            if status not in (0, 502, 503, 504):
                over.set()
                raise ValueError((answer or {}).get('error') or 'The machine did not accept this file.')
            if not left:
                over.set()                      # the others stop too
                raise channel.ChannelError('The machine did not take this file.')
            time.sleep(PAUSE)
    with ThreadPoolExecutor(channel.SENDERS, thread_name_prefix='lds-cloud-send') as pool:
        list(pool.map(one, range(0, size, channel.PIECE)))
    with open(path, 'rb') as source:
        return {'name': name, 'sha256': _sha256(source)}
