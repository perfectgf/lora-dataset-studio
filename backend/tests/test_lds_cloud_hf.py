"""Gated Hugging Face files on a machine LDS Cloud rented, without the network: the computer's
resolver and listing, the machine's queue, a gated base placed as one complete snapshot where
huggingface_hub finds it, the training's refusal while it is not there, Setup's gated downloads,
and the computer's answer."""
import base64
import hashlib
import json
import threading
import time

import pytest

from app import config as cfg
from app.services import hf_link
from app.services.lds_cloud import hf, worker

URL = 'https://huggingface.co/krea/Krea-2-Raw/resolve/main/raw.safetensors'
LISTING = 'https://huggingface.co/api/models/black-forest-labs/FLUX.1-dev/revision/main'
CDN = ('https://us.aws.cdn.hf.co/xet-bridge-us/abc/def?Expires=1797117392&Policy=p&Signature=s'
       '&Key-Pair-Id=k&response-content-disposition=x')
COMMIT, SHA = 'c' * 40, 'a' * 64


class Reply:
    def __init__(self, status, headers=None, data=None, body=b''):
        self.status_code, self.headers, self.closed, self._data, self._body = status, headers or {}, False, data, body

    def json(self):
        if self._data is None:
            raise ValueError('no json')
        return self._data

    def iter_content(self, chunk_size=1):
        yield self._body

    def close(self):
        self.closed = True


# ── the computer: listing and links ─────────────────────────────────────────

def test_only_a_file_or_a_listing_on_hugging_face_is_resolved():
    assert hf_link.parse(URL)['repo'] == 'krea/Krea-2-Raw'
    assert hf_link.is_listing(LISTING) and not hf_link.is_listing(URL)
    for bad in ('http://huggingface.co/krea/Krea-2-Raw/resolve/main/raw.safetensors',
                'https://evil.example/krea/Krea-2-Raw/resolve/main/raw.safetensors',
                'https://huggingface.co/krea/Krea-2-Raw/blob/main/raw.safetensors',
                'https://huggingface.co/krea/Krea-2-Raw/resolve/main/../../x', ''):
        with pytest.raises(hf_link.HfError):
            hf_link.parse(bad)
    with pytest.raises(hf_link.HfError):
        hf_link.listing('https://evil.example/api/models/a/b/revision/main', 'hf-secret')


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


def test_a_small_file_kept_in_git_comes_as_its_content_only_when_asked(monkeypatch):
    body = b'{"_class_name": "FluxPipeline"}'
    monkeypatch.setattr(hf_link, '_http', lambda method, url, **kw: Reply(200, body=body))
    got = hf_link.resolve(URL, 'hf-secret', inline=True)
    assert base64.b64decode(got['content']) == body and got['sha256'] == hashlib.sha256(body).hexdigest()
    with pytest.raises(hf_link.HfError) as refused:
        hf_link.resolve(URL, 'hf-secret')                   # Setup's single files: a link or nothing
    assert 'only with your token' in str(refused.value)
    monkeypatch.setattr(hf_link, 'CONTENT_MAX', 10)
    with pytest.raises(hf_link.HfError):
        hf_link.resolve(URL, 'hf-secret', inline=True)      # too big to pass as content


def test_the_computer_lists_a_base_at_one_commit(monkeypatch):
    data = {'sha': COMMIT, 'siblings': [
        {'rfilename': 'model_index.json', 'size': 536},
        {'rfilename': 'transformer/diffusion_pytorch_model-00001-of-00003.safetensors', 'size': 9983,
         'lfs': {'sha256': SHA, 'size': 9983}},
        {'rfilename': '../escape', 'size': 1}]}
    seen = []
    monkeypatch.setattr(hf_link, '_http', lambda method, url, **kw: seen.append(kw) or Reply(200, data=data))
    assert hf_link.listing(LISTING, 'hf-secret') == {'commit': COMMIT, 'files': [
        {'path': 'model_index.json', 'size': 536, 'sha256': None},
        {'path': 'transformer/diffusion_pytorch_model-00001-of-00003.safetensors', 'size': 9983, 'sha256': SHA}]}
    assert seen[0]['params'] == {'blobs': 'true'} and seen[0]['allow_redirects'] is False


@pytest.mark.parametrize('reply, words', [
    (Reply(401), 'refused your token'),
    (Reply(403), 'accept its licence on https://huggingface.co/krea/Krea-2-Raw'),
    (Reply(404), 'no such file'),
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


# ── the machine: its queue ──────────────────────────────────────────────────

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
    assert waiting == [{'id': waiting[0]['id'], 'url': URL, 'inline': False}]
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


# ── the machine: a gated base, one complete snapshot ────────────────────────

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


def flux_like(commit):
    """A FLUX.1-dev shaped repository: small files in git, weights in large-file storage."""
    git = {'model_index.json': b'{"_class_name": "FluxPipeline"}', 'scheduler/scheduler_config.json': b'{}',
           'transformer/config.json': b'{"in_channels": 64}', 'tokenizer_2/tokenizer.json': b'{"t": 1}',
           'README.md': b'# readme'}
    lfs = {'transformer/diffusion_pytorch_model-00001-of-00002.safetensors': b'shard-one' * 50,
           'transformer/diffusion_pytorch_model-00002-of-00002.safetensors': b'shard-two' * 50,
           'vae/diffusion_pytorch_model.safetensors': b'vae' * 40, 'flux1-dev.safetensors': b'duplicate' * 99}
    files = [{'path': p, 'size': len(b), 'sha256': None} for p, b in git.items()]
    files += [{'path': p, 'size': len(b), 'sha256': hashlib.sha256(b).hexdigest()} for p, b in lfs.items()]
    return {'commit': commit, 'files': files}, git, lfs


WANTED = ('model_index.json', 'scheduler/', 'transformer/', 'tokenizer_2/', 'vae/')


def test_a_gated_base_lands_as_one_complete_snapshot(tmp_path, monkeypatch):
    monkeypatch.setenv('LDS_DATA_DIR', str(tmp_path / 'data'))
    listing, git, lfs = flux_like(COMMIT)
    asked, fetched = [], []

    def ask(url, wait=hf.WAIT, inline=False):
        asked.append((url, inline))
        if hf_link.is_listing(url):
            return listing
        path = url.split(f'/resolve/{listing["commit"]}/', 1)[1]
        if path in git:
            return {'content': base64.b64encode(git[path]).decode()}
        return {'url': 'https://cdn.example/' + path}
    monkeypatch.setattr(hf.requests, 'get', lambda url, **kw: fetched.append(url) or Download(lfs[url.split('cdn.example/', 1)[1]]))
    cache = tmp_path / 'hub'
    repo = 'black-forest-labs/FLUX.1-dev'
    snapshot = hf.place(cache, repo, WANTED, ask=ask)
    assert snapshot == cache / 'models--black-forest-labs--FLUX.1-dev' / 'snapshots' / COMMIT
    assert hf.cached(cache, repo, WANTED)
    assert all(f'/resolve/{COMMIT}/' in url for url, _ in asked[1:])         # every file at the listed commit
    assert not any('flux1-dev.safetensors' in url or 'README' in url for url, _ in asked)    # only what AI Toolkit reads
    from huggingface_hub import snapshot_download, try_to_load_from_cache
    for path, data in {**git, **lfs}.items():
        found = try_to_load_from_cache(repo, path, cache_dir=str(cache))
        if path in ('README.md', 'flux1-dev.safetensors'):
            assert not isinstance(found, str)
        else:
            assert open(found, 'rb').read() == data
    assert snapshot_download(repo, cache_dir=str(cache), local_files_only=True) == str(snapshot)
    # The Hub moves to a new commit: the weights already here are reused, nothing large is fetched again.
    fetched.clear()
    listing2, _git, _lfs = flux_like('d' * 40)
    listing.update(listing2)
    hf.place(cache, repo, WANTED, ask=ask)
    assert fetched == [] and hf.cached(cache, repo, WANTED)


def test_a_file_that_does_not_match_its_hash_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv('LDS_DATA_DIR', str(tmp_path / 'data'))
    listing, git, lfs = flux_like(COMMIT)
    same_size_other_bytes = lambda url, **kw: Download(b'X' * len(lfs[url.split('cdn.example/', 1)[1]]))  # noqa: E731
    monkeypatch.setattr(hf.requests, 'get', same_size_other_bytes)

    def ask(url, wait=hf.WAIT, inline=False):
        if hf_link.is_listing(url):
            return listing
        path = url.split(f'/resolve/{COMMIT}/', 1)[1]
        return {'content': base64.b64encode(git[path]).decode()} if path in git else {'url': 'https://cdn.example/' + path}
    with pytest.raises(ValueError) as refused:
        hf.place(tmp_path / 'hub', 'black-forest-labs/FLUX.1-dev', WANTED, ask=ask)
    assert 'SHA-256' in str(refused.value)
    assert not hf.cached(tmp_path / 'hub', 'black-forest-labs/FLUX.1-dev', WANTED)
    assert not list((tmp_path / 'hub').rglob('*.incomplete'))


class Dataset:
    def __init__(self, family, variant):
        self.train_base_model, self.train_variant, self.train_type = None, variant, family


@pytest.mark.parametrize('family, variant, repo', [
    ('krea', 'base', 'krea/Krea-2-Raw'),
    ('flux', None, 'black-forest-labs/FLUX.1-dev'),
    ('flux2klein', '9b', 'black-forest-labs/FLUX.2-klein-base-9B'),
])
def test_a_training_waits_for_its_gated_base_on_a_machine_without_token(tmp_path, monkeypatch, family, variant, repo):
    from app.services import lora_training as lt
    monkeypatch.setenv('LDS_CLOUD_MACHINE', '1')
    monkeypatch.delenv('HF_TOKEN', raising=False)
    monkeypatch.setattr(lt, '_hf_home', lambda: str(tmp_path / 'hf'))
    monkeypatch.setattr(lt, '_machine_hf_token_files', lambda: [])
    monkeypatch.setattr(lt, 'official_base_repo', lambda ds, fam, var: {'krea': 'krea/Krea-2-Raw',
                        'flux': 'black-forest-labs/FLUX.1-dev', 'flux2klein': 'black-forest-labs/FLUX.2-klein-base-9B',
                        'sdxl': None}.get(fam) if fam != 'flux2klein' or var == '9b'
                        else 'black-forest-labs/FLUX.2-klein-base-4B')
    started = []
    monkeypatch.setattr(hf, 'fetch', lambda cache, r, wanted: started.append((r, wanted)) or {
        'state': 'downloading', 'done': 17 * 10 ** 9, 'total': 34 * 10 ** 9, 'message': ''})
    with pytest.raises(ValueError) as refused:
        hf.require_training_base(Dataset(family, variant), family, variant)
    assert started == [(repo, hf.TRAINING_BASES[repo])] and '50% of 34 GB' in str(refused.value)
    assert hf.BASE_LABELS[repo] in str(refused.value)
    assert hf.require_training_base(Dataset('flux2klein', '4b'), 'flux2klein', '4b') is None   # 4B is not gated
    assert hf.require_training_base(Dataset('sdxl', None), 'sdxl', None) is None
    monkeypatch.setattr(hf, 'cached', lambda cache, r, wanted: True)
    monkeypatch.setattr(hf, '_commit', lambda cache, r: COMMIT)
    monkeypatch.setattr(hf, '_hub_commit', lambda r: COMMIT)
    assert hf.require_training_base(Dataset(family, variant), family, variant) is None        # in the cache, current
    monkeypatch.setattr(hf, '_hub_commit', lambda r: 'e' * 40)
    started.clear()
    with pytest.raises(ValueError):
        hf.require_training_base(Dataset(family, variant), family, variant)                    # the Hub moved on
    assert started == [(repo, hf.TRAINING_BASES[repo])]
    monkeypatch.setenv('HF_TOKEN', 'own')
    assert hf.require_training_base(Dataset(family, variant), family, variant) is None         # a token here
    monkeypatch.delenv('HF_TOKEN')
    monkeypatch.delenv('LDS_CLOUD_MACHINE')
    assert hf.require_training_base(Dataset(family, variant), family, variant) is None         # not a rented machine


def test_a_failed_fetch_of_a_gated_base_is_said_at_the_next_start_then_retried(tmp_path, monkeypatch):
    """Finding 24 (2026-12-13): the computer refused the Krea 2 Turbo file (its token had no access
    yet), and every training start began a new fetch before the message read that failure, so the
    person only ever saw "asking your computer". The failure is said at the next start; the start
    after it tries again."""
    refusal = ('Your Hugging Face account has no access to this model yet: accept its licence on '
               'https://huggingface.co/krea/Krea-2-Turbo, then try again.')
    tries, answered = [], threading.Event()

    def place(cache, repo, wanted, progress=None, ask=None):
        tries.append(repo)
        answered.wait(5)                # the computer answers a tick later
        raise RuntimeError(refusal)

    def answer_and_settle(repo):
        answered.set()
        deadline = time.time() + 5
        while hf._fetches[repo]['state'] in ('waiting', 'downloading') and time.time() < deadline:
            time.sleep(0.01)
        answered.clear()

    monkeypatch.setattr(hf, '_fetches', {})
    monkeypatch.setattr(hf, 'place', place)
    repo = 'krea/Krea-2-Turbo'
    wanted = hf.TRAINING_BASES[repo]
    first = hf.fetch(str(tmp_path), repo, wanted)
    assert 'is asking your computer' in hf.training_message(first, repo)
    answer_and_settle(repo)
    said = hf.fetch(str(tmp_path), repo, wanted)
    message = hf.training_message(said, repo)
    assert said['state'] == 'failed' and refusal in message and 'the Krea 2 Turbo training base' in message
    assert tries == [repo]
    again = hf.fetch(str(tmp_path), repo, wanted)                           # the next start retries
    assert again['state'] in ('waiting', 'downloading')
    answer_and_settle(repo)
    assert tries == [repo, repo]


# ── Setup, and the computer's answers ───────────────────────────────────────

def test_setup_downloads_a_gated_file_through_the_computer(monkeypatch):
    from app import setup_installer
    monkeypatch.setattr(setup_installer, '_append', lambda action, line: None)
    monkeypatch.setattr(hf, 'signed', lambda url, wait=hf.WAIT, inline=False: {'url': CDN})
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
        return 200, {'ok': True, 'jobs': [{'id': 'h0', 'url': LISTING, 'inline': False},
                                          {'id': 'h1', 'url': URL, 'inline': True}]}

    def post_json(self, path, body=None, timeout=None):
        self.posted.append((path, body))
        return 200, {'ok': True}


def test_the_computer_answers_each_waiting_file_with_its_own_token(monkeypatch):
    monkeypatch.setattr(cfg, 'secret', lambda name: {'HF_TOKEN': 'hf-secret'}.get(name))
    monkeypatch.setattr(hf_link, 'listing', lambda url, token: {'commit': COMMIT, 'files': [{'path': 'a', 'size': 1,
                                                                                         'sha256': None}]})
    seen = []
    monkeypatch.setattr(hf_link, 'resolve', lambda url, token, inline=False: seen.append((token, inline)) or {
        'url': CDN, 'expires_at': 1, 'commit': COMMIT, 'sha256': SHA, 'bytes': 3})
    machine = Machine()
    assert worker.resolve_gated(machine) == 2
    (p0, listing), (p1, file) = machine.posted
    assert listing['commit'] == COMMIT and file['url'] == CDN and seen == [('hf-secret', True)]
    assert 'hf-secret' not in json.dumps(machine.posted)

    def refuse(url, token, inline=False):
        raise hf_link.HfError(hf_link.NO_TOKEN, 403)
    monkeypatch.setattr(hf_link, 'resolve', refuse)
    machine.posted.clear()
    worker.resolve_gated(machine)
    assert machine.posted[1] == ('/api/cloud-machine/hf-resolve', {'id': 'h1', 'error': hf_link.NO_TOKEN})


def test_the_token_of_the_computer_only_serves_the_gated_files_lds_installs(monkeypatch):
    """Whoever controls the rented machine can queue any URL. With its token, the computer would
    then hand out a link to, or the content of, any file that token can read, private repositories
    included. It serves only what LDS asks: a gated training base's listing, the files AI Toolkit
    reads from it (any revision) and, exactly, a gated core Setup download or companion. Any other
    file is asked for without a token, like anyone can."""
    from app import setup_installer
    hub = 'https://huggingface.co/'
    gated = {'url': hub + 'org/gated-model/resolve/main/model.safetensors', 'gated': True,
             'companions': ({'url': hub + 'org/gated-model/resolve/main/config.json', 'dest': ('x',)},)}
    monkeypatch.setattr(setup_installer, '_MODEL_DOWNLOADS', {'gated_model': gated,
                                                              'open_model': {'url': hub + 'org/open/resolve/main/a.safetensors'}})
    allowed = [hub + 'api/models/krea/Krea-2-Turbo/revision/main',
               hub + f'krea/Krea-2-Turbo/resolve/{COMMIT}/turbo.safetensors',
               hub + f'black-forest-labs/FLUX.1-dev/resolve/{COMMIT}/transformer/model-00001-of-00003.safetensors',
               gated['url'], gated['companions'][0]['url']]
    refused = [hub + 'api/models/someone/private-repo/revision/main']
    others = [hub + 'someone/private-repo/resolve/main/weights.safetensors',
               hub + 'krea/Krea-2-Turbo/resolve/main/notes.md',
               hub + 'black-forest-labs/FLUX.1-dev/resolve/main/transformer_other/x.safetensors',
               hub + 'org/gated-model/resolve/v2/model.safetensors',
               hub + 'org/open/resolve/main/a.safetensors']
    asked = []
    monkeypatch.setattr(cfg, 'secret', lambda name: {'HF_TOKEN': 'hf-secret'}.get(name))
    monkeypatch.setattr(hf_link, 'listing', lambda url, token: asked.append(url) or {'commit': COMMIT, 'files': []})

    def http(_method, url, headers, **_kwargs):
        asked.append(url if headers.get('Authorization') else ('without a token', url))
        return Reply(302, {'location': CDN}) if headers.get('Authorization') or 'org/open' in url else Reply(401)
    monkeypatch.setattr(hf_link, '_http', http)

    class Queue(Machine):
        def get_json(self, path, timeout=None):
            return 200, {'ok': True, 'jobs': [{'id': f'j{i}', 'url': url, 'inline': True}
                                              for i, url in enumerate(allowed + refused + others)]}

    machine = Queue()
    assert worker.resolve_gated(machine) == len(allowed + refused + others)
    assert asked == allowed + [('without a token', url) for url in others]
    answers = [body for _path, body in machine.posted]
    assert [body.get('error') for body in answers[len(allowed):-1]] == [worker.GATED_REFUSED] + [
        'Hugging Face does not give this file to everyone.'] * 4
    assert answers[-1]['url'] == CDN and 'error' not in answers[-1]        # org/open: anyone can download it
