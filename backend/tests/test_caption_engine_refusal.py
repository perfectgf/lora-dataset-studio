"""A caption pass whose local vision engine cannot answer is never a dead end.

LDS starts what it can start (a stopped Ollama already, a stopped LM Studio now),
and what it cannot fix is refused with the missing piece named, a closed cause
(operation_errors.LocalLlmUnavailable) for the statistics, and the code the UI
turns into its one link. Every network and process seam is mocked.
"""
import io

import pytest
import requests
from PIL import Image

from app import config
from app.operation_errors import CaptionBackendUnavailable, LocalLlmUnavailable


def _jpeg():
    buf = io.BytesIO()
    Image.new('RGB', (16, 16), (90, 120, 150)).save(buf, 'JPEG')
    return buf.getvalue()


class _Resp:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body
        self.text = str(body)

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code), response=self)


def test_ollama_without_its_vision_model_names_the_setup_download(app, monkeypatch):
    from app.services import vision_ollama
    monkeypatch.setattr(vision_ollama, '_admit_local_ollama', lambda *a, **k: None)
    monkeypatch.setattr(vision_ollama.requests, 'post', lambda *a, **k: _Resp(
        404, {'error': 'model "vendor/vision:8b" not found, try pulling it first'}))
    monkeypatch.setattr(vision_ollama, 'get_vision_model', lambda: 'vendor/vision:8b')
    with app.app_context(), pytest.raises(LocalLlmUnavailable) as err:
        vision_ollama.describe_image_ollama(_jpeg(), 'p', auto_start_local=True)
    assert err.value.cause == 'model_missing'
    assert 'vendor/vision:8b' in str(err.value) and 'Setup ▸ Ollama' in str(err.value)
    assert isinstance(err.value, RuntimeError)      # every old handler still catches it


def test_ollama_absent_is_missing_and_a_failed_start_is_stopped(app, monkeypatch):
    from app.services import ollama_control
    monkeypatch.setattr(ollama_control, '_reachable', lambda url: False)
    monkeypatch.setattr(ollama_control, 'start_ollama', lambda: {
        'ok': False, 'reachable': False, 'error': 'Ollama did not become reachable within 15s.'})
    with app.app_context():
        monkeypatch.setattr(ollama_control.capabilities, '_ollama_binary', lambda: '')
        absent = ollama_control.ensure_captioning_ready()
        monkeypatch.setattr(ollama_control.capabilities, '_ollama_binary', lambda: 'ollama')
        stuck = ollama_control.ensure_captioning_ready()
    assert (absent['ok'], absent['cause']) == (False, 'missing')
    assert (stuck['ok'], stuck['cause']) == (False, 'stopped')
    assert 'could not start it' in stuck['error'] and 'ollama serve' in stuck['error']


def test_a_stopped_lmstudio_is_started_by_the_caption_click(app, monkeypatch):
    from app.services import lmstudio_control, vision_llm, vision_lmstudio
    started = []
    monkeypatch.setattr(vision_lmstudio, 'list_models', lambda **kw: {'reachable': False})
    monkeypatch.setattr(lmstudio_control, 'start_server',
                        lambda: started.append(1) or {'ok': True, 'reachable': True})
    monkeypatch.setattr(vision_lmstudio, 'describe_image', lambda *a, **kw: 'a caption')
    with app.app_context():
        config.save_config({'local_llm': {'provider': 'lmstudio'}})
        # A passive call never starts anything; the caption pass's first image does.
        assert vision_llm.describe_image(b'x', 'p') == 'a caption'
        assert started == []
        assert vision_llm.describe_image(b'x', 'p', auto_start_local=True) == 'a caption'
    assert started == [1]


def test_lmstudio_that_cannot_be_started_says_why_with_a_cause(app, monkeypatch):
    from app.services import lmstudio_control, vision_llm, vision_lmstudio
    monkeypatch.setattr(vision_lmstudio, 'list_models', lambda **kw: {'reachable': False})
    monkeypatch.setattr(lmstudio_control, 'start_server', lambda: {
        'ok': False, 'reachable': False, 'error': "LM Studio's command-line tool was not found."})
    monkeypatch.setattr(lmstudio_control, 'lmstudio_cli', lambda: '')
    with app.app_context():
        config.save_config({'local_llm': {'provider': 'lmstudio'}})
        with pytest.raises(LocalLlmUnavailable) as err:
            vision_llm.describe_image(b'x', 'p', auto_start_local=True)
    assert err.value.cause == 'missing'
    assert 'command-line tool' in str(err.value)


def test_lmstudio_strict_timeout_is_not_worded_as_a_stopped_server(app, monkeypatch):
    from app.services import vision_lmstudio
    monkeypatch.setattr(vision_lmstudio, 'resolve_model', lambda *a, **k: 'vlm-a')
    monkeypatch.setattr(vision_lmstudio, 'load_model_checked', lambda *a, **k: (True, 'already loaded', ''))
    monkeypatch.setattr(vision_lmstudio, '_admit', lambda *a, **k: None)

    def _slow(*a, **k):
        raise requests.ReadTimeout('read timed out')
    monkeypatch.setattr(vision_lmstudio, '_chat', _slow)
    with app.app_context(), pytest.raises(LocalLlmUnavailable) as err:
        vision_lmstudio.describe_image(_jpeg(), 'p', strict=True)
    assert err.value.cause == 'timeout'
    assert 'Start Server' not in str(err.value)


def test_the_caption_pass_keeps_the_cause_and_names_joycaption_only_when_set_up(app):
    from app.services.face_dataset_service import _vision_refusal
    engine = LocalLlmUnavailable('Ollama is not installed.', 'missing')
    with app.app_context():
        config.save_config({'aitoolkit': {'dir': ''}})
        assert _vision_refusal(engine, 'aitoolkit.dir not configured') is engine
        config.save_config({'aitoolkit': {'dir': 'ai-toolkit'}})
        noted = _vision_refusal(engine, 'JoyCaption deps are not importable')
    assert noted.cause == 'missing' and 'JoyCaption' in str(noted)
    # An untyped failure keeps the historical refusal.
    legacy = _vision_refusal(RuntimeError('boom'), 'note')
    assert isinstance(legacy, CaptionBackendUnavailable)


@pytest.mark.parametrize('cause,code,reason,stage', [
    ('missing', 'unavailable', 'vision_engine_missing', 'preparation'),
    ('stopped', 'unavailable', 'vision_engine_stopped', 'preparation'),
    ('model_missing', 'unavailable', 'vision_model_missing', 'preparation'),
    ('failed', 'operation_failed', 'vision_engine_failed', 'generation'),
    ('timeout', 'timeout', 'vision_engine_timeout', 'generation'),
])
def test_dataset_refusal_carries_code_cause_and_a_closed_reason(
        plugin_app_factory, monkeypatch, cause, code, reason, stage):
    from app.routes._common import _map_error
    from app.usage_statistics import POLICY_VERSION
    monkeypatch.setenv('LDS_USAGE_PROJECT_TOKEN', 'phc_' + 'test' * 12)
    monkeypatch.delenv('LDS_USAGE_DISABLED', raising=False)
    flask_app = plugin_app_factory()
    flask_app.view_functions['datasets.dataset_caption'] = (
        lambda **kw: _map_error(LocalLlmUnavailable('private-engine-detail', cause)))
    client = flask_app.test_client()
    client.put('/api/usage-statistics', json={'enabled': True, 'policy_version': POLICY_VERSION})
    resp = client.post('/api/dataset/1/caption', json={})
    assert resp.status_code == 409
    assert (resp.json['code'], resp.json['cause']) == ('local_llm_unavailable', cause)
    service = flask_app.extensions['lds_usage_statistics']
    props = [row['properties'] for row in service._state['events']
             if row['event'] == 'lds_action_result'][-1]
    assert (props['error_code'], props['error_reason'], props['failure_stage']) == (code, reason, stage)
    assert 'private-engine-detail' not in service.path.read_text(encoding='utf-8')


def test_bank_caption_job_carries_the_refusal_for_the_same_note(app, monkeypatch):
    from app.services import bank_jobs
    from app.services.image_bank_service import _with_engine_refusal

    def fail(job):
        raise LocalLlmUnavailable('LM Studio is not answering.', 'stopped')
    with app.app_context():
        bank_jobs.start(app, 81077, 'caption', _with_engine_refusal(fail))
        snap = bank_jobs.get(81077)
    assert snap['finished'] and snap['error']
    assert snap['refusal'] == {'code': 'local_llm_unavailable', 'cause': 'stopped',
                               'message': 'LM Studio is not answering.'}


def test_a_bank_caption_pass_that_skipped_images_names_why(plugin_app_factory, monkeypatch):
    from app.services import bank_jobs
    monkeypatch.setenv('LDS_USAGE_PROJECT_TOKEN', 'phc_' + 'test' * 12)
    monkeypatch.delenv('LDS_USAGE_DISABLED', raising=False)
    flask_app = plugin_app_factory()
    service = flask_app.extensions['lds_usage_statistics']
    service.set_enabled(True)
    bank_jobs.start(flask_app, 81078, 'caption', lambda job: job.update(
        _usage_result='partial', _usage_reason='caption_images_skipped'))
    props = [row['properties'] for row in service._state['events']
             if row['event'] == 'lds_action_result'][-1]
    assert (props['result'], props['error_code'], props['error_reason'], props['failure_stage']) == (
        'partial', 'operation_failed', 'caption_images_skipped', 'generation')
