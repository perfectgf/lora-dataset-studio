"""The one machine this installation rented, remembered in the plugin's own data folder.

The record holds the vast.ai id and label, what the offer said, and the pinned certificate of the
machine's portal. It never holds a key or a token: the portal token is read from vast.ai each time.
"""
import hashlib
import json
import os
import threading
import time
from pathlib import Path

from . import vast

RECORD = 'machine.json'
PREVIOUS = 'previous.json'      # the last destroyed machine's record, for what the page still says about it
_lock = threading.Lock()


def _path(data_dir):
    return Path(data_dir) / RECORD


def _key_tag(key, label):
    """Local only, scoped to one rental. The API key never goes into the file."""
    return hashlib.sha256(f'{label}\0{key}'.encode()).hexdigest()


def remember_current_key(data_dir, key):
    """Protect an older rental if the key changes before the first status refresh."""
    with _lock:
        record = load(data_dir)
        if record and not record.get('key_tag'):
            record['key_tag'] = _key_tag(key, record['label'])
            save(data_dir, record)


class OtherKey(vast.VastError):
    """The key changed and its account does not show the rental: only the first one can help."""


def _check_account(key, record):
    # A new key may see an empty account while the old one is still billed.
    # A positive match by ID and label in view() allows a rotated key instead.
    if record.get('key_tag') and record['key_tag'] != _key_tag(key, record['label']):
        raise OtherKey('The key changed and the rental cannot be verified. Connect the original '
                       'vast.ai account and refresh LDS Cloud.', 409)


def load(data_dir):
    """Only a missing record means that another rental is safe."""
    try:
        with open(_path(data_dir), encoding='utf-8') as fh:
            record = json.load(fh)
        if isinstance(record, dict) and isinstance(record.get('label'), str) and record['label']:
            if str(record.get('id') or '').isdigit():
                return record
            if record.get('pending') is True and isinstance(record.get('rented_at'), (int, float)):
                return record
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        pass
    raise vast.VastError('LDS cannot read the rental record. Check the vast.ai console and the LDS data folder.', 409)


def save(data_dir, record):
    path = _path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(record, fh, indent=1)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def forget(data_dir, keep=False):
    """Forget the machine. ``keep``: after LDS destroyed it, its record stays as the previous one."""
    try:
        if keep:
            os.replace(_path(data_dir), Path(data_dir) / PREVIOUS)
        else:
            _path(data_dir).unlink()
    except FileNotFoundError:
        pass


def previous(data_dir):
    """What the page still says about the last machine LDS destroyed: its Patreon unlink."""
    try:
        with open(Path(data_dir) / PREVIOUS, encoding='utf-8') as fh:
            record = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict):
        return None
    return {'id': record.get('id'), 'label': record.get('label'), 'patreon': record.get('patreon')}


START_GRACE = 600     # seconds a machine may stay exited while vast.ai starts it, before "failed"
GPU_WAIT = 60         # a machine that already ran and is still off after this long waits for its GPU
_watching_since = time.time()
_heard = {}           # {machine id: when its LDS last answered}, for this run of LDS
_ERROR_WORDS = ('error', 'fail', 'unable', 'cannot')
_OFF = ('exited', 'stopped', 'offline', 'unknown')


def phase(inst, answers, since=None, now=None, used=False):
    """What the page says about the machine: starting, waiting, installing, ready, restarting,
    stopping, stopped or failed.

    The wish comes first: right after Stop, vast.ai still reports the machine running (with intended
    stopped), and right after Start it still reports it exited (with intended running) for a while.
    ``since``, the last rental or Start, tells that start window from a machine that did not start.
    ``used``: LDS already ran on it, so the person's work is there. Such a machine that stays off
    waits for its GPU, rented to someone else since Stop, or for its host: being late never makes
    it a failed one, which the page would offer to destroy."""
    actual = str(inst.get('actual_status') or '').lower()
    if vast.intended(inst) == 'stopped':
        return 'stopped' if actual in ('exited', 'stopped', 'offline') else 'stopping'
    if actual == 'running':
        return 'ready' if answers else 'restarting' if used else 'installing'
    message = str(inst.get('status_msg') or '').lower()
    if actual == 'error' or (actual == 'exited' and any(word in message for word in _ERROR_WORDS)):
        return 'failed'
    elapsed = 0 if since is None else (time.time() if now is None else now) - float(since)
    if used and actual in _OFF and elapsed > GPU_WAIT:
        return 'waiting'
    if actual == 'exited' and elapsed > START_GRACE:
        return 'failed'
    return 'starting'


def heard(machine_id):
    """The machine's LDS just answered: the page tells a restart from an installation that is stuck."""
    _heard[machine_id] = time.time()


def _details(record, inst=None):
    """The rental as the page shows it, from vast.ai's answer or, without one, from the record."""
    inst = inst or {}
    hourly, ends = inst.get('dph_total'), inst.get('end_date')
    disk, traffic = vast.disk_per_hour(inst, inst.get('disk_space')), inst.get('inet_down_cost')
    back = inst.get('inet_up_cost')
    return {'id': record.get('id'), 'label': record.get('label'),
            'gpu': inst.get('gpu_name') or record.get('gpu'),
            'per_hour': round(float(hourly), 3) if isinstance(hourly, (int, float)) else record.get('per_hour'),
            'stopped_per_day': round(disk * 24, 2) or None,          # only its disk
            'traffic_per_gb': traffic if isinstance(traffic, (int, float)) else None,
            'traffic_up_per_gb': back if isinstance(back, (int, float)) else None,
            'where': inst.get('geolocation') or record.get('where') or '',
            'rented_at': record.get('rented_at'),
            'started_at': max(record.get('rented_at') or 0, record.get('started_at') or 0) or None,   # last Start
            'used': bool(record.get('ready_at') or record.get('prepared')),
            # The host sets this date. Past it the machine does not start again and vast.ai can delete it.
            'ends_at': float(ends) if isinstance(ends, (int, float)) and ends > 0 else None}


def last_known(data_dir):
    """The page's view while vast.ai does not say how the machine is: the rental itself goes on."""
    record = load(data_dir)
    return {**_details(record), 'phase': 'unreachable', 'message': ''} if record else None


def view(key, data_dir, *, probe=True):
    """The page's view of the remembered machine, or None. A machine destroyed elsewhere is forgotten."""
    with _lock:
        record = load(data_dir)
        if record and record.get('pending'):
            record = _recover(key, data_dir, record)
        if record is None:
            return None
        inst = ours(key, record)
        if inst is None:
            forget(data_dir)
            return {'id': record['id'], 'phase': 'gone'}
        tag = _key_tag(key, record['label'])
        if record.pop('awaiting_instance', None) or record.get('key_tag') != tag:
            record['key_tag'] = tag
            save(data_dir, record)
        answers = False
        if probe and str(inst.get('actual_status') or '').lower() == 'running':
            answers, pem = vast.lds_answers(inst, record.get('pem'))
            if pem and pem != record.get('pem'):
                record['pem'] = pem
                save(data_dir, record)
        if answers:
            heard(record['id'])
            if not record.get('ready_at'):
                record['ready_at'] = time.time()
                save(data_dir, record)
        details = _details(record, inst)
        current = phase(inst, answers, since=details['started_at'], used=details['used'])
        silent = details['started_at'] or 0
        if details['used']:               # it answered before: count from the last time, not from Start
            silent = max(silent, _heard.get(record['id'], _watching_since))
        return {**details, 'phase': current, 'silent_since': silent or None,
                'ready_after': (round(record['ready_at'] - record['rented_at'])
                                if record.get('ready_at') and record.get('rented_at') else None),
                'message': str(inst.get('status_msg') or '')[:160] if current in ('starting', 'failed') else ''}


def _confirm(data_dir, pending, machine_id):
    record = dict(pending, id=machine_id, awaiting_instance=True)
    record.pop('pending')
    try:
        save(data_dir, record)
    except OSError:
        raise vast.VastError('The rental was confirmed but LDS could not save its ID. Check the vast.ai console '
                             'and refresh LDS Cloud once the data folder is writable.', 500) from None
    try:
        (Path(data_dir) / PREVIOUS).unlink()
    except OSError:
        pass
    return record


def _recover(key, data_dir, pending):
    """A lost reply or interrupted local write never triggers another paid request."""
    _check_account(key, pending)
    machine_id = vast.find_by_label(key, pending['label'])
    if machine_id is not None:
        return _confirm(data_dir, pending, machine_id)
    if time.time() - pending['rented_at'] < START_GRACE:
        raise vast.VastError('The rental is still unconfirmed. Check the vast.ai console and refresh LDS Cloud '
                             'in a few minutes.', 504)
    # A successful inventory after the start window still has no matching machine.
    forget(data_dir)
    return None


def rent(key, data_dir, offer):
    """Rent the offer the person confirmed and remember the machine. One machine per installation."""
    with _lock:
        previous = load(data_dir)
        if previous and previous.get('pending'):
            _recover(key, data_dir, previous)
            raise vast.VastError('LDS checked the earlier rental. Refresh LDS Cloud before choosing a machine.', 409)
        if previous is not None:
            raise vast.VastError('A machine is already rented from this LDS. Destroy it before renting another.', 409)
        label = vast.new_label()
        pending = {'pending': True, 'label': label, 'key_tag': _key_tag(key, label),
                   'rented_at': time.time(), 'gpu': offer.get('gpu'),
                   'per_hour': offer.get('per_hour'), 'where': offer.get('where'), 'offer': offer.get('id'),
                   'disk_gb': offer.get('disk_gb') or vast.DISK_GB, 'prepare': True}
        try:
            save(data_dir, pending)
        except OSError:
            raise vast.VastError('LDS cannot save a rental record. Check the data folder. Nothing was rented.', 500) from None
        try:
            machine_id = vast.rent(key, offer['id'], label, pending['disk_gb'])
        except vast.VastError as exc:
            if exc.status == 504:
                recovered = _recover(key, data_dir, pending)
                if recovered:
                    return recovered
            else:
                forget(data_dir)  # definitive refusal or failure before sending
            raise
        return _confirm(data_dir, pending, machine_id)


def note(data_dir, machine_id, **fields):
    """Add fields to the record (preparation progress, the pinned certificate), only while it is
    still the same machine. Returns the record, or None."""
    with _lock:
        record = load(data_dir)
        if record is None or record.get('id') != machine_id:
            return None
        record.update(fields)
        save(data_dir, record)
        return record


def unnote(data_dir, machine_id, field):
    """Take a field back out of the record, only while it is still the same machine."""
    with _lock:
        record = load(data_dir)
        if record is not None and record.get('id') == machine_id and field in record:
            del record[field]
            save(data_dir, record)


def ours(key, record):
    """The remembered machine as vast.ai describes it, or None once it is gone. Raises while it no
    longer carries the label LDS gave it: LDS then leaves it alone, its API included."""
    inst = vast.instance(key, record['id'])
    if inst is None:
        _check_account(key, record)
    if (inst is None and record.get('awaiting_instance')
            and time.time() - record['rented_at'] < START_GRACE):
        raise vast.VastError('The rental was confirmed but is not visible yet. Refresh LDS Cloud shortly.', 504)
    if inst is None and vast.still_listed(key, record['id'], record['label']):
        raise vast.VastError('The rental still appears in the account. Refresh LDS Cloud or check vast.ai.', 409)
    if inst is not None and inst.get('label') != record['label']:
        raise vast.VastError('This machine no longer carries the label LDS gave it, so LDS leaves it alone. '
                             'Destroy it from the vast.ai console if it is yours.', 409)
    return inst


def destroy(key, data_dir, record, *, already_gone=False):
    """Check again after any long backup, then forget only the confirmed machine."""
    with _lock:
        active = remembered(data_dir)
        if active['id'] != record['id'] or active['label'] != record['label']:
            raise vast.VastError('The rental changed. Refresh LDS Cloud.', 409)
        if ours(key, active) is not None:
            if already_gone:
                raise vast.VastError('The machine is visible again. Refresh LDS Cloud before destroying it.', 409)
            vast.destroy(key, active['id'])
        forget(data_dir, keep=True)


def remembered(data_dir):
    """The record, for actions that need the id. Raises when there is none."""
    record = load(data_dir)
    if record is None:
        raise vast.VastError('No machine is rented from this LDS.', 404)
    if record.get('pending'):
        raise vast.VastError('The rental is unconfirmed. Check the vast.ai console and refresh LDS Cloud.', 409)
    return record
