"""Owned image snapshots and bounded writes into LDS's existing media tables.

The public records are immutable values, never SQLAlchemy models or sessions.
The two repositories intentionally keep their different states: a completed
gallery render is done; a dataset candidate stays pending for keep/reject.
No image-generation policy or plugin workflow belongs in these adapters.
"""


from dataclasses import dataclass


import os


@dataclass(frozen=True)
class ImageRecord:
    id: int
    dataset_id: int
    status: str
    filename: str | None
    derivation_kind: str | None
    parent_image_id: int | None
    camera_pose: str | None
    job_id: str | None


def _snapshot(row):
    if row is None:
        return None
    return ImageRecord(**{name: getattr(row, name) for name in ImageRecord.__dataclass_fields__})


def _host():
    from app.extensions import db
    from app.services import face_dataset_service
    return db, face_dataset_service


class GalleryImages:
    """Gallery records owned through their parent dataset, for one user."""

    def __init__(self, user_id):
        self.user_id = str(user_id)

    def _row(self, image_id):
        from app.models import LoraTestImage
        db, datasets = _host()
        row = db.session.get(LoraTestImage, image_id, populate_existing=True)
        return row if row is not None and datasets.get_dataset(self.user_id, row.dataset_id) else None

    def get(self, image_id):
        return _snapshot(self._row(image_id))

    def path(self, image_id):
        row = self._row(image_id)
        if row is None or not row.filename:
            return None
        _, datasets = _host()
        return os.path.join(datasets._dataset_dir(row.dataset_id), row.filename)

    def create_derivative(self, source_id, *, derivation_kind, prompt):
        """Create a pending same-gallery derivative, outside the training timeline."""
        from app.models import LoraTestImage
        db, _ = _host()
        source = self._row(source_id)
        if source is None:
            return None
        row = LoraTestImage(
            dataset_id=source.dataset_id, checkpoint=source.checkpoint,
            strength=source.strength, status='pending', filename=None,
            record_id=source.record_id, step=source.step, run_id=None,
            seed=source.seed, prompt=prompt[:500], parent_image_id=source.id,
            derivation_kind=derivation_kind)
        db.session.add(row)
        db.session.commit()
        return _snapshot(row)

    def add_finished_render(self, picture_path, *, collection, title, key, prompt='', seed=None,
                            model=None, aspect=None, created=None):
        """A finished PNG a plugin made on its own, listed in the Gallery like any render.

        For a picture that starts from no Gallery picture and that no Studio run made. It is
        kept in a normal, visible dataset: the first picture of a ``collection`` (a short
        identifier, such as the plugin's id) creates that dataset under ``title``, and the
        identifier finds it again, so the user may rename it. ``key`` names the picture for the
        plugin: asking again with the same key adds nothing. ``created`` is when it was made, in
        epoch seconds. The host copies the PNG with its metadata and leaves the caller's file as
        it is. ValueError for a name that is not one, or a file that is not a PNG.
        """
        import contextlib
        from datetime import datetime, timezone
        import re
        import shutil
        import tempfile
        from app.models import FaceDataset, LoraTestImage
        from app.services.lora_test_studio import PLUGIN_RENDER
        if not isinstance(collection, str) or not re.fullmatch(r'[a-z][a-z0-9_]{0,31}', collection):
            raise ValueError('collection must be a short lowercase identifier.')
        if not isinstance(key, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', key):
            raise ValueError('key must be a short identifier.')
        title = ' '.join(str(title or '').split())[:100]
        if not title:
            raise ValueError('title must name the dataset that keeps the pictures.')
        picture_path = os.fspath(picture_path)
        if not os.path.isfile(picture_path):
            raise ValueError('The picture to add does not exist.')
        with open(picture_path, 'rb') as handle:
            if handle.read(8) != b'\x89PNG\r\n\x1a\n':
                raise ValueError('The picture to add must be a PNG.')
        db, datasets = _host()
        trigger, name = f'plugin_{collection}', f'{collection}_{key}.png'
        home = FaceDataset.query.filter_by(user_id=self.user_id, trigger_word=trigger).first()
        if home is None:
            home = datasets.create_dataset(self.user_id, title, trigger)
        known = LoraTestImage.query.filter_by(dataset_id=home.id, filename=name).first()
        if known is not None:
            return _snapshot(known)
        folder = datasets._dataset_dir(home.id)
        target = os.path.join(folder, name)
        fd, part = tempfile.mkstemp(dir=folder, prefix='.add-', suffix='.png')
        os.close(fd)
        try:
            shutil.copyfile(picture_path, part)
            os.replace(part, target)
        finally:
            with contextlib.suppress(OSError):
                os.remove(part)
        made = {} if created is None else {
            'created_at': datetime.fromtimestamp(created, timezone.utc).replace(tzinfo=None)}
        try:
            row = LoraTestImage(
                dataset_id=home.id, checkpoint=f'{PLUGIN_RENDER}{collection}', strength=0.0, status='done',
                filename=name, seed=seed, prompt=str(prompt or '') or None, z_model=model, aspect=aspect, **made)
            db.session.add(row)
            db.session.commit()
        except BaseException:
            db.session.rollback()
            with contextlib.suppress(OSError):
                os.remove(target)
            raise
        return _snapshot(row)

    def attach_job(self, image_id, job_id, *, camera_pose=None):
        db, _ = _host()
        row = self._row(image_id)
        if row is None:
            return False
        row.job_id, row.camera_pose = job_id, camera_pose
        db.session.commit()
        return True

    def discard_unqueued(self, image_id):
        """Remove a failed admission only; never delete a live or finished result."""
        db, _ = _host()
        row = self._row(image_id)
        if row is None or row.status != 'pending' or row.filename or row.job_id:
            return False
        db.session.delete(row)
        db.session.commit()
        return True


class DatasetImages:
    """Dataset image candidates with the host's ownership/activity semantics."""

    def __init__(self, user_id):
        self.user_id = str(user_id)

    def _row(self, image_id):
        _, datasets = _host()
        row = datasets._live_image_row(image_id)
        return row if row is not None and datasets.get_dataset(self.user_id, row.dataset_id) else None

    def get(self, image_id):
        return _snapshot(self._row(image_id))

    def path(self, image_id):
        _, datasets = _host()
        row = self._row(image_id)
        return datasets._img_path(row) if row is not None and row.filename else None

    def require_editable(self, dataset_id):
        _, datasets = _host()
        if not datasets.get_dataset(self.user_id, dataset_id):
            raise ValueError('dataset not found')
        datasets._guard_not_bank_export(dataset_id)

    @property
    def max_fanout(self):
        _, datasets = _host()
        return datasets.MAX_FANOUT

    def pending_count(self, dataset_id):
        from app.models import FaceDatasetImage
        _, datasets = _host()
        if not datasets.get_dataset(self.user_id, dataset_id):
            raise ValueError('dataset not found')
        return (FaceDatasetImage.query.filter_by(dataset_id=dataset_id, status='pending')
                .filter(FaceDatasetImage.filename.is_(None)).count())

    def create_derivative(self, source_id, *, derivation_kind, camera_pose=None,
                          generation_meta=None, variation_prompt=None, caption=None):
        """Persist a generated candidate before enqueue; leave caption origin unset.

        camera_pose is an existing nullable LDS provenance column. Its vocabulary
        and interpretation belong to the contributing plugin, not the SDK.
        """
        from app.models import FaceDatasetImage
        db, _ = _host()
        source = self._row(source_id)
        if source is None:
            return None
        self.require_editable(source.dataset_id)
        row = FaceDatasetImage(
            dataset_id=source.dataset_id, source='generated', status='pending',
            parent_image_id=source.id, derivation_kind=derivation_kind,
            camera_pose=camera_pose, generation_meta=generation_meta,
            variation_prompt=variation_prompt, caption=caption)
        db.session.add(row)
        db.session.commit()
        return _snapshot(row)

    def attach_job(self, image_id, job_id):
        db, _ = _host()
        row = self._row(image_id)
        if row is None:
            return False
        row.job_id = job_id
        db.session.commit()
        return True

    def fail_unqueued(self, image_id, reason):
        db, _ = _host()
        row = self._row(image_id)
        if row is None or row.status != 'pending' or row.filename or row.job_id:
            return False
        row.status, row.fail_reason = 'failed', reason
        db.session.commit()
        return True

    def sync_activity(self, dataset_id):
        _, datasets = _host()
        if datasets.get_dataset(self.user_id, dataset_id):
            datasets._sync_generate_activity(dataset_id)


def generation_metadata(**facts):
    """Serialize the host's provenance vocabulary, omitting unknown/empty facts."""
    _, datasets = _host()
    return datasets._generation_meta_json(**facts)


__all__ = ['DatasetImages', 'GalleryImages', 'generation_metadata']
