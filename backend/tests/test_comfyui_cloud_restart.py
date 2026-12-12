"""On an LDS Cloud machine LDS restarts ComfyUI itself, so a node pack it just
installed gets loaded: ComfyUI-Manager's reboot first (measured on the rented
image), supervisor otherwise, and only once Setup and ComfyUI are idle."""
import threading
import time
from types import SimpleNamespace

import pytest

from app.services import comfyui_restart as restart


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    monkeypatch.setattr(restart.time, 'sleep', lambda _s: None)
    monkeypatch.setattr(restart, '_clear_caches', lambda: None)
    monkeypatch.setattr(restart.cfg, 'get', lambda key, default=None: (
        'http://127.0.0.1:18188' if key == 'comfyui.api_url' else default))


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
