"""Civitai links for LDS Cloud, without the network: a fake Civitai answers every call."""
import calendar

import pytest

from app.services import civitai_link as cl

SHA = 'AB' * 32
LORA_FILE = {'id': 77, 'name': 'Painting Style.safetensors', 'type': 'Model', 'primary': True, 'sizeKB': 56075.02734375,
             'metadata': {'format': 'SafeTensor', 'fp': 'fp16', 'size': 'full'}, 'hashes': {'SHA256': SHA},
             'downloadUrl': 'https://civitai.com/api/download/models/1558543'}
PICKLE = {'id': 78, 'name': 'Painting Style.pt', 'type': 'Model', 'primary': False, 'sizeKB': 10,
          'metadata': {'format': 'PickleTensor'}, 'hashes': {'SHA256': 'CD' * 32}}
VERSION = {'id': 1558543, 'modelId': 264290, 'name': 'v1.0', 'baseModel': 'Pony',
           'model': {'name': 'Abstract Painting', 'type': 'LORA'}, 'files': [PICKLE, LORA_FILE]}
B2 = ('https://b2.civitai.com/file/bucket/model/style.safetensors?Authorization='
      '3_20261212213220_aaaaaaaaaaaaaaaaaaaaaaaa_bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb_004_20261212223220_0055_dnld'
      '&b2ContentDisposition=attachment')


class Reply:
    def __init__(self, status, data=None, headers=None):
        self.status_code, self._data, self.headers, self.closed = status, data, headers or {}, False

    def json(self):
        if self._data is None:
            raise ValueError('no json')
        return self._data

    def close(self):
        self.closed = True


class FakeCivitai:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        assert kwargs.get('allow_redirects') is False          # a redirect is never followed
        reply = self.routes.get(url)
        return reply() if callable(reply) else (reply or Reply(404))


@pytest.fixture
def civitai(monkeypatch):
    def install(routes):
        fake = FakeCivitai(routes)
        monkeypatch.setattr(cl, '_http', fake)
        return fake
    return install


def test_links_of_model_pages_and_downloads_name_their_version():
    assert cl.parse('https://civitai.com/models/264290/abstract-painting?modelVersionId=1558543') == {
        'model_id': 264290, 'version_id': 1558543, 'file_query': {}}
    assert cl.parse('civitai.com/models/264290') == {'model_id': 264290, 'version_id': None, 'file_query': {}}
    assert cl.parse('https://civitai.red/models/264290/')['model_id'] == 264290
    assert cl.parse('https://civitai.com/api/download/models/1558543?type=Model&format=SafeTensor&fp=fp16&token=x') == {
        'model_id': None, 'version_id': 1558543, 'file_query': {'type': 'Model', 'format': 'SafeTensor', 'fp': 'fp16'}}
    for bad, words in (('', 'Paste a Civitai link'), ('https://huggingface.co/x/y', 'not a Civitai link'),
                       ('https://civitai.com/images/123', 'model pages and download links'),
                       ('ftp://civitai.com/models/1', 'not a Civitai link')):
        with pytest.raises(cl.LinkError) as refused:
            cl.parse(bad)
        assert words in str(refused.value)


def test_types_and_base_models_are_labels_lds_understands():
    assert [cl.kind_of(t) for t in ('LORA', 'LoCon', 'DoRA', 'Checkpoint')] == ['lora', 'lora', 'lora', 'checkpoint']
    with pytest.raises(cl.LinkError) as refused:
        cl.kind_of('TextualInversion')
    assert 'LoRAs and checkpoints only' in str(refused.value)
    labels = {'SDXL 1.0': 'sdxl', 'Pony': 'sdxl', 'Illustrious': 'sdxl', 'NoobAI': 'sdxl', 'Pony V7': None,
              'Flux.1 D': 'flux', 'Flux.1 Krea': 'flux', 'Flux.2 Klein 9B': 'flux2klein', 'ZImageTurbo': 'zimage',
              'Z-Image Turbo': 'zimage', 'SD 1.5': None, 'Wan Video 2.2 T2V-A14B': None, '': None}
    assert {name: cl.family_of(name) for name in labels} == labels


def test_the_file_is_the_safetensors_one_or_the_one_a_download_link_names():
    fp32 = dict(LORA_FILE, id=79, primary=False, metadata={'format': 'SafeTensor', 'fp': 'fp32', 'size': 'full'})
    assert cl.choose_file([PICKLE, LORA_FILE, fp32])['id'] == 77
    assert cl.choose_file([PICKLE, LORA_FILE, fp32], {'fp': 'fp32'})['id'] == 79
    assert cl.choose_file([PICKLE]) is None                 # never a pickle
    with pytest.raises(cl.LinkError, match='variant'):
        cl.describe(VERSION, wanted={'fp': 'fp32'})
    assert cl.describe(dict(VERSION, files=[LORA_FILE, fp32]), wanted={'fp': 'fp32'})['download_url'] == (
        'https://civitai.com/api/download/models/1558543?fp=fp32')


def test_civitai_metadata_becomes_a_profile_entry(civitai):
    fake = civitai({'https://civitai.com/api/v1/model-versions/1558543': Reply(200, VERSION)})
    item = cl.read('https://civitai.com/models/264290?modelVersionId=1558543', key='c-key')
    assert item == {
        'key': 'civitai:1558543:77', 'source': 'https://civitai.com/models/264290?modelVersionId=1558543',
        'model_id': 264290, 'version_id': 1558543, 'file_id': 77, 'name': 'Abstract Painting', 'version': 'v1.0',
        'kind': 'lora', 'civitai_type': 'LORA', 'base_model': 'Pony', 'family': 'sdxl',
        'file': 'Painting Style.safetensors', 'sha256': SHA.lower(), 'bytes': 57420828,
        'download_url': 'https://civitai.com/api/download/models/1558543'}
    (method, url, kwargs), = fake.calls
    assert kwargs['headers']['Authorization'] == 'Bearer c-key' and url.startswith('https://civitai.com/api/')


def test_a_model_page_without_version_takes_the_newest_with_weights(civitai):
    old = dict(VERSION, id=1, files=[dict(LORA_FILE, id=5)])
    pickle_only = dict(VERSION, id=2, files=[PICKLE])
    civitai({'https://civitai.com/api/v1/models/264290': Reply(200, {
        'id': 264290, 'name': 'Abstract Painting', 'type': 'LORA', 'modelVersions': [pickle_only, old]})})
    item = cl.read('https://civitai.com/models/264290/abstract-painting')
    assert (item['version_id'], item['file_id'], item['name']) == (1, 5, 'Abstract Painting')


@pytest.mark.parametrize('reply, key, words', [
    (Reply(404), None, 'no model at this link'),
    (Reply(401), None, 'Add your Civitai API key in LDS on your computer'),
    (Reply(403), 'c-key', 'refused this download with your Civitai key'),
    (Reply(200, dict(VERSION, files=[dict(LORA_FILE, hashes={})])), None, 'SHA-256'),
    (Reply(200, dict(VERSION, model={'type': 'Workflows'})), None, 'LoRAs and checkpoints only'),
])
def test_civitai_refusals_read_as_one_clear_message(civitai, reply, key, words):
    civitai({'https://civitai.com/api/v1/model-versions/1558543': reply})
    with pytest.raises(cl.LinkError) as refused:
        cl.read('https://civitai.com/api/download/models/1558543', key=key)
    assert words in str(refused.value)


def test_the_download_link_is_the_temporary_one_and_never_carries_the_key(civitai):
    url = 'https://civitai.com/api/download/models/1558543'
    reply = Reply(307, headers={'location': B2})
    fake = civitai({url: lambda: reply})
    got = cl.resolve_download(url, key='c-key')
    assert got == {'url': B2, 'expires_at': calendar.timegm((2026, 12, 12, 22, 32, 20, 0, 0, 0))}
    assert 'c-key' not in repr(got) and reply.closed
    (_method, _url, kwargs), = fake.calls
    assert kwargs['stream'] is True and kwargs['headers']['Authorization'] == 'Bearer c-key'


@pytest.mark.parametrize('reply, key, words', [
    (Reply(307, headers={'location': '/login?returnUrl=%2Fmodels%2F1'}), None, 'sign in'),
    (Reply(302, headers={'location': 'https://b2.civitai.com/file/x?token=c-key'}), 'c-key', 'does not pass on'),
    (Reply(302, headers={'location': 'http://b2.civitai.com/file/x'}), None, 'does not pass on'),
    (Reply(401), 'c-key', 'with your Civitai key'),
    (Reply(404), None, 'no file at this link'),
    (Reply(200), None, 'did not give a download link'),
])
def test_a_download_link_civitai_will_not_give_is_explained(civitai, reply, key, words):
    url = 'https://civitai.com/api/download/models/1558543'
    civitai({url: reply})
    with pytest.raises(cl.LinkError) as refused:
        cl.resolve_download(url, key=key)
    assert words in str(refused.value) and (key is None or key not in str(refused.value))


def test_the_key_goes_to_civitai_only(civitai):
    fake = civitai({})
    for url in ('https://evil.example/api/download/models/1', 'http://civitai.com/api/download/models/1',
                'https://civitai.com/models/1'):
        with pytest.raises(cl.LinkError):
            cl.resolve_download(url, key='c-key')
    assert fake.calls == []


def test_temporary_links_say_when_they_expire():
    assert cl.link_expiry(B2) == calendar.timegm((2026, 12, 12, 22, 32, 20, 0, 0, 0))
    s3 = 'https://bucket.s3.amazonaws.com/f?X-Amz-Date=20261212T213220Z&X-Amz-Expires=3600&X-Amz-Signature=s'
    assert cl.link_expiry(s3) == calendar.timegm((2026, 12, 12, 22, 32, 20, 0, 0, 0))
    assert cl.link_expiry('https://cdn.example/f?Expires=1800000000') == 1800000000
    assert cl.link_expiry('https://cdn.example/f') is None
