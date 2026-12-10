"""Export real, per-image frozen ViT S4; never open annotation/GT files."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import platform
import re
import time
from zipfile import ZipFile, ZIP_DEFLATED

import jsonschema
import numpy as np
from PIL import Image, __version__ as PILLOW_VERSION

ENCODER = 'google/vit-base-patch16-224'
REVISION = '3f49326eb077187dfe1c2a2bb15fbd74e6ab91e3'
TRANSFORMERS_VERSION = '4.57.3'
S3_SHA256 = '090643b3b9f373af40ca0870e1f6895baa7c34c555b6fb13d49e4c7fa85f0676'
DIMENSION = 768


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    h = sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2,
                                    allow_nan=False) + '\n', encoding='utf-8', newline='\n')


def load_manifest(path):
    raw = Path(path).read_bytes()
    require(sha256(raw).hexdigest() == S3_SHA256, 'Wrong S3: use original P4 revision 4af1fc3')
    rows = [json.loads(line) for line in raw.decode('utf-8').splitlines() if line.strip()]
    require(len(rows) == 11500, 'S4 requires all 11,500 S3 images')
    require(len({r['image_id'] for r in rows}) == len(rows), 'Duplicate S3 ID')
    require({s: sum(r['split'] == s for r in rows) for s in ('pool', 'calib', 'test')}
            == {'pool': 10000, 'calib': 500, 'test': 1000}, 'Wrong split counts')
    require(all(not r['is_fixture'] for r in rows), 'Fixture is not a real S4 source')
    return sorted(rows, key=lambda r: r['image_id'])


def image_relative_path(row):
    key = row['image_id']
    require(re.fullmatch(r'[0-9a-f]{8}-[0-9a-f]{8}', key) is not None, 'Unsafe image ID')
    parts = PurePosixPath(row['image_path']).parts
    require(len(parts) >= 2 and parts[-2] in ('train', 'val') and parts[-1] == key + '.jpg',
            'Unsupported source image path: ' + key)
    return parts[-2] + '/' + parts[-1]


@contextmanager
def image_reader(source, rows):
    """Read only exact S3 image paths, from an expanded images/100k root or ZIP."""
    source = Path(source).resolve()
    if source.is_dir():
        def read(row):
            path = (source / image_relative_path(row)).resolve()
            require(path.is_relative_to(source) and path.is_file(), 'Missing image: ' + row['image_id'])
            return path.read_bytes()
        yield read
    else:
        with ZipFile(source) as archive:
            needed = {image_relative_path(r) for r in rows}
            index = {}
            for entry in archive.infolist():
                parts = PurePosixPath(entry.filename).parts
                if entry.is_dir() or len(parts) < 2:
                    continue
                tail = '/'.join(parts[-2:])
                if tail in needed:
                    require(tail not in index, 'Ambiguous ZIP image: ' + tail)
                    require(not PurePosixPath(entry.filename).is_absolute() and '..' not in parts
                            and '\\' not in entry.filename, 'Unsafe image ZIP entry')
                    index[tail] = entry
            require(set(index) == needed, 'Image ZIP missing required S3 images: '
                    + ', '.join(sorted(needed - set(index))[:5]))
            yield lambda row: archive.read(index[image_relative_path(row)])


def verified_rgb(row, raw):
    require(sha256(raw).hexdigest() == row['sha256'], 'S3 image SHA mismatch: ' + row['image_id'])
    with Image.open(BytesIO(raw)) as image:
        require(image.size == (row['image_width'], row['image_height']),
                'S3 image dimensions mismatch: ' + row['image_id'])
        image.load()
        return image.convert('RGB')


def normalize_vectors(vectors):
    require(vectors.dtype == np.float32 and vectors.ndim == 2, 'Expected float32 N by D vectors')
    require(np.isfinite(vectors).all(), 'Nonfinite encoder output')
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    require(np.all(norms > 1e-12), 'Zero encoder vector')
    return np.ascontiguousarray(vectors / norms, dtype=np.float32)


def validate_s4(output, rows, schema_path):
    output = Path(output)
    meta = json.loads((output / 'embedding_ids.json').read_text(encoding='utf-8'))
    schema = json.loads(Path(schema_path).read_text(encoding='utf-8'))
    jsonschema.Draft202012Validator(schema).validate(meta)
    require(meta['is_fixture'] is False, 'Fixture output is not a real S4')
    require(meta['encoder_id'] == ENCODER and meta['encoder_revision'] == REVISION, 'Encoder changed')
    require(meta['dimension'] == DIMENSION, 'Wrong feature dimension')
    require(meta['image_ids'] == [r['image_id'] for r in rows], 'S4 ID order differs from S3')
    require(meta['image_sha256s'] == [r['sha256'] for r in rows], 'S4 image hashes differ from S3')
    ext = meta['extensions']
    require(ext.get('split_manifest_sha256') == S3_SHA256 and ext.get('gt_read') is False,
            'S4 source binding/GT declaration mismatch')
    require(ext.get('image_hashes_verified') == len(rows), 'Incomplete image verification')
    require(ext.get('pooling') == 'last_hidden_state_cls' and ext.get('use_fast_processor') is False
            and ext.get('transformers_version') == TRANSFORMERS_VERSION, 'Feature protocol changed')
    require(digest(output / 'embeddings.npy') == meta['embedding_sha256'], 'Embedding file hash mismatch')
    vectors = np.load(output / 'embeddings.npy', allow_pickle=False)
    require(vectors.dtype == np.float32 and vectors.shape == (len(rows), DIMENSION), 'Wrong NPY dtype/shape')
    require(np.isfinite(vectors).all(), 'Nonfinite saved embedding')
    require(np.allclose(np.linalg.norm(vectors, axis=1), 1.0, atol=1e-4), 'Rows are not L2 normalized')
    require(digest(output / 'encoder_preprocessing.json') == ext['processor_config_sha256'],
            'Processor configuration hash mismatch')
    return {'status': 'passed', 'images': len(rows), 'dimension': DIMENSION, 'dtype': 'float32',
            'normalized': True, 'embedding_sha256': meta['embedding_sha256'],
            'split_manifest_sha256': S3_SHA256, 'gt_read': False}


def package_s4(output):
    output = Path(output)
    archive_path = output.parent / 'P2_S4_ViT_11500.zip'
    names = ('embeddings.npy', 'embedding_ids.json', 'encoder_preprocessing.json',
             's4_validation_report.json', 's4_run.json')
    require(all((output / name).is_file() for name in names), 'Incomplete S4 handoff')
    with ZipFile(archive_path, 'w', ZIP_DEFLATED) as archive:
        for name in names:
            archive.write(output / name, name)
    return archive_path


def export_s4(s3, images, output, schema, batch_size=32):
    rows = load_manifest(s3)
    output = Path(output).resolve()
    require(isinstance(batch_size, int) and 1 <= batch_size <= 128, 'Invalid embedding batch size')
    if output.exists():
        require((output / 's4_run.json').is_file(), 'Incomplete output exists; preserve it and choose another output')
        old = json.loads((output / 's4_run.json').read_text(encoding='utf-8'))
        require(old.get('status') == 'completed', 'Earlier S4 run failed/incomplete; preserve logs and use a new output')
        report = validate_s4(output, rows, schema)
        write_json(output / 's4_validation_report.json', report)
        print('Existing S4 validated; no embedding computation repeated.', flush=True)
        return package_s4(output)

    import torch
    import transformers
    from huggingface_hub import hf_hub_download
    from transformers import ViTImageProcessor, ViTModel

    require(transformers.__version__ == TRANSFORMERS_VERSION, 'Install pinned transformers==' + TRANSFORMERS_VERSION)
    require(torch.cuda.is_available(), 'Enable Kaggle GPU before extracting 11,500 embeddings')
    torch.manual_seed(31)
    torch.backends.cuda.matmul.allow_tf32 = False
    torch.backends.cudnn.allow_tf32 = False
    device = torch.device('cuda:0')
    output.mkdir(parents=True)
    started = time.perf_counter()
    run = {'status': 'running', 'encoder_id': ENCODER, 'encoder_revision': REVISION,
           'split_manifest_sha256': S3_SHA256, 'images': len(rows), 'batch_size': batch_size,
           'device': torch.cuda.get_device_name(0), 'torch_version': torch.__version__,
           'transformers_version': transformers.__version__, 'numpy_version': np.__version__,
           'pillow_version': PILLOW_VERSION, 'python_version': platform.python_version(),
           'gt_read': False, 'train_or_finetune_encoder': False, 'image_hashes_verified': 0}
    write_json(output / 's4_run.json', run)
    try:
        processor = ViTImageProcessor.from_pretrained(ENCODER, revision=REVISION, use_fast=False)
        processor_config = processor.to_dict()
        write_json(output / 'encoder_preprocessing.json', processor_config)
        weights = hf_hub_download(ENCODER, filename='model.safetensors', revision=REVISION)
        run['encoder_weights_sha256'] = digest(weights)
        model = ViTModel.from_pretrained(ENCODER, revision=REVISION, use_safetensors=True,
                                        add_pooling_layer=False, attn_implementation='eager')
        model = model.to(device).eval()
        require(model.config.hidden_size == DIMENSION, 'ViT dimension changed')
        for parameter in model.parameters():
            parameter.requires_grad_(False)
        vectors = np.empty((len(rows), DIMENSION), dtype=np.float32)
        with image_reader(images, rows) as read, torch.inference_mode():
            for start in range(0, len(rows), batch_size):
                batch_rows = rows[start:start + batch_size]
                rgb = [verified_rgb(row, read(row)) for row in batch_rows]
                try:
                    inputs = processor(images=rgb, return_tensors='pt')
                    inputs = {k: v.to(device) for k, v in inputs.items()}
                    # CLS features after the final encoder layer; no classifier logits, AMP or dataset fitting.
                    result = model(**inputs).last_hidden_state[:, 0, :].float().cpu().numpy()
                    vectors[start:start + len(batch_rows)] = normalize_vectors(result)
                finally:
                    for image in rgb:
                        image.close()
                run['image_hashes_verified'] = start + len(batch_rows)
                if start == 0 or run['image_hashes_verified'] % (batch_size * 10) == 0 or start + batch_size >= len(rows):
                    print(f"S4: {run['image_hashes_verified']}/{len(rows)} images verified + embedded", flush=True)
                    write_json(output / 's4_run.json', run)
        np.save(output / 'embeddings.npy', vectors, allow_pickle=False)
        meta = {'schema_version': 'm31.pal.embeddings.v1', 'is_fixture': False,
                'embedding_set_id': 'bdd-v223-' + S3_SHA256[:12] + '-vit-cls-' + REVISION[:12],
                'encoder_id': ENCODER, 'encoder_revision': REVISION, 'dimension': DIMENSION,
                'dtype': 'float32', 'normalized': True, 'embedding_sha256': digest(output / 'embeddings.npy'),
                'image_ids': [r['image_id'] for r in rows], 'image_sha256s': [r['sha256'] for r in rows],
                'extensions': {'split_manifest_sha256': S3_SHA256, 'pooling': 'last_hidden_state_cls',
                               'use_fast_processor': False, 'transformers_version': TRANSFORMERS_VERSION,
                               'processor_config_sha256': digest(output / 'encoder_preprocessing.json'),
                               'encoder_weights_sha256': run['encoder_weights_sha256'],
                               'image_hashes_verified': len(rows), 'gt_read': False,
                               'sort_order': 'image_id_ascending', 'split_counts': {'pool': 10000, 'calib': 500, 'test': 1000},
                               'test_usage': 'per-image feature export only; exclude Test from PAL/Entropy acquisition'}}
        write_json(output / 'embedding_ids.json', meta)
        report = validate_s4(output, rows, schema)
        write_json(output / 's4_validation_report.json', report)
        run.update(status='completed', embedding_sha256=meta['embedding_sha256'],
                   seconds=time.perf_counter() - started)
        write_json(output / 's4_run.json', run)
        return package_s4(output)
    except Exception as exc:
        run.update(status='failed', error=str(exc), seconds=time.perf_counter() - started)
        write_json(output / 's4_run.json', run)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--s3', required=True, type=Path)
    parser.add_argument('--images', required=True, type=Path, help='Original image ZIP or expanded images/100k root')
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--schema', required=True, type=Path)
    parser.add_argument('--batch-size', type=int, default=32)
    args = parser.parse_args()
    print('S4 download:', export_s4(args.s3, args.images, args.output, args.schema, args.batch_size), flush=True)


if __name__ == '__main__':
    main()
