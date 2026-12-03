"""Build a local GT-review candidate and repeat the fixed T-13 experiment.

This is a versioned candidate for peer review, never an upstream T-04 approval.
Unchanged target rows are inherited byte-for-byte; only reviewed Tune rows are
recomputed from hash-verified GT and the frozen prediction cache.
"""
from __future__ import annotations
import argparse
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import shutil
import sys
import zipfile

from tools.m31_t13.dataset import sha, read_rows
from tools.m31_t13.train import dump, run as train

ROOT = Path(__file__).resolve().parents[2]
POLICY = {'pair_iou': .5, 'keep_iou': .75}
ALIASES = {'person': 'pedestrian', 'bike': 'bicycle', 'motor': 'motorcycle'}
STATUS = 'local_review_candidate_pending_Hung_T04_GT_confirmation_and_T13_review'


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def revise_document(document, change):
    """Change exactly one reviewed category; never infer geometry/attributes."""
    if document['name'] != change['image_id']:
        raise ValueError('GT document identity mismatch')
    revised = deepcopy(document)
    objects = [obj for frame in revised['frames'] for obj in frame.get('objects', [])
               if obj.get('box2d') is not None]
    index = change['gt_index_zero_based']
    if type(index) is not int or not 0 <= index < len(objects):
        raise ValueError('GT box index out of range')
    if objects[index]['category'] != change['old_class_from_review_context']:
        raise ValueError('Old GT category differs from review')
    if change['requested_new_class'] not in {'car', 'truck', 'traffic light', 'traffic sign'}:
        raise ValueError('Unexpected reviewed category')
    objects[index]['category'] = change['requested_new_class']
    return revised


def box_objects(document):
    return [obj for frame in document['frames'] for obj in frame.get('objects', [])
            if obj.get('box2d') is not None]


def prepare(args):
    out = Path(args.inputs_out)
    if out.exists() and any(out.iterdir()):
        raise ValueError('Input revision directory must be new and empty')
    source = Path(args.t04_source)
    requests = load(args.requests)
    review = load(args.review)
    original_targets = source / 'data/processed/targets.jsonl'
    original_regression = source / 'reports/evaluator_regression.json'
    original_paths = [original_targets, original_regression, Path(args.manifest), Path(args.predictions),
                      Path(args.selection), Path(args.requests), Path(args.review)]
    before = {str(p.resolve()): sha(p) for p in original_paths}
    if sha(args.review) != requests['source_review_sha256'] or sha(original_targets) != requests['source_targets_sha256']:
        raise ValueError('Review/request source hashes differ')
    if review['target_sha256'] != sha(original_targets) or not review['policy_reviewed']:
        raise ValueError('Review snapshot/policy not confirmed by submitter')
    if review['pair_iou'] != .5 or review['keep_iou'] != .75:
        raise ValueError('Reviewed thresholds differ')
    if len(review['images']) != 20 or len({r['image_id'] for r in review['images']}) != 20:
        raise ValueError('Expected 20 distinct submitted reviews')
    if not all(r['viewed'] and r['status'] == 'reviewed' for r in review['images']):
        raise ValueError('Submitted reviews incomplete')
    issues = {r['issue_id']: r for r in review['issues']}
    changes = requests['changes']
    if len(changes) != 4 or len({c['image_id'] for c in changes}) != 4:
        raise ValueError('Expected four distinct reviewed changes')
    if not all(issues[c['issue_id']]['decision'] == 'correct_gt' for c in changes):
        raise ValueError('Correction not requested in submitted review')
    # Use the exact received matcher/evaluator implementations, copy them for reproduction.
    sys.path.insert(0, str(source.resolve()))
    from m31_audit.matcher import Box, edit_targets
    from m31_audit.detection_eval import detection_counts
    from m31_core.evaluator import evaluate_detections
    def gt_boxes(doc):
        return [Box(ALIASES.get(o['category'], o['category']),
                    tuple(o['box2d'][k] for k in ('x1', 'y1', 'x2', 'y2')),
                    ignored=o.get('ignore') is True) for o in box_objects(doc)]
    target_lines = original_targets.read_bytes().splitlines(keepends=True)
    targets = {r['image_id']: r for r in map(json.loads, target_lines)}
    manifest_lines = Path(args.manifest).read_bytes().splitlines(keepends=True)
    manifest = {r['image_id']: r for r in map(json.loads, manifest_lines)}
    predictions = {r['image_id']: r for r in read_rows(args.predictions)}
    if set(targets) != set(manifest) or set(manifest) != set(predictions):
        raise ValueError('Input image coverage differs')
    out.mkdir(parents=True, exist_ok=True)
    for name in ('gt_original', 'gt_corrected', 'source_t04/m31_audit'):
        (out / name).mkdir(parents=True)
    for name in ('matcher.py', 'detection_eval.py'):
        shutil.copy2(source / 'm31_audit' / name, out / 'source_t04/m31_audit' / name)
    shutil.copy2(args.review, out / 'human_review_original.json')
    shutil.copy2(args.requests, out / 'correction_requests_original.json')
    replacement_targets, replacement_manifest, diffs = {}, {}, []
    nested = 'outputT02/03_Kien/01_Tune200/M31_T02_R21_Tune200_Cho_Kien.zip'
    with zipfile.ZipFile(args.t02_archive) as outer:
        with zipfile.ZipFile(io.BytesIO(outer.read(nested))) as archive:
            for change in changes:
                key = change['image_id']; old = targets[key]; meta = manifest[key]
                if old['split'] != 'Tune' or meta['split'] != 'Tune':
                    raise ValueError('Reviewed change outside Tune')
                raw = archive.read(change['source_gt_path'])
                digest = hashlib.sha256(raw).hexdigest()
                if not digest == change['expected_source_gt_sha256'] == old['gt_sha256'] == meta['gt_sha256']:
                    raise ValueError('Original GT hash mismatch')
                original = json.loads(raw)
                modified = revise_document(original, change)
                pred = [Box(b['class_canonical'], tuple(b['xyxy']), b['confidence']) for b in predictions[key]['boxes']]
                supported = set(old['supported_classes'])
                original_edit = edit_targets(pred, gt_boxes(original), supported, **POLICY)
                original_det = detection_counts(pred, gt_boxes(original), supported)
                if any(old[k] != v for k, v in original_edit.items()) or old['detection_iou50'] != original_det:
                    raise ValueError('Cannot reproduce original target row: ' + key)
                edit = edit_targets(pred, gt_boxes(modified), supported, **POLICY)
                detection = detection_counts(pred, gt_boxes(modified), supported)
                # Independently compare class-aware counts against T-05, without AP/Test evaluation.
                valid = [b for b in gt_boxes(modified) if b.has_area and not b.ignored and b.label in supported]
                cross = evaluate_detections([{'image_id': key,
                    'gts': [{'label': b.label, 'box': list(b.xyxy)} for b in valid],
                    'preds': [{'label': b.label, 'box': list(b.xyxy), 'score': b.confidence} for b in pred]}], use_cocoeval=False)['metrics']
                if [cross[k] for k in ('tp', 'fp', 'fn')] != [detection[k] for k in ('TP', 'FP', 'FN')]:
                    raise ValueError('T-04/T-05 revised detection count mismatch')
                for k, length in (('pred_index', len(pred)), ('gt_index', len(gt_boxes(modified)))):
                    if sorted(op[k] for op in edit['operations'] if k in op) != list(range(length)):
                        raise ValueError('One-to-one disposition violated')
                (out / 'gt_original' / (key + '.json')).write_bytes(raw)
                revised_path = out / 'gt_corrected' / (key + '.json')
                dump(revised_path, modified)
                path_in_revision = 'gt_corrected/' + key + '.json'
                new = {**deepcopy(old), **edit, 'gt_json_path': path_in_revision,
                       'gt_sha256': sha(revised_path), 'detection_iou50': detection}
                replacement_targets[key] = new
                replacement_manifest[key] = {**deepcopy(meta), 'gt_json_path': path_in_revision,
                                             'gt_sha256': sha(revised_path)}
                changes_in_labels = [i for i, (a, b) in enumerate(zip(original_det['prediction_outcomes'], detection['prediction_outcomes'])) if a != b]
                diffs.append({**change, 'status': 'applied_to_local_candidate_only', 'new_gt_sha256': sha(revised_path),
                              'old_B_full': old['B_full'], 'new_B_full': edit['B_full'],
                              'old_counts': old['counts'], 'new_counts': edit['counts'],
                              'old_detection': original_det, 'new_detection': detection,
                              'prediction_label_indices_changed': changes_in_labels,
                              'geometry_and_other_attributes_unchanged': True, 'T05_counts_match': True,
                              'human_count_for_corrected_targets': None})
    def write_inherited(path, lines, replacements):
        with path.open('wb') as stream:
            for raw in lines:
                row = json.loads(raw)
                if row['image_id'] in replacements:
                    stream.write((json.dumps(replacements[row['image_id']], ensure_ascii=False, allow_nan=False) + '\n').encode('utf-8'))
                else: stream.write(raw)
    write_inherited(out / 'targets.jsonl', target_lines, replacement_targets)
    write_inherited(out / 'manifest.jsonl', manifest_lines, replacement_manifest)
    assert len(targets) == 2000 and Counter(r['split'] for r in targets.values()) == {'MetaTrain': 1000, 'Tune': 400, 'Calib': 300, 'Test': 300}
    excluded = [r['image_id'] for r in targets.values() if r['split'] == 'MetaTrain' and (not r['eligible_for_fit'] or r['needs_adjudication'])]
    assert len(excluded) == 4
    dump(out / 'revision_manifest.json', {
        'schema_version': 'm31.t04.local_review_revision.v1', 'version': 't04_local_review_candidate_v2',
        'created_at_utc': datetime.now(timezone.utc).isoformat(), 'status': STATUS,
        'upstream_T04_Hung_approval': 'not_received', 'changes': diffs,
        'submitted_human_reviews': 20, 'review_is_blinded': False,
        'geometry_review': 'Only class corrections applied; no replacement coordinates supplied or inferred.',
        'targets_sha256': sha(out / 'targets.jsonl'), 'manifest_sha256': sha(out / 'manifest.jsonl'),
        'source_hashes': before, 'targets_recomputed_from_verified_GT': 4, 'rows_inherited_unchanged': 1996,
        'holdout_rows_inherited_without_recomputation_or_selection': 600,
        'split_counts': {'MetaTrain': 1000, 'Tune': 400, 'Calib': 300, 'Test': 300},
        'excluded_metatrain_image_ids': sorted(excluded), 'Tune_rows_removed': 0,
        'source_code_hashes': {n: sha(out / 'source_t04/m31_audit' / n) for n in ('matcher.py', 'detection_eval.py')},
        'comparison_warning': 'V1 and V2 metrics use different Tune labels, not an improvement caused by model tuning.'})
    # This new report describes this run only; do not relabel historical 2000-GT checks as fresh evidence.
    dump(out / 'evaluator_regression.json', {
        'schema_version': 'm31.t04.incremental_revision_checks.v1', 'status': STATUS,
        'targets_sha256': sha(out / 'targets.jsonl'), 'manifest_sha256': sha(out / 'manifest.jsonl'),
        'prelabels_sha256': sha(args.predictions), 'selection_sha256': sha(args.selection),
        'matching_policy': {**POLICY, 'approval': 'confirmed_by_submitter_Hoang_Nhat_Anh; Hung_peer_pending'},
        'human_review_status': '20_submitted; four_class_changes_applied_locally; peer_and_revised_count_review_pending',
        'checks_this_revision': {'GT_hashes_verified': 4, 'old_target_rows_reproduced': 4,
                                  'new_target_rows_recomputed': 4, 'T04_T05_count_matches': 4,
                                  'one_to_one_dispositions': 'passed', 'unchanged_rows_inherited': 1996},
        'parent_evaluator_regression_sha256': sha(original_regression),
        'parent_evidence_not_rerun': str(original_regression.resolve()),
        'revision_manifest_sha256': sha(out / 'revision_manifest.json')})
    if any(sha(Path(p)) != value for p, value in before.items()):
        raise AssertionError('Original input mutated')
    return out


def fit_revision(args, inputs):
    """Reuse the preregistered candidates; only review metadata is revised after fitting."""
    original_config = load(args.parent_config)
    config = deepcopy(original_config)
    config.update(experiment_id='t13_cpu_v2_review20261203', status=STATUS)
    config['notes'] = [n for n in config['notes'] if 'human T-04 review' not in n]
    config['notes'].append('Local candidate based on four submitted class corrections; peer confirmation and revised-count review pending. No hyperparameter or selection-gate changes.')
    assert all(config[k] == original_config[k] for k in ('seed', 'n_jobs', 'matching_policy', 'baseline_readout', 'candidates', 'selection'))
    config_path = Path(args.config_out)
    if config_path.exists() and load(config_path) != config:
        raise ValueError('Refusing to replace a different V2 experiment config')
    dump(config_path, config)
    fit_args = argparse.Namespace(predictions=args.predictions, manifest=str(inputs / 'manifest.jsonl'),
        targets=str(inputs / 'targets.jsonl'), selection=args.selection, regression=str(inputs / 'evaluator_regression.json'),
        config=str(config_path), rules=None, out_dir=args.out_dir, artifact_dir=args.artifact_dir)
    if (Path(args.out_dir) / 'selection.json').exists() or (Path(args.artifact_dir) / 'estimator.pkl').exists():
        raise ValueError('Use fresh V2 model/report directories')
    train(fit_args)
    # The shared V1 fitter has conservative hardcoded review prose. Amend metadata
    # explicitly in this wrapper without altering fitted models, scores or metrics.
    import joblib
    out, art = Path(args.out_dir), Path(args.artifact_dir)
    artifact = art / 'estimator.pkl'
    bundle = joblib.load(artifact)
    models_before = joblib.hash((bundle['models'], bundle['baseline_readouts']))
    old_review_status = bundle['review_status']
    bundle['review_status'] = STATUS
    bundle['target_revision_manifest_sha256'] = sha(inputs / 'revision_manifest.json')
    joblib.dump(bundle, artifact, compress=3)
    assert joblib.hash((joblib.load(artifact)['models'], joblib.load(artifact)['baseline_readouts'])) == models_before
    source_key = Path(__file__).relative_to(ROOT).as_posix()
    manifest = load(art / 'artifact_manifest.json')
    manifest['estimator_sha256'] = sha(artifact)
    manifest['source_sha256'][source_key] = sha(Path(__file__))
    dump(art / 'artifact_manifest.json', manifest)
    selection = load(out / 'selection.json')
    selection['artifact_sha256'] = sha(artifact)
    selection['source_sha256'][source_key] = sha(Path(__file__))
    selection['release_status'] = STATUS
    selection['limitations'][0] = '20 human reviews submitted; four label corrections applied to a local candidate only. Hung GT confirmation, revised image counts and T-13 peer review remain pending. Tune rows retained.'
    selection['target_revision_manifest_sha256'] = sha(inputs / 'revision_manifest.json')
    selection['metadata_annotation'] = {'old_generic_review_status': old_review_status,
        'new_review_status': STATUS, 'fitted_models_unchanged': True,
        'fitted_models_joblib_hash': models_before, 'reason': 'Replace V1 hardcoded review prose with current candidate status; no metrics/predictor modifications.'}
    dump(out / 'selection.json', selection)
    shutil.copy2(inputs / 'revision_manifest.json', out / 'target_revision_manifest.json')
    print(json.dumps({'revision_status': STATUS, 'selected_candidate': selection['selected_candidate'],
                      'model_mode': selection['model_mode'], 'artifact_sha256': selection['artifact_sha256']}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('t04-source', 'requests', 'review', 'manifest', 'predictions', 'selection', 't02-archive',
                 'inputs-out', 'parent-config', 'config-out', 'out-dir', 'artifact-dir'):
        parser.add_argument('--' + name, required=True)
    args = parser.parse_args()
    fit_revision(args, prepare(args))


if __name__ == '__main__': main()
