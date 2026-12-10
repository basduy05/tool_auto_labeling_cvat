"""Offline S4 integrity tests; no pretrained model or GPU inference is claimed."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest
from PIL import Image

from tools.p2.embeddings import (
    ENCODER, REVISION, S3_SHA256, TRANSFORMERS_VERSION, image_reader,
    load_manifest, normalize_vectors, validate_s4, verified_rgb, write_json,
)


def image_data():
    out = BytesIO()
    Image.new('RGB', (12, 8), (40, 80, 120)).save(out, format='JPEG')
    return out.getvalue()


def row(key, raw):
    return {'image_id': key, 'image_path': f'images/100k/train/{key}.jpg',
            'sha256': sha256(raw).hexdigest(), 'image_width': 12, 'image_height': 8}


def test_reader_only_opens_selected_images_never_annotation(tmp_path, monkeypatch):
    raw = image_data()
    record = row('00000001-00000002', raw)
    path = tmp_path / 'source.zip'
    with ZipFile(path, 'w') as z:
        z.writestr('100k/train/00000001-00000002.jpg', raw)
        z.writestr('pal_v223_gt/00000001-00000002.json', '{"secret": true}')
    read_names = []
    original = ZipFile.read

    def tracked(self, name, *args, **kwargs):
        read_names.append(getattr(name, 'filename', name))
        return original(self, name, *args, **kwargs)

    monkeypatch.setattr(ZipFile, 'read', tracked)
    with image_reader(path, [record]) as read:
        with verified_rgb(record, read(record)) as image:
            assert image.size == (12, 8)
    assert read_names == ['100k/train/00000001-00000002.jpg']


def test_duplicate_or_missing_source_images_stop_export(tmp_path):
    raw = image_data()
    record = row('00000001-00000002', raw)
    path = tmp_path / 'duplicate.zip'
    with ZipFile(path, 'w') as z:
        z.writestr('a/train/00000001-00000002.jpg', raw)
        z.writestr('b/train/00000001-00000002.jpg', raw)
    with pytest.raises(ValueError, match='Ambiguous'):
        with image_reader(path, [record]):
            pass
    path = tmp_path / 'missing.zip'
    with ZipFile(path, 'w') as z:
        z.writestr('train/other.jpg', raw)
    with pytest.raises(ValueError, match='missing required'):
        with image_reader(path, [record]):
            pass


def test_hash_and_geometry_checked_before_processing():
    raw = image_data()
    record = row('00000001-00000002', raw)
    with pytest.raises(ValueError, match='SHA mismatch'):
        verified_rgb(record, raw + b'changed')
    record['image_width'] = 13
    with pytest.raises(ValueError, match='dimensions mismatch'):
        verified_rgb(record, raw)


def test_normalization_rejects_invalid_features():
    vectors = normalize_vectors(np.array([[3, 4], [8, 6]], dtype=np.float32))
    assert np.allclose(np.linalg.norm(vectors, axis=1), 1)
    assert vectors.dtype == np.float32
    with pytest.raises(ValueError, match='Zero encoder'):
        normalize_vectors(np.zeros((1, 768), dtype=np.float32))
    with pytest.raises(ValueError, match='Nonfinite'):
        normalize_vectors(np.array([[np.nan, 1]], dtype=np.float32))


def test_wrong_s3_stops_before_any_model_download(tmp_path):
    path = tmp_path / 'split_manifest.jsonl'
    path.write_text('{}\n', encoding='utf-8')
    with pytest.raises(ValueError, match='Wrong S3'):
        load_manifest(path)


def test_saved_s4_detects_row_order_and_vector_corruption(tmp_path):
    records = [row('00000001-00000002', image_data()), row('00000003-00000004', image_data())]
    vectors = np.zeros((2, 768), dtype=np.float32)
    vectors[0, 0] = vectors[1, 1] = 1
    np.save(tmp_path / 'embeddings.npy', vectors)
    write_json(tmp_path / 'encoder_preprocessing.json', {'size': 224})
    meta = {'schema_version': 'm31.pal.embeddings.v1', 'is_fixture': False, 'embedding_set_id': 'unit-test-only',
            'encoder_id': ENCODER, 'encoder_revision': REVISION, 'dimension': 768, 'dtype': 'float32',
            'normalized': True, 'embedding_sha256': sha256((tmp_path / 'embeddings.npy').read_bytes()).hexdigest(),
            'image_ids': [r['image_id'] for r in records], 'image_sha256s': [r['sha256'] for r in records],
            'extensions': {'split_manifest_sha256': S3_SHA256, 'gt_read': False, 'image_hashes_verified': 2,
                           'pooling': 'last_hidden_state_cls', 'use_fast_processor': False,
                           'transformers_version': TRANSFORMERS_VERSION,
                           'processor_config_sha256': sha256((tmp_path / 'encoder_preprocessing.json').read_bytes()).hexdigest()}}
    schema = Path(__file__).resolve().parents[1] / 'm31/schema/pal_v1/s4_embeddings.schema.json'
    write_json(tmp_path / 'embedding_ids.json', meta)
    assert validate_s4(tmp_path, records, schema)['status'] == 'passed'
    meta['image_ids'].reverse()
    write_json(tmp_path / 'embedding_ids.json', meta)
    with pytest.raises(ValueError, match='ID order'):
        validate_s4(tmp_path, records, schema)
    meta['image_ids'].reverse()
    write_json(tmp_path / 'embedding_ids.json', meta)
    vectors[0] *= 2
    np.save(tmp_path / 'embeddings.npy', vectors)
    with pytest.raises(ValueError, match='file hash mismatch'):
        validate_s4(tmp_path, records, schema)
    meta['embedding_sha256'] = sha256((tmp_path / 'embeddings.npy').read_bytes()).hexdigest()
    write_json(tmp_path / 'embedding_ids.json', meta)
    with pytest.raises(ValueError, match='not L2 normalized'):
        validate_s4(tmp_path, records, schema)
