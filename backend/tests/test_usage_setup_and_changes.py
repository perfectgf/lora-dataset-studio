"""Setup, the Studio, updates and plugin changes: closed outcomes, each reported once.

What people installed, where, and under which name stays on their machine."""
import io
import json
import time
import zipfile

from flask import Flask
import pytest

from app import setup_installer
from app.plugins.compatibility import IncompatiblePackage
from app.plugins.install import ArchiveError
from app.plugins.restart import RestartBlocked
from app.plugins.store.client import NoCompatibleVersions, StoreError
from app.services import readiness_usage, updater
from app.services.install_usage import error_cause, log_cause
from app.usage_statistics import POLICY_VERSION, UsageStatistics, operation_ticket

TOKEN = 'phc_' + 'test' * 12


@pytest.fixture
def observed(plugin_app_factory, monkeypatch):
    monkeypatch.setenv('LDS_USAGE_PROJECT_TOKEN', TOKEN)
    monkeypatch.delenv('LDS_USAGE_DISABLED', raising=False)
    app = plugin_app_factory()
    service = app.extensions['lds_usage_statistics']
    service.set_enabled(True)
    setup_installer._runs.clear()
    with app.app_context():
        yield app, service
    setup_installer._runs.clear()
    gate = app.extensions.get('lds_plugin_restart_gate')
    if gate is not None:
        gate.release()      # An accepted change holds LDS until the restart these tests stub.


def outcomes(service, *keys):
    keys = keys or ('feature', 'action', 'result', 'error_reason', 'failure_stage')
    return [tuple(row['properties'][key] for key in keys) for row in service._state['events']
            if row['event'] == 'lds_action_result']


# --- Causes ------------------------------------------------------------------------

@pytest.mark.parametrize('lines,reason', [
    # Without a network pip retries, then blames the package: the network comes first.
    (["WARNING: Retrying (Retry(total=0, connect=None)) after connection broken by 'NewConnectionError'",
      'ERROR: No matching distribution found for private-package'], 'network_unavailable'),
    (['ERROR: No matching distribution found for private-package'], 'package_unavailable'),
    (["ERROR: Could not install packages due to an OSError: [Errno 28] No space left on device"],
     'low_disk_space'),
    (['HTTP 403 - Hugging Face denied access to this file.'], 'access_denied'),
    (['HTTP 404'], 'download_refused'),
    (["fatal: unable to access 'https://private.example/': Could not resolve host: private.example"],
     'network_unavailable'),
    (['Could not reach Ollama for the model pull.'], 'vision_engine_stopped'),
    (['Successfully installed torch', '  missing module: private_module — it is not installed'],
     'check_failed'),
    # What a finished step or a retried attempt printed does not explain the last one.
    (['network error: private', 'Successfully installed torch', 'ERROR: Failed building wheel for x'],
     'package_unavailable'),
    (['[WinError 32] private', 'transient file-lock error (…); retrying in 3s [1/2]',
      'ERROR: ResolutionImpossible'], 'package_unavailable'),
    (['[WinError 32] being used by another process'], 'file_locked'),
    (['something LDS has never seen'], 'unknown'),
])
def test_the_end_of_an_install_log_names_one_closed_cause(lines, reason):
    assert log_cause(lines) == reason


def _raised(outer, inner, *, hidden=False):
    try:
        try:
            raise inner
        except Exception as exc:
            if hidden:
                raise outer from None
            raise outer from exc
    except Exception as exc:
        return exc


def test_an_exception_is_classified_by_type_along_its_chain():
    import requests
    refused = requests.HTTPError(response=type('R', (), {'status_code': 403})())
    assert error_cause(_raised(StoreError('private'), refused)) == 'access_denied'
    # `from None` hides the network error from people, not from the cause.
    assert error_cause(_raised(StoreError('private'), requests.ConnectionError('private'),
                               hidden=True)) == 'network_unavailable'
    assert error_cause(OSError(28, 'private')) == 'low_disk_space'
    assert error_cause(PermissionError(13, 'private')) == 'file_locked'
    assert error_cause(ArchiveError('private')) == 'check_failed'
    assert error_cause(IncompatiblePackage([])) == 'plugin_incompatible'
    assert error_cause(NoCompatibleVersions('private')) == 'plugin_incompatible'
    assert error_cause(RestartBlocked('private')) == 'work_in_progress'
    assert error_cause(StoreError('private')) == error_cause(None) == 'unknown'


# --- Installations started from Setup ----------------------------------------------

def _install(monkeypatch, action, worker):
    monkeypatch.setattr(setup_installer, '_WORKERS', {action: worker})
    setup_installer.start(action)
    deadline = time.monotonic() + 10
    while 'usage' in setup_installer._runs[action] and time.monotonic() < deadline:
        time.sleep(0.01)


def _fails_on_disk(action):
    setup_installer._append(action, r'could not write C:\private\model: [Errno 28] No space left on device')
    return 1


def _raises(action):
    raise ConnectionResetError('private')


@pytest.mark.parametrize('worker,ending', [
    (lambda action: 0, ('completed', 'none', 'none')),
    (_fails_on_disk, ('failed', 'low_disk_space', 'installing')),
    (_raises, ('failed', 'network_unavailable', 'downloading')),
])
def test_an_installation_is_accepted_then_ends_once(observed, monkeypatch, worker, ending):
    _, service = observed
    _install(monkeypatch, 'ml_extras', worker)
    assert outcomes(service) == [
        ('setup', 'install_quality_tools', 'accepted', 'none', 'none'),
        ('setup', 'install_quality_tools', *ending)]
    saved = service.path.read_text(encoding='utf-8')
    assert 'ml_extras' not in saved and 'private' not in saved


def test_a_refused_installation_is_one_failure_with_its_reason(observed):
    app, service = observed
    assert app.test_client().post('/api/setup/install/klein_model').status_code == 400
    assert outcomes(service) == [
        ('setup', 'install_image_model', 'failed', 'comfyui_folder_invalid', 'validation')]


def test_installations_stay_unobserved_without_consent(observed, monkeypatch):
    _, service = observed
    service.set_enabled(False)
    _install(monkeypatch, 'ml_extras', lambda action: 0)
    service.set_enabled(True)
    assert outcomes(service) == []


# --- What Setup and the Studio show -------------------------------------------------

CAPS = {
    'engines': {'klein': False, 'krea': False}, 'local_llm': {'provider': 'ollama'},
    'comfyui': {'reachable': False, 'status': 'unconfigured', 'skipped': False},
    'ollama': {'reachable': True, 'installed': True, 'vision_model_ready': False},
    'face_scoring': True, 'masks': True, 'watermark_inpaint': True, 'bank_scoring': False,
    'aitoolkit': {'valid': False, 'dir_valid': False},
}


def test_setup_steps_are_reported_only_on_a_day_setup_is_used(observed, monkeypatch):
    app, service = observed
    monkeypatch.setattr('app.capabilities.probe', lambda force=False: CAPS)
    client = app.test_client()
    client.get('/api/capabilities')
    assert outcomes(service) == []      # A page that merely loads reports nothing.
    service.activity('setup')
    client.get('/api/capabilities')     # The same answer again adds nothing.
    assert outcomes(service, 'feature', 'action', 'result', 'error_reason') == [
        ('setup', 'step_images', 'blocked', 'image_engine_missing'),
        ('setup', 'step_comfyui', 'blocked', 'comfyui_not_configured'),
        ('setup', 'step_vision', 'blocked', 'vision_model_missing'),
        ('setup', 'step_quality', 'blocked', 'quality_tools_missing'),
        ('setup', 'step_trainer', 'blocked', 'training_toolkit_missing')]


def test_a_first_launch_reports_what_its_page_showed_before_the_person_agreed(observed, monkeypatch):
    app, service = observed
    service.set_enabled(False)
    monkeypatch.setattr('app.capabilities._probe_uncached', lambda: dict(CAPS))
    monkeypatch.setattr('app.capabilities._cache', None)
    client = app.test_client()
    client.get('/api/capabilities')                     # The page loads, then asks.
    assert not service._observed                        # Nothing is set aside before the answer.

    def choose(enabled):
        assert client.put('/api/usage-statistics', json={
            'enabled': enabled, 'policy_version': POLICY_VERSION}).status_code == 200
        service.activity('setup')
        return outcomes(service, 'action', 'result')

    assert choose(False) == []
    assert choose(True) == [(step, 'blocked') for step in (
        'step_images', 'step_comfyui', 'step_vision', 'step_quality', 'step_trainer')]


@pytest.mark.parametrize('step,change,expected', [
    ('_comfyui', {'comfyui': {'status': 'unconfigured', 'skipped': True}}, ('skipped', 'none')),
    ('_comfyui', {'comfyui': {'status': 'unreachable'}}, ('blocked', 'comfyui_unreachable')),
    ('_comfyui', {'comfyui': {'status': 'slow'}}, ('blocked', 'comfyui_slow')),
    ('_comfyui', {'comfyui': {'reachable': True}}, ('blocked', 'comfyui_folder_invalid')),
    ('_comfyui', {'comfyui': {'reachable': True, 'dir_valid': True, 'klein_missing': ['klein_vae']}},
     ('blocked', 'image_model_missing')),
    ('_comfyui', {'comfyui': {'reachable': True, 'dir_valid': True, 'klein_missing': [],
                              'klein_invalid': [{'asset': 'klein_vae', 'blocking': True}]}},
     ('blocked', 'image_model_damaged')),
    ('_comfyui', {'comfyui': {'reachable': True}, 'engines': {'klein': True}}, ('ready', 'none')),
    ('_images', {'engines': {'klein': True}}, ('ready', 'none')),
    ('_vision', {'ollama': {'installed': True}}, ('blocked', 'vision_engine_stopped')),
    ('_vision', {'ollama': {}}, ('blocked', 'vision_engine_missing')),
    ('_vision', {'ollama': {'skipped': True}}, ('skipped', 'none')),
    ('_vision', {'local_llm': {'provider': 'lmstudio'}, 'ollama': {},
                 'lmstudio': {'reachable': True, 'model_ready': True}}, ('ready', 'none')),
    ('_quality', {'bank_scoring': True}, ('ready', 'none')),
    ('_trainer', {'aitoolkit': {'valid': False, 'dir_valid': True}}, ('blocked', 'training_toolkit_python')),
    ('_trainer', {'aitoolkit': {'valid': True}}, ('ready', 'none')),
])
def test_each_step_names_what_it_lacks(app, step, change, expected):
    assert getattr(readiness_usage, step)({**CAPS, **change}) == expected


def test_studio_reports_unusable_pinned_files_without_exposing_the_setting(observed):
    _, service = observed
    service.activity('studio')
    readiness_usage.studio_models_seen({'family': 'zimage', 'pin_warnings': [
        {'slot': 'vae', 'message': 'private-file'}]})
    assert outcomes(service, 'action', 'result', 'error_reason') == [
        ('models', 'blocked', 'image_model_setting_invalid')]
    assert 'private-file' not in service.path.read_text(encoding='utf-8')


def test_the_studio_says_which_family_lacks_its_files(observed):
    _, service = observed
    missing = {'family': 'zimage', 'missing_assets': [{'slot': 'vae', 'path': 'private-file'}]}
    readiness_usage.studio_models_seen(missing)
    readiness_usage.studio_models_seen(None)            # A family without a verdict says nothing.
    service.activity('studio')
    readiness_usage.studio_models_seen(missing)
    readiness_usage.studio_models_seen({'family': 'zimage', 'missing_assets': []})
    assert outcomes(service, 'action', 'result', 'error_reason', 'model_family') == [
        ('models', 'blocked', 'image_model_missing', 'zimage'), ('models', 'ready', 'none', 'zimage')]
    assert 'private-file' not in service.path.read_text(encoding='utf-8')


def test_a_refused_studio_launch_names_its_cause_and_an_accepted_one_is_left_to_the_queue(
        observed, monkeypatch):
    app, service = observed
    client = app.test_client()
    monkeypatch.setattr('app.capabilities.probe_comfyui',
                        lambda: {'ok': False, 'status': 'unreachable', 'hint': 'private-address'})
    assert client.post('/api/studio/run', json={'family': 'krea'}).status_code == 409
    monkeypatch.setattr('app.capabilities.probe_comfyui', lambda: {'ok': True})
    monkeypatch.setattr('app.services.lora_test_studio.create_comparison_run',
                        lambda *a, **k: {'created': 2, 'seed': 1, 'count': 1, 'run_id': 'private-run'})
    assert client.post('/api/studio/run', json={'family': 'krea'}).status_code == 200
    assert outcomes(service, 'action', 'result', 'error_code', 'error_reason', 'failure_stage',
                    'model_family') == [
        ('generate', 'failed', 'unavailable', 'comfyui_unreachable', 'validation', 'krea')]
    # A launch is no proof that the Studio page itself was used.
    assert all(row['event'] == 'lds_action_result' for row in service._state['events'])


# --- Updates ------------------------------------------------------------------------

def _next_start(service):
    """LDS starts again on the same data folder."""
    app = Flask('next-start')
    app.config.update(TESTING=True, LDS_DATA_DIR=str(service.path.parent))
    from app.usage_statistics import install
    install(app)
    return app.extensions['lds_usage_statistics']


def test_an_update_is_accepted_then_completed_by_the_next_start(observed, monkeypatch):
    app, service = observed
    monkeypatch.setattr(updater, 'is_docker_runtime', lambda: False)
    monkeypatch.setattr(updater, 'is_git_checkout', lambda *a: True)
    monkeypatch.setattr(updater, 'schedule_restart', lambda **k: None)
    monkeypatch.setattr(updater, 'apply_update', lambda: {'ok': True, 'changed': True})
    assert app.test_client().post('/api/update/apply').get_json()['restarting'] is True
    assert outcomes(service, 'action', 'result') == [('update', 'accepted')]
    again = _next_start(service)
    assert outcomes(again, 'action', 'result') == [('update', 'accepted'), ('update', 'completed')]
    assert outcomes(_next_start(again), 'action', 'result') == outcomes(again, 'action', 'result')


@pytest.mark.parametrize('answer,expected', [
    ({'ok': True, 'changed': False}, []),       # Nothing newer: nothing was updated.
    ({'ok': False, 'cause': 'local_changes', 'reason': 'private'},
     [('update', 'failed', 'local_changes', 'validation')]),
    ({'ok': False, 'reason': 'private'}, [('update', 'failed', 'unknown', 'unknown')]),
])
def test_an_update_that_installs_nothing(observed, monkeypatch, answer, expected):
    app, service = observed
    monkeypatch.setattr(updater, 'is_docker_runtime', lambda: False)
    monkeypatch.setattr(updater, 'is_git_checkout', lambda *a: True)
    monkeypatch.setattr(updater, 'apply_update', lambda: dict(answer))
    app.test_client().post('/api/update/apply')
    assert outcomes(service, 'action', 'result', 'error_reason', 'failure_stage') == expected
    assert _next_start(service)._state['deferred'] == {}


def test_a_packaged_update_reports_where_its_worker_stopped(observed, monkeypatch, tmp_path):
    _, service = observed
    ticket = operation_ticket()

    def full_disk(*args, on_progress, **kwargs):
        on_progress('installing')
        return {'ok': False, 'cause': 'low_disk_space', 'reason': 'private'}

    monkeypatch.setattr(updater, 'apply_zip_update', full_disk)
    updater._run_zip_update(tmp_path, {'version': '9999.01.01'}, usage=ticket)
    assert outcomes(service) == [('settings', 'update', 'failed', 'low_disk_space', 'installing')]
    monkeypatch.setattr(updater, 'apply_zip_update', lambda *a, **k: {'ok': True, 'changed': True})
    monkeypatch.setattr(updater, 'schedule_restart', lambda **k: None)
    updater._run_zip_update(tmp_path, {'version': '9999.01.01'}, usage=ticket)
    updater._zip_state.clear()
    assert outcomes(_next_start(service), 'action', 'result')[-1] == ('update', 'completed')


# --- Plugins ------------------------------------------------------------------------

def _package(**changes):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, 'w') as out:
        out.writestr('private.sample/plugin.json', json.dumps({
            'id': 'private.sample', 'name': 'Private sample', 'version': '1.0.0', 'api': 1,
            'requires': [], 'owns': {}, **changes}))
    return archive.getvalue()


def _send(client, package, **form):
    return client.post('/api/plugins/install', data={
        'file': (io.BytesIO(package), 'private.zip'), **form})


def test_a_plugin_install_waits_for_the_start_that_loads_it(observed, monkeypatch):
    app, service = observed
    client = app.test_client()
    assert _send(client, _package()).get_json()['needs_confirm'] is True
    assert outcomes(service) == []                      # Reading a package installs nothing.
    assert _send(client, _package(), confirm='1').get_json()['ok'] is True
    assert outcomes(service, 'feature', 'action', 'result') == [('plugins', 'install', 'accepted')]
    assert list(service._state['deferred']) == ['plugin_install']
    assert 'private' not in service.path.read_text(encoding='utf-8').lower()


def test_a_refused_plugin_names_its_cause(observed):
    app, service = observed
    client = app.test_client()
    assert _send(client, b'not a zip', confirm='1').status_code == 400
    assert _send(client, _package(api=99), confirm='1').status_code == 409
    assert outcomes(service, 'action', 'result', 'error_reason') == [
        ('install', 'failed', 'check_failed'), ('install', 'failed', 'plugin_incompatible')]
    assert service._state['deferred'] == {}


@pytest.mark.parametrize('rolled_back,ending', [
    (False, ('plugins', 'update', 'completed', 'none', 'none')),
    (True, ('plugins', 'update', 'failed', 'plugin_start_failed', 'preparation')),
])
def test_the_next_start_settles_a_plugin_update(tmp_path, monkeypatch, rolled_back, ending):
    from contextlib import contextmanager
    from app.plugins import boot_transaction, loader, transactions
    service = UsageStatistics(tmp_path / 'data', project_token=TOKEN, start_worker=False)
    (tmp_path / 'data').mkdir(exist_ok=True)
    service.set_enabled(True)
    service.defer(service.consent_generation(), 'plugin_update')

    @contextmanager
    def boot(app, root):
        yield None
        if rolled_back:
            raise transactions.PluginBootRollback('private')

    monkeypatch.delenv(loader.KILL_SWITCH, raising=False)
    monkeypatch.setattr(boot_transaction, 'boot_transaction', boot)
    monkeypatch.setattr(loader, 'external_dir', lambda: tmp_path / 'plugins')
    monkeypatch.setattr(loader, 'set_active', lambda registry: None)
    monkeypatch.setattr(loader.storage, 'apply_pending', lambda root, app: [])
    monkeypatch.setattr(loader, '_register_discovered', lambda *a: None)
    app = Flask('plugins')
    app.extensions['lds_usage_statistics'] = service
    if rolled_back:
        with pytest.raises(transactions.PluginBootRollback):
            loader.load_plugins(app, None)
    else:
        loader.load_plugins(app, None)
    assert outcomes(service) == [ending]
    assert service._state['deferred'] == {}
