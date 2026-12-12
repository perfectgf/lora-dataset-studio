"""LDS Cloud under ``/api/lds-cloud``: the walkthrough's account, offers and machine.

The key is the core's VAST_API_KEY secret, shared with cloud training, and ``/key`` saves it through
the core's secret store without ever answering it back. Renting needs the person's explicit
confirmation of the offer they saw (``confirm: true``), and the offer is checked again just before
renting. Stop, start and destroy only ever name the machine this installation rented; destroy also
checks the machine still carries its label.
"""
from flask import Blueprint, jsonify, request

from .. import config as cfg
from ..services import civitai_link
from ..services.lds_cloud import machine, profile, vast, worker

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


def _profile_view():
    with profile.lock():
        current = profile.load(_data_dir())
    return {'items': profile.items(current), 'totals': profile.totals(current)}


@bp.get('/status')
def status():
    key = _key()
    if not key:
        return jsonify({'ok': True, 'key': False, 'account': None, 'machine': None, 'profile': _profile_view(),
                        'sync': worker.status()})

    def run():
        view = machine.view(key, _data_dir())
        return jsonify({'ok': True, 'key': True, 'account': vast.account(key), 'machine': view,
                        'previous': None if view else machine.previous(_data_dir()),
                        'profile': _profile_view(), 'sync': worker.status((view or {}).get('id'))})
    return _answer(run)


@bp.get('/offers')
def offers():
    key = _key()
    if not key:
        return _needs_key()
    gigabytes = _profile_view()['totals']['gigabytes']
    return _answer(lambda: jsonify({'ok': True, 'offers': vast.offers(key, gigabytes=gigabytes),
                                    'hours': vast.PLAN_HOURS, 'gigabytes': gigabytes, 'disk_gb': vast.DISK_GB}))


# ── the cloud profile: what the next machine gets back ──────────────────────

@bp.get('/profile')
def profile_list():
    return jsonify({'ok': True, 'profile': _profile_view()})


@bp.post('/profile/models')
def profile_add_model():
    """Add a model by its Civitai link before renting: read here, with the key that stays here."""
    link = (request.get_json(silent=True) or {}).get('link')
    try:
        from .. import setup_installer
        item = civitai_link.read(link, setup_installer._civitai_key())
    except civitai_link.LinkError as exc:
        return _error(str(exc), exc.status)
    with profile.lock():
        current = profile.load(_data_dir())
        profile.add_model(current, item)
        profile.save(_data_dir(), current)
    return jsonify({'ok': True, 'profile': _profile_view()})


@bp.post('/profile/remove')
def profile_remove():
    data = request.get_json(silent=True) or {}
    kind, key = data.get('kind'), data.get('key')
    if kind not in profile.KINDS or not isinstance(key, str):
        return _error('Choose an item of your cloud profile.')
    with profile.lock():
        current = profile.load(_data_dir())
        if not profile.remove(current, kind, key):
            return _error('This item is no longer in your cloud profile.', 404)
        profile.save(_data_dir(), current)
    return jsonify({'ok': True, 'profile': _profile_view()})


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
        worker.reset('prepare')
        worker.reset('destroy')
        worker.wake()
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
    """Destroy saves the work on this computer first (a full backup), unless ``skip_save`` says the
    person chose not to; either way the machine's LDS unlinks Patreon first, as a best effort. It
    runs in the background and the page follows it in ``sync.destroy``."""
    key = _key()
    if not key:
        return _needs_key()
    data = request.get_json(silent=True) or {}
    if data.get('confirm') is not True:
        return _error('Confirm before destroying the machine: everything on it is erased.')

    def run():
        record = machine.remembered(_data_dir())
        machine.ours(key, record)                 # a relabelled machine is refused at once
        save = data.get('skip_save') is not True
        if not worker.spawn('destroy', worker.destroy, key, record, save):
            raise vast.VastError('LDS is already destroying the machine.', 409)
        return jsonify({'ok': True, 'saving': save, 'destroying': True})
    return _answer(run)
