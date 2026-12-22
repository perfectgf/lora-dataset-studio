"""LDS Cloud without the network: a fake vast.ai answers every call.

The routes run in the real app (the client fixture): the key goes through the core's secret store
and the machine record into the core data folder, both temporary here.
"""
import base64
import gzip
import json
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
        self.refused = {}                # {offer id: (HTTP code, vast.ai's text)}

    def __call__(self, key, method, path, body=None, timeout=30, base=vast.API):
        assert key == 'k-secret'
        self.calls.append((method, path, body))
        if path == '/users/current/':
            return 200, {'credit': 12.345, 'email': 'someone@example.com'}
        if path == '/bundles/':
            return 200, {'offers': self.offers}
        if method == 'PUT' and path.startswith('/asks/'):
            refused = self.refused.get(int(path.split('/')[2]))
            if refused:
                return refused[0], {'_error': refused[1]}
            self.next_id += 1
            self.instances[self.next_id] = {'id': self.next_id, 'label': body['label'], 'actual_status': 'loading',
                                            'intended_status': 'running', 'gpu_name': 'RTX 4090', 'dph_total': 0.458}
            if self.lose_rent_answer:
                return 0, {'_error': 'timed out'}
            return 200, {'success': True, 'new_contract': self.next_id}
        if method == 'GET' and path == '/instances/':
            if base != vast.API_V1:   # vast.ai retired the v0 list (410 since 2026-12-13)
                return 410, {'_error': 'deprecated_endpoint: /api/v0/instances/ is deprecated'}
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
    monkeypatch.setattr(vast, 'CONFIRM_WAITS', (0, 0))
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


def test_disk_failure_before_renting_never_starts_billing(fake, tmp_path, monkeypatch):
    def full(*_):
        raise OSError('disk full')

    monkeypatch.setattr(machine, 'save', full)
    with pytest.raises(vast.VastError, match='Nothing was rented'):
        machine.rent('k-secret', tmp_path, vast.rank(fake.offers)[0])
    assert not fake.calls


def test_disk_failure_after_renting_recovers_on_reopening_by_label(fake, tmp_path, monkeypatch):
    save = machine.save

    def fail_confirmation(directory, record):
        if record.get('id'):
            raise OSError('disk full')
        save(directory, record)

    monkeypatch.setattr(machine, 'save', fail_confirmation)
    offer = vast.rank(fake.offers)[0]
    with pytest.raises(vast.VastError, match='confirmed'):
        machine.rent('k-secret', tmp_path, offer)
    assert machine.load(tmp_path)['label'] == fake.instances[501]['label']
    with pytest.raises(vast.VastError):
        machine.rent('k-secret', tmp_path, offer)
    monkeypatch.setattr(machine, 'save', save)
    assert machine.view('k-secret', tmp_path)['id'] == '501'
    assert machine.load(tmp_path)['prepare']
    assert len([c for c in fake.calls if c[0] == 'PUT']) == 1


def test_unconfirmed_rental_waits_for_a_late_instance_and_keeps_a_failed_lookup(fake, tmp_path, monkeypatch):
    fake.lose_rent_answer = True
    offer = vast.rank(fake.offers)[0]

    def delayed(key, method, path, *args, **kwargs):
        if path == '/instances/':
            return 200, {'instances': []}
        return fake(key, method, path, *args, **kwargs)

    monkeypatch.setattr(vast, 'call', delayed)
    with pytest.raises(vast.VastError, match='unconfirmed'):
        machine.rent('k-secret', tmp_path, offer)
    with pytest.raises(vast.VastError, match='unconfirmed'):
        machine.rent('k-secret', tmp_path, offer)
    pending = machine.load(tmp_path)
    machine.save(tmp_path, {**pending, 'rented_at': 1})
    monkeypatch.setattr(vast, 'call', lambda *args, **kwargs: (200, {'success': False}))
    with pytest.raises(vast.VastError):
        machine.view('k-secret', tmp_path)
    assert machine.load(tmp_path)['pending']
    monkeypatch.setattr(vast, 'call', fake)
    assert machine.view('k-secret', tmp_path)['id'] == '501'
    assert len([c for c in fake.calls if c[0] == 'PUT']) == 1


def test_absent_on_first_poll_does_not_forget_a_confirmed_rental(fake, tmp_path):
    record = machine.rent('k-secret', tmp_path, vast.rank(fake.offers)[0])
    inst = fake.instances.pop(501)
    with pytest.raises(vast.VastError, match='visible'):
        machine.view('k-secret', tmp_path)
    assert machine.load(tmp_path) == record
    fake.instances[501] = inst
    assert machine.view('k-secret', tmp_path)['id'] == '501'


def test_an_absent_pending_rental_requires_a_new_confirmation_after_the_grace_period(fake, tmp_path):
    machine.save(tmp_path, {'pending': True, 'label': 'ldscloud-unknown', 'rented_at': 1})
    with pytest.raises(vast.VastError, match='earlier rental'):
        machine.rent('k-secret', tmp_path, vast.rank(fake.offers)[0])
    assert not [c for c in fake.calls if c[0] == 'PUT']
    assert machine.load(tmp_path) is None


def test_absent_machine_is_not_forgotten_while_the_inventory_still_lists_it(fake, tmp_path, monkeypatch):
    machine.rent('k-secret', tmp_path, vast.rank(fake.offers)[0])
    machine.view('k-secret', tmp_path)
    monkeypatch.setattr(vast, 'instance', lambda *_: None)
    with pytest.raises(vast.VastError, match='still appears'):
        machine.view('k-secret', tmp_path)
    assert machine.load(tmp_path)['id'] == '501'


@pytest.mark.parametrize('bad', ['{', '{}', 'null', '{"id":"501"}'])
def test_cannot_reopen_invalid_rental_record_as_an_empty_account(fake, tmp_path, bad):
    (tmp_path / machine.RECORD).write_text(bad, encoding='utf-8')
    with pytest.raises(vast.VastError, match='cannot read'):
        machine.view('k-secret', tmp_path)
    with pytest.raises(vast.VastError, match='cannot read'):
        machine.rent('k-secret', tmp_path, vast.rank(fake.offers)[0])
    assert not fake.calls


@pytest.mark.parametrize('bad', [{'success': False}, {}, {'instances': []}, {'instances': {'id': 42}}])
def test_bad_machine_response_does_not_forget_a_rental(fake, tmp_path, bad, monkeypatch):
    record = machine.rent('k-secret', tmp_path, vast.rank(fake.offers)[0])
    monkeypatch.setattr(vast, 'call', lambda *args, **kwargs: (200, bad))
    with pytest.raises(vast.VastError):
        machine.view('k-secret', tmp_path)
    assert machine.load(tmp_path) == record


@pytest.mark.parametrize('reply', [{'success': False}, {'success': True}, {}])
def test_delete_needs_confirmed_absence_before_forgetting(fake, tmp_path, reply, monkeypatch):
    record = machine.rent('k-secret', tmp_path, vast.rank(fake.offers)[0])

    def still_running(key, method, path, *args, **kwargs):
        return (200, reply) if method == 'DELETE' else fake(key, method, path, *args, **kwargs)

    monkeypatch.setattr(vast, 'call', still_running)
    with pytest.raises(vast.VastError, match='destruction'):
        machine.destroy('k-secret', tmp_path, record)
    assert machine.load(tmp_path) == record


@pytest.mark.parametrize('reply', [(404, {}), (200, {'instances': None})])
def test_destroy_retains_record_when_inventory_disagrees(fake, tmp_path, monkeypatch, reply):
    record = machine.rent('k-secret', tmp_path, vast.rank(fake.offers)[0])
    requested = False

    def inconsistent(key, method, path, *args, **kwargs):
        nonlocal requested
        if method == 'DELETE':
            requested = True
            return 404, {}
        if requested and path != '/instances/':
            return reply
        return fake(key, method, path, *args, **kwargs)

    monkeypatch.setattr(vast, 'call', inconsistent)
    with pytest.raises(vast.VastError, match='destruction'):
        machine.destroy('k-secret', tmp_path, record)
    assert machine.load(tmp_path) == record


def test_empty_account_under_a_changed_key_cannot_clear_a_rental(fake, tmp_path, monkeypatch):
    record = machine.rent('k-secret', tmp_path, vast.rank(fake.offers)[0])
    assert 'k-secret' not in (tmp_path / machine.RECORD).read_text(encoding='utf-8')
    assert 'key_tag' not in machine.view('k-secret', tmp_path)
    monkeypatch.setattr(vast, 'call', lambda *_a, **_kw: (404, {}))
    with pytest.raises(vast.VastError, match='key changed'):
        machine.view('second-account', tmp_path)
    assert machine.load(tmp_path)['id'] == record['id']
    monkeypatch.setattr(vast, 'call', lambda _key, *a, **kw: fake('k-secret', *a, **kw))
    assert machine.view('rotated', tmp_path)['id'] == record['id']
    fake.instances.clear()
    assert machine.view('rotated', tmp_path)['phase'] == 'gone'


def test_key_change_before_a_legacy_rentals_first_refresh(client, monkeypatch):
    monkeypatch.setenv('VAST_API_KEY', 'k-secret')
    machine.save(routes._data_dir(), {'id': '501', 'label': 'ldscloud-legacy', 'rented_at': 1})
    monkeypatch.setattr(vast, 'call', lambda *_a, **_kw: (404, {}))
    assert client.post('/api/lds-cloud/key', json={'key': 'second-account'}).status_code == 200
    with pytest.raises(vast.VastError, match='key changed'):
        machine.view('second-account', routes._data_dir())
    assert machine.load(routes._data_dir())['id'] == '501'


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
    seen = {k: offers[0][k] for k in ('machine_id', 'gpu', 'per_hour')}
    rented = client.post('/api/lds-cloud/rent', json={'offer_id': offers[0]['id'], 'confirm': True, **seen})
    assert rented.status_code == 200 and rented.get_json()['machine']['phase'] == 'starting'
    assert machine.load(routes._data_dir())['id'] == rented.get_json()['machine']['id']
    assert routes._data_dir() == cfg.data_dir() / 'lds-cloud'


def test_destroy_needs_confirmation_and_spares_a_relabelled_machine(fake, client, monkeypatch):
    monkeypatch.setenv('VAST_API_KEY', 'k-secret')
    offer = vast.rank(fake.offers)[0]
    record = machine.rent('k-secret', routes._data_dir(), offer)
    assert client.post('/api/lds-cloud/machine/destroy', json={}).status_code == 400
    fake.instances[int(record['id'])]['label'] = 'someone-else'
    for action in ('open', 'start', 'stop'):
        assert client.post('/api/lds-cloud/machine/' + action, json={}).status_code == 409
    with pytest.raises(vast.VastError, match='label'):
        routes.worker.connect('k-secret', record, force=True)
    assert not [c for c in fake.calls if c[0] == 'PUT' and c[1].startswith('/instances/')]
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


# ── the trial's findings (2026-12-12) ───────────────────────────────────────

def test_rent_finds_the_chosen_machine_under_its_new_offer_id(fake, client, monkeypatch):
    """Finding 01: vast.ai gives a multi-GPU host a new offer id at each search."""
    monkeypatch.setenv('VAST_API_KEY', 'k-secret')
    fake.offers = [dict(OFFER, id=65383089, machine_id=71063)]
    offer = client.get('/api/lds-cloud/offers').get_json()['offers'][0]
    assert offer['machine_id'] == 71063 and offer['disk_gb'] == 150
    chosen = {'offer_id': offer['id'], 'machine_id': offer['machine_id'], 'gpu': offer['gpu'],
              'per_hour': offer['per_hour'], 'confirm': True}
    fake.offers = [dict(OFFER, id=65383085, machine_id=71063, dph_total=OFFER['dph_total'] * 1.03)]  # renamed, +3 %
    rented = client.post('/api/lds-cloud/rent', json=chosen)
    assert rented.status_code == 200
    (_put, path, body), = [c for c in fake.calls if c[0] == 'PUT' and c[1].startswith('/asks/')]
    assert path == '/asks/65383085/' and body['disk'] == 150
    client.post('/api/lds-cloud/machine/destroy', json={'confirm': True, 'skip_save': True})
    from app.services.lds_cloud import worker
    for _ in range(200):
        if not worker.busy('destroy'):
            break
        time.sleep(0.05)
    fake.offers = [dict(OFFER, id=65383088, machine_id=71063, dph_total=OFFER['dph_total'] * 1.2)]   # much dearer
    dearer = client.post('/api/lds-cloud/rent', json=chosen)
    assert dearer.status_code == 409 and 'more than the $' in dearer.get_json()['error']
    fake.offers = [dict(OFFER, id=65383090, machine_id=99999)]                                    # gone
    gone = client.post('/api/lds-cloud/rent', json=chosen)
    assert gone.status_code == 409 and 'just taken' in gone.get_json()['error']
    assert client.post('/api/lds-cloud/rent', json={**chosen, 'per_hour': None}).status_code == 400


# vast.ai's own answers on 2026-12-22, when someone else took the offer first.
TAKEN = (400, '{"success":false,"error":"invalid_args","msg":"error 404/3603: no_such_ask Instance type by id 11 is '
              'not available.","ask_id":11}')
TAKEN_410 = (410, '{"success":false,"error":"no_such_ask","msg":"error 410/3907: no_such_ask Instance type 12 is no '
                  'longer available.","ask_id":12}')


@pytest.fixture
def market(fake, client, monkeypatch):
    """Three hosts with the same GPU, a dearer one, one with costly downloads, and another GPU."""
    monkeypatch.setenv('VAST_API_KEY', 'k-secret')
    fake.offers = [dict(OFFER, id=11, machine_id=1), dict(OFFER, id=12, machine_id=2), dict(OFFER, id=13, machine_id=3),
                   dict(OFFER, id=14, machine_id=4, dph_total=0.60), dict(OFFER, id=15, machine_id=5, inet_down_cost=0.03),
                   dict(OFFER, id=16, machine_id=6, gpu_name='RTX 5090', cuda_max_good=13.0)]
    offer = client.get('/api/lds-cloud/offers').get_json()['offers'][0]
    assert offer['id'] == 11

    def rent(**changes):
        fake.calls.clear()
        answer = client.post('/api/lds-cloud/rent', json={
            'offer_id': offer['id'], 'machine_id': offer['machine_id'], 'gpu': offer['gpu'], 'per_hour': offer['per_hour'],
            'estimate': offer['estimate'], 'next': True, 'confirm': True, **changes})
        return answer, [int(path.split('/')[2]) for method, path, _b in fake.calls if method == 'PUT' and '/asks/' in path]
    return rent


def test_a_machine_taken_first_is_replaced_by_the_next_one_at_the_agreed_price(fake, market):
    fake.refused = {11: TAKEN, 12: TAKEN_410}
    answer, asked = market()
    assert answer.status_code == 200 and asked == [11, 12, 13]
    assert answer.get_json()['another'] is True and len(fake.instances) == 1


def test_the_chosen_machine_is_not_called_another_one(fake, market):
    answer, asked = market()
    assert asked == [11] and answer.get_json()['another'] is False


def test_no_dearer_machine_and_no_other_gpu_is_ever_rented_instead(fake, market):
    fake.refused = {11: TAKEN, 12: TAKEN, 13: TAKEN}
    answer, asked = market()
    assert answer.status_code == 409 and 'no other RTX 4090 at this price' in answer.get_json()['error']
    assert asked == [11, 12, 13] and not fake.instances and machine.load(routes._data_dir()) is None


@pytest.mark.parametrize('sent', [{'next': None}, {'next': 'yes'}, {'estimate': None}])
def test_a_page_without_that_agreement_rents_the_chosen_machine_only(fake, market, sent):
    fake.refused = {11: TAKEN}
    answer, asked = market(**sent)
    assert answer.status_code == 409 and asked == [11] and not fake.instances


@pytest.mark.parametrize('code, text, said, status', [
    (400, '{"success":false,"error":"invalid_args","msg":"disk size too large"}', 'disk size too large. Nothing was', 409),
    (403, '{"msg":"nope"}', 'refused this key', 401),
    (400, '{"msg":"You lack credit for this"}', 'credit is too low', 402),
    (400, 'plain words', 'this rental: plain words. Nothing', 409),
    (429, '{"success":false}', 'refused this rental. Nothing was rented', 409),
])
def test_another_refusal_says_why_and_stops_there(fake, market, code, text, said, status):
    fake.refused = {11: (code, text)}
    answer, asked = market()
    assert answer.status_code == status and said in answer.get_json()['error'] and asked == [11]
    assert machine.load(routes._data_dir()) is None


def test_a_rental_vast_did_not_confirm_never_asks_for_a_second_machine(fake, market):
    fake.refused = {11: (504, 'gateway')}
    answer, asked = market()
    assert answer.status_code == 504 and asked == [11] and machine.load(routes._data_dir())['pending'] is True


def test_an_rtx_5090_needs_the_driver_its_trainer_needs():
    old = dict(OFFER, id=21, gpu_name='RTX 5090', cuda_max_good=12.9)
    assert [o['id'] for o in vast.rank([old, dict(old, id=22, cuda_max_good=13.0), dict(OFFER, cuda_max_good=12.9)])] == [11, 22]


def test_the_estimate_counts_the_work_sent_back():
    here, back = vast.rank([dict(OFFER)])[0], vast.rank([dict(OFFER, inet_up_cost=0.02)])[0]
    assert back['estimate'] == pytest.approx(here['estimate'] + 0.02 * vast.PLAN_UP_GB, abs=0.011)


@pytest.mark.parametrize('inst, since, now, expected', [
    ({'actual_status': 'running', 'intended_status': 'stopped'}, 0, 1, 'stopping'),          # finding 08
    ({'actual_status': 'exited', 'intended_status': 'stopped'}, 0, 1, 'stopped'),
    ({'actual_status': 'exited', 'intended_status': 'running',
      'status_msg': 'success, running vastai/comfy_v0.47.0-cuda-12.9-py312/jupyter'}, 0, 30, 'starting'),  # finding 09
    ({'actual_status': 'exited', 'intended_status': 'running', 'status_msg': 'Error response from daemon'}, 0, 30,
     'failed'),
    ({'actual_status': 'exited', 'intended_status': 'running'}, 0, machine.START_GRACE + 1, 'failed'),
    ({'actual_status': 'loading', 'intended_status': 'running'}, 0, 30, 'starting'),
    ({'actual_status': 'running', 'intended_status': 'running'}, 0, 30, 'installing'),
])
def test_the_phase_follows_the_wish_through_stop_and_start(inst, since, now, expected):
    assert machine.phase(inst, False, since=since, now=now) == expected


@pytest.mark.parametrize('actual, message, elapsed, expected', [
    ('exited', '', 30, 'starting'),
    ('exited', '', machine.GPU_WAIT + 1, 'waiting'),              # its GPU was rented to someone else
    ('offline', '', machine.START_GRACE * 10, 'waiting'),         # late is never a failure
    ('exited', 'Error response from daemon', machine.GPU_WAIT + 1, 'failed'),
    ('loading', '', machine.START_GRACE * 10, 'starting'),
])
def test_a_machine_with_work_on_it_waits_for_its_gpu(actual, message, elapsed, expected):
    inst = {'actual_status': actual, 'intended_status': 'running', 'status_msg': message}
    assert machine.phase(inst, False, since=0, now=elapsed, used=True) == expected


def test_the_page_knows_since_when_a_machine_is_silent_and_when_its_rental_ends(fake, tmp_path, monkeypatch):
    record = machine.rent('k-secret', tmp_path, vast.rank(fake.offers)[0])
    fake.instances[int(record['id'])].update(actual_status='running', intended_status='running', end_date=1_900_000_000)
    first = machine.view('k-secret', tmp_path)
    assert first['phase'] == 'installing' and first['silent_since'] == first['started_at']     # since the rental
    assert first['used'] is False and first['ends_at'] == 1_900_000_000

    monkeypatch.setattr(vast, 'lds_answers', lambda inst, pem=None, timeout=8: (True, pem))
    assert machine.view('k-secret', tmp_path)['phase'] == 'ready'
    monkeypatch.setattr(vast, 'lds_answers', lambda inst, pem=None, timeout=8: (False, pem))
    monkeypatch.setitem(machine._heard, record['id'], first['started_at'] + 5000)
    later = machine.view('k-secret', tmp_path)
    assert later['used'] is True and later['silent_since'] == first['started_at'] + 5000       # since its last answer


@pytest.mark.parametrize('code, refused', [(401, True), (403, True), (500, False), (0, False)])
def test_only_a_refused_key_asks_for_a_new_one(monkeypatch, code, refused):
    monkeypatch.setattr(vast, 'call', lambda *args, **kwargs: (code, {'_error': 'no'}))
    answer = vast.account('k-secret')
    assert answer['connected'] is False and answer.get('refused', False) is refused


def test_start_is_accepted_while_someone_else_has_the_gpu(fake, tmp_path, monkeypatch):
    record = machine.rent('k-secret', tmp_path, vast.rank(fake.offers)[0])
    fake.instances[int(record['id'])].update(actual_status='exited', intended_status='stopped')

    def queued(key, method, path, body=None, **kwargs):
        code, data = fake(key, method, path, body, **kwargs)
        return (code, {'success': False, 'msg': 'no GPU available'}) if method == 'PUT' else (code, data)

    monkeypatch.setattr(vast, 'call', queued)
    vast.set_state('k-secret', record['id'], 'running')           # vast.ai starts it once the GPU is free
    with pytest.raises(vast.VastError, match='did not stop'):
        vast.set_state('k-secret', record['id'], 'stopped')


def test_a_machine_still_listed_just_after_its_destruction_is_destroyed(fake, tmp_path, monkeypatch):
    record = machine.rent('k-secret', tmp_path, vast.rank(fake.offers)[0])
    late = []

    def slow(key, method, path, body=None, **kwargs):
        if method == 'DELETE':
            late.append(fake.instances[int(record['id'])])
            return fake(key, method, path, body, **kwargs)
        if late and path == f'/instances/{record["id"]}/':
            return 200, {'instances': late.pop()}                 # one more look finds it
        return fake(key, method, path, body, **kwargs)

    monkeypatch.setattr(vast, 'call', slow)
    machine.destroy('k-secret', tmp_path, record)
    assert machine.load(tmp_path) is None and late == []


def test_start_is_not_read_as_a_failure(fake, client, monkeypatch):
    monkeypatch.setenv('VAST_API_KEY', 'k-secret')
    record = machine.rent('k-secret', routes._data_dir(), vast.rank(fake.offers)[0])
    fake.instances[int(record['id'])].update(actual_status='exited', intended_status='stopped')
    started = client.post('/api/lds-cloud/machine/start', json={}).get_json()['machine']
    assert started['phase'] == 'starting'                     # vast.ai still says exited for a while


class FakePortal:
    """The Instance Portal answering /get-all-quick-tunnels through the pinned certificate."""
    answer = None

    def __init__(self, host, port, context=None, timeout=None):
        self.port = port

    def request(self, method, path, headers=None):
        assert (method, path) == ('GET', '/get-all-quick-tunnels') and headers['Authorization'] == 'Bearer tok'

    def getresponse(self):
        class Reply:
            status = 200

            def read(_self, n=-1):
                return json.dumps(FakePortal.answer).encode()
        return Reply()

    def close(self):
        pass


INST = {'public_ipaddr': '203.0.113.7', 'jupyter_token': 'tok', 'actual_status': 'running', 'label': 'x',
        'ports': {'5050/tcp': [{'HostPort': '23147'}], '1111/tcp': [{'HostPort': '23100'}]}}


@pytest.mark.parametrize('answer, expected', [
    ([{'targetUrl': 'https://localhost:1111', 'tunnelUrl': 'https://a-b.trycloudflare.com'},
      {'targetUrl': 'https://localhost:5050', 'tunnelUrl': 'https://lds-x.trycloudflare.com'}],
     'https://lds-x.trycloudflare.com'),
    ({'tunnels': [{'target_url': 'https://localhost:5050', 'tunnel_url': 'https://lds-y.trycloudflare.com/'}]},
     'https://lds-y.trycloudflare.com'),
    ({'https://localhost:5050': 'https://lds-z.trycloudflare.com'}, 'https://lds-z.trycloudflare.com'),
    ([{'targetUrl': 'https://localhost:5050', 'tunnelUrl': 'https://evil.example.com'}], None),
    ([{'targetUrl': 'https://localhost:5050', 'tunnelUrl': 'http://lds.trycloudflare.com'}], None),
    ([{'targetUrl': 'https://localhost:5050', 'tunnelUrl': 'https://lds.trycloudflare.com/x?y=1'}], None),
    ([{'targetUrl': 'https://localhost:8188', 'tunnelUrl': 'https://comfy.trycloudflare.com'}], None),
    ({'detail': 'Tunnel config not found'}, None),
])
def test_open_reads_the_portal_tunnel_fresh_and_keeps_the_direct_link(monkeypatch, answer, expected):
    """Finding 00: the portal publishes LDS on a trusted Cloudflare quick tunnel, renamed at each boot."""
    import http.client
    monkeypatch.setattr(http.client, 'HTTPSConnection', FakePortal)
    monkeypatch.setattr(vast, 'pinned_context', lambda pem: None)
    FakePortal.answer = answer
    assert vast.lds_tunnel(INST, 'pem') == expected
    url = vast.open_url(INST, vast.lds_tunnel(INST, 'pem'))
    assert url == (expected or 'https://203.0.113.7:23147') + '/?token=tok'
    assert vast.lds_tunnel(INST, None) is None                # nothing pinned yet: the direct link


def test_a_stop_shows_its_real_price_and_when_destroy_costs_less(fake, client):
    """A rental of 2026-12-22: $0.40 per GB per month on 150 GB, $2 a day stopped where the page said about $1."""
    from app.services.lds_cloud import profile
    client.post('/api/lds-cloud/key', json={'key': 'k-secret'})
    offer = client.get('/api/lds-cloud/offers').get_json()['offers'][0]
    client.post('/api/lds-cloud/rent', json={'offer_id': offer['id'], 'machine_id': offer['machine_id'],
                                             'gpu': offer['gpu'], 'per_hour': offer['per_hour'], 'confirm': True})

    def seen():
        view = client.get('/api/lds-cloud/status').get_json()['machine']
        return view['stopped_per_day'], view['destroy_pays_after']

    assert seen() == (None, None)                                     # vast.ai gave no price: the page says none
    next(iter(fake.instances.values())).update(dph_total=0.497, storage_cost=0.4, disk_space=150.0, inet_down_cost=0.0052)
    current = profile._empty()
    current['setup'] = {'studio_zimage_diffusion_model': {'bytes': 12309866400},
                        'studio_zimage_text_encoder': {'bytes': 8044982048}, 'studio_zimage_vae': {'bytes': 335304388}}
    profile.save(routes._data_dir(), current)
    assert seen() == (2.0, 3)                                         # $0.24 to get them back, $0.083 per hour stopped
    current['setup']['aitoolkit_install'] = {'bytes': None}
    profile.save(routes._data_dir(), current)
    assert seen() == (2.0, 7)                                         # a training also downloads its base model again


def test_the_disk_grows_with_the_profile_and_its_price_counts(fake, client, monkeypatch):
    """Finding 11: 150 GB cannot hold the public plugin set."""
    from app.services.lds_cloud import profile
    small = profile._empty()
    assert profile.totals(small)['disk_gb'] == 150
    big = profile._empty()
    big['setup'] = {f'a{i}': {'action': f'a{i}', 'bytes': 20 * 10 ** 9} for i in range(10)}   # 200 GB of models
    big['plugins'] = {'local.video': {'id': 'local.video'}}                                     # 1 GiB counted
    assert profile.totals(big)['disk_gb'] == 252                                                # 201.07 GB + 50
    big['setup']['huge'] = {'action': 'huge', 'bytes': 300 * 10 ** 9}
    assert profile.totals(big)['disk_gb'] == 400                                                # capped
    assert vast.search_body(251)['disk_space'] == {'gte': 251}
    offered = vast.rank([OFFER], disk_gb=251)[0]
    assert offered['disk_gb'] == 251 and offered['per_hour'] == round(0.43 + 0.1333 * 251 / 720, 3)
    assert vast.rental_body('ldscloud-x', 251)['disk'] == 251


def test_photo_imports_stay_under_the_tunnel_cap_on_a_machine():
    env = [line for line in vast.PROVISION.read_text(encoding='utf-8').splitlines() if line.startswith('environment=PATH=')]
    assert 'LDS_DATASET_IMPORT_MAX_UPLOAD_BYTES="94371840"' in env[0]          # 90 MiB < the ~100 MB cap
