"""Run T14 and prior acceptance regressions, then verify real candidate artifacts."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import sys
import unittest

from m31_core.conformal import conformal_rank, predict_interval
from m31_core.ml_estimator import file_sha
from m31_core.release import load_release
from tools.m31_t13.dataset import read_rows

ROOT = Path(__file__).resolve().parents[2]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--release', required=True)
    p.add_argument('--artifact', default=str(ROOT / 'artifacts/m31_t13_v3/estimator.pkl'))
    p.add_argument('--out', required=True)
    args = p.parse_args()
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(ROOT / 'tests'))
    loader = unittest.TestLoader()
    suite = loader.discover(str(ROOT / 'tests'), pattern='test_t09_*.py')
    import test_t13, test_t13_revision, test_t14, test_m31_t05
    groups = {}
    for module in (test_t13, test_t13_revision, test_t14):
        tests = loader.loadTestsFromModule(module)
        groups[module.__name__] = tests.countTestCases()
        suite.addTests(tests)
    for cls in (test_m31_t05.TestM31T05EvaluatorAndIdentity, test_m31_t05.TestM31T05AdapterCoreCLIRoundTrip):
        for name in loader.getTestCaseNames(cls):
            if name != 'test_model_identity_fail_closed_and_health_catalog':
                suite.addTest(cls(name))
    log = io.StringIO()
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
    (out / 'test_log.txt').write_text(log.getvalue(), encoding='utf-8', newline='\n')
    summary = {'checked_at_utc': datetime.now(timezone.utc).isoformat(),
               'tests_run': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors),
               'success': result.wasSuccessful(), 'groups': groups,
               'not_run': [{'test': 'test_model_identity_fail_closed_and_health_catalog',
                            'reason': 'Existing T05 test requires absent yolo11n.pt. No live detector/CVAT test claim.'}]}
    (out / 'test_results.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    if not result.wasSuccessful():
        print(log.getvalue())
        raise SystemExit(1)
    consumer = load_release(args.release, args.artifact)
    root = Path(args.release).parent
    c = consumer.calibration
    residuals = list(read_rows(root / 'calib_residuals.jsonl'))
    if len(residuals) != c['n_cal'] or len({r['image_id'] for r in residuals}) != len(residuals):
        raise ValueError('Calib residual coverage/identity mismatch')
    for row in residuals:
        if row['split'] != 'Calib' or row['residual'] != abs(row['B_full'] - row['Bhat']):
            raise ValueError('Residual formula/split mismatch')
        if row['interval'] != predict_interval(row['Bhat'], c):
            raise ValueError('Interval does not use fixed q')
    if c['status'] == 'calibrated':
        if c['q'] != sorted(r['residual'] for r in residuals)[conformal_rank(len(residuals)) - 1]:
            raise ValueError('Real q order statistic mismatch')
    audit = list(read_rows(root / 'tune_runtime_audit.jsonl'))
    if not all(r['artifact_versions']['release_id'] == consumer.manifest['release_id'] for r in audit):
        raise ValueError('Runtime audit release identity mismatch')
    if not all(r['qc_flag'] and all(b['raw_preserved'] for b in r['box_decisions']) for r in audit):
        raise ValueError('QC/raw invariant failed')
    verification = {'release_sha256': file_sha(args.release), 'n_cal': c['n_cal'], 'rank': c['rank_1_based'],
                    'q': c['q'], 'fixed_q_order_statistic_verified': True, 'runtime_Tune_images': len(audit),
                    'routes': dict(Counter(r['route'] for r in audit)), 'review_status': consumer.manifest['status'],
                    'holdout_evaluation_performed': False}
    (out / 'artifact_checks.json').write_text(json.dumps(verification, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'tests': summary, 'artifacts': verification}, indent=2))


if __name__ == '__main__':
    main()
