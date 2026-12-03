"""Whitelist T-02 metadata; never open GT paths or pass full manifests to core."""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any

DEVELOPMENT_SPLITS = ('MetaTrain', 'Tune')


def load_metadata_manifest(path: str | Path) -> dict[str, dict[str, Any]]:
    rows = {}
    for line in Path(path).read_text(encoding='utf-8-sig').splitlines():
        if not line.strip(): continue
        record = json.loads(line)
        image_id = record.get('image_id')
        if not isinstance(image_id, str) or not image_id or image_id in rows:
            raise ValueError('Missing/duplicate image_id in metadata manifest')
        attrs = record.get('attributes')
        metadata = {field: attrs.get(field) for field in ('weather', 'scene', 'timeofday')} if isinstance(attrs, dict) else None
        rows[image_id] = {'image_id': image_id, 'image_sha256': record.get('image_sha256'),
                          'split': record.get('split'), 'image_metadata': metadata}
    return rows


def join_metadata(prediction: Any, rows: dict[str, dict[str, Any]]) -> tuple[Any, list[str]]:
    if not isinstance(prediction, dict): return None, ['invalid_input']
    image_id = prediction.get('image_id')
    if not isinstance(image_id, str): return None, ['invalid_input']
    record = rows.get(image_id)
    if record is None: return None, ['metadata_image_id_not_found']
    if record['image_sha256'] != prediction.get('image_hash'):
        return None, ['metadata_image_hash_mismatch']
    return record['image_metadata'], []
