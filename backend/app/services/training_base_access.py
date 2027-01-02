"""Check access to an uncached official Krea training checkpoint before a local run."""
from pathlib import Path
import re

from dotenv import dotenv_values
import requests

from ..operation_errors import TrainingRefusal
from ..timeout_settings import network_timeout
from .hf_link import HOST


def _enabled(value):
    return (value or '').strip().upper() in {'1', 'TRUE', 'YES', 'ON'}


def _cached(cache, repo, filename):
    # AI Toolkit can have populated this cache independently of LDS Cloud.
    root = cache / ('models--' + repo.replace('/', '--'))
    try:
        commit = (root / 'refs' / 'main').read_text(encoding='utf-8').strip()
        if not re.fullmatch('[a-fA-F0-9]{40}', commit):
            return False
        checkpoint = root / 'snapshots' / commit / filename
        return checkpoint.is_file() and checkpoint.stat().st_size > 0
    except (OSError, UnicodeError):
        return False


def _token(env, toolkit):
    # Krea passes HF_TOKEN explicitly to hf_hub_download. Only CLI credentials
    # and the legacy alias depend on Hugging Face's implicit token lookup.
    if not env.get('HF_TOKEN') and _enabled(env.get('HF_HUB_DISABLE_IMPLICIT_TOKEN')):
        return ''
    token = env.get('HF_TOKEN') or env.get('HUGGING_FACE_HUB_TOKEN')
    if not token:
        path = env.get('HF_TOKEN_PATH') or Path(env['HF_HOME']) / 'token'
        try:
            token = (toolkit / Path(path).expanduser()).read_text(encoding='utf-8')
        except FileNotFoundError:
            return ''
    token = token.strip()
    # Do not forward arbitrary file contents or unexpanded dotenv references.
    return token if re.fullmatch(r'hf_[a-zA-Z0-9_-]+', token) else None


def _status(url, token):
    headers = {'Authorization': f'Bearer {token}'} if token else {}
    with requests.head(url, headers=headers, allow_redirects=False, timeout=network_timeout(5)) as response:
        return response.status_code


def require_krea_access(repo, *, env, toolkit):
    """Only a 401/403 on the actual weight is conclusive. Metadata can be public."""
    from .lds_cloud.hf import TRAINING_BASES

    if not repo.startswith('krea/') or repo not in TRAINING_BASES:
        return
    filename, = TRAINING_BASES[repo]
    endpoint = f'https://{HOST}'
    try:
        # run.py loads its own .env without overwriting the child environment.
        env = {**dotenv_values(toolkit / '.env', interpolate=False), **env}
        if ((env.get('HF_ENDPOINT') or endpoint).rstrip('/') != endpoint
                or _enabled(env.get('HF_HUB_OFFLINE')) or _enabled(env.get('TRANSFORMERS_OFFLINE'))):
            return
        cache = (env.get('HF_HUB_CACHE') or env.get('HUGGINGFACE_HUB_CACHE')
                 or Path(env['HF_HOME']) / 'hub')
        if _cached(toolkit / Path(cache).expanduser(), repo, filename):
            return
        token = _token(env, toolkit)
        if token is None:
            return
        page = f'{endpoint}/{repo}'
        status = _status(f'{page}/resolve/main/{filename}', token)
    except (OSError, UnicodeError, requests.RequestException):
        # An unreadable login or an outage cannot establish an access refusal.
        return
    if status not in (401, 403):
        return
    if not token:
        remedy = 'Save a Hugging Face read token in Settings → Local tools.'
    elif status == 401:
        remedy = 'Check or replace the Hugging Face read token in Settings → Local tools.'
    else:
        remedy = 'Check that your token in Settings → Local tools allows reading this gated model.'
    raise TrainingRefusal(
        f'Hugging Face refused {repo} (HTTP {status}). {remedy} '
        f'Open {page} with the same account, accept the licence and retry once access is granted.',
        'training_model_access_denied')
