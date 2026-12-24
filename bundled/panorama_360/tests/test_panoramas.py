"""Ask for a panorama, finish it, cancel it and recover it through the registered HTTP API."""
import io
import json
from pathlib import Path
import shutil
import sys
from types import SimpleNamespace

import pytest
from flask import Flask
from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / 'backend'), str(ROOT / 'bundled/panorama_360')]
from app.plugins.api import PluginContext
from app.plugins.manifest import load_manifest
from app.plugins.registry import PluginRecord, PluginRegistry
from lds_panorama_360 import assets, engine, graphs, pictures, register, routes, studio

URL = '/api/panorama-360/panoramas'


@pytest.fixture
def product(tmp_path, monkeypatch):
    app = Flask(__name__)
    app.config.update(TESTING=True)
    directory = ROOT / 'bundled/panorama_360'
    manifest = load_manifest(directory)
    registry = PluginRegistry()
    registry.records[manifest.id] = PluginRecord(manifest.id, manifest, str(directory), True, state='loaded')
    assert registry.claim_manifest(manifest) is None
    app.extensions['lds_plugins'] = registry
    register(PluginContext(app, registry, manifest, tmp_path / 'plugin-data'))
    output, input_dir = tmp_path / 'output', tmp_path / 'input'
    output.mkdir()
    input_dir.mkdir()
    monkeypatch.setattr(routes, 'require_idle_comfy', lambda: None)
    monkeypatch.setattr(routes.config, 'local_user', lambda: 'test-user')
    monkeypatch.setattr(engine.config, 'comfyui_dir', lambda kind: str(output if kind == 'output' else input_dir))
    monkeypatch.setattr(engine.local_render, 'fetch_object_info_classes', lambda: set(graphs.NODES))
    monkeypatch.setattr(engine.local_render, 'gpu_vram_gb', lambda: 24)
    monkeypatch.setattr(engine, '_version', lambda *_asked: client.version)
    report = {slot: {'file': spec['filename'], 'state': 'ready'} for slot, spec in assets.MODELS.items()}
    monkeypatch.setattr(assets, 'inspect_models', lambda: report)
    monkeypatch.setattr(engine.comfy, 'ensure_input_usable', str)
    monkeypatch.setattr(engine.comfy, 'stage_input_image',
                        lambda path, name, folder: shutil.copy(path, Path(folder) / name))
    monkeypatch.setattr(engine.comfy, 'render_progress', lambda: None)
    jobs = {}

    def enqueue(plugin, kind, **kwargs):
        assert plugin == 'panorama_360' and kind == 'is_panorama_360'
        jobs[kwargs['job_id']] = {**kwargs, 'status': 'pending', 'result_filename': None, 'error': None}
        return kwargs['job_id']
    monkeypatch.setattr(engine.comfy, 'add_plugin_job', enqueue)
    monkeypatch.setattr(studio.comfy, 'plugin_job', lambda _plugin, ident, _user: jobs.get(ident))

    def stop(_plugin, ident, _user):
        """The card ends the step it is on: the queue first answers 'retry', and settles the job when asked again."""
        settled = jobs[ident]['status'] == 'stalled'
        jobs[ident].update(status='cancelled' if settled else 'stalled')
        return 'cancelled' if settled else 'retry'
    monkeypatch.setattr(studio.comfy, 'cancel_plugin_job', stop)
    monkeypatch.setattr(studio.time, 'sleep', lambda _seconds: None)
    monkeypatch.setattr(studio, 'send_to_trash', lambda path, context='': shutil.rmtree(path))
    shown = []

    class Gallery:
        """What the plugin hands to the LDS Gallery."""

        def __init__(self, user_id):
            self.user_id = user_id

        def add_finished_render(self, path, **facts):
            with Image.open(path) as image:
                shown.append({'user': self.user_id, 'size': image.size, **facts})
            return SimpleNamespace(id=len(shown))
    monkeypatch.setattr(studio, 'GalleryImages', Gallery)

    def answer(ident, canvas=None, *, tell=True, reason=None, status='failed'):
        """The queue finished a job; ``tell`` is False when LDS was closed at that moment."""
        name = f'LDS_Panorama360_{ident}_00001_.png' if canvas else None
        if canvas:
            canvas.save(output / name, compress_level=1)
        jobs[ident].update(status='completed' if canvas else status, result_filename=name, error=reason)
        if tell:
            with app.app_context():
                registry.job_handlers['is_panorama_360'][1](
                    ident, name, failed=not canvas, reason=reason, metadata=jobs[ident]['metadata'])
    client = app.test_client()
    client.version, client.shown = '0.27.0', shown
    client.jobs, client.answer, client.output, client.input, client.report = jobs, answer, output, input_dir, report
    return client


def photo(size, colour):
    stream = io.BytesIO()
    Image.new('RGB', size, colour).save(stream, 'JPEG')
    stream.seek(0)
    return stream, 'photo.jpg'


def ask(client, **fields):
    response = client.post(URL, data=fields, content_type='multipart/form-data')
    assert response.status_code == 202, response.get_json()
    return response.get_json()['panorama']


def decoded():
    """A canvas as the graph saves it: 256 pixels of context, 3200 + 32 of panorama, 256 of context."""
    canvas = Image.new('RGB', (3744, 1600), (10, 20, 30))
    canvas.paste((200, 20, 30), (256, 0, 256 + 32, 1600))            # the start, before it is closed
    canvas.paste((40, 20, 30), (256 + 3200, 0, 256 + 3232, 1600))    # what was drawn past the right edge
    return canvas


def test_a_described_place_becomes_a_closed_panorama(product):
    made = ask(product, prompt='a quiet lake.  Ahead, a pier.', people='0', seed='7')
    assert made['status'] == 'queued' and made['seed'] == 7
    graph = product.jobs[made['id']]['workflow_data']
    assert graph['4']['inputs']['text'] == (
        'A seamless 360-degree equirectangular panorama of a quiet lake. Ahead, a pier. No people are present anywhere '
        'in the space, with continuous left-right wrap, a stable horizon, natural lighting, and detailed textures.')
    assert {node['class_type'] for node in graph.values()} <= graphs.NODES
    levels = [float(value) for value in graph['6']['inputs']['sigmas'].split(',')]
    assert len(levels) == 9 and levels[0] == 1 and levels[-1] == 0 and levels == sorted(levels, reverse=True)
    assert levels[7] == pytest.approx(0.455604, abs=1e-6)
    assert [(graph[node]['inputs']['index'], graph[node]['inputs']['amount']) for node in ('11', '12')] == [(184, 16), (2, 16)]
    product.answer(made['id'], decoded())
    done = product.get(f'{URL}/{made["id"]}').json['panorama']
    assert done['status'] == 'done' and list(product.output.iterdir()) == [], 'the working file is read and gone'
    kept = product.get(f'{URL}/{made["id"]}/file')
    assert 'attachment' in kept.headers['Content-Disposition'] and b'GPano:ProjectionType="equirectangular"' in kept.data
    with Image.open(io.BytesIO(kept.data)) as panorama:
        assert panorama.size == (3200, 1600)
        reds = [panorama.getpixel((column, 800))[0] for column in (0, 16, 31, 32, 3199)]
    assert reds == [40, 120, 195, 10, 10], 'the left edge continues what was drawn past the right one'
    for kind, size in (('view', (3200, 1600)), ('thumb', (480, 240))):
        with Image.open(io.BytesIO(product.get(f'{URL}/{made["id"]}/{kind}').data)) as picture:
            assert picture.format == 'WEBP' and picture.size == size


def test_a_finished_panorama_enters_the_gallery_once(product):
    made = ask(product, prompt='a quiet lake', seed='7')
    assert product.shown == []
    product.answer(made['id'], decoded())
    assert product.shown == [{
        'user': 'test-user', 'size': (3200, 1600), 'collection': 'panorama_360', 'title': '360° Panorama',
        'key': made['id'], 'prompt': 'a quiet lake', 'seed': 7, 'model': 'Iris-360', 'aspect': '2:1',
        'created': made['created']}]
    product.get(f'{URL}/{made["id"]}')
    studio.catch_up(product.application)
    assert len(product.shown) == 1, 'one deleted from the Gallery does not come back'


def test_panoramas_the_gallery_missed_are_added_after_the_next_start(product, monkeypatch):
    def full(*_args, **_facts):
        raise OSError('No space left on device')
    gallery, idents = studio.GalleryImages, []
    # An LDS from before the Gallery took them, then a Gallery that cannot take one now.
    for answer in (SimpleNamespace(), SimpleNamespace(add_finished_render=full)):
        monkeypatch.setattr(studio, 'GalleryImages', lambda _user, answer=answer: answer)
        idents.append(ask(product, prompt='a quiet lake')['id'])
        product.answer(idents[-1], decoded())
        assert product.get(f'{URL}/{idents[-1]}').json['panorama']['status'] == 'done'
    ask(product, prompt='still being made')
    monkeypatch.setattr(studio, 'GalleryImages', gallery)
    studio.catch_up(product.application)
    assert [picture['key'] for picture in product.shown] == idents, 'the oldest first, and only finished ones'


def test_ends_decoded_in_two_tones_meet_in_one():
    canvas = Image.new('RGB', (3744, 1600), (96, 60, 200))        # the tile the left end is decoded in
    canvas.paste((104, 60, 190), (1872, 0, 3744, 1600))           # and the right one
    panorama = pictures.close_ring(canvas)
    around = [panorama.getpixel((column, height)) for column in (3100, 3199, 0, 16, 31, 100) for height in (0, 800, 1599)]
    assert all(abs(value - wanted) <= 1 for pixel in around for value, wanted in zip(pixel, (100, 60, 195))), around
    assert panorama.getpixel((640, 800)) == (96, 60, 200) and panorama.getpixel((2500, 800)) == (104, 60, 190), 'far away, nothing moves'


def test_a_finished_panorama_turns_in_a_gif_made_once(product, monkeypatch):
    made = ask(product, prompt='a quiet lake')
    url = f'{URL}/{made["id"]}/gif'
    assert product.post(url).status_code == 404, 'there is nothing to turn yet'
    product.answer(made['id'], decoded())
    assert product.get(url).status_code == 404, 'it is made when it is asked for'
    drawn = []
    monkeypatch.setattr(pictures, 'turn', lambda panorama: drawn.append(panorama.size) or b'GIF89a')
    assert product.post(url).json == product.post(url).json == {'ok': True} and drawn == [(3200, 1600)]
    kept = product.get(url)
    assert (kept.data, kept.mimetype) == (b'GIF89a', 'image/gif') and '.gif' in kept.headers['Content-Disposition']


def test_a_turn_starts_ahead_goes_right_and_comes_back():
    ahead, right, behind, left = (200, 30, 30), (30, 160, 30), (30, 30, 200), (190, 180, 30)
    place = Image.new('RGB', (3200, 1600), behind)
    for start, colour in ((400, left), (1200, ahead), (2000, right)):
        place.paste(colour, (start, 0, start + 800, 1600))
    place.paste((240, 240, 240), (0, 0, 3200, 800))   # the sky, down to the horizon
    with Image.open(io.BytesIO(pictures.turn(place))) as gif:
        assert (gif.n_frames, gif.size, gif.info['loop']) == (100, (640, 360), 0)
        seen = []
        for number in range(100):
            gif.seek(number)
            assert gif.info['duration'] == 90
            if number % 25 == 0:
                view = gif.convert('RGB')
                seen.append(view.getpixel((320, 200)))
                assert min(view.getpixel((320, 160))) > 220, 'the horizon stays level, at half the height'
    assert all(abs(value - wanted) < 12 for pixel, colour in zip(seen, (ahead, right, behind, left))
               for value, wanted in zip(pixel, colour)), seen


def test_even_the_busiest_place_stays_light():
    noise = Image.merge('RGB', [Image.effect_noise((3200, 1600), 200) for _ in range(3)])
    data = pictures.turn(noise)
    with Image.open(io.BytesIO(data)) as gif:
        assert len(data) <= 10_000_000 and gif.n_frames == 100 and gif.width >= 320


def test_photos_are_framed_for_the_model_in_their_order(product):
    made = ask(product, prompt='', people='1', photos=[photo((4000, 3000), (200, 0, 0)), photo((900, 1600), (0, 0, 200))])
    job = product.jobs[made['id']]
    graph, names = job['workflow_data'], job['metadata']['staged_inputs']
    with Image.open(product.input / names[0]) as first, Image.open(product.input / names[1]) as second:
        assert (first.size, second.size) == ((1152, 864), (720, 1280)) and first.getpixel((9, 9))[0] > 190
    assert [graph[node]['inputs']['image'] for node in ('20', '23')] == names
    assert graph['25']['inputs']['conditioning'] == ['22', 0] and graph['9']['inputs']['conditioning'] == ['25', 0]
    assert graph['4']['inputs']['text'].endswith('panorama, with continuous left-right wrap, a stable horizon, '
                                                 'natural lighting, and detailed textures.')
    assert float(graph['6']['inputs']['sigmas'].split(',')[7]) == pytest.approx(0.417698, abs=1e-6)


def test_what_cannot_be_made_is_refused_with_a_reason(product):
    for fields, said in (({'prompt': ' ... '}, 'Describe the place'), ({'prompt': 'x' * 1601}, '1600 characters'),
                         ({'prompt': 'a lake', 'seed': 'x'}, 'seed'),
                         ({'photos': [photo((99, 99), 0) for _ in range(5)]}, 'up to 4 photos'),
                         ({'photos': [(io.BytesIO(b'text'), 'photo.jpg')]}, 'could not be opened')):
        response = product.post(URL, data=fields, content_type='multipart/form-data')
        assert response.status_code == 400 and said in response.get_json()['error'], response.get_json()
    product.version = '0.26.2'   # it has every node, and fails on the 8-bit file
    response = product.post(URL, data={'prompt': 'a lake'}, content_type='multipart/form-data')
    assert response.status_code == 409 and '0.27 or newer' in response.get_json()['error']
    for product.version in ('v0.48.0-10-ga5473d48e', '1.0', '', 'nightly'):
        assert product.get('/api/panorama-360/status').json['old_comfyui'] == ''
    product.report['model'] = {'file': None, 'state': 'missing'}
    response = product.post(URL, data={'prompt': 'a lake'}, content_type='multipart/form-data')
    assert response.status_code == 409 and response.get_json()['missing'] == ['panorama_360_model']
    assert product.get(URL).json['panoramas'] == [] and not product.jobs


def test_a_panorama_the_queue_refuses_leaves_nothing_behind(product, monkeypatch):
    def refuse(*_args, **_kwargs):
        raise ValueError('The queue is closed.')
    monkeypatch.setattr(engine.comfy, 'add_plugin_job', refuse)
    response = product.post(URL, data={'photos': [photo((800, 600), 0)]}, content_type='multipart/form-data')
    assert response.status_code == 400 and response.get_json()['error'] == 'The queue is closed.'
    assert product.get(URL).json['panoramas'] == [] and list(product.input.iterdir()) == []


def test_a_cancelled_panorama_ignores_a_late_answer(product):
    made = ask(product, prompt='a lake', photos=[photo((800, 600), 0)])
    assert len(list(product.input.iterdir())) == 1
    assert product.delete(f'{URL}/{made["id"]}').status_code == 400, 'one being made is cancelled first'
    assert product.post(f'{URL}/{made["id"]}/cancel').json['panorama']['status'] == 'cancelled'
    assert product.jobs[made['id']]['status'] == 'cancelled', 'the next one can be asked for at once'
    assert list(product.input.iterdir()) == [], 'its photo does not stay in the ComfyUI folder'
    product.answer(made['id'], decoded())
    assert product.get(f'{URL}/{made["id"]}').json['panorama']['status'] == 'cancelled'
    assert list(product.output.iterdir()) == [] and product.get(f'{URL}/{made["id"]}/file').status_code == 404
    assert product.delete(f'{URL}/{made["id"]}').status_code == 200 and product.get(URL).json['panoramas'] == []


@pytest.mark.parametrize('tell', (True, False))
@pytest.mark.parametrize('reason', (None, 'ComfyUI restarted while this was rendering.'))
def test_a_job_the_queue_cancelled_did_not_fail(product, tell, reason):
    """The queue calls it a failure; its row says cancelled, with a reason when nobody asked for it."""
    made = ask(product, prompt='a lake')
    product.answer(made['id'], tell=tell, reason=reason, status='cancelled')
    record = product.get(f'{URL}/{made["id"]}').json['panorama']
    assert (record['status'], record['error']) == ('cancelled', reason)


def test_a_job_that_ended_while_lds_was_closed_is_caught_up(product):
    done, broken, lost = (ask(product, prompt=place) for place in ('a lake', 'a cave', 'a roof'))
    product.answer(done['id'], decoded(), tell=False)
    product.answer(broken['id'], tell=False, reason='Out of memory')
    assert product.get(f'{URL}/{done["id"]}').json['panorama']['status'] == 'done'
    failed = product.get(f'{URL}/{broken["id"]}').json['panorama']
    assert (failed['status'], failed['error']) == ('failed', 'Out of memory')
    del product.jobs[lost['id']]
    assert product.get(f'{URL}/{lost["id"]}').json['panorama']['status'] == 'queued', 'a moment without a job is normal'
    path = next(path for path in studio_records(product) if lost['id'] in str(path))
    path.write_text(json.dumps({**json.loads(path.read_text()), 'updated': 0}))
    assert 'interrupted' in product.get(f'{URL}/{lost["id"]}').json['panorama']['error']


def studio_records(product):
    return (product.input.parent / 'plugin-data').rglob('record.json')
