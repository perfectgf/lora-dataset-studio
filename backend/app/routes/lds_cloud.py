"""LDS Cloud under ``/api/lds-cloud``: the walkthrough's account, offers and machine.

The key is the core's VAST_API_KEY secret, shared with cloud training, and ``/key`` saves it through
the core's secret store without ever answering it back. Renting needs the person's explicit
confirmation of the offer they saw (``confirm: true``), and the offer is checked again just before
renting. Stop, start and destroy only ever name the machine this installation rented; destroy also
checks the machine still carries its label. Stop and destroy can save the machine's work here first:
they then run in the background, and the page follows them in ``sync``.
"""
import time

from flask import Blueprint, jsonify, request

from .. import config as cfg
from ..services import civitai_link
from ..services.lds_cloud import exchange, machine, profile, renting, vast, vault, worker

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
    except OSError:
        return _error('LDS could not update the rental record. Check the data folder and the vast.ai console.', 500)


@bp.post('/key')
def save_key():
    key = (request.get_json(silent=True) or {}).get('key')
    if not isinstance(key, str) or not key.strip():
        return _error('Paste your vast.ai API key first.')
    try:
        previous = _key()
        if previous and key.strip() != previous:
            machine.remember_current_key(_data_dir(), previous)
        cfg.set_secrets({'VAST_API_KEY': key.strip()})
    except vast.VastError as exc:
        return _error(str(exc), exc.status)
    except ValueError as exc:      # the secret store's own refusal; it never quotes the value
        return _error(str(exc))
    except OSError:
        return _error('LDS could not save the key. Check that its folder is writable, then try again.', 500)
    return jsonify({'ok': True})


def _profile():
    """The cloud profile, with the saved work the next machine starts from."""
    with profile.lock():
        current = profile.load(_data_dir())
    return {**current, 'work': vault.latest(current['backup'])}


def _profile_view(current=None):
    current = current or _profile()
    return {'items': profile.items(current), 'totals': profile.totals(current)}


@bp.get('/status')
def status():
    key = _key()

    def run():
        problem, other_key = '', False
        try:
            view = machine.view(key, _data_dir()) if key else machine.last_known(_data_dir())
        except vast.VastError as exc:
            # The rental goes on while vast.ai refuses the key or does not answer: the page keeps
            # showing it, with what is saved here and the field to paste a new key.
            view, problem = machine.last_known(_data_dir()), str(exc)
            other_key = isinstance(exc, machine.OtherKey)
        if request.args.get('fresh') == '1' and (view or {}).get('phase') == 'ready':
            worker.refresh(key, machine.load(_data_dir()))     # what it is doing now, not a minute ago
        account, current = vast.account(key) if key else None, _profile()
        if view:
            view['destroy_pays_after'] = profile.destroy_pays_after(current, view)
        return jsonify({'ok': True, 'key': bool(key), 'account': account,
                        'needs_key': not key or other_key or bool(account.get('refused')),
                        'machine': view, 'problem': problem,
                        'previous': None if view else machine.previous(_data_dir()),
                        'profile': _profile_view(current), 'sync': worker.status((view or {}).get('id')),
                        'waiting': exchange.waiting()})
    return _answer(run)


@bp.get('/offers')
def offers():
    key = _key()
    if not key:
        return _needs_key()
    totals = _profile_view()['totals']
    gigabytes, disk_gb = totals['gigabytes'], totals['disk_gb']
    return _answer(lambda: jsonify({'ok': True, 'offers': vast.offers(key, gigabytes=gigabytes, disk_gb=disk_gb),
                                    'hours': vast.PLAN_HOURS, 'gigabytes': gigabytes, 'disk_gb': disk_gb,
                                    'price_slack': vast.PRICE_SLACK}))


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
    offer_id, seen = str(data.get('offer_id') or ''), data.get('per_hour')
    machine_id = str(data.get('machine_id') or '')
    if (not offer_id.isdigit() or not isinstance(seen, (int, float)) or isinstance(seen, bool) or seen <= 0
            or (machine_id and not machine_id.isdigit())):
        return _error('Choose a machine first.')
    # The machine the person saw, not only its offer id: vast.ai renames a multi-GPU host's offer at
    # each search. The price they saw sets the cap the confirmation showed (vast.PRICE_SLACK).
    session = data.get('estimate')
    session = session if isinstance(session, (int, float)) and not isinstance(session, bool) and session > 0 else None
    chosen = {'id': offer_id, 'machine_id': machine_id or None, 'gpu': str(data.get('gpu') or ''), 'per_hour': seen,
              'estimate': session}

    def run():
        # `next`: the confirmation said that LDS takes the next machine like it when this one is gone.
        totals = _profile_view()['totals']
        _record, another = renting.rent(key, _data_dir(), chosen, others=data.get('next') is True and session is not None,
                                        gigabytes=totals['gigabytes'], disk_gb=totals['disk_gb'])
        for name in ('prepare', 'return', 'destroy'):
            worker.reset(name)
        worker.wake()
        return jsonify({'ok': True, 'another': another, 'machine': machine.view(key, _data_dir(), probe=False)})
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

    data = request.get_json(silent=True) or {}
    portal = data.get('portal') is True         # its logs say why LDS does not answer
    direct = portal or data.get('direct') is True

    def run():
        # The portal's trusted tunnel (no certificate warning), read fresh at each Open since its
        # name changes at every boot; the machine's own address when there is none, or on request
        # ("Direct address"): a tunnel carries at most about 100 MB in one request.
        record = machine.remembered(_data_dir())
        inst = machine.ours(key, record)
        tunnel = None if direct or not inst else vast.lds_tunnel(inst, record.get('pem'))
        url = vast.open_url(inst, tunnel, 'portal' if portal else 'lds') if inst else None
        if not url:
            raise vast.VastError('The machine is not ready to open yet.', 409)
        response = jsonify({'ok': True, 'url': url, 'via': 'tunnel' if tunnel else 'direct'})
        response.headers['Cache-Control'] = 'no-store'
        return response
    return _answer(run)


def _change(state):
    key = _key()
    if not key:
        return _needs_key()

    def run():
        record = machine.remembered(_data_dir())
        if machine.ours(key, record) is None:
            raise vast.VastError('The machine is no longer available. Refresh LDS Cloud.', 409)
        if state == 'running':          # the start window, which phase() tells from a failure
            machine.note(_data_dir(), record['id'], started_at=time.time())
        vast.set_state(key, record['id'], state)
        worker.dismiss()
        return jsonify({'ok': True, 'machine': machine.view(key, _data_dir(), probe=False)})
    return _answer(run)


def _leave(action, job, *args, **answer):
    """Start Stop or Destroy in the background; the page follows it in ``sync``."""
    key = _key()
    if not key:
        return _needs_key()

    def run():
        record = machine.remembered(_data_dir())
        machine.ours(key, record)                 # a relabelled machine is refused at once
        if not worker.spawn(action, job, key, record, *args):
            raise vast.VastError('LDS is already stopping or destroying the machine.', 409)
        return jsonify({'ok': True, **answer})
    return _answer(run)


@bp.post('/machine/stop')
def stop_machine():
    """Stop at once, or with ``save`` as soon as the work is saved on this computer."""
    if (request.get_json(silent=True) or {}).get('save') is True:
        return _leave('stop', worker.stop, saving=True, stopping=True)
    return _change('stopped')


@bp.post('/machine/start')
def start_machine():
    return _change('running')


@bp.post('/machine/destroy')
def destroy_machine():
    """Destroy saves the work on this computer first (a full backup), unless ``skip_save`` says the
    person chose not to; either way the machine's LDS unlinks Patreon first, as a best effort."""
    data = request.get_json(silent=True) or {}
    if data.get('confirm') is not True:
        return _error('Confirm before destroying the machine: everything on it is erased.')
    save = data.get('skip_save') is not True
    return _leave('destroy', worker.destroy, save, saving=save, destroying=True)


@bp.post('/machine/prepare')
def prepare_again():
    """Once more what the preparation of the machine could not install or bring back."""
    def run():
        worker.retry(machine.remembered(_data_dir()))
        return jsonify({'ok': True})
    return _answer(run)


@bp.post('/machine/keep')
def keep_machine():
    """The person keeps the machine after a Stop or a Destroy that did not end: nothing more to say."""
    def run():
        worker.dismiss()
        return jsonify({'ok': True})
    return _answer(run)
