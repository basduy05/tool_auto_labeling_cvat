"""Validate received T-04 v2 evidence and fit T-13 against its exact hashes."""
from __future__ import annotations
import argparse
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import stat
import sys
import zipfile

from tools.m31_t13.dataset import read_rows, sha
from tools.m31_t13.review_revision import load, box_objects, POLICY, ALIASES
from tools.m31_t13.train import dump, run as train

ROOT = Path(__file__).resolve().parents[2]
STATUS = 'T04_v2_received_verified_pending_T13_peer_review'


def receive(args):
    out = Path(args.receipt)
    if out.exists() and any(out.iterdir()): raise ValueError('Use a new receipt directory')
    out.mkdir(parents=True, exist_ok=True)
    dest = out / 'received'; dest.mkdir()
    with zipfile.ZipFile(args.archive) as archive:
        if archive.testzip() is not None: raise ValueError('T-04 archive CRC mismatch')
        for entry in archive.infolist():
            path = (dest / entry.filename).resolve(); path.relative_to(dest.resolve())
            if stat.S_ISLNK(entry.external_attr >> 16): raise ValueError('Unexpected ZIP symlink')
            if entry.is_dir(): path.mkdir(parents=True, exist_ok=True)
            else:
                path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(archive.read(entry))
    release = dest / 'releases/T04_v2_20261203'
    reg = load(release / 'evaluator_regression.json')
    decisions = load(release / 'decisions_and_diff.json')
    local = Path(args.local_candidate)
    parent = Path(args.parent_t04)
    local_revision = load(local / 'revision_manifest.json')
    expected_changes = {c['image_id']: c for c in local_revision['changes']}
    if len(decisions) != 4 or {d['image_id'] for d in decisions} != set(expected_changes):
        raise ValueError('Unexpected upstream change set')
    for key, path in {'targets': release / 'targets.jsonl', 'manifest': release / 'manifest.jsonl',
                      'prelabels': Path(args.predictions), 'selection': Path(args.selection)}.items():
        if sha(path) != reg[key + '_sha256']: raise ValueError('Upstream hash mismatch: ' + key)
    if sha(parent / 'data/processed/targets.jsonl') != reg['parent_targets_sha256'] or sha(args.parent_manifest) != reg['parent_manifest_sha256']:
        raise ValueError('Upstream parent hashes mismatch')
    if {'pair_iou': reg['pair_iou'], 'keep_iou': reg['keep_iou']} != POLICY:
        raise ValueError('Thresholds differ')
    selection = load(args.selection)
    if reg['checkpoint_sha256'] != selection['selected_detector']['weights_sha256']:
        raise ValueError('Detector checkpoint changed')
    old_targets = {r['image_id']: r for r in read_rows(parent / 'data/processed/targets.jsonl')}
    local_targets = {r['image_id']: r for r in read_rows(local / 'targets.jsonl')}
    targets = {r['image_id']: r for r in read_rows(release / 'targets.jsonl')}
    old_meta = {r['image_id']: r for r in read_rows(args.parent_manifest)}
    local_meta = {r['image_id']: r for r in read_rows(local / 'manifest.jsonl')}
    meta = {r['image_id']: r for r in read_rows(release / 'manifest.jsonl')}
    if not set(old_targets) == set(local_targets) == set(targets) == set(meta) == set(old_meta):
        raise ValueError('Upstream image coverage changed')
    def without_path(row):
        result = deepcopy(row); result.pop('gt_json_path', None); return result
    for key, row in targets.items():
        if without_path(row) != without_path(local_targets[key]):
            raise ValueError('Upstream target differs beyond GT path: ' + key)
        if without_path(meta[key]) != without_path(local_meta[key]):
            raise ValueError('Upstream manifest differs beyond GT path: ' + key)
        if key not in expected_changes and (row != old_targets[key] or meta[key] != old_meta[key]):
            raise ValueError('Unexpected change to non-reviewed image: ' + key)
    assert Counter(r['split'] for r in targets.values()) == {'MetaTrain': 1000, 'Tune': 400, 'Calib': 300, 'Test': 300}
    excluded = sorted(r['image_id'] for r in targets.values() if r['split'] == 'MetaTrain' and (not r['eligible_for_fit'] or r['needs_adjudication']))
    if excluded != sorted(local_revision['excluded_metatrain_image_ids']) or excluded != sorted(reg['excluded_metatrain_ids']):
        raise ValueError('MetaTrain quarantine changed')
    sys.path.insert(0, str(parent.resolve()))
    from m31_audit.matcher import Box, edit_targets
    from m31_audit.detection_eval import detection_counts
    from m31_core.evaluator import evaluate_detections
    preds = {r['image_id']: r for r in read_rows(args.predictions)}
    verifications = []
    for decision in decisions:
        key = decision['image_id']; expected = expected_changes[key]
        if decision['decision'] != 'accepted_class_change' or decision['approved_by'] != 'Phạm Mạnh Hùng':
            raise ValueError('Missing upstream recorded approval')
        if decision['gt_index'] != expected['gt_index_zero_based'] or decision['new_class'] != expected['requested_new_class']:
            raise ValueError('Upstream decision differs from submitted change')
        gt_path = (dest / decision['new_gt_path']).resolve(); gt_path.relative_to(dest.resolve())
        if sha(gt_path) != decision['new_gt_sha256'] or sha(gt_path) != targets[key]['gt_sha256'] or sha(gt_path) != meta[key]['gt_sha256']:
            raise ValueError('GT hash mismatch')
        if targets[key]['gt_json_path'] != decision['new_gt_path'] or meta[key]['gt_json_path'] != decision['new_gt_path']:
            raise ValueError('GT path differs')
        document = load(gt_path)
        if document != load(local / 'gt_corrected' / (key + '.json')):
            raise ValueError('Upstream GT differs semantically from local candidate')
        original = load(local / 'gt_original' / (key + '.json'))
        expected_doc = deepcopy(original)
        obj = box_objects(expected_doc)[decision['gt_index']]
        if obj['category'] != decision['old_class']: raise ValueError('Old class mismatch')
        obj['category'] = decision['new_class']
        if document != expected_doc or decision['geometry_changed']:
            raise ValueError('More than one category changed')
        gt = [Box(ALIASES.get(o['category'], o['category']), tuple(o['box2d'][k] for k in ('x1', 'y1', 'x2', 'y2')),
                  ignored=o.get('ignore') is True) for o in box_objects(document)]
        pred = [Box(b['class_canonical'], tuple(b['xyxy']), b['confidence']) for b in preds[key]['boxes']]
        classes = set(targets[key]['supported_classes'])
        operations = edit_targets(pred, gt, classes, **POLICY)
        detection = detection_counts(pred, gt, classes)
        if any(targets[key][k] != v for k, v in operations.items()) or detection != targets[key]['detection_iou50']:
            raise ValueError('Upstream target cannot be reproduced')
        cross = evaluate_detections([{'image_id': key,
            'gts': [{'label': b.label, 'box': list(b.xyxy)} for b in gt if b.has_area and not b.ignored and b.label in classes],
            'preds': [{'label': b.label, 'box': list(b.xyxy), 'score': b.confidence} for b in pred]}], use_cocoeval=False)['metrics']
        if [cross[k] for k in ('tp', 'fp', 'fn')] != [detection[k] for k in ('TP', 'FP', 'FN')]:
            raise ValueError('T05 detection count mismatch')
        for key_index, count in (('pred_index', len(pred)), ('gt_index', len(gt))):
            assert sorted(o[key_index] for o in operations['operations'] if key_index in o) == list(range(count))
        verifications.append({'image_id': key, 'approved_by_as_received': decision['approved_by'],
            'new_gt_hash_verified': sha(gt_path), 'GT_semantics_equal_local_candidate': True,
            'B_full': operations['B_full'], 'target_recomputed_and_matches': True, 'T05_counts_match': True})
    receipt = {'schema_version': 'm31.t04.v2.receipt_validation.v1', 'checked_at_utc': datetime.now(timezone.utc).isoformat(),
        'archive_sha256': sha(args.archive), 'archive_CRC': 'passed', 'release': reg['release'],
        'upstream_recorded_approvals': decisions, 'verified_changes': verifications,
        'target_and_manifest_semantics_match_local_candidate_except_GT_paths': 2000,
        'unchanged_nonreviewed_rows': 1996, 'fit_images': 996, 'tune_images': 400,
        'excluded_metatrain_ids': excluded, 'all_primary_input_hashes_verified': True,
        'upstream_claim_full_T05_comparison': reg['all_images_compared_with_T05'],
        'independent_reproduction_in_this_receipt': 4,
        'upstream_aux_source_archive_hash': {'value': reg.get('source_archive_sha256'),
            'scope': 'As reported by upstream; its named source archive was not supplied. Not the hash of the received ZIP.'},
        'new_human_edit_counts': 'not_submitted; revised values are machine-recomputed, not independently recounted',
        'T04_GT_change_confirmation': 'received_and_verified_as_supplied',
        'T13_peer_review': 'not_included_in_this_T04_package'}
    dump(out / 'receipt_validation.json', receipt)
    # Adapt field layout for the existing strict T13 loader; pin actual incoming
    # bytes, retain the original report unchanged, and distinguish fresh checks.
    adapter = {'schema_version': 'm31.t04.v2.receipt_adapter.v1',
        'targets_sha256': sha(release / 'targets.jsonl'), 'manifest_sha256': sha(release / 'manifest.jsonl'),
        'prelabels_sha256': sha(args.predictions), 'selection_sha256': sha(args.selection),
        'matching_policy': {**POLICY, 'approval': 'thresholds_unchanged; submitter_confirmed; upstream_v2_delivered'},
        'human_review_status': '20_parent_reviews_submitted; four_class_changes_approved_by_Hung_in_received_v2',
        'upstream_evaluator_regression_sha256': sha(release / 'evaluator_regression.json'),
        'receipt_validation_sha256': sha(out / 'receipt_validation.json'),
        'adapter_note': 'Field-layout adapter only; no upstream targets, GT or manifest modifications.'}
    dump(out / 'regression_for_t13.json', adapter)
    return out, release


def fit(args, receipt, release):
    config = load(args.parent_config)
    preserved = deepcopy(config)
    config.update(experiment_id='t13_cpu_v3_upstream_T04v2', status=STATUS)
    config['notes'] = [n for n in config['notes'] if 'human T-04 review' not in n]
    config['notes'].append('Run against exact received upstream T04 v2 GT/targets/manifest hashes; no hyperparameter or candidate changes. T13 peer review pending.')
    assert all(config[k] == preserved[k] for k in ('seed', 'n_jobs', 'candidates', 'baseline_readout', 'selection', 'matching_policy'))
    dump(Path(args.config_out), config)
    out, art = Path(args.out_dir), Path(args.artifact_dir)
    if (out / 'selection.json').exists() or (art / 'estimator.pkl').exists(): raise ValueError('Use fresh output directories')
    train(argparse.Namespace(predictions=args.predictions, manifest=str(release / 'manifest.jsonl'),
        targets=str(release / 'targets.jsonl'), selection=args.selection, regression=str(receipt / 'regression_for_t13.json'),
        config=args.config_out, rules=None, out_dir=args.out_dir, artifact_dir=args.artifact_dir))
    import joblib
    artifact = art / 'estimator.pkl'; bundle = joblib.load(artifact)
    models_hash = joblib.hash((bundle['models'], bundle['baseline_readouts']))
    bundle['review_status'] = STATUS
    bundle['upstream_T04_receipt_sha256'] = sha(receipt / 'receipt_validation.json')
    joblib.dump(bundle, artifact, compress=3)
    assert joblib.hash((joblib.load(artifact)['models'], joblib.load(artifact)['baseline_readouts'])) == models_hash
    source = Path(__file__).relative_to(ROOT).as_posix()
    manifest = load(art / 'artifact_manifest.json'); manifest['estimator_sha256'] = sha(artifact)
    manifest['source_sha256'][source] = sha(Path(__file__)); dump(art / 'artifact_manifest.json', manifest)
    decision = load(out / 'selection.json'); decision['artifact_sha256'] = sha(artifact)
    decision['source_sha256'][source] = sha(Path(__file__)); decision['release_status'] = STATUS
    decision['upstream_T04_receipt_sha256'] = sha(receipt / 'receipt_validation.json')
    decision['limitations'][0] = 'Received T04 v2 records Hung approval of four class changes; hashes and target equivalence verified. Twenty parent review declarations retained; new image edit counts are machine-derived. T13 peer review pending.'
    decision['metadata_annotation'] = {'fitted_models_unchanged': True, 'fitted_models_joblib_hash': models_hash,
        'reason': 'Replace generic V1 fitter status with received upstream T04 v2 status; no metric/model changes.'}
    dump(out / 'selection.json', decision)
    for name in ('receipt_validation.json', 'regression_for_t13.json'): shutil.copy2(receipt / name, out / name)
    print(json.dumps({'status': STATUS, 'model_mode': decision['model_mode'], 'selected_candidate': decision['selected_candidate'],
                      'artifact_sha256': decision['artifact_sha256']}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('archive', 'receipt', 'local-candidate', 'parent-t04', 'parent-manifest', 'predictions', 'selection',
                 'parent-config', 'config-out', 'out-dir', 'artifact-dir'):
        parser.add_argument('--' + name, required=True)
    args = parser.parse_args(); fit(args, *receive(args))


if __name__ == '__main__': main()
