"""Studio: dropping an image on the prompt fills in the prompt that made it.

One case per source the route recognizes (services/image_prompt.py): LDS's own
records, ComfyUI's API graph, A1111/Forge `parameters` (PNG chunk or JPEG EXIF)
and a plain `prompt` chunk. An image without any keeps the field as it is."""
import io
import json
import pathlib

from PIL import Image
from PIL.PngImagePlugin import PngInfo

WORKFLOWS = pathlib.Path(__file__).resolve().parents[1] / 'workflows'
A1111 = ('masterpiece, a lighthouse at dusk, (rim light:1.2)\n'
         'Negative prompt: lowres, watermark\n'
         'Steps: 28, Sampler: DPM++ 2M, CFG scale: 6, Seed: 1, Size: 832x1216')


def _png(**chunks):
    info = PngInfo()
    for key, value in chunks.items():
        info.add_text(key, value)
    buf = io.BytesIO()
    Image.new('RGB', (32, 48), (90, 60, 40)).save(buf, 'PNG', pnginfo=info)
    return buf.getvalue()


def _drop(client, data, name='picture.png'):
    resp = client.post('/api/studio/image-prompt', data={'image': (io.BytesIO(data), name)},
                       content_type='multipart/form-data')
    assert resp.status_code == 200
    return resp.get_json()


def test_comfyui_graph_gives_the_text_on_the_samplers_positive_input(client):
    # LDS's own Krea graph: one KSampler between a positive and a negative encoder.
    graph = json.loads((WORKFLOWS / 'krea2_turbo.json').read_text(encoding='utf-8'))
    graph['24']['inputs']['text'] = 'blurry, lowres'
    graph['23']['inputs']['text'] = 'a red fox in fresh snow'
    assert _drop(client, _png(prompt=json.dumps(graph), workflow='{}')) == {
        'prompt': 'a red fox in fresh snow', 'source': 'comfyui'}
    # FLUX layout: SamplerCustomAdvanced -> BasicGuider -> FluxGuidance -> encoder fed
    # by a primitive string node.
    flux = {
        '13': {'class_type': 'SamplerCustomAdvanced', 'inputs': {
            'noise': ['25', 0], 'guider': ['22', 0], 'sampler': ['16', 0],
            'sigmas': ['17', 0], 'latent_image': ['27', 0]}},
        '16': {'class_type': 'KSamplerSelect', 'inputs': {'sampler_name': 'euler'}},
        '22': {'class_type': 'BasicGuider', 'inputs': {'model': ['12', 0], 'conditioning': ['26', 0]}},
        '26': {'class_type': 'FluxGuidance', 'inputs': {'conditioning': ['6', 0], 'guidance': 3.5}},
        '6': {'class_type': 'CLIPTextEncode', 'inputs': {'clip': ['11', 0], 'text': ['30', 0]}},
        '30': {'class_type': 'PrimitiveStringMultiline', 'inputs': {'value': 'portrait of an old sailor'}},
    }
    assert _drop(client, _png(prompt=json.dumps(flux)))['prompt'] == 'portrait of an old sailor'


def test_a1111_parameters_keep_only_the_prompt(client):
    assert _drop(client, _png(parameters=A1111)) == {
        'prompt': 'masterpiece, a lighthouse at dusk, (rim light:1.2)', 'source': 'a1111'}
    # No negative prompt: the settings line closes the prompt instead.
    assert _drop(client, _png(parameters='a quiet harbour\nSteps: 20, Sampler: Euler a'))['prompt'] == 'a quiet harbour'
    # Forge/A1111 JPEGs carry the same text in EXIF UserComment.
    exif = Image.Exif()
    exif.get_ifd(0x8769)[0x9286] = b'UNICODE\x00' + A1111.encode('utf-16-be')
    buf = io.BytesIO()
    Image.new('RGB', (32, 32), (10, 20, 30)).save(buf, 'JPEG', exif=exif)
    assert _drop(client, buf.getvalue(), 'forge.jpg')['prompt'] == 'masterpiece, a lighthouse at dusk, (rim light:1.2)'


def test_plain_prompt_chunk_and_images_without_one(client):
    assert _drop(client, _png(prompt='a ceramic teapot on a wooden table')) == {
        'prompt': 'a ceramic teapot on a wooden table', 'source': 'text'}
    assert _drop(client, _png()) == {'prompt': None, 'source': None}
    assert _drop(client, b'not an image', 'note.txt') == {'prompt': None, 'source': None}


def test_lds_images_answer_with_the_prompt_typed_in_the_studio(client, app):
    from app import db
    from app.models import LoraTestImage
    from app.services.dataset_storage import dataset_path
    ds_id = client.post('/api/dataset/create', json={'name': 'Nova', 'trigger_word': 'nova'}).get_json()['id']
    name = f'local_d{ds_id}_LoraTest_ab12cd34_00001_.png'
    with app.app_context():
        db.session.add(LoraTestImage(dataset_id=ds_id, checkpoint='z image\\nova.safetensors', strength=1.0,
                                     filename=name, prompt='standing on a pier at dawn', status='done'))
        db.session.commit()
        folder = pathlib.Path(dataset_path(ds_id))
    # The graph inside the file carries the trigger LDS injected; the record has the typed prompt.
    graph = {'3': {'class_type': 'KSampler', 'inputs': {'positive': ['6', 0]}},
             '6': {'class_type': 'CLIPTextEncode', 'inputs': {'text': 'nova, standing on a pier at dawn'}}}
    assert _drop(client, _png(prompt=json.dumps(graph)), name) == {
        'prompt': 'standing on a pier at dawn', 'source': 'lds'}
    # A Studio tile dragged from the page sends its dataset and file name.
    resp = client.post('/api/studio/image-prompt', json={'dataset_id': ds_id, 'filename': name})
    assert resp.get_json() == {'prompt': 'standing on a pier at dawn', 'source': 'lds'}
    # A dataset file with no record falls back to the metadata it carries.
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'imported.png').write_bytes(_png(parameters=A1111))
    resp = client.post('/api/studio/image-prompt', json={'dataset_id': ds_id, 'filename': 'imported.png'})
    assert resp.get_json()['source'] == 'a1111'
    for bad in ({'dataset_id': ds_id, 'filename': '../x.png'}, {'filename': name}):
        assert client.post('/api/studio/image-prompt', json=bad).status_code == 400
    assert client.post('/api/studio/image-prompt',
                       json={'dataset_id': ds_id + 99, 'filename': name}).status_code == 404
