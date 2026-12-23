"""The local LDS talking to the LDS on the machine it rented, through the machine's portal.

Every call carries the portal token (read from vast.ai each time, never stored) and trusts only
the machine's own certificate, pinned at its first answer (``vast.pinned_context``). POSTs pass
the machine's CSRF guard as a browser does: one GET of ``/api/csrf-token`` gives the session
cookie and the token sent back in ``X-CSRFToken``. Large files stream: a backup downloads to a
file here and uploads from one, never whole in memory.
"""
import contextlib
import http.client
import json
import os
import secrets
import ssl
import threading
import urllib.parse

from . import vast

CHUNK = 1024 * 1024
# To a machine far away, many connections crawl at 0.3 MB/s for their first megabytes while others run at 3 MB/s. What
# goes there is cut in pieces, each on a connection of its own, several at once (measured: 3 to 4 times faster than one).
PIECE = 16 * 1024 * 1024      # below the 64 MB LDS accepts in a request
SENDERS = 6


class ChannelError(Exception):
    """The machine did not answer, or answered something unusable."""


def _json(raw):
    try:
        return json.loads(raw) if raw else None
    except ValueError:
        return None


class Machine:
    def __init__(self, inst, pem, timeout=30):
        self.host = inst.get('public_ipaddr')
        self.port = vast.published_port(inst, vast.PORTS['lds'])
        self.token = inst.get('jupyter_token')
        if not (self.host and self.port and self.token and pem):
            raise ChannelError('The machine is not reachable yet.')
        self.context = vast.pinned_context(pem)
        self.timeout = timeout
        self.cookies = {}
        self.csrf = None
        self._csrf_lock = threading.Lock()          # the preparation runs several steps at once

    def _path(self, path):
        joiner = '&' if '?' in path else '?'
        return f'{path}{joiner}token={urllib.parse.quote(str(self.token), safe="")}'

    def _headers(self, extra=None):
        headers = {'Authorization': 'Bearer ' + str(self.token), 'Accept': 'application/json'}
        if self.cookies:
            headers['Cookie'] = '; '.join(f'{name}={value}' for name, value in list(self.cookies.items()))
        headers.update(extra or {})
        return headers

    def _keep_cookies(self, response):
        for header in response.headers.get_all('Set-Cookie') or []:
            pair = header.split(';', 1)[0]
            if '=' in pair:
                name, value = pair.split('=', 1)
                self.cookies[name.strip()] = value.strip()

    def _open(self, method, path, body=None, headers=None, timeout=None):
        conn = http.client.HTTPSConnection(self.host, int(self.port), context=self.context,
                                           timeout=timeout or self.timeout)
        try:
            conn.request(method, self._path(path), body=body, headers=self._headers(headers))
            response = conn.getresponse()
            self._keep_cookies(response)
            return conn, response
        except (OSError, ssl.SSLError, http.client.HTTPException) as exc:
            conn.close()
            raise ChannelError('The machine did not answer.') from exc

    def request(self, method, path, body=None, headers=None, timeout=None):
        conn, response = self._open(method, path, body, headers, timeout)
        try:
            return response.status, response.read()
        except (OSError, http.client.HTTPException) as exc:
            raise ChannelError('The machine did not answer.') from exc
        finally:
            conn.close()

    def get_json(self, path, timeout=None):
        status, raw = self.request('GET', path, timeout=timeout)
        return status, _json(raw)

    def _csrf_token(self):
        with self._csrf_lock:
            if self.csrf is None:
                status, data = self.get_json('/api/csrf-token')
                token = data.get('csrf_token') if isinstance(data, dict) else None
                if status != 200 or not token:
                    raise ChannelError('The machine did not give a CSRF token.')
                self.csrf = token
            return self.csrf

    def _post(self, path, body, content_type, timeout=None, length=None):
        for attempt in (1, 2):
            headers = {'Content-Type': content_type, 'X-CSRFToken': self._csrf_token()}
            if length is not None:
                headers['Content-Length'] = str(length)
            status, raw = self.request('POST', path, body=body() if callable(body) else body,
                                       headers=headers, timeout=timeout)
            data = _json(raw)
            if status == 400 and data is None and attempt == 1:   # an expired CSRF token: once more
                self.csrf = None
                continue
            return status, data

    def post_json(self, path, body=None, timeout=None):
        return self._post(path, json.dumps({} if body is None else body).encode('utf-8'), 'application/json',
                          timeout=timeout)

    @contextlib.contextmanager
    def reading(self, path, timeout=120):
        """The answer to a GET as (a ``read(size)`` function, its announced size or 0). Only what the
        network does becomes a ChannelError: this computer's full disk stays an OSError."""
        conn, response = self._open('GET', path, timeout=timeout)

        def read(size):
            try:
                return response.read(size)
            except (OSError, http.client.HTTPException) as exc:
                raise ChannelError('The download from the machine was interrupted.') from exc
        try:
            if response.status != 200:
                raise ChannelError(f'The machine refused the download (HTTP {response.status}).')
            yield read, int(response.getheader('Content-Length') or 0)
        finally:
            conn.close()

    def download(self, path, dest, progress=None, timeout=120):
        """Stream a file to ``dest``. Returns its size; raises ChannelError when the machine or the
        network fails, OSError when this computer cannot write it."""
        with self.reading(path, timeout=timeout) as (read, total):
            done = 0
            with open(dest, 'wb') as out:
                while True:
                    chunk = read(CHUNK)
                    if not chunk:
                        break
                    out.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(done, total)
                out.flush()
                os.fsync(out.fileno())            # Destroy can erase the only other copy right after
            if total and done != total:
                raise ChannelError('The download from the machine stopped before the end.')
            return done

    def send(self, path, parts, progress=None, timeout=300):
        """POST ``parts`` (a list of bytes) as one body. ``progress(sent)`` counts its bytes."""
        def body():
            sent = 0
            for part in parts:
                for start in range(0, len(part), CHUNK):
                    yield part[start:start + CHUNK]
                    sent += len(part[start:start + CHUNK])
                    if progress:
                        progress(sent)
        return self._post(path, body, 'application/octet-stream', timeout=timeout, length=sum(map(len, parts)))

    def upload(self, path, field, file_path, progress=None, timeout=300):
        """POST one file as multipart/form-data, streamed from disk. Returns (status, json)."""
        boundary = 'lds' + secrets.token_hex(12)
        name = os.path.basename(file_path)
        head = (f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; filename="{name}"\r\n'
                'Content-Type: application/zip\r\n\r\n').encode('utf-8')
        tail = f'\r\n--{boundary}--\r\n'.encode('utf-8')
        size = os.path.getsize(file_path)

        def body():
            yield head
            sent = 0
            with open(file_path, 'rb') as fh:
                while True:
                    chunk = fh.read(CHUNK)
                    if not chunk:
                        break
                    sent += len(chunk)
                    if progress:
                        progress(sent, size)
                    yield chunk
            yield tail
        return self._post(path, body, f'multipart/form-data; boundary={boundary}', timeout=timeout,
                          length=len(head) + size + len(tail))
