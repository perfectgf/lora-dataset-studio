import base64
import io
import json
import os
import struct
import subprocess

import pytest
from PIL import Image


def _png(color=(255, 0, 0)):
    buf = io.BytesIO()
    Image.new('RGB', (64, 64), color).save(buf, 'PNG')
    return buf.getvalue()


def _jpeg(color=(0, 128, 255)):
    buf = io.BytesIO()
    Image.new('RGB', (64, 64), color).save(buf, 'JPEG', quality=88)
    return buf.getvalue()


def _webp(color=(0, 200, 0), size=(64, 64), mode='RGB'):
    buf = io.BytesIO()
    Image.new(mode, size, color).save(buf, 'WEBP', quality=92)
    return buf.getvalue()


class _CapturePost:
    """requests.post stand-in that records the JSON payload so a test can inspect the
    exact image bytes describe_image_ollama sent (after any re-encode)."""
    def __init__(self, response=None):
        self.payload = None
        self._response = response or {'response': 'a caption'}

    def __call__(self, *args, **kwargs):
        self.payload = kwargs.get('json')
        return _Resp(self._response)

    def sent_image_bytes(self):
        return base64.b64decode(self.payload['images'][0])


class _Resp:
    """Minimal stand-in for requests.Response, only what describe_image_ollama reads."""
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


class _ErrResp:
    """Response stand-in that raises HTTPError like a real Ollama 4xx would — the
    error body ({"error": ...}) rides on the exception's .response, exactly where
    describe_image_ollama now reads it. `json_error` simulates a non-JSON body."""
    def __init__(self, status, body, *, text=None, json_error=False):
        self.status_code = status
        self._body = body
        self._text = text
        self._json_error = json_error

    def json(self):
        if self._json_error:
            raise ValueError('response is not JSON')
        return self._body

    @property
    def text(self):
        if self._text is not None:
            return self._text
        return '' if self._body is None else str(self._body)

    def raise_for_status(self):
        import requests
        raise requests.HTTPError(f'{self.status_code} Client Error', response=self)


def _dataset_with_kept_image(svc, LOCAL_USER):
    """Real FaceDataset + one kept FaceDatasetImage backed by a real file on disk,
    matching the pattern used in test_dataset_service.py."""
    from app.models import FaceDatasetImage
    ds = svc.create_dataset(LOCAL_USER, 'CapTest', 'captest')
    d = svc._dataset_dir(ds.id)
    os.makedirs(d, exist_ok=True)
    fn = 'kept.webp'
    with open(os.path.join(d, fn), 'wb') as fh:
        fh.write(_png())
    img = FaceDatasetImage(dataset_id=ds.id, source='import', status='keep', filename=fn, framing='face')
    svc.db.session.add(img)
    svc.db.session.commit()
    return ds, img


# --- vision_ollama.describe_image_ollama ------------------------------------

def test_describe_image_ollama_returns_text_on_success(app, monkeypatch):
    from app.services import vision_ollama
    monkeypatch.setattr(vision_ollama.requests, 'post',
                        lambda *a, **k: _Resp({'response': 'a caption'}))
    with app.app_context():
        out = vision_ollama.describe_image_ollama(_png(), 'describe this')
    assert out == 'a caption'


def test_describe_image_ollama_returns_empty_on_connection_error(app, monkeypatch):
    from app.services import vision_ollama

    def _raise(*a, **k):
        raise ConnectionError('ollama unreachable')

    monkeypatch.setattr(vision_ollama.requests, 'post', _raise)
    with app.app_context():
        out = vision_ollama.describe_image_ollama(_png(), 'describe this')
    assert out == ''


def test_describe_image_ollama_starts_local_server_and_retries_once(app, monkeypatch):
    from app.services import vision_ollama, ollama_control
    calls = []

    def _post(*args, **kwargs):
        calls.append(args[0])
        if len(calls) == 1:
            raise ConnectionError('server stopped')
        return _Resp({'response': 'caption after start'})

    monkeypatch.setattr(vision_ollama.requests, 'post', _post)
    monkeypatch.setattr(ollama_control, 'ensure_captioning_ready',
                        lambda model=None: {'ok': True, 'reachable': True})
    with app.app_context():
        out = vision_ollama.describe_image_ollama(
            _png(), 'describe this', auto_start_local=True)
    assert out == 'caption after start' and len(calls) == 2


def test_describe_image_ollama_auto_start_probes_custom_model(app, monkeypatch):
    """A stopped server must be readied against the effective per-dataset model,
    not the unrelated global default, before the one retry."""
    from app.services import vision_ollama, ollama_control
    posted_models = []
    probed_models = []

    def _post(*args, **kwargs):
        posted_models.append(kwargs['json']['model'])
        if len(posted_models) == 1:
            raise ConnectionError('server stopped')
        return _Resp({'response': 'caption after start'})

    def _ready(model=None):
        probed_models.append(model)
        return {'ok': True, 'reachable': True}

    # This unit test targets the restart/probe hand-off, not the GPU ownership
    # registry; avoid leaving a synthetic custom model resident for later tests.
    monkeypatch.setattr(vision_ollama, '_admit_local_ollama', lambda *a, **k: None)
    monkeypatch.setattr(vision_ollama.requests, 'post', _post)
    monkeypatch.setattr(ollama_control, 'ensure_captioning_ready', _ready)
    with app.app_context():
        out = vision_ollama.describe_image_ollama(
            _png(), 'describe this', model='custom-vlm:latest',
            auto_start_local=True)

    assert out == 'caption after start'
    assert probed_models == ['custom-vlm:latest']
    assert posted_models == ['custom-vlm:latest', 'custom-vlm:latest']


def test_describe_image_ollama_surfaces_failure_after_successful_start(app, monkeypatch):
    from app.services import vision_ollama, ollama_control

    monkeypatch.setattr(vision_ollama.requests, 'post',
                        lambda *a, **k: (_ for _ in ()).throw(ConnectionError('still down')))
    monkeypatch.setattr(ollama_control, 'ensure_captioning_ready',
                        lambda model=None: {'ok': True, 'reachable': True})
    with app.app_context(), pytest.raises(RuntimeError, match='did not return a caption'):
        vision_ollama.describe_image_ollama(
            _png(), 'describe this', auto_start_local=True)


def test_caption_images_surfaces_ollama_start_failure(app, monkeypatch):
    from app.services import face_dataset_service as svc
    from app.services import vision_ollama, ollama_control
    from app.config import LOCAL_USER, save_config

    monkeypatch.setattr(vision_ollama.requests, 'post',
                        lambda *a, **k: (_ for _ in ()).throw(ConnectionError('down')))
    monkeypatch.setattr(ollama_control, 'ensure_captioning_ready',
                        lambda model=None: {'ok': False, 'error': 'Ollama could not start'})
    with app.app_context():
        save_config({'captioning': {'backend': 'ollama'}})
        ds, _ = _dataset_with_kept_image(svc, LOCAL_USER)
        with pytest.raises(RuntimeError, match='Ollama could not start'):
            svc.caption_images(LOCAL_USER, ds.id)


def test_describe_image_ollama_surfaces_http_error_body(app, monkeypatch):
    """Ollama explains a 400 in its JSON body; the user-facing RuntimeError must
    carry that exact reason (not just the status), so no log-diving is needed."""
    from app.services import vision_ollama
    monkeypatch.setattr(vision_ollama.requests, 'post',
                        lambda *a, **k: _ErrResp(400, {'error': 'model requires more system memory'}))
    with app.app_context(), pytest.raises(RuntimeError) as ei:
        vision_ollama.describe_image_ollama(_png(), 'p', auto_start_local=True)
    msg = str(ei.value)
    assert 'HTTP 400' in msg
    assert 'model requires more system memory' in msg


def test_describe_image_ollama_surfaces_non_json_error_body(app, monkeypatch):
    """A non-JSON error body (proxy/HTML) must still reach the user as text,
    not collapse to a bare status code."""
    from app.services import vision_ollama
    monkeypatch.setattr(vision_ollama.requests, 'post',
                        lambda *a, **k: _ErrResp(400, None, text='Bad Request: unknown field images',
                                                 json_error=True))
    with app.app_context(), pytest.raises(RuntimeError) as ei:
        vision_ollama.describe_image_ollama(_png(), 'p', auto_start_local=True)
    assert 'Bad Request: unknown field images' in str(ei.value)


def test_describe_image_ollama_reports_status_when_body_empty(app, monkeypatch):
    """Empty body: no dangling 'reason' — just the clean status message."""
    from app.services import vision_ollama
    monkeypatch.setattr(vision_ollama.requests, 'post',
                        lambda *a, **k: _ErrResp(500, None, text='', json_error=True))
    with app.app_context(), pytest.raises(RuntimeError) as ei:
        vision_ollama.describe_image_ollama(_png(), 'p', auto_start_local=True)
    msg = str(ei.value)
    assert msg.strip().endswith('rejected the request (HTTP 500)')


def test_describe_image_ollama_best_effort_logs_reason_and_returns_empty(app, monkeypatch, caplog):
    """Ordinary best-effort call keeps the "" contract on a 400, but the concrete
    reason now reaches the log (previously only the opaque status code did)."""
    from app.services import vision_ollama
    monkeypatch.setattr(vision_ollama.requests, 'post',
                        lambda *a, **k: _ErrResp(400, {'error': 'this model does not support images'}))
    with app.app_context():
        with caplog.at_level('WARNING'):
            out = vision_ollama.describe_image_ollama(_png(), 'p')  # auto_start_local=False
    assert out == ''
    assert 'this model does not support images' in caplog.text


def test_unload_vision_model_resolved_remote_targets_custom_model(app, monkeypatch):
    """No explicit ollama_url still resolves the configured remote endpoint and
    unloads the effective custom model, never the unrelated global model."""
    from app import config
    from app.services import vision_ollama
    calls = []

    class _UnloadResponse:
        status_code = 200

    def _post(url, **kwargs):
        calls.append((url, kwargs))
        return _UnloadResponse()

    monkeypatch.setattr(vision_ollama.requests, 'post', _post)
    with app.app_context():
        config.save_config({
            'ollama': {
                'url': 'http://remote-ollama:11434',
                'vision_model': 'global-vlm:latest',
            },
        })
        assert vision_ollama.unload_vision_model(
            model='custom-vlm:latest') is True

    assert calls == [(
        'http://remote-ollama:11434/api/generate',
        {
            'json': {'model': 'custom-vlm:latest', 'keep_alive': 0},
            'timeout': (10, 30),
        },
    )]


def test_unload_vision_model_bare_local_keeps_fence_semantics(app, monkeypatch):
    """A resolved local URL remains a bare fence release, including the custom
    model filter; no direct POST may bypass ownership/foreign-model protection."""
    from app import config
    from app.services import ollama_gpu_fence, vision_ollama
    releases = []

    def _release(**kwargs):
        releases.append(kwargs)
        return True

    monkeypatch.setattr(ollama_gpu_fence, 'release_owned_models', _release)
    monkeypatch.setattr(
        vision_ollama.requests, 'post',
        lambda *a, **k: (_ for _ in ()).throw(AssertionError('must use local fence')))
    with app.app_context():
        config.save_config({'ollama': {'url': 'http://127.0.0.1:11434'}})
        assert vision_ollama.unload_vision_model() is True
        assert vision_ollama.unload_vision_model(
            model='custom-vlm:latest') is True

    assert releases == [
        {'ollama_url': None, 'model': None},
        {'ollama_url': None, 'model': 'custom-vlm:latest'},
    ]


def test_caption_images_auto_reports_both_backend_failures(app, monkeypatch):
    """Regression for issue #6: in 'auto', JoyCaption unavailable + Ollama rejecting
    the request must surface BOTH reasons — the user otherwise sees only the Ollama
    error and never learns JoyCaption's deps are missing."""
    from app.services import face_dataset_service as svc
    from app.services import vision_ollama
    import app.services.joycaption as jc_mod
    from app.config import LOCAL_USER, save_config

    monkeypatch.setattr(jc_mod, 'is_available', lambda: False)
    monkeypatch.setattr(jc_mod, 'availability',
                        lambda: {'ok': False,
                                 'detail': 'transformers not importable in the ai-toolkit venv'})
    monkeypatch.setattr(vision_ollama.requests, 'post',
                        lambda *a, **k: _ErrResp(400, {'error': 'model does not support images'}))
    with app.app_context():
        # Deps missing in the ai-toolkit venv: an install where JoyCaption was set up.
        save_config({'captioning': {'backend': 'auto'}, 'aitoolkit': {'dir': 'ai-toolkit'}})
        ds, _ = _dataset_with_kept_image(svc, LOCAL_USER)
        with pytest.raises(RuntimeError) as ei:
            svc.caption_images(LOCAL_USER, ds.id)
    msg = str(ei.value)
    assert 'JoyCaption unavailable' in msg and 'transformers' in msg
    assert 'model does not support images' in msg and 'HTTP 400' in msg


def test_vision_ollama_never_raises_when_config_returns_none(app, monkeypatch):
    """cfg.get() returning None for every key (missing/corrupted config section)
    must never surface as an AttributeError from the url.rstrip('/') call --
    the never-raise contract is structural, not dependent on config health. A
    local unload with no LDS-owned model is a successful no-op and must not POST."""
    from app.services import vision_ollama
    post_calls = []

    def _record_then_raise(*args, **kwargs):
        post_calls.append((args, kwargs))
        raise ConnectionError('ollama unreachable')

    monkeypatch.setattr(vision_ollama.cfg, 'get', lambda *a, **k: None)
    monkeypatch.setattr(vision_ollama.requests, 'post', _record_then_raise)
    with app.app_context():
        assert vision_ollama.describe_image_ollama(b'x', 'p') == ''
        assert post_calls == []
        assert vision_ollama.unload_vision_model() is True
        assert post_calls == []


# --- caption_images backend selection ---------------------------------------

def test_caption_images_backend_none_raises(app):
    from app.services import face_dataset_service as svc
    from app.config import LOCAL_USER, save_config
    with app.app_context():
        save_config({'captioning': {'backend': 'none'}})
        ds, _ = _dataset_with_kept_image(svc, LOCAL_USER)
        with pytest.raises(RuntimeError):
            svc.caption_images(LOCAL_USER, ds.id)


def test_caption_images_stores_long_caption_in_full(app, monkeypatch):
    """A long descriptive caption is stored WHOLE — the legacy 800-char slice that cut
    captions mid-sentence (« …a pale, neutral tone, and a ») is gone. Descriptive
    captions are wanted for FLUX/Klein and the backend no longer truncates at 800."""
    from app.services import face_dataset_service as svc
    from app.services import vision_ollama
    from app.config import LOCAL_USER, save_config
    from app.models import FaceDatasetImage

    long_caption = 'a caption word ' * 100  # 1499 chars once stripped, well past the old 800
    assert len(long_caption.strip()) > 800
    monkeypatch.setattr(vision_ollama.requests, 'post',
                        lambda *a, **k: _Resp({'response': long_caption}))
    with app.app_context():
        save_config({'captioning': {'backend': 'ollama'}})
        ds, img = _dataset_with_kept_image(svc, LOCAL_USER)
        n = svc.caption_images(LOCAL_USER, ds.id)
        assert n == 1
        refreshed = svc.db.session.get(FaceDatasetImage, img.id)
        # Full text survives (this leak-free prose passes the cleaner unchanged): no 800 cut.
        assert len(refreshed.caption) > 800
        assert refreshed.caption.endswith('word')


def test_cap_caption_leaves_normal_captions_untouched():
    from app.services import face_dataset_service as svc
    text = 'A calm portrait. Soft light. A pale, neutral tone, and a quiet mood.'
    assert svc._cap_caption(text) == text
    assert svc._cap_caption('  trimmed  ') == 'trimmed'
    assert svc._cap_caption('') == ''
    assert svc._cap_caption(None) == ''


def test_cap_caption_guardrail_cuts_on_sentence_boundary():
    """When the (very high) safety ceiling is actually hit, the cut lands on a sentence
    end — never mid-word — so a stored caption never ends like « …and a »."""
    from app.services import face_dataset_service as svc
    ceiling = svc.CAPTION_MAX_CHARS
    body = 'The subject stands in a bright room. ' * ((ceiling // 37) + 5)
    assert len(body) > ceiling
    out = svc._cap_caption(body)
    assert len(out) <= ceiling
    assert out.endswith('room.')     # whole sentence kept, not a mid-word slice
    assert not out.endswith('roo')


def test_cap_caption_guardrail_falls_back_to_word_boundary():
    """A run-on past the ceiling with no sentence break still never cuts mid-word."""
    from app.services import face_dataset_service as svc
    ceiling = svc.CAPTION_MAX_CHARS
    body = 'word ' * ((ceiling // 5) + 20)  # over the ceiling, no . ! ?
    out = svc._cap_caption(body)
    assert len(out) <= ceiling
    assert out.endswith('word')      # last WHOLE word, never a partial token


def test_caption_images_allows_slow_local_inference(app, monkeypatch):
    from app.services import face_dataset_service as svc
    from app.services import vision_ollama
    from app.config import LOCAL_USER, save_config

    seen = []

    def _describe(*args, **kwargs):
        seen.append(kwargs)
        return 'a caption'

    monkeypatch.setattr(vision_ollama, 'describe_image_ollama', _describe)
    monkeypatch.setattr(vision_ollama, 'unload_vision_model', lambda **kwargs: True)
    with app.app_context():
        save_config({'captioning': {'backend': 'ollama'}})
        ds, _ = _dataset_with_kept_image(svc, LOCAL_USER)
        assert svc.caption_images(LOCAL_USER, ds.id) == 1
    assert seen[0]['timeout'] == (10, 300)
    assert seen[0]['auto_start_local'] is True


def test_caption_images_backend_ollama_never_touches_joycaption(app, monkeypatch):
    """backend='ollama' skips JoyCaption entirely -- the lazy `from .joycaption
    import ...` inside caption_images must never even execute in this mode."""
    from app.services import face_dataset_service as svc
    from app.services import vision_ollama
    import app.services.joycaption as jc_mod
    from app.config import LOCAL_USER, save_config

    def _boom(*a, **k):
        raise AssertionError('joycaption must not be called in ollama-only mode')

    monkeypatch.setattr(jc_mod, 'is_available', _boom)
    monkeypatch.setattr(jc_mod, 'caption_images_joycaption', _boom)
    monkeypatch.setattr(vision_ollama.requests, 'post',
                        lambda *a, **k: _Resp({'response': 'a caption'}))
    with app.app_context():
        save_config({'captioning': {'backend': 'ollama'}})
        ds, _ = _dataset_with_kept_image(svc, LOCAL_USER)
        n = svc.caption_images(LOCAL_USER, ds.id)
        assert n == 1


def test_caption_images_backend_joycaption_skips_ollama_fallback(app, monkeypatch):
    """backend='joycaption' must never fall back to Ollama, even for images
    JoyCaption didn't caption."""
    from app.services import face_dataset_service as svc
    from app.services import vision_ollama
    import app.services.joycaption as jc_mod
    from app.config import LOCAL_USER, save_config
    from app.models import FaceDatasetImage

    def _boom(*a, **k):
        raise AssertionError('ollama must not be called in joycaption-only mode')

    monkeypatch.setattr(vision_ollama.requests, 'post', _boom)
    with app.app_context():
        save_config({'captioning': {'backend': 'joycaption'}})
        ds, img = _dataset_with_kept_image(svc, LOCAL_USER)
        path = svc._img_path(img)
        monkeypatch.setattr(jc_mod, 'is_available', lambda: True)
        monkeypatch.setattr(jc_mod, 'caption_images_joycaption',
                            lambda paths, prompt=None, max_tokens=300, timeout=1800, **kw: {path: 'a joycaption result'})
        n = svc.caption_images(LOCAL_USER, ds.id)
        assert n == 1
        refreshed = svc.db.session.get(FaceDatasetImage, img.id)
        assert refreshed.caption == 'a joycaption result'


def test_caption_images_exposes_joycaption_stage_while_batch_runs(app, monkeypatch):
    from app.services import face_dataset_service as svc
    from app.services import dataset_activity as da
    import app.services.joycaption as jc_mod
    from app.config import LOCAL_USER, save_config

    seen = []
    with app.app_context():
        save_config({'captioning': {'backend': 'joycaption'}})
        ds, img = _dataset_with_kept_image(svc, LOCAL_USER)
        path = svc._img_path(img)
        monkeypatch.setattr(jc_mod, 'is_available', lambda: True)

        def _caption(paths, **kwargs):
            seen.append(da.get(ds.id))
            kwargs['on_progress'](1, len(paths))
            seen.append(da.get(ds.id))
            return {path: 'a joycaption result'}

        monkeypatch.setattr(jc_mod, 'caption_images_joycaption', _caption)
        assert svc.caption_images(LOCAL_USER, ds.id) == 1

    assert seen and seen[0]['kind'] == 'caption'
    assert seen[0]['done'] == 0 and seen[0]['total'] == 1
    assert 'JoyCaption' in seen[0]['detail']
    assert seen[1]['done'] == seen[1]['total'] == 1


def test_caption_images_backend_joycaption_unavailable_raises(app, monkeypatch):
    """backend='joycaption' is an explicit user choice in Settings -- if the
    ai-toolkit venv isn't there (is_available() False), the caller must get a
    clear error, not a silent 0 (only 'auto' is allowed to fall back quietly)."""
    from app.services import face_dataset_service as svc
    import app.services.joycaption as jc_mod
    from app.config import LOCAL_USER, save_config

    monkeypatch.setattr(jc_mod, 'is_available', lambda: False)
    with app.app_context():
        save_config({'captioning': {'backend': 'joycaption'}})
        ds, _ = _dataset_with_kept_image(svc, LOCAL_USER)
        with pytest.raises(RuntimeError):
            svc.caption_images(LOCAL_USER, ds.id)


def _dataset_with_two_kept_images(svc, LOCAL_USER):
    """A FaceDataset with two kept images, each already carrying a (leaking) caption —
    the state the Identity-leak panel targets when it re-captions a single row."""
    from app.models import FaceDatasetImage
    ds = svc.create_dataset(LOCAL_USER, 'SubsetTest', 'subset')
    d = svc._dataset_dir(ds.id)
    os.makedirs(d, exist_ok=True)
    imgs = []
    for i, color in enumerate([(255, 0, 0), (0, 0, 255)]):
        fn = f'kept{i}.webp'
        with open(os.path.join(d, fn), 'wb') as fh:
            fh.write(_png(color))
        img = FaceDatasetImage(dataset_id=ds.id, source='import', status='keep',
                               filename=fn, framing='face', caption='old leaking caption')
        svc.db.session.add(img)
        imgs.append(img)
    svc.db.session.commit()
    return ds, imgs


def test_caption_images_scopes_to_image_ids_subset(app, monkeypatch):
    """The Identity-leak panel's targeted 🔄 Re-caption re-writes ONE image, leaving the
    rest of the dataset untouched — even though both already have captions."""
    from app.services import face_dataset_service as svc
    from app.services import vision_ollama
    from app.config import LOCAL_USER, save_config
    from app.models import FaceDatasetImage

    monkeypatch.setattr(vision_ollama.requests, 'post',
                        lambda *a, **k: _Resp({'response': 'fresh caption'}))
    with app.app_context():
        save_config({'captioning': {'backend': 'ollama'}})
        ds, (img_a, img_b) = _dataset_with_two_kept_images(svc, LOCAL_USER)
        n = svc.caption_images(LOCAL_USER, ds.id, force=True, image_ids=[img_a.id])
        assert n == 1
        assert svc.db.session.get(FaceDatasetImage, img_a.id).caption == 'fresh caption'
        # The image OUTSIDE the subset keeps its original caption verbatim.
        assert svc.db.session.get(FaceDatasetImage, img_b.id).caption == 'old leaking caption'


def test_caption_images_empty_subset_captions_nothing(app, monkeypatch):
    """An empty subset must short-circuit to 0 — never fall through to captioning the
    whole dataset. The vision backend is stubbed to blow up if it is ever reached."""
    from app.services import face_dataset_service as svc
    from app.services import vision_ollama
    from app.config import LOCAL_USER, save_config
    from app.models import FaceDatasetImage

    def _boom(*a, **k):
        raise AssertionError('an empty subset must not caption any image')

    monkeypatch.setattr(vision_ollama.requests, 'post', _boom)
    with app.app_context():
        save_config({'captioning': {'backend': 'ollama'}})
        ds, (img_a, img_b) = _dataset_with_two_kept_images(svc, LOCAL_USER)
        assert svc.caption_images(LOCAL_USER, ds.id, force=True, image_ids=[]) == 0
        assert svc.db.session.get(FaceDatasetImage, img_a.id).caption == 'old leaking caption'
        assert svc.db.session.get(FaceDatasetImage, img_b.id).caption == 'old leaking caption'


def test_caption_route_scopes_and_implies_force(client, app, monkeypatch):
    """{image_ids:[...]} reaches the service scoped, and a targeted call OVERWRITES —
    the route forces even when the body omits force (the leaking captions exist already)."""
    from app.services import face_dataset_service as svc
    seen = {}

    # `report` is the per-engine writer out-dict the route now passes; a targeted pass
    # fills it like any other, so the stand-in has to accept (and answer) it. `outcome`
    # is the other half — what the pass HANDLED without writing (images the engine
    # refused), which the route turns into the "N skipped" clause of its answer.
    def _fake(user, dataset_id, force=False, mode=None, image_ids=None, report=None,
              outcome=None):
        seen.update(force=force, mode=mode, image_ids=image_ids)
        n = len(image_ids or [])
        if report is not None:
            report['ollama'] = n
        if outcome is not None:
            outcome['skipped'] = 0
        return n

    ds_id = client.post('/api/dataset/create',
                        json={'name': 'R', 'trigger_word': 'r'}).get_json()['id']
    monkeypatch.setattr(svc, 'caption_images', _fake)
    resp = client.post(f'/api/dataset/{ds_id}/caption', json={'image_ids': [4, 7]})
    assert resp.status_code == 200 and resp.get_json()['captioned'] == 2
    assert seen == {'force': True, 'mode': None, 'image_ids': [4, 7]}
    # A targeted re-caption reports its writer too — that pass produces captions the
    # user is looking straight at, so it is the last place that may stay anonymous.
    assert resp.get_json()['engines'] == {'ollama': 2}


def test_caption_route_rejects_non_list_image_ids(client, app):
    ds_id = client.post('/api/dataset/create',
                        json={'name': 'R', 'trigger_word': 'r'}).get_json()['id']
    resp = client.post(f'/api/dataset/{ds_id}/caption', json={'image_ids': '4'})
    assert resp.status_code == 400 and 'image_ids' in resp.get_json()['error']


def test_caption_route_subset_503_while_vision_running(client, app):
    """A targeted re-caption is serialized against any other vision/training pass by the
    same GPU window as the batch — it returns 503 GPU busy rather than running concurrently."""
    from app.job_queue import queue_manager
    ds_id = client.post('/api/dataset/create',
                        json={'name': 'R', 'trigger_word': 'r'}).get_json()['id']
    with app.app_context():
        queue_manager._set_system_state('vision_in_progress', True, ttl_seconds=300)
    resp = client.post(f'/api/dataset/{ds_id}/caption', json={'image_ids': [1]})
    assert resp.status_code == 503 and 'GPU busy' in resp.get_json()['error']


def test_caption_images_backend_auto_falls_back_to_ollama(app, monkeypatch):
    """backend='auto' (SRC/default behavior): JoyCaption tried first, Ollama
    fills in whatever it missed."""
    from app.services import face_dataset_service as svc
    from app.services import vision_ollama
    import app.services.joycaption as jc_mod
    from app.config import LOCAL_USER, save_config
    from app.models import FaceDatasetImage

    monkeypatch.setattr(jc_mod, 'is_available', lambda: True)
    monkeypatch.setattr(jc_mod, 'caption_images_joycaption',
                        lambda paths, prompt=None, max_tokens=300, timeout=1800, **kw: {})  # misses everything
    monkeypatch.setattr(vision_ollama.requests, 'post',
                        lambda *a, **k: _Resp({'response': 'ollama caption'}))
    with app.app_context():
        save_config({'captioning': {'backend': 'auto'}})
        ds, img = _dataset_with_kept_image(svc, LOCAL_USER)
        n = svc.caption_images(LOCAL_USER, ds.id)
        assert n == 1
        refreshed = svc.db.session.get(FaceDatasetImage, img.id)
        assert refreshed.caption == 'ollama caption'


# --- Problem A (issue #6): metadata-free JPEG at the Ollama seam -------------
# Ollama's server-side image decoder (stb_image on llama.cpp GGUF runners; Go's
# image.Decode on the native engine) can't read WebP on many builds, so a WebP payload
# fails with HTTP 400 "Failed to load image or audio file". describe_image_ollama now
# re-encodes every decodable source to a bounded, EXIF/XMP-free JPEG before base64,
# because the configured Ollama endpoint is an external disclosure boundary.

def test_describe_image_ollama_reencodes_webp_payload_to_jpeg(app, monkeypatch):
    """The bytes that actually leave for Ollama must be JPEG when the source is WebP —
    proving the fix works regardless of the Ollama/runner version."""
    from app.services import vision_ollama
    cap = _CapturePost()
    monkeypatch.setattr(vision_ollama.requests, 'post', cap)
    with app.app_context():
        vision_ollama.describe_image_ollama(_webp(), 'describe this')
    sent = cap.sent_image_bytes()
    assert sent[:3] == b'\xff\xd8\xff', 'payload image should be JPEG, not WebP'
    # And it must be a valid, decodable JPEG (not a corrupted re-wrap).
    with Image.open(io.BytesIO(sent)) as im:
        assert im.format == 'JPEG'


def test_describe_image_ollama_reencodes_webp_with_alpha_flattens_on_white(app, monkeypatch):
    """A WebP with alpha must flatten to opaque RGB JPEG (no alpha channel that a JPEG
    can't hold, no crash)."""
    from app.services import vision_ollama
    cap = _CapturePost()
    monkeypatch.setattr(vision_ollama.requests, 'post', cap)
    with app.app_context():
        vision_ollama.describe_image_ollama(_webp(mode='RGBA', color=(0, 200, 0, 128)),
                                            'describe this')
    sent = cap.sent_image_bytes()
    assert sent[:3] == b'\xff\xd8\xff'
    with Image.open(io.BytesIO(sent)) as im:
        assert im.mode == 'RGB'


def test_describe_image_ollama_sanitizes_small_jpeg_payload(app, monkeypatch):
    """Even a small JPEG is a fresh outbound derivative, never the camera bytes."""
    from app.services import vision_ollama
    src = _jpeg()
    cap = _CapturePost()
    monkeypatch.setattr(vision_ollama.requests, 'post', cap)
    with app.app_context():
        vision_ollama.describe_image_ollama(src, 'describe this')
    sent = cap.sent_image_bytes()
    assert sent != src and sent[:3] == b'\xff\xd8\xff'
    with Image.open(io.BytesIO(sent)) as image:
        assert image.size == (64, 64) and not image.getexif()


def test_describe_image_ollama_sanitizes_small_png_payload(app, monkeypatch):
    """PNG metadata is also kept local: Ollama receives a clean JPEG instead."""
    from app.services import vision_ollama
    src = _png()
    cap = _CapturePost()
    monkeypatch.setattr(vision_ollama.requests, 'post', cap)
    with app.app_context():
        vision_ollama.describe_image_ollama(src, 'describe this')
    sent = cap.sent_image_bytes()
    assert sent != src and sent[:3] == b'\xff\xd8\xff'
    with Image.open(io.BytesIO(sent)) as image:
        assert image.size == (64, 64) and not image.getexif()


@pytest.mark.parametrize('fmt', ['JPEG', 'PNG'])
def test_describe_image_ollama_bounds_large_jpeg_and_png_payload(app, monkeypatch, fmt):
    """Raw preserved masters cannot make a massive base64 caption payload."""
    from app.services import vision_ollama
    raw = io.BytesIO()
    Image.new('RGB', (2000, 1000), (20, 110, 220)).save(raw, fmt)
    cap = _CapturePost()
    monkeypatch.setattr(vision_ollama.requests, 'post', cap)
    with app.app_context():
        vision_ollama.describe_image_ollama(raw.getvalue(), 'describe this')
    with Image.open(io.BytesIO(cap.sent_image_bytes())) as image:
        assert image.format == 'JPEG'
        assert max(image.size) == vision_ollama._OLLAMA_MAX_SIDE


def test_describe_image_ollama_bakes_exif_and_strips_it_from_request(app, monkeypatch):
    """The request carries upright pixels only: no camera EXIF remains outbound."""
    from app.services import vision_ollama
    source = Image.new('RGB', (40, 20), (220, 80, 30))
    exif = source.getexif()
    exif[274] = 6
    exif[271] = 'Private Camera'
    raw = io.BytesIO()
    source.save(raw, 'JPEG', quality=95, subsampling=0, exif=exif)
    cap = _CapturePost()
    monkeypatch.setattr(vision_ollama.requests, 'post', cap)
    with app.app_context():
        vision_ollama.describe_image_ollama(raw.getvalue(), 'describe this')
    sent = cap.sent_image_bytes()
    assert b'Exif' not in sent and b'Private Camera' not in sent
    with Image.open(io.BytesIO(sent)) as image:
        assert image.format == 'JPEG' and image.size == (20, 40)
        assert not image.getexif()


def test_ensure_ollama_decodable_fails_closed_on_non_image(app):
    """A non-image blob is never forwarded verbatim to a configured endpoint."""
    from app.services import vision_ollama
    with app.app_context():
        assert vision_ollama._ensure_ollama_decodable(b'not an image') is None


def test_unsafe_or_invalid_image_never_reaches_ollama_request(app, monkeypatch):
    """Fail closed before base64/network: no raw EXIF marker can leave the host."""
    from app.services import vision_ollama

    # A header-only 180 MP PNG: Pillow can identify dimensions without pixel
    # bytes, so this proves our header guard short-circuits before `load()`.
    ihdr = struct.pack('>IIBBBBB', 18000, 10000, 8, 2, 0, 0, 0)
    png = (b'\x89PNG\r\n\x1a\n' + struct.pack('>I', len(ihdr)) + b'IHDR' + ihdr
           + b'\0\0\0\0' + b'Private Camera GPS marker')
    calls = []
    monkeypatch.setattr(vision_ollama.requests, 'post',
                        lambda *a, **k: calls.append((a, k)) or _Resp())
    with app.app_context():
        assert vision_ollama._ensure_ollama_decodable(png) is None
        assert vision_ollama.describe_image_ollama(png, 'describe') == ''
    assert calls == []


# --- Problem B (issue #6): JoyCaption live stderr streaming ------------------
# The first run silently downloads the ~7 GB model; capture_output=True hid all stderr
# until the process ended, so the app log looked frozen. It is now streamed line-by-line.

class _FakeStdin:
    def write(self, data):
        return len(data)

    def close(self):
        pass


class _FakeStdout:
    """The service now streams stdout line by line (`for raw in proc.stdout`), so the stand-in
    is iterable over its lines; `.read()` stays for any caller that still bulk-reads."""
    def __init__(self, text):
        self._text = text

    def read(self):
        return self._text

    def __iter__(self):
        return iter(self._text.splitlines(keepends=True))


class _FakePopen:
    """Minimal Popen stand-in: hands the drain threads pre-buffered stdout/stderr and a
    wait() that can raise TimeoutExpired exactly once (a killed process reaps cleanly)."""
    def __init__(self, stderr_lines, stdout_text, returncode=0, wait_raises=None):
        self.stdin = _FakeStdin()
        self.stdout = _FakeStdout(stdout_text)
        self.stderr = iter(stderr_lines)
        self.returncode = returncode
        self._wait_raises = wait_raises
        self._waited = False
        self.killed = False

    def wait(self, timeout=None):
        if self._wait_raises is not None and not self._waited:
            self._waited = True
            raise self._wait_raises
        return self.returncode

    def kill(self):
        self.killed = True


def _prep_joycaption(monkeypatch, jc, tmp_path):
    img = tmp_path / 'a.webp'
    img.write_bytes(_webp())
    monkeypatch.setattr(jc, 'is_available', lambda: True)
    monkeypatch.setattr(jc.cfg, 'aitoolkit_path', lambda k: str(tmp_path / str(k)))
    return str(img)


def test_joycaption_streams_stderr_to_log_live(app, monkeypatch, caplog, tmp_path):
    import app.services.joycaption as jc
    img = _prep_joycaption(monkeypatch, jc, tmp_path)
    stderr_lines = [
        '[joycaption] first run: downloading model (~7 GB) from Hugging Face …\n',
        '[joycaption] model loaded\n',
        '[joycaption] 1/1 ok (42 chars)\n',
    ]
    stdout_text = json.dumps({'captions': {img: 'a caption'}, 'errors': {}}) + '\n'
    monkeypatch.setattr(jc.subprocess, 'Popen',
                        lambda *a, **k: _FakePopen(stderr_lines, stdout_text))
    diagnostics = {}
    with app.app_context():
        with caplog.at_level('INFO'):
            out = jc.caption_images_joycaption([img], diagnostics_out=diagnostics)
    assert out == {img: 'a caption'}
    # Every subprocess stderr line reached the app log live (not only at the end).
    assert 'first run: downloading model' in caplog.text
    assert 'model loaded' in caplog.text
    assert diagnostics == {'returncode': 0, 'timed_out': False,
                           'stderr_tail': [line.rstrip('\n') for line in stderr_lines]}


def test_joycaption_reflects_stage_markers_into_activity(app, monkeypatch, tmp_path):
    import app.services.joycaption as jc
    from app.services import dataset_activity as da
    img = _prep_joycaption(monkeypatch, jc, tmp_path)
    seen = []
    real_progress = da.progress

    def _spy(token, **kw):
        if kw.get('detail'):
            seen.append(kw['detail'])
        return real_progress(token, **kw)

    monkeypatch.setattr(da, 'progress', _spy)
    stderr_lines = [
        '[joycaption] first run: downloading model (~7 GB) …\n',
        'Downloading shards:  40%|####      | 2/5\n',   # raw HF tqdm -> log only
        '[joycaption] model loaded\n',
    ]
    stdout_text = json.dumps({'captions': {img: 'cap'}, 'errors': {}})
    monkeypatch.setattr(jc.subprocess, 'Popen',
                        lambda *a, **k: _FakePopen(stderr_lines, stdout_text))
    with app.app_context():
        da.reset()
        token = da.begin(1, 'caption', total=1)
        out = jc.caption_images_joycaption([img], activity_token=token)
    assert out == {img: 'cap'}
    # The controlled [joycaption] markers were reflected into the UI stage…
    assert any('first run: downloading' in d for d in seen)
    assert any('model loaded' in d for d in seen)
    # …but the noisy raw tqdm line was NOT (log only), keeping the UI detail readable.
    assert not any('Downloading shards' in d for d in seen)


def test_joycaption_timeout_returns_empty_and_logs_first_run_hint(app, monkeypatch, caplog, tmp_path):
    import app.services.joycaption as jc
    img = _prep_joycaption(monkeypatch, jc, tmp_path)
    stderr_lines = ['[joycaption] first run: downloading model (~7 GB) …\n']
    fake = _FakePopen(stderr_lines, '',
                      wait_raises=subprocess.TimeoutExpired(cmd='joycaption', timeout=1))
    monkeypatch.setattr(jc.subprocess, 'Popen', lambda *a, **k: fake)
    diagnostics = {}
    with app.app_context():
        with caplog.at_level('ERROR'):
            out = jc.caption_images_joycaption([img], timeout=1, diagnostics_out=diagnostics)
    assert out == {}
    assert fake.killed, 'a timed-out subprocess must be killed'
    # The timeout message explains the first-run download so the user knows to re-run.
    assert '7 GB' in caplog.text and 'resume' in caplog.text.lower()
    assert diagnostics['timed_out'] is True
    assert diagnostics['stderr_tail'] == [stderr_lines[0].rstrip('\n')]


def test_joycaption_video_sdk_reports_worker_failure_without_losing_captions(
        app, monkeypatch, tmp_path):
    """The Video reader calls this exact SDK API with diagnostics_out."""
    import app.services.joycaption as jc
    from lds_sdk.video_host import joycaption as video_jc
    img = _prep_joycaption(monkeypatch, jc, tmp_path)
    secret = 'hf_' + 'exampletoken' * 3
    tail = [f'Loading shard {i}\n' for i in range(30)]
    tail.append(f'RuntimeError: download rejected with {secret}\n')
    stdout = json.dumps({'path': img, 'caption': 'A person standing.'}) + '\n'
    stdout += json.dumps({'path': 'unreadable.webp', 'error': 'image cannot be read'})
    monkeypatch.setattr(jc.subprocess, 'Popen',
                        lambda *a, **k: _FakePopen(tail, stdout, returncode=1))
    diagnostics, errors = {}, {}
    with app.app_context():
        result = video_jc.caption_images_joycaption(
            [img], diagnostics_out=diagnostics, errors_out=errors)
    assert result == {img: 'A person standing.'}
    assert errors == {'unreadable.webp': 'image cannot be read'}
    assert diagnostics['returncode'] == 1
    assert diagnostics['timed_out'] is False
    assert len(diagnostics['stderr_tail']) == 25
    assert diagnostics['stderr_tail'][-1] == 'RuntimeError: download rejected with ***'
    assert secret not in str(diagnostics)


@pytest.mark.parametrize('available,has_paths', [(False, True), (True, False)])
def test_joycaption_no_worker_clears_stale_diagnostics(app, monkeypatch, tmp_path,
                                                   available, has_paths):
    import app.services.joycaption as jc
    img = _prep_joycaption(monkeypatch, jc, tmp_path)
    monkeypatch.setattr(jc, 'is_available', lambda: available)
    def no_worker(*args, **kwargs):
        pytest.fail('unavailable JoyCaption must not start a process')
    monkeypatch.setattr(jc.subprocess, 'Popen', no_worker)
    diagnostics = {'returncode': 1, 'timed_out': True, 'stderr_tail': ['old failure']}
    with app.app_context():
        assert jc.caption_images_joycaption([img] if has_paths else [],
                                            diagnostics_out=diagnostics) == {}
    assert diagnostics == {'returncode': None, 'timed_out': False, 'stderr_tail': []}


def test_joycaption_start_failure_is_available_to_the_video_reader(app, monkeypatch, tmp_path):
    import app.services.joycaption as jc
    img = _prep_joycaption(monkeypatch, jc, tmp_path)
    def failed_start(*args, **kwargs):
        raise OSError('caption worker could not start')
    monkeypatch.setattr(jc.subprocess, 'Popen', failed_start)
    diagnostics = {}
    with app.app_context():
        assert jc.caption_images_joycaption([img], diagnostics_out=diagnostics) == {}
    assert diagnostics == {'returncode': None, 'timed_out': False,
                           'stderr_tail': ['caption worker could not start']}


# --- graceful caption-batch cancellation ------------------------------------

def _dataset_with_n_kept_images(svc, LOCAL_USER, n=3):
    """A FaceDataset with ``n`` kept, uncaptioned images backed by real files."""
    from app.models import FaceDatasetImage
    ds = svc.create_dataset(LOCAL_USER, 'CancelTest', 'cancel')
    d = svc._dataset_dir(ds.id)
    os.makedirs(d, exist_ok=True)
    imgs = []
    for i in range(n):
        fn = f'kept{i}.webp'
        with open(os.path.join(d, fn), 'wb') as fh:
            fh.write(_png((10 * i % 255, 0, 0)))
        img = FaceDatasetImage(dataset_id=ds.id, source='import', status='keep',
                               filename=fn, framing='face')
        svc.db.session.add(img)
        imgs.append(img)
    svc.db.session.commit()
    return ds, imgs


def test_caption_batch_stops_at_image_boundary_keeps_written(app, monkeypatch):
    """A stop requested mid-batch takes effect at the NEXT image boundary: the images
    already captioned keep their captions, the rest stay uncaptioned, and the model is
    unloaded (GPU freed) exactly like a normal finish."""
    from app.services import face_dataset_service as svc
    from app.services import vision_ollama
    from app.services import dataset_activity as da
    from app.config import LOCAL_USER, save_config
    from app.models import FaceDatasetImage

    unloaded = []
    monkeypatch.setattr(vision_ollama, 'unload_vision_model',
                        lambda *a, **k: unloaded.append(True))
    with app.app_context():
        save_config({'captioning': {'backend': 'ollama'}})
        ds, imgs = _dataset_with_n_kept_images(svc, LOCAL_USER, n=3)

        calls = {'n': 0}

        def _post(*a, **k):
            calls['n'] += 1
            # The user hits Stop while the 2nd image is being captioned: the batch is
            # live, so the request is honoured and the loop breaks before image 3.
            if calls['n'] == 2:
                assert da.request_cancel(ds.id) is True
            return _Resp({'response': f'caption {calls["n"]}'})

        monkeypatch.setattr(vision_ollama.requests, 'post', _post)
        n = svc.caption_images(LOCAL_USER, ds.id)

        # Two images inferred and written; the third never touched.
        assert n == 2
        assert calls['n'] == 2
        captions = [svc.db.session.get(FaceDatasetImage, i.id).caption for i in imgs]
        assert sum(1 for c in captions if c) == 2
        assert sum(1 for c in captions if not c) == 1
        # Model freed and the indicator ended, just like a normal finish…
        assert unloaded == [True]
        assert da.get(ds.id) is None
        # …but the stop flag is still armed so the route learns the pass was stopped.
        assert da.cancel_requested(ds.id) is True


def test_request_cancel_is_idempotent_and_needs_a_live_batch(app):
    """Double-Stop while the same batch runs re-arms (True both times); with no live
    cancellable batch, request_cancel refuses (the route maps that to 409)."""
    from app.services import dataset_activity as da
    with app.app_context():
        da.reset()
        assert da.request_cancel(123) is False           # nothing running
        token = da.begin(123, 'caption', total=3)
        assert da.request_cancel(123) is True             # first Stop
        assert da.request_cancel(123) is True             # idempotent second Stop
        assert da.cancel_requested(123) is True
        assert da.get(123)['cancelling'] is True          # UI flips to "Stopping…"
        da.end(token)


def test_begin_disarms_a_stale_cancel_flag(app):
    """A leaked arm (a prior run that armed then died before consuming) must never
    cancel a fresh batch: begin() of a cancellable kind disarms it."""
    from app.services import dataset_activity as da
    with app.app_context():
        da.reset()
        token = da.begin(7, 'caption', total=2)
        da.request_cancel(7)
        da.end(token)                       # crash path: flag left armed, never consumed
        assert da.cancel_requested(7) is True
        token2 = da.begin(7, 'caption', total=2)   # a fresh run starts…
        assert da.cancel_requested(7) is False     # …with a clean slate
        da.end(token2)


def test_caption_cancel_route_404_409_and_stopped_report(app, client, monkeypatch):
    """The cancel endpoint: 404 for an unknown dataset, 409 when nothing is running,
    and a real mid-batch stop reports stopped=True with the honest captioned count —
    with the per-dataset flag consumed by the time the route returns."""
    from app.services import face_dataset_service as svc
    from app.services import vision_ollama
    from app.services import dataset_activity as da
    from app.config import LOCAL_USER, save_config

    monkeypatch.setattr(vision_ollama, 'unload_vision_model', lambda *a, **k: None)
    with app.app_context():
        save_config({'captioning': {'backend': 'ollama'}})
        ds, imgs = _dataset_with_n_kept_images(svc, LOCAL_USER, n=3)
        dsid = ds.id

    # Unknown dataset → 404; a real dataset with no running batch → 409.
    assert client.post('/api/dataset/999999/caption/cancel').status_code == 404
    r409 = client.post(f'/api/dataset/{dsid}/caption/cancel')
    assert r409.status_code == 409

    calls = {'n': 0}

    def _post(*a, **k):
        # The GPU vision window also POSTs (to free ComfyUI VRAM) — count only the
        # actual Ollama caption calls, which carry the image in their JSON payload.
        if not (k.get('json') or {}).get('images'):
            return _Resp({'response': ''})
        calls['n'] += 1
        if calls['n'] == 2:
            da.request_cancel(dsid)   # in-memory registry, no app context needed
        return _Resp({'response': f'caption {calls["n"]}'})

    monkeypatch.setattr(vision_ollama.requests, 'post', _post)
    resp = client.post(f'/api/dataset/{dsid}/caption', json={})
    body = resp.get_json()
    assert resp.status_code == 200
    assert body['stopped'] is True
    assert body['captioned'] == 2
    # The route consumed the flag on the way out — a later run starts clean.
    with app.app_context():
        assert da.cancel_requested(dsid) is False


def _joy_paths(tmp_path, n):
    """n real image files on disk (the service filters out non-existent paths up front)."""
    out = []
    for i in range(n):
        p = tmp_path / f'img{i}.webp'
        p.write_bytes(_webp())
        out.append(str(p))
    return out


def test_joycaption_batch_streams_and_stops_on_cancel(app, monkeypatch, tmp_path):
    """The JoyCaption batch is interruptible: stdout is streamed per image, so a
    should_cancel that trips mid-batch KILLS the subprocess and keeps the captions already
    produced. Regression guard for 'Stop does nothing while JoyCaption runs' — the whole
    batch used to run to the end because it was a single uninterruptible subprocess."""
    import app.services.joycaption as jc

    pa, pb, pc = _joy_paths(tmp_path, 3)
    stdout_text = '\n'.join([
        json.dumps({'i': 1, 'path': pa, 'caption': 'first caption'}),
        json.dumps({'i': 2, 'path': pb, 'caption': 'second caption'}),
        json.dumps({'i': 3, 'path': pc, 'caption': 'third caption'}),
        json.dumps({'captions': {pa: 'first caption', pb: 'second caption',
                                 pc: 'third caption'}, 'errors': {}}),
    ]) + '\n'
    err_lines = ['[joycaption] model loaded\n', '[joycaption] 1/3 ok (13 chars)\n',
                 '[joycaption] 2/3 ok (14 chars)\n']

    proc = _FakePopen(err_lines, stdout_text)
    monkeypatch.setattr(jc, 'is_available', lambda: True)
    monkeypatch.setattr(jc.cfg, 'aitoolkit_path', lambda k: str(tmp_path / str(k)))
    monkeypatch.setattr(jc.subprocess, 'Popen', lambda *a, **k: proc)

    state = {'calls': 0}

    def should_cancel():
        state['calls'] += 1
        return state['calls'] >= 2      # trip right after the 2nd caption lands

    with app.app_context():
        out = jc.caption_images_joycaption([pa, pb, pc], prompt='p',
                                           should_cancel=should_cancel)

    assert proc.killed is True                          # the batch was actually stopped
    assert out == {pa: 'first caption', pb: 'second caption'}   # partial KEPT
    assert pc not in out                                # never captioned


def test_joycaption_batch_without_cancel_hook_streams_all(app, monkeypatch, tmp_path):
    """No should_cancel → the streamed batch collects every per-image caption (the new
    line-by-line stdout path returns the same result the old end-of-run parse did)."""
    import app.services.joycaption as jc

    pa, pb = _joy_paths(tmp_path, 2)
    stdout_text = '\n'.join([
        json.dumps({'i': 1, 'path': pa, 'caption': 'cap a'}),
        json.dumps({'i': 2, 'path': pb, 'caption': 'cap b'}),
        json.dumps({'captions': {pa: 'cap a', pb: 'cap b'}, 'errors': {}}),
    ]) + '\n'

    monkeypatch.setattr(jc, 'is_available', lambda: True)
    monkeypatch.setattr(jc.cfg, 'aitoolkit_path', lambda k: str(tmp_path / str(k)))
    monkeypatch.setattr(jc.subprocess, 'Popen', lambda *a, **k: _FakePopen([], stdout_text))

    progress = []
    with app.app_context():
        out = jc.caption_images_joycaption(
            [pa, pb], prompt='p', on_progress=lambda d, t: progress.append((d, t)))

    assert out == {pa: 'cap a', pb: 'cap b'}
    assert progress == [(1, 2), (2, 2)]


@pytest.mark.parametrize('backend', ['joycaption', 'auto'])
def test_caption_paths_progress_arrives_before_worker_finishes(
        app, monkeypatch, tmp_path, backend):
    from app.services import face_dataset_service as svc, joycaption as jc, vision_llm
    import threading

    pa, pb = _joy_paths(tmp_path, 2)
    monkeypatch.setattr(jc, 'is_available', lambda: True)
    monkeypatch.setattr(jc.cfg, 'aitoolkit_path', lambda k: str(tmp_path / str(k)))
    monkeypatch.setattr(vision_llm, 'describe_image', lambda *a, **k: 'fallback caption')
    monkeypatch.setattr(vision_llm, 'unload_vision_model', lambda *a, **k: None)
    progress, during_stream, persisted = [], [], []
    caller = threading.get_ident()

    def stream():
        yield json.dumps({'i': 1, 'path': pa, 'caption': 'first caption'}) + '\n'
        during_stream.append(list(progress))
        # Duplicate events and the final aggregate must not count twice.
        yield json.dumps({'i': 1, 'path': pa, 'caption': 'first caption'}) + '\n'
        yield json.dumps({'i': 2, 'path': pb, 'error': 'unreadable'}) + '\n'
        yield json.dumps({'captions': {pa: 'first caption'}, 'errors': {pb: 'unreadable'}})

    proc = _FakePopen([], '')
    proc.stdout = stream()
    monkeypatch.setattr(jc.subprocess, 'Popen', lambda *a, **k: proc)
    with app.app_context():
        out = svc.caption_paths(
            [pa, pb], backend=backend,
            progress=lambda d, t: progress.append((d, t)),
            on_caption=lambda *a: persisted.append((threading.get_ident(), a[0])))
    assert during_stream == [[(0, 2), (1, 2)]]
    assert [d for d, _ in progress] == sorted(d for d, _ in progress)
    assert all(t == 2 and d <= t for d, t in progress)
    assert persisted == [(caller, p) for p in out]
    assert out[pa] == 'first caption'
    if backend == 'auto':
        assert out[pb] == 'fallback caption'
        assert progress[-1] == (2, 2)


def test_joycaption_progress_error_does_not_lose_captions(app, monkeypatch, tmp_path):
    from app.services import joycaption as jc
    pa = _prep_joycaption(monkeypatch, jc, tmp_path)
    proc = _FakePopen([], json.dumps({'path': pa, 'caption': 'kept caption'}))
    monkeypatch.setattr(jc.subprocess, 'Popen', lambda *a, **k: proc)

    def broken_progress(*args):
        raise RuntimeError('activity unavailable')

    with app.app_context():
        assert jc.caption_images_joycaption([pa], on_progress=broken_progress) == {
            pa: 'kept caption'}
