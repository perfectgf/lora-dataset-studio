"""Face Dataset Maker API — create/list/get + generate (API-engine or Klein
fan-out) + import/classify/caption (Qwen3-VL) + curation + crop + export ZIP.

No login — single local user (`cfg.LOCAL_USER`). Vision-dependent routes borrow
the GPU-exclusive window (`gpu_exclusive_vision_window`) so a vision pass never
fights ComfyUI for the single GPU.
"""
import contextlib
import logging
import os
import tempfile
import uuid

from flask import Blueprint, request, jsonify, send_file, send_from_directory, current_app
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.utils import safe_join

from ..config import LOCAL_USER
from .. import config as cfg
from ..gpu_window import gpu_exclusive_vision_window
from ..services import face_dataset_service as svc
from ..services import dataset_activity
from ..services.dataset_storage import dataset_path, ensure_dataset_dir
from ..services import dataset_thumbs
from ..services import lora_test_studio as lts
from ..services import readiness_usage
from ..services import studio_grid_export as sge
from ..services.face_variations import (NSFW_VARIATION_CATALOG, VARIATION_CATALOG,
                                        is_nsfw_label, select_preset,
                                        normalize_subject_type, variation_catalog,
                                        nsfw_variation_catalog, presets_for,
                                        preset_meta_for, all_catalog_labels,
                                        sanitize_custom_shots,
                                        MAX_CUSTOM_SHOTS_PER_SUBJECT)
from ..utils.comfyui import (KREA_ALLOWED_SAMPLERS, KREA_ALLOWED_SCHEDULERS,
                            KREA_SAMPLER_PRESETS, get_krea_loras)
from ._common import (_map_error, _require_comfyui, _require_no_stalled_comfyui,
                      _studio_arch_mismatch_response, _studio_missing_response)

logger = logging.getLogger(__name__)

bp = Blueprint('datasets', __name__, url_prefix='/api')

_PRESET_NAMES = ('balanced_25', 'zimage_12', 'balanced_multiformat',
                 'face_focused', 'fullbody_focused', 'body_emphasis')


def _uploaded_archive_stream(file_storage):
    """Return a rewound, seekable upload stream after enforcing an operator-set
    file cap (there is none by default).

    The upload is already a temporary file on the data drive (see
    ArchiveAwareRequest).  Reading the FileStorage here would needlessly copy the
    complete archive back into RAM.
    """
    stream = file_storage.stream
    try:
        stream.seek(0, os.SEEK_END)
        size = stream.tell()
        stream.seek(0)
    except (AttributeError, OSError, ValueError) as exc:
        raise ValueError('uploaded archive is not seekable') from exc
    cap = current_app.config.get('DATASET_ARCHIVE_MAX_UPLOAD_BYTES')
    if cap and size > int(cap):
        raise RequestEntityTooLarge()
    return stream


def _zip_download(write_zip, filename):
    """Build a seekable ZIP with bounded RAM, then let WSGI stream it.

    The spool must outlive this function: send_file consumes it only after the
    view returns.  Response.close owns normal cleanup; the except path handles a
    writer/send_file failure before a response exists.
    """
    spool = tempfile.SpooledTemporaryFile(
        max_size=int(current_app.config['DATASET_ARCHIVE_SPOOL_MEMORY_BYTES']),
        mode='w+b')
    try:
        write_zip(spool)
        size = spool.tell()
        spool.seek(0)
        response = send_file(spool, mimetype='application/zip', as_attachment=True,
                             download_name=filename)
        response.content_length = size
        response.call_on_close(spool.close)
        return response
    except Exception:
        spool.close()
        raise


@bp.post('/dataset/create')
def dataset_create():
    data = request.get_json(silent=True) or {}
    name, trigger = (data.get('name') or '').strip(), (data.get('trigger_word') or '').strip()
    # A style LoRA has no trigger — it tints every image once loaded, so there's
    # nothing to type in a prompt (create_dataset() auto-generates a unique
    # zsty_<id> placeholder for it). Character/concept datasets still need one:
    # it's the token the user types to summon them. Without this kind check the
    # blanket "trigger required" below rejected an empty-trigger style create
    # even though the UI (and the service layer) advertise it as optional.
    kind = svc.normalize_kind(data.get('kind'))
    if not name or (not trigger and kind != 'style'):
        return jsonify({'error': 'name and trigger_word are required'}), 400
    try:
        ds = svc.create_dataset(LOCAL_USER, name, trigger, kind=data.get('kind'),
                                concept_desc=data.get('concept_desc'),
                                train_type=data.get('train_type'),
                                fidelity=data.get('fidelity'),
                                prompt_suffix=data.get('prompt_suffix'),
                                prompt_suffixes=data.get('prompt_suffixes'),
                                subject_type=data.get('subject_type'))
    except ValueError as e:
        # concept dataset without a concept description -> 400 (not a 500)
        return jsonify({'error': str(e)}), 400
    return jsonify({'ok': True, 'id': ds.id})


@bp.post('/dataset/<int:dataset_id>/fidelity')
def dataset_set_fidelity(dataset_id):
    """Toggle face-only vs full-body fidelity. Affects FUTURE captions (re-caption
    to apply), the composition target and the import crop default."""
    data = request.get_json(silent=True) or {}
    ok = svc.set_fidelity(LOCAL_USER, dataset_id, data.get('fidelity'))
    return (jsonify({'ok': True}), 200) if ok else (jsonify({'error': 'not found'}), 404)


@bp.post('/dataset/<int:dataset_id>/train-type')
def dataset_set_train_type(dataset_id):
    """Change a dataset's target model family (Z-Image/SDXL/Krea) after creation.
    Dataset metadata — NOT ai-toolkit-gated, so you can organize the menu even
    before training is configured. Keeps the TrainingPanel and the grouped menu in sync."""
    data = request.get_json(silent=True) or {}
    try:
        ok = svc.set_train_type(LOCAL_USER, dataset_id, data.get('train_type'))
    except ValueError as e:
        return _map_error(e)
    return (jsonify({'ok': True}), 200) if ok else (jsonify({'error': 'not found'}), 404)


@bp.post('/dataset/<int:dataset_id>/settings')
def dataset_update_settings(dataset_id):
    """Edit name / trigger word / (concept) description / KIND after creation. Changing
    the trigger needs no re-caption (it's prepended at export), but it IS the on-disk
    naming key, so the artefacts it already produced — deployed LoRAs, run folder,
    export, job config — are renamed with it and the rows naming them are repointed;
    the response carries `trigger_rename` {ok, files, rows, conflicts} for the UI, and
    the edit is refused (409) while a run is live. Changing a concept
    dataset's description resets the caption avoid-list cache; re-caption to apply it
    to existing captions (response flags concept_desc_changed for the UI hint).
    Changing the **kind** (character/concept/style) flips the caption strategy and the
    visible panels without deleting anything; response flags kind_changed + previous_kind
    so the UI can nudge a re-caption. It is refused (409) while a training run, a batch
    or an in-flight generation is live on the dataset.
    Also edits the creative-direction prompt suffixes (global text +
    {face,bust,body,back} map) — applied to FUTURE generations at wrap time;
    absent = untouched, '' / {} = cleared."""
    data = request.get_json(silent=True) or {}
    try:
        res = svc.update_dataset_settings(
            LOCAL_USER, dataset_id, name=data.get('name'),
            trigger_word=data.get('trigger_word'), concept_desc=data.get('concept_desc'),
            kind=data.get('kind'),
            prompt_suffix=data.get('prompt_suffix'),
            prompt_suffixes=data.get('prompt_suffixes'),
            subject_type=data.get('subject_type'))
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except RuntimeError as e:
        # Kind switch refused while work is in progress -> 409 (routes._common).
        return _map_error(e)
    return (jsonify(res), 200) if res else (jsonify({'error': 'not found'}), 404)


@bp.get('/dataset/variations')
def dataset_variations():
    # subject_type steers WHICH catalog/presets are served (?subject_type=animal…).
    # The human response is byte-identical to the pre-feature payload (no extra
    # keys); non-human types add `preset_meta` + `subject_type` so the UI can
    # render their preset cards and relabel the framing headers.
    st = normalize_subject_type(request.args.get('subject_type'))
    if st == 'human':
        return jsonify({'catalog': VARIATION_CATALOG,
                        # NSFW entries ship separately: the UI only shows them behind
                        # the 🔞 toggle, and ONLY for the local Klein engine.
                        'nsfw_catalog': NSFW_VARIATION_CATALOG,
                        'presets': {n: [e['id'] for e in select_preset(n)] for n in _PRESET_NAMES}})
    return jsonify({'catalog': variation_catalog(st),
                    'nsfw_catalog': nsfw_variation_catalog(st),
                    'presets': {n: [e['id'] for e in select_preset(n, st)] for n in presets_for(st)},
                    'preset_meta': preset_meta_for(st),
                    'subject_type': st})


@bp.get('/dataset/shot-catalog')
def dataset_shot_catalog():
    """The user's imported shots for a subject type + the labels an import may NOT
    re-use. `reserved_labels` is the union of EVERY catalog plus the legacy aliases,
    not just this subject's: the by-label resolvers search that whole union, so a
    label borrowed from another subject type would resolve to the wrong entry."""
    st = normalize_subject_type(request.args.get('subject_type'))
    shots = sanitize_custom_shots(cfg.get('custom_shots') or {})
    return jsonify({'subject_type': st, 'shots': shots.get(st, []),
                    'reserved_labels': all_catalog_labels(),
                    'max_shots': MAX_CUSTOM_SHOTS_PER_SUBJECT})


@bp.put('/dataset/shot-catalog')
def dataset_shot_catalog_save():
    """Replace the imported shots of ONE subject type. The whole list is sent, so a
    removal is just a shorter list; the other subjects are untouched (config
    _deep_merge replaces the list under this key only). Sanitized again here — the
    client validates on import, but this endpoint is the one that writes."""
    body = request.get_json(force=True, silent=True) or {}
    st = normalize_subject_type(body.get('subject_type'))
    shots = body.get('shots')
    if not isinstance(shots, list):
        return jsonify({'error': "'shots' must be a list"}), 400
    if len(shots) > MAX_CUSTOM_SHOTS_PER_SUBJECT:
        return jsonify({'error': f'too many shots (max {MAX_CUSTOM_SHOTS_PER_SUBJECT})'}), 400
    kept = sanitize_custom_shots({st: shots}).get(st, [])
    cfg.save_config({'custom_shots': {st: kept}})
    # Report what actually landed: a shot dropped here (a label shadowing a
    # built-in, a framing outside the enum) must not look like it was saved.
    return jsonify({'subject_type': st, 'shots': kept, 'dropped': len(shots) - len(kept)})


@bp.get('/dataset/list')
def dataset_list():
    dss = svc.list_datasets(LOCAL_USER)
    # Library-page aggregates (counts + trained families) ride along so the
    # tiles can show real status without one request per dataset.
    stats = svc.dataset_list_stats(LOCAL_USER)
    empty = {'images_total': 0, 'images_kept': 0, 'images_captioned': 0,
             'trained_families': []}
    return jsonify({'datasets': [
        {'id': d.id, 'name': d.name, 'trigger_word': d.trigger_word, 'ref_filename': d.ref_filename,
         'kind': ((d.kind or '').lower() or 'character'),
         'train_type': (d.train_type or 'zimage'),
         # Where the dataset's images live on disk. Displayed on the dataset (with
         # a copy button), and read by the 🗃 bank creation form so it can say
         # "that folder belongs to a dataset" WHILE the path is being typed —
         # the server refuses it either way (services/path_guard.py).
         'storage_path': dataset_path(d.id),
         **(stats.get(d.id) or empty)}
        for d in dss]})


@bp.get('/dataset/<int:dataset_id>')
def dataset_get(dataset_id):
    payload = svc.dataset_payload(LOCAL_USER, dataset_id)
    return (jsonify(payload), 200) if payload else (jsonify({'error': 'not found'}), 404)


@bp.get('/dataset/<int:dataset_id>/scenes')
def dataset_scenes(dataset_id):
    """The dataset's captions as ORDERED scene cards — the same read
    `/api/bank/<id>/scenes` serves, on the images the user curated rather than
    on a reference pile, so the generation panels can offer either source as a
    prompt batch. Read-only: no GPU, no writes, answers while a pass is running.
    ?statuses=keep,pending scopes it like a Bank pass (default: kept + pending,
    never the rejects). 404 on a missing dataset."""
    raw = (request.args.get('statuses') or '').strip()
    statuses = [s for s in (p.strip() for p in raw.split(',')) if s] or None
    try:
        payload = svc.export_scene_captions(LOCAL_USER, dataset_id, statuses=statuses)
    except ValueError as e:
        msg = str(e)
        return jsonify({'error': msg}), 404 if msg == 'dataset not found' else 400
    return jsonify(payload)


@bp.get('/dataset/<int:dataset_id>/coverage')
def dataset_coverage_get(dataset_id):
    """Read-only variety report: what the captions never mention (camera view,
    lighting, setting, outfit, expression) and how many images the composition
    bar had to ignore. Composes the framing column and the existing captions —
    no model runs. 404 when the dataset is gone."""
    from ..services import dataset_coverage as cov
    payload = cov.coverage(LOCAL_USER, dataset_id)
    return (jsonify(payload), 200) if payload else (jsonify({'error': 'not found'}), 404)


@bp.post('/dataset/<int:dataset_id>/ref')
def dataset_set_ref(dataset_id):
    ds = svc.get_dataset(LOCAL_USER, dataset_id)
    if not ds:
        return jsonify({'error': 'not found'}), 404
    f = request.files.get('file')
    if not f or not f.filename:
        return jsonify({'error': 'no file'}), 400
    raw = f.read()
    # Quality warning: a low-resolution reference degrades all generated
    # variations because it anchors identity. Warn without blocking.
    low_res_warning = None
    try:
        from PIL import Image as PILImage
        import io as _io
        with PILImage.open(_io.BytesIO(raw)) as im0:
            if min(im0.size) < 768:
                low_res_warning = (
                    f'This reference is only {im0.size[0]}x{im0.size[1]} px — under 768 px the '
                    'generated variations will inherit the softness. A sharper photo gives a better LoRA.')
    except Exception:
        pass
    # Automatic head cropping is opt-in (crop=1). Default to an instant
    # PIL-only centered square without vision or pausing ComfyUI. Users adjust
    # it with Crop from the full-frame original. Match photo-import UX;
    # Reset to auto remains the explicit vision path.
    want_auto = request.form.get('crop', '0') == '1'
    try:
        if want_auto:
            with gpu_exclusive_vision_window():
                webp, head_detected = svc.face_crop_to_square_webp(
                    raw, pad=svc.REF_CROP_PAD, return_detected=True)
        else:
            webp, head_detected = svc.face_crop_to_square_webp(
                raw, pad=svc.REF_CROP_PAD, return_detected=True, use_vision=False)
    except Exception as e:
        return _map_error(e)
    # Serialize the physical files, DB pointer, and edit-epoch invalidation with
    # Keep. A claimed stale candidate must never overwrite/delete this upload.
    with svc.reference_mutation(dataset_id):
        dsdir = ensure_dataset_dir(dataset_id)
        # Keep the full-frame ORIGINAL (aspect-kept, capped ~2048) so the crop editor can
        # widen back out later — the auto head-crop is only the default framing, not a
        # one-way lossy door (the old behavior discarded it and re-crops could only tighten).
        orig_fn = f"{LOCAL_USER}_datasetreforig_{uuid.uuid4().hex[:8]}.webp"
        svc.write_image_atomic(os.path.join(dsdir, orig_fn),
                               svc.normalize_to_webp(raw, size=2048))
        fn = f"{LOCAL_USER}_datasetref_{uuid.uuid4().hex[:8]}.webp"
        svc.write_image_atomic(os.path.join(dsdir, fn), webp)
        ds.ref_original_filename = orig_fn
        ds.ref_filename = fn
        svc.db.session.commit()
        svc.invalidate_reference_edit(dataset_id)   # pending Before/After is now stale
    resp = {'ok': True, 'ref_filename': fn, 'head_crop': head_detected}
    if want_auto and not head_detected:
        # GUARD-RAIL: don't silently ship a body-centered crop when auto WAS asked.
        # Tell the user WHY it didn't run — the usual cause on a fresh install is the
        # Ollama vision model not being pulled — and how to recover (Setup + Crop).
        # (Manual mode: the centered crop is the intended behavior, no warning.)
        from ..services import vision_llm
        model_ready = vision_llm.probe_model()['ok']
        _llm = 'LM Studio' if vision_llm.provider() == 'lmstudio' else 'Ollama'
        resp['warning'] = (
            f"Auto head-crop needs the {_llm} vision model, which isn't ready yet — "
            f'used a centered crop. Finish the {_llm} step in Setup, then click Crop to re-center on the face.'
            if not model_ready else
            "Couldn't detect a face — used a centered crop. Use the Crop button to adjust it manually."
        )
    if low_res_warning:
        resp['warning'] = f"{resp['warning']} {low_res_warning}" if resp.get('warning') else low_res_warning
    return jsonify(resp)


@bp.post('/dataset/<int:dataset_id>/ref/extra')
def dataset_add_extra_ref(dataset_id):
    ds = svc.get_dataset(LOCAL_USER, dataset_id)
    if not ds:
        return jsonify({'error': 'not found'}), 404
    f = request.files.get('file')
    if not f or not f.filename:
        return jsonify({'error': 'no file'}), 400
    try:
        fn = svc.add_extra_ref(LOCAL_USER, dataset_id, f.read())
    except ValueError as e:
        return _map_error(e)
    return jsonify({'ok': True, 'filename': fn})


@bp.post('/dataset/<int:dataset_id>/ref/extra/delete')
def dataset_remove_extra_ref(dataset_id):
    data = request.get_json(silent=True) or {}
    ok = svc.remove_extra_ref(LOCAL_USER, dataset_id, data.get('filename') or '')
    return (jsonify({'ok': True}), 200) if ok else (jsonify({'error': 'not found'}), 404)


@bp.post('/dataset/<int:dataset_id>/ref/extra/crop')
def dataset_crop_extra_ref(dataset_id):
    """Crop ONE extra reference. Identified by filename like the delete route (extras
    have no numeric id); the service rejects any name that isn't in this dataset's
    stored extras, which is also the path-traversal guard."""
    data = request.get_json(silent=True) or {}
    try:
        ok = svc.crop_extra_ref(LOCAL_USER, dataset_id, data.get('filename') or '',
                                int(data['x']), int(data['y']), int(data['w']), int(data['h']))
    except (KeyError, ValueError, TypeError):
        return jsonify({'error': 'invalid crop box'}), 400
    return (jsonify({'ok': True}), 200) if ok else (jsonify({'error': 'not found'}), 404)


@bp.post('/dataset/<int:dataset_id>/ref/crop')
def dataset_ref_crop(dataset_id):
    data = request.get_json(silent=True) or {}
    try:
        ok = svc.crop_reference(LOCAL_USER, dataset_id,
                                int(data['x']), int(data['y']), int(data['w']), int(data['h']))
    except (KeyError, ValueError, TypeError):
        return jsonify({'error': 'invalid crop box'}), 400
    return (jsonify({'ok': True}), 200) if ok else (jsonify({'error': 'not found'}), 404)


@bp.post('/dataset/<int:dataset_id>/ref/recrop-auto')
def dataset_ref_recrop_auto(dataset_id):
    """Reset the reference to the automatic head-crop, re-run on the kept ORIGINAL
    (no re-upload needed). Same GPU vision window as the initial upload."""
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    try:
        with gpu_exclusive_vision_window():
            ok, head_detected = svc.recrop_reference_auto(LOCAL_USER, dataset_id)
    except Exception as e:
        return _map_error(e)
    if not ok:
        return jsonify({'error': 'no reference to re-crop'}), 400
    resp = {'ok': True, 'head_crop': head_detected}
    if not head_detected:
        from ..services import vision_llm
        model_ready = vision_llm.probe_model()['ok']
        _llm = 'LM Studio' if vision_llm.provider() == 'lmstudio' else 'Ollama'
        resp['warning'] = (
            f"Auto head-crop needs the {_llm} vision model, which isn't ready yet — "
            f'used a centered crop. Finish the {_llm} step in Setup, then adjust with Crop.'
            if not model_ready else
            "Couldn't detect a face — used a centered crop. Use Crop to adjust it manually."
        )
    return jsonify(resp)


@bp.post('/dataset/<int:dataset_id>/ref/edit')
def dataset_ref_edit(dataset_id):
    """START a background reference-edit job and return AT ONCE (202). The edit is
    a slow (1-3 min) PAID call; running it in the client's fetch let a backgrounded
    mobile tab kill it ('Failed to fetch') AND lose the paid result. Now the worker
    fills a server-side CANDIDATE and the client rediscovers it through the dataset
    payload's `reference_edit` (survives a tab sleep and a reload). The uploaded
    images are read HERE (snapshot in the request thread), never in the worker.

    Editable engines are svc.editable_engines(), DERIVED — not a second hardcoded
    list. The API dispatch (svc._edit_engine_call) is engine-parametric over
    API_ENGINES, so a private copy here is a route that refuses an engine the
    service already supports: exactly what kept OpenRouter out of the ✦ Edit modal
    after it shipped for generation, and then kept BOTH local engines out of it —
    the two that cost nothing to run, on the most exploratory gesture in the app.

    A local engine (Klein / Krea 2 Edit) does not block the worker either: it is
    queued on the ComfyUI job queue and answered by its completion callback. A
    missing weight or node pack comes back as the same actionable 409 the generate
    route returns, not as a spinner that dies three minutes later."""
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    prompt = (request.form.get('prompt') or '').strip()
    # New clients repeat engines; legacy clients send one engine. Combining then
    # normalizing makes mixed-version retries deterministic and de-duplicates
    # without changing the requested order.
    raw_engines = (request.form.getlist('engines')
                   + request.form.getlist('engine'))
    # Transient edit-reference images added in the modal — ride along as identity
    # anchors for THIS call only, never persisted as dataset extra refs. A local-
    # only request refuses them; in a mixed batch they go to API engines only.
    try:
        engines = svc.normalize_edit_engines(raw_engines)
        extra_bytes = []
        uploads = [upload for upload in request.files.getlist('ref')
                   if upload and upload.filename]
        # Reject before reading upload #4 (indeed before reading any upload), so
        # the request-thread snapshot has both a per-file and a total-count bound.
        if len(uploads) > svc.MAX_EDIT_REFERENCE_UPLOADS:
            raise ValueError(
                f'add at most {svc.MAX_EDIT_REFERENCE_UPLOADS} extra edit references')
        for index, upload in enumerate(uploads, 1):
            # Bound the request-thread snapshot itself. The service repeats the
            # cap + full image sanitation before any external API worker starts.
            try:
                raw = upload.read(svc.EXTERNAL_REFERENCE_MAX_BYTES + 1)
            except (OSError, TypeError, MemoryError) as exc:
                raise ValueError(f'extra edit reference {index} could not be read') from exc
            if len(raw) > svc.EXTERNAL_REFERENCE_MAX_BYTES:
                raise ValueError(
                    f'extra edit reference {index} is too large '
                    f'(max {svc.EXTERNAL_REFERENCE_MAX_BYTES // (1024 * 1024)} MiB)')
            extra_bytes.append(raw)
        retry_batch_id = request.form.get('retry_batch_id') or None
        batch_id = svc.start_reference_edit(
            current_app._get_current_object(), LOCAL_USER,
            dataset_id, engines, prompt,
            extra_edit_ref_bytes=extra_bytes,
            retry_batch_id=retry_batch_id)
    except Exception as e:
        from ..services.klein_edit_helper import KleinModelsMissing
        from ..services.krea_edit_helper import KreaModelsMissing
        if isinstance(e, KleinModelsMissing):
            return _klein_missing_response(e.missing)
        if isinstance(e, KreaModelsMissing):
            return _krea_missing_response(e)
        return _map_error(e)
    return jsonify({'ok': True, 'status': 'running',
                    'engines': list(engines), 'batch_id': batch_id}), 202


@bp.post('/dataset/<int:dataset_id>/ref/edit/keep')
def dataset_ref_edit_keep(dataset_id):
    """Keep the ready candidate: promote it to BE the reference via the atomic,
    fail-safe commit (writes+verifies the new files before unlinking the old ones),
    then delete the candidate. 409 when there is no ready candidate to keep."""
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    body = request.get_json(silent=True)
    raw_engine = body.get('engine') if isinstance(body, dict) else None
    raw_batch_id = body.get('batch_id') if isinstance(body, dict) else None
    if raw_engine is None:
        raw_engine = request.form.get('engine')
    if raw_batch_id is None:
        raw_batch_id = request.form.get('batch_id')
    engine = str(raw_engine).strip().lower() if raw_engine is not None else None
    batch_id = str(raw_batch_id) if raw_batch_id is not None else None
    try:
        # The server resolves the filename from the current batch. Any client-
        # supplied filename is intentionally ignored.
        fn = svc.keep_reference_edit(LOCAL_USER, dataset_id, engine=engine,
                                     batch_id=batch_id)
    except Exception:
        logger.exception('reference edit keep failed (dataset %s)', dataset_id)
        return jsonify({'error': "Couldn't save the edited reference — the previous "
                                 'reference is unchanged.'}), 500
    if fn is None:
        return jsonify({'error': 'no edited reference is ready to keep'}), 409
    return jsonify({'ok': True, 'ref_filename': fn})


@bp.post('/dataset/<int:dataset_id>/ref/edit/discard')
def dataset_ref_edit_discard(dataset_id):
    """Discard a pending edit (running=abandon or ready) and delete its candidate.
    The engine call already sent is still billed — no 'refund' is implied."""
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    svc.discard_reference_edit(dataset_id)
    return jsonify({'ok': True})


_KLEIN_ASSET_LABELS = {
    'klein_model': 'Klein model', 'klein_text_encoder': 'text encoder',
    'klein_vae': 'VAE', 'klein_lora': 'consistency LoRA',
}


def _autostart_klein_downloads(missing):
    """Kick off background downloads for the missing Klein assets. Returns
    (started, needs_token). Never raises — a download that can't start (already
    running, disk precondition) is reported, not fatal. An asset flagged `gated`
    in setup_installer._KLEIN_DOWNLOADS is only fired when an HF_TOKEN exists (it
    would 401 otherwise); public assets always fire. Every Klein download is public
    today — the KV UNET included — so needs_token stays False unless a future asset
    re-gates (the flag is data-driven, not hardcoded to a filename)."""
    from .. import setup_installer, config as cfg
    has_token = bool(cfg.secret('HF_TOKEN'))
    started, needs_token = [], False
    for action in missing:
        spec = setup_installer._KLEIN_DOWNLOADS.get(action, {})
        if spec.get('gated') and not has_token:
            needs_token = True
            continue  # gated: can't succeed without a token — instruct instead of firing
        try:
            setup_installer.start(action)
            started.append(action)
        except setup_installer.AlreadyRunning:
            started.append(action)  # already in flight still counts as "downloading"
        except Exception:
            pass  # Precondition (disk) — surfaced via the message, never a crash
    return started, needs_token


def _klein_missing_response(missing, missing_nodes=None):
    """Turn a Klein preflight miss into a (body, 409): auto-start any missing model
    downloads into the validated ComfyUI tree and/or list the custom nodes the
    target ComfyUI lacks, and tell the user to retry. When ComfyUI itself isn't a
    real install there's nowhere to place model files — return the 'configure
    ComfyUI first' message instead. Shared by the batch generate and the
    single-tile regenerate paths; `missing_nodes` = [{class_type, pack, url}] from
    klein_edit_helper.klein_missing_nodes (empty for the common models-only case)."""
    from .. import capabilities, config as cfg
    from ..services import klein_edit_helper as keh
    missing = missing or []
    missing_nodes = missing_nodes or []
    # The invalid-base short-circuit only applies when model files need a home to
    # download into; a node-only miss just needs a "install pack, restart" message.
    if missing and not capabilities.resolve_comfyui_base(cfg.get('comfyui.base_dir') or '')['valid']:
        return jsonify({'ok': False,
                        'error': 'Point the app at your ComfyUI install folder in '
                                 'Setup ▸ ComfyUI first, so the Klein models can be '
                                 'downloaded into it.'}), 409
    parts, started, needs_token = [], [], False
    if missing:
        started, needs_token = _autostart_klein_downloads(missing)
        names = ', '.join(_KLEIN_ASSET_LABELS.get(m, m) for m in missing)
        it = 'them' if len(missing) > 1 else 'it'
        parts.append(f"Klein needs {names}. I've started downloading {it} into your "
                     "ComfyUI folder — watch progress in Setup ▸ ComfyUI, then retry "
                     "generation.")
        if needs_token:
            parts.append("⚠ The Klein model is license-gated: accept the licence on its "
                         "Hugging Face page and paste an HF_TOKEN in Settings ▸ API keys, "
                         "otherwise it can't download.")
    if missing_nodes:
        parts.append(keh.format_missing_nodes_message(missing_nodes))
    return jsonify({'ok': False, 'error': ' '.join(parts),
                    'klein_missing': missing, 'downloading': started,
                    'needs_token': needs_token,
                    'klein_nodes_missing': missing_nodes}), 409


def _krea_missing_response(e):
    """Turn a KreaModelsMissing into a structured 409.

    The generate route's client surfaces `error` as a toast, so that STRING has
    to be actionable on its own — it names the node pack, every missing weight,
    the exact path it belongs at and where to get it. The itemized payload uses
    the same `{files, nodes, node_packs}` vocabulary as `_studio_missing_response`
    (path/kind/class_type/pack/url/search) so a future banner can render both
    engines with one component, but it is published under its OWN key: claiming
    to be a `studio_missing` would make the Studio banner announce a "test
    pipeline" failure for a generation engine.

    AUTO-INSTALLS, exactly like Klein's 409: the four weights are wired into
    setup_installer and the custom-node pack is installed, at its pinned and checked
    version, into this user's own ComfyUI. Selecting the engine and pressing Generate is the intent; the
    message then reports what is being fetched instead of listing five manual
    gestures. The manual paths stay in the payload (and in the message when
    nothing could be started), so a machine that can't download is never left
    without an answer — and the node pack always adds "restart ComfyUI", which
    no download can do for the user."""
    from .. import capabilities, config as cfg
    from ..services import krea_edit_helper as keh
    files = keh.missing_file_entries(e.missing)
    node_packs = keh.krea_node_hints(e.missing_nodes)
    # Picking the Krea engine and pressing Generate IS the request to install it —
    # the same intent Klein's 409 acts on. Nothing can be downloaded without a real
    # ComfyUI tree to put it in, so that case keeps the "configure it first" answer.
    dir_valid = capabilities.resolve_comfyui_base(cfg.get('comfyui.base_dir') or '')['valid']
    started = _autostart_krea_install(e.missing, e.missing_nodes) if dir_valid else []
    parts = ["Krea 2 Edit can't run yet."]
    if not dir_valid:
        parts.append('Point the app at your ComfyUI install folder in Setup ▸ ComfyUI '
                     'and the app can install all of this for you; until then, by hand:')
    if e.missing_nodes:
        if keh.krea_node_pack_installed():
            # On disk, absent from /object_info: the ONE thing no installer can do.
            parts.append(
                f"The “{keh.KREA_NODE_PACK['pack']}” node pack is already installed but "
                "ComfyUI has not loaded it — RESTART ComfyUI (it only registers custom "
                "nodes at startup).")
        elif 'krea_nodes' in started:
            parts.append(
                f"I'm installing the “{keh.KREA_NODE_PACK['pack']}” custom-node pack "
                "into your ComfyUI — you will have to RESTART ComfyUI once it lands, "
                "it only loads custom nodes at startup.")
        else:
            parts.append(
                f"Install the “{keh.KREA_NODE_PACK['pack']}” custom-node pack "
                f"({keh.KREA_NODE_PACK['url']}) into ComfyUI/custom_nodes and restart "
                f"ComfyUI — it provides {', '.join(e.missing_nodes)}.")
    downloading = [a for a in started if a != 'krea_nodes']
    if downloading:
        names = ', '.join(keh.KREA_ASSETS[a]['kind'] for a in downloading
                          if a in keh.KREA_ASSETS)
        parts.append(f"I've started downloading {names} into your ComfyUI folder "
                     "(~20 GB in total) — watch progress in Setup ▸ ComfyUI.")
    else:
        # Nothing could be started: the by-hand answer is still owed in full.
        for f in files:
            parts.append(f"Missing {f['kind']}: place it at {f['path']} inside your "
                         f"ComfyUI folder (from {f['source']}).")
    parts.append('Then retry the generation.')
    return jsonify({'ok': False, 'error': ' '.join(parts),
                    'downloading': started,
                    'krea_missing': {'assets': e.missing, 'files': files,
                                     'nodes': e.missing_nodes,
                                     'node_packs': node_packs}}), 409


def _seedvr2_missing_response(e):
    """Turn a SeedVR2ModelsMissing into a structured 409, in the same
    `{files, nodes, node_packs}` vocabulary as the Krea one so a single banner
    renders every engine.

    The one real difference is the node pack: this app INSTALLS Krea's (it has no
    pip dependencies) and deliberately does NOT install this one, whose thirteen
    dependencies belong in ComfyUI's interpreter (see seedvr2_helper's module
    docstring). So the weights auto-start exactly like Klein's and Krea's, and
    the pack gets an instruction naming ComfyUI-Manager — the tool that installs
    a pack's requirements properly."""
    from .. import capabilities, config as cfg
    from ..services import seedvr2_helper as svr
    files = svr.missing_file_entries(e.missing)
    node_packs = svr.seedvr2_node_hints(e.missing_nodes)
    dir_valid = capabilities.resolve_comfyui_base(cfg.get('comfyui.base_dir') or '')['valid']
    started = _autostart_seedvr2_downloads(e.missing) if dir_valid else []
    parts = ["SeedVR2 can't run yet."]
    if not dir_valid:
        parts.append('Point the app at your ComfyUI install folder in Setup ▸ ComfyUI '
                     'and the app can download the weights for you; until then, by hand:')
    if e.missing_nodes:
        if svr.seedvr2_node_pack_installed():
            # On disk, absent from /object_info: the ONE thing no installer can do.
            parts.append(
                f"The “{svr.SEEDVR2_NODE_PACK['pack']}” node pack is already installed "
                "but ComfyUI has not loaded it — RESTART ComfyUI (it only registers "
                "custom nodes at startup). If it still doesn't appear, its Python "
                "dependencies failed to install: check ComfyUI's console.")
        else:
            parts.append(
                f"Install the “{svr.SEEDVR2_NODE_PACK['pack']}” custom-node pack in "
                f"ComfyUI (search “{svr.SEEDVR2_NODE_PACK['search']}” in ComfyUI-Manager, "
                f"or clone {svr.SEEDVR2_NODE_PACK['url']} and install its "
                "requirements.txt), then restart ComfyUI — it provides "
                f"{', '.join(e.missing_nodes)}.")
    if started:
        names = ', '.join(svr.SEEDVR2_ASSETS[a]['kind'] for a in started
                          if a in svr.SEEDVR2_ASSETS)
        parts.append(f"I've started downloading {names} into your ComfyUI folder "
                     "(~3.9 GB in total) — watch progress in Setup ▸ ComfyUI.")
    else:
        # Nothing could be started: the by-hand answer is still owed in full.
        for f in files:
            parts.append(f"Missing {f['kind']}: place it at {f['path']} inside your "
                         f"ComfyUI folder (from {f['source']}).")
    parts.append('Then retry.')
    return jsonify({'ok': False, 'error': ' '.join(parts),
                    'downloading': started,
                    'seedvr2_missing': {'assets': e.missing, 'files': files,
                                        'nodes': e.missing_nodes,
                                        'node_packs': node_packs}}), 409


def _autostart_seedvr2_downloads(missing):
    """Start the weight downloads that close a SeedVR2 preflight miss. Returns the
    actions actually started; never raises, so a download that can't start leaves
    the manual instructions standing."""
    from .. import setup_installer
    started = []
    for action in (missing or []):
        if action not in setup_installer.INSTALL_ACTIONS:
            continue
        try:
            setup_installer.start(action)
            started.append(action)
        except Exception:   # noqa: BLE001 — already running / disk precondition
            continue
    return started


def _improve_engine_error(e):
    """Share restoration provider and legacy preflight errors across improve routes."""
    from ..plugins.restoration import error_response
    result = error_response(e)
    if result is not None:
        return result
    from ..services.klein_edit_helper import KleinModelsMissing
    from ..services.seedvr2_helper import SeedVR2ModelsMissing
    if isinstance(e, svc.KleinNodesMissing):
        return _klein_missing_response(e.missing, e.missing_nodes)
    if isinstance(e, KleinModelsMissing):
        return _klein_missing_response(e.missing)
    if isinstance(e, SeedVR2ModelsMissing):
        return _seedvr2_missing_response(e)
    return None


def _autostart_krea_install(missing, missing_nodes):
    """Kick off the installs that close a Krea preflight miss: the node pack (a
    small pinned archive) and each missing weight. Returns the action names actually
    started. Never raises — an install that can't start (already running, disk
    precondition) is simply absent from the list, and the message degrades to the
    manual instructions."""
    from .. import setup_installer
    from ..services import krea_edit_helper as keh
    started = []
    # A pack already ON DISK but not exposed by /object_info needs a ComfyUI
    # restart, not another install — re-running it would only log "already
    # installed" and teach the user nothing.
    want_pack = bool(missing_nodes) and not keh.krea_node_pack_installed()
    actions = (['krea_nodes'] if want_pack else []) + list(missing or [])
    for action in actions:
        if action not in setup_installer.INSTALL_ACTIONS:
            continue
        try:
            setup_installer.start(action)
            started.append(action)
        except setup_installer.AlreadyRunning:
            started.append(action)   # already in flight still counts as "installing"
        except Exception:
            pass                     # Precondition (disk) — the message says what to do
    return started


def _autostart_optional_klein():
    """Fire-and-forget: fetch any still-missing OPTIONAL Klein asset (the
    consistency LoRA) after a successful generate, so it's present next time.
    Never blocks or raises — required assets are already present at this point."""
    from ..services import klein_edit_helper as keh
    optional = [m for m in keh.klein_missing_assets() if m in keh.KLEIN_RECOMMENDED]
    if optional:
        _autostart_klein_downloads(optional)


def _parse_engine_batches(data):
    """Normalise the multi-engine payload into [(generator, variations)].

    `engine_batches` (new, optional) is a list of {generator, variations}: the
    workspace can run one batch per selected engine, either sharing the shots
    between them or sending every shot to every engine. It is computed client
    side (the UI has to display the resulting count and cost anyway, and a second
    implementation here would be a second truth to keep in sync) — so this route
    validates every entry rather than trusting the split.

    Absent → the historic single `generator` + `variations` shape, unchanged, so
    a tab that was never reloaded keeps working."""
    # `in`, not truthiness: an EMPTY list means "the user has no engine selected"
    # and must be refused, not silently reinterpreted as a legacy Klein request.
    if 'engine_batches' not in data:
        generator = data.get('generator') or 'klein'
        if generator not in svc.known_engine_ids():
            raise ValueError(f'unknown engine: {generator}')
        return [(generator, data.get('variations') or [])]
    raw = data.get('engine_batches')
    if raw is None:
        raise ValueError('no engine selected')
    if not isinstance(raw, list):
        raise ValueError('engine_batches must be a list')
    batches = []
    for entry in raw:
        if not isinstance(entry, dict):
            raise ValueError('engine_batches must be a list of {generator, variations}')
        generator = entry.get('generator') or 'klein'
        variations = entry.get('variations') or []
        # Every entry is checked — not just the first one — or an unknown engine
        # could ride along behind a valid one.
        if generator not in svc.known_engine_ids():
            raise ValueError(f'unknown engine: {generator}')
        if not isinstance(variations, list):
            raise ValueError('engine_batches variations must be a list')
        if variations:
            batches.append((generator, variations))
    if not batches:
        raise ValueError('no variations selected — pick at least one engine and one shot')
    return batches


@bp.post('/dataset/<int:dataset_id>/generate')
def dataset_generate(dataset_id):
    data = request.get_json(silent=True) or {}
    try:
        batches = _parse_engine_batches(data)
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    multiplier = data.get('multiplier', 1)
    # Route-level fail-closed, applied to EACH batch: NSFW variations never reach
    # an API engine — they exist only on the local Klein path (the service
    # re-checks, defense in depth). Refused before anything is created, so a bad
    # entry in the middle of good ones cannot leave a half-dispatched run.
    for generator, variations in batches:
        if generator in svc.api_engine_ids() and any(
                v.get('nsfw') or is_nsfw_label(v.get('label')) for v in variations):
            return jsonify({'ok': False,
                            'error': 'NSFW variations run on a local engine only — '
                                     'switch the generator to Klein or Krea 2 Edit.'}), 400
    # Klein node preflight (once per request — /object_info is large, so never
    # per-tile): if the workflow needs a custom node this ComfyUI lacks, answer
    # one actionable 409 instead of a grid of tiles each failing ComfyUI
    # validation. Fail-open when /object_info is unreachable. Combined with the
    # model scan so a fresh install gets ONE 409 covering both (and the model
    # downloads start in parallel with the user's node-pack install).
    # The dataset must be checked BEFORE the Klein preflight below: that preflight
    # answers 409 "install the model", which would be a misleading reply to a
    # request naming a dataset that doesn't exist (the service used to validate
    # first, since it ran the preflight itself).
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'ok': False, 'error': 'dataset not found'}), 400
    if any(generator in svc.local_engine_ids() for generator, _ in batches):
        gate = _require_no_stalled_comfyui()
        if gate:
            return gate
    # Runs BEFORE any dispatch, and covers the MODEL FILES as well as the nodes:
    # generate_variations checks the assets itself, but by then the API batches of
    # a mixed run would already be in flight — the user would be told the batch
    # failed while paying for half of it. Both gaps answer the same actionable
    # 409 (with the downloads started), so they are checked together, up front.
    if any(g == 'klein' for g, _ in batches):
        from ..services import klein_edit_helper as keh
        missing_nodes = keh.klein_missing_nodes()
        missing_assets = keh.klein_missing_assets()
        if missing_nodes or any(a in missing_assets for a in keh.KLEIN_REQUIRED):
            return _klein_missing_response(missing_assets, missing_nodes)
    # Same rule for the second LOCAL engine: weights AND the custom-node pack are
    # checked once, up front, so a mixed run can't bill an API batch and only
    # then discover Krea can't render its share.
    if any(g == 'krea' for g, _ in batches):
        from ..services import krea_edit_helper as keh2
        try:
            keh2.preflight()
        except keh2.KreaModelsMissing as e:
            return _krea_missing_response(e)
    from ..services import local_dataset_engines
    try:
        for generator, _variations in batches:
            if local_dataset_engines.is_plugin_engine(generator):
                local_dataset_engines.preflight(LOCAL_USER, dataset_id, generator)
    except local_dataset_engines.LocalEngineNotReady as exc:
        return jsonify({'ok': False, 'error': str(exc), 'engine': exc.engine,
                        'setup_path': f'/plugins/{exc.plugin}/settings'}), 409
    except ValueError as exc:
        return _map_error(exc)
    created, per_engine = 0, {}
    try:
        # API batches have no size cap. Check the configured local queue budget
        # before dispatching anything, including the API part of a mixed run.
        local_batches = [(g, v) for g, v in batches if g in svc.local_engine_ids()]
        svc.check_fanout_budget(
            dataset_id, sum(len(v) for _, v in local_batches) * max(1, int(multiplier or 1)),
            generators=[generator for generator, _ in local_batches])
        for generator, variations in batches:
            if generator in svc.api_engine_ids():
                # API path (Gemini Nano Banana Pro or OpenAI ChatGPT gpt-image-2):
                # no GPU, rows filled by a background thread — the existing polling
                # UI tracks them.
                from flask import current_app
                ids = svc.generate_variations_nanobanana(
                    current_app._get_current_object(), LOCAL_USER, dataset_id,
                    variations, multiplier, engine=generator)
            elif local_dataset_engines.is_plugin_engine(generator):
                ids = local_dataset_engines.generate(
                    LOCAL_USER, dataset_id, variations, multiplier, engine=generator)
            elif generator == 'krea':
                # Second LOCAL path (Krea 2 Identity Edit): GPU-bound like Klein,
                # free, NSFW-capable. Its one dial (grounding_px) is a setting,
                # not a per-run argument — see krea_edit_helper.grounding_px.
                # Its own preset key, NOT Klein's: one request can dispatch to
                # both engines, so a single key would be ambiguous.
                ids = svc.generate_variations_krea(
                    LOCAL_USER, dataset_id, variations, multiplier,
                    generation_lora_preset=data.get('krea_generation_lora_preset'))
            elif generator == 'klein':
                ids = svc.generate_variations(LOCAL_USER, dataset_id,
                                              variations, multiplier,
                                              data.get('klein_model'),
                                              lora_strength=data.get('lora_strength'),
                                              # Optional generation-LoRA preset
                                              # (Idea by @waltm): a NAME resolved
                                              # from config — absent/'' = none.
                                              generation_lora_preset=data.get('generation_lora_preset'))
                _autostart_optional_klein()  # bg-fetch the consistency LoRA if it's absent
            else:
                raise ValueError(f'Unsupported dataset engine: {generator}')
            created += len(ids)
            per_engine[generator] = per_engine.get(generator, 0) + len(ids)
    except Exception as e:
        from ..services.klein_edit_helper import KleinModelsMissing
        from ..services.krea_edit_helper import KreaModelsMissing
        if isinstance(e, KleinModelsMissing):  # a required Klein model isn't installed
            return _klein_missing_response(e.missing)
        if isinstance(e, KreaModelsMissing):   # asset or node pack absent — no auto-fetch
            return _krea_missing_response(e)
        return _map_error(e)
    return jsonify({'ok': True, 'created': created, 'per_engine': per_engine})


@bp.post('/dataset/<int:dataset_id>/import')
def dataset_import(dataset_id):
    ds = svc.get_dataset(LOCAL_USER, dataset_id)
    if not ds:
        return jsonify({'error': 'not found'}), 404
    files = [f.read() for f in request.files.getlist('files') if f and f.filename]
    if not files:
        return jsonify({'error': 'no files'}), 400
    if len(files) > svc.IMPORT_MAX_FILES:
        return jsonify({'error': f'max {svc.IMPORT_MAX_FILES} images per import'}), 400
    # Optional head crop (crop=0 disables it): imported bust/body shots must
    # keep their framing rather than always becoming square close-ups.
    # Concept/style datasets never head-crop because identity is not the
    # invariant and style also lives in backgrounds. Without cropping,
    # preserve aspect ratio and skip vision/GPU exclusivity; do not pause
    # ComfyUI unnecessarily.
    stats = {}
    # A visual match can be a distinct shot. Only an explicit opt-out keeps copies.
    dedupe = request.form.get('dedupe', '1') != '0'
    want_crop = (not svc.is_conceptual(ds)) and request.form.get('crop', '1') != '0'
    if not want_crop:
        ids, failed = svc.import_images(LOCAL_USER, dataset_id, files, crop=False,
                                        dedupe=dedupe, stats=stats)
        return jsonify({'ok': True, 'imported': len(ids), 'failed': failed,
                        # Closed cause -> count (svc.IMPORT_FAILURE_CAUSES): what
                        # the usage-statistics hook reports, never a file name.
                        'failed_reasons': stats.get('failed_reasons', {}),
                        'duplicates': stats.get('duplicates', 0),
                        'small': stats.get('small', 0)})
    try:
        # Batch head-crop vision: keep the window heartbeat active and ComfyUI
        # paused throughout the batch. TTL is only a crash safeguard.
        with gpu_exclusive_vision_window(flag_ttl=600):
            ids, failed = svc.import_images(LOCAL_USER, dataset_id, files, crop=True,  # auto head-crop
                                            dedupe=dedupe, stats=stats)
    except Exception as e:
        return _map_error(e)
    return jsonify({'ok': True, 'imported': len(ids), 'failed': failed,
                    'failed_reasons': stats.get('failed_reasons', {}),
                    'duplicates': stats.get('duplicates', 0),
                    'small': stats.get('small', 0)})


@bp.post('/dataset/<int:dataset_id>/scrape-import')
def dataset_scrape_import(dataset_id):
    """Scrape DIRECT → dataset: downloads the SELECTED scanned images
    ({items:[{url,title}]}) straight into the dataset. Quality filters + dedup
    live in the service. Open to ALL dataset kinds: images import full-frame
    (aspect kept, no head-crop) and the user crops each tile manually — the old
    concept-only gate dated from when character imports forced a GPU head-crop."""
    ds = svc.get_dataset(LOCAL_USER, dataset_id)
    if not ds:
        return jsonify({'error': 'not found'}), 404
    data = request.get_json(silent=True) or {}
    items = data.get('items') or []
    rescue_small = data.get('rescue_small', False)
    if not isinstance(rescue_small, bool):
        return jsonify({'error': 'rescue_small must be a boolean'}), 400
    if not isinstance(items, list) or not items:
        return jsonify({'error': 'no items'}), 400
    if len(items) > svc.SCRAPE_IMPORT_MAX:
        return jsonify({'error': f'max {svc.SCRAPE_IMPORT_MAX} images per import'}), 400
    try:
        res = svc.scrape_import_urls(LOCAL_USER, dataset_id, items,
                                     rescue_small=rescue_small)
    except Exception as e:
        from ..services.klein_edit_helper import KleinModelsMissing
        if isinstance(e, KleinModelsMissing):
            return _klein_missing_response(e.missing)
        return _map_error(e)
    return jsonify({'ok': True, **res})


@bp.post('/dataset/<int:dataset_id>/small-image-rescue/<int:candidate_id>/resolve')
def dataset_small_image_rescue_resolve(dataset_id, candidate_id):
    """Atomically choose the original, the Klein result, or neither."""
    data = request.get_json(silent=True) or {}
    try:
        result = svc.resolve_small_image_rescue(
            LOCAL_USER, dataset_id, candidate_id, data.get('choice'))
    except Exception as e:
        return _map_error(e)
    if result is None:
        return jsonify({'error': 'not found'}), 404
    return jsonify({'ok': True, **result})


@bp.post('/dataset/<int:dataset_id>/classify')
def dataset_classify(dataset_id):
    """Tag shot types (face / bust / body / back) via the vision model.

    Default fills images that still have no framing (imported without one, or
    cropped since — a crop clears the stored shot type). ``{force: true}``
    re-reads every image that has a file (the Bank's framing rescan).
    """
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    data = request.get_json(silent=True) or {}
    force = bool(data.get('force'))
    outcome = {}
    try:
        with gpu_exclusive_vision_window(flag_ttl=1800):
            n = svc.classify_images(LOCAL_USER, dataset_id, force=force,
                                    report=outcome)
    except Exception as e:
        return _map_error(e)
    return jsonify({'ok': True, 'classified': n, **outcome})


@bp.post('/dataset/<int:dataset_id>/caption')
def dataset_caption(dataset_id):
    """Caption the kept images. Optional {image_ids:[...]} scopes the pass to a subset
    (the Identity-leak panel re-captions one leaking image, or all of them, in place) —
    a targeted call always OVERWRITES (those captions already exist), so it implies
    force. Omitted → the whole-dataset batch, gated by {force} as before. A forced
    BATCH spares the captions a human wrote or corrected (caption_origin 'asserted'),
    exactly as the caption editor promises; naming images is the explicit opt-out
    that rewrites those too — same protection shape as the bank's caption endpoint.
    Same engine, mode and kind rules for both; serialized against training by the
    vision window."""
    ds = svc.get_dataset(LOCAL_USER, dataset_id)
    if not ds:
        return jsonify({'error': 'not found'}), 404
    data = request.get_json(silent=True) or {}
    image_ids = data.get('image_ids')
    if image_ids is not None and not isinstance(image_ids, list):
        return jsonify({'error': "'image_ids' must be a list"}), 400
    force = bool(data.get('force')) or image_ids is not None
    mode = data.get('mode')  # 'prose' | 'booru' | None (None → auto based on train_type)
    # Who WROTE these captions. The default backend ('auto') chains JoyCaption and the
    # Ollama vision model — two engines with visibly different styles — and the app
    # never said which one produced what. Counted where each caption is stored, so it
    # describes the run that actually happened rather than the setting that was read.
    engines = {}
    # What the pass HANDLED without writing: {skipped, skipped_reason}. Kept apart
    # from `engines`, which is a writer-count map the UI renders name by name — a
    # 'skipped' key in there would be shown as an engine that wrote captions.
    outcome = {}
    # A dataset frozen by an exclusive operation (a copy to or from a Bank, a
    # training export, a backup) refuses here, BEFORE the vision window asks
    # ComfyUI to unload its models for a pass that cannot run. The pass itself
    # refused it too, but only once inside the window.
    try:
        svc._guard_not_bank_export(dataset_id)
    except Exception as e:
        return _map_error(e)
    try:
        with gpu_exclusive_vision_window(flag_ttl=1800):
            n = svc.caption_images(LOCAL_USER, dataset_id, force=force, mode=mode,
                                   image_ids=image_ids, report=engines, outcome=outcome)
            # Did the long pass end because the user hit Stop? If so, skip the short
            # pass entirely — the point of stopping is to run NO more inference.
            stopped = dataset_activity.cancel_requested(dataset_id)
            # Dual captions on: regenerate the short variants for the same scope in the
            # SAME vision window (serialized against training). Best-effort — the long
            # captions are already saved, so a short-pass hiccup must not fail the call.
            if not stopped and svc.dual_captions_enabled(ds):
                try:
                    svc.derive_short_captions(LOCAL_USER, dataset_id, image_ids=image_ids,
                                              force=force, mode=mode)
                except Exception:
                    logging.getLogger(__name__).warning(
                        'short-caption derivation failed for dataset %s', dataset_id,
                        exc_info=True)
                # The short pass owns its own Stop-able indicator, so re-check.
                stopped = stopped or dataset_activity.cancel_requested(dataset_id)
    except Exception as e:
        return _map_error(e)
    finally:
        # Consume the flag once the whole operation has unwound so a stop can never
        # bleed into a later run (begin() also disarms defensively).
        dataset_activity.clear_cancel(dataset_id)
    return jsonify({'ok': True, 'captioned': n, 'stopped': stopped, 'engines': engines,
                    'skipped': int(outcome.get('skipped') or 0),
                    'skipped_reason': outcome.get('skipped_reason') or ''})


@bp.post('/dataset/<int:dataset_id>/caption/cancel')
def dataset_caption_cancel(dataset_id):
    """Ask an in-progress captioning batch to stop gracefully at the next image
    boundary. What's already captioned is kept; the rest stays uncaptioned. Never
    interrupts a running inference and never kills a process. Idempotent: a second
    Stop while the same batch still runs re-arms and returns 200. 404 when the dataset
    is unknown, 409 when no captioning batch is currently running."""
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    if not dataset_activity.request_cancel(dataset_id):
        return jsonify({'error': 'no captioning batch in progress'}), 409
    return jsonify({'ok': True, 'stopping': True})


@bp.get('/dataset/<int:dataset_id>/caption/options')
def dataset_caption_options_get(dataset_id):
    """Per-dataset caption method overrides {backend, ollama_model, vocabulary, length,
    instructions, appearance} for the ⚙️ Options popover. Empty values mean "follow the
    global default" (for length, the standard prompt with nothing appended). Empty
    appearance is the historical identity lock."""
    ds = svc.get_dataset(LOCAL_USER, dataset_id)
    if not ds:
        return jsonify({'error': 'not found'}), 404
    return jsonify({'ok': True, 'options': svc.caption_options(ds)})


@bp.post('/dataset/<int:dataset_id>/caption/options')
def dataset_caption_options_set(dataset_id):
    """Persist a caption-options patch (only the provided keys change). An invalid engine
    → 400. Applies to the next caption/re-caption run (including targeted + dual short)."""
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    data = request.get_json(silent=True) or {}
    try:
        options = svc.set_caption_options(LOCAL_USER, dataset_id, data)
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    return jsonify({'ok': True, 'options': options})


@bp.post('/dataset/<int:dataset_id>/image/<int:image_id>/caption/preview')
def dataset_image_caption_preview(dataset_id, image_id):
    """🧪 Caption Lab: run ONE candidate config on ONE image and return the caption
    WITHOUT writing it. Ephemeral A/B probe — the modal fires this once per candidate,
    sequentially, and compares them side by side.

    409 when a captioning batch is already running on THIS dataset (the real pass owns the
    GPU); 503 when training or another vision task holds the exclusive window. The preview
    registers itself as a short 'caption' activity so the existing ▶ Stop / cancel path
    can abort it at the image boundary."""
    ds = svc.get_dataset(LOCAL_USER, dataset_id)
    if not ds:
        return jsonify({'error': 'not found'}), 404
    data = request.get_json(silent=True)
    if data is None:
        data = {}
    elif not isinstance(data, dict):
        return jsonify({'error': 'JSON body must be an object'}), 400
    active = dataset_activity.get(dataset_id)
    if active and active.get('kind') in dataset_activity.CANCELLABLE_KINDS:
        return jsonify({'error': 'a captioning batch is in progress on this dataset'}), 409
    token = dataset_activity.begin(dataset_id, 'caption', total=1, detail='Caption Lab')
    try:
        with gpu_exclusive_vision_window(flag_ttl=600):
            result = svc.preview_caption(
                LOCAL_USER, dataset_id, image_id,
                **{key: data[key] for key in ('backend', 'ollama_model', 'vocabulary',
                                             'length', 'instructions') if key in data},
                should_cancel=lambda: dataset_activity.cancel_requested(dataset_id))
    except Exception as e:
        return _map_error(e)
    finally:
        dataset_activity.end(token)
        dataset_activity.clear_cancel(dataset_id)
    return jsonify({'ok': True, **result})


@bp.post('/dataset/<int:dataset_id>/analyze-faces')
def dataset_analyze_faces(dataset_id):
    # CPU-only onnxruntime: no exclusive GPU window or ComfyUI stop.
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    try:
        counts, scoring_error = svc.analyze_faces(LOCAL_USER, dataset_id)
    except Exception as e:
        return _map_error(e)
    return jsonify({'ok': True, 'states': counts, 'analyzed': sum(counts.values()),
                    'scoring_error': scoring_error})


@bp.post('/dataset/image/<int:image_id>/analyze-face')
def dataset_image_analyze_face(image_id):
    if image_id > (1 << 63) - 1:
        return jsonify({'error': 'not found'}), 404
    # CPU (onnxruntime CPU-only) -> no GPU-exclusive window or ComfyUI pause.
    try:
        result = svc.analyze_image_face(LOCAL_USER, image_id)
    except Exception as e:
        return _map_error(e)
    if result is None:
        return jsonify({'error': 'not found'}), 404
    return jsonify({'ok': True, **result})


@bp.get('/dataset/<int:dataset_id>/watermark/preview')
def dataset_watermark_preview(dataset_id):
    """The 🚩 launch window's result gallery: watermark-family flagged pages
    (not 🔤 text-flagged) with their zones, oldest-id first — the twin of
    /text/preview, polled by the window while a scan runs."""
    try:
        limit = int(request.args.get('limit') or 24)
    except (TypeError, ValueError):
        limit = 24
    payload = svc.watermark_preview(LOCAL_USER, dataset_id, limit)
    if payload is None:
        return jsonify({'error': 'not found'}), 404
    return jsonify(payload)


@bp.post('/dataset/<int:dataset_id>/watermarks/detect')
def dataset_watermarks_detect(dataset_id):
    """Scan kept images for overlaid watermarks. WHICH detector runs follows
    Settings ▸ Captioning & quality ▸ Watermark detection (auto | detector |
    vision); the answer travels back as `backend` / `backend_note` so a fallback
    is never silent. Persists watermark_state/bbox/source/score; deletes nothing.
    Skips images already dismissed as false positives unless {include_dismissed:true}.

    Stoppable: ⏹ Stop posts to .../detect/cancel and this returns `stopped: true`
    with everything judged so far already committed.

    The GPU-exclusive vision window is taken only when the pass would actually
    USE the card — always on the vision route, and on the detector route only
    when its interpreter can run torch on CUDA. The stock detector install is a
    CPU torch, and a pass that never touches the GPU must not unload ComfyUI or
    block a training start (the rule the bank's scan already follows)."""
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    data = request.get_json(silent=True) or {}
    include_dismissed = bool(data.get('include_dismissed'))
    from ..capabilities import watermark_detect_gpu_available
    from ..services import watermark_detector
    resolution = watermark_detector.resolve_backend()
    on_gpu = (resolution['backend'] == 'vision' or watermark_detect_gpu_available())
    window = (gpu_exclusive_vision_window(flag_ttl=1800) if on_gpu
              else contextlib.nullcontext())
    report = {}
    try:
        with window:
            counts = svc.detect_watermarks(
                LOCAL_USER, dataset_id, include_dismissed=include_dismissed,
                backend=resolution, report=report,
                limit=data.get('limit'),
                should_cancel=lambda: dataset_activity.cancel_requested(
                    dataset_id, dataset_activity.WATERMARK_KINDS))
    except Exception as e:
        return _map_error(e)
    finally:
        # Consume the flag once the whole pass has unwound so a stop can never
        # bleed into a later run (begin() also disarms defensively).
        dataset_activity.clear_cancel(dataset_id, dataset_activity.WATERMARK_KINDS)
    # `counts` keeps its exact three-key shape (four tests pin it); everything
    # this route learned rides alongside it, like the caption route's `stopped`.
    return jsonify({'ok': True, **counts,
                    'backend': resolution['backend'],
                    'backend_requested': resolution['requested'],
                    'backend_note': resolution['detail'],
                    'stopped': bool(report.get('stopped')),
                    'located': report.get('located', counts['detected']),
                    'unlocated': report.get('unlocated', 0),
                    'unanswered': report.get('unanswered', 0),
                    'unanswered_note': report.get('unanswered_note'),
                    'top_clean_score': report.get('top_clean_score'),
                    'errors': report.get('errors', 0)})


@bp.post('/dataset/<int:dataset_id>/watermarks/detect/cancel')
def dataset_watermarks_detect_cancel(dataset_id):
    """Ask an in-progress watermark scan to stop gracefully at the next image
    boundary. What was already judged is KEPT (the pass commits per image) and a
    later 🧽 Find finishes the rest — detect looks at every kept row on every
    pass. Never interrupts an in-flight inference and never kills a process; the
    detector route hands the child a sentinel file instead. Idempotent. 404 when
    the dataset is unknown, 409 when no scan is currently running."""
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    if not dataset_activity.request_cancel(dataset_id,
                                           dataset_activity.WATERMARK_KINDS):
        return jsonify({'error': 'no watermark scan in progress'}), 409
    return jsonify({'ok': True, 'stopping': True})


@bp.get('/dataset/<int:dataset_id>/text/preview')
def dataset_text_preview(dataset_id):
    """The 🔤 launch window's result gallery: text-flagged pages with their
    zones, oldest-id first (the sample's own deterministic order) — the twin
    of the bank's /text/preview, polled by the window while a scan runs."""
    try:
        limit = int(request.args.get('limit') or 24)
    except (TypeError, ValueError):
        limit = 24
    payload = svc.text_preview(LOCAL_USER, dataset_id, limit)
    if payload is None:
        return jsonify({'error': 'not found'}), 404
    return jsonify(payload)


@bp.post('/dataset/<int:dataset_id>/text/detect')
def dataset_text_detect(dataset_id):
    """🔤 Read burned-in text (speech bubbles, subtitles, captions, sound
    effects) on the kept images — RapidOCR on the CPU, the same engine as the
    Video bank's safe-zone pass — and fold the zones into the watermark mask
    channel so 🧽 Clean repaints them. {rescan:true} re-reads scanned rows;
    'dismissed' rows are never re-examined. Persists watermark_regions/
    watermark_state/text_state; deletes nothing; never takes the GPU window.

    {limit:N} is the launch window's "try on a sample first" — the first N
    images that actually need reading, deterministic (full parity with the
    bank's dial).

    Stoppable: ⏹ Stop posts to .../text/detect/cancel and this returns
    `stopped: true` with everything judged so far already committed."""
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    data = request.get_json(silent=True) or {}
    from ..capabilities import probe_video_text
    probe = probe_video_text()
    if not probe.get('ok'):
        detail = probe.get('detail')
        return jsonify({'error': 'the text reader is not installed'
                                 + (f' — {detail}' if detail else '')
                                 + '. Install "Burned-in text" from Setup, '
                                   'then run it again.'}), 503
    report = {}
    try:
        counts = svc.detect_text(
            LOCAL_USER, dataset_id, rescan=bool(data.get('rescan')),
            limit=data.get('limit'), report=report,
            should_cancel=lambda: dataset_activity.cancel_requested(
                dataset_id, dataset_activity.TEXT_KINDS))
    except Exception as e:
        return _map_error(e)
    finally:
        dataset_activity.clear_cancel(dataset_id, dataset_activity.TEXT_KINDS)
    return jsonify({'ok': True, **counts,
                    'stopped': bool(report.get('stopped')),
                    'uncovered': report.get('uncovered', 0),
                    # Files the OCR child could not open — counted per image
                    # (text_state='error', retried on the next plain run), so
                    # the toast can say it instead of a silent shortfall.
                    'unreadable': report.get('unreadable', 0),
                    # Files no longer on disk when the pass looked — skipped
                    # before the child ran, state untouched.
                    'missing': report.get('missing', 0)})


@bp.post('/dataset/<int:dataset_id>/text/detect/cancel')
def dataset_text_detect_cancel(dataset_id):
    """Ask an in-progress 🔤 text scan to stop at the next image boundary.
    Judged rows are kept (the pass commits per image); a later run finishes the
    rest. Idempotent. 404 unknown dataset, 409 when no text scan is running."""
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    if not dataset_activity.request_cancel(dataset_id,
                                           dataset_activity.TEXT_KINDS):
        return jsonify({'error': 'no text scan in progress'}), 409
    return jsonify({'ok': True, 'stopping': True})


def _klein_clean_preflight():
    """None if a Klein-inpaint clean can run, else the (body, status) to return:
    503 when the GPU is held by training/vision (the job would just wait), a 409 that
    lists + auto-downloads any missing Klein model or names a missing custom node (same
    shape as the generate path). Mirrors lora_test_studio.gpu_busy_reason + the Klein
    generate preflight so the batch never enqueues a doomed round-trip."""
    from ..job_queue import queue_manager
    from ..services import klein_edit_helper as keh
    if queue_manager._get_system_state('training_in_progress', False):
        return jsonify({'error': 'GPU busy', 'detail': 'LoRA training in progress'}), 503
    if queue_manager._get_system_state('vision_in_progress', False):
        return jsonify({'error': 'GPU busy', 'detail': 'a vision pass is running'}), 503
    missing = keh.klein_missing_assets()
    missing_nodes = keh.klein_missing_nodes()
    if any(a in missing for a in keh.KLEIN_REQUIRED) or missing_nodes:
        return _klein_missing_response(missing, missing_nodes)
    return None


@bp.post('/dataset/<int:dataset_id>/watermarks/clean')
def dataset_watermarks_clean(dataset_id):
    """Apply crop/inpaint/review routing to the 'detected' images. Crop uses PIL. The
    inpaint engine follows {method:'auto'|'lama'|'klein'} (default 'auto'): LaMa follows
    Settings > Captioning & quality (Auto/GPU/CPU) and pauses ComfyUI through the
    exclusive vision window on a GPU pass; Klein erases the detected zones and then
    re-renders the whole photo (one "remove watermark" edit of the entire frame)
    through the serialized ComfyUI queue (no vision window — that would deadlock the
    worker). Returns counts + the inpaint error. Optional {image_ids:[...]} scopes the
    pass to a subset (the review lightbox cleans one image at a time); omitted → every
    detected image (the bulk 🧽 Clean button). Optional {allow_crop:bool} overrides the
    persisted crop preference: omitted → Settings' watermark.allow_crop; True/False →
    force crop / force inpaint (the lightbox's per-image crop-vs-inpaint choice)."""
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    data = request.get_json(silent=True) or {}
    image_ids = data.get('image_ids')
    if image_ids is not None and not isinstance(image_ids, list):
        return jsonify({'error': "'image_ids' must be a list"}), 400
    method = (data.get('method') or 'auto')
    if method not in ('auto', 'lama', 'klein'):
        return jsonify({'error': "'method' must be 'auto', 'lama' or 'klein'"}), 400
    target = (data.get('target') or 'all')
    if target not in ('all', 'text', 'watermark'):
        return jsonify({'error': "'target' must be 'all', 'text' or 'watermark'"}), 400
    # allow_crop is optional: omitted -> clean_watermarks resolves the persisted
    # watermark.allow_crop preference (so the batch button follows Settings); a bool
    # forces crop (True) or inpaint (False) — the review lightbox's per-image choice.
    # Forwarded only when present so a plain {method:...} call keeps its exact old shape.
    allow_crop = data.get('allow_crop')
    if allow_crop is not None and not isinstance(allow_crop, bool):
        return jsonify({'error': "'allow_crop' must be a boolean"}), 400
    crop_kw = {} if allow_crop is None else {'allow_crop': allow_crop}
    try:
        if method == 'klein':
            resp = _klein_clean_preflight()
            if resp is not None:
                return resp
            counts, error = svc.clean_watermarks(
                LOCAL_USER, dataset_id, image_ids=image_ids, method='klein',
                target=target, **crop_kw)
        else:
            from contextlib import nullcontext
            from ..services import watermark_lama
            device = watermark_lama.resolve_device()
            window = gpu_exclusive_vision_window(flag_ttl=1800) if device == 'cuda' else nullcontext()
            with window:
                counts, error = svc.clean_watermarks(
                    LOCAL_USER, dataset_id, image_ids=image_ids, device=device,
                    method=method, target=target, **crop_kw)
    except Exception as e:
        from ..services.klein_edit_helper import KleinModelsMissing
        if isinstance(e, KleinModelsMissing):
            return _klein_missing_response(e.missing)
        return _map_error(e)
    return jsonify({'ok': True, 'error': error, **counts})


@bp.post('/dataset/<int:dataset_id>/watermarks/klein-compare')
def dataset_watermarks_klein_compare(dataset_id):
    """Try ONE Klein model on ONE flagged image, without touching it — the
    judging half of "compare models before the batch". The dialog calls this
    once per ticked model with the SAME image and seed, so the only variable
    across its grid is the model. Always 200; failures ride in the body,
    because the dialog renders them inline per candidate."""
    ds = svc.get_dataset(LOCAL_USER, dataset_id)
    if not ds:
        return jsonify({'error': 'not found'}), 404
    data = request.get_json(silent=True) or {}
    from ..models import FaceDatasetImage
    from ..services import watermark_klein
    flagged = (FaceDatasetImage.query
               .filter_by(dataset_id=dataset_id, watermark_state='detected')
               .filter(FaceDatasetImage.filename.isnot(None))
               .order_by(FaceDatasetImage.id.asc()).all())
    rows = [(i.id, i.filename, svc._img_path(i), i.watermark_regions, i.watermark_bbox)
            for i in flagged]
    out = watermark_klein.run_compare(
        LOCAL_USER, rows, model=data.get('model'),
        image_id=data.get('image_id'), seed=data.get('seed'))
    return jsonify(out), 200


@bp.post('/dataset/<int:dataset_id>/watermarks/dismiss')
def dataset_watermarks_dismiss(dataset_id):
    """Mark flagged images as NOT a watermark (a false positive ruled out in the review
    lightbox). Body: {image_ids:[...]}. Dismissed images drop the 🚩 badge and are
    skipped by future detect passes. CPU only, no GPU window."""
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    data = request.get_json(silent=True) or {}
    image_ids = data.get('image_ids')
    if not isinstance(image_ids, list) or not image_ids:
        return jsonify({'error': "'image_ids' must be a non-empty list"}), 400
    n = svc.dismiss_watermarks(LOCAL_USER, dataset_id, image_ids)
    return jsonify({'ok': True, 'dismissed': n})


@bp.put('/dataset/<int:dataset_id>/image/<int:image_id>/watermark-regions')
def dataset_image_watermark_regions(dataset_id, image_id):
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or 'regions' not in data:
        return jsonify({'error': 'regions is required'}), 400
    try:
        result = svc.set_watermark_regions(
            LOCAL_USER, dataset_id, image_id, data['regions'],
        )
    except (ValueError, RuntimeError) as e:
        return _map_error(e)
    if result is None:
        return jsonify({'error': 'not found'}), 404
    return jsonify({'ok': True, **result})


@bp.post('/dataset/<int:dataset_id>/image/<int:image_id>/repair')
def dataset_image_repair(dataset_id, image_id):
    """✦ Repaint the hand-drawn box(es) of ONE image from a FREE prompt, keeping
    every pixel outside them byte-identical.

    The masked lane with its prompt unfrozen — asked for independently by
    mr.arrow (jewelry, skin imperfections) and .samexit (fix one detail instead
    of regenerating). {boxes: [[x,y,w,h] normalised…], prompt: "…"}.

    A missing prompt is a 400 rather than a silent fall back to the watermark
    reconstruction sentence: the caller asked for a prompted repair, and painting
    something nobody asked for is worse than refusing.
    """
    data = request.get_json(silent=True) or {}
    boxes = data.get('boxes') or data.get('regions')
    mask = data.get('mask')
    if not boxes and not mask:
        return jsonify({'error': 'draw or paint the area to repair first'}), 400
    try:
        result = svc.repair_image_region(LOCAL_USER, dataset_id, image_id,
                                        boxes, data.get('prompt'), mask=mask)
    except LookupError:
        return jsonify({'error': 'not found'}), 404
    except Exception as e:
        # A vanished Klein model keeps its own actionable 409 (it names the file
        # and offers the download) instead of being flattened into a 400.
        engine_error = _improve_engine_error(e)
        if engine_error:
            return engine_error
        return _map_error(e)
    return jsonify({'ok': True, **result})


@bp.post('/dataset/<int:dataset_id>/image/<int:image_id>/repair/undo')
def dataset_image_repair_undo(dataset_id, image_id):
    """↩ Put back the pixels from just before the last ✦ Repair.

    One step deep, and it says nothing about watermarks — unlike
    /watermark-restore, which re-flags the image as 'detected' because it undoes
    a 🧽 Clean. {'undone': false} means there was nothing to undo.
    """
    try:
        result = svc.undo_image_repair(LOCAL_USER, dataset_id, image_id)
    except (ValueError, RuntimeError) as e:
        return _map_error(e)
    if result is None:
        return jsonify({'error': 'not found'}), 404
    return jsonify(result)


@bp.post('/dataset/<int:dataset_id>/image/<int:image_id>/watermark-restore')
def dataset_image_watermark_restore(dataset_id, image_id):
    """Undo a watermark Clean on ONE image: restore the preserved original in place and
    re-flag it 'detected' so it can be re-cleaned (e.g. with the other engine). 404 when
    the image isn't found/owned OR no original was preserved (it was never cleaned)."""
    try:
        result = svc.restore_watermark_original(LOCAL_USER, dataset_id, image_id)
    except FileNotFoundError:
        return jsonify({'error': 'no original to restore'}), 404
    if result is None:
        return jsonify({'error': 'not found'}), 404
    return jsonify({'ok': True, **result})


@bp.post('/dataset/image/<int:image_id>/status')
def dataset_image_status(image_id):
    data = request.get_json(silent=True) or {}
    try:
        ok = svc.set_image_status(LOCAL_USER, image_id, data.get('status'))
    except Exception as e:
        return _map_error(e)
    return (jsonify({'ok': True}), 200) if ok else (jsonify({'error': 'not found'}), 404)


@bp.post('/dataset/<int:dataset_id>/delete')
def dataset_delete(dataset_id):
    try:
        ok = svc.delete_dataset(LOCAL_USER, dataset_id)
    except Exception as e:
        # A file still open in another process (antivirus scan of a just-cleaned
        # image) surfaces as a clear 409 toast instead of a bare 500.
        return _map_error(e)
    return (jsonify({'ok': True}), 200) if ok else (jsonify({'error': 'not found'}), 404)


@bp.post('/dataset/<int:dataset_id>/cancel')
def dataset_cancel(dataset_id):
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    result = svc.cancel_pending(LOCAL_USER, dataset_id)
    return jsonify({'ok': True, **result})


@bp.post('/dataset/<int:dataset_id>/confirm-comfyui-restart')
def dataset_confirm_comfyui_restart(dataset_id):
    """Resolve an unknown generation submission after an explicit restart."""
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    data = request.get_json(silent=True) or {}
    if data.get('confirmed_comfyui_restart') is not True:
        return jsonify({
            'error': 'Confirm that you restarted ComfyUI before clearing this paused job.',
        }), 400
    # Confirmation is meaningful only when the replacement ComfyUI answers now.
    gate = _require_comfyui(force=True)
    if gate:
        return gate
    try:
        cancelled = svc.confirm_unknown_generation_restart(
            LOCAL_USER, dataset_id, restart_confirmed=True)
    except Exception as e:
        return _map_error(e)
    return jsonify({'ok': True, 'cancelled': cancelled})


@bp.post('/dataset/image/<int:image_id>/delete')
def dataset_image_delete(image_id):
    try:
        ok = svc.delete_image(LOCAL_USER, image_id)
    except Exception as e:
        return _map_error(e)
    return (jsonify({'ok': True}), 200) if ok else (jsonify({'error': 'not found'}), 404)


def _klein_model_state(ds):
    """What the ✨ improve / Klein generation surfaces need to both CHOOSE a model
    and NAME the one that will run.

    `effective` is the bare file name the job will really load — including when
    nothing was chosen, which is the case the UI could never talk about before:
    hiding the picker under two models is defensible (there is no choice to make),
    staying silent about WHICH model runs is not. `missing` is set when the stored
    pick has left the disk: the run refuses by name (KleinModelGone) rather than
    swapping in a neighbour, so the screen has to say so before the click."""
    from .. import capabilities
    from ..services import klein_edit_helper as keh
    stored = svc.dataset_klein_model(ds)
    choices = list((capabilities.probe()['comfyui'].get('models') or {}).get('klein') or [])
    resolved = keh.klein_model_on_disk(stored) if stored else keh.resolve_klein_unet()
    return {'stored': stored,
            'effective': os.path.basename(resolved) if resolved else None,
            'missing': stored if (stored and not resolved) else None,
            'choices': choices}


@bp.get('/klein-model')
def klein_model_global():
    """The Klein model a job with NO dataset behind it will run on — today only the
    bank's watermark inpaint (a bank has no dataset to inherit a pick from).

    READ-ONLY on purpose: there is exactly one place to CHOOSE a Klein model, and
    it is the dataset. This endpoint exists so the bank can still say which model
    is about to repaint its images — naming and choosing are two different
    questions, and the naming half is the one that works everywhere."""
    return jsonify({'ok': True, **_klein_model_state(None)})


@bp.get('/dataset/<int:dataset_id>/klein-model')
def dataset_klein_model_get(dataset_id):
    """The dataset's Klein model pick, the model that will actually run, and the
    models detected in ComfyUI (the SAME scan the generation picker uses — there
    is deliberately no second scanner)."""
    ds = svc.get_dataset(LOCAL_USER, dataset_id)
    if not ds:
        return jsonify({'error': 'not found'}), 404
    return jsonify({'ok': True, **_klein_model_state(ds)})


@bp.post('/dataset/<int:dataset_id>/klein-model')
def dataset_klein_model_set(dataset_id):
    """Choose the Klein model for this dataset — used by ✨ Upscale & improve (all
    three lanes) and as the default of Klein generation. '' clears it back to auto."""
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    data = request.get_json(silent=True) or {}
    try:
        svc.set_dataset_klein_model(LOCAL_USER, dataset_id, data.get('klein_model'))
    except ValueError as e:
        return _map_error(e)
    return jsonify({'ok': True, **_klein_model_state(svc.get_dataset(LOCAL_USER, dataset_id))})


@bp.post('/dataset/image/<int:image_id>/improve')
def dataset_image_improve(image_id):
    """Create an upscaled candidate without touching the source.

    `engine` (optional): 'klein' (rewrites detail) or 'seedvr2' (restores it).
    Absent = the improve.engine setting, which defaults to the historical Klein."""
    gate = _require_no_stalled_comfyui()
    if gate:
        return gate
    data = request.get_json(silent=True) or {}
    engine = (data.get('engine') or '').strip() or None
    try:
        result = svc.improve_existing_image(LOCAL_USER, image_id, engine=engine)
    except Exception as e:
        engine_error = _improve_engine_error(e)
        if engine_error:
            return engine_error
        return _map_error(e)
    if result is None:
        return jsonify({'error': 'not found'}), 404
    return jsonify({'ok': True, **result})


@bp.post('/dataset/image/<int:image_id>/reimprove')
def dataset_image_reimprove(image_id):
    """Re-run the ✨ Upscale & improve pass on an improved tile, from its PARENT
    and with today's settings — replacing the result in place.

    The generic /regenerate route stays closed to these rows on purpose (it would
    restart from the dataset reference and make an unrelated variation)."""
    gate = _require_no_stalled_comfyui()
    if gate:
        return gate
    try:
        result = svc.reimprove_image(LOCAL_USER, image_id)
    except Exception as e:
        engine_error = _improve_engine_error(e)
        if engine_error:
            return engine_error
        return _map_error(e)
    if result is None:
        return jsonify({'error': 'not found'}), 404
    return jsonify({'ok': True, **result})


@bp.post('/canvas/image/<int:image_id>/improve')
def canvas_image_improve(image_id):
    """✨ Upscale & improve ONE image of the ◉ Canvas board / a checkpoint gallery.

    Deliberately its own route rather than a reuse of
    `/dataset/image/<id>/improve`: `image_id` here is a `lora_test_image.id`
    (that is what `canvas_image_node.image_id` stores) while the dataset route
    resolves a `FaceDatasetImage`. The two tables have INDEPENDENT id spaces, so
    sending a board id to the other route would not 404 — it would find a real,
    unrelated dataset image and improve THAT one, silently.

    Same body and same answers as its dataset sibling: `engine` ('klein' |
    'seedvr2', absent = the improve.engine setting), and the same 409 that offers
    to install a missing engine, because both go through the one preflight."""
    gate = _require_no_stalled_comfyui()
    if gate:
        return gate
    data = request.get_json(silent=True) or {}
    engine = (data.get('engine') or '').strip() or None
    try:
        result = lts.improve_canvas_image(LOCAL_USER, image_id, engine=engine)
    except Exception as e:
        engine_error = _improve_engine_error(e)
        if engine_error:
            return engine_error
        return _map_error(e)
    if result is None:
        return jsonify({'error': 'not found'}), 404
    return jsonify({'ok': True, **result})


def _camera_missing_response(e):
    """Turn a CameraModelsMissing into a structured 409 that INSTALLS.

    Same contract as the Klein and Krea misses: pressing 📷 with the weights
    absent IS the request to fetch them, so the answer starts the downloads and
    then says what is being fetched — rather than listing four manual gestures
    at someone who just wanted a picture. The manual path survives in the
    message when nothing could be started (no valid ComfyUI folder, a disk
    precondition), because a machine that cannot download is still owed an
    answer.

    The size is stated on purpose. This lane's model is 20 GB — by far the
    largest thing the app has ever offered to fetch on a button press — and a
    download that big must never begin as a surprise."""
    from .. import capabilities, config as cfg, setup_installer
    from ..services import qwen_camera_helper as qch
    missing = list(getattr(e, 'missing', []) or [])
    dir_valid = capabilities.resolve_comfyui_base(cfg.get('comfyui.base_dir') or '')['valid']
    started = []
    if dir_valid:
        for action in missing:
            if action not in setup_installer.INSTALL_ACTIONS:
                continue
            try:
                setup_installer.start(action)
                started.append(action)
            except setup_installer.AlreadyRunning:
                started.append(action)     # in flight still counts as installing
            except Exception:
                pass                       # disk precondition — the text says what to do
    parts = ["Camera angles can't run yet."]
    if not dir_valid:
        parts.append('Point the app at your ComfyUI install folder in Setup ▸ ComfyUI '
                     'and it can install all of this for you.')
    if started:
        gb = sum(setup_installer._MODEL_DOWNLOADS.get(a, {}).get('min_free_gb', 0)
                 for a in started)
        parts.append('I\'ve started downloading the camera-angle weights into your '
                     f'ComfyUI folder (about {gb} GB of free space needed) — watch '
                     'progress in Setup ▸ ComfyUI.')
    else:
        for action in missing:
            spec = setup_installer._MODEL_DOWNLOADS.get(action)
            if spec:
                parts.append('Missing ' + os.path.join(*spec['dest'])
                             + f" — get it from {spec.get('license_url') or spec['url']}.")
    parts.append('Then press 📷 again.')
    return jsonify({'ok': False, 'error': ' '.join(parts),
                    'camera_missing': missing, 'downloading': started,
                    'camera_required': list(qch.CAMERA_REQUIRED)}), 409


def canvas_image_camera_angles(image_id):
    """📷 Re-shoot ONE library picture from other CAMERA positions.

    Body: `{poses: ['right/low/medium', …]}` — stable pose ids from
    services/camera_angles. Answers `{ok, views: [{candidate_id, job_id, pose,
    label}], queued}`.

    Its own route for the same reason ✨ improve has one: `image_id` is a
    `lora_test_image.id`, and the dataset route's id space is a different table.

    WHY THIS IS NOT A VARIATION. The shot catalog can already ask for "profile
    left" — and an edit model answers it by turning the PERSON while the room
    stays put. This lane moves the camera and the backdrop reprojects with it.
    The two produce different pictures from the same sentence, which is why they
    are different verbs rather than one with a checkbox.
    """
    gate = _require_no_stalled_comfyui()
    if gate:
        return gate
    data = request.get_json(silent=True) or {}
    try:
        result = lts.camera_views_for_canvas_image(LOCAL_USER, image_id,
                                                   data.get('poses'))
    except Exception as e:
        from ..services.qwen_camera_helper import CameraModelsMissing
        if isinstance(e, CameraModelsMissing):
            return _camera_missing_response(e)
        return _map_error(e)
    if result is None:
        from ..services import camera_angles as ca
        return jsonify({'error': ca.SOURCE_GONE}), 404
    return jsonify({'ok': True, **result})


def dataset_image_camera_angles(image_id):
    """📷 Re-shoot ONE dataset image from other camera positions.

    The dataset twin of the canvas route — its own route because `image_id`
    here is a `face_dataset_image.id` and the two tables have independent id
    spaces (the same reason ✨ improve keeps two routes). Same body, same
    answers, same installing 409. Results arrive as PENDING dataset candidates
    in the ordinary keep/reject cycle, each born with its angle phrase as the
    caption seed."""
    gate = _require_no_stalled_comfyui()
    if gate:
        return gate
    data = request.get_json(silent=True) or {}
    try:
        result = svc.camera_views_for_dataset_image(LOCAL_USER, image_id,
                                                    data.get('poses'))
    except Exception as e:
        from ..services.qwen_camera_helper import CameraModelsMissing
        if isinstance(e, CameraModelsMissing):
            return _camera_missing_response(e)
        return _map_error(e)
    if result is None:
        from ..services import camera_angles as ca
        return jsonify({'error': ca.SOURCE_GONE}), 404
    return jsonify({'ok': True, **result})


@bp.get('/canvas/image/<int:image_id>/status')
def canvas_image_render_status(image_id):
    """Render state of ONE library image — the ✨ modal's 4-second heartbeat.

    {ok, id, status, url, error}: everything "is my improve done yet" needs
    and nothing more. Its own route per table for the same reason improve has
    two: the two id spaces are independent, and a wrong-table poll would
    happily report a REAL but unrelated row forever."""
    out = lts.image_render_status(LOCAL_USER, image_id)
    if out is None:
        return jsonify({'error': 'not found'}), 404
    return jsonify({'ok': True, **out})


@bp.get('/dataset/image/<int:image_id>/status')
def dataset_image_render_status(image_id):
    """The dataset twin of the canvas status poll — face_dataset_image ids."""
    out = svc.image_render_status(LOCAL_USER, image_id)
    if out is None:
        return jsonify({'error': 'not found'}), 404
    return jsonify({'ok': True, **out})


def camera_catalog():
    """The camera vocabulary the picker draws, plus whether the lane can run.

    Served rather than duplicated so the dial's degrees and the model's tokens
    come from ONE table; `camera_catalog_contract.test.js` reads both sides.

    `unet` is the picker's Model row in one read: `setting` is the saved
    `camera.unet` pin ('' = auto), `effective` the file the next run would
    actually load (None while nothing is installed), `default` the name of the
    Setup-installed build — so the row can SAY what "empty" means instead of
    calling it auto-detect — and `distilled` whether that effective build's
    name reads as an already-few-step merge, in which case runs skip the
    chained speed LoRA (the note under the row is where the user learns that
    BEFORE wondering why their run behaved differently)."""
    from ..services import camera_angles as ca
    from ..services import qwen_camera_helper as qch
    missing = qch.camera_missing_assets()
    effective = qch.resolve_camera_unet()
    return jsonify({**ca.catalog(),
                    'ready': qch.camera_ready(missing),
                    'missing': missing,
                    'unet': {'setting': (cfg.get('camera.unet') or '').strip(),
                             'effective': effective,
                             'default': qch.camera_default_unet(),
                             'distilled': qch.unet_is_distilled(effective)}})


@bp.post('/dataset/<int:dataset_id>/improve/batch')
def dataset_improve_batch(dataset_id):
    """Start the SERVER-side ✨ Upscale & improve batch over a selection.

    Returns immediately with {queued, skipped, engine}; progress rides on the
    dataset's `activity` (kind 'improve'), so it survives a reload, and ⏹ Stop
    generation stops it. The browser no longer loops one request per image.

    `engine` (optional): 'klein' or 'seedvr2' — absent = the improve.engine
    setting. The choice is made ONCE for the whole batch, so a mixed selection
    can never come back half-rewritten and half-restored."""
    data = request.get_json(silent=True) or {}
    ids = data.get('image_ids')
    if not isinstance(ids, list):
        return jsonify({'error': 'image_ids must be a list'}), 400
    engine = (data.get('engine') or '').strip() or None
    gate = _require_no_stalled_comfyui()
    if gate:
        return gate
    try:
        result = svc.start_bulk_improve(
            current_app._get_current_object(), LOCAL_USER, dataset_id, ids,
            engine=engine)
    except Exception as e:
        engine_error = _improve_engine_error(e)
        if engine_error:
            return engine_error
        return _map_error(e)
    return jsonify({'ok': True, **result})


@bp.post('/dataset/image/<int:image_id>/regenerate')
def dataset_image_regenerate(image_id):
    data = request.get_json(silent=True) or {}
    # Optional edited core prompt from the tile's ✏️ bubble — None keeps the
    # current behaviour (recover from the row / label); the identity guard is
    # re-applied on top either way (see regenerate_image).
    edited_prompt = (data.get('prompt') or '').strip() or None
    # Optional engine override: the generator currently selected in the
    # workspace (absent = legacy behaviour, reuse the row's origin engine).
    engine = (data.get('engine') or '').strip() or None
    klein_model = (data.get('klein_model') or '').strip() or None
    try:
        from flask import current_app
        # `engine` is absent for an ordinary Retry. The service then resolves the
        # stored row provenance (Krea/API tag or Klein model filename) before its
        # target-specific preflight; doing a Klein check here would reject a Krea
        # retry before it ever reached Krea's own preflight.
        job_id = svc.regenerate_image(LOCAL_USER, image_id,
                                      lora_strength=data.get('lora_strength'),
                                      prompt=edited_prompt,
                                      engine=engine, klein_model=klein_model,
                                      generation_lora_preset=data.get('generation_lora_preset'),
                                      app=current_app._get_current_object())
    except Exception as e:
        from ..services.klein_edit_helper import KleinModelsMissing
        from ..services.krea_edit_helper import KreaModelsMissing
        if isinstance(e, svc.KleinNodesMissing):
            return _klein_missing_response(e.missing, e.missing_nodes)
        if isinstance(e, KleinModelsMissing):
            return _klein_missing_response(e.missing)  # auto-download, tell them to retry
        if isinstance(e, KreaModelsMissing):
            return _krea_missing_response(e)
        return _map_error(e)
    if job_id is None:
        return jsonify({'error': 'not found'}), 404
    return jsonify({'ok': True, 'job_id': job_id})


@bp.post('/dataset/<int:dataset_id>/import-zip')
def dataset_import_zip(dataset_id):
    """Merge an EXISTING training dataset (ZIP of images + kohya-style same-stem
    .txt captions) into this dataset. Aspect preserved, dHash dedupe, captions
    attached to the rows. An image already here is not re-added, but its sidecar
    caption IS applied to the row that holds it (caption-elsewhere round trip)."""
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    f = request.files.get('file')
    if not f or not f.filename:
        return jsonify({'error': 'no file'}), 400
    stats = {}
    try:
        ids, failed = svc.import_dataset_zip(
            LOCAL_USER, dataset_id, _uploaded_archive_stream(f), stats=stats)
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    return jsonify({'ok': True, 'imported': len(ids), 'failed': failed,
                    'failed_reasons': stats.get('failed_reasons', {}),
                    'duplicates': stats.get('duplicates', 0),
                    'captions': stats.get('captions', 0),
                    # Captions that landed on images ALREADY in the dataset (the
                    # caption-elsewhere round trip) vs those left alone because
                    # the row was already captioned here.
                    'captions_applied': stats.get('captions_applied', 0),
                    'captions_kept': stats.get('captions_kept', 0),
                    'small': stats.get('small', 0)})


@bp.post('/dataset/<int:dataset_id>/import-folder')
def dataset_import_folder(dataset_id):
    """Merge an EXISTING training dataset from a FOLDER on this machine's disk
    (images + kohya-style same-stem .txt captions, any depth) — same merge as
    import-zip without zipping first. Body: {path}. Local single-user app: an
    arbitrary path is fine (it's the user's own disk); a missing folder is a
    clear 400, non-image files are ignored."""
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    data = request.get_json(silent=True) or {}
    path = (data.get('path') or '').strip()
    if not path:
        return jsonify({'error': 'path is required'}), 400
    stats = {}
    try:
        ids, failed = svc.import_dataset_folder(LOCAL_USER, dataset_id, path, stats=stats)
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    return jsonify({'ok': True, 'imported': len(ids), 'failed': failed,
                    'failed_reasons': stats.get('failed_reasons', {}),
                    'duplicates': stats.get('duplicates', 0),
                    'captions': stats.get('captions', 0),
                    # Captions that landed on images ALREADY in the dataset (the
                    # caption-elsewhere round trip) vs those left alone because
                    # the row was already captioned here.
                    'captions_applied': stats.get('captions_applied', 0),
                    'captions_kept': stats.get('captions_kept', 0),
                    'small': stats.get('small', 0)})


@bp.post('/dataset/<int:dataset_id>/import-from-dataset')
def dataset_import_from_dataset(dataset_id):
    """Copy the images picked in ANOTHER dataset of this library into this one.
    Body: {source_dataset_id, image_ids}. Captions (with their writer stamp) and
    framing travel with the pixels, near-duplicates of what is already here are
    skipped, and the source dataset is only read. Full frame, never head-cropped:
    these images were already curated once."""
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': 'JSON body must be an object'}), 400
    stats = {}
    try:
        source_id = dataset_activity.normalize_dataset_id(data.get('source_dataset_id'))
        ids, failed = svc.import_from_dataset(
            LOCAL_USER, dataset_id, source_id, data.get('image_ids'), stats=stats)
    except Exception as e:
        return _map_error(e)
    return jsonify({'ok': True, 'imported': len(ids), 'failed': failed,
                    'duplicates': stats.get('duplicates', 0),
                    'small': stats.get('small', 0)})


@bp.post('/dataset/<int:dataset_id>/captions/replace')
def dataset_captions_replace(dataset_id):
    """Bulk find/replace across the KEPT images' captions.
    Body: {find: str, replace: str, mode: 'text'|'tag'} — 'tag' does whole-tag
    (comma-separated) replacement/removal for booru captions."""
    data = request.get_json(silent=True) or {}
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    try:
        n = svc.replace_in_captions(LOCAL_USER, dataset_id,
                                    data.get('find'), data.get('replace') or '',
                                    mode=data.get('mode') or 'text')
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    return jsonify({'ok': True, 'changed': n})


@bp.post('/dataset/<int:dataset_id>/captions/write-files')
def dataset_captions_write_files(dataset_id):
    """Write kohya-style same-stem .txt captions NEXT TO the kept images in the
    dataset folder (same text as the export ZIP: trigger prepended) — for
    external tools that read the folder directly, no ZIP download needed.
    Overwrites existing .txt files (resync)."""
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    try:
        res = svc.write_caption_files(LOCAL_USER, dataset_id)
    except Exception as e:
        return _map_error(e)
    return jsonify(res)


@bp.post('/dataset/<int:dataset_id>/similar-images')
def dataset_similar_images(dataset_id):
    """Compare the filtered grid without running training or changing any status."""
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': 'JSON body must be an object'}), 400
    try:
        ids = svc.normalize_batch_image_ids(data.get('ids'))
        after = data.get('after')
        if after is not None:
            after = tuple(svc.normalize_batch_image_ids(after))
            if len(after) != 2 or after[0] >= after[1]:
                raise ValueError('Invalid pair cursor')
    except ValueError as exc:
        return jsonify({'error': str(exc)}), 400
    return jsonify({'ok': True, **svc.review_similar_images(dataset_id, ids, after=after)})


@bp.post('/dataset/<int:dataset_id>/images/batch')
def dataset_images_batch(dataset_id):
    """Multi-select curation: apply one action to many images in one request.
    Body: {ids: [int, ...], action: keep|reject|pending|delete|clear_caption}."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': 'JSON body must be an object'}), 400
    action = data.get('action')
    ids = data.get('ids')
    if action not in svc.BATCH_ACTIONS:
        return jsonify({'error': 'invalid action'}), 400
    try:
        ids = svc.normalize_batch_image_ids(ids)
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    try:
        n = svc.batch_image_action(LOCAL_USER, dataset_id, ids, action)
    except Exception as e:
        return _map_error(e)
    return jsonify({'ok': True, 'affected': n})


@bp.post('/dataset/<int:dataset_id>/purge')
def dataset_purge(dataset_id):
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    n = svc.purge_unused(LOCAL_USER, dataset_id)
    return jsonify({'ok': True, 'purged': n})


@bp.post('/dataset/image/<int:image_id>/caption')
def dataset_image_caption(image_id):
    data = request.get_json(silent=True) or {}
    # caption_short only touched when the key is present (the expanded editor sends it);
    # the inline long-caption textarea omits it so it can't wipe an existing short.
    kwargs = {'short': data['caption_short']} if 'caption_short' in data else {}
    ok = svc.set_image_caption(LOCAL_USER, image_id, data.get('caption', ''), **kwargs)
    return (jsonify({'ok': True}), 200) if ok else (jsonify({'error': 'not found'}), 404)


@bp.post('/dataset/image/<int:image_id>/crop')
def dataset_image_crop(image_id):
    data = request.get_json(silent=True) or {}
    try:
        ok = svc.crop_image(LOCAL_USER, image_id,
                            int(data['x']), int(data['y']), int(data['w']), int(data['h']))
    except (KeyError, ValueError, TypeError):
        return jsonify({'error': 'invalid crop box'}), 400
    return (jsonify({'ok': True}), 200) if ok else (jsonify({'error': 'not found'}), 404)


@bp.post('/dataset/image/<int:image_id>/mirror')
def dataset_image_mirror(image_id):
    """Permanently flip one owned dataset image horizontally in place."""
    try:
        result = svc.mirror_image(LOCAL_USER, image_id)
    except Exception as e:
        return _map_error(e)
    if result is None:
        return jsonify({'error': 'not found'}), 404
    return jsonify({'ok': True, **result})


@bp.post('/dataset/image/<int:image_id>/rotate')
def dataset_image_rotate(image_id):
    """Permanently turn one owned dataset image by {degrees} CLOCKWISE (90/180/270).

    Idea by 1Tomber (GitHub #17). Deliberately its own route rather than an
    option of /crop: the crop lane RESAMPLES (it rescales the box to a fixed
    long side), which costs detail however the result is then encoded, while a
    quarter turn resamples nothing — it permutes existing pixels. This route
    keeps the file's real format and its exact pixels."""
    data = request.get_json(silent=True) or {}
    try:
        result = svc.rotate_image(LOCAL_USER, image_id, data.get('degrees'))
    except Exception as e:
        return _map_error(e)
    if result is None:
        return jsonify({'error': 'not found'}), 404
    return jsonify({'ok': True, **result})


@bp.get('/dataset/<int:dataset_id>/export')
def dataset_export(dataset_id):
    try:
        return _zip_download(
            lambda output: svc.write_export_zip(LOCAL_USER, dataset_id, output),
            f'dataset_{dataset_id}.zip')
    except ValueError as e:
        return _map_error(e)


@bp.get('/dataset/<int:dataset_id>/backup')
def dataset_backup(dataset_id):
    """Full portable backup (manifest + settings + ALL images with status/captions/
    scores) — distinct from /export, the training-format ZIP."""
    ds = svc.get_dataset(LOCAL_USER, dataset_id)
    safe = ''.join(c if c.isalnum() or c in '-_' else '_' for c in (ds.name if ds else str(dataset_id)))
    try:
        return _zip_download(
            lambda output: svc.write_backup_zip(LOCAL_USER, dataset_id, output),
            f'lds_backup_{safe}.zip')
    except ValueError as e:
        return _map_error(e)


@bp.post('/dataset/backup/import')
def dataset_backup_import():
    """Restore a backup zip as a NEW dataset."""
    f = request.files.get('file')
    if not f or not f.filename:
        return jsonify({'error': 'no file'}), 400
    try:
        ds = svc.import_backup_zip(LOCAL_USER, _uploaded_archive_stream(f))
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    return jsonify({'ok': True, 'id': ds.id, 'name': ds.name})


# ---------------------------------------------------------------------------
# Publish to Hugging Face (export a dataset repo to the Hub — export only)
# ---------------------------------------------------------------------------

def dataset_publish_hf_whoami(dataset_id):
    """Prefill helper for the Publish modal: the token owner's username and the
    suggested `<username>/<slug>` repo id. Best-effort — a missing/invalid token
    just yields username=null (the modal degrades to a free-text field)."""
    from ..services import hf_publish
    ds = svc.get_dataset(LOCAL_USER, dataset_id)
    if not ds:
        return jsonify({'error': 'not found'}), 404
    username = hf_publish.hf_namespace(cfg.secret('HF_TOKEN'))
    return jsonify({'ok': True, 'username': username,
                    'default_repo_id': hf_publish.default_repo_id(username, ds),
                    'licenses': list(hf_publish.LICENSE_CHOICES)})


def dataset_publish_hf(dataset_id):
    """Kick off the background upload of this dataset to the HF Hub. Server-side
    guards: HF_TOKEN must exist, `consent` MUST be true (not merely a UI checkbox),
    dataset must exist. The slow upload runs in a daemon thread; the UI polls the
    status route. Structured preflight errors (read-only token, repo exists) also
    surface via the status poll."""
    from ..services import hf_publish
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    token = cfg.secret('HF_TOKEN')
    if not token:
        return jsonify({'error': 'no Hugging Face token configured — paste an '
                        'HF_TOKEN in Settings ▸ API keys'}), 400
    data = request.get_json(silent=True) or {}
    if data.get('consent') is not True:
        return jsonify({'error': 'you must confirm you have the right to share these '
                        'images and the consent of any identifiable person'}), 400
    repo_id = (data.get('repo_id') or '').strip()
    if not repo_id:
        return jsonify({'error': 'repo id is required'}), 400
    license = (data.get('license') or '').strip().lower()
    if license not in hf_publish.LICENSE_CHOICES:
        return jsonify({'error': f'unsupported license: {license or "(empty)"}'}), 400
    out = hf_publish.start_publish(
        current_app._get_current_object(), dataset_id, repo_id,
        private=bool(data.get('private', True)), nfaa=bool(data.get('nfaa', True)),
        license=license, include_ref=bool(data.get('include_ref', False)), token=token)
    return jsonify({'ok': True, **out})


def dataset_publish_hf_status(dataset_id):
    """Poll: {state: idle|running|done|error, repo_url, error, error_code, count}."""
    from ..services import hf_publish
    return jsonify(hf_publish.publish_status(dataset_id))


@bp.get('/dataset/<int:dataset_id>/img/<path:filename>')
def dataset_image_file(dataset_id, filename):
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    return send_from_directory(dataset_path(dataset_id), filename)


@bp.get('/dataset/<int:dataset_id>/thumb/<path:filename>')
def dataset_image_thumb(dataset_id, filename):
    """The same image at tile size — cached WebP instead of the original bytes.

    Every caller that draws a ~100-400 px tile asks for this one; the lightbox,
    the ⬇ download and the board's PNG export keep asking `/img/` because they
    are the places the full resolution is the point.

    `?s=` is a hint, snapped onto a fixed ladder (see `clamp_thumb_side`) so no
    URL can mint an unbounded cache. Anything a thumbnail is the wrong answer for
    — a missing file, an animated GIF, a picture already smaller than the ask —
    falls through to the ORIGINAL bytes via the very same `send_from_directory`
    the `/img/` route uses, so this endpoint's success, 404 and traversal
    behaviour are its behaviour by construction rather than by imitation.

    Deliberately NOT long-cached in the browser: the filename of a dataset image
    survives crop, rotate, ✨ improve and regenerate, so a URL's content really
    does change. The on-disk key carries the source's mtime and size, which makes
    the SERVER side always fresh; letting the browser revalidate keeps the client
    side fresh too, and a 304 carries no pixels — the byte win is untouched.
    """
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    folder = dataset_path(dataset_id)
    side = dataset_thumbs.clamp_thumb_side(request.args.get('s'))
    src = safe_join(folder, filename)
    thumb = (dataset_thumbs.ensure_thumb(dataset_id, src, filename, side)
             if src else None)
    if thumb is None:
        return send_from_directory(folder, filename)
    return send_file(thumb, mimetype='image/webp', max_age=0,
                     conditional=True)


# ---------------------------------------------------------------------------
# LoRA Test Studio routes (checkpoint x strength sweep, per-dataset)
# ---------------------------------------------------------------------------

@bp.get('/dataset/<int:dataset_id>/lora-test/status')
def lora_test_status(dataset_id):
    """Poll payload: testable checkpoints, grid cells, scores, best cell,
    pending count and persisted best_settings. family scopes the pipeline
    (ZIT/SDXL/Krea); absent means the dataset's effective default family."""
    payload = lts.studio_payload(LOCAL_USER, dataset_id, family=request.args.get('family'))
    readiness_usage.studio_models_seen((payload or {}).get('generation_readiness'))
    return (jsonify(payload), 200) if payload else (jsonify({'error': 'not found'}), 404)


@bp.post('/dataset/<int:dataset_id>/lora-test/run')
def lora_test_run(dataset_id):
    gate = _require_comfyui()
    if gate:
        return gate
    gate = _require_no_stalled_comfyui()
    if gate:
        return gate
    d = request.get_json(silent=True) or {}
    try:
        res = lts.create_run(LOCAL_USER, dataset_id,
                             d.get('checkpoints') or [], d.get('strengths') or [],
                             # Shared settings match Generate in one object with the same wire keys.
                             # Prompt batches run once per selected prompt; absent means a single prompt.
                             lts.StudioGenSettings.from_payload(d),
                             family=d.get('family'), prompts=d.get('prompts'))
    except Exception as e:
        from ..services.lora_test_studio import StudioArchMismatch, StudioAssetsMissing
        if isinstance(e, StudioArchMismatch):   # wrong-arch checkpoint → actionable 409
            return _studio_arch_mismatch_response(e)
        if isinstance(e, StudioAssetsMissing):  # models/nodes absent → actionable 409
            return _studio_missing_response(e)
        return _map_error(e)
    return jsonify({'ok': True, 'created': res['created'], 'seed': res['seed'],
                    'count': res.get('count', 1)})


@bp.post('/dataset/lora-test/image/<int:image_id>/rate')
def lora_test_rate(image_id):
    d = request.get_json(silent=True) or {}
    ok = lts.rate_image(LOCAL_USER, image_id, d.get('rating'))
    return (jsonify({'ok': True}), 200) if ok else (jsonify({'ok': False, 'error': 'invalid'}), 400)


@bp.post('/dataset/<int:dataset_id>/lora-test/cancel')
def lora_test_cancel(dataset_id):
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    n = lts.cancel_run(LOCAL_USER, dataset_id)
    return jsonify({'ok': True, 'cancelled': n})


@bp.post('/dataset/<int:dataset_id>/lora-test/confirm-comfyui-restart')
def lora_test_confirm_comfyui_restart(dataset_id):
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    data = request.get_json(silent=True) or {}
    if data.get('confirmed_comfyui_restart') is not True:
        return jsonify({'error': 'Confirm that you restarted ComfyUI before clearing this paused job.'}), 400
    gate = _require_comfyui(force=True)
    if gate:
        return gate
    try:
        cancelled = lts.confirm_unknown_comfyui_restart(
            LOCAL_USER, dataset_id=dataset_id, restart_confirmed=True)
    except Exception as e:
        return _map_error(e)
    return jsonify({'ok': True, 'cancelled': cancelled, 'resumable': True})


@bp.post('/dataset/<int:dataset_id>/lora-test/resume')
def lora_test_resume(dataset_id):
    gate = _require_comfyui()
    if gate:
        return gate
    gate = _require_no_stalled_comfyui()
    if gate:
        return gate
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    try:
        res = lts.resume_run(LOCAL_USER, dataset_id)
    except Exception as e:
        return _map_error(e)
    return jsonify({'ok': True, **res})


@bp.post('/dataset/<int:dataset_id>/lora-test/best')
def lora_test_best(dataset_id):
    d = request.get_json(silent=True) or {}
    try:
        best = lts.set_best_settings(LOCAL_USER, dataset_id,
                                     d.get('checkpoint'), d.get('strength'),
                                     z_model=d.get('z_model'), cfg=d.get('cfg'),
                                     steps=d.get('steps'), steps2=d.get('steps2'),
                                     aspect=d.get('aspect'),
                                     # Stacked LoRAs accompany the leading LoRA.
                                     stack=d.get('stack'))
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    return jsonify({'ok': True, 'best_settings': best})


@bp.delete('/dataset/<int:dataset_id>/lora-test/best')
def lora_test_best_clear(dataset_id):
    """Delete saved dataset settings. family deletes only that pipeline's
    best settings; absent means every family."""
    try:
        lts.clear_best_settings(LOCAL_USER, dataset_id, family=request.args.get('family'))
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    return jsonify({'ok': True})


@bp.delete('/dataset/<int:dataset_id>/lora-test/prompt')
def lora_test_prompt_delete(dataset_id):
    """Delete a recent prompt and its test cells/images."""
    d = request.get_json(silent=True) or {}
    try:
        n = lts.delete_prompt(LOCAL_USER, dataset_id, d.get('prompt', ''))
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    return jsonify({'ok': True, 'deleted': n})


@bp.post('/dataset/<int:dataset_id>/lora-test/score-faces')
def lora_test_score_faces(dataset_id):
    """Objective Studio face scoring against the dataset reference using
    InsightFace in a CPU subprocess, without a GPU window, for best epoch."""
    d = request.get_json(silent=True) or {}
    try:
        res = lts.score_faces(LOCAL_USER, dataset_id, family=d.get('family'))
    except ValueError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    return jsonify({'ok': True, **res})


@bp.post('/dataset/<int:dataset_id>/lora-test/export-grid')
def lora_test_export_grid(dataset_id):
    """Compose ONE run's checkpoint × strength grid into a single shareable image
    (labels + FORMAT headers baked in) and stream it as a browser download — the
    classic XY plot, clean, ready for Civitai/Reddit.

    DB-only + PIL (no ComfyUI, so ungated). Body: {family, run_seed, prompt (run
    identity — null = most recent run), aspect ('16:9'… or 'all'), include_prompt
    (default false — prompts can be personal/NSFW), cell_size (512|768), format
    ('jpeg'|'png'), footer (bool)}. 404 unknown dataset ; 409 empty/unknown run."""
    if not svc.get_dataset(LOCAL_USER, dataset_id):
        return jsonify({'error': 'not found'}), 404
    d = request.get_json(silent=True) or {}
    try:
        data, mime, meta = sge.export_grid(
            LOCAL_USER, dataset_id,
            family=d.get('family'), run_seed=d.get('run_seed'), prompt=d.get('prompt'),
            image_ids=d.get('image_ids') if 'image_ids' in d else None,
            aspect=d.get('aspect'), include_prompt=bool(d.get('include_prompt')),
            cell_size=d.get('cell_size'), fmt=d.get('format'),
            footer=d.get('footer', True))
    except sge.GridExportEmpty as e:
        return jsonify({'error': str(e)}), 409
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    resp = current_app.response_class(data, mimetype=mime)
    resp.headers['Content-Disposition'] = f'attachment; filename="{meta["download_name"]}"'
    resp.headers['Content-Length'] = str(len(data))
    # Surface the cap decision so the UI can note « downscaled to fit » after the fact.
    resp.headers['X-Grid-Downscaled'] = '1' if meta['downscaled'] else '0'
    resp.headers['X-Grid-Size'] = f'{meta["width"]}x{meta["height"]}'
    return resp


@bp.get('/index_config')
def index_config():
    """Static config for the Studio's generation-settings panel (Krea sampler/
    scheduler dropdowns + always-on LoRA candidates). Deterministic field list:
    only fields actually read by StudioGenerationSettings.jsx off /api/index_config
    (`config.krea_loras`, `config.krea_samplers`, `config.krea_schedulers`) — SRC's
    route also returns zimage/sdxl model lists, prompt-builder options, klein
    models etc., none of which any lifted component reads."""
    return jsonify({
        'krea_loras': get_krea_loras(),
        'krea_samplers': KREA_ALLOWED_SAMPLERS,
        'krea_schedulers': KREA_ALLOWED_SCHEDULERS,
        # Presets of the sampler this app ships (utils/kreaSamplerChoice.js splits
        # them back out of the one dropdown). Published unconditionally, NOT gated
        # on the node being installed: the preflight is what turns "you picked one
        # and it isn't there" into an actionable 409, and hiding the option instead
        # would leave someone who wants it with nothing to click and no explanation.
        'krea_sampler_presets': list(KREA_SAMPLER_PRESETS),
        # The krea_hires.* setting as numbers, so the Studio panel's "Settings
        # default" option can SAY what it is ("off" / "1.5x") instead of being a
        # blind deferral. Numbers, not the injector's resolved form: a panel
        # needs the 1.0 to print "off", not a None it would have to translate.
        'krea_hires_defaults': lts.krea_hires_defaults(),
    })
