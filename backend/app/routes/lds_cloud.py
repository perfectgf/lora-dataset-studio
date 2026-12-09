"""LDS Cloud under ``/api/lds-cloud``: the walkthrough's account, offers and machine.

The key is the core's VAST_API_KEY secret, shared with cloud training, and ``/key`` saves it through
the core's secret store without ever answering it back. Renting needs the person's explicit
confirmation of the offer they saw (``confirm: true``), and the offer is checked again just before
renting. Stop, start and destroy only ever name the machine this installation rented; destroy also
checks the machine still carries its label.
"""
from flask import Blueprint, jsonify, request

from .. import config as cfg
from ..services.lds_cloud import machine, vast

bp = Blueprint('lds_cloud', __name__, url_prefix='/api/lds-cloud')


def _key():
    return (cfg.secret('VAST_API_KEY') or '').strip()


def _data_dir():
    """Where the one machine's record lives: never a key or a token, see machine.py."""
    return cfg.data_dir() / 'lds-cloud'


def _error(message, status=400):
    return jsonify({'ok': False, 'error': message}), status


def _needs_key():
    return _error('Connect your vast.ai account first: paste its API key on this page.', 409)


def _answer(fn):
    try:
        return fn()
    except vast.VastError as exc:
        return _error(str(exc), exc.status)


@bp.post('/key')
def save_key():
    key = (request.get_json(silent=True) or {}).get('key')
    if not isinstance(key, str) or not key.strip():
        return _error('Paste your vast.ai API key first.')
    try:
        cfg.set_secrets({'VAST_API_KEY': key.strip()})
    except ValueError as exc:      # the secret store's own refusal; it never quotes the value
        return _error(str(exc))
    except OSError:
        return _error('LDS could not save the key. Check that its folder is writable, then try again.', 500)
    return jsonify({'ok': True})


@bp.get('/status')
def status():
    key = _key()
    if not key:
        return jsonify({'ok': True, 'key': False, 'account': None, 'machine': None})

    def run():
        return jsonify({'ok': True, 'key': True, 'account': vast.account(key),
                        'machine': machine.view(key, _data_dir())})
    return _answer(run)


@bp.get('/offers')
def offers():
    key = _key()
    if not key:
        return _needs_key()
    return _answer(lambda: jsonify({'ok': True, 'offers': vast.offers(key), 'hours': vast.PLAN_HOURS,
                                    'gigabytes': vast.PLAN_GB, 'disk_gb': vast.DISK_GB}))


@bp.post('/rent')
def rent():
    key = _key()
    if not key:
        return _needs_key()
    data = request.get_json(silent=True) or {}
    if data.get('confirm') is not True:
        return _error('Confirm the machine and its price before renting.')
    offer_id = str(data.get('offer_id') or '')
    if not offer_id.isdigit():
        return _error('Choose a machine first.')

    def run():
        offer = vast.find_offer(key, offer_id)
        if offer is None:
            raise vast.VastError('This machine was just taken or its price changed. Choose another one.', 409)
        machine.rent(key, _data_dir(), offer)
        return jsonify({'ok': True, 'machine': machine.view(key, _data_dir(), probe=False)})
    return _answer(run)


@bp.get('/machine')
def machine_status():
    key = _key()
    if not key:
        return _needs_key()
    return _answer(lambda: jsonify({'ok': True, 'machine': machine.view(key, _data_dir())}))


@bp.post('/machine/open')
def open_machine():
    key = _key()
    if not key:
        return _needs_key()

    def run():
        record = machine.remembered(_data_dir())
        inst = vast.instance(key, record['id'])
        url = vast.open_url(inst) if inst else None
        if not url:
            raise vast.VastError('The machine is not ready to open yet.', 409)
        response = jsonify({'ok': True, 'url': url})
        response.headers['Cache-Control'] = 'no-store'
        return response
    return _answer(run)


def _change(state):
    key = _key()
    if not key:
        return _needs_key()

    def run():
        record = machine.remembered(_data_dir())
        vast.set_state(key, record['id'], state)
        return jsonify({'ok': True, 'machine': machine.view(key, _data_dir(), probe=False)})
    return _answer(run)


@bp.post('/machine/stop')
def stop_machine():
    return _change('stopped')


@bp.post('/machine/start')
def start_machine():
    return _change('running')


@bp.post('/machine/destroy')
def destroy_machine():
    key = _key()
    if not key:
        return _needs_key()
    if (request.get_json(silent=True) or {}).get('confirm') is not True:
        return _error('Confirm before destroying the machine: everything on it is erased.')

    def run():
        record = machine.remembered(_data_dir())
        inst = vast.instance(key, record['id'])
        if inst is not None and inst.get('label') not in (None, '', record.get('label')):
            raise vast.VastError('This machine no longer carries the label LDS gave it, so LDS leaves it alone. '
                                 'Destroy it from the vast.ai console if it is yours.', 409)
        if inst is not None:
            vast.destroy(key, record['id'])
        machine.forget(_data_dir())
        return jsonify({'ok': True, 'machine': None})
    return _answer(run)
