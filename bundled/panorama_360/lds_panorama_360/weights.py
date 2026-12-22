"""Iris-360 Fast, from the four files Speridlabs publishes to the one file ComfyUI loads.

The published files are made for Speridlabs' own package: the layer names of the
diffusers library, and 8-bit weights with one scale per row. ComfyUI reads the same
numbers from a single file, under the names of the FLUX.2 release. Nothing is
recomputed between the two: layers are renamed, the three attention matrices of a
block are laid end to end, and the two halves of the last modulation change places.

So every byte is written to its final place while it downloads. There is never a
second copy of 9 GB on the disk, each part is checked against its published
fingerprint on the way, and a part that was checked is never downloaded again.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import struct
import time
from bisect import bisect_right
from collections import namedtuple

import requests

Part = namedtuple('Part', 'name size sha256')

REVISION = '062d32569f5299e904003916be7141e9cce19244'
SOURCE = f'https://huggingface.co/speridlabs/iris-360/resolve/{REVISION}/Iris-360-fast-int8/'
PARTS = (
    Part('diffusion_pytorch_model-00001-of-00004.safetensors', 2_521_782_008,
         'fdcd7fb1f3dd9d75410f7154aee59ee78d5682ab26986523e039faf05a39af3b'),
    Part('diffusion_pytorch_model-00002-of-00004.safetensors', 2_451_409_712,
         '6c56d0a1b5d3ff728a677bd66a0cd448a8fa023190ad2747291a40c8542d5b28'),
    Part('diffusion_pytorch_model-00003-of-00004.safetensors', 2_400_957_824,
         '0fd45e528129f5a2292da05455091c3cb617fa256fbf9a918ba6a1fc72c03e52'),
    Part('diffusion_pytorch_model-00004-of-00004.safetensors', 1_814_308_824,
         'e38bcad4b40ea766267370ef1408908783a9a612ce7cd10ea9abb93b3d16a9fa'),
)
DOWNLOAD_BYTES = sum(part.size for part in PARTS)
SPARE = 1024 ** 3   # what the disk keeps free once the model is there

# The weights stay in 8 bits in memory and each layer computes in full precision,
# as Speridlabs runs them. Without the flag ComfyUI would round the picture to 8 bits too.
_QUANT = {'format': 'int8_tensorwise', 'full_precision_matrix_mult': True}
_NOTICE = {
    'format': 'pt',
    'source': f'https://huggingface.co/speridlabs/iris-360/tree/{REVISION}/Iris-360-fast-int8',
    'license': 'Iris 360 DEV Noncommercial Open Weights License Agreement, and FLUX Non-Commercial License',
    'notice': 'This FLUX Model is licensed by Black Forest Labs Inc. under the FLUX Non-Commercial License. '
              'Copyright Black Forest Labs Inc. Sperid Labs Corp. modified FLUX.2 [klein] 9B to create Iris 360.',
    'changes': 'Layers renamed and joined for ComfyUI by LoRA Dataset Studio; no weight was recomputed.',
}

_TOP = {
    'x_embedder': 'img_in', 'context_embedder': 'txt_in',
    'time_guidance_embed.timestep_embedder.linear_1': 'time_in.in_layer',
    'time_guidance_embed.timestep_embedder.linear_2': 'time_in.out_layer',
    'double_stream_modulation_img.linear': 'double_stream_modulation_img.lin',
    'double_stream_modulation_txt.linear': 'double_stream_modulation_txt.lin',
    'single_stream_modulation.linear': 'single_stream_modulation.lin',
    'norm_out.linear': 'final_layer.adaLN_modulation.1', 'proj_out': 'final_layer.linear',
}
_FUSED = {
    'attn.to_q': ('img_attn.qkv', 0), 'attn.to_k': ('img_attn.qkv', 1), 'attn.to_v': ('img_attn.qkv', 2),
    'attn.add_q_proj': ('txt_attn.qkv', 0), 'attn.add_k_proj': ('txt_attn.qkv', 1),
    'attn.add_v_proj': ('txt_attn.qkv', 2),
}
_DOUBLE = {
    'attn.to_out.0': 'img_attn.proj', 'attn.to_add_out': 'txt_attn.proj',
    'attn.norm_q': 'img_attn.norm.query_norm', 'attn.norm_k': 'img_attn.norm.key_norm',
    'attn.norm_added_q': 'txt_attn.norm.query_norm', 'attn.norm_added_k': 'txt_attn.norm.key_norm',
    'ff.linear_in': 'img_mlp.0', 'ff.linear_out': 'img_mlp.2',
    'ff_context.linear_in': 'txt_mlp.0', 'ff_context.linear_out': 'txt_mlp.2',
}
_SINGLE = {
    'attn.to_qkv_mlp_proj': 'linear1', 'attn.to_out': 'linear2',
    'attn.norm_q': 'norm.query_norm', 'attn.norm_k': 'norm.key_norm',
}
_LAST_MODULATION = 'final_layer.adaLN_modulation.1'

_CHUNK = 1024 * 1024
_TABLE_BYTES = 256 * 1024   # far more than any part's table of tensors
_TRIES = 6


class Interrupted(RuntimeError):
    """The model could not be completed; the message says what to do."""


# --- where every byte goes -----------------------------------------------------

def _home(layer):
    """``(ComfyUI's name, rank, count)`` of a published layer; ``count`` matrices share that name."""
    if layer in _TOP:
        return _TOP[layer], 0, 1
    kind, index, rest = layer.split('.', 2)
    if kind == 'transformer_blocks' and rest in _FUSED:
        side, rank = _FUSED[rest]
        return f'double_blocks.{index}.{side}', rank, 3
    names = {'transformer_blocks': ('double_blocks', _DOUBLE),
             'single_transformer_blocks': ('single_blocks', _SINGLE)}
    block, table = names[kind]
    return f'{block}.{index}.{table[rest]}', 0, 1


def _tensors(tables):
    """The tensors of the finished file, each with the byte ranges it is made of, in download order."""
    tensors = {}
    for index, (data, table) in enumerate(tables):
        for name, info in sorted(table.items(), key=lambda item: item[1]['data_offsets'][0]):
            layer, field = name.rsplit('.', 1)
            home, rank, count = _home(layer)
            start, stop = (data + offset for offset in info['data_offsets'])
            shape = list(info['shape'])
            if field == 'weight_scale':
                shape = [shape[0], 1]   # one scale per row, spelled as a column
            elif home.endswith('_norm'):
                field = 'scale'
            shape[0] *= count
            pieces = {rank: (index, start, stop)}
            if home == _LAST_MODULATION:
                # diffusers keeps (scale, shift), the FLUX.2 release (shift, scale).
                middle = (start + stop) // 2
                pieces, count = {0: (index, middle, stop), 1: (index, start, middle)}, 2
            tensor = tensors.setdefault(f'{home}.{field}', {
                'dtype': info['dtype'], 'shape': shape, 'count': count, 'pieces': {}})
            tensor['pieces'].update(pieces)
    return tensors


def layout(tables):
    """``(header, moves)`` of the finished file.

    ``tables`` gives, for each part, where its data starts and its table of tensors.
    ``moves`` gives, for each part, its byte ranges as ``(start, stop, place)``.
    """
    entries, moves, offset = {}, [[] for _ in tables], 0
    quantized = {}
    for name, tensor in _tensors(tables).items():
        if len(tensor['pieces']) != tensor['count']:
            raise ValueError(f'The published model has no complete {name}.')
        begin = offset
        for _rank, (index, start, stop) in sorted(tensor['pieces'].items()):
            moves[index].append((start, stop, offset))
            offset += stop - start
        entries[name] = {'dtype': tensor['dtype'], 'shape': tensor['shape'], 'data_offsets': [begin, offset]}
        if name.endswith('.weight_scale'):
            quantized[name[:-len('.weight_scale')]] = _QUANT
    notice = {**_NOTICE, '_quantization_metadata': json.dumps({'format_version': '1.0', 'layers': quantized})}
    table = json.dumps({'__metadata__': notice, **entries}, separators=(',', ':')).encode()
    table += b' ' * (-len(table) % 8)
    header = struct.pack('<Q', len(table)) + table
    return header, [sorted((start, stop, place + len(header)) for start, stop, place in part) for part in moves]


def scatter(chunk, at, moves, out):
    """Write the downloaded bytes that begin at ``at`` of a part to their places in the finished file."""
    view, end = memoryview(chunk), at + len(chunk)
    index = max(0, bisect_right(moves, (at,)) - 1)
    while index < len(moves) and moves[index][0] < end:
        start, stop, place = moves[index]
        low, high = max(start, at), min(stop, end)
        if low < high:
            out.seek(place + low - start)
            out.write(view[low - at:high - at])
        index += 1


# --- the download --------------------------------------------------------------

def _get(part, start, stop=''):
    response = requests.get(SOURCE + part.name, stream=True, timeout=(20, 60),
                            headers={'Range': f'bytes={start}-{stop}', 'Accept-Encoding': 'identity'})
    response.raise_for_status()
    if response.status_code != 206:
        response.close()
        raise Interrupted('The model host refused a partial download. Try again later.')
    return response


def _table(part):
    """Where the data of a part starts, and its table of tensors."""
    with _get(part, 0, min(part.size, _TABLE_BYTES) - 1) as response:
        head = response.content
    data = 8 + struct.unpack('<Q', head[:8])[0]
    if data > len(head):
        raise Interrupted('The published model has an unexpected format.')
    table = json.loads(head[8:data])
    table.pop('__metadata__', None)
    return data, table


def _copy(part, moves, out, tell):
    """Stream one part into its places. A dropped connection resumes at the same byte."""
    digest, at, failures = hashlib.sha256(), 0, 0
    while at < part.size:
        try:
            with _get(part, at) as response:
                for chunk in response.iter_content(_CHUNK):
                    digest.update(chunk)
                    scatter(chunk, at, moves, out)
                    at += len(chunk)
                    failures = 0
                    tell(at)
        except requests.RequestException as exc:
            answer = getattr(exc, 'response', None)
            refused = answer is not None and answer.status_code < 500
            failures += 1
            if refused or failures >= _TRIES:
                raise Interrupted('The download stopped. Check the connection, then install again: '
                                  'the parts already checked are kept.') from exc
            time.sleep(2 * failures)
    if at != part.size or digest.hexdigest() != part.sha256:
        raise Interrupted('A downloaded part does not match its published fingerprint. Install again to replace it.')


def _checked_parts(work, notes, mark, total):
    """The parts an earlier attempt finished in ``work``, or none when it does not fit this model."""
    try:
        state = json.loads(notes.read_text(encoding='utf-8'))
        if state['layout'] == mark and work.stat().st_size == total:
            return [index for index in range(len(PARTS)) if index in state['parts']]
    except (OSError, ValueError, KeyError, TypeError):
        pass   # no earlier attempt, or an unreadable one: every part is downloaded
    return []


def _progress(log, number):
    """Report a part every five percent, for the panel that shows the last line."""
    said = [-1]

    def tell(at):
        share = at * 100 // PARTS[number].size
        if share // 5 != said[0]:
            said[0] = share // 5
            log(f'Part {number + 1} of {len(PARTS)}: {share}%')
    return tell


def install(target, log, *, beside=0):
    """Download the model into ``target``, ready for ComfyUI. ``beside``: bytes other downloads will take there."""
    log('Reading the published model')
    try:
        header, moves = layout([_table(part) for part in PARTS])
    except requests.RequestException as exc:
        raise Interrupted('The model could not be reached. Check the connection, then install again.') from exc
    total = len(header) + sum(stop - start for part in moves for start, stop, _place in part)
    mark = hashlib.sha256(header).hexdigest()
    target.parent.mkdir(parents=True, exist_ok=True)
    work, notes = target.with_name(target.name + '.part'), target.with_name(target.name + '.part.json')
    done = _checked_parts(work, notes, mark, total)
    if not done:
        work.unlink(missing_ok=True)
        needed = total + beside + SPARE
        if shutil.disk_usage(target.parent).free < needed:
            raise Interrupted(f'Free {needed / 1024 ** 3:.0f} GB on the drive of the ComfyUI models folder first.')
        with open(work, 'wb') as out:
            out.write(header)
            out.truncate(total)
    with open(work, 'r+b') as out:
        for number, part in enumerate(PARTS):
            if number in done:
                continue
            _copy(part, moves[number], out, _progress(log, number))
            out.flush()
            os.fsync(out.fileno())
            done.append(number)
            notes.write_text(json.dumps({'layout': mark, 'parts': done}), encoding='utf-8')
    os.replace(work, target)
    notes.unlink(missing_ok=True)
    log('Iris-360 Fast is ready')
