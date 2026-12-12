"""The one machine this installation rented, remembered in the plugin's own data folder.

The record holds the vast.ai id and label, what the offer said, and the pinned certificate of the
machine's portal. It never holds a key or a token: the portal token is read from vast.ai each time.
"""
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


def load(data_dir):
    try:
        with open(_path(data_dir), encoding='utf-8') as fh:
            record = json.load(fh)
        return record if isinstance(record, dict) and str(record.get('id') or '').isdigit() else None
    except (OSError, ValueError):
        return None


def save(data_dir, record):
    path = _path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(record, fh, indent=1)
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
_ERROR_WORDS = ('error', 'fail', 'unable', 'cannot')


def phase(inst, answers, since=None, now=None):
    """What the page says about the machine: starting, installing, ready, stopping, stopped or failed.

    The wish comes first: right after Stop, vast.ai still reports the machine running (with intended
    stopped), and right after Start it still reports it exited (with intended running) for a while.
    ``since``, the last rental or Start, tells that start window from a machine that did not start."""
    actual = str(inst.get('actual_status') or '').lower()
    intended = str(inst.get('intended_status') or inst.get('next_state') or '').lower()
    if intended == 'stopped':
        return 'stopped' if actual in ('exited', 'stopped', 'offline') else 'stopping'
    if actual == 'running':
        return 'ready' if answers else 'installing'
    message = str(inst.get('status_msg') or '').lower()
    late = since is not None and (time.time() if now is None else now) - float(since) > START_GRACE
    if actual == 'error' or (actual == 'exited' and (late or any(word in message for word in _ERROR_WORDS))):
        return 'failed'
    return 'starting'


def view(key, data_dir, *, probe=True):
    """The page's view of the remembered machine, or None. A machine destroyed elsewhere is forgotten."""
    with _lock:
        record = load(data_dir)
        if record is None:
            return None
        inst = vast.instance(key, record['id'])
        if inst is None:
            forget(data_dir)
            return {'id': record['id'], 'phase': 'gone'}
        answers = False
        if probe and str(inst.get('actual_status') or '').lower() == 'running':
            answers, pem = vast.lds_answers(inst, record.get('pem'))
            if pem and pem != record.get('pem'):
                record['pem'] = pem
                save(data_dir, record)
        current = phase(inst, answers, since=max(record.get('rented_at') or 0, record.get('started_at') or 0) or None)
        if current == 'ready' and not record.get('ready_at'):
            record['ready_at'] = time.time()
            save(data_dir, record)
        hourly = inst.get('dph_total')
        return {'id': record['id'], 'label': record.get('label'), 'phase': current,
                'gpu': inst.get('gpu_name') or record.get('gpu'),
                'per_hour': round(float(hourly), 3) if isinstance(hourly, (int, float)) else record.get('per_hour'),
                'where': inst.get('geolocation') or record.get('where') or '',
                'rented_at': record.get('rented_at'),
                'ready_after': (round(record['ready_at'] - record['rented_at'])
                                if record.get('ready_at') and record.get('rented_at') else None),
                'message': str(inst.get('status_msg') or '')[:160] if current in ('starting', 'failed') else ''}


def rent(key, data_dir, offer):
    """Rent the offer the person confirmed and remember the machine. One machine per installation."""
    with _lock:
        if load(data_dir) is not None:
            raise vast.VastError('A machine is already rented from this LDS. Destroy it before renting another.', 409)
        label = vast.new_label()
        try:
            machine_id = vast.rent(key, offer['id'], label, offer.get('disk_gb') or vast.DISK_GB)
        except vast.VastError as exc:
            if exc.status != 504:
                raise
            machine_id = vast.find_by_label(key, label)
            if machine_id is None:
                raise vast.VastError('vast.ai did not confirm the rental. Check the vast.ai console before '
                                     'trying again.', 504)
        # 'prepare': a new machine, put back from the cloud profile once it is Ready (worker.py).
        record = {'id': machine_id, 'label': label, 'rented_at': time.time(), 'gpu': offer.get('gpu'),
                  'per_hour': offer.get('per_hour'), 'where': offer.get('where'), 'offer': offer.get('id'),
                  'disk_gb': offer.get('disk_gb') or vast.DISK_GB, 'prepare': True}
        save(data_dir, record)
        try:
            (Path(data_dir) / PREVIOUS).unlink()      # a new machine: the previous one's notes are done
        except FileNotFoundError:
            pass
        return record


def note(data_dir, machine_id, **fields):
    """Add fields to the record (preparation progress, the pinned certificate), only while it is
    still the same machine. Returns the record, or None."""
    with _lock:
        record = load(data_dir)
        if record is None or record['id'] != machine_id:
            return None
        record.update(fields)
        save(data_dir, record)
        return record


def ours(key, record):
    """The remembered machine as vast.ai describes it, or None once it is gone. Raises while it no
    longer carries the label LDS gave it: LDS then leaves it alone, its API included."""
    inst = vast.instance(key, record['id'])
    if inst is not None and inst.get('label') not in (None, '', record.get('label')):
        raise vast.VastError('This machine no longer carries the label LDS gave it, so LDS leaves it alone. '
                             'Destroy it from the vast.ai console if it is yours.', 409)
    return inst


_UNREAD = object()


def destroy(key, data_dir, record, inst=_UNREAD):
    """Destroy the remembered machine (``inst``: its ``ours`` answer, read again when omitted),
    then forget it, keeping its record as the previous one. A machine already gone is forgotten."""
    inst = ours(key, record) if inst is _UNREAD else inst
    if inst is not None:
        vast.destroy(key, record['id'])
    forget(data_dir, keep=True)


def remembered(data_dir):
    """The record, for actions that need the id. Raises when there is none."""
    record = load(data_dir)
    if record is None:
        raise vast.VastError('No machine is rented from this LDS.', 404)
    return record
