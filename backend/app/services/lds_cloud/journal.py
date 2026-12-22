"""What the person installs on a machine LDS Cloud rented, for the cloud profile on their computer.

Only on such a machine (capabilities.cloud_machine). Setup records each action that succeeds here
(``setup_installer._execute``), "Add a model" records each Civitai model it adds (``models``), and
the plugins are read from the registry when the computer asks. The computer keeps the profile and
decides what goes into it; this file only says what this machine has, and the files themselves
never leave it: a model is recorded as its source, hash and size.
"""
import hashlib
import json
import os
import threading
import time

from ... import capabilities
from ... import config as cfg

FOLDER = 'lds-cloud-machine'
FILE = 'journal.json'
MODEL_FIELDS = ('key', 'source', 'model_id', 'version_id', 'file_id', 'name', 'version', 'kind',
                'civitai_type', 'base_model', 'family', 'file', 'sha256', 'bytes', 'download_url', 'folder')
_lock = threading.Lock()


def folder():
    return cfg.data_dir() / FOLDER


def _load():
    try:
        data = json.loads((folder() / FILE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    for name in ('setup', 'models'):
        if not isinstance(data.get(name), dict):
            data[name] = {}
    return data


def _save(data):
    path = folder() / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, indent=1), encoding='utf-8')
    os.replace(tmp, path)


def _store_plugins(registry):
    """The ids of the store plugins installed here, the ones a cloud profile installs. Bundled
    plugins and legacy adapters come with LDS itself."""
    if registry is None:
        return set()
    return {record.id for record in registry.records.values()
            if not (record.bundled or record.legacy is not None or record.manifest is None)}


def _setup_details(action):
    """(owning plugin or None, its label or None, size on disk of a model download or None).
    A store plugin owns its actions, the model downloads its manifest declares included: the next
    machine puts them back after that plugin, and they leave with it. An action of the core or of a
    plugin that comes with LDS has no owner. The core's labels live in the frontend's table; a
    plugin's travel with its action."""
    from ... import setup_installer
    try:
        spec = setup_installer.plugin_action_spec(action) or {}
        if not spec:
            download = setup_installer.model_download_spec(action) or {}
            spec = download if download.get('plugin') else {}
        plugin, label = spec.get('plugin'), spec.get('label')
        if plugin not in _store_plugins(setup_installer._plugin_registry()):
            plugin = None
    except Exception:
        plugin, label = None, None
    size = None
    try:
        if setup_installer.model_download_spec(action) is not None:
            size = os.path.getsize(setup_installer._download_dest_path(action))
    except Exception:
        size = None
    return plugin, (str(label)[:120] if label else None), size


def record_setup(action):
    """A Setup action just succeeded on this machine."""
    if not capabilities.cloud_machine():
        return
    plugin, label, size = _setup_details(action)
    with _lock:
        data = _load()
        data['setup'][str(action)] = {'at': time.time(), 'plugin': plugin, 'label': label, 'bytes': size}
        _save(data)
    from . import incoming
    incoming.settle()                    # training saves wait for AI Toolkit to be installed


def record_model(entry):
    """A model added by a Civitai link just landed in ComfyUI's folders."""
    if not capabilities.cloud_machine():
        return
    with _lock:
        data = _load()
        data['models'][str(entry['key'])] = {name: entry.get(name) for name in MODEL_FIELDS}
        _save(data)


def snapshot(registry=None):
    """{'setup', 'plugins', 'models'}: what this machine has, as the computer's profile needs it.
    A store plugin's Setup items go when that plugin is uninstalled: without it, no machine could
    put them back."""
    with _lock:
        data = _load()
    installed = None if registry is None else _store_plugins(registry)
    setup = [{'action': action, 'plugin': (item or {}).get('plugin'), 'label': (item or {}).get('label'),
              'bytes': (item or {}).get('bytes')}
             for action, item in sorted(data['setup'].items())
             if installed is None or not (item or {}).get('plugin') or item['plugin'] in installed]
    plugins = []
    if registry is not None:
        from ...plugins.membership import requires_membership
        for record in registry.records.values():
            # Bundled plugins come with LDS itself; a legacy adapter is not a store package.
            if record.bundled or record.legacy is not None or record.manifest is None:
                continue
            plugins.append({'id': record.id, 'name': record.manifest.name or record.id,
                            'version': record.manifest.version, 'members': bool(requires_membership(record))})
    return {'setup': setup, 'plugins': sorted(plugins, key=lambda p: p['id']),
            'models': sorted(data['models'].values(), key=lambda m: str(m.get('key')))}


def _weights_stats(root):
    """[(relative path, size, mtime)] of every .safetensors below a folder."""
    stats = []
    if not root or not os.path.isdir(root):
        return stats
    for current, _dirs, files in os.walk(root):
        for name in sorted(files):
            if name.endswith('.safetensors'):
                path = os.path.join(current, name)
                try:
                    st = os.stat(path)
                except OSError:
                    continue
                stats.append((os.path.relpath(path, root), st.st_size, st.st_mtime_ns))
    return stats


def backup_fingerprint():
    """Changes when the work a full backup carries may have changed: the database (WAL mode, so
    its -wal file too), the settings, the LoRA folders and the saves of the training runs. The
    computer skips a periodic backup, or the one before Destroy, while this stays the same as at
    its last saved backup."""
    stats = []
    data = cfg.data_dir()
    for path in (data / 'studio.db', data / 'studio.db-wal', cfg._config_path()):
        try:
            st = os.stat(path)
            stats.append((path.name, st.st_size, st.st_mtime_ns))
        except OSError:
            stats.append((path.name, None, None))
    try:
        from .. import comfy_model_paths
        root = comfy_model_paths.write_root('loras')
    except Exception:
        root = None
    stats += _weights_stats(root) + _weights_stats(cfg.aitoolkit_path('output'))
    return hashlib.sha256(json.dumps(stats, sort_keys=True).encode('utf-8')).hexdigest()[:24]
