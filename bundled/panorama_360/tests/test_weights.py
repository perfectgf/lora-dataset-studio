"""The published parts become ComfyUI's one file: names, order, fingerprints, and a download that breaks."""
import hashlib
import json
from pathlib import Path
import random
import struct
import sys

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / 'backend'), str(ROOT / 'bundled/panorama_360')]
from lds_panorama_360 import weights

SIZES = {'I8': 1, 'BF16': 2, 'F32': 4}
QUANTIZED = {'transformer_blocks.0.attn.to_k': (4, 8), 'transformer_blocks.0.attn.to_q': (4, 8),
             'transformer_blocks.0.attn.to_v': (4, 8), 'transformer_blocks.0.attn.to_out.0': (8, 4),
             'single_transformer_blocks.0.attn.to_qkv_mlp_proj': (12, 8)}
PLAIN = {'x_embedder.weight': (8, 4), 'transformer_blocks.0.attn.norm_added_k.weight': (4,),
         'norm_out.linear.weight': (6, 8)}


def published(seed):
    """One part as Speridlabs writes it, and what each of its tensors holds."""
    noise, table, data, held = random.Random(seed), {}, b'', {}
    names = [(f'{layer}.weight', 'I8', shape) for layer, shape in QUANTIZED.items()]
    names += [(f'{layer}.weight_scale', 'F32', shape[:1]) for layer, shape in QUANTIZED.items()]
    names += [(name, 'BF16', shape) for name, shape in PLAIN.items()]
    # Alphabetical, like the real files: k comes before q, and the split falls in the middle of the model.
    for name, dtype, shape in sorted(names)[:7] if seed == 0 else sorted(names)[7:]:
        size = SIZES[dtype]
        for side in shape:
            size *= side
        held[name] = noise.randbytes(size)
        table[name] = {'dtype': dtype, 'shape': list(shape), 'data_offsets': [len(data), len(data) + size]}
        data += held[name]
    head = json.dumps({'__metadata__': {'format': 'pt'}, **table}).encode()
    return struct.pack('<Q', len(head)) + head + data, held


class Host:
    """The model host, with byte ranges and a line that can drop."""

    def __init__(self, files):
        self.files, self.asked, self.drop_at = files, [], {}

    def get(self, url, *, headers, **_options):
        name = url.rsplit('/', 1)[1]
        start, stop = headers['Range'].removeprefix('bytes=').split('-')
        self.asked.append((name, int(start), bool(stop)))
        return Answer(self, name, int(start), int(stop) + 1 if stop else len(self.files[name]))


class Answer:
    status_code = 206

    def __init__(self, host, name, start, stop):
        self.host, self.name, self.start, self.content = host, name, start, host.files[name][start:stop]

    def raise_for_status(self):
        return None

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return None

    def iter_content(self, size):
        drop = self.host.drop_at.pop(self.name, None)
        for at in range(0, len(self.content), size):
            if drop is not None and self.start + at >= drop:
                raise weights.requests.ConnectionError('the line dropped')
            yield self.content[at:at + size]


@pytest.fixture
def host(monkeypatch):
    parts = {f'part-{seed}': published(seed) for seed in range(2)}
    host = Host({name: data for name, (data, _held) in parts.items()})
    host.held = {name: value for _data, held in parts.values() for name, value in held.items()}
    monkeypatch.setattr(weights, 'PARTS', tuple(
        weights.Part(name, len(data), hashlib.sha256(data).hexdigest()) for name, data in host.files.items()))
    monkeypatch.setattr(weights.requests, 'get', host.get)
    monkeypatch.setattr(weights.time, 'sleep', lambda _seconds: None)
    monkeypatch.setattr(weights, '_CHUNK', 13)   # tensors and halves are cut across chunks
    monkeypatch.setattr(weights, 'SPARE', 0)
    return host


def read(path):
    raw = path.read_bytes()
    data = 8 + struct.unpack('<Q', raw[:8])[0]
    assert data % 8 == 0
    table = json.loads(raw[8:data])
    notes = table.pop('__metadata__')
    ends = sorted(item['data_offsets'] for item in table.values())
    assert ends[0][0] == 0 and ends[-1][1] == len(raw) - data
    assert all(before[1] == after[0] for before, after in zip(ends, ends[1:])), 'no hole and no overlap'
    return {name: (item['shape'], raw[data + item['data_offsets'][0]:data + item['data_offsets'][1]])
            for name, item in table.items()}, notes


def check(path, held):
    tensors, notes = read(path)
    block = 'transformer_blocks.0.attn.'
    for field, shape in (('weight', [12, 8]), ('weight_scale', [12, 1])):
        fused = b''.join(held[f'{block}{matrix}.{field}'] for matrix in ('to_q', 'to_k', 'to_v'))
        assert tensors[f'double_blocks.0.img_attn.qkv.{field}'] == (shape, fused)
    assert tensors['single_blocks.0.linear1.weight'][0] == [12, 8]
    assert tensors['single_blocks.0.linear1.weight_scale'][0] == [12, 1]
    assert tensors['double_blocks.0.txt_attn.norm.key_norm.scale'] == ([4], held[f'{block}norm_added_k.weight'])
    last = held['norm_out.linear.weight']
    assert tensors['final_layer.adaLN_modulation.1.weight'] == ([6, 8], last[48:] + last[:48]), 'shift first, then scale'
    assert tensors['img_in.weight'][1] == held['x_embedder.weight']
    layers = json.loads(notes['_quantization_metadata'])['layers']
    assert set(layers) == {'double_blocks.0.img_attn.qkv', 'double_blocks.0.img_attn.proj', 'single_blocks.0.linear1'}
    assert all(item == {'format': 'int8_tensorwise', 'full_precision_matrix_mult': True} for item in layers.values())
    assert 'Black Forest Labs' in notes['notice'] and 'speridlabs/iris-360' in notes['source']


def test_the_parts_become_the_file_comfyui_loads(host, tmp_path):
    target, said = tmp_path / 'diffusion_models' / 'iris.safetensors', []
    weights.install(target, said.append)
    check(target, host.held)
    assert [path.name for path in target.parent.iterdir()] == ['iris.safetensors'], 'no working file is left'
    assert 'Part 2 of 2: 100%' in said


def test_a_dropped_line_resumes_at_the_same_byte(host, tmp_path):
    host.drop_at['part-1'] = 130
    weights.install(tmp_path / 'iris.safetensors', lambda _line: None)
    check(tmp_path / 'iris.safetensors', host.held)
    assert ('part-1', 130, False) in host.asked


def test_a_damaged_part_is_refused_and_only_that_part_is_fetched_again(host, tmp_path):
    target, sound = tmp_path / 'iris.safetensors', host.files['part-1']
    host.files['part-1'] = sound[:-1] + bytes([sound[-1] ^ 1])
    with pytest.raises(weights.Interrupted, match='fingerprint'):
        weights.install(target, lambda _line: None)
    assert not target.exists()
    host.files['part-1'], host.asked[:] = sound, []
    weights.install(target, lambda _line: None)
    check(target, host.held)
    assert [name for name, _start, table in host.asked if not table] == ['part-1']


def test_a_full_disk_is_said_before_anything_is_written(host, tmp_path, monkeypatch):
    with pytest.raises(weights.Interrupted, match='Free .* GB'):
        weights.install(tmp_path / 'iris.safetensors', lambda _line: None, beside=10 ** 18)
    monkeypatch.setattr(weights, 'SPARE', 10 ** 18)
    with pytest.raises(weights.Interrupted, match='Free .* GB'):
        weights.install(tmp_path / 'iris.safetensors', lambda _line: None)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize('chosen', [False, True])
def test_the_model_goes_where_lds_looks_for_it(chosen, tmp_path, monkeypatch):
    from app import config
    from lds_panorama_360 import assets
    places = {'comfyui.base_dir': str(tmp_path / 'ComfyUI'), 'comfyui.models_dir': str(tmp_path / 'library') if chosen else ''}
    written = []
    monkeypatch.setattr(config, 'get', lambda key, default=None: places.get(key, default))
    monkeypatch.setattr(assets.local_render, 'resolve_comfyui_base', lambda path: {'valid': True, 'resolved': path})
    monkeypatch.setattr(assets.comfy, 'clear_model_caches', lambda: None)
    monkeypatch.setattr(assets.weights, 'install', lambda target, _log, beside: written.extend((target, beside)))
    assert assets._install_model(lambda _line: None) == 0
    assert str(written[0].parent) in assets.models.search_roots('diffusion_models')
    assert (tmp_path / 'library' in written[0].parents) == chosen
    assert written[1] == assets.MODELS['text_encoder']['bytes'] + assets.MODELS['vae']['bytes'], 'the disk must hold all three'
