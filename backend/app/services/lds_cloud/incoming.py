"""On the rented machine: put the person's saved work back exactly as the previous one had it.

The computer sends the list of the files (``begin``), then the files themselves (``put``), in an
order that lets the person work early. The first part (the base, the datasets, the plugins' data)
waits beside LDS's data until it is complete and checked; ``commit`` then restarts LDS, which
exchanges the bases before it opens one (``put_in_place``). The other files land in their place
one by one afterwards, while the person already works.

Until the first part is in place LDS refuses to change anything here, since the exchange would lose
it (``returning``). Nothing is exchanged on a machine that already holds work, and an LDS that does
not start with the restored base takes the previous one back.
"""
import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import threading
import time

from ... import config as cfg
from . import frames, journal, workset

log = logging.getLogger(__name__)

ROOM = 5 * 10 ** 9              # left free on the machine's disk, beyond the work itself
SILENCE = 30 * 60               # without news from the computer for this long, LDS lets the person work
STARTS = 4                      # starts with the restored base before LDS takes the previous one back
IN_USE = 'There is already work on this machine, so LDS did not replace it with your saved work.'
_BASES = (workset.BASE, workset.BASE + '-wal', workset.BASE + '-shm')
# What was running on the previous machine is over: its processes, its queue and its rented GPU are gone.
_STOPPED = (
    "delete from system_state where key like 'training\\_%' escape '\\' or key in ('lora_train_queue', "
    "'vision_in_progress', 'comfyui_stalled_barrier', 'dense_comfy_send', 'lora_merge', 'zimage_base_convert', "
    "'cloud_uplink_samples')",
    "update image_generation_queue set status = 'cancelled' where status in ('pending', 'processing', "
    "'sent_to_comfy', 'cancel_requested', 'stalled')",
    "update lora_test_image set status = 'cancelled', job_id = null where status = 'pending' and filename is null",
    "update video_test_clip set status = 'cancelled', job_id = null where status = 'pending' and filename is null",
    "delete from face_dataset_image where status = 'pending' and filename is null",
)
_lock = threading.RLock()
_memo = {'state': None, 'files': None, 'done': None}
_heard = 0.0                    # the computer's last news


class Refused(Exception):
    """A message for the computer that asked."""

    def __init__(self, message, status=409, code=None):
        super().__init__(message)
        self.status, self.code = status, code


def _dir():
    return journal.folder() / 'incoming'


def _staged(number):
    return _dir() / 'staged' / str(number)


def _part(number):
    return _dir() / 'parts' / str(number)


def _forget():
    _memo.update(state=None, files=None, done=None)


def _read():
    if _memo['state'] is None:
        try:
            state = json.loads((_dir() / 'work.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            state = {}
        _memo['state'] = state if isinstance(state, dict) else {}
    return _memo['state']


def _write(**changes):
    state = {**_read(), **changes}
    path = _dir() / 'work.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(state), encoding='utf-8')
    os.replace(tmp, path)
    _memo['state'] = state
    return state


def _files():
    if _memo['files'] is None:
        try:
            _memo['files'] = json.loads((_dir() / 'files.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            _memo['files'] = []
    return _memo['files']


def _done():
    if _memo['done'] is None:
        try:
            lines = (_dir() / 'done.txt').read_text(encoding='ascii').split()
        except OSError:
            lines = []
        _memo['done'] = {int(line) for line in lines if line.isdigit()}
    return _memo['done']


def _mark(number):
    with open(_dir() / 'done.txt', 'a', encoding='ascii') as out:
        out.write(f'{number}\n')
    _done().add(number)


def _ranges(numbers):
    out = []
    for number in numbers:
        if out and out[-1][1] == number - 1:
            out[-1][1] = number
        else:
            out.append([number, number])
    return out


def _in_use():
    from ...models import FaceDataset, ImageBank, LoraTestImage, TrainingRunRecord, VideoBank, VideoDataset, VideoTestClip
    return any(model.query.first() is not None for model in
               (FaceDataset, ImageBank, VideoBank, VideoDataset, TrainingRunRecord, LoraTestImage, VideoTestClip))


def report():
    """Where the return of the work stands, and what the computer still has to send."""
    state = _read()
    out = {name: state.get(name) for name in ('id', 'state', 'error')}
    if state.get('state') in ('receiving', 'placed'):
        done = _done()
        out['missing'] = _ranges(n for n in range(len(_files())) if n not in done and not _staged(n).is_file())
        try:
            out['parts'] = {entry.name: entry.stat().st_size for entry in os.scandir(_dir() / 'parts')}
        except OSError:
            out['parts'] = {}
    return out


# ── the computer sends the work ─────────────────────────────────────────────

def _checked(work):
    files, first = work.get('files'), work.get('first')
    if (not re.fullmatch(r'[0-9A-Za-z-]{6,80}', str(work.get('id') or '')) or not isinstance(files, list)
            or type(first) is not int or not 1 <= first <= len(files)):
        raise Refused('The computer sent an unreadable list of files.', 400)
    for item in files:
        if (not isinstance(item, dict) or not workset.valid(item.get('root'), item.get('path'))
                or any(type(item.get(name)) is not int or item[name] < 0 for name in ('size', 'mtime_ns'))
                or not re.fullmatch(r'[0-9a-f]{64}', str(item.get('sha256') or ''))):
            raise Refused('The computer sent an unreadable list of files.', 400)
    folders = {item['root'][len(workset.FOLDER):] for item in files if item['root'].startswith(workset.FOLDER)}
    if not all(map(workset.outside_programs, folders)):
        raise Refused('The computer sent an unreadable list of files.', 400)
    if (files[0]['root'], files[0]['path']) != ('data', workset.BASE):
        raise Refused('The saved work has no base.', 400)
    return files, first


def begin(work):
    """Accept the work the computer is about to send, or go on with the one it was sending."""
    global _heard
    work = work if isinstance(work, dict) else {}
    with _lock:
        state = _read()
        if state.get('state') in ('receiving', 'ready', 'placed') and state.get('id') == work.get('id'):
            _heard = time.time()
            return report()
        files, first = _checked(work)
        if state.get('state') in ('ready', 'placed') or _in_use():
            raise Refused(IN_USE, code='in_use')
        needed, free = sum(item['size'] for item in files), shutil.disk_usage(cfg.data_dir()).free
        if free < needed + ROOM:
            raise Refused(f'Your saved work takes {needed / 1e9:.1f} GB, and this machine has only {free / 1e9:.1f} GB '
                          'free. Rent one with a larger disk.', 507, code='disk')
        shutil.rmtree(_dir(), ignore_errors=True)
        _forget()
        for name in ('staged', 'parts'):
            (_dir() / name).mkdir(parents=True, exist_ok=True)
        keep = ('root', 'path', 'size', 'mtime_ns', 'sha256')
        (_dir() / 'files.json').write_text(json.dumps([{name: item[name] for name in keep} for item in files]),
                                           encoding='utf-8')
        _write(id=work['id'], state='receiving', error='', first=first, at=time.time())
        _heard = time.time()
        return report()


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as fh:
        for block in iter(lambda: fh.read(8 * frames.BLOCK), b''):
            digest.update(block)
    return digest.hexdigest()


def _receive(number, item, file):
    """One file, or the next piece of one. Returns why it must be sent again, or None."""
    if number in _done() or _staged(number).is_file():
        return None
    part, offset = _part(number), file.header.get('offset') or 0
    held = part.stat().st_size if part.is_file() else 0
    if offset not in (0, held):
        return 'offset'
    digest, held = hashlib.sha256() if not offset else None, offset
    with open(part, 'ab' if offset else 'wb') as out:
        for block in file:
            held += len(block)
            if held > item['size']:
                raise Refused('The computer sent more than the file holds.', 400)
            out.write(block)
            if digest:
                digest.update(block)
    if held < item['size']:
        return None                       # the rest comes in the next request
    if (digest.hexdigest() if digest else _sha256(part)) != item['sha256']:
        part.unlink()
        return 'damaged'
    os.utime(part, ns=(item['mtime_ns'], item['mtime_ns']))
    os.replace(part, _staged(number))
    if _read().get('state') == 'placed':
        _settle(number, item)
    return None


def put(read):
    """Files from the computer, as one stream. Answers the ones to send again and why."""
    global _heard
    refused = []
    with _lock:
        if _read().get('state') not in ('receiving', 'placed'):
            raise Refused('This machine does not expect any file.')
        files = _files()
        for file in frames.Stream(read):
            number = file.header.get('n')
            if type(number) is not int or not 0 <= number < len(files):
                raise Refused('The computer sent a file that is not on its list.', 400)
            try:
                why = _receive(number, files[number], file)
            except OSError as exc:
                log.warning('LDS Cloud: a file of the saved work could not be written: %s', exc.strerror)
                raise Refused('This machine could not write your saved files'
                              + (': its disk is full.' if exc.errno == 28 else '.'), 507) from None
            if why:
                refused.append({'n': number, 'why': why})
            _heard = time.time()
        if _read().get('state') == 'placed' and len(_done()) == len(files):
            _tidy()
    return {'refused': refused}


def _settle(number, item):
    """Move a received file to its place. It waits where it is while that place does not exist: AI
    Toolkit's folder, which its installer must find empty."""
    dest = workset.place(item['root'], item['path'])
    if dest is None:
        return
    if os.path.lexists(dest):             # made here meanwhile: the newer one stays
        _staged(number).unlink(missing_ok=True)
    else:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(_staged(number)), str(dest))
    _mark(number)


def settle():
    """AI Toolkit was just installed here: the saves that waited for it go to its folder."""
    with _lock:
        if _read().get('state') != 'placed' or not (_dir() / 'staged').is_dir():
            return
        files = _files()
        for name in sorted(os.listdir(_dir() / 'staged')):
            if name.isdigit() and int(name) < len(files):
                _settle(int(name), files[int(name)])
        if len(_done()) == len(files):
            _tidy()


def _tidy():
    """Everything is back: only the name of the restored work stays."""
    for name in ('staged', 'parts'):
        shutil.rmtree(_dir() / name, ignore_errors=True)


def commit(lost=()):
    """The first part is complete, ``lost`` being the files the computer could not read any more:
    the next start of LDS puts it in place. Said again at the end, for the other files."""
    with _lock:
        state = _read()
        lost = {n for n in lost if type(n) is int and n > 0} if isinstance(lost, (list, tuple)) else set()
        if state.get('state') == 'placed':
            for number in sorted(lost - _done()):
                if number < len(_files()) and not _staged(number).is_file():
                    _mark(number)             # nobody has it any more: nothing waits for it
        if state.get('state') in ('ready', 'placed'):
            return state['state']
        if state.get('state') != 'receiving':
            raise Refused('This machine does not expect any file.')
        if any(n not in lost and not _staged(n).is_file() for n in range(state['first'])):
            raise Refused('Some of your work has not arrived yet.')
        if _in_use():                     # the computer was silent, and the person started to work
            raise Refused(IN_USE, code='in_use')
        _check_base(_staged(0))
        _write(state='ready')
        return 'ready'


def _check_base(path):
    base = sqlite3.connect(path)
    try:
        if base.execute('pragma quick_check').fetchone() != ('ok',):
            raise Refused('The saved base is damaged.', code='damaged')
        for statement in _STOPPED:
            try:
                with base:
                    base.execute(statement)
            except sqlite3.OperationalError:      # a base from before that table or column
                continue
    except sqlite3.DatabaseError:
        raise Refused('The saved base is damaged.', code='damaged') from None
    finally:
        base.close()


# ── the next start of LDS ───────────────────────────────────────────────────

def put_in_place():
    """At the very start of LDS, before it opens its base. Never keeps it from starting."""
    _forget()
    try:
        state = _read()
        if state.get('state') == 'ready':
            _exchange(state)
        elif state.get('state') == 'placed' and not state.get('confirmed'):
            if state.get('starts', 1) >= STARTS:
                _take_back('LDS did not start with your saved work.')
            else:
                _write(starts=state.get('starts', 1) + 1)
    except Exception as exc:
        log.exception('LDS Cloud: the saved work could not be put in place')
        try:
            _take_back('This machine could not put your saved work in place'
                       + (': its disk is full.' if getattr(exc, 'errno', None) == 28 else '.'))
        except Exception:
            log.exception('LDS Cloud: the previous base could not be put back')


def _exchange(state):
    data, before, files = cfg.data_dir(), _dir() / 'replaced', _files()
    for number in range(1, state['first']):
        source = _staged(number)
        if source.is_file():              # absent: lost on the computer, or moved before a power cut
            dest = workset.place(files[number]['root'], files[number]['path'])
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.replace(source, dest) if _same_disk(source, dest.parent) else shutil.move(str(source), str(dest))
        _mark(number)
    if _staged(0).is_file():
        if not before.is_dir():
            before.mkdir(parents=True)
            for name in _BASES:
                if (data / name).exists():
                    shutil.move(str(data / name), str(before / name))
        for name in _BASES[1:]:           # never another base's journal beside this one
            (data / name).unlink(missing_ok=True)
        shutil.move(str(_staged(0)), str(data / workset.BASE))
    _mark(0)
    _write(state='placed', starts=1, confirmed=False)


def _same_disk(one, other):
    return os.stat(one).st_dev == os.stat(other).st_dev


def _take_back(message):
    data, before = cfg.data_dir(), _dir() / 'replaced'
    if before.is_dir() and (before / workset.BASE).exists():
        for name in _BASES:
            (data / name).unlink(missing_ok=True)
        for name in _BASES:
            if (before / name).exists():
                shutil.move(str(before / name), str(data / name))
        shutil.rmtree(before, ignore_errors=True)
    _write(state='failed', error=message)


def confirm():
    """LDS started with the restored base: the one it replaced goes."""
    if _read().get('state') == 'placed' and not _read().get('confirmed'):
        _write(confirmed=True)
        shutil.rmtree(_dir() / 'replaced', ignore_errors=True)
        settle()


# ── what the rest of LDS asks ───────────────────────────────────────────────

def returning():
    """What to tell the person who changes something while their work is on its way, or ''."""
    state = _read()
    if state.get('state') not in ('receiving', 'ready') or time.time() - max(_heard, state.get('at') or 0) > SILENCE:
        return ''
    return ('LDS is putting your saved work back on this machine. Wait until your datasets are here: what you change '
            'before that would be lost.')


def arriving():
    """For the person who works here: 'coming' while their base is on its way, then the bytes of the
    files that are still missing."""
    if returning():
        return {'state': 'coming', 'bytes': 0}
    if _read().get('state') != 'placed':
        return {'state': '', 'bytes': 0}
    try:
        here = {int(name) for name in os.listdir(_dir() / 'staged') if name.isdigit()}
    except OSError:
        here = set()
    done = _done()
    return {'state': 'placed', 'bytes': 0 if len(done) >= len(_files()) else sum(
        item['size'] for number, item in enumerate(_files()) if number not in done and number not in here)}


def restored():
    """The saved work this machine started from, or None."""
    return _read().get('id') if _read().get('state') == 'placed' else None


def pending():
    """The restored files that are not in their place yet: they are part of the work all the same."""
    if _read().get('state') != 'placed':
        return []
    done = _done()
    return [item for number, item in enumerate(_files()) if number not in done] if len(done) < len(_files()) else []
