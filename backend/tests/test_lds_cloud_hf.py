"""Gated Hugging Face files on a machine LDS Cloud rented, without the network: the computer's
resolver, the machine's queue, the file placed where huggingface_hub finds it, the training's
refusal while it is not there, Setup's gated downloads, and the computer's answer."""
import hashlib
import json
import threading
import time

import pytest

from app import config as cfg
from app.services import hf_link
from app.services.lds_cloud import hf, worker

URL = 'https://huggingface.co/krea/Krea-2-Raw/resolve/main/raw.safetensors'
CDN = ('https://us.aws.cdn.hf.co/xet-bridge-us/abc/def?Expires=1797117392&Policy=p&Signature=s'
       '&Key-Pair-Id=k&response-content-disposition=x')
COMMIT, SHA = 'c' * 40, 'a' * 64


class Reply:
    def __init__(self, status, headers=None):
        self.status_code, self.headers, self.closed = status, headers or {}, False

    def close(self):
        self.closed = True


def test_only_a_file_on_hugging_face_is_resolved():
    assert hf_link.parse(URL) == {'repo': 'krea/Krea-2-Raw', 'revision': 'main', 'filename': 'raw.safetensors',
                                  'page': 'https://huggingface.co/krea/Krea-2-Raw'}
    for bad in ('http://huggingface.co/krea/Krea-2-Raw/resolve/main/raw.safetensors',
                'https://evil.example/krea/Krea-2-Raw/resolve/main/raw.safetensors',
                'https://huggingface.co/krea/Krea-2-Raw/blob/main/raw.safetensors',
                'https://huggingface.co/krea/Krea-2-Raw/resolve/main/../../x', ''):
        with pytest.raises(hf_link.HfError):
            hf_link.parse(bad)


def test_the_computer_passes_the_signed_link_and_never_the_token(monkeypatch):
    calls = []
    reply = Reply(302, {'location': CDN, 'x-repo-commit': COMMIT, 'x-linked-etag': f'"{SHA}"',
                        'x-linked-size': '26283332608'})
    monkeypatch.setattr(hf_link, '_http', lambda method, url, **kw: calls.append((url, kw)) or reply)
    got = hf_link.resolve(URL, 'hf-secret')
    assert got == {'url': CDN, 'expires_at': 1797117392, 'commit': COMMIT, 'sha256': SHA, 'bytes': 26283332608}
    (url, kwargs), = calls
    assert url == URL and kwargs['allow_redirects'] is False and kwargs['headers']['Authorization'] == 'Bearer hf-secret'
    assert reply.closed and 'hf-secret' not in json.dumps(got)


@pytest.mark.parametrize('reply, words', [
    (Reply(401), 'refused your token'),
    (Reply(403), 'accept its licence on https://huggingface.co/krea/Krea-2-Raw'),
    (Reply(404), 'no such file'),
    (Reply(200), 'only with your token'),
    (Reply(302, {'location': 'https://huggingface.co/krea/other/resolve/main/x'}), 'does not pass on'),
    (Reply(302, {'location': CDN + '&t=hf-secret'}), 'does not pass on'),
])
def test_what_hugging_face_refuses_reads_as_one_message(monkeypatch, reply, words):
    monkeypatch.setattr(hf_link, '_http', lambda method, url, **kw: reply)
    with pytest.raises(hf_link.HfError) as refused:
        hf_link.resolve(URL, 'hf-secret')
    assert words in str(refused.value) and 'hf-secret' not in str(refused.value)


def test_no_token_on_the_computer_says_where_to_add_it(monkeypatch):
    monkeypatch.setattr(hf_link, '_http', lambda *a, **k: pytest.fail('nothing is asked without a token'))
    with pytest.raises(hf_link.HfError) as refused:
        hf_link.resolve(URL, '')
    assert 'Settings → API keys' in str(refused.value)


def test_a_waiting_file_gets_the_computers_answer(monkeypatch):
    monkeypatch.setattr(hf, '_jobs', {})
    got = {}

    def ask():
        got['result'] = hf.signed(URL, wait=5)
    thread = threading.Thread(target=ask)
    thread.start()
    for _ in range(100):
        waiting = hf.pending()
        if waiting:
            break
        time.sleep(0.02)
    assert [job['url'] for job in waiting] == [URL]
    hf.resolved(waiting[0]['id'], {'url': CDN, 'expires_at': 1, 'commit': COMMIT, 'sha256': SHA, 'bytes': 3})
    thread.join(5)
    assert got['result']['url'] == CDN and hf.pending() == []
    with pytest.raises(RuntimeError) as late:
        hf.signed(URL, wait=0.05)
    assert 'did not answer in time' in str(late.value)


def test_a_refusal_from_the_computer_reaches_the_machine(monkeypatch):
    monkeypatch.setattr(hf, '_jobs', {})
    threading.Timer(0.1, lambda: hf.failed(hf.pending()[0]['id'], hf_link.NO_TOKEN)).start()
    with pytest.raises(RuntimeError) as refused:
        hf.signed(URL, wait=5)
    assert 'Settings → API keys' in str(refused.value)


class Download:
    def __init__(self, data):
        self.data, self.status_code, self.headers = data, 200, {'content-length': str(len(data))}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        pass

    def iter_content(self, chunk_size=1):
        yield self.data

    def close(self):
        pass


def test_the_file_lands_where_huggingface_hub_finds_it(tmp_path, monkeypatch):
    data = b'weights' * 100
    got = {'url': CDN, 'commit': COMMIT, 'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)}
    monkeypatch.setattr(hf.requests, 'get', lambda url, **kw: Download(data))
    cache = tmp_path / 'hub'
    assert not hf.cached(cache, 'krea/Krea-2-Raw', 'raw.safetensors')
    pointer = hf.place(cache, 'krea/Krea-2-Raw', 'raw.safetensors', got)
    assert hf.cached(cache, 'krea/Krea-2-Raw', 'raw.safetensors') and pointer.read_bytes() == data
    from huggingface_hub import try_to_load_from_cache
    found = try_to_load_from_cache('krea/Krea-2-Raw', 'raw.safetensors', cache_dir=str(cache))
    assert found and open(found, 'rb').read() == data        # what AI Toolkit's loader falls back to
    bad = dict(got, sha256='b' * 64)
    with pytest.raises(ValueError):
        hf.place(tmp_path / 'other', 'krea/Krea-2-Raw', 'raw.safetensors', bad)
    assert not hf.cached(tmp_path / 'other', 'krea/Krea-2-Raw', 'raw.safetensors')
    assert not list((tmp_path / 'other').rglob('*.incomplete'))


class Dataset:
    train_base_model, train_variant, train_type = None, 'base', 'krea'


def test_a_krea_training_waits_for_its_gated_base_on_a_machine_without_token(tmp_path, monkeypatch):
    from app.services import lora_training as lt
    monkeypatch.setenv('LDS_CLOUD_MACHINE', '1')
    monkeypatch.delenv('HF_TOKEN', raising=False)
    monkeypatch.setattr(lt, '_hf_home', lambda: str(tmp_path / 'hf'))
    monkeypatch.setattr(lt, '_machine_hf_token_files', lambda: [])
    started = []
    monkeypatch.setattr(hf, 'fetch', lambda cache, repo, filename: started.append((repo, filename)) or {
        'state': 'downloading', 'done': 13 * 10 ** 9, 'total': 26 * 10 ** 9, 'message': ''})
    with pytest.raises(ValueError) as refused:
        hf.require_training_base(Dataset(), 'krea', 'base')
    assert started == [('krea/Krea-2-Raw', 'raw.safetensors')] and '50% of 26 GB' in str(refused.value)
    assert hf.require_training_base(Dataset(), 'sdxl', None) is None              # not a gated Krea base
    monkeypatch.setattr(hf, 'cached', lambda cache, repo, filename: True)
    assert hf.require_training_base(Dataset(), 'krea', 'base') is None            # already in the cache
    monkeypatch.setattr(hf, 'cached', lambda cache, repo, filename: False)
    monkeypatch.setenv('HF_TOKEN', 'own')
    assert hf.require_training_base(Dataset(), 'krea', 'base') is None            # the machine has a token
    monkeypatch.delenv('HF_TOKEN')
    monkeypatch.delenv('LDS_CLOUD_MACHINE')
    assert hf.require_training_base(Dataset(), 'krea', 'base') is None            # not a rented machine


def test_setup_downloads_a_gated_file_through_the_computer(monkeypatch):
    from app import setup_installer
    monkeypatch.setattr(setup_installer, '_append', lambda action, line: None)
    monkeypatch.setattr(hf, 'signed', lambda url, wait=hf.WAIT: {'url': CDN})
    gated = {'gated': True}
    monkeypatch.delenv('LDS_CLOUD_MACHINE', raising=False)
    assert setup_installer._cloud_gated_url('a', gated, URL, 'hf', {}) == (URL, {})        # not a rented machine
    monkeypatch.setenv('LDS_CLOUD_MACHINE', '1')
    assert setup_installer._cloud_gated_url('a', gated, URL, 'hf', {}) == (CDN, {'Accept-Encoding': 'identity'})
    own = {'Authorization': 'Bearer own'}
    assert setup_installer._cloud_gated_url('a', gated, URL, 'hf', own) == (URL, own)      # a token here: as usual
    assert setup_installer._cloud_gated_url('a', {}, URL, 'hf', {}) == (URL, {})           # not gated
    assert setup_installer._cloud_gated_url('a', gated, URL, 'civitai', {}) == (URL, {})


class Machine:
    def __init__(self):
        self.posted = []

    def get_json(self, path, timeout=None):
        assert path == '/api/cloud-machine/hf-queue'
        return 200, {'ok': True, 'jobs': [{'id': 'h1', 'url': URL}]}

    def post_json(self, path, body=None, timeout=None):
        self.posted.append((path, body))
        return 200, {'ok': True}


def test_the_computer_answers_each_waiting_file_with_its_own_token(monkeypatch):
    monkeypatch.setattr(cfg, 'secret', lambda name: {'HF_TOKEN': 'hf-secret'}.get(name))
    monkeypatch.setattr(hf_link, 'resolve', lambda url, token: {
        'url': CDN, 'expires_at': 1, 'commit': COMMIT, 'sha256': SHA, 'bytes': 3} if token == 'hf-secret' else None)
    machine = Machine()
    assert worker.resolve_gated(machine) == 1
    (path, body), = machine.posted
    assert path == '/api/cloud-machine/hf-resolve' and body['url'] == CDN and 'hf-secret' not in json.dumps(body)

    def refuse(url, token):
        raise hf_link.HfError(hf_link.NO_TOKEN, 403)
    monkeypatch.setattr(hf_link, 'resolve', refuse)
    machine.posted.clear()
    worker.resolve_gated(machine)
    assert machine.posted == [('/api/cloud-machine/hf-resolve', {'id': 'h1', 'error': hf_link.NO_TOKEN})]
