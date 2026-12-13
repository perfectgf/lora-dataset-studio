"""LoRAs that "Add a model" placed on an LDS Cloud machine, in the Test Studio (finding 23,
2026-12-13): they belong to no dataset, so the picker never offered them. A host dataset per
family now lists them, owns them for a run and sends no trigger; anywhere else nothing changes."""
import io
import os

from app.config import LOCAL_USER
from app.extensions import db


def test_a_lora_added_on_an_lds_cloud_machine_is_listed_in_the_studio_without_a_trigger(app, monkeypatch):
    from app.models import FaceDataset
    from app.services import face_dataset_service as svc, lora_test_studio as lts
    from app.services.lds_cloud import journal
    added = os.path.join('z image', 'brutalist architecture Z-image.safetensors')
    other = os.path.join('z image', 'someone else Z-image.safetensors')
    monkeypatch.setattr(lts, 'get_zimage_loras', lambda: [{'filename': other}, {'filename': added}])
    with app.app_context():
        monkeypatch.setenv('LDS_CLOUD_MACHINE', '1')
        journal.record_model({'key': 'civitai:3319649:3205250', 'name': 'Brutalist architecture',
                              'version': 'Z-image v1.0', 'kind': 'lora', 'family': 'zimage',
                              'file': 'brutalist architecture Z-image.safetensors', 'sha256': 'ab' * 32,
                              'folder': 'loras/z image/brutalist architecture Z-image.safetensors'})
        before = FaceDataset.query.count()
        monkeypatch.delenv('LDS_CLOUD_MACHINE')
        assert lts.list_all_testable_checkpoints(LOCAL_USER) == []        # not a rented machine
        assert FaceDataset.query.count() == before
        monkeypatch.setenv('LDS_CLOUD_MACHINE', '1')
        [entry] = lts.list_all_testable_checkpoints(LOCAL_USER)
        assert entry['lora_label'] == entry['dataset_name'] == 'Added models · Z-Image'
        assert entry['trigger_word'] is None and entry['family'] == 'zimage'
        assert entry['checkpoints'] == [{'filename': added, 'label': 'Brutalist architecture · Z-image v1.0'}]
        host = db.session.get(FaceDataset, entry['dataset_id'])
        assert lts.list_test_checkpoints(host, 'zimage') == entry['checkpoints']      # a run accepts it
        assert lts.list_test_checkpoints(host, 'krea') == []
        assert host.trigger_word not in lts.identity_prompt(host)
        assert lts._inject_triggers('a tower at dusk', added, host.trigger_word) == 'a tower at dusk'
        assert len(lts.list_all_testable_checkpoints(LOCAL_USER)) == 1
        assert FaceDataset.query.count() == before + 1                              # one host, reused
        # The host goes into a backup like any dataset and is the host again once restored.
        archive = io.BytesIO()
        svc.write_backup_zip(LOCAL_USER, host.id, archive)
        restored = svc.import_backup_zip(LOCAL_USER, archive.getvalue())
        assert restored.trigger_word == host.trigger_word and restored.train_type == 'zimage'
        assert lts.list_test_checkpoints(restored, 'zimage') == entry['checkpoints']
