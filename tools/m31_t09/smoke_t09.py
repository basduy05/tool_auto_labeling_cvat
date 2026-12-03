"""Validate B0/B1 on MetaTrain/Tune cache only; emit observed functional evidence."""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import jsonschema
from detector_adapter import read_prediction_cache
from m31_core.estimator import estimate_and_route
from m31_core.metadata import DEVELOPMENT_SPLITS, load_metadata_manifest, join_metadata
from m31_core.router_rules import load_rules, rules_digest


def sha(path: Path) -> str:
    with path.open('rb') as stream: return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--predictions', required=True, type=Path)
    parser.add_argument('--manifest', required=True, type=Path)
    parser.add_argument('--selection', required=True, type=Path)
    parser.add_argument('--out-dir', required=True, type=Path)
    parser.add_argument('--rules', type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    before = sha(args.predictions)
    rules = load_rules(args.rules)
    metadata = load_metadata_manifest(args.manifest)
    selection = json.loads(args.selection.read_text(encoding='utf-8'))
    expected = selection['selected_detector']
    validator = jsonschema.Draft202012Validator(json.loads((root/'m31/schema/m31_core_output.schema.json').read_text(encoding='utf-8')))
    args.out_dir.mkdir(parents=True, exist_ok=True)
    counts = {mode: Counter() for mode in ('B0', 'B1')}
    split_counts = Counter(); reasons = {mode: Counter() for mode in counts}
    skipped = Counter(); image_ids = set()
    records = read_prediction_cache(args.predictions)
    outputs = {mode: [] for mode in counts}
    for pred in records:
        image_id = pred['image_id']
        if image_id in image_ids: raise ValueError('Duplicate prediction ID')
        image_ids.add(image_id)
        row = metadata.get(image_id)
        if row is None: raise ValueError('Prediction missing from T-02 manifest')
        if row['split'] not in DEVELOPMENT_SPLITS:
            skipped[row['split']] += 1
            continue
        if pred['weights_sha256'] != expected['weights_sha256'] or pred['model_resolved'] != expected['model_resolved'] or pred['scope_id'] != expected['scope_id'] or pred['inference_config'] != expected['inference_config']:
            raise ValueError('Detector identity/config differs from frozen T-03 selection')
        meta, join_reasons = join_metadata(pred, metadata)
        if join_reasons: raise ValueError('T-02/T-03 image hash mismatch')
        split_counts[row['split']] += 1
        raw = json.dumps(pred, sort_keys=True, allow_nan=False)
        for mode in counts:
            out = estimate_and_route(pred, image_metadata=meta, baseline=mode, rules=rules)
            validator.validate(out)
            if not out['qc_flag']: raise AssertionError('QC must not be bypassed')
            if 'invalid_input' in out['reasons']: raise ValueError('Invalid input in actual cache')
            if json.dumps(pred, sort_keys=True, allow_nan=False) != raw: raise AssertionError('Raw prediction mutated')
            counts[mode][out['route']] += 1
            reasons[mode].update(out['reasons'])
            outputs[mode].append(out)
    if sha(args.predictions) != before: raise AssertionError('Input cache changed')
    for mode, rows in outputs.items():
        (args.out_dir/(mode.lower()+'_audit.jsonl')).write_text(''.join(json.dumps(row, ensure_ascii=False, allow_nan=False)+'\n' for row in rows), encoding='utf-8')
    code_paths = ['m31_core/baselines.py', 'm31_core/router_rules.py', 'm31_core/autoqc.py', 'm31_core/estimator.py', 'm31_core/metadata.py']
    report = {'task': 'T-09', 'status': 'implemented_functional_checks_passed_pending_peer_review',
              'checked_at_utc': datetime.now(timezone.utc).isoformat(), 'python': sys.version,
              'policy_id': rules['policy_id'], 'policy_status': rules['status'], 'rules_sha256': rules_digest(rules),
              'input_sha256': {'prelabels': before, 'manifest': sha(args.manifest), 'selection': sha(args.selection)},
              'source_sha256': {path: sha(root/path) for path in code_paths},
              'input_records': len(records), 'audited_per_baseline': sum(split_counts.values()),
              'included_splits': dict(split_counts), 'skipped_holdouts': dict(skipped),
              'routes': {mode: dict(value) for mode, value in counts.items()},
              'reason_counts': {mode: dict(value) for mode, value in reasons.items()},
              'raw_cache_unchanged': True, 'gt_loaded': False, 'schema_checks_passed': True,
              'limitations': ['Functional smoke only; route counts do not demonstrate accuracy or time saved.',
                              'B1 cap and context gates are documented draft implementation choices; no Tune optimization performed.',
                              'No T-04 targets, ML fit, C90, Calib/Test/Pilot evaluation, or live CVAT integration claimed.',
                              'Expected edit burden and N_GT fields are uncalibrated proxies; unavailable values are null.',
                              'Peer review by Pham Manh Hung is pending. WBS is not marked Done.']}
    (args.out_dir/'smoke_report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps({k: report[k] for k in ['status','audited_per_baseline','included_splits','skipped_holdouts','routes','raw_cache_unchanged']}, ensure_ascii=False))


if __name__ == '__main__': main()
