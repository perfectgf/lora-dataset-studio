"""Shared Ollama vision captioning helper.

Single responsibility: run one robust vision pass on an image via Ollama and
return the caption text. Ordinary best-effort calls return "" on failure;
caption batches that request local auto-start receive a clear exception if the
server still cannot caption. Lifted from the parent project's seedance_routes extraction so both
the classify/caption passes of the face-dataset service can reuse it without
duplicating the Qwen3-VL quirks.
"""
from __future__ import annotations
from ..timeout_settings import network_timeout

import base64
import logging
import os as _os

import requests

from .. import config as cfg
from . import vision_image

logger = logging.getLogger(__name__)


def _ollama_url() -> str:
    # Total accessor: cfg.get() can return None (missing/corrupted config
    # section) and callers rstrip('/') the result unconditionally -- this
    # must never hand back None, or the never-raise contract below breaks.
    return cfg.get('ollama.url') or 'http://127.0.0.1:11434'


def _ollama_error_detail(exc: Exception) -> str:
    """Pull Ollama's own explanation out of a failed request. Ollama always
    answers a rejected /api/generate with a JSON body ({"error": "..."}) — e.g.
    a model with no image support, an architecture an older Ollama can't load, or
    a model that isn't pulled — but requests' HTTPError carries only the status
    line, so the reason is on the attached Response, not the exception string.

    Returns '' when there is no HTTP response at all (a connection/timeout error,
    where `exc.response` is None) so the caller can tell "Ollama rejected this"
    (has a body) from "Ollama was unreachable" (no response). Never raises."""
    resp = getattr(exc, 'response', None)
    if resp is None:
        return ''
    try:
        body = resp.json()
    except Exception:
        body = None
    if isinstance(body, dict):
        msg = (body.get('error') or '').strip()
        if msg:
            return msg
    # Non-JSON body, or JSON without an 'error' key: fall back to the raw text so
    # the user still sees *something* actionable rather than a bare status code.
    try:
        text = (resp.text or '').strip()
    except Exception:
        text = ''
    return text[:300]


def _ollama_reject_message(exc: Exception) -> str:
    """User-facing one-liner when Ollama actively REJECTED a request (the server
    answered with a 4xx/5xx). '' when the failure wasn't an HTTP rejection (e.g. a
    connection error, which has no response/status) — the caller then keeps its
    unreachable/restart handling. Shape: 'Ollama rejected the request (HTTP 400):
    <exact error>' so the user can act without opening the log."""
    status = getattr(getattr(exc, 'response', None), 'status_code', None)
    if status is None:
        return ''
    detail = _ollama_error_detail(exc)
    return (f'Ollama rejected the request (HTTP {status}): {detail}' if detail
            else f'Ollama rejected the request (HTTP {status})')


# Ollama decodes the image bytes SERVER-SIDE before handing pixels to the model.
# Which decoder runs depends on the model's runtime: the llama.cpp runner (used by the
# GGUF vision models most users pull, e.g. huihui_ai/qwen3-vl-abliterated) loads images
# with stb_image, which handles JPEG/PNG/BMP/GIF/TGA but NOT WebP; Ollama's native Go
# engine only decodes the formats registered in image.Decode (gif/jpeg/png) unless the
# build blank-imports x/image/webp. Dataset masters may now stay JPEG/PNG/WebP/BMP and
# the Studio "Describe" pass can still produce WebP, so on those builds a WebP request
# fails with HTTP 400 "Failed to load image or audio file" (the exact llama.cpp reject) —
# issue #6, theotherbox122 on Ollama 0.32.0. Every decodable image is re-encoded at this
# The image gate moved to vision_image so a second provider cannot skip or
# reimplement it: it is what makes captioning a pixel-only disclosure (fresh JPEG,
# no EXIF/XMP/GPS, bounded side, fail-closed). Both names below are kept because
# the suite refers to them by name; the behaviour is unchanged.
_OLLAMA_MAX_SIDE = vision_image.VISION_MAX_SIDE


def _ensure_ollama_decodable(image_bytes: bytes) -> bytes | None:
    """Return image bytes Ollama's server-side decoder can definitely read."""
    return vision_image.ensure_vision_safe_jpeg(image_bytes, provider='vision_ollama')


def get_vision_model() -> str:
    """Resolve the Ollama vision model: env ``VISION_OLLAMA_MODEL`` > config
    ``ollama.vision_model`` (defaults to 'huihui_ai/qwen3-vl-abliterated:8b-instruct', see
    config.DEFAULTS — the ABLITERATED/uncensored Qwen3-VL, needed because the vanilla
    'qwen3-vl:8b' refuses to describe the NSFW concept datasets this app captions).
    CRITICAL: use the '-instruct' tag, NOT plain ':8b' (which resolves to the THINKING
    variant). The Thinking model reasons out loud in the response on caption/omission tasks
    ("So the shot type is... Wait, is that the shared element?") - benchmarked 2/8 usable vs
    8/8 for -instruct, and ~8x slower (13s vs 1.6s/image). The 30b-a3b-instruct ties -instruct
    on quality at 3x the VRAM, so -instruct is the default; upgrade via config without code."""
    env = (_os.environ.get('VISION_OLLAMA_MODEL') or '').strip()
    if env:
        return env
    return cfg.get('ollama.vision_model') or 'huihui_ai/qwen3-vl-abliterated:8b-instruct'


class LocalOllamaFenceError(RuntimeError):
    """A local inference lost its verified Vision GPU ownership."""
    usage_error_code = 'busy'
    usage_error_reason = 'ollama_fence_blocked'



def _admit_local_ollama(url, model, keep_alive=None) -> None:
    """Record a local request and renew its outer Vision ownership when present.

    `keep_alive` is passed through so the fence can write down how long THIS
    residency is meant to last: that claim is what lets a restarted LDS
    recognise its own warm model instead of fencing itself out of it.
    """
    from . import ollama_gpu_fence
    scope = ollama_gpu_fence.mark_before_generate(url, model, keep_alive=keep_alive)
    if scope == 'blocked':
        raise LocalOllamaFenceError(ollama_gpu_fence.blocked_message())
    if scope != 'local':
        return
    from ..gpu_window import renew_gpu_exclusive_vision_window, vision_window_is_owned
    if vision_window_is_owned() and not renew_gpu_exclusive_vision_window():
        raise LocalOllamaFenceError(
            'The Vision GPU window expired before Ollama could start safely.')


def describe_frames_ollama(frames, prompt, *,
                           ollama_url: str | None = None,
                           model: str | None = None,
                           num_predict: int = 600,
                           num_ctx: int = 8192,
                           keep_alive: str | int = '5m',
                           think: bool | None = None,
                           timeout: tuple[float, float] | float = (10, 300)) -> str:
    """N frames of ONE shot -> a caption, or '' best-effort — the video door of
    :func:`describe_image_ollama`.

    One request, ``images`` carrying the whole sequence: verified on this
    machine (2026-09-01 refutation bench) — qwen3-vl through Ollama 0.32 takes
    16 frames in a single generate call and answers in full. Every frame passes
    the same safety gate as a single image; an unreadable frame is DROPPED with
    a log rather than sinking the shot, and no readable frame at all returns ''.

    ``temperature`` is 0, unlike the image door's 0.3: these are training
    captions, and a caption that changes between two identical runs makes every
    A/B about the footage unreadable. ``keep_alive`` defaults to a batch-shaped
    '5m' — a caption pass is never an isolated call — and the pass gives the
    VRAM back via unload_vision_model() when it ends."""
    b64s = []
    for fb in frames:
        prepared = _ensure_ollama_decodable(fb)
        if prepared is None:
            logger.warning('vision_ollama: a frame was unsafe or unreadable — dropped')
            continue
        b64s.append(base64.b64encode(prepared).decode('ascii'))
    if not b64s:
        return ''
    try:
        url = (ollama_url or _ollama_url()).rstrip('/')
        model_name = model or get_vision_model()
        payload = {
            'model': model_name,
            'prompt': prompt,
            'images': b64s,
            'stream': False,
            'options': {'temperature': 0, 'num_ctx': int(num_ctx),
                        'num_predict': int(num_predict)},
            'keep_alive': keep_alive,
        }
        if think is not None:          # the top-level switch, as in generate_text_ollama
            payload['think'] = bool(think)
        _admit_local_ollama(url, model_name, keep_alive=keep_alive)
        resp = requests.post(f'{url}/api/generate', json=payload, timeout=network_timeout(timeout, processing=True))
        resp.raise_for_status()
        data = resp.json()
        caption = (data.get('response') or '').strip()
        if caption:
            return caption
        thinking = (data.get('thinking') or '').strip()
        if thinking:
            # The thinking-variant rescue describe_image_ollama documents: the
            # answer is the tail of the trace when `response` came back empty.
            parts = [p.strip() for p in thinking.split('\n\n') if p.strip()]
            return parts[-1] if parts else thinking
        return ''
    except LocalOllamaFenceError:
        raise
    except Exception as e:  # noqa: BLE001 — best-effort, like the image door
        logger.warning('vision_ollama: describe_frames failed: %s', e)
        return ''


def describe_image_ollama(image_bytes: bytes, prompt: str, *,
                          ollama_url: str | None = None,
                          model: str | None = None,
                          num_predict: int = 800,
                          num_ctx: int = 8192,
                          repeat_penalty: float = 1.1,
                          prefer_json: bool = False,
                          fmt: str | None = None,
                          keep_alive: str | int = 0,
                          auto_start_local: bool = False,
                          think: bool | None = None,
                          timeout: tuple[float, float] | float = (10, 120)) -> str:
    """Describe an image via Ollama vision. Returns the caption text, or "" on
    failure for ordinary best-effort calls. With ``auto_start_local=True``, a
    stopped local server is started once and a persistent failure raises
    operation_errors.LocalLlmUnavailable (a RuntimeError) naming what is missing.

    `timeout` is a (connect, read) tuple by default: fail fast (10s) when Ollama
    is unreachable so a caller never hangs, but allow a long read (120s) for a
    cold model load + inference. Pass a single float to use it for both phases.

    Model variant matters: the default is now the `-instruct` tag (NON-thinking) — it
    answers directly, no reasoning trace, so a modest `num_predict` suffices. The
    `-thinking` / plain `:8b` variant instead ALWAYS emits a `thinking` trace (~900-1400
    tokens) that can't be skipped (think:false / `/no_think` are ignored by that
    checkpoint); with it, `num_predict` must be large enough to cover the thinking AND the
    answer (>=5000) or the response comes back empty with `done_reason=length`. We still
    fall back to the tail of `thinking` when `response` is empty (harmless with instruct —
    that field is empty — and correct for the thinking variant). `num_ctx` defaults to 8192
    so a long answer (plus any thinking trace) fits in context.

    keep_alive defaults to 0, unloading the model after this call to release VRAM.
    Batches should pass a duration such as 5m to keep it loaded between images,
    then call unload_vision_model() at batch end to return VRAM to ComfyUI.

    `think` (None: not sent) is Ollama's top-level switch, as in
    generate_text_ollama. A HYBRID model honours it where the thinking
    checkpoint above does not: measured 2026-09-06 on Qwen3.8-27B with an
    image, think:false answered in five sentences with an empty `thinking`,
    and the same call without it spent the whole budget reasoning INSIDE
    `response` (done_reason=length) — a trace the fallback below cannot tell
    from an answer, and which the motion writer then read as the still.
    """
    prepared = _ensure_ollama_decodable(image_bytes)
    if prepared is None:
        # This deliberately happens before base64 / requests.post. A malformed
        # Bank master must behave like an unavailable vision result, not become a
        # raw-byte egress to a remote endpoint or provoke an auto-start retry.
        logger.warning('vision_ollama: describe skipped: image is unsafe or unreadable')
        return ''
    try:
        url = (ollama_url or _ollama_url()).rstrip('/')
        model_name = model or get_vision_model()
        # Every valid source was converted above to a bounded, metadata-free JPEG.
        # Without this, WebP dataset bytes hit HTTP 400 "Failed to load image or
        # audio file" on llama.cpp-backed runners (issue #6).
        b64 = base64.b64encode(prepared).decode('ascii')
        payload = {
            'model': model_name,
            'prompt': prompt,
            'images': [b64],
            'stream': False,
            'options': {'temperature': 0.3, 'num_ctx': int(num_ctx),
                        'num_predict': int(num_predict),
                        'repeat_penalty': float(repeat_penalty)},
            'keep_alive': keep_alive,
        }
        # `format='json'` constrains the response to valid JSON (Ollama grammar) —
        # stops the abliterated model from rambling prose instead of the object.
        if fmt:
            payload['format'] = fmt
        if think is not None:
            payload['think'] = bool(think)
        _admit_local_ollama(url, model_name, keep_alive=keep_alive)
        resp = requests.post(f'{url}/api/generate', json=payload, timeout=network_timeout(timeout, processing=True))
        resp.raise_for_status()
        data = resp.json()
        caption = (data.get('response') or '').strip()
        thinking = (data.get('thinking') or '').strip()
        # JSON callers: the structured object may land in EITHER `response` or
        # `thinking` (this checkpoint is non-deterministic about it). Return the
        # FULL field that contains an object so the caller's JSON extractor can
        # pull it out — the last-paragraph heuristic below would truncate it.
        if prefer_json:
            for cand in (caption, thinking):
                if '{' in cand:
                    return cand
            return caption or thinking
        if caption:
            return caption
        if thinking:
            done_reason = data.get('done_reason')
            logger.info('vision_ollama: response empty, falling back to thinking (done_reason=%s)',
                        done_reason)
            parts = [p.strip() for p in thinking.split('\n\n') if p.strip()]
            if not parts:
                return thinking
            # Graceful fallback: when the answer was truncated (done_reason='length')
            # the model never emitted a clean `response`, and the usable description is
            # the tail of a LONG thinking trace. Returning only the final paragraph
            # there collapses the scene to one sentence, so when the trace is genuinely
            # long we keep the last few paragraphs instead. A short trace's last
            # paragraph is already the whole answer, so we leave that case unchanged.
            if done_reason == 'length' and len(parts) > 3:
                return '\n\n'.join(parts[-3:])
            return parts[-1]
        return ''
    except LocalOllamaFenceError:
        raise
    except Exception as e:
        # If Ollama answered with a 4xx/5xx it told us WHY in the body — carry that
        # exact reason into both the log and the user-facing error. '' when the
        # failure had no HTTP response (connection/timeout), leaving the existing
        # unreachable/restart handling untouched.
        reject = _ollama_reject_message(e)
        if auto_start_local:
            from ..operation_errors import LocalLlmUnavailable
            from . import ollama_control
            # A rejection means the server DID answer, so starting a stopped server
            # can't fix it — surface Ollama's own reason now instead of retrying
            # into the same wall and reporting a generic "no caption after restart".
            if reject:
                logger.warning('vision_ollama: %s', reject)
                status = getattr(getattr(e, 'response', None), 'status_code', None)
                if status == 404:
                    # What Ollama answers for a model it does not have. Its own
                    # words ("try pulling it first") never said where to pull it.
                    raise LocalLlmUnavailable(
                        ollama_control.model_not_pulled_sentence(model_name),
                        'model_missing', ollama_control.pull_fix(model_name)) from e
                raise LocalLlmUnavailable(reject, 'failed') from e
            ready = ollama_control.ensure_captioning_ready(model=model_name)
            if not ready.get('ok'):
                raise LocalLlmUnavailable(ready.get('error') or 'Ollama is unavailable',
                                          ready.get('cause') or 'stopped',
                                          ready.get('fix')) from e
            retried = describe_image_ollama(
                image_bytes, prompt, ollama_url=ollama_url, model=model,
                num_predict=num_predict, num_ctx=num_ctx,
                repeat_penalty=repeat_penalty, prefer_json=prefer_json, fmt=fmt,
                keep_alive=keep_alive, auto_start_local=False, think=think, timeout=timeout)
            if not retried:
                if isinstance(e, requests.Timeout):
                    raise LocalLlmUnavailable(
                        f'Ollama is running and has {model_name}, but it did not answer in '
                        'time — the first image loads the model, which can take minutes on '
                        'a busy or small graphics card. Try again; if it keeps happening, '
                        'pick a smaller vision model in Settings ▸ Local tools.',
                        'timeout') from e
                raise LocalLlmUnavailable(
                    'Ollama did not return a caption after restart — check the configured '
                    'vision model and the application log.', 'failed') from e
            return retried
        # Best-effort call: contract is to return "" — but still log the concrete
        # reason (previously only the opaque status code reached the log).
        logger.warning('vision_ollama: describe skipped: %s', reject or e)
        return ''


def generate_text_ollama(prompt: str, *,
                         ollama_url: str | None = None,
                         model: str | None = None,
                         num_predict: int = 400,
                         num_ctx: int = 4096,
                         repeat_penalty: float = 1.1,
                         keep_alive: str | int = 0,
                         strict: bool = False,
                         temperature: float = 0.3,
                         top_p: float | None = None,
                         top_k: int | None = None,
                         min_p: float | None = None,
                         presence_penalty: float | None = None,
                         think: bool | None = None,
                         stop: list[str] | None = None,
                         timeout: tuple[float, float] | float = (10, 120)) -> str:
    """Text-only generation via the SAME Ollama model as the vision seam (no image
    attached). Used to derive a SHORT caption from an already-stored long one — a pure
    text transform, so no GPU-heavy vision decode and no reason to pull in a second model.
    Reusing the abliterated Qwen3-VL matters: a vanilla text model would refuse to
    shorten the NSFW captions this app produces. Returns the text, or "" best-effort on
    any failure (the caller degrades to keeping the long caption). Same response/thinking
    extraction as describe_image_ollama so the -instruct answer is read correctly.

    `strict=True` for a caller that has no degraded mode and must TELL the user why:
    the refusal keeps its own wording instead of collapsing to "". Silently returning
    "" makes every distinct cause — the local fence holding a model loaded outside LDS,
    an unreachable daemon, a missing model — arrive at the UI as the one message the
    empty string can justify ("the model returned nothing"), which sends the user to
    check a Settings value that was never the problem. The batch captioner keeps the
    default: it has a long caption to fall back on, so a failure there is not an error."""
    try:
        url = (ollama_url or _ollama_url()).rstrip('/')
        model_name = model or get_vision_model()
        payload = {
            'model': model_name,
            'prompt': prompt,
            'stream': False,
            'options': {'temperature': float(temperature), 'num_ctx': int(num_ctx),
                        'num_predict': int(num_predict),
                        'repeat_penalty': float(repeat_penalty)},
            'keep_alive': keep_alive,
        }
        # Only when asked for. A creative caller wants a warm, nucleus-sampled
        # answer and a hard stop before the model starts reviewing its own work;
        # the captioners want neither, and their payload stays the one they were
        # measured on.
        if top_p is not None:
            payload['options']['top_p'] = float(top_p)
        if top_k is not None:
            payload['options']['top_k'] = int(top_k)
        if min_p is not None:
            payload['options']['min_p'] = float(min_p)
        if presence_penalty is not None:
            payload['options']['presence_penalty'] = float(presence_penalty)
        # `think` is a top-level key, not an option: it switches a hybrid
        # model's reasoning off (or on) for THIS call. A plain instruct model
        # accepts the flag and ignores it — Ollama only rejects `think: true`
        # on a model that cannot think.
        if think is not None:
            payload['think'] = bool(think)
        if stop:
            payload['options']['stop'] = list(stop)
        _admit_local_ollama(url, model_name, keep_alive=keep_alive)
        resp = requests.post(f'{url}/api/generate', json=payload, timeout=network_timeout(timeout, processing=True))
        resp.raise_for_status()
        data = resp.json()
        caption = (data.get('response') or '').strip()
        if caption:
            return caption
        thinking = (data.get('thinking') or '').strip()
        if thinking:
            parts = [p.strip() for p in thinking.split('\n\n') if p.strip()]
            return parts[-1] if parts else thinking
        return ''
    except Exception as e:
        reason = _ollama_reject_message(e) or str(e)
        logger.warning('vision_ollama: text generate skipped: %s', reason)
        if strict:
            # Keep the fence's own exception TYPE, not just its sentence: the
            # route turns that type into a machine-readable code, which is what
            # lets the UI offer the unload button instead of printing a wall of
            # text the user can only read.
            if isinstance(e, LocalOllamaFenceError):
                raise
            raise RuntimeError(reason) from e
        return ''


def unload_vision_model(*, ollama_url: str | None = None, model: str | None = None) -> bool:
    """Release all LDS-owned local Vision models and verify their absence.

    For a configured remote Ollama endpoint, no local GPU is involved, so this
    keeps the old targeted best-effort semantics but still requires a strict
    successful HTTP acknowledgement. Local ownership is delegated to the fence:
    a bare call releases every tracked custom model, not just today's default.
    """
    try:
        url = ollama_url or _ollama_url()
        if not isinstance(url, str) or not url.strip():
            raise ValueError('invalid Ollama URL')
        url = url.rstrip('/')
    except Exception as exc:
        logger.warning('vision_ollama: unload url/model resolution failed: %s', exc)
        return False

    from . import ollama_gpu_fence
    # With no explicit endpoint a batch's finally must release every local LDS
    # model it used, including a custom model that differs from current Settings.
    # A RESOLVED remote endpoint must still be passed to the fence so it returns
    # None and lets the targeted remote keep_alive=0 POST below run. For a resolved
    # local endpoint, keep the bare-call "all LDS-owned local models" behavior.
    scope, _ = ollama_gpu_fence._endpoint_scope(url)
    fence_url = url if ollama_url is not None or scope == 'remote' else None
    released = ollama_gpu_fence.release_owned_models(
        ollama_url=fence_url,
        model=model)
    if released is not None:
        if released:
            from .vision_keepalive import forget_lease
            forget_lease()
        return released

    # Remote Ollama: it cannot contend with this machine's ComfyUI GPU. Keep the
    # request narrowly targeted and never use the local residency registry.
    payload = {'model': model or get_vision_model(), 'keep_alive': 0}
    for attempt in (1, 2):
        try:
            response = requests.post(f'{url}/api/generate', json=payload, timeout=network_timeout((10, 30)))
            status = getattr(response, 'status_code', None)
            if type(status) is int and 200 <= status < 300:
                from .vision_keepalive import forget_lease
                forget_lease()
                return True
            logger.warning('vision_ollama: remote unload attempt %d returned invalid/non-2xx status %r',
                           attempt, status)
        except Exception as exc:
            logger.warning('vision_ollama: remote unload attempt %d failed: %s', attempt, exc)
    return False
