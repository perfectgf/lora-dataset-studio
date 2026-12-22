"""Back up everything — a single master archive of every dataset + the app
config (secrets excluded), produced/restored as a background job so a
multi-gigabyte library never rides on a blocking request.

Endpoints (all under /api/backup):
    POST /full/start            start a background backup
    GET  /full/status           poll it {state, done, total, current, result|error}
    GET  /full/download?name=   download a produced archive (validated basename)
    POST /full/open-folder      reveal the backups folder in the file explorer
    GET  /full/restore/space?size=  can the data drive receive an upload this big?
    POST /full/restore          upload a backup zip; a MASTER archive starts a
                                background restore, a single-dataset backup is
                                imported inline (one button restores both)
    GET  /full/restore/status   poll the restore job

The restore upload is an archive upload (``_DATASET_ARCHIVE_UPLOAD_ENDPOINTS`` in
app/__init__.py lists ``backup.full_restore``): no size ceiling, staged on the
data drive after a free-space check. The UI asks /full/restore/space first,
because a browser that is refused mid-upload reports a dropped connection, never
the reason.
"""
import io
import os

from flask import Blueprint, current_app, jsonify, request, send_file
from werkzeug.exceptions import RequestEntityTooLarge

from ..config import LOCAL_USER
from .. import config as cfg
from ..services import full_backup as fb
from ..services import face_dataset_service as svc

bp = Blueprint('backup', __name__, url_prefix='/api/backup')


class _SeekableProxy:
    """Makes `.seekable()` answer True on a stream that seek()/tell() already
    proved seekable, but whose class doesn't expose the attribute.

    Werkzeug spools a large upload into a `tempfile.SpooledTemporaryFile`, and
    on Python < 3.11 that class does not proxy `seekable` at all (fixed by
    https://github.com/python/cpython/issues/85781). `zipfile.ZipFile.open()`
    reads `file.seekable` as a bare attribute, so the missing one raises
    `AttributeError: 'SpooledTemporaryFile' object has no attribute
    'seekable'` on every restore past that size — reported by firebird4579
    (Discord) on Python 3.10.6. Everything else is delegated straight through."""

    def __init__(self, stream):
        self._stream = stream

    def seekable(self):
        return True

    def __getattr__(self, name):
        return getattr(self._stream, name)


def _uploaded_stream(file_storage):
    """A rewound, seekable upload stream, enforcing an operator-set archive cap."""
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
    if not callable(getattr(stream, 'seekable', None)):
        stream = _SeekableProxy(stream)
    return stream


@bp.post('/full/start')
def full_start():
    """Kick off a background 'back up everything'. 409 if one is already running,
    or if the disk can't hold it (checked up front so the user isn't told to wait
    for a run that will fail)."""
    try:
        fb.check_disk_space()
    except fb.DiskSpaceError as exc:
        return jsonify({'ok': False, 'error': str(exc)}), 409
    body = request.get_json(silent=True) or {}
    try:
        # include_studio comes from the computer that rented this machine (LDS Cloud).
        fb.start_backup(current_app._get_current_object(), LOCAL_USER,
                        include_loras=bool(body.get('include_loras')),
                        include_studio=bool(body.get('include_studio')))
    except fb.AlreadyRunning as exc:
        return jsonify({'ok': False, 'error': str(exc)}), 409
    return jsonify({'ok': True, 'running': True})


@bp.get('/full/status')
def full_status():
    return jsonify(fb.status('backup'))


@bp.get('/full/download')
def full_download():
    path = fb.resolve_backup_file(request.args.get('name') or '')
    if not path:
        return jsonify({'ok': False, 'error': 'backup not found'}), 404
    return send_file(path, mimetype='application/zip', as_attachment=True,
                     download_name=os.path.basename(path))


@bp.post('/full/open-folder')
def full_open_folder():
    try:
        fb.open_backups_folder()
    except Exception:
        current_app.logger.exception('could not open backups folder')
        return jsonify({'ok': False, 'error': 'could not open backups folder'}), 500
    return jsonify({'ok': True})


@bp.get('/full/restore/space')
def full_restore_space():
    """Asked by the UI before it sends a backup: the same free-space check the
    upload itself runs, answered while a refusal can still reach the browser."""
    try:
        fb.ensure_free_space([(cfg.backups_dir(), request.args.get('size', 0, type=int))],
                             'receive this upload')
    except fb.DiskSpaceError as exc:
        return jsonify({'ok': False, 'error': str(exc)}), 507
    return jsonify({'ok': True})


@bp.post('/full/restore')
def full_restore():
    """Restore from an uploaded backup zip. Auto-routes by manifest format so the
    library's single 'Import backup' button accepts both a master archive (started
    as a background job) and a plain single-dataset backup (imported inline)."""
    f = request.files.get('file')
    if not f or not f.filename:
        return jsonify({'ok': False, 'error': 'no file'}), 400
    try:
        stream = _uploaded_stream(f)
    except ValueError as exc:
        return jsonify({'ok': False, 'error': str(exc)}), 400

    fmt = fb.detect_backup_format(stream)
    if fmt == fb.FULL_BACKUP_FORMAT:
        # The upload is already a temporary file on the data drive. The worker
        # takes it over as it is, instead of a second copy of a multi-GB archive,
        # and closing it when the restore ends deletes it.
        try:
            fb.start_restore(current_app._get_current_object(), LOCAL_USER, stream)
        except fb.AlreadyRunning as exc:
            return jsonify({'ok': False, 'error': str(exc)}), 409
        # The request closes its uploads when it ends: detach this one first.
        f.stream = io.BytesIO()
        return jsonify({'ok': True, 'kind': 'full', 'running': True})

    if fmt == svc.BACKUP_FORMAT:
        try:
            ds = svc.import_backup_zip(LOCAL_USER, stream)
        except ValueError as exc:
            return jsonify({'ok': False, 'error': str(exc)}), 400
        return jsonify({'ok': True, 'kind': 'single', 'id': ds.id, 'name': ds.name})

    return jsonify({'ok': False, 'error': 'not a LoRA Dataset Studio backup'}), 400


@bp.get('/full/restore/status')
def full_restore_status():
    return jsonify(fb.status('restore'))
