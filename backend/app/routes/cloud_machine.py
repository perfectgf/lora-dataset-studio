"""The rented machine's side of LDS Cloud, under ``/api/cloud-machine``: only on a machine LDS
Cloud rented (capabilities.cloud_machine), 404 everywhere else.

Test Studio's "Add a model" queues Civitai links here (``/models``). The LDS on the person's
computer, reaching this machine through the portal token and its pinned certificate, collects the
waiting links (``/resolve-queue``), answers each one with the file's description and a temporary
download link (``/resolve``), does the same for the gated Hugging Face files Setup or a training
waits for (``/hf-queue``, ``/hf-resolve``), reads what was installed here for the cloud profile,
with what this machine is doing and what its backup leaves out (``/profile``), and removes the
backup archives it has saved (``/backup/forget``). While it prepares this machine from the cloud
profile, it holds ComfyUI's automatic restarts (``/comfyui-hold``), and it first brings the person's settings and API keys (``/settings``, lds_cloud.settings: never the
vast.ai key, never a path or an address of the computer). Every POST passes the app's CSRF guard,
the computer's included.
"""
import os

from flask import Blueprint, abort, current_app, jsonify, request

from .. import capabilities
from ..services import civitai_link, comfyui_restart, hf_link
from ..services import full_backup as fb
from ..services.lds_cloud import hf, journal, models, settings, work

bp = Blueprint('cloud_machine', __name__, url_prefix='/api/cloud-machine')


@bp.before_request
def _only_on_a_rented_machine():
    if not capabilities.cloud_machine():
        abort(404)


def _answer(fn):
    try:
        response = jsonify({'ok': True, **fn()})
    except (civitai_link.LinkError, hf_link.HfError) as exc:
        return jsonify({'ok': False, 'error': str(exc)}), exc.status
    response.headers['Cache-Control'] = 'no-store'
    return response


def _body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


@bp.post('/settings')
def receive_settings():
    """The computer's settings and API keys, filtered again here, saved like Settings saves them.
    The answer names the keys and counts the settings; it never carries a value."""
    try:
        saved = settings.apply_here(_body())
    except ValueError as exc:
        return jsonify({'ok': False, 'error': str(exc)}), 400
    response = jsonify({'ok': True, **saved})
    response.headers['Cache-Control'] = 'no-store'
    return response


@bp.get('/models')
def list_models():
    return _answer(models.jobs)


@bp.post('/models')
def add_model():
    data = _body()
    return _answer(lambda: {'job': models.add(data.get('link'), data.get('expect'))})


@bp.post('/models/<job_id>/retry')
def retry_model(job_id):
    return _answer(lambda: {'job': models.retry(job_id)})


@bp.get('/resolve-queue')
def resolve_queue():
    return _answer(lambda: {'jobs': models.pending()})


@bp.post('/resolve')
def resolve():
    data = _body()
    if data.get('error'):
        return _answer(lambda: {'job': models.failed(data.get('id'), data['error'])})
    return _answer(lambda: {'job': models.resolved(data.get('id'), data.get('item'), data.get('url'),
                                                   data.get('expires_at'))})


@bp.get('/hf-queue')
def hf_queue():
    return _answer(lambda: {'jobs': hf.pending()})


@bp.post('/hf-resolve')
def hf_resolve():
    data = _body()
    if data.get('error'):
        hf.failed(data.get('id'), data['error'])
        return _answer(dict)
    return _answer(lambda: hf.resolved(data.get('id'), data) or {})


@bp.get('/profile')
def profile():
    registry = current_app.extensions.get('lds_plugins')
    return _answer(lambda: {'profile': journal.snapshot(registry), 'fingerprint': journal.backup_fingerprint(),
                            'machine': work.report()})


@bp.post('/comfyui-hold')
def comfyui_hold():
    """``{"hold": true, "seconds": n}`` while the computer prepares this machine, renewed as it
    goes; ``{"hold": false}`` at the plugins' restart and at the end: ComfyUI then restarts once
    for every node pack installed meanwhile (services.comfyui_restart)."""
    data = _body()
    if data.get('hold'):
        return _answer(lambda: comfyui_restart.hold(data.get('seconds')))
    return _answer(comfyui_restart.release)


@bp.post('/backup/forget')
def forget_backup():
    """Delete an archive the computer has saved: only a full backup of this LDS, by its name."""
    path = fb.resolve_backup_file(str(_body().get('name') or ''))
    if path and os.path.basename(path).startswith('lds-full-backup-'):
        try:
            os.remove(path)
        except OSError:
            return jsonify({'ok': False, 'error': 'The machine could not delete this backup.'}), 500
    return jsonify({'ok': True})
