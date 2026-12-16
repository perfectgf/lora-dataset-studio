"""Verify the text that reaches SDXL's sampler, including replay without the UI."""
import pytest

from app.config import LOCAL_USER
from app.extensions import db
from app.models import LoraTestImage
from app.services import face_dataset_service as fds, lora_test_studio as studio
from app.utils import comfyui
from test_studio_prompt_batch import _neutralise_preflights


@pytest.mark.parametrize('mode,subject,override', [
    ('single', 'human', None),
    ('single', 'human', '  '),
    ('single', 'anime', None),
    ('single', 'anime', '  watermark  '),
    ('compare', 'anime', None),
    ('blend', 'anime', None),
    ('blend', 'anime', 'lettering'),
])
def test_sdxl_negative_reaches_sampler_and_survives_resume(app, monkeypatch, mode, subject, override):
    with app.app_context():
        _neutralise_preflights(monkeypatch, studio)
        monkeypatch.setattr(studio, 'preflight_family', lambda *_a, **_kw: None)
        base = 'waiIllustriousSDXL_v170.safetensors'
        monkeypatch.setattr(comfyui, 'get_checkpoint_models', lambda: [{'name': base}])
        monkeypatch.setattr(studio, 'resolve_checkpoint_ckpt_name', lambda name: name)
        photo = fds.create_dataset(LOCAL_USER, 'First subject', 'subjecta', train_type='sdxl')
        target = fds.create_dataset(LOCAL_USER, 'Second subject', 'subjectb', train_type='sdxl')
        target.subject_type = subject
        db.session.commit()
        a, b = 'sdxl/subjecta.safetensors', 'sdxl/subjectb.safetensors'
        monkeypatch.setattr(studio, 'list_test_checkpoints',
                            lambda ds, family=None: [{'filename': a if ds.id == photo.id else b}])
        monkeypatch.setattr(studio, 'get_sdxl_loras', lambda: [{'filename': a}, {'filename': b}])
        graphs = []
        monkeypatch.setattr(studio.queue_manager, 'add_job',
                            lambda **job: graphs.append(job['workflow_data']))
        preset = studio.load_workflow_local(str(studio.WORKFLOW_HQ_PATH))['4']['inputs']['text']
        default = '' if subject == 'anime' else preset
        caps = studio.studio_payload(LOCAL_USER, target.id, 'sdxl')['generation_capabilities']
        assert caps['negative_prompt'] and caps['negative_prompt_default'] == default
        settings = studio.StudioGenSettings.from_payload({
            'prompt': 'portrait', 'seed': 44, 'z_model': base, 'cfgs': [5], 'steps': [30], 'negative': override,
        })
        if mode == 'single':
            run = studio.create_run(LOCAL_USER, target.id, [b], [0.6], settings)
        else:
            run = studio.create_comparison_run(LOCAL_USER, [
                {'dataset_id': photo.id, 'checkpoint': a},
                {'dataset_id': target.id, 'checkpoint': b},
            ], [0.6], settings, combine=mode == 'blend')
        expected = default if override is None else override.strip()
        count = 2 if mode == 'compare' else 1
        assert run['created'] == len(graphs) == count
        for row in LoraTestImage.query.filter_by(run_id=run['run_id']):
            assert row.negative == expected
            row.status = 'cancelled'
        # A later edit to the subject must never change a saved run.
        target.subject_type = 'human' if subject == 'anime' else 'anime'
        db.session.commit()
        assert studio.resume_run(LOCAL_USER, run_id=run['run_id']) == {'resumed': count}
        assert len(graphs) == 2 * count
        for graph in graphs:
            sampler = graph['5']['inputs']
            assert sampler['cfg'] == 5 and sampler['seed'] == 44
            assert graph[sampler['negative'][0]]['inputs']['text'] == expected
            assert 'portrait' in graph[sampler['positive'][0]]['inputs']['text']
            assert sampler['sampler_name'] == graph['56']['inputs']['sampler_name'] == 'euler_ancestral'
            assert sampler['scheduler'] == graph['57']['inputs']['scheduler'] == 'normal'
            assert sampler['steps'] == graph['57']['inputs']['steps'] == 30
            detail = graph[graph['53']['inputs']['guider'][0]]
            assert detail['class_type'] == 'CFGGuider'
            assert detail['inputs'] == {key: sampler[key] for key in ('model', 'positive', 'negative', 'cfg')}


@pytest.mark.parametrize('name,cfg,sampler,schedule,accelerator', [
    ('checkpoints/Illustrious-XL.safetensors', 4, 'euler_ancestral', 'normal', 0),
    ('waiIllustriousSDXL_v170.safetensors', 1, 'lcm', 'karras', 1),
    ('illustriousSDXL_lightning.safetensors', 3, 'lcm', 'karras', 1),
    ('dmdmopPro_v10.safetensors', 1, 'lcm', 'karras', 1),
    ('bigLove_photo5.safetensors', 4, 'lcm', 'ddim_uniform', 1),
    (r'checkpoints\customIllustriousSDXL.safetensors', 4, 'dpmpp_2m', 'karras', 0),
])
def test_sdxl_two_pass_profiles(app, monkeypatch, name, cfg, sampler, schedule, accelerator):
    with app.app_context():
        monkeypatch.setattr(comfyui, '_load_sampler_params_overrides', lambda: {
            'customIllustriousSDXL.safetensors': {
                'sampler_name': 'dpmpp_2m', 'scheduler': 'karras', 'cfg': 7, 'dmd2_lora_strength': 0,
            },
        })
        monkeypatch.setattr(comfyui, 'get_checkpoint_models', lambda: [{'name': name}])
        monkeypatch.setattr(studio, 'get_sdxl_loras', lambda: [])
        monkeypatch.setattr(studio, 'resolve_checkpoint_ckpt_name', lambda model: model)
        monkeypatch.setattr(studio, '_resolve_lora_abs_path', lambda _path: 'installed')
        graph = studio._build_cell_workflow(
            LOCAL_USER, None, 1, 'portrait', 44, name, set(), train_type='sdxl',
            cfg=cfg, steps=30, steps2=12, negative='lettering',
        )
        first = graph['5']['inputs']
        assert first['sampler_name'] == graph['56']['inputs']['sampler_name'] == sampler
        assert first['scheduler'] == graph['57']['inputs']['scheduler'] == schedule
        assert first['steps'] == 30 and graph['57']['inputs']['steps'] == 12
        assert graph['10']['inputs']['strength_model'] == graph['10']['inputs']['strength_clip'] == accelerator
        guider = graph['58']
        if cfg == 1:
            assert guider['class_type'] == 'BasicGuider'
            assert guider['inputs']['conditioning'] == first['positive']
        else:
            assert guider['class_type'] == 'CFGGuider'
            assert guider['inputs']['cfg'] == first['cfg'] == cfg
            assert graph[guider['inputs']['negative'][0]]['inputs']['text'] == 'lettering'
