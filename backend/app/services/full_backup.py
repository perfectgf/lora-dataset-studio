"""One-click "Back up everything": a single master archive that bundles every
dataset's portable backup plus a secrets-free copy of the app config — and the
restore that rebuilds them on a fresh install.

The master archive is a plain ZIP:

    manifest.json               # this format's manifest (FULL_BACKUP_FORMAT/VERSION)
    config.json                 # secrets-free app config (see export_safe_config)
    datasets/<id>-<slug>.zip    # one per-dataset backup, the face_dataset_service
                                #   ``lds-dataset-backup`` format, STORED (already
                                #   compressed — never re-deflated)
    studio/<id>.zip             # a rented machine only: the dataset's Test Studio
    presets.json                #   pictures, and the saved presets (studio_backup)

WHY IT IS SAFE ON SECRETS
-------------------------
API keys, the HF token and the scraping credentials live in ``.env``
(``cfg.SECRET_KEYS``), a *different file* from ``config.json`` — so
``cfg.load_config()`` structurally cannot carry them. The only credential that
lives in config.json is the LAN ``server.access_token``; ``export_safe_config``
blanks it. ``test_full_backup`` proves the produced archive bytes contain no
secret value.

WHY IT IS A LOGICAL BACKUP, NOT A DUMP
--------------------------------------
It archives datasets (through their portable per-dataset format) and the config,
nothing else — never ``data/envs``, the trash, or the raw ``studio.db``. A
dataset that can't be read cleanly (files mid-write during generation) is
skipped and reported, never aborting the whole run.

Both ``build_full_backup`` and ``restore_full_backup`` are synchronous and
directly testable; the thread wrappers (start_backup/start_restore/status) add
only the in-process progress bookkeeping the routes poll — the same shape as
``setup_installer``.
"""
import copy
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from typing import Callable, Optional

from .. import config as cfg
from ..extensions import db
from . import face_dataset_service as svc
from . import run_snapshot, studio_backup

logger = logging.getLogger(__name__)

FULL_BACKUP_FORMAT = 'lds-full-backup'
# v2 adds runs.json (training provenance, always included — this is what makes a
# restored dataset land back under "Trained" instead of "Not trained yet") and an
# OPTIONAL loras/ tree (the heavy trained .safetensors, only when the user opts
# in). A v1 archive restores unchanged: no runs -> the pre-v2 behaviour.
FULL_BACKUP_VERSION = 2
# An archive that carries Test Studio pictures or presets says 3: an app that would
# not restore them refuses it instead of losing them without a word. The others stay
# v2, which every app reads.
STUDIO_BACKUP_VERSION = 3

_MANIFEST_NAME = 'manifest.json'
_CONFIG_NAME = 'config.json'
_RUNS_NAME = 'runs.json'
_PRESETS_NAME = 'presets.json'
_DATASETS_PREFIX = 'datasets/'
_LORAS_PREFIX = 'loras/'
_STUDIO_PREFIX = 'studio/'

# Fields of a TrainingRunRecord carried across machines. `id` and `parent_record_id`
# are the source machine's: the restore maps them (see _restore_runs). `cloud_run_id` is
# deliberately NOT carried: it points at a CloudTrainingRun row that does not
# exist on the destination, and re-using the number would risk cross-linking a
# future cloud run on the new machine. Restore nulls it (the run still shows as a
# ☁ cloud launch via `source`, with its settings snapshot intact).
_RUN_FIELDS = ('id', 'dataset_id', 'family', 'source', 'base_model', 'variant',
               'masked', 'steps', 'fingerprint', 'manifest', 'settings', 'version',
               'parent_record_id', 'resumed_from', 'lineage_origin', 'note',
               # The full launch freeze. Only its id-free half is REPLAYED on
               # restore (run_snapshot.portable): a restore allocates fresh image
               # ids, so carrying captions keyed by the source machine's ids would
               # attach one run's caption to a different picture.
               'snapshot')

# A .safetensors compresses to ~nothing but costs real CPU to deflate at 100s of
# MB — matched by the STORED per-dataset entries.
_LORA_NAME_RE = re.compile(r'^[\w.\- ]+\.safetensors$')

# Config-level credentials to strip. SECRET_KEYS never reach config.json (they
# live in .env), so this is only the LAN access token, which does.
_SENSITIVE_CONFIG_PATHS = (('server', 'access_token'),)

# Free-space margin: the master archive is ~the sum of the datasets' image bytes
# (STORED, no recompression) and each per-dataset backup is staged to one temp
# file at a time, so we need room for the archive plus a headroom cushion.
_DISK_SAFETY_BYTES = 256 * 1024 * 1024
_DISK_HEADROOM_FACTOR = 1.10

# A restore reuses the per-dataset import cap; a master carrying more entries than
# this is almost certainly not one of ours (or is corrupt) — reject before looping.
_MAX_DATASET_ENTRIES = 5000

# Restore limits apply to the OUTER/master ZIP before a single member is opened.
# The payload members (dataset archives, LoRA files) have no fixed size ceiling:
# this app runs on the user's own machine, and a library backed up with its LoRAs
# reaches tens of GB (GitHub #76: a 43.6 GB backup could not be restored). What
# bounds them is the space on the drives receiving them (check_restore_disk_space,
# from the sizes the central directory declares) and the rule that no member may
# yield more bytes than it declares (_MasterExtractionBudget).
_MAX_MASTER_ENTRIES = 50_000
_NO_FIXED_LIMIT = sys.maxsize

# While its dataset trains, a save this recent may still be being written.
_SAVE_SETTLE_SECONDS = 30

# Metadata is read into memory, unlike the large payloads which are streamed.  The
# generous ceilings preserve v1/v2 backups while keeping a compressed config/runs
# member from becoming an in-memory bomb before JSON validation.
_MAX_MASTER_MANIFEST_BYTES = 16 * 1024 * 1024
_MAX_MASTER_CONFIG_BYTES = 16 * 1024 * 1024
_MAX_MASTER_RUNS_BYTES = 128 * 1024 * 1024
_ZIP_COPY_CHUNK_BYTES = 1024 * 1024

# Exact layout emitted by build_full_backup.  Restricting the central directory
# to these names rejects traversal, surprise members and platform-specific path
# separators before any member can be opened.
_MASTER_DATASET_ENTRY_RE = re.compile(
    r'^datasets/[0-9]+-[A-Za-z0-9._-]+\.zip$')
_MASTER_LORA_ENTRY_RE = re.compile(
    r'^loras/[0-9]+/[A-Za-z0-9][A-Za-z0-9._-]*/[\w.\- ]+\.safetensors$')
_MASTER_STUDIO_ENTRY_RE = re.compile(r'^studio/[0-9]+\.zip$')


class AlreadyRunning(Exception):
    """A backup/restore of the same kind is already in flight."""


class DiskSpaceError(Exception):
    """Not enough free space on the data volume to write the archive."""


# ---------------------------------------------------------------------------
# Config export / import (secrets-free)
# ---------------------------------------------------------------------------

def _blank_path(conf: dict, path) -> None:
    node = conf
    for key in path[:-1]:
        if not isinstance(node, dict):
            return
        node = node.get(key)
    if isinstance(node, dict) and node.get(path[-1]):
        node[path[-1]] = ''


def export_safe_config() -> dict:
    """The full merged config with every config-borne credential blanked. Secrets
    proper (SECRET_KEYS) are in .env and never appear here in the first place."""
    conf = cfg.load_config()          # already a deep copy
    for path in _SENSITIVE_CONFIG_PATHS:
        _blank_path(conf, path)
    return conf


def _known_engine(value):
    from ..engines.registry import ids
    return isinstance(value, str) and (
        value in cfg.LEGACY_KNOWN_ENGINES or value in cfg.DEFAULTS['engines']['enabled'] or value in ids())


def _between(low, high):
    # Exact types exclude JSON booleans. Bounds also reject NaN and infinities.
    return lambda v: type(v) in (int, float) and low <= v <= high


def _integer(low, high):
    return lambda v: type(v) is int and low <= v <= high


def _flag(value):
    return isinstance(value, bool)


def _prompt(value):
    return isinstance(value, str) and len(value) <= 65536


# An archive is untrusted even when it came from an older LDS release. Review
# each portable leaf here. A new setting (including one in an existing section)
# must never grant a backup control of the receiving installation by default.
_FRACTION = _between(0, 1)
_RESTORE_PREFERENCES = {
    'server': {'require_token': lambda v: v is True},
    'engines': {'default': _known_engine},
    'training': {'default_family': lambda v: v in svc.TRAIN_TYPES},
    'dataset_import': {'encoding': lambda v: isinstance(v, str) and v in svc._IMPORT_ENCODINGS,
                       'max_side': _integer(0, svc.IMPORT_MAX_SIDE_CEILING)},
    'face_mask': {'expand': _between(0, 10), 'min_weight': _FRACTION},
    'face_scoring': {'green': _FRACTION, 'orange': _FRACTION},
    'bank': {'sharpness_min': _between(0, 100000), 'noise_max': _between(0, 255),
             'uniformity_min': _between(0, 255), 'dup_distance': _integer(0, 64),
             'min_side': _integer(0, 65536), 'face_threshold': _FRACTION,
             'aesthetic_min': _between(0, 10), 'nsfw_max': _FRACTION, 'style_threshold': _FRACTION,
             'semantic_dup_threshold': _FRACTION, 'detail_min': _FRACTION, 'bars_max': _FRACTION},
    'bank_semantic': {'siglip2_semantic_dup_threshold': _FRACTION},
    'watermark': {'allow_crop': _flag},
    'watermark_detect': {'threshold': _FRACTION, 'locate': _flag},
    'watermark_clean': {'klein_prompt': _prompt, 'klein_max_mp': _between(0.1, 16),
                        'klein_output': lambda v: v in ('original', 'render')},
    'text_scan': {'score_min': _FRACTION},
    'shot_detect': {'threshold': _FRACTION, 'min_shot_frames': _integer(1, 10000)},
    'variations': {'output_megapixels': _between(0.5, 2)},
    'klein': {'generation_steps': _integer(1, 50), 'consistency_strength': _FRACTION,
              'small_image_prompt': _prompt, 'improve_steps': _integer(1, 50),
              'improve_megapixels': _between(0.5, 8), 'improve_consistency_strength': _FRACTION},
    'krea': {'steps': _integer(1, 50), 'grounding_px': _integer(512, 1536), 'ref_boost': _between(0, 10)},
    'improve': {'colour_match': _FRACTION, 'sharpen': _FRACTION, 'grain': _FRACTION,
                'grain_saturation': _FRACTION},
    'identity_prompts': {'klein_improve_enabled': _flag},
}


def _sanitize_incoming_config(conf) -> dict:
    """Rebuild portable preferences. Never pass an archive section to save_config."""
    from .face_variations import PER_SUBJECT_PROMPT_KINDS, SUBJECT_TYPES, sanitize_custom_shots

    if not isinstance(conf, dict):
        return {}
    restored = {}
    for section, rules in _RESTORE_PREFERENCES.items():
        node = conf.get(section)
        if not isinstance(node, dict):
            continue
        kept = {key: node[key] for key, valid in rules.items() if key in node and valid(node[key])}
        if kept:
            restored[section] = kept

    # These user-authored catalogs have a nested schema of their own.
    prompts = conf.get('identity_prompts')
    if isinstance(prompts, dict):
        flat = (*PER_SUBJECT_PROMPT_KINDS, 'klein_improve', 'markings_lock', 'outfit_vary',
                'expression_neutral', 'outfit_palette')
        for key in flat:
            if _prompt(prompts.get(key)):
                restored.setdefault('identity_prompts', {})[key] = prompts[key]
        subjects = prompts.get('by_subject')
        if isinstance(subjects, dict):
            for subject in SUBJECT_TYPES:
                node = subjects.get(subject)
                if subject == 'human' or not isinstance(node, dict):
                    continue
                kept = {k: node[k] for k in PER_SUBJECT_PROMPT_KINDS if _prompt(node.get(k))}
                if kept:
                    restored.setdefault('identity_prompts', {}).setdefault('by_subject', {})[subject] = kept

    shots = conf.get('custom_shots')
    if isinstance(shots, dict):
        catalogs = sanitize_custom_shots({k: shots[k] for k in SUBJECT_TYPES if k in shots})
        if catalogs:
            restored['custom_shots'] = catalogs
    return restored


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _slug(value: str) -> str:
    """A short filesystem-safe token from a dataset name, for the entry path."""
    out = re.sub(r'[^A-Za-z0-9._-]+', '-', (value or '').strip()).strip('-')
    return (out or 'dataset')[:60]


def _tree_bytes(root) -> int:
    total = 0
    for dirpath, _dirs, files in os.walk(root):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(dirpath, f))
            except OSError:
                pass
    return total


def check_disk_space() -> dict:
    """Raise DiskSpaceError when the data volume can't hold the archive. Each dataset is
    staged alone next to it first (_new_temp), so a very large one counts twice.
    Returns {'needed_bytes', 'free_bytes'} on success."""
    root = cfg.dataset_images_root()
    total = _tree_bytes(root)
    largest = max((_tree_bytes(path) for path in root.iterdir() if path.is_dir()), default=0)
    needed = int(max(total * _DISK_HEADROOM_FACTOR, total + largest)) + _DISK_SAFETY_BYTES
    try:
        free = shutil.disk_usage(str(cfg.backups_dir())).free
    except OSError:
        return {'needed_bytes': needed, 'free_bytes': None}
    if free < needed:
        raise DiskSpaceError(
            f'not enough free disk space: about {needed // (1024 * 1024)} MiB '
            f'needed, {free // (1024 * 1024)} MiB free')
    return {'needed_bytes': needed, 'free_bytes': free}


def _size_label(n: int) -> str:
    return f'{n / 1e9:.1f} GB' if n >= 1e9 else f'{max(1, round(n / 1e6))} MB'


def _nearest_existing(path: str) -> str:
    """``path`` or its closest existing parent (a LoRA folder may not exist yet)."""
    path = os.path.abspath(path)
    while not os.path.exists(path):
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return path


def ensure_free_space(needs, action: str) -> None:
    """Raise DiskSpaceError when a drive cannot take what is about to land on it.

    ``needs`` pairs folders with the bytes that will be written there. Folders on
    the same drive add up, and each drive keeps _DISK_SAFETY_BYTES free so the
    database and the system never meet a full disk. A drive whose free space
    cannot be read is not refused: the write itself reports a real failure.
    """
    drives = {}
    for folder, nbytes in needs:
        if (nbytes or 0) <= 0:
            continue
        probe = _nearest_existing(str(folder))
        try:
            key = os.stat(probe).st_dev
        except OSError:
            continue
        drive = drives.setdefault(key, [probe, 0])
        drive[1] += int(nbytes)
    for probe, nbytes in drives.values():
        try:
            free = shutil.disk_usage(probe).free
        except OSError:
            continue
        needed = nbytes + _DISK_SAFETY_BYTES
        if free < needed:
            # A drive letter only: a full path could carry a user name.
            letter = os.path.splitdrive(probe)[0]
            where = f' on {letter}' if len(letter) == 2 and letter[1] == ':' else ''
            raise DiskSpaceError(
                f'Not enough free disk space{where} to {action}: '
                f'{_size_label(needed)} needed, {_size_label(free)} free.')


def check_restore_disk_space(entry_infos: dict, datasets_root: str) -> None:
    """Refuse a restore whose datasets the receiving drives cannot hold, before
    anything is written. Reads only the central directory: each dataset, then each
    package of Test Studio pictures, unpacks under ``datasets_root`` after being
    copied alone into the backups folder (the archive itself is already on disk).
    Bundled LoRAs are checked one by one against their real folder as they are
    placed (see _restore_loras)."""
    datasets = [info.file_size for name, info in entry_infos.items()
                if _MASTER_DATASET_ENTRY_RE.fullmatch(name) or _MASTER_STUDIO_ENTRY_RE.fullmatch(name)]
    ensure_free_space([(cfg.backups_dir(), max(datasets, default=0)),
                       (datasets_root, sum(datasets))], 'restore this backup')


def _new_temp(suffix: str = '.zip') -> str:
    """A temp path on the backups volume (same volume as the final archive, so
    staging costs no cross-volume copy)."""
    fd, path = tempfile.mkstemp(dir=str(cfg.backups_dir()), suffix=suffix)
    os.close(fd)
    return path


class _MasterExtractionLimitError(ValueError):
    """The actual bytes emitted by a master ZIP exceeded its validated bounds."""


def _overrun(entry: str) -> _MasterExtractionLimitError:
    return _MasterExtractionLimitError(
        f'full backup is damaged: {entry!r} holds more data than the archive declares')


class _MasterExtractionBudget:
    """Track actual bytes, independently of ZIP central-directory metadata.

    Sized to the total the central directory declares: that total is what the
    free-space check accepted, so a member yielding more is refused."""

    def __init__(self, maximum: int):
        self.remaining = maximum

    def consume(self, count: int, entry: str) -> None:
        if count > self.remaining:
            raise _overrun(entry)
        self.remaining -= count


def _master_entry_limit(name: str) -> Optional[int]:
    """Maximum uncompressed bytes for one allowed master-archive member.

    ``None`` marks a name that a full backup never writes; a payload member has
    no fixed ceiling (see _NO_FIXED_LIMIT).  This is intentionally based only on
    the central directory; callers run it before ``ZipFile.open``.
    """
    if name == _MANIFEST_NAME:
        return _MAX_MASTER_MANIFEST_BYTES
    if name in (_CONFIG_NAME, _PRESETS_NAME):
        return _MAX_MASTER_CONFIG_BYTES
    if name == _RUNS_NAME:
        return _MAX_MASTER_RUNS_BYTES
    if any(allowed.fullmatch(name) for allowed in (
            _MASTER_DATASET_ENTRY_RE, _MASTER_LORA_ENTRY_RE, _MASTER_STUDIO_ENTRY_RE)):
        return _NO_FIXED_LIMIT
    return None


def _validate_master_archive(z: zipfile.ZipFile) -> dict:
    """Validate a master ZIP's central directory before opening any member.

    A hostile master can DEFLATE an otherwise huge nested dataset ZIP or LoRA.
    The inner dataset validator would then be too late, because copying the outer
    entry has already consumed temporary-disk space.  Names, duplicates, member
    counts and the metadata sizes are therefore checked up front; the declared
    payload sizes then go through check_restore_disk_space.
    """
    infos = z.infolist()
    if len(infos) > _MAX_MASTER_ENTRIES:
        raise ValueError(f'too many entries in full backup (max {_MAX_MASTER_ENTRIES})')

    entries = {}
    for info in infos:
        name = info.filename
        if name in entries:
            raise ValueError(f'duplicate entry in full backup: {name!r}')
        if info.is_dir():
            raise ValueError(f'not a full backup (unexpected directory: {name!r})')
        if info.flag_bits & 0x1:
            raise ValueError(f'encrypted entry in full backup: {name!r}')
        maximum = _master_entry_limit(name)
        if maximum is None:
            raise ValueError(f'not a full backup (unexpected entry: {name!r})')
        if info.file_size > maximum:
            raise ValueError(
                f'full backup entry {name!r} is too large '
                f'(max {maximum // (1024 * 1024)} MiB)')
        entries[name] = info

    if _MANIFEST_NAME not in entries:
        raise ValueError('not a full backup (manifest.json missing)')
    return entries


def _read_master_entry_bounded(z: zipfile.ZipFile, info: zipfile.ZipInfo, *,
                               maximum: int, budget: _MasterExtractionBudget) -> bytes:
    """Read one metadata member with an actual-byte cap and shared budget."""
    allowed = min(maximum, budget.remaining)
    with z.open(info) as source:
        raw = source.read(allowed + 1)
    if len(raw) > maximum:
        raise _MasterExtractionLimitError(
            f'full backup entry {info.filename!r} exceeds its size limit')
    budget.consume(len(raw), info.filename)
    return raw


def _copy_master_entry_bounded(source, destination, *, entry: str, maximum: int,
                               budget: _MasterExtractionBudget) -> int:
    """Stream one payload member without trusting the ZIP's declared size."""
    copied = 0
    while True:
        # One extra byte makes a central-directory lie fail before an unbounded
        # read can be written to a temporary dataset or LoRA file.
        allowed = min(maximum - copied, budget.remaining - copied)
        chunk = source.read(min(_ZIP_COPY_CHUNK_BYTES, allowed + 1))
        if not chunk:
            break
        copied += len(chunk)
        if copied > maximum or copied > budget.remaining:
            raise _overrun(entry)
        destination.write(chunk)
    budget.consume(copied, entry)
    return copied


ProgressCb = Optional[Callable[[int, int, Optional[str]], None]]


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------

def _training_runs_for(dataset_ids) -> list:
    """Serialise every TrainingRunRecord of the given (source) datasets. Light —
    provenance rows only, no weights. `dataset_id` stays the SOURCE id here; the
    restore remaps it to the newly allocated dataset. `created_at` is ISO so the
    Runs hub keeps the real launch date."""
    if not dataset_ids:
        return []
    from ..models import TrainingRunRecord
    rows = (TrainingRunRecord.query
            .filter(TrainingRunRecord.dataset_id.in_(list(dataset_ids)))
            .order_by(TrainingRunRecord.id.asc()).all())
    out = []
    for r in rows:
        rec = {f: getattr(r, f) for f in _RUN_FIELDS}
        rec['created_at'] = r.created_at.isoformat() if r.created_at else None
        out.append(rec)
    return out


def _unimported_last_saves(user_id, ds) -> list:
    """[(family, path, import name)]: the last save of each local training run that has
    none in ComfyUI, a run set aside by a later one included. On a rented machine that
    file exists nowhere else."""
    from ..models import TrainingRunRecord
    from . import lora_training as lt
    output = cfg.aitoolkit_path('output')
    if output is None or not output.is_dir():
        return []                          # nothing was ever trained here
    training = lt._local_training_active_for(ds.id)
    imported = {}
    saves = []
    for run in (TrainingRunRecord.query
                .filter(TrainingRunRecord.dataset_id == ds.id,
                        TrainingRunRecord.source != 'cloud')
                .order_by(TrainingRunRecord.id.asc()).all()):
        if run.family not in imported:
            imported[run.family] = {
                lt.parse_deployed_run(item['filename'])
                for item in lt.list_imported_checkpoints(user_id, ds.id, family=run.family)}
        if ('local', run.id) in imported[run.family]:
            continue                       # the user chose which save to keep
        for folder, filename in reversed(lt.run_saves(user_id, ds.id, run)):
            path, _folder, name = lt.import_plan(
                user_id, ds.id, filename, run.base_model or '', run.family, src_dir=folder,
                version=run.version, variant=run.variant, run_id=run.id, run_source='local')
            if training and time.time() - os.path.getmtime(path) < _SAVE_SETTLE_SECONDS:
                continue                   # the one before it is complete
            saves.append((run.family, path, name))
            break
    return saves


def _add_dataset_loras(master, user_id, ds, families, seen, omissions) -> list:
    """Add this dataset's deployed LoRA .safetensors (across the families it was
    trained in) to the master under loras/<source_id>/<family>/<name>. A rented
    machine adds the last save of each run that was never imported into ComfyUI.
    Returns a list of manifest entries; a family with an unconfigured ComfyUI or no
    deployed file simply contributes nothing (never fatal)."""
    from .. import capabilities
    from . import lora_training as lt
    files = []
    for fam in sorted(set(families or [])):
        try:
            files += [(fam, path, os.path.basename(path))
                      for path in lt.deployed_lora_paths(user_id, ds.id, family=fam)]
        except Exception:
            logger.exception('full backup: listing LoRA for dataset #%s (%s) failed',
                             ds.id, fam)
            omissions.add('loras')
    if capabilities.cloud_machine():
        try:
            files += _unimported_last_saves(user_id, ds)
        except Exception:
            logger.exception('full backup: listing the training saves of dataset #%s failed',
                             ds.id)
            omissions.add('loras')
    added = []
    for fam, src, name in files:
        if not _LORA_NAME_RE.fullmatch(name):
            omissions.add('loras')
            continue
        entry = f'{_LORAS_PREFIX}{ds.id}/{fam}/{name}'
        if entry in seen:
            continue
        seen.add(entry)
        try:
            size = os.path.getsize(src)
            master.write(src, entry, compress_type=zipfile.ZIP_STORED)
        except OSError:
            logger.exception('full backup: LoRA %r unreadable, skipped', src)
            omissions.add('loras')
            continue
        added.append({'source_id': ds.id, 'family': fam,
                      'name': name, 'entry': entry, 'bytes': size})
    return added


def _add_studio(master, dataset_id, omissions) -> list:
    """Add a dataset's Test Studio pictures to the master as studio/<source_id>.zip.
    Returns its manifest entry in a list, empty when there is nothing to save."""
    tmp = None
    try:
        tmp = _new_temp()
        pictures = studio_backup.write_package(dataset_id, tmp)
        if pictures is None:
            return []
        entry = f'{_STUDIO_PREFIX}{dataset_id}.zip'
        master.write(tmp, entry, compress_type=zipfile.ZIP_STORED)
        return [{'source_id': dataset_id, 'entry': entry, 'pictures': pictures,
                 'bytes': os.path.getsize(tmp)}]
    except Exception:
        logger.exception('full backup: Test Studio pictures of dataset #%s failed', dataset_id)
        omissions.add('studio')
        return []
    finally:
        if tmp:
            try:
                os.remove(tmp)
            except OSError:
                pass


def _add_presets(master, user_id, omissions) -> bool:
    """Add the saved presets to the master as presets.json. False when there are none."""
    try:
        presets = studio_backup.dump_presets(user_id)
        if not any(presets.values()):
            return False
        master.writestr(_PRESETS_NAME, json.dumps(presets, ensure_ascii=False, indent=1))
        return True
    except Exception:
        logger.exception('full backup: collecting the presets failed')
        omissions.add('presets')
        return False


def build_full_backup(user_id, out_path: str, *, progress: ProgressCb = None,
                      check_disk: bool = True, include_loras: bool = False,
                      include_studio: bool = False, only=None) -> dict:
    """Write the master archive to ``out_path``. Best-effort per dataset: one that
    can't be read is skipped and reported, never aborting the run. Training
    provenance (runs) is ALWAYS bundled — it is light and is what restores a
    dataset's "Trained" status. ``include_loras`` additionally bundles the heavy
    deployed .safetensors (off by default), ``include_studio`` the Test Studio
    pictures and the presets (asked for by the computer that rented this machine).
    ``only``: the ids of the datasets to carry, without the presets.
    Returns a result dict {ok, name, path, size_bytes, datasets_total,
    datasets_backed_up, skipped:[{id,name,reason}], config_included, runs_total,
    loras_included, loras_total, loras_bytes, studio_included, studio_pictures}."""
    datasets = [ds for ds in svc.list_datasets(user_id) if only is None or ds.id in only]
    total = len(datasets)
    if check_disk:
        check_disk_space()
    omissions = set()
    try:
        stats = svc.dataset_list_stats(user_id)
    except Exception:
        stats = {}
        if include_loras:
            omissions.add('loras')

    manifest_datasets = []
    manifest_loras = []
    manifest_studio = []
    lora_entries_seen = set()
    skipped = []
    backed_up = 0
    part = out_path + '.part'
    try:
        with zipfile.ZipFile(part, 'w', zipfile.ZIP_DEFLATED) as master:
            master.writestr(_CONFIG_NAME,
                            json.dumps(export_safe_config(), ensure_ascii=False, indent=1))
            for i, ds in enumerate(datasets):
                if progress:
                    progress(i, total, ds.name)
                tmp = None
                try:
                    tmp = _new_temp()
                    with open(tmp, 'wb') as fh:
                        svc.write_backup_zip(user_id, ds.id, fh)
                    entry = f'{_DATASETS_PREFIX}{ds.id}-{_slug(ds.name)}.zip'
                    # STORED: the per-dataset zip is already DEFLATE'd; re-deflating
                    # spends CPU for no gain.
                    master.write(tmp, entry, compress_type=zipfile.ZIP_STORED)
                    families = (stats.get(ds.id) or {}).get('trained_families', [])
                    manifest_datasets.append({
                        'source_id': ds.id,
                        'name': ds.name,
                        'kind': ds.kind,
                        'trigger_word': ds.trigger_word,
                        'entry': entry,
                        'images': int((stats.get(ds.id) or {}).get('images_total', 0)),
                        'bytes': os.path.getsize(tmp),
                    })
                    if include_loras:
                        manifest_loras.extend(
                            _add_dataset_loras(master, user_id, ds, families,
                                               lora_entries_seen, omissions))
                    if include_studio:
                        manifest_studio.extend(_add_studio(master, ds.id, omissions))
                    backed_up += 1
                except Exception as exc:
                    logger.exception('full backup: dataset #%s (%r) skipped',
                                     ds.id, ds.name)
                    skipped.append({'id': ds.id, 'name': ds.name,
                                    'reason': _friendly(exc)})
                finally:
                    if tmp:
                        try:
                            os.remove(tmp)
                        except OSError:
                            pass
                if progress:
                    progress(i + 1, total, ds.name)
            backed_up_ids = [d['source_id'] for d in manifest_datasets]
            try:
                runs = _training_runs_for(backed_up_ids)
            except Exception:
                logger.exception('full backup: collecting training runs failed')
                omissions.add('runs')
                runs = []
            master.writestr(_RUNS_NAME,
                            json.dumps(runs, ensure_ascii=False, indent=1))
            presets = include_studio and only is None and _add_presets(master, user_id, omissions)
            manifest = {
                'format': FULL_BACKUP_FORMAT,
                'version': STUDIO_BACKUP_VERSION if manifest_studio or presets else FULL_BACKUP_VERSION,
                'app_version': _app_version(),
                'created_at': int(time.time()),
                'config_included': True,
                'runs_included': True,
                'runs_total': len(runs),
                'loras_included': bool(include_loras),
                'datasets': manifest_datasets,
                'loras': manifest_loras,
                'skipped': skipped,
            }
            if include_studio:
                manifest['studio'] = manifest_studio
            # Keep partial manual backups usable. Only the Cloud computer needs to
            # distinguish omitted data from a machine that has no trained models.
            if omissions:
                from .. import capabilities
                if capabilities.cloud_machine():
                    manifest['omitted'] = sorted(omissions)
            master.writestr(_MANIFEST_NAME,
                            json.dumps(manifest, ensure_ascii=False, indent=1))
        os.replace(part, out_path)
    except Exception:
        try:
            os.remove(part)
        except OSError:
            pass
        raise
    size = os.path.getsize(out_path)
    loras_bytes = sum(int(l.get('bytes') or 0) for l in manifest_loras)
    logger.info("full backup written: %s (%d dataset(s), %d skipped, %d run(s), "
                "%d LoRA, %d bytes)", os.path.basename(out_path), backed_up,
                len(skipped), len(runs), len(manifest_loras), size)
    return {
        'ok': True,
        'name': os.path.basename(out_path),
        'path': out_path,
        'size_bytes': size,
        'datasets_total': total,
        'datasets_backed_up': backed_up,
        'skipped': skipped,
        'config_included': True,
        'runs_total': len(runs),
        'loras_included': bool(include_loras),
        'loras_total': len(manifest_loras),
        'loras_bytes': loras_bytes,
        'studio_included': bool(include_studio),
        'studio_pictures': sum(item['pictures'] for item in manifest_studio),
    }


# ---------------------------------------------------------------------------
# Restore
# ---------------------------------------------------------------------------

def detect_backup_format(stream) -> Optional[str]:
    """The 'format' field of a backup zip's manifest, or None when the stream is
    not a readable backup. Leaves the stream rewound for the caller.

    This runs in the upload request before a full restore is moved into its
    worker.  It deliberately opens only a single, size-bounded manifest member;
    the worker performs the complete master central-directory validation before
    touching config or payloads.
    """
    try:
        stream.seek(0)
    except (OSError, ValueError, AttributeError):
        return None
    fmt = None
    try:
        with zipfile.ZipFile(stream) as z:
            infos = z.infolist()
            if len(infos) > _MAX_MASTER_ENTRIES:
                return None
            manifests = [info for info in infos
                         if info.filename == _MANIFEST_NAME]
            if len(manifests) == 1:
                info = manifests[0]
                if info.is_dir() or info.flag_bits & 0x1:
                    return None
                if info.file_size > _MAX_MASTER_MANIFEST_BYTES:
                    return None
                budget = _MasterExtractionBudget(_MAX_MASTER_MANIFEST_BYTES)
                manifest = json.loads(_read_master_entry_bounded(
                    z, info, maximum=_MAX_MASTER_MANIFEST_BYTES,
                    budget=budget).decode('utf-8'))
                if isinstance(manifest, dict):
                    fmt = manifest.get('format')
    except (zipfile.BadZipFile, ValueError, KeyError, UnicodeError):
        fmt = None
    finally:
        try:
            stream.seek(0)
        except (OSError, ValueError, AttributeError):
            pass
    return fmt


def _dedupe_name(base: str, taken: set) -> str:
    """A library-readable name that doesn't collide with an existing one. Import
    never overwrites (each restore is a new id + new folder); this only keeps the
    list legible — the DB is safe regardless."""
    base = (base or 'Restored dataset').strip() or 'Restored dataset'
    candidate = f'{base} (restored)'
    if candidate.casefold() not in taken:
        return candidate[:100]
    n = 2
    while f'{base} (restored {n})'.casefold() in taken:
        n += 1
    return f'{base} (restored {n})'[:100]


def _dataset_entry_sources_from_manifest(manifest: dict) -> dict:
    """Return the portable source-id map, rejecting malformed metadata early.

    This happens before config is merged: a malformed ``datasets`` value must not
    turn into a TypeError later in restore after the archive configuration was
    already persisted.
    """
    datasets = manifest.get('datasets')
    if not isinstance(datasets, list):
        raise ValueError('invalid full-backup datasets manifest')
    sources = {}
    for item in datasets:
        if not isinstance(item, dict):
            raise ValueError('invalid full-backup datasets manifest')
        source_id = item.get('source_id')
        entry = item.get('entry')
        if (isinstance(source_id, bool) or not isinstance(source_id, int)
                or not isinstance(entry, str) or not entry):
            raise ValueError('invalid full-backup datasets manifest')
        if entry in sources:
            raise ValueError('duplicate dataset entry in full-backup manifest')
        sources[entry] = source_id
    return sources


def check_cloud_backup(path, result=None):
    """Validate a Cloud copy before it can replace the last backup or authorize Destroy.

    Check the same envelope as restore, reading only bounded metadata, never unpacking
    dataset archives or weights. A v2 machine may predate the optional omission report.
    """
    with zipfile.ZipFile(path) as archive:
        entries = _validate_master_archive(archive)
        budget = _MasterExtractionBudget(_MAX_MASTER_MANIFEST_BYTES)
        manifest = json.loads(_read_master_entry_bounded(
            archive, entries[_MANIFEST_NAME], maximum=_MAX_MASTER_MANIFEST_BYTES, budget=budget))
        studio = manifest.get('studio', []) if isinstance(manifest, dict) else None
        if (not isinstance(studio, list) or manifest.get('format') != FULL_BACKUP_FORMAT
                or manifest.get('version') not in (FULL_BACKUP_VERSION, STUDIO_BACKUP_VERSION)
                or manifest.get('skipped') != []
                or manifest.get('omitted') or not isinstance(manifest.get('loras'), list)
                or any(manifest.get(k) is not True for k in ('config_included', 'runs_included', 'loras_included'))):
            raise ValueError('incomplete cloud backup')
        sources = _dataset_entry_sources_from_manifest(manifest)
        ids = set(sources.values())
        if len(ids) != len(sources) or len(ids) > _MAX_DATASET_ENTRIES:
            raise ValueError('invalid cloud dataset count')
        expected = {_MANIFEST_NAME, _CONFIG_NAME, _RUNS_NAME}
        if _PRESETS_NAME in entries:
            expected.add(_PRESETS_NAME)
        for item in manifest['datasets'] + manifest['loras'] + studio:
            name = item['entry']
            if (name in expected or name not in entries or entries[name].file_size != item['bytes']
                    or item['bytes'] <= 0 or item['source_id'] not in ids):
                raise ValueError('missing or inconsistent cloud backup file')
            expected.add(name)
        for name, source in sources.items():
            if not _MASTER_DATASET_ENTRY_RE.fullmatch(name) or not name.startswith(f'datasets/{source}-'):
                raise ValueError('invalid cloud dataset entry')
        for item in manifest['loras']:
            if item['entry'] != f"loras/{item['source_id']}/{item['family']}/{item['name']}":
                raise ValueError('invalid cloud LoRA entry')
        for item in studio:
            if item['entry'] != f"studio/{item['source_id']}.zip":
                raise ValueError('invalid cloud Test Studio entry')
        if set(entries) != expected or entries[_CONFIG_NAME].file_size < 2 or entries[_RUNS_NAME].file_size < 2:
            raise ValueError('missing cloud backup metadata')
        if result is not None and (len(ids) != result['datasets_total'] or len(manifest['loras']) != result['loras_total']
                                   or manifest['runs_total'] != result['runs_total']):
            raise ValueError('cloud backup totals do not match')


def restore_full_backup(user_id, master_path, *,
                        progress: ProgressCb = None, settings: bool = True, only=None) -> dict:
    """Rebuild config + datasets from a master archive (``master_path``: its path,
    or the open uploaded file the restore route hands over). Only portable
    preferences merge into the local config. Credentials and machine settings
    stay local. Each dataset is imported as a NEW dataset. A name collision gets a
    suffix. Training provenance (runs) is recreated against the new dataset ids so
    the library shows "Trained" again and the Runs hub keeps its history; the
    trained LoRA files ride along only if the backup carried them AND ComfyUI is
    configured — a missing file is reported, never a lost "Trained" status. The Test
    Studio pictures and the presets of a rented machine's backup come back too.
    ``settings``: False leaves this installation's own as they are. ``only``: the ids, in
    the archive, of the datasets to restore. ``ids`` answers {id in the archive: id here}.
    Returns {ok, datasets_total, restored, skipped, renamed, config_restored,
    runs_restored, loras_restored, loras_skipped:[{name,reason}], studio_restored,
    studio_skipped:[{name,reason}]}.
    """
    with zipfile.ZipFile(master_path) as z:
        # This must be the first archive operation: z.read() calls z.open() too,
        # and saving config before rejecting a hostile member would be a partial
        # restore.  The validator only inspects the central directory.
        entry_infos = _validate_master_archive(z)
        names = set(entry_infos)
        budget = _MasterExtractionBudget(
            sum(info.file_size for info in entry_infos.values()))
        try:
            manifest = json.loads(_read_master_entry_bounded(
                z, entry_infos[_MANIFEST_NAME],
                maximum=_MAX_MASTER_MANIFEST_BYTES, budget=budget).decode('utf-8'))
        except _MasterExtractionLimitError:
            raise
        except (ValueError, UnicodeError):
            raise ValueError('not a full backup (unreadable manifest)')
        if not isinstance(manifest, dict) or manifest.get('format') != FULL_BACKUP_FORMAT:
            raise ValueError('not a full backup')
        version = manifest.get('version')
        if isinstance(version, bool) or not isinstance(version, int) or version < 1:
            raise ValueError('invalid full-backup version')
        if version > STUDIO_BACKUP_VERSION:
            raise ValueError('backup made by a newer version of the app - update first')

        # Validate this manifest-owned map before config is touched.  Otherwise a
        # malformed datasets value can crash the old mapping loop after a partial
        # configuration restore.
        entry_source = _dataset_entry_sources_from_manifest(manifest)

        sanitized = {}
        if settings and _CONFIG_NAME in names:
            try:
                incoming = json.loads(_read_master_entry_bounded(
                    z, entry_infos[_CONFIG_NAME],
                    maximum=_MAX_MASTER_CONFIG_BYTES, budget=budget).decode('utf-8'))
            except _MasterExtractionLimitError:
                raise
            except (ValueError, UnicodeError):
                incoming = None
            sanitized = _sanitize_incoming_config(incoming)
        # Same reason: a drive that cannot hold the datasets is refused here, with
        # the figures, before the settings change or anything is unpacked.
        check_restore_disk_space(entry_infos, str(cfg.dataset_images_root()))
        config_restored = False
        if sanitized:
            cfg.save_config(sanitized)
            config_restored = True

        entries = sorted(n for n in names if _MASTER_DATASET_ENTRY_RE.fullmatch(n)
                         and (only is None or entry_source.get(n) in only))
        if len(entries) > _MAX_DATASET_ENTRIES:
            raise ValueError('too many datasets in backup')
        total = len(entries)
        taken = {(d.name or '').strip().casefold()
                 for d in svc.list_datasets(user_id)}
        restored = 0
        skipped = []
        renamed = []
        id_map = {}                       # source dataset id -> new dataset id
        for i, entry in enumerate(entries):
            if progress:
                progress(i, total, entry)
            tmp = None
            try:
                tmp = _new_temp()
                with z.open(entry_infos[entry]) as src, open(tmp, 'wb') as dst:
                    _copy_master_entry_bounded(
                        src, dst, entry=entry,
                        maximum=entry_infos[entry].file_size, budget=budget)
                with open(tmp, 'rb') as fh:
                    ds = svc.import_backup_zip(user_id, fh)
                name = (ds.name or '').strip()
                if name.casefold() in taken:
                    new_name = _dedupe_name(name, taken)
                    ds.name = new_name
                    db.session.commit()
                    renamed.append({'from': name, 'to': new_name})
                    name = new_name
                taken.add(name.casefold())
                sid = entry_source.get(entry)
                if isinstance(sid, int):
                    id_map[sid] = ds.id
                restored += 1
            except _MasterExtractionLimitError:
                raise
            except Exception as exc:
                logger.exception('full restore: entry %r skipped', entry)
                skipped.append({'entry': entry, 'reason': _friendly(exc)})
            finally:
                if tmp:
                    try:
                        os.remove(tmp)
                    except OSError:
                        pass
            if progress:
                progress(i + 1, total, entry)

        runs_restored, run_ids = _restore_runs(z, entry_infos, id_map, budget)
        loras_restored, loras_skipped = _restore_loras(
            user_id, z, manifest, id_map, run_ids, entry_infos, budget)
        _pin_loras_here(id_map.values(), run_ids)
        studio_restored, studio_skipped = _restore_studio(
            user_id, z, id_map, run_ids, entry_infos, budget)
    # Same-machine safety net: the app already back-fills a v1 baseline when a
    # dataset is OPENED and on-disk training evidence (local checkpoints / deployed
    # LoRAs) exists but nothing is registered. Do it now, per restored dataset, so
    # a restore lands under "Trained" WITHOUT the user having to open each one.
    # No-op where a carried run already registered the dataset (that history wins).
    runs_resynced = _resync_training_state(user_id, id_map.values())
    logger.info('full backup restored: %d dataset(s), %d skipped, %d run(s) '
                '(%d resynced), %d LoRA (%d skipped), %d Studio picture(s) '
                '(%d skipped), config=%s', restored,
                len(skipped), runs_restored, runs_resynced, loras_restored,
                len(loras_skipped), studio_restored, len(studio_skipped), config_restored)
    return {
        'ok': True,
        'datasets_total': total,
        'restored': restored,
        'skipped': skipped,
        'renamed': renamed,
        'config_restored': config_restored,
        'runs_restored': runs_restored,
        'runs_resynced': runs_resynced,
        'loras_restored': loras_restored,
        'loras_skipped': loras_skipped,
        'studio_restored': studio_restored,
        'studio_skipped': studio_skipped,
        'ids': id_map,
    }


# The model families a restored dataset could carry on-disk training evidence for.
_RESYNC_FAMILIES = ('zimage', 'sdxl', 'krea', 'flux', 'flux2klein')


def _resync_training_state(user_id, new_ids) -> int:
    """For each restored dataset, register a v1 baseline in any family that has
    on-disk training evidence (local checkpoints or deployed LoRA) but no record
    yet — mirroring the app's open-a-dataset retrofit. Best-effort and idempotent:
    ensure_baseline no-ops when a record already exists, so carried run history is
    never overwritten. Returns how many baselines were newly created."""
    ids = [i for i in set(new_ids or []) if i is not None]
    if not ids:
        return 0
    from . import checkpoint_registry as reg
    from . import lora_training as lt
    created = 0
    for ds_id in ids:
        for fam in _RESYNC_FAMILIES:
            try:
                if reg.latest_record(ds_id, fam) is not None:
                    continue
                evidence = False
                try:
                    evidence = bool(lt.list_checkpoints(user_id, ds_id, family=fam))
                except Exception:
                    evidence = False
                if not evidence:
                    try:
                        evidence = bool(lt.deployed_lora_paths(user_id, ds_id, family=fam))
                    except Exception:
                        evidence = False
                if not evidence:
                    continue
                reg.ensure_baseline(user_id, ds_id, fam, True)
                if reg.latest_record(ds_id, fam) is not None:
                    created += 1
            except Exception:
                logger.exception('full restore: resync of dataset #%s (%s) failed',
                                 ds_id, fam)
    return created


def _restore_runs(z, entry_infos, id_map, budget):
    """Recreate TrainingRunRecord rows for every restored dataset, remapped to the
    new dataset ids. An install that has no run yet keeps the runs' own ids, because
    the name of each imported LoRA carries its run's (``_rl12``); elsewhere they are
    new autoincrement rows, so nothing collides with the destination's own runs.
    cloud_run_id is dropped (see _RUN_FIELDS). The LATEST record of each (dataset,
    family) is re-fingerprinted against the freshly imported dataset so the Runs hub
    reads "no change since" rather than spurious churn from the source's now-defunct
    image ids. Returns (the count restored, {source run id: restored run id})."""
    if _RUNS_NAME not in entry_infos or not id_map:
        return 0, {}
    try:
        runs = json.loads(_read_master_entry_bounded(
            z, entry_infos[_RUNS_NAME], maximum=_MAX_MASTER_RUNS_BYTES,
            budget=budget).decode('utf-8'))
    except _MasterExtractionLimitError:
        raise
    except (ValueError, UnicodeError, KeyError):
        return 0, {}
    if not isinstance(runs, list):
        return 0, {}
    from datetime import datetime
    from ..models import TrainingRunRecord
    from . import checkpoint_registry as reg
    runs = [r for r in runs if isinstance(r, dict)]
    source_ids = [r.get('id') for r in runs]   # absent from an older archive
    keep_ids = (all(type(i) is int and i > 0 for i in source_ids)
                and len(set(source_ids)) == len(source_ids)
                and TrainingRunRecord.query.first() is None)
    created = []                          # (archived run, its record)
    touched = {}                          # (new_ds_id, family) -> record with max version
    for r in runs:
        src_id = r.get('dataset_id')
        new_id = id_map.get(src_id)
        family = r.get('family')
        fingerprint = r.get('fingerprint')
        if new_id is None or not family or not fingerprint:
            continue
        created_at = None
        if isinstance(r.get('created_at'), str):
            try:
                created_at = datetime.fromisoformat(r['created_at'])
            except ValueError:
                created_at = None
        version = r.get('version')
        if isinstance(version, bool) or not isinstance(version, int) or version < 1:
            version = 1
        rec = TrainingRunRecord(
            id=r['id'] if keep_ids else None,
            dataset_id=new_id, family=str(family)[:16],
            source=str(r.get('source') or 'local')[:8], cloud_run_id=None,
            base_model=str(r.get('base_model') or '')[:255],
            variant=(str(r['variant'])[:32] if r.get('variant') else None),
            masked=bool(r.get('masked', True)),
            steps=(r.get('steps') if isinstance(r.get('steps'), int) else None),
            fingerprint=str(fingerprint)[:16],
            manifest=(r.get('manifest') if isinstance(r.get('manifest'), str) else None),
            settings=(r.get('settings') if isinstance(r.get('settings'), str) else None),
            snapshot=run_snapshot.portable(r.get('snapshot')),
            note=(r.get('note') if isinstance(r.get('note'), str) else None),
            version=version)
        if created_at is not None:
            rec.created_at = created_at
        db.session.add(rec)
        created.append((r, rec))
        key = (new_id, rec.family)
        if key not in touched or version >= touched[key].version:
            touched[key] = rec
    db.session.flush()
    run_ids = {r['id']: rec.id for r, rec in created if type(r.get('id')) is int}
    for r, rec in created:                # which run continued which
        parent = run_ids.get(r.get('parent_record_id'))
        if parent is not None:
            rec.parent_record_id = parent
            rec.resumed_from = r.get('resumed_from') if type(r.get('resumed_from')) is int else None
            rec.lineage_origin = str(r['lineage_origin'])[:16] if r.get('lineage_origin') else None
    db.session.commit()
    # Re-fingerprint the newest record of each restored (dataset, family) against
    # the imported dataset's CURRENT state — its image ids are freshly allocated,
    # so the source fingerprint would otherwise read as "changed".
    from ..models import FaceDataset
    for (new_id, family), rec in touched.items():
        try:
            manifest = reg.dataset_manifest(new_id)
            ds = db.session.get(FaceDataset, new_id)
            trig = getattr(ds, 'trigger_word', '') if ds else ''
            kind = getattr(ds, 'kind', '') if ds else ''
            rec.fingerprint = reg.fingerprint_of(manifest, trig, kind)
            rec.manifest = json.dumps(manifest)
        except Exception:
            logger.exception('full restore: re-fingerprint of run (ds #%s, %s) failed',
                             new_id, family)
    db.session.commit()
    return len(created), run_ids


def _restore_loras(user_id, z, manifest, id_map, run_ids, entry_infos, budget):
    """Copy the backup's trained .safetensors back into each restored dataset's
    ComfyUI loras folder. Non-destructive: an already-present file is left alone.
    A name that carries its run's id takes the one that run has here.
    A file whose ComfyUI family folder can't be resolved (ComfyUI unconfigured on
    this machine) is reported skipped — never fatal, and never affecting the run's
    restored "Trained" status. Returns (restored_count, skipped:[{name,reason}])."""
    from . import lora_training as lt
    entries = manifest.get('loras') if isinstance(manifest, dict) else None
    if not isinstance(entries, list) or not id_map:
        return 0, []
    restored = 0
    skipped = []
    for item in entries:
        if not isinstance(item, dict):
            continue
        src_id = item.get('source_id')
        family = item.get('family')
        name = item.get('name')
        entry = item.get('entry')
        new_id = id_map.get(src_id) if isinstance(src_id, int) else None
        expected_entry = (f'{_LORAS_PREFIX}{src_id}/{family}/{name}'
                          if isinstance(src_id, int) and isinstance(family, str)
                          and isinstance(name, str) else None)
        info = entry_infos.get(entry) if isinstance(entry, str) else None
        if (new_id is None or not family or not name or info is None
                or entry != expected_entry
                or not _MASTER_LORA_ENTRY_RE.fullmatch(entry)
                or not _LORA_NAME_RE.fullmatch(str(name))):
            if name:
                skipped.append({'name': str(name),
                                'reason': 'its dataset was not restored'})
            continue
        try:
            dest_dir = lt.lora_deploy_dir(user_id, new_id, family=str(family))
        except Exception:
            skipped.append({'name': str(name),
                            'reason': 'ComfyUI not configured on this machine'})
            continue
        dest = os.path.join(dest_dir, lt.lora_name_here(os.path.basename(str(name)), run_ids))
        if os.path.isfile(dest):
            skipped.append({'name': str(name), 'reason': 'already present'})
            continue
        try:
            ensure_free_space([(dest_dir, info.file_size)], 'restore this LoRA')
        except DiskSpaceError as exc:
            skipped.append({'name': str(name), 'reason': str(exc)})
            continue
        tmp = dest + '.part'
        try:
            os.makedirs(dest_dir, exist_ok=True)
            with z.open(info) as src, open(tmp, 'wb') as out:
                _copy_master_entry_bounded(
                    src, out, entry=entry, maximum=info.file_size,
                    budget=budget)
            os.replace(tmp, dest)
            restored += 1
        except _MasterExtractionLimitError:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise
        except Exception as exc:
            logger.exception('full restore: LoRA %r could not be placed', name)
            skipped.append({'name': str(name), 'reason': _friendly(exc)})
            try:
                os.remove(tmp)
            except OSError:
                pass
    return restored, skipped


def _pin_loras_here(dataset_ids, run_ids):
    """The best settings a dataset pins name its LoRAs: under the names they have here."""
    from ..models import FaceDataset
    from . import lora_training as lt
    for dataset_id in dataset_ids:
        ds = db.session.get(FaceDataset, dataset_id)
        if ds is not None and ds.best_settings:
            ds.best_settings = lt.loras_named_here(ds.best_settings, run_ids)
    db.session.commit()


def _restore_studio(user_id, z, id_map, run_ids, entry_infos, budget):
    """Put the Test Studio pictures back under each restored dataset, then the presets.
    A package that fails is reported, never fatal. Returns (pictures restored,
    skipped:[{name,reason}])."""
    ids = {'datasets': id_map, 'runs': run_ids, 'pictures': {}}
    restored = 0
    skipped = []
    for entry in sorted(name for name in entry_infos if _MASTER_STUDIO_ENTRY_RE.fullmatch(name)):
        new_id = id_map.get(int(entry[len(_STUDIO_PREFIX):-len('.zip')]))
        if new_id is None:
            skipped.append({'name': entry, 'reason': 'its dataset was not restored'})
            continue
        tmp = None
        try:
            tmp = _new_temp()
            with z.open(entry_infos[entry]) as src, open(tmp, 'wb') as dst:
                _copy_master_entry_bounded(src, dst, entry=entry,
                                           maximum=entry_infos[entry].file_size, budget=budget)
            pictures = studio_backup.restore_package(tmp, new_id, run_ids)
            ids['pictures'].update(pictures)
            restored += len(pictures)
        except _MasterExtractionLimitError:
            raise
        except Exception as exc:
            logger.exception('full restore: entry %r skipped', entry)
            skipped.append({'name': entry, 'reason': _friendly(exc)})
        finally:
            if tmp:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
    if _PRESETS_NAME in entry_infos:
        try:
            studio_backup.restore_presets(user_id, json.loads(_read_master_entry_bounded(
                z, entry_infos[_PRESETS_NAME], maximum=_MAX_MASTER_CONFIG_BYTES, budget=budget)), ids)
        except _MasterExtractionLimitError:
            raise
        except Exception as exc:
            logger.exception('full restore: presets skipped')
            skipped.append({'name': _PRESETS_NAME, 'reason': _friendly(exc)})
    return restored, skipped


# ---------------------------------------------------------------------------
# Open the backups folder in the host file explorer
# ---------------------------------------------------------------------------

def open_backups_folder() -> str:
    path = str(cfg.backups_dir())
    if os.name == 'nt':
        os.startfile(path)                                   # noqa: S606 (local app)
    elif sys.platform == 'darwin':
        subprocess.Popen(['open', path])
    else:
        subprocess.Popen(['xdg-open', path])
    logger.info('opened backups folder: %s', path)
    return path


def resolve_backup_file(name: str) -> Optional[str]:
    """Absolute path of a produced archive, or None. ``name`` must be a plain
    basename inside the backups dir (no separators/traversal) that actually exists."""
    if not name or os.path.basename(name) != name or not name.endswith('.zip'):
        return None
    path = cfg.backups_dir() / name
    return str(path) if path.is_file() else None


# ---------------------------------------------------------------------------
# Misc
# ---------------------------------------------------------------------------

def _app_version() -> str:
    try:
        from ..version import APP_VERSION
        return APP_VERSION
    except Exception:
        return ''


def _friendly(exc: Exception) -> str:
    msg = str(exc).strip()
    return cfg_redact(msg) if msg else exc.__class__.__name__


def cfg_redact(msg: str) -> str:
    """Keep any surfaced reason paste-safe (a dataset error could cite a path)."""
    try:
        from ..utils.redact import redact_user_paths
        return redact_user_paths(msg)[:300]
    except Exception:
        return msg[:300]


# ---------------------------------------------------------------------------
# Background-job wrappers (poll shape mirrors setup_installer)
# ---------------------------------------------------------------------------

_lock = threading.Lock()
_runs = {'backup': None, 'restore': None}


def _new_state() -> dict:
    return {'state': 'running', 'done': 0, 'total': 0, 'current': None,
            'result': None, 'error': None, 'started_at': int(time.time())}


def _set_progress(kind: str, done: int, total: int, current) -> None:
    st = _runs.get(kind)
    if st is None:
        return
    st['done'], st['total'], st['current'] = done, total, current


def status(kind: str) -> dict:
    with _lock:
        st = _runs.get(kind)
        if st is None:
            return {'state': 'idle'}
        return copy.deepcopy(st)


def start_backup(app, user_id, *, include_loras: bool = False,
                 include_studio: bool = False) -> None:
    with _lock:
        st = _runs.get('backup')
        if st and st['state'] == 'running':
            raise AlreadyRunning('a backup is already running')
        _runs['backup'] = _new_state()
    threading.Thread(target=_run_backup, args=(app, user_id, include_loras, include_studio),
                     daemon=True, name='full-backup').start()


def _run_backup(app, user_id, include_loras: bool = False, include_studio: bool = False) -> None:
    with app.app_context():
        try:
            name = f'lds-full-backup-{time.strftime("%Y%m%d-%H%M%S")}.zip'
            out = str(cfg.backups_dir() / name)
            result = build_full_backup(
                user_id, out, include_loras=include_loras, include_studio=include_studio,
                progress=lambda d, t, c: _set_progress('backup', d, t, c))
            with _lock:
                _runs['backup'].update(state='done', result=result,
                                       done=result['datasets_total'],
                                       total=result['datasets_total'])
        except Exception as exc:
            logger.exception('full backup job failed')
            with _lock:
                if _runs.get('backup'):
                    _runs['backup'].update(state='error', error=_friendly(exc))


def start_restore(app, user_id, master_path) -> None:
    with _lock:
        st = _runs.get('restore')
        if st and st['state'] == 'running':
            raise AlreadyRunning('a restore is already running')
        _runs['restore'] = _new_state()
    threading.Thread(target=_run_restore, args=(app, user_id, master_path),
                     daemon=True, name='full-restore').start()


def _run_restore(app, user_id, master_path) -> None:
    with app.app_context():
        try:
            result = restore_full_backup(
                user_id, master_path,
                progress=lambda d, t, c: _set_progress('restore', d, t, c))
            with _lock:
                _runs['restore'].update(state='done', result=result,
                                        done=result['datasets_total'],
                                        total=result['datasets_total'])
        except Exception as exc:
            logger.exception('full restore job failed')
            with _lock:
                if _runs.get('restore'):
                    _runs['restore'].update(state='error', error=_friendly(exc))
        finally:
            _discard_master(master_path)


def _discard_master(master) -> None:
    """Delete a restore's archive: a path is removed, while an uploaded archive
    handed over as an open temporary file disappears when it is closed."""
    try:
        if isinstance(master, (str, os.PathLike)):
            os.remove(master)
        else:
            master.close()
    except OSError:
        pass
