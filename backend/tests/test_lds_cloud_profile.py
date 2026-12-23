"""LDS Cloud's cloud profile without the network: the folder a Civitai file lands in, the machine's
download pipeline, the profile's capture and merge, the order a new machine is prepared in, and
Destroy saving the work first. Fake channels stand for the machine, a fake Civitai for Civitai."""
import io
import json
import sqlite3
import struct
import threading
import time
import zipfile
from types import SimpleNamespace

import pytest

from app import config as cfg
from app.routes import lds_cloud as routes
from app.services import civitai_link
from app.services.lds_cloud import channel, exchange, journal, machine, models, profile, vast, worker

SHA = 'ab' * 32


def safetensors(path, keys, metadata=None, payload=b''):
    header = {key: {'dtype': 'F16', 'shape': [1], 'data_offsets': [0, 2]} for key in keys}
    if metadata:
        header['__metadata__'] = metadata
    blob = json.dumps(header).encode('utf-8')
    path.write_bytes(struct.pack('<Q', len(blob)) + blob + payload)
    return path


def item(**changes):
    base = {'key': 'civitai:11:22', 'source': 'https://civitai.com/models/1?modelVersionId=11', 'model_id': 1,
            'version_id': 11, 'file_id': 22, 'name': 'Style', 'version': 'v1', 'kind': 'lora', 'civitai_type': 'LORA',
            'base_model': 'Pony', 'family': 'sdxl', 'file': 'style.safetensors', 'sha256': SHA, 'bytes': None,
            'download_url': 'https://civitai.com/api/download/models/11'}
    return {**base, **changes}


# ── the folder: the file's own header decides, the listing only labels ──────

KOHYA_SD = ['lora_unet_input_blocks_4_1_proj_in.lora_down.weight']
KREA_LORA = ['diffusion_model.txtfusion.0.lora_A.weight']
FLUX_LORA = ['double_blocks.0.img_attn.qkv.lora_A.weight']


@pytest.mark.parametrize('keys, listed, expected', [
    (KOHYA_SD, {'family': 'sdxl', 'base_model': 'Pony'}, ('loras', 'sdxl', 'sdxl')),
    (KREA_LORA, {'family': 'sdxl', 'base_model': 'Pony'}, ('loras', 'krea', 'krea')),          # bytes win
    (FLUX_LORA, {'family': 'flux2klein', 'base_model': 'Flux.2 Klein 9B'}, ('loras', 'flux2klein', 'flux2klein')),
    (KOHYA_SD, {'family': None, 'base_model': 'SD 1.5'}, ('loras', '', None)),                  # SD 1.x, not SDXL
])
def test_a_lora_goes_to_the_family_folder_the_studio_reads(tmp_path, keys, listed, expected):
    path = safetensors(tmp_path / 'f.part', keys)
    folder_type, sub, family, note = models.destination(path, item(**listed))
    assert (folder_type, sub, family) == expected
    assert bool(note) == (family is None)
    if note:
        assert 'The Studio does not test SD 1.5 LoRAs' in note and "ComfyUI's loras folder" in note


@pytest.mark.parametrize('keys, listed, expected', [
    (['model.diffusion_model.input_blocks.0.0.weight', 'first_stage_model.decoder.conv_in.weight',
      'conditioner.embedders.1.model.ln_final.weight'], {'family': 'sdxl', 'base_model': 'SDXL 1.0'},
     ('checkpoints', '', 'sdxl')),
    (['layers.0.attention.qkv.weight'], {'family': 'zimage', 'base_model': 'ZImageTurbo'},
     ('diffusion_models', 'z image', 'zimage')),
    (['txtfusion.0.weight', 'blocks.0.attn.wq.weight'], {'family': None, 'base_model': 'Other'},
     ('diffusion_models', 'krea', 'krea')),
    (['blocks.0.self_attn.q.weight'], {'family': None, 'base_model': 'Wan Video'}, ('diffusion_models', '', None)),
])
def test_a_checkpoint_or_a_unet_only_model_is_told_apart_by_its_header(tmp_path, keys, listed, expected):
    path = safetensors(tmp_path / 'f.part', keys)
    folder_type, sub, family, note = models.destination(path, item(kind='checkpoint', **listed))
    assert (folder_type, sub, family) == expected
    assert bool(note) == (family is None)


@pytest.fixture
def comfy(tmp_path, monkeypatch):
    """A ComfyUI models folder and a data folder of their own; this LDS is a rented machine."""
    models_dir = tmp_path / 'ComfyUI' / 'models'
    monkeypatch.setenv('LDS_DATA_DIR', str(tmp_path / 'data'))
    monkeypatch.setenv('LDS_CLOUD_MACHINE', '1')
    monkeypatch.setattr(cfg, 'comfyui_dir', lambda kind: models_dir if kind == 'models' else None)
    from app.services import comfy_model_paths
    monkeypatch.setattr(comfy_model_paths, 'write_root',
                        lambda kind: str(models_dir / 'loras') if kind == 'loras' else None)
    monkeypatch.setattr(models, '_jobs', None)
    monkeypatch.setattr(models, '_pc_seen', 0.0)
    return models_dir


def test_the_same_file_is_kept_and_another_one_gets_its_own_name(comfy, tmp_path):
    first = tmp_path / 'a.part'
    first.write_bytes(b'one')
    import hashlib
    same = item(sha256=hashlib.sha256(b'one').hexdigest())
    dest = models.place(first, 'loras', 'sdxl', same)
    assert dest == comfy / 'loras' / 'sdxl' / 'style.safetensors' and dest.read_bytes() == b'one'
    again = tmp_path / 'b.part'
    again.write_bytes(b'one')
    assert models.place(again, 'loras', 'sdxl', same) == dest and not again.exists()
    other = tmp_path / 'c.part'
    other.write_bytes(b'two')
    moved = models.place(other, 'loras', 'sdxl', item(sha256=hashlib.sha256(b'two').hexdigest()))
    assert moved.name == 'style-11.safetensors' and dest.read_bytes() == b'one'
    assert models.safe_name('../x/My: LoRA?.safetensors') == 'My_ LoRA.safetensors'


class Download:
    def __init__(self, data, status=200):
        self.data, self.status_code = data, status
        self.headers = {'content-length': str(len(data))}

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


def _finished(job_id, timeout=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = next(j for j in models.jobs()['jobs'] if j['id'] == job_id)
        if job['state'] not in models.ACTIVE:
            return job
        time.sleep(0.05)
    raise AssertionError('the download did not finish')


def test_a_pasted_link_waits_for_the_computer_then_lands_checked(comfy, tmp_path, monkeypatch):
    import hashlib
    weights = tmp_path / 'weights'
    safetensors(weights, KOHYA_SD, payload=b'x' * 64)
    data = weights.read_bytes()
    fetched = []
    monkeypatch.setattr(models.requests, 'get', lambda url, **kw: fetched.append(url) or Download(data))
    job = models.add('https://civitai.com/models/1?modelVersionId=11')
    assert job['state'] == 'waiting' and job['message'] == models.PC_OFFLINE      # no computer asked yet
    assert models.pending() == [{'id': job['id'], 'link': job['link'], 'expect': {}}]
    assert models.jobs()['jobs'][0]['message'] == models.WAITING_PC
    described = item(sha256=hashlib.sha256(data).hexdigest(), bytes=len(data))
    models.resolved(job['id'], described, 'https://b2.civitai.com/file/x?Authorization=t', 1)
    done = _finished(job['id'])
    assert done['state'] == 'done' and done['dest'] == 'loras/sdxl/style.safetensors'
    assert (comfy / 'loras' / 'sdxl' / 'style.safetensors').read_bytes() == data
    assert not list((comfy / models.STAGING).iterdir())
    assert 'b2.civitai.com' not in (journal.folder() / models.STORE).read_text(encoding='utf-8')
    recorded = journal.snapshot()['models']
    assert [(m['key'], m['sha256'], m['bytes'], m['folder']) for m in recorded] == [
        ('civitai:11:22', described['sha256'], len(data), 'loras/sdxl/style.safetensors')]
    assert models.add('https://civitai.com/models/1?modelVersionId=11')['id'] == job['id']   # already there
    assert fetched == ['https://b2.civitai.com/file/x?Authorization=t']


def test_a_file_that_does_not_match_its_published_hash_is_refused(comfy, monkeypatch):
    monkeypatch.setattr(models.requests, 'get', lambda url, **kw: Download(b'not the published file'))
    job = models.add('https://civitai.com/api/download/models/11')
    models.pending()
    models.resolved(job['id'], item(), 'https://b2.civitai.com/file/x', None)
    failed = _finished(job['id'])
    assert failed['state'] == 'failed' and 'does not match the SHA-256' in failed['message']
    assert not (comfy / 'loras' / 'sdxl').exists() and not list((comfy / models.STAGING).iterdir())
    assert models.retry(job['id'])['state'] == 'waiting'
    with pytest.raises(civitai_link.LinkError):
        models.resolved(job['id'], dict(item(), sha256='short'), 'https://b2.civitai.com/file/x')


def test_model_variants_and_expected_hashes_are_not_interchangeable(comfy, monkeypatch):
    base = 'https://civitai.com/api/download/models/11'
    first = models.add(base + '?fp=fp16')
    second = models.add(base + '?fp=fp32')
    assert first['id'] != second['id'] and second['link'].endswith('?fp=fp32')
    assert models.add(base + '?fp=fp32&token=discarded')['id'] == second['id']
    pinned = models.add(base, {'sha256': SHA})
    assert models.add(base, {'sha256': SHA})['id'] == pinned['id']
    other = models.add(base, {'sha256': 'cd' * 32})
    assert other['id'] != pinned['id']
    monkeypatch.setattr(models.requests, 'get', lambda *_a, **_kw: pytest.fail('must not download'))
    refused = models.resolved(other['id'], item(), 'https://b2.civitai.com/file/x')
    assert refused['state'] == 'failed' and refused['message'] == civitai_link.FILE_CHANGED
    assert other['id'] not in models._urls


def test_only_public_civitai_fields_survive_queueing_and_reopening(comfy, monkeypatch):
    raw = 'https://civitai.com/api/download/models/11?fp=fp32&token=sentinel#sentinel'
    job = models.add(raw)
    assert job['link'] == 'https://civitai.com/api/download/models/11?fp=fp32'
    path = journal.folder() / models.STORE
    assert 'sentinel' not in path.read_text(encoding='utf-8')
    legacy = json.loads(path.read_text(encoding='utf-8'))
    legacy[0].update(link=raw, item=item(source=raw, download_url=raw))
    path.write_text(json.dumps(legacy), encoding='utf-8')
    monkeypatch.setattr(models, '_jobs', None)
    assert 'sentinel' not in json.dumps([models.jobs(), models.pending()])
    assert 'sentinel' not in path.read_text(encoding='utf-8')


# ── the profile: capture and merge ──────────────────────────────────────────

def snapshot(setup=(), plugins=(), models_=()):
    return {'setup': [{'action': a, 'plugin': p, 'bytes': b} for a, p, b in setup],
            'plugins': [{'id': i, 'name': i.title(), 'version': v, 'members': i.startswith('patreon.')}
                        for i, v in plugins],
            'models': [item(key=k, sha256=SHA, bytes=b) for k, b in models_]}


def test_capture_adds_what_is_new_and_a_removal_holds():
    p = profile._empty()
    first = snapshot(setup=[('face_scoring', None, None)], plugins=[('local.video', '1.0')],
                     models_=[('civitai:11:22', 100)])
    assert profile.merge(p, 'ldscloud-a', first)
    assert set(p['setup']) == {'face_scoring'} and set(p['plugins']) == {'local.video'} and set(p['models']) == {'civitai:11:22'}
    assert profile.remove(p, 'models', 'civitai:11:22')
    assert not profile.merge(p, 'ldscloud-a', first)              # still on the machine, not new: stays out
    assert 'civitai:11:22' not in p['models']
    later = snapshot(setup=[('face_scoring', None, None), ('krea_model', None, 9 * 10 ** 9)],
                     plugins=[('local.video', '1.1')], models_=[('civitai:11:22', 100)])
    assert profile.merge(p, 'ldscloud-a', later)
    assert p['setup']['krea_model']['bytes'] == 9 * 10 ** 9 and p['plugins']['local.video']['version'] == '1.1'
    assert profile.merge(p, 'ldscloud-a', snapshot(setup=[('face_scoring', None, None)]))
    assert 'local.video' not in p['plugins']                     # uninstalled on the machine
    assert profile.merge(p, 'ldscloud-b', snapshot(models_=[('civitai:11:22', 100)]))
    assert 'civitai:11:22' in p['models']                        # installed again on the next machine


def test_removing_a_plugin_takes_its_own_setup_actions():
    p = profile._empty()
    profile.merge(p, 'a', snapshot(setup=[('face_scoring', None, None), ('video_model', 'local.video', 5)],
                                   plugins=[('local.video', '1.0')]))
    profile.remove(p, 'plugins', 'local.video')
    assert set(p['setup']) == {'face_scoring'}
    assert 'local.video' not in p['plugins']


def test_capture_does_not_change_the_pinned_profile_hash_or_save_query_credentials():
    p = profile._empty()
    model = item(source=item()['source'] + '&token=sentinel')
    profile.merge(p, 'a', {'models': [model]})
    assert 'sentinel' not in json.dumps(p)
    profile.merge(p, 'a', {'models': [dict(model, sha256='cd' * 32)]})
    assert p['models'][model['key']]['sha256'] == SHA


def test_a_plugins_downloads_follow_their_plugin_and_leave_with_it(tmp_path, monkeypatch):
    """Finding 25 (2026-12-13): SeedVR2's two model downloads were journaled with no owner, so the
    profile kept them as core Setup items after SeedVR2 was uninstalled with its downloads; the next
    machine failed on "unknown action" and the offers still counted 3.9 GB for them. A store plugin's
    download now names its plugin: it is put back after that plugin and leaves with it, from the
    machine's snapshot and from the profile. A plugin that comes with LDS stays with the core."""
    from types import SimpleNamespace
    from app import setup_installer
    monkeypatch.setenv('LDS_DATA_DIR', str(tmp_path / 'data'))
    monkeypatch.setenv('LDS_CLOUD_MACHINE', '1')

    def record(pid, bundled=False):
        return SimpleNamespace(id=pid, bundled=bundled, legacy=None,
                               manifest=SimpleNamespace(name=pid.title(), version='1.0.6'))

    registry = SimpleNamespace(records={'seedvr2': record('seedvr2'), 'camera_angles': record('camera_angles', True)})
    downloads = {'seedvr2_model': {'plugin': 'seedvr2'}, 'camera_model': {'plugin': 'camera_angles'}, 'krea_vae': {}}
    monkeypatch.setattr(setup_installer, '_plugin_registry', lambda: registry)
    monkeypatch.setattr(setup_installer, 'plugin_action_spec', lambda action: None)
    monkeypatch.setattr(setup_installer, 'model_download_spec', downloads.get)
    for action in downloads:
        journal.record_setup(action)
    on_machine = journal.snapshot(registry)
    assert {i['action']: i['plugin'] for i in on_machine['setup']} == {
        'seedvr2_model': 'seedvr2', 'camera_model': None, 'krea_vae': None}
    p = profile._empty()
    profile.merge(p, 'ldscloud-a', on_machine)
    steps = [s['id'] for s in profile.plan(p, members_allowed=False)[0]]
    assert steps == ['settings', 'setup:camera_model', 'setup:krea_vae', 'plugin:seedvr2', 'apply',
                     'setup:seedvr2_model']
    del registry.records['seedvr2']                              # uninstalled with its downloads
    on_machine = journal.snapshot(registry)
    assert [i['action'] for i in on_machine['setup']] == ['camera_model', 'krea_vae']
    assert profile.merge(p, 'ldscloud-a', on_machine)
    assert set(p['setup']) == {'camera_model', 'krea_vae'} and p['plugins'] == {}
    fresh = profile._empty()                                     # never read while SeedVR2 was there
    profile.merge(fresh, 'ldscloud-b', on_machine)
    assert set(fresh['setup']) == {'camera_model', 'krea_vae'}
    p['setup']['orphan_model'] = {'action': 'orphan_model', 'plugin': 'seedvr2', 'bytes': 5 * 10 ** 9}
    assert 'orphan_model' not in [i['key'] for i in profile.items(p)]      # never installed, never priced
    assert profile.totals(p)['bytes'] == 2 * profile.UNKNOWN_BYTES


def test_the_estimate_counts_the_profile_downloads():
    p = profile._empty()
    assert profile.totals(p)['gigabytes'] == vast.PLAN_GB == profile.PLAN_GB
    profile.merge(p, 'a', snapshot(setup=[('krea_model', None, 9 * 10 ** 9), ('face_scoring', None, None)],
                                   models_=[('civitai:11:22', 2 * 10 ** 9)]))
    p['backup'] = {'name': 'lds-full-backup-1.zip', 'bytes': 10 ** 9, 'at': 1}
    totals = profile.totals(p)
    assert totals['bytes'] == 9 * 10 ** 9 + profile.UNKNOWN_BYTES + 2 * 10 ** 9 + 10 ** 9
    assert totals['gigabytes'] == profile.BASE_GB + 14 and totals['count'] == 4
    assert [i['kind'] for i in profile.items(p)] == ['backup', 'setup', 'setup', 'models']
    assert not profile.items(p)[0]['removable']


# ── the next machine: the order of its preparation ──────────────────────────

def full_profile():
    p = profile._empty()
    profile.merge(p, 'a', snapshot(setup=[('face_scoring', None, None), ('video_model', 'local.video', 5),
                                          ('members_model', 'patreon.studio', 5)],
                                   plugins=[('local.video', '1.0'), ('patreon.studio', '2.0')],
                                   models_=[('civitai:11:22', 100)]))
    p['backup'] = {'name': 'lds-full-backup-20261212-120000.zip', 'bytes': len(_zip()), 'at': 1}
    return p


def test_a_new_machine_gets_the_backup_setup_plugins_then_models():
    steps, notes = profile.plan(full_profile(), members_allowed=False)
    assert [s['id'] for s in steps] == ['restore:lds-full-backup-20261212-120000.zip', 'settings',
                                        'setup:face_scoring', 'plugin:local.video', 'apply', 'setup:video_model',
                                        'model:civitai:11:22']
    assert notes == ['Link Patreon on the machine (Plugins → Patreon) to reinstall your members plugins: '
                     'Patreon.Studio.']
    steps, notes = profile.plan(full_profile(), members_allowed=True)
    assert [s['id'] for s in steps][3:7] == ['plugin:local.video', 'plugin:patreon.studio', 'apply',
                                             'setup:members_model'] and notes == []


class FakeMachine:
    """The machine's LDS as the worker sees it through its channel."""

    def __init__(self, backup_zip=b'', patreon_linked=False):
        self.calls, self.boot, self.backup_zip, self.forgotten = [], 'boot-1', backup_zip, []
        self.backup_result = {'ok': True, 'datasets_total': 0, 'datasets_backed_up': 0, 'skipped': [],
                              'loras_included': True, 'loras_total': 0, 'runs_total': 0}
        self.restore_result = {'ok': True, 'datasets_total': 0, 'restored': 0, 'skipped': [],
                               'config_restored': True, 'runs_restored': 0, 'loras_restored': 0, 'loras_skipped': []}
        self.host, self.port, self.token, self.csrf = 'h', 1, 't', None
        self.patreon_linked = patreon_linked

    def get_json(self, path, timeout=None):
        self.calls.append(('GET', path))
        if path == '/api/plugins/store/patreon':
            return 200, {'status': 'ready', 'patreon': {'linked': self.patreon_linked,
                                                        'status': 'active' if self.patreon_linked else None}}
        if path == '/api/health':
            return 200, {'ok': True, 'boot': self.boot}
        if path.endswith('/status') and path.startswith('/api/setup/install/'):
            return 200, {'state': 'success'}
        if path in ('/api/backup/full/restore/status',):
            return 200, {'state': 'done', 'result': self.restore_result}
        if path == '/api/backup/full/status':
            return 200, {'state': 'done', 'result': {**self.backup_result, 'name': 'lds-full-backup-20261212-130000.zip',
                                                    'size_bytes': len(self.backup_zip)}}
        if path == '/api/cloud-machine/models':
            return 200, {'ok': True, 'jobs': [{'id': 'j1', 'state': 'done', 'sha256': SHA}]}
        if path == '/api/cloud-machine/profile':
            return 200, {'ok': True, 'profile': snapshot(), 'fingerprint': 'fp-1'}
        if path == '/api/cloud-machine/resolve-queue':
            return 200, {'ok': True, 'jobs': [{'id': 'j9', 'link': 'https://civitai.com/models/1?modelVersionId=11'}]}
        if path == '/api/setup/comfyui/restart':
            return 200, {'available': True, 'phase': 'idle', 'pending': False, 'held': False, 'last': None}
        raise AssertionError(path)

    def post_json(self, path, body=None, timeout=None):
        self.calls.append(('POST', path, body))
        if path == '/api/plugins/store/plan':
            return 200, {'plan_id': 'p' * 64, 'packages': [{'id': body['id']}], 'patreon_required': [],
                         'purchase_required': []}
        if path == '/api/plugins/apply':
            self.boot = 'boot-2'
            return 200, {'ok': True, 'restarting': True}
        if path == '/api/cloud-machine/models':
            return 200, {'ok': True, 'job': {'id': 'j1', 'state': 'waiting'}}
        if path == '/api/cloud-machine/backup/forget':
            self.forgotten.append(body['name'])
        if path == '/api/plugins/store/patreon/unlink':
            assert body == {}
            self.patreon_linked = False
            return 200, {'status': 'unlinked', 'can_manage': True}
        return 200, {'ok': True}

    def upload(self, path, field, file_path, progress=None, timeout=None):
        self.calls.append(('UPLOAD', path, field))
        return 200, {'ok': True, 'kind': 'full', 'running': True}

    def download(self, path, dest, progress=None, timeout=None):
        self.calls.append(('DOWNLOAD', path))
        dest.write_bytes(self.backup_zip)
        return len(self.backup_zip)


@pytest.fixture
def computer(tmp_path, monkeypatch):
    monkeypatch.setenv('LDS_DATA_DIR', str(tmp_path / 'data'))
    monkeypatch.delenv('LDS_CLOUD_MACHINE', raising=False)
    monkeypatch.setattr(worker, 'POLL', 0)
    for name in ('prepare', 'backup', 'destroy'):
        worker.reset(name)
    record = {'id': '501', 'label': 'ldscloud-abc', 'rented_at': 1, 'prepare': True}
    machine.save(worker.folder(), record)
    return record


def _saved_profile():
    p = full_profile()
    profile.save(worker.folder(), p)
    (worker.folder() / profile.BACKUPS).mkdir(parents=True)
    archive = worker.folder() / profile.BACKUPS / p['backup']['name']
    archive.write_bytes(_zip())
    return archive


@pytest.mark.parametrize('bad_restore', [
    {'ok': False}, {'skipped': [{'entry': 'a'}]}, {'loras_skipped': [{'name': 'b'}]},
    {'config_restored': False}, {'datasets_total': 1}, {'datasets_total': 1, 'restored': 1},
    {'runs_restored': 1}, {'loras_restored': 1}, {'runs_restored': None},
])
def test_incomplete_restore_never_replaces_the_good_copy_even_after_restart(computer, monkeypatch, bad_restore):
    archive = _saved_profile()
    before = archive.read_bytes()
    fake = FakeMachine(_zip(), patreon_linked=True)
    fake.restore_result.update(bad_restore)
    monkeypatch.setattr(worker, 'connect', lambda *args, **kwargs: fake)
    monkeypatch.setattr(vast, 'instance', lambda *_: {'id': 501, 'label': computer['label']})
    monkeypatch.setattr(vast, 'destroy', lambda *_: pytest.fail('incomplete restore'))
    with pytest.raises(worker.BackupError, match='Wait'):
        worker.save_backup(fake, computer)  # early Destroy, before the upload
    worker.prepare('k', computer)
    paused = machine.load(worker.folder())
    assert paused['restore_failed'] and not paused.get('prepared') and not paused.get('prepared_steps')
    worker.reset('prepare')
    worker.prepare('k', paused)
    assert worker.status('501')['prepare']['state'] == 'paused'
    worker.periodic_backup('k', paused)
    worker.periodic_backup('k', paused)
    worker.destroy('k', paused)
    assert worker.status('501')['destroy']['state'] == 'save_failed'
    assert machine.load(worker.folder()) == paused and fake.patreon_linked
    assert [c[0] for c in fake.calls if c[0] in ('UPLOAD', 'DOWNLOAD')] == ['UPLOAD']
    assert profile.load(worker.folder())['backup']['name'] == archive.name and archive.read_bytes() == before


def test_an_accepted_restore_resumes_polling_without_importing_twice(computer, monkeypatch):
    archive = _saved_profile()
    record = machine.note(worker.folder(), '501', restoring=archive.name, restore_submitted=True)
    fake = FakeMachine(_zip())
    monkeypatch.setattr(worker, 'connect', lambda *args, **kwargs: fake)
    worker.prepare('k', record)
    assert not [c for c in fake.calls if c[0] == 'UPLOAD']
    assert ('GET', '/api/backup/full/restore/status') in fake.calls
    record = machine.load(worker.folder())
    assert record['prepared'] and not record['restoring']
    assert worker.save_backup(fake, record) == 'saved'


def test_unknown_restore_upload_is_not_replayed_or_assumed_successful(computer, monkeypatch):
    archive = _saved_profile()
    record = machine.note(worker.folder(), '501', restoring=archive.name, restore_submitted=False)
    fake = FakeMachine(_zip())
    monkeypatch.setattr(worker, 'connect', lambda *args, **kwargs: fake)
    worker.prepare('k', record)
    assert machine.load(worker.folder())['restore_failed']
    assert not [c for c in fake.calls if c[0] == 'UPLOAD' or 'restore/status' in c[1]]
    with pytest.raises(worker.BackupError, match='protected'):
        worker.save_backup(fake, computer)


def test_the_preparation_runs_in_order_and_resumes_nothing_twice(computer, monkeypatch):
    _saved_profile()
    fake = FakeMachine()
    monkeypatch.setattr(worker, 'connect', lambda key, record, force=False: fake)
    worker.prepare('k', computer)
    order = [c[1] if c[0] != 'POST' or c[1] != '/api/plugins/store/plan' else 'plan:' + c[2]['id']
             for c in fake.calls if c[0] in ('POST', 'UPLOAD')
             and c[1] not in ('/api/plugins/store/install', '/api/cloud-machine/comfyui-hold')]
    assert order[:4] == ['/api/backup/full/restore', '/api/cloud-machine/settings', 'plan:local.video',
                         '/api/plugins/apply']
    assert sorted(order[4:]) == ['/api/cloud-machine/models', '/api/setup/install/face_scoring',
                                 '/api/setup/install/video_model']                        # all at the same time
    assert ('POST', '/api/cloud-machine/models', {'link': 'https://civitai.com/api/download/models/11',
                                                  'expect': {'sha256': SHA}}) in fake.calls
    state = worker.status('501')['prepare']
    assert state['state'] == 'done' and state['done'] == state['total'] == 7 and state['failed'] == []
    assert 'Link Patreon on the machine' in state['notes'][0]
    record = machine.load(worker.folder())
    assert record['prepared'] is True and len(record['prepared_steps']) == 7
    fake.calls.clear()
    worker.prepare('k', record)                                  # nothing is done twice
    assert [c for c in fake.calls if c[0] in ('POST', 'UPLOAD')] == []


@pytest.mark.parametrize('restarts', [False, True])
def test_a_machine_takes_the_datasets_that_wait_while_it_still_installs(computer, monkeypatch, restarts):
    """A first machine often has no restart to wait for: neither plugins nor saved work come back on it."""
    if restarts:
        _saved_profile()
    else:
        profile.save(worker.folder(), {**profile._empty(), 'setup': {'face_scoring': {'action': 'face_scoring'}}})
    monkeypatch.setattr(exchange, '_next', lambda: {'id': 1})
    took = {}

    class Machine(FakeMachine):
        def post_json(self, path, body=None, timeout=None):
            took.setdefault(path, exchange.due(machine.load(worker.folder())))
            return super().post_json(path, body, timeout)
    fake = Machine()
    monkeypatch.setattr(worker, 'connect', lambda key, record, force=False: fake)
    worker.prepare('k', computer)
    assert took['/api/cloud-machine/settings'] is False and took['/api/setup/install/face_scoring'] is True
    assert took.get('/api/plugins/apply', False) is False


def test_the_preparation_restarts_comfyui_at_the_plugins_restart_and_at_its_end_only(computer, monkeypatch):
    _saved_profile()
    fake = FakeMachine()
    monkeypatch.setattr(worker, 'connect', lambda key, record, force=False: fake)
    worker.prepare('k', computer)
    seen = []
    for call in fake.calls:
        if call[:2] == ('POST', '/api/cloud-machine/comfyui-hold'):
            seen.append('hold' if call[2]['hold'] else 'release')
        elif call[:2] == ('GET', '/api/setup/comfyui/restart'):
            seen.append('wait for the restart')
        elif call[0] == 'POST' and call[1] in ('/api/setup/install/face_scoring', '/api/plugins/apply',
                                                '/api/setup/install/video_model'):
            seen.append(call[1])
    assert seen[:5] == ['hold', 'release', 'wait for the restart', 'hold', '/api/plugins/apply']
    assert sorted(seen[5:7]) == ['/api/setup/install/face_scoring', '/api/setup/install/video_model']
    assert seen[7:] == ['release']


def test_the_computer_holds_the_machine_comfyui_restarts(client, monkeypatch):
    monkeypatch.delenv('LDS_CLOUD_MACHINE', raising=False)
    assert client.post('/api/cloud-machine/comfyui-hold', json={'hold': True}).status_code == 404
    monkeypatch.setenv('LDS_CLOUD_MACHINE', '1')
    held = client.post('/api/cloud-machine/comfyui-hold', json={'hold': True, 'seconds': 900}).get_json()
    assert held['ok'] is True and held['held'] is True
    assert client.post('/api/cloud-machine/comfyui-hold', json={'hold': False}).get_json()['held'] is False


@pytest.mark.parametrize('interrupted_at', ['before_apply', 'restart_reply'])
def test_unfinished_setup_and_plugins_resume_after_a_disconnect(computer, monkeypatch, interrupted_at):
    p = profile._empty()
    profile.merge(p, 'a', snapshot(setup=[('face_scoring', None, None)], plugins=[('local.video', '1')]))
    profile.save(worker.folder(), p)
    fake = FakeMachine()
    monkeypatch.setattr(worker, 'connect', lambda *args, **kwargs: fake)
    monkeypatch.setattr(worker, 'SETUP_RETRY_AFTER', 0)
    post, get = fake.post_json, fake.get_json

    def interrupt(path, *args, **kwargs):
        response = post(path, *args, **kwargs)
        if path == '/api/setup/install/face_scoring':
            return 500, {'error': 'not ready'}
        if path == '/api/plugins/apply' and interrupted_at == 'restart_reply':
            raise worker.channel.ChannelError('lost the reply')
        return response

    def read(path, *args, **kwargs):
        if path == '/api/health' and interrupted_at == 'before_apply':
            raise worker.channel.ChannelError('lost the connection after installing')
        return get(path, *args, **kwargs)

    monkeypatch.setattr(fake, 'get_json', read)
    monkeypatch.setattr(fake, 'post_json', interrupt)
    worker.prepare('k', computer)
    paused = machine.load(worker.folder())
    assert paused['apply_pending'] and not paused.get('prepared')
    assert 'setup:face_scoring' not in paused['prepared_steps'] and 'apply' not in paused['prepared_steps']
    monkeypatch.setattr(fake, 'get_json', get)
    monkeypatch.setattr(fake, 'post_json', post)
    worker.prepare('k', paused)
    record = machine.load(worker.folder())
    assert record['prepared'] and not record['apply_pending'] and 'apply' in record['prepared_steps']
    assert 'setup:face_scoring' in record['prepared_steps']
    posted = [call[1] for call in fake.calls if call[0] == 'POST']
    assert posted.count('/api/plugins/store/install') == posted.count('/api/plugins/apply') == 1
    assert posted.count('/api/setup/install/face_scoring') == 1         # it waits for the restart


def test_a_setup_item_that_failed_is_tried_again_after_a_disconnect(computer, monkeypatch):
    p = profile._empty()
    profile.merge(p, 'a', snapshot(setup=[('face_scoring', None, None)], models_=[('civitai:11:22', 100)]))
    profile.save(worker.folder(), p)
    fake, failed = FakeMachine(), threading.Event()
    monkeypatch.setattr(worker, 'connect', lambda *args, **kwargs: fake)
    post = fake.post_json

    def interrupt(path, *args, **kwargs):
        response = post(path, *args, **kwargs)
        if path == '/api/setup/install/face_scoring':
            failed.set()
            return 500, {'error': 'not ready'}
        if path == '/api/cloud-machine/models':
            assert failed.wait(5)
            raise worker.channel.ChannelError('lost the connection')
        return response

    monkeypatch.setattr(fake, 'post_json', interrupt)
    worker.prepare('k', computer)
    paused = machine.load(worker.folder())
    assert not paused.get('prepared') and paused['prepared_steps'] == ['settings']
    assert worker.status('501')['prepare']['state'] == 'paused'
    monkeypatch.setattr(fake, 'post_json', post)
    worker.prepare('k', paused)
    record = machine.load(worker.folder())
    assert record['prepared'] and record['failed_steps'] == [] and len(record['prepared_steps']) == 3


def test_the_resolver_refuses_a_changed_profile_file_before_requesting_a_download(computer, monkeypatch):
    fake = FakeMachine()
    monkeypatch.setattr(fake, 'get_json', lambda *_: (200, {'jobs': [
        {'id': 'j9', 'link': item()['source'], 'expect': {'sha256': 'ab' * 32}}]}))
    monkeypatch.setattr(worker, '_civitai_key', lambda: 'fake')
    monkeypatch.setattr(civitai_link, 'read', lambda link, key: item(sha256='cd' * 32))
    monkeypatch.setattr(civitai_link, 'resolve_download', lambda *_: pytest.fail('unexpected download'))
    assert worker.resolve_waiting(fake) == 1
    assert fake.calls == [('POST', '/api/cloud-machine/resolve', {'id': 'j9', 'error': civitai_link.FILE_CHANGED})]


def test_waiting_links_are_answered_here_without_sending_the_key_in_the_response(computer, monkeypatch):
    fake = FakeMachine()
    monkeypatch.setattr(worker, '_civitai_key', lambda: 'c-key-secret')
    monkeypatch.setattr(civitai_link, 'read', lambda link, key: item())
    monkeypatch.setattr(civitai_link, 'resolve_download', lambda url, key: {
        'url': 'https://b2.civitai.com/file/x?Authorization=temp', 'expires_at': 5})
    assert worker.resolve_waiting(fake) == 1
    (_post, path, body), = [c for c in fake.calls if c[0] == 'POST']
    assert path == '/api/cloud-machine/resolve' and body['url'].startswith('https://b2.civitai.com/')
    assert body['item']['sha256'] == SHA and 'c-key-secret' not in json.dumps(body)

    def refuse(link, key):
        raise civitai_link.LinkError(civitai_link.SIGN_IN, 403)
    monkeypatch.setattr(civitai_link, 'read', refuse)
    fake.calls.clear()
    worker.resolve_waiting(fake)
    assert [c[2] for c in fake.calls if c[0] == 'POST'] == [{'id': 'j9', 'error': civitai_link.SIGN_IN}]


def _zip(**overrides):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as z:
        z.writestr('config.json', '{}')
        z.writestr('runs.json', '[]')
        z.writestr('manifest.json', json.dumps({
            'format': 'lds-full-backup', 'version': 2, 'datasets': [], 'skipped': [],
            'loras': [], 'runs_total': 0, 'config_included': True, 'runs_included': True,
            'loras_included': True, **overrides}))
    return buffer.getvalue()


def _quiet(name='destroy', timeout=10):
    deadline = time.time() + timeout
    while worker.busy(name) and time.time() < deadline:
        time.sleep(0.05)


@pytest.mark.parametrize('bad_status, bad_manifest', [
    ({'datasets_total': 1, 'skipped': [{'id': 7}]}, {}),
    ({'datasets_total': 1}, {}),
    ({}, {'skipped': [{'id': 7}]}),
    ({}, {'omitted': ['loras']}),
    ({}, {'format': 'lds-dataset-backup'}),
    ({'datasets_total': 1, 'datasets_backed_up': 1},
     {'datasets': [{'source_id': 7, 'entry': 'datasets/7-subject.zip', 'bytes': 42}]}),
])
def test_destroy_keeps_machine_and_last_good_copy_on_partial_backup(computer, monkeypatch, bad_status, bad_manifest):
    fake = FakeMachine(_zip(**bad_manifest), patreon_linked=True)
    fake.backup_result.update(bad_status)
    monkeypatch.setattr(vast, 'instance', lambda *_: {'id': 501, 'label': computer['label']})
    monkeypatch.setattr(vast, 'destroy', lambda *_: pytest.fail('partial backup must not authorize Destroy'))
    monkeypatch.setattr(worker, 'connect', lambda *args, **kwargs: fake)
    directory = worker.folder() / profile.BACKUPS
    directory.mkdir()
    good = directory / 'lds-full-backup-20261212-130000.zip'
    original = _zip()
    good.write_bytes(original)
    state = profile.load(worker.folder())
    state['backup'] = {'name': good.name, 'bytes': good.stat().st_size, 'machine': '501', 'fingerprint': 'fp-0'}
    profile.save(worker.folder(), state)
    worker.destroy('fake', computer)
    assert worker.status('501')['destroy']['state'] == 'save_failed'
    assert machine.load(worker.folder()) == computer and fake.patreon_linked and not fake.forgotten
    assert profile.load(worker.folder())['backup'] == state['backup']
    assert good.read_bytes() == original and not list(directory.glob('*.part'))


def test_cloud_accepts_real_full_export_but_not_omitted_training_runs(app, tmp_path, monkeypatch):
    from app.services import face_dataset_service as datasets, full_backup

    def unreadable(_ids):
        raise OSError('training history unavailable')

    monkeypatch.setenv('LDS_CLOUD_MACHINE', '1')
    with app.app_context():
        datasets.create_dataset(cfg.LOCAL_USER, 'Subject', 'subject')
        archive = tmp_path / 'master.zip'
        result = full_backup.build_full_backup(cfg.LOCAL_USER, str(archive), include_loras=True)
        assert result['datasets_backed_up'] == 1
        assert worker._checked_backup(archive, result['size_bytes'], result)
        assert worker._checked_backup(archive, result['size_bytes'])
        monkeypatch.setattr(full_backup, '_training_runs_for', unreadable)
        result = full_backup.build_full_backup(cfg.LOCAL_USER, str(archive), include_loras=True)
        assert result['ok'] and result['skipped'] == []  # the portable dataset is still usable
        assert not worker._checked_backup(archive, result['size_bytes'], result)


def test_destroy_rechecks_legacy_backup_even_with_same_fingerprint(computer, monkeypatch):
    fake = FakeMachine(_zip(skipped=[{'id': 7}]), patreon_linked=True)
    monkeypatch.setattr(vast, 'instance', lambda *_: {'id': 501, 'label': computer['label']})
    monkeypatch.setattr(vast, 'destroy', lambda *_: pytest.fail('old partial backup must not authorize Destroy'))
    monkeypatch.setattr(worker, 'connect', lambda *args, **kwargs: fake)
    directory = worker.folder() / profile.BACKUPS
    directory.mkdir()
    old = directory / 'lds-full-backup-20261212-120000.zip'
    old.write_bytes(fake.backup_zip)
    state = profile.load(worker.folder())
    state['backup'] = {'name': old.name, 'bytes': old.stat().st_size, 'machine': '501', 'fingerprint': 'fp-1'}
    profile.save(worker.folder(), state)
    worker.destroy('fake', computer)
    assert worker.status('501')['destroy']['state'] == 'save_failed'
    assert any(call[0] == 'DOWNLOAD' for call in fake.calls)
    assert old.read_bytes() == fake.backup_zip and fake.patreon_linked


def test_destroy_saves_the_work_here_first(client, monkeypatch):
    monkeypatch.setenv('VAST_API_KEY', 'k-secret')
    monkeypatch.setattr(worker, 'POLL', 0)
    worker.reset('destroy')
    record = {'id': '501', 'label': 'ldscloud-abc', 'rented_at': 1, 'prepare': True, 'prepared': True}
    machine.save(routes._data_dir(), record)
    destroyed = []
    fake = FakeMachine(_zip(), patreon_linked=True)
    monkeypatch.setattr(vast, 'instance', lambda key, mid: {'id': int(mid), 'label': 'ldscloud-abc'})
    monkeypatch.setattr(vast, 'destroy', lambda key, mid: destroyed.append(mid) or fake.calls.append(('DESTROY', mid)))
    monkeypatch.setattr(vast, 'account', lambda key: {'connected': True, 'credit': 5})
    monkeypatch.setattr(worker, 'connect', lambda key, rec, force=False: None)
    answer = client.post('/api/lds-cloud/machine/destroy', json={'confirm': True})
    assert answer.status_code == 200 and answer.get_json()['saving'] is True
    _quiet()
    assert destroyed == [] and machine.load(routes._data_dir()) is not None      # not answering: kept
    assert worker.status('501')['destroy']['state'] == 'save_failed' and fake.calls == []
    monkeypatch.setattr(worker, 'connect', lambda key, rec, force=False: fake)
    assert client.post('/api/lds-cloud/machine/destroy', json={'confirm': True}).status_code == 200
    _quiet()
    assert destroyed == ['501'] and machine.load(routes._data_dir()) is None
    saved = profile.load(worker.folder())['backup']
    assert saved['name'] == 'lds-full-backup-20261212-130000.zip' and saved['fingerprint'] == 'fp-1'
    assert (worker.folder() / profile.BACKUPS / saved['name']).read_bytes() == fake.backup_zip
    assert fake.forgotten == [saved['name']]
    assert ('POST', '/api/backup/full/start', {'include_loras': True, 'include_studio': True}) in fake.calls
    unlink = fake.calls.index(('POST', '/api/plugins/store/patreon/unlink', {}))
    assert unlink < fake.calls.index(('DESTROY', '501'))                  # Patreon is unlinked first
    previous = machine.previous(routes._data_dir())
    assert previous['id'] == '501' and previous['patreon']['state'] == 'unlinked'
    assert 'message' not in previous['patreon']


def test_relabel_during_the_backup_prevents_unlink_and_destroy(computer, monkeypatch):
    fake = FakeMachine(_zip(), patreon_linked=True)
    inst = {'id': 501, 'label': computer['label']}
    monkeypatch.setattr(vast, 'instance', lambda *_: inst)
    monkeypatch.setattr(vast, 'destroy', lambda *_: pytest.fail('relabelled'))
    monkeypatch.setattr(worker, 'connect', lambda *args, **kwargs: fake)
    monkeypatch.setattr(worker, 'save_backup', lambda *args: inst.update(label='changed'))
    worker.destroy('fake', computer)
    assert worker.status('501')['destroy']['state'] == 'failed' and fake.patreon_linked
    assert machine.load(worker.folder()) == computer


def test_destroy_without_saving_unlinks_or_says_where_the_link_stays(client, monkeypatch):
    monkeypatch.setenv('VAST_API_KEY', 'k-secret')
    worker.reset('destroy')
    destroyed = []
    monkeypatch.setattr(vast, 'instance', lambda key, mid: {'id': int(mid), 'label': 'ldscloud-abc'})
    monkeypatch.setattr(vast, 'destroy', lambda key, mid: destroyed.append(mid))
    monkeypatch.setattr(vast, 'account', lambda key: {'connected': True, 'credit': 5})
    monkeypatch.setattr(worker, 'connect', lambda key, rec, force=False: None)     # the machine does not answer
    machine.save(routes._data_dir(), {'id': '502', 'label': 'ldscloud-abc', 'rented_at': 1})
    answer = client.post('/api/lds-cloud/machine/destroy', json={'confirm': True, 'skip_save': True})
    assert answer.status_code == 200 and answer.get_json()['saving'] is False
    _quiet()
    assert destroyed == ['502'] and machine.load(routes._data_dir()) is None      # destroyed anyway
    line = client.get('/api/lds-cloud/status').get_json()['previous']['patreon']
    assert line['state'] == 'unreachable' and 'There is no page to remove it' in line['message']
    fake = FakeMachine(patreon_linked=False)
    monkeypatch.setattr(worker, 'connect', lambda key, rec, force=False: fake)
    machine.save(routes._data_dir(), {'id': '503', 'label': 'ldscloud-abc', 'rented_at': 1})
    assert client.post('/api/lds-cloud/machine/destroy', json={'confirm': True, 'skip_save': True}).status_code == 200
    _quiet()
    assert destroyed == ['502', '503'] and machine.previous(routes._data_dir())['patreon']['state'] == 'not_linked'
    assert [c for c in fake.calls if c[0] == 'POST'] == []                  # nothing to unlink, no backup


def test_the_machine_side_exists_only_on_a_rented_machine(client, monkeypatch):
    monkeypatch.delenv('LDS_CLOUD_MACHINE', raising=False)
    assert client.get('/api/cloud-machine/models').status_code == 404
    monkeypatch.setenv('LDS_CLOUD_MACHINE', '1')
    monkeypatch.setattr(models, '_jobs', None)
    monkeypatch.setattr(models, '_pc_seen', 0.0)
    assert client.get('/api/cloud-machine/models').get_json() == {'ok': True, 'jobs': [], 'computer_online': False}


# ── Stop, and what closing LDS interrupts ───────────────────────────────────

@pytest.fixture
def rental(computer, monkeypatch):
    """A machine with the person's work on it. ``did`` lists, in order, what was saved here and
    what vast.ai was asked; ``link`` is the machine as this computer reaches it, or None."""
    monkeypatch.setenv('VAST_API_KEY', 'k-secret')
    monkeypatch.setattr(worker, '_opened', time.time())
    for name in ('stop', 'report'):
        worker.reset(name)
    out = SimpleNamespace(did=[], link=FakeMachine(_zip()),
                          inst={'id': 501, 'label': computer['label'], 'actual_status': 'running',
                                'intended_status': 'running'},
                          record=machine.note(worker.folder(), '501', prepared=True, ready_at=2))
    download = out.link.download

    def saved(*args, **kwargs):
        out.did.append('saved')
        return download(*args, **kwargs)

    def destroyed(*_):
        out.did.append('destroyed')
        out.inst = None

    monkeypatch.setattr(out.link, 'download', saved)
    monkeypatch.setattr(worker, 'connect', lambda *args, **kwargs: out.link)
    monkeypatch.setattr(vast, 'instance', lambda *_: out.inst)
    monkeypatch.setattr(vast, 'still_listed', lambda *_: False)
    monkeypatch.setattr(vast, 'set_state', lambda _key, _mid, state: out.did.append(state))
    monkeypatch.setattr(vast, 'destroy', destroyed)
    monkeypatch.setattr(vast, 'account', lambda key: {'connected': True, 'credit': 5})
    return out


def _interrupted(action, save=True, ago=60, run='an earlier run of LDS'):
    machine.note(worker.folder(), '501', leaving={'action': action, 'save': save, 'at': time.time() - ago, 'run': run})


def test_save_and_stop_saves_the_work_here_first(client, rental):
    answer = client.post('/api/lds-cloud/machine/stop', json={'save': True})
    assert answer.status_code == 200 and answer.get_json()['saving'] is True
    _quiet('stop')
    assert rental.did == ['saved', 'stopped'] and worker.status('501')['stop']['state'] == 'done'
    assert profile.load(worker.folder())['backup']['machine'] == '501'
    assert machine.load(worker.folder()) == rental.record          # still rented, and nothing left to finish


def test_the_stop_and_destroy_questions_say_what_the_machine_is_doing_now(client, rental, monkeypatch):
    doing = {'running': ['a generation'], 'not_saved': [], 'problems': []}
    monkeypatch.setattr(rental.link, 'get_json', lambda path, timeout=None: (
        200, {'ok': True, 'profile': snapshot(), 'machine': dict(doing), 'fingerprint': 'fp-1'}))
    monkeypatch.setattr(machine, 'view', lambda *_args, **_kw: {'id': '501', 'phase': 'ready'})

    def running(query=''):
        report = client.get('/api/lds-cloud/status' + query).get_json()['sync']['report']
        return report and report['running']

    assert running() is None                                   # nothing was asked yet
    assert running('?fresh=1') == ['a generation']
    doing['running'] = []                                      # over since then
    assert running() == ['a generation'] and running('?fresh=1') == []
    doing['running'] = ['a training']
    assert running('?fresh=1') == ['a training']

    def silent(*_args, **_kw):
        raise channel.ChannelError('The machine did not answer.')

    monkeypatch.setattr(rental.link, 'get_json', silent)
    assert running('?fresh=1') == ['a training']               # its last report, and the page still answers


def test_a_machine_that_does_not_answer_stops_unsaved_only_when_the_person_says_so(client, rental):
    rental.link = None
    worker.stop('k-secret', rental.record)
    state = worker.status('501')['stop']
    assert state['state'] == 'save_failed' and 'stop it without saving' in state['message'] and rental.did == []
    assert client.post('/api/lds-cloud/machine/stop', json={}).status_code == 200
    assert rental.did == ['stopped'] and worker.status('501')['stop'] is None


def test_an_unexpected_error_never_leaves_the_page_on_stopping(rental, monkeypatch):
    monkeypatch.setattr(vast, 'set_state', lambda *_: {}['unexpected'])
    worker.stop('k-secret', rental.record)
    state = worker.status('501')['stop']
    assert state['state'] == 'failed' and 'could not stop the machine' in state['message']
    assert machine.load(worker.folder()) == rental.record


def test_the_page_names_what_the_machine_could_not_save(rental):
    rental.link.backup_result.update(datasets_total=2, datasets_backed_up=1,
                                     skipped=[{'name': 'Alice', 'reason': 'it is being captioned.'}])
    worker.stop('k-secret', rental.record)
    state = worker.status('501')['stop']
    assert state['state'] == 'save_failed' and '"Alice": it is being captioned.' in state['message']
    assert rental.did == []


def test_the_work_is_saved_every_half_hour_when_it_changed(rental, monkeypatch):
    def half_an_hour_later():
        monkeypatch.setitem(worker._last, 'backup', time.time() - worker.BACKUP_EVERY - 1)
        worker.tick()
        _quiet('backup')

    for links in ('resolve_waiting', 'resolve_gated'):
        monkeypatch.setattr(worker, links, lambda _link: 0)
    monkeypatch.setitem(worker._last, 'machine', '501')
    half_an_hour_later()
    assert rental.did == ['saved']
    half_an_hour_later()                                          # the machine's fingerprint is the same
    assert rental.did == ['saved']
    kept = profile.load(worker.folder())
    kept['backup']['fingerprint'] = 'before the new work'
    profile.save(worker.folder(), kept)
    worker.tick()                                                 # new work, not due yet
    _quiet('backup')
    with monkeypatch.context() as during:
        during.setattr(worker, '_running', {'stop'})              # a Stop under way saves it itself
        half_an_hour_later()
    assert rental.did == ['saved']
    half_an_hour_later()
    assert rental.did == ['saved', 'saved']


def test_the_first_answer_marks_the_machine_as_holding_work(computer, monkeypatch):
    """From then on, Destroy saves first and the page never calls it a failed machine."""
    monkeypatch.setattr(vast, 'instance', lambda *_: {'id': 501, 'label': computer['label'], 'actual_status': 'running'})
    monkeypatch.setattr(vast, 'lds_answers', lambda inst, pem=None: (True, 'PEM'))
    monkeypatch.setattr(channel, 'Machine', lambda inst, pem: SimpleNamespace(host='h', port=1, token='t', pem=pem))
    try:
        assert worker.connect('k-secret', computer, force=True).pem == 'PEM'
    finally:
        worker._forget_link()
    saved = machine.load(worker.folder())
    assert saved['pem'] == 'PEM' and saved['ready_at'] and machine.last_known(worker.folder())['used'] is True


def test_a_second_request_is_refused_while_the_first_one_runs(client, rental, monkeypatch):
    monkeypatch.setattr(worker, 'spawn', lambda *_: False)
    for path, body in (('stop', {'save': True}), ('destroy', {'confirm': True})):
        answer = client.post('/api/lds-cloud/machine/' + path, json=body)
        assert answer.status_code == 409 and 'already' in answer.get_json()['error']
    assert rental.did == []


def test_the_portal_opens_on_a_machine_whose_lds_does_not_answer(client, rental):
    rental.link = None
    rental.inst.update(public_ipaddr='203.0.113.7', jupyter_token='tok', ports={'1111/tcp': [{'HostPort': '23100'}]})
    answer = client.post('/api/lds-cloud/machine/open', json={'portal': True}).get_json()
    assert answer['url'] == 'https://203.0.113.7:23100/?token=tok' and answer['via'] == 'direct'


def test_stop_and_destroy_never_run_at_once():
    done = threading.Event()
    try:
        assert worker.spawn('stop', done.wait) is True
        assert worker.spawn('destroy', done.wait) is False
    finally:
        done.set()
        _quiet('stop')


@pytest.mark.parametrize('action, asked', [('stop', 'stopped'), ('destroy', 'destroyed')])
def test_what_closing_lds_interrupted_is_finished_when_it_opens_again(rental, action, asked):
    _interrupted(action)
    worker.tick()
    _quiet(action)
    assert rental.did == ['saved', asked] and worker.status('501')[action]['state'] == 'done'
    assert machine.load(worker.folder()) == (rental.record if action == 'stop' else None)


@pytest.mark.parametrize('action, save, ago, doing', [
    ('stop', True, 60, ['a LoRA training']),
    ('destroy', True, 60, ['a LoRA training']),
    ('stop', True, worker.RESUME_WITHIN + 60, []),
    ('destroy', True, worker.RESUME_WITHIN + 60, []),
    ('destroy', False, worker.RESUME_UNSAVED_WITHIN + 60, []),
])
def test_a_working_machine_or_an_old_wish_goes_back_to_the_person(rental, monkeypatch, action, save, ago, doing):
    read = rental.link.get_json

    def says(path, timeout=None):
        code, data = read(path, timeout)
        return code, {**data, 'machine': {'running': doing, 'not_saved': [], 'problems': []}} \
            if path == '/api/cloud-machine/profile' else data

    monkeypatch.setattr(rental.link, 'get_json', says)
    _interrupted(action, save, ago)
    worker.tick()
    assert not worker.busy(action) and rental.did == []
    state = worker.status('501')[action]
    assert state['state'] == 'failed' and 'still billed' in state['message']
    assert all(phrase in state['message'] for phrase in doing)
    assert machine.load(worker.folder()) == rental.record          # said once, not at every look


def test_a_machine_slow_to_answer_is_waited_for_before_the_resumed_stop_gives_up(rental, monkeypatch):
    rental.link = None
    _interrupted('stop')
    worker.tick()
    assert worker.status('501')['stop'] is None and 'leaving' in machine.load(worker.folder())
    monkeypatch.setattr(worker, '_opened', time.time() - worker.RESUME_PATIENCE - 1)
    worker.tick()
    _quiet('stop')
    assert worker.status('501')['stop']['state'] == 'save_failed' and rental.did == []


def test_the_stop_under_way_is_not_taken_for_an_interrupted_one(rental, monkeypatch):
    monkeypatch.setattr(worker, '_opened', 0)
    rental.link = None
    _interrupted('stop', ago=worker.RESUME_WITHIN + 60, run=worker._RUN)
    worker.tick()
    assert worker.status('501')['stop'] is None and 'leaving' in machine.load(worker.folder())


@pytest.mark.parametrize('choice', ['start', 'stop', 'keep'])
def test_the_persons_next_choice_replaces_an_interrupted_one(client, rental, choice):
    _interrupted('destroy')
    worker._set('destroy', machine='501', state='save_failed', message='no')
    assert client.post('/api/lds-cloud/machine/' + choice, json={}).status_code == 200
    assert 'leaving' not in machine.load(worker.folder()) and worker.status('501')['destroy'] is None


def test_the_computer_and_a_real_machine_agree_from_one_rental_to_the_next(app, client, rental, monkeypatch):
    """Save and stop, then the restore on the next machine, with this LDS answering as the machine: a
    fake one would hide a field that only one side renamed."""
    from app.config import LOCAL_USER
    from app.models import LoraTestImage
    from app.services import face_dataset_service as svc
    from test_full_backup import _dataset_with_image, _register_run, _studio_picture, _wipe

    class Machine:                              # one that still speaks in full backups only
        def get_json(self, path, timeout=None):
            answer = client.get(path)
            return answer.status_code, {name: value for name, value in answer.get_json().items() if name != 'work'}

        def post_json(self, path, body=None, timeout=None):
            answer = client.post(path, json=body or {})
            return answer.status_code, answer.get_json()

        def download(self, path, dest, progress=None, timeout=None):
            dest.write_bytes(client.get(path).data)
            rental.did.append('saved')

        def upload(self, path, field, file_path, progress=None, timeout=None):
            with open(file_path, 'rb') as archive:
                answer = client.post(path, data={field: (archive, 'backup.zip')})
            return answer.status_code, answer.get_json()

    monkeypatch.setenv('LDS_CLOUD_MACHINE', '1')
    rental.link = Machine()
    with app.app_context():
        alice = _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        _studio_picture(svc, alice.id, _register_run(LOCAL_USER, alice.id), 'test_1.png', rating=1)
    worker.stop('k-secret', rental.record)
    assert rental.did == ['saved', 'stopped'], worker.status('501')['stop']
    kept = profile.load(worker.folder())['backup']
    assert kept['studio'] is True and not (cfg.backups_dir() / kept['name']).exists()     # one copy: here

    with app.app_context():
        _wipe(svc, LOCAL_USER)
    worker._restore(rental.link, kept, machine.load(worker.folder()))
    with app.app_context():
        assert [ds.name for ds in svc.list_datasets(LOCAL_USER)] == ['Alice']
        picture = LoraTestImage.query.one()
        assert (picture.filename, picture.rating, picture.status) == ('test_1.png', 1, 'done')


# ── the rental, while vast.ai does not say how it is ────────────────────────

@pytest.mark.parametrize('answer, needs_key', [
    (vast.VastError('vast.ai did not answer about your machine. Try again in a moment.'), False),
    (machine.OtherKey('The key changed and the rental cannot be verified.', 409), True),
])
def test_the_rental_stays_on_the_page_without_news_from_vast(client, rental, monkeypatch, answer, needs_key):
    def silent(*_):
        raise answer
    monkeypatch.setattr(vast, 'instance', silent)
    status = client.get('/api/lds-cloud/status').get_json()
    assert status['machine']['id'] == '501' and status['machine']['phase'] == 'unreachable'
    assert status['machine']['used'] is True and status['problem'] == str(answer)
    assert status['needs_key'] is needs_key


def test_a_removed_or_refused_key_asks_for_a_new_one_beside_the_rental(client, rental, monkeypatch):
    refused = {'connected': False, 'refused': True, 'reason': 'vast.ai refused this key.'}
    monkeypatch.setattr(vast, 'account', lambda key: refused)
    assert client.get('/api/lds-cloud/status').get_json()['needs_key'] is True
    monkeypatch.delenv('VAST_API_KEY')
    status = client.get('/api/lds-cloud/status').get_json()
    assert status['needs_key'] is True and status['machine']['id'] == '501' and status['account'] is None


# ── what the machine says of itself ─────────────────────────────────────────

def test_every_kind_of_work_asks_for_a_new_backup(app, tmp_path):
    """The computer skips a backup while the machine's fingerprint stays the same."""
    base = sqlite3.connect(cfg.data_dir() / 'studio.db')           # the tests' own database is in memory
    base.execute('pragma journal_mode=wal')
    base.execute('create table work (id integer primary key)')

    def in_the_database():
        base.execute('insert into work default values')
        base.commit()

    def file(*parts):
        path = tmp_path.joinpath(*parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'W')

    with app.app_context():
        folders = {'comfyui': {'loras_dir': str(tmp_path / 'loras')}, 'aitoolkit': {'dir': str(tmp_path / 'aitk')}}
        cfg.save_config(folders)
        seen = [journal.backup_fingerprint()]
        assert journal.backup_fingerprint() == seen[0]             # nothing new: nothing to save again
        for work in (in_the_database, in_the_database,
                     lambda: cfg.save_config({**folders, 'paths': {'checkpoints_dir': str(tmp_path / 'elsewhere')}}),
                     lambda: file('loras', 'sdxl', 'lora_alice.safetensors'),
                     lambda: file('aitk', 'output', 'lora_alice', 'lora_alice_000000500.safetensors')):
            work()
            seen.append(journal.backup_fingerprint())
    base.close()
    assert len(set(seen)) == len(seen)


def test_the_machine_says_what_it_is_doing_and_what_its_backup_leaves_out(app, client, monkeypatch):
    from app.extensions import db
    from app.models import ImageBank
    from app.services import dataset_activity
    from app.services.lds_cloud import work
    monkeypatch.setenv('LDS_CLOUD_MACHINE', '1')
    monkeypatch.setattr(models, '_jobs', None)
    dataset_activity.reset()

    def says():
        answer = client.get('/api/cloud-machine/profile').get_json()
        assert answer['ok'] is True and answer['fingerprint']
        return worker._machine_report(answer['machine'])

    assert says() == {'known': True, 'whole': False, 'running': [], 'not_saved': [], 'problems': []}
    with app.app_context():
        db.session.add(ImageBank(name='Holidays', source_path='/workspace/holidays'))
        db.session.commit()
    (cfg.data_dir() / work.INSTALL_REPORT).write_text(json.dumps({'failed': ['ollama', 'later']}), encoding='utf-8')
    backup = dataset_activity.begin(1, 'backup')               # the one this computer asked for
    assert says()['running'] == []
    task = dataset_activity.begin(2, 'caption')
    try:
        said = says()
    finally:
        for token in (backup, task):
            dataset_activity.end(token)
    assert said['running'] == ['a task on a dataset'] and said['not_saved'] == ['1 image bank']
    assert 'Ollama' in said['problems'][0] and said['problems'][1] == 'the step "later" failed'
    assert 'Holidays' not in json.dumps(said)
