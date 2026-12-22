"""Readiness of the local models, and admission of one panorama to the host's GPU queue."""
from __future__ import annotations

import functools
import os
import re
import time

import requests

from lds_sdk import comfy, config, local_render

from . import assets, graphs

PLUGIN = 'panorama_360'
JOB_KIND = 'is_panorama_360'
SETTINGS = 'Plugins → 360° Panorama → Settings'
# The nodes of the graph are older than the 8-bit format of the model: before 0.27 ComfyUI has them all and fails on the file.
OLDEST_COMFYUI = (0, 27)


class NotReady(RuntimeError):
    """ComfyUI cannot make a panorama yet; ``missing`` names the install actions that help."""

    def __init__(self, message, missing=()):
        super().__init__(message)
        self.missing = list(missing)


@functools.lru_cache(maxsize=1)
def _version(api, _minute):
    """What ComfyUI says its version is, asked at most once a minute; '' when it does not say."""
    try:
        answer = requests.get(f'{api}/system_stats', timeout=3, allow_redirects=False)
        return str(answer.json()['system']['comfyui_version'] or '')
    except (requests.RequestException, ValueError, KeyError, TypeError):
        return ''


def _too_old():
    """The version of a ComfyUI that cannot read the model, or ''. One that does not say is trusted."""
    said = _version((config.get('comfyui.api_url') or '').rstrip('/'), int(time.time() // 60))
    found = re.match(r'v?(\d+)\.(\d+)', said)
    return said if found and tuple(map(int, found.groups())) < OLDEST_COMFYUI else ''


def status():
    """Everything the page and the settings need to say what can run and what is missing."""
    report = assets.inspect_models()
    classes = local_render.fetch_object_info_classes()
    configured = bool(config.comfyui_dir('input') and config.comfyui_dir('output'))
    reachable = configured and classes is not None
    return {
        'configured': configured, 'reachable': reachable,
        'old_comfyui': _too_old() if reachable else '',
        'missing_nodes': sorted(graphs.NODES - classes) if reachable else [],
        'models': {slot: {**report[slot], 'action': spec['action'], 'name': spec['name'], 'bytes': spec['bytes'],
                          'license': spec['license'], 'license_url': spec['license_url']}
                   for slot, spec in assets.MODELS.items()},
        'missing': assets.unready(report),
    }


def _trouble(current):
    """What keeps a panorama from being made, in the order the user has to fix it."""
    if not current['configured']:
        return 'Connect your ComfyUI folder in Settings first.'
    if not current['reachable']:
        return 'ComfyUI does not answer. Start it, then try again.'
    if current['old_comfyui']:
        return f"Update ComfyUI and restart it when idle. It is version {current['old_comfyui']}, and Iris-360 needs 0.27 or newer."
    if current['missing_nodes']:
        return ('Update ComfyUI and restart it when idle. Missing native nodes: '
                + ', '.join(current['missing_nodes']) + '.')
    if current['missing']:
        return f'Install the models in {SETTINGS}.'
    return ''


def probe():
    """The Setup row: a panorama can be made."""
    current = status()
    trouble = _trouble(current)
    return {'ok': not trouble, 'detail': trouble or 'Ready to make 360° panoramas.', 'missing': current['missing'],
            'missing_nodes': current['missing_nodes'],
            'models': {slot: item['state'] == 'ready' for slot, item in current['models'].items()}}


def require():
    """The loader name of each model, or ``NotReady`` with what to do about it."""
    current = status()
    trouble = _trouble(current)
    if trouble:
        raise NotReady(trouble, current['missing'])
    return {slot: item['file'] for slot, item in current['models'].items()}


def _photo_name(job_id, index):
    return f'lds_panorama_360_{job_id}_{index}.png'


def submit(user_id, job_id, folder, files, text, seed, photos):
    """Queue one panorama. The photos wait in ComfyUI's input folder under names only this job uses."""
    names, staged = [], []
    try:
        input_dir = comfy.ensure_input_usable(str(config.comfyui_dir('input'))) if photos else None
        for index, photo in enumerate(photos):
            name = _photo_name(job_id, index)
            local = folder / name
            photo.save(local, 'PNG', compress_level=1)
            try:
                staged.append(comfy.stage_input_image(str(local), name, input_dir))
            finally:
                local.unlink(missing_ok=True)
            names.append(name)
        whole = (local_render.gpu_vram_gb() or 0) >= graphs.WHOLE_DECODE_GB
        comfy.add_plugin_job(
            PLUGIN, JOB_KIND, user_id=str(user_id), prompt='360° panorama', job_id=job_id,
            workflow_data=graphs.panorama(files, text, seed, f'LDS_Panorama360_{job_id}', photos=names, whole=whole),
            metadata={'panorama_user': str(user_id), 'panorama': job_id, 'staged_inputs': names})
    except Exception:
        # Only this job's own staged files are ours; admitted work is cleaned up by the host.
        for path in staged:
            discard(path)
        raise


def discard(path):
    """Remove a working file under a name only one job uses."""
    try:
        os.remove(path)
    except OSError:
        return   # already gone, or held by ComfyUI: the host's own sweep takes it later


def clear(job_id, photos):
    """Remove what a job the user stopped left in the folders of ComfyUI: the queue has settled it and will not."""
    for index in range(photos):
        discard(os.path.join(str(config.comfyui_dir('input') or ''), _photo_name(job_id, index)))
    drawn = output_path(f'LDS_Panorama360_{job_id}_00001_.png')   # it was finished just before the stop
    if drawn is not None:
        discard(drawn)


def output_path(filename):
    """The saved answer of a finished job, or None."""
    folder = config.comfyui_dir('output')
    if not folder or not filename:
        return None
    path = os.path.join(str(folder), os.path.basename(str(filename)))
    return path if os.path.isfile(path) else None


def progress(job_id):
    """The sampler's own step counter, when it is this job's."""
    sample = comfy.render_progress() or {}
    return sample.get('progress') if sample.get('job_id') == job_id and sample.get('owner_confirmed') else None
