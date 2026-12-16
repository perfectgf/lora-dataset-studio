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
        base = 'base.safetensors'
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
            'prompt': 'portrait', 'seed': 73, 'z_model': base, 'cfgs': [4], 'negative': override,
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
            assert sampler['cfg'] == 4
            assert graph[sampler['negative'][0]]['inputs']['text'] == expected
            assert 'portrait' in graph[sampler['positive'][0]]['inputs']['text']
