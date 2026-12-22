"""The published recipe of Iris-360 Fast: its canvas, noise levels, wording and photo shapes.

Iris-360 is a fine-tune of FLUX.2 Klein 9B with no layer added, so ComfyUI's own
nodes run it. What turns a wide picture into a closed sphere is here: eight noise
levels picked among fifty, the sentence every description is wrapped in, and a
canvas that runs 32 pixels past its right edge. The values are the ones the model
was trained with, as published by Speridlabs; changing one costs quality.
"""
from __future__ import annotations

import math
import re

WIDTH, HEIGHT = 3200, 1600
OVERLAP = 32    # pixels the canvas runs past the seam, faded back into its start
CONTEXT = 256   # pixels of the opposite edge the decoder is shown on each side
TOKEN = 16      # pixels one column of the latent picture stands for

MAX_PHOTOS = 4
PHOTO_SHAPES = ((1024, 1024), (1440, 720), (720, 1440), (1152, 864), (864, 1152), (1248, 832),
                (832, 1248), (1280, 720), (720, 1280), (1728, 576), (576, 1728))
# The text encoder reads 512 tokens, the wording around the description included.
MAX_PROMPT = 1600

_LEVELS = 50
# Which of the fifty levels the eight steps are, and how far they all lean toward noise.
_WORDS_ONLY = ((0, 6, 12, 19, 28, 37, 44, 48), 3.0)
_WITH_PHOTOS = ((0, 1, 2, 4, 7, 13, 33, 45), 1.86499306)

_BEFORE = 'A seamless 360-degree equirectangular panorama'
_AFTER = ', with continuous left-right wrap, a stable horizon, natural lighting, and detailed textures.'
_EMPTY = 'No people are present anywhere in the space.'


def sigmas(with_photos):
    """The noise level each of the eight steps starts from, and the zero the last one reaches."""
    picked, shift = _WITH_PHOTOS if with_photos else _WORDS_ONLY
    lean = math.exp(shift)
    levels = ((_LEVELS - index) / _LEVELS for index in picked)
    return [lean / (lean + 1 / level - 1) for level in levels] + [0.0]


def describes_something(prompt):
    return bool(str(prompt or '').strip(' \t\r\n.!?'))


def wording(prompt, *, people):
    """The exact text the encoder reads for this description.

    The model learned the sentence about people at the end of a caption's first
    paragraph. Photos without a description get the wording alone.
    """
    if not describes_something(prompt):
        return _BEFORE + _AFTER + ('' if people else ' ' + _EMPTY)
    first, *rest = re.split(r'[ \t]*\n[ \t]*\n\s*', prompt.strip(), maxsplit=1)
    if not people:
        first += '' if re.search(r'[.!?]["\'”’)\]]*$', first) else '.'
        first += ' ' + _EMPTY
    place = ' '.join(' '.join([first, *rest]).split()).rstrip('.!?').rstrip()
    return f'{_BEFORE} of {place}{_AFTER}'
