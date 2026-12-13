"""The prompt that made an image, for the Studio's "drop an image on the prompt".

Sources, first answer wins:

* **LDS records.** A Studio cell (``LoraTestImage``) or any queued generation
  (``ImageGenerationQueue``) whose file has this name. The stored prompt is the
  one typed in the field, before trigger words were added at build time.
* **A1111 / Forge.** The ``parameters`` text chunk: the prompt is what comes
  before ``Negative prompt:`` (or before the settings line when there is none).
  JPEG/WebP files from those tools carry the same text in EXIF UserComment.
* **ComfyUI.** The ``prompt`` text chunk holds the API graph. The positive text is
  the one that reaches a sampler's (or guider's) positive conditioning.
* **A plain ``prompt`` text chunk**, as ZPix and other tools write it.

Everything is read locally; nothing is sent anywhere.
"""
import io
import json
import os
import re

# Inputs that carry a prompt's text, most specific first. Long-standing ComfyUI
# encoders use `text`; SDXL's `text_g`/`text_l`, FLUX's `t5xxl`/`clip_l`; primitive
# and custom string nodes `string`/`value`/`prompt`.
_TEXT_KEYS = ('text', 'text_g', 't5xxl', 'prompt', 'positive', 'string', 'value',
              'text_l', 'clip_l', 'text_positive', 'positive_prompt')
# Links never worth following for the positive text.
_SKIP_LINKS = frozenset((
    'negative', 'clip', 'model', 'vae', 'image', 'pixels', 'mask', 'samples',
    'latent', 'latent_image', 'control_net', 'noise', 'sampler', 'sigmas',
    'style_model', 'clip_vision_output', 'upscale_model', 'seed', 'width', 'height'))
# Where a sampler or guider takes its positive conditioning.
_START_KEYS = ('positive', 'conditioning', 'cond1', 'guider')
_MAX_DEPTH = 32
_SETTINGS_LINE = re.compile(r'^Steps: \d+')
_EXIF_IFD, _USER_COMMENT = 0x8769, 0x9286


def _is_link(value):
    return (isinstance(value, list) and len(value) == 2
            and isinstance(value[0], (str, int)) and isinstance(value[1], int))


def _clean(text):
    text = text.strip() if isinstance(text, str) else ''
    return text or None


def _text_reaching(graph, node_id, seen, depth=0):
    """The first prompt text found walking back from a node, depth first."""
    node_id = str(node_id)
    if node_id in seen or depth > _MAX_DEPTH:
        return None
    seen.add(node_id)
    node = graph.get(node_id)
    inputs = node.get('inputs') if isinstance(node, dict) else None
    if not isinstance(inputs, dict):
        return None
    for key in _TEXT_KEYS:
        value = inputs.get(key)
        if _is_link(value):
            value = _text_reaching(graph, value[0], seen, depth + 1)
        if _clean(value):
            return _clean(value)
    # Conditioning chains: FluxGuidance, ConditioningSetArea, ControlNetApply,
    # combine/concat nodes and custom wrappers all pass the text through a link.
    for key, value in inputs.items():
        if key in _SKIP_LINKS or key in _TEXT_KEYS or not _is_link(value):
            continue
        text = _text_reaching(graph, value[0], seen, depth + 1)
        if text:
            return text
    return None


def _is_comfy_graph(data):
    return (isinstance(data, dict) and bool(data)
            and all(isinstance(node, dict) and 'class_type' in node for node in data.values()))


def comfy_positive_prompt(graph):
    """Positive prompt of a ComfyUI API graph, or None.

    Starts from every sampler/guider (KSampler, SamplerCustom, CFGGuider,
    BasicGuider, LDS's own samplers...) and follows its positive input, so a
    negative encoder sitting next to it is never mistaken for the prompt."""
    if not _is_comfy_graph(graph):
        return None
    for node_id in sorted(graph, key=lambda k: (len(str(k)), str(k))):
        node = graph[node_id]
        kind = str(node.get('class_type') or '')
        if 'sampler' not in kind.lower() and 'guider' not in kind.lower():
            continue
        inputs = node.get('inputs') or {}
        for key in _START_KEYS:
            if _is_link(inputs.get(key)):
                text = _text_reaching(graph, inputs[key][0], set())
                if text:
                    return text
                break
    return None


def a1111_positive_prompt(parameters):
    """Prompt part of an A1111/Forge `parameters` text, or None."""
    text = (parameters or '').replace('\r\n', '\n').strip()
    if not text:
        return None
    if text.startswith('{'):
        try:  # Fooocus writes its parameters as JSON.
            data = json.loads(text)
        except ValueError:
            data = None
        if isinstance(data, dict):
            return _clean(data.get('prompt') or data.get('Prompt'))
    lines = text.split('\n')
    for index, line in enumerate(lines):
        if line.startswith('Negative prompt:'):
            return _clean('\n'.join(lines[:index]))
    if _SETTINGS_LINE.match(lines[-1]):
        return _clean('\n'.join(lines[:-1]))
    return _clean(text)


def prompt_from_text_chunks(chunks):
    """(prompt, source) from an image's text metadata, or None."""
    chunks = {str(k).lower(): v for k, v in (chunks or {}).items() if isinstance(v, str)}
    parameters = a1111_positive_prompt(chunks.get('parameters'))
    if parameters:
        return parameters, 'a1111'
    raw = chunks.get('prompt')
    if not _clean(raw):
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
    if _is_comfy_graph(data):
        text = comfy_positive_prompt(data)
        return (text, 'comfyui') if text else None
    if isinstance(data, dict):
        nested = _clean(data.get('prompt'))
        return (nested, 'text') if nested else None
    if isinstance(data, str) and _clean(data):
        return _clean(data), 'text'
    return _clean(raw), 'text'


def _exif_user_comment(image):
    try:
        raw = image.getexif().get_ifd(_EXIF_IFD).get(_USER_COMMENT)
    except Exception:  # noqa: BLE001 - unreadable EXIF is simply "no metadata"
        return None
    if isinstance(raw, str):
        return raw
    if not isinstance(raw, (bytes, bytearray)) or len(raw) <= 8:
        return None
    head, body = bytes(raw[:8]), bytes(raw[8:])
    if head.startswith(b'UNICODE'):
        # The EXIF spec says UCS-2 without naming the byte order; A1111 writes big endian.
        little = len(body) > 1 and body[0] != 0 and body[1] == 0
        return body.decode('utf-16-le' if little else 'utf-16-be', 'ignore').strip('\x00 ')
    return body.decode('utf-8', 'ignore').strip('\x00 ')


def prompt_from_image_bytes(data):
    """(prompt, source) embedded in an image file's metadata, or None."""
    from PIL import Image
    try:
        image = Image.open(io.BytesIO(data))
    except Exception:  # noqa: BLE001 - not an image Pillow can read
        return None
    with image:
        chunks = {k: v for k, v in (image.info or {}).items() if isinstance(v, str)}
        found = prompt_from_text_chunks(chunks)
        if not found and image.format == 'PNG':
            try:  # Text chunks written after the pixels need a full read.
                found = prompt_from_text_chunks(dict(image.text))
            except Exception:  # noqa: BLE001
                found = None
        if not found and image.format in ('JPEG', 'WEBP'):
            comment = a1111_positive_prompt(_exif_user_comment(image))
            found = (comment, 'a1111') if comment else None
    return found


def lds_prompt(filename, dataset_id=None):
    """Prompt LDS stored for a generated file of this name, or None."""
    from ..models import ImageGenerationQueue, LoraTestImage
    name = os.path.basename(str(filename or '').replace('\\', '/')).strip()
    if not name:
        return None
    query = LoraTestImage.query.filter_by(filename=name)
    if dataset_id is not None:
        query = query.filter_by(dataset_id=dataset_id)
    for row in query.order_by(LoraTestImage.id.desc()).limit(5):
        if _clean(row.prompt):
            return _clean(row.prompt)
    jobs = (ImageGenerationQueue.query.filter_by(result_filename=name)
            .order_by(ImageGenerationQueue.id.desc()).limit(5))
    for job in jobs:
        if _clean(job.prompt):
            return _clean(job.prompt)
    return None


def _answer(found):
    prompt, source = found if found else (None, None)
    return {'prompt': prompt, 'source': source}


def prompt_for_upload(filename, data):
    """A file dropped from disk: LDS's record of its name, else its metadata."""
    stored = lds_prompt(filename)
    if stored:
        return _answer((stored, 'lds'))
    return _answer(prompt_from_image_bytes(data))


def prompt_for_dataset_file(dataset_id, filename, path=None):
    """An LDS image dragged from the page: its record, else the file's metadata."""
    stored = lds_prompt(filename, dataset_id=dataset_id)
    if stored:
        return _answer((stored, 'lds'))
    if path and os.path.isfile(path):
        with open(path, 'rb') as handle:
            return _answer(prompt_from_image_bytes(handle.read()))
    return _answer(None)
