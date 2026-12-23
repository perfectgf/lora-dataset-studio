"""LDS Cloud's link between this computer and the machine it rented, while the machine runs.

A background thread of the local LDS. Every few seconds it collects the Civitai links waiting on
the machine and answers each one with Civitai's description of the file and a temporary download
link, both read here with the Civitai key. Cloud settings copy keys separately. Every minute it
merges what was installed on the machine into the cloud profile. Every half hour, when the work
changed, it saves everything the person made there on this computer (``courier``, or a full backup
when the machine runs an older LDS). Stop and Destroy save first, and finish at the next start when
LDS closes meanwhile.
Once per new machine, after Ready, it prepares the machine from the profile (``profile.plan``,
several steps at once: ``preparation``) and shows its progress on the LDS Cloud page. The larger part
of the saved work goes on coming back while the person already works.
"""
import contextlib
import logging
import os
import secrets
import threading
import time
import urllib.parse

from ... import config as cfg
from .. import civitai_link, hf_link
from . import channel, courier, machine, preparation, profile, settings, vast, vault

log = logging.getLogger(__name__)

TICK = 5                  # seconds between two looks at the links waiting on the machine
IDLE = 20                 # no machine, or it does not answer yet
INSTANCE_EVERY = 60       # vast.ai is asked about the machine at most once a minute
CAPTURE_EVERY = 60
BACKUP_EVERY = 30 * 60
LOOK_AGAIN = 60           # the page asks for a save when the person opens the list of their saved work
PREPARE_RETRY = 60        # after the machine stopped answering during its preparation
SETUP_RETRY_AFTER = 60    # a Setup item that failed during the preparation is tried once more
POLL = 3                  # while something runs on the machine
STEP_TIMEOUT = 3 * 3600
RESTART_TIMEOUT = 300
HOLD_SECONDS = 15 * 60    # the machine holds its automatic ComfyUI restarts this long after each renewal
HOLD_EVERY = 5 * 60       # and the preparation renews that hold this often while it runs
KEEP_BACKUPS = 2
LEAVING = ('stop', 'destroy')       # never both at once
RESUME_WITHIN = 24 * 3600           # an interrupted Stop or Destroy older than this is asked again
RESUME_UNSAVED_WITHIN = 10 * 60     # and sooner when it erases the machine without saving it
RESUME_PATIENCE = 10 * 60           # after LDS opens, a machine that does not answer yet is not a failed save
WAIT = 'Wait for your previous work to be restored before saving this machine.'
RETURN_FAILED = ('Your saved work is not on this machine, so LDS does not replace it with what is there: {} '
                 'Try again on the LDS Cloud page. Save any new work manually from the machine before destroying '
                 'it without saving.')
RESTORE_PAUSED = ('LDS could not confirm a complete restore. Your previous backup is protected. '
                  'Save any new work manually from the machine before destroying it without saving.')

_RUN = secrets.token_hex(8)          # tells a Stop or Destroy of this run of LDS from one an earlier run left
_opened = time.time()
_state_lock = threading.Lock()
_state = {'prepare': None, 'return': None, 'backup': None, 'stop': None, 'destroy': None, 'report': None,
          'datasets': None, 'bring': None}
_cache_lock = threading.Lock()
_cache = {'machine': None, 'link': None, 'until': 0.0}
_backup_lock = threading.Lock()
_running = set()
_last = {'machine': None, 'capture': 0.0, 'backup': 0.0, 'prepare': 0.0, 'return': 0.0, 'hold': 0.0, 'datasets': 0.0}
_wake = threading.Event()
_thread = None
_app = None


class StepError(Exception):
    """A step the machine answered about: reported, and the preparation goes on."""


class BackupError(Exception):
    """A message for the person: the work could not be saved here."""


class Halt(Exception):
    """The preparation stops before its next step. The page says why."""


def folder():
    return cfg.data_dir() / 'lds-cloud'


def _vast_key():
    return (cfg.secret('VAST_API_KEY') or '').strip()


def _civitai_key():
    from ... import setup_installer
    return setup_installer._civitai_key()


# ── what the page reads ─────────────────────────────────────────────────────

def status(machine_id=None):
    """The sync's view for the LDS Cloud page: preparation, Stop and Destroy of this machine, what
    it last said of itself, last backup."""
    with _state_lock:
        out = {name: dict(value) if value else None for name, value in _state.items()}
    for name in ('prepare', 'return', 'stop', 'destroy', 'report', 'datasets'):
        if out[name] and out[name].get('machine') != machine_id:
            out[name] = None
    record = machine.load(folder()) if out['prepare'] is None and machine_id else None
    if record and record.get('id') == machine_id:
        view, steps = {'machine': machine_id, 'active': [], 'notes': [], 'failed': [], 'message': ''}, len(record.get('prepared_steps') or [])
        if record.get('prepared') and record.get('failed_steps'):       # by an earlier run of LDS
            out['prepare'] = {**view, 'state': 'done', 'total': steps, 'done': steps, 'failed': record['failed_steps']}
        elif record.get('prepare') and record.get('ready_at') and not record.get('prepared') and not record.get('restore_failed'):
            out['prepare'] = {**view, 'state': 'running', 'total': 0, 'done': steps, 'opens': False}      # it starts in a moment
    return out


def _set(name, **fields):
    with _state_lock:
        _state[name] = {**(_state.get(name) or {}), **fields}


def reset(name):
    with _state_lock:
        _state[name] = None


def dismiss():
    """The person moved on: forget how the last Stop or Destroy ended, or the one that an earlier
    run of LDS left. One that runs now goes on."""
    if any(busy(name) for name in LEAVING):
        return
    for name in LEAVING:
        reset(name)
    record = machine.load(folder())
    if record is not None:
        machine.unnote(folder(), record.get('id'), 'leaving')


def spawn(name, target, *args, showing=None):
    """Run ``target`` in its own thread unless a job of that name already runs, or the other one of
    Stop and Destroy. ``showing``: what the page reads at once, before the thread starts."""
    with _state_lock:
        if name in _running or (name in LEAVING and _running.intersection(LEAVING)):
            return False
        _running.add(name)
        if showing:
            _state[name] = {**(_state.get(name) or {}), 'state': 'running', 'message': '', **showing}

    def run():
        try:
            with _app.app_context() if _app is not None else contextlib.nullcontext():
                target(*args)
        except Exception:
            log.exception('LDS Cloud %s failed', name)
            if (_state.get(name) or {}).get('state') == 'running':
                _set(name, state='failed', message='LDS could not finish this. Its log says why.')
        finally:
            with _state_lock:
                _running.discard(name)
    threading.Thread(target=run, daemon=True, name='lds-cloud-' + name).start()
    return True


def busy(name):
    with _state_lock:
        return name in _running


# ── the loop ────────────────────────────────────────────────────────────────

def start(app):
    global _thread, _app
    if _thread is not None and _thread.is_alive():
        return
    _app = app
    _thread = threading.Thread(target=_loop, args=(app,), daemon=True, name='lds-cloud-sync')
    _thread.start()


def wake():
    _wake.set()


def save_now():
    """The person looks at what is saved here: save the machine's last work first, unless it was just done."""
    key, record, now = _vast_key(), machine.load(folder()), time.time()
    if (key and record and record.get('id') and not record.get('restore_failed') and opened(record)
            and not any(busy(name) for name in LEAVING) and now - ((status()['backup'] or {}).get('looked') or 0) > LOOK_AGAIN):
        if spawn('backup', periodic_backup, key, record, showing={'done': 0, 'total': 0, 'looked': now}):
            _last['backup'] = now


def opened(record):
    """Whether the person can work on this machine: their saved work is back on it and LDS will not restart
    there any more. What only installs or downloads can still be on its way."""
    return not record.get('prepare') or bool(record.get('prepared') or record.get('opened'))


def send_now():
    """The person chose datasets for the machine."""
    _last['datasets'] = 0.0
    wake()


def _loop(app):
    from . import exchange
    exchange.clean()
    while True:
        try:
            with app.app_context():
                delay = tick()
        except Exception:
            log.exception('LDS Cloud sync failed; it tries again shortly')
            delay = IDLE
        _wake.wait(delay)
        _wake.clear()


def connect(key, record, force=False):
    """A channel to the machine's LDS, or None while it does not answer (vast.ai asked once a minute)."""
    now = time.time()
    with _cache_lock:
        if not force and _cache['machine'] == record['id'] and now < _cache['until']:
            return _cache['link']
    inst = machine.ours(key, record)
    link = None
    if inst is not None and str(inst.get('actual_status') or '').lower() == 'running':
        answers, pem = vast.lds_answers(inst, record.get('pem'))
        first = {}
        if pem and pem != record.get('pem'):
            first['pem'] = pem
        if answers and not record.get('ready_at'):     # from now on, the person's work can be on it
            first['ready_at'] = now
        if first:
            machine.note(folder(), record['id'], **first)
            record.update(first)
        if answers:
            machine.heard(record['id'])
            link = channel.Machine(inst, pem)
    with _cache_lock:
        old = _cache['link']
        if link is not None and old is not None and (old.host, old.port, old.token) == (link.host, link.port, link.token):
            link = old          # keep its session cookie and CSRF token
        _cache.update(machine=record['id'], link=link, until=now + (INSTANCE_EVERY if link else IDLE))
    return link


def _forget_link():
    with _cache_lock:
        _cache.update(link=None, until=0.0)


def tick():
    """One look at the machine. Returns the seconds until the next one."""
    from . import exchange
    key, record = _vast_key(), machine.load(folder())
    if not key or record is None:
        return IDLE
    if record.get('pending'):
        try:
            machine.view(key, folder(), probe=False)
        except vast.VastError:
            return INSTANCE_EVERY
        return IDLE
    now = time.time()
    if _last['machine'] != record['id']:       # a new machine: read it now, first backup in half an hour
        _last.update({'machine': record['id'], 'capture': 0.0, 'backup': now, 'prepare': 0.0, 'return': 0.0, 'datasets': 0.0})
    leaving = any(busy(name) for name in LEAVING)
    try:
        link = connect(key, record)
        if _resume(key, record, link):
            return TICK
        if link is None:
            return IDLE
        resolve_waiting(link)
        resolve_gated(link)
        if now - _last['capture'] >= CAPTURE_EVERY:
            _last['capture'] = now
            capture(link, record)
    except (channel.ChannelError, vast.VastError):
        _forget_link()
        return IDLE
    if record.get('restore_failed'):
        _set('prepare', machine=record['id'], state='paused', message=RESTORE_PAUSED)
        return TICK
    if leaving:
        return TICK
    preparing, back = record.get('prepare') and not record.get('prepared'), record.get('returning') or {}
    if preparing and now - _last['prepare'] >= PREPARE_RETRY:
        _last['prepare'] = now
        spawn('prepare', prepare, key, record)
    if back.get('placed') and not back.get('whole') and now - _last['return'] >= PREPARE_RETRY:
        _last['return'] = now
        spawn('return', bring_rest, key, record)
    if opened(record) and now - _last['backup'] >= BACKUP_EVERY:
        _last['backup'] = now
        spawn('backup', periodic_backup, key, record)
    if now - _last['datasets'] >= PREPARE_RETRY and exchange.due(record):
        _last['datasets'] = now
        spawn('datasets', exchange.send_waiting, key, record)
    return TICK


# ── Civitai links waiting on the machine ────────────────────────────────────

def resolve_waiting(link):
    """Answer each Civitai link waiting on the machine. Returns how many were answered."""
    status_code, data = link.get_json('/api/cloud-machine/resolve-queue')
    jobs = [job for job in (data or {}).get('jobs') or [] if isinstance(job, dict) and job.get('id')] \
        if status_code == 200 and isinstance(data, dict) else []
    if not jobs:
        return 0
    key = _civitai_key()
    for job in jobs:
        try:
            item = civitai_link.read(job.get('link'), key)
            expected = (job.get('expect') or {}).get('sha256')
            if expected and item['sha256'] != expected:
                raise civitai_link.LinkError(civitai_link.FILE_CHANGED)
            got = civitai_link.resolve_download(item['download_url'], key)
            body = {'id': job['id'], 'item': item, 'url': got['url'], 'expires_at': got['expires_at']}
        except civitai_link.LinkError as exc:
            body = {'id': job['id'], 'error': str(exc)}
        link.post_json('/api/cloud-machine/resolve', body)
    return len(jobs)


def _hf_token():
    return (cfg.secret('HF_TOKEN') or cfg.secret('HF_CLOUD_TOKEN') or '').strip()


GATED_REFUSED = 'LDS on your computer passes links only for the gated files LDS itself installs.'


def _setup_gated_urls():
    """The exact URLs the core's Setup asks this computer for (setup_installer._cloud_gated_url):
    each gated download and each companion of one."""
    from ... import setup_installer
    urls = set()
    for spec in setup_installer._MODEL_DOWNLOADS.values():
        for item in (spec, *({**spec, **comp} for comp in spec.get('companions') or ())):
            if item.get('gated') and isinstance(item.get('url'), str):
                urls.add(item['url'])
    return urls


def _gated_allowed(url):
    """Whether this computer answers `url` with its Hugging Face token. Whoever controls the
    machine can queue any URL, and would otherwise get a link to, or the content of, any file the
    token can read, private repositories included. Only what LDS itself asks for passes: the
    listing of a gated training base, a file AI Toolkit reads from one (at any revision), and,
    exactly, a gated download of the core's Setup or one of its companions."""
    from . import hf as cloud_hf
    if hf_link.is_listing(url):
        return '/'.join(urllib.parse.urlsplit(str(url).strip()).path.split('/')[3:5]) in cloud_hf.TRAINING_BASES
    try:
        ref = hf_link.parse(url)
    except hf_link.HfError:
        return False
    wanted = cloud_hf.TRAINING_BASES.get(ref['repo']) or ()
    if any(ref['filename'] == w or (w.endswith('/') and ref['filename'].startswith(w)) for w in wanted):
        return True
    return url in _setup_gated_urls()


def resolve_gated(link):
    """Answer each Hugging Face file waiting on the machine with its temporary link. The files LDS itself
    installs (_gated_allowed) are read here with the token that never leaves this computer; any other one
    without it, so only when it is public: Hugging Face limits the requests of an address, and the machine
    shares its own. Returns how many were answered."""
    status_code, data = link.get_json('/api/cloud-machine/hf-queue')
    if status_code != 200 or not isinstance(data, dict):
        return 0
    jobs = [job for job in data.get('jobs') or [] if isinstance(job, dict) and job.get('id')]
    if not jobs:
        return 0
    token = _hf_token()
    for job in jobs:
        url = job.get('url')
        try:
            if not _gated_allowed(url):
                if hf_link.is_listing(url):
                    raise hf_link.HfError(GATED_REFUSED, 403)
                body = {'id': job['id'], **hf_link.resolve(url, None, public=True)}
            elif hf_link.is_listing(url):      # the commit and files of a gated base, then each file
                body = {'id': job['id'], **hf_link.listing(url, token)}
            else:
                body = {'id': job['id'], **hf_link.resolve(url, token, inline=job.get('inline') is True)}
        except hf_link.HfError as exc:
            body = {'id': job['id'], 'error': str(exc)}
        link.post_json('/api/cloud-machine/hf-resolve', body)
    return len(jobs)


# ── the profile: what the machine has ───────────────────────────────────────

def _machine_report(says, work=None):
    """What the machine says of itself (lds_cloud.work on it), as short lines for the page. An older
    machine says nothing: ``known`` is then False, and its backup carries no Test Studio picture.
    ``whole``: it can hand over everything the person made (``outgoing``), and not_saved is then what
    even that leaves out."""
    known, whole = isinstance(says, dict), isinstance(work, dict) and work.get('version') == 1
    lines = {name: says.get(name) if known else None for name in ('running', 'not_saved', 'problems')}
    if whole:
        lines['not_saved'] = work.get('not_saved')
    return {'known': known, 'whole': whole,
            **{name: [' '.join(line.split())[:160] for line in value if isinstance(line, str)][:10]
               if isinstance(value, list) else [] for name, value in lines.items()}}


def capture(link, record):
    """Merge what was installed on the machine into the profile, and keep what it says of itself
    for the page. Returns its backup fingerprint."""
    status_code, data = link.get_json('/api/cloud-machine/profile')
    if status_code != 200 or not isinstance(data, dict) or not data.get('ok'):
        return None
    _set('report', machine=record['id'], aside=bool((record.get('returning') or {}).get('error')),
         **_machine_report(data.get('machine'), data.get('work')))
    with profile.lock():
        current = profile.load(folder())
        if profile.merge(current, record.get('label') or record['id'], data.get('profile')):
            profile.save(folder(), current)
    _members_back(link, record)
    return data.get('fingerprint')


def _members_back(link, record):
    """Patreon was linked on the machine after its preparation: the members plugins that waited for it are
    installed, as soon as nothing runs there, since they need a restart of LDS."""
    if (record.get('members_waiting') and record.get('prepared')
            and not (status(record['id'])['report'] or {}).get('running') and _members_allowed(link)):
        machine.note(folder(), record['id'], prepared=False, members_waiting=False)
        _last['prepare'] = 0.0


def refresh(key, record):
    """Read the machine again now, for the question Stop or Destroy opens: the last report can be a
    minute old and miss what was just started. A machine that does not answer keeps that report."""
    try:
        link = connect(key, record)
        if link is not None:
            capture(link, record)
    except (channel.ChannelError, vast.VastError):
        pass


# ── the backup: the machine's work, saved here ──────────────────────────────

def _wait(link, path, label, timeout=STEP_TIMEOUT):
    """Poll a background job of the machine ({state, result, error}) until it ends."""
    deadline = time.time() + timeout
    misses = 0
    while time.time() < deadline:
        try:
            status_code, data = link.get_json(path)
            misses = 0
        except channel.ChannelError:
            misses += 1
            if misses > 20:
                raise
            time.sleep(POLL)
            continue
        state = (data or {}).get('state') if status_code == 200 and isinstance(data, dict) else None
        if state == 'done':
            return data.get('result') or {}
        if state in ('error', 'idle'):
            raise StepError((data or {}).get('error') or f'The machine stopped {label}.')
        time.sleep(POLL)
    raise StepError(f'The machine did not finish {label} in time.')


def _prune(directory, keep):
    archives = sorted((p for p in directory.glob('lds-full-backup-*.zip') if p.is_file()),
                      key=lambda p: p.stat().st_mtime, reverse=True)
    kept = [p for p in archives if p.name == keep] + [p for p in archives if p.name != keep][:KEEP_BACKUPS - 1]
    for path in archives:
        if path not in kept:
            try:
                path.unlink()
            except OSError:
                pass
    for part in directory.glob('*.part'):
        try:
            part.unlink()
        except OSError:
            pass


def save_backup(link, record):
    """Save the machine's work on this computer, unless nothing changed since the last time.
    Returns 'saved' or 'unchanged'; raises BackupError with a message for the person."""
    with _backup_lock:          # one at a time: Destroy waits for a periodic one
        from .. import full_backup
        try:
            return _save_backup(link, record)
        except (StepError, channel.ChannelError, BackupError, courier.Failed, full_backup.DiskSpaceError) as exc:
            message = str(exc) or 'The machine stopped answering during the backup.'
            _set('backup', state='failed', message=message)
            raise BackupError(message) from None
        except OSError:
            message = 'LDS could not save the backup on this computer. Check disk space and try again.'
            _set('backup', state='failed', message=message)
            raise BackupError(message) from None


def _checked_backup(path, size, result=None):
    from .. import full_backup
    try:
        if type(size) is not int or path.stat().st_size != size:
            return False
        full_backup.check_cloud_backup(path, result)
    except Exception:  # corrupt, missing or unreadable archives must never authorize destruction
        return False
    return True


def _left_out(result):
    """Why the machine's backup is not complete, with the dataset it could not save and the reason it
    gave: waiting only helps when that dataset is being worked on."""
    skipped = [item for item in (result.get('skipped') if isinstance(result, dict) else None) or []
               if isinstance(item, dict) and item.get('name')]
    if not skipped:
        return 'The machine could not back up all your work. Wait for any active jobs to finish and retry.'
    others = f' and {len(skipped) - 1} more' if len(skipped) > 1 else ''
    reason = str(skipped[0].get('reason') or 'no reason given').rstrip('.')
    return f'The machine could not back up the dataset "{skipped[0]["name"]}"{others}: {reason}.'


def _refuse_to_replace(active, last):
    """A machine that has not got the previous work back yet never replaces the copy kept here."""
    back = active.get('returning') or {}
    if active.get('restore_failed') or active.get('restoring'):
        raise BackupError(RESTORE_PAUSED)
    if back.get('id') and not back.get('placed') and not back.get('error'):
        raise BackupError(WAIT)
    if back.get('id') or not active.get('prepare') or active.get('prepared'):
        return
    steps, save = active.get('prepared_steps') or [], None if back else vault.latest(last)
    if (save and save.get('machine') != active['id']
            or last and last.get('machine') != active['id'] and 'restore:' + str(last.get('name')) not in steps):
        raise BackupError(WAIT)


def _save_work(link, record, active, last):
    """Everything the person made on the machine, file by file, into the vault of this computer: beside
    their earlier work when that one could not come back there."""
    back, started = active.get('returning') or {}, None
    if last and (last.get('machine') == active['id']
                 or 'restore:' + str(last.get('name')) in (active.get('prepared_steps') or [])):
        started = vault.ZIP + str(last.get('name'))      # an older LDS saved this work until now
    elif back.get('placed'):
        started = back['id']
    saved = courier.save(link, machine=record['id'], label=record['label'], started_from=started, aside=bool(back.get('error')),
                         progress=lambda done, total: _set('backup', state='running', message='', done=done, total=total),
                         reconnect=lambda: connect(_vast_key(), record, force=True))
    if saved is None:
        _set('backup', state='done', message='')
        return 'unchanged'
    _forget_backups(vault.prune({back['id']} if back.get('id') and not back.get('whole') else ()))
    _set('backup', state='done', at=saved['at'], message='')
    return 'saved'


def _forget_backups(names):
    """Remove the full backups that two saves replaced, and the older ones kept beside them."""
    paths = {path: path.stat().st_mtime for path in (folder() / profile.BACKUPS).glob('lds-full-backup-*.zip')}
    replaced = [at for path, at in paths.items() if path.name in names]
    for path, at in paths.items():
        if replaced and at <= max(replaced):
            path.unlink(missing_ok=True)
    if names:
        with profile.lock():
            current = profile.load(folder())
            if current['backup'] and current['backup'].get('name') in names:
                current['backup'] = None
                profile.save(folder(), current)


def _save_backup(link, record):
    # Destroy can be requested while a new machine is still preparing. Even a perfectly
    # valid export of that machine could replace the only complete copy of the old one.
    active = machine.load(folder())
    if not active or active.get('id') != record['id'] or active['label'] != record['label']:
        raise BackupError('The machine changed before its backup could start.')
    with profile.lock():
        last = profile.load(folder()).get('backup')
    _refuse_to_replace(active, last)
    fingerprint = capture(link, record)
    if (status(record['id'])['report'] or {}).get('whole'):
        return _save_work(link, record, active, last)
    if (active.get('returning') or {}).get('error'):           # a full backup would replace the one kept here
        raise BackupError(RETURN_FAILED.format(active['returning']['error']))
    directory = folder() / profile.BACKUPS
    # A copy made before this computer asked for the Test Studio pictures is not the machine's work.
    whole = (last or {}).get('studio') or not (status(record['id'])['report'] or {}).get('known')
    if (fingerprint and last and last.get('machine') == record['id'] and last.get('fingerprint') == fingerprint
            and whole and _checked_backup(directory / str(last.get('name')), last.get('bytes'))):
        return 'unchanged'
    _set('backup', state='running', message='', done=0, total=0)
    for _attempt in range(2):
        status_code, data = link.post_json('/api/backup/full/start', {'include_loras': True, 'include_studio': True})
        if status_code == 409 and 'already running' in str((data or {}).get('error') or ''):
            _wait(link, '/api/backup/full/status', 'its backup')     # one the person started there
            continue
        break
    if status_code != 200:
        raise BackupError(str((data or {}).get('error') or 'The machine could not start its backup.'))
    result = _wait(link, '/api/backup/full/status', 'its backup')
    if (not isinstance(result, dict) or result.get('ok') is not True or result.get('skipped') != []
            or type(result.get('datasets_total')) is not int
            or result.get('datasets_backed_up') != result['datasets_total']
            or result.get('loras_included') is not True):
        raise BackupError(_left_out(result))
    name, size = str(result.get('name') or ''), result.get('size_bytes')
    if not name.startswith('lds-full-backup-') or not name.endswith('.zip') or os.path.basename(name) != name:
        raise BackupError('The machine did not name its backup.')
    from .. import full_backup
    full_backup.ensure_free_space([(directory, size if type(size) is int else 0)], "save your machine's work here")
    directory.mkdir(parents=True, exist_ok=True)
    part = directory / (name + '.part')
    try:
        link.download('/api/backup/full/download?name=' + urllib.parse.quote(name), part,
                      progress=lambda done, total: _set('backup', done=done, total=total))
        if not _checked_backup(part, size, result):
            raise BackupError('The backup is incomplete or unreadable. Check the machine and try again.')
        os.replace(part, directory / name)
    finally:
        part.unlink(missing_ok=True)
    with profile.lock():
        current = profile.load(folder())
        current['backup'] = {'name': name, 'bytes': os.path.getsize(directory / name), 'at': time.time(),
                             'fingerprint': fingerprint, 'machine': record['id'], 'label': record.get('label'),
                             'studio': result.get('studio_included') is True}
        profile.save(folder(), current)
    _prune(directory, name)
    try:                    # the machine's disk keeps none of the archives saved here
        link.post_json('/api/cloud-machine/backup/forget', {'name': name})
    except channel.ChannelError:
        pass
    _set('backup', state='done', at=time.time(), message='')
    return 'saved'


def periodic_backup(key, record):
    try:
        link = connect(key, record, force=True)
        if link is not None:
            save_backup(link, record)
        _set('backup', state='done', message='')
    except (BackupError, channel.ChannelError, vast.VastError) as exc:
        _set('backup', state='failed', message=str(exc))


PATREON_LEFT = ('There is no page to remove it: it stays one of the three installations your Patreon '
                'membership can link until a newer link replaces it.')


def unlink_patreon(key, record):
    """Before Destroy, best effort: the machine's LDS unlinks Patreon, which revokes that
    installation's link on the LDS server. Returns what the record keeps for the page."""
    outcome = {'at': time.time()}
    try:
        link = connect(key, record, force=True)
        if link is None:
            return {**outcome, 'state': 'unreachable', 'message': 'The machine did not answer, so LDS could not '
                    'remove its Patreon link. ' + PATREON_LEFT}
        status_code, data = link.get_json('/api/plugins/store/patreon')
        patreon = (data or {}).get('patreon') if isinstance(data, dict) else None
        if status_code == 200 and (data.get('status') == 'not_configured'
                                   or (isinstance(patreon, dict) and patreon.get('linked') is False)):
            return {**outcome, 'state': 'not_linked'}
        status_code, data = link.post_json('/api/plugins/store/patreon/unlink', {})
        if status_code == 200 and isinstance(data, dict) and data.get('status') == 'unlinked':
            return {**outcome, 'state': 'unlinked'}
        return {**outcome, 'state': 'failed', 'message': "LDS could not remove the machine's Patreon link ("
                + _error(data, 'Patreon did not confirm').rstrip('.') + '). ' + PATREON_LEFT}
    except (channel.ChannelError, vast.VastError):
        return {**outcome, 'state': 'unreachable', 'message': 'The machine did not answer, so LDS could not '
                'remove its Patreon link. ' + PATREON_LEFT}


def _leave(action, doing, key, record, save, finish):
    """The common part of Stop and Destroy: save the work here unless the person chose not to, then
    ``finish(inst)``, with vast.ai's answer about the machine or None once it is gone.

    The wish stays in the record until this ends, one way or the other: LDS closed during a long
    backup would otherwise leave the machine billed, and nobody told (_resume)."""
    _set(action, machine=record['id'], state='saving' if save else doing, message='')
    try:
        machine.note(folder(), record['id'],
                     leaving={'action': action, 'save': save, 'at': time.time(), 'run': _RUN})
        inst = machine.ours(key, record)              # a relabelled machine is left alone, its API too
        off = inst is not None and vast.intended(inst) == 'stopped'
        if save and inst is not None and not (off and action == 'stop'):
            link = connect(key, record, force=True)
            if link is None:
                raise BackupError('The machine is not answering, so LDS cannot save your work first. Try again '
                                  f'in a moment, or {action} it without saving.')
            save_backup(link, record)
            _last['backup'] = time.time()             # no periodic one on a machine that is going away
            inst = machine.ours(key, record)
        _set(action, state=doing)
        finish(inst)
        _forget_link()
        _set(action, state='done')
    except (BackupError, channel.ChannelError) as exc:
        _set(action, state='save_failed', message=str(exc))
    except vast.VastError as exc:
        _set(action, state='failed', message=str(exc))
    except OSError:
        _set(action, state='failed', message='LDS could not update the rental record. Check the vast.ai console.')
    except Exception:           # never "Stopping the machine…" for good on one that is still billed
        log.exception('LDS Cloud %s failed', action)
        _set(action, state='failed', message=f'LDS could not {action} the machine. Try again, or use the vast.ai console.')
    finally:
        machine.unnote(folder(), record['id'], 'leaving')


def stop(key, record):
    """Stop once the work is saved here: a stopped machine cannot be read, and its GPU may be rented
    to someone else when the person wants it back."""
    def finish(inst):
        if inst is None:
            raise vast.VastError('The machine is no longer available. Refresh LDS Cloud.', 409)
        vast.set_state(key, record['id'], 'stopped')
    _leave('stop', 'stopping', key, record, True, finish)


def destroy(key, record, save=True):
    """Destroy, after saving the work here unless the person chose not to. Either way the machine's
    LDS unlinks Patreon first, as a best effort: a machine that does not answer is destroyed anyway."""
    def finish(inst):
        patreon = unlink_patreon(key, record) if inst is not None else {'at': time.time(), 'state': 'gone'}
        machine.note(folder(), record['id'], patreon=patreon)
        machine.destroy(key, folder(), record, already_gone=inst is None)
    _leave('destroy', 'destroying', key, record, save, finish)


def _interrupted(record):
    """The Stop or Destroy that an earlier run of LDS did not finish, or None."""
    wish = (record or {}).get('leaving')
    return wish if isinstance(wish, dict) and wish.get('action') in LEAVING and wish.get('run') != _RUN else None


def _resume(key, record, link):
    """Finish the Stop or Destroy that closing LDS interrupted. Returns whether there was one.

    Things may have changed since. An old wish, or a machine that is working, goes back to the
    person: the page then says that it is still running."""
    wish = _interrupted(record)
    if not wish:
        return False
    if link is None and wish.get('save') is not False and time.time() - _opened < RESUME_PATIENCE:
        return False                       # it may answer in a moment
    if link is not None:
        capture(link, record)              # what it is doing now
    record = machine.load(folder())        # the person may have asked again meanwhile
    wish = _interrupted(record)
    if not wish:
        return True
    action, save = wish['action'], wish.get('save') is not False
    working = (status(record['id'])['report'] or {}).get('running')
    if working or time.time() - wish['at'] > (RESUME_WITHIN if save else RESUME_UNSAVED_WITHIN):
        machine.unnote(folder(), record['id'], 'leaving')
        now = f', and the machine is working now ({", ".join(working)})' if working else ''
        _set(action, machine=record['id'], state='failed',
             message=f'LDS was closed before it could {action} the machine{now}. '
                     f'The machine is still billed: {action} it again if you no longer need it.')
    elif action == 'stop':
        spawn('stop', stop, key, record)
    else:
        spawn('destroy', destroy, key, record, save)
    return True


# ── the next machine, prepared from the profile ─────────────────────────────

def _members_allowed(link):
    try:
        status_code, data = link.get_json('/api/plugins/store/patreon')
    except channel.ChannelError:
        return False
    patreon = (data or {}).get('patreon') if isinstance(data, dict) else None
    return (status_code == 200 and data.get('status') == 'ready' and isinstance(patreon, dict)
            and patreon.get('linked') is True and patreon.get('status') == 'active')


def _error(data, fallback):
    return str((data or {}).get('error') or fallback) if isinstance(data, dict) else fallback


def _restore(link, backup, record):
    """A full restore imports *new* datasets. Resume polling, never repeat an uncertain upload."""
    path = folder() / profile.BACKUPS / str(backup.get('name'))
    if not _checked_backup(path, backup.get('bytes')):
        raise StepError('The saved backup is missing or incomplete.')
    if record.get('restoring'):
        if record['restoring'] != path.name or not record.get('restore_submitted'):
            raise StepError('The machine did not confirm receipt of the backup.')
    else:
        if not machine.note(folder(), record['id'], restoring=path.name, restore_submitted=False):
            raise StepError('The machine changed before restoration.')
        status_code, data = link.upload('/api/backup/full/restore', 'file', str(path), timeout=600,
                                       progress=lambda done, total: _set('prepare', progress={'done': done, 'total': total}))
        _set('prepare', progress=None)
        if status_code != 200 or not isinstance(data, dict) or data.get('ok') is not True or data.get('kind') != 'full':
            raise StepError(_error(data, 'The machine did not accept the full backup.'))
        machine.note(folder(), record['id'], restore_submitted=True)
    result = _wait(link, '/api/backup/full/restore/status', 'restoring your work')
    if (not isinstance(result, dict) or result.get('ok') is not True or result.get('config_restored') is not True
            or result.get('skipped') != [] or result.get('studio_skipped')
            or any(type(result.get(key)) is not int for key in ('restored', 'datasets_total', 'runs_restored', 'loras_restored'))
            or result['restored'] != result['datasets_total']
            or not _checked_backup(path, backup['bytes'], {'datasets_total': result['restored'],
                                                           'runs_total': result['runs_restored'],
                                                           'loras_total': _loras_in_place(result)})):
        raise StepError('The machine did not restore all the contents of the backup.')


def _loras_in_place(result):
    """How many of the backup's LoRAs the machine has after a restore, or None when one is missing.
    Datasets that share a trigger word share their LoRAs, and the backup carries such a file once
    per dataset: from the second on, the machine answers that it is already there."""
    skipped = result.get('loras_skipped')
    if not isinstance(skipped, list) or any(not isinstance(item, dict) or item.get('reason') != 'already present'
                                            for item in skipped):
        return None
    return result['loras_restored'] + len(skipped)


def _hold_comfyui(link, force=False):
    """Hold the machine's automatic ComfyUI restarts while the preparation installs, so ComfyUI
    restarts once for its node packs instead of in each pause between two Setup items
    (services/comfyui_restart.py on the machine). Renewed at most every HOLD_EVERY; the machine
    drops the hold HOLD_SECONDS after the last renewal, should this computer go away. An older
    machine without it answers 404 and restarts as before."""
    if not force and time.time() - _last['hold'] < HOLD_EVERY:
        return
    _last['hold'] = time.time()
    link.post_json('/api/cloud-machine/comfyui-hold', {'hold': True, 'seconds': HOLD_SECONDS})


def _release_comfyui(link, wait=0):
    """Let the held restarts go: ComfyUI restarts once, as soon as the machine is idle, if a node
    pack asked for it. With `wait`, until that restart is over (at most `wait` seconds), so the
    plugins' restart of LDS that follows does not cut it short."""
    _last['hold'] = 0.0
    status_code, _data = link.post_json('/api/cloud-machine/comfyui-hold', {'hold': False})
    deadline = time.time() + wait
    while status_code == 200 and time.time() < deadline:
        status_code, data = link.get_json('/api/setup/comfyui/restart')
        if status_code != 200 or not isinstance(data, dict):
            return
        if not data.get('pending') and data.get('phase') == 'idle':
            return
        time.sleep(POLL)


def _setup(link, action):
    path = '/api/setup/install/' + urllib.parse.quote(action, safe='')
    status_code, data = link.post_json(path, {})
    if status_code not in (200, 409):
        raise StepError(_error(data, 'The machine could not start this Setup item.'))
    deadline = time.time() + STEP_TIMEOUT
    while time.time() < deadline:
        time.sleep(POLL)
        _hold_comfyui(link)
        status_code, data = link.get_json(path + '/status')
        state = (data or {}).get('state') if isinstance(data, dict) else None
        if state == 'success':
            return
        if state in ('error', 'cancelled', 'idle'):
            lines = [line for line in (data or {}).get('log') or [] if isinstance(line, str) and line.strip()]
            raise StepError(lines[-1][:200] if lines else 'This Setup item did not finish.')
    raise StepError('This Setup item did not finish in time.')


def _plugin(link, plugin_id, record):
    """Remember the need to restart before a successful install can lose its reply."""
    status_code, plan = link.post_json('/api/plugins/store/plan', {'id': plugin_id})
    if status_code != 200 or not isinstance(plan, dict) or not plan.get('plan_id'):
        raise StepError(_error(plan, 'The store could not plan this plugin.'))
    if plan.get('patreon_required'):
        raise StepError('Link Patreon on the machine to install this members plugin.')
    if plan.get('purchase_required'):
        raise StepError('This plugin needs a purchase on the machine.')
    if not plan.get('packages'):
        return
    was_pending = bool(record.get('apply_pending'))
    if not machine.note(folder(), record['id'], apply_pending=True, apply_boot=None):
        raise channel.ChannelError('The rental changed during plugin installation.')
    record.update(apply_pending=True, apply_boot=None)
    status_code, data = link.post_json('/api/plugins/store/install', {'id': plugin_id, 'plan_id': plan['plan_id']})
    if status_code != 200:
        record['apply_pending'] = was_pending
        machine.note(folder(), record['id'], apply_pending=was_pending)
        raise StepError(_error(data, 'The store could not install this plugin.'))


def _commit(link, back):
    """Ask for the restart on the person's base. A request of someone else there can be on its way."""
    for _attempt in range(5):
        if back.commit(link) != 'busy':
            return
        time.sleep(POLL)
    raise StepError('Something is still running on the machine.')


def _apply(link, record, back=None):
    """Restart the machine's LDS with its new plugins, on the person's own base when its files came
    back (``back``), and wait until it answers again. ComfyUI restarts just before, once, for the
    node packs installed so far; the hold then goes on for the plugins' own Setup items."""
    status_code, health = link.get_json('/api/health')
    boot = (health or {}).get('boot') if isinstance(health, dict) else None
    if status_code != 200 or not boot:
        raise channel.ChannelError('LDS could not confirm the current boot.')
    if record.get('apply_boot') and record['apply_boot'] != boot:
        link.csrf = None  # restart already completed while our connection was down
        return
    _release_comfyui(link, wait=RESTART_TIMEOUT)
    _hold_comfyui(link, force=True)
    if not machine.note(folder(), record['id'], apply_boot=boot):
        raise channel.ChannelError('The rental changed during restart.')
    if back is not None:
        _commit(link, back)
    else:
        status_code, data = link.post_json('/api/plugins/apply', {})
        if status_code != 200:
            raise StepError(_error(data, 'LDS on the machine could not restart with its plugins.'))
    deadline = time.time() + RESTART_TIMEOUT
    while time.time() < deadline:
        time.sleep(POLL)
        try:
            status_code, health = link.get_json('/api/health', timeout=10)
        except channel.ChannelError:
            continue
        if status_code == 200 and isinstance(health, dict) and health.get('boot') not in (None, boot):
            link.csrf = None
            return
    raise StepError('LDS on the machine did not come back after its restart.')


def _model(link, item):
    source = civitai_link.public_link(item.get('download_url') or item.get('source'))
    status_code, data = link.post_json('/api/cloud-machine/models',
                                       {'link': source, 'expect': {'sha256': item.get('sha256')}})
    if status_code != 200 or not (data or {}).get('ok'):
        raise StepError(_error(data, 'The machine did not accept this model.'))
    job_id = data['job']['id']
    deadline = time.time() + max(1800, (item.get('bytes') or 0) / 5e6 + 600)
    while time.time() < deadline:
        time.sleep(POLL * 2)
        _hold_comfyui(link)
        status_code, listing = link.get_json('/api/cloud-machine/models')
        job = next((j for j in (listing or {}).get('jobs') or [] if isinstance(j, dict) and j.get('id') == job_id), None)
        if job and job.get('state') == 'done':
            actual = job.get('sha256')
            if not actual:  # Older machines reported the hash in their profile only.
                status_code, info = link.get_json('/api/cloud-machine/profile')
                snapshot = info.get('profile') if status_code == 200 and isinstance(info, dict) else None
                entries = snapshot.get('models') if isinstance(snapshot, dict) else []
                actual = next((entry.get('sha256') for entry in entries or [] if isinstance(entry, dict)
                               and entry.get('key') == item.get('key')), None)
            if not actual or actual != item.get('sha256'):
                raise StepError(civitai_link.FILE_CHANGED)
            return
        if job and job.get('state') == 'failed':
            raise StepError(job.get('message') or 'The download failed.')
    raise StepError('The download did not finish in time. It goes on in Test Studio.')


def _settings(link, kept=None):
    """This computer's settings and API keys to the machine (lds_cloud.settings). The keys travel in
    the body of one POST through the portal, never in a URL; the status keeps names and counts."""
    payload = settings.from_this_computer(kept)
    status_code, data = link.post_json('/api/cloud-machine/settings', payload)
    if status_code != 200 or not (data or {}).get('ok'):
        raise StepError(_error(data, 'The machine did not take your settings.'))
    _set('prepare', settings=settings.summary(payload))


def run_step(link, step, current, record):
    """Run one step of profile.plan on the machine."""
    kind = step['kind']
    if kind == 'restore':
        _restore(link, current.get('backup') or {}, record)
    elif kind == 'settings':
        _settings(link, (current.get('work') or {}).get('config'))
    elif kind == 'setup':
        _setup(link, step['key'])
    elif kind == 'plugin':
        _plugin(link, step['key'], record)
    elif kind == 'apply':
        if record.get('apply_pending'):
            _apply(link, record)
    elif kind == 'model':
        _model(link, current['models'].get(step['key']) or {})


def _starting_work(record, current):
    """The save this machine starts from, or None. Chosen once: its own saves come after."""
    back = record.get('returning')
    if back is None:
        save = vault.latest(current.get('backup'))
        fresh = not record.get('prepared_steps') and not record.get('restoring')
        back = {'id': save['id']} if save and save.get('machine') != record['id'] and fresh else {'id': None}
        if not machine.note(folder(), record['id'], returning=back):
            raise channel.ChannelError('The rental changed.')
        record['returning'] = back
    if not back.get('id') or back.get('error'):
        return None
    return vault.get(back['id']) or {'id': back['id'], 'missing': True}


class _Preparation:
    """One pass over the steps a new machine still needs."""

    def __init__(self, key, record, link):
        self.key, self.record = key, record
        with profile.lock():
            current = profile.load(folder())
        allowed = _members_allowed(link)
        current['work'] = _starting_work(record, current)
        if (current['backup'] or {}).get('machine') == record['id']:
            current['backup'] = None                          # what it saved itself is already on it
        steps, self.notes = profile.plan(current, allowed)
        self.waiting = not allowed and any(item.get('members') for item in current['plugins'].values())
        self.done = set(record.get('prepared_steps') or [])
        if record.get('apply_pending') or any(step['kind'] in ('plugin', 'work') and step['id'] not in self.done
                                              for step in steps):
            self.done.discard('apply')
            if not any(step['kind'] == 'apply' for step in steps):
                steps.insert(0, {'id': 'apply', 'kind': 'apply', 'key': 'apply', 'label': 'Restarting LDS with its plugins'})
        self.current, self.steps = current, preparation.arrange(profile.timed(current, steps))
        self.failed, self.again, self.active = list(record.get('failed_steps') or []), [], {}
        self.back, self.sending = None, None                  # the saved work on its way, and its pace
        self.lock = threading.Lock()

    # what the page shows

    def _count(self):
        return sum(1 for step in self.steps if step['id'] in self.done)

    def _opens(self):
        """Whether the person can work there: their base is in place, and the restart on it is over."""
        return all(step['id'] in self.done for step in self.steps if step['kind'] in ('restore', 'settings', 'work', 'plugin', 'apply'))

    def show(self, step, **more):
        with self.lock:
            self.active[step['id']] = {'label': step['label'], 'kind': step['kind'], 'key': step['key'], **more}
            _set('prepare', active=list(self.active.values()))

    def over(self, step, problem=None, **fields):
        """A step ended, for good: it never runs again on this machine unless the person asks."""
        with self.lock:
            self.active.pop(step['id'], None)
            if problem:
                self.failed.append({name: step[name] for name in ('id', 'label', 'kind', 'key')} | {'message': problem})
            before = self._opens()
            self.done.add(step['id'])
            opens = self._opens()
            machine.note(folder(), self.record['id'], prepared_steps=sorted(self.done), failed_steps=self.failed, opened=opens, **fields)
            _set('prepare', active=list(self.active.values()), failed=list(self.failed), done=self._count(), opens=opens)
        if opens and not before:
            wake()                                            # the datasets that wait for this machine go now

    # one step

    def run(self, step, retry=False):
        link = connect(self.key, self.record)
        if link is None:
            raise channel.ChannelError('The machine is no longer available.')
        self.show(step)
        _hold_comfyui(link)
        fields = {'restore': {'restoring': None, 'restore_submitted': False},
                  'apply': {'apply_pending': False, 'apply_boot': None}}.get(step['kind'], {})
        try:
            if step['kind'] == 'work':
                self._send_first(link, step)
            elif step['kind'] == 'apply':
                self._restart(link, step)
            else:
                run_step(link, step, self.current, self.record)
        except (StepError, courier.Failed) as exc:
            if step['kind'] == 'restore':
                machine.note(folder(), self.record['id'], restore_failed=True)
                self.failed.append({**{name: step[name] for name in ('id', 'label', 'kind', 'key')}, 'message': str(exc)})
                raise Halt(RESTORE_PAUSED) from None
            if step['kind'] == 'apply':
                raise Halt(str(exc) + ' LDS will retry.') from None
            if step['kind'] == 'setup' and not retry:   # e.g. the caption model while the machine's Ollama starts
                with self.lock:
                    self.active.pop(step['id'], None)
                    self.again.append(step)             # no checkpoint before the retry, even if the connection drops
                    _set('prepare', active=list(self.active.values()))
                return
            if step['kind'] == 'work':
                fields = self._not_back(str(exc))
            self.over(step, str(exc), **fields)
        else:
            self.over(step, **fields)

    # the saved work: its first part, then the restart on it

    def _not_back(self, why):
        self.back, self.record['returning'] = None, {'id': self.record['returning']['id'], 'error': why}
        return {'returning': self.record['returning']}

    def _send_first(self, link, step):
        save, began = self.current['work'], {}
        if save.get('missing'):
            raise StepError('It can no longer be read on this computer.')

        def progress(done, total):
            now = time.time()
            began.setdefault('at', now)
            began.setdefault('done', done)
            sent, spent = done - began['done'], now - began['at']
            self.sending = (total - done) * spent / sent if sent > 0 and spent >= 5 else None
            self.show(step, done=done, total=total)
        back = courier.Return(save, progress)
        back.begin(link)
        back.send_first(link, lambda: connect(self.key, self.record, force=True))
        self.back = back

    def left(self):
        """The seconds before the restart, as far as the pace of the upload tells."""
        return self.sending or 0

    def _restart(self, link, step):
        wanted = (self.record.get('returning') or {})
        if wanted.get('id') and not wanted.get('error') and not wanted.get('placed') and self.back is None:
            self._send_first(link, step)              # sent before LDS was closed here: nearly nothing is left
        back = self.back if self.back is not None and self.back.state != 'placed' else None
        if back is not None or self.record.get('apply_pending'):
            try:
                _apply(link, self.record, back)
            except courier.Failed as exc:             # refused before the restart: the plugins still need theirs
                self._lost(str(exc))
                if self.record.get('apply_pending'):
                    _apply(link, self.record)
        if self.back is not None:
            try:
                self.back.placed(link)
            except courier.Failed as exc:
                self._lost(str(exc))
            else:
                self.record['returning'] = {'id': wanted['id'], 'placed': True}
                machine.note(folder(), self.record['id'], returning=self.record['returning'])
                _last.update({'backup': time.time(), 'return': 0.0})
                wake()

    def _lost(self, why):
        work = next(step for step in self.steps if step['kind'] == 'work')
        self.over(work, why, **self._not_back(why))

    def go(self, link):
        lost = (channel.ChannelError, vast.VastError, Halt)
        todo = [step for step in self.steps if step['id'] not in self.done]
        machine.note(folder(), self.record['id'], opened=self._opens())
        _set('prepare', machine=self.record['id'], state='running', total=len(self.steps), done=self._count(), active=[],
             notes=self.notes, failed=list(self.failed), message='', opens=self._opens())
        if todo:
            _hold_comfyui(link, force=True)
        preparation.Runner(self.steps, self.done, self.run, lost=lost, left=self.left).go()
        if self.again:                               # one more try, once everything else is in place
            time.sleep(SETUP_RETRY_AFTER)
            again = [{**step, 'after': set(), 'early': None} for step in self.again]
            preparation.Runner(again, (), lambda step: self.run(step, retry=True), lost=lost).go()
        if todo:
            try:
                _release_comfyui(connect(self.key, self.record) or link)   # once, for the node packs held meanwhile
            except channel.ChannelError:
                log.info('LDS Cloud: the machine missed the end of its preparation; its hold lapses by itself')
        machine.note(folder(), self.record['id'], prepared=True, members_waiting=self.waiting)
        _set('prepare', state='done', active=[], message='')


def prepare(key, record):
    """Put the profile back on a new machine, several steps at once, resuming after those already done."""
    if record.get('restore_failed'):
        _set('prepare', machine=record['id'], state='paused', message=RESTORE_PAUSED)
        return
    link, work = connect(key, record, force=True), None
    if link is None:
        return
    try:
        work = _Preparation(key, record, link)
        work.go(link)
    except Halt as exc:
        _set('prepare', state='paused', active=[], message=str(exc), failed=list(work.failed))
        _release_comfyui(link)
    except (channel.ChannelError, vast.VastError):
        _forget_link()
        _set('prepare', machine=record['id'], state='paused', active=[],
             message='The machine stopped answering. LDS goes on when it answers again.')


def retry(record):
    """The person asks for what failed during the preparation once more."""
    if busy('prepare'):
        return
    failed = {item.get('id') for item in record.get('failed_steps') or []}
    fields = {'prepared': False, 'opened': False, 'failed_steps': [],
              'prepared_steps': [step for step in record.get('prepared_steps') or [] if step not in failed]}
    if (record.get('returning') or {}).get('error'):
        fields['returning'] = {'id': record['returning']['id']}
    machine.note(folder(), record['id'], **fields)
    _last['prepare'] = 0.0
    wake()


def bring_rest(key, record):
    """The larger files of the saved work go back to the machine while the person already works there."""
    save_id = record['returning']['id']

    def show(done, total):
        _set('return', done=done, total=total)
    try:
        link, save = connect(key, record, force=True), vault.get(save_id)
        if link is None:
            return
        _set('return', machine=record['id'], state='running', message='')
        if save is None:
            raise courier.Failed('Your saved work can no longer be read on this computer.')
        back = courier.Return(save, show)
        back.begin(link)
        back.send_rest(link, lambda: connect(key, record, force=True))
        machine.note(folder(), record['id'], returning={'id': save_id, 'placed': True, 'whole': True, 'lost': len(back.lost)})
        _set('return', state='done', lost=len(back.lost))
    except courier.Failed as exc:
        _set('return', machine=record['id'], state='failed', message=str(exc))
    except (channel.ChannelError, vast.VastError):
        _forget_link()
        _set('return', machine=record['id'], state='paused',
             message='The machine stopped answering. LDS goes on when it answers again.')
