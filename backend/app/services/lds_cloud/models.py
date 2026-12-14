"""Models added by a Civitai link on a machine LDS Cloud rented (Test Studio's "Add a model").

A link pasted here waits until the LDS on the person's
computer (the one that rented this machine, which polls it through the portal) reads Civitai for
it and hands back the file's description and a temporary download link (see civitai_link). The
file downloads into a staging folder beside ComfyUI's models, its SHA-256 is checked against the
one Civitai publishes, the file's own header chooses its folder, and the journal records it for
the cloud profile: source, hash and size, never the file.

The base model only LABELS: a LoRA of a family the Studio does not test still lands in ComfyUI's
loras folder, with a note. Weights only: ``.safetensors`` LoRAs and checkpoints, no node pack.
"""
import errno
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import threading
import time
from pathlib import Path

import requests

from ... import config as cfg
from .. import civitai_link, model_download
from . import journal

logger = logging.getLogger(__name__)

STORE = 'models.json'
STAGING = '.lds-cloud-downloads'
PC_ONLINE_SECONDS = 45          # the computer asks every few seconds while its LDS runs
KEEP = 12                       # finished entries the list keeps
ACTIVE = ('waiting', 'downloading', 'checking')
TIMEOUT = (20, 120)
WAITING_PC = 'Waiting for LDS on your computer to read the Civitai link.'
PC_OFFLINE = ('LDS is not running on the computer that rented this machine. Start LDS there and keep it '
              'open: the download starts as soon as it answers.')
# A full checkpoint carries its own VAE or text encoder; without them it is a UNet-only model.
CHECKPOINT_PREFIXES = ('first_stage_model.', 'vae.', 'conditioner.', 'cond_stage_model.', 'text_encoders.')
# UNet-only bases the Studio lists from a family subfolder of diffusion_models (utils/comfyui).
UNET_SUBDIR = {'zimage': 'z image', 'krea': 'krea', 'flux2klein': 'Flux2 klein'}
_BASE_ARCH_FAMILY = {'sdxl': 'sdxl', 'flux': 'flux', 'krea2': 'krea'}

_lock = threading.RLock()
_jobs = None
_urls = {}                      # job id -> temporary link: memory only, never written to disk
_pc_seen = 0.0


class _Expired(Exception):
    pass


def _path():
    return journal.folder() / STORE


def _load():
    global _jobs
    if _jobs is None:
        try:
            data = json.loads(_path().read_text(encoding='utf-8'))
        except (OSError, ValueError):
            data = []
        _jobs = [job for job in data if isinstance(job, dict) and isinstance(job.get('id'), str)] \
            if isinstance(data, list) else []
        changed = False
        for job in _jobs:       # a restart loses the temporary link: the computer gives a new one
            clean = civitai_link.public_link(job.get('link'))
            if clean != job.get('link'):
                job['link'] = clean
                changed = True
            item = job.get('item')
            for name in ('source', 'download_url'):
                if isinstance(item, dict) and item.get(name):
                    clean = civitai_link.public_link(item[name])
                    if clean != item[name]:
                        item[name] = clean
                        changed = True
            if job.get('state') in ('downloading', 'checking'):
                job.update(state='waiting', progress=None, message='')
        if changed:
            _save()
    return _jobs


def _save():
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(_load(), indent=1), encoding='utf-8')
    os.replace(tmp, path)


def _find(job_id):
    job = next((j for j in _load() if j['id'] == str(job_id or '')), None)
    if job is None:
        raise civitai_link.LinkError('This download is no longer listed.', 404)
    return job


def _update(job, **changes):
    with _lock:
        job.update(changes)
        _save()


def _public(job):
    item = job.get('item') or {}
    out = {name: job.get(name) for name in ('id', 'link', 'state', 'message', 'note', 'progress', 'dest', 'created_at')}
    out.update(name=item.get('name') or '', version=item.get('version') or '', kind=item.get('kind'),
               base_model=item.get('base_model') or '', bytes=item.get('bytes'), sha256=item.get('sha256'))
    if out['state'] == 'waiting' and not out['message']:
        out['message'] = WAITING_PC if computer_online() else PC_OFFLINE
    return out


def computer_online():
    return time.time() - _pc_seen < PC_ONLINE_SECONDS


def mark_computer():
    """The computer just asked this machine for its waiting links (models or gated files)."""
    global _pc_seen
    _pc_seen = time.time()


def jobs():
    """The list Test Studio shows, newest first, and whether the computer is answering."""
    with _lock:
        return {'jobs': [_public(job) for job in reversed(_load())], 'computer_online': computer_online()}


def _trim(jobs_list):
    finished = [job for job in jobs_list if job['state'] not in ACTIVE]
    for old in finished[:-KEEP]:
        jobs_list.remove(old)


def add(link, expect=None):
    """Queue a Civitai link. The same link already waiting, downloading or added comes back as is."""
    ref = civitai_link.parse(link)
    sha = str((expect or {}).get('sha256') or '').strip().lower() if isinstance(expect, dict) else ''
    if sha and not re.fullmatch(r'[0-9a-f]{64}', sha):
        raise civitai_link.LinkError('The expected file SHA-256 is invalid.')
    with _lock:
        jobs_list = _load()
        for job in jobs_list:
            known = (job.get('item') or {}).get('sha256') or (job.get('expect') or {}).get('sha256')
            same = known == sha if sha else (ref['version_id'] is not None and job.get('ref') == ref)
            if not same:
                continue
            if job['state'] in ACTIVE:
                return _public(job)
            if job['state'] == 'done' and job.get('path') and os.path.isfile(job['path']):
                return _public(job)
        job = {'id': secrets.token_hex(4), 'link': civitai_link.canonical(ref), 'ref': ref,
               'expect': {'sha256': sha} if sha else {},
               'state': 'waiting', 'message': '', 'note': '', 'progress': None, 'dest': None, 'path': None,
               'created_at': time.time(), 'attempts': 0, 'item': None}
        jobs_list.append(job)
        _trim(jobs_list)
        _save()
        return _public(job)


def pending():
    """The links waiting for the computer. Asking is how the computer says it is running."""
    mark_computer()
    with _lock:
        return [{'id': job['id'], 'link': job['link'], 'expect': job.get('expect') or {}}
                for job in _load() if job['state'] == 'waiting']


def safe_name(name):
    """A plain file name ComfyUI lists: no folder, no hidden file, always ``.safetensors``."""
    base = os.path.basename(str(name or '').replace('\\', '/'))
    stem = base[:-len('.safetensors')] if base.lower().endswith('.safetensors') else base.rsplit('.', 1)[0]
    stem = re.sub(r'[^\w.\- ()\[\]]+', '_', stem).strip(' ._') or 'model'
    return stem[:150] + '.safetensors'


def _clean_item(item):
    """The computer's description of the file, checked before anything downloads."""
    if not isinstance(item, dict):
        raise civitai_link.LinkError('The computer sent no description of this model.')
    sha = str(item.get('sha256') or '').strip().lower()
    if item.get('kind') not in ('lora', 'checkpoint') or not re.fullmatch(r'[0-9a-f]{64}', sha) \
            or not str(item.get('file') or '').strip() or not str(item.get('key') or '').startswith('civitai:'):
        raise civitai_link.LinkError('The computer sent an incomplete description of this model.')
    size = item.get('bytes')
    clean = {name: item.get(name) for name in journal.MODEL_FIELDS if name != 'folder'}
    clean.update(sha256=sha, file=safe_name(item['file']),
                 bytes=int(size) if isinstance(size, int) and not isinstance(size, bool) and size > 0 else None)
    for name in ('name', 'version', 'base_model', 'civitai_type'):
        clean[name] = str(clean.get(name) or '')[:300]
    for name in ('source', 'download_url'):
        clean[name] = civitai_link.public_link(clean.get(name))
    return clean


def resolved(job_id, item, url, expires_at=None):
    """The computer read Civitai for this link: download it now."""
    clean = _clean_item(item)
    if not isinstance(url, str) or not url.startswith('https://'):
        raise civitai_link.LinkError('The computer sent no usable download link.')
    with _lock:
        job = _find(job_id)
        if job['state'] != 'waiting':
            return _public(job)
        expected = (job.get('expect') or {}).get('sha256')
        if expected and clean['sha256'] != expected:
            return failed(job_id, civitai_link.FILE_CHANGED)
        job.update(item=clean, state='downloading', message='', note='',
                   progress={'done': 0, 'total': clean['bytes'] or 0})
        _urls[job['id']] = {'url': url, 'expires_at': expires_at}
        _save()
    threading.Thread(target=_download, args=(job['id'],), daemon=True, name='lds-cloud-model').start()
    return _public(job)


def failed(job_id, message):
    """The computer could not read Civitai for this link (its message is for the person)."""
    with _lock:
        job = _find(job_id)
        if job['state'] == 'waiting':
            job.update(state='failed', message=str(message or 'Civitai could not be read for this link.')[:300])
            _save()
        return _public(job)


def retry(job_id):
    with _lock:
        job = _find(job_id)
        if job['state'] == 'failed':
            job.update(state='waiting', message='', note='', progress=None, attempts=0)
            _save()
        return _public(job)


# ── where the file goes ─────────────────────────────────────────────────────

def _studio_tests(family):
    if not family:
        return False
    try:
        from ..lora_test_studio import can_generate_with
        return bool(can_generate_with(family))
    except Exception:
        return False


def _agree(listed, read, namespaces):
    """The family to use: the file's own layout wins over Civitai's listing, except that a
    listing in the same tensor namespace names the version a header cannot (FLUX.1 or Klein)."""
    if listed and read:
        return listed if namespaces.get(listed) == namespaces.get(read) else read
    return listed or read


def destination(path, item):
    """(folder type, subfolder, family, note) for a downloaded, verified file."""
    from .. import lora_training as lt
    base = item.get('base_model') or 'this base model'
    if item['kind'] == 'lora':
        read = lt.detect_lora_arch(str(path))
        if read == 'sdxl' and not item.get('family') and item.get('base_model'):
            read = None         # SD 1.x LoRAs share the SD UNet names: Civitai's listing tells them apart
        family = _agree(item.get('family'), read, lt._LORA_ARCH_NAMESPACE)
        if family in lt._FAMILY_SUBDIR and _studio_tests(family):
            return 'loras', lt._FAMILY_SUBDIR[family], family, ''
        return 'loras', '', family, (f'The Studio does not test {base} LoRAs. It is in ComfyUI\'s loras folder, '
                                     'ready for your own workflows.')
    try:
        _meta, keys = lt._read_safetensors_header(str(path))
    except ValueError:
        raise ValueError('The downloaded file is not a .safetensors model.') from None
    family = _agree(item.get('family'), _BASE_ARCH_FAMILY.get(lt._detect_safetensors_arch(keys)),
                    lt._LORA_ARCH_NAMESPACE)
    if any(key.startswith(CHECKPOINT_PREFIXES) for key in keys):
        folder_type, sub = 'checkpoints', ''
    else:
        folder_type, sub = 'diffusion_models', UNET_SUBDIR.get(family, '')
    note = '' if _studio_tests(family) else (f'The Studio does not test {base} models. It is in ComfyUI\'s '
                                            f'{folder_type} folder, ready for your own workflows.')
    return folder_type, sub, family, note


def _folder(folder_type, sub):
    if folder_type == 'loras':
        from .. import comfy_model_paths
        root = comfy_model_paths.write_root('loras')
    else:
        models = cfg.comfyui_dir('models')
        root = str(Path(models) / folder_type) if models else None
    if not root:
        raise ValueError("ComfyUI's folder is not set on this machine.")
    folder = Path(root) / sub if sub else Path(root)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def place(part, folder_type, sub, item):
    """Move the verified file into its folder; the same file already there is kept as it is."""
    folder = _folder(folder_type, sub)
    name = safe_name(item['file'])
    candidates = [folder / name, folder / f'{name[:-len(".safetensors")]}-{item.get("version_id") or "civitai"}.safetensors']
    for dest in candidates:
        if not dest.exists():
            shutil.move(str(part), str(dest))
            return dest
        if dest.is_file() and _sha256(dest) == item['sha256']:
            os.remove(part)
            return dest
    raise ValueError(f'Another file named {name} is already in that folder. Rename it, then retry.')


def _shown(dest):
    """The folder the person recognizes: relative to ComfyUI's models folder when inside it."""
    models = cfg.comfyui_dir('models')
    try:
        rel = os.path.relpath(str(dest), str(models)) if models else ''
    except ValueError:
        rel = ''
    if not rel or rel.startswith('..'):
        rel = os.path.join(Path(dest).parent.name, Path(dest).name)
    return rel.replace(os.sep, '/')


def _staging():
    models = cfg.comfyui_dir('models')
    if not models:
        raise ValueError("ComfyUI's folder is not set on this machine.")
    folder = Path(models) / STAGING
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _friendly(exc):
    if isinstance(exc, OSError) and getattr(exc, 'errno', None) == errno.ENOSPC:
        return "The machine's disk is full. Free some space, then retry."
    if isinstance(exc, requests.HTTPError):
        code = exc.response.status_code if exc.response is not None else '?'
        return f'The download server refused the file (HTTP {code}). Retry it.'
    if isinstance(exc, requests.RequestException):
        return 'The download was interrupted. Retry it.'
    if isinstance(exc, (ValueError, civitai_link.LinkError)):
        return str(exc)
    return 'The download failed. Retry it.'


def _download(job_id):
    with _lock:
        job = _find(job_id)
        item = dict(job['item'])
        link = _urls.pop(job_id, None)
    if not link:
        return
    part = None
    try:
        part = _staging() / f'{job_id}.part'

        def progress(done, total):
            job['progress'] = {'done': done, 'total': total or item['bytes'] or 0}

        with requests.get(link['url'], stream=True, timeout=TIMEOUT, headers={'Accept-Encoding': 'identity'}) as response:
            if response.status_code in (401, 403):
                raise _Expired()
            response.raise_for_status()
            model_download.stream_model(response, link['url'], str(part), headers={}, timeout=TIMEOUT,
                                        progress=progress, log=lambda _line: None)
        _update(job, state='checking', progress=None)
        size = os.path.getsize(part)
        if item['bytes'] and size < item['bytes']:
            raise ValueError('The download stopped before the end. Retry it.')
        if _sha256(part) != item['sha256']:
            raise ValueError('The downloaded file does not match the SHA-256 Civitai publishes. Retry the download.')
        folder_type, sub, family, note = destination(part, item)
        dest = place(part, folder_type, sub, item)
        part = None
        try:
            from ...utils import comfyui
            comfyui.clear_model_caches()
        except Exception as exc:
            # The file is already installed. Do not log paths or download URLs.
            logger.warning('Could not refresh model caches after installation (%s)', type(exc).__name__)
        shown = _shown(dest)
        journal.record_model({**item, 'family': family, 'folder': shown})
        _update(job, state='done', dest=shown, path=str(dest), note=note, message='', progress=None)
    except _Expired:
        attempts = int(job.get('attempts') or 0) + 1
        if attempts < 2:            # the temporary link ran out: the computer gives a fresh one
            _update(job, state='waiting', attempts=attempts, progress=None, message='')
        else:
            _update(job, state='failed', attempts=attempts, progress=None,
                    message='The download link expired twice. Retry it.')
    except Exception as exc:
        _update(job, state='failed', progress=None, message=_friendly(exc))
    finally:
        if part is not None:
            try:
                os.remove(part)
            except OSError:
                pass
