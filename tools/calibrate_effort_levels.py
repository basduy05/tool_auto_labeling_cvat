"""Freeze a shared display scale from correction predictions on Calib; never open GT.

This selects magnitude bands, not independently validated effort or measured time.
Frozen ACE expected_fp policies and correction artifacts are never modified.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
from autocvat.services import effort_level as E
from m31_core.correction import CorrectionEstimator
from m31_core.correction.estimator import file_sha, identity


def calibrate(bundle, estimator_path, clc_path, expected_images=500):
    bundle = Path(bundle)
    manifest_path = bundle / 'contract_manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    split_path, predictions_path = bundle / 'split_manifest.jsonl', bundle / 'predictions.jsonl'
    selected = {}
    with split_path.open(encoding='utf-8') as handle:
        for line in handle:
            row = json.loads(line)
            if row.get('split') == 'calib':
                iid = row['image_id']
                if iid in selected:
                    raise ValueError('Duplicate Calib image ID')
                selected[iid] = row['sha256']
    if len(selected) != expected_images:
        raise ValueError(f'Expected {expected_images} Calib images, got {len(selected)}')
    estimator = CorrectionEstimator.load(estimator_path, identity(manifest, file_sha(clc_path)))
    totals = {}
    with predictions_path.open(encoding='utf-8') as handle:
        for line in handle:
            row = json.loads(line)
            iid = row['image_id']
            if iid not in selected:
                continue
            if iid in totals or row.get('image_sha256') != selected[iid]:
                raise ValueError('Calib prediction duplicate/hash mismatch')
            total = E.total_units(estimator.predict(row))
            if total is None:
                raise ValueError('Calib image lacks a complete correction estimate: ' + iid)
            totals[iid] = total
    if set(totals) != set(selected):
        raise ValueError('Missing Calib predictions')
    t50, t85 = map(float, np.quantile(list(totals.values()), [.5, .85], method='linear'))
    policy = {'schema_version':E.SCHEMA, 'metric':'total_edit_units', 'unit':'t04_edit_unit',
              'formula':'delete_boxes + relabel_operations + resize_operations + add_boxes',
              'thresholds':{'t50':t50, 't85':t85}, 'levels':{'low':'< t50','medium':'[t50, t85)','high':'>= t85'},
              'status':'development_calib_only', 'validated':False,
              'provenance':{'scope':'Calib', 'n_images':len(totals), 'quantiles':[.5,.85], 'quantile_method':'linear',
                            'reference_distribution':'correction_estimator_predictions', 'gt_files_opened':0,
                            'test_used':False, 'estimator_artifact_id':estimator.data['artifact_id'],
                            'estimator_sha256':file_sha(estimator_path), 'clc_sha256':file_sha(clc_path),
                            'manifest_sha256':file_sha(manifest_path), 'split_manifest_sha256':file_sha(split_path),
                            'predictions_sha256':file_sha(predictions_path), 'calib_ids_sha256':E.digest(sorted(totals)),
                            'calib_totals_sha256':E.digest(totals)},
              'calib_distribution':{'min':min(totals.values()), 'max':max(totals.values()),
                                    'level_counts':dict(Counter('low' if v<t50 else 'medium' if v<t85 else 'high' for v in totals.values()))},
              'note':'Shared magnitude scale for estimated total edit units. Calib prediction quantiles do not validate correctness or minutes; annotation-reference counts are an alternative experimental estimate on this same scale.'}
    policy['policy_id'] = E.digest(policy)
    return E.verify(policy)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bundle', type=Path, required=True)
    p.add_argument('--estimator', type=Path, required=True)
    p.add_argument('--clc', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    if args.output.exists():
        p.error('Output exists; preserve the frozen display policy and choose a new path.')
    policy = calibrate(args.bundle, args.estimator, args.clc)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(policy, ensure_ascii=False, indent=2, allow_nan=False)+'\n', encoding='utf-8')
    print(json.dumps({'policy_id':policy['policy_id'], 'thresholds':policy['thresholds'],
                      'calib_distribution':policy['calib_distribution'], 'gt_files_opened':0}, ensure_ascii=False))


if __name__ == '__main__':
    main()
