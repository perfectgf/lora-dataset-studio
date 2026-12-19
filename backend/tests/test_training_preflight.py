"""Training preflight guard-rails: per-family image floors, composition balance,
caption quality, identity leaks, untriaged images, VRAM — blockers vs warnings."""
import pytest

from app.config import LOCAL_USER


@pytest.fixture(autouse=True)
def _rembg_installed(monkeypatch):
    """Person masking is ON by default, so the `person_mask` row now depends on
    whether rembg is installed ON THIS MACHINE. Pin it available so these tests
    describe the dataset, not the box they run on (test_masked_dataset_setting.py
    owns the missing-rembg case)."""
    from app.services import person_mask
    monkeypatch.setattr(person_mask, 'is_available', lambda: True)


def _mk(app, n_keep=0, framing='face', caption='a nice varied caption with many words',
        train_type='zimage', fidelity=None, extra_rows=()):
    from app.services import face_dataset_service as svc
    from app.models import FaceDatasetImage
    ds = svc.create_dataset(LOCAL_USER, 'Pf', 'pf_trig', train_type=train_type,
                            fidelity=fidelity)
    for i in range(n_keep):
        svc.db.session.add(FaceDatasetImage(
            dataset_id=ds.id, filename=f'k{i}.webp', status='keep', framing=framing,
            caption=f'{caption} #{i}'))
    for row in extra_rows:
        svc.db.session.add(FaceDatasetImage(dataset_id=ds.id, **row))
    svc.db.session.commit()
    return ds


def test_preflight_blocks_below_family_floor(app):
    from app.services import lora_training as lt
    with app.app_context():
        ds = _mk(app, n_keep=8)                       # zimage floor = 12
        r = lt.training_preflight(LOCAL_USER, ds.id)
    assert any('hard minimum' in b and '12' in b for b in r['blockers'])
    assert r['kept'] == 8 and r['floor'] == 12


def test_preflight_family_floors_differ(app):
    from app.services import lora_training as lt
    with app.app_context():
        ds = _mk(app, n_keep=15, train_type='sdxl')   # sdxl floor = 20
        r = lt.training_preflight(LOCAL_USER, ds.id)
        assert any('hard minimum' in b and '20' in b for b in r['blockers'])
        # same count on zimage -> no blocker, just the "recommended" warning
        r2 = lt.training_preflight(LOCAL_USER, ds.id, train_type='zimage')
    assert not r2['blockers']
    assert any('recommended' in w for w in r2['warnings'])


def test_preflight_warns_all_faces_and_body_fidelity(app):
    from app.services import lora_training as lt
    with app.app_context():
        ds = _mk(app, n_keep=20, framing='face', fidelity='body')
        r = lt.training_preflight(LOCAL_USER, ds.id)
    assert any('face shot' in w for w in r['warnings'])
    assert any('body fidelity is ON' in w for w in r['warnings'])


def test_preflight_warns_identical_and_leaking_captions(app):
    from app.services import face_dataset_service as svc
    from app.services import lora_training as lt
    from app.models import FaceDatasetImage
    with app.app_context():
        ds = _mk(app, n_keep=0)
        for i in range(20):
            svc.db.session.add(FaceDatasetImage(
                dataset_id=ds.id, filename=f'c{i}.webp', status='keep', framing='body',
                caption='her long blonde hair falls over the shoulders'))   # identical + hair leak
        svc.db.session.commit()
        r = lt.training_preflight(LOCAL_USER, ds.id)
    assert any('identical' in w for w in r['warnings'])
    assert any('describe the identity' in w for w in r['warnings'])
    # « which ones » : every one of the 20 hair-leak captions is listed, with the
    # shape the UI needs to render a thumbnail + editable caption.
    assert len(r['leak_images']) == 20
    li = r['leak_images'][0]
    assert set(li) == {'id', 'filename', 'caption'} and 'hair' in li['caption']


def test_preflight_concept_skips_identity_leak(app):
    """Concept captions deliberately DESCRIBE identity because the concept, not the
    face, binds to the trigger. Skip identity-leak checks entirely so valid
    hair/face captions do not trigger false warnings on every concept run."""
    from app.services import face_dataset_service as svc
    from app.services import lora_training as lt
    from app.models import FaceDatasetImage
    with app.app_context():
        c = svc.create_dataset(LOCAL_USER, 'C', 'c_trig', kind='concept',
                               concept_desc='a candid mirror selfie')
        for i in range(20):
            svc.db.session.add(FaceDatasetImage(       # SAME hair "leak" as the character test
                dataset_id=c.id, filename=f'c{i}.webp', status='keep', framing='body',
                caption=f'her long blonde hair falls over the shoulders #{i}'))
        svc.db.session.commit()
        r = lt.training_preflight(LOCAL_USER, c.id)
    assert r['leak_images'] == []                                        # no drill-down list
    assert not any('describe the identity' in w for w in r['warnings'])  # no false warning


def test_preflight_concept_skips_composition_balance(app):
    """The face/bust/body/back balance is a CHARACTER heuristic (render a face at every
    distance). A concept LoRA learns on whatever framings it has — and its images are often
    left unclassified (framing=None) — so the composition dimension is skipped for concept,
    else it trips a false 'every kept image is a face shot' before every training run."""
    from app.services import face_dataset_service as svc
    from app.services import lora_training as lt
    from app.models import FaceDatasetImage
    with app.app_context():
        # character, all face shots -> composition WARNS (baseline sanity)
        char = _mk(app, n_keep=20, framing='face')
        rc = lt.training_preflight(LOCAL_USER, char.id)
        assert any('face shot' in w for w in rc['warnings'])
        # concept, SAME all-face framing -> no composition warning / check row
        con = svc.create_dataset(LOCAL_USER, 'C2', 'c2_trig', kind='concept',
                                 concept_desc='a candid mirror selfie')
        for i in range(20):
            svc.db.session.add(FaceDatasetImage(
                dataset_id=con.id, filename=f'x{i}.webp', status='keep', framing='face',
                caption=f'a full-body scene described with a fair number of words #{i}'))
        svc.db.session.commit()
        r = lt.training_preflight(LOCAL_USER, con.id)
    assert not any('face shot' in w for w in r['warnings'])
    assert not any(c.get('id') == 'composition' for c in r['checks'])


def _grad_png(path, reverse=False):
    """64px horizontal grayscale gradient — a stable, non-uniform dHash. reverse
    flips it so its dHash is the bitwise opposite (max hamming distance)."""
    from PIL import Image
    w = h = 64
    img = Image.new('RGB', (w, h))
    px = img.load()
    for y in range(h):
        for x in range(w):
            t = (w - 1 - x) if reverse else x
            v = int(255 * t / (w - 1))
            px[x, y] = (v, v, v)
    img.save(path)


def test_preflight_lists_near_duplicate_pairs(app):
    """dup_pairs names the two offending images per near-duplicate pair (dHash),
    so the UI can show the pair and let one be rejected. Two identical gradients
    form one pair; a reversed gradient is far enough to stay out of it."""
    import os
    from app.services import face_dataset_service as svc
    from app.services import lora_training as lt
    from app.models import FaceDatasetImage
    with app.app_context():
        ds = _mk(app, n_keep=0)
        d = svc._dataset_dir(ds.id)
        os.makedirs(d, exist_ok=True)
        spec = [('dupA.png', False), ('dupB.png', False), ('other.png', True)]
        for fn, rev in spec:
            _grad_png(os.path.join(d, fn), reverse=rev)
            svc.db.session.add(FaceDatasetImage(
                dataset_id=ds.id, filename=fn, status='keep', framing='body',
                caption='a distinct descriptive caption with a fair number of words'))
        svc.db.session.commit()
        r = lt.training_preflight(LOCAL_USER, ds.id)
    assert len(r['dup_pairs']) == 1
    pair = r['dup_pairs'][0]
    assert {pair['a']['filename'], pair['b']['filename']} == {'dupA.png', 'dupB.png'}
    assert 'other.png' not in (pair['a']['filename'], pair['b']['filename'])
    assert any('near-duplicate' in w for w in r['warnings'])


def test_similar_images_review_includes_undecided_without_changing_training(app, client):
    """Scan only reviewable files in the filtered grid. Rejection is explicit."""
    from pathlib import Path
    from app.models import FaceDatasetImage
    from app.services import face_dataset_service as svc
    from app.services import lora_training as lt

    with app.app_context():
        dataset_id = _mk(app).id
        folder = Path(svc._dataset_dir(dataset_id))
        images = []
        for name, status in [('first', 'pending'), ('second', 'pending'), ('kept', 'keep'),
                             ('other', 'keep'), ('excluded', 'keep'), ('rejected', 'reject'),
                             ('failed', 'failed'), ('rescue', 'pending'), ('broken', 'pending'),
                             ('queued', 'pending')]:
            filename = f'{name}.png' if name != 'queued' else None
            if name == 'broken':
                (folder / filename).write_bytes(b'unreadable')
            elif filename:
                _grad_png(folder / filename, reverse=name == 'other')
            images.append(FaceDatasetImage(
                dataset_id=dataset_id, filename=filename, status=status,
                derivation_kind=svc.KLEIN_SMALL_IMAGE if name == 'rescue' else None))
        svc.db.session.add_all(images)
        svc.db.session.commit()
        ids = [row.id for row in images if row.filename != 'excluded.png']
        training = lt.training_preflight(LOCAL_USER, dataset_id)
        assert len(training['dup_pairs']) == 1
        assert {it['filename'] for it in training['dup_pairs'][0].values()} == {'kept.png', 'excluded.png'}
        first = svc.near_duplicate_report(images[:3], max_pairs=2)
        assert first['next_after'] == [ids[0], ids[2]]
        # Reject the first image between pages. The remaining pair must not be skipped.
        more = svc.near_duplicate_report(images[1:3], max_pairs=2, after=tuple(first['next_after']))
        assert more['next_after'] is None and len(more['dup_pairs']) == 1

    url = f'/api/dataset/{dataset_id}/similar-images'
    assert client.post(url, json={'ids': ids, 'after': [1]}).status_code == 400
    assert len(client.post(url, json={'ids': ids[:2]}).json['dup_pairs']) == 1
    result = client.post(url, json={'ids': ids}).json
    assert result['checked'] == 4 and result['skipped'] == 1
    assert len(result['dup_pairs']) == 3
    assert {it['id'] for pair in result['dup_pairs'] for it in pair.values()} == set(ids[:3])
    with app.app_context():
        assert svc.db.session.get(FaceDatasetImage, ids[0]).status == 'pending'
    assert client.post(f'/api/dataset/image/{ids[0]}/status', json={'status': 'reject'}).json['ok']
    remaining = client.post(url, json={'ids': ids, 'after': first['next_after']}).json
    assert remaining['dup_pairs'] == more['dup_pairs']
    assert (folder / 'first.png').exists()


def test_preflight_warns_untriaged_and_short_captions(app):
    from app.services import lora_training as lt
    with app.app_context():
        ds = _mk(app, n_keep=14, framing='body', caption='short words only',   # 3+1 mots
                 extra_rows=[{'filename': f'p{i}.webp', 'status': 'pending', 'framing': 'face'}
                             for i in range(3)])
        r = lt.training_preflight(LOCAL_USER, ds.id)
    assert any('await triage' in w and '3' in w for w in r['warnings'])
    assert any('very short' in w for w in r['warnings'])


def test_preflight_vram_warning_krea_only_when_known(app, monkeypatch):
    from app.services import lora_training as lt
    from app import capabilities
    with app.app_context():
        ds = _mk(app, n_keep=16, framing='body', train_type='krea')
        monkeypatch.setattr(capabilities, 'gpu_vram_gb', lambda: 16.0)
        r = lt.training_preflight(LOCAL_USER, ds.id)
        assert any('VRAM' in w for w in r['warnings'])
        monkeypatch.setattr(capabilities, 'gpu_vram_gb', lambda: None)   # unknown GPU
        r2 = lt.training_preflight(LOCAL_USER, ds.id)
        assert not any('VRAM' in w for w in r2['warnings'])


def test_preflight_clean_dataset_no_findings(app, monkeypatch):
    from app.services import lora_training as lt
    from app import capabilities
    with app.app_context():
        monkeypatch.setattr(capabilities, 'gpu_vram_gb', lambda: None)
        ds = _mk(app, n_keep=12, framing='body',
                 caption='full body shot of the subject walking through a sunny park wearing jeans')
        # 12 kept zimage -> no blocker; add faces? all-body doesn't trigger the
        # all-face warning; captions long + unique; no pending rows.
        r = lt.training_preflight(LOCAL_USER, ds.id)
    assert r['blockers'] == []
    assert [w for w in r['warnings'] if 'recommended' not in w] == []


def test_preflight_checks_and_verdict_mirror_findings(app, monkeypatch):
    """checks/verdict preparation indicators reflect blockers/warnings from the same
    pass: failure=blocked, warning-only=warnings, otherwise ready. Failed rows
    include gf-* section targets for navigation."""
    from app.services import lora_training as lt
    from app import capabilities
    with app.app_context():
        monkeypatch.setattr(capabilities, 'gpu_vram_gb', lambda: None)
        # 🔴 blocked : sous le plancher famille
        r = lt.training_preflight(LOCAL_USER, _mk(app, n_keep=8).id)
        assert r['verdict'] == 'blocked'
        img = next(c for c in r['checks'] if c['id'] == 'images')
        assert img['status'] == 'fail' and img['target'] == 'gf-generate'
        # Warnings: above the hard minimum but below the recommendation, without
        # failures.
        r2 = lt.training_preflight(LOCAL_USER, _mk(app, n_keep=15, framing='body').id)
        assert r2['verdict'] == 'warnings'
        assert not any(c['status'] == 'fail' for c in r2['checks'])
        # Ready: a clean dataset meeting recommendations, with body coverage and varied
        # captions.
        ds3 = _mk(app, n_keep=20, framing='body',
                  caption='full body shot of the subject walking through a sunny park wearing jeans')
        r3 = lt.training_preflight(LOCAL_USER, ds3.id)
        assert r3['verdict'] == 'ready'
        assert all(c['status'] == 'ok' for c in r3['checks'])


def test_preflight_uncaptioned_kept_is_warning_not_blocker(app, monkeypatch):
    """A kept image without a caption produces a warning. Launch asks for
    train-anyway confirmation (UNCAPTIONED: in assert_trainable) instead of
    blocking experiments without captions."""
    from app.services import lora_training as lt
    from app import capabilities
    with app.app_context():
        monkeypatch.setattr(capabilities, 'gpu_vram_gb', lambda: None)
        ds = _mk(app, n_keep=13, framing='body',
                 extra_rows=[{'filename': 'nocap.webp', 'status': 'keep', 'framing': 'body'}])
        r = lt.training_preflight(LOCAL_USER, ds.id)
    cap = next(c for c in r['checks'] if c['id'] == 'captioned')
    assert cap['status'] == 'warn' and cap['target'] == 'gf-images' and '1/14' in cap['detail']
    assert r['verdict'] == 'warnings'
    assert r['blockers'] == []
    assert any('no caption' in w for w in r['warnings'])


def test_assert_trainable_uncaptioned_is_confirmable(app):
    """The missing-caption refusal carries UNCAPTIONED: for frontend confirmation;
    allow_uncaptioned=True overrides it."""
    import pytest
    from app.services import lora_training as lt
    with app.app_context():
        ds = _mk(app, n_keep=13, framing='body',
                 extra_rows=[{'filename': 'nocap.webp', 'status': 'keep', 'framing': 'body'}])
        with pytest.raises(ValueError, match='^UNCAPTIONED:'):
            lt.assert_trainable(ds.id)
        lt.assert_trainable(ds.id, allow_uncaptioned=True)   # confirm → passe


# --- « Continue anyway » : classement blockers contournables vs physiques -------

def test_preflight_marks_image_floor_bypassable_and_offers_override(app, monkeypatch):
    """Few-but-nonzero images = a QUALITY guard-rail: the images fail is bypassable,
    can_override is True and an honest override_hint is provided for the checkbox."""
    from app.services import lora_training as lt
    from app import capabilities
    with app.app_context():
        monkeypatch.setattr(capabilities, 'gpu_vram_gb', lambda: None)
        r = lt.training_preflight(LOCAL_USER, _mk(app, n_keep=7, framing='body').id)
    img = next(c for c in r['checks'] if c['id'] == 'images')
    assert img['status'] == 'fail' and img['bypassable'] is True
    assert r['can_override'] is True
    assert r['override_hint'] and '12' in r['override_hint']   # names the family floor


def test_preflight_zero_images_is_physical_no_override(app, monkeypatch):
    """0 kept images = a physical impossibility: the images fail is NOT bypassable
    and the override is withdrawn (can_override False) — the checkbox never shows."""
    from app.services import lora_training as lt
    from app import capabilities
    with app.app_context():
        monkeypatch.setattr(capabilities, 'gpu_vram_gb', lambda: None)
        r = lt.training_preflight(LOCAL_USER, _mk(app, n_keep=0).id)
    img = next(c for c in r['checks'] if c['id'] == 'images')
    assert img['status'] == 'fail' and img['bypassable'] is False
    assert r['can_override'] is False and r['override_hint'] == ''


def test_preflight_slider_missing_prompt_is_physical_no_override(app, monkeypatch):
    """Slider with enough substrate but a missing prompt = physical impossibility:
    the slider_prompts fail is non-bypassable and can_override stays False."""
    from app.services import face_dataset_service as svc
    from app.services import lora_training as lt
    from app.models import FaceDatasetImage
    from app import capabilities
    with app.app_context():
        monkeypatch.setattr(capabilities, 'gpu_vram_gb', lambda: None)
        ds = svc.create_dataset(LOCAL_USER, 'Sl', 'sl_trig')
        for i in range(8):                       # slider substrate floor = 4
            svc.db.session.add(FaceDatasetImage(dataset_id=ds.id, filename=f'k{i}.webp',
                                                status='keep', framing='body'))
        svc.db.session.commit()
        lt.update_slider_settings(LOCAL_USER, ds.id,
                                  {'enabled': True, 'positive': 'smiling', 'negative': ''})
        r = lt.training_preflight(LOCAL_USER, ds.id)
    sp = next(c for c in r['checks'] if c['id'] == 'slider_prompts')
    assert sp['status'] == 'fail' and sp['bypassable'] is False
    assert r['can_override'] is False


def test_assert_trainable_image_floor_is_confirmable(app):
    """Below the family floor (but ≥1 kept) raises the NOT_READY: marker; the
    explicit « Continue anyway » ack (allow_not_ready=True) lifts it and trains."""
    import pytest
    from app.services import lora_training as lt
    with app.app_context():
        ds = _mk(app, n_keep=7, framing='body')          # zimage floor = 12
        with pytest.raises(ValueError, match='^NOT_READY:'):
            lt.assert_trainable(ds.id)
        lt.assert_trainable(ds.id, allow_not_ready=True)  # ack → passes


def test_assert_trainable_zero_images_never_confirmable(app):
    """0 kept images is a physical impossibility: refused even WITH the ack — the
    checkbox does not (and must not) cover an empty dataset."""
    import pytest
    from app.services import lora_training as lt
    with app.app_context():
        ds = _mk(app, n_keep=0)
        with pytest.raises(ValueError, match='no kept images'):
            lt.assert_trainable(ds.id)
        with pytest.raises(ValueError, match='no kept images'):
            lt.assert_trainable(ds.id, allow_not_ready=True)   # still refused


def test_assert_trainable_slider_floor_confirmable_prompts_never(app):
    """Slider: a thin substrate is confirmable (allow_not_ready), but a missing
    prompt pair is a physical impossibility the ack never lifts."""
    import pytest
    from app.services import face_dataset_service as svc
    from app.services import lora_training as lt
    from app.models import FaceDatasetImage
    with app.app_context():
        # 3 kept (below the substrate floor of 4), full prompt pair → confirmable.
        ds = svc.create_dataset(LOCAL_USER, 'SlA', 'sla_trig')
        for i in range(3):
            svc.db.session.add(FaceDatasetImage(dataset_id=ds.id, filename=f'k{i}.webp',
                                                status='keep', framing='body'))
        svc.db.session.commit()
        lt.update_slider_settings(LOCAL_USER, ds.id,
                                  {'enabled': True, 'positive': 'a', 'negative': 'b'})
        with pytest.raises(ValueError, match='denoising substrate'):
            lt.assert_trainable(ds.id)
        lt.assert_trainable(ds.id, allow_not_ready=True)      # ack → passes
        # enough substrate but a missing prompt → refused EVEN with the ack.
        ds2 = svc.create_dataset(LOCAL_USER, 'SlB', 'slb_trig')
        for i in range(8):
            svc.db.session.add(FaceDatasetImage(dataset_id=ds2.id, filename=f'k{i}.webp',
                                                status='keep', framing='body'))
        svc.db.session.commit()
        lt.update_slider_settings(LOCAL_USER, ds2.id,
                                  {'enabled': True, 'positive': 'a', 'negative': ''})
        with pytest.raises(ValueError, match='positive and a negative prompt'):
            lt.assert_trainable(ds2.id, allow_not_ready=True)


def test_preflight_route(client, app, monkeypatch):
    from app import capabilities
    monkeypatch.setattr(capabilities, 'gpu_vram_gb', lambda: None)
    with app.app_context():
        from app import config as cfg
    # configure a fake ai-toolkit so the gate opens
    import pathlib, tempfile
    tmp = pathlib.Path(tempfile.mkdtemp())
    (tmp / 'venv' / 'Scripts').mkdir(parents=True)
    (tmp / 'venv' / 'Scripts' / 'python.exe').touch()
    (tmp / 'run.py').touch()
    with app.app_context():
        from app import config as cfg
        cfg.save_config({'aitoolkit': {'dir': str(tmp)}})
        ds = _mk(app, n_keep=5)
        ds_id = ds.id
    r = client.get(f'/api/dataset/{ds_id}/train/preflight')
    assert r.status_code == 200
    body = r.get_json()
    assert body['ok'] is True and body['blockers']
    assert client.get('/api/dataset/999999/train/preflight').status_code == 404


# --- Launch refusals named BEFORE Train, each with its closed statistics cause ---

def test_caption_form_mismatch_is_named_before_launch_and_classified(app, monkeypatch):
    """The SDXL refusal a user could only meet after clicking Train (prose captions
    on a booru family) is a preflight warning first, pointing at the captions, and
    the launch refusal it predicts carries its own statistics cause."""
    import pytest
    from app import capabilities
    from app.operation_errors import TrainingRefusal
    from app.services import lora_training as lt
    from app.usage_statistics import error_categories
    with app.app_context():
        monkeypatch.setattr(capabilities, 'gpu_vram_gb', lambda: None)
        ds = _mk(app, n_keep=20, framing='body', train_type='sdxl',
                 caption='full body shot of the subject walking through a sunny park wearing jeans')
        r = lt.training_preflight(LOCAL_USER, ds.id)
        row = next(c for c in r['checks'] if c['id'] == 'caption_form')
        assert row['status'] == 'warn' and row['target'] == 'gf-captions'
        assert 'PROSE captions' in row['detail'] and not r['blockers']
        assert any(w.startswith('Caption style:') for w in r['warnings'])
        with pytest.raises(TrainingRefusal, match='^MISMATCH_CAPTION: ') as refused:
            lt.assert_trainable(ds.id)
        assert error_categories(refused.value) == ('invalid_input', 'training_caption_form')
        lt.assert_trainable(ds.id, allow_caption_mismatch=True)
        # The same captions on a prose family: nothing to say, nothing refused.
        r2 = lt.training_preflight(LOCAL_USER, ds.id, train_type='zimage')
        assert not any(c['id'] == 'caption_form' for c in r2['checks'])


def test_preflight_blocks_what_the_local_launch_would_refuse(app, monkeypatch, tmp_path):
    """Low disk space and a trainer without the family's architecture are refused
    by the launch; the local preflight now blocks on them before the click, and
    a cloud run (another machine) is not told about this one."""
    from app import capabilities
    from app.services import lora_training as lt
    with app.app_context():
        monkeypatch.setattr(capabilities, 'gpu_vram_gb', lambda: None)
        monkeypatch.setattr(lt, 'is_installed', lambda: True)
        monkeypatch.setattr(lt, '_output_dir', lambda: tmp_path)
        monkeypatch.setattr(lt, 'free_disk_gb', lambda _path: 3.0)
        monkeypatch.setattr(lt, '_aitoolkit_supports_flux2klein', lambda: False)
        ds = _mk(app, n_keep=20, framing='body', train_type='flux2klein',
                 caption='full body shot of the subject walking through a sunny park wearing jeans')
        local = lt.training_preflight(LOCAL_USER, ds.id)
        cloud = lt.training_preflight(LOCAL_USER, ds.id, lane='cloud')
    fails = {c['id']: c for c in local['checks'] if c['status'] == 'fail'}
    assert set(fails) >= {'disk_space', 'aitoolkit_arch'}
    assert fails['disk_space']['bypassable'] is False and local['can_override'] is False
    assert any('not enough disk space' in b for b in local['blockers'])
    assert any('flux2_klein arch missing' in b for b in local['blockers'])
    assert local['verdict'] == 'blocked'
    assert not cloud['blockers']
    assert not any(c['id'] in {'disk_space', 'aitoolkit_arch'} for c in cloud['checks'])


def test_automagic3_without_support_blocks_instead_of_asking_start_anyway(app, monkeypatch):
    """The launch refuses Automagic3 on a checkout without it; a warning only
    opened "Start anyway" for a refusal that was certain."""
    from app import capabilities
    from app.services import lora_training as lt
    with app.app_context():
        monkeypatch.setattr(capabilities, 'gpu_vram_gb', lambda: None)
        monkeypatch.setattr(lt, '_optimizer_eff', lambda _ds: 'automagic3')
        monkeypatch.setattr(lt, '_aitoolkit_supports_automagic3', lambda: False)
        ds = _mk(app, n_keep=20, framing='body',
                 caption='full body shot of the subject walking through a sunny park wearing jeans')
        r = lt.training_preflight(LOCAL_USER, ds.id)
    assert any('Automagic3' in b for b in r['blockers'])
