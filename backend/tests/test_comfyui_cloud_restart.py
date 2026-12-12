"""On an LDS Cloud machine LDS restarts ComfyUI itself, so a node pack it just
installed gets loaded: ComfyUI-Manager's reboot first (measured on the rented
image), supervisor otherwise, and only once Setup and ComfyUI are idle."""
import json
import threading
import time
from types import SimpleNamespace

import pytest

from app.services import comfyui_restart as restart

API = 'http://127.0.0.1:18188'
_real_sleep = time.sleep          # the fixture below silences time.sleep for the module


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    monkeypatch.setattr(restart.time, 'sleep', lambda _s: None)
    monkeypatch.setattr(restart, '_clear_caches', lambda: None)
    monkeypatch.setattr(restart.cfg, 'get', lambda key, default=None: (
        API if key == 'comfyui.api_url' else default))


def _forget():
    """What a new LDS process starts with: nothing in memory."""
    with restart._lock:
        restart._state.update(pending=None, inflight=None, hold_until=None, phase='idle', last=None,
                              worker=False)


@pytest.fixture(autouse=True)
def _own_state(tmp_path, monkeypatch):
    """Each test has its own data dir, starts with no request nor hold, and leaves no worker."""
    monkeypatch.setenv('LDS_DATA_DIR', str(tmp_path / 'data'))
    _forget()
    yield
    with restart._lock:
        restart._state.update(pending=None, hold_until=None)
    deadline = time.monotonic() + 5
    while restart._state['worker'] and time.monotonic() < deadline:
        _real_sleep(0.001)
    _forget()


def _settle():
    deadline = time.monotonic() + 5
    while restart.status()['phase'] != 'idle' and time.monotonic() < deadline:
        _real_sleep(0.001)


@pytest.fixture
def idle_machine(monkeypatch):
    """A cloud machine where everything is idle; the restarts it performs are listed."""
    monkeypatch.setattr(restart, 'available', lambda: True)
    monkeypatch.setattr(restart, '_POLL_SECONDS', 0)
    monkeypatch.setattr(restart.time, 'sleep', lambda _s: _real_sleep(0.001))
    monkeypatch.setattr(restart, '_busy', lambda api: False)
    monkeypatch.setattr(restart, '_needed', lambda classes: True)
    done = []
    monkeypatch.setattr(restart, 'restart_now', lambda api=None: done.append(api) or {'ok': True, 'method': 'x'})
    return done


def test_the_manager_reboot_restarts_comfyui_and_waits_for_it(monkeypatch):
    posts = []
    monkeypatch.setattr(restart.requests, 'post',
                        lambda url, **kw: posts.append((url, kw.get('json'))) or SimpleNamespace(status_code=200))
    answers = iter([True, False, False, True])          # still up, down, down, back
    monkeypatch.setattr(restart, '_answers', lambda api: next(answers))
    result = restart.restart_now()
    assert result['ok'] is True and result['method'] == 'ComfyUI-Manager'
    assert posts == [('http://127.0.0.1:18188/api/manager/reboot', {})]


def test_supervisor_restarts_comfyui_when_there_is_no_manager(monkeypatch):
    monkeypatch.setattr(restart.requests, 'post', lambda url, **kw: SimpleNamespace(status_code=404))
    monkeypatch.setattr(restart.requests, 'get', lambda url, **kw: SimpleNamespace(status_code=404))
    monkeypatch.setattr(restart.shutil, 'which', lambda name: '/usr/bin/supervisorctl')
    calls = []

    def run(args, **kw):
        calls.append(args[1:])
        if args[1] == 'status':
            return SimpleNamespace(returncode=0, stdout='comfyui RUNNING pid 81, uptime 1:00:00\n'
                                                       'lora-dataset-studio RUNNING pid 90, uptime 0:30:00\n')
        return SimpleNamespace(returncode=0, stdout='comfyui: stopped\ncomfyui: started\n')

    monkeypatch.setattr(restart.subprocess, 'run', run)
    monkeypatch.setattr(restart, '_answers', lambda api: True)
    result = restart.restart_now()
    assert result['ok'] is True and result['method'] == 'supervisor'
    assert calls == [['status'], ['restart', 'comfyui']]


def test_node_packs_installed_together_restart_comfyui_once_when_idle(monkeypatch):
    monkeypatch.setattr(restart, 'available', lambda: True)
    monkeypatch.setattr(restart, '_POLL_SECONDS', 0)
    ready = threading.Event()        # busy until both packs have asked
    monkeypatch.setattr(restart, '_busy', lambda api: not ready.is_set())
    monkeypatch.setattr(restart, '_needed', lambda classes: True)
    done = []
    monkeypatch.setattr(restart, 'restart_now', lambda api=None: done.append(api) or {'ok': True, 'method': 'x'})
    monkeypatch.setattr(restart, '_node_pack_classes', lambda action: (True, {'ClipProjApply'}))
    note = restart.after_node_install('h3_clipproj_nodes')
    restart.request('node pack h3_turbo_nodes', {'MiniMaxH3TurboLoRA'})
    ready.set()
    assert 'restarts ComfyUI' in note
    deadline = time.monotonic() + 5
    while restart.status()['phase'] != 'idle' and time.monotonic() < deadline:
        pass
    assert done == ['http://127.0.0.1:18188']
    assert restart.status()['last']['ok'] is True


def test_off_a_cloud_machine_nothing_is_restarted(monkeypatch):
    monkeypatch.setattr(restart, 'available', lambda: False)
    monkeypatch.setattr(restart, '_node_pack_classes', lambda action: (True, None))
    assert restart.after_node_install('krea_nodes') is None
    assert restart.status()['pending'] is False


def test_a_restart_asked_before_lds_restarted_is_carried_out_when_it_starts(idle_machine, monkeypatch):
    start_worker = restart._start_worker_locked
    monkeypatch.setattr(restart, '_start_worker_locked', lambda: None)   # LDS restarts before its worker acts
    restart.request('node pack krea_nodes', {'KreaSampler'})
    saved = json.loads(restart._path().read_text(encoding='utf-8'))
    assert saved['pending']['classes'] == ['KreaSampler'] and saved['hold_until'] is None
    _forget()
    monkeypatch.setattr(restart, '_start_worker_locked', start_worker)
    monkeypatch.setattr(restart, '_machine_started_at', lambda: saved['pending']['since'] - 60)
    monkeypatch.setattr(restart, '_needed', lambda classes: classes == {'KreaSampler'})
    restart.resume()
    _settle()
    assert idle_machine == [API]
    assert not restart._path().exists()                 # carried out: nothing left for the next start


def test_a_restart_asked_before_the_machine_started_is_no_longer_due(idle_machine, monkeypatch):
    monkeypatch.setattr(restart, '_start_worker_locked', lambda: None)
    restart.request('node pack krea_nodes', None)
    _forget()
    monkeypatch.setattr(restart, '_machine_started_at', lambda: time.time() + 1)   # ComfyUI started since
    restart.resume()
    assert restart.status()['pending'] is False and not restart._path().exists()
    assert idle_machine == []


def test_a_preparation_holds_the_restarts_then_one_restart_loads_them_all(idle_machine):
    assert restart.hold(900)['held'] is True
    restart.request('node pack a', {'A'})
    restart.request('node pack b', {'B'})
    _real_sleep(0.2)                                    # idle all along, but held
    assert idle_machine == [] and restart.status()['pending'] is True
    saved = json.loads(restart._path().read_text(encoding='utf-8'))
    assert saved['pending']['reasons'] == ['node pack a', 'node pack b'] and saved['hold_until'] > time.time()
    assert restart.release()['held'] is False
    _settle()
    assert idle_machine == [API]
    assert not restart._path().exists()


def test_restart_comfyui_from_setup_and_a_hold_nobody_renews_are_not_held(idle_machine):
    restart.hold(900)
    restart.request('requested from LDS', manual=True)
    _settle()
    assert idle_machine == [API] and restart.status()['held'] is True
    with restart._lock:
        restart._state['hold_until'] = time.time() - 1   # the computer that held it went away
    restart.request('node pack a', {'A'})
    _settle()
    assert idle_machine == [API, API] and restart.status()['held'] is False
