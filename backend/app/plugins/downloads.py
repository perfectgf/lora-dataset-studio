"""The model files a plugin's preparation downloaded, and which of them an
uninstall may delete.

A plugin's Setup downloads land in ComfyUI's models folder, outside the
plugin's folder and data, so removing the plugin left them behind: on the
150 GB disk of a rented LDS Cloud machine they are what fills it, and nothing
in LDS could delete them. A file may go only when one of the plugin's own
download actions put it at that path, and no download of another loaded
plugin nor a Setup action of the core uses the same path. A plugin that is
installed but not loaded registered nothing, so it is named as unchecked.
"""
from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)


def _name(record, fallback):
    return getattr(getattr(record, 'manifest', None), 'name', None) or fallback


def _paths(installer, action, spec):
    """Absolute paths one download action writes: its file and its companions."""
    root = installer._comfyui_root()
    return [installer._download_dest_path(action),
            *(os.path.join(root, 'models', *comp['dest']) for comp in spec.get('companions') or ())]


def _key(path):
    return os.path.normcase(os.path.abspath(path))


def _inside(key, root_key):
    try:
        return os.path.commonpath([key, root_key]) == root_key
    except ValueError:      # another drive
        return False


def _scan(registry, plugin_id):
    """(report, {display path: absolute path}) — see ``removable``."""
    from .. import setup_installer as installer
    report = {'files': [], 'bytes': 0, 'kept': [], 'unchecked': []}
    where = {}
    if registry is None or plugin_id not in registry.records:
        return report, where
    try:
        models_root = os.path.join(installer._comfyui_root(), 'models')
        users = {}   # path key -> who else downloads that path
        for action, spec in installer._MODEL_DOWNLOADS.items():
            for path in _paths(installer, action, spec):
                users.setdefault(_key(path), set()).add('Setup')
        own = []
        for action, spec in registry.model_downloads.items():
            owner = spec.get('plugin')
            for path in _paths(installer, action, spec):
                if owner == plugin_id:
                    own.append((action, path))
                else:
                    name = _name(registry.records.get(owner), owner)
                    users.setdefault(_key(path), set()).add(name)
    except installer.Precondition:
        return report, where   # no valid ComfyUI folder: nothing was downloaded there
    root_key, listed = _key(models_root), set()
    for action, path in own:
        key = _key(path)
        if key in listed or not os.path.isfile(path):
            continue
        listed.add(key)
        inside = _inside(key, root_key)
        display = ('models/' + os.path.relpath(path, models_root).replace(os.sep, '/')
                   if inside else os.path.basename(path))
        if key in users or os.path.islink(path) or not inside:
            report['kept'].append({'path': display,
                                   'used_by': sorted(users.get(key, ())) or ['outside the models folder']})
            continue
        size = os.path.getsize(path)
        where[display] = path
        report['files'].append({'action': action, 'path': display, 'bytes': size})
        report['bytes'] += size
    report['unchecked'] = sorted(_name(record, pid) for pid, record in registry.records.items()
                                 if pid != plugin_id and record.state != 'loaded')
    return report, where


def removable(registry, plugin_id) -> dict:
    """``{'files': [{action, path, bytes}], 'bytes', 'kept': [{path, used_by}],
    'unchecked': [plugin names]}`` for `plugin_id`, paths relative to ComfyUI.
    Read-only."""
    return _scan(registry, plugin_id)[0]


def delete(registry, plugin_id) -> dict:
    """Delete the files ``removable`` lists, now. ``{'deleted', 'failed', 'bytes'}``;
    a file another program holds open is reported, never forced."""
    report, where = _scan(registry, plugin_id)
    out = {'deleted': [], 'failed': [], 'bytes': 0}
    for item in report['files']:
        try:
            os.remove(where[item['path']])
        except OSError as exc:
            out['failed'].append({'path': item['path'], 'error': type(exc).__name__})
            continue
        out['deleted'].append(item['path'])
        out['bytes'] += item['bytes']
        logger.info('plugin %s removal: deleted its download %s', plugin_id, item['path'])
    return out
