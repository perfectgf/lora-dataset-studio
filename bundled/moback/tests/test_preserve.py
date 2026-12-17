"""Readable local variants stay intact unless the user chooses the dedicated replacement."""
import sys
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / 'backend'), str(ROOT / 'bundled/moback')]

from lds_moback import assets, preserve


@pytest.fixture
def model(tmp_path, monkeypatch):
    folder = tmp_path / 'models' / 'vae'
    folder.mkdir(parents=True)
    file = folder / 'variant.safetensors'
    file.write_bytes(b'old variant')
    body = b'new verified revision'
    monkeypatch.setattr(preserve, 'urlopen', lambda *args, **kw: BytesIO(body))
    monkeypatch.setattr(preserve, 'base_directory', lambda: tmp_path)
    monkeypatch.setattr(preserve.models, 'validate_model_file', lambda *args, **kw: {'ok': True, 'verdict': 'valid'})
    options = dict(log=lambda message: None, resolve=lambda: file,
                   url='https://invalid.example/unused', size=len(body), sha=sha256(body).hexdigest(),
                   verify=lambda: file.read_bytes() == body)
    return SimpleNamespace(file=file, body=body, options=options, backups=tmp_path / 'lds-model-backups')


@pytest.mark.parametrize('fallback', [False, True])
def test_success_keeps_the_local_copy_outside_model_folders(model, fallback, monkeypatch):
    if fallback:
        def no_links(*args):
            raise OSError('File system has no hard links')
        monkeypatch.setattr(preserve.os, 'link', no_links)
    assert preserve.replace(**model.options) == 0
    assert model.file.read_bytes() == model.body
    [backup] = model.backups.glob('*.bak')
    assert backup.read_bytes() == b'old variant'
    assert list(model.file.parent.iterdir()) == [model.file]


@pytest.mark.parametrize('problem', ['digest', 'postcheck', 'relocation', 'changed'])
def test_failure_does_not_destroy_a_local_file(model, monkeypatch, problem):
    if problem == 'digest':
        model.options['sha'] = '0' * 64
    if problem == 'postcheck':
        model.options['verify'] = lambda: False
    if problem == 'relocation':
        paths = iter([model.file.parents[2], model.file.parents[2] / 'changed'])
        monkeypatch.setattr(preserve, 'base_directory', lambda: next(paths))
    if problem == 'changed':
        def download(*args, **kw):
            model.file.write_bytes(b'new user change')
            return BytesIO(model.body)
        monkeypatch.setattr(preserve, 'urlopen', download)
    with pytest.raises(ValueError):
        preserve.replace(**model.options)
    assert model.file.read_bytes() == (b'new user change' if problem == 'changed' else b'old variant')
    assert list(model.file.parent.iterdir()) == [model.file]


def test_external_and_already_present_files_are_left_alone(model, tmp_path):
    external = tmp_path / 'external.safetensors'
    external.write_bytes(b'external')
    with pytest.raises(ValueError):
        preserve.replace(**dict(model.options, resolve=lambda: external))
    model.file.write_bytes(model.body)
    with pytest.raises(ValueError):
        preserve.replace(**model.options)
    assert not model.backups.exists()
    assert external.read_bytes() == b'external'


def test_only_the_conflicting_shard_in_the_requested_set_is_offered(model, tmp_path):
    key, (action, item) = next((name, spec) for name, spec in assets.REPAIRS.items()
                               if spec[0] == 'moback_qwen')
    target = tmp_path / 'models' / Path(*item.dest)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b'different readable variant')
    assert assets._repairs(tmp_path, {'moback_query': 1}, []) == {}
    assert assets._repairs(tmp_path, {action: 1}, []) == {key: item.size}
    assert target.read_bytes() == b'different readable variant'
