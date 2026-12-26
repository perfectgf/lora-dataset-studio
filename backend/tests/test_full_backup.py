"""'Back up everything' — the master archive that bundles every dataset's
portable backup plus a secrets-free config, and the restore that rebuilds them."""
import io
import json
import os
import shutil
import time
import zipfile

import pytest
from PIL import Image


def _png(color=(200, 40, 40)):
    buf = io.BytesIO()
    Image.new('RGB', (48, 48), color).save(buf, 'PNG')
    return buf.getvalue()


def _dataset_with_image(svc, user, name, trigger, *, caption='a portrait',
                        filename='img1.png'):
    """A dataset with one real on-disk image row — so a restore can be proven to
    carry pixels, not just metadata."""
    from app.models import FaceDatasetImage
    ds = svc.create_dataset(user, name, trigger)
    d = svc._dataset_dir(ds.id)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, filename), 'wb') as fh:
        fh.write(_png())
    svc.db.session.add(FaceDatasetImage(dataset_id=ds.id, filename=filename,
                                        status='keep', framing='face', caption=caption))
    svc.db.session.commit()
    return ds


def _all_plaintext(archive_bytes):
    """Every entry's DECOMPRESSED bytes, descending into nested .zip entries —
    so a secret-scan can't be fooled by deflate compression."""
    out = []
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            data = z.read(info)
            out.append(data)
            if info.filename.endswith('.zip'):
                out.extend(_all_plaintext(data))
    return out


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------

def test_full_backup_bundles_every_dataset_and_config(app, tmp_path):
    import json
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb

    with app.app_context():
        _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        _dataset_with_image(svc, LOCAL_USER, 'Bob', 'bob')
        _dataset_with_image(svc, LOCAL_USER, 'Carol', 'carol')

        out = str(tmp_path / 'master.zip')
        result = fb.build_full_backup(LOCAL_USER, out)

    assert result['ok'] and result['datasets_total'] == 3
    assert result['datasets_backed_up'] == 3 and result['skipped'] == []
    assert os.path.getsize(out) == result['size_bytes']

    with zipfile.ZipFile(out) as z:
        names = set(z.namelist())
        assert 'manifest.json' in names and 'config.json' in names
        entries = [n for n in names if n.startswith('datasets/') and n.endswith('.zip')]
        assert len(entries) == 3
        manifest = json.loads(z.read('manifest.json'))
        assert manifest['format'] == fb.FULL_BACKUP_FORMAT
        assert manifest['version'] == fb.FULL_BACKUP_VERSION
        assert {d['name'] for d in manifest['datasets']} == {'Alice', 'Bob', 'Carol'}
        assert all(d['images'] == 1 for d in manifest['datasets'])
        # Each embedded entry is itself a valid single-dataset backup.
        for entry in entries:
            inner = zipfile.ZipFile(io.BytesIO(z.read(entry)))
            assert 'manifest.json' in inner.namelist()


def test_full_backup_never_contains_secrets(app, tmp_path, monkeypatch):
    """The archive must not carry any API key / token — proven by scanning every
    decompressed byte, including nested per-dataset archives."""
    import json
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb
    from app import config as cfg

    api_secret = 'sk-LEAKCANARY-0123456789'
    lan_secret = 'LANTOKEN-CANARY-abcdef'
    monkeypatch.setenv('OPENAI_API_KEY', api_secret)
    cfg.set_secrets({'HF_TOKEN': 'hf_CANARY_zzz'})

    with app.app_context():
        cfg.save_config({'server': {'access_token': lan_secret, 'require_token': True}})
        _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        out = str(tmp_path / 'master.zip')
        fb.build_full_backup(LOCAL_USER, out)

    raw = open(out, 'rb').read()
    for chunk in _all_plaintext(raw):
        assert api_secret.encode() not in chunk
        assert lan_secret.encode() not in chunk
        assert b'hf_CANARY_zzz' not in chunk
        assert b'OPENAI_API_KEY' not in chunk

    with zipfile.ZipFile(out) as z:
        conf = json.loads(z.read('config.json'))
    # Config IS included (engines/training/etc.) but the LAN token is blanked.
    assert conf['server']['access_token'] == ''
    assert conf['server']['require_token'] is True
    assert 'engines' in conf and 'training' in conf


def test_build_skips_unreadable_dataset_without_aborting(app, tmp_path, monkeypatch):
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb

    with app.app_context():
        _dataset_with_image(svc, LOCAL_USER, 'Good', 'good')
        bad = _dataset_with_image(svc, LOCAL_USER, 'Bad', 'bad')

        real = svc.write_backup_zip

        def flaky(user, dataset_id, output):
            if dataset_id == bad.id:
                raise RuntimeError('C:/Users/somebody/locked.webp is busy')
            return real(user, dataset_id, output)

        monkeypatch.setattr(svc, 'write_backup_zip', flaky)
        out = str(tmp_path / 'master.zip')
        result = fb.build_full_backup(LOCAL_USER, out)

    assert result['datasets_total'] == 2 and result['datasets_backed_up'] == 1
    assert len(result['skipped']) == 1
    skipped = result['skipped'][0]
    assert skipped['name'] == 'Bad'
    # The surfaced reason stays paste-safe (no home path leaks through).
    assert 'C:/Users/somebody' not in skipped['reason']


def test_disk_space_precheck_blocks_build(app, tmp_path, monkeypatch):
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb

    with app.app_context():
        _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        monkeypatch.setattr(fb, '_DISK_SAFETY_BYTES', 10 ** 18)  # more than any real disk
        with pytest.raises(fb.DiskSpaceError):
            fb.build_full_backup(LOCAL_USER, str(tmp_path / 'master.zip'))
        # With the check waived the same build succeeds.
        result = fb.build_full_backup(LOCAL_USER, str(tmp_path / 'ok.zip'),
                                      check_disk=False)
        assert result['ok']


# ---------------------------------------------------------------------------
# Restore
# ---------------------------------------------------------------------------

def test_restore_rebuilds_datasets_on_clean_db(app, tmp_path):
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb
    from app.models import FaceDatasetImage

    with app.app_context():
        _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice', caption='alice smiling')
        _dataset_with_image(svc, LOCAL_USER, 'Bob', 'bob', caption='bob waving')
        out = str(tmp_path / 'master.zip')
        fb.build_full_backup(LOCAL_USER, out)

        # Simulate a fresh install: remove every dataset first.
        for ds in list(svc.list_datasets(LOCAL_USER)):
            svc.delete_dataset(LOCAL_USER, ds.id)
        assert svc.list_datasets(LOCAL_USER) == []

        report = fb.restore_full_backup(LOCAL_USER, out)
        assert report['ok'] and report['restored'] == 2
        assert report['skipped'] == [] and report['renamed'] == []

        by_name = {d.name: d for d in svc.list_datasets(LOCAL_USER)}
        assert set(by_name) == {'Alice', 'Bob'}
        alice_imgs = FaceDatasetImage.query.filter_by(dataset_id=by_name['Alice'].id).all()
        assert len(alice_imgs) == 1 and alice_imgs[0].caption == 'alice smiling'
        # The pixels came back too, not just the row.
        d = svc._dataset_dir(by_name['Alice'].id)
        assert os.path.isfile(os.path.join(d, alice_imgs[0].filename))


def test_restore_preserves_a_manually_marked_watermark(app, tmp_path):
    """A hand-drawn watermark box sets FaceDatasetImage.watermark_source='manual'
    (face_dataset_service.mask_watermark_region). The backup import validator's
    allow-list only knew 'detector'/'vision', so every dataset carrying a
    manually marked image was rejected whole on restore with "invalid backup
    image watermark_source" — reported by firebird4579 (Discord), master-archive
    restore on Python 3.10.6."""
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb
    from app.models import FaceDatasetImage

    with app.app_context():
        _dataset_with_image(svc, LOCAL_USER, 'Liza', 'liza')
        img = FaceDatasetImage.query.filter_by(
            dataset_id=svc.list_datasets(LOCAL_USER)[0].id).one()
        img.watermark_state = 'detected'
        img.watermark_source = 'manual'
        svc.db.session.commit()

        out = str(tmp_path / 'master.zip')
        fb.build_full_backup(LOCAL_USER, out)
        for ds in list(svc.list_datasets(LOCAL_USER)):
            svc.delete_dataset(LOCAL_USER, ds.id)

        report = fb.restore_full_backup(LOCAL_USER, out)
        assert report['ok'] and report['restored'] == 1
        assert report['skipped'] == [], report['skipped']

        restored_img = FaceDatasetImage.query.filter_by(
            dataset_id=svc.list_datasets(LOCAL_USER)[0].id).one()
        assert restored_img.watermark_source == 'manual'


def test_restore_name_collision_gets_a_suffix(app, tmp_path):
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb

    with app.app_context():
        _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        out = str(tmp_path / 'master.zip')
        fb.build_full_backup(LOCAL_USER, out)

        # 'Alice' still present when the archive is restored back in.
        report = fb.restore_full_backup(LOCAL_USER, out)
        assert report['restored'] == 1
        assert report['renamed'] == [{'from': 'Alice', 'to': 'Alice (restored)'}]
        names = sorted(d.name for d in svc.list_datasets(LOCAL_USER))
        assert names == ['Alice', 'Alice (restored)']

        # A second restore stacks another suffix, never overwrites.
        report2 = fb.restore_full_backup(LOCAL_USER, out)
        assert report2['renamed'] == [{'from': 'Alice', 'to': 'Alice (restored 2)'}]
        assert len(svc.list_datasets(LOCAL_USER)) == 3


def test_restore_config_merge_is_non_destructive(app, tmp_path, monkeypatch):
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb
    from app import config as cfg

    with app.app_context():
        # Source machine: a distinctive, non-default engine choice + a dataset.
        cfg.save_config({'engines': {'default': 'nanobanana'}})
        _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        out = str(tmp_path / 'master.zip')
        fb.build_full_backup(LOCAL_USER, out)

        # New machine: different engine default, an access token already set, and a
        # secret already entered — none of which the restore may clobber.
        cfg.save_config({'engines': {'default': 'chatgpt'},
                         'server': {'access_token': 'KEEPME', 'require_token': True}})
        monkeypatch.setenv('OPENAI_API_KEY', 'sk-already-here')

        report = fb.restore_full_backup(LOCAL_USER, out)
        assert report['config_restored'] is True

        conf = cfg.load_config()
        assert conf['engines']['default'] == 'nanobanana'       # merged from archive
        assert conf['server']['require_token'] is True          # a default False cannot weaken it
        assert conf['server']['access_token'] == 'KEEPME'       # NOT overwritten
        assert cfg.secret('OPENAI_API_KEY') == 'sk-already-here'  # .env untouched


def test_restore_rejects_non_full_backup(app, tmp_path):
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb

    with app.app_context():
        ds = svc.create_dataset(LOCAL_USER, 'Alice', 'alice')
        single = svc.build_backup_zip(LOCAL_USER, ds.id)   # a per-dataset backup
        p = str(tmp_path / 'single.zip')
        open(p, 'wb').write(single)
        with pytest.raises(ValueError, match='not a full backup'):
            fb.restore_full_backup(LOCAL_USER, p)


@pytest.mark.parametrize('datasets', [
    1,
    [{'source_id': 1, 'entry': []}],
    [{'source_id': True, 'entry': 'datasets/1-Alice.zip'}],
])
def test_restore_rejects_malformed_datasets_manifest_before_config_save(
        app, tmp_path, monkeypatch, datasets):
    """Malformed restore metadata must not leave a partial config merge behind."""
    from app.config import LOCAL_USER
    from app.services import full_backup as fb

    archive = str(tmp_path / 'malformed-datasets-manifest.zip')
    manifest = {'format': fb.FULL_BACKUP_FORMAT, 'version': fb.FULL_BACKUP_VERSION,
                'datasets': datasets, 'loras': []}
    with zipfile.ZipFile(archive, 'w') as z:
        z.writestr(fb._MANIFEST_NAME, json.dumps(manifest))
        z.writestr(fb._CONFIG_NAME,
                   json.dumps({'engines': {'default': 'nanobanana'}}))

    saves = []

    def _unexpected_config_save(*args, **kwargs):
        saves.append((args, kwargs))
        pytest.fail('malformed manifest changed configuration')

    monkeypatch.setattr(fb.cfg, 'save_config', _unexpected_config_save)
    with app.app_context(), pytest.raises(ValueError,
                                          match='invalid full-backup datasets manifest'):
        fb.restore_full_backup(LOCAL_USER, archive)
    assert saves == []


def test_restore_refuses_a_payload_the_drive_cannot_hold_before_any_write(
        app, tmp_path, monkeypatch):
    """A restore has no fixed size ceiling any more (GitHub #76). What refuses a
    master, compressed bomb included, is the free space of the receiving drives,
    from the sizes its central directory declares: before a payload member is
    opened, a staging file created or the config saved."""
    from app.config import LOCAL_USER
    from app.services import full_backup as fb

    archive = str(tmp_path / 'dataset-bomb.zip')
    manifest = {'format': fb.FULL_BACKUP_FORMAT, 'version': fb.FULL_BACKUP_VERSION,
                'datasets': [], 'loras': []}
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr(fb._MANIFEST_NAME, json.dumps(manifest))
        z.writestr('datasets/1-bomb.zip', b'X' * 65,
                   compress_type=zipfile.ZIP_DEFLATED)

    monkeypatch.setattr(fb, '_DISK_SAFETY_BYTES', 10 ** 18)  # more than any real disk
    real_open = zipfile.ZipFile.open

    def _metadata_only(self, member, *args, **kwargs):
        name = getattr(member, 'filename', member)
        if not name.endswith('.json'):
            pytest.fail(f'{name} was opened before the free-space check')
        return real_open(self, member, *args, **kwargs)

    monkeypatch.setattr(zipfile.ZipFile, 'open', _metadata_only)
    monkeypatch.setattr(fb, '_new_temp',
                        lambda *args, **kwargs: pytest.fail('staging temp was created'))
    monkeypatch.setattr(fb.cfg, 'save_config',
                        lambda *args, **kwargs: pytest.fail('config was changed'))

    with app.app_context(), pytest.raises(fb.DiskSpaceError,
                                          match='Not enough free disk space'):
        fb.restore_full_backup(LOCAL_USER, archive)


def test_restore_checks_a_lora_above_the_old_ceiling_against_free_space(
        app, tmp_path, monkeypatch):
    """A LoRA declared at 3 GiB used to fail the whole restore against a fixed
    2 GiB ceiling (GitHub #76). It is now checked against the free space of the
    folder it goes to, where the restored settings put it: without room it is
    reported skipped with the figures, and the datasets still come back."""
    from types import SimpleNamespace
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb
    from app import config as cfg

    loras_root = tmp_path / 'comfy_loras'
    with app.app_context():
        cfg.save_config({'comfyui': {'loras_dir': str(loras_root)}})
        alice = _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        clean = str(tmp_path / 'clean-master.zip')
        fb.build_full_backup(LOCAL_USER, clean)

    lora_entry = f'loras/{alice.id}/sdxl/big.safetensors'
    archive = str(tmp_path / 'big-lora.zip')
    with zipfile.ZipFile(clean) as source, zipfile.ZipFile(archive, 'w') as target:
        for info in source.infolist():
            data = source.read(info.filename)
            if info.filename == fb._MANIFEST_NAME:
                manifest = json.loads(data)
                manifest['loras'] = [{
                    'source_id': alice.id, 'family': 'sdxl',
                    'name': 'big.safetensors', 'entry': lora_entry,
                    'bytes': 3 * 2 ** 30,
                }]
                data = json.dumps(manifest).encode('utf-8')
            target.writestr(info, data)
        target.writestr(lora_entry, b'Y' * 65)
        # Declared in the central directory, never written out.
        target.getinfo(lora_entry).file_size = 3 * 2 ** 30

    free = {'bytes': 2 * 2 ** 30}  # room for the dataset, not for 3 GiB more
    monkeypatch.setattr(fb.shutil, 'disk_usage',
                        lambda _path: SimpleNamespace(total=0, used=0, free=free['bytes']))
    deployed = loras_root / 'sdxl' / 'big.safetensors'
    with app.app_context():
        short = fb.restore_full_backup(LOCAL_USER, archive)
        assert not deployed.exists()
        free['bytes'] = 8 * 2 ** 30
        roomy = fb.restore_full_backup(LOCAL_USER, archive)

    assert short['restored'] == 1 and short['loras_restored'] == 0
    [skip] = short['loras_skipped']
    assert skip['name'] == 'big.safetensors'
    assert skip['reason'].startswith('Not enough free disk space')
    assert 'to restore this LoRA' in skip['reason']
    assert roomy['restored'] == 1 and roomy['loras_restored'] == 1
    assert deployed.read_bytes() == b'Y' * 65


def test_master_validation_keeps_normal_restore_compatible(app, tmp_path):
    """A normal v2 master still restores after the outer ZIP preflight."""
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb

    with app.app_context():
        _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        archive = str(tmp_path / 'normal-master.zip')
        fb.build_full_backup(LOCAL_USER, archive)
        for ds in list(svc.list_datasets(LOCAL_USER)):
            svc.delete_dataset(LOCAL_USER, ds.id)

        report = fb.restore_full_backup(LOCAL_USER, archive)

    assert report['restored'] == 1 and report['skipped'] == []


def test_detect_backup_format_bounds_manifest_before_opening_it(tmp_path, monkeypatch):
    """The upload-thread format probe cannot inflate an oversized manifest."""
    from app.services import full_backup as fb

    archive = str(tmp_path / 'manifest-bomb.zip')
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr(fb._MANIFEST_NAME, b'{' + b'X' * 64 + b'}',
                   compress_type=zipfile.ZIP_DEFLATED)

    monkeypatch.setattr(fb, '_MAX_MASTER_MANIFEST_BYTES', 64)
    opened = []

    def _unexpected_open(_self, member, *args, **kwargs):
        opened.append(member)
        pytest.fail('the format probe opened an oversized manifest')

    monkeypatch.setattr(zipfile.ZipFile, 'open', _unexpected_open)
    with open(archive, 'rb') as stream:
        assert fb.detect_backup_format(stream) is None
    assert opened == []


# ---------------------------------------------------------------------------
# Training state preservation (runs + optional LoRA files)
# ---------------------------------------------------------------------------

def _register_run(user, dataset_id, family='sdxl', source='local'):
    """A real TrainingRunRecord via the provenance registry — so the library
    would classify the dataset as 'trained'."""
    from app.services import checkpoint_registry as reg
    return reg.register_launch(user, dataset_id, family, source=source,
                               steps=1000, settings={'rank': 16})


def _deploy_fake_lora(loras_root, family, trigger):
    """A minimal on-disk .safetensors in the family's ComfyUI loras folder,
    matching this dataset's trigger so list_imported_checkpoints picks it up."""
    fam_dir = os.path.join(loras_root, family)
    os.makedirs(fam_dir, exist_ok=True)
    p = os.path.join(fam_dir, f'lora_{trigger}.safetensors')
    with open(p, 'wb') as fh:
        fh.write(b'\x08\x00\x00\x00\x00\x00\x00\x00{}\x00\x00' + b'W' * 4096)
    return p


def test_runs_are_bundled_and_restore_trained_status(app, tmp_path):
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb

    with app.app_context():
        alice = _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        _dataset_with_image(svc, LOCAL_USER, 'Bob', 'bob')          # never trained
        _register_run(LOCAL_USER, alice.id, family='sdxl')
        assert svc.dataset_list_stats(LOCAL_USER)[alice.id]['trained_families'] == ['sdxl']

        out = str(tmp_path / 'master.zip')
        result = fb.build_full_backup(LOCAL_USER, out)
        assert result['runs_total'] == 1 and result['loras_included'] is False

        # Fresh install: wipe every dataset (and thus its runs) then restore.
        for ds in list(svc.list_datasets(LOCAL_USER)):
            svc.delete_dataset(LOCAL_USER, ds.id)

        report = fb.restore_full_backup(LOCAL_USER, out)
        assert report['restored'] == 2 and report['runs_restored'] == 1

        stats = svc.dataset_list_stats(LOCAL_USER)
        by_name = {d.name: d for d in svc.list_datasets(LOCAL_USER)}
        # Alice lands back under "Trained"; Bob stays "Not trained yet".
        assert stats[by_name['Alice'].id]['trained_families'] == ['sdxl']
        assert stats[by_name['Bob'].id]['trained_families'] == []


def test_restored_run_is_not_flagged_changed(app, tmp_path):
    """The restored dataset's images get NEW ids, so a naively-carried fingerprint
    would read as 'changed since last version'. Restore re-stamps it."""
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb
    from app.services import checkpoint_registry as reg

    with app.app_context():
        alice = _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        _register_run(LOCAL_USER, alice.id, family='sdxl')
        out = str(tmp_path / 'master.zip')
        fb.build_full_backup(LOCAL_USER, out)
        for ds in list(svc.list_datasets(LOCAL_USER)):
            svc.delete_dataset(LOCAL_USER, ds.id)
        fb.restore_full_backup(LOCAL_USER, out)

        new = svc.list_datasets(LOCAL_USER)[0]
        state = reg.dataset_state(LOCAL_USER, new.id, 'sdxl')
        assert state['registered'] is True
        assert state['changed'] is False, state


def test_restored_cloud_run_drops_dangling_cloud_id(app, tmp_path):
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb
    from app.models import TrainingRunRecord

    with app.app_context():
        alice = _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        rec = _register_run(LOCAL_USER, alice.id, family='sdxl', source='cloud')
        rec.cloud_run_id = 42          # a source-machine cloud run id
        svc.db.session.commit()
        out = str(tmp_path / 'master.zip')
        fb.build_full_backup(LOCAL_USER, out)
        for ds in list(svc.list_datasets(LOCAL_USER)):
            svc.delete_dataset(LOCAL_USER, ds.id)
        fb.restore_full_backup(LOCAL_USER, out)

        # delete_dataset deliberately leaves the source run orphaned (and SQLite
        # may reuse its rowid), so assert on the run the RESTORE created — the
        # newest record — not on a total count.
        new = svc.list_datasets(LOCAL_USER)[0]
        restored = (TrainingRunRecord.query.filter_by(dataset_id=new.id)
                    .order_by(TrainingRunRecord.id.desc()).first())
        assert restored.source == 'cloud'          # still a cloud launch...
        assert restored.cloud_run_id is None        # ...but the dangling id is gone


def test_v1_backup_without_runs_still_restores(app, tmp_path):
    """A pre-v2 archive (no runs.json) restores exactly as before: datasets back,
    zero runs, no crash."""
    import json
    import zipfile as zf
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb

    with app.app_context():
        _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        out = str(tmp_path / 'master.zip')
        fb.build_full_backup(LOCAL_USER, out)

        # Rewrite the archive as a v1 one: drop runs.json, stamp version=1.
        legacy = str(tmp_path / 'legacy.zip')
        with zf.ZipFile(out) as z, zf.ZipFile(legacy, 'w') as w:
            for info in z.infolist():
                if info.filename == fb._RUNS_NAME:
                    continue
                data = z.read(info.filename)
                if info.filename == fb._MANIFEST_NAME:
                    m = json.loads(data)
                    m['version'] = 1
                    m.pop('runs_included', None)
                    m.pop('runs_total', None)
                    data = json.dumps(m).encode()
                w.writestr(info, data)

        for ds in list(svc.list_datasets(LOCAL_USER)):
            svc.delete_dataset(LOCAL_USER, ds.id)
        report = fb.restore_full_backup(LOCAL_USER, legacy)
        assert report['restored'] == 1 and report['runs_restored'] == 0


def test_resync_recovers_trained_from_on_disk_lora(app, tmp_path):
    """Same-machine case: a v1-style backup carries NO runs, but the trained LoRA
    still sits in ComfyUI. Restore must re-detect it as trained without the user
    opening the dataset — the app's open-time baseline, run at restore."""
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb
    from app import config as cfg

    loras_root = tmp_path / 'comfy_loras'
    with app.app_context():
        cfg.save_config({'comfyui': {'loras_dir': str(loras_root)}})
        alice = _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        # A trained LoRA on disk, but NO run record and LoRAs NOT bundled.
        _deploy_fake_lora(str(loras_root), 'sdxl', 'alice')
        alice.train_type = 'sdxl'
        svc.db.session.commit()
        assert svc.dataset_list_stats(LOCAL_USER)[alice.id]['trained_families'] == []

        out = str(tmp_path / 'master.zip')
        result = fb.build_full_backup(LOCAL_USER, out)
        assert result['runs_total'] == 0        # nothing to carry

        for ds in list(svc.list_datasets(LOCAL_USER)):
            svc.delete_dataset(LOCAL_USER, ds.id)
        # delete_dataset purges deployed LoRAs; the same-machine case is the
        # file STILL on disk at restore time (he re-imported without deleting), so
        # put it back to reproduce faithfully.
        _deploy_fake_lora(str(loras_root), 'sdxl', 'alice')

        report = fb.restore_full_backup(LOCAL_USER, out)
        assert report['runs_restored'] == 0
        assert report['runs_resynced'] == 1     # re-detected from the on-disk LoRA
        new = svc.list_datasets(LOCAL_USER)[0]
        assert svc.dataset_list_stats(LOCAL_USER)[new.id]['trained_families'] == ['sdxl']


def test_include_loras_bundles_and_restores_the_file(app, tmp_path):
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb
    from app import config as cfg

    loras_root = tmp_path / 'comfy_loras'
    with app.app_context():
        cfg.save_config({'comfyui': {'loras_dir': str(loras_root)}})
        alice = _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        _register_run(LOCAL_USER, alice.id, family='sdxl')
        _deploy_fake_lora(str(loras_root), 'sdxl', 'alice')

        out = str(tmp_path / 'master.zip')
        result = fb.build_full_backup(LOCAL_USER, out, include_loras=True)
        assert result['loras_included'] is True and result['loras_total'] == 1

        # Fresh install: wipe datasets AND the deployed LoRA, keep ComfyUI configured.
        for ds in list(svc.list_datasets(LOCAL_USER)):
            svc.delete_dataset(LOCAL_USER, ds.id)
        shutil.rmtree(loras_root, ignore_errors=True)

        report = fb.restore_full_backup(LOCAL_USER, out)
        assert report['runs_restored'] == 1
        assert report['loras_restored'] == 1 and report['loras_skipped'] == []
        new = svc.list_datasets(LOCAL_USER)[0]
        assert os.path.isfile(os.path.join(str(loras_root), 'sdxl',
                                           f'lora_{new.trigger_word}.safetensors'))


def test_missing_comfyui_skips_lora_without_losing_trained(app, tmp_path):
    """A LoRA-bearing backup restored on a machine with ComfyUI unconfigured:
    the file is reported skipped, but the run (and thus 'Trained') survives."""
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb
    from app import config as cfg

    loras_root = tmp_path / 'comfy_loras'
    with app.app_context():
        cfg.save_config({'comfyui': {'loras_dir': str(loras_root)}})
        alice = _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        _register_run(LOCAL_USER, alice.id, family='sdxl')
        _deploy_fake_lora(str(loras_root), 'sdxl', 'alice')
        out = str(tmp_path / 'master.zip')
        fb.build_full_backup(LOCAL_USER, out, include_loras=True)

        # A restore must use the destination's actual ComfyUI configuration.
        for ds in list(svc.list_datasets(LOCAL_USER)):
            svc.delete_dataset(LOCAL_USER, ds.id)
        cfg.save_config({'comfyui': {'loras_dir': ''}})

        report = fb.restore_full_backup(LOCAL_USER, out)
        assert cfg.get('comfyui.loras_dir') == ''
        assert report['runs_restored'] == 1               # Trained status preserved
        assert report['loras_restored'] == 0
        assert len(report['loras_skipped']) == 1
        assert 'ComfyUI' in report['loras_skipped'][0]['reason']
        new = svc.list_datasets(LOCAL_USER)[0]
        assert svc.dataset_list_stats(LOCAL_USER)[new.id]['trained_families'] == ['sdxl']


def test_loras_backup_stays_secret_free(app, tmp_path, monkeypatch):
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb
    from app import config as cfg

    loras_root = tmp_path / 'comfy_loras'
    monkeypatch.setenv('OPENAI_API_KEY', 'sk-LEAK-777')
    with app.app_context():
        cfg.save_config({'comfyui': {'loras_dir': str(loras_root)}})
        alice = _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        _register_run(LOCAL_USER, alice.id, family='sdxl')
        _deploy_fake_lora(str(loras_root), 'sdxl', 'alice')
        out = str(tmp_path / 'master.zip')
        fb.build_full_backup(LOCAL_USER, out, include_loras=True)

    for chunk in _all_plaintext(open(out, 'rb').read()):
        assert b'sk-LEAK-777' not in chunk


# ---------------------------------------------------------------------------
# Config export helpers
# ---------------------------------------------------------------------------

def test_export_safe_config_blanks_token_and_sanitize_drops_it(app):
    from app.services import full_backup as fb
    from app import config as cfg

    with app.app_context():
        cfg.save_config({'server': {'access_token': 'TOP-SECRET'}})
        exported = fb.export_safe_config()
        assert exported['server']['access_token'] == ''

        # On restore the sensitive path is DROPPED (not blanked to ''), so a merge
        # can't wipe a token the user already set on the new machine.
        incoming = {'server': {'access_token': 'FROM-ARCHIVE', 'require_token': True},
                    'unknown_section': {'x': 1}}
        sanitized = fb._sanitize_incoming_config(incoming)
        assert 'access_token' not in sanitized['server']
        assert sanitized['server']['require_token'] is True
        assert 'unknown_section' not in sanitized   # only known DEFAULTS sections survive


@pytest.mark.parametrize('value', [False, 0, 1, 'true', 'false', None, [], {}])
def test_backup_config_cannot_disable_or_coerce_authentication(value):
    from app.services import full_backup as fb

    assert fb._sanitize_incoming_config({'server': {'require_token': value}}) == {}


def test_backup_config_only_restores_reviewed_preferences():
    from app.services import full_backup as fb

    shot = {'id': 'mine', 'label': 'My custom shot', 'framing': 'face', 'prompt': 'portrait'}
    incoming = {
        'server': {'host': 'other', 'port': 1, 'require_token': True, 'access_token': 'other'},
        'engines': {'default': 'klein', 'enabled': ['other'], 'chatgpt_auth': 'api'},
        'training': {'default_family': 'sdxl', 'future_setting': 'other'},
        'klein': {'generation_steps': 9, 'unet': 'other', 'improve_steps': -1},
        'dataset_import': {'encoding': 'lossless', 'max_side': 2048},
        'watermark': {'python': 'other', 'device': 'other', 'allow_crop': False},
        'watermark_detect': {'threshold': 0.8, 'models_root': 'other', 'locate': 1},
        'identity_prompts': {'face_single': 'photo', 'by_subject': {
            'animal': {'face_single': 'pet', 'unknown': 'other'}, 'unknown': {'face_single': 'x'}}},
        'custom_shots': {'human': [dict(shot, unknown='other')], 'unknown': [shot]},
        'bank': {'face_threshold': [1], 'sharpness_min': float('inf')},
        'face_mask': 'other',
        'unknown_section': {'key': 'other'},
    }
    assert fb._sanitize_incoming_config(incoming) == {
        'server': {'require_token': True},
        'engines': {'default': 'klein'},
        'training': {'default_family': 'sdxl'},
        'klein': {'generation_steps': 9},
        'dataset_import': {'encoding': 'lossless', 'max_side': 2048},
        'watermark': {'allow_crop': False},
        'watermark_detect': {'threshold': 0.8},
        'identity_prompts': {'face_single': 'photo', 'by_subject': {'animal': {'face_single': 'pet'}}},
        'custom_shots': {'human': [dict(shot, imported=True)]},
    }


def test_restore_keeps_machine_settings_and_checks_local_disk(app, tmp_path, monkeypatch):
    from app import config as cfg
    from app.services import full_backup as fb

    other = str(tmp_path / 'other')
    local = str(tmp_path / 'local')
    settings = {
        'server': {'require_token': False, 'access_token': 'other', 'host': 'other', 'port': 1},
        'paths': {'dataset_images_root': other, 'checkpoints_dir': other},
        'comfyui': {'api_url': 'other', 'loras_dir': other},
        'aitoolkit': {'dir': other, 'python': other},
        'masks': {'python': other}, 'face_scoring': {'python': other, 'models_root': other},
        'lmstudio': {'url': 'other'}, 'ollama': {'url': 'other'},
        'plugins': {'enabled': {'other': True}}, 'updates': {'repo': 'other'},
        'cloud': {'onstart': 'other', 'image': 'other', 'monthly_budget_usd': 0},
        'image_input': {'max_pixels': 10}, 'klein': {'unet': other},
        'dataset_import': {'encoding': {'other': True}, 'max_side': True},
        'training': {'default_family': 'unknown'}, 'engines': {'default': 'unknown'},
    }
    archive = tmp_path / 'settings.zip'
    with zipfile.ZipFile(archive, 'w') as z:
        z.writestr('manifest.json', json.dumps({'format': fb.FULL_BACKUP_FORMAT,
                   'version': fb.FULL_BACKUP_VERSION, 'datasets': [], 'loras': []}))
        z.writestr('config.json', json.dumps(settings))

    with app.app_context():
        cfg.save_config({'paths': {'dataset_images_root': local}, 'server': {'require_token': True}})
        before = cfg._config_path().read_bytes()
        checked = []
        monkeypatch.setattr(fb, 'check_restore_disk_space', lambda entries, root: checked.append(root))
        report = fb.restore_full_backup(cfg.LOCAL_USER, str(archive))
        assert report['config_restored'] is False
        assert checked == [local]
        assert cfg._config_path().read_bytes() == before
        assert not os.path.exists(other)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

def test_restore_route_detects_single_vs_master(app, client, tmp_path):
    import time
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb

    with app.app_context():
        ds = svc.create_dataset(LOCAL_USER, 'Solo', 'solo')
        single = svc.build_backup_zip(LOCAL_USER, ds.id)
        out = str(tmp_path / 'master.zip')
        fb.build_full_backup(LOCAL_USER, out, check_disk=False)
    master_bytes = open(out, 'rb').read()

    # A single-dataset backup is imported inline.
    r1 = client.post('/api/backup/full/restore',
                     data={'file': (io.BytesIO(single), 'backup.zip')},
                     content_type='multipart/form-data')
    assert r1.status_code == 200
    body1 = r1.get_json()
    assert body1['ok'] and body1['kind'] == 'single' and body1['name'] == 'Solo'

    # A master archive starts a background restore job.
    r2 = client.post('/api/backup/full/restore',
                     data={'file': (io.BytesIO(master_bytes), 'master.zip')},
                     content_type='multipart/form-data')
    assert r2.status_code == 200 and r2.get_json()['kind'] == 'full'

    # Poll until the job settles.
    for _ in range(200):
        st = client.get('/api/backup/full/restore/status').get_json()
        if st['state'] in ('done', 'error'):
            break
        time.sleep(0.02)
    assert st['state'] == 'done', st
    assert st['result']['restored'] == 1


def test_uploaded_stream_wraps_an_object_missing_the_seekable_attribute(app):
    """Werkzeug spools a large upload into tempfile.SpooledTemporaryFile, which
    on Python < 3.11 does not expose `.seekable` at all — zipfile.ZipFile.open()
    reads it as a bare attribute and crashes with AttributeError (reported by
    firebird4579 on Discord, Python 3.10.6, on /api/backup/full/restore). A
    stream that seek()/tell() already prove seekable but that lacks the
    attribute must still be openable by zipfile."""
    from app.routes.backup import _uploaded_stream

    class _NoSeekableAttr:
        """Same read/seek/tell surface as SpooledTemporaryFile before Python
        3.11 — deliberately WITHOUT a `seekable` attribute."""
        def __init__(self, data):
            self._buf = io.BytesIO(data)

        def seek(self, *a, **kw):
            return self._buf.seek(*a, **kw)

        def tell(self):
            return self._buf.tell()

        def read(self, *a, **kw):
            return self._buf.read(*a, **kw)

    payload = io.BytesIO()
    with zipfile.ZipFile(payload, 'w') as z:
        z.writestr('hello.txt', 'world')

    class _FileStorage:
        stream = _NoSeekableAttr(payload.getvalue())

    with app.app_context(), app.test_request_context():
        stream = _uploaded_stream(_FileStorage())

    assert not hasattr(_NoSeekableAttr, 'seekable')
    assert stream.seekable() is True
    with zipfile.ZipFile(stream) as z:
        assert z.read('hello.txt') == b'world'


def test_restore_route_rejects_garbage(app, client):
    r = client.post('/api/backup/full/restore',
                    data={'file': (io.BytesIO(b'not a zip'), 'x.zip')},
                    content_type='multipart/form-data')
    assert r.status_code == 400
    assert 'not a LoRA Dataset Studio backup' in r.get_json()['error']


def test_download_route_validates_basename(app, client, tmp_path):
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb
    from app import config as cfg

    with app.app_context():
        _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        name = 'lds-full-backup-download-test.zip'
        out = str(cfg.backups_dir() / name)
        fb.build_full_backup(LOCAL_USER, out, check_disk=False)

    ok = client.get(f'/api/backup/full/download?name={name}')
    assert ok.status_code == 200 and ok.mimetype == 'application/zip'

    for bad in ('../config.json', 'nope.zip', 'sub/dir.zip'):
        assert client.get(f'/api/backup/full/download?name={bad}').status_code == 404


# ---------------------------------------------------------------------------
# What only a rented machine's backup carries: destroying it erases the rest
# ---------------------------------------------------------------------------

_STUDIO_MODELS = ('LoraTestImage', 'CheckpointPreview', 'CheckpointNote', 'CivitaiLink', 'CanvasNodePosition',
                  'CanvasImageNode', 'CanvasLanePlacement', 'CanvasLayoutPreset', 'TrainingPreset',
                  'TrainingRunRecord')


def _wipe(svc, user):
    """Another machine: no dataset, no run, nothing of the Test Studio."""
    from app import models
    for ds in list(svc.list_datasets(user)):
        svc.delete_dataset(user, ds.id)
    for name in _STUDIO_MODELS:
        getattr(models, name).query.delete()
    svc.db.session.commit()
    svc.db.session.expunge_all()


def _studio_picture(svc, dataset_id, run, filename, **fields):
    from app.models import LoraTestImage
    with open(os.path.join(svc._dataset_dir(dataset_id), filename), 'wb') as fh:
        fh.write(_png((0, 90, 200)))
    row = LoraTestImage(**{'dataset_id': dataset_id, 'checkpoint': 'sdxl/lora_alice.safetensors', 'strength': 0.8,
                           'filename': filename, 'status': 'done', 'record_id': run.id,
                           'prompt': 'prompt of ' + filename, **fields})
    svc.db.session.add(row)
    svc.db.session.commit()
    return row


@pytest.mark.parametrize('already_used', [False, True])
def test_studio_pictures_notes_and_presets_come_back_on_another_machine(app, tmp_path, already_used):
    """``already_used``: the other machine has its own run and picture, so every number is taken and
    each link has to follow the row it points at."""
    from app import models as m
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb

    with app.app_context():
        alice = _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        first, second = (_register_run(LOCAL_USER, alice.id) for _ in range(2))
        second.parent_record_id, second.resumed_from, second.note = first.id, 500, 'softer light'
        plain = _studio_picture(svc, alice.id, first, 'test_1.png', rating=1)
        edited = _studio_picture(svc, alice.id, second, 'test_2.png', parent_image_id=plain.id)
        _studio_picture(svc, alice.id, second, 'test_3.png', status='failed')
        lost = _studio_picture(svc, alice.id, second, 'test_4.png')
        os.remove(os.path.join(svc._dataset_dir(alice.id), lost.filename))
        board = {'positions': {str(alice.id): [{'record_id': second.id, 'x': 1, 'y': 2}]},
                 'images': {str(alice.id): [{'image_id': edited.id, 'x': 3, 'y': 4}]}, 'lanes': {}}
        svc.db.session.add_all([
            m.CheckpointNote(record_id=second.id, step=1000, note='best one'),
            m.CheckpointPreview(record_id=first.id, step=500, dataset_id=alice.id, lora_test_image_id=plain.id),
            m.CivitaiLink(record_id=second.id, step=1000, dataset_id=alice.id, model_id=7, version_id=8),
            m.CanvasNodePosition(dataset_id=alice.id, record_id=second.id, x=3.5),
            m.CanvasImageNode(dataset_id=alice.id, image_id=edited.id, x=12.5),
            m.CanvasLanePlacement(dataset_id=alice.id, x=1.5),
            m.TrainingPreset(name='My recipe', settings='{"rank": 32}'),
            m.CanvasLayoutPreset(user_id=str(LOCAL_USER), name='Board', payload=json.dumps(board))])
        svc.db.session.commit()
        run_ids = [first.id, second.id]
        out = str(tmp_path / 'master.zip')
        result = fb.build_full_backup(LOCAL_USER, out, include_loras=True, include_studio=True)
        assert result['studio_included'] is True and result['studio_pictures'] == 2
        fb.check_cloud_backup(out, result)         # what the computer asks before it destroys the machine

        _wipe(svc, LOCAL_USER)
        if already_used:
            zoe = _dataset_with_image(svc, LOCAL_USER, 'Zoe', 'zoe')
            _studio_picture(svc, zoe.id, _register_run(LOCAL_USER, zoe.id), 'zoe.png')
        report = fb.restore_full_backup(LOCAL_USER, out)
        assert report['studio_restored'] == 2 and report['studio_skipped'] == [] and report['runs_restored'] == 2

        new = next(d for d in svc.list_datasets(LOCAL_USER) if d.name == 'Alice')
        parent, child = m.TrainingRunRecord.query.filter_by(dataset_id=new.id).order_by(m.TrainingRunRecord.id)
        assert child.parent_record_id == parent.id and child.resumed_from == 500 and child.note == 'softer light'
        assert ([parent.id, child.id] == run_ids) is not already_used
        pictures = {row.filename: row for row in m.LoraTestImage.query.filter_by(dataset_id=new.id)}
        assert set(pictures) == {'test_1.png', 'test_2.png'}
        assert all(os.path.isfile(os.path.join(svc._dataset_dir(new.id), name)) for name in pictures)
        plain, edited = pictures['test_1.png'], pictures['test_2.png']
        assert (plain.rating, plain.prompt, plain.record_id) == (1, 'prompt of test_1.png', parent.id)
        assert (edited.parent_image_id, edited.record_id) == (plain.id, child.id)
        assert m.CheckpointNote.query.filter_by(record_id=child.id).one().note == 'best one'
        preview = m.CheckpointPreview.query.filter_by(dataset_id=new.id).one()
        assert (preview.record_id, preview.lora_test_image_id) == (parent.id, plain.id)
        assert m.CivitaiLink.query.filter_by(dataset_id=new.id).one().record_id == child.id
        assert m.CanvasNodePosition.query.filter_by(dataset_id=new.id).one().record_id == child.id
        assert m.CanvasImageNode.query.filter_by(dataset_id=new.id).one().image_id == edited.id
        assert m.CanvasLanePlacement.query.filter_by(dataset_id=new.id).one().x == 1.5
        assert m.TrainingPreset.query.filter_by(name='My recipe').one().settings == '{"rank": 32}'
        assert json.loads(m.CanvasLayoutPreset.query.filter_by(name='Board').one().payload) == {
            'positions': {str(new.id): [{'record_id': child.id, 'x': 1, 'y': 2}]},
            'images': {str(new.id): [{'image_id': edited.id, 'x': 3, 'y': 4}]}, 'lanes': {}}


def test_a_persons_own_backup_leaves_the_studio_out_and_every_app_reads_it(app, tmp_path):
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb

    with app.app_context():
        alice = _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        _studio_picture(svc, alice.id, _register_run(LOCAL_USER, alice.id), 'test_1.png')
        out = str(tmp_path / 'master.zip')
        result = fb.build_full_backup(LOCAL_USER, out)
    with zipfile.ZipFile(out) as z:
        manifest = json.loads(z.read('manifest.json'))
        assert not [name for name in z.namelist() if name.startswith('studio/') or name == 'presets.json']
    assert manifest['version'] == 2 and 'studio' not in manifest and result['studio_included'] is False


def test_the_last_save_never_imported_is_in_a_rented_machines_backup(app, tmp_path, monkeypatch):
    from app import config as cfg
    from app.config import LOCAL_USER
    from app.services import checkpoint_registry as reg
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb
    from app.services import lora_training as lt

    def loras(name):
        out = str(tmp_path / (name + '.zip'))
        result = fb.build_full_backup(LOCAL_USER, out, include_loras=True)
        with zipfile.ZipFile(out) as z:
            names = [os.path.basename(n) for n in z.namelist() if n.startswith('loras/')]
        assert result['loras_total'] == len(names)
        return names, out

    with app.app_context():
        cfg.save_config({'comfyui': {'loras_dir': str(tmp_path / 'loras')}, 'aitoolkit': {'dir': str(tmp_path / 'aitk')}})
        alice = _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        run_id = reg.register_launch(LOCAL_USER, alice.id, 'zimage', 'local', base_model='', variant='turbo',
                                     steps=1000).id
        folder = lt._run_dir(LOCAL_USER, alice.id, '', 'zimage', 'turbo')
        os.makedirs(folder)
        for step in (500, 1000):
            with open(os.path.join(folder, f'lora_alice_{step:09d}.safetensors'), 'wb') as fh:
                fh.write(b'\x08\x00\x00\x00\x00\x00\x00\x00{}\x00\x00' + bytes([step % 251]) * 4096)

        monkeypatch.delenv('LDS_CLOUD_MACHINE', raising=False)
        assert loras('own')[0] == []                       # on their own computer, it stays on the disk
        monkeypatch.setenv('LDS_CLOUD_MACHINE', '1')
        (last,), archive = loras('rented')
        assert '000001000' in last and lt.parse_deployed_run(last) == ('local', run_id)

        _wipe(svc, LOCAL_USER)
        shutil.rmtree(tmp_path / 'aitk')
        report = fb.restore_full_backup(LOCAL_USER, archive)
        assert report['loras_restored'] == 1 and report['loras_skipped'] == []
        new = svc.list_datasets(LOCAL_USER)[0]
        found, = lt.list_imported_checkpoints(LOCAL_USER, new.id, family='zimage')
        assert found['run_id'] == run_id                   # the restored file is known as this run's


@pytest.mark.parametrize('mark', ['_archived_', '_superseded_'])
def test_the_run_a_fresh_start_or_a_continuation_set_aside_keeps_its_last_save(app, tmp_path, monkeypatch, mark):
    """Both rename the run's folder: its last save is still the only copy on a rented machine."""
    from datetime import datetime, timezone
    from app import config as cfg
    from app.config import LOCAL_USER
    from app.extensions import db
    from app.services import checkpoint_registry as reg
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb
    from app.services import lora_training as lt

    monkeypatch.setenv('LDS_CLOUD_MACHINE', '1')
    with app.app_context():
        cfg.save_config({'comfyui': {'loras_dir': str(tmp_path / 'loras')}, 'aitoolkit': {'dir': str(tmp_path / 'aitk')}})
        alice = _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        folder = lt._run_dir(LOCAL_USER, alice.id, '', 'zimage', 'turbo')
        runs, start = [], time.time()

        def save(step, content, written):
            path = os.path.join(folder, f'lora_alice_{step:09d}.safetensors')
            with open(path, 'wb') as fh:
                fh.write(b'\x08\x00\x00\x00\x00\x00\x00\x00{}\x00\x00' + bytes(content) * 2048)
            os.utime(path, (written, written))

        for number, step in enumerate((1000, 1250)):
            launched = start + number * 3600
            os.makedirs(folder)
            if number and mark == '_superseded_':          # a continuation starts from a copy of an earlier save
                save(750, [0, 0], launched - 1)
            record = reg.register_launch(LOCAL_USER, alice.id, 'zimage', 'local', base_model='', variant='turbo', steps=step)
            record.created_at = datetime.fromtimestamp(launched, timezone.utc).replace(tzinfo=None)
            db.session.commit()
            runs.append(record.id)
            for offset in (0, 1):
                save(step - 250 * (1 - offset), [number, offset], launched + 60 * (offset + 1))
            if not number:                                 # the second launch sets the first run aside
                top = os.path.dirname(folder)
                os.rename(top, f'{top}{mark}20261222-120000')
        out = str(tmp_path / 'master.zip')
        assert fb.build_full_backup(LOCAL_USER, out, include_loras=True)['loras_total'] == 2
        with zipfile.ZipFile(out) as z:
            saved = {lt.parse_deployed_run(os.path.basename(n)): z.read(n)[-2:] for n in z.namelist() if n.startswith('loras/')}
        assert saved == {('local', runs[0]): bytes([0, 1]), ('local', runs[1]): bytes([1, 1])}   # the last save of each

        _wipe(svc, LOCAL_USER)
        shutil.rmtree(tmp_path / 'aitk')
        assert fb.restore_full_backup(LOCAL_USER, out)['loras_restored'] == 2
        new = svc.list_datasets(LOCAL_USER)[0]
        assert {item['run_id'] for item in lt.list_imported_checkpoints(LOCAL_USER, new.id, family='zimage')} == set(runs)


def test_an_imported_save_is_the_one_a_rented_machine_saves(app, tmp_path, monkeypatch):
    from app import config as cfg
    from app.config import LOCAL_USER
    from app.services import checkpoint_registry as reg
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb
    from app.services import lora_training as lt

    monkeypatch.setenv('LDS_CLOUD_MACHINE', '1')
    with app.app_context():
        cfg.save_config({'comfyui': {'loras_dir': str(tmp_path / 'loras')}, 'aitoolkit': {'dir': str(tmp_path / 'aitk')}})
        alice = _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        reg.register_launch(LOCAL_USER, alice.id, 'zimage', 'local', base_model='', variant='turbo', steps=1000)
        folder = lt._run_dir(LOCAL_USER, alice.id, '', 'zimage', 'turbo')
        os.makedirs(folder)
        for step in (500, 1000):
            with open(os.path.join(folder, f'lora_alice_{step:09d}.safetensors'), 'wb') as fh:
                fh.write(b'\x08\x00\x00\x00\x00\x00\x00\x00{}\x00\x00' + bytes([step % 251]) * 4096)
        chosen = os.path.basename(lt.import_checkpoint(LOCAL_USER, alice.id, 'lora_alice_000000500.safetensors',
                                                       base_model='', family='zimage', variant='turbo'))
        out = str(tmp_path / 'master.zip')
        fb.build_full_backup(LOCAL_USER, out, include_loras=True)
    with zipfile.ZipFile(out) as z:
        assert [os.path.basename(n) for n in z.namelist() if n.startswith('loras/')] == [chosen]


def test_the_studio_is_in_the_backup_only_when_the_computer_asks(app, client):
    """LDS Cloud sends include_studio; the person's own backup button does not."""
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc

    with app.app_context():
        alice = _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        _studio_picture(svc, alice.id, _register_run(LOCAL_USER, alice.id), 'test_1.png')

    def backup(**asked):
        assert client.post('/api/backup/full/start', json=asked).status_code == 200
        deadline = time.time() + 20
        while time.time() < deadline:
            state = client.get('/api/backup/full/status').get_json()
            if state['state'] != 'running':
                break
            time.sleep(0.05)
        assert state['state'] == 'done', state
        return state['result']

    asked = backup(include_loras=True, include_studio=True)
    assert (asked['studio_included'], asked['studio_pictures']) == (True, 1)
    assert backup(include_loras=True)['studio_included'] is False


@pytest.mark.parametrize('lost', ['a LoRA', 'the Test Studio'])
def test_a_copy_that_missed_a_file_never_stands_for_the_machine(app, tmp_path, monkeypatch, lost):
    from app import config as cfg
    from app.config import LOCAL_USER
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb
    from app.services import lora_training as lt
    from app.services import studio_backup

    def unreadable(*_args):
        raise OSError('the disk does not answer')

    monkeypatch.setenv('LDS_CLOUD_MACHINE', '1')
    out = str(tmp_path / 'master.zip')
    with app.app_context():
        cfg.save_config({'comfyui': {'loras_dir': str(tmp_path / 'loras')}})
        alice = _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        _register_run(LOCAL_USER, alice.id)
        if lost == 'a LoRA':
            monkeypatch.setattr(lt, 'deployed_lora_paths', lambda *a, **k: [str(tmp_path / 'lora_gone.safetensors')])
        else:
            monkeypatch.setattr(studio_backup, 'write_package', unreadable)
        result = fb.build_full_backup(LOCAL_USER, out, include_loras=True, include_studio=True)
    assert result['datasets_backed_up'] == 1                       # everything else is there all the same
    with pytest.raises(ValueError, match='incomplete cloud backup'):
        fb.check_cloud_backup(out, result)


def test_a_picture_whose_file_is_lost_never_keeps_the_others_from_being_saved(app, tmp_path):
    from app.config import LOCAL_USER
    from app.models import FaceDatasetImage
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb

    with app.app_context():
        alice = _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        lost = FaceDatasetImage(dataset_id=alice.id, filename='gone.png', status='keep', framing='face')
        svc.db.session.add(lost)
        svc.db.session.commit()
        with open(os.path.join(svc._dataset_dir(alice.id), 'larger.png'), 'wb') as fh:
            fh.write(_png((0, 90, 200)))
        svc.db.session.add(FaceDatasetImage(dataset_id=alice.id, filename='larger.png', status='keep', framing='face',
                                            caption='made from the lost one', parent_image_id=lost.id,
                                            derivation_kind=svc.KLEIN_SMALL_IMAGE))
        svc.db.session.commit()
        out = str(tmp_path / 'master.zip')
        result = fb.build_full_backup(LOCAL_USER, out)
        assert result['skipped'] == [] and result['datasets_backed_up'] == 1

        _wipe(svc, LOCAL_USER)
        assert fb.restore_full_backup(LOCAL_USER, out)['restored'] == 1
        new, = svc.list_datasets(LOCAL_USER)
        back = {row.caption: row for row in FaceDatasetImage.query.filter_by(dataset_id=new.id)}
        assert set(back) == {'a portrait', 'made from the lost one'}
        assert back['made from the lost one'].parent_image_id is None


def test_a_studio_package_comes_back_whole_or_not_at_all(app, tmp_path, monkeypatch):
    from app.config import LOCAL_USER
    from app.models import LoraTestImage
    from app.services import face_dataset_service as svc
    from app.services import full_backup as fb
    from app.services import studio_backup

    def refused(*_args):
        raise RuntimeError('the database refuses these rows')

    with app.app_context():
        alice = _dataset_with_image(svc, LOCAL_USER, 'Alice', 'alice')
        run = _register_run(LOCAL_USER, alice.id)
        for name in ('good.png', 'damaged.png'):
            _studio_picture(svc, alice.id, run, name)
        with open(os.path.join(svc._dataset_dir(alice.id), 'damaged.png'), 'wb') as fh:
            fh.write(b'<html>not a picture</html>')
        out = str(tmp_path / 'master.zip')
        fb.build_full_backup(LOCAL_USER, out, include_studio=True)

        _wipe(svc, LOCAL_USER)
        report = fb.restore_full_backup(LOCAL_USER, out)
        assert report['studio_restored'] == 1 and report['studio_skipped'] == []
        assert [row.filename for row in LoraTestImage.query] == ['good.png']

        _wipe(svc, LOCAL_USER)
        monkeypatch.setattr(studio_backup, '_restore_rows', refused)
        report = fb.restore_full_backup(LOCAL_USER, out)
        assert report['restored'] == 1 and report['studio_restored'] == 0 and len(report['studio_skipped']) == 1
        new, = svc.list_datasets(LOCAL_USER)
        assert os.listdir(svc._dataset_dir(new.id)) == ['img1.png'] and LoraTestImage.query.count() == 0
