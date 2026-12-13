"""LDS Cloud carries the person's settings and API keys to each machine it prepares (maintainer's
rule of 2026-12-13: no configuration typed again on a rented machine). Never the vast.ai key, never
what describes the computer, and never a value in an answer, a status or a log."""
import json
import logging
import re

import pytest

from app import config as cfg
from app.services.lds_cloud import settings, worker

PERSON = {
    'server': {'host': '0.0.0.0', 'port': 5050, 'access_token': 'srv-token-value'},
    'paths': {'dataset_images_root': 'D:/datasets'},
    'comfyui': {'api_url': 'http://127.0.0.1:8188', 'base_dir': 'C:/ComfyUI', 'models_dir': 'C:/ComfyUI/models',
                'generation_timeout_minutes': 45, 'setup_skipped': True},
    'ollama': {'url': 'http://127.0.0.1:11434', 'vision_model': 'qwen3-vl:8b', 'setup_skipped': True},
    'lmstudio': {'url': 'http://127.0.0.1:1234', 'vision_model': 'local-only'},
    'local_llm': {'provider': 'lmstudio'},
    'aitoolkit': {'dir': 'C:/ai-toolkit', 'python': 'C:/ai-toolkit/venv/python.exe'},
    'bank_semantic': {'python': 'C:/x/python.exe', 'models_root': 'C:/m', 'device': 'cuda',
                      'siglip2_semantic_dup_threshold': 0.93},
    'video_caption': {'model': 'qwen', 'tokenizer_dir': 'C:/tok'},
    'engines': {'default': 'openai', 'chatgpt_auth': 'api'},
    'civitai': {'link_host': 'civitai.red'},
    'canvas': {'external_loras': ['D:/loras']},
    'plugins': {'enabled': {'local.video': True}},
    'updates': {'repo': 'C:/private/repo'},
    'custom_shots': {'my-shot': {'prompt': 'mine'}},
    'krea': {'steps': 12},
}
SECRETS = {'CIVITAI_API_KEY': 'civ-key-value', 'HF_TOKEN': 'hf_tokenvalue', 'OPENAI_API_KEY': 'sk-openai-value',
           'VAST_API_KEY': 'vast-key-value', 'LMSTUDIO_API_KEY': 'lm-token-value', 'GEMINI_API_KEY': ''}
TRAVELS = {'comfyui': {'generation_timeout_minutes': 45}, 'ollama': {'vision_model': 'qwen3-vl:8b'},
           'bank_semantic': {'siglip2_semantic_dup_threshold': 0.93}, 'video_caption': {'model': 'qwen'},
           'engines': {'default': 'openai', 'chatgpt_auth': 'api'}, 'civitai': {'link_host': 'civitai.red'},
           'custom_shots': {'my-shot': {'prompt': 'mine'}}, 'krea': {'steps': 12}}
VALUES = [v for v in SECRETS.values() if v] + ['srv-token-value', 'C:/ComfyUI', 'D:/datasets']


def test_the_persons_choices_and_keys_travel_and_the_computer_stays():
    out = settings.portable(PERSON, SECRETS)
    assert out['secrets'] == {'CIVITAI_API_KEY': 'civ-key-value', 'HF_TOKEN': 'hf_tokenvalue',
                              'OPENAI_API_KEY': 'sk-openai-value'}
    assert out['config'] == TRAVELS
    assert settings.summary(out) == {'settings': 9, 'keys': ['CIVITAI_API_KEY', 'HF_TOKEN', 'OPENAI_API_KEY']}


def test_every_key_and_every_setting_named_like_the_computer_is_decided():
    assert set(settings.COPIED_SECRETS) | settings.LOCAL_SECRETS == set(cfg.SECRET_KEYS)
    assert set(settings.COPIED_SECRETS) == {'GEMINI_API_KEY', 'OPENAI_API_KEY', 'OPENROUTER_API_KEY', 'HF_TOKEN',
                                            'HF_CLOUD_TOKEN', 'REDDIT_CLIENT_ID', 'CIVITAI_API_KEY',
                                            'PEXELS_API_KEY'}
    # A new setting that names a place, an address, a device or a credential must be decided in
    # settings.py. Reviewed choices of the person: a mode, a number of days, the Civitai site.
    reviewed = {('engines', 'chatgpt_auth'), ('cloud', 'host_blacklist_days'), ('civitai', 'link_host')}
    suspicious = re.compile(r'python|dir|root|path|url|host|port|device|token|password|secret|session|cookie|auth')
    undecided = [f'{section}.{key}' for section, node in cfg.DEFAULTS.items() if isinstance(node, dict)
                 for key in node if suspicious.search(key) and (section, key) not in reviewed
                 and not settings.local_setting(section, key)]
    assert undecided == []


@pytest.fixture
def files(tmp_path, monkeypatch):
    config_path, env_path = tmp_path / 'config.json', tmp_path / '.env'
    monkeypatch.setattr(cfg, '_config_path', lambda: config_path)
    monkeypatch.setattr(cfg, 'ENV_PATH', env_path)
    cfg.load_config(force=True)
    yield config_path, env_path
    cfg.load_config(force=True)


def test_the_machine_saves_them_filtered_again_and_answers_no_value(files, client, monkeypatch):
    config_path, env_path = files
    config_path.write_text(json.dumps({'comfyui': {'base_dir': '/workspace/ComfyUI'}}), encoding='utf-8')
    cfg.load_config(force=True)
    monkeypatch.delenv('LDS_CLOUD_MACHINE', raising=False)
    assert client.post('/api/cloud-machine/settings', json={'config': PERSON, 'secrets': SECRETS}).status_code == 404
    monkeypatch.setenv('LDS_CLOUD_MACHINE', '1')
    answer = client.post('/api/cloud-machine/settings', json={'config': PERSON, 'secrets': SECRETS})
    assert answer.status_code == 200
    assert answer.get_json() == {'ok': True, 'settings': 9, 'keys': ['CIVITAI_API_KEY', 'HF_TOKEN', 'OPENAI_API_KEY']}
    assert not [v for v in VALUES if v in answer.get_data(as_text=True)]
    saved = json.loads(config_path.read_text(encoding='utf-8'))
    assert saved['comfyui'] == {'base_dir': '/workspace/ComfyUI', 'generation_timeout_minutes': 45}  # its own path kept
    assert saved['krea']['steps'] == 12 and saved['civitai']['link_host'] == 'civitai.red'
    assert 'server' not in saved and 'aitoolkit' not in saved and 'updates' not in saved
    assert cfg.secret('CIVITAI_API_KEY') == 'civ-key-value' and cfg.secret('HF_TOKEN') == 'hf_tokenvalue'
    assert cfg.secret('VAST_API_KEY') is None and cfg.secret('LMSTUDIO_API_KEY') is None
    refused = client.post('/api/cloud-machine/settings', json={'secrets': {'CIVITAI_API_KEY': 'bad\nVAST_API_KEY=x'}})
    assert refused.status_code == 400 and 'bad' not in refused.get_data(as_text=True)


class Link:
    def __init__(self, status=200, answer=None):
        self.calls, self.status, self.answer = [], status, answer

    def post_json(self, path, body=None, timeout=None):
        self.calls.append((path, body))
        return self.status, self.answer if self.answer is not None else {'ok': True}


def test_the_step_sends_them_in_one_body_and_keeps_only_names(files, monkeypatch, caplog):
    config_path, _env = files
    config_path.write_text(json.dumps(PERSON), encoding='utf-8')
    monkeypatch.setattr(cfg, 'secret', lambda name: SECRETS.get(name))
    caplog.set_level(logging.DEBUG)
    link = Link()
    worker.reset('prepare')
    worker._settings(link)
    assert link.calls == [('/api/cloud-machine/settings', {'config': TRAVELS, 'secrets': {
        'CIVITAI_API_KEY': 'civ-key-value', 'HF_TOKEN': 'hf_tokenvalue', 'OPENAI_API_KEY': 'sk-openai-value'}})]
    state = json.dumps(worker.status()['prepare'])
    assert '"keys": ["CIVITAI_API_KEY", "HF_TOKEN", "OPENAI_API_KEY"]' in state
    failing = Link(400, {'ok': False, 'error': 'A key the computer sent was refused.'})
    with pytest.raises(worker.StepError) as exc:
        worker._settings(failing)
    shown = str(exc.value) + state + caplog.text
    assert not [v for v in VALUES if v in shown]
