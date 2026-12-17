"""The clip as selected in Studio and the matching ComfyUI API graph."""
from dataclasses import dataclass

PLUGIN = 'moback'
JOB_KIND = 'is_moback'
TASKS = {'text': 'A: Text-Guided Replacement', 'background': 'B: Background Reference',
         'keyframe': 'C: Keyframe Propagation'}
MEMORY = ('auto', 'low_vram', 'ultra_low_vram', 'offload_dit', 'resident')
PRECISIONS = ('fp8', 'bf16')
SIZES = (480, 720, 1080, 0)
MAX_FRAMES = 241
NATIVE = {'LoadVideo', 'LoadImage', 'ImageBatch', 'ImageFromBatch', 'CreateVideo', 'SaveVideo'}
CUSTOM = {'MoBackVideoEdit', 'MoBackSingleFileLoader'}


class Refused(ValueError):
    """An actionable, path-free message for the user."""


class Unavailable(Refused):
    """Preparation or queue admission is required."""


def integer(value, label, low, high):
    if type(value) is not int or not low <= value <= high:
        raise Refused(f'{label} must be a whole number from {low} to {high}.')
    return value


def choice(value, options, label):
    if not isinstance(value, str) or value not in options:
        raise Refused(f'Choose a valid {label}.')
    return value


def dimensions(source, side):
    w, h = source['width'], source['height']
    scale = min(1, side / max(w, h)) if side else 1
    return tuple(2 * int(n * scale / 2 + .5) for n in (w, h))


@dataclass(frozen=True)
class Edit:
    mode: str
    prompt: str
    precision: str
    memory: str
    seed: int
    start: int
    count: int
    anchors: tuple
    width: int
    height: int
    fps: float
    audio: bool

    @property
    def padded(self):
        # The Wan temporal codec accepts 4k+1 frames. Never discard the tail.
        return self.count + (1 - self.count) % 4


def parse_edit(data, source, references):
    if not isinstance(data, dict):
        raise Refused('Expected the settings of the edit.')
    mode = choice(data.get('mode'), TASKS, 'guide')
    prompt = data.get('prompt')
    if not isinstance(prompt, str) or not 1 <= len(prompt.strip()) <= 2000 or '\0' in prompt:
        raise Refused('Describe the background and light in 1 to 2,000 characters.')
    start = integer(data.get('start'), 'First frame', 0, source['frames'] - 1)
    count = integer(data.get('count'), 'Length', 1, min(MAX_FRAMES, source['frames'] - start))
    anchors = data.get('anchors', [])
    if not isinstance(anchors, list) or len(anchors) != references:
        raise Refused('Choose one frame for each reference image.')
    if (mode == 'text' and references) or (mode != 'text' and not 1 <= references <= 3):
        raise Refused('Use no images for text or one to three for backgrounds and keyframes.')
    for anchor in anchors:
        integer(anchor, 'Reference frame', start, start + count - 1)
    if len(set(anchors)) != references:
        raise Refused('Choose a different frame for each image.')
    side = data.get('side')
    if type(side) is not int or side not in SIZES:
        raise Refused('Choose a valid output size.')
    width, height = dimensions(source, side)
    if min(width, height) < 16 or max(width, height) > 4096 or width * height * count > 320_000_000:
        raise Refused('Choose a smaller output size or a shorter section for this clip.')
    if type(data.get('audio')) is not bool:
        raise Refused('Choose whether to keep the sound.')
    return Edit(mode=mode, prompt=prompt.strip(), start=start, count=count, anchors=tuple(anchors),
                width=width, height=height, fps=source['fps'], audio=data['audio'] and source['audio'],
                seed=integer(data.get('seed'), 'Seed', 0, 2 ** 32 - 1),
                precision=choice(data.get('precision'), PRECISIONS, 'precision'),
                memory=choice(data.get('memory'), MEMORY, 'memory mode'))


def prefix(job_id):
    return f'LDS_MoBack_{job_id}'


def input_names(job_id, count):
    return [f'lds_moback_{job_id}.mp4', *[f'lds_moback_{job_id}_{i}.png' for i in range(count)]]


def build(job_id, edit, loader):
    """Only the chosen interval is staged. Translate the original frame numbers once."""
    graph = {}

    def add(kind, **inputs):
        key = str(len(graph) + 1)
        graph[key] = {'class_type': kind, 'inputs': inputs}
        return [key, 0]

    video, *refs = input_names(job_id, len(edit.anchors))
    model = add('MoBackSingleFileLoader', **loader, cache_models_in_ram=False)
    source = add('LoadVideo', file=video)
    batch = None
    for name in refs:
        image = add('LoadImage', image=name)
        batch = image if batch is None else add('ImageBatch', image1=batch, image2=image)
    edited = add('MoBackVideoEdit', moback_model=model, video=source,
                 task=TASKS[edit.mode], prompt=edit.prompt, seed=edit.seed,
                 num_frames=edit.padded, clip_start_frame=0, frame_stride=1,
                 anchor_frames=','.join(str(index - edit.start) for index in edit.anchors),
                 resolution_mode='original', max_side=max(edit.width, edit.height),
                 width=832, height=480, memory_mode=edit.memory, offload_vae_cache=False,
                 attention_backend='auto', fps=edit.fps,
                 **({'reference_images': batch} if batch else {}))
    # Take the uncompressed frames, not the node's temporary silent MP4.
    images = [edited[0], 1]
    if edit.padded != edit.count:
        images = add('ImageFromBatch', image=images, batch_index=0, length=edit.count)
    result = add('CreateVideo', images=images, fps=edit.fps)
    add('SaveVideo', video=result, filename_prefix=prefix(job_id), format='mp4', codec='auto')
    return graph
