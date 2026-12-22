"""The cloud profile, kept on the person's computer: what LDS Cloud puts back on the next machine.

It needs no setup. While a machine runs, the sync worker reads what was installed there (Setup
actions, plugins, and models added by a Civitai link, as their source, hash and size) and adds
what is NEW since its previous reading of that machine: an item the person removed here does not
come back unless it is installed again. A plugin uninstalled on the machine leaves the profile with
its own Setup items, the model downloads it declares included.
The person can also add a model by its Civitai link before renting. The work saved from the last
machine comes back first on the next one: a save of the vault (``vault``, given here as ``work``), or
the full backup of a machine with an older LDS (``backups/``, ``backup``).
"""
import json
import math
import os
import re
import threading
import time
from pathlib import Path

from .. import civitai_link

FILE = 'profile.json'
BACKUPS = 'backups'
KINDS = ('setup', 'plugins', 'models')
PLAN_GB = 60                  # vast.PLAN_GB: a first session without a profile
BASE_GB = 10                  # every machine before its profile: LDS, its packages, Ollama
UNKNOWN_BYTES = 1 << 30       # a Setup action of unknown size counts 1 GB in the estimate
DOWNLOAD_RATE = 60e6          # bytes/s a machine downloads (offers are filtered on 1.5 Gb/s)
MACHINE_RATE = 1.5e9 / 8      # and all its downloads together, at least
UPLOAD_RATE = 4e6             # bytes/s the backup goes up from this computer (a home connection)
STEP_SECONDS = 45             # installing one item, beyond its download
SETTINGS_SECONDS = 5
RESTART_SECONDS = 40          # the one restart of LDS, on its plugins and the person's base
# Measured on rented machines, where a Setup item is more than one download: AI Toolkit took 175 and 333 s.
MEASURED = {'aitoolkit_install': {'bytes': 3 * 10 ** 9, 'seconds': 250}}
READY_SECONDS = 300           # from the rental to LDS answering on the machine
TRAINING_BASE_BYTES = 33e9    # AI Toolkit downloads its base model at the first training (Z-Image Turbo)
DISK_MIN_GB, DISK_MAX_GB = 150, 400   # vast.DISK_GB, vast.MAX_DISK_GB
DISK_ROOM_GB = 50             # free room on top of what the profile installs
_lock = threading.RLock()


def _empty():
    return {'setup': {}, 'plugins': {}, 'models': {}, 'seen': {}, 'backup': None}


def load(folder):
    try:
        data = json.loads((Path(folder) / FILE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        data = {}
    profile = _empty()
    if isinstance(data, dict):
        for name in KINDS + ('seen',):
            if isinstance(data.get(name), dict):
                profile[name] = data[name]
        if isinstance(data.get('backup'), dict):
            profile['backup'] = data['backup']
    return profile


def save(folder, profile):
    path = Path(folder) / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(profile, indent=1), encoding='utf-8')
    os.replace(tmp, path)


def lock():
    return _lock


# ── capture: what a machine has, merged into the profile ────────────────────

def _keyed(snapshot):
    """{kind: {key: item}} of a machine's snapshot (journal.snapshot)."""
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    out = {'setup': {}, 'plugins': {}, 'models': {}}
    for item in snapshot.get('setup') or []:
        if isinstance(item, dict) and isinstance(item.get('action'), str) and item['action']:
            out['setup'][item['action']] = {name: item.get(name) for name in ('action', 'plugin', 'bytes', 'label')}
    for item in snapshot.get('plugins') or []:
        if isinstance(item, dict) and isinstance(item.get('id'), str) and item['id']:
            out['plugins'][item['id']] = {name: item.get(name) for name in ('id', 'name', 'version', 'members')}
    for item in snapshot.get('models') or []:
        if isinstance(item, dict) and str(item.get('key') or '').startswith('civitai:') and item.get('sha256'):
            clean = dict(item)
            for name in ('source', 'download_url'):
                if clean.get(name):
                    clean[name] = civitai_link.public_link(clean[name])
            out['models'][item['key']] = clean
    return out


def merge(profile, label, snapshot):
    """Add what is new on machine ``label`` since its previous snapshot; keep known items up to
    date; drop the plugins uninstalled there. Returns whether the profile changed."""
    current = _keyed(snapshot)
    before = profile['seen'].get(label) or {}
    changed = False
    for kind in KINDS:
        known = set(before.get(kind) or [])
        for key, item in current[kind].items():
            if key in profile[kind]:
                if kind == 'models' and profile[kind][key].get('sha256') != item['sha256']:
                    continue  # only an explicit Add can change the file pinned to this profile entry
                if profile[kind][key] != {**profile[kind][key], **item}:
                    profile[kind][key] = {**profile[kind][key], **item}
                    changed = True
            elif key not in known:
                profile[kind][key] = dict(item, added_at=time.time())
                changed = True
    for key in set(before.get('plugins') or []) - set(current['plugins']):
        changed = _drop_plugin(profile, key) or changed
    seen = {kind: sorted(current[kind]) for kind in KINDS}
    if profile['seen'].get(label) != seen:
        profile['seen'][label] = seen
        changed = True
    return changed


def add_model(profile, item):
    """A model the person added here by its Civitai link (civitai_link.read)."""
    entry = {name: item.get(name) for name in ('key', 'source', 'model_id', 'version_id', 'file_id', 'name', 'version',
                                               'kind', 'civitai_type', 'base_model', 'family', 'file', 'sha256', 'bytes',
                                               'download_url')}
    profile['models'][entry['key']] = dict(entry, added_at=time.time())
    return entry


def _drop_plugin(profile, key):
    """A plugin leaves the profile and takes its own Setup actions with it. Returns whether it changed."""
    changed = profile['plugins'].pop(key, None) is not None
    for action in [a for a, item in profile['setup'].items() if (item or {}).get('plugin') == key]:
        del profile['setup'][action]
        changed = True
    return changed


def remove(profile, kind, key):
    if kind not in KINDS or key not in profile[kind]:
        return False
    if kind == 'plugins':
        return _drop_plugin(profile, key)
    del profile[kind][key]
    return True


# ── what the page shows, and what the next machine downloads ────────────────

# What Setup calls the installations that have a card of their own there. The page has the names of the others.
_CARDS = {'aitoolkit_install': 'AI Toolkit', 'ml_extras': 'Quality helpers', 'ollama_runtime': 'Ollama',
          'bank_scoring': 'Bank scoring', 'bank_siglip2': 'SigLIP 2 semantic engine'}


def _setup_name(action, item):
    from ... import setup_installer
    name = ((item or {}).get('label') or _CARDS.get(action)
            or (setup_installer._BUNDLED_NODE_PACKS.get(action) or {}).get('pack')
            or (setup_installer._MODEL_DOWNLOADS.get(action) or {}).get('label') or '')
    return re.sub(r'^(.+?) (?=\1 )', '', name)         # "FLUX.1 FLUX.1 VAE"


def _seconds(nbytes, rate):
    return STEP_SECONDS + (nbytes or 0) / rate


_CONTENTS = ('dataset', 'training run', 'LoRA', 'image bank', 'video bank', 'video dataset')


def _contents(work):
    found = [(work.get('contents') or {}).get(noun) for noun in _CONTENTS]
    named = [f'{number} {noun}' + ('' if number == 1 else 's') for noun, number in zip(_CONTENTS, found) if number]
    return ', '.join(['Settings', *named, 'plugin data'])


def items(profile):
    """The list "Your cloud profile" shows, in the order the next machine is prepared."""
    out = []
    backup, work = profile.get('backup'), profile.get('work')
    if work:
        out.append({'kind': 'backup', 'key': work['id'], 'label': 'Your saved work', 'detail': _contents(work),
                    'at': work.get('at'), 'bytes': work.get('bytes'), 'machine': work.get('machine'), 'removable': False,
                    'seconds': round(_seconds(work.get('first_bytes'), UPLOAD_RATE)), 'whole': True})
    elif backup:
        studio = ', Test Studio pictures' if backup.get('studio') else ''   # not in an older machine's backup
        out.append({'kind': 'backup', 'key': backup.get('name'), 'label': 'Your saved work',
                    'detail': f'Settings, datasets, training runs, LDS-trained LoRAs{studio}', 'at': backup.get('at'),
                    'bytes': backup.get('bytes'), 'seconds': round(_seconds(backup.get('bytes'), UPLOAD_RATE)),
                    'machine': backup.get('machine'), 'removable': False})
    for action, item in sorted(profile['setup'].items(), key=lambda kv: (bool((kv[1] or {}).get('plugin')), kv[0])):
        if (item or {}).get('plugin') and item['plugin'] not in profile['plugins']:
            continue            # its plugin is not in the profile: never installed (plan), so never counted
        known = MEASURED.get(action) or {}
        size = (item or {}).get('bytes') or known.get('bytes')
        out.append({'kind': 'setup', 'key': action, 'label': _setup_name(action, item), 'action': action,
                    'plugin': (item or {}).get('plugin'), 'bytes': size,
                    'seconds': known.get('seconds') or round(_seconds(size or UNKNOWN_BYTES, DOWNLOAD_RATE)),
                    'removable': True})
    for pid, item in sorted(profile['plugins'].items()):
        out.append({'kind': 'plugins', 'key': pid, 'label': item.get('name') or pid, 'members': bool(item.get('members')),
                    'version': item.get('version'), 'bytes': None, 'seconds': STEP_SECONDS, 'removable': True})
    for key, item in sorted(profile['models'].items(), key=lambda kv: str(kv[1].get('name') or kv[0]).lower()):
        out.append({'kind': 'models', 'key': key, 'label': item.get('name') or item.get('file') or key,
                    'detail': ' · '.join(x for x in (item.get('version'), item.get('base_model')) if x),
                    'model_kind': item.get('kind'), 'source': item.get('source'), 'bytes': item.get('bytes'),
                    'seconds': round(_seconds(item.get('bytes'), DOWNLOAD_RATE)), 'removable': True})
    return out


def totals(profile):
    """{'bytes': what the next machine downloads, 'seconds': the estimate, 'gigabytes': for the
    offers, 'disk_gb': the disk to rent, what the profile installs plus room, from 150 to 400 GB}."""
    listed = items(profile)
    downloads = sum((item['bytes'] if item['bytes'] is not None else (UNKNOWN_BYTES if item['kind'] == 'setup' else 0))
                    for item in listed)
    installed = downloads + UNKNOWN_BYTES * sum(1 for item in listed if item['kind'] == 'plugins')
    return {'count': len(listed), 'bytes': downloads, 'seconds': _together(profile) if listed else 0,
            'gigabytes': PLAN_GB if not listed else BASE_GB + math.ceil(downloads / 1e9),
            'disk_gb': min(DISK_MAX_GB, max(DISK_MIN_GB, math.ceil(installed / 1e9) + DISK_ROOM_GB))}


_ITEM_KINDS = {'restore': 'backup', 'work': 'backup', 'plugin': 'plugins', 'model': 'models'}
_OWN_SECONDS = {'settings': SETTINGS_SECONDS, 'apply': RESTART_SECONDS}


def timed(profile, steps):
    """The steps of ``plan`` with how long each one takes."""
    seconds = {(item['kind'], item['key']): item['seconds'] for item in items(profile)}
    return [{**step, 'seconds': _OWN_SECONDS.get(step['kind']) or seconds.get(
        (_ITEM_KINDS.get(step['kind'], step['kind']), step['key']), STEP_SECONDS)} for step in steps]


def _together(profile):
    """How long the next machine takes to have it all: several steps run at the same time."""
    from . import preparation
    downloads = sum(item['bytes'] or 0 for item in items(profile) if item['kind'] != 'backup')
    return max(round(downloads / MACHINE_RATE),
               preparation.duration(preparation.arrange(timed(profile, plan(profile, True)[0]))))


def destroy_pays_after(profile, machine):
    """Hours past which a stopped machine has cost more than destroying it and getting everything back on
    another one at the same prices. None when vast.ai does not give the price of its disk."""
    disk = (machine.get('stopped_per_day') or 0) / 24
    if not disk:
        return None
    again, training = totals(profile), TRAINING_BASE_BYTES if 'aitoolkit_install' in profile['setup'] else 0
    seconds = READY_SECONDS + again['seconds'] + training / DOWNLOAD_RATE
    gigabytes = again['gigabytes'] + training / 1e9
    cost = seconds / 3600 * (machine.get('per_hour') or 0) + gigabytes * (machine.get('traffic_per_gb') or 0)
    return max(1, math.ceil(cost / disk))


# ── the next machine: what to do, in order ──────────────────────────────────

def plan(profile, members_allowed):
    """(steps, notes) to prepare a new machine: the latest backup, the person's settings and API keys
    (lds_cloud.settings, after the backup so this computer's choices win, before any download that
    needs a key), the save of the vault that replaced that backup, the Setup actions, the plugins
    (members plugins only when the machine's membership allows them) and the restart, the plugins'
    own Setup actions, then the models. Each step has a stable ``id`` for resuming;
    ``preparation.arrange`` says which ones run at the same time."""
    steps, notes = [], []
    backup, work = profile.get('backup'), profile.get('work')
    if not work and backup and backup.get('name'):
        steps.append({'id': 'restore:' + backup['name'], 'kind': 'restore', 'key': backup['name'],
                      'label': 'Restoring your saved work'})
    steps.append({'id': 'settings', 'kind': 'settings', 'key': 'settings',
                  'label': 'Copying your settings and API keys'})
    if work:
        steps.append({'id': 'work:' + work['id'], 'kind': 'work', 'key': work['id'], 'label': 'Bringing your work back'})
    for action, item in sorted(profile['setup'].items()):
        if not (item or {}).get('plugin'):
            steps.append({'id': 'setup:' + action, 'kind': 'setup', 'key': action,
                          'label': f'Installing {_setup_name(action, item) or action}'})
    skipped = []
    installed = set()
    for pid, item in sorted(profile['plugins'].items()):
        if item.get('members') and not members_allowed:
            skipped.append(item.get('name') or pid)
            continue
        installed.add(pid)
        steps.append({'id': 'plugin:' + pid, 'kind': 'plugin', 'key': pid,
                      'label': f'Installing the plugin {item.get("name") or pid}'})
    if installed or work:
        steps.append({'id': 'apply', 'kind': 'apply', 'key': 'apply',
                      'label': 'Restarting LDS with ' + ('your work' if work else 'its plugins')})
    for action, item in sorted(profile['setup'].items()):
        if (item or {}).get('plugin') in installed:
            steps.append({'id': 'setup:' + action, 'kind': 'setup', 'key': action,
                          'label': f'Installing {_setup_name(action, item) or action}'})
    for key, item in sorted(profile['models'].items()):
        steps.append({'id': 'model:' + key, 'kind': 'model', 'key': key,
                      'label': f'Downloading {item.get("name") or item.get("file") or key}'})
    if skipped:
        notes.append('Link Patreon on the machine (Plugins → Patreon) to reinstall your members plugins: '
                     + ', '.join(sorted(skipped)) + '.')
    return steps, notes
