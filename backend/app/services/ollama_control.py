"""Start the local Ollama server on demand — powers the Settings / Setup
"Start Ollama" button.

Whether Ollama is INSTALLED (binary on disk, server up or not) is detected
passively in capabilities (`_ollama_binary` / `probe_ollama_installed`). This
module owns the one thing that mutates the machine: LAUNCHING the server. It
spawns a DETACHED ``ollama serve`` that outlives this app (and an app restart),
then polls the configured URL until it answers (or a timeout), and reports
``{ok, reachable, ...}``.

GUARD-RAIL: nothing here may run from a passive probe. It is only ever reached
through an explicit user click on the Start button (POST /api/ollama/start), so
the app can never silently spawn a server behind the user's back.
"""
from __future__ import annotations
from ..timeout_settings import network_timeout, processing_timeout

import json
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import time
from urllib.parse import urlparse

import requests

from .. import capabilities
from .. import config as cfg

logger = logging.getLogger(__name__)

_DEFAULT_URL = 'http://127.0.0.1:11434'
# How long to wait for a freshly-spawned server to answer before giving up. A
# cold ``ollama serve`` binds its port in well under this; the ceiling only bites
# a genuinely stuck launch (→ structured error + the stderr tail).
_READY_TIMEOUT = 15.0
_POLL_INTERVAL = 0.5
_STDERR_TAIL = 2000     # chars of the launch log surfaced on failure


def _url() -> str:
    return (cfg.get('ollama.url') or _DEFAULT_URL).rstrip('/')


def _reachable(url) -> bool:
    """Does a server answer at `url`? Goes through capabilities._http_ok so the
    suite patches one seam and the real network is never hit in tests."""
    return capabilities._http_ok(f'{url}/api/tags')


def _spawn_detached(binary: str):
    """Spawn ``ollama serve`` fully DETACHED so it survives this app. stdout+stderr
    go to a temp FILE, never a PIPE: a chatty server would eventually fill an
    undrained pipe buffer and stall — the file avoids that AND lets us read the
    tail if the launch dies early. Returns the Popen; its ``stderr_path``
    attribute points at the log file."""
    log = tempfile.NamedTemporaryFile(prefix='lds_ollama_', suffix='.log', delete=False)
    kwargs = dict(stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                  close_fds=True)
    if os.name == 'nt':
        # DETACHED_PROCESS (0x8): no console, not tied to ours.
        # CREATE_NEW_PROCESS_GROUP (0x200): our termination / Ctrl-C can't cascade.
        # CREATE_NO_WINDOW (0x8000000): belt-and-braces, no console window flashes.
        kwargs['creationflags'] = 0x00000008 | 0x00000200 | 0x08000000
    else:
        kwargs['start_new_session'] = True     # POSIX: own session, survives us
    proc = subprocess.Popen([binary, 'serve'], **kwargs)
    log.close()          # parent lets go; the child keeps the fd it inherited
    proc.stderr_path = log.name
    return proc


def _stderr_tail(proc) -> str:
    path = getattr(proc, 'stderr_path', None)
    if not path:
        return ''
    try:
        with open(path, encoding='utf-8', errors='replace') as fh:
            return fh.read()[-_STDERR_TAIL:].strip()
    except OSError:
        return ''


def start_ollama(*, wait_timeout: float = _READY_TIMEOUT,
                 poll_interval: float = _POLL_INTERVAL) -> dict:
    """Idempotently bring the local Ollama server up. Returns:
      already up           -> {ok:True,  reachable:True, already_running:True}
      started & answered   -> {ok:True,  reachable:True}
      not installed        -> {ok:False, reachable:False, error:...}
      launch failed        -> {ok:False, reachable:False, error:...}
      spawned, never ready -> {ok:False, reachable:False, error:..., stderr:...}
    Never raises."""
    url = _url()
    # Idempotent no-op: a running server must never be double-spawned.
    if _reachable(url):
        return {'ok': True, 'reachable': True, 'already_running': True}

    binary = capabilities._ollama_binary()
    if not binary:
        return {'ok': False, 'reachable': False,
                'error': 'Ollama is not installed (no binary on PATH or in the default '
                         'install location). Open Settings, Local tools to install the Ollama runtime.'}
    try:
        proc = _spawn_detached(binary)
    except OSError as e:
        logger.warning('ollama start: launch failed: %s', e)
        return {'ok': False, 'reachable': False, 'error': f'could not launch Ollama: {e}'}

    wait_timeout = processing_timeout(wait_timeout)
    deadline = time.monotonic() + wait_timeout
    while time.monotonic() < deadline:
        if _reachable(url):
            return {'ok': True, 'reachable': True}
        if proc.poll() is not None:
            # Exited before answering (port already bound by a broken instance,
            # missing runner, etc.) -> stop waiting and surface why.
            break
        time.sleep(poll_interval)

    # Final check closes the race between the last sleep and the deadline.
    if _reachable(url):
        return {'ok': True, 'reachable': True}
    out = {'ok': False, 'reachable': False,
           'error': f'Ollama did not become reachable within {int(wait_timeout)}s.'}
    tail = _stderr_tail(proc)
    if tail:
        out['stderr'] = tail
    return out


def _is_loopback_url(url: str) -> bool:
    host = (urlparse(url).hostname or '').lower()
    return host == 'localhost' or host == '::1' or host.startswith('127.')


# What a pull of the default vision model downloads, read from its registry
# manifest on 2026-12-12 (the sum of its layers). Known here so Setup and the
# Caption button can announce the size without a capability probe going online.
KNOWN_MODEL_BYTES = {'huihui_ai/qwen3-vl-abliterated:8b-instruct': 6_140_410_718}
_REGISTRY = 'https://registry.ollama.ai'
_PULL_MARGIN_BYTES = 512 * 1024 ** 2   # partial blobs and the manifest besides
_bytes_cache: dict = {}


def _registry_manifest_bytes(model: str):
    """Bytes of `model` per Ollama's public registry manifest, or None.

    Only plain registry references (`name[:tag]`, `ns/name[:tag]`): a reference
    naming another host is never queried. One small JSON read, never the model."""
    ref = model.strip()
    repo, sep, tag = ref.rpartition(':')
    if not sep or '/' in tag:
        repo, tag = ref, 'latest'
    parts = [p for p in repo.split('/') if p]
    if not parts or len(parts) > 2 or '.' in parts[0] or ':' in parts[0]:
        return None
    if len(parts) == 1:
        parts.insert(0, 'library')
    try:
        resp = requests.get(f'{_REGISTRY}/v2/{parts[0]}/{parts[1]}/manifests/{tag or "latest"}',
                            headers={'Accept': 'application/vnd.docker.distribution.manifest.v2+json'},
                            timeout=network_timeout((5, 10)))
        if resp.status_code != 200:
            return None
        body = resp.json()
        layers = list(body.get('layers') or []) + [body.get('config') or {}]
        total = sum(int(layer.get('size') or 0) for layer in layers if isinstance(layer, dict))
        return total or None
    except (requests.RequestException, ValueError, TypeError, AttributeError):
        return None


def model_download_bytes(model: str, *, fetch: bool = False):
    """Bytes a pull of `model` downloads, or None when unknown.

    Network-free unless `fetch`: the known default, else what an earlier fetch
    learned. `fetch` allows one registry read, made only by the pull itself."""
    model = (model or '').strip()
    if not model:
        return None
    if model in KNOWN_MODEL_BYTES:
        return KNOWN_MODEL_BYTES[model]
    if model not in _bytes_cache and fetch:
        _bytes_cache[model] = _registry_manifest_bytes(model)
    return _bytes_cache.get(model)


def models_dir() -> Path:
    """Where a LOCAL Ollama keeps its models: OLLAMA_MODELS, else ~/.ollama/models."""
    raw = (os.environ.get('OLLAMA_MODELS') or '').strip()
    return Path(raw) if raw else Path.home() / '.ollama' / 'models'


def _gb(value: int) -> str:
    return f'{value / 1e9:.1f} GB'


def pull_space_problem(model: str, *, fetch: bool = False) -> str:
    """'' when a pull of `model` fits where Ollama stores models, else why not.

    Judged only for a local server whose size is known; anything else is left to
    the pull, which reports a full disk itself."""
    if not _is_loopback_url(_url()):
        return ''
    need = model_download_bytes(model, fetch=fetch)
    if not need:
        return ''
    probe = models_dir()
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    try:
        free = shutil.disk_usage(probe).free
    except OSError:
        return ''
    if free >= need + _PULL_MARGIN_BYTES:
        return ''
    return (f'Not enough disk space to download {model}: it needs about {_gb(need)} and '
            f'{_gb(free)} is free on {probe.anchor or probe} where Ollama keeps its '
            'models. Free some space, then try again.')


def model_not_pulled_sentence(model: str) -> str:
    """Ollama answers but does not have `model`: say so, and where LDS downloads it.

    Setup ▸ Ollama pulls the model chosen in Settings, so it is named only when
    that is the model missing; a per-pass choice is fixed where it was made.
    """
    from .vision_ollama import get_vision_model
    if not model:
        return ('No Ollama vision model is chosen yet. Pick one in Settings ▸ Local '
                'tools, download it in Setup ▸ Ollama, then try again.')
    if model == get_vision_model():
        return (f'Ollama is running, but its vision model {model} is not downloaded '
                'yet. Download it in one click in Setup ▸ Ollama, then try again.')
    return (f'Ollama is running, but {model}, the vision model chosen in the caption '
            'options, is not downloaded yet. Choose a model you already have there, '
            'or download this one, then try again.')


def pull_fix(model: str):
    """'pull_model' when Setup's one-click pull fetches exactly `model`, else None.

    That pull takes the model chosen in Settings and nothing else, so a model
    named only for one pass is left to the caption options that named it."""
    from .vision_ollama import get_vision_model
    configured = (cfg.get('ollama.vision_model') or '').strip()
    return 'pull_model' if model and model == configured == get_vision_model() else None


def ensure_captioning_ready(model: str | None = None) -> dict:
    """Start a stopped local Ollama on demand and verify the effective model.

    A remote configured URL is never replaced by a local process. The caller is an
    explicit caption action, not a passive capability probe. ``model=None`` keeps
    the historical behavior and verifies the globally configured vision model.
    A failure carries ``cause`` (operation_errors.LocalLlmUnavailable.CAUSES):
    ``missing`` no Ollama on this machine, ``stopped`` it could not be reached or
    started, ``model_missing`` the vision model is not pulled.
    """
    url = _url()
    if not _reachable(url):
        if not _is_loopback_url(url):
            # Docker's companion or host Ollama, a server on another machine: LDS
            # only ever starts an Ollama on this one, so say where to act.
            return {'ok': False, 'reachable': False, 'cause': 'stopped',
                    'error': f'Remote Ollama server is unreachable: {url}. LDS only '
                             'starts an Ollama on this machine — start it where it runs '
                             '(or check its address in Setup ▸ Ollama), then try again.'}
        started = start_ollama()
        if not started.get('ok') or not started.get('reachable'):
            if not capabilities._ollama_binary():
                if capabilities.probe_ollama_installed().get('runtime_installable'):
                    return {'ok': False, 'reachable': False, 'cause': 'missing',
                            'fix': 'install_ollama',
                            'error': 'Ollama is not installed on this machine. Install it in '
                                     'one click with "Install Ollama from LDS", then try again.'}
                return {'ok': False, 'reachable': False, 'cause': 'missing',
                        'error': 'Ollama is not installed, and LDS cannot install it on this '
                                 'system. Install it the official way from '
                                 'https://ollama.com/download, then try again.'}
            why = (started.get('error') or 'it did not answer').rstrip('.')
            return {'ok': False, 'reachable': False, 'cause': 'stopped',
                    'error': f'Ollama is installed, but LDS could not start it ({why}). '
                             'Open the Ollama app (or run "ollama serve"), then try '
                             'again.'}
    probe_kwargs = {'reachable': True}
    if model is not None:
        probe_kwargs['model'] = model
    model_status = capabilities.probe_ollama_model(**probe_kwargs)
    if not model_status.get('ok'):
        wanted = (cfg.get('ollama.vision_model') or '') if model is None else model
        return {'ok': False, 'reachable': True, 'cause': 'model_missing',
                'fix': pull_fix(wanted),
                'error': model_not_pulled_sentence(wanted)}
    return {'ok': True, 'reachable': True, 'model_ready': True}


# --- Installed-model listing + parametrized pull -----------------------------
# The Captions ⚙️ Options popover lets a user pick which pulled Ollama model captions
# a dataset, and pull a new one they name. A pull takes an ARBITRARY model name, so it
# lives here (an Ollama action) rather than in setup_installer, whose fixed catalog
# deliberately takes no client-supplied arguments. The name is validated to Ollama's
# own reference charset (never shelled out — it's a JSON field to the local server).
_MODEL_REF_RE = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}')
_MODEL_REF_ERROR = (
    'Enter a valid Ollama model name (e.g. '
    'huihui_ai/qwen3-vl-abliterated:8b-instruct).')


def normalize_ollama_model_ref(value, *, allow_empty: bool = False) -> str:
    """Return one validated Ollama model reference.

    Surrounding horizontal whitespace is normalized for compatibility with the
    existing picker, but line breaks are always rejected before stripping. The
    reference itself is ASCII-only and at most 200 characters. Non-string values
    are never coerced: API callers must send ``""`` explicitly for the global
    default.
    """
    if not isinstance(value, str):
        raise ValueError('ollama_model must be a string')
    if '\r' in value or '\n' in value:
        raise ValueError('invalid ollama_model: line breaks are not allowed')
    # Normalize only horizontal ASCII padding. Other Unicode/control whitespace
    # remains in the candidate and is rejected by the ASCII fullmatch below.
    model = value.strip(' \t')
    if not model:
        if allow_empty:
            return ''
        raise ValueError('invalid ollama_model: a model name is required')
    if _MODEL_REF_RE.fullmatch(model) is None:
        raise ValueError(
            'invalid ollama_model: use 1-200 letters, digits, ".", "_", ":", "/", or "-"')
    return model

# One pull at a time, tracked so the popover can poll {state, model, progress, log, error}.
_pull_lock = threading.Lock()
_pull = None            # None = never run this process
_PULL_LOG_TAIL = 40     # status lines kept for the UI


def list_models(*, url: str | None = None) -> dict:
    """Installed Ollama models for the model picker. {ok, reachable, models:[...]}.
    Never raises; an unreachable server returns reachable=False and an empty list."""
    url = _url() if url is None else url
    if not _reachable(url):
        return {'ok': False, 'reachable': False, 'models': []}
    return {'ok': True, 'reachable': True, 'models': capabilities._ollama_tags(url)}


def _pull_snapshot() -> dict:
    if _pull is None:
        return {'state': 'idle', 'model': '', 'progress': None, 'log': [], 'error': None}
    return {'state': _pull['state'], 'model': _pull['model'],
            'progress': _pull['progress'], 'log': list(_pull['log']),
            'error': _pull['error']}


def pull_status() -> dict:
    with _pull_lock:
        return _pull_snapshot()


def _run_pull(model: str):
    url = _url()
    try:
        # (connect, read). The read budget is per CHUNK, not per download: a pull
        # streams progress lines continuously, so 300s of total silence means the
        # daemon died mid-transfer — with no read timeout at all that thread, and
        # the pull state it owns, hung until the app was restarted.
        resp = requests.post(f'{url}/api/pull', json={'name': model, 'stream': True},
                             stream=True, timeout=network_timeout((10, 300)))
        if resp.status_code >= 400:
            _finish_pull('error', error=f'Ollama rejected the pull (HTTP {resp.status_code})')
            return
        for line in resp.iter_lines():
            if not line:
                continue
            try:
                obj = json.loads(line.decode('utf-8', 'replace'))
            except (ValueError, TypeError):
                continue
            if obj.get('error'):
                _finish_pull('error', error=str(obj['error']))
                return
            status = str(obj.get('status') or '').strip()
            total, done = obj.get('total'), obj.get('completed')
            pct = int(done * 100 / total) if total and done is not None else None
            with _pull_lock:
                if _pull is not None:
                    _pull['progress'] = pct
                    if status and (not _pull['log'] or _pull['log'][-1] != status):
                        _pull['log'].append(status)
                        del _pull['log'][:-_PULL_LOG_TAIL]
        _finish_pull('success')
    except requests.RequestException as e:
        _finish_pull('error', error=f'network error: {e}')


def _finish_pull(state: str, error: str | None = None):
    with _pull_lock:
        if _pull is not None:
            _pull['state'] = state
            _pull['error'] = error
            if state == 'success':
                _pull['progress'] = 100
    # A finished pull adds/updates a model → the cached capability probe must re-check.
    if state == 'success':
        try:
            capabilities.clear_import_cache()
        except Exception:  # noqa: BLE001 - never fail a successful pull on a cache miss
            logger.debug('clear_import_cache after ollama pull failed', exc_info=True)


def start_pull(model: str) -> dict:
    """Start pulling an Ollama model by name (background). Returns the pull status.
    A blank/invalid name is rejected. A pull already running for the same model is
    idempotent; a different model is refused so callers cannot accidentally select
    the model from an unrelated pull. Requires a reachable server."""
    global _pull
    try:
        model = normalize_ollama_model_ref(model)
    except ValueError:
        return {**_pull_snapshot(), 'ok': False,
                'error': _MODEL_REF_ERROR}
    if not _reachable(_url()):
        return {**_pull_snapshot(), 'ok': False,
                'error': 'Ollama is not reachable — start it first.'}
    with _pull_lock:
        if _pull is not None and _pull['state'] == 'running':
            active = _pull_snapshot()
            if active['model'] == model:
                return {'ok': True, 'already_running': True, **active}
            return {
                'ok': False,
                'already_running': True,
                **active,
                'error': (
                    f'Ollama is already pulling "{active["model"]}". '
                    f'Wait for it to finish before pulling "{model}".'
                ),
            }
        _pull = {'state': 'running', 'model': model, 'progress': None,
                 'log': [], 'error': None}
    threading.Thread(target=_run_pull, args=(model,), daemon=True).start()
    with _pull_lock:
        return {'ok': True, **_pull_snapshot()}
