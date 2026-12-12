"""LDS Cloud without the network: a fake vast.ai answers every call.

The routes run in the real app (the client fixture): the key goes through the core's secret store
and the machine record into the core data folder, both temporary here.
"""
import base64
import gzip
import re
import time

import pytest

from app import config as cfg
from app.routes import lds_cloud as routes
from app.services.lds_cloud import machine, vast

OFFER = {'id': 11, 'gpu_name': 'RTX 4090', 'dph_total': 0.43, 'storage_cost': 0.1333, 'inet_down_cost': 0.0026,
         'inet_down': 8458, 'reliability2': 0.9964, 'cpu_ram': 64000, 'geolocation': 'Washington, US'}


class FakeVast:
    """Records every call; answers like vast.ai for one account."""

    def __init__(self):
        self.calls, self.instances, self.next_id, self.lose_rent_answer = [], {}, 500, False
        self.offers = [dict(OFFER)]

    def __call__(self, key, method, path, body=None, timeout=30):
        assert key == 'k-secret'
        self.calls.append((method, path, body))
        if path == '/users/current/':
            return 200, {'credit': 12.345, 'email': 'someone@example.com'}
        if path == '/bundles/':
            return 200, {'offers': self.offers}
        if method == 'PUT' and path.startswith('/asks/'):
            self.next_id += 1
            self.instances[self.next_id] = {'id': self.next_id, 'label': body['label'], 'actual_status': 'loading',
                                            'intended_status': 'running', 'gpu_name': 'RTX 4090', 'dph_total': 0.458}
            if self.lose_rent_answer:
                return 0, {'_error': 'timed out'}
            return 200, {'success': True, 'new_contract': self.next_id}
        if method == 'GET' and path == '/instances/':
            return 200, {'instances': list(self.instances.values())}
        found = re.fullmatch(r'/instances/(\d+)/', path)
        if found:
            iid = int(found.group(1))
            if method == 'GET':
                return 200, {'instances': self.instances.get(iid)}
            if method == 'DELETE':
                self.instances.pop(iid, None)
                return 200, {'success': True}
            if method == 'PUT':
                self.instances[iid]['intended_status'] = body['state']
                return 200, {'success': True}
        return 404, {'_error': 'unknown'}


@pytest.fixture
def fake(monkeypatch):
    fake = FakeVast()
    monkeypatch.setattr(vast, 'call', fake)
    monkeypatch.setattr(vast, 'lds_answers', lambda inst, pem=None, timeout=8: (False, pem))
    return fake


def test_offers_keep_good_machines_and_count_the_disk():
    good = dict(OFFER)
    pricey = dict(OFFER, id=12, dph_total=0.95)
    shaky = dict(OFFER, id=13, reliability2=0.98)
    small = dict(OFFER, id=14, gpu_name='RTX 3060')
    cheaper = dict(OFFER, id=15, dph_total=0.40, inet_down_cost=0.02)   # cheap GPU, costly downloads
    kept = vast.rank([pricey, shaky, small, cheaper, good])
    assert [o['id'] for o in kept] == [11, 15]
    assert kept[0]['per_hour'] == round(0.43 + 0.1333 * 150 / 720, 3)          # disk included
    assert kept[0]['estimate'] == round(kept[0]['per_hour'] * 2 + 0.0026 * 60, 2)


def test_the_rental_carries_the_installer_and_no_secret():
    label = vast.new_label()
    assert label.startswith('ldscloud-') and not label.startswith('lds-')
    body = vast.rental_body(label)
    assert body['image'] == vast.IMAGE and body['runtype'] == 'jupyter' and body['disk'] == 150
    assert len(body['onstart']) < vast.ONSTART_LIMIT
    packed = re.search(r'echo "([A-Za-z0-9+/=]+)" \| base64 -d \| gunzip', body['onstart']).group(1)
    installer = gzip.decompress(base64.b64decode(packed))
    assert installer == vast.PROVISION.read_bytes().replace(b'\r\n', b'\n') and b'\r' not in installer
    windows = vast.build_onstart(b'#!/bin/bash\r\necho ok\r\n')
    unpacked = gzip.decompress(base64.b64decode(re.search(r'echo "([A-Za-z0-9+/=]+)"', windows).group(1)))
    assert unpacked == b'#!/bin/bash\necho ok\n'
    assert body['onstart'].rstrip().endswith('exec /opt/instance-tools/bin/entrypoint.sh')
    text = repr(body).lower()
    for secret_word in ('web_password', 'api_key', 'k-secret', 'token='):
        assert secret_word not in text
    assert body['env']['OPEN_BUTTON_PORT'] == '5050' and 'LoRA Dataset Studio' in body['env']['PORTAL_CONFIG']


def test_one_machine_per_installation_and_destroy_by_its_id(fake, tmp_path):
    offer = vast.rank(fake.offers)[0]
    record = machine.rent('k-secret', tmp_path, offer)
    assert machine.load(tmp_path)['id'] == record['id']
    with pytest.raises(vast.VastError) as refused:
        machine.rent('k-secret', tmp_path, offer)
    assert refused.value.status == 409
    view = machine.view('k-secret', tmp_path)
    assert view['phase'] == 'starting' and 'pem' not in view
    fake.instances[int(record['id'])]['actual_status'] = 'running'
    assert machine.view('k-secret', tmp_path)['phase'] == 'installing'
    del fake.instances[int(record['id'])]                       # destroyed in the vast.ai console
    assert machine.view('k-secret', tmp_path)['phase'] == 'gone'
    assert machine.load(tmp_path) is None


def test_a_lost_rental_answer_is_found_by_its_label(fake, tmp_path):
    fake.lose_rent_answer = True
    record = machine.rent('k-secret', tmp_path, vast.rank(fake.offers)[0])
    assert int(record['id']) in fake.instances
    assert fake.instances[int(record['id'])]['label'] == record['label']


def test_the_key_is_saved_in_the_core_secret_store_and_never_answered(client):
    assert client.post('/api/lds-cloud/key', json={'key': '  '}).status_code == 400
    assert client.post('/api/lds-cloud/key', json={'key': 'k-1\nOTHER=x'}).status_code == 400
    assert cfg.secret('VAST_API_KEY') is None
    saved = client.post('/api/lds-cloud/key', json={'key': ' k-secret '})
    assert saved.status_code == 200 and b'k-secret' not in saved.data
    assert cfg.secret('VAST_API_KEY') == 'k-secret'
    assert "VAST_API_KEY='k-secret'" in cfg.ENV_PATH.read_text(encoding='utf-8')


def test_routes_ask_for_the_key_then_for_confirmation(fake, client):
    first = client.get('/api/lds-cloud/status').get_json()
    assert {k: first[k] for k in ('ok', 'key', 'account', 'machine')} == {
        'ok': True, 'key': False, 'account': None, 'machine': None}
    assert client.get('/api/lds-cloud/offers').status_code == 409
    assert client.post('/api/lds-cloud/key', json={'key': 'k-secret'}).status_code == 200
    status = client.get('/api/lds-cloud/status').get_json()
    assert status['account'] == {'connected': True, 'credit': 12.35}          # the e-mail never leaves
    offers = client.get('/api/lds-cloud/offers').get_json()['offers']
    assert client.post('/api/lds-cloud/rent', json={'offer_id': offers[0]['id']}).status_code == 400
    assert not [c for c in fake.calls if c[0] == 'PUT' and c[1].startswith('/asks/')]
    rented = client.post('/api/lds-cloud/rent', json={'offer_id': offers[0]['id'], 'confirm': True})
    assert rented.status_code == 200 and rented.get_json()['machine']['phase'] == 'starting'
    assert machine.load(routes._data_dir())['id'] == rented.get_json()['machine']['id']
    assert routes._data_dir() == cfg.data_dir() / 'lds-cloud'


def test_destroy_needs_confirmation_and_spares_a_relabelled_machine(fake, client, monkeypatch):
    monkeypatch.setenv('VAST_API_KEY', 'k-secret')
    offer = vast.rank(fake.offers)[0]
    record = machine.rent('k-secret', routes._data_dir(), offer)
    assert client.post('/api/lds-cloud/machine/destroy', json={}).status_code == 400
    fake.instances[int(record['id'])]['label'] = 'someone-else'
    now = {'confirm': True, 'skip_save': True}      # saving first: test_lds_cloud_profile.py
    assert client.post('/api/lds-cloud/machine/destroy', json=now).status_code == 409
    assert int(record['id']) in fake.instances
    fake.instances[int(record['id'])]['label'] = record['label']
    assert client.post('/api/lds-cloud/machine/destroy', json=now).status_code == 200
    from app.services.lds_cloud import worker
    for _ in range(200):                              # it runs in the background
        if not worker.busy('destroy'):
            break
        time.sleep(0.05)
    assert int(record['id']) not in fake.instances and machine.load(routes._data_dir()) is None
    deletes = [c for c in fake.calls if c[0] == 'DELETE']
    assert deletes == [('DELETE', f'/instances/{record["id"]}/', None)]


def test_a_machine_lds_cloud_rented_says_so_from_the_startup_answer(monkeypatch):
    from app import capabilities
    monkeypatch.delenv('LDS_CLOUD_MACHINE', raising=False)
    assert capabilities.cloud_machine() is False
    monkeypatch.setenv('LDS_CLOUD_MACHINE', '1')
    assert capabilities.cloud_machine() is True
    monkeypatch.setattr(capabilities, '_parallel_probes', lambda probes: {
        'comfyui': {'ok': False}, 'aitoolkit': {'ok': False}})
    assert capabilities.probe_startup()['cloud_machine'] is True


def test_the_installer_marks_the_machine_it_installs():
    env = [line for line in vast.PROVISION.read_text(encoding='utf-8').splitlines()
           if line.startswith('environment=PATH=')]
    assert len(env) == 1 and env[0].endswith(',LDS_CLOUD_MACHINE="1"')


def test_a_test_branch_reaches_the_installer_and_nothing_else_does(monkeypatch):
    provision = vast.PROVISION.read_text(encoding='utf-8')
    assert 'LDS_BRANCH=${LDS_BRANCH:-v2}' in provision and 'LDS_REPO=${LDS_REPO:-https://github.com/' in provision
    monkeypatch.delenv('LDS_CLOUD_BRANCH', raising=False)
    monkeypatch.delenv('LDS_CLOUD_REPO', raising=False)
    default = vast.rental_body('ldscloud-x')['onstart']
    assert '(bash /root/lds-provision.sh >' in default and 'LDS_BRANCH' not in default
    monkeypatch.setenv('LDS_CLOUD_REPO', 'https://github.com/someone/fork.git')
    assert vast.rental_body('ldscloud-x')['onstart'] == default          # a repository alone changes nothing
    monkeypatch.setenv('LDS_CLOUD_BRANCH', 'feat/lds-cloud-profile-20261212')
    assert ("(LDS_BRANCH='feat/lds-cloud-profile-20261212' LDS_REPO='https://github.com/someone/fork.git' "
            "bash /root/lds-provision.sh >") in vast.rental_body('ldscloud-x')['onstart']
    for name, bad in (('LDS_CLOUD_BRANCH', "v2';reboot;'"), ('LDS_CLOUD_BRANCH', '../v2'), ('LDS_CLOUD_BRANCH', '-x'),
                      ('LDS_CLOUD_BRANCH', 'a b'), ('LDS_CLOUD_BRANCH', 'feat//x'),
                      ('LDS_CLOUD_REPO', 'http://github.com/a/b'), ('LDS_CLOUD_REPO', 'https://gitlab.com/a/b'),
                      ('LDS_CLOUD_REPO', 'https://github.com/a/b/c'), ('LDS_CLOUD_REPO', 'https://github.com/a/..'),
                      ('LDS_CLOUD_REPO', "https://github.com/a/b';x")):
        monkeypatch.setenv('LDS_CLOUD_BRANCH', 'v2')
        monkeypatch.setenv('LDS_CLOUD_REPO', 'https://github.com/someone/fork')
        monkeypatch.setenv(name, bad)
        with pytest.raises(vast.VastError) as refused:
            vast.rental_body('ldscloud-x')
        assert refused.value.status == 400 and name in str(refused.value)
