"""Pictures on their way in and out: photos framed for the model, the canvas closed into a ring."""
from __future__ import annotations

from array import array
import io
import math

from PIL import Image, ImageChops, ImageCms, ImageOps, UnidentifiedImageError
from PIL.PngImagePlugin import PngInfo

from . import recipe

FORMATS = ('PNG', 'JPEG', 'WEBP', 'BMP', 'AVIF')
MAX_PIXELS = 120_000_000
MIN_SIDE = 64
MAX_RATIO = 8
# Evening the tone across the seam: pixels compared on each side of it, heights compared, pixels the change fades over.
_NEAR, _HEIGHTS, _REACH = 128, 25, 640

# Tells 360° viewers that the file is a full sphere.
_SPHERE = (
    '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>'
    '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
    '<rdf:Description rdf:about="" xmlns:GPano="http://ns.google.com/photos/1.0/panorama/"'
    ' GPano:UsePanoramaViewer="True" GPano:ProjectionType="equirectangular"'
    f' GPano:FullPanoWidthPixels="{recipe.WIDTH}" GPano:FullPanoHeightPixels="{recipe.HEIGHT}"'
    f' GPano:CroppedAreaImageWidthPixels="{recipe.WIDTH}" GPano:CroppedAreaImageHeightPixels="{recipe.HEIGHT}"'
    ' GPano:CroppedAreaLeftPixels="0" GPano:CroppedAreaTopPixels="0"/>'
    '</rdf:RDF></x:xmpmeta><?xpacket end="w"?>')


def _srgb(image):
    """Phones save photos in wider colour spaces; the model learned from sRGB."""
    profile = image.info.get('icc_profile')
    if profile and image.mode in ('RGB', 'RGBA', 'L', 'CMYK'):
        try:
            return ImageCms.profileToProfile(image, ImageCms.ImageCmsProfile(io.BytesIO(profile)),
                                             ImageCms.createProfile('sRGB'),
                                             outputMode='RGBA' if image.mode == 'RGBA' else 'RGB')
        except (ImageCms.PyCMSError, OSError, ValueError):
            return image   # an unreadable profile: the picture is taken as it is, like any viewer does
    return image


def photo(data):
    """An upright sRGB photo that fills the nearest shape the model takes."""
    try:
        with Image.open(io.BytesIO(data)) as source:
            if source.format not in FORMATS:
                raise ValueError('Choose PNG, JPEG, WebP, BMP or AVIF photos.')
            if source.width * source.height > MAX_PIXELS:
                raise ValueError('Choose photos of at most 120 megapixels.')
            if min(source.size) < MIN_SIDE or max(source.size) > MAX_RATIO * min(source.size):
                raise ValueError('Choose photos of at least 64 pixels a side, and not longer than 8 times their width.')
            source.load()
            image = _srgb(ImageOps.exif_transpose(source))
    except (OSError, SyntaxError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
        raise ValueError('One of the photos could not be opened.') from exc
    if 'A' in image.getbands() or 'transparency' in image.info:
        layer = image.convert('RGBA')
        image = Image.new('RGB', layer.size, (255, 255, 255))
        image.paste(layer, mask=layer.getchannel('A'))
    ratio = math.log(image.width / image.height)
    shape = min(recipe.PHOTO_SHAPES, key=lambda size: abs(math.log(size[0] / size[1]) - ratio))
    return ImageOps.fit(image.convert('RGB'), shape, Image.LANCZOS)


def _tones(canvas, left):
    """The mean of each band at each height of a strip."""
    strip = canvas.crop((left, 0, left + _NEAR, recipe.HEIGHT))
    return [array('f', band.convert('F').resize((1, _HEIGHTS), Image.BOX).tobytes()) for band in strip.split()]


def _even_tone(canvas):
    """The canvas with one tone on both sides of the seam.

    A card that decodes in tiles gives each tile a tone of its own, and the two ends of the canvas never share one:
    on a clear sky, the seam was a line. Around the seam both ends show the same place, so what sets them apart
    there is tone alone. Each end takes half of it, less and less away from the seam.
    """
    start, past = recipe.CONTEXT, recipe.CONTEXT + recipe.OVERLAP
    before, after = ([_tones(canvas, end + side) for end in (0, recipe.WIDTH)] for side in (start - _NEAR, past))
    halves = [[(b - a + d - c) / 4 for a, b, c, d in zip(*bands)] for bands in zip(*before, *after)]
    # (where the strip starts, what its far left and far right columns take)
    for left, sides in ((start, (1, 0)), (recipe.WIDTH + past - _REACH, (0, -1))):
        strip = []
        for band, half in zip(canvas.crop((left, 0, left + _REACH, recipe.HEIGHT)).split(), halves):
            for sign, change in ((1, ImageChops.add), (-1, ImageChops.subtract)):
                levels = array('f', [sign * side * value + .5 for value in half for side in sides])
                levels = Image.frombytes('F', (2, _HEIGHTS), levels.tobytes()).resize((_REACH, recipe.HEIGHT), Image.BILINEAR)
                band = change(band, levels.convert('L'))   # what is negative becomes 0 here, and is the other pass's
            strip.append(band)
        canvas.paste(Image.merge('RGB', strip), (left, 0))
    return canvas


def close_ring(canvas):
    """The panorama inside the decoded canvas, its two ends faded into each other."""
    if canvas.size != (recipe.WIDTH + recipe.OVERLAP + 2 * recipe.CONTEXT, recipe.HEIGHT):
        raise ValueError('ComfyUI answered with a picture of another size.')
    canvas = _even_tone(canvas.convert('RGB'))

    def strip(left, width):
        return canvas.crop((recipe.CONTEXT + left, 0, recipe.CONTEXT + left + width, recipe.HEIGHT))
    fade = Image.new('L', (recipe.OVERLAP, 1))
    fade.putdata([round(255 * column / recipe.OVERLAP) for column in range(recipe.OVERLAP)])
    fade = fade.resize((recipe.OVERLAP, recipe.HEIGHT), Image.NEAREST)
    panorama = strip(0, recipe.WIDTH)
    # What was drawn past the right edge is what the left edge must continue.
    panorama.paste(Image.composite(strip(0, recipe.OVERLAP), strip(recipe.WIDTH, recipe.OVERLAP), fade), (0, 0))
    return panorama


def save_panorama(panorama, path):
    notes = PngInfo()
    notes.add_itxt('XML:com.adobe.xmp', _SPHERE)
    panorama.save(path, 'PNG', pnginfo=notes, compress_level=4)
