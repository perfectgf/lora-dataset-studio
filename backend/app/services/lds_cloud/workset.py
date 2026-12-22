"""What the person's work is on a rented machine: the files LDS Cloud saves before Destroy.

Everything in LDS's data folder is work unless it is listed here as something a new machine makes
or downloads again: a folder a later version adds is then saved too, instead of forgotten. Beside
it come the LoRAs of ComfyUI that the cloud profile does not download again, the saves of the
trainings, and the folders on the machine that a bank reads in place.

An entry names a file by its root and its path below it, always with ``/``:
``data`` (LDS's data folder), ``loras`` (ComfyUI's), ``output`` (AI Toolkit's), or
``folder:/workspace/...`` for a bank's own folder.
"""
import os
import re
import sqlite3
from pathlib import Path

from ... import config as cfg

HOME = '/workspace'
FOLDER = 'folder:'
BASE = 'studio.db'
# Names at the top of the data folder that are not the person's work: made again, downloaded again,
# or this installation's own (its session key, its links to accounts, its lock).
_NOT_WORK = frozenset({
    'secret_key', 'chatgpt_oauth.json', 'server.lock', 'setup_state.json', 'usage-statistics.json',
    'ollama_fence_claims.json', 'cloud-provision.json', 'comfyui_restart.json', 'config.json', 'video_auto_continue.json',
    'plugin-store', 'plugins', 'plugin-environments', 'plugin-migration', 'envs', 'models', 'cache', 'backups',
    'trash', 'dataset_thumbs', 'lds-cloud', 'lds-cloud-machine', 'aitoolkit-install', 'aitoolkit-update', '_update'})
_SKIPPED_DIRS = frozenset({'__pycache__', 'node_modules', 'site-packages', '.git', '.recovery',
                           '_latent_cache', '_t_e_cache', '_clip_vision_cache'})
_SKIPPED_ENDINGS = ('.part', '.tmp', '.lock', '.pid', '.sock', '-wal', '-shm', '-journal')
_LOG = re.compile(r'\.log(\.\d+)?$')
# A plugin's credentials: the person types them again where they want them (lds_cloud.settings).
_CREDENTIAL = re.compile(r'(?:^|[^a-z])(?:credentials?|oauth|tokens?(?!_map)|cookies?|secrets?|session)(?:[^a-z].*)?'
                         r'(?:^|\.)(?:json|txt|db|sqlite3?|ya?ml|ini|env|dat|pickle)$|\.(?:pem|key)$|^credentials$', re.I)
_SQLITE = ('.db', '.sqlite', '.sqlite3', '.db3')
# Back before the person can work: a training or a plugin would silently go without a missing file.
_FIRST_FOLDERS = ('datasets/', 'plugin-data/')
FIRST_FILE = 64 * 1024 * 1024


def valid(root, path):
    """Whether an entry names a file of the person's work inside a root. Both sides ask: a machine belongs
    to someone else, and what one of them sent goes back to the next one."""
    if not isinstance(root, str) or not isinstance(path, str) or not 0 < len(path) <= 2000 or '\0' in path:
        return False
    parts = path.split('/')
    if any(part in ('', '.', '..') or '\\' in part for part in parts):
        return False
    if root == 'data':                    # never this installation's own files: a plugin, its session key...
        return not any(_not_data('/'.join(parts[:depth])) for depth in range(1, len(parts) + 1))
    if root in ('loras', 'output'):
        return True
    folder = root[len(FOLDER):] if root.startswith(FOLDER) else ''
    return (folder.startswith(HOME + '/') and len(root) <= 2000 and '\0' not in folder
            and not any(part in ('', '.', '..') for part in folder[1:].split('/')))


def first(root, path, size):
    """Whether a file goes back before the person can work on the next machine. The others, larger
    or only looked at, follow while they do."""
    if root != 'data' or size > FIRST_FILE and path != BASE:
        return False
    return '/' not in path or path.startswith(_FIRST_FOLDERS)


# ── on the machine ──────────────────────────────────────────────────────────

def _stores():
    """{name in the data folder: where it really is}, for the folders Settings can move."""
    return {'datasets': cfg.dataset_images_root(), 'video_datasets': cfg.video_datasets_root(),
            'cloud_runs': cfg.cloud_runs_root(create=False), 'checkpoints': cfg.checkpoints_root(create=False)}


def _inside(path, folder):
    path, folder = os.path.realpath(path), os.path.realpath(folder)
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def loras_root():
    from .. import comfy_model_paths
    return comfy_model_paths.write_root('loras')


def output_root():
    """AI Toolkit's folder of training saves, or None while it is not installed."""
    return cfg.aitoolkit_path('output')


def _programs():
    """The folders of the programs on this machine: a bank's own folder is never in one, nor around one."""
    comfyui = cfg.get('comfyui.base_dir') or HOME + '/ComfyUI'
    return [str(cfg.REPO_ROOT), os.path.join(comfyui, 'custom_nodes'), cfg.get('aitoolkit.dir') or HOME + '/ai-toolkit']


def outside_programs(folder):
    return not any(_inside(home, folder) or _inside(folder, home) for home in _programs())


def bank_folders():
    """(the folders of the banks that read their files elsewhere on the machine, how many banks read a
    folder LDS cannot save: outside /workspace, or shared with a program)."""
    from ...models import ImageBank, VideoBank
    saved = [str(folder) for folder in (cfg.data_dir(), loras_root(), output_root()) if folder]
    folders, left = [], 0
    for bank in (*ImageBank.query.all(), *VideoBank.query.all()):
        path = os.path.normpath(str(bank.source_path or '')).replace(os.sep, '/')
        if not os.path.isdir(path) or any(_inside(path, folder) for folder in saved):
            continue
        if not valid(FOLDER + path, 'x') or os.path.islink(path) or not outside_programs(path):
            left += 1
        elif path not in folders:
            folders.append(path)
    # A folder inside another one is saved with it.
    return [path for path in folders if not any(path != other and _inside(path, other) for other in folders)], left


def place(root, path):
    """Where an entry goes on this machine, or None while its root does not exist here."""
    if not valid(root, path):
        return None
    if root == 'loras':
        base = loras_root()
    elif root == 'output':
        base = output_root()
    elif root == 'data':
        name, _, rest = path.partition('/')
        store = _stores().get(name) if rest else None
        base, path = (store, rest) if store else (cfg.data_dir(), path)
    else:
        base = root[len(FOLDER):]
    return Path(base, *path.split('/')) if base else None


def _environment(names, folder):
    """Whether a folder is a Python installation: the plugin that made it makes it again."""
    return ('pyvenv.cfg' in names or 'conda-meta' in names
            or any(re.fullmatch(r'python3\d*\.dll', name) for name in names)
            or 'bin' in names and any(os.path.lexists(os.path.join(folder, 'bin', name)) for name in ('python', 'python3')))


def _walk(base, prefix='', skip=lambda path: False):
    """(path below the root, absolute path, stat) of every file of a tree. Links are never followed."""
    waiting = [(str(base), prefix)]
    while waiting:
        folder, above = waiting.pop()
        try:
            with os.scandir(folder) as found:
                entries = sorted(found, key=lambda entry: entry.name)
        except FileNotFoundError:
            continue
        if above and _environment({entry.name for entry in entries}, folder):
            continue
        for entry in entries:
            path = above + entry.name
            if skip(path):
                continue
            if entry.is_dir(follow_symlinks=False):
                if entry.name not in _SKIPPED_DIRS:
                    waiting.append((entry.path, path + '/'))
            elif entry.is_file(follow_symlinks=False) and not entry.name.endswith(_SKIPPED_ENDINGS):
                try:
                    yield path, entry.path, entry.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue


def _not_data(path):
    top, _, rest = path.partition('/')
    if top in _NOT_WORK or not rest and (_LOG.search(top) or top.startswith(BASE + '.')):
        return True
    if top == 'plugin-data':
        name = path.rsplit('/', 1)[-1]
        return name == 'secrets' or bool(_CREDENTIAL.search(name))
    return False


def _downloaded_again():
    """The models a new machine downloads by itself: Setup's, and the ones added by a Civitai link."""
    from ... import setup_installer
    from . import journal
    again, models = set(), cfg.comfyui_dir('models')
    registry = setup_installer._plugin_registry()
    for action in (*setup_installer._MODEL_DOWNLOADS, *(registry.model_downloads if registry else ())):
        try:
            spec, dest = setup_installer.model_download_spec(action), Path(setup_installer._download_dest_path(action))
        except Exception:                     # not set up on this machine: nothing to leave out
            continue
        home = dest.parents[len(spec['dest']) - 1]
        again.update(os.path.normpath(home.joinpath(*item['dest'])) for item in (spec, *(spec.get('companions') or ())))
    for item in journal.snapshot()['models']:
        if models and item.get('folder'):
            again.add(os.path.normpath(os.path.join(str(models), str(item['folder']))))
    return again


def other_models():
    """How many models ComfyUI has here that nothing downloads again: merged here, or added by hand. They are too
    large to save; LoRAs are."""
    models, again = cfg.comfyui_dir('models'), _downloaded_again()
    return sum(1 for name in ('checkpoints', 'diffusion_models', 'unet') if models for path, real, _info in _walk(models / name)
               if path.lower().endswith(('.safetensors', '.sft', '.gguf', '.ckpt')) and os.path.normpath(real) not in again)


def files():
    """Yield (root, path, absolute path, stat) of the work on this machine, its base excepted."""
    data, stores = cfg.data_dir(), _stores()
    moved = {name for name, folder in stores.items() if not _inside(folder, data)}
    for path, real, info in _walk(data, skip=lambda path: _not_data(path) or path in moved or path == BASE):
        yield 'data', path, real, info
    for name in sorted(moved):
        for path, real, info in _walk(stores[name], name + '/'):
            yield 'data', path, real, info
    again = _downloaded_again()
    if loras_root():
        for path, real, info in _walk(loras_root()):
            if os.path.normpath(real) not in again:
                yield 'loras', path, real, info
    if output_root():
        for path, real, info in _walk(output_root()):
            yield 'output', path, real, info
    for folder in bank_folders()[0]:
        for path, real, info in _walk(folder):
            yield FOLDER + folder, path, real, info


def is_database(path):
    if not str(path).lower().endswith(_SQLITE):
        return False
    try:
        with open(path, 'rb') as fh:
            return fh.read(16) == b'SQLite format 3\0'
    except OSError:
        return False


def copy_database(source, dest):
    """A consistent copy of a database in use, its last transactions included."""
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    origin = sqlite3.connect(f'file:{Path(source).as_posix()}?mode=ro', uri=True, timeout=30)
    try:
        copy = sqlite3.connect(dest)
        try:
            origin.backup(copy)
            copy.execute('pragma journal_mode=delete')     # one file, whatever the original used
        finally:
            copy.close()
    finally:
        origin.close()


def changes(real, info):
    """What tells a file's versions apart without reading it. A database's last writes can still be in
    its -wal file, so that one counts too."""
    out = [info.st_size, info.st_mtime_ns]
    if str(real).lower().endswith(_SQLITE):
        try:
            wal = os.stat(str(real) + '-wal')
            out += [wal.st_size, wal.st_mtime_ns]
        except OSError:
            pass
    return out
