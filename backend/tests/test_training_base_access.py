"""Krea access failures are reported before exporting data or archiving a run."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app import capabilities
from app.services import lora_training as lt, training_base_access as access


@pytest.mark.hf_gate
@pytest.mark.parametrize(('variant', 'repo', 'weight', 'status'), [
    ('base', 'krea/Krea-2-Raw', 'raw.safetensors', 401),
    ('turbo', 'krea/Krea-2-Turbo', 'turbo.safetensors', 403),
])
def test_refused_weight_stops_launch_before_archival(tmp_path, monkeypatch, variant, repo, weight, status):
    ds = SimpleNamespace(train_base_model=str(tmp_path / 'old.safetensors'), train_variant='base')
    monkeypatch.setattr(lt, '_lt_refuse_or_resolve',
                        lambda *a: (ds, None, variant, 'krea', None, None, None, None))
    monkeypatch.setattr(lt, '_lt_prepare_job', lambda *a: pytest.fail('must not export or archive'))
    monkeypatch.setattr(lt, 'begin_operation', lambda *a: None)
    monkeypatch.setattr(lt.cfg, 'aitoolkit_path', lambda name: tmp_path)
    monkeypatch.setattr(capabilities, 'cloud_machine', lambda: False)
    monkeypatch.setattr(lt, 'training_subprocess_env', lambda: {
        'HF_HOME': str(tmp_path), 'HF_TOKEN': 'hf_test_only', 'HF_HUB_DISABLE_IMPLICIT_TOKEN': '1',
    })
    head = MagicMock()
    head.return_value.__enter__.return_value.status_code = status
    monkeypatch.setattr(access.requests, 'head', head)
    with pytest.raises(lt.TrainingRefusal) as refused:
        lt.launch_training('local', 1, fresh=True)
    assert head.call_args.args == (f'https://huggingface.co/{repo}/resolve/main/{weight}',)
    assert head.call_args.kwargs['headers']['Authorization'] == 'Bearer hf_test_only'
    assert head.call_args.kwargs['allow_redirects'] is False
    assert refused.value.usage_error_reason == 'training_model_access_denied'
    message = str(refused.value)
    assert f'HTTP {status}' in message and f'https://huggingface.co/{repo}' in message
    assert 'hf_test_only' not in message and 'Settings' in message
    assert ds.train_base_model


def test_offline_cache_custom_and_cloud_do_not_probe(tmp_path, monkeypatch):
    monkeypatch.setattr(access, '_status', lambda *a: pytest.fail('unexpected Hugging Face request'))
    env = {'HF_HOME': str(tmp_path), 'HF_HUB_OFFLINE': '1'}
    access.require_krea_access(lt.FULL_TRANSFORMER_BASE, env=env, toolkit=tmp_path)
    env = {'HF_HOME': str(tmp_path), 'HF_HUB_CACHE': str(tmp_path / 'hub-override')}
    cache = tmp_path / 'hub-override' / 'models--krea--Krea-2-Raw'
    (cache / 'refs').mkdir(parents=True)
    (cache / 'refs' / 'main').write_text('a' * 40)
    snapshot = cache / 'snapshots' / ('a' * 40)
    snapshot.mkdir(parents=True)
    (snapshot / 'raw.safetensors').write_bytes(b'local')
    access.require_krea_access(lt.FULL_TRANSFORMER_BASE, env=env, toolkit=tmp_path)
    lt._check_local_training_access(None, 'krea', 'base', str(tmp_path / 'custom.safetensors'))
    monkeypatch.setattr(capabilities, 'cloud_machine', lambda: True)
    lt._check_local_training_access(None, 'krea', 'base', None)


@pytest.mark.parametrize('status', [302, 404, 503, TimeoutError()])
def test_cli_token_and_uncertain_hub_status_do_not_block(tmp_path, monkeypatch, status):
    token_file = tmp_path / 'token'
    token_file.write_text('hf_cli_test\n')
    env = {'HF_HOME': str(tmp_path / 'other'), 'HF_TOKEN_PATH': str(token_file)}
    seen = []

    def probe(url, token):
        seen.append(token)
        if isinstance(status, Exception):
            raise status
        return status

    monkeypatch.setattr(access, '_status', probe)
    access.require_krea_access(lt.FULL_TRANSFORMER_BASE, env=env, toolkit=tmp_path)
    assert seen == ['hf_cli_test']
