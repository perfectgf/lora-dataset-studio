"""LDS Cloud, everything the person made: from a rented machine to their computer, then to the next one.

Both sides are the real ones: this app answers as each machine, in that machine's own folder, behind the
computer's channel."""
import contextlib
import io
import os
import sqlite3
import time

import pytest

from app import config as cfg
from app.services.lds_cloud import channel, courier, frames, incoming, outgoing, vault, workset

BASE = """
create table face_dataset (id integer primary key, name text);
create table training_run_record (id integer primary key);
create table system_state (key text primary key, value text);
create table face_dataset_image (id integer primary key, status text, filename text);
create table lora_test_image (id integer primary key, status text, filename text, job_id text);
insert into face_dataset values (1, 'Alice');
insert into system_state values ('training_pid', '12'), ('training_in_progress', 'true'), ('lineage_backfill', 'done');
insert into face_dataset_image values (1, 'keep', 'a.png'), (2, 'pending', null);
insert into lora_test_image values (1, 'done', 'x.png', 'j1'), (2, 'pending', null, 'j2');
"""


class Machine:
    """A rented machine: its folders, and its LDS as the computer's channel reaches it."""

    def __init__(self, client, folder):
        self.client, self.folder = client, folder
        self.data, self.loras, self.toolkit = folder / 'lds-data', folder / 'ComfyUI/models/loras', folder / 'ai-toolkit'
        self.sent, self.received, self.cut = [], 0, None
        for path in (self.data, self.loras):
            path.mkdir(parents=True)
        with self.inside():
            cfg.save_config({'comfyui': {'base_dir': str(folder / 'ComfyUI')}})

    @contextlib.contextmanager
    def inside(self):
        before = {name: os.environ.get(name) for name in ('LDS_DATA_DIR', 'LDS_CONFIG', 'LDS_CLOUD_MACHINE')}
        os.environ.update(LDS_DATA_DIR=str(self.data), LDS_CONFIG=str(self.data / 'config.json'), LDS_CLOUD_MACHINE='1')
        cfg._cache = None
        incoming._forget()
        try:
            yield self
        finally:
            for name, value in before.items():
                os.environ.pop(name, None) if value is None else os.environ.update({name: value})
            cfg._cache = None
            incoming._forget()

    def install_toolkit(self):
        self.toolkit.mkdir(exist_ok=True)
        cfg.save_config({'aitoolkit': {'dir': str(self.toolkit)}})

    def restart(self):
        with self.inside():
            incoming.put_in_place()
            incoming.confirm()

    def write(self, path, content=b'x', *, at=None):
        path = self.folder / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        if at:
            os.utime(path, (at, at))
        return path

    # the computer's channel

    def get_json(self, path, timeout=None):
        with self.inside():
            answer = self.client.get(path)
            return answer.status_code, answer.get_json()

    def post_json(self, path, body=None, timeout=None):
        with self.inside():
            answer = self.client.post(path, json=body or {})
            return answer.status_code, answer.get_json()

    def send(self, path, parts, progress=None, timeout=None):
        body = b''.join(parts)
        if self.cut and path.endswith('/put'):
            body, self.cut = body[:self.cut], None
            with self.inside():
                self.client.post(path, data=body, content_type='application/octet-stream')
            raise channel.ChannelError('cut')
        self.sent.append(len(body))
        with self.inside():
            answer = self.client.post(path, data=body, content_type='application/octet-stream')
            return answer.status_code, answer.get_json()

    @contextlib.contextmanager
    def reading(self, path, timeout=None):
        with self.inside():
            body = self.client.get(path).data
        if self.cut and '/stream' in path:
            body, self.cut = body[:self.cut], None
        if '/stream' in path:
            self.received += len(body)
        yield io.BytesIO(body).read, len(body)


@pytest.fixture
def rentals(app, client, tmp_path, monkeypatch):
    """(rent a machine, this computer's save of one)."""
    # The restart a commit asks for: the gate opens again at once, and the test starts LDS itself.
    monkeypatch.setattr('app.services.updater.schedule_restart',
                        lambda **_: app.extensions['lds_plugin_restart_gate'].release())
    monkeypatch.setenv('LDS_DATA_DIR', str(tmp_path / 'computer'))
    monkeypatch.delenv('LDS_CLOUD_MACHINE', raising=False)
    monkeypatch.setattr(workset, 'HOME', tmp_path.as_posix())
    monkeypatch.setattr(outgoing, '_in_background', lambda run, *args: run(*args))
    monkeypatch.setattr(courier, 'PAUSE', 0)
    monkeypatch.setattr(courier, 'POLL', 0)
    monkeypatch.setattr(incoming, 'ROOM', 0)

    def rent(name):
        return Machine(client, tmp_path / name)

    def save(machine, started_from=None):
        return courier.save(machine, machine=machine.folder.name, label='ldscloud-x', started_from=started_from,
                            progress=lambda done, total: None, reconnect=lambda: machine)
    yield rent, save
    cfg._cache = None
    incoming._forget()


def _worked(rent):
    """A machine someone worked on."""
    machine = rent('one')
    db = sqlite3.connect(machine.data / 'studio.db')
    db.execute('pragma journal_mode=wal')
    db.executescript(BASE)
    db.commit()
    machine.open = db                                    # its last writes are still in the -wal file
    machine.write('lds-data/datasets/1/a.png', b'picture')
    machine.write('lds-data/datasets/1/a.txt', b'')
    machine.write('lds-data/plugin-data/local.x/state.json', b'{"a": 1}')
    machine.write('lds-data/plugin-data/local.x/secrets/key.txt', b'secret')
    machine.write('lds-data/plugin-data/local.x/x-credentials.sqlite3', b'secret')
    machine.write('lds-data/plugin-data/local.x/env/pyvenv.cfg')
    machine.write('lds-data/plugin-data/local.x/env/lib/big.bin')
    machine.write('lds-data/secret_key', b'secret')
    machine.write('lds-data/lds.log', b'log')
    machine.write('lds-data/run_images/r.png', b'run')
    machine.write('lds-data/a new folder/of a later version.bin', b'later')
    machine.write('ComfyUI/models/loras/mine.safetensors', b'weights', at=1_700_000_000.123)
    with machine.inside():
        machine.install_toolkit()
    machine.write('ai-toolkit/output/alice/alice_000000500.safetensors', b'save', at=1_700_000_001)
    machine.write('ai-toolkit/output/alice/optimizer.pt', b'optimizer')
    return machine


def _paths(save):
    return sorted(f'{item["root"]}/{item["path"]}' for item in vault.files(save['id']))


WORK = ['data/a new folder/of a later version.bin', 'data/datasets/1/a.png', 'data/datasets/1/a.txt',
        'data/plugin-data/local.x/state.json', 'data/run_images/r.png', 'data/studio.db', 'loras/mine.safetensors',
        'output/alice/alice_000000500.safetensors', 'output/alice/optimizer.pt']


def _send_back(machine, save, *, commit=True):
    back = courier.Return(save, lambda done, total: None)
    back.begin(machine)
    back.send_first(machine, lambda: machine)
    if commit:
        assert back.commit(machine) == 'restarting'
        machine.restart()
        back.placed(machine)
    return back


def test_everything_the_person_made_is_saved_and_only_what_changed_after_that(rentals):
    rent, save = rentals
    one = _worked(rent)
    first = save(one)
    assert _paths(first) == WORK and vault.whole(first)
    assert first['contents'] == {'dataset': 1, 'training run': 0, 'LoRA': 1}
    assert save(one) is None                              # nothing changed
    one.received = 0
    one.write('lds-data/datasets/1/b.png', b'new picture')
    (one.data / 'run_images/r.png').unlink()
    second = save(one)
    assert one.received < 200 and second['previous'] == first['id']
    assert _paths(second) == sorted(set(WORK) - {'data/run_images/r.png'} | {'data/datasets/1/b.png'})
    base = next(item for item in vault.files(second['id']) if item['path'] == 'studio.db')
    with contextlib.closing(sqlite3.connect(vault.object_path(base['sha256']))) as db:
        assert db.execute('select name from face_dataset').fetchall() == [('Alice',)]


def test_the_next_machine_starts_where_the_last_one_ended(rentals):
    rent, save = rentals
    one = _worked(rent)
    kept, two = save(one), rent('two')
    sqlite3.connect(two.data / 'studio.db').executescript('create table fresh (id integer)').connection.close()
    back = _send_back(two, kept)
    # The person can work: their base, datasets and plugins' data are here, and nothing else yet.
    assert (two.data / 'datasets/1/a.png').read_bytes() == b'picture'
    assert (two.data / 'plugin-data/local.x/state.json').exists() and not (two.data / 'run_images/r.png').exists()
    with contextlib.closing(sqlite3.connect(two.data / 'studio.db')) as db:
        assert db.execute('select key from system_state').fetchall() == [('lineage_backfill',)]
        assert db.execute('select id from face_dataset_image').fetchall() == [(1,)]
        assert db.execute('select status, job_id from lora_test_image order by id').fetchall() == [
            ('done', 'j1'), ('cancelled', None)]
    # Saved now, the work is still whole: what is on its way back counts.
    between = save(two, started_from=kept['id'])
    assert _paths(between) == WORK and between['previous'] == kept['id']
    back.send_rest(two, lambda: two)
    assert (two.loras / 'mine.safetensors').read_bytes() == b'weights' and not two.toolkit.exists()
    with two.inside():                                    # AI Toolkit wants an empty folder to install in
        two.install_toolkit()
        incoming.settle()
        assert incoming.report()['missing'] == [] and incoming.pending() == []
    assert (two.toolkit / 'output/alice/optimizer.pt').read_bytes() == b'optimizer'
    assert (two.loras / 'mine.safetensors').stat().st_mtime_ns == (one.loras / 'mine.safetensors').stat().st_mtime_ns
    two.received = 0
    assert _paths(save(two)) == WORK and two.received < 100      # what came back is known by its date
    assert not list((two.data / 'lds-cloud-machine/incoming').glob('staged/*'))


def test_a_cut_line_is_taken_up_where_it_stopped(rentals, monkeypatch):
    rent, save = rentals
    one = _worked(rent)
    big = os.urandom(3 * frames.BLOCK + 17)
    one.write('lds-data/datasets/1/big.png', big)
    one.cut = 2 * frames.BLOCK + 5000
    kept = save(one)
    assert _paths(kept) == sorted([*WORK, 'data/datasets/1/big.png'])
    assert one.received < len(big) + frames.BLOCK + 30_000               # not from the start again
    monkeypatch.setattr(courier, 'BATCH', frames.BLOCK + 1000)           # a file larger than one request
    two = rent('two')
    two.cut = frames.BLOCK // 2
    _send_back(two, kept)
    assert (two.data / 'datasets/1/big.png').read_bytes() == big


def test_a_machine_with_work_on_it_keeps_it(rentals, app):
    from app.extensions import db
    from app.models import FaceDataset
    rent, save = rentals
    kept, two = save(_worked(rent)), rent('two')
    with app.app_context():
        db.session.add(FaceDataset(user_id='local', name='New', trigger_word='new'))
        db.session.commit()
    with pytest.raises(courier.Failed, match='already work on this machine'):
        _send_back(two, kept)
    assert vault.whole(kept) and not (two.data / 'studio.db').exists()


def test_a_machine_too_small_says_so_before_anything_is_sent(rentals, monkeypatch):
    rent, save = rentals
    kept, two = save(_worked(rent)), rent('two')
    monkeypatch.setattr(incoming, 'ROOM', 10 ** 18)
    with pytest.raises(courier.Failed, match='only .* GB free. Rent one with a larger disk'):
        _send_back(two, kept)


def test_nothing_changes_on_the_machine_while_the_work_comes_back(rentals):
    rent, save = rentals
    kept, two = save(_worked(rent)), rent('two')
    _send_back(two, kept, commit=False)
    status, data = two.post_json('/api/dataset/create', {'name': 'too early'})
    assert status == 503 and data['code'] == 'work_returning' and 'would be lost' in data['error']
    assert two.get_json('/api/health')[0] == 200
    with two.inside():
        incoming._heard, before = 0, incoming._read()['at']
        incoming._write(at=before - incoming.SILENCE - 1)               # the computer is gone
        assert incoming.returning() == ''


def test_an_lds_that_does_not_start_takes_its_own_base_back(rentals):
    rent, save = rentals
    kept, two = save(_worked(rent)), rent('two')
    with contextlib.closing(sqlite3.connect(two.data / 'studio.db')) as db:
        db.execute('create table fresh (id integer)')
    back = _send_back(two, kept, commit=False)
    assert back.commit(two) == 'restarting'
    with two.inside():
        for _start in range(incoming.STARTS + 1):        # never one that lives long enough to confirm
            incoming.put_in_place()
        assert incoming.report()['state'] == 'failed'
    with contextlib.closing(sqlite3.connect(two.data / 'studio.db')) as db:
        assert db.execute("select name from sqlite_master").fetchall() == [('fresh',)]
    with pytest.raises(courier.Failed, match='did not start with your saved work'):
        back.placed(two)
    _send_back(two, kept)                                # and it can be tried again
    assert (two.data / 'datasets/1/a.png').exists()


def test_a_file_damaged_on_this_computer_is_left_out_not_put_back(rentals):
    rent, save = rentals
    kept, two = save(_worked(rent)), rent('two')
    picture = next(item for item in vault.files(kept['id']) if item['path'].endswith('a.png'))
    path = vault.object_path(picture['sha256'])
    os.chmod(path, 0o666)
    path.write_bytes(b'damaged')
    back = _send_back(two, kept)
    assert len(back.lost) == 1 and not (two.data / 'datasets/1/a.png').exists()


def test_the_two_last_saves_of_a_line_stay_and_another_line_is_never_removed(rentals):
    rent, save = rentals
    one, made = _worked(rent), []
    other = rent('other')
    other.write('lds-data/datasets/9/other.png', b'other')
    with contextlib.closing(sqlite3.connect(other.data / 'studio.db')) as db:
        db.executescript(BASE)
    alone = save(other)
    for number in range(4):
        one.write('lds-data/datasets/1/a.png', b'version %d' % number)
        made.append(save(one, started_from='zip:lds-full-backup-1.zip'))
    assert vault.prune() == {'lds-full-backup-1.zip'}
    assert {item['id'] for item in vault.saves()} == {alone['id'], made[2]['id'], made[3]['id']}
    assert all(vault.whole(item) for item in vault.saves())
    kept = {item['sha256'] for item in vault.saves() for item in vault.files(item['id'])}
    assert {path.name for path in (vault.home() / 'objects').glob('*/*')} == kept


@pytest.mark.parametrize('root, path', [
    ('data', '../x'), ('data', '/etc/passwd'), ('data', 'a//b'), ('data', 'a/./b'), ('data', ''), ('other', 'x'),
    ('folder:/etc', 'passwd'), ('folder:/workspace/../etc', 'passwd'), ('data', 'a\0b'), (None, 'x'), ('data', None),
    ('data', 'a\\b'), ('data', 'secret_key'), ('data', 'plugin-store/x/__init__.py'), ('data', 'config.json'),
    ('data', 'plugin-data/x/secrets/key.txt'), ('data', 'plugin-data/x/deep/token.json')])
def test_neither_side_follows_a_path_out_of_the_persons_work(root, path):
    assert not workset.valid(root, path)


def test_the_folder_of_a_bank_is_saved_unless_a_program_lives_there(rentals, app, tmp_path):
    from app.extensions import db
    from app.models import ImageBank
    rent, save = rentals
    one = _worked(rent)
    pictures = one.write('my pictures/day 1/p.jpg', b'mine').parents[1]
    one.write('ComfyUI/custom_nodes/pack/node.png')
    with app.app_context():
        for name, folder in (('Mine', pictures), ('Nodes', one.folder / 'ComfyUI/custom_nodes/pack'),
                             ('Saves', one.toolkit / 'output'), ('Gone', one.folder / 'nothing here')):
            db.session.add(ImageBank(user_id='local', name=name, source_path=str(folder)))
        db.session.commit()
    kept = save(one)
    assert set(_paths(kept)) - set(WORK) == {f'folder:{pictures.as_posix()}/day 1/p.jpg'}
    assert one.get_json('/api/cloud-machine/profile')[1]['work']['not_saved'] == [
        f'the files of 1 bank outside {workset.HOME}']


def test_a_stream_that_is_cut_or_inflated_is_refused():
    whole = b''.join([*frames.pack({'n': 0, 'z': True}, [b'a' * 100], dict), frames.END])
    assert [b''.join(file) for file in frames.Stream(io.BytesIO(whole).read)] == [b'a' * 100]
    for size in range(len(whole)):
        with pytest.raises(frames.Cut):
            for file in frames.Stream(io.BytesIO(whole[:size]).read):
                b''.join(file)
    bomb = b''.join(frames.pack({'z': True}, [b'\0' * (5 * frames.BLOCK)], dict))
    with pytest.raises(frames.Cut, match='too large'):
        for file in frames.Stream(io.BytesIO(bomb).read):
            b''.join(file)
