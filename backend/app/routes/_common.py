"""Helpers shared by more than one route blueprint."""
import json
import logging

from flask import jsonify, request
from sqlalchemy.exc import IntegrityError

from .. import capabilities
from ..gpu_window import GpuBusyError
from ..job_queue import (ComfyUIRecoveryRequired, auto_resolve_comfyui_barrier,
                         require_comfyui_enqueue_ready)
from ..services import readiness_usage
from ..services.vision_ollama import LocalOllamaFenceError
from ..usage_statistics import record_operation_error, record_refusal
from ..operation_errors import LocalLlmUnavailable

logger = logging.getLogger(__name__)


# Every write route reads its body with `get_json(silent=True) or {}`: a body that
# does not parse becomes an EMPTY one, so the route runs with no input, saves, and
# answers 200 while the value the caller sent is simply absent. The natural way to
# hit it is a raw Windows path in a hand-written body (`"C:\ai-toolkit"` — `\a` is
# not a JSON escape), which is exactly how it was reported: a settings save that
# said OK and stored nothing.
#
# Rather than convert ~110 call sites (and depend on the next one remembering),
# the parse is made strict once, at the request boundary: an unreadable body never
# reaches a view, so it can never be mistaken for an empty one. The call sites keep
# their `or {}` — past this guard it only means "no body", which stays legitimate.
_STRICT_JSON_METHODS = frozenset({'POST', 'PUT', 'PATCH', 'DELETE'})

# The two previews that DELIBERATELY degrade instead of refusing: both carry
# unsaved editor state and answer while the user is mid-keystroke, where showing
# the currently-effective value beats showing 'error' (see their docstrings).
# Anything that persists or starts work is strict — no exceptions.
_TOLERANT_JSON_ENDPOINTS = frozenset({
    'settings.post_prompt_preview',      # composed prompt for one shot
    'bank.bank_flag_preview',            # flag counts for unsaved thresholds
})


def reject_unparsable_json_body():
    """Refuse an /api write whose body is present but is not valid JSON (400).

    Registered as an app-wide ``before_request``. Multipart uploads are skipped
    (their body is files, not JSON) and an ABSENT body is skipped — many POSTs
    legitimately carry none. Everything else that arrives on a write method is
    body the caller meant us to read, so failing to read it must be said out loud
    and must leave every file untouched.
    """
    if request.method not in _STRICT_JSON_METHODS:
        return None
    if not request.path.startswith('/api/'):
        return None
    if request.endpoint in _TOLERANT_JSON_ENDPOINTS:
        return None
    if (request.mimetype or '').lower().startswith('multipart/'):
        return None
    raw = request.get_data(cache=True).strip()
    if not raw:
        return None
    if request.mimetype != 'application/json' and not raw.startswith((b'{', b'[')):
        # Not declared as JSON and not shaped like it: a genuine form body
        # (`engine=flux&batch_id=3` — /dataset/<id>/ref/edit/keep still accepts
        # one, and studio's uploads fall back to multipart). Accusing it of being
        # invalid JSON would be a fresh bug, not a fix. A body that DOES start
        # like JSON was meant as JSON whatever header carried it — `curl -d`
        # sends form-urlencoded by default, which is precisely how a
        # hand-written body arrives here.
        return None
    try:
        json.loads(raw.decode('utf-8'))
    except UnicodeDecodeError:
        return jsonify({'error': 'Invalid JSON body: it is not valid UTF-8 text.'}), 400
    except ValueError as e:
        msg = f'Invalid JSON body: {e}'
        if b'\\' in raw:
            # The overwhelmingly common cause on this app's audience, and the one
            # the error alone never explains: a pasted Windows path.
            msg += (' — backslashes in Windows paths must be escaped '
                    r'("C:\\ai-toolkit", not "C:\ai-toolkit").')
        return jsonify({'error': msg}), 400
    return None


def _map_error(e: Exception):
    """Map a service/vision exception to a Flask (body, status) tuple.
    Unrecognized exceptions are re-raised (-> 500, a real bug)."""
    record_operation_error(e)
    if isinstance(e, GpuBusyError):
        return jsonify({'error': 'GPU busy', 'detail': str(e)}), 503
    if isinstance(e, ValueError):
        return jsonify({'error': str(e)}), 400
    if isinstance(e, LocalOllamaFenceError):
        # The one refusal that carries its own remedy: the model in the way can
        # be unloaded with the user's consent, and it often goes away on its own
        # (Ollama's idle unload). A code — not a sentence to string-match —
        # tells the UI it may offer both instead of ending the story here.
        return jsonify({'error': str(e), 'code': 'ollama_fence_blocked'}), 409
    if isinstance(e, LocalLlmUnavailable):
        # The local vision engine is missing, stopped, without its model, or failed.
        # `cause` is closed (LocalLlmUnavailable.CAUSES): the UI turns it into the
        # one link that fixes it (Setup's local-LLM step) instead of a dead end.
        return jsonify({'error': str(e), 'code': 'local_llm_unavailable',
                        'cause': e.cause, 'fix': e.fix}), 409
    if isinstance(e, RuntimeError):
        return jsonify({'error': str(e)}), 409
    if isinstance(e, IntegrityError):
        # A referential-integrity conflict (e.g. deleting a row a legacy DB still
        # references without ON DELETE CASCADE). The service belt should keep this
        # from happening, but map it to a clear 409 rather than a bare 500 as a
        # last resort — and log the raw error so a real defect is never swallowed.
        logger.warning('database integrity error: %s', e, exc_info=True)
        return jsonify({'error': 'This action conflicts with related data that '
                                 'still references it. Please retry; if it keeps '
                                 'failing, restart the app and report it.'}), 409
    raise e


def _require_comfyui(*, force=False):
    """None if ComfyUI is reachable, else the (body, status) 409 to return.
    Shared by studio.py and datasets.py's lora-test routes that actually enqueue
    a ComfyUI job (run/resume) — read-only/history/DB-only routes stay ungated.

    It asks ComfyUI and ComfyUI only. This gate used to read the answer out of
    `capabilities.probe()`, the whole-app probe the Setup screen runs — bank
    scoring, JoyCaption, the watermark and mask imports, the video lane… — which
    is cached 30 s and costs 24 s cold (measured: 9 s of it the scoring import,
    7 s JoyCaption). Nobody launches twice in 30 s, so every click on Generate,
    in the image studio and in the video one, paid seconds before the row was
    even written, and the routes that passed `force=True` paid the full probe
    every time. The ComfyUI probe alone answers in about 30 ms, with the same
    status/hint wording the engine cards show. `force` is kept for the callers'
    signatures: the answer is always fresh now, so it means nothing more."""
    del force
    comfy = capabilities.probe_comfyui()
    if not comfy.get('ok'):
        # Two causes, two sentences: "not reachable / check the URL" was returned
        # for a ComfyUI that was up and merely slow to enumerate itself, which sent
        # the user to re-check a URL that was correct. capabilities publishes WHICH
        # it is; the wording lives there so this 409 and the engine cards agree.
        slow = comfy.get('status') == 'slow'
        record_refusal(readiness_usage.comfyui_reason(comfy.get('status')))
        return jsonify({'error': ('ComfyUI is answering too slowly' if slow
                                  else 'ComfyUI is not reachable'),
                        'hint': comfy.get('hint') or 'Check the URL in Settings'}), 409
    return None


def _require_no_stalled_comfyui():
    """Structured route guard for the durable ComfyUI recovery barrier.

    The moment of refusal is also the best moment to check whether the barrier
    is still real: the user is here, ComfyUI is presumably back (that is what
    the message told them to do), and a prompt id ComfyUI no longer knows is
    proof the remote job is gone. So try the provable clear once before
    refusing — the barrier survives every unprovable case untouched, which is
    what keeps this safe.
    """
    try:
        require_comfyui_enqueue_ready()
    except ComfyUIRecoveryRequired as first:
        e = first
        if auto_resolve_comfyui_barrier() is not None:
            try:
                require_comfyui_enqueue_ready()
                return None
            except ComfyUIRecoveryRequired as retried:
                e = retried  # another barrier appeared meanwhile: still refuse
        record_refusal('comfyui_restart_needed')
        return jsonify({
            'ok': False,
            'code': 'comfyui_recovery_required',
            'error': str(e),
        }), 409
    return None


_STUDIO_FAMILY_LABELS = {'zimage': 'Z-Image', 'sdxl': 'SDXL', 'krea': 'Krea 2 Turbo',
                         'flux': 'FLUX.1', 'flux2klein': 'FLUX.2 Klein',
                         'anima': 'Anima', 'qwenimage21': 'Qwen-Image 2.1',
                         'ideogram46': 'Ideogram 4.6'}


_UNREADABLE_NODE = ('This happens when a model folder is moved or deleted while ComfyUI is '
                    'running: restart ComfyUI. If it persists, the ComfyUI log names the cause.')

# The Krea 2 Turbo Studio's three model files are the ones Setup's Krea actions
# install. The base its graph names when nothing is on disk (krea2_turbo.json's
# own default) is not the file Setup fetches, so a missing file is shown where
# Setup puts it, with the action that puts it there.
_KREA_SETUP_ACTIONS = {'diffusion model': 'krea_model', 'text encoder': 'krea_text_encoder',
                       'VAE': 'krea_vae'}


def _krea_setup_files(files):
    from ..setup_installer import model_download_spec
    out = []
    for entry in files:
        action = _KREA_SETUP_ACTIONS.get(entry.get('kind')) if isinstance(entry, dict) else None
        spec = model_download_spec(action) if action else None
        if spec is None:
            out.append(entry)
            continue
        name = str(entry.get('path') or '').replace('\\', '/').rsplit('/', 1)[-1]
        if action != 'krea_model' and name.lower() != spec['dest'][-1].lower():
            out.append(entry)   # a file the user chose, not the one Setup installs
            continue
        entry = {**entry, 'path': 'models/' + '/'.join(spec['dest']), 'setup_action': action}
        if action == 'krea_model':
            entry.setdefault('hint', 'Any Krea 2 Turbo build in a krea-named folder of '
                                     'models/diffusion_models works too.')
        if entry not in out:
            out.append(entry)
    return out


def _studio_missing_response(e):
    """Turn a StudioAssetsMissing into a structured 409 (same spirit as Klein's
    missing-models 409): a human message + the itemized file/node lists the front
    lists in a banner, so the user knows WHY the grid can't run instead of watching
    every tile fail silently.

    LDS provides what it can: Z-Image's three model files are one-click downloads
    in the Studio's model banner and in Settings (services.trained_image_models),
    so its message names those downloads before manual placement, which stays
    right for a file a setting pins. A missing custom node names its pack, and a
    pack LDS provides (an `install_action` hint) points at its Install button.
    Shared by the per-dataset run and the comparison run."""
    fam = _STUDIO_FAMILY_LABELS.get(e.family, e.family)
    invalid = getattr(e, 'invalid_files', None) or []
    record_refusal(readiness_usage.missing_reason(
        files=e.missing_files, invalid=invalid, nodes=e.missing_nodes), model_family=e.family)
    files = _krea_setup_files(e.missing_files) if e.family == 'krea' else e.missing_files
    msg = f"The {fam} test pipeline can't run. "
    if files:
        if e.family == 'zimage':
            where = ('download them from the Test Studio or Settings → Image engines → Test Studio '
                     'image models, or place them')
        elif any(isinstance(f, dict) and f.get('setup_action') for f in files):
            where = ('Setup installs them: open Setup, then Install Krea 2 Edit on its install '
                     'screen. Or place them')
        else:
            where = 'place them'
        msg += (f"{len(files)} required model file(s) are missing — {where} "
                f"at the shown path(s) inside your ComfyUI folder. ")
    if invalid:
        # Present-but-unloadable: the file is on disk but is not real weights (e.g. an
        # HTML licence-gate page saved as .safetensors, or a truncated download).
        msg += (f"{len(invalid)} model file(s) are present but not real weights "
                f"(an HTML download page saved as .safetensors, or a truncated "
                f"download) — delete and re-download them. ")
    node_packs, unreadable = [], []
    if e.missing_nodes:
        # Name WHAT to install for the nodes we recognise (pack + ComfyUI-Manager
        # search term + URL), so the user doesn't have to reverse-map a class_type.
        from ..services.lora_test_studio import studio_missing_node_hints
        from ..utils.comfyui import node_description_fails
        from ..utils.trained_image_workflows import REQUIRED_NODES
        # A node ComfyUI has but cannot describe is not a node to install or an old
        # ComfyUI: it comes back with a restart, so it is told apart before any advice.
        unreadable = [name for name in e.missing_nodes if node_description_fails(name)]
        absent = [name for name in e.missing_nodes if name not in unreadable]
        node_packs = studio_missing_node_hints(absent)
        from ..utils.trained_image_workflows import IDEOGRAM_MIN_COMFYUI, IDEOGRAM_SCHEDULER_ALPHA
        core = set().union(*REQUIRED_NODES.values()) | {'EmptyFlux2LatentImage', IDEOGRAM_SCHEDULER_ALPHA}
        native_missing = [name for name in absent if name in core]
        if native_missing and e.family == 'ideogram46':
            msg += f'Ideogram 4.6 needs ComfyUI {IDEOGRAM_MIN_COMFYUI} or newer. '
        if unreadable:
            msg += (f"ComfyUI has {', '.join(unreadable)} but cannot describe "
                    f"{'it' if len(unreadable) == 1 else 'them'}. {_UNREADABLE_NODE} ")
        if absent:
            msg += f"{len(absent)} required ComfyUI node(s) are missing. "
        if native_missing:
            msg += 'Update ComfyUI to add its built-in nodes, then restart ComfyUI. '
        for h in node_packs:
            if h.get('setup_action'):
                # A pack the installed Video/Live plugin installs itself.
                msg += (f"For “{h['class_type']}”, install “{h['pack']}” in one click from Setup, "
                        "then restart ComfyUI. ")
            elif h.get('install_action') and h.get('url'):
                msg += (f"For “{h['class_type']}”, install “{h['pack']}” in one click under "
                        "“Fix missing ComfyUI nodes”, then restart ComfyUI. ")
            elif h.get('url'):
                msg += (f"For “{h['class_type']}”, install “{h['pack']}” via ComfyUI-Manager "
                        f"({h['url']}). ")
            else:
                msg += (f"For “{h['class_type']}”, install “{h['pack']}” from "
                        f"{h.get('setup', 'Setup')}, then restart ComfyUI. ")
        node_packs += [{'class_type': name, 'pack': 'a ComfyUI restart',
                        'unavailable': _UNREADABLE_NODE} for name in unreadable]
        node_packs += [{'class_type': name, 'pack': 'ComfyUI', 'core': True}
                       for name in native_missing]
    msg += "Then relaunch the test."
    # The banner names what is missing; the log must too, or a refusal that clears
    # itself (a ComfyUI restart) leaves nothing to explain it afterwards.
    logger.warning('%s test pipeline refused: files=%s invalid=%s nodes=%s, of which ComfyUI '
                   'cannot describe %s', e.family,
                   [f.get('path') if isinstance(f, dict) else f for f in e.missing_files],
                   [f.get('path') if isinstance(f, dict) else f for f in invalid],
                   e.missing_nodes, unreadable)
    return jsonify({'ok': False, 'error': msg,
                    'studio_missing': {'family': e.family,
                                       'files': files,
                                       'invalid': invalid,
                                       'nodes': e.missing_nodes,
                                       'node_packs': node_packs}}), 409


def _studio_arch_mismatch_response(e):
    """Turn a StudioArchMismatch into a structured 409 (same spirit as
    _studio_missing_response): a selected checkpoint's REAL architecture, read
    from its header, is not the Studio family's — ComfyUI would silently drop it
    and render every tile as if the LoRA were off. Tell the user WHICH Studio /
    family the file actually belongs to instead of letting the grid run blank."""
    fam = _STUDIO_FAMILY_LABELS.get(e.family, e.family)
    det = _STUDIO_FAMILY_LABELS.get(e.detected, e.detected)
    name = (e.checkpoint or '').replace('\\', '/').rsplit('/', 1)[-1]
    msg = (f"“{name}” is a {det} LoRA, but this is the {fam} Studio — "
           f"ComfyUI would silently drop it and every tile would render as if the "
           f"LoRA were off. Test it in the {det} Studio, or re-deploy it under the "
           f"{det} family.")
    return jsonify({'ok': False, 'error': msg,
                    'studio_arch_mismatch': {'family': e.family,
                                             'detected': e.detected,
                                             'checkpoint': e.checkpoint}}), 409
