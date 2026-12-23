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

``/work`` carries everything the person made here, file by file: to the computer before Stop or
Destroy and every half hour (lds_cloud.outgoing), and back onto the next machine
(lds_cloud.incoming). A computer with an older LDS goes on with the full backup's own routes.
"""
import io
import json
import os

from flask import Blueprint, Response, abort, current_app, jsonify, request

from .. import capabilities
from .. import config as cfg
from ..services import civitai_link, comfyui_restart, hf_link
from ..services import full_backup as fb
from ..services.lds_cloud import frames, hf, incoming, journal, models, outgoing, pieces, settings, work

bp = Blueprint('cloud_machine', __name__, url_prefix='/api/cloud-machine')


@bp.before_request
def _only_on_a_rented_machine():
    if not capabilities.cloud_machine():
        abort(404)


def _answer(fn):
    try:
        response = jsonify({'ok': True, **fn()})
    except (civitai_link.LinkError, hf_link.HfError, outgoing.Refused, incoming.Refused) as exc:
        return jsonify({'ok': False, 'error': str(exc), 'code': getattr(exc, 'code', None)}), exc.status
    except frames.Cut as exc:
        return jsonify({'ok': False, 'error': str(exc)}), 400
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
                            'machine': work.report(), 'work': {'version': outgoing.VERSION, 'not_saved': work.left_out()}})


# ── the person's work, to the computer and back ─────────────────────────────

@bp.before_app_request
def _work_on_its_way():
    """While the saved work is on its way back here, the base it replaces takes no change."""
    if (request.method in ('GET', 'HEAD', 'OPTIONS') or not capabilities.cloud_machine()
            or (request.path.startswith(('/api/cloud-machine/', '/api/setup/', '/api/plugins/'))
                and request.path != '/api/cloud-machine/dataset')):
        return None
    message = incoming.returning()
    return (jsonify({'ok': False, 'error': message, 'code': 'work_returning'}), 503) if message else None


def _numbers(*names):
    try:
        return [max(0, int(request.args.get(name) or 0)) for name in names]
    except ValueError:
        abort(400)


@bp.post('/work/start')
def start_work():
    app = current_app._get_current_object()
    return _answer(lambda: outgoing.start(app, _body().get('known')))


@bp.get('/work/status')
def work_status():
    return _answer(lambda: outgoing.status(request.args.get('id')))


@bp.get('/work/listing')
def work_listing():
    return _answer(lambda: {'work': outgoing.listing(request.args.get('id'))})


@bp.post('/work/want')
def want_work():
    return _answer(lambda: outgoing.want(_body().get('id'), _body().get('files')))


@bp.get('/work/stream')
def stream_work():
    try:
        body = outgoing.stream(request.args.get('id'), *_numbers('at', 'offset'))
    except outgoing.Refused as exc:
        return jsonify({'ok': False, 'error': str(exc)}), exc.status
    return Response(body, mimetype='application/octet-stream', headers={'Cache-Control': 'no-store'})


@bp.post('/work/finish')
def finish_work():
    return _answer(lambda: outgoing.finish(_body().get('id')) or {})


@bp.get('/work/return')
def returning_work():
    return _answer(lambda: {'work': incoming.report()})


@bp.get('/work/arriving')
def arriving_work():
    """What the person who works on this machine is told about it."""
    return _answer(incoming.arriving)


def _sent():
    """The body of a request that carries files, already read by the app's own guards (64 MB at most)."""
    return io.BytesIO(request.get_data()).read


@bp.post('/work/begin')
def begin_work():
    """The list of the files that come back, packed like them: it can be long."""
    def run():
        for file in frames.Stream(_sent()):
            return {'work': incoming.begin(json.loads(b''.join(file)))}
        raise frames.Cut('The list is empty.')
    return _answer(run)


@bp.post('/work/put')
def put_work():
    return _answer(lambda: incoming.put(_sent()))


@bp.post('/work/commit')
def commit_work():
    """The first part is here: restart LDS, which then opens the person's own base."""
    from ..plugins import restart
    from ..services import updater
    lost = _body().get('lost') or ()
    try:
        if incoming.commit(lost) == 'placed':
            return jsonify({'ok': True, 'state': 'placed'})
        gate = restart.freeze_when_idle('putting your saved work back')
    except incoming.Refused as exc:
        return jsonify({'ok': False, 'error': str(exc), 'code': exc.code}), exc.status
    except restart.RestartBlocked as exc:
        return jsonify({'ok': False, 'error': str(exc), 'code': 'busy'}), 409
    try:
        updater.schedule_restart(block_during_update=True)
    except updater.UpdateInProgressError:
        gate.release()
        return jsonify({'ok': False, 'error': 'LDS is updating itself on the machine.', 'code': 'busy'}), 409
    except Exception:
        gate.release()
        raise
    response = jsonify({'ok': True, 'state': 'restarting'})
    response.call_on_close(gate.finished.wait)     # the thread that holds the locks lives until the exit
    return response


@bp.post('/pieces')
def take_piece():
    """A piece of a file the computer sends over several connections (lds_cloud.pieces)."""
    try:
        pieces.put(request.args.get('name'), *_numbers('at'), request.get_data())
    except ValueError as exc:
        return jsonify({'ok': False, 'error': str(exc)}), 400
    except OSError as exc:
        return jsonify({'ok': False, 'error': 'This machine could not write the file'
                        + (': its disk is full.' if exc.errno == 28 else '.')}), 507
    return jsonify({'ok': True})


@bp.post('/dataset')
def take_dataset():
    """A dataset of the computer, whose archive came in pieces."""
    from ..services import face_dataset_service as svc
    data = _body()
    try:
        with pieces.whole(data.get('name'), data.get('sha256')) as archive:
            return jsonify({'ok': True, 'id': svc.import_backup_zip(cfg.LOCAL_USER, archive).id})
    except ValueError as exc:
        return jsonify({'ok': False, 'error': str(exc)}), 400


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
