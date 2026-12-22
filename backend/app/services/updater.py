"""In-app self-update, for both install shapes:

* A GIT checkout: report how many commits behind origin the tree is,
  `git pull --ff-only`, then relaunch the server.
* A packaged install (the Windows release ZIP — no `.git`): compare the latest
  GitHub release tag to the local version, then, on apply, download that
  release's ZIP asset and swap the app's files in place (backing up the old
  ones, rolling back on any mid-way failure), then relaunch. `apply_zip_update`
  preserves everything a ZIP archive never carries anyway — `data/`,
  `config.json`, `.env`, `.venv`, `.python` — so user state and the live runtime
  survive the swap. See `_PROTECTED_TOP_LEVEL`.

Dependency installation is deliberately deferred to restart.  Desktop installs
use the detached helper; the Docker supervisor reruns its boot-time dependency
check after exit code 75.  Running pip inside the live Flask process can corrupt
locked packages on Windows.

`git` must be on PATH for the checkout path; if it isn't we say so rather than
fail cryptically (a clone user has git by definition, so this only bites an
unusual setup).
"""
from __future__ import annotations
from ..timeout_settings import network_timeout, processing_timeout

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from ..config import REPO_ROOT, get as _cfg_get
from ..usage_statistics import (defer_operation, finish_operation, operation_context,
                                operation_ticket, reason_code)
from .install_usage import error_cause, log_cause

_GIT_TIMEOUT = 120

# The Docker image is immutable application code: changing files below /app from
# the web UI would be lost at the next container recreation (and most of those
# files are intentionally root-owned anyway).  Keep the rebuild recipe in one
# place so the API and both frontend update surfaces expose the exact same two
# commands, in order.
DOCKER_RUNTIME = 'docker-gpu'
DOCKER_UPDATE_INSTRUCTIONS = (
    'git pull',
    'docker compose -f docker-compose.gpu.yml up -d --build',
)


def is_docker_runtime() -> bool:
    """All Docker lanes run immutable application code, including API-only."""
    return os.environ.get('LDS_RUNTIME', '').strip().lower() in {
        'docker', 'docker-external-comfy', DOCKER_RUNTIME,
    }


def docker_update_payload() -> dict:
    """Structured manual-update contract shared by check/apply endpoints."""
    runtime = os.environ.get('LDS_RUNTIME', '').strip().lower()
    instructions = list(DOCKER_UPDATE_INSTRUCTIONS)
    if runtime == 'docker':
        instructions[1] = 'docker compose up -d --build'
    elif runtime == 'docker-external-comfy':
        instructions[1] = ('docker compose -f docker-compose.yml '
                           '-f docker-compose.external-comfy.yml '
                           '-f .docker-compose.external-comfy.override.yml up -d --build')
    return {
        'install_mode': 'docker',
        'can_apply': False,
        'manual': True,
        'instructions': instructions,
    }


# A Pinokio install (start.js sets LDS_RUNTIME) is a perfectly ordinary git
# checkout — the tree updates the same way — but the RESTART is not ours to do.
# `schedule_restart` relaunches through a detached helper in its own console:
# under Pinokio the daemon shell would see the server exit and mark the app
# stopped, while an untracked server kept the port. Pressing Start then boots a
# SECOND server on the next free port, against the same data folder. So the
# pull is handed back to Pinokio, whose Update tab runs the same
# `git pull --ff-only` and whose Start owns the process.
PINOKIO_RUNTIME = 'pinokio'
PINOKIO_UPDATE_INSTRUCTIONS = (
    'Stop the app in Pinokio',
    'Click the Update tab',
    'Click Start',
)


def is_pinokio_runtime() -> bool:
    """Whether this process was launched by the Pinokio launcher (start.js)."""
    return os.environ.get('LDS_RUNTIME', '').strip().lower() == PINOKIO_RUNTIME


def pinokio_update_payload() -> dict:
    """Structured manual-update contract shared by check/apply endpoints.

    Same shape as :func:`docker_update_payload`, so the frontend has one
    contract for "this install updates elsewhere" rather than two. Unlike
    Docker, this payload is merged ON TOP of the real git status: how many
    commits behind the tree is stays true and useful — only the button goes."""
    return {
        'install_mode': 'pinokio',
        'can_apply': False,
        'manual': True,
        'instructions': list(PINOKIO_UPDATE_INSTRUCTIONS),
    }

# Top-level entries the ZIP update must NEVER overwrite or delete: user state and
# the live runtime. A real release ZIP contains none of these (it ships only the
# app source + built frontend + launcher), so this guard is defense in depth — it
# also protects a user who unpacked the archive on top of an existing install.
_PROTECTED_TOP_LEVEL = frozenset({
    'data', 'config.json', '.env', '.venv', 'venv', '.python', '.git',
})


def is_git_checkout(root=None) -> bool:
    return (root or REPO_ROOT).joinpath('.git').exists()


def _git(root, *args, timeout=_GIT_TIMEOUT):
    """Run a git subcommand in `root`. Returns the CompletedProcess (never raises on
    non-zero — callers inspect returncode)."""
    git = shutil.which('git')
    if not git:
        raise FileNotFoundError('git')
    return subprocess.run([git, '-C', str(root), *args],
                          capture_output=True, text=True, timeout=processing_timeout(timeout))


def current_sha(root=None):
    """Short SHA of the local checkout — local-only (no fetch), None outside a
    git checkout or when git is unavailable. Lets the passive update check show
    the current build without touching the network."""
    root = root or REPO_ROOT
    if not is_git_checkout(root):
        return None
    try:
        return (_git(root, 'rev-parse', '--short', 'HEAD').stdout or '').strip() or None
    except (FileNotFoundError, subprocess.SubprocessError):
        return None


# Written by the Patreon channel (services/patreon_core.py) when it fast-forwards
# this checkout to a verified Patreon release. While HEAD contains that commit
# and the public branch does not, the checkout is AHEAD of the public branch:
# neither the public status nor the history resync may treat it as behind.
PATREON_MARKER_REF = 'refs/lds/patreon/installed'
PATREON_CHANNEL_REASON = ('This installation follows the Patreon update channel. Install its updates '
                          'from Settings › Maintenance; public changes arrive with the next Patreon release.')


# A ZIP or Docker installation has no Git history to carry the channel, so its
# data folder does: services/patreon_core.py writes this marker before a
# Patreon archive replaces the code, and the Docker host updater writes it in
# the lane's data folder (this process reads it as its own data folder). While
# it exists the public ZIP update refuses unless explicitly forced: a newer
# public release would replace the Patreon version and remove its changes.
PATREON_CHANNEL_FILE = 'patreon-channel.json'
PATREON_CHANNEL_FORMAT = 'lds-patreon-channel/1'
PATREON_RELEASE_REASON = ('This installation runs a Patreon release of LDS. A public release would replace it '
                          'and remove the Patreon changes, so it is not installed. Install updates from the '
                          'Patreon channel in Settings › Maintenance, or choose to install the public release '
                          'anyway.')
# APP_VERSION's scheme (backend/app/version.py).
_DATE_VERSION = re.compile(r'\d{4}\.\d{2}\.\d{2}(?:\.\d+)?\Z')


def version_newer(candidate, installed) -> bool:
    """Whether ``candidate`` is newer than ``installed``. YYYY.MM.DD[.N]
    compares as numbers: 2026.10.11.10 is newer than 2026.10.11.9, which a
    string comparison denies, and a date with .N is newer than the date alone.
    Anything else keeps the historical plain string comparison."""
    if not isinstance(candidate, str) or not isinstance(installed, str):
        return False
    if _DATE_VERSION.fullmatch(candidate) and _DATE_VERSION.fullmatch(installed):
        return tuple(map(int, candidate.split('.'))) > tuple(map(int, installed.split('.')))
    return candidate > installed


def version_key(value):
    """Sort key of a YYYY.MM.DD[.N] version, numeric like :func:`version_newer`."""
    return tuple(map(int, value.split('.')))


def _patreon_channel_path(data=None) -> Path:
    from ..config import data_dir
    return Path(data or data_dir()) / PATREON_CHANNEL_FILE


def patreon_channel(data=None):
    """``{'version', 'commit'}`` of the Patreon release recorded in the data
    folder, or None. Fails closed: a marker that exists but cannot be read
    still counts (with unknown values), so damage never unlocks a public update."""
    try:
        raw = _patreon_channel_path(data).read_bytes()
    except FileNotFoundError:
        return None
    except OSError:
        return {'version': None, 'commit': None}
    try:
        value = json.loads(raw)
        version, commit = value['version'], value['commit']
        if (value.get('format') != PATREON_CHANNEL_FORMAT or not _DATE_VERSION.fullmatch(version)
                or not re.fullmatch(r'[0-9a-f]{40}', commit)):
            raise ValueError
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return {'version': None, 'commit': None}
    return {'version': version, 'commit': commit}


def _replace_file(path, data: bytes) -> None:
    """Complete file or none: temporary file, fsync, rename in the same folder."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix='.' + path.name + '-', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def write_patreon_channel(version, commit, data=None):
    """Record a Patreon release; returns the previous marker bytes (or None)
    for :func:`restore_patreon_channel`."""
    path = _patreon_channel_path(data)
    try:
        previous = path.read_bytes()
    except FileNotFoundError:
        previous = None
    record = {'format': PATREON_CHANNEL_FORMAT, 'version': version, 'commit': commit}
    _replace_file(path, json.dumps(record, indent=2).encode('utf-8') + b'\n')
    return previous


def restore_patreon_channel(previous, data=None) -> None:
    """Put back the marker :func:`write_patreon_channel` replaced; None removes it."""
    path = _patreon_channel_path(data)
    if previous is None:
        path.unlink(missing_ok=True)
    else:
        _replace_file(path, previous)


def _is_ancestor(root, ancestor, descendant) -> bool:
    try:
        return _git(root, 'merge-base', '--is-ancestor', ancestor, descendant).returncode == 0
    except (FileNotFoundError, subprocess.SubprocessError):
        return False


def patreon_marker(root=None):
    """Full SHA of the last Patreon release fast-forwarded here, or None."""
    try:
        out = _git(root or REPO_ROOT, 'rev-parse', '--verify', '--quiet', PATREON_MARKER_REF + '^{commit}')
    except (FileNotFoundError, subprocess.SubprocessError):
        return None
    sha = (out.stdout or '').strip()
    return sha if out.returncode == 0 and re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', sha) else None


def on_patreon_channel(root=None, branch=None) -> bool:
    """True while HEAD carries a Patreon release that origin/<branch> lacks.

    Fails closed: an unreadable remote branch counts as "lacks", so a missing
    or broken upstream can never unlock a reset onto the public history."""
    root = root or REPO_ROOT
    marker = patreon_marker(root)
    if not marker or not _is_ancestor(root, marker, 'HEAD'):
        return False
    if branch is None:
        try:
            branch = (_git(root, 'rev-parse', '--abbrev-ref', 'HEAD').stdout or '').strip() or 'main'
        except (FileNotFoundError, subprocess.SubprocessError):
            return True
    return not _is_ancestor(root, marker, f'origin/{branch}')


def git_update_status(root=None) -> dict | None:
    """`git fetch` + how many commits behind the upstream branch we are. None when this
    isn't a git checkout (caller then uses the release-tag check). Network/git failures
    degrade to a reason string, never an exception."""
    root = root or REPO_ROOT
    from ..version import APP_VERSION
    if not is_git_checkout(root):
        return None
    base = {'ok': True, 'is_git': True, 'current': APP_VERSION, 'update_available': False}
    try:
        branch = (_git(root, 'rev-parse', '--abbrev-ref', 'HEAD').stdout or '').strip() or 'main'
        fetch = _git(root, 'fetch', '--quiet', 'origin', branch)
        if fetch.returncode != 0:
            base['reason'] = 'git fetch failed (offline, or no access to the remote).'
            return base
        if on_patreon_channel(root, branch):
            # Ahead on the Patreon channel: public commits are not an update
            # for this checkout (they diverge from it), and offering them would
            # lead to the history resync below. services/patreon_core reports
            # the channel's own releases.
            base.update(branch=branch, channel='patreon', behind=0,
                        current_sha=(_git(root, 'rev-parse', '--short', 'HEAD').stdout or '').strip())
            return base
        behind = (_git(root, 'rev-list', '--count', f'HEAD..origin/{branch}').stdout or '0').strip()
        base['branch'] = branch
        base['current_sha'] = (_git(root, 'rev-parse', '--short', 'HEAD').stdout or '').strip()
        base['remote_sha'] = (_git(root, 'rev-parse', '--short', f'origin/{branch}').stdout or '').strip()
        try:
            n = int(behind)
        except ValueError:
            n = 0
        # After an upstream history rewrite every remote commit looks new, so the
        # raw count would tell someone who is perfectly up to date that they are
        # hundreds of commits behind. Re-measure in content terms when HEAD is no
        # longer an ancestor of the remote branch; equal content then reads as 0.
        if n and not _is_ancestor_of_remote(root, branch):
            by_tree = _remote_position_by_tree(root, branch)
            if by_tree is not None:
                n = by_tree
                base['history_rewritten'] = True
        base['behind'] = n
        base['update_available'] = n > 0
        # Links so the user can read WHAT the pending update contains before
        # pulling: a compare view of exactly the incoming commits when behind,
        # else the branch history. Short SHAs work fine in GitHub URLs.
        repo = _cfg_get('updates.repo') or 'perfectgf/lora-dataset-studio'
        base['repo'] = repo
        base['commits_url'] = f'https://github.com/{repo}/commits/{branch}'
        if n > 0 and base['current_sha'] and base['remote_sha']:
            base['compare_url'] = (f'https://github.com/{repo}/compare/'
                                   f"{base['current_sha']}...{base['remote_sha']}")
    except FileNotFoundError:
        base['git_missing'] = True
        base['reason'] = 'git is not installed / not on PATH — install Git to enable in-app updates.'
    except subprocess.SubprocessError:
        base['reason'] = 'git command timed out.'
    return base


_RESYNC_SCAN_COMMITS = '800'


def _remote_position_by_tree(root, branch):
    """How far behind we are measured in CONTENT, not in commit identity: the index
    of HEAD's tree object in the remote history (0 = our content is the remote tip).
    None when our content isn't on the remote at all.

    Needed because commit SHAs stop being comparable after an upstream history
    rewrite — every remote commit then looks new, so `HEAD..origin/branch` reports
    the whole history as pending even for someone who was perfectly up to date. The
    tree object survives a rewrite untouched, so it still answers the real question:
    which remote commit has exactly the files we have?"""
    try:
        head_tree = (_git(root, 'rev-parse', 'HEAD^{tree}').stdout or '').strip()
        if not head_tree:
            return None
        out = _git(root, 'rev-list', f'origin/{branch}',
                   '--format=%T', '--max-count', _RESYNC_SCAN_COMMITS)
        # `--format=%T` emits "commit <sha>" / "<tree>" line pairs, newest first.
        trees = [ln.strip() for ln in (out.stdout or '').splitlines()
                 if ln and not ln.startswith('commit ')]
        return trees.index(head_tree) if head_tree in trees else None
    except (FileNotFoundError, subprocess.SubprocessError, ValueError):
        return None


def _is_ancestor_of_remote(root, branch) -> bool:
    """True in the ordinary case: our HEAD is reachable from the remote branch, so a
    fast-forward is possible. False after an upstream rewrite, or on real divergence."""
    try:
        return _git(root, 'merge-base', '--is-ancestor', 'HEAD',
                    f'origin/{branch}').returncode == 0
    except (FileNotFoundError, subprocess.SubprocessError):
        return False


def _resync_rewritten_history(root, branch):
    """Recover from an upstream history REWRITE (a rebase or filter-branch on the
    remote), which otherwise breaks in-app updates PERMANENTLY: the rewrite gave
    every commit a new SHA, so no local commit is an ancestor of the remote branch
    and `git pull --ff-only` can never fast-forward again. Nothing is wrong with
    the user's checkout, but it can never update again without manual git surgery.

    The hard part is telling that apart from "the user has local commits", because
    counting commits cannot: after a rewrite the ENTIRE history looks local-only.
    The TREE can. If HEAD's tree object appears anywhere in the remote history, the
    user's exact content already exists upstream, so resetting onto the remote loses
    nothing — it only relabels which commits produced that content.

    Two refusals, both deliberate: any uncommitted change to a TRACKED file, or a
    HEAD tree absent from the remote (genuine local work). We would rather leave the
    update failing with an explanation than destroy something to make it succeed.
    Untracked files are never touched by reset --hard, so they don't block it.

    A third refusal protects the Patreon channel: a checkout ahead on it is
    never moved back to the public branch, even when one public commit happens
    to share HEAD's tree (the public tip may no longer contain that content).

    Returns the new HEAD sha on success, None when it isn't provably safe."""
    try:
        if on_patreon_channel(root, branch):
            return None
        dirty = (_git(root, 'status', '--porcelain', '--untracked-files=no').stdout or '').strip()
        if dirty:
            return None
        if _remote_position_by_tree(root, branch) is None:
            return None
        reset = _git(root, 'reset', '--hard', f'origin/{branch}')
        if reset.returncode != 0:
            return None
        return (_git(root, 'rev-parse', 'HEAD').stdout or '').strip() or None
    except (FileNotFoundError, subprocess.SubprocessError):
        return None


def apply_update(root=None) -> dict:
    """`git pull --ff-only` and report whether requirements changed.

    This function never invokes pip: the route passes ``deps_changed`` to
    :func:`schedule_restart`, whose detached helper installs requirements only
    after this process has exited and released imported package files.

    Here and in the ZIP path, a failure's `cause` is its closed name for the opt-in
    statistics (usage_statistics.ERROR_REASONS); `reason` is the text people read.
    """
    root = root or REPO_ROOT
    if not is_git_checkout(root):
        from ..config import get as cfg_get
        repo = cfg_get('updates.repo') or 'perfectgf/lora-dataset-studio'
        return {'ok': False, 'manual': True,
                'reason': 'This is a packaged build (no git checkout) — download the latest '
                          'release and replace the folder.',
                'url': f'https://github.com/{repo}/releases'}
    try:
        branch = (_git(root, 'rev-parse', '--abbrev-ref', 'HEAD').stdout or '').strip() or 'main'
        if on_patreon_channel(root, branch):
            return {'ok': False, 'channel': 'patreon', 'reason': PATREON_CHANNEL_REASON}
        before = (_git(root, 'rev-parse', 'HEAD').stdout or '').strip()
        pull = _git(root, 'pull', '--ff-only', 'origin', branch)
    except FileNotFoundError:
        return {'ok': False, 'cause': 'git_missing', 'reason': 'git is not installed / not on PATH.'}
    except subprocess.SubprocessError:
        return {'ok': False, 'cause': 'network_unavailable', 'reason': 'git pull timed out.'}
    log = ((pull.stdout or '') + (pull.stderr or '')).strip()
    if pull.returncode != 0:
        # A fast-forward is impossible. The usual cause is local edits, but it is
        # ALSO what an upstream history rewrite looks like, and then the update is
        # stuck forever through no fault of the user. Recover when — and only when —
        # we can prove nothing would be lost.
        rebuilt = _resync_rewritten_history(root, branch)
        if rebuilt:
            after = rebuilt
            log = (log + '\n' + f'Upstream history was rewritten — resynced to origin/{branch}.').strip()
        else:
            # Never tell anyone to "re-clone": by default their datasets, database
            # and config.json (API keys) live INSIDE this folder, ignored by git —
            # deleting it to start over destroys all of it. Point at the recovery
            # that keeps them instead, and name what is actually in the way.
            cause = log_cause([log])
            return {'ok': False, 'cause': 'local_changes' if cause == 'unknown' else cause,
                    'reason': "Couldn't fast-forward: you have local changes, or this "
                              'checkout has diverged from the project history. Your '
                              'datasets, database and settings are NOT in git and are '
                              'never touched by the fix below — but do NOT delete this '
                              'folder, they live in it. Commit or discard your changes, '
                              'then run in this folder: '
                              f'git fetch origin && git reset --hard origin/{branch}',
                    'log': log[-1500:]}
    else:
        after = None
    after = after or (_git(root, 'rev-parse', 'HEAD').stdout or '').strip()
    changed = bool(before) and before != after
    deps_changed = False
    if changed:
        names = (_git(root, 'diff', '--name-only', before, after).stdout or '')
        deps_changed = any('requirements' in n for n in names.splitlines())
    return {'ok': True, 'changed': changed, 'from': before[:8], 'to': after[:8],
            'deps_changed': deps_changed, 'log': log[-1500:]}


# --- Release-ZIP update path (packaged install, no .git) ----------------------

def latest_release(repo=None, timeout=6) -> dict:
    """The repo's latest GitHub release as {version, tag, zip_url, html_url}, or
    {'reason': ...} when the public feed can't be read (offline, rate-limited, no
    release yet). No auth — the release feed of a public repo is world-readable;
    a 403 (rate limit) or network error degrades to a reason, never an exception.
    `version` is the tag with a leading v/V stripped so it compares to APP_VERSION.
    `zip_url` is the .zip asset's download URL (the '*-windows.zip' one wins if
    several exist), or None when the release published no ZIP asset."""
    import requests
    repo = repo or _cfg_get('updates.repo') or 'perfectgf/lora-dataset-studio'
    try:
        r = requests.get(f'https://api.github.com/repos/{repo}/releases/latest',
                         timeout=network_timeout(timeout), headers={'Accept': 'application/vnd.github+json'})
    except requests.RequestException:
        return {'reason': 'offline or GitHub unreachable', 'cause': 'network_unavailable'}
    if r.status_code != 200:
        return {'reason': f'release feed answered {r.status_code} (no public release yet?)',
                'cause': 'download_refused'}
    j = r.json()
    tag = (j.get('tag_name') or '').strip()
    zip_url, zip_size = None, 0
    for asset in (j.get('assets') or []):
        name = (asset.get('name') or '').lower()
        url = asset.get('browser_download_url')
        if name.endswith('.zip') and url:
            zip_url, zip_size = url, int(asset.get('size') or 0)
            if 'windows' in name:      # the supported bundle — prefer it, keep looking otherwise
                break
    return {'version': tag.lstrip('vV').strip() or None, 'tag': tag or None,
            'zip_url': zip_url, 'zip_size': zip_size, 'html_url': j.get('html_url')}


def _staged_app_root(extract_dir) -> Path:
    """Locate the app root inside an extracted release. Compress-Archive wraps
    everything in a single top-level folder (`LoRA-Dataset-Studio.../`), so the
    real tree is usually one level down; tolerate an unwrapped archive too. The
    app root is whichever directory directly contains `backend/`."""
    extract_dir = Path(extract_dir)
    if (extract_dir / 'backend').is_dir():
        return extract_dir
    subdirs = [p for p in extract_dir.iterdir() if p.is_dir()]
    for d in subdirs:
        if (d / 'backend').is_dir():
            return d
    return subdirs[0] if len(subdirs) == 1 else extract_dir


def plan_update_items(staged_root) -> list[str]:
    """Top-level paths (relative to the app root) the release will replace,
    derived from what the ZIP actually contains — so it adapts if a release adds
    or drops a file. `frontend` is narrowed to `frontend/dist` (never clobber a
    dev-style frontend/src, even though a ZIP install has none). Protected
    user-state / runtime entries are skipped (see `_PROTECTED_TOP_LEVEL`)."""
    staged_root = Path(staged_root)
    items = []
    for name in sorted(p.name for p in staged_root.iterdir()):
        if name in _PROTECTED_TOP_LEVEL:
            continue
        if name == 'frontend':
            if (staged_root / 'frontend' / 'dist').exists():
                items.append('frontend/dist')
            continue
        items.append(name)
    return items


def _requirements_changed(staged_root, root) -> bool:
    """Whether the staged backend/requirements.txt differs from the live one, so
    the caller can ask the restart helper to re-run pip. Any read error errs
    towards True (re-install rather than skip a needed dependency)."""
    staged = Path(staged_root) / 'backend' / 'requirements.txt'
    live = Path(root) / 'backend' / 'requirements.txt'
    try:
        a = staged.read_bytes() if staged.exists() else b''
        b = live.read_bytes() if live.exists() else b''
        return a != b
    except OSError:
        return True


def apply_release_files(staged_root, repo_root, backup_root) -> list[str]:
    """Replace the app's files with the staged release, transactionally.

    For each top-level item (see :func:`plan_update_items`): move the current
    version into `backup_root`, then move the staged version into place. On any
    failure the completed moves are rolled back in reverse and the exception is
    re-raised, leaving the install byte-for-byte as it was. Moves are atomic
    renames on the same volume, so each switch is near-instant and there is no
    partially-copied tree to reason about. Never touches user state / the runtime
    (`_PROTECTED_TOP_LEVEL`). Returns the list of replaced relative paths."""
    staged_root, repo_root, backup_root = Path(staged_root), Path(repo_root), Path(backup_root)
    if backup_root.exists():
        shutil.rmtree(backup_root)
    backup_root.mkdir(parents=True, exist_ok=True)
    done = []                                   # [(rel, had_original)] already switched
    try:
        for rel in plan_update_items(staged_root):
            src = staged_root / rel
            if not src.exists():
                continue
            dst = repo_root / rel
            bak = backup_root / rel
            bak.parent.mkdir(parents=True, exist_ok=True)
            had = dst.exists()
            if had:
                shutil.move(str(dst), str(bak))     # current -> backup
            try:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dst))     # new -> live
            except Exception:
                if had and bak.exists():            # restore just-backed-up item, then unwind the rest
                    shutil.move(str(bak), str(dst))
                raise
            done.append((rel, had))
        return [rel for rel, _ in done]
    except Exception:
        for rel, had in reversed(done):
            dst = repo_root / rel
            bak = backup_root / rel
            try:
                if dst.exists():
                    shutil.rmtree(dst) if dst.is_dir() else dst.unlink()
            except OSError:
                pass
            if had and bak.exists():
                try:
                    shutil.move(str(bak), str(dst))
                except OSError:
                    pass
        raise


def _staged_versions(app_root):
    """``(build_info.json version, APP_VERSION)`` of an extracted release;
    None for whichever cannot be read."""
    try:
        info = json.loads((Path(app_root) / 'build_info.json').read_text(encoding='utf-8'))
        built = info.get('version') if isinstance(info, dict) else None
    except (OSError, ValueError):
        built = None
    try:
        text = (Path(app_root) / 'backend' / 'app' / 'version.py').read_text(encoding='utf-8')
        found = re.search(r"^APP_VERSION = '([^']+)'", text, re.MULTILINE)
        declared = found[1] if found else None
    except (OSError, ValueError):
        declared = None
    return built, declared


def apply_zip_update(root=None, *, release=None, on_progress=None, download=None,
                     before_install=None, expected_version=None) -> dict:
    """Release-ZIP update for a NON-git install: resolve the latest release,
    download its ZIP asset, extract it, and swap the app's files in place
    (backing up the old ones; rolling back on failure). Restart is scheduled by
    the caller. Returns a dict shaped like :func:`apply_update`
    ({ok, changed, from, to, deps_changed, ...}) so the route treats both paths
    the same. `deps_changed` lets the caller defer pip to the restart helper.

    `release` skips the network resolve when the caller already fetched it (the
    async worker does, to size the progress bar). `on_progress(phase, done, total)`
    is called through the phases ('downloading' with byte counts, then
    'extracting', 'installing') so the UI can show a real progress bar — a release
    ZIP is tens of MB, far slower than a git pull.

    `download(dest, on_bytes)` replaces the public asset download (the Patreon
    channel streams a granted, TUF-verified archive instead). `before_install()`
    runs after the archive is extracted and checked, right before the first file
    moves; an exception there aborts with nothing replaced. `expected_version`
    (the signed version of a verified archive) must be what the archive itself
    declares, in build_info.json and APP_VERSION, or nothing is replaced."""
    root = Path(root or REPO_ROOT)
    from ..version import APP_VERSION
    from ..config import data_dir
    rel = release or latest_release()
    if rel.get('reason'):
        return {'ok': False, 'cause': rel.get('cause', 'unknown'), 'reason': rel['reason']}
    latest = rel.get('version')
    if not latest:
        return {'ok': False, 'reason': 'the latest release has no version tag to update to.'}
    if not version_newer(latest, APP_VERSION):    # YYYY.MM.DD[.N], compared as numbers
        return {'ok': True, 'changed': False, 'from': APP_VERSION, 'to': latest}
    if not rel.get('zip_url') and download is None:
        repo = _cfg_get('updates.repo') or 'perfectgf/lora-dataset-studio'
        return {'ok': False, 'manual': True,
                'reason': 'the latest release published no downloadable ZIP asset.',
                'url': rel.get('html_url') or f'https://github.com/{repo}/releases'}

    def _emit(phase, done=0, total=0):
        if on_progress:
            try:
                on_progress(phase, done, total)
            except Exception:               # progress is cosmetic — never let it break the update
                pass

    # Everything transient lives under data/ (writable, protected from the swap,
    # same volume as the app -> atomic renames). Wiped and recreated each run.
    work = data_dir() / '_update'
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)
    zip_path, staging, backup = work / 'release.zip', work / 'staging', work / 'backup'

    def on_bytes(done, total):
        _emit('downloading', done, total or rel.get('zip_size') or 0)

    try:
        if download is not None:
            download(zip_path, on_bytes)
        else:
            _download_file(rel['zip_url'], zip_path, on_progress=on_bytes)
    except Exception as exc:
        return {'ok': False, 'cause': error_cause(exc), 'reason': f'download failed: {exc}'}
    _emit('extracting')
    import zipfile
    try:
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(staging)
    except (zipfile.BadZipFile, OSError) as exc:
        return {'ok': False, 'cause': error_cause(exc),
                'reason': f'the downloaded release is not a readable ZIP: {exc}'}

    app_root = _staged_app_root(staging)
    if not (app_root / 'backend' / 'app').is_dir() or not (app_root / 'backend' / 'run.py').exists():
        return {'ok': False, 'cause': 'check_failed',
                'reason': 'the release archive is missing backend/ — refusing to swap.'}
    if expected_version is not None and _staged_versions(app_root) != (expected_version, expected_version):
        return {'ok': False, 'cause': 'check_failed',
                'reason': f'the release archive does not contain the signed version {expected_version} '
                          '(build_info.json and APP_VERSION must both name it). Nothing was changed.'}
    deps_changed = _requirements_changed(app_root, root)
    if before_install is not None:
        try:
            before_install()
        except Exception as exc:
            return {'ok': False, 'cause': error_cause(exc),
                    'reason': str(exc) or 'the update could not start installing.'}

    # Move out of any directory being replaced before the swap: after an in-app
    # restart the process CWD is backend/, and Windows refuses to move the CWD or
    # a directory in use as CWD. Pinning CWD to the app root sidesteps that.
    try:
        os.chdir(str(root))
    except OSError:
        pass
    _emit('installing')
    try:
        apply_release_files(app_root, root, backup)
    except Exception as exc:
        return {'ok': False, 'cause': error_cause(exc),
                'reason': f'installing the new files failed and was rolled back: {exc}',
                'backup': str(backup)}
    return {'ok': True, 'changed': True, 'from': APP_VERSION, 'to': latest,
            'deps_changed': deps_changed, 'backup': str(backup)}


def _download_file(url, dest, timeout=300, on_progress=None) -> None:
    """Stream a URL to `dest` (chunked so a large ZIP never loads fully into RAM).
    `on_progress(downloaded, total)` fires per chunk; total is the Content-Length
    when the server sends one, else 0 (unknown — the UI shows an indeterminate bar)."""
    import requests
    with requests.get(url, stream=True, timeout=network_timeout(timeout)) as r:
        r.raise_for_status()
        total = int(r.headers.get('Content-Length') or 0)
        downloaded = 0
        with open(dest, 'wb') as fh:
            for chunk in r.iter_content(chunk_size=1 << 16):
                if not chunk:
                    continue
                fh.write(chunk)
                downloaded += len(chunk)
                if on_progress:
                    on_progress(downloaded, total)


# --- Async release update with progress (the UI polls /api/update/progress) ---

# Restart and ZIP update are mutually exclusive lifecycle transitions.  One
# re-entrant lock backs both historical names so callers can atomically reserve
# either transition without a check-then-act window between separate locks.
_lifecycle_lock = threading.RLock()
_zip_lock = _lifecycle_lock
_zip_state: dict = {'phase': 'idle'}
_ACTIVE_PHASES = ('downloading', 'extracting', 'installing', 'restarting')


def zip_update_progress() -> dict:
    """A snapshot of the running (or last) release update for the progress poll."""
    with _zip_lock:
        return dict(_zip_state)


def zip_update_in_progress() -> bool:
    """True until an async ZIP update has either completed or failed.

    ``restarting`` is deliberately active too: the worker has already swapped
    the files at that point and a second worker must not start in the short
    response-flush window before the process exits.
    """
    with _zip_lock:
        return _zip_state.get('phase') in _ACTIVE_PHASES


def start_zip_update(root=None, *, force_public=False) -> dict:
    """Kick off the release-ZIP update on a background thread and return
    immediately so the download doesn't block the request. The trivial outcomes
    (already up to date, no ZIP asset, feed unreachable) are decided synchronously
    and returned inline — no thread, the button handles them like the git path.
    A real update returns {ok, async:True, from, to, total}; the client then polls
    :func:`zip_update_progress`. On success the worker schedules the restart.

    An installation on the Patreon channel (:func:`patreon_channel`) refuses
    unless ``force_public``; a forced public release then removes the marker
    once its files are in place."""
    root = Path(root or REPO_ROOT)
    from ..version import APP_VERSION
    on_patreon = patreon_channel() is not None
    if on_patreon and not force_public:
        return {'ok': False, 'channel': 'patreon', 'can_force': True, 'reason': PATREON_RELEASE_REASON}
    rel = latest_release()
    if rel.get('reason'):
        return {'ok': False, 'cause': rel.get('cause', 'unknown'), 'reason': rel['reason']}
    latest = rel.get('version')
    if not latest:
        return {'ok': False, 'reason': 'the latest release has no version tag to update to.'}
    if not version_newer(latest, APP_VERSION):
        return {'ok': True, 'changed': False, 'from': APP_VERSION, 'to': latest}
    if not rel.get('zip_url'):
        repo = _cfg_get('updates.repo') or 'perfectgf/lora-dataset-studio'
        return {'ok': False, 'manual': True,
                'reason': 'the latest release published no downloadable ZIP asset.',
                'url': rel.get('html_url') or f'https://github.com/{repo}/releases'}
    with _zip_lock:
        if _restart_scheduled:
            return {'ok': False, 'restarting': True,
                    'reason': 'A server restart is already scheduled; try again after it returns.'}
        if _zip_state.get('phase') in _ACTIVE_PHASES:
            return {'ok': True, 'async': True, **{k: _zip_state.get(k) for k in ('from', 'to', 'total')}}
        _zip_state.clear()
        _zip_state.update(phase='downloading', downloaded=0,
                          total=rel.get('zip_size') or 0,
                          **{'from': APP_VERSION, 'to': latest})
    try:
        threading.Thread(target=_run_zip_update, args=(root, rel),
                         kwargs={'leave_patreon': on_patreon, 'usage': operation_ticket()},
                         daemon=True).start()
    except Exception as exc:
        # Reserving the lifecycle happens before starting the worker so two
        # requests cannot launch competing swaps.  If the runtime cannot start
        # the thread, release that reservation immediately and report the real
        # pre-install failure instead of leaving the UI stuck on downloading.
        reason = f'The update worker could not start: {exc}'
        with _zip_lock:
            _zip_state.update(phase='error', error=reason, changed=False,
                              restart_required=False, rolled_back=False)
        return {'ok': False, 'async': False, 'reason': reason,
                'from': APP_VERSION, 'to': latest,
                'total': rel.get('zip_size') or 0}
    return {'ok': True, 'async': True, 'from': APP_VERSION, 'to': latest,
            'total': rel.get('zip_size') or 0}


def start_verified_zip_update(root, rel, *, download, reserve, channel=None, expected_version=None) -> dict:
    """Async ZIP update whose bytes come from `download` (the Patreon channel).

    Same progress state, file swap, backup and restart as the public ZIP path.
    `reserve()` runs in the worker right before the swap and must return the
    idle gate it froze (plugins/restart.py); the worker keeps that gate until
    the process exits, or releases it when nothing was installed. `channel`
    (``{'version', 'commit'}``) is recorded as the Patreon channel marker right
    before the first file moves, and put back as it was if nothing installs.
    `expected_version`: see :func:`apply_zip_update`."""
    root = Path(root or REPO_ROOT)
    from ..version import APP_VERSION
    with _zip_lock:
        if _restart_scheduled:
            return {'ok': False, 'restarting': True,
                    'reason': 'A server restart is already scheduled; try again after it returns.'}
        if _zip_state.get('phase') in _ACTIVE_PHASES:
            return {'ok': False, 'cause': 'work_in_progress',
                    'reason': 'Another update is already in progress.'}
        _zip_state.clear()
        _zip_state.update(phase='downloading', downloaded=0, total=rel.get('zip_size') or 0,
                          **{'from': APP_VERSION, 'to': rel['version']})
    try:
        threading.Thread(target=_run_zip_update, args=(root, rel),
                         kwargs={'download': download, 'reserve': reserve, 'channel': channel,
                                 'expected_version': expected_version,
                                 'usage': operation_ticket()},
                         daemon=True).start()
    except Exception as exc:
        reason = f'The update worker could not start: {exc}'
        with _zip_lock:
            _zip_state.update(phase='error', error=reason, changed=False,
                              restart_required=False, rolled_back=False)
        return {'ok': False, 'async': False, 'reason': reason}
    return {'ok': True, 'async': True, 'from': APP_VERSION, 'to': rel['version'],
            'total': rel.get('zip_size') or 0}


def _run_zip_update(root, rel, *, download=None, reserve=None, channel=None,
                    leave_patreon=False, expected_version=None, usage=None) -> None:
    """Worker body: run the update, mirror its phase into `_zip_state`, and on
    success schedule the restart. Apply failures land as phase ``error`` after
    their rollback; a later restart-scheduling failure instead records that the
    new files are installed and still require a manual restart.

    `channel`: Patreon marker written before the first file moves, as the Git
    channel moves its ref before HEAD, and restored when nothing installed.
    `leave_patreon`: a forced public release removes the marker once installed.
    Both fail closed: a marker that cannot be restored or removed stays.
    `usage`: the request's opt-in statistics ticket. A success is reported by the next
    start, which runs the new files; a failure, by its closed cause, here."""
    def cb(phase, done=0, total=0):
        with _zip_lock:
            _zip_state['phase'] = phase
            if total:
                _zip_state['total'] = total
            if done:
                _zip_state['downloaded'] = done
    held, previous = [], []

    def before_install():
        if reserve is not None:
            held.append(reserve())
        if channel is not None:
            try:
                previous.append(write_patreon_channel(channel['version'], channel['commit']))
            except OSError:
                raise RuntimeError('The Patreon channel could not be recorded in the data folder. '
                                   'Nothing was changed.') from None

    hook = before_install if reserve is not None or channel is not None else None
    res = apply_zip_update(root, release=rel, on_progress=cb, download=download, before_install=hook,
                           expected_version=expected_version)
    installed = bool(res.get('ok') and res.get('changed'))
    try:
        if previous and not installed:
            restore_patreon_channel(previous[0])
        elif installed and leave_patreon:
            restore_patreon_channel(None)
    except OSError:
        pass
    gate = held[0] if held else None
    if gate is not None and not installed:
        gate.release()  # Same thread as reserve(): nothing was installed.
        gate = None
    if installed:
        defer_operation(usage, 'update')
    elif not res.get('ok'):
        cause = res.get('cause', 'unknown')
        with _zip_lock:
            phase = _zip_state.get('phase')
        finish_operation(usage, 'settings', 'update', 'failed', reason_code(cause), cause,
                         context=operation_context(execution='local'),
                         stage=phase if phase in ('downloading', 'installing') else 'preparation')
    with _zip_lock:
        if res.get('ok') and res.get('changed'):
            _zip_state.update(phase='restarting', deps_changed=bool(res.get('deps_changed')))
        elif res.get('ok'):
            _zip_state.update(phase='done', changed=False)
        else:
            _zip_state.update(phase='error', error=res.get('reason'), rolled_back=True)
    if res.get('ok') and res.get('changed'):
        try:
            schedule_restart(install_requirements=bool(res.get('deps_changed')))
        except Exception as exc:
            # The file swap succeeded; calling this a rollback would be both
            # inaccurate and dangerous because the process is now running old
            # imports over new files.  Make the lifecycle inactive so a manual
            # restart can be retried, while telling the UI that the installed
            # update still requires that restart.
            reason = (
                'The update was installed, but the automatic restart could not '
                f'be scheduled: {exc}. Restart the app manually.'
            )
            with _zip_lock:
                _zip_state.update(phase='error', error=reason, changed=True,
                                  restart_required=True, rolled_back=False)
        if gate is not None:
            # New files are in place under old imports: admit no new work
            # until this process exits (the restart, or a manual one).
            gate.finished.wait()


def _dependency_install_command(root=None, executable=None) -> list[str]:
    """Command embedded in the detached helper (kept separate for unit tests)."""
    root = root or REPO_ROOT
    executable = executable or sys.executable
    return [executable, '-m', 'pip', 'install', '-q', '-r',
            str(root / 'backend' / 'requirements.txt')]


def _restart_helper_code(py, run_py, workdir, port, *, install_requirements=False,
                         root=None):
    root = root or REPO_ROOT
    dependency_command = (_dependency_install_command(root, py)
                          if install_requirements else None)
    return (
        'import os,socket,time,subprocess\n'
        f'port={port!r}\n'
        f'dependency_command={dependency_command!r}\n'
        f'repo_root={str(root)!r}\n'
        'for _ in range(120):\n'
        '    s=socket.socket(socket.AF_INET,socket.SOCK_STREAM)\n'
        '    try:\n'
        '        s.bind(("127.0.0.1",int(port))); s.close(); break\n'
        '    except OSError:\n'
        '        s.close(); time.sleep(0.5)\n'
        # Package files are now unlocked because the old Flask process is gone.
        'if dependency_command:\n'
        '    try:\n'
        '        subprocess.run(dependency_command, cwd=repo_root, check=False, timeout=900)\n'
        '    except Exception as exc:\n'
        '        print(f"[LDS] dependency update failed: {exc}", flush=True)\n'
        # New visible console for the relaunched server: the helper itself is
        # DETACHED, so a default spawn would leave the server console-less and
        # the old launcher window frozen on stale output.
        'flags=0x00000010 if os.name=="nt" else 0\n'
        f'subprocess.Popen([{py!r},{run_py!r}], cwd={workdir!r}, creationflags=flags)\n'
    )


_restart_lock = _lifecycle_lock
_restart_scheduled = False


class UpdateInProgressError(RuntimeError):
    """A manual restart was refused because a ZIP file swap owns the lifecycle."""

    def __init__(self, phase):
        self.phase = phase
        super().__init__(f'An update is already {phase or "in progress"}.')


def schedule_restart(delay: float = 1.2, *, install_requirements: bool = False,
                     block_during_update: bool = False,
                     environment_updates: dict[str, str] | None = None) -> bool:
    """Schedule exactly one relaunch, after allowing the HTTP response to flush.

    Under the Docker supervisor, exit 75 and let the launcher be the sole owner
    of the new process.  Desktop installs use a DETACHED helper that waits for
    our port to free, avoiding the Windows ``address already in use`` race.  The
    helper inherits the bind/token environment and optionally installs changed
    requirements only after the old process has released imported files.
    Returns ``False`` when another caller already scheduled the process-lifetime
    restart.
    """
    global _restart_scheduled
    # Multiple tabs (or an update and a manual restart landing together) must
    # never schedule competing helpers/exits.  The flag intentionally remains
    # set: a successful restart terminates this process, so there is no valid
    # reason to schedule another one in the same process lifetime.
    with _restart_lock:
        phase = _zip_state.get('phase')
        if block_during_update and phase in _ACTIVE_PHASES:
            raise UpdateInProgressError(phase)
        if _restart_scheduled:
            return False
        if environment_updates:
            os.environ.update({str(key): str(value)
                               for key, value in environment_updates.items()})
        _restart_scheduled = True

    def _start_thread(target):
        global _restart_scheduled
        try:
            threading.Thread(target=target, daemon=True).start()
        except Exception:
            # Thread creation itself failed, so no restart is pending and a
            # later request is allowed to retry.
            with _restart_lock:
                _restart_scheduled = False
            raise

    if os.environ.get('LDS_RESTART_MODE', '').strip().lower() == 'supervisor':
        def _exit_for_supervisor():
            import time
            time.sleep(delay)
            # EX_TEMPFAIL is reserved here as the launcher's explicit restart
            # signal.  The supervisor owns the only relaunch; spawning a helper
            # as well would create two backends racing for the same port.
            os._exit(75)

        _start_thread(_exit_for_supervisor)
        return True

    py = sys.executable
    run_py = os.path.abspath(sys.argv[0])
    workdir = os.path.dirname(run_py) or None
    # Wait on the port we actually serve on: LDS_PORT wins, else the configured
    # server.port — NOT a hardcoded 5000. On a machine where 5000 belongs to
    # another app, the helper stalled its whole 60 s retry budget against a
    # port that would never free before relaunching (observed live 2026-07-12).
    port = int(os.environ.get('LDS_PORT') or _cfg_get('server.port') or 5000)
    helper = _restart_helper_code(py, run_py, workdir, port,
                                  install_requirements=install_requirements)

    def _spawn_then_exit():
        import time
        time.sleep(delay)
        flags = 0
        if os.name == 'nt':
            flags = subprocess.CREATE_NEW_PROCESS_GROUP | 0x00000008  # DETACHED_PROCESS
        try:
            subprocess.Popen([py, '-c', helper], cwd=workdir, env=dict(os.environ),
                             creationflags=flags, close_fds=True)
        finally:
            os._exit(0)

    _start_thread(_spawn_then_exit)
    return True
