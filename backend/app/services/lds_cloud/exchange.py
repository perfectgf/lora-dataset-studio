"""The person's datasets and LoRAs, between this computer and the machines they rent.

To the machine: the datasets they pick wait in ``exchange.json`` until a machine is ready, then each one
goes there as the backup file LDS makes of a dataset. Back: the work saved here (``vault``, or the full
backup of a machine with an older LDS) is listed, and what they choose is added to this LDS, copied into
ComfyUI or downloaded.

A dataset comes back as a backup does. Another LDS, in its own process, opens a copy of the machine's
base beside its files and writes a full backup of that dataset (``extract``), which this one restores.
"""
import contextlib
import functools
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from ... import config as cfg
from ...config import LOCAL_USER
from ..dataset_storage import dataset_path
from . import channel, pieces, profile, vault, worker, workset

log = logging.getLogger(__name__)

FILE = 'exchange.json'
WORKING, OPENED = 'exchange', 'opened'     # folders made again each time, emptied when LDS starts
GONE = 'A newer save replaced this one. Refresh the page.'
_STEP = re.compile(r'_(\d{6,})\.safetensors$')
_RUN_TAG = re.compile(r'_rl\d+(?=(?:_v\d+)?\.safetensors$)')     # lora_training: a run of the machine, not of this LDS
_BAD_CHARS = re.compile(r'[<>:"|?*\x00-\x1f]')
_DEVICE = re.compile(r'^(?:con|prn|aux|nul|com\d|lpt\d)(?:\.|$)', re.I)
_lock = threading.RLock()


class Refused(Exception):
    """A message for the person."""


def _load():
    try:
        data = json.loads((worker.folder() / FILE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    return {'waiting': [entry for entry in data.get('waiting') or [] if isinstance(entry, dict) and type(entry.get('id')) is int],
            'sent': data['sent'] if isinstance(data.get('sent'), dict) else {}}


def _save(state):
    path = worker.folder() / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(state, indent=1), encoding='utf-8')
    os.replace(tmp, path)


def _note(dataset_id, **fields):
    with _lock:
        state = _load()
        for entry in state['waiting']:
            if entry['id'] == dataset_id:
                entry.update(fields)
        _save(state)


def clean():
    for name in (WORKING, OPENED):
        _remove(worker.folder() / name)


# ── to the machine ──────────────────────────────────────────────────────────

def datasets():
    """The datasets of this computer, to pick from, with the size of their pictures."""
    from .. import face_dataset_service as svc
    pictures, sent = _pictures(), _load()['sent']
    return [{'id': ds.id, 'name': ds.name, 'images': len(pictures[ds.id]), 'bytes': _size(dataset_path(ds.id), pictures[ds.id]),
             'sent_at': (sent.get(str(ds.id)) or {}).get('at')} for ds in svc.list_datasets(LOCAL_USER)]


def _pictures(dataset_id=None):
    """{dataset: the file names of its pictures}, on this computer."""
    from ...extensions import db
    from ...models import FaceDatasetImage
    rows, out = db.session.query(FaceDatasetImage.dataset_id, FaceDatasetImage.filename).filter(
        FaceDatasetImage.filename.isnot(None)), defaultdict(set)
    for number, name in rows if dataset_id is None else rows.filter(FaceDatasetImage.dataset_id == dataset_id):
        out[number].add(name)
    return out


def _size(folder, names):
    try:
        with os.scandir(folder) as found:
            return sum(entry.stat().st_size for entry in found if entry.name in names)
    except OSError:
        return 0


def waiting():
    """What still has to go to a machine, for the page."""
    from .. import face_dataset_service as svc
    out = []
    for entry in _load()['waiting']:
        ds = svc.get_dataset(LOCAL_USER, entry['id'])
        out.append({'id': entry['id'], 'name': ds.name if ds else entry.get('name') or '', 'error': entry.get('error') or ''})
    return out


def choose(ids):
    """These datasets go to the machine, now or as soon as there is one."""
    from .. import face_dataset_service as svc
    with _lock:
        state = _load()
        for dataset_id in ids:
            ds = svc.get_dataset(LOCAL_USER, dataset_id)
            if ds is None:
                raise Refused('This dataset is no longer on this computer.')
            state['waiting'] = [entry for entry in state['waiting'] if entry['id'] != dataset_id or not entry.get('error')]
            if not any(entry['id'] == dataset_id for entry in state['waiting']):
                state['waiting'].append({'id': dataset_id, 'name': ds.name})
        _save(state)


def forget(dataset_id):
    with _lock:
        state = _load()
        state['waiting'] = [entry for entry in state['waiting'] if entry['id'] != dataset_id]
        _save(state)


def _next():
    return next((entry for entry in _load()['waiting'] if not entry.get('error')), None)


def due(record):
    """Whether a dataset waits and the machine can take it: the restart on the person's base is behind it."""
    return worker.opened(record) and _next() is not None


def send_waiting(key, record):
    """Each dataset waiting goes to the machine. One that is refused stays, with the reason."""
    from .. import full_backup
    link, entry = worker.connect(key, record, force=True), _next()
    while link is not None and entry is not None:
        worker._set('datasets', machine=record['id'], state='running', id=entry['id'], done=0, total=0, message='')
        try:
            there = _send(link, record, entry)
        except (Refused, ValueError, full_backup.DiskSpaceError) as exc:
            _note(entry['id'], error=str(exc))
        except OSError:
            _note(entry['id'], error='LDS could not prepare this dataset. Check the free space on this computer.')
        except channel.ChannelError:
            worker._set('datasets', state='paused', message='The machine stopped answering. LDS sends it when it answers again.')
            return
        else:
            with _lock:
                state = _load()
                state['waiting'] = [other for other in state['waiting'] if other['id'] != entry['id']]
                state['sent'][str(entry['id'])] = {'at': time.time(), 'machine': record['id'], 'there': there}
                _save(state)
        entry = _next()
    worker._set('datasets', state='done', id=None, message='')


def _send(link, record, entry):
    """Returns the id of the dataset on the machine. The upload can succeed and its answer get lost, so a
    second try first looks for a dataset that came since the first one began."""
    from .. import face_dataset_service as svc, full_backup
    ds = svc.get_dataset(LOCAL_USER, entry['id'])
    if ds is None:
        raise Refused('This dataset is no longer on this computer.')
    status, data = link.get_json('/api/dataset/list')
    if status != 200 or not isinstance(data, dict):
        raise channel.ChannelError('The machine did not list its datasets.')
    there = [item for item in data.get('datasets') or [] if isinstance(item, dict) and type(item.get('id')) is int]
    if entry.get('machine') == record['id']:
        for item in there:
            if item['id'] > entry['after'] and (item.get('name'), item.get('trigger_word')) == (ds.name, ds.trigger_word):
                return item['id']
    folder = worker.folder() / WORKING
    archive = folder / f'{secrets.token_hex(4)}.zip'
    full_backup.ensure_free_space([(folder, _size(dataset_path(ds.id), _pictures(ds.id)[ds.id]))], 'prepare this dataset')
    folder.mkdir(parents=True, exist_ok=True)
    try:
        with open(archive, 'wb') as out:
            svc.write_backup_zip(LOCAL_USER, ds.id, out)
        _note(ds.id, machine=record['id'], after=max((item['id'] for item in there), default=0))
        def progress(done, total):
            worker._set('datasets', done=done, total=total)
        there = pieces.send(link, archive, progress)
        if there:
            status, data = link.post_json('/api/cloud-machine/dataset', there, timeout=1800)
        else:                                  # an older LDS there
            status, data = link.upload('/api/dataset/backup/import', 'file', str(archive), timeout=1800, progress=progress)
    finally:
        archive.unlink(missing_ok=True)
    if status in (502, 503, 504):               # LDS restarts there, or its proxy waits for it
        raise channel.ChannelError('The machine is not answering.')
    if status != 200 or not isinstance(data, dict) or not data.get('ok'):
        raise Refused(worker._error(data, 'The machine did not accept this dataset.'))
    return data.get('id')


# ── what the saved work holds ───────────────────────────────────────────────

def _heads(backup):
    """The saves nothing continues, the latest first: each one is the only copy of some work."""
    listed = vault.saves()
    continued = {save.get('previous') for save in listed}
    heads = [save for save in listed if save['id'] not in continued]
    if backup and vault.ZIP + str(backup.get('name')) not in continued:
        heads.append({'id': vault.ZIP + str(backup['name']), 'at': backup.get('at'), 'label': backup.get('label'),
                      'machine': backup.get('machine')})
    return sorted(heads, key=lambda save: save.get('at') or 0, reverse=True)


def _backup_path(save_id):
    """The full backup an older LDS made, or None when it is not here."""
    name = save_id[len(vault.ZIP):]
    path = worker.folder() / profile.BACKUPS / name
    return path if re.fullmatch(r'lds-full-backup-[\w.\-]+\.zip', name) and path.is_file() else None


def saved(backup, save_id=None):
    """What one save holds, for the page, or None when nothing is saved here."""
    heads = _heads(backup)
    if not heads:
        return None
    save = next((head for head in heads if head['id'] == save_id), heads[0])
    try:
        found = _in_backup(save['id']) if save['id'].startswith(vault.ZIP) else _in_vault(save)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile):
        log.exception('LDS Cloud: a save could not be listed')
        found = {'datasets': [], 'loras': [], 'problem': 'LDS could not read this save.'}
    return {'id': save['id'], 'at': save.get('at'), 'saves': [{'id': head['id'], 'at': head.get('at')} for head in heads], **found}


def _in_backup(save_id):
    path = _backup_path(save_id)
    if path is None:
        raise ValueError('the backup is gone')
    with zipfile.ZipFile(path) as archive:      # checked when it came in
        manifest = json.loads(archive.read('manifest.json'))
    loras = Counter(item.get('source_id') for item in manifest.get('loras') or [])
    return {'loras': [], 'datasets': [{'id': item['source_id'], 'name': str(item['name']), 'images': item.get('images') or 0,
                                       'loras': loras[item['source_id']], 'here': None} for item in manifest['datasets']]}


def _in_vault(save):
    with vault.opened(save['id']) as db:
        rows = [(number, name) for number, name in db.execute(
            "select id, name from face_dataset where user_id = ? order by updated_at desc", (LOCAL_USER,)) if type(number) is int]
        pictures, runs = defaultdict(set), Counter()
        for number, name in db.execute('select dataset_id, filename from face_dataset_image where filename is not null'):
            pictures[number].add(str(name))
        runs.update(number for number, in db.execute('select dataset_id from training_run_record'))
    here = _here({number: pictures[number] for number, _name in rows})
    return {'datasets': [{'id': number, 'name': str(name)[:100], 'images': len(pictures[number]), 'runs': runs[number],
                          'here': here.get(number)} for number, name in rows],
            'loras': _loras(vault.files(save['id']))}


def _here(pictures):
    """{dataset of the machine: the name of the same one on this computer}. LDS gives each picture a name of
    its own, which it keeps in a backup: two datasets that share most of them are the same one."""
    from ...extensions import db
    from ...models import FaceDataset, FaceDatasetImage
    wanted, local = sorted(set().union(*pictures.values())) if pictures else [], defaultdict(set)
    for at in range(0, len(wanted), 500):
        for dataset_id, name in db.session.query(FaceDatasetImage.dataset_id, FaceDatasetImage.filename).filter(
                FaceDatasetImage.filename.in_(wanted[at:at + 500])):
            local[dataset_id].add(name)
    if not local:
        return {}
    named = {ds.id: ds.name for ds in FaceDataset.query.filter(FaceDataset.id.in_(list(local))).all()}
    held = dict(db.session.query(FaceDatasetImage.dataset_id, db.func.count(FaceDatasetImage.id)).filter(
        FaceDatasetImage.dataset_id.in_(list(local))).group_by(FaceDatasetImage.dataset_id).all())
    out = {}
    for number, names in pictures.items():
        best = max(named, key=lambda ds: (len(local[ds] & names), ds), default=None)
        if best is not None and names and 2 * len(local[best] & names) >= min(len(names), held.get(best, 0)):
            out[number] = named[best]
    return out


def _loras(files):
    """The LoRAs of ComfyUI on the machine, then the last save of each training that was not put there."""
    weights = [item for item in files if item['path'].lower().endswith('.safetensors')]
    in_comfyui, root, last = [item for item in weights if item['root'] == 'loras'], workset.loras_root(), {}
    for item in weights:
        if item['root'] == 'output':
            folder, step = item['path'].rpartition('/')[0], _STEP.search(item['path'])
            rank = int(step.group(1)) if step else sys.maxsize       # AI Toolkit's final file has no number
            if folder not in last or rank > last[folder][0]:
                last[folder] = (rank, item)
    placed, here = {item['sha256'] for item in in_comfyui}, _comfyui_loras(root, {item['size'] for item in weights})
    out = [{'root': item['root'], 'path': item['path'], 'name': item['path'].rsplit('/', 1)[-1], 'bytes': item['size'],
            'here': _mark(vault.object_path(item['sha256'])) in here, 'can_add': bool(root and _place(item))}
           for item in (*in_comfyui, *(item for _rank, item in last.values() if item['sha256'] not in placed))]
    return sorted(out, key=lambda lora: lora['name'].lower())


def _lora_place(path):
    """The name a LoRA of the machine gets here. The run it names is one of the machine."""
    return '/'.join(_plain(part) for part in _RUN_TAG.sub('', path).split('/'))


def _place(item):
    """Where a LoRA goes below this ComfyUI's folder: as on the machine, or in the folder of its family when no
    one put it in ComfyUI there. None when LDS cannot tell."""
    if item['root'] == 'loras':
        return _lora_place(item['path'])
    from .. import lora_training as lt
    path, folder = str(vault.object_path(item['sha256'])), None
    with contextlib.suppress(ValueError):
        if any('lora' in key or 'lokr' in key for key in lt._read_safetensors_header(path)[1]):      # not a whole model
            folder = lt._FAMILY_SUBDIR.get(lt.detect_lora_arch(path))
    return folder and f"{folder}/{_lora_place(item['path'].rsplit('/', 1)[-1])}"


def _comfyui_loras(root, sizes):
    """What tells the LoRAs of this computer's ComfyUI from others, for the ones of those sizes."""
    return {_mark(real) for path, real, info in (workset._walk(root) if root else ())
            if info.st_size in sizes and path.lower().endswith('.safetensors')} - {None}


def _mark(path):
    """What tells a LoRA from another: its size and pieces of its weights. Two trainings of one dataset often
    give files of one name and one size."""
    try:
        info = os.stat(path)
        return info.st_size, _pieces(str(path), info.st_size, info.st_mtime_ns)
    except OSError:
        return None


@functools.lru_cache(maxsize=4096)
def _pieces(path, size, _changed):
    digest = hashlib.sha256()
    with open(path, 'rb') as file:
        for part in (1, 2, 3):
            file.seek(max(0, size * part // 3 - (1 << 16)))
            digest.update(file.read(1 << 16))
    return digest.digest()


# ── one LoRA ────────────────────────────────────────────────────────────────

def _file(save_id, root, path):
    item = next((item for item in vault.files(save_id) if (item['root'], item['path']) == (root, path)), None)
    if root not in ('loras', 'output') or item is None or not vault.holds(item):
        raise Refused(GONE)
    return item


def lora_file(save_id, root, path):
    """(the file, the name it gets) for a download."""
    return vault.object_path(_file(save_id, root, path)['sha256']), _lora_place(path).rsplit('/', 1)[-1]


def add_lora(save_id, root, path):
    """Copy a LoRA of the machine into this computer's ComfyUI, in the folder it had there or the one of its family."""
    from .. import full_backup
    item, folder = _file(save_id, root, path), workset.loras_root()
    if not folder:
        raise Refused('LDS does not know your ComfyUI folder yet: set it in Settings, or download the LoRA.')
    place, source, number = _place(item), vault.object_path(item['sha256']), 2
    if not place:
        raise Refused('LDS cannot tell which folder of ComfyUI this file goes to. Download it.')
    first = dest = Path(folder, *place.split('/'))
    while dest.exists() and _mark(dest) != _mark(source):      # another LoRA of that name stays
        dest = first.with_name(f'{first.stem}_{number}.safetensors')
        number += 1
    if not dest.exists():
        full_backup.ensure_free_space([(folder, item['size'])], 'add this LoRA')
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + '.part')
        try:
            shutil.copyfile(source, part)
            os.replace(part, dest)
        finally:
            part.unlink(missing_ok=True)
    return dest.name


# ── one dataset ─────────────────────────────────────────────────────────────

def start(save_id, dataset_id):
    """``bring`` in the background. False while another dataset is being added."""
    return worker.spawn('bring', bring, save_id, dataset_id, showing={'id': dataset_id, 'save': save_id, 'added': None, 'skipped': []})


def bring(save_id, dataset_id):
    """Add a dataset of a save to this LDS, with its training runs, LoRAs and Test Studio pictures."""
    from .. import full_backup
    folder = worker.folder() / WORKING / secrets.token_hex(4)
    worker._set('bring', state='running', id=dataset_id, save=save_id, message='', added=None, skipped=[])
    try:
        if save_id.startswith(vault.ZIP):
            archive = _backup_path(save_id)
            if archive is None:
                raise Refused(GONE)
        else:
            archive = _extract(save_id, dataset_id, folder)
        result = full_backup.restore_full_backup(LOCAL_USER, str(archive), settings=False, only={dataset_id})
        if not result['ids']:
            raise Refused((result['skipped'] or [{'reason': 'LDS could not add this dataset.'}])[0]['reason'])
        worker._set('bring', state='done', added=_name(result['ids'][dataset_id]), loras=result['loras_restored'],
                    skipped=[f"{item['name']}: {item['reason']}" for item in result['loras_skipped']
                             if item.get('reason') != 'already present'][:10])
    except (Refused, ValueError, full_backup.DiskSpaceError, zipfile.BadZipFile) as exc:
        worker._set('bring', state='failed', message=str(exc) or 'LDS could not add this dataset.')
    except Exception:
        log.exception('LDS Cloud: a dataset could not be added')
        worker._set('bring', state='failed', message='LDS could not add this dataset. Check the free space on this computer.')
    finally:
        _remove(folder)
        if not save_id.startswith(vault.ZIP):
            with contextlib.suppress(ValueError):         # not a save: refused above
                vault.protect(save_id)


def _name(dataset_id):
    from .. import face_dataset_service as svc
    return svc.get_dataset(LOCAL_USER, dataset_id).name


def _extract(save_id, dataset_id, folder):
    """A full backup of one dataset of a save, made by another LDS beside links to the saved files."""
    home, own = folder / 'data', f'datasets/{dataset_id}/'
    with vault.lock():                              # no save removes a file meanwhile
        base = None
        for item in vault.files(save_id):
            if (item['root'], item['path']) == ('data', workset.BASE):
                base = item
            elif item['root'] == 'data' and item['path'].startswith(own):
                _link(item, home / _local(item['path']))
            elif item['root'] in ('loras', 'output') and item['path'].lower().endswith('.safetensors'):
                _link(item, folder / item['root'] / _local(item['path']))
        if base is None:
            raise Refused(GONE)
        home.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(vault.object_path(base['sha256']), home / workset.BASE)
    nowhere = 'http://127.0.0.1:9'
    (home / 'config.json').write_text(json.dumps({
        'comfyui': {'loras_dir': str(folder / 'loras'), 'api_url': nowhere}, 'ollama': {'url': nowhere},
        'aitoolkit': {'dir': str(folder), 'output_dir': str(folder / 'output')}}), encoding='utf-8')
    env = {name: value for name, value in os.environ.items() if name not in cfg.SECRET_KEYS and not name.startswith('LDS_')}
    env.update({'LDS_DATA_DIR': str(home), 'LDS_CONFIG': str(home / 'config.json'), 'LDS_ENV': str(home / '.env'),
                'LDS_CLOUD_MACHINE': '1', 'PYTHONUTF8': '1'})
    archive, said = folder / 'dataset.zip', {}
    with open(folder / 'errors.txt', 'w+', encoding='utf-8', errors='replace') as errors:
        process = subprocess.Popen(
            [sys.executable, '-m', 'app.services.lds_cloud.extract', str(archive), str(dataset_id)], cwd=cfg.BACKEND_DIR,
            env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors, text=True, encoding='utf-8',
            errors='replace', creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        for line in process.stdout:
            try:
                said = json.loads(line)
            except ValueError:
                continue
        if process.wait() or not isinstance(said, dict) or not said.get('made') or not archive.is_file():
            errors.seek(0)
            log.warning('LDS Cloud: the saved dataset could not be read: %s', errors.read()[-2000:])
            raise Refused(next(iter(said.get('skipped') or []), '') or 'LDS could not read this dataset in your saved work.')
    return archive


# ── the files themselves ────────────────────────────────────────────────────

def _plain(name):
    """A file name of the machine, made valid for Windows too."""
    name = _BAD_CHARS.sub('_', name).rstrip(' .') or '_'
    return '_' + name if _DEVICE.match(name) else name


def _local(path):
    return Path(*(_plain(part) for part in path.split('/')))


def _long(path):
    """Windows stops at 260 characters, except for a path in this form."""
    return '\\\\?\\' + os.path.abspath(path) if os.name == 'nt' else str(path)


def _link(item, dest):
    """Show a saved file under a name, without a second copy of it. Read-only: it is the saved one."""
    source, dest = vault.object_path(item['sha256']), _long(dest)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    try:
        os.link(source, dest)
    except FileExistsError:                    # two names of the machine that Windows cannot tell apart
        return
    except OSError:
        if not source.is_file():
            log.warning('LDS Cloud: a saved file is missing')
            return
        shutil.copyfile(source, dest)          # a drive without links (exFAT)
    try:
        os.utime(dest, ns=(item['mtime_ns'], item['mtime_ns']))      # a training save tells its run by its date
        os.chmod(source, 0o444)
    except (OSError, OverflowError):
        pass


def _remove(folder):
    """Remove links to saved files: Windows wants them writable first, and the saved file itself stays."""
    folder = _long(folder)
    for path, _dirs, names in os.walk(folder):
        for name in names:
            try:
                os.chmod(os.path.join(path, name), 0o666)
            except OSError:
                pass
    shutil.rmtree(folder, ignore_errors=True)


def open_files(save_id):
    """Show every file of a save in the file explorer, in folders a person can read."""
    folder = worker.folder() / OPENED / re.sub(r'\W', '-', save_id)
    if save_id.startswith(vault.ZIP):
        if _backup_path(save_id) is None:
            raise Refused(GONE)
        folder = worker.folder() / profile.BACKUPS
    elif not folder.is_dir():
        _remove(folder.parent)
        with vault.lock():
            files = vault.files(save_id)
            if not files:
                raise Refused(GONE)
            names, making = _dataset_folders(save_id), folder.with_name('new')
            for item in files:
                _link(item, making / _readable(item, names))
        os.replace(making, folder)
    try:
        _show(folder)
    except OSError:                            # no file explorer here (Docker): the page gives the folder
        pass
    return str(folder)


def _dataset_folders(save_id):
    """{'12': 'Alice'}: a dataset's folder has its number, and the person knows its name."""
    with vault.opened(save_id) as db:
        rows = db.execute('select id, name from face_dataset order by id').fetchall()
    used, out = set(), {}
    for number, name in rows:
        plain = _plain(str(name)[:80].replace('/', '_').replace('\\', '_'))
        out[str(number)] = plain if plain.lower() not in used else f'{plain} ({number})'
        used.add(out[str(number)].lower())
    return out


def _readable(item, names):
    root, path = item['root'], item['path']
    if root == 'data':
        top, _, rest = path.partition('/')
        number, _, inside = rest.partition('/')
        if top == 'datasets' and inside and number in names:
            return Path('Datasets', names[number]) / _local(inside)
        return Path('LDS data') / _local(path)
    if root.startswith(workset.FOLDER):
        return Path('Folders') / _local(root[len(workset.FOLDER):].strip('/')) / _local(path)
    return Path({'loras': 'LoRAs', 'output': 'Training saves'}[root]) / _local(path)


def _show(folder):
    if os.name == 'nt':
        os.startfile(folder)                                 # noqa: S606 (local app)
    else:
        subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', str(folder)])
