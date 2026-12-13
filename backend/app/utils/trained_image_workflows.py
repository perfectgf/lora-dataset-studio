"""Native ComfyUI text-to-image graphs for the remaining image training families.

Asset discovery and installation belong to ``services.trained_image_models``.
This module accepts only server-resolved relative filenames and explicit model /
LoRA allowlists. The calling service checks LoRA tensor architecture before enqueue.

Graph and asset references:
https://github.com/Comfy-Org/workflow_templates/blob/main/templates/flux_dev_full_text_to_image.json
https://github.com/Comfy-Org/workflow_templates/blob/main/templates/image_anima_base_v1.json
https://github.com/Comfy-Org/workflow_templates/blob/main/templates/image_qwen_image_2_1_t2i.json
"""
from __future__ import annotations

import json
import math
import re


def _asset(kind, filename, repo_id, repo_file=None, *, alternatives=(), label=None):
    repo_file = repo_file or filename
    return {
        'kind': kind, 'filename': filename, 'repo_id': repo_id,
        'repo_file': repo_file,
        'url': f'https://huggingface.co/{repo_id}/resolve/main/{repo_file}',
        'alternatives': (filename, *alternatives), 'label': label or filename,
    }


ASSET_SPECS = {
    'moss': {
        'diffusion_model': _asset('diffusion_models', 'moss_image_sft_bf16.safetensors',
                                 'Comfy-Org/MOSS-Image', 'diffusion_models/moss_image_sft_bf16.safetensors',
                                 alternatives=('moss_image_base_bf16.safetensors',), label='MOSS-Image SFT BF16'),
        'text_encoder': _asset('text_encoders', 'qwen3.5_9b_int8_convrot.safetensors',
                              'Comfy-Org/MOSS-Image', 'text_encoders/qwen3.5_9b_int8_convrot.safetensors',
                              label='Qwen3.5 9B INT8'),
        'vae': _asset('vae', 'flux2-vae.safetensors', 'Comfy-Org/MOSS-Image',
                      'vae/flux2-vae.safetensors', label='FLUX.2 VAE'),
    },
    'flux': {
        'diffusion_model': _asset('diffusion_models', 'flux1-dev.safetensors',
                                 'Comfy-Org/flux1-dev', label='FLUX.1 dev diffusion model'),
        'text_encoder': _asset('text_encoders', 't5xxl_fp16.safetensors',
                              'comfyanonymous/flux_text_encoders',
                              alternatives=('t5xxl_fp8_e4m3fn_scaled.safetensors',
                                            't5xxl_fp8_e4m3fn.safetensors'), label='T5 XXL'),
        'text_encoder_2': _asset('text_encoders', 'clip_l.safetensors',
                                'comfyanonymous/flux_text_encoders', label='CLIP-L'),
        'vae': _asset('vae', 'ae.safetensors', 'Comfy-Org/Lumina_Image_2.0_Repackaged',
                      'split_files/vae/ae.safetensors', label='FLUX.1 VAE'),
    },
    'anima': {
        'diffusion_model': _asset('diffusion_models', 'anima-base-v1.0.safetensors',
                                 'circlestone-labs/Anima',
                                 'split_files/diffusion_models/anima-base-v1.0.safetensors',
                                 label='Anima Base v1.0'),
        'text_encoder': _asset('text_encoders', 'qwen_3_06b_base.safetensors',
                              'circlestone-labs/Anima',
                              'split_files/text_encoders/qwen_3_06b_base.safetensors',
                              label='Anima Qwen3 0.6B'),
        'vae': _asset('vae', 'qwen_image_vae.safetensors', 'circlestone-labs/Anima',
                      'split_files/vae/qwen_image_vae.safetensors', label='Anima VAE'),
    },
    'qwenimage21': {
        'diffusion_model': _asset('diffusion_models', 'qwen_image_2.1_int8_convrot.safetensors',
                                 'Comfy-Org/Qwen-Image-2.1',
                                 'diffusion_models/qwen_image_2.1_int8_convrot.safetensors',
                                 alternatives=('qwen_image_2.1_bf16.safetensors',),
                                 label='Qwen-Image 2.1 diffusion model'),
        'text_encoder': _asset('text_encoders', 'qwen3vl_8b_int8_convrot.safetensors',
                              'Comfy-Org/Qwen-Image-2.1',
                              'text_encoders/qwen3vl_8b_int8_convrot.safetensors',
                              alternatives=('qwen3vl_8b_bf16.safetensors',),
                              label='Qwen-Image 2.1 Qwen3-VL 8B'),
        'vae': _asset('vae', 'qwen_image_2.1_vae_bf16.safetensors',
                      'Comfy-Org/Qwen-Image-2.1',
                      'vae/qwen_image_2.1_vae_bf16.safetensors', label='Qwen-Image 2.1 RGBA VAE'),
    },
    # Ideogram 4.6 Dev, the files of ComfyUI's two official templates
    # (image_ideogram_4_6_text_to_image / image_ideogram_4_6_image_edit): the INT8
    # build for a 24 GB card. Its two own files sit in a gated repository (accept
    # the licence once, then the user's HF_TOKEN). The text encoder is the very file
    # Qwen-Image 2.1 loads and the VAE the one MOSS-Image loads: an installed copy is
    # reused, never fetched twice. The BF16 pair is optional (ideogram_studio).
    'ideogram46': {
        'diffusion_model': _asset('diffusion_models', 'ideogram_4.6_int8_convrot.safetensors',
                                 'ideogram-ai/Ideogram-4.6-dev-Comfy',
                                 'diffusion_models/ideogram_4.6_int8_convrot.safetensors',
                                 alternatives=('ideogram_4.6_bf16.safetensors',),
                                 label='Ideogram 4.6 INT8'),
        'text_encoder': _asset('text_encoders', 'qwen3vl_8b_int8_convrot.safetensors',
                              'Comfy-Org/Qwen3-VL', 'text_encoders/qwen3vl_8b_int8_convrot.safetensors',
                              label='Qwen3-VL 8B INT8'),
        'magic_prompt': _asset('loras', 'qwen3vl_8b_ideogram_4.6_magic_prompt_lora_bf16.safetensors',
                              'ideogram-ai/Ideogram-4.6-dev-Comfy',
                              'loras/qwen3vl_8b_ideogram_4.6_magic_prompt_lora_bf16.safetensors',
                              label='Ideogram 4.6 magic prompt adapter'),
        'vae': _asset('vae', 'flux2-vae.safetensors', 'Comfy-Org/MOSS-Image',
                      'vae/flux2-vae.safetensors', label='FLUX.2 VAE'),
    },
}

# Remote sizes from the publishers' Hugging Face tree API. These prevent the
# installer from requiring a full diffusion model's disk budget for tiny VAEs.
_ASSET_BYTES = {
    'moss': {'diffusion_model': 10164655808, 'text_encoder': 9748121532, 'vae': 336211292},
    'flux': {'diffusion_model': 23802932552, 'text_encoder': 9787841024,
             'text_encoder_2': 246144152, 'vae': 335304388},
    'anima': {'diffusion_model': 4182218328, 'text_encoder': 1192135096,
              'vae': 253806246},
    'qwenimage21': {'diffusion_model': 7256783064, 'text_encoder': 9350798360,
                    'vae': 675509688},
    'ideogram46': {'diffusion_model': 9588217306, 'text_encoder': 9350798360,
                   'magic_prompt': 840052936, 'vae': 336211292},
}
for _fam, _slots in _ASSET_BYTES.items():
    for _slot, _size in _slots.items():
        ASSET_SPECS[_fam][_slot]['size_bytes'] = _size
        ASSET_SPECS[_fam][_slot]['min_free_gb'] = math.ceil(_size / 1024**3) + 1
for _slot in ('diffusion_model', 'magic_prompt'):
    # Its own gated files, at their exact published sizes: a refused or truncated
    # download never takes the file's place. The shared text encoder and VAE keep the
    # expectations of the families that already write those very paths.
    ASSET_SPECS['ideogram46'][_slot]['gated'] = True
    ASSET_SPECS['ideogram46'][_slot]['expected_bytes'] = ASSET_SPECS['ideogram46'][_slot]['size_bytes']

DEFAULTS = {
    'moss': {'steps': 50, 'cfg': 3.0, 'sampler': 'euler', 'scheduler': 'sgm_uniform'},
    'flux': {'steps': 20, 'cfg': 3.5, 'sampler': 'euler', 'scheduler': 'simple'},
    'anima': {'steps': 30, 'cfg': 4.0, 'sampler': 'euler', 'scheduler': 'simple'},
    'qwenimage21': {'steps': 25, 'cfg': 1.0, 'sampler': 'euler', 'scheduler': 'simple'},
    # The official 4.6 profile; BasicGuider has no CFG, 1.0 only fills the shared column.
    'ideogram46': {'steps': 12, 'cfg': 1.0, 'sampler': 'euler', 'scheduler': 'simple'},
}

# MOSS-Image extrapolates "from 0.25M (512×512) to 4M (2K)" pixels (OpenMOSS user guide):
# no Studio size goes past 2048², tier multiplier included.
MOSS_MAX_PIXELS = 2048 * 2048

_COMMON_NODES = ('UNETLoader', 'VAELoader', 'KSampler', 'VAEDecode', 'SaveImage',
                 'LoraLoaderModelOnly')
REQUIRED_NODES = {
    'moss': ('LDSMossUNETLoader', 'LDSMossCLIPLoader', 'VAELoader', 'CLIPTextEncode',
             'EmptyFlux2LatentImage', 'ModelSamplingSD3', 'SkipLayerGuidanceDiTSimple',
             'KSampler', 'VAEDecode', 'SaveImage'),
    'flux': (*_COMMON_NODES, 'DualCLIPLoader', 'CLIPTextEncode', 'FluxGuidance',
             'ModelSamplingFlux', 'EmptySD3LatentImage'),
    'anima': (*_COMMON_NODES, 'CLIPLoader', 'CLIPTextEncode', 'EmptyLatentImage'),
    'qwenimage21': (*_COMMON_NODES, 'CLIPLoader', 'TextEncodeQwenImage21', 'EmptyLatentImage'),
    # Built-in ComfyUI nodes; Ideogram46MagicPrompt, Ideogram46Snapback and the
    # scheduler's `alpha` input arrived in ComfyUI 0.48.0.
    'ideogram46': ('UNETLoader', 'CLIPLoader', 'VAELoader', 'LoraLoader', 'Ideogram46MagicPrompt',
                   'PreviewAny', 'CLIPTextEncode', 'KSamplerSelect', 'RandomNoise', 'BasicGuider',
                   'Ideogram4Scheduler', 'EmptyFlux2LatentImage', 'SamplerCustomAdvanced',
                   'VAEDecode', 'SaveImage', 'LoadImage', 'LoadImageMask', 'ReferenceMultiLatent',
                   'Ideogram46Snapback', 'LoraLoaderModelOnly', 'RegexReplace', 'VAEEncode',
                   'SetLatentNoiseMask', 'SplitSigmasDenoise', 'ImageScale', 'GrowMask', 'ImageBlur',
                   'MaskComposite', 'ImageCompositeMasked'),
}
# What the preflight reports when ComfyUI has Ideogram4Scheduler without the `alpha`
# input of the 4.6 profile (ComfyUI before 0.48.0): an update, like a missing built-in node.
IDEOGRAM_SCHEDULER_ALPHA = 'Ideogram4Scheduler alpha input (ComfyUI 0.48.0 or newer)'
IDEOGRAM_MIN_COMFYUI = '0.48.0'


def _family(family):
    family = str(family or '').lower()
    if family not in DEFAULTS:
        raise ValueError('Unsupported trained image family')
    return family


def family_defaults(family):
    """Return sampling defaults; FLUX cfg controls distilled guidance."""
    return dict(DEFAULTS[_family(family)])


def required_node_classes(family, *, with_loras=True):
    nodes = set(REQUIRED_NODES[_family(family)])
    if not with_loras:
        nodes.discard('LoraLoaderModelOnly')
    return nodes


def _safe_name(value, label):
    """Reject paths escaping ComfyUI roots even if a bad allowlist contains one."""
    if not isinstance(value, str) or not value or value.startswith(('/', '\\')):
        raise ValueError(f'{label} must be a relative model filename')
    parts = value.replace('\\', '/').split('/')
    if ':' in value or any(ord(c) < 32 for c in value) or any(p in ('', '.', '..') for p in parts):
        raise ValueError(f'{label} must be a relative model filename')
    if not value.lower().endswith(('.safetensors', '.sft')):
        raise ValueError(f'{label} requires a safetensors model supported by native ComfyUI')
    return value


def _number(value, default, low, high, label, *, integer=False):
    try:
        number = float(default if value is None else value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f'Invalid {label}') from exc
    if not math.isfinite(number) or number < low or number > high:
        raise ValueError(f'{label} must be between {low} and {high}')
    if integer and not number.is_integer():
        raise ValueError(f'{label} must be an integer')
    return int(number) if integer else number


def moss_capped_dims(width, height):
    """(width, height) scaled down, ratio kept, to at most MOSS_MAX_PIXELS, on multiples of 16."""
    if width * height <= MOSS_MAX_PIXELS:
        return width, height
    scale = math.sqrt(MOSS_MAX_PIXELS / (width * height))
    return max(16, int(width * scale) // 16 * 16), max(16, int(height * scale) // 16 * 16)


def build_trained_image_workflow(
    family, *, assets, allowed_bases, allowed_loras, base_model=None, loras=(),
    prompt='', negative='', seed=0, width=1024, height=1024, cfg=None, steps=None,
    batch_size=1, filename_prefix='LDS', sampler=None, scheduler=None,
    weight_dtype=None, available_classes=None,
):
    """Build a native prompt graph, refusing unknown selections and architectures.

    ``assets`` maps ASSET_SPECS keys to resolved filenames. ``allowed_loras``
    must be the caller's family/ownership-filtered pool, checked against tensor
    metadata by its normal preflight. All trained adapters affect the diffusion
    model: Anima's trained text conditioner is inside that model (llm_adapter),
    and Qwen 2.1's toolkit exports ComfyUI-prefixed transformer keys. Loading them
    through an older Qwen encoder or a Z-Image graph would silently drop weights.
    A MOSS picture never exceeds MOSS_MAX_PIXELS.
    """
    family = _family(family)
    defaults = family_defaults(family)
    if family == 'moss':
        width, height = moss_capped_dims(width, height)
    if not isinstance(assets, dict):
        raise ValueError('Generation assets must be resolved before building a workflow')
    resolved = {}
    for key in ASSET_SPECS[family]:
        value = base_model if key == 'diffusion_model' and base_model else assets.get(key)
        resolved[key] = _safe_name(value, ASSET_SPECS[family][key]['label'])
    if allowed_bases is None or resolved['diffusion_model'] not in allowed_bases:
        raise ValueError('Unknown base model for this image family')
    if not isinstance(loras, (list, tuple)):
        raise ValueError('LoRAs must be a list')
    if loras and allowed_loras is None:
        raise ValueError('LoRA selections require an explicit family allowlist')
    if family == 'moss' and loras:
        raise ValueError('MOSS generation currently uses the base model only')

    width = _number(width, 1024, 64, 4096, 'width', integer=True)
    height = _number(height, 1024, 64, 4096, 'height', integer=True)
    multiple = 32 if family == 'qwenimage21' else 16
    if width % multiple or height % multiple:
        raise ValueError(f'{family} image dimensions must be multiples of {multiple}')
    batch_size = _number(batch_size, 1, 1, 64, 'batch size', integer=True)
    # Do not convert seeds through float: ComfyUI supports integers above 2**53.
    try:
        parsed_seed = int(seed)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError('Invalid seed') from exc
    if parsed_seed < 0 or parsed_seed > 2**64 - 1 or str(parsed_seed) != str(seed):
        raise ValueError('Seed must be an unsigned 64-bit integer')
    steps_defaulted = steps is None
    steps = _number(steps, defaults['steps'], 1, 100, 'steps', integer=True)
    cfg = _number(cfg, defaults['cfg'], 0, 30, 'guidance')
    dtype = weight_dtype or 'default'
    if dtype not in ('default', 'fp8_e4m3fn', 'fp8_e4m3fn_fast', 'fp8_e5m2'):
        raise ValueError('Unsupported diffusion model weight dtype')
    # Prequantized Qwen convrot tensors carry their own quantization metadata.
    if family == 'qwenimage21' and 'int8' in resolved['diffusion_model'].lower():
        dtype = 'default'
    workflow = {
        '1': {'class_type': 'UNETLoader', 'inputs': {
            'unet_name': resolved['diffusion_model'], 'weight_dtype': dtype}},
        '3': {'class_type': 'VAELoader', 'inputs': {'vae_name': resolved['vae']}},
        '6': {'class_type': 'EmptySD3LatentImage' if family == 'flux' else 'EmptyLatentImage',
              'inputs': {'width': width, 'height': height, 'batch_size': batch_size}},
    }
    if family == 'moss':
        workflow['1'] = {'class_type': 'LDSMossUNETLoader', 'inputs': {
            'unet_name': resolved['diffusion_model']}}
        workflow['6']['class_type'] = 'EmptyFlux2LatentImage'
    previous = '1'
    for index, item in enumerate(loras):
        if not isinstance(item, dict):
            raise ValueError('Invalid LoRA selection')
        name = _safe_name(item.get('filename'), 'LoRA')
        if name not in allowed_loras:
            raise ValueError('Unknown LoRA for this image family')
        if item.get('family') and item['family'] != family:
            raise ValueError('LoRA architecture does not match the image family')
        strength = _number(item.get('strength'), 1.0, -2.0, 6.0, 'LoRA strength')
        node_id = f'lora_{index}'
        workflow[node_id] = {'class_type': 'LoraLoaderModelOnly', 'inputs': {
            'model': [previous, 0], 'lora_name': name, 'strength_model': strength}}
        previous = node_id

    if family == 'moss':
        workflow['2'] = {'class_type': 'LDSMossCLIPLoader', 'inputs': {
            'clip_name': resolved['text_encoder']}}
    elif family == 'flux':
        workflow['2'] = {'class_type': 'DualCLIPLoader', 'inputs': {
            'clip_name1': resolved['text_encoder_2'], 'clip_name2': resolved['text_encoder'],
            'type': 'flux', 'device': 'default'}}
    else:
        workflow['2'] = {'class_type': 'CLIPLoader', 'inputs': {
            'clip_name': resolved['text_encoder'],
            'type': 'qwen_image' if family == 'qwenimage21' else 'stable_diffusion',
            'device': 'default'}}
    if family == 'qwenimage21':
        workflow['4'] = {'class_type': 'TextEncodeQwenImage21', 'inputs': {
            'clip': ['2', 0], 'prompt': str(prompt or ''),
            'negative_prompt': str(negative or ''), 'resolution': 1024}}
        positive, negative_link = ['4', 0], ['4', 1]
    else:
        for node_id, text in (('4', prompt), ('5', negative)):
            workflow[node_id] = {'class_type': 'CLIPTextEncode', 'inputs': {
                'clip': ['2', 0], 'text': str(text or '')}}
        positive, negative_link = ['4', 0], ['5', 0]
    sampler_cfg = cfg
    if family == 'moss':
        workflow['sampling'] = {'class_type': 'ModelSamplingSD3', 'inputs': {
            'model': [previous, 0], 'shift': 5.0}}
        workflow['slg'] = {'class_type': 'SkipLayerGuidanceDiTSimple', 'inputs': {
            'model': ['sampling', 0], 'double_layers': '', 'single_layers': '22',
            'start_percent': 0.0, 'end_percent': 1.0}}
        previous = 'slg'
    if family == 'flux':
        sampler_cfg = 1.0
        workflow['guidance'] = {'class_type': 'FluxGuidance', 'inputs': {
            'conditioning': positive, 'guidance': cfg}}
        positive = ['guidance', 0]
        # Schnell has its own native sampling shift and ignores dev guidance.
        if 'schnell' not in resolved['diffusion_model'].lower():
            workflow['sampling'] = {'class_type': 'ModelSamplingFlux', 'inputs': {
                'model': [previous, 0], 'max_shift': 1.15, 'base_shift': 0.5,
                'width': width, 'height': height}}
            previous = 'sampling'
        elif steps_defaulted:
            steps = 4
    workflow['7'] = {'class_type': 'KSampler', 'inputs': {
        'model': [previous, 0], 'positive': positive, 'negative': negative_link,
        'latent_image': ['6', 0], 'seed': parsed_seed, 'steps': steps,
        'cfg': sampler_cfg, 'sampler_name': sampler or defaults['sampler'],
        'scheduler': scheduler or defaults['scheduler'], 'denoise': 1.0}}
    workflow['8'] = {'class_type': 'VAEDecode', 'inputs': {
        'samples': ['7', 0], 'vae': ['3', 0]}}
    workflow['9'] = {'class_type': 'SaveImage', 'inputs': {
        'images': ['8', 0], 'filename_prefix': filename_prefix}}
    if available_classes is not None:
        missing = sorted({n['class_type'] for n in workflow.values()} - set(available_classes))
        if missing:
            raise ValueError('Update ComfyUI: missing generation nodes: ' + ', '.join(missing))
    return workflow


# --- Ideogram 4.6 -------------------------------------------------------------
# The graphs of ComfyUI's two official templates (Comfy-Org/workflow_templates,
# image_ideogram_4_6_text_to_image.json and image_ideogram_4_6_image_edit.json),
# written in API format with LDS's sizes and files:
#   * the Qwen3-VL text encoder WITHOUT a LoRA encodes the caption; the magic prompt
#     LoRA (strength_model 0, strength_clip 1) only feeds Ideogram46MagicPrompt;
#   * no CFG and no negative: BasicGuider, euler, Ideogram4Scheduler (12 steps,
#     mu 1.25, std 2.25, alpha 0.25) and SamplerCustomAdvanced;
#   * an edit passes the source, then the references, in the same order to
#     ReferenceMultiLatent (with its VAE: without one, references are ignored in
#     silence) and to the magic prompt; Ideogram46Snapback gets the source alone.
# LDS sizes every picture on the 32-pixel grid itself (Lanczos) before it reaches
# ComfyUI, which the edit template asks for ("Resize every image to the 32 pixel grid
# first"), so ReferenceMultiLatent keeps those sizes and the Snapback compares a
# result drawn on the grid of its own reference.
IDEOGRAM_FAMILY = 'ideogram46'
IDEOGRAM_CAPTION_NODE = 'ideogram_caption'
IDEOGRAM_TIER_PIXELS = {'fast': 1 * 1024**2, 'standard': 2 * 1024**2,
                        'hq': 3 * 1024**2, 'max': 4 * 1024**2}
# The scheduler's and the latent's own bounds (Ideogram4Scheduler: 256 to 8192).
IDEOGRAM_MAX_SIDE = 8192
IDEOGRAM_MIN_SCHEDULER_SIDE = 256


def _ideogram_ratio(aspect):
    """(w, h) of a Studio format written 'W:H'; square for anything else."""
    match = re.fullmatch(r'(\d{1,3}):(\d{1,3})', str(aspect or ''))
    if match and int(match[1]) and int(match[2]):
        return int(match[1]), int(match[2])
    return 1, 1


def ideogram_dims(aspect='1:1', tier='standard', multiplier=1.0):
    """A text-to-image canvas: the Studio ratio at the tier's megapixels (1 MP =
    1024², like ComfyUI's Resolution Selector), on the nearest 32-pixel multiple."""
    from .resolution import clamp_multiplier
    rw, rh = _ideogram_ratio(aspect)
    pixels = (IDEOGRAM_TIER_PIXELS.get(tier, IDEOGRAM_TIER_PIXELS['standard'])
              * clamp_multiplier(multiplier) ** 2)
    height = math.sqrt(pixels * rh / rw)
    width = height * rw / rh
    # Rounded exactly as Resolution Selector rounds (Python's round, like the template).
    return tuple(min(IDEOGRAM_MAX_SIDE, max(32, round(v / 32) * 32)) for v in (width, height))


def ideogram_grid_size(width, height, megapixels=None):
    """The size a picture takes on the 32-pixel grid: its own size floored to the
    grid ('keep resolution', which Ideogram46Snapback resizes back to the source),
    or `megapixels` with its proportions (ReferenceMultiLatent's 'resize')."""
    if width <= 0 or height <= 0:
        raise ValueError('Ideogram 4.6 picture has no size')
    if megapixels is not None:
        scale = math.sqrt(float(megapixels) * 1024 * 1024 / (width * height))
        width, height = width * scale, height * scale
        cap = min(1.0, IDEOGRAM_MAX_SIDE / width, IDEOGRAM_MAX_SIDE / height)
        return tuple(max(32, int(math.floor(v * cap / 32 + 0.5)) * 32) for v in (width, height))
    return tuple(min(IDEOGRAM_MAX_SIDE // 32 * 32, max(32, int(v) // 32 * 32)) for v in (width, height))


def ideogram_fade(width, height):
    """The soft edge inside an inpaint's mask: 1/128 of the short side, 2 to 31 pixels.
    The paste's alpha rises from 0 at the mask's edge to 1 at twice that inside it."""
    return max(2, min(31, round(min(int(width), int(height)) / 128)))


def _ideogram_inpaint(graph, edited, edited_name, source_name, source_size, sampled_size):
    """Paste an inpaint's render on its source, through the mask, with a fade inside it.

    The sampler already held the source's latents outside the mask (SetLatentNoiseMask,
    so KSamplerX0Inpaint puts the noised source back there after every step), with the
    clean source as the model's reference. The decoded picture, scaled to the source's
    size, goes back through the mask eroded then blurred and multiplied by the mask
    itself: exactly 0 outside it, so every pixel there keeps the source's value, and a
    soft edge inside it. Extend and Reframe paste the same way on their canvas.
    Returns the link to save."""
    destination = edited
    if source_name and str(source_name) != str(edited_name):
        graph['inpaint_source'] = {'class_type': 'LoadImage', 'inputs': {'image': str(source_name)}}
        destination = ['inpaint_source', 0]
    width, height = (int(side) for side in source_size)
    render = ['decode', 0]
    if (width, height) != tuple(int(side) for side in sampled_size):
        graph['inpaint_scale'] = {'class_type': 'ImageScale', 'inputs': {
            'image': render, 'upscale_method': 'lanczos', 'width': width, 'height': height,
            'crop': 'disabled'}}
        render = ['inpaint_scale', 0]
    fade = ideogram_fade(width, height)
    graph['inpaint_inner'] = {'class_type': 'GrowMask', 'inputs': {
        'mask': ['inpaint_mask', 0], 'expand': -fade, 'tapered_corners': True}}
    graph['inpaint_soft'] = {'class_type': 'ImageBlur', 'inputs': {
        'image': ['inpaint_inner', 0], 'blur_radius': fade, 'sigma': min(10.0, max(0.1, fade / 2))}}
    graph['inpaint_alpha'] = {'class_type': 'MaskComposite', 'inputs': {
        'destination': ['inpaint_soft', 0], 'source': ['inpaint_mask', 0], 'x': 0, 'y': 0,
        'operation': 'multiply'}}
    graph['inpaint_paste'] = {'class_type': 'ImageCompositeMasked', 'inputs': {
        'destination': destination, 'source': render, 'x': 0, 'y': 0, 'resize_source': False,
        'mask': ['inpaint_alpha', 0]}}
    return ['inpaint_paste', 0]


def ideogram_trigger_guard(trigger):
    """(pattern, replacement) that put `trigger` in a caption that lacks it.

    Read with re.sub(pattern, replacement, caption, count=1, flags=re.IGNORECASE),
    as ComfyUI's RegexReplace node reads them. A caption already holding the trigger
    as a whole word stays as it is. Otherwise the trigger opens the caption's
    high-level description (or instruction, for an edit) inside the magic prompt's
    JSON, or the whole text when there is no such field."""
    word = r'(?<![0-9A-Za-z])' + re.escape(trigger) + r'(?![0-9A-Za-z])'
    pattern = (r'^(?![\s\S]*?' + word + r')'
               r'((?:[\s\S]*?"high_level_(?:description|instruction)"\s*:\s*")?)')
    spelled = json.dumps(trigger, ensure_ascii=False)[1:-1].replace('\\', '\\\\')
    return pattern, r'\g<1>' + spelled + ', '


def ensure_ideogram_triggers(caption, triggers):
    """`caption` with every trigger in it, as the graph's RegexReplace nodes make it."""
    text = str(caption)
    for trigger in reversed(list(triggers or ())):
        pattern, replacement = ideogram_trigger_guard(trigger)
        text = re.sub(pattern, replacement, text, count=1, flags=re.IGNORECASE)
    return text


def build_ideogram46_workflow(*, assets, prompt, seed, width, height, options,
                              images=(), snapback_reference=None, mask=None,
                              caption=None, loras=(), allowed_loras=(), triggers=(), source_size=None,
                              canvas=None, filename_prefix='LDS'):
    """One Ideogram 4.6 cell, text to image or image edit.

    `assets` holds the server-resolved file names (diffusion_model, text_encoder,
    magic_prompt, vae). `options` is ideogram_studio.normalize_options(). `images`
    are staged ComfyUI input names already on the 32-pixel grid, the picture being
    edited first; `snapback_reference` is the staged source the Snapback restores
    from, `mask` a staged white-on-black picture of the areas that always keep the
    edit. `caption` replays the caption a finished picture used: the magic prompt
    does not run again and that exact text is sampled.
    `loras` ([{filename, strength}], each in `allowed_loras`) load on the diffusion
    model in order, after the build (LoraLoaderModelOnly); the magic prompt adapter
    stays alone on the text encoder branch. An inpaint (an edit with Inpaint on and
    a `mask`, staged `source_size` big like `snapback_reference`) is described at
    _ideogram_inpaint. `triggers` are the LoRA trigger words
    the prompt carries: one RegexReplace per trigger puts back in the caption every
    trigger the magic prompt dropped, before it is shown, kept and encoded.
    (width, height) is the sampled size: the canvas, or the edit's grid size.

    Text to image with `images` reads them as references (ReferenceMultiLatent with
    its VAE, and the magic prompt) and still draws on an empty canvas of that size.
    An edit's `operation` (ideogram_studio.OPERATIONS) picks its graph:
      * extend / reframe: `canvas` is the staged picture with its new space (on the
        grid), sampled from noise inside `mask` (the new space and a short overlap)
        while the canvas's latents hold everywhere else, with the clean picture as
        the reference; the render is pasted like an inpaint on `snapback_reference`,
        the canvas at `source_size`;
      * remix: the picture's own latents noised to `remix_strength` of the schedule,
        then sampled, its references (and the picture as one) only with
        `remix_reference`; the result keeps `source_size`."""
    unet = _safe_name(assets.get('diffusion_model'), 'Ideogram 4.6 model')
    text_encoder = _safe_name(assets.get('text_encoder'), 'Ideogram 4.6 text encoder')
    vae = _safe_name(assets.get('vae'), 'Ideogram 4.6 VAE')
    edit = options['mode'] == 'edit'
    if edit and not images:
        raise ValueError('Import the image to edit')
    operation = (options.get('operation') or 'edit') if edit else None
    fill = operation in ('extend', 'reframe')
    if fill and not (canvas and mask):
        raise ValueError('Extend and Reframe need their canvas and its mask')
    width, height = int(width), int(height)
    seed = int(seed) % 2**64
    if not isinstance(loras, (list, tuple)):
        raise ValueError('LoRAs must be a list')
    triggers = [str(t).strip() for t in (triggers or ()) if str(t or '').strip()]
    graph = {
        'unet': {'class_type': 'UNETLoader', 'inputs': {'unet_name': unet, 'weight_dtype': 'default'}},
        'clip': {'class_type': 'CLIPLoader', 'inputs': {
            'clip_name': text_encoder, 'type': 'ideogram4', 'device': 'default'}},
        'vae': {'class_type': 'VAELoader', 'inputs': {'vae_name': vae}},
    }
    model = ['unet', 0]
    for index, item in enumerate(loras):
        if not isinstance(item, dict):
            raise ValueError('Invalid LoRA selection')
        name = _safe_name(item.get('filename'), 'LoRA')
        if name not in (allowed_loras or ()):
            raise ValueError('Unknown LoRA for Ideogram 4.6')
        key = f'lora_{index}'
        graph[key] = {'class_type': 'LoraLoaderModelOnly', 'inputs': {
            'model': model, 'lora_name': name,
            'strength_model': _number(item.get('strength'), 1.0, -2.0, 6.0, 'LoRA strength')}}
        model = [key, 0]
    pictures = []
    for index, name in enumerate(images):
        key = f'image_{index + 1}'
        graph[key] = {'class_type': 'LoadImage', 'inputs': {'image': str(name)}}
        pictures.append([key, 0])
    # The pictures the model and the magic prompt read: all of them, except for a
    # remix that lets its picture go (it then only starts the sampling).
    references = [] if operation == 'remix' and not options.get('remix_reference') else pictures
    if caption is not None:
        text = ensure_ideogram_triggers(caption, triggers)
    elif options['magic_prompt']:
        graph['magic_prompt_lora'] = {'class_type': 'LoraLoader', 'inputs': {
            'model': ['unet', 0], 'clip': ['clip', 0],
            'lora_name': _safe_name(assets.get('magic_prompt'), 'Ideogram 4.6 magic prompt adapter'),
            'strength_model': 0.0, 'strength_clip': 1.0}}
        rewrite = {'clip': ['magic_prompt_lora', 1], 'prompt': str(prompt or ''),
                   'width': width, 'height': height,
                   'seed': (seed if options.get('mp_seed') is None else int(options['mp_seed'])) % 2**64,
                   'max_length': options['max_length'], 'temperature': options['temperature'],
                   'top_k': options['top_k'], 'top_p': options['top_p']}
        for index, link in enumerate(references, 1):
            rewrite[f'images.image{index}'] = link
        graph['magic_prompt'] = {'class_type': 'Ideogram46MagicPrompt', 'inputs': rewrite}
        written = ['magic_prompt', 0]
        # Last trigger first: each one opens the description, so they read in order.
        for index, trigger in enumerate(reversed(triggers)):
            pattern, replacement = ideogram_trigger_guard(trigger)
            key = f'magic_prompt_trigger_{index}'
            graph[key] = {'class_type': 'RegexReplace', 'inputs': {
                'string': written, 'regex_pattern': pattern, 'replace': replacement,
                'case_insensitive': True, 'multiline': False, 'dotall': False, 'count': 1}}
            written = [key, 0]
        # The caption the model really reads, kept by the Studio when the job finishes.
        graph[IDEOGRAM_CAPTION_NODE] = {'class_type': 'PreviewAny', 'inputs': {'source': written}}
        text = [IDEOGRAM_CAPTION_NODE, 0]
    else:
        text = str(prompt or '')
    graph['encode'] = {'class_type': 'CLIPTextEncode', 'inputs': {'text': text, 'clip': ['clip', 0]}}
    conditioning, latent = ['encode', 0], None
    if references:
        reference = {'positive': ['encode', 0], 'vae': ['vae', 0], 'resolution': 'keep resolution'}
        for index, link in enumerate(references):
            reference[f'images.image{index}'] = link
        graph['reference'] = {'class_type': 'ReferenceMultiLatent', 'inputs': reference}
        conditioning = ['reference', 0]
    if edit and references:
        latent = ['reference', 2]
    elif not edit:
        graph['latent'] = {'class_type': 'EmptyFlux2LatentImage', 'inputs': {
            'width': width, 'height': height, 'batch_size': 1}}
        latent = ['latent', 0]
    inpaint = bool(edit and mask and (fill or (operation == 'edit' and options.get('inpaint'))))
    if inpaint:
        # The source's own latents (Extend, Reframe: the canvas's), held outside the
        # mask at every step.
        pixels = pictures[0]
        if fill:
            graph['canvas'] = {'class_type': 'LoadImage', 'inputs': {'image': str(canvas)}}
            pixels = ['canvas', 0]
        graph['inpaint_encode'] = {'class_type': 'VAEEncode', 'inputs': {'pixels': pixels, 'vae': ['vae', 0]}}
        graph['inpaint_mask'] = {'class_type': 'LoadImageMask', 'inputs': {'image': str(mask), 'channel': 'red'}}
        graph['inpaint_latent'] = {'class_type': 'SetLatentNoiseMask', 'inputs': {
            'samples': ['inpaint_encode', 0], 'mask': ['inpaint_mask', 0]}}
        latent = ['inpaint_latent', 0]
    elif operation == 'remix':
        # The whole picture's latents start the sampling, noised to the strength.
        graph['remix_encode'] = {'class_type': 'VAEEncode', 'inputs': {'pixels': pictures[0], 'vae': ['vae', 0]}}
        latent = ['remix_encode', 0]
    graph['guider'] = {'class_type': 'BasicGuider', 'inputs': {'model': model, 'conditioning': conditioning}}
    graph['sampler'] = {'class_type': 'KSamplerSelect', 'inputs': {'sampler_name': options['sampler']}}
    graph['noise'] = {'class_type': 'RandomNoise', 'inputs': {'noise_seed': seed}}
    graph['sigmas'] = {'class_type': 'Ideogram4Scheduler', 'inputs': {
        'steps': options['steps'],
        'width': min(IDEOGRAM_MAX_SIDE, max(IDEOGRAM_MIN_SCHEDULER_SIDE, width)),
        'height': min(IDEOGRAM_MAX_SIDE, max(IDEOGRAM_MIN_SCHEDULER_SIDE, height)),
        'mu': options['mu'], 'std': options['std'], 'alpha': options['alpha']}}
    sigmas = ['sigmas', 0]
    # Force = the share of the schedule that runs, from the source noised to its
    # first step; at least one step always runs. Extend and Reframe draw their new
    # space from scratch (the whole schedule).
    strength = (options['denoise'] if inpaint and not fill
                else options['remix_strength'] if operation == 'remix' else None)
    if strength is not None:
        steps = options['steps']
        force = strength if round(steps * strength) >= 1 else 1.0 / steps
        key = 'remix_sigmas' if operation == 'remix' else 'inpaint_sigmas'
        graph[key] = {'class_type': 'SplitSigmasDenoise', 'inputs': {'sigmas': ['sigmas', 0], 'denoise': force}}
        sigmas = [key, 1]
    graph['sample'] = {'class_type': 'SamplerCustomAdvanced', 'inputs': {
        'noise': ['noise', 0], 'guider': ['guider', 0], 'sampler': ['sampler', 0],
        'sigmas': sigmas, 'latent_image': latent}}
    graph['decode'] = {'class_type': 'VAEDecode', 'inputs': {'samples': ['sample', 0], 'vae': ['vae', 0]}}
    final = ['decode', 0]
    if inpaint:
        final = _ideogram_inpaint(graph, ['canvas', 0] if fill else pictures[0], canvas if fill else images[0],
                                  snapback_reference, source_size or (width, height), (width, height))
    elif operation == 'remix':
        if source_size and tuple(int(side) for side in source_size) != (width, height):
            graph['remix_scale'] = {'class_type': 'ImageScale', 'inputs': {
                'image': final, 'upscale_method': 'lanczos', 'width': int(source_size[0]),
                'height': int(source_size[1]), 'crop': 'disabled'}}
            final = ['remix_scale', 0]
    elif edit and options['snapback']:
        source = pictures[0]
        if snapback_reference and str(snapback_reference) != str(images[0]):
            graph['snapback_source'] = {'class_type': 'LoadImage', 'inputs': {'image': str(snapback_reference)}}
            source = ['snapback_source', 0]
        snap = {'image': ['decode', 0], 'reference': source,
                'change_threshold': options['change_threshold'], 'blur': options['blur'],
                'feather': options['feather'], 'shade_match': options['shade_match']}
        if mask:
            graph['snapback_mask'] = {'class_type': 'LoadImageMask', 'inputs': {
                'image': str(mask), 'channel': 'red'}}
            snap['mask'] = ['snapback_mask', 0]
        graph['snapback'] = {'class_type': 'Ideogram46Snapback', 'inputs': snap}
        final = ['snapback', 0]
    graph['save'] = {'class_type': 'SaveImage', 'inputs': {'images': final, 'filename_prefix': filename_prefix}}
    return graph
