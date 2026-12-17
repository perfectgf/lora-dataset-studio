"""Opt-in replacement for a usable local variant that the standard installer must preserve.

Only plugin-owned, pinned assets inside the configured local models directory
qualify. The caller resolves the asset again immediately before activation.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
import tempfile
from urllib.request import urlopen
import uuid

from lds_sdk import config, models, setup


def base_directory():
    root = setup.resolve_install_folder(config.get('comfyui.base_dir') or '')
    return Path(root['resolved']).resolve() if root.get('valid') else None


def local_file(base, path):
    return bool(base and path and path.is_file() and not path.is_symlink()
                and path.absolute() == path.resolve() and path.resolve().is_relative_to(base / 'models'))


def variant(path, size):
    """The host would keep this structurally readable file, but the selected revision needs another size."""
    try:
        if not path or not path.is_file() or path.stat().st_size == size:
            return False
        verdict = models.validate_model_file(str(path))
        return not verdict.get('blocking') and verdict.get('verdict') != 'missing'
    except OSError:
        return False


def _fingerprint(path):
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns


def _fetch(path, *, url, size, sha, log):
    digest = hashlib.sha256()
    total = 0
    milestone = 0
    with urlopen(url, timeout=90) as response, path.open('wb') as out:
        while chunk := response.read(1024 * 1024):
            total += len(chunk)
            if total > size:
                raise ValueError('The replacement is too large. Your file was kept.')
            out.write(chunk)
            digest.update(chunk)
            if total * 10 // size > milestone:
                milestone = total * 10 // size
                log(f'Downloading the replacement · {milestone * 10}%')
        out.flush()
        os.fsync(out.fileno())
    if total != size or digest.hexdigest() != sha:
        raise ValueError('The replacement did not match the published file. Your file was kept.')


def _keep(path, backup):
    # A hard link on the same volume also preserves very large variants on a nearly full disk.
    try:
        os.link(path, backup)
    except OSError:
        copy = backup.open('xb')
        try:
            with copy, path.open('rb') as current:
                shutil.copyfileobj(current, copy, length=1024 * 1024)
                copy.flush()
                os.fsync(copy.fileno())
        except OSError:
            backup.unlink(missing_ok=True)
            raise


def replace(log, *, resolve, url, size, sha, verify):
    """Download beside the destination and preserve a separate copy before atomic activation."""
    base = base_directory()
    path = resolve()
    if not local_file(base, path) or not variant(path, size):
        raise ValueError('This local variant changed or is no longer available. Recheck preparation.')
    original = _fingerprint(path)
    backups = base / 'lds-model-backups'
    if backups.resolve() != backups or backups.is_symlink():
        raise ValueError('Choose a local folder for ComfyUI. Your file was kept.')
    if shutil.disk_usage(path.parent).free < size:
        raise ValueError('Free space on the models drive before repairing. Your file was kept.')
    with tempfile.TemporaryDirectory(dir=path.parent, prefix='.lds-repair-') as scratch:
        temp = Path(scratch) / 'verified.part'
        _fetch(temp, url=url, size=size, sha=sha, log=log)
        if base_directory() != base or resolve() != path \
                or not local_file(base, path) or _fingerprint(path) != original:
            raise ValueError('The file or folder changed. Recheck before repairing.')
        backups.mkdir(exist_ok=True)
        backup = backups / (path.name + '.' + uuid.uuid4().hex + '.bak')
        _keep(path, backup)
        if _fingerprint(path) != original or backup.stat().st_size != original[2] \
                or base_directory() != base:
            raise ValueError('The local copy changed. Check the backup and recheck preparation.')
        installed = _fingerprint(temp)
        os.replace(temp, path)
        try:
            if not verify():
                raise ValueError('The replacement was not recognized. Recheck the selected model.')
        except Exception:
            # Never overwrite a second change made after our replacement.
            if _fingerprint(path) == installed:
                os.replace(backup, path)
                log('Restored the original file.')
            raise
        log('The previous file is in ComfyUI/lds-model-backups/' + backup.name)
    return 0
