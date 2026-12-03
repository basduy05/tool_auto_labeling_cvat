"""T14 mathematical boundaries, leakage, pinned releases and safe runtime."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from m31_core.conformal import conformal_rank, fit_calibration, predict_interval, validate_calibration
from m31_core.features import canonical_digest
from m31_core.guards import GroundTruthForbiddenError
from m31_core.ml_estimator import file_sha
from m31_core.release import apply_policy, load_release
from m31_core.router_rules import load_rules, route_prediction, rules_digest
from tools.m31_t14.dataset import load_partitions, split_audit
from tools.m31_t14.run import choose_policy, make_policy, validate_plan
from test_t09_rules import prediction, META, fixture_directory
from test_t13 import dataset_fixture, fixture_bundle, save_fixture_artifact, write_json, write_rows

ROOT = Path(__file__).resolve().parents[1]


def calibration(bundle=None, digest='d' * 64, residual=2):
    bundle = bundle or fixture_bundle()
    c = fit_calibration([residual] * 300, [0] * 300)
    c.update(estimator_id=bundle['estimator_id'], estimator_sha256=digest,
             feature_schema_sha256=bundle['feature_schema_sha256'], rules_sha256=bundle['rules_sha256'],
             detector_identity=bundle['detector_identity'])
    c['calibration_id'] = 'cal_' + canonical_digest(c)[:20]
    return c


def base_output():
    pred = prediction()
    out = route_prediction(pred, image_metadata=META, baseline='B1',
                           model_box_scores={b['box_id']: .95 for b in pred['boxes']},
                           model_image_targets=[1., 5.], model_estimator_id='fixture_t13')
    out['artifact_versions'].update(estimator_sha256='d' * 64,
                                   feature_schema_sha256=fixture_bundle()['feature_schema_sha256'])
    return out


class TestConformal(unittest.TestCase):
    def test_exact_order_statistic_not_interpolation(self):
        c = fit_calibration(range(300), [0] * 300)
        self.assertEqual(c['rank_1_based'], 271)
        self.assertEqual(c['q'], 270)
        self.assertEqual(conformal_rank(9), 9)
        self.assertEqual(conformal_rank(10), 10)
        # n=10 order is the maximum, whereas interpolated quantiles can differ.
        self.assertEqual(fit_calibration(range(10), [0] * 10, min_samples=1)['q'], 9)

    def test_ties_zero_and_clipping_preserve_constant_unclipped_width(self):
        c = fit_calibration([2] * 300, [0] * 300)
        self.assertEqual(predict_interval(1, c), [0, 3])
        self.assertEqual(predict_interval(2, c), [0, 4])
        self.assertEqual(predict_interval(5, c), [3, 7])
        for point in (2, 5, 10):
            lo, hi = predict_interval(point, c)
            self.assertEqual(hi - lo, 4)
        c = fit_calibration([3] * 300, [3] * 300)
        self.assertEqual(predict_interval(3, c), [3, 3])

    def test_insufficient_nonindependent_and_rank_unavailable_fallback(self):
        for ys, opts in (([], {}), ([1] * 299, {}), ([1] * 300, {'independent': False}), ([1], {'min_samples': 1})):
            c = fit_calibration(ys, [0] * len(ys), **opts)
            self.assertEqual(c['status'], 'uncalibrated')
            self.assertIsNone(c['q']); self.assertIsNone(c['coverage_level'])
            self.assertIsNone(predict_interval(1, c))

    def test_invalid_values_and_lengths_are_rejected(self):
        for bad in (-1, float('nan'), float('inf'), True, '1', None):
            with self.assertRaises(ValueError): fit_calibration([bad] * 300, [0] * 300)
            if bad is not None:
                with self.assertRaises(ValueError): predict_interval(bad, fit_calibration([0] * 300, [0] * 300))
        self.assertIsNone(predict_interval(None, fit_calibration([0] * 300, [0] * 300)))
        with self.assertRaises(ValueError): fit_calibration([1], [])
        for n in (0, -1, True, 1.0):
            with self.assertRaises(ValueError): conformal_rank(n)

    def test_ineligible_artifacts_cannot_claim_ninety_percent(self):
        c = fit_calibration([0] * 300, [0] * 300)
        for field, value in (('rank_1_based', 270), ('independent', False), ('q', float('nan')), ('n_cal', 299)):
            bad = {**c, field: value}
            with self.assertRaises(ValueError): validate_calibration(bad)
        c = fit_calibration([], [])
        with self.assertRaises(ValueError): validate_calibration({**c, 'q': 0})


class TestT14Policy(unittest.TestCase):
    def test_interval_does_not_calibrate_box_probability_and_raw_is_preserved(self):
        c = calibration(); policy = make_policy(1., c, load_rules(), 'a' * 64)
        base = base_output(); before = deepcopy(base)
        out = apply_policy(base, c, policy)
        self.assertEqual(out['interval'], [0, 3])
        self.assertEqual(out['route'], 'Full-assisted')
        self.assertEqual(out['score_kind'], 'ml_uncalibrated')
        self.assertTrue(all(b['score_kind'] == 'ml_uncalibrated' and b['raw_preserved'] for b in out['box_decisions']))
        self.assertTrue(out['qc_flag']); self.assertEqual(base, before)
        self.assertNotIn('exploratory_t04_human_review_pending', out['reasons'])

    def test_upper_guard_boundary_and_manual_cannot_be_promoted(self):
        c = calibration(); base = base_output()
        self.assertEqual(apply_policy(base, c, make_policy(.6, c, load_rules(), 'a'))['route'], 'Full-assisted')
        self.assertEqual(apply_policy(base, c, make_policy(.59, c, load_rules(), 'a'))['route'], 'Manual')
        base['route'] = 'Manual'
        out = apply_policy(base, c, make_policy(1., c, load_rules(), 'a'))
        self.assertEqual(out['route'], 'Manual')
        self.assertTrue(all(b['action'] == 'review' for b in out['box_decisions']))

    def test_mismatch_and_uncalibrated_rules_do_not_reuse_q(self):
        c = calibration(); p = make_policy(1., c, load_rules(), 'a')
        for key in ('estimator_id', 'estimator_sha256', 'feature_schema_sha256', 'rules_sha256', 'scope_id'):
            base = base_output(); base['artifact_versions'][key] = 'wrong'
            out = apply_policy(base, c, p)
            self.assertEqual(out['route'], 'Manual'); self.assertIsNone(out['interval'])
        base = base_output(); base['score_kind'] = 'heuristic'
        self.assertIsNone(apply_policy(base, c, p)['interval'])
        fallback = {**c, **fit_calibration([], [])}
        out = apply_policy(base_output(), fallback, p)
        self.assertEqual(out['route'], 'Manual'); self.assertEqual(out['interval_status'], 'uncalibrated')

    def test_gt_rejected_and_empty_has_no_invented_effort(self):
        c = calibration(); p = make_policy(1., c, load_rules(), 'a')
        with self.assertRaises(GroundTruthForbiddenError): apply_policy({**base_output(), 'gt': None}, c, p)
        base = route_prediction(prediction(()), image_metadata=META)
        out = apply_policy(base, c, p)
        self.assertEqual(out['route'], 'Manual'); self.assertIsNone(out['interval'])

    def test_policy_tamper_and_missing_qc_rejected(self):
        c = calibration(); p = make_policy(1., c, load_rules(), 'a')
        for field, value in (('qc_required', False), ('max_upper_to_estimated_manual_ratio', 2), ('fallback', 'Full-assisted')):
            with self.assertRaises(ValueError): apply_policy(base_output(), c, {**p, field: value})
        with self.assertRaises(ValueError): apply_policy(base_output(), c, {**p, 'max_upper_to_estimated_manual_ratio': .75})

    def test_selection_ties_prefer_manual_and_never_uses_test(self):
        rows = [{'ratio': 1, 'assisted_images': 10, 'sum_edit_gain_proxy': 2},
                {'ratio': .5, 'assisted_images': 2, 'sum_edit_gain_proxy': 2},
                {'ratio': None, 'assisted_images': 0, 'sum_edit_gain_proxy': 0}]
        self.assertEqual(choose_policy(rows)['ratio'], .5)
        for r in rows: r['sum_edit_gain_proxy'] = 0
        self.assertIsNone(choose_policy(rows)['ratio'])
        plan = json.loads((ROOT / 'configs/t14_v1_plan.json').read_text(encoding='utf-8'))
        validate_plan(plan)
        plan['review']['automatic_human_approval'] = True
        with self.assertRaises(ValueError): validate_plan(plan)


class TestT14Data(unittest.TestCase):
    def test_split_overlap_duplicate_and_missing_identity(self):
        rows = [{'split': s, 'image_id': s, 'image_sha256': str(i) * 64, 'scene_id': s} for i, s in enumerate(('MetaTrain', 'Tune', 'Calib', 'Test'))]
        pilot = [{'image_id': 'pilot', 'image_sha256': 'p' * 64, 'scene_id': 'pilot'}]
        self.assertTrue(split_audit(rows, pilot)['independent_by_recorded_identity'])
        rows[2]['scene_id'] = rows[0]['scene_id']
        self.assertFalse(split_audit(rows, pilot)['independent_by_recorded_identity'])
        del rows[2]['scene_id']
        with self.assertRaises(ValueError): split_audit(rows, pilot)

    def test_loader_keeps_unknown_metadata_and_never_reads_test_labels(self):
        with fixture_directory() as temp:
            paths, preds, meta, targets, _ = dataset_fixture(temp)
            # The Test target is deliberately poisoned by dataset_fixture.
            targets[3] = {**deepcopy(targets[2]), 'image_id': 'calib', 'split': 'Calib', 'scene_id': 'scene_calib'}
            targets[2]['eligible_for_fit'] = False
            meta[3]['attributes'] = {'weather': 'undefined'}
            write_rows(paths['manifest'], meta); write_rows(paths['targets'], targets)
            selected = {'provenance': {'hashes': {k: file_sha(paths[v]) for k, v in [('prelabels', 'predictions'), ('manifest', 'manifest'), ('targets', 'targets')]},
                                       'detector_identity': fixture_bundle()['detector_identity']}}
            pilot = temp / 'pilot.jsonl'
            write_rows(pilot, [{'image_id': 'pilot', 'image_sha256': 'a' * 64, 'scene_id': 'pilot'}])
            ds, info = load_partitions(paths['predictions'], paths['manifest'], paths['targets'], pilot, selected, load_rules())
            self.assertEqual(len(ds['Calib']), 1); self.assertEqual(len(ds['Tune']), 1)
            self.assertEqual(info['labels_skipped'], {'MetaTrain': 2, 'Test': 1})
            self.assertEqual(len(info['metadata_issues']['Calib']), 1)
            targets[3]['B_full'] = 999; write_rows(paths['targets'], targets)
            with self.assertRaisesRegex(ValueError, 'hash mismatch'):
                load_partitions(paths['predictions'], paths['manifest'], paths['targets'], pilot, selected, load_rules())
            selected['provenance']['hashes']['targets'] = file_sha(paths['targets'])
            with self.assertRaisesRegex(ValueError, 'formula mismatch'):
                load_partitions(paths['predictions'], paths['manifest'], paths['targets'], pilot, selected, load_rules())

    def test_loader_does_not_silently_drop_unresolved_calib(self):
        with fixture_directory() as temp:
            paths, preds, meta, targets, _ = dataset_fixture(temp)
            targets[3] = {**deepcopy(targets[2]), 'image_id': 'calib', 'split': 'Calib', 'scene_id': 'scene_calib', 'needs_adjudication': True}
            write_rows(paths['targets'], targets)
            selected = {'provenance': {'hashes': {k: file_sha(paths[v]) for k, v in [('prelabels', 'predictions'), ('manifest', 'manifest'), ('targets', 'targets')]}, 'detector_identity': fixture_bundle()['detector_identity']}}
            pilot = temp / 'pilot.jsonl'; write_rows(pilot, [{'image_id': 'pilot', 'image_sha256': 'a' * 64, 'scene_id': 'pilot'}])
            with self.assertRaisesRegex(ValueError, 'Unresolved target'):
                load_partitions(paths['predictions'], paths['manifest'], paths['targets'], pilot, selected, load_rules())

    def test_release_reload_checksum_and_detector_config_failure(self):
        with fixture_directory() as temp:
            bundle = fixture_bundle(); artifact = save_fixture_artifact(temp, bundle)
            c = calibration(bundle, file_sha(artifact)); p = make_policy(1., c, load_rules(), 'a')
            write_json(temp / 'calibration.json', c); write_json(temp / 'policy.json', p)
            manifest = {'schema_version': 'm31.release_manifest.v1', 'release_id': 'fixture_release',
                        'status': 'candidate_pending_T13_and_T14_peer_review', 'calibration_status': 'calibrated', 'scope_id': 'bdd10',
                        'artifacts': {n: {'sha256': file_sha(temp / n)} for n in ('calibration.json', 'policy.json')},
                        'estimator': {'id': bundle['estimator_id'], 'sha256': file_sha(artifact)},
                        'detector': bundle['detector_identity'], 'policy_id': p['policy_id'],
                        'schema': {'path': 'm31/schema/m31_core_output.schema.json', 'version': 'm31.core_output.v1', 'sha256': file_sha(ROOT / 'm31/schema/m31_core_output.schema.json')},
                        'source_sha256': {r: file_sha(ROOT / r) for r in ('m31_core/conformal.py', 'm31_core/release.py')}}
            path = temp / 'release_manifest.json'; write_json(path, manifest)
            release = load_release(path, artifact)
            out = release.audit(prediction(), META)
            self.assertEqual(out['interval'], [2, 6])
            self.assertTrue(out['qc_flag'])
            missing = release.audit(prediction(), None)
            self.assertEqual(missing['route'], 'Manual')
            self.assertEqual(missing['interval'], [2, 6])
            with self.assertRaises(GroundTruthForbiddenError): release.audit(prediction(), {**META, 'B_full': 0})
            pred = prediction(); pred['weights_sha256'] = 'a' * 64
            out = release.audit(pred, META)
            self.assertEqual(out['route'], 'Manual'); self.assertIsNone(out['interval'])
            for invalid in (None, {'boxes': None}, {**prediction(), 'boxes': None}, {**prediction(), 'boxes': [None]}):
                out = release.audit(invalid, META)
                self.assertEqual(out['route'], 'Manual'); self.assertIsNone(out['interval'])
                self.assertTrue(out['qc_flag'])
            pred = prediction(); pred['boxes'][0].update(class_canonical='unknown', in_supported_scope=False)
            out = release.audit(pred, META)
            self.assertEqual(out['route'], 'Manual'); self.assertIsNone(out['interval'])
            write_json(temp / 'policy.json', {**p, 'qc_required': False})
            with self.assertRaisesRegex(ValueError, 'checksum'): load_release(path, artifact)


if __name__ == '__main__':
    unittest.main()
