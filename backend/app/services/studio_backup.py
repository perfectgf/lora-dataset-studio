"""The Test Studio's part of a rented machine's full backup.

Destroying a machine erases its disk, and these pictures are nowhere else. The computer that rented
it asks for them (``include_studio``); the backup a person makes of their own computer is unchanged.
Each dataset gets one package inside the master archive (see full_backup):

    rows.json         # {table: [row, ...]}: the pictures, and what refers to them or to a run
    images/<file>     # the finished pictures

Rows are read from the model's own columns, so a column added later travels without a change here,
and a restore ignores the columns it does not have. Their ids are those of the machine that wrote
the archive: the restore replaces each link by the row it created, and drops a link whose target did
not come along rather than let it point at another run or picture that has the same number here.
"""
import io
import json
import logging
import math
import os
import zipfile
from datetime import datetime

from PIL import Image

from ..extensions import db
from ..models import (CanvasImageNode, CanvasLanePlacement, CanvasLayoutPreset, CanvasNodePosition,
                      CheckpointNote, CheckpointPreview, CivitaiLink, LoraTestImage,
                      TrainingPreset, TrainingRunRecord)
from . import face_dataset_service as svc

logger = logging.getLogger(__name__)

_ROWS_NAME = 'rows.json'
_IMAGES_PREFIX = 'images/'
_MAX_ENTRIES = 100_000
_MAX_ROWS_BYTES = 192 * 1024 * 1024
_FORMATS = {'.png': 'PNG', '.jpg': 'JPEG', '.webp': 'WEBP', '.bmp': 'BMP'}

# (table, model, {link: (what it points at, whether the row means nothing without it)}).
# Pictures come first: other tables point at them.
_TABLES = (
    ('pictures', LoraTestImage, {'record_id': ('runs', False), 'parent_image_id': ('pictures', False)}),
    ('previews', CheckpointPreview, {'record_id': ('runs', True), 'lora_test_image_id': ('pictures', True)}),
    ('notes', CheckpointNote, {'record_id': ('runs', True)}),
    ('civitai_links', CivitaiLink, {'record_id': ('runs', False)}),
    ('canvas_cards', CanvasNodePosition, {'record_id': ('runs', True)}),
    ('canvas_pictures', CanvasImageNode, {'image_id': ('pictures', True)}),
    ('canvas_lane', CanvasLanePlacement, {}),
)


# ---------------------------------------------------------------------------
# Rows to JSON and back
# ---------------------------------------------------------------------------

def _dump(row) -> dict:
    """The row's columns, without the two that only mean something on this machine."""
    out = {}
    for column in row.__table__.columns:
        if column.name not in ('dataset_id', 'job_id'):
            value = getattr(row, column.key)
            out[column.name] = value.isoformat() if isinstance(value, datetime) else value
    return out


def _typed(column, value):
    """``value`` when it has the column's own type, else None: an archive is not trusted."""
    kind = column.type.python_type
    if kind is datetime:
        try:
            return datetime.fromisoformat(value)
        except (TypeError, ValueError):
            return None
    if kind is float and type(value) is int:
        value = float(value)
    if (type(value) is not kind or (kind is float and not math.isfinite(value))
            or (kind is int and abs(value) >= 2 ** 63)):
        return None
    length = getattr(column.type, 'length', None)
    return value[:length] if kind is str and length else value


def _load(model, data, **fixed):
    """A new row from the columns the archive has, or None when a required one is missing."""
    values = dict(fixed)
    for column in model.__table__.columns:
        if column.primary_key or column.name in values:
            continue
        value = _typed(column, data.get(column.name))
        if value is not None:
            values[column.name] = value
        elif not column.nullable and column.default is None:
            return None
    return model(**values)


# ---------------------------------------------------------------------------
# One dataset's package
# ---------------------------------------------------------------------------

def _rows_of(model, dataset_id):
    if 'dataset_id' in model.__table__.columns:
        query = model.query.filter_by(dataset_id=dataset_id)
    else:
        runs = db.session.query(TrainingRunRecord.id).filter_by(dataset_id=dataset_id)
        query = model.query.filter(model.record_id.in_(runs))
    return query.order_by(model.id).all()


def write_package(dataset_id, path):
    """Write a dataset's package to ``path``. Returns how many pictures it carries, or None when
    the dataset has nothing of this to save. A picture whose file is gone is left out: there is
    nothing left to restore from it."""
    folder = svc._dataset_dir(dataset_id)
    tables = {}
    written = set()
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_STORED, strict_timestamps=False) as package:
        for table, model, _links in _TABLES:
            tables[table] = []
            for row in _rows_of(model, dataset_id):
                if model is LoraTestImage:
                    name = svc._backup_basename(row.filename)
                    if row.status != 'done' or name is None:
                        continue
                    if name not in written:
                        try:
                            package.write(os.path.join(folder, name), _IMAGES_PREFIX + name)
                        except FileNotFoundError:
                            continue
                        written.add(name)
                tables[table].append(_dump(row))
        package.writestr(_ROWS_NAME, json.dumps(tables, ensure_ascii=False),
                         compress_type=zipfile.ZIP_DEFLATED)
    return len(tables['pictures']) if any(tables.values()) else None


def _read_package(package):
    """({member name: info}, {table: rows}) of a package that holds only what write_package writes."""
    infos = package.infolist()
    entries = {info.filename: info for info in infos}
    names = set(entries) - {_ROWS_NAME}
    if (len(infos) > _MAX_ENTRIES or len(entries) != len(infos) or _ROWS_NAME not in entries
            or any(not name.startswith(_IMAGES_PREFIX) or not svc._backup_basename(name[len(_IMAGES_PREFIX):])
                   for name in names)):
        raise ValueError('not a Test Studio package')
    with package.open(entries[_ROWS_NAME]) as source:
        raw = source.read(_MAX_ROWS_BYTES + 1)
    tables = json.loads(raw) if len(raw) <= _MAX_ROWS_BYTES else None
    if not isinstance(tables, dict):
        raise ValueError('not a Test Studio package')
    return entries, {table: [row for row in tables.get(table) or [] if isinstance(row, dict)]
                     for table, _model, _links in _TABLES}


def _picture_bytes(package, info, name):
    """A picture's bytes, or None when they are not a picture of the kind its name says: the file
    is served to the browser under that name."""
    with package.open(info) as source:
        raw = source.read(svc._BACKUP_MAX_IMAGE_BYTES + 1)
    extension = svc._BACKUP_EXTENSION_CANONICAL[os.path.splitext(name)[1].lower()]
    try:
        with Image.open(io.BytesIO(raw)) as picture:
            good = picture.format == _FORMATS[extension]
    except (OSError, ValueError, Image.DecompressionBombError):
        good = False
    return raw if good and len(raw) <= svc._BACKUP_MAX_IMAGE_BYTES else None


def _restore_rows(tables, dataset_id, runs) -> dict:
    """Add a package's rows to the session. Returns {picture id in the archive: its new id}."""
    from . import lora_training as lt
    ids = {'runs': runs, 'pictures': {}}
    for data in tables['pictures']:            # the LoRAs a picture was made with, under the names they have here
        if isinstance(data.get('checkpoint'), str):
            data['checkpoint'] = lt.lora_name_here(data['checkpoint'], runs)
        data['extra_loras'] = lt.loras_named_here(data.get('extra_loras'), runs)
    for table, model, links in _TABLES:
        fixed = {'dataset_id': dataset_id} if 'dataset_id' in model.__table__.columns else {}
        made = []
        for data in tables[table]:
            found = {link: ids[kind].get(data.get(link)) for link, (kind, _needed) in links.items()}
            if any(needed and found[link] is None for link, (_kind, needed) in links.items()):
                continue
            row = _load(model, data, **fixed, **found)
            if row is not None:
                db.session.add(row)
                made.append((data, row))
        db.session.flush()
        if model is LoraTestImage:
            ids['pictures'] = {data.get('id'): row.id for data, row in made}
            for data, row in made:             # a picture's source is a picture of the same package
                row.parent_image_id = ids['pictures'].get(data.get('parent_image_id'))
    return ids['pictures']


def restore_package(path, dataset_id, runs) -> dict:
    """Put a package back under its restored dataset, entirely or not at all. ``runs`` maps the
    archive's run ids to the restored ones. Returns {picture id in the archive: its new id}."""
    folder = svc._dataset_dir(dataset_id)
    placed = []
    try:
        with zipfile.ZipFile(path) as package:
            entries, tables = _read_package(package)
            pictures = []
            for data in tables['pictures']:
                name = svc._backup_basename(data.get('filename'))
                info = entries.get(_IMAGES_PREFIX + name) if name else None
                if info is None or data.get('status') != 'done':
                    continue
                target = os.path.join(folder, name)
                if not os.path.exists(target):
                    raw = _picture_bytes(package, info, name)
                    if raw is None:
                        logger.warning('full restore: %s is not a readable picture, left out', name)
                        continue
                    placed.append(target)
                    with open(target, 'wb') as out:
                        out.write(raw)
                pictures.append(data)
        restored = _restore_rows({**tables, 'pictures': pictures}, dataset_id, runs)
        db.session.commit()
        return restored
    except Exception:
        db.session.rollback()
        for target in placed:
            try:
                os.remove(target)
            except OSError:
                logger.warning('full restore: %s could not be removed', os.path.basename(target))
        raise


# ---------------------------------------------------------------------------
# What belongs to no dataset: training presets and named Canvas layouts
# ---------------------------------------------------------------------------

def dump_presets(user_id) -> dict:
    return {
        'training': [_dump(row) for row in TrainingPreset.query.order_by(TrainingPreset.id).all()],
        'canvas': [_dump(row) for row in CanvasLayoutPreset.query.filter_by(user_id=str(user_id))
                   .order_by(CanvasLayoutPreset.id).all()],
    }


def _layout_here(payload, ids) -> dict:
    """A Canvas layout in the ids of the restored rows. What did not come along is left out, as
    the board itself does for a run or a picture deleted since."""
    out = {}
    for part, link, kind in (('positions', 'record_id', 'runs'), ('images', 'image_id', 'pictures'),
                             ('lanes', None, None)):
        out[part] = {}
        for dataset, content in (payload.get(part) or {}).items():
            here = ids['datasets'].get(int(dataset))
            if here is None:
                continue
            if link:
                content = [{**item, link: ids[kind][item[link]]} for item in content
                           if item.get(link) in ids[kind]]
            out[part][str(here)] = content
    return out


def restore_presets(user_id, data, ids) -> int:
    """Add the presets this machine does not have yet, by name. ``ids`` maps the archive's dataset,
    run and picture ids to the restored ones. Returns how many were added."""
    added = 0
    try:
        for item in data.get('training') or []:
            row = _load(TrainingPreset, item)
            if row is not None and TrainingPreset.query.filter_by(name=row.name).first() is None:
                db.session.add(row)
                added += 1
        for item in data.get('canvas') or []:
            row = _load(CanvasLayoutPreset, item, user_id=str(user_id))
            if (row is not None and CanvasLayoutPreset.query.filter_by(
                    user_id=row.user_id, name=row.name).first() is None):
                row.payload = json.dumps(_layout_here(json.loads(row.payload or '{}'), ids))
                db.session.add(row)
                added += 1
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    return added
