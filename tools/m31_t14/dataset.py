"""Offline T14 join, selecting Calib/Tune before inspecting target values."""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path

from detector_adapter import supported_classes_for_scope

from m31_core.conformal import nonnegative
from m31_core.features import extract_features
from m31_core.metadata import load_metadata_manifest, join_metadata
from m31_core.router_rules import _strict_prediction
from tools.m31_t13.dataset import index_rows, read_rows, sha


def split_audit(manifest_rows, pilot_rows):
    """Audit identity only. Never infer exchangeability from disjointness."""
    groups = {s: [] for s in ('MetaTrain', 'Tune', 'Calib', 'Test')}
    for row in manifest_rows:
        if row.get('split') not in ('MetaTrain', 'Tune', 'Calib', 'Test'):
            raise ValueError('Unknown development split')
        groups.setdefault(row['split'], []).append(row)
    groups['Pilot'] = list(pilot_rows)
    if set(groups) != {'MetaTrain', 'Tune', 'Calib', 'Test', 'Pilot'}:
        raise ValueError('Missing split registry group')
    for split, rows in groups.items():
        for field in ('image_id', 'image_sha256', 'scene_id'):
            if any(not isinstance(r.get(field), str) or not r[field] for r in rows):
                raise ValueError('Missing split identity: ' + split + ':' + field)
        for field in ('image_id', 'image_sha256'):
            if len({r[field] for r in rows}) != len(rows):
                raise ValueError('Duplicate identity within split: ' + split + ':' + field)
    pairs = []
    names = list(groups)
    for i, left in enumerate(names):
        for right in names[i + 1:]:
            for field in ('image_id', 'image_sha256', 'scene_id'):
                overlap = sorted({r[field] for r in groups[left]} & {r[field] for r in groups[right]})
                if overlap:
                    pairs.append({'left': left, 'right': right, 'field': field, 'values': overlap})
    return {'counts': {k: len(v) for k, v in groups.items()}, 'overlaps': pairs,
            'independent_by_recorded_identity': not pairs,
            'interpretation': 'Disjoint declared identities are necessary, not proof of exchangeability.'}


def load_partitions(predictions, manifest, targets, pilot, selected, rules):
    expected = selected['provenance']['hashes']
    actual = {k: sha(p) for k, p in {'prelabels': predictions, 'manifest': manifest, 'targets': targets}.items()}
    for name, digest in actual.items():
        if digest != expected[name]:
            raise ValueError('T13 pinned input hash mismatch: ' + name)
    records = index_rows(manifest)
    audit = split_audit(records.values(), list(read_rows(pilot)))
    safe_meta = load_metadata_manifest(manifest)
    wanted = {k for k, r in records.items() if r['split'] in ('Calib', 'Tune')}
    preds = {}
    seen_predictions = set()
    for pred in read_rows(predictions):
        key = pred.get('image_id')
        if key not in records or key in seen_predictions:
            raise ValueError('Unknown/duplicate prediction ID')
        seen_predictions.add(key)
        if key in wanted:
            preds[key] = pred
    if seen_predictions != set(records):
        raise ValueError('Prediction coverage mismatch')
    labels = {}
    seen = set()
    skipped = Counter()
    for target in read_rows(targets):
        key = target.get('image_id')
        if key not in records or key in seen:
            raise ValueError('Unknown/duplicate target ID')
        seen.add(key)
        split = records[key]['split']
        if target.get('split') != split:
            raise ValueError('Target split mismatch')
        if split not in ('Calib', 'Tune'):
            skipped[split] += 1
            continue  # Never inspect holdout target values.
        labels[key] = target
    if seen != set(records) or set(labels) != wanted:
        raise ValueError('Target coverage mismatch')
    identity = selected['provenance']['detector_identity']
    ds = {'Calib': [], 'Tune': []}
    for key in sorted(wanted):
        pred, target, record = preds[key], labels[key], records[key]
        _strict_prediction(pred)
        if pred['image_hash'] != record['image_sha256']:
            raise ValueError('Image hash mismatch')
        if any(pred[field] != identity[field] for field in ('model_resolved', 'weights_sha256', 'scope_id', 'inference_config')):
            raise ValueError('Frozen detector/config mismatch')
        if any(not b['in_supported_scope'] for b in pred['boxes']):
            raise ValueError('Prediction contains out-of-scope classes: ' + key)
        if target['scene_id'] != record['scene_id'] or target['gt_sha256'] != record['gt_sha256']:
            raise ValueError('GT/scene provenance mismatch')
        if (target['detector_id'] != identity['model_resolved'] or target['checkpoint_sha256'] != identity['weights_sha256'] or
                target['supported_classes'] != sorted(supported_classes_for_scope(identity['scope_id']))):
            raise ValueError('Target detector/class scope mismatch')
        if target['matching_policy'] != {'pair_iou': .5, 'keep_iou': .75}:
            raise ValueError('Matching target version mismatch')
        if target.get('needs_adjudication'):
            raise ValueError('Unresolved target adjudication: ' + key)
        # eligible_for_fit is a MetaTrain flag, never a Calib/Tune exclusion rule.
        ops = target['operations']
        counts = Counter(op['kind'] for op in ops)
        if counts != Counter(target['counts']) or any(k not in {'TP', 'add', 'delete', 'resize', 'relabel', 'both'} for k in counts):
            raise ValueError('Invalid operation counts')
        if sorted(op['pred_index'] for op in ops if 'pred_index' in op) != list(range(len(pred['boxes']))):
            raise ValueError('Prediction operation alignment mismatch')
        burden = sum(counts[k] for k in ('add', 'delete', 'resize', 'relabel')) + 2 * counts['both']
        if burden != target['B_full']:
            raise ValueError('B_full formula mismatch')
        bfull = nonnegative(target['B_full'], 'B_full')
        ngt = nonnegative(target['N_GT_supported'], 'N_GT_supported')
        metadata, reasons = join_metadata(pred, safe_meta)
        if reasons:
            raise ValueError('Metadata join identity mismatch')
        features = extract_features(pred, metadata, rules)
        metadata_issues = [f for f in rules['metadata']['required'] if (metadata or {}).get(f) not in rules['metadata']['allowed'][f]]
        ds[record['split']].append({'image_id': key, 'prediction': pred, 'metadata': metadata,
                                    'features': features, 'B_full': bfull, 'N_GT_supported': ngt,
                                    'metadata_issues': metadata_issues})
    audit.update(input_hashes=actual, pilot_manifest_sha256=sha(pilot),
                 labels_skipped=dict(skipped), excluded_calib=[], excluded_tune=[],
                 metadata_issues={s: [{'image_id': r['image_id'], 'fields': r['metadata_issues']} for r in rs if r['metadata_issues']] for s, rs in ds.items()})
    return ds, audit
