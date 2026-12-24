"""The panoramas: what was asked, the finished picture, and the job making one.

Everything lives in the plugin's own folder, and the LDS Gallery gets its own copy of
each finished panorama. A panorama is one GPU job under the
same identifier. Its record is written before the job is queued, and looking at a
panorama again reconciles a job the app was closed on.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import secrets
import shutil
import threading
import time
import uuid

from flask import current_app
from PIL import Image

from lds_sdk import comfy, config
from lds_sdk.images import GalleryImages
from lds_sdk.media import redact_tokens, redact_user_paths
from lds_sdk.storage import send_to_trash

from . import engine, pictures, recipe

logger = logging.getLogger(__name__)

MAX_PHOTO = 40 * 1024 * 1024
MAX_REQUEST = recipe.MAX_PHOTOS * MAX_PHOTO + 1024 * 1024
MAX_SEED = 2 ** 53 - 1   # the largest whole number a browser reads back unchanged
THUMB = (480, 240)
ACTIVE = ('queued', 'running')
STOP_WAIT = 20   # seconds the card is given to end the step it is on
FILES = {'file': 'panorama.png', 'view': 'view.webp', 'thumb': 'thumb.webp', 'gif': 'turn.gif'}
# Never held while waiting for another lock: the queue's own thread enters here
# with its own lock already taken.
LOCK = threading.RLock()
# One panorama at a time enters the Gallery. LOCK may be taken inside it, never the other way round.
SHOWING = threading.Lock()
# One GIF at a time is drawn: a few seconds of the processor.
TURNING = threading.Lock()


class Gone(LookupError):
    """The panorama is not (or no longer) there."""


# --- folders and records -------------------------------------------------------

def _root(user_id):
    base = current_app.extensions['panorama_360.context'].data_dir.resolve()
    folder = base / 'panoramas' / hashlib.sha256(str(user_id).encode()).hexdigest()[:32]
    folder.mkdir(parents=True, exist_ok=True)
    if folder.is_symlink() or not folder.resolve().is_relative_to(base):
        raise ValueError('The 360° Panorama folder is unavailable.')
    return folder.resolve()


def _folder(user_id, ident):
    if not isinstance(ident, str) or len(ident) != 32 or any(c not in '0123456789abcdef' for c in ident):
        raise Gone('Panorama not found.')
    base = _root(user_id)
    path = base / ident
    if path.is_symlink() or path.resolve().parent != base:
        raise Gone('Panorama not found.')
    return path


def _read(user_id, ident):
    try:
        record = json.loads((_folder(user_id, ident) / 'record.json').read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise Gone('Panorama not found.') from exc
    if not isinstance(record, dict) or record.get('id') != ident:
        raise Gone('Panorama not found.')
    return record


def _save(user_id, record):
    folder = _folder(user_id, record['id'])
    record['updated'] = time.time()
    part = folder / 'record.part'
    part.write_text(json.dumps(record), encoding='utf-8')
    os.replace(part, folder / 'record.json')


def _update(user_id, ident, **changes):
    """Change a panorama that is still being made; a settled one keeps its outcome."""
    with LOCK:
        record = _read(user_id, ident)
        if record['status'] in ACTIVE:
            record.update(changes)
            _save(user_id, record)
        return record


def _say(reason, default):
    return redact_user_paths(redact_tokens(str(reason or default)))[:400]


# --- making one ----------------------------------------------------------------

def _photos(uploads):
    if len(uploads) > recipe.MAX_PHOTOS:
        raise ValueError(f'Add up to {recipe.MAX_PHOTOS} photos.')
    photos = []
    for upload in uploads:
        data = upload.stream.read(MAX_PHOTO + 1)
        if len(data) > MAX_PHOTO:
            raise ValueError('Choose photos smaller than 40 MB.')
        photos.append(pictures.photo(data))
    return photos


def _seed(value):
    if value in (None, ''):
        return secrets.randbelow(2 ** 32)
    try:
        seed = int(str(value))
    except ValueError as exc:
        raise ValueError('The seed is a whole number.') from exc
    if not 0 <= seed <= MAX_SEED:
        raise ValueError('The seed is a positive whole number.')
    return seed


def create(user_id, *, prompt='', uploads=(), people=False, seed=None):
    """Queue one panorama and return its record."""
    prompt = str(prompt or '').strip()
    if len(prompt) > recipe.MAX_PROMPT:
        raise ValueError(f'Keep the description under {recipe.MAX_PROMPT} characters: the model reads no further.')
    if not uploads and not recipe.describes_something(prompt):
        raise ValueError('Describe the place, or add a photo of it.')
    seed, files, photos = _seed(seed), engine.require(), _photos(uploads)
    ident = uuid.uuid4().hex
    folder = _folder(user_id, ident)
    folder.mkdir()
    record = {'id': ident, 'prompt': prompt, 'photos': len(photos), 'people': bool(people), 'seed': seed,
              'created': time.time(), 'status': 'queued', 'error': None}
    with LOCK:
        _save(user_id, record)   # the intent survives a crash between here and the queue
    try:
        engine.submit(user_id, ident, folder, files, recipe.wording(prompt, people=people), seed, photos)
    except Exception:
        # Admission may have committed before failing to return: ask before declaring it lost.
        if comfy.plugin_job(engine.PLUGIN, ident, user_id) is None:
            shutil.rmtree(folder, ignore_errors=True)   # nothing was started, so nothing is listed
        raise
    return detail(user_id, ident)


def _keep(folder, path):
    """Close the decoded canvas into a panorama, with a light copy to look around in and a thumbnail."""
    with Image.open(path) as source:
        panorama = pictures.close_ring(source)
    panorama.save(folder / FILES['view'], 'WEBP', quality=92, method=4)
    panorama.resize(THUMB, Image.LANCZOS).save(folder / FILES['thumb'], 'WEBP', quality=82)
    pictures.save_panorama(panorama, folder / 'panorama.part')
    os.replace(folder / 'panorama.part', folder / FILES['file'])


def _ended(user_id, ident, filename, failed, reason):
    """The job ended. The queue's thread and a page that looks again can both notice: one of them finishes."""
    path = engine.output_path(filename)
    with LOCK:
        record = _read(user_id, ident)
        if record['status'] in ACTIVE and record.get('claimed'):
            return
        wanted = record['status'] in ACTIVE
        if wanted:
            record['claimed'] = True
            _save(user_id, record)
    try:
        if not wanted:
            return   # cancelled meanwhile: nobody reads this answer
        if failed or path is None:
            # The queue reports a cancelled job as failed too: only its own row tells one from the other.
            job = comfy.plugin_job(engine.PLUGIN, ident, user_id) or {}
            if job.get('status') == 'cancelled':
                _update(user_id, ident, status='cancelled', error=_say(reason, '') or None)
            else:
                _update(user_id, ident, status='failed', error=_say(reason, 'ComfyUI finished without a picture. Try again.'))
            return
        _keep(_folder(user_id, ident), path)
        _update(user_id, ident, status='done')
        _show(user_id, ident)
    except Exception as exc:
        logger.exception('panorama_360: panorama %s could not be finished', ident)
        _update(user_id, ident, status='failed', error=_say(exc, 'The panorama could not be finished.'))
    finally:
        if path is not None:
            engine.discard(path)


def _show(user_id, ident):
    """List a finished panorama in the LDS Gallery, once: one deleted there does not come back.

    Nothing that goes wrong here can cost a panorama that is done: the next start tries again.
    """
    add = getattr(GalleryImages(user_id), 'add_finished_render', None)
    if add is None:
        return   # an older LDS has no place for it: the first start after its update adds it
    try:
        with SHOWING:
            record = _read(user_id, ident)
            if record['status'] != 'done' or record.get('gallery'):
                return
            shown = add(picture(user_id, ident, 'file'), collection=engine.PLUGIN, title='360° Panorama', key=ident,
                        prompt=record['prompt'], seed=record['seed'], model='Iris-360', aspect='2:1',
                        created=record['created'])
            with LOCK:
                record = _read(user_id, ident)
                record['gallery'] = shown.id
                _save(user_id, record)
    except Gone:
        return   # removed meanwhile
    except Exception:
        logger.exception('panorama_360: panorama %s is not in the Gallery yet', ident)


def catch_up(app):
    """After LDS starts: the finished panoramas its Gallery does not have yet, the oldest first."""
    with app.app_context():
        user_id = config.local_user()
        for record in reversed(listing(user_id)):
            if record['status'] == 'done' and not record.get('gallery'):
                _show(user_id, record['id'])


def completed(job_id, filename, failed=False, reason=None, metadata=None):
    """The queue finished one of our jobs."""
    metadata = metadata or {}
    try:
        _ended(metadata.get('panorama_user'), metadata.get('panorama'), filename, failed, reason)
    except Gone:
        path = engine.output_path(filename)
        if path is not None:
            engine.discard(path)


# --- looking at them -----------------------------------------------------------

def detail(user_id, ident):
    """The record, after catching up with a job that ended while nobody was listening."""
    record = _read(user_id, ident)
    if record['status'] not in ACTIVE:
        return record
    job = comfy.plugin_job(engine.PLUGIN, ident, user_id)
    if job is None or record.get('claimed'):
        # Between the record and the queue, or while the picture is being finished, there is
        # nothing to see for a moment. A long silence means the app closed on it.
        if time.time() - record['updated'] > 120:
            return _update(user_id, ident, status='failed', error='The panorama was interrupted. Start it again.')
        return record
    if job['status'] in ('completed', 'failed', 'cancelled'):
        _ended(user_id, ident, job['result_filename'], job['status'] != 'completed', job.get('error'))
        return _read(user_id, ident)
    if job['status'] in ('processing', 'sent_to_comfy'):
        if record['status'] == 'queued':
            record = _update(user_id, ident, status='running')
        return {**record, 'progress': engine.progress(ident)}
    return record


def listing(user_id):
    """Every panorama, the newest first."""
    found = []
    for path in _root(user_id).glob('*/record.json'):
        try:
            found.append(_read(user_id, path.parent.name))
        except Gone:
            continue
    return sorted(found, key=lambda record: record.get('created') or 0, reverse=True)


def picture(user_id, ident, kind):
    """A stored file of a finished panorama."""
    _read(user_id, ident)
    path = _folder(user_id, ident) / FILES[kind]
    if path.is_symlink() or not path.is_file():
        raise Gone('This panorama has no picture.')
    return path


def turn(user_id, ident):
    """The panorama turning once all the way round, as a GIF. Drawn when it is first asked for, then kept with it."""
    with TURNING:
        source = picture(user_id, ident, 'file')
        target = source.with_name(FILES['gif'])
        if not target.is_file():
            part = target.with_suffix('.part')
            with Image.open(source) as panorama:
                part.write_bytes(pictures.turn(panorama))
            os.replace(part, target)
    return target


def cancel(user_id, ident):
    record = _read(user_id, ident)
    if record['status'] not in ACTIVE or record.get('claimed'):
        return record
    outcome, end = 'missing', time.monotonic() + STOP_WAIT
    while comfy.plugin_job(engine.PLUGIN, ident, user_id) is not None:
        outcome = comfy.cancel_plugin_job(engine.PLUGIN, ident, user_id)
        if outcome != 'retry' or time.monotonic() > end:
            break
        # The card ends the step it is on first, and the queue refuses any other work until then.
        time.sleep(1)
    if outcome in ('cancelled', 'missing'):
        engine.clear(ident, record['photos'])
    return _update(user_id, ident, status='cancelled')


def remove(user_id, ident):
    with LOCK:
        if _read(user_id, ident)['status'] in ACTIVE:
            raise ValueError('Cancel this panorama first.')
        send_to_trash(str(_folder(user_id, ident)), context='panorama_360')
