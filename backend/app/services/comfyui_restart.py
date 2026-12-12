"""Restart ComfyUI on a machine LDS Cloud rented.

ComfyUI registers custom nodes only when it starts, so a node pack LDS just
installed stays unloaded until ComfyUI restarts. On a rented machine (vast.ai's
ComfyUI image) ComfyUI is a program the image runs under supervisor: LDS's own
launcher, made for the Windows portable, does not apply, and the user has no
terminal there. The image offers two ways, tried in this order:

* ComfyUI-Manager's reboot endpoint, which the image ships (V3.44 takes
  ``POST /api/manager/reboot`` with a JSON body; older Managers answer a GET).
  Measured on a rented machine on 2026-12-12: ComfyUI back in 16.3 s with the
  newly installed nodes loaded.
* supervisor itself (``supervisorctl restart <the ComfyUI program>``), for an
  image without the Manager.

A restart never interrupts work: it waits until no Setup action runs, ComfyUI's
queue is empty and LDS has no ComfyUI job, then restarts once for everything
installed meanwhile. Elsewhere (a local install) nothing here runs: the user
restarts the ComfyUI they started.
"""
from __future__ import annotations

import logging
import shutil
import subprocess
import threading
import time

import requests

from .. import config as cfg
from ..timeout_settings import network_timeout

logger = logging.getLogger(__name__)

_POLL_SECONDS = 5.0           # how often an idle check is repeated
_MAX_WAIT_SECONDS = 2 * 3600  # a restart nobody could do in two hours is given up
_DOWN_SECONDS = 30            # the Manager's reboot takes ComfyUI down within this
_UP_SECONDS = 240             # ComfyUI answers again within this after a restart

_lock = threading.Lock()
_state = {'pending': None, 'phase': 'idle', 'last': None, 'worker': False}


def available() -> bool:
    """True on a machine LDS Cloud rented, where LDS restarts ComfyUI itself."""
    from .. import capabilities
    return capabilities.cloud_machine()


def status() -> dict:
    with _lock:
        last = dict(_state['last']) if _state['last'] else None
        return {'available': available(), 'phase': _state['phase'],
                'pending': _state['pending'] is not None, 'last': last}


def _node_pack_classes(action):
    """(is a node pack, the classes it provides or None when unknown)."""
    from .. import setup_installer
    spec = setup_installer.plugin_action_spec(action) or {}
    pack = spec.get('node_pack')
    if pack:
        return True, set(pack.get('classes') or ()) or None
    if action in setup_installer._ALL_NODE_PACKS:
        from .comfyui_node_recipes import CORE_RECIPES
        recipe = CORE_RECIPES.get(action)
        return True, set(recipe.expected_classes) if recipe else None
    return False, None


def after_node_install(action):
    """Called by Setup after an action succeeded. On an LDS Cloud machine, a node
    pack asks for one restart and the sentence for the run's log is returned;
    anywhere else, or for another action, None."""
    is_pack, classes = _node_pack_classes(action)
    if not is_pack or not available():
        return None
    request(f'node pack {action}', classes)
    return ('On this LDS Cloud machine, LDS restarts ComfyUI itself to load the nodes, '
            'as soon as Setup has finished and ComfyUI has no work.')


def request(reason, classes=None) -> dict:
    """Ask for one restart once everything is idle. `classes` are the node
    classes the restart should load (None: unknown, always restart)."""
    with _lock:
        pending = _state['pending']
        if pending is None:
            pending = _state['pending'] = {'since': time.time(), 'reasons': [], 'classes': set()}
        pending['reasons'].append(str(reason))
        if classes is None:
            pending['classes'] = None
        elif pending['classes'] is not None:
            pending['classes'].update(classes)
        if _state['phase'] == 'idle':
            _state['phase'] = 'waiting'
        if not _state['worker']:
            _state['worker'] = True
            threading.Thread(target=_worker, daemon=True, name='lds-comfyui-restart').start()
    logger.info('ComfyUI restart requested (%s)', reason)
    return status()


def _setup_busy() -> bool:
    from .. import setup_installer
    with setup_installer._lock:
        return any((run or {}).get('state') in ('running', 'queued')
                   for run in setup_installer._runs.values())


def _comfy_queue_busy(api) -> bool:
    try:
        response = requests.get(f'{api}/queue', timeout=network_timeout((3, 5)), allow_redirects=False)
        data = response.json() if response.status_code == 200 else {}
    except (requests.RequestException, ValueError):
        return False   # an unreachable ComfyUI has nothing to interrupt
    return bool(data.get('queue_running') or data.get('queue_pending'))


def _lds_comfy_work() -> bool:
    from ..job_queue import queue_manager
    app = getattr(queue_manager, '_app', None)
    if app is None:
        return False
    with app.app_context():
        return queue_manager.has_comfyui_work()


def _busy(api) -> bool:
    try:
        return _setup_busy() or _comfy_queue_busy(api) or _lds_comfy_work()
    except Exception:   # noqa: BLE001 — unknown is busy: never restart under work
        logger.debug('ComfyUI restart: idle check failed', exc_info=True)
        return True


def _needed(classes) -> bool:
    """False only when ComfyUI already exposes every class the restart was for."""
    if not classes:
        return True
    from ..utils.comfyui import clear_model_caches, fetch_object_info_classes
    clear_model_caches()
    present = fetch_object_info_classes()
    return present is None or not set(classes) <= set(present)


def _worker():
    started = time.time()
    try:
        while True:
            api = str(cfg.get('comfyui.api_url') or '').rstrip('/')
            with _lock:
                if _state['pending'] is None:
                    return
            if time.time() - started > _MAX_WAIT_SECONDS:
                with _lock:
                    _state['pending'] = None
                    _state['last'] = {'ok': False, 'at': time.time(),
                                      'error': 'ComfyUI never became idle; it was not restarted.'}
                logger.warning('ComfyUI restart given up: never idle for two hours')
                return
            time.sleep(_POLL_SECONDS)
            if _busy(api):
                continue
            with _lock:
                pending, _state['pending'] = _state['pending'], None
                _state['phase'] = 'restarting'
            if not _needed(pending['classes']):
                logger.info('ComfyUI restart skipped: the nodes are already loaded')
                result = {'ok': True, 'method': None, 'seconds': 0, 'skipped': True}
            else:
                result = restart_now(api)
            with _lock:
                _state['last'] = {**result, 'at': time.time()}
                _state['phase'] = 'waiting' if _state['pending'] is not None else 'idle'
    finally:
        with _lock:
            if _state['pending'] is not None:
                threading.Thread(target=_worker, daemon=True, name='lds-comfyui-restart').start()
            else:
                _state['worker'] = False
                _state['phase'] = 'idle'


def _answers(api) -> bool:
    try:
        return requests.get(f'{api}/system_stats', timeout=network_timeout((2, 5)),
                            allow_redirects=False).status_code == 200
    except requests.RequestException:
        return False


def _wait_restarted(api, *, must_go_down):
    if must_go_down:
        deadline = time.monotonic() + _DOWN_SECONDS
        while _answers(api):
            if time.monotonic() > deadline:
                return False, 'ComfyUI kept running: the restart did not happen.'
            time.sleep(0.5)
    deadline = time.monotonic() + _UP_SECONDS
    while not _answers(api):
        if time.monotonic() > deadline:
            return False, f'ComfyUI did not answer within {_UP_SECONDS} s of its restart.'
        time.sleep(1.0)
    return True, ''


def _via_manager(api):
    """(True|False, detail), or None when this ComfyUI has no Manager."""
    attempts = (('post', '/api/manager/reboot'), ('get', '/api/manager/reboot'), ('get', '/manager/reboot'))
    for verb, path in attempts:
        try:
            if verb == 'post':
                response = requests.post(f'{api}{path}', json={}, timeout=network_timeout((3, 10)),
                                         allow_redirects=False)
            else:
                response = requests.get(f'{api}{path}', timeout=network_timeout((3, 10)), allow_redirects=False)
        except requests.ConnectionError:
            if not _answers(api):        # it went down at once: the reboot is under way
                return _wait_restarted(api, must_go_down=False)
            return False, 'ComfyUI-Manager could not be reached.'
        except requests.RequestException:
            return _wait_restarted(api, must_go_down=True)
        if response.status_code in (404, 405):
            continue
        if response.status_code == 403:
            return False, 'ComfyUI-Manager refused the restart (its security level).'
        if response.status_code >= 400:
            return False, f'ComfyUI-Manager answered HTTP {response.status_code}.'
        return _wait_restarted(api, must_go_down=True)
    return None


def _supervisor_program(exe):
    result = subprocess.run([exe, 'status'], capture_output=True, text=True, timeout=20)
    names = [line.split()[0] for line in (result.stdout or '').splitlines() if line.strip()]
    if any(name.lower() == 'comfyui' for name in names):
        return next(name for name in names if name.lower() == 'comfyui')
    comfy = [name for name in names if 'comfy' in name.lower()]
    return comfy[0] if len(comfy) == 1 else None


def _via_supervisor(api):
    """(True|False, detail), or None without supervisor or a ComfyUI program."""
    exe = shutil.which('supervisorctl')
    if not exe:
        return None
    try:
        program = _supervisor_program(exe)
        if program is None:
            return None
        result = subprocess.run([exe, 'restart', program], capture_output=True, text=True, timeout=240)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f'supervisor could not restart ComfyUI ({type(exc).__name__}).'
    if result.returncode:
        return False, f'supervisor could not restart the {program} program.'
    return _wait_restarted(api, must_go_down=False)


def _clear_caches():
    """What LDS cached about ComfyUI's nodes and models describes the old process."""
    from .. import capabilities
    from ..utils import comfyui
    from . import krea_edit_helper, krea_sampler_helper, lanpaint_helper
    for clear in (comfyui.clear_model_caches, capabilities.clear_import_cache,
                  krea_edit_helper.clear_nodes_cache, lanpaint_helper.clear_nodes_cache,
                  krea_sampler_helper.clear_nodes_cache):
        try:
            clear()
        except Exception:   # noqa: BLE001 — a stale cache only delays a probe
            logger.debug('cache clear after the ComfyUI restart failed', exc_info=True)


def restart_now(api=None) -> dict:
    """Restart ComfyUI now and wait until it answers. {ok, method, seconds, error?}."""
    api = (api or str(cfg.get('comfyui.api_url') or '')).rstrip('/')
    started = time.monotonic()
    errors = []
    for method, attempt in (('ComfyUI-Manager', _via_manager), ('supervisor', _via_supervisor)):
        try:
            outcome = attempt(api)
        except Exception as exc:   # noqa: BLE001 — try the next way, keep the reason
            outcome = (False, f'{type(exc).__name__}')
        if outcome is None:
            continue
        ok, detail = outcome
        if ok:
            _clear_caches()
            seconds = round(time.monotonic() - started, 1)
            logger.info('ComfyUI restarted through %s in %.1f s', method, seconds)
            return {'ok': True, 'method': method, 'seconds': seconds}
        errors.append(f'{method}: {detail}')
    error = '; '.join(errors) or 'Neither ComfyUI-Manager nor a supervisor program of ComfyUI was found.'
    logger.warning('ComfyUI restart failed: %s', error)
    return {'ok': False, 'method': None, 'seconds': round(time.monotonic() - started, 1), 'error': error}
