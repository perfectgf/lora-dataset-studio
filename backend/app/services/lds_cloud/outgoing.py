"""On the rented machine: hand the person's work to the LDS on their computer, file by file.

``start`` copies the databases first and lists the files after them: a file that appeared between
the two is one too many, never one missing. The computer compares the list with what it already
holds, says which files it wants, and reads them as one stream (``frames``) that it can take up
again where it was cut. Nothing here waits for the machine to be idle: a file that changes while it
is read says so, and the computer asks for it again.
"""
import hashlib
import json
import logging
import os
import secrets
import shutil
import threading

from ... import config as cfg
from . import frames, incoming, journal, settings, workset

log = logging.getLogger(__name__)

VERSION = 1                     # what this machine speaks, said with its profile
_lock = threading.Lock()
_current = None                 # the one save under way: {id, state, error, files, wanted, ...}


class Refused(Exception):
    """A message for the computer that asked."""

    def __init__(self, message, status=409):
        super().__init__(message)
        self.status = status


def _folder():
    return journal.folder() / 'outgoing'


def _find(save_id):
    with _lock:
        if _current is None or _current['id'] != save_id:
            raise Refused('This save is no longer under way. Start it again.', 404)
        return _current


def start(app, known=None):
    """Prepare a save in the background; ``known`` is the state of the last one the computer holds."""
    global _current
    with _lock:
        if _current is not None and _current['state'] == 'copying':
            return {'id': _current['id']}
        _current = save = {'id': secrets.token_hex(8), 'state': 'copying', 'error': '', 'files': [], 'wanted': []}
    _in_background(_run, app, save, known)
    return {'id': save['id']}


def _in_background(run, *args):
    threading.Thread(target=run, args=args, daemon=True, name='lds-cloud-save').start()


def _run(app, save, known):
    try:
        with app.app_context():
            _prepare(save, known)
    except Exception as exc:
        log.exception('LDS Cloud: the work of this machine could not be read')
        save.update(state='error', error='The machine could not read its work'
                    + (': its disk is full.' if getattr(exc, 'errno', None) == 28 else '.'))


def _state(listed, base):
    """Changes as soon as a file or the base does: the computer skips a save that would be the same."""
    digest = hashlib.sha256(json.dumps(base).encode())
    for root, path, real, info in listed:
        digest.update(json.dumps([root, path, workset.changes(real, info)]).encode())
    return digest.hexdigest()


def _prepare(save, known):
    base = cfg.data_dir() / workset.BASE
    config = settings.portable(settings.saved_config(), {})['config']
    listed = list(workset.files())
    state = _state(listed, [workset.changes(base, os.stat(base)), config])
    save['fingerprint'] = state
    if known == state:
        save['state'] = 'unchanged'
        return
    copies = _folder()
    shutil.rmtree(copies, ignore_errors=True)
    copied = {}

    def copy(real):
        copied[real] = dest = str(copies / str(len(copied)))
        workset.copy_database(real, dest)
        return dest

    seen = workset.changes(base, os.stat(base))
    files = [_entry('data', workset.BASE, copy(str(base)), seen, os.stat(base).st_mtime_ns)]
    databases = {}
    for root, path, real, info in listed:
        if workset.is_database(real):
            seen = workset.changes(real, info)
            try:
                databases[real] = _entry(root, path, copy(real), seen, info.st_mtime_ns)
            except Exception:                 # not a readable base after all: saved as a plain file
                log.info('LDS Cloud: a database is saved as a plain file')
    returning = incoming.pending()            # before the files: one that lands now is on either list
    for root, path, real, info in workset.files():
        files.append(databases.get(real) or {
            'root': root, 'path': path, 'size': info.st_size, 'mtime_ns': info.st_mtime_ns,
            'seen': workset.changes(real, info), 'real': real})
    # What the computer is still sending back is part of the work too: it already holds these.
    here = {(item['root'], item['path']) for item in files}
    files += [{**item, 'pending': True} for item in returning if (item['root'], item['path']) not in here]
    save.update(files=files, config=config, restored=incoming.restored(), state='ready')


def _entry(root, path, copy, seen, mtime_ns):
    return {'root': root, 'path': path, 'size': os.path.getsize(copy), 'mtime_ns': mtime_ns, 'seen': seen,
            'real': copy, 'copy': True}


def status(save_id):
    save = _find(save_id)
    return {name: save.get(name) for name in ('id', 'state', 'error')}


def listing(save_id):
    """What this save holds. ``restored``: the saved work this machine started from."""
    save = _find(save_id)
    if save['state'] != 'ready':
        raise Refused('This save is not ready yet.')
    names = ('root', 'path', 'size', 'mtime_ns', 'seen', 'sha256', 'pending')
    return {'id': save['id'], 'state': save['fingerprint'], 'restored': save['restored'], 'config': save['config'],
            'files': [{name: item[name] for name in names if name in item} for item in save['files']]}


def want(save_id, numbers):
    """The files the computer does not hold yet, by their place in the listing."""
    save = _find(save_id)
    if not isinstance(numbers, list) or any(type(n) is not int or not 0 <= n < len(save['files']) for n in numbers):
        raise Refused('The computer asked for files this save does not have.', 400)
    save['wanted'] = numbers
    return {'files': len(numbers)}


def stream(save_id, at=0, offset=0):
    """The wanted files from the ``at``-th one, whose first ``offset`` bytes the computer holds."""
    save = _find(save_id)
    wanted = save['wanted'][at:]

    def send():
        skip = offset
        for number in wanted:
            yield from _send(number, save['files'][number], skip)
            skip = 0
        yield frames.END
    return send()


def _send(number, item, offset):
    outcome = {'ok': True}
    try:
        source = None if item.get('pending') else open(item['real'], 'rb')
    except OSError as exc:
        source, outcome = None, {'gone': True} if isinstance(exc, FileNotFoundError) else {'unreadable': True}
    header = {'n': number, 'offset': offset, 'z': frames.compressible(item['path'])}

    def blocks():
        if source is None:
            return
        with source:
            source.seek(offset)
            while True:
                try:
                    block = source.read(frames.BLOCK)
                except OSError:
                    outcome.clear()
                    outcome['unreadable'] = True
                    return
                if not block:
                    break
                yield block
            if not item.get('copy'):
                now = os.fstat(source.fileno())
                if workset.changes(item['real'], now) != item['seen']:
                    outcome.clear()
                    outcome['changed'] = True
    yield from frames.pack(header, blocks(), lambda: outcome)


def finish(save_id):
    """The computer has everything: the copies of the databases go."""
    global _current
    with _lock:
        if _current is None or _current['id'] != save_id:
            return
        _current = None
    shutil.rmtree(_folder(), ignore_errors=True)
