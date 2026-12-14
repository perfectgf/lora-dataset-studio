"""Civitai links for LDS Cloud: what a pasted link names, what Civitai says about it, and its file.

Only LoRAs and checkpoints, and only ``.safetensors`` weights: never a pickle, a node pack or a
workflow. The base model Civitai lists is a LABEL (``family``): nothing here refuses a file for
its base model; the machine reads the downloaded file again before it chooses a folder.

This link resolver runs on the computer. ``resolve_download`` asks Civitai's
download endpoint WITHOUT following its redirect and returns the temporary storage link it
points to. Measured on 2026-12-12: a ``307`` to ``b2.civitai.com/file/...`` whose query carries
its own download authorization, issued for one hour (the token embeds its issue and expiry
times). This exchange sends the link only. Cloud settings copy API keys separately.
"""
import calendar
import re
import time
import urllib.parse

import requests

API = 'https://civitai.com/api'
API_HOST = 'civitai.com'
SITE_HOSTS = frozenset({'civitai.com', 'www.civitai.com', 'civitai.red', 'www.civitai.red',
                        'civitai.green', 'www.civitai.green'})
TIMEOUT = 30
LORA_TYPES = frozenset({'lora', 'locon', 'dora'})
CHECKPOINT_TYPES = frozenset({'checkpoint'})
SIGN_IN = ('Civitai asks you to sign in for this model. Add your Civitai API key in LDS on your '
           'computer (Settings → Scraping & sources), then try again.')
KEY_REFUSED = ('Civitai refused this download with your Civitai key. Check that the key is still valid '
               'and that your Civitai account can download this model.')
FILE_CHANGED = ('This Civitai file no longer matches the SHA-256 in your cloud profile. '
                'Check the file before adding it again.')


class LinkError(ValueError):
    """A message for the person, and the HTTP status a route answers with."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _http(method, url, **kwargs):
    """The one network call of this module (tests replace it)."""
    return requests.request(method, url, **kwargs)


# ── the link ────────────────────────────────────────────────────────────────

def parse(link):
    """{'model_id', 'version_id', 'file_query'} from a model page (with or without
    ``modelVersionId``) or a download link. Raises LinkError for anything else."""
    text = str(link or '').strip()
    if not text:
        raise LinkError('Paste a Civitai link first.')
    if not re.match(r'^[a-z][a-z0-9+.-]*://', text, re.I):
        text = 'https://' + text
    parts = urllib.parse.urlsplit(text)
    if parts.scheme.lower() not in ('http', 'https') or (parts.hostname or '').lower() not in SITE_HOSTS:
        raise LinkError('This is not a Civitai link. Paste the link of a model page on civitai.com.')
    query = urllib.parse.parse_qs(parts.query)
    path = parts.path.rstrip('/')
    found = re.fullmatch(r'/api/download/models/(\d+)', path)
    if found:
        wanted = {name: values[0] for name, values in query.items()
                  if name in ('type', 'format', 'size', 'fp') and values}
        return {'model_id': None, 'version_id': int(found.group(1)), 'file_query': wanted}
    found = re.fullmatch(r'/models/(\d+)(?:/[^/]*)?', path)
    if found:
        version = (query.get('modelVersionId') or [''])[0]
        return {'model_id': int(found.group(1)), 'version_id': int(version) if version.isdigit() else None,
                'file_query': {}}
    raise LinkError('LDS reads Civitai model pages and download links. Paste the link of the model page.')


def canonical(ref):
    """Rebuild the public link from parse(), without credentials, fragments or tracking fields."""
    if ref['model_id'] is not None:
        page = f'https://civitai.com/models/{ref["model_id"]}'
        return page if ref['version_id'] is None else f'{page}?modelVersionId={ref["version_id"]}'
    query = urllib.parse.urlencode(sorted(ref['file_query'].items()))
    return f'{API}/download/models/{ref["version_id"]}' + ('?' + query if query else '')


def public_link(link):
    """Safe for storage, also when reopening an old job that held a pasted URL."""
    try:
        return canonical(parse(link))
    except ValueError:
        return ''


def kind_of(model_type):
    """'lora' or 'checkpoint' from Civitai's model type; LinkError for every other type."""
    value = str(model_type or '').strip().lower()
    if value in LORA_TYPES:
        return 'lora'
    if value in CHECKPOINT_TYPES:
        return 'checkpoint'
    shown = str(model_type or 'file').strip() or 'file'
    raise LinkError(f'This link is a {shown}. LDS adds LoRAs and checkpoints only.')


def family_of(base_model):
    """The LDS family a Civitai base model names, or None. A label only: Pony, Illustrious and
    NoobAI are SDXL models, every FLUX.1 variant is FLUX.1, and a base LDS has no family for
    (SD 1.5, video models...) is None."""
    value = re.sub(r'[\s_]+', ' ', str(base_model or '').strip().lower())
    if not value:
        return None
    compact = value.replace(' ', '').replace('-', '').replace('.', '')
    sdxl_names = ('pony', 'illustrious', 'noobai')
    if value.startswith('sdxl') or value in sdxl_names or value.startswith(('pony v6', 'illustrious ', 'noobai ')):
        return 'sdxl'          # Pony V7 is not an SDXL model: no family
    if compact.startswith('flux2klein'):
        return 'flux2klein'
    if compact.startswith('flux1'):
        return 'flux'
    if compact.startswith('zimage'):
        return 'zimage'
    if compact.startswith('krea2'):
        return 'krea'
    if compact.startswith(('qwenimage21', 'qwen21')):
        return 'qwenimage21'
    if compact.startswith('anima'):
        return 'anima'
    return None


def choose_file(files, wanted=None):
    """The ``.safetensors`` weights of a version: the file a download link names when it names
    one, else the primary model file, else the first model file. None when there is none."""
    usable = []
    for item in files or []:
        if not isinstance(item, dict):
            continue
        meta = item.get('metadata') or {}
        name = str(item.get('name') or '')
        if str(meta.get('format') or '').lower() != 'safetensor' and not name.lower().endswith('.safetensors'):
            continue
        if str(item.get('type') or 'Model').lower() not in ('model', 'pruned model'):
            continue
        usable.append(item)
    if not usable:
        return None
    if wanted:
        def matches(item):
            meta = item.get('metadata') or {}
            checks = {'type': item.get('type'), 'format': meta.get('format'), 'size': meta.get('size'),
                      'fp': meta.get('fp')}
            return all(str(checks.get(name) or '').lower() == str(value).lower() for name, value in wanted.items())
        named = [item for item in usable if matches(item)]
        return named[0] if named else None
    return next((item for item in usable if item.get('primary')), usable[0])


# ── what Civitai says ───────────────────────────────────────────────────────

def _get_json(url, key=None):
    headers = {'Accept': 'application/json'}
    if key:
        headers['Authorization'] = 'Bearer ' + key
    try:
        response = _http('GET', url, headers=headers, allow_redirects=False, timeout=TIMEOUT)
    except requests.RequestException:
        raise LinkError('Civitai did not answer. Try again in a moment.', 502) from None
    if response.status_code == 404:
        raise LinkError('Civitai has no model at this link. Check the link.', 404)
    if response.status_code in (401, 403):
        raise LinkError(KEY_REFUSED if key else SIGN_IN, 403)
    if response.status_code != 200:
        raise LinkError('Civitai did not answer. Try again in a moment.', 502)
    try:
        data = response.json()
    except ValueError:
        raise LinkError('Civitai answered something LDS cannot read. Try again in a moment.', 502) from None
    if not isinstance(data, dict):
        raise LinkError('Civitai answered something LDS cannot read. Try again in a moment.', 502)
    return data


def _download_url(file, version_id, wanted):
    """Civitai's own download endpoint for this file (the only URL the key is ever sent to)."""
    ref = {'model_id': None, 'version_id': version_id, 'file_query': wanted or {}}
    try:
        given = parse(file.get('downloadUrl'))
    except ValueError:
        return canonical(ref)
    if given['model_id'] is None and given['version_id'] == version_id:
        ref['file_query'] = {**given['file_query'], **ref['file_query']}
    return canonical(ref)


def describe(version, model_type=None, model_name=None, wanted=None):
    """The profile entry of one Civitai version: source, kind, base model, file, SHA-256, size."""
    model = version.get('model') if isinstance(version.get('model'), dict) else {}
    kind = kind_of(model_type if model_type is not None else model.get('type'))
    file = choose_file(version.get('files'), wanted)
    if file is None:
        if wanted:
            raise LinkError('Civitai no longer lists the requested file variant.')
        raise LinkError('This model has no .safetensors file LDS can add.')
    sha = str((file.get('hashes') or {}).get('SHA256') or '').strip().lower()
    if not re.fullmatch(r'[0-9a-f]{64}', sha):
        raise LinkError('Civitai has not published the SHA-256 of this file yet, so LDS cannot check it. '
                        'Try again later.')
    version_id = int(version['id'])
    model_id = version.get('modelId') or model.get('id')
    size = file.get('sizeKB')
    source = (f'https://civitai.com/models/{int(model_id)}?modelVersionId={version_id}' if model_id
              else f'https://civitai.com/api/download/models/{version_id}')
    base = str(version.get('baseModel') or '').strip()
    return {'key': f'civitai:{version_id}:{file.get("id") or 0}', 'source': source,
            'model_id': int(model_id) if model_id else None, 'version_id': version_id,
            'file_id': file.get('id'), 'name': str(model_name or model.get('name') or version.get('name') or '').strip(),
            'version': str(version.get('name') or '').strip(), 'kind': kind,
            'civitai_type': str(model_type if model_type is not None else model.get('type') or ''),
            'base_model': base, 'family': family_of(base), 'file': str(file.get('name') or ''),
            'sha256': sha, 'bytes': int(round(float(size) * 1024)) if isinstance(size, (int, float)) and size > 0 else None,
            'download_url': _download_url(file, version_id, wanted)}


def read(link, key=None):
    """What Civitai says about the model a link names (see ``describe``)."""
    ref = parse(link)
    if ref['version_id'] is not None:
        return describe(_get_json(f'{API}/v1/model-versions/{ref["version_id"]}', key), wanted=ref['file_query'])
    model = _get_json(f'{API}/v1/models/{ref["model_id"]}', key)
    kind_of(model.get('type'))
    for version in model.get('modelVersions') or []:   # newest first
        if isinstance(version, dict) and version.get('id') and choose_file(version.get('files')) is not None:
            return describe({**version, 'modelId': model.get('id')}, model.get('type'), model.get('name'))
    raise LinkError('This model has no .safetensors file LDS can add.')


# ── the temporary download link ─────────────────────────────────────────────

def link_expiry(url):
    """When a temporary storage link stops working (epoch seconds), or None when it does not say.
    Backblaze tokens embed their issue and expiry times (``..._YYYYMMDDhhmmss_..._dnld``); S3
    links carry X-Amz-Date and X-Amz-Expires; others may carry an epoch ``Expires``."""
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(str(url or '')).query)
    token = (query.get('Authorization') or [''])[0]
    stamps = re.findall(r'(?:^|_)(\d{14})(?=_|$)', token)
    if len(stamps) >= 2:
        try:
            return calendar.timegm(time.strptime(stamps[-1], '%Y%m%d%H%M%S'))
        except (ValueError, OverflowError):
            return None
    amz_date, amz_expires = (query.get('X-Amz-Date') or [''])[0], (query.get('X-Amz-Expires') or [''])[0]
    if amz_date and amz_expires.isdigit():
        try:
            return calendar.timegm(time.strptime(amz_date, '%Y%m%dT%H%M%SZ')) + int(amz_expires)
        except (ValueError, OverflowError):
            return None
    expires = (query.get('Expires') or [''])[0]
    return int(expires) if expires.isdigit() else None


def resolve_download(download_url, key=None):
    """{'url', 'expires_at'}: the temporary link Civitai's download endpoint redirects to. The
    redirect is never followed and the answer never carries the key."""
    parts = urllib.parse.urlsplit(str(download_url or ''))
    if parts.scheme != 'https' or parts.hostname != API_HOST or not parts.path.startswith('/api/download/models/'):
        raise LinkError('This is not a Civitai download link.')
    headers = {'Accept': '*/*'}
    if key:
        headers['Authorization'] = 'Bearer ' + key
    try:
        response = _http('GET', download_url, headers=headers, allow_redirects=False, stream=True, timeout=TIMEOUT)
    except requests.RequestException:
        raise LinkError('Civitai did not answer. Try again in a moment.', 502) from None
    try:
        status, location = response.status_code, response.headers.get('location') or ''
    finally:
        response.close()
    if status in (301, 302, 303, 307, 308) and location:
        target = urllib.parse.urljoin(download_url, location)
        found = urllib.parse.urlsplit(target)
        if (found.hostname or '').lower() in SITE_HOSTS:
            raise LinkError(KEY_REFUSED if key else SIGN_IN, 403)      # sent to Civitai's sign-in page
        if found.scheme != 'https' or (key and key in target):
            raise LinkError('Civitai answered with a download link LDS does not pass on.', 502)
        return {'url': target, 'expires_at': link_expiry(target)}
    if status in (401, 403):
        raise LinkError(KEY_REFUSED if key else SIGN_IN, 403)
    if status == 404:
        raise LinkError('Civitai has no file at this link anymore.', 404)
    raise LinkError('Civitai did not give a download link. Try again in a moment.', 502)
