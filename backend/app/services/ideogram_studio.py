"""Ideogram 4.6 in the LDS Studio: options, builds, staged pictures and the caption
each picture used.

Generation and image edit with the open 4.6 Dev weights, run by the local ComfyUI
(utils.trained_image_workflows.build_ideogram46_workflow). Pictures are the Studio's
user-owned pictures (studio_pictures: import, gallery and store).
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import os
import re
from pathlib import Path

from PIL import Image

from ..utils.trained_image_workflows import (IDEOGRAM_CAPTION_NODE, IDEOGRAM_FAMILY, IDEOGRAM_MAX_SIDE,
                                             IDEOGRAM_SCHEDULER_ALPHA, ideogram_fade, ideogram_grid_size)

FAMILY = IDEOGRAM_FAMILY
REPO = 'ideogram-ai/Ideogram-4.6-dev-Comfy'
SOURCE_URL = f'https://huggingface.co/{REPO}'
LICENSE_URL = f'{SOURCE_URL}/blob/main/model_licenses/LICENSE-IDEOGRAM-4-6-NON-COMMERCIAL'
# Ideogram46MagicPrompt reads image1..image50; the picture being edited is the first.
MAX_IMAGES = 50
MAX_CAPTION_CHARS = 65536
FINGERPRINT_CHARS = 32
# The official 4.6 profile (ComfyUI templates and Ideogram46MagicPrompt's LoRA settings).
DEFAULTS = {
    'mode': 't2i', 'magic_prompt': True, 'mp_seed': None,
    'temperature': 0.7, 'top_k': 20, 'top_p': 0.8, 'max_length': 8192,
    'steps': 12, 'mu': 1.25, 'std': 2.25, 'alpha': 0.25, 'sampler': 'euler',
    'reference_resolution': 'keep', 'reference_megapixels': 1.0,
    'snapback': True, 'change_threshold': 15.0, 'blur': 8.0, 'feather': 60.0, 'shade_match': True,
    # With a painted mask: regenerate that area only, from scratch at force 1.0.
    'inpaint': True, 'denoise': 1.0,
    # What Edit image does with its picture: change it (the prompt), extend its frame,
    # reframe it to the Studio's format, or remix it into variants (see OPERATIONS).
    'operation': 'edit',
    'extend_top': 0, 'extend_bottom': 0, 'extend_left': 0, 'extend_right': 0,
    'anchor': 'center',
    'remix_strength': 0.6, 'remix_reference': False,
}
# edit: the prompt changes the picture (with its mask, Snapback and inpaint);
# extend: the frame grows by the four margins, the picture's pixels stay as they are;
# reframe: the picture fits inside the Studio's format canvas, the rest is drawn;
# remix: a variant of the whole picture, its strength = the share of the schedule that runs.
OPERATIONS = ('edit', 'extend', 'reframe', 'remix')
ANCHORS = ('center', 'top', 'bottom', 'left', 'right', 'top-left', 'top-right', 'bottom-left', 'bottom-right')
EXTEND_SIDES = ('extend_top', 'extend_bottom', 'extend_left', 'extend_right')
# The nodes' own bounds (Ideogram4Scheduler, Ideogram46MagicPrompt, Ideogram46Snapback,
# ReferenceMultiLatent's megapixels).
LIMITS = {
    'temperature': (0.0, 2.0), 'top_k': (0, 1000), 'top_p': (0.0, 1.0), 'max_length': (1, 32768),
    'steps': (1, 200), 'mu': (-10.0, 10.0), 'std': (0.1, 5.0), 'alpha': (0.0, 2.0),
    'reference_megapixels': (0.01, 16.0),
    'change_threshold': (0.0, 255.0), 'blur': (0.0, 64.0), 'feather': (0.0, 512.0),
    'denoise': (0.01, 1.0),
    # The model's own side limit (Ideogram4Scheduler and the latent: 8192).
    **{side: (0, 8192) for side in EXTEND_SIDES},
    'remix_strength': (0.01, 1.0),
}
_INTEGERS = {'top_k', 'max_length', 'steps', *EXTEND_SIDES}
SAMPLERS = ('euler', 'euler_ancestral', 'heun', 'dpmpp_2m', 'dpmpp_2m_sde', 'dpmpp_sde',
            'res_multistep', 'uni_pc', 'deis', 'lcm')
# The 80 GB build: both files swap together, installed on request only.
INT8_MODEL = 'ideogram_4.6_int8_convrot.safetensors'
BF16_MODEL = 'ideogram_4.6_bf16.safetensors'
BF16_TEXT_ENCODER = 'qwen3vl_8b_bf16.safetensors'
BF16_MODEL_BYTES = 18563372656
BF16_TEXT_ENCODER_BYTES = 17534334616
BF16_MODEL_ACTION = 'studio_ideogram46_bf16_diffusion_model'
BF16_TEXT_ENCODER_ACTION = 'studio_ideogram46_bf16_text_encoder'
BUILD_LABELS = {INT8_MODEL: 'INT8 · 24 GB card', BF16_MODEL: 'BF16 · 80 GB card'}


def _basename(name):
    return Path(str(name or '').replace('\\', '/')).name.casefold()


def is_bf16(model_name):
    return _basename(model_name) == BF16_MODEL.casefold()


def build_label(model_name):
    """The base selector's label for an Ideogram 4.6 file, None for another name."""
    for filename, label in BUILD_LABELS.items():
        if _basename(model_name) == filename.casefold():
            return label
    return None


def _installed(kind, filename):
    from . import comfy_model_paths, model_integrity
    for name, path in comfy_model_paths.list_models(kind):
        if _basename(name) == filename.casefold():
            if not model_integrity.validate_model_file(path).get('blocking'):
                return name
    return None


def bf16_text_encoder():
    return _installed('text_encoders', BF16_TEXT_ENCODER)


def paired_text_encoder(model_name, default):
    """The BF16 model loads the BF16 text encoder, the INT8 model `default`."""
    if is_bf16(model_name):
        return bf16_text_encoder() or BF16_TEXT_ENCODER
    return default


def complete_builds(names):
    """The base files the Studio offers: the BF16 model only with its text encoder."""
    keep_bf16 = bool(bf16_text_encoder())
    return [name for name in names if keep_bf16 or not is_bf16(name)]


def bf16_downloads():
    common = {'legacy_names': (), 'min_bytes': 1024**3}
    return {
        BF16_MODEL_ACTION: {
            **common, 'url': f'https://huggingface.co/{REPO}/resolve/main/diffusion_models/{BF16_MODEL}',
            'dest': ('diffusion_models', FAMILY, BF16_MODEL), 'label': 'Ideogram 4.6 BF16',
            'min_free_gb': math.ceil(BF16_MODEL_BYTES / 1024**3) + 1,
            'expected_bytes': BF16_MODEL_BYTES, 'gated': True, 'license_url': SOURCE_URL},
        BF16_TEXT_ENCODER_ACTION: {
            **common, 'url': f'https://huggingface.co/Comfy-Org/Qwen3-VL/resolve/main/text_encoders/{BF16_TEXT_ENCODER}',
            'dest': ('text_encoders', BF16_TEXT_ENCODER), 'label': 'Qwen3-VL 8B BF16',
            'min_free_gb': math.ceil(BF16_TEXT_ENCODER_BYTES / 1024**3) + 1,
            'expected_bytes': BF16_TEXT_ENCODER_BYTES, 'gated': False,
            'license_url': 'https://huggingface.co/Comfy-Org/Qwen3-VL'},
    }


def capabilities():
    missing = [action for action, present in (
        (BF16_MODEL_ACTION, _installed('diffusion_models', BF16_MODEL)),
        (BF16_TEXT_ENCODER_ACTION, bf16_text_encoder())) if not present]
    return {'defaults': dict(DEFAULTS),
            'limits': {'max_images': MAX_IMAGES, **{key: list(value) for key, value in LIMITS.items()}},
            'samplers': list(SAMPLERS),
            'bf16': {'installed': not missing, 'actions': missing,
                     'size_bytes': (BF16_MODEL_BYTES if BF16_MODEL_ACTION in missing else 0)
                                   + (BF16_TEXT_ENCODER_BYTES if BF16_TEXT_ENCODER_ACTION in missing else 0),
                     'source_url': SOURCE_URL},
            'license_url': LICENSE_URL, 'source_url': SOURCE_URL}


def read_options(value):
    """A cell's stored options as a dict, None when absent or unreadable."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (ValueError, TypeError):
            return None
    return value if isinstance(value, dict) else None


def _number(value, key):
    low, high = LIMITS[key]
    if isinstance(value, bool):
        raise ValueError(f'Ideogram 4.6 {key.replace("_", " ")} must be a number')
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f'Ideogram 4.6 {key.replace("_", " ")} must be a number') from None
    if not math.isfinite(number) or number < low or number > high:
        raise ValueError(f'Ideogram 4.6 {key.replace("_", " ")} must be between {low} and {high}')
    if key in _INTEGERS:
        if not number.is_integer():
            raise ValueError(f'Ideogram 4.6 {key.replace("_", " ")} must be a whole number')
        return int(number)
    return number


def _flag(value, key):
    if type(value) is not bool:
        raise ValueError(f'Choose whether Ideogram 4.6 uses {key.replace("_", " ")}')
    return value


def _picture_id(item):
    picture = item.get('id') if isinstance(item, dict) else None
    if not isinstance(picture, str) or not re.fullmatch(r'[a-f0-9]{64}', picture):
        raise ValueError('Invalid Ideogram 4.6 picture')
    return picture


def normalize_options(value, user_id=None):
    """Checked Ideogram 4.6 options, every key spelled out (the stored copy replays
    as it ran). With `user_id`, the pictures must exist in that user's store."""
    value = read_options(value) if isinstance(value, str) else value
    if value is None:
        value = {}
    if not isinstance(value, dict):
        raise ValueError('Invalid Ideogram 4.6 settings')
    def get(key):
        return value[key] if value.get(key) is not None else DEFAULTS[key]
    mode = get('mode')
    if mode not in ('t2i', 'edit'):
        raise ValueError('Choose Text to image or Edit image for Ideogram 4.6')
    options = {'mode': mode, 'magic_prompt': _flag(get('magic_prompt'), 'magic_prompt')}
    mp_seed = value.get('mp_seed')
    if mp_seed is not None:
        if isinstance(mp_seed, bool) or not isinstance(mp_seed, int) or not 0 <= mp_seed < 2**64:
            raise ValueError('The magic prompt seed must be a whole number from 0')
    options['mp_seed'] = mp_seed
    for key in ('temperature', 'top_k', 'top_p', 'max_length', 'steps', 'mu', 'std', 'alpha'):
        options[key] = _number(get(key), key)
    sampler = get('sampler')
    if sampler not in SAMPLERS:
        raise ValueError('Choose a supported sampler for Ideogram 4.6')
    options['sampler'] = sampler
    references = value.get('references') or []
    if not isinstance(references, list) or len(references) > MAX_IMAGES:
        raise ValueError(f'Ideogram 4.6 reads up to {MAX_IMAGES} pictures')
    # Text to image reads its pictures as references only (a character, objects, a
    # style) and draws a new picture on the format's canvas.
    if mode == 'edit' and not references:
        raise ValueError('Import the image to edit')
    ids = [_picture_id(item) for item in references]
    resolution = get('reference_resolution')
    if resolution not in ('keep', 'resize'):
        raise ValueError('Choose Keep or Resize for the reference pictures')
    options.update({
        'references': [{'id': picture} for picture in ids], 'reference_resolution': resolution,
        'reference_megapixels': _number(get('reference_megapixels'), 'reference_megapixels'),
        'snapback': _flag(get('snapback'), 'snapback'),
        'change_threshold': _number(get('change_threshold'), 'change_threshold'),
        'blur': _number(get('blur'), 'blur'), 'feather': _number(get('feather'), 'feather'),
        'shade_match': _flag(get('shade_match'), 'shade_match'), 'mask': None})
    # A copy stored before Inpaint existed (it spells out 'snapback', not 'inpaint')
    # replays as it ran: its painted mask fed the Snapback.
    legacy = value.get('inpaint') is None and 'snapback' in value
    options['inpaint'] = False if legacy else _flag(get('inpaint'), 'inpaint')
    options['denoise'] = _number(get('denoise'), 'denoise')
    # A copy stored before the operations existed is a plain edit.
    operation = get('operation') if mode == 'edit' else 'edit'
    if operation not in OPERATIONS:
        raise ValueError('Choose Edit, Extend, Reframe or Remix for Ideogram 4.6')
    anchor = get('anchor')
    if anchor not in ANCHORS:
        raise ValueError('Choose where the picture sits in the new frame')
    options.update({'operation': operation, **{side: _number(get(side), side) for side in EXTEND_SIDES},
                    'anchor': anchor, 'remix_strength': _number(get('remix_strength'), 'remix_strength'),
                    'remix_reference': _flag(get('remix_reference'), 'remix_reference')})
    if operation == 'extend' and not any(options[side] for side in EXTEND_SIDES):
        raise ValueError('Set how many pixels to add on at least one side of the picture')
    mask = value.get('mask')
    # Extend, Reframe and Remix draw their own areas: a painted mask belongs to an edit.
    if mask is not None and mode == 'edit' and operation == 'edit':
        options['mask'] = {'id': _picture_id(mask)}
    if user_id is not None:
        from .studio_pictures import reference_path
        for picture in ids + ([options['mask']['id']] if options['mask'] else []):
            reference_path(user_id, picture)
    # The caption a finished picture used, and what it was written for (set by the
    # Studio when the job ends): a replay of the same request samples it as is.
    caption, written_for = value.get('caption'), value.get('caption_for')
    if (isinstance(caption, str) and caption.strip() and isinstance(written_for, str)
            and re.fullmatch(r'[a-f0-9]{%d}' % FINGERPRINT_CHARS, written_for)):
        options['caption'] = caption.strip()[:MAX_CAPTION_CHARS]
        options['caption_for'] = written_for
    return options


def comparison_identity(value):
    """What makes two Ideogram cells the same experiment, apart from seed and sampling."""
    options = read_options(value) or {}
    references = options.get('references') if isinstance(options.get('references'), list) else []
    mask = options.get('mask') if isinstance(options.get('mask'), dict) else {}
    identity = ['ideogram', options.get('mode'), options.get('magic_prompt'),
                [item.get('id') for item in references if isinstance(item, dict)], mask.get('id')]
    # Only an inpaint adds its force, only an operation its own settings: every
    # earlier key stays the same.
    if inpaints(options):
        identity += ['inpaint', options.get('denoise')]
    kind = operation_of(options)
    if kind == 'extend':
        identity += ['extend', [options.get(side) for side in EXTEND_SIDES]]
    elif kind == 'reframe':
        identity += ['reframe', options.get('anchor')]
    elif kind == 'remix':
        identity += ['remix', options.get('remix_strength'), options.get('remix_reference')]
    return identity


def operation_of(options):
    """What an edit does with its picture (OPERATIONS); None for text to image."""
    if options.get('mode') != 'edit':
        return None
    return options.get('operation') if options.get('operation') in OPERATIONS else 'edit'


def inpaints(options):
    """True when an edit regenerates its painted mask only (the rest stays as it was)."""
    return bool(operation_of(options) == 'edit' and options.get('mask') and options.get('inpaint'))


def fills(options):
    """True when an edit draws a new area around its picture (Extend, Reframe)."""
    return operation_of(options) in ('extend', 'reframe')


def remix_references(options):
    """True when a remix keeps its picture as the model's reference."""
    return operation_of(options) == 'remix' and bool(options.get('remix_reference'))


def magic_prompt_seed(options, seed):
    return (int(seed) if options.get('mp_seed') is None else int(options['mp_seed'])) % 2**64


def fingerprint(options, prompt, seed, width, height):
    """What a magic prompt caption was written from: the request, its pictures, the
    rewriter's settings and seed, and the canvas ratio it was told (text to image)."""
    ratio = ''
    if options.get('mode') != 'edit' and width and height:
        divisor = math.gcd(int(width), int(height)) or 1
        ratio = f'{int(width) // divisor}:{int(height) // divisor}'
    payload = [options.get('mode'), str(prompt or ''),
               [item.get('id') for item in options.get('references') or [] if isinstance(item, dict)],
               magic_prompt_seed(options, seed), options.get('temperature'), options.get('top_k'),
               options.get('top_p'), options.get('max_length'), ratio]
    # An operation other than a plain edit writes its own caption (a remix without
    # its reference rewrites the prompt as text to image); a plain edit keeps its key.
    kind = operation_of(options)
    if kind not in (None, 'edit'):
        payload.append([kind, remix_references(options)])
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:FINGERPRINT_CHARS]


def replay_caption(options, prompt, seed, width, height):
    """The stored caption when it was written for this very request, else None."""
    if not options.get('magic_prompt') or not options.get('caption'):
        return None
    if options.get('caption_for') != fingerprint(options, prompt, seed, width, height):
        return None
    return options['caption']


def caption_from_history(entry):
    """The caption a finished job sampled (its PreviewAny output), or None."""
    try:
        value = entry['outputs'][IDEOGRAM_CAPTION_NODE]['text']
    except (KeyError, TypeError):
        return None
    text = value[0] if isinstance(value, (list, tuple)) and value else value
    if not isinstance(text, str) or not text.strip():
        return None
    return text.strip()[:MAX_CAPTION_CHARS]


def _user_key(user_id):
    return hashlib.sha256(str(user_id).encode()).hexdigest()[:12]


def _stage(user_id, picture_id, size, input_dir, suffix, resample=Image.Resampling.LANCZOS):
    """Stage one stored picture into ComfyUI's input folder at `size` (Lanczos)."""
    from ..utils.comfy_fs import stage_input_image
    from .studio_pictures import reference_path
    path = reference_path(user_id, picture_id)
    name = f'lds_ideogram_{_user_key(user_id)}_{picture_id[:24]}_{suffix}.png'
    with Image.open(path) as picture:
        picture.load()
        if size is not None and picture.size != tuple(size):
            buffer = io.BytesIO()
            picture.convert('RGB').resize(tuple(size), resample).save(buffer, 'PNG')
            buffer.seek(0)
            return os.path.basename(stage_input_image(buffer, name, input_dir))
    return os.path.basename(stage_input_image(str(path), name, input_dir))


def _anchored(free, anchor, start, end):
    return 0 if start in anchor else free if end in anchor else free // 2


def extend_layout(source_size, options):
    """(canvas size, picture box) of an Extend: the picture at its own size, the four
    margins around it."""
    width, height = (int(side) for side in source_size)
    left, top = options['extend_left'], options['extend_top']
    canvas = (width + left + options['extend_right'], height + top + options['extend_bottom'])
    if max(canvas) > IDEOGRAM_MAX_SIDE:
        raise ValueError(f'The extended picture would be {canvas[0]}×{canvas[1]}: Ideogram 4.6 '
                         f'draws up to {IDEOGRAM_MAX_SIDE} pixels a side')
    return canvas, (left, top, width, height)


def reframe_layout(source_size, canvas_size, anchor):
    """The picture box of a Reframe: the whole picture scaled to fit inside the
    format's canvas (a narrower format shrinks it), placed at `anchor`."""
    width, height = (int(side) for side in source_size)
    canvas_width, canvas_height = (int(side) for side in canvas_size)
    scale = min(canvas_width / width, canvas_height / height)
    box_width = min(canvas_width, max(1, round(width * scale)))
    box_height = min(canvas_height, max(1, round(height * scale)))
    if (box_width, box_height) == (canvas_width, canvas_height):
        raise ValueError('This picture already has the shape chosen in Format: choose another format to reframe it')
    return (_anchored(canvas_width - box_width, anchor, 'left', 'right'),
            _anchored(canvas_height - box_height, anchor, 'top', 'bottom'), box_width, box_height)


def extend_overlap(canvas_size):
    """How far the drawn area reaches into the picture along each new side.

    At least the inpaint's whole soft edge (2 × ideogram_fade), so the new space
    itself is pasted at full strength, and at least 16 pixels (two latent cells):
    measured on the FLUX.2 VAE, the fill next to the picture moves its encoded
    pixels up to 9 pixels in, so the latents held outside the mask stay clean."""
    return max(16, 2 * ideogram_fade(*canvas_size))


def extend_canvas(picture, canvas_size, box, overlap):
    """(canvas, mask) of an Extend or a Reframe: `picture` (already the box's size) at
    the box, the new space continuing its edge pixels outward, and a white-on-black
    mask of the new space plus `overlap` pixels into the picture along each new side.
    At force 1 the sampler starts the masked area from noise (the 4.6 schedule's first
    sigma is 0.9999), so the fill only keeps the VAE's view of the seam free of a
    false edge."""
    canvas_width, canvas_height = canvas_size
    x, y, width, height = box
    picture = picture.convert('RGB')
    if picture.size != (width, height):
        raise ValueError('The picture must already have its box size')
    strip = Image.new('RGB', (canvas_width, height))
    strip.paste(picture, (x, 0))
    if x:
        strip.paste(picture.crop((0, 0, 1, height)).resize((x, height), Image.Resampling.NEAREST), (0, 0))
    if canvas_width - x - width:
        strip.paste(picture.crop((width - 1, 0, width, height)).resize(
            (canvas_width - x - width, height), Image.Resampling.NEAREST), (x + width, 0))
    canvas = Image.new('RGB', (canvas_width, canvas_height))
    canvas.paste(strip, (0, y))
    if y:
        canvas.paste(strip.crop((0, 0, canvas_width, 1)).resize((canvas_width, y), Image.Resampling.NEAREST), (0, 0))
    if canvas_height - y - height:
        canvas.paste(strip.crop((0, height - 1, canvas_width, height)).resize(
            (canvas_width, canvas_height - y - height), Image.Resampling.NEAREST), (0, y + height))
    mask = Image.new('L', canvas_size, 255)
    keep = (x + (overlap if x else 0), y + (overlap if y else 0),
            x + width - (overlap if x + width < canvas_width else 0),
            y + height - (overlap if y + height < canvas_height else 0))
    if keep[2] > keep[0] and keep[3] > keep[1]:
        mask.paste(0, keep)
    return canvas, mask


def _stage_image(user_id, image, input_dir, suffix):
    """Stage a picture LDS built (a canvas, a mask) under a name its pixels decide."""
    from ..utils.comfy_fs import stage_input_image
    buffer = io.BytesIO()
    image.save(buffer, 'PNG')
    digest = hashlib.sha256(buffer.getvalue()).hexdigest()[:24]
    buffer.seek(0)
    return os.path.basename(stage_input_image(buffer, f'lds_ideogram_{_user_key(user_id)}_{digest}_{suffix}.png',
                                              input_dir))


def _staged_fill(user_id, options, canvas_size, megapixels, input_dir, images):
    """The canvas inputs of an Extend (the picture at its own size, the margins
    around it) or a Reframe (the picture fitted inside `canvas_size`, the format)."""
    from .studio_pictures import reference_path
    with Image.open(reference_path(user_id, options['references'][0]['id'])) as source:
        source.load()
        source = source.convert('RGB')
    if options['operation'] == 'extend':
        size, box = extend_layout(source.size, options)
        placed = source
    else:
        size = tuple(int(side) for side in canvas_size)
        box = reframe_layout(source.size, size, options['anchor'])
        placed = source.resize(box[2:], Image.Resampling.LANCZOS) if box[2:] != source.size else source
    canvas, mask = extend_canvas(placed, size, box, extend_overlap(size))
    # Keep size samples the canvas on its floored grid and pastes at its own size;
    # Resize samples and pastes an Extend at the megapixels set. Reframe's canvas is
    # the format's own size, already on the grid.
    if options['operation'] == 'reframe':
        megapixels = None
    grid = ideogram_grid_size(*size, megapixels)
    if megapixels is not None and grid != size:
        canvas = canvas.resize(grid, Image.Resampling.LANCZOS)
        mask = mask.resize(grid, Image.Resampling.NEAREST)
        size = grid
    full = _stage_image(user_id, canvas, input_dir, f'canvas_{size[0]}x{size[1]}')
    sampled = full if grid == size else _stage_image(
        user_id, canvas.resize(grid, Image.Resampling.LANCZOS), input_dir, f'canvas_{grid[0]}x{grid[1]}')
    return {'images': images, 'canvas': sampled, 'snapback_reference': full,
            'mask': _stage_image(user_id, mask, input_dir, f'mask_{size[0]}x{size[1]}'),
            'source_size': tuple(size), 'width': grid[0], 'height': grid[1]}


def staged_pictures(user_id, options, canvas_size=None):
    """The ComfyUI inputs of a cell that reads pictures, and its sampled size.

    Every picture goes on the 32-pixel grid: its own size floored to the grid with
    'keep', or `reference_megapixels` with its proportions with 'resize'. Text to
    image only reads them as references (no size: the canvas is the format's).

    An edit samples its first picture's grid size. The Snapback restores from the
    original source with 'keep' (it resizes a result drawn on the floored grid back
    to the source), from the resized source with 'resize' (the result then has that
    size). An inpaint pastes its result on that same picture, `source_size` big,
    through its mask staged at that size (nearest neighbour: it stays a hard mask).

    Extend and Reframe sample a canvas built around the picture (_staged_fill) and
    paste on it, the clean picture staying the model's reference; Reframe's canvas is
    `canvas_size`, the format's. A remix samples its picture and keeps its size; it
    keeps its references only when it keeps the picture as one."""
    from .. import config as cfg
    from ..utils.comfy_fs import ensure_input_usable
    from .studio_pictures import reference_path
    input_dir = ensure_input_usable(cfg.comfyui_dir('input'))
    megapixels = options['reference_megapixels'] if options['reference_resolution'] == 'resize' else None
    kind = operation_of(options)
    references = options['references']
    if kind == 'remix' and not remix_references(options):
        references = references[:1]
    images, size = [], None
    for index, item in enumerate(references):
        with Image.open(reference_path(user_id, item['id'])) as picture:
            grid = ideogram_grid_size(picture.width, picture.height, megapixels)
        tag = f'{grid[0]}x{grid[1]}'
        images.append(_stage(user_id, item['id'], grid, input_dir, tag))
        if index == 0:
            size = grid
    if kind is None:
        return {'images': images}
    if kind in ('extend', 'reframe'):
        return _staged_fill(user_id, options, canvas_size, megapixels, input_dir, images)
    source = options['references'][0]['id']
    if kind == 'remix':
        if megapixels is not None:
            return {'images': images, 'source_size': tuple(size), 'width': size[0], 'height': size[1]}
        with Image.open(reference_path(user_id, source)) as picture:
            return {'images': images, 'source_size': picture.size, 'width': size[0], 'height': size[1]}
    snapback = images[0] if megapixels is not None else _stage(user_id, source, None, input_dir, 'source')
    if megapixels is not None:
        source_size = size
    else:
        with Image.open(reference_path(user_id, source)) as picture:
            source_size = picture.size
    mask = None
    if inpaints(options):
        mask = _stage(user_id, options['mask']['id'], source_size, input_dir,
                      f'mask_{source_size[0]}x{source_size[1]}', Image.Resampling.NEAREST)
    elif options['snapback'] and options.get('mask'):
        mask = _stage(user_id, options['mask']['id'], None, input_dir, 'mask')
    return {'images': images, 'snapback_reference': snapback, 'mask': mask,
            'source_size': tuple(source_size), 'width': size[0], 'height': size[1]}


def scheduler_lacks_alpha():
    """True when ComfyUI's Ideogram4Scheduler has no `alpha` input (before 0.48.0),
    False when it has one, None when the node is absent or ComfyUI cannot answer."""
    from ..utils.comfyui import fetch_node_info
    info = fetch_node_info('Ideogram4Scheduler')
    if not isinstance(info, dict):
        return None
    sections = info.get('input') if isinstance(info.get('input'), dict) else {}
    names = set()
    for section in ('required', 'optional'):
        if isinstance(sections.get(section), dict):
            names |= set(sections[section])
    return 'alpha' not in names


def missing_update_nodes(classes):
    """The 4.6 capability an older ComfyUI lacks beyond node classes: the scheduler's alpha."""
    if classes is not None and 'Ideogram4Scheduler' in classes and scheduler_lacks_alpha():
        return [IDEOGRAM_SCHEDULER_ALPHA]
    return []
