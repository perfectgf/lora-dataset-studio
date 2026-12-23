"""Gated Hugging Face files for LDS Cloud: the temporary link of one file, read on the computer
that holds the token, so that the token itself never reaches a rented machine.

``resolve`` asks the file's ``/resolve/`` URL with the token WITHOUT following the redirect.
Measured on 2026-12-12 on ``krea/Krea-2-Raw``: a 302 to a CloudFront link on
``us.aws.cdn.hf.co``, signed for one hour (``Expires``), whose signed policy carries no IP
condition, so the machine can use it; the answer also names the commit (``X-Repo-Commit``), the
file's SHA-256 (``X-Linked-Etag``) and its size (``X-Linked-Size``), which the machine needs to
place the file where huggingface_hub looks for it.
"""
import base64
import hashlib
import re
import urllib.parse

import requests

from .civitai_link import link_expiry

HOST = 'huggingface.co'
TIMEOUT = 30
CONTENT_MAX = 20 * 1024 * 1024   # a small file Hugging Face keeps in git (configs, tokenizers)
_RESOLVE = re.compile(r'/([A-Za-z0-9][\w.-]{0,95})/([\w.-]{1,96})/resolve/([\w.-]{1,96})/([\w./ -]{1,300})')
_LISTING = re.compile(r'/api/models/([A-Za-z0-9][\w.-]{0,95})/([\w.-]{1,96})/revision/([\w.-]{1,96})')
NO_TOKEN = ('This model is gated on Hugging Face. Add your Hugging Face token in LDS on your computer '
            '(Settings → API keys), then try again.')


class HfError(ValueError):
    """A message for the person, and the HTTP status a route answers with."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _http(method, url, **kwargs):
    """The one network call of this module (tests replace it)."""
    return requests.request(method, url, **kwargs)


def parse(url):
    """{'repo', 'revision', 'filename', 'page'} of a ``https://huggingface.co/<repo>/resolve/<rev>/<file>``
    URL; HfError for anything else (the token is only ever sent there)."""
    parts = urllib.parse.urlsplit(str(url or '').strip())
    found = _RESOLVE.fullmatch(urllib.parse.unquote(parts.path))
    if parts.scheme != 'https' or parts.hostname != HOST or parts.port or parts.username or not found \
            or '..' in found.group(4):
        raise HfError('This is not the link of a file on Hugging Face.')
    repo = f'{found.group(1)}/{found.group(2)}'
    return {'repo': repo, 'revision': found.group(3), 'filename': found.group(4),
            'page': f'https://{HOST}/{repo}'}


def is_listing(url):
    parts = urllib.parse.urlsplit(str(url or '').strip())
    return parts.scheme == 'https' and parts.hostname == HOST and bool(_LISTING.fullmatch(parts.path))


def listing(url, token=None):
    """{'commit', 'files': [{'path', 'size', 'sha256'}]} of ``https://huggingface.co/api/models/<repo>/revision/<rev>``:
    the commit every file is then resolved at, and the SHA-256 of each file Hugging Face keeps in
    large-file storage (None for a small file kept in git)."""
    parts = urllib.parse.urlsplit(str(url or '').strip())
    if not is_listing(url) or parts.query or parts.port or parts.username:
        raise HfError('This is not the listing of a model on Hugging Face.')
    headers = {'Accept': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    try:
        response = _http('GET', url, params={'blobs': 'true'}, headers=headers, allow_redirects=False, timeout=TIMEOUT)
    except requests.RequestException:
        raise HfError('Hugging Face did not answer. Try again in a moment.', 502) from None
    if response.status_code in (401, 403):
        raise HfError('Hugging Face refused to list this model with your token.', 403)
    if response.status_code == 404:
        raise HfError('Hugging Face has no such model.', 404)
    try:
        data = response.json() if response.status_code == 200 else None
    except ValueError:
        data = None
    commit = str((data or {}).get('sha') or '').lower() if isinstance(data, dict) else ''
    if not re.fullmatch(r'[0-9a-f]{40}', commit):
        raise HfError('Hugging Face did not list this model. Try again in a moment.', 502)
    files = []
    for item in data.get('siblings') or []:
        lfs = item.get('lfs') if isinstance(item, dict) and isinstance(item.get('lfs'), dict) else {}
        path = str((item or {}).get('rfilename') or '') if isinstance(item, dict) else ''
        sha = str(lfs.get('sha256') or '').lower()
        size = item.get('size') or lfs.get('size')
        if path and '..' not in path.split('/') and not path.startswith('/'):
            files.append({'path': path, 'size': size if isinstance(size, int) and size >= 0 else None,
                          'sha256': sha if re.fullmatch(r'[0-9a-f]{64}', sha) else None})
    return {'commit': commit, 'files': files}


def resolve(url, token, inline=False, public=False):
    """{'url', 'expires_at', 'commit', 'sha256', 'bytes'}: the temporary link of the file. The
    redirect is never followed and the answer never carries the token. With ``inline``, a small
    file Hugging Face keeps in git (served only with the token, no link) comes as its content:
    {'content' (base64), 'sha256', 'bytes'}. ``public``: asked without any token, for a file Hugging
    Face gives to everyone."""
    ref = parse(url)
    if not token and not public:
        raise HfError(NO_TOKEN, 403)
    try:
        response = _http('GET', url, headers={} if public else {'Authorization': 'Bearer ' + token}, allow_redirects=False,
                         stream=True, timeout=TIMEOUT)
    except requests.RequestException:
        raise HfError('Hugging Face did not answer. Try again in a moment.', 502) from None
    try:
        status, headers = response.status_code, response.headers
        location = headers.get('location') or ''
        content = _small_content(response) if status == 200 and inline else None
    finally:
        response.close()
    if content is not None:
        return {'content': base64.b64encode(content).decode('ascii'), 'sha256': hashlib.sha256(content).hexdigest(),
                'bytes': len(content)}
    if status in (301, 302, 303, 307, 308) and location:
        target = urllib.parse.urljoin(url, location)
        found = urllib.parse.urlsplit(target)
        host = (found.hostname or '').lower()
        if host == HOST or found.scheme != 'https' or (token and token in target):
            raise HfError('Hugging Face answered with a link LDS does not pass on.', 502)
        commit = str(headers.get('x-repo-commit') or '').lower()
        sha = str(headers.get('x-linked-etag') or '').strip('"').lower()
        size = str(headers.get('x-linked-size') or '')
        return {'url': target, 'expires_at': link_expiry(target),
                'commit': commit if re.fullmatch(r'[0-9a-f]{40}', commit) else None,
                'sha256': sha if re.fullmatch(r'[0-9a-f]{64}', sha) else None,
                'bytes': int(size) if size.isdigit() else None}
    if public and status in (401, 403):
        raise HfError('Hugging Face does not give this file to everyone.', 403)
    if status == 401:
        raise HfError('Hugging Face refused your token. Check it in LDS on your computer (Settings → API keys).', 403)
    if status == 403:
        raise HfError(f'Your Hugging Face account has no access to this model yet: accept its licence on '
                      f'{ref["page"]}, then try again.', 403)
    if status == 404:
        raise HfError('Hugging Face has no such file.', 404)
    if status == 200:
        raise HfError('Hugging Face serves this file only with your token, so LDS cannot pass a link for it.', 502)
    raise HfError('Hugging Face did not give a download link. Try again in a moment.', 502)


def _small_content(response):
    """The body of a small file, or None when it is bigger than CONTENT_MAX."""
    data = bytearray()
    for chunk in response.iter_content(chunk_size=1024 * 1024):
        data.extend(chunk)
        if len(data) > CONTENT_MAX:
            return None
    return bytes(data)
