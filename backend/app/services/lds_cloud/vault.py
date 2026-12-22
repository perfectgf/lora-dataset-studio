"""The work saved from the rented machines, on the person's computer.

``work/objects`` holds each distinct file once, named by its SHA-256, and ``work/saves`` the saves:
the list of the files of each one, and its summary, written last. A save cut short therefore never
exists, and one more save of a large work costs only what changed since.

Each save continues another one (``previous``): the last of the same machine, or the one that machine
started from, which can be a full backup made by an older LDS (``zip:<name>``). The two last saves of
such a line stay. A line that nothing continues is never removed: it is the only copy of that work.
A machine this work could not reach makes a line of its own (``aside``), and the next machine still
starts from the earlier one.
"""
import json
import os
import re
import secrets
import shutil
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from ... import config as cfg
from . import workset

KEEP = 2
ZIP = 'zip:'
READING = 600                 # seconds: a base made by someone else can ask for an endless answer
_lock = threading.RLock()
_ID = re.compile(r'\d{8}-\d{6}-[0-9a-f]{6}')
_SHA = re.compile(r'[0-9a-f]{64}')
# What the page says is in a save: (table, singular).
_COUNTED = (('face_dataset', 'dataset'), ('training_run_record', 'training run'), ('image_bank', 'image bank'),
            ('video_bank', 'video bank'), ('video_dataset', 'video dataset'))


def lock():
    """Held while saved files are removed, or shown somewhere else."""
    return _lock


def home():
    return cfg.data_dir() / 'lds-cloud' / 'work'


def object_path(sha256):
    if not _SHA.fullmatch(str(sha256)):
        raise ValueError('not a file of the vault')
    return home() / 'objects' / sha256[:2] / sha256


def _summary_path(save_id):
    if not _ID.fullmatch(str(save_id)):
        raise ValueError('not a save of the vault')
    return home() / 'saves' / f'{save_id}.json'


def _files_path(save_id):
    return _summary_path(save_id).with_name(f'{save_id}.files.json')


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    with open(tmp, 'w', encoding='utf-8') as out:
        json.dump(value, out, separators=(',', ':'))
        out.flush()
        os.fsync(out.fileno())
    os.replace(tmp, path)


def _read(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


# ── reading ─────────────────────────────────────────────────────────────────

def _ids():
    names = [entry.name[:-5] for entry in os.scandir(home() / 'saves') if entry.name.endswith('.json')]
    return [name for name in names if _ID.fullmatch(name)]


def saves():
    """The summaries, the latest first."""
    try:
        found = [_read(_summary_path(name)) for name in _ids()]
    except OSError:
        return []
    return sorted((save for save in found if isinstance(save, dict) and _ID.fullmatch(str(save.get('id')))),
                  key=lambda save: save.get('at') or 0, reverse=True)


def latest(backup=None):
    """The save the next machine starts from, or None: there is none yet, or the full backup an older
    LDS made (``profile['backup']``) is more recent."""
    save = min(saves(), key=lambda item: bool(item.get('aside')), default=None)
    return save if save and (save.get('at') or 0) >= ((backup or {}).get('at') or 0) else None


def get(save_id):
    save = _read(_summary_path(save_id)) if _ID.fullmatch(str(save_id)) else None
    return save if isinstance(save, dict) else None


def files(save_id):
    """[{root, path, size, mtime_ns, sha256, seen}] of a save, or [] when its list cannot be read."""
    listed = _read(_files_path(save_id))
    return listed if isinstance(listed, list) else []


def holds(item):
    """Whether the vault has a file: it was checked when it came in, and is read-only since."""
    try:
        return os.stat(object_path(item['sha256'])).st_size == item['size']
    except (OSError, KeyError, ValueError):
        return False


def whole(save):
    """Whether every file of a save is still here: only such a save lets a machine be destroyed."""
    listed = files(save['id'])
    return len(listed) == save.get('files') and bool(listed) and all(map(holds, listed))


# ── writing ─────────────────────────────────────────────────────────────────

def receiving(name):
    """Where a file on its way is written until its hash is known."""
    folder = home() / 'receiving'
    folder.mkdir(parents=True, exist_ok=True)
    return folder / str(name)


def forget_received():
    """What a save left behind when it stopped before its end."""
    shutil.rmtree(home() / 'receiving', ignore_errors=True)


def keep(path, sha256):
    """Take a received file in. The same content is kept once."""
    dest = object_path(sha256)
    if dest.exists() and dest.stat().st_size == os.path.getsize(path):
        os.unlink(path)
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        _unlink(dest)
    os.replace(path, dest)
    os.chmod(dest, 0o444)            # the person can open the saved files, never change them by mistake


def protect(save_id):
    """Read-only again: Windows removes a link to a saved file only once that file can be changed."""
    for item in files(save_id):
        try:
            os.chmod(object_path(item['sha256']), 0o444)
        except OSError:
            continue


def _unlink(path):
    try:
        os.chmod(path, 0o666)        # Windows does not remove a read-only file
        os.unlink(path)
    except OSError:
        return False
    return True


@contextmanager
def _reading(base):
    """A saved base, for plain reads: a rented machine wrote it."""
    try:
        db = sqlite3.connect(f'file:{Path(base).as_posix()}?mode=ro&immutable=1', uri=True)
        try:
            db.execute('pragma trusted_schema=off')
            until = time.time() + READING
            db.set_progress_handler(lambda: time.time() > until, 100_000)
            yield db
        finally:
            db.close()
    except sqlite3.Error:
        raise ValueError('damaged') from None


def opened(save_id):
    """The base of a save. Raises ValueError when it cannot be read."""
    base = next((item for item in files(save_id) if (item['root'], item['path']) == ('data', workset.BASE)), None)
    if base is None:
        raise ValueError('this save is gone')
    return _reading(object_path(base['sha256']))


def contents(base):
    """What a saved base holds, for the page: {'dataset': 12, ...}. Raises ValueError when it is damaged."""
    with _reading(base) as db:
        if db.execute('pragma quick_check').fetchone() != ('ok',):
            raise ValueError('damaged')
        tables = {name for name, in db.execute("select name from sqlite_master where type = 'table'")}
        if 'face_dataset' not in tables:
            raise ValueError('not the base of LDS')
        return {noun: db.execute(f'select count(*) from {table}').fetchone()[0]
                for table, noun in _COUNTED if table in tables}


def add(listed, *, machine, label, state, previous, config, aside=False):
    """Write a save whose files are all in the vault. Returns its summary, or None for an ``aside`` that
    holds nothing the person made."""
    base = next(item for item in listed if (item['root'], item['path']) == ('data', workset.BASE))
    held = {**contents(object_path(base['sha256'])),
            'LoRA': sum(1 for item in listed if item['root'] == 'loras' and item['path'].endswith('.safetensors'))}
    if aside and not any(held.values()):
        return None
    now = time.time()
    save = {'id': time.strftime('%Y%m%d-%H%M%S-', time.gmtime(now)) + secrets.token_hex(3), 'at': now,
            'machine': machine, 'label': label, 'state': state, 'previous': previous, 'config': config,
            'files': len(listed), 'bytes': sum(item['size'] for item in listed),
            'first_bytes': sum(item['size'] for item in listed if workset.first(item['root'], item['path'], item['size'])),
            'contents': held, 'aside': aside}
    _write(_files_path(save['id']), listed)
    _write(_summary_path(save['id']), save)
    return save


def prune(keep_ids=()):
    """Remove the saves that two later ones of the same line replaced, then the files that no save
    lists any more. ``keep_ids``: saves in use. Returns the full backups replaced the same way."""
    listed = {save['id']: save for save in saves()}
    continued = {save.get('previous') for save in listed.values()}
    stay, old_zips = set(keep_ids), set()
    for head in listed:
        if head in continued:
            continue
        line, step = [], head
        while step and step not in line:
            line.append(step)
            step = (listed.get(step) or {}).get('previous')
        stay.update(line[:KEEP])
        old_zips.update(name[len(ZIP):] for name in line[KEEP:] if name.startswith(ZIP))
    old_zips -= {name[len(ZIP):] for name in stay if str(name).startswith(ZIP)}
    with _lock:
        for save_id in set(listed) - stay:
            _summary_path(save_id).unlink(missing_ok=True)   # first: without it the save no longer exists
            _files_path(save_id).unlink(missing_ok=True)
        sweep()
    return old_zips


def sweep():
    """Remove the files that no save lists. Nothing goes while a save or its list cannot be read."""
    used, readable = set(), saves()
    for save in readable:
        listed = files(save['id'])
        if len(listed) != save.get('files'):
            return
        used.update(item['sha256'] for item in listed)
    try:
        if len(_ids()) != len(readable):
            return
        folders = [entry.path for entry in os.scandir(home() / 'objects') if entry.is_dir()]
    except OSError:
        return
    for folder in folders:
        for entry in list(os.scandir(folder)):
            if entry.name not in used:
                _unlink(entry.path)


def room_for(nbytes):
    """Raise full_backup.DiskSpaceError, with its figures, when this computer cannot take a save."""
    from .. import full_backup
    full_backup.ensure_free_space([(home(), nbytes)], "save your machine's work here")
