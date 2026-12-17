"""Files belong to the plugin, execution and cancellation to the LDS queue."""
import hashlib
import json
import logging
import re
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path

from lds_sdk import comfy, config

from . import assets, media, workflow
from .workflow import JOB_KIND, PLUGIN, Refused, Unavailable

LOG = logging.getLogger(__name__)
_ID = re.compile('[a-f0-9]{32}')
TERMINAL = {'done', 'cancelled', 'failed'}
SOURCE_TTL = 6 * 3600


class Gone(LookupError):
    """Missing or no longer owned by this installation."""


def _identifier(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise Gone('This item is unavailable.')
    return value


def _remove(path):
    try:
        path.unlink(missing_ok=True)
    except OSError:
        # A player on Windows may still hold this file. Never touch a different name.
        LOG.debug('A temporary MoBack file is still in use.')


def _write(path, record):
    tmp = path.with_suffix('.tmp')
    try:
        tmp.write_text(json.dumps(record, ensure_ascii=False), encoding='utf-8')
        tmp.replace(path)
    finally:
        _remove(tmp)


def _read(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise Gone('This item is unavailable. Reopen the source or choose another result.') from exc


def _message(reason):
    # ComfyUI errors may contain local paths, urls, prompts and tracebacks.
    text = str(reason or '').lower()
    if 'out of memory' in text or 'allocation on device' in text:
        return 'GPU memory ran out. Try a shorter section, a smaller size or Ultra low VRAM.'
    if 'cancel' in text or 'interrupt' in text:
        return 'The render was interrupted.'
    if 'not in list' in text or 'filenotfound' in text:
        return 'ComfyUI could not find a model or input. Recheck the folders and restart ComfyUI when idle.'
    return 'MoBack did not finish. Check the LDS queue and ComfyUI console for details.'


def _output(job_id, name):
    root = config.comfyui_dir('output')
    if not root or not isinstance(name, str) or not re.fullmatch(
            re.escape(workflow.prefix(job_id)) + r'_\d+_?\.mp4', name):
        raise Refused('ComfyUI did not return this edit’s MP4. Check its output folder.')
    path = Path(root) / name
    if not path.is_file() or path.resolve().parent != Path(root).resolve():
        raise Refused('The rendered MP4 was not found. Check the ComfyUI output folder.')
    return path


class Studio:
    def __init__(self, ctx):
        self.ctx = ctx
        self.lock = threading.RLock()
        self.reading = {}
        self.finishing = set()

    def root(self):
        user = hashlib.sha256(str(config.local_user()).encode()).hexdigest()[:24]
        path = Path(self.ctx.data_dir) / user
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _folder(self, job_id):
        return self.root() / _identifier(job_id)

    def _source(self, token):
        return self.root() / f'{_identifier(token)}.mp4'

    def _sweep(self):
        for path in self.root().glob('*.mp4'):
            if not _ID.fullmatch(path.stem) or path.stem in self.reading:
                continue
            try:
                stale = time.time() - path.stat().st_mtime > SOURCE_TTL
            except FileNotFoundError:
                continue
            if stale:
                self.release(path.stem)

    def upload(self, upload, clip_id):
        with self.lock:
            self._sweep()
        token = uuid.uuid4().hex
        path = self._source(token)
        saved = False
        try:
            upload.save(path)
            record = {**media.probe(path), 'token': token, 'clip_id': clip_id}
            _write(path.with_suffix('.json'), record)
            saved = True
            return record
        finally:
            if not saved:
                _remove(path)

    def release(self, token):
        with self.lock:
            if token not in self.reading:
                path = self._source(token)
                _remove(path)
                _remove(path.with_suffix('.json'))

    @contextmanager
    def source(self, token):
        with self.lock:
            path = self._source(token)
            info = _read(path.with_suffix('.json'))
            if not path.is_file():
                raise Gone('The temporary video expired. Open the source again.')
            self.reading[token] = self.reading.get(token, 0) + 1
        try:
            yield path, info
        finally:
            with self.lock:
                self.reading[token] -= 1
                if not self.reading[token]:
                    del self.reading[token]

    def start(self, data, refs):
        with self.source(data.get('token')) as (source, info):
            edit = workflow.parse_edit(data, info, len(refs))
            loader = assets.require(edit.precision)
            job_id = uuid.uuid4().hex
            folder = self._folder(job_id)
            names = workflow.input_names(job_id, len(refs))
            inputs = Path(comfy.ensure_input_usable(str(config.comfyui_dir('input'))))
            folder.mkdir()
            staged = []
            admitted = False
            try:
                for name, upload in zip(names[1:], refs):
                    local = folder / name
                    try:
                        media.fit_reference(upload.stream, local, edit)
                        staged.append(Path(comfy.stage_input_image(str(local), name, str(inputs))))
                    finally:
                        _remove(local)
                video = inputs / names[0]
                staged.append(video)
                media.stage_video(source, video, folder / 'sound.m4a', edit)
                record = {**asdict(edit), 'id': job_id, 'clip_id': info['clip_id'], 'created': time.time(),
                          'status': 'queued', 'error': '', 'filed': None}
                if Path(config.comfyui_dir('input') or '') != inputs:
                    raise Unavailable('The input folder changed. Recheck ComfyUI.')
                graph = workflow.build(job_id, edit, loader)
                _write(folder / 'edit.json', record)
                try:
                    comfy.add_plugin_job(PLUGIN, JOB_KIND, user_id=str(config.local_user()),
                                         workflow_data=graph, prompt=edit.prompt, job_id=job_id,
                                         metadata={'staged_inputs': names})
                    admitted = True
                except Exception:
                    # An exception after a commit must never cause a live input to be removed.
                    admitted = True
                    admitted = self._row(job_id) is not None
                    if not admitted:
                        raise
                return record
            finally:
                if not admitted:
                    for path in staged:
                        _remove(path)
                    for name in ('sound.m4a', 'edit.json'):
                        _remove(folder / name)
                    if not any(folder.iterdir()):
                        folder.rmdir()

    def _row(self, job_id):
        return comfy.plugin_job(PLUGIN, job_id, str(config.local_user()))

    def _record(self, job_id):
        record = _read(self._folder(job_id) / 'edit.json')
        if record.get('id') != job_id:
            raise Gone('This result is unavailable.')
        return record

    def _update(self, job_id, **changes):
        with self.lock:
            record = self._record(job_id)
            record.update(changes)
            _write(self._folder(job_id) / 'edit.json', record)
            return record

    def completed(self, job_id, filename, failed=False, reason=None, metadata=None):
        """Re-read the durable row. A late callback alone cannot own a result."""
        try:
            self.detail(job_id)
        except Gone:
            LOG.debug('Ignoring a completion for an expired MoBack job.')

    def detail(self, job_id):
        with self.lock:
            record = self._record(job_id)
            if record['status'] in TERMINAL:
                return record
            if job_id in self.finishing:
                return {**record, 'status': 'finishing'}
        row = self._row(job_id)
        if not row:
            if time.time() - record['created'] < 120:
                return record
            return self._update(job_id, status='failed', error='The queue no longer has this edit.')
        status = row['status']
        if status not in ('completed', 'failed', 'cancelled'):
            state = {'sent_to_comfy': 'running', 'processing': 'running', 'pending': 'queued'}.get(status, status)
            if state == 'running':
                sample = comfy.render_progress() or {}
                if sample.get('job_id') == job_id and sample.get('owner_confirmed'):
                    return {**record, 'status': state, 'progress': sample.get('progress')}
            return {**record, 'status': state}
        with self.lock:
            latest = self._record(job_id)
            if latest['status'] in TERMINAL:
                return latest
            if job_id in self.finishing:
                return {**latest, 'status': 'finishing'}
            self.finishing.add(job_id)
        folder = self._folder(job_id)
        try:
            if status != 'completed':
                _remove(folder / 'sound.m4a')
                return self._update(job_id, status=status,
                                    error=_message(row.get('error')) if status == 'failed' else '')
            try:
                if not (folder / 'result.mp4').is_file():
                    output = _output(job_id, row.get('result_filename'))
                    media.finish(output, folder, record)
            except Unavailable:
                raise
            except (Refused, OSError) as exc:
                message = str(exc) if isinstance(exc, Refused) else 'Check disk space and the output folder.'
                return self._update(job_id, status='failed', error=message, retry_export=True)
            result = self._update(job_id, status='done', error='', retry_export=False)
            _remove(folder / 'sound.m4a')
            return result
        finally:
            with self.lock:
                self.finishing.discard(job_id)

    def recent(self):
        with self.lock:
            self._sweep()
            folders = [p for p in self.root().iterdir() if _ID.fullmatch(p.name) and p.is_dir()]
            records = []
            for folder in folders:
                try:
                    records.append(self._record(folder.name))
                except Gone:
                    # Staging may not have reached the queue yet.
                    continue
        return sorted(records, key=lambda row: row['created'], reverse=True)

    def cancel(self, job_id):
        record = self._record(job_id)
        if record['status'] not in TERMINAL:
            outcome = comfy.cancel_plugin_job(PLUGIN, job_id, str(config.local_user()))
            if outcome in ('restart_required', 'barrier_corrupt', 'retry'):
                raise Unavailable('Cancellation is not confirmed. Resolve the pending job in the LDS queue.')
        return self.detail(job_id)

    def retry_export(self, job_id):
        with self.lock:
            if not self._record(job_id).get('retry_export'):
                raise Refused('This result is not waiting for export.')
            self._update(job_id, status='queued', error='', retry_export=False)
        return self.detail(job_id)

    def filed(self, job_id, clip_id):
        with self.lock:
            row = self._record(job_id)
            if row['status'] != 'done' or not row['clip_id']:
                raise Refused('Only a finished Studio edit can be added to video history.')
            if row.get('filed') and row['filed'] != clip_id:
                raise Refused('This edit was already added to video history.')
            return self._update(job_id, filed=clip_id)

    def result(self, job_id):
        with self.lock:
            path = self._folder(job_id) / 'result.mp4'
            if self._record(job_id)['status'] != 'done' or not path.is_file():
                raise Gone('This video is not available.')
            return path

    def delete(self, job_id):
        with self.lock:
            if self._record(job_id)['status'] not in TERMINAL or job_id in self.finishing:
                raise Unavailable('Wait for the render to finish or cancel it first.')
            folder = self._folder(job_id)
            for name in ('result.mp4', 'sound.m4a', 'edit.json'):
                (folder / name).unlink(missing_ok=True)
            folder.rmdir()
