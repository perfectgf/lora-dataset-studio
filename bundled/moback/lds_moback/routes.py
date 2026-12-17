"""MoBack's own HTTP surface. No client chooses a filesystem path or a graph."""
import json
import re

from flask import Blueprint, jsonify, request, send_file
from lds_sdk.http import map_error, require_idle_comfy

from . import assets, media, workflow
from .studio import Gone
from .workflow import Refused, Unavailable


def blueprint(studio):
    bp = Blueprint('moback', __name__)

    @bp.errorhandler(Refused)
    @bp.errorhandler(Gone)
    def failed(error):
        status = 409 if isinstance(error, Unavailable) else 404 if isinstance(error, Gone) else 400
        return jsonify(ok=False, error=str(error)), status

    @bp.errorhandler(OSError)
    def disk_error(error):
        return jsonify(ok=False, error='Cannot read or save the file. Check free space and folder access.'), 409

    @bp.get('/status')
    def status():
        precision = workflow.choice(request.args.get('precision', 'fp8'), workflow.PRECISIONS, 'precision')
        report, _ = assets.inspect(precision)
        return jsonify(**report, actions_all=list(assets.LABEL), max_frames=workflow.MAX_FRAMES)

    @bp.post('/sources')
    def upload():
        source = request.files.get('file')
        if not source or not source.filename:
            raise Refused('Choose an MP4 first.')
        clip = request.form.get('clip_id', '')
        if clip and not re.fullmatch('[1-9][0-9]{0,14}', clip):
            raise Refused('Choose a valid Studio clip.')
        return jsonify(studio.upload(source, int(clip) if clip else None))

    @bp.get('/sources/<token>/frame/<int:index>')
    def frame(token, index):
        with studio.source(token) as (source, info):
            workflow.integer(index, 'Frame', 0, info['frames'] - 1)
            return send_file(media.frame(source, index), mimetype='image/png', max_age=0,
                             download_name=f'moback-frame-{index}.png', as_attachment=True)

    @bp.delete('/sources/<token>')
    def release(token):
        studio.release(token)
        return jsonify(ok=True)

    @bp.post('/jobs')
    def start():
        blocked = require_idle_comfy()
        if blocked is not None:
            return blocked
        try:
            data = json.loads(request.form.get('edit', ''))
        except ValueError as exc:
            raise Refused('Expected the settings of the edit.') from exc
        if not isinstance(data, dict):
            raise Refused('Expected the settings of the edit.')
        try:
            return jsonify(studio.start(data, request.files.getlist('ref'))), 202
        except (Refused, Gone, OSError):
            raise
        except (ValueError, RuntimeError) as exc:
            return map_error(exc)

    @bp.get('/jobs')
    def history():
        return jsonify(jobs=studio.recent())

    @bp.get('/jobs/<job_id>')
    def detail(job_id):
        return jsonify(studio.detail(job_id))

    @bp.post('/jobs/<job_id>/cancel')
    def cancel(job_id):
        try:
            return jsonify(studio.cancel(job_id))
        except LookupError as exc:
            raise Gone('The queue no longer has this edit.') from exc

    @bp.post('/jobs/<job_id>/export')
    def retry(job_id):
        return jsonify(studio.retry_export(job_id))

    @bp.get('/jobs/<job_id>/video')
    def result(job_id):
        return send_file(studio.result(job_id), mimetype='video/mp4', max_age=0, conditional=True,
                         as_attachment=request.args.get('download') == '1',
                         download_name=f'moback-{job_id[:8]}.mp4')

    @bp.post('/jobs/<job_id>/filed')
    def filed(job_id):
        data = request.get_json(silent=True)
        clip_id = workflow.integer(data.get('clip_id') if isinstance(data, dict) else None,
                                   'Clip', 1, 10 ** 15 - 1)
        return jsonify(studio.filed(job_id, clip_id))

    @bp.delete('/jobs/<job_id>')
    def forget(job_id):
        studio.delete(job_id)
        return jsonify(ok=True)

    return bp
