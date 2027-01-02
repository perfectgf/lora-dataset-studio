"""Bounded HTTP range transfers into an installer's temporary file.

Only segment an unencoded representation with a strong ETag. If a host does
not honour ranges or the representation changes, discard the partial transfer
and fetch one complete representation. Callers own validation and publication.
"""
from concurrent.futures import ThreadPoolExecutor
import re
import threading
import time

import requests

SEGMENT_THRESHOLD = 256 * 1024 * 1024
SEGMENT_WORKERS = 4
_CHUNK = 1024 * 1024
_SLOTS = threading.BoundedSemaphore(8)
_RETRY_DELAYS = (1, 3)
_INTERRUPTED = (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError)


class _RangeRefused(requests.RequestException):
    pass


def _strong_etag(response):
    etag = response.headers.get('etag', '')
    if (response.headers.get('content-encoding', 'identity').lower() == 'identity'
            and re.fullmatch(r'"[^"\r\n]+"', etag)):
        return etag
    return None


def _matches_range(reply, start, end, total, etag):
    return (reply.status_code == 206 and _strong_etag(reply) == etag
            and reply.headers.get('content-range') == f'bytes {start}-{end}/{total}')


def _plain(response, url, part, *, headers, timeout, progress, log):
    """Keep contiguous bytes across brief outages only within this transfer.

    A strong validator and the exact missing range must agree before appending.
    A full response to If-Range replaces the prefix, including after a file change.
    """
    done = total = 0
    etag = None
    with open(part, 'wb') as output:
        for attempt in range(len(_RETRY_DELAYS) + 1):
            resume = etag and 0 < done < total
            sent = {**headers, 'Accept-Encoding': 'identity'}
            if resume:
                sent.update({'Range': f'bytes={done}-{total - 1}', 'If-Range': etag})
            try:
                reply = response if not attempt else requests.get(
                    url, headers=sent, stream=True, allow_redirects=True, timeout=timeout)
                with reply:
                    if reply.status_code == 200:
                        done = 0
                        # requests decodes gzip/deflate during iter_content. Only an
                        # identity response declares the number of bytes written.
                        encoded = reply.headers.get('content-encoding', 'identity').lower() != 'identity'
                        total = 0 if encoded else int(reply.headers.get('content-length') or 0)
                        etag = _strong_etag(reply)
                        output.seek(0)
                        output.truncate()
                        progress(0, total)
                    elif reply.status_code >= 400 and not (resume and reply.status_code == 416):
                        raise requests.HTTPError(f'HTTP {reply.status_code} downloading model', response=reply)
                    elif not resume or not _matches_range(reply, done, total - 1, total, etag):
                        raise _RangeRefused('Server did not confirm the requested model bytes')
                    for chunk in reply.iter_content(chunk_size=_CHUNK):
                        if not chunk:
                            continue
                        if total and done + len(chunk) > total:
                            raise _RangeRefused('Model download exceeded its declared size')
                        output.write(chunk)
                        done += len(chunk)
                        progress(done, total)
                    if total and done != total:
                        raise requests.ConnectionError('Incomplete model download')
                    return done, total
            except (*_INTERRUPTED, _RangeRefused) as exc:
                if attempt == len(_RETRY_DELAYS):
                    raise
                if isinstance(exc, _RangeRefused):
                    etag = None
                delay = _RETRY_DELAYS[attempt]
                how = f'resume from byte {done}' if etag and 0 < done < total else 'restart'
                log(f'Download interrupted. Will {how} in {delay} seconds.')
                time.sleep(delay)


def stream_model(response, url, part, *, headers, timeout, progress, log):
    """Consume an open, status-checked response; return (bytes written, total).

    Resolve timeout/configuration before starting workers: they do not inherit
    the Flask context. Always restart from the original URL so requests applies
    its normal cross-host credential stripping to every redirect.
    """
    total = int(response.headers.get('content-length') or 0)
    etag = _strong_etag(response)
    can_segment = (
        response.status_code == 200 and total >= SEGMENT_THRESHOLD
        and response.headers.get('accept-ranges', '').lower() == 'bytes'
        and etag is not None
    )
    if not can_segment:
        return _plain(response, url, part, headers=headers, timeout=timeout, progress=progress, log=log)

    response.close()
    log(f'downloading with {SEGMENT_WORKERS} parallel segments')
    progress(0, total)
    # Each worker opens its own handle and writes only its assigned interval.
    with open(part, 'wb') as output:
        output.truncate(total)
    lock = threading.Lock()
    stopped = threading.Event()
    completed = 0

    def segment(start, end):
        nonlocal completed
        position = start
        try:
            with _SLOTS, open(part, 'r+b') as output:
                for attempt in range(len(_RETRY_DELAYS) + 1):
                    if stopped.is_set():
                        return
                    segment_headers = {**headers, 'Accept-Encoding': 'identity',
                                       'Range': f'bytes={position}-{end}', 'If-Range': etag}
                    try:
                        with requests.get(url, headers=segment_headers, stream=True,
                                          allow_redirects=True, timeout=timeout) as reply:
                            if not _matches_range(reply, position, end, total, etag):
                                raise _RangeRefused('Server did not return the requested model segment')
                            output.seek(position)
                            for chunk in reply.iter_content(chunk_size=_CHUNK):
                                if stopped.is_set():
                                    return
                                if not chunk:
                                    continue
                                if position + len(chunk) > end + 1:
                                    raise _RangeRefused('Model segment exceeded its declared range')
                                output.write(chunk)
                                position += len(chunk)
                                with lock:
                                    completed += len(chunk)
                                    progress(completed, total)
                            if position != end + 1:
                                raise requests.ConnectionError('Incomplete model segment')
                            return
                    except _RangeRefused:
                        raise
                    except requests.RequestException:
                        if attempt == len(_RETRY_DELAYS) or position == end + 1:
                            raise
                        if stopped.wait(_RETRY_DELAYS[attempt]):
                            return
        except Exception:
            stopped.set()
            raise

    try:
        # The executor joins ALL writers before fallback truncates the file.
        with ThreadPoolExecutor(max_workers=SEGMENT_WORKERS,
                                thread_name_prefix='model-download') as pool:
            futures = [pool.submit(segment, total * i // SEGMENT_WORKERS,
                                   total * (i + 1) // SEGMENT_WORKERS - 1)
                       for i in range(SEGMENT_WORKERS)]
            for future in futures:
                future.result()
        return completed, total
    except requests.RequestException:
        log('segmented transfer unavailable; restarting with a single connection')
        with requests.get(url, headers={**headers, 'Accept-Encoding': 'identity'},
                          stream=True, allow_redirects=True, timeout=timeout) as reply:
            return _plain(reply, url, part, headers=headers, timeout=timeout, progress=progress, log=log)
