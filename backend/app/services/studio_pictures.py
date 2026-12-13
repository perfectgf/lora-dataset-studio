"""Pictures a Studio workspace edits or reads as references: user-owned, stored once.

An imported picture is upright RGB PNG, at most 16 MP, named by the SHA-256 of its
pixels (importing the same picture twice keeps one file). The gallery lists the
user's finished Studio results, filtered by a LoRA they recorded, so a result can
come back as the next picture to edit.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import tempfile

from PIL import Image, ImageOps, UnidentifiedImageError

from .. import config as cfg

MAX_UPLOAD_BYTES = 25 * 1024**2
MAX_PICTURE_PIXELS = 32 * 1024**2


def _root(user_id):
    user_key = hashlib.sha256(str(user_id).encode()).hexdigest()[:24]
    return cfg.data_dir() / 'studio_references' / user_key


def picture_url(picture_id):
    return f'/api/studio/pictures/{picture_id}'


def reference_path(user_id, picture_id):
    if not isinstance(picture_id, str) or not re.fullmatch(r'[a-f0-9]{64}', picture_id):
        raise ValueError('Invalid picture')
    path = _root(user_id) / f'{picture_id}.png'
    if not path.is_file() or path.is_symlink():
        raise ValueError('This picture is unavailable. Import it again.')
    return path


def import_picture(user_id, content):
    if not content or len(content) > MAX_UPLOAD_BYTES:
        raise ValueError('Choose an image smaller than 25 MB')
    try:
        with Image.open(io.BytesIO(content)) as source:
            if source.width * source.height > MAX_PICTURE_PIXELS:
                raise ValueError('Pictures must be at most 32 megapixels')
            source.seek(0)
            picture = ImageOps.exif_transpose(source).convert('RGB')
            scale = min(1, 8192 / picture.width, 8192 / picture.height,
                        math.sqrt(16 * 1024**2 / (picture.width * picture.height)))
            picture.thumbnail((max(1, int(picture.width * scale)), max(1, int(picture.height * scale))),
                              Image.Resampling.LANCZOS)
            output = io.BytesIO()
            clean = Image.new('RGB', picture.size)
            clean.paste(picture)
            clean.save(output, format='PNG')
            pixels = output.getvalue()
            width, height = picture.size
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError('Choose a valid PNG, JPEG or WebP image') from exc
    picture_id = hashlib.sha256(pixels).hexdigest()
    root = _root(user_id)
    root.mkdir(parents=True, exist_ok=True)
    destination = root / f'{picture_id}.png'
    if not destination.exists():
        handle, temporary = tempfile.mkstemp(prefix='.upload-', dir=root)
        try:
            with os.fdopen(handle, 'wb') as stream:
                stream.write(pixels)
            os.replace(temporary, destination)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    return {'id': picture_id, 'width': width, 'height': height, 'url': picture_url(picture_id)}


def picture_gallery(user_id, *, lora='', before_id=None, limit=40):
    """The generated-image gallery, filtered by recorded primary or stacked LoRAs."""
    from sqlalchemy import case, cast, Float, func, or_, select
    from ..models import FaceDataset, LoraTestImage as ImageRow
    from .cloud_training import gallery_image
    from .lora_test_studio import _base_model_family

    if len(lora) > 1024 or (before_id is not None and not 0 < before_id < 2**63):
        raise ValueError('Invalid gallery filter')
    query = ImageRow.query.join(FaceDataset, FaceDataset.id == ImageRow.dataset_id).filter(
        FaceDataset.user_id == user_id, ImageRow.status == 'done', ImageRow.filename.isnot(None))
    names = set()
    # Distinct metadata avoids transferring image bodies or loading every image row.
    for checkpoint, strength, raw in query.with_entities(
            ImageRow.checkpoint, ImageRow.strength, ImageRow.extra_loras).distinct():
        if checkpoint and strength != 0 and not _base_model_family(checkpoint):
            names.add(checkpoint.replace('\\', '/'))
        try:
            entries = json.loads(raw or '[]')
        except (ValueError, TypeError):
            entries = []
        for entry in entries if isinstance(entries, list) else []:
            if isinstance(entry, dict) and isinstance(entry.get('filename'), str) and entry['filename']:
                try:
                    if float(entry.get('strength', 1)) == 0:
                        continue
                except (ValueError, TypeError):
                    continue
                names.add(entry['filename'].replace('\\', '/'))
    if lora:
        lora = lora.replace('\\', '/')
        safe_json = case((func.json_valid(ImageRow.extra_loras), ImageRow.extra_loras), else_='[]')
        safe_json = case((func.json_type(safe_json) == 'array', safe_json), else_='[]')
        items = func.json_each(safe_json).table_valued('value', 'type').alias('gallery_lora')
        item = case((items.c.type == 'object', items.c.value), else_='{}')
        extra = select(1).select_from(items).where(
            func.replace(func.json_extract(item, '$.filename'), '\\', '/') == lora,
            cast(func.coalesce(func.json_extract(item, '$.strength'), 1), Float) != 0,
        ).correlate(ImageRow).exists()
        query = query.filter(or_(
            (func.replace(ImageRow.checkpoint, '\\', '/') == lora) & (ImageRow.strength != 0), extra))
    count = query.count()
    if before_id is not None:
        query = query.filter(ImageRow.id < before_id)
    cap = max(1, min(int(limit or 40), 60))
    rows = query.order_by(ImageRow.id.desc()).limit(cap + 1).all()
    more, rows = len(rows) > cap, rows[:cap]
    return {'images': [gallery_image(row) for row in rows], 'count': count,
            'has_more': more, 'next_before_id': rows[-1].id if more else None,
            'loras': [{'filename': name, 'label': Path(name).stem} for name in sorted(names, key=str.casefold)]}
