"""Build one immutable T14 candidate from frozen T13; never evaluate Test/Pilot."""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import csv
import json
from pathlib import Path

import numpy as np

from m31_core.conformal import fit_calibration, predict_interval
from m31_core.features import canonical_digest
from m31_core.ml_estimator import load_estimator
from m31_core.release import apply_policy, load_release
from m31_core.router_rules import load_rules, rules_digest
from tools.m31_t13.dataset import sha
from tools.m31_t14.dataset import load_partitions

ROOT = Path(__file__).resolve().parents[2]
STATUS = 'candidate_pending_T13_and_T14_peer_review'


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def dump(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8', newline='\n')


def dump_rows(path, rows):
    Path(path).write_text(''.join(json.dumps(r, ensure_ascii=False, allow_nan=False) + '\n' for r in rows), encoding='utf-8', newline='\n')


def validate_plan(plan):
    if (plan.get('schema_version') != 'm31.t14.plan.v1' or plan.get('coverage_level') != .90 or
            type(plan.get('min_calib_samples')) is not int or plan['min_calib_samples'] < 1 or
            plan.get('calibration_domain', {}).get('scope_id') != 'bdd10'):
        raise ValueError('Invalid T14 experiment plan')
    candidates = plan['policy']['candidate_max_upper_to_estimated_manual_ratio']
    if not isinstance(candidates, list) or not candidates or candidates[0] is not None:
        raise ValueError('Manual fallback candidate is required')
    numbers = candidates[1:]
    if any(isinstance(x, bool) or not isinstance(x, (int, float)) or not 0 < x <= 1 for x in numbers) or len(set(numbers)) != len(numbers):
        raise ValueError('Invalid policy candidate ratios')
    if plan['review']['automatic_human_approval'] is not False:
        raise ValueError('Human review must not be automatically fabricated')


def make_policy(ratio, calibration, rules, plan_hash):
    p = {'schema_version': 'm31.policy.v1', 'status': STATUS,
         'freeze_state': 'frozen_candidate', 'selection_split': 'Tune',
         'scope_id': 'bdd10', 'routes': ['Full-assisted', 'Hybrid-assisted', 'Manual'],
         'calibration_id': calibration['calibration_id'],
         'estimator_id': calibration['estimator_id'], 'estimator_sha256': calibration['estimator_sha256'],
         'rules_sha256': rules_digest(rules), 'thresholds': deepcopy(rules),
         'max_upper_to_estimated_manual_ratio': ratio,
         'qc_required': True, 'fallback': 'Manual', 'plan_sha256': plan_hash,
         'priority': ['T13 invalid/detector/metadata/scope guards', 'calibration compatibility', 'upper burden guard', 'retain existing Full/Hybrid; never promote Manual'],
         'box_score_semantics': 'Uncalibrated classifier P(TP) estimate. B_full conformal does not calibrate box probability.',
         'cost_proxy_limits': 'Tune unfiltered prelabels operations only; no actual time, QC, applied filtering or human edit simulation.',
         'Nhat_limit': 'Point estimate, not a calibrated manual cost bound.',
         'unsupported_scope': 'Manual; never reuse BDD10 calibration on COCO7 or changed detector/config.'}
    p['policy_id'] = 'policy_' + canonical_digest(p)[:20]
    return p


def choose_policy(comparison):
    # Higher proxy gain, fewer assisted cases, then smaller ratio (None=0).
    return min(comparison, key=lambda r: (-r['sum_edit_gain_proxy'], r['assisted_images'], r['ratio'] or 0))


def build(args):
    plan = load(args.plan)
    validate_plan(plan)
    plan_hash = canonical_digest(plan)
    selected = load(ROOT / plan['estimator_selection'])
    model_path = ROOT / plan['artifact']
    model = load_estimator(model_path)
    if model.artifact_sha256 != selected['artifact_sha256'] or model.bundle['estimator_id'] != selected['estimator_id']:
        raise ValueError('T13 selection/artifact mismatch')
    if selected['model_mode'] != 'ml' or model.bundle['model_mode'] != 'ml':
        raise ValueError('This T14 runner calibrates the selected ML predictor only; rules require explicit compatible predictor or uncalibrated fallback')
    rules = load_rules()
    out = Path(args.out)
    # Never overwrite an existing calibration, including a failed run's audit.
    out.mkdir(parents=True, exist_ok=False)
    started = datetime.now(timezone.utc).isoformat()
    source_files = ['m31_core/conformal.py', 'm31_core/release.py', 'tools/m31_t14/run.py', 'tools/m31_t14/dataset.py']
    source_hashes = {p: sha(ROOT / p) for p in source_files}
    execution = {'started_at_utc': started, 'status': 'started', 'plan': plan,
                 'plan_sha256': plan_hash, 'source_sha256': source_hashes,
                 'T13_selection_sha256': sha(ROOT / plan['estimator_selection']),
                 'review_status': STATUS, 'holdout_metrics_accessed': False}
    dump(out / 'execution_plan.json', execution)
    ds, audit = load_partitions(args.predictions, args.manifest, args.targets, args.pilot, selected, rules)
    # Offline point predictions use exactly max(0, frozen regressor(features)).
    # Unknown metadata remains encoded, never dropped just because route=Manual.
    cal_points = (np.maximum(0, model.bundle['models']['regressor'].predict([r['features']['image'] for r in ds['Calib']]))
                  if ds['Calib'] else np.empty((0, 2)))
    calibration = fit_calibration([r['B_full'] for r in ds['Calib']], cal_points[:, 0].tolist(),
                                  independent=audit['independent_by_recorded_identity'], min_samples=plan['min_calib_samples'])
    calibration.update(estimator_id=selected['estimator_id'], estimator_sha256=model.artifact_sha256,
                       feature_schema_sha256=selected['feature_schema_sha256'],
                       rules_sha256=rules_digest(rules), detector_identity=model.bundle['detector_identity'],
                       n_candidate=len(ds['Calib']), exclusions=[], domain=plan['calibration_domain'],
                       target_policy={'pair_iou': .5, 'keep_iou': .75, 'add': 1, 'delete': 1, 'resize': 1, 'relabel': 1, 'both': 2},
                       input_hashes=audit['input_hashes'], split_audit=audit,
                       plan_sha256=plan_hash, created_at_utc=started,
                       release_review_status=STATUS)
    calibration['calibration_id'] = 'cal_' + canonical_digest(calibration)[:20]
    residuals = []
    for row, point in zip(ds['Calib'], cal_points):
        residuals.append({'image_id': row['image_id'], 'split': 'Calib', 'B_full': row['B_full'],
                          'Bhat': float(point[0]), 'residual': abs(row['B_full'] - float(point[0])),
                          'metadata_issues': row['metadata_issues'],
                          'interval': predict_interval(float(point[0]), calibration)})
    if not ds['Tune']:
        raise ValueError('Tune is required to freeze the policy')
    bases = [model.audit(r['prediction'], image_metadata=r['metadata']) for r in ds['Tune']]
    # Defend parity between offline calibration predictor and real runtime.
    tune_points = np.maximum(0, model.bundle['models']['regressor'].predict([r['features']['image'] for r in ds['Tune']]))
    for base, point in zip(bases, tune_points):
        if base['expected_edit_burden'] is not None and not np.allclose([base['expected_edit_burden'], base['estimated_n_gt_supported']], point, rtol=0, atol=1e-9):
            raise ValueError('Frozen runtime/offline predictor drift')
    comparison, policies = [], {}
    for ratio in plan['policy']['candidate_max_upper_to_estimated_manual_ratio']:
        policy = make_policy(ratio, calibration, rules, plan_hash)
        policies[policy['policy_id']] = policy
        outputs = [apply_policy(b, calibration, policy) for b in bases]
        assisted = [(r, o) for r, o in zip(ds['Tune'], outputs) if o['route'] != 'Manual']
        gain = sum(r['N_GT_supported'] - r['B_full'] for r, _ in assisted)
        comparison.append({'policy_id': policy['policy_id'], 'ratio': ratio, 'tune_images': len(outputs),
                           'assisted_images': len(assisted), 'sum_edit_gain_proxy': gain,
                           'mean_edit_gain_proxy_all_tune': gain / len(outputs),
                           'negative_gain_assisted_images': sum(r['N_GT_supported'] < r['B_full'] for r, _ in assisted),
                           'routes': dict(Counter(o['route'] for o in outputs))})
    chosen = choose_policy(comparison)
    policy = policies[chosen['policy_id']]
    dump(out / 'calibration.json', calibration)
    dump(out / 'policy.json', policy)
    dump(out / 'split_audit.json', audit)
    dump_rows(out / 'calib_residuals.jsonl', residuals)
    dump(out / 'tune_policy_selection.json', {'status': STATUS, 'split': 'Tune', 'candidates': comparison,
                                             'selected_policy_id': policy['policy_id'], 'plan_sha256': plan_hash,
                                             'selection_rule': plan['policy']['selection'],
                                             'not_measured': ['Test coverage', 'Pilot', 'actual edits', 'QC cost', 'seconds/time saved']})
    # CSV is a plain technical export, not a formatted/edited workbook.
    with (out / 'tune_policy_comparison.csv').open('w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(comparison[0]))
        w.writeheader()
        w.writerows(comparison)
    release = {'schema_version': 'm31.release_manifest.v1', 'release_id': plan['experiment_id'] + '_' + calibration['calibration_id'][4:],
               'status': STATUS, 'created_at_utc': started, 'calibration_status': calibration['status'],
               'estimator': {'id': selected['estimator_id'], 'sha256': model.artifact_sha256,
                             'selection_sha256': sha(ROOT / plan['estimator_selection']),
                             'feature_schema_sha256': selected['feature_schema_sha256']},
               'detector': model.bundle['detector_identity'], 'scope_id': 'bdd10', 'policy_id': policy['policy_id'],
               'schema': {'version': 'm31.core_output.v1', 'path': 'm31/schema/m31_core_output.schema.json',
                          'sha256': sha(ROOT / 'm31/schema/m31_core_output.schema.json')},
               'artifacts': {name: {'sha256': sha(out / name)} for name in ('calibration.json', 'policy.json')},
               'source_sha256': {p: source_hashes[p] for p in ('m31_core/conformal.py', 'm31_core/release.py')},
               'producer_source_sha256': source_hashes, 'plan_sha256': plan_hash,
               'dependency_versions': selected['versions'], 'target_inputs': audit['input_hashes'],
               'review': {'T13': selected['release_status'], 'T14': 'not_received', 'automatic_approval': False},
               'integration': 'T15_pending; opt-in shared-core consumer only; no API/CLI/widget deployment',
               'independent_evaluation': 'T16_pending; no Test/Pilot evaluation',
               'limitations': [calibration['interpretation'], 'Tune cost proxy excludes QC/time and changes after filtering.',
                               'Nhat is not a calibrated manual cost bound.', 'T13 ML MAE gain on Tune is small; peer review pending.']}
    dump(out / 'release_manifest.json', release)
    consumer = load_release(out / 'release_manifest.json', model_path)
    runtime = []
    import jsonschema
    validator = jsonschema.Draft202012Validator(load(ROOT / release['schema']['path']))
    for row in ds['Tune']:
        original = deepcopy(row['prediction'])
        output = consumer.audit(row['prediction'], image_metadata=row['metadata'])
        validator.validate(output)
        if row['prediction'] != original or not output['qc_flag']:
            raise ValueError('Raw preservation/QC invariant failed')
        runtime.append(output)
    dump_rows(out / 'tune_runtime_audit.jsonl', runtime)
    runtime_info = {'split': 'Tune', 'images': len(runtime), 'routes': dict(Counter(r['route'] for r in runtime)),
                    'schema_raw_QC_passed': True, 'offline_runtime_point_parity_passed': True,
                    'interval_status': dict(Counter(r['interval_status'] for r in runtime)),
                    'box_scores_remain_uncalibrated': True}
    dump(out / 'runtime_checks.json', runtime_info)
    execution.update(status='completed_candidate', finished_at_utc=datetime.now(timezone.utc).isoformat(),
                     q=calibration['q'], n_cal=calibration['n_cal'], selected_policy=chosen,
                     runtime=runtime_info)
    dump(out / 'execution_plan.json', execution)
    print(json.dumps({'out': str(out), 'n_cal': calibration['n_cal'], 'q': calibration['q'],
                      'rank': calibration['rank_1_based'], 'selected_policy': chosen,
                      'review_status': STATUS}, ensure_ascii=False, indent=2))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--plan', default=str(ROOT / 'configs/t14_v1_plan.json'))
    p.add_argument('--predictions', default=str(ROOT / 'reports/m31_t03/prelabels.jsonl'))
    p.add_argument('--manifest', required=True)
    p.add_argument('--targets', required=True)
    p.add_argument('--pilot', default=str(ROOT / 'data/pilot_manifest.jsonl'))
    p.add_argument('--out', required=True)
    build(p.parse_args())


if __name__ == '__main__':
    main()
