"""LDS Cloud: datasets of this computer go to a rented machine, and its saved work gives them back."""
import contextlib
import hashlib
import io
import json
import os
import shutil
import sqlite3
import threading
import time
from pathlib import Path
from unittest import mock

import pytest
from PIL import Image

from app import capabilities
from app import config as cfg
from app.config import LOCAL_USER
from app.models import FaceDataset, FaceDatasetImage, LoraTestImage, TrainingRunRecord
from app.services import face_dataset_service as svc
from app.services.lds_cloud import channel, exchange, journal, machine, pieces, profile, vault, worker, workset

RECORD = {'id': '7', 'label': 'ldscloud-7', 'rented_at': 1, 'prepare': True, 'prepared': True}


def _picture(color=(200, 40, 40)):
    raw = io.BytesIO()
    Image.new('RGB', (48, 48), color).save(raw, 'PNG')
    return raw.getvalue()


@pytest.fixture
def studio(app, tmp_path):
    """This LDS, with a ComfyUI and an AI Toolkit."""
    comfyui, toolkit = tmp_path / 'ComfyUI', tmp_path / 'ai-toolkit'
    (comfyui / 'models/loras/krea').mkdir(parents=True)
    (toolkit / 'output').mkdir(parents=True)
    with app.app_context():
        cfg.save_config({'comfyui': {'base_dir': str(comfyui)}, 'aitoolkit': {'dir': str(toolkit)}})
        for job in ('datasets', 'bring', 'backup'):
            worker.reset(job)
        yield comfyui / 'models/loras'


def _dataset(name='Alice', pictures=('local_dsimport_aaaaaaaa.png', 'local_dsimport_bbbbbbbb.png'), **fields):
    ds = svc.create_dataset(LOCAL_USER, name, name.lower())
    os.makedirs(svc._dataset_dir(ds.id), exist_ok=True)
    for picture in pictures:
        with open(os.path.join(svc._dataset_dir(ds.id), picture), 'wb') as out:
            out.write(_picture())
        svc.db.session.add(FaceDatasetImage(dataset_id=ds.id, filename=picture, status='keep', framing='face', caption='a portrait'))
    for field, value in fields.items():
        setattr(ds, field, value)
    svc.db.session.commit()
    return ds


def _worked(loras):
    """What someone made on a machine: a trained dataset, its LoRA, a training never put in ComfyUI, a test picture."""
    ds = _dataset(best_settings=json.dumps({'krea': {'lora_filename': 'krea/lora_alice_000001000_rl1.safetensors', 'strength': 1}}))
    run = TrainingRunRecord(dataset_id=ds.id, family='krea', source='local', fingerprint='f', version=1, steps=1000)
    svc.db.session.add(run)
    svc.db.session.commit()
    (loras / 'krea/lora_alice_000001000_rl1.safetensors').write_bytes(b'weights')
    kept = cfg.aitoolkit_path('output') / 'job/lora_x'
    kept.mkdir(parents=True)
    for name in ('lora_x_000000500', 'lora_x_000001500'):
        (kept / f'{name}.safetensors').write_bytes(name.encode())
    with open(os.path.join(svc._dataset_dir(ds.id), 'test.png'), 'wb') as out:
        out.write(_picture((0, 90, 200)))
    svc.db.session.add(LoraTestImage(dataset_id=ds.id, checkpoint='krea/lora_alice_000001000_rl1.safetensors', strength=1,
                                     filename='test.png', status='done', record_id=run.id))
    svc.db.session.commit()
    return ds


def _saved(tmp_path):
    """A save of this LDS as if it were the rented machine."""
    listed, base = [], tmp_path / f'{time.time_ns()}.db'
    with contextlib.closing(sqlite3.connect(base)) as copy:          # the tests' own base is in memory
        svc.db.engine.raw_connection().driver_connection.backup(copy)
    rows = [(root, path, str(real), info.st_mtime_ns) for root, path, real, info in workset.files()]
    for root, path, real, changed in (*rows, ('data', 'studio.db', str(base), time.time_ns())):
        with open(real, 'rb') as file:
            content = file.read()
        sha = hashlib.sha256(content).hexdigest()
        vault.receiving(sha).write_bytes(content)
        vault.keep(vault.receiving(sha), sha)
        listed.append({'root': root, 'path': path, 'size': len(content), 'mtime_ns': changed, 'sha256': sha, 'seen': []})
    return vault.add(listed, machine='7', label='ldscloud-7', state='s', previous=None, config={})


def test_a_dataset_comes_back_with_its_training_runs_loras_and_test_pictures(studio, tmp_path):
    ds = _worked(studio)
    save = _saved(tmp_path)
    (studio / 'krea/lora_alice_000001000_rl1.safetensors').unlink()
    TrainingRunRecord.query.update({'steps': 5})                # this LDS has a run 1 of its own
    svc.db.session.commit()
    cfg.save_config({'training': {'steps': 1234}})
    listed = exchange.saved(None)
    assert listed['id'] == save['id'] and listed['datasets'] == [
        {'id': ds.id, 'name': 'Alice', 'images': 2, 'runs': 1, 'here': 'Alice'}]
    exchange.bring(save['id'], ds.id)
    done = worker.status()['bring']
    assert (done['state'], done['added'], done['loras'], done['skipped']) == ('done', 'Alice (restored)', 1, [])
    back = FaceDataset.query.filter_by(name='Alice (restored)').one()
    run = TrainingRunRecord.query.filter_by(dataset_id=back.id).one()
    assert run.steps == 1000 and run.id != 1
    # Its LoRA, its test picture and its best setting name that run, not the one with the same number here.
    lora = os.path.join('krea', f'lora_alice_000001000_rl{run.id}.safetensors')
    assert (studio / lora).read_bytes() == b'weights'
    picture = LoraTestImage.query.filter_by(dataset_id=back.id).one()
    assert (picture.checkpoint, picture.record_id) == (lora, run.id)
    assert json.loads(back.best_settings)['krea']['lora_filename'] == lora
    assert len(os.listdir(svc._dataset_dir(back.id))) == 3
    assert cfg.get('training.steps') == 1234 and not list((worker.folder() / exchange.WORKING).iterdir())
    assert vault.whole(save)                                    # and what is saved stays read-only
    assert not any(os.access(vault.object_path(item['sha256']), os.W_OK) for item in vault.files(save['id']))


def test_a_dataset_of_a_replaced_or_damaged_save_is_refused_with_the_reason(studio, tmp_path):
    exchange.bring('20260101-000000-abcdef', 1)
    assert worker.status()['bring']['state'] == 'failed' and 'newer save' in worker.status()['bring']['message']
    save = _saved(tmp_path)
    exchange.bring(save['id'], 99)                              # not in it
    assert worker.status()['bring']['state'] == 'failed' and FaceDataset.query.count() == 0
    base = next(item for item in vault.files(save['id']) if item['path'] == 'studio.db')
    os.chmod(vault.object_path(base['sha256']), 0o666)
    vault.object_path(base['sha256']).write_bytes(b'not a base' * 100)
    assert exchange.saved(None)['problem'] == 'LDS could not read this save.'


def _weights(weights, key='diffusion_model.layers.0.attention.to_q.lora_A.weight'):
    """A file AI Toolkit saves for Z-Image."""
    head = json.dumps({'__metadata__': {'ss_base_model_version': 'zimage'}, key: {'dtype': 'U8', 'shape': [len(weights)],
                                                                                 'data_offsets': [0, len(weights)]}}).encode()
    return len(head).to_bytes(8, 'little') + head + weights


def test_a_training_no_one_put_in_comfyui_there_goes_into_the_folder_of_its_family(studio, client, tmp_path):
    first, second = _weights(b'first' * 9), _weights(b'other' * 9)             # one recipe trained twice: one name, one size
    output = Path(cfg.aitoolkit_path('output'))
    for path, content in {'a/lora_bob/lora_bob_000000250.safetensors': b'x', 'a/lora_bob/lora_bob.safetensors': first,
                          'b/lora_bob/lora_bob.safetensors': second,
                          'c/whole/whole.safetensors': _weights(b'model', 'diffusion_model.layers.0.attention.to_q.weight')}.items():
        (output / path).parent.mkdir(parents=True, exist_ok=True)
        (output / path).write_bytes(content)
    save = _saved(tmp_path)

    def add(path):
        body = {'save': save['id'], 'root': 'output', 'path': path}
        return client.post('/api/lds-cloud/work/lora', json=body).get_json()
    offered = {item['path']: (item['here'], item['can_add']) for item in exchange.saved(None)['loras']}
    assert offered == {'a/lora_bob/lora_bob.safetensors': (False, True), 'b/lora_bob/lora_bob.safetensors': (False, True),
                       'c/whole/whole.safetensors': (False, False)}
    assert add('a/lora_bob/lora_bob.safetensors')['name'] == 'lora_bob.safetensors'
    assert {item['path']: item['here'] for item in exchange.saved(None)['loras']}['b/lora_bob/lora_bob.safetensors'] is False
    assert add('b/lora_bob/lora_bob.safetensors')['name'] == add('b/lora_bob/lora_bob.safetensors')['name'] == 'lora_bob_2.safetensors'
    assert [(studio / 'z image' / name).read_bytes() for name in ('lora_bob.safetensors', 'lora_bob_2.safetensors')] == [first, second]
    assert [item['here'] for item in exchange.saved(None)['loras']] == [True, True, False]
    assert 'which folder' in add('c/whole/whole.safetensors')['error']


def test_a_lora_goes_into_comfyui_or_is_downloaded(studio, client, tmp_path):
    _worked(studio)
    save = _saved(tmp_path)
    mine = studio / 'krea/lora_alice_000001000_rl1.safetensors'
    mine.unlink()
    placed, unplaced = exchange.saved(None)['loras']
    assert (placed['path'], placed['here'], placed['can_add']) == ('krea/lora_alice_000001000_rl1.safetensors', False, True)
    assert (unplaced['name'], unplaced['can_add']) == ('lora_x_000001500.safetensors', False)       # only its last save
    (studio / 'krea/lora_alice_000001000.safetensors').write_bytes(b'another one of that name')
    said = client.post('/api/lds-cloud/work/lora', json={'save': save['id'], 'root': 'loras', 'path': placed['path']}).get_json()
    assert said['name'] == 'lora_alice_000001000_2.safetensors'
    assert (studio / 'krea' / said['name']).read_bytes() == b'weights'
    (studio / 'krea/lora_alice_000001000.safetensors').write_bytes(b'weights')
    assert exchange.saved(None)['loras'][0]['here']
    sent = client.get('/api/lds-cloud/work/lora', query_string={'save': save['id'], 'root': 'output', 'path': unplaced['path']})
    assert sent.data == b'lora_x_000001500' and 'lora_x_000001500.safetensors' in sent.headers['Content-Disposition']
    for root, path in (('data', 'studio.db'), ('loras', '../x.safetensors'), ('loras', 'other.safetensors')):
        refused = client.get('/api/lds-cloud/work/lora', query_string={'save': save['id'], 'root': root, 'path': path})
        assert refused.status_code == 409


def test_the_saved_files_open_in_folders_a_person_can_read(studio, tmp_path, monkeypatch):
    shown = []
    monkeypatch.setattr(exchange, '_show', shown.append)
    _worked(studio)
    _dataset('CON', pictures=('local_dsimport_cccccccc.png',))
    first = _saved(tmp_path)
    listed = vault.files(first['id'])
    listed.append({**listed[0], 'root': 'folder:/workspace/my bank', 'path': 'a: b?.png'})       # Linux allows that
    deep = '/'.join(['a folder with a long name'] * 9)                                             # and more than 260 characters
    listed.append({**listed[0], 'root': 'folder:/workspace/my bank', 'path': f'{deep}/c.png'})
    vault._write(vault._files_path(first['id']), listed)
    exchange.open_files(first['id'])
    found = {path.relative_to(shown[0]).as_posix() for path in shown[0].rglob('*') if path.is_file()}
    assert os.path.isfile(exchange._long(shown[0] / f'Folders/workspace/my bank/{deep}/c.png'))
    assert {'Datasets/Alice/local_dsimport_aaaaaaaa.png', 'Datasets/_CON/local_dsimport_cccccccc.png', 'LDS data/studio.db',
            'LoRAs/krea/lora_alice_000001000_rl1.safetensors', 'Training saves/job/lora_x/lora_x_000000500.safetensors',
            'Folders/workspace/my bank/a_ b_.png'} <= found
    one = shown[0] / 'Datasets/Alice/local_dsimport_aaaaaaaa.png'
    assert one.read_bytes() == _picture() and not os.access(one, os.W_OK)
    _dataset('Bob', pictures=('local_dsimport_dddddddd.png',))
    exchange.open_files(_saved(tmp_path)['id'])
    assert not shown[0].exists() and (shown[1] / 'Datasets/Bob').is_dir()
    exchange.clean()
    assert not shown[1].exists() and all(vault.holds(item) for item in listed)


class Link:
    """The machine as this LDS itself: what it imports lands beside the originals. An ``old`` one takes whole
    archives only."""

    def __init__(self, client, old=False):
        self.client, self.old, self.lose, self.status, self.uploads = client, old, False, None, 0
        self.pieces, self.cut, self.turn = [], 0, threading.Lock()

    def get_json(self, path, timeout=None):
        return 200, self.client.get(path).get_json()

    def _there(self, path, **body):
        with self.turn, mock.patch.object(capabilities, 'cloud_machine', lambda: not self.old):
            answer = self.client.post(path, **body)
        return answer.status_code, answer.get_json(silent=True)

    def send(self, path, parts, progress=None, timeout=300):
        if self.status:
            return self.status, {'error': 'The disk of the machine is full.'}
        data = b''.join(parts)
        self.pieces.append(len(data))
        if data and self.cut:
            self.cut -= 1
            raise channel.ChannelError('cut')
        if progress:
            progress(len(data))
        return self._there(path, data=data, content_type='application/octet-stream')

    def post_json(self, path, body=None, timeout=None):
        return self._import(path, json=body)

    def upload(self, path, field, file_path, progress=None, timeout=300):
        with open(file_path, 'rb') as file:
            return self._import(path, data={field: (file, 'x.zip')})

    def _import(self, path, **body):
        self.uploads += 1
        answer = self._there(path, **body)
        if self.lose:
            self.lose = False
            raise channel.ChannelError('cut')
        return answer


@pytest.mark.parametrize('old', [False, True])
def test_the_datasets_the_person_picks_go_to_the_machine_once(studio, client, monkeypatch, old):
    link = Link(client, old)
    monkeypatch.setattr(worker, 'connect', lambda *args, **kwargs: link)
    monkeypatch.setattr(channel, 'PIECE', 150)
    monkeypatch.setattr(pieces, 'PAUSE', 0)
    link.cut = 3                                           # pieces lost on the way go again alone
    ds = _dataset()
    listed = client.get('/api/lds-cloud/work/datasets').get_json()['datasets']
    assert listed == [{'id': ds.id, 'name': 'Alice', 'images': 2, 'bytes': 2 * len(_picture()), 'sent_at': None}]
    assert not exchange.due(RECORD)
    assert client.post('/api/lds-cloud/work/send', json={'ids': [ds.id]}).status_code == 200
    assert exchange.due(RECORD) and not exchange.due({**RECORD, 'prepared': False})
    assert exchange.due({**RECORD, 'prepared': False, 'opened': True})                    # it still installs
    link.lose = True                                       # imported there, but the answer never came
    exchange.send_waiting('k', RECORD)
    assert worker.status('7')['datasets']['state'] == 'paused' and exchange.waiting() == [{'id': ds.id, 'name': 'Alice', 'error': ''}]
    exchange.send_waiting('k', RECORD)
    assert (link.uploads, FaceDataset.query.count(), exchange.waiting()) == (1, 2, [])
    assert max(link.pieces) == (0 if old else 150) and not list((journal.folder() / 'pieces').glob('*'))
    copy = FaceDataset.query.filter(FaceDataset.id != ds.id).one()
    assert copy.name == 'Alice' and FaceDatasetImage.query.filter_by(dataset_id=copy.id).count() == 2
    sent = {item['id']: item['sent_at'] for item in client.get('/api/lds-cloud/work/datasets').get_json()['datasets']}
    assert sent[ds.id] and sent[copy.id] is None
    assert not list((worker.folder() / exchange.WORKING).iterdir())


def test_a_file_damaged_on_its_way_is_not_used(studio, client):
    link = Link(client)
    pieces.put('0123456789abcdef', 0, b'half of a file')
    status, answer = link.post_json('/api/cloud-machine/dataset', {'name': '0123456789abcdef', 'sha256': '0' * 64})
    assert status == 400 and 'damaged' in answer['error'] and not list((journal.folder() / 'pieces').iterdir())
    assert link.post_json('/api/cloud-machine/dataset', {'name': '../../studio.db', 'sha256': ''})[0] == 400


def test_a_dataset_the_machine_refuses_waits_with_the_reason(studio, client, monkeypatch):
    link = Link(client)
    monkeypatch.setattr(pieces, 'PAUSE', 0)
    monkeypatch.setattr(worker, 'connect', lambda *args, **kwargs: link)
    first, second = _dataset(), _dataset('Bob', pictures=('local_dsimport_cccccccc.png',))
    exchange.choose([first.id, second.id])
    link.status = 507
    exchange.send_waiting('k', RECORD)
    assert [entry['error'] for entry in exchange.waiting()] == ['The disk of the machine is full.'] * 2
    assert not exchange.due(RECORD)                        # never by itself
    client.post('/api/lds-cloud/work/send/forget', json={'id': second.id})
    link.status = 503
    exchange.choose([first.id])                            # the person tries again while LDS restarts there
    exchange.send_waiting('k', RECORD)
    assert exchange.waiting() == [{'id': first.id, 'name': 'Alice', 'error': ''}] and exchange.due(RECORD)
    svc.db.session.delete(first)
    svc.db.session.commit()
    exchange.send_waiting('k', RECORD)
    assert 'no longer on this computer' in exchange.waiting()[0]['error']


def test_the_backup_of_a_machine_with_an_older_lds_gives_its_datasets_back(studio, tmp_path, monkeypatch):
    from app.services import full_backup
    ds, other = _worked(studio), _dataset('Bob', pictures=('local_dsimport_cccccccc.png',))
    folder = worker.folder() / profile.BACKUPS
    folder.mkdir(parents=True)
    with monkeypatch.context() as there:
        there.setattr(capabilities, 'cloud_machine', lambda: True)
        full_backup.build_full_backup(LOCAL_USER, str(folder / 'lds-full-backup-1.zip'), include_loras=True, include_studio=True)
    backup = {'name': 'lds-full-backup-1.zip', 'at': time.time(), 'machine': '7'}
    cfg.save_config({'training': {'steps': 1234}})
    listed = exchange.saved(backup)
    assert {item['name'] for item in listed['datasets']} == {'Alice', 'Bob'} and listed['id'] == 'zip:lds-full-backup-1.zip'
    exchange.bring(listed['id'], other.id)
    assert worker.status()['bring']['added'] == 'Bob (restored)' and FaceDataset.query.count() == 3
    assert cfg.get('training.steps') == 1234 and ds.name == 'Alice'
    assert exchange.saved({**backup, 'name': '../../secrets.zip'})['problem']


def test_the_page_follows_what_waits_and_what_failed(studio, client):
    ds = _dataset()
    exchange.choose([ds.id])
    machine.save(worker.folder(), {**RECORD, 'prepared_steps': ['settings', 'setup:masks'],
                                   'failed_steps': [{'id': 'setup:masks', 'label': 'Installing masks', 'kind': 'setup', 'key': 'masks',
                                                     'message': 'No space left.'}]})
    said = client.get('/api/lds-cloud/status').get_json()
    assert said['waiting'] == [{'id': ds.id, 'name': 'Alice', 'error': ''}]
    # LDS was closed since: the page still offers to try again.
    shown = worker.status('7')['prepare']
    assert (shown['state'], shown['total'], shown['failed'][0]['message']) == ('done', 2, 'No space left.')
    client.post('/api/lds-cloud/machine/prepare')
    record = machine.load(worker.folder())
    assert (record['prepared'], record['prepared_steps'], record['failed_steps']) == (False, ['settings'], [])
    # Ready, and its preparation starts in a moment: the page already says to wait.
    assert worker.status('7')['prepare'] is None
    machine.save(worker.folder(), {**record, 'ready_at': 2})
    shown = client.get('/api/lds-cloud/work/progress').get_json()['sync']['prepare']
    assert (shown['state'], shown['opens']) == ('running', False)
    shutil.rmtree(worker.folder())
