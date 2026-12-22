"""LDS Cloud under ``/api/lds-cloud/work``: datasets sent to the rented machine, and what its saved work
gives back to this computer (services/lds_cloud/exchange).
"""
from flask import Blueprint, jsonify, request, send_file

from ..services.full_backup import DiskSpaceError
from ..services.lds_cloud import exchange, machine, profile, worker

bp = Blueprint('lds_cloud_work', __name__, url_prefix='/api/lds-cloud/work')


def _error(message, status=400):
    return jsonify({'ok': False, 'error': message}), status


def _body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _answer(fn):
    try:
        return fn()
    except exchange.Refused as exc:
        return _error(str(exc), 409)
    except ValueError:                 # the saved base cannot be read any more
        return _error('LDS could not read this save.', 409)
    except DiskSpaceError as exc:
        return _error(str(exc), 507)
    except OSError:
        return _error('LDS could not write these files. Check the free space on this computer.', 500)


def _is_id(value):
    return isinstance(value, int) and not isinstance(value, bool)


@bp.get('')
def work():
    """What the latest save holds, or the one asked for. ``fresh``: the running machine is saved again first,
    and the page asks once more when that is over."""
    if request.args.get('fresh') == '1':
        worker.save_now()
    with profile.lock():
        backup = profile.load(worker.folder()).get('backup')
    return jsonify({'ok': True, 'work': exchange.saved(backup, request.args.get('save'))})


@bp.get('/progress')
def progress():
    """What moves right now, without a word to vast.ai: the page asks often while something does."""
    record = machine.load(worker.folder()) or {}
    sync = worker.status(record.get('id'))
    return jsonify({'ok': True, 'waiting': exchange.waiting(), **{name: sync[name] for name in ('datasets', 'bring', 'backup')}})


@bp.get('/datasets')
def datasets():
    return jsonify({'ok': True, 'datasets': exchange.datasets()})


@bp.post('/send')
def send():
    ids = _body().get('ids')
    if not isinstance(ids, list) or not ids or not all(map(_is_id, ids)):
        return _error('Choose a dataset first.')

    def run():
        exchange.choose(ids)
        worker.send_now()
        return jsonify({'ok': True})
    return _answer(run)


@bp.post('/send/forget')
def forget():
    exchange.forget(_body().get('id'))
    return jsonify({'ok': True})


@bp.post('/add')
def add_dataset():
    """Add a dataset of a save to this LDS, in the background: the page follows it in ``sync.bring``."""
    data = _body()
    if not isinstance(data.get('save'), str) or not _is_id(data.get('id')):
        return _error('Choose a dataset first.')
    if not worker.spawn('bring', exchange.bring, data['save'], data['id']):
        return _error('LDS is already adding a dataset. Wait until it is done.', 409)
    return jsonify({'ok': True})


@bp.post('/lora')
def add_lora():
    data = _body()
    return _answer(lambda: jsonify({'ok': True, 'name': exchange.add_lora(str(data.get('save')), data.get('path'))}))


@bp.get('/lora')
def download_lora():
    def run():
        path, name = exchange.lora_file(request.args.get('save', ''), request.args.get('root'), request.args.get('path'))
        return send_file(path, mimetype='application/octet-stream', as_attachment=True, download_name=name)
    return _answer(run)


@bp.post('/open')
def open_files():
    def run():
        return jsonify({'ok': True, 'folder': exchange.open_files(str(_body().get('save')))})
    return _answer(run)
