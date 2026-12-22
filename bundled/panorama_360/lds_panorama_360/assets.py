"""The three model files of 360° Panorama: what each is for, where it is, how to get it.

Iris-360 replaces only the picture model of FLUX.2 Klein 9B. Its text encoder and
its VAE are Klein's own, under the names the Klein engine of LDS installs, so a
file that is already there is found and reused.
"""
from __future__ import annotations

import math
from pathlib import Path

from lds_sdk import comfy, config, local_render, models

from . import weights

_KLEIN = 'https://huggingface.co/Comfy-Org/vae-text-encorder-for-flux-klein-9b/resolve/main/split_files/'
_KLEIN_PAGE = 'https://huggingface.co/Comfy-Org/vae-text-encorder-for-flux-klein-9b'

MODELS = {
    'model': {
        'action': 'panorama_360_model', 'name': 'Iris-360 Fast', 'folder': 'diffusion_models',
        'filename': 'iris-360-fast-int8.safetensors', 'alternatives': (),
        'bytes': weights.DOWNLOAD_BYTES,
        'license': 'Iris 360 DEV, non-commercial',
        'license_url': 'https://huggingface.co/speridlabs/iris-360/blob/main/LICENSE.md',
    },
    'text_encoder': {
        'action': 'panorama_360_text_encoder', 'name': 'Qwen3 8B text encoder', 'folder': 'text_encoders',
        'filename': 'qwen_3_8b_fp8mixed.safetensors', 'alternatives': ('qwen_3_8b.safetensors',),
        'url': _KLEIN + 'text_encoders/qwen_3_8b_fp8mixed.safetensors',
        'bytes': 8_664_848_742,
        'sha256': 'abad16806e0cbabc54e0325d6565847443fe396d5f0be38bb3cd3fe75a1201d6',
        'license': 'Distributed for FLUX.2 Klein 9B', 'license_url': _KLEIN_PAGE,
    },
    'vae': {
        'action': 'panorama_360_vae', 'name': 'FLUX.2 VAE', 'folder': 'vae',
        'filename': 'flux2-vae.safetensors', 'alternatives': (),
        'url': _KLEIN + 'vae/flux2-vae.safetensors',
        'bytes': 336_211_292,
        'sha256': '868fe7b343cc8f3a19dbcfcafbc3d5f888802be3f89bd81b65b3621a066ce8f3',
        'license': 'Distributed for FLUX.2 Klein 9B', 'license_url': _KLEIN_PAGE,
    },
}


def _matches(slot):
    """(loader name, path) of every usable file of ``slot`` on disk, the preferred one first."""
    spec = MODELS[slot]
    candidates = [(name, path, Path(str(name).replace('\\', '/'))) for name, path in models.list_models(spec['folder'])]
    found = []
    for filename in (spec['filename'], *spec['alternatives']):
        same = [item for item in candidates if item[2].name.casefold() == filename.casefold()]
        found.extend(sorted(same, key=lambda item: (len(item[2].parts), item[0])))
    return [(name, path) for name, path, _parts in found]


def _state(slot):
    found = _matches(slot)
    if not found:
        return {'file': None, 'state': 'missing'}
    name, path = found[0]
    verdict = models.validate_model_file(path)
    damaged = verdict.get('blocking') or verdict.get('verdict') == 'missing'
    return {'file': name, 'state': 'damaged' if damaged else 'ready'}


def inspect_models():
    """``{slot: {'file', 'state'}}``; state is ready, missing or damaged."""
    return {slot: _state(slot) for slot in MODELS}


def unready(report):
    """The install actions that are still needed."""
    return [MODELS[slot]['action'] for slot, item in report.items() if item['state'] != 'ready']


def missing():
    """Setup's view: the install actions whose file is not there."""
    return [MODELS[slot]['action'] for slot, item in inspect_models().items() if item['state'] == 'missing']


def damaged():
    """Setup's view: files that are there and cannot be used."""
    return [{'asset': MODELS[slot]['action'], 'blocking': True, 'reason': 'The model file is incomplete or unreadable.'}
            for slot, item in inspect_models().items() if item['state'] == 'damaged']


def _model_ready():
    return _state('model')['state'] == 'ready'


def _drive(path):
    return next(place for place in (path, *path.parents) if place.exists()).stat().st_dev


def _install_model(log):
    if _model_ready():
        log('Iris-360 Fast is already installed')
        return 0
    base = local_render.resolve_comfyui_base(config.get('comfyui.base_dir') or '')
    if not base['valid']:
        raise weights.Interrupted('Choose the ComfyUI folder in Local tools first.')
    # Where LDS looks for models: the folder chosen in Settings, or the one inside ComfyUI.
    chosen = (config.get('comfyui.models_dir') or '').strip()
    folder = Path(chosen) if chosen else Path(base['resolved']) / 'models'
    spec = MODELS['model']
    target = folder / spec['folder'] / spec['filename']
    # One click starts every missing file: a drive has to hold all those it receives, not each one alone.
    others = sum(MODELS[slot]['bytes'] for slot in ('text_encoder', 'vae') if _state(slot)['state'] != 'ready'
                 and _drive(Path(base['resolved']) / 'models' / MODELS[slot]['folder']) == _drive(target))
    weights.install(target, log, beside=others)
    comfy.clear_model_caches()
    return 0


def _download_roots(slot):
    """Where the host installer may find a file that is already there, subfolders included."""
    roots = list(models.search_roots(MODELS[slot]['folder']))
    return roots + [parent for parent in dict.fromkeys(str(Path(path).parent) for _name, path in _matches(slot))
                    if parent not in roots]


def register(ctx):
    model = MODELS['model']
    ctx.register_install_action(model['action'], label=model['name'], run=_install_model, verify=_model_ready)
    for slot in ('text_encoder', 'vae'):
        spec = MODELS[slot]
        ctx.register_model_download(
            spec['action'], url=spec['url'], dest=(spec['folder'], spec['filename']),
            min_free_gb=math.ceil(spec['bytes'] / 1024 ** 3) + 1,
            min_bytes=spec['bytes'] // 2, expected_bytes=spec['bytes'], sha256=spec['sha256'],
            legacy_names=spec['alternatives'], license_url=spec['license_url'],
            extra_roots=lambda slot=slot: _download_roots(slot))
    ctx.register_install_group('panorama_360', tuple(spec['action'] for spec in MODELS.values()),
                               missing_key='panorama_360_missing', invalid_key='panorama_360_invalid')
