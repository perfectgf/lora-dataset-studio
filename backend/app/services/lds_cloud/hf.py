"""Gated Hugging Face files on a machine LDS Cloud rented, with no Hugging Face token there.

A gated file is asked for here (``signed``). The LDS on the person's computer, which polls this
machine, resolves it with its own token without following the redirect (hf_link) and hands back
only the temporary link, valid for an hour. Setup downloads a gated file through it
(``setup_installer._cloud_gated_url``), and the Krea 2 training base lands in the Hugging Face
cache AI Toolkit reads (``require_training_base``): when the Hub refuses a machine that has no
token, huggingface_hub falls back to its cache (refs/main, then snapshots/<commit>/<file>), so
the training itself needs no change and no token.
"""
import hashlib
import os
import secrets
import threading
from pathlib import Path

import requests

from ... import capabilities
from ... import config as cfg
from .. import hf_link, model_download
from . import models as cloud_models

WAIT = 900                      # seconds a download waits for the computer to answer
TIMEOUT = (20, 120)
# AI Toolkit's krea2 loader reads ONE file of these gated repos (its name derived from the repo's).
TRAINING_BASES = {'krea/Krea-2-Raw': 'raw.safetensors', 'krea/Krea-2-Turbo': 'turbo.safetensors'}
NOT_ANSWERED = ('LDS on the computer that rented this machine did not answer in time. Start LDS there '
                '(it keeps your Hugging Face token) and keep it open, then try again.')

_lock = threading.Lock()
_jobs = {}                      # id -> job; the link is a temporary credential: memory only
_fetches = {}                   # repo -> where its fetch into the cache stands


def request(url):
    """Queue a gated file for the computer; the same file already waiting comes back as is."""
    hf_link.parse(url)
    with _lock:
        for job in _jobs.values():
            if job['url'] == url and job['state'] == 'waiting':
                return job
        job = {'id': secrets.token_hex(4), 'url': url, 'state': 'waiting', 'message': '', 'result': None,
               'event': threading.Event()}
        _jobs[job['id']] = job
        return job


def pending():
    """The files waiting for the computer. Asking is how the computer says it is running."""
    cloud_models.mark_computer()
    with _lock:
        return [{'id': job['id'], 'url': job['url']} for job in _jobs.values() if job['state'] == 'waiting']


def resolved(job_id, result):
    """The computer's answer: the temporary link, and the commit, SHA-256 and size of the file."""
    if not isinstance(result, dict) or not str(result.get('url') or '').startswith('https://'):
        raise hf_link.HfError('The computer sent no usable download link.')
    size = result.get('bytes')
    clean = {'url': result['url'], 'expires_at': result.get('expires_at'),
             'commit': str(result.get('commit') or '') or None, 'sha256': str(result.get('sha256') or '') or None,
             'bytes': size if isinstance(size, int) and not isinstance(size, bool) and size > 0 else None}
    with _lock:
        job = _jobs.get(str(job_id or ''))
        if job is None:
            raise hf_link.HfError('This download is no longer waiting.', 404)
        if job['state'] == 'waiting':
            job.update(state='ready', result=clean)
            job['event'].set()


def failed(job_id, message):
    with _lock:
        job = _jobs.get(str(job_id or ''))
        if job is not None and job['state'] == 'waiting':
            job.update(state='failed', message=str(message or 'Hugging Face could not be read.')[:300])
            job['event'].set()


def signed(url, wait=WAIT):
    """The computer's answer for a gated file (see ``resolved``). Raises RuntimeError with a
    message for the person when it refused or did not answer in time."""
    job = request(url)
    answered = job['event'].wait(wait)
    with _lock:
        _jobs.pop(job['id'], None)
    if not answered:
        raise RuntimeError(NOT_ANSWERED)
    if job['state'] != 'ready':
        raise RuntimeError(job['message'] or 'Hugging Face could not be read.')
    return job['result']


# ── the Hugging Face cache AI Toolkit reads ─────────────────────────────────

def _storage(cache, repo):
    return Path(cache) / ('models--' + repo.replace('/', '--'))


def cached(cache, repo, filename):
    """Whether huggingface_hub finds this file of ``repo`` (branch main) in ``cache``."""
    storage = _storage(cache, repo)
    try:
        commit = (storage / 'refs' / 'main').read_text(encoding='utf-8').strip()
    except OSError:
        return False
    return bool(commit) and (storage / 'snapshots' / commit / filename).exists()


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def place(cache, repo, filename, got, progress=lambda done, total: None):
    """Download the file to huggingface_hub's own layout: blobs/<sha256>, the snapshot pointer,
    then refs/main last, so a half-placed file is never found."""
    if not (got.get('commit') and got.get('sha256')):
        raise ValueError('Hugging Face did not name the version of this file, so LDS cannot place it.')
    storage = _storage(cache, repo)
    blob = storage / 'blobs' / got['sha256']
    blob.parent.mkdir(parents=True, exist_ok=True)
    if not blob.is_file():
        part = blob.with_name(blob.name + '.incomplete')
        try:
            with requests.get(got['url'], stream=True, timeout=TIMEOUT, headers={'Accept-Encoding': 'identity'}) as response:
                response.raise_for_status()
                model_download.stream_model(response, got['url'], str(part), headers={}, timeout=TIMEOUT,
                                            progress=progress, log=lambda _line: None)
            if got.get('bytes') and os.path.getsize(part) != got['bytes']:
                raise ValueError('The download stopped before the end.')
            if _sha256(part) != got['sha256']:
                raise ValueError('The downloaded file does not match the SHA-256 Hugging Face publishes.')
            os.replace(part, blob)
        finally:
            if part.exists():
                part.unlink()
    pointer = storage / 'snapshots' / got['commit'] / filename
    pointer.parent.mkdir(parents=True, exist_ok=True)
    if not pointer.exists():
        try:
            os.symlink(os.path.relpath(blob, pointer.parent), pointer)
        except OSError:
            os.link(blob, pointer)
    refs = storage / 'refs' / 'main'
    refs.parent.mkdir(parents=True, exist_ok=True)
    refs.write_text(got['commit'], encoding='utf-8')
    return pointer


def _has_token():
    """Whether this machine can read gated files itself (then the computer is not needed)."""
    if (cfg.secret('HF_TOKEN') or '').strip() or (os.environ.get('HF_TOKEN') or '').strip():
        return True
    try:
        from .. import lora_training as lt
        files = [os.path.join(lt._hf_home(), 'token'), *lt._machine_hf_token_files()]
    except Exception:
        files = []
    return any(os.path.isfile(path) for path in files)


def _fetch(cache, repo, filename):
    state = _fetches[repo]
    try:
        got = signed(f'https://{hf_link.HOST}/{repo}/resolve/main/{filename}')
        state.update(state='downloading', total=got.get('bytes') or 0)
        place(cache, repo, filename, got,
              progress=lambda done, total: state.update(done=done, total=total or state['total']))
        state.update(state='done')
    except (RuntimeError, ValueError, OSError, requests.RequestException) as exc:
        message = str(exc) if isinstance(exc, (RuntimeError, ValueError)) else 'The download was interrupted.'
        state.update(state='failed', message=message)


def fetch(cache, repo, filename):
    """Start fetching the file into the cache in the background (once at a time); where it stands."""
    with _lock:
        state = _fetches.get(repo)
        if state is None or state['state'] in ('failed', 'done'):
            state = _fetches[repo] = {'state': 'waiting', 'done': 0, 'total': 0, 'message': ''}
            threading.Thread(target=_fetch, args=(cache, repo, filename), daemon=True,
                             name='lds-cloud-hf').start()
        return dict(state)


def training_message(state):
    base = 'the Krea 2 training base'
    if state['state'] == 'downloading' and state.get('total'):
        pct = int(state.get('done', 0) * 100 / state['total'])
        return (f'LDS is downloading {base} through your computer, which keeps your Hugging Face token: {pct}% of '
                f'{state["total"] / 1e9:.0f} GB. Start the training again when it is done.')
    if state['state'] == 'failed':
        return f'LDS could not get {base}: {state["message"]} Start the training again to retry.'
    return (f'LDS is asking your computer for {base}: it is gated on Hugging Face, and your token stays on your '
            'computer. Keep LDS running there, then start the training again in a few minutes.')


def require_training_base(ds, family, variant):
    """Before a local training on a machine LDS Cloud rented without a Hugging Face token: the
    gated base AI Toolkit reads must already be in its cache. When it is not, LDS fetches it
    through the computer in the background and refuses the start with where that stands."""
    if not capabilities.cloud_machine() or _has_token():
        return
    from .. import lora_training as lt
    repo = lt.official_base_repo(ds, family, variant)
    filename = TRAINING_BASES.get(repo)
    if not filename:
        return
    cache = lt._hf_hub_cache()
    if cached(cache, repo, filename):
        return
    raise ValueError(training_message(fetch(cache, repo, filename)))
