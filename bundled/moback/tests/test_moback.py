"""Focused contracts for the clip workflow. No local server, weights or GPU."""
import json
import shutil
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from flask import Flask
from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / 'backend'), str(ROOT / 'bundled/moback')]

from lds_moback import assets, media, routes, studio, workflow

META = {'frames': 250, 'fps': 24, 'audio': True, 'width': 1920, 'height': 1080}
OPTIONS = {'mode': 'text', 'precision': 'fp8', 'memory': 'auto', 'seed': 42, 'audio': True,
           'start': 4, 'count': 18, 'prompt': 'Evening in a garden', 'side': 720}
FFMPEG = shutil.which('ffmpeg')


def inputs(graph, kind):
    return next(node['inputs'] for node in graph.values() if node['class_type'] == kind)


@pytest.mark.parametrize(('mode', 'anchors', 'local'), [
    ('text', [], ''), ('background', [9], '5'), ('keyframe', [4, 21, 12], '0,17,8'),
])
def test_graph_keeps_picture_order_and_trims_only_the_tail(mode, anchors, local):
    edit = workflow.parse_edit({**OPTIONS, 'mode': mode, 'anchors': anchors}, META, len(anchors))
    assert (edit.width, edit.height) == (720, 406)
    graph = workflow.build('a' * 32, edit, {'vae': 'wan.safetensors'})
    node = inputs(graph, 'MoBackVideoEdit')
    assert node['task'] == workflow.TASKS[mode] and node['num_frames'] == 21
    assert (node['clip_start_frame'], node['anchor_frames']) == (0, local)
    assert ('reference_images' in node) == bool(anchors)
    assert sum(n['class_type'] == 'ImageBatch' for n in graph.values()) == max(0, len(anchors) - 1)
    assert inputs(graph, 'ImageFromBatch')['length'] == 18
    assert inputs(graph, 'SaveVideo')['filename_prefix'] == workflow.prefix('a' * 32)


@pytest.mark.parametrize('bad', [
    {'mode': 'background'}, {'mode': 'keyframe', 'anchors': [4, 4]}, {'anchors': [5]},
    {'mode': 'keyframe', 'anchors': [22]}, {'mode': 'background', 'anchors': [4, 5, 6, 7]},
    {'count': 242}, {'start': -1}, {'audio': 1}, {'seed': True}, {'prompt': '    '},
])
def test_rejects_bad_settings_before_a_queue_submission(bad):
    with pytest.raises(workflow.Refused):
        workflow.parse_edit({**OPTIONS, **bad}, META, len(bad.get('anchors', [])))


def test_loader_uses_comfy_spelling_and_never_guesses():
    values = {'high_noise_model': 'moback/MoBack-Turbo/high.safetensors', 'vae': 'wan.safetensors'}
    options = {'input': {'required': {
        'high_noise_model': [[r'moback/MoBack-Turbo\high.safetensors']],
        'vae': ['COMBO', {'options': ['wan.safetensors']}],
    }}}
    assert assets._loader_values(options, values)['high_noise_model'] == r'moback/MoBack-Turbo\high.safetensors'
    assert assets._loader_values(options, {**values, 'vae': 'missing'}) is None


def ffmpeg(*args):
    subprocess.run([FFMPEG, '-v', 'error', '-nostdin', '-n', *map(str, args)], check=True, timeout=30,
                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


@pytest.fixture
def local(tmp_path, monkeypatch):
    if not FFMPEG:
        pytest.skip('Rendering the synthetic source needs ffmpeg on PATH.')
    sample = tmp_path / 'test.mp4'
    ffmpeg('-f', 'lavfi', '-i', 'testsrc2=size=128x72:rate=24000/1001:duration=1',
           '-f', 'lavfi', '-i', 'sine=frequency=440:duration=1', '-c:v', 'libx264', '-c:a', 'aac', sample)
    for folder in ('input', 'output'):
        (tmp_path / folder).mkdir()
    state = SimpleNamespace(user='first', root=tmp_path, jobs={}, progress={})
    ctx = SimpleNamespace(data_dir=tmp_path / 'data')
    state.studio = studio.Studio(ctx)
    app = Flask(__name__)
    app.testing = True
    app.register_blueprint(routes.blueprint(state.studio))
    state.client = app.test_client()

    def add(product, kind, *, job_id, metadata, user_id, workflow_data, **kwargs):
        assert (product, kind) == (workflow.PLUGIN, workflow.JOB_KIND)
        assert all((tmp_path / 'input' / name).is_file() for name in metadata['staged_inputs'])
        state.jobs[job_id] = {'status': 'pending', 'user': user_id, 'graph': workflow_data}

    def owned(product, job_id, user):
        assert product == workflow.PLUGIN
        row = state.jobs.get(job_id)
        return row if row and row['user'] == user else None

    def cancel(product, job_id, user):
        owned(product, job_id, user)['status'] = 'cancelled'
        return 'cancelled'

    def stage(local, name, directory):
        return shutil.copyfile(local, Path(directory) / name)

    monkeypatch.setattr(routes, 'require_idle_comfy', lambda: None)
    monkeypatch.setattr(media, 'ffmpeg_path', lambda: FFMPEG)
    monkeypatch.setattr(assets, 'require', lambda precision: {'vae': 'wan.safetensors'})
    monkeypatch.setattr(studio.config, 'local_user', lambda: state.user)
    monkeypatch.setattr(studio.config, 'comfyui_dir', lambda name: str(tmp_path / name))
    monkeypatch.setattr(studio.comfy, 'ensure_input_usable', lambda path: path)
    monkeypatch.setattr(studio.comfy, 'stage_input_image', stage)
    monkeypatch.setattr(studio.comfy, 'add_plugin_job', add)
    monkeypatch.setattr(studio.comfy, 'plugin_job', owned)
    monkeypatch.setattr(studio.comfy, 'cancel_plugin_job', cancel)
    monkeypatch.setattr(studio.comfy, 'render_progress', lambda: state.progress)
    with sample.open('rb') as file:
        response = state.client.post('/sources', data={'file': (file, 'source.mp4'), 'clip_id': '52'})
    assert response.status_code == 200 and response.json['frames'] == 24 and response.json['audio']
    assert response.json['fps'] == pytest.approx(24000 / 1001)
    state.token = response.json['token']
    state.settings = {**OPTIONS, 'token': state.token}
    return state


def test_reopens_queue_result_and_recovers_sound_and_history(local):
    client = local.client
    frame = client.get(f'/sources/{local.token}/frame/7')
    assert frame.status_code == 200 and Image.open(BytesIO(frame.data)).size == (128, 72)
    assert client.get(f'/sources/{local.token}/frame/24').status_code == 400
    edit = {**local.settings, 'mode': 'keyframe', 'anchors': [7]}
    queued = client.post('/jobs', data={'edit': json.dumps(edit), 'ref': (BytesIO(frame.data), 'edit.png')})
    assert queued.status_code == 202
    job_id = queued.json['id']
    url = f'/jobs/{job_id}'
    row = local.jobs[job_id]
    assert client.delete(f'/sources/{local.token}').status_code == 200
    assert client.delete(url).status_code == 409
    staged = local.root / 'input' / inputs(row['graph'], 'LoadVideo')['file']
    assert media.probe(staged)['frames'] == 21 and not media.probe(staged)['audio']
    row['status'] = 'sent_to_comfy'
    local.progress = {'job_id': 'foreign', 'owner_confirmed': True, 'progress': 0.6}
    assert 'progress' not in client.get(url).json
    local.progress['job_id'] = job_id
    assert client.get(url).json['progress'] == 0.6
    row.update(status='completed', result_filename='../other.mp4')
    assert client.get(url).json['retry_export'] is True
    assert client.get(url + '/video').status_code == 404
    rendered = local.root / 'output' / f'{workflow.prefix(job_id)}_00001_.mp4'
    ffmpeg('-i', staged, '-frames:v', '18', '-c:v', 'libx264', rendered)
    row['result_filename'] = rendered.name
    assert client.post(url + '/export').json['status'] == 'done'
    after = studio.Studio(local.studio.ctx)
    after.completed(job_id, 'wrong.mp4', failed=True)
    metadata = media.probe(after.result(job_id))
    assert metadata['audio'] and metadata['frames'] == 18
    assert after.recent()[0]['clip_id'] == 52
    with client.get(url + '/video', headers={'Range': 'bytes=0-63'}) as response:
        assert response.status_code == 206 and len(response.data) == 64
    assert client.post(url + '/filed', json={'clip_id': 74}).json['filed'] == 74
    assert client.post(url + '/filed', json={'clip_id': 99}).status_code == 400
    local.user = 'other'
    assert client.get(url).status_code == 404 and not client.get('/jobs').json['jobs']
    local.user = 'first'
    with client.get(url + '/video') as response:
        assert response.status_code == 200
    assert client.delete(url).status_code == 200 and not after.recent()
    assert media.probe(local.root / 'test.mp4')['frames'] == 24


def test_denial_cleanup_and_cancellation(local, monkeypatch):
    client = local.client
    settings = {'edit': json.dumps(local.settings)}
    with monkeypatch.context() as patch:
        patch.setattr(routes, 'require_idle_comfy', lambda: ('Pending recovery', 409))
        assert client.post('/jobs', data=settings).status_code == 409
    with monkeypatch.context() as patch:
        paths = iter([str(local.root / 'input'), str(local.root / 'other')])
        patch.setattr(studio.config, 'comfyui_dir', lambda name: next(paths))
        assert client.post('/jobs', data=settings).status_code == 409
    assert not list((local.root / 'input').iterdir()) and not local.studio.recent()
    job = client.post('/jobs', data=settings).json
    url = '/jobs/' + job['id']
    local.jobs[job['id']]['status'] = 'stalled'
    assert client.get(url).json['status'] == 'stalled'
    assert client.post(url + '/cancel').json['status'] == 'cancelled'
    assert not (local.studio.root() / job['id'] / 'sound.m4a').exists()
    assert client.get(url + '/video').status_code == 404
    assert client.delete(url).status_code == 200
