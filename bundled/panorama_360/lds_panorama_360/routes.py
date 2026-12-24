"""The 360° Panorama workspace, under ``/api/panorama-360``."""
from __future__ import annotations

from flask import Blueprint, jsonify, request, send_file

from lds_sdk import config
from lds_sdk.http import map_error, require_idle_comfy

from . import engine, studio

bp = Blueprint('panorama_360', __name__)

_PUBLIC = ('id', 'prompt', 'photos', 'people', 'seed', 'created', 'status', 'error', 'progress')


def _panorama(record):
    return {key: record.get(key) for key in _PUBLIC}


def _refused(error):
    if isinstance(error, engine.NotReady):
        return jsonify(error=str(error), missing=error.missing), 409
    if isinstance(error, LookupError):
        return jsonify(error=str(error) or 'Panorama not found.'), 404
    return map_error(error)


@bp.get('/status')
def status():
    return jsonify(engine.status())


@bp.get('/panoramas')
def panoramas():
    return jsonify(panoramas=[_panorama(record) for record in studio.listing(config.local_user())])


@bp.post('/panoramas')
def create():
    gate = require_idle_comfy()
    if gate:
        return gate
    try:
        record = studio.create(config.local_user(), prompt=request.form.get('prompt'),
                               uploads=[item for item in request.files.getlist('photos') if item.filename],
                               people=request.form.get('people') == '1', seed=request.form.get('seed'))
        return jsonify(panorama=_panorama(record)), 202
    except Exception as exc:
        return _refused(exc)


@bp.get('/panoramas/<ident>')
def panorama(ident):
    try:
        return jsonify(panorama=_panorama(studio.detail(config.local_user(), ident)))
    except Exception as exc:
        return _refused(exc)


@bp.post('/panoramas/<ident>/cancel')
def cancel(ident):
    try:
        return jsonify(panorama=_panorama(studio.cancel(config.local_user(), ident)))
    except Exception as exc:
        return _refused(exc)


@bp.delete('/panoramas/<ident>')
def remove(ident):
    try:
        studio.remove(config.local_user(), ident)
        return jsonify(ok=True)
    except Exception as exc:
        return _refused(exc)


@bp.post('/panoramas/<ident>/gif')
def turn(ident):
    """Draw the GIF of a full turn if it is not there yet. It is then read like the other files."""
    try:
        studio.turn(config.local_user(), ident)
        return jsonify(ok=True)
    except Exception as exc:
        return _refused(exc)


@bp.get('/panoramas/<ident>/<any(view, thumb, file, gif):kind>')
def picture(ident, kind):
    """The panorama itself: a light copy to look around in, a thumbnail, or a file to keep, still or turning."""
    try:
        path = studio.picture(config.local_user(), ident, kind)
    except Exception as exc:
        return _refused(exc)
    response = send_file(path, mimetype={'file': 'image/png', 'gif': 'image/gif'}.get(kind, 'image/webp'),
                         download_name=f'panorama-360-{ident[:8]}{path.suffix}', as_attachment=kind in ('file', 'gif'))
    # A finished panorama never changes, so the browser may keep what it was given.
    response.headers['Cache-Control'] = 'private, max-age=86400'
    return response
