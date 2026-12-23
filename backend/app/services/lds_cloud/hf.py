"""Hugging Face files the LDS on the person's computer asks for, on a machine LDS Cloud rented.

A gated file is asked for here (``signed``). The LDS on the person's computer, which polls this
machine, resolves it with its own token without following the redirect (hf_link) and hands back
only the temporary link, valid for an hour, or the content of a small file Hugging Face keeps in
git. Setup downloads a gated file through it (``setup_installer._cloud_gated_url``), and a gated
training base lands in the Hugging Face cache AI Toolkit reads (``require_training_base``). Setup
also asks for the link of a public file, read there without a token, when Hugging Face gets too
many requests from the machine's address (``setup_installer._ask_for_model``).

The gated repositories LDS uses (checked 2026-12-12 on the Hub's own ``gated`` flag) are training
bases only: Krea 2 Raw and Turbo and FLUX.2 Klein 9B, one file each for AI Toolkit, and FLUX.1-dev,
whose diffusers folders it reads. Every file is resolved at the ONE commit the listing names and
placed as huggingface_hub does (blobs/<sha256>, snapshots/<commit>/<path>, refs/main last). When
the Hub refuses a machine without a token, huggingface_hub, and diffusers through it, fall back to
that snapshot, so the training itself needs no change and no token.
"""
import base64
import hashlib
import json
import os
import secrets
import threading
from pathlib import Path

import requests

from ... import capabilities
from ... import config as cfg
from .. import hf_link, model_download
from . import journal
from . import models as cloud_models

WAIT = 900                      # seconds a download waits for the computer to answer
TIMEOUT = (20, 120)
# What AI Toolkit reads from each gated training base; a name ending with '/' is a folder.
TRAINING_BASES = {
    'krea/Krea-2-Raw': ('raw.safetensors',),
    'krea/Krea-2-Turbo': ('turbo.safetensors',),
    'black-forest-labs/FLUX.2-klein-base-9B': ('flux-2-klein-base-9b.safetensors',),
    'black-forest-labs/FLUX.1-dev': ('model_index.json', 'scheduler/', 'text_encoder/', 'text_encoder_2/',
                                     'tokenizer/', 'tokenizer_2/', 'transformer/', 'vae/'),
}
BASE_LABELS = {'krea/Krea-2-Raw': 'the Krea 2 training base', 'krea/Krea-2-Turbo': 'the Krea 2 Turbo training base',
               'black-forest-labs/FLUX.2-klein-base-9B': 'the FLUX.2 Klein 9B training base',
               'black-forest-labs/FLUX.1-dev': 'the FLUX.1-dev training base'}
RECORD = 'hf-bases.json'         # repo -> {'commit', 'wanted', 'files'}: what was placed, in this LDS's data
NOT_ANSWERED = ('LDS on the computer that rented this machine did not answer in time. Start LDS there '
                '(it keeps your Hugging Face token) and keep it open, then try again.')

_lock = threading.Lock()
_jobs = {}                      # id -> job; a link is a temporary credential: memory only
_fetches = {}                   # repo -> where its fetch into the cache stands


def request(url, inline=False):
    """Queue a gated file (or a repository listing) for the computer; the same one already
    waiting comes back as is. ``inline``: a small file kept in git may come as its content."""
    kind = 'listing' if hf_link.is_listing(url) else 'file'
    if kind == 'file':
        hf_link.parse(url)
    with _lock:
        for job in _jobs.values():
            if job['url'] == url and job['state'] == 'waiting':
                return job
        job = {'id': secrets.token_hex(4), 'url': url, 'kind': kind, 'inline': bool(inline), 'state': 'waiting',
               'message': '', 'result': None, 'event': threading.Event()}
        _jobs[job['id']] = job
        return job


def pending():
    """What waits for the computer. Asking is how the computer says it is running."""
    cloud_models.mark_computer()
    with _lock:
        return [{'id': job['id'], 'url': job['url'], 'inline': job['inline']}
                for job in _jobs.values() if job['state'] == 'waiting']


def _clean(job, result):
    if not isinstance(result, dict):
        raise hf_link.HfError('The computer sent nothing usable.')
    if job['kind'] == 'listing':
        files = [f for f in result.get('files') or [] if isinstance(f, dict) and isinstance(f.get('path'), str)]
        if not str(result.get('commit') or '') or not files:
            raise hf_link.HfError('The computer sent an empty listing.')
        return {'commit': str(result['commit']), 'files': [
            {'path': f['path'], 'size': f.get('size') if isinstance(f.get('size'), int) else None,
             'sha256': str(f.get('sha256') or '') or None} for f in files]}
    size = result.get('bytes')
    clean = {'sha256': str(result.get('sha256') or '') or None, 'commit': str(result.get('commit') or '') or None,
             'bytes': size if isinstance(size, int) and not isinstance(size, bool) and size >= 0 else None,
             'expires_at': result.get('expires_at')}
    if job['inline'] and isinstance(result.get('content'), str):
        return {**clean, 'content': result['content']}
    if not str(result.get('url') or '').startswith('https://'):
        raise hf_link.HfError('The computer sent no usable download link.')
    return {**clean, 'url': result['url']}


def resolved(job_id, result):
    """The computer's answer: a temporary link (or a small file's content), or a listing."""
    with _lock:
        job = _jobs.get(str(job_id or ''))
        if job is None:
            raise hf_link.HfError('This download is no longer waiting.', 404)
        clean = _clean(job, result)
        if job['state'] == 'waiting':
            job.update(state='ready', result=clean)
            job['event'].set()


def failed(job_id, message):
    with _lock:
        job = _jobs.get(str(job_id or ''))
        if job is not None and job['state'] == 'waiting':
            job.update(state='failed', message=str(message or 'Hugging Face could not be read.')[:300])
            job['event'].set()


def signed(url, wait=WAIT, inline=False):
    """The computer's answer for a file or a listing (see ``resolved``). Raises RuntimeError
    with a message for the person when it refused or did not answer in time."""
    job = request(url, inline=inline)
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


def _records():
    try:
        data = json.loads((journal.folder() / RECORD).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _record(repo, entry):
    with _lock:
        data = _records()
        data[repo] = entry
        path = journal.folder() / RECORD
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(data, indent=1), encoding='utf-8')
        os.replace(tmp, path)


def _commit(cache, repo):
    try:
        return (_storage(cache, repo) / 'refs' / 'main').read_text(encoding='utf-8').strip()
    except OSError:
        return ''


def cached(cache, repo, wanted):
    """Whether every file LDS placed for ``wanted`` is in the snapshot refs/main names."""
    commit, entry = _commit(cache, repo), _records().get(repo) or {}
    if not commit or entry.get('commit') != commit or list(entry.get('wanted') or []) != list(wanted):
        return False
    snapshot = _storage(cache, repo) / 'snapshots' / commit
    return bool(entry.get('files')) and all((snapshot / path).exists() for path in entry['files'])


def select(files, wanted):
    """The listed files AI Toolkit reads: each named file, and everything in each named folder."""
    chosen = [f for f in files if any(f['path'] == w or (w.endswith('/') and f['path'].startswith(w)) for w in wanted)]
    for w in wanted:
        if not any(f['path'] == w or (w.endswith('/') and f['path'].startswith(w)) for f in chosen):
            raise ValueError(f'The Hugging Face repository no longer has {w}.')
    return chosen


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _blob(storage, item, got, progress):
    """The file's blob (blobs/<sha256>), downloaded from the temporary link or written from its
    content, checked against the SHA-256 the listing gives. An existing blob is reused."""
    blobs = storage / 'blobs'
    blobs.mkdir(parents=True, exist_ok=True)
    if got.get('content') is not None:
        data = base64.b64decode(got['content'])
        sha = hashlib.sha256(data).hexdigest()
        if item.get('sha256') and sha != item['sha256']:
            raise ValueError(f'{item["path"]} does not match the SHA-256 Hugging Face publishes.')
        blob = blobs / sha
        if not blob.is_file():
            part = blob.with_name(blob.name + '.incomplete')
            part.write_bytes(data)
            os.replace(part, blob)
        return blob
    sha = item.get('sha256') or got.get('sha256')
    if not sha:
        raise ValueError(f'Hugging Face did not give the SHA-256 of {item["path"]}, so LDS cannot check it.')
    blob = blobs / sha
    if blob.is_file():
        return blob
    part = blob.with_name(blob.name + '.incomplete')
    try:
        with requests.get(got['url'], stream=True, timeout=TIMEOUT, headers={'Accept-Encoding': 'identity'}) as response:
            response.raise_for_status()
            model_download.stream_model(response, got['url'], str(part), headers={}, timeout=TIMEOUT,
                                        progress=progress, log=lambda _line: None)
        expected = item.get('size') or got.get('bytes')
        if expected and os.path.getsize(part) != expected:
            raise ValueError(f'The download of {item["path"]} stopped before the end.')
        if _sha256(part) != sha:
            raise ValueError(f'{item["path"]} does not match the SHA-256 Hugging Face publishes.')
        os.replace(part, blob)
    finally:
        if part.exists():
            part.unlink()
    return blob


def _point(storage, commit, path, blob):
    pointer = storage / 'snapshots' / commit / path
    pointer.parent.mkdir(parents=True, exist_ok=True)
    if pointer.is_symlink() or pointer.exists():
        pointer.unlink()
    try:
        os.symlink(os.path.relpath(blob, pointer.parent), pointer)
    except OSError:
        os.link(blob, pointer)


def place(cache, repo, wanted, progress=lambda done, total: None, ask=None):
    """Put the files of ``wanted`` in the cache, all at the commit the listing names: listing,
    then each file through the computer (blobs already here are reused), then refs/main last."""
    ask = ask or signed
    storage = _storage(cache, repo)
    listing = ask(f'https://{hf_link.HOST}/api/models/{repo}/revision/main')
    commit, items = listing['commit'], select(listing['files'], wanted)
    missing = [item for item in items if not (item.get('sha256') and (storage / 'blobs' / item['sha256']).is_file())]
    total = sum(item.get('size') or 0 for item in missing)
    done = 0
    for item in items:
        here = storage / 'blobs' / item['sha256'] if item.get('sha256') else None
        if here is not None and here.is_file():
            _point(storage, commit, item['path'], here)
            continue
        got = ask(f'https://{hf_link.HOST}/{repo}/resolve/{commit}/{item["path"]}', inline=True)
        blob = _blob(storage, item, got, lambda now, _total, base=done: progress(base + now, total))
        _point(storage, commit, item['path'], blob)
        done += item.get('size') or 0
        progress(done, total)
    _record(repo, {'commit': commit, 'wanted': list(wanted), 'files': [item['path'] for item in items]})
    refs = storage / 'refs' / 'main'
    refs.parent.mkdir(parents=True, exist_ok=True)
    refs.write_text(commit, encoding='utf-8')
    return storage / 'snapshots' / commit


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


def _hub_commit(repo):
    """The commit the Hub's main branch names now (public metadata, no token), or '' when unknown.
    diffusers loads a sharded model at that commit: a snapshot of an older one is not found."""
    try:
        response = requests.get(f'https://{hf_link.HOST}/api/models/{repo}/revision/main', timeout=10)
        return str(response.json().get('sha') or '') if response.status_code == 200 else ''
    except (requests.RequestException, ValueError, AttributeError):
        return ''


def _fetch(cache, repo, wanted):
    state = _fetches[repo]
    try:
        state.update(state='downloading')
        place(cache, repo, wanted, progress=lambda done, total: state.update(done=done, total=total))
        state.update(state='done')
    except (RuntimeError, ValueError, OSError, requests.RequestException) as exc:
        message = str(exc) if isinstance(exc, (RuntimeError, ValueError)) else 'The download was interrupted.'
        state.update(state='failed', message=message)


def fetch(cache, repo, wanted):
    """Start fetching the base into the cache in the background (once at a time); where it stands.
    A failed fetch is reported once, at the next call, as it is: starting a new one at once would
    replace the reason before the person read it. The call after that tries again."""
    with _lock:
        state = _fetches.get(repo)
        if state is not None and state['state'] == 'failed' and not state.get('reported'):
            state['reported'] = True
            return dict(state)
        if state is None or state['state'] in ('failed', 'done'):
            state = _fetches[repo] = {'state': 'waiting', 'done': 0, 'total': 0, 'message': ''}
            threading.Thread(target=_fetch, args=(cache, repo, wanted), daemon=True, name='lds-cloud-hf').start()
        return dict(state)


def training_message(state, repo):
    base = BASE_LABELS.get(repo, 'the training base')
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
    gated base AI Toolkit reads must already be in its cache, at the commit the Hub names. When it
    is not, LDS fetches it through the computer in the background and refuses the start with where
    that stands."""
    if not capabilities.cloud_machine() or _has_token():
        return
    from .. import lora_training as lt
    repo = lt.official_base_repo(ds, family, variant)
    wanted = TRAINING_BASES.get(repo)
    if not wanted:
        return
    cache = lt._hf_hub_cache()
    if cached(cache, repo, wanted) and _hub_commit(repo) in ('', _commit(cache, repo)):
        return
    raise ValueError(training_message(fetch(cache, repo, wanted), repo))
