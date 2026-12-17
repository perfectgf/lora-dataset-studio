"""Bounded local MP4 preparation, reference fitting and restoration of the source sound."""
import re
import subprocess
from io import BytesIO
from pathlib import Path

from lds_sdk.video_host.ffmpeg_tools import ffmpeg_path
from PIL import Image, ImageOps, UnidentifiedImageError

from .workflow import Refused, Unavailable

MAX_CLIP = 1024 ** 3
MAX_IMAGE = 32 * 1024 ** 2
_MAX_PIXELS = 16 * 1024 ** 2


def _run(*args, error, verbose=False):
    binary = ffmpeg_path()
    if not binary:
        raise Unavailable('MoBack needs ffmpeg. Check the setup instructions.')
    try:
        proc = subprocess.run([binary, '-hide_banner', '-nostdin', '-nostats', '-loglevel',
                               'info' if verbose else 'error', '-n', *map(str, args)],
                              capture_output=True, timeout=300, check=False,
                              creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.TimeoutExpired as exc:
        raise Refused('Reading the video took too long. Try a shorter MP4.') from exc
    except OSError as exc:
        raise Unavailable('Could not launch ffmpeg. Check the MoBack setup instructions.') from exc
    if proc.returncode:
        # ffmpeg's stderr contains paths, arbitrary container tags and sometimes the input name.
        raise Refused(error)
    return proc


def _input(path):
    # Accept only local MP4-family containers. No playlists, remote protocols or external tracks.
    return ['-protocol_whitelist', 'file,pipe', '-f', 'mov', '-enable_drefs', '0', '-i', path]


def _progress(data):
    counts = re.findall(rb'(?m)^frame=\s*(\d+)', data)
    return int(counts[-1]) if counts else 0


def _fps(value):
    # FFmpeg's banner rounds fractional NTSC rates to two decimals.
    return next((n / 1001 for n in (24000, 30000, 48000, 60000, 120000)
                 if abs(value - n / 1001) < .005), value)


def probe(source):
    if not 16 <= source.stat().st_size <= MAX_CLIP:
        raise Refused('Choose an MP4 up to 1 GiB.')
    with source.open('rb') as handle:
        if handle.read(12)[4:8] != b'ftyp':
            raise Refused('Choose an MP4 video.')
    # Count video packets without decoding the entire file. The FFmpeg distributed
    # with LDS has no ffprobe. The rendered section gets its own decode check below.
    proc = _run('-progress', 'pipe:1', *_input(source), '-map', '0:V:0', '-c:v', 'copy',
                '-f', 'null', '-', error='Cannot read this MP4 video.', verbose=True)
    text = proc.stderr.decode('utf-8', 'replace').split('Stream mapping:')[0]
    line = next((v for v in re.findall(r'Stream #0:\d+.*?: Video: ([^\n]*)', text)
                 if 'attached pic' not in v), '')
    size = re.search(r', (\d{2,5})x(\d{2,5})(?=[,\s\[])', line)
    rate = re.search(r'(\d+(?:\.\d+)?) fps', line)
    frames = _progress(proc.stdout)
    if not (size and rate and frames):
        raise Refused('Choose an MP4 with a readable frame rate and picture size.')
    width, height = map(int, size.groups())
    rotation = re.search(r'rotation of (-?\d+(?:\.\d+)?) degrees', text)
    if rotation and round(float(rotation.group(1))) % 180 == 90:
        width, height = height, width
    fps = _fps(float(rate.group(1)))
    if not 1 <= fps <= 120 or max(width, height) > 8192 or width * height > _MAX_PIXELS:
        raise Refused('Choose an MP4 up to 16 megapixels and 1–120 fps.')
    return {'width': width, 'height': height, 'frames': frames, 'fps': fps,
            'audio': bool(re.search(r'Stream #0:\d+.*?: Audio:', text))}


def frame(source, index):
    shot = _run(*_input(source), '-map', '0:V:0', '-vf', f'select=eq(n\\,{index})',
                '-frames:v', '1', '-an', '-c:v', 'png', '-f', 'image2pipe', 'pipe:1',
                error='Could not read this source frame.')
    if not shot.stdout:
        raise Refused('This frame is outside the clip.')
    return BytesIO(shot.stdout)


def stage_video(source, target, sound, edit):
    """Only the chosen pixels go to ComfyUI. Keep the matching audio locally."""
    filters = [f'trim=start_frame={edit.start}:end_frame={edit.start + edit.count}',
               f'scale={edit.width}:{edit.height}:flags=lanczos', 'setsar=1',
               'settb=AVTB', f'setpts=N/({edit.fps}*TB)']
    if edit.padded > edit.count:
        filters.append(f'tpad=stop_mode=clone:stop={edit.padded - edit.count}')
    audio = []
    if edit.audio:
        cut = f'atrim=start={edit.start / edit.fps:.9f}:duration={edit.count / edit.fps:.9f}'
        audio = ['-map', '0:a:0', '-af', f'{cut},asetpts=PTS-STARTPTS', '-map_metadata', '-1',
                 '-map_chapters', '-1', '-c:a', 'aac', '-b:a', '192k', sound]
    proc = _run('-progress', 'pipe:1', *_input(source), '-map', '0:V:0', '-an', '-map_metadata', '-1',
                '-map_chapters', '-1', '-vf', ','.join(filters), '-r', edit.fps, '-frames:v', edit.padded,
                '-c:v', 'libx264', '-preset', 'fast', '-crf', '12', '-pix_fmt', 'yuv420p', target, *audio,
                error='Could not prepare this section. Try a shorter clip or turn off sound.')
    if _progress(proc.stdout) != edit.padded:
        raise Refused('The clip has fewer readable frames than expected. Select a shorter section.')


def fit_reference(stream, target, edit):
    stream.seek(0, 2)
    if not 0 < stream.tell() <= MAX_IMAGE:
        raise Refused('Each reference must be 32 MiB or smaller.')
    stream.seek(0)
    try:
        with Image.open(stream, formats=('JPEG', 'PNG', 'WEBP')) as raw:
            if max(raw.size) > 8192 or raw.width * raw.height > _MAX_PIXELS:
                raise Refused('Choose an image up to 16 megapixels and 8,192 pixels per side.')
            image = ImageOps.exif_transpose(raw).convert('RGB')
            if edit.mode == 'keyframe' and abs(image.width * edit.height / (image.height * edit.width) - 1) > .015:
                raise Refused('Keep the original framing of the edited keyframe. Download its source frame below.')
            fitted = ImageOps.fit(image, (edit.width, edit.height), method=Image.Resampling.LANCZOS)
            fitted.info.clear()
            fitted.save(target, 'PNG')
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise Refused('Choose a readable PNG, JPEG or WebP reference.') from exc


def finish(rendered: Path, folder: Path, record):
    """A stream copy removes ComfyUI metadata and adds the selected sound, without another encode."""
    target = folder / 'result.mp4'
    if target.is_file():
        return
    temporary = folder / 'finishing.mp4'
    temporary.unlink(missing_ok=True)
    audio = [*_input(folder / 'sound.m4a'), '-map', '0:v:0', '-map', '1:a:0'] if record['audio'] else [
        '-map', '0:v:0', '-an']
    try:
        run = _run('-progress', 'pipe:1', *_input(rendered), *audio, '-c', 'copy', '-map_metadata', '-1',
                   '-map_chapters', '-1', '-movflags', '+faststart', temporary,
                   error='The result could not be saved. Check free space and ffmpeg.')
        if _progress(run.stdout) != record['count']:
            raise Refused('The rendered frame count does not match the selected clip.')
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
