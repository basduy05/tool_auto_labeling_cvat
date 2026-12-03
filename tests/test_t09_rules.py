"""T-09 acceptance fixtures: synthetic inputs, never experimental results."""
from __future__ import annotations
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from contextlib import contextmanager
import shutil
import uuid
import unittest
import xml.etree.ElementTree as ET
import jsonschema

from m31_core.autoqc import geometry_features
from m31_core.baselines import baseline_signals
from m31_core.estimator import estimate_and_route
from m31_core.exporter import build_cvat_xml
from m31_core.guards import GroundTruthForbiddenError, reject_ground_truth
from m31_core.metadata import load_metadata_manifest, join_metadata
from m31_core.router_rules import load_rules, rules_digest
from unittest.mock import patch
from types import SimpleNamespace
from m31_core.cli import cmd_infer_and_audit

ROOT = Path(__file__).resolve().parent.parent
META = {'weather': 'clear', 'scene': 'city street', 'timeofday': 'daytime'}


@contextmanager
def fixture_directory():
    # Inherit workspace ACLs on Windows instead of tempfile's restrictive 0700 ACL.
    parent = (ROOT/'scratch').resolve()
    parent.mkdir(exist_ok=True)
    target = (parent/('t09_fixture_'+uuid.uuid4().hex)).resolve()
    target.relative_to(parent)
    target.mkdir()
    try:
        yield target
    finally:
        target.resolve().relative_to(parent)
        shutil.rmtree(target)


def prediction(scores=(0.95,)):
    return {'schema_version': 'm31.prediction.v1', 'image_id': 'fixture', 'image_hash': 'a'*64,
            'image_width': 640, 'image_height': 480, 'model_requested': 'fixture.pt',
            'model_resolved': 'fixture.pt', 'weights_sha256': 'b'*64,
            'class_names_source': 'model_weights_metadata', 'scope_id': 'bdd10',
            'inference_config': {'imgsz': 640, 'conf_threshold': 0.25, 'iou_threshold': 0.65, 'device': 'cpu'},
            'raw_confidence_scale': '0_1', 'boxes': [
                {'box_id': 'b'+str(i), 'xyxy': [20+100*i, 20, 80+100*i, 100],
                 'confidence': score, 'class_canonical': 'car', 'class_original': 'car',
                 'in_supported_scope': True, 'raw_immutable': True} for i, score in enumerate(scores)]}


class TestT09Rules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (ROOT/'scratch').mkdir(exist_ok=True)
    def audit(self, pred=None, **kw):
        kw.setdefault('image_metadata', META)
        out = estimate_and_route(pred if pred is not None else prediction(), **kw)
        schema = json.loads((ROOT/'m31/schema/m31_core_output.schema.json').read_text(encoding='utf-8'))
        jsonschema.Draft202012Validator(schema).validate(out)
        self.assertTrue(out['qc_flag'])
        self.assertEqual(out['score_kind'], 'heuristic')
        self.assertIsNone(out['interval'])
        self.assertEqual(out['interval_status'], 'uncalibrated')
        return out

    def test_b0_is_exact_mean_confidence(self):
        out = self.audit(prediction((0.9, 0.5)), baseline='B0')
        self.assertEqual(out['quality_score'], 70.0)
        self.assertEqual(out['route'], 'Hybrid-assisted')

    def test_all_three_routes_and_qc_flag(self):
        for scores, route in [((0.95,), 'Full-assisted'), ((0.95, 0.5), 'Hybrid-assisted'), ((0.2,), 'Manual')]:
            with self.subTest(route=route): self.assertEqual(self.audit(prediction(scores))['route'], route)

    def test_gray_box_stays_in_raw_and_xml_preview(self):
        pred = prediction((0.95, 0.5, 0.2))
        before = deepcopy(pred)
        out = self.audit(pred)
        self.assertEqual([d['action'] for d in out['box_decisions']], ['keep', 'review', 'drop_candidate'])
        xml = ET.fromstring(build_cvat_xml([pred], core_outputs={'fixture': out}))
        self.assertEqual(len(xml.findall('.//box')), 2)
        self.assertEqual(pred, before)
        self.assertTrue(all(d['raw_preserved'] for d in out['box_decisions']))

    def test_zero_box_has_no_claim_of_zero_effort_or_perfect_quality(self):
        out = self.audit(prediction(()))
        self.assertEqual(out['route'], 'Manual')
        self.assertEqual(out['reasons'], ['no_predictions'])
        self.assertIsNone(out['quality_score'])
        self.assertIsNone(out['expected_edit_burden'])

    def test_manual_preview_is_empty_but_raw_export_can_restore_boxes(self):
        pred = prediction((0.5,))
        out = self.audit(pred)
        manual = build_cvat_xml([pred], core_outputs={'fixture': out}, respect_routes=True)
        self.assertEqual(len(ET.fromstring(manual).findall('.//box')), 0)
        raw = build_cvat_xml([pred], include_drop_candidates=True)
        self.assertEqual(len(ET.fromstring(raw).findall('.//box')), 1)

    def test_input_hash_mismatch_does_not_propose_dropping_boxes(self):
        out = self.audit(prediction((0.1,)), input_reasons=['metadata_image_hash_mismatch'])
        self.assertEqual(out['route'], 'Manual')
        self.assertEqual(out['box_decisions'][0]['action'], 'review')

    def test_missing_unknown_and_undefined_metadata_go_manual(self):
        variants = [None, {}, {**META, 'weather': 'undefined'}, {**META, 'scene': 'unknown'}, {**META, 'timeofday': 1}]
        for metadata in variants:
            with self.subTest(metadata=metadata):
                out = self.audit(image_metadata=metadata)
                self.assertEqual(out['route'], 'Manual')
                self.assertEqual(out['box_decisions'][0]['action'], 'review')

    def test_metadata_adverse_context_prevents_full_only_in_b1(self):
        meta = {**META, 'weather': 'rainy', 'timeofday': 'night'}
        self.assertEqual(self.audit(image_metadata=meta, baseline='B0')['route'], 'Full-assisted')
        self.assertEqual(self.audit(image_metadata=meta, baseline='B1')['route'], 'Hybrid-assisted')

    def test_duplicate_and_overlap_flags_protect_both_boxes(self):
        pred = prediction((0.99, 0.99))
        pred['boxes'][1]['xyxy'] = list(pred['boxes'][0]['xyxy'])
        before = deepcopy(pred)
        signals = baseline_signals(pred, META, load_rules(), 'B1')
        self.assertEqual(signals['autoqc']['health_score'], 90)
        self.assertEqual(signals['quality_score'], 90)
        out = self.audit(pred)
        self.assertEqual([d['action'] for d in out['box_decisions']], ['review', 'review'])
        self.assertEqual(pred, before)
        self.assertEqual(self.audit(pred, baseline='B0')['quality_score'], 99)

    def test_small_and_edge_boxes_review_without_clipping(self):
        for xyxy in ([20, 20, 30, 60], [0, 20, 60, 100]):
            pred = prediction(); pred['boxes'][0]['xyxy'] = list(xyxy)
            before = deepcopy(pred)
            self.assertEqual(self.audit(pred)['box_decisions'][0]['action'], 'review')
            self.assertEqual(pred, before)

    def test_unsupported_classes_are_never_kept_or_relabelled(self):
        pred = prediction((0.95, 0.95)); pred['scope_id'] = 'coco7_bdd10_fallback'
        pred['boxes'][1].update(class_canonical='person', class_original='person', in_supported_scope=False)
        out = self.audit(pred)
        self.assertEqual(out['route'], 'Hybrid-assisted')
        self.assertEqual(out['box_decisions'][1]['action'], 'review')
        self.assertEqual(pred['boxes'][1]['class_canonical'], 'person')

    def test_malformed_inputs_fail_closed_without_nan_or_crash(self):
        variants = [[], {}, {'image_id': 'bad'}]
        for field, value in [('confidence', float('nan')), ('confidence', float('inf')), ('confidence', True),
                             ('xyxy', [-1, 0, 30, 50]), ('xyxy', [0, 0, 0, 0]),
                             ('class_canonical', None), ('raw_immutable', False), ('in_supported_scope', False)]:
            pred = prediction(); pred['boxes'][0][field] = value; variants.append(pred)
        pred = prediction((0.95, 0.95)); pred['boxes'][1]['box_id'] = 'b0'; variants.append(pred)
        for pred in variants:
            with self.subTest(pred=repr(pred)[:100]):
                out = self.audit(pred)
                self.assertEqual(out['route'], 'Manual')
                self.assertIn('invalid_input', out['reasons'])
                json.dumps(out, allow_nan=False)

    def test_gt_is_rejected_even_nested_null_and_metadata(self):
        for gt in [None, [], {'anything': 1}]:
            with self.assertRaises(GroundTruthForbiddenError): reject_ground_truth({'nested': [{'targets': gt}]})
            with self.assertRaises(GroundTruthForbiddenError): self.audit(image_metadata={**META, 'gt': gt})

    def test_threshold_boundaries_are_versioned_and_gray_is_review(self):
        out = self.audit(prediction((0.7, 0.3, 0.31)), baseline='B0')
        self.assertEqual([d['action'] for d in out['box_decisions']], ['keep', 'drop_candidate', 'review'])
        config = load_rules(); initial = rules_digest(config)
        config['confidence']['keep_min'] = 0.75
        self.assertNotEqual(rules_digest(config), initial)
        self.assertEqual(self.audit(rules=config)['artifact_versions']['rules_sha256'], rules_digest(config))

    def test_bad_rules_or_fake_calibration_are_rejected(self):
        config = load_rules(); config['confidence']['drop_max'] = 0.95
        with self.assertRaises(ValueError): self.audit(rules=config)
        with self.assertRaises(ValueError): self.audit(calibration_id='C90')

    def test_manifest_whitelist_hash_join_and_duplicate_guard(self):
        with fixture_directory() as temp:
            path = Path(temp)/'manifest.jsonl'
            record = {'image_id': 'fixture', 'image_sha256': 'a'*64, 'split': 'Tune', 'attributes': META,
                      'gt_json_path': 'DO_NOT_OPEN_THIS_FILE', 'targets': 'NEVER_PASS_TO_INFERENCE'}
            path.write_text(json.dumps(record)+'\n', encoding='utf-8')
            rows = load_metadata_manifest(path)
            self.assertNotIn('targets', rows['fixture'])
            self.assertNotIn('gt_json_path', rows['fixture'])
            self.assertEqual(join_metadata(prediction(), rows), (META, []))
            pred = prediction(); pred['image_hash'] = 'c'*64
            metadata, reasons = join_metadata(pred, rows)
            self.assertEqual(self.audit(pred, image_metadata=metadata, input_reasons=reasons)['route'], 'Manual')
            path.write_text((json.dumps(record)+'\n')*2, encoding='utf-8')
            with self.assertRaises(ValueError): load_metadata_manifest(path)

    def test_cli_uses_same_core_and_excludes_holdouts(self):
        with fixture_directory() as temp:
            temp = Path(temp); cache = temp/'preds.jsonl'; manifest = temp/'manifest.jsonl'; output = temp/'out.jsonl'
            predrows = []; metarows = []
            for split in ['MetaTrain', 'Tune', 'Calib', 'Test', 'Pilot']:
                pred = prediction(); pred['image_id'] = split; predrows.append(pred)
                metarows.append({'image_id': split, 'image_sha256': pred['image_hash'], 'split': split, 'attributes': META})
            cache.write_text(''.join(json.dumps(p)+'\n' for p in predrows), encoding='utf-8')
            manifest.write_text(''.join(json.dumps(p)+'\n' for p in metarows), encoding='utf-8')
            proc = subprocess.run([sys.executable, '-B', '-m', 'm31_core.cli', 'audit-cache', '--predictions', str(cache),
                                   '--manifest', str(manifest), '--out', str(output)], cwd=ROOT, capture_output=True, text=True, timeout=30)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads(proc.stdout)['audited'], 2)
            outputs = [json.loads(s) for s in output.read_text(encoding='utf-8').splitlines()]
            self.assertEqual([r['image_id'] for r in outputs], ['MetaTrain', 'Tune'])
            self.assertEqual(outputs[0], estimate_and_route(predrows[0], image_metadata=META))

    def test_cli_invalid_nonobject_records_still_return_manual(self):
        with fixture_directory() as temp:
            cache, output = temp/'bad.jsonl', temp/'out.jsonl'
            cache.write_text('[]\n{"image_id": []}\n', encoding='utf-8')
            proc = subprocess.run([sys.executable, '-B', '-m', 'm31_core.cli', 'audit-cache',
                                   '--predictions', str(cache), '--out', str(output)],
                                  cwd=ROOT, capture_output=True, text=True, timeout=30)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            rows = [json.loads(s) for s in output.read_text(encoding='utf-8').splitlines()]
            self.assertEqual([r['route'] for r in rows], ['Manual', 'Manual'])
            self.assertEqual(len({r['image_id'] for r in rows}), 2)

    def test_inference_cli_does_not_run_detector_on_holdouts(self):
        with fixture_directory() as temp:
            manifest, images, output = temp/'metadata.jsonl', temp/'images.jsonl', temp/'out.jsonl'
            splits = ['MetaTrain', 'Tune', 'Calib', 'Test', 'Pilot']
            manifest.write_text(''.join(json.dumps({'image_id': split, 'image_sha256': 'a'*64,
                                                   'split': split, 'attributes': META})+'\n' for split in splits), encoding='utf-8')
            images.write_text(''.join(json.dumps({'image_id': split, 'image_path': split+'.jpg'})+'\n' for split in splits), encoding='utf-8')
            args = SimpleNamespace(images=str(images), manifest=str(manifest), rules=None, limit=0,
                                   model='fixture.pt', conf=0.25, iou=0.65, imgsz=640, device='cpu',
                                   scope='bdd10', baseline='B1', cache=None, out=str(output), export_xml=None, export_coco=None)
            def infer(path, model, **kw):
                pred = prediction(); pred['image_id'] = kw['image_id']; return pred, None
            with patch('m31_core.cli.run_yolo_inference', side_effect=infer) as mock:
                cmd_infer_and_audit(args)
                self.assertEqual(mock.call_count, 2)
                self.assertEqual([c.kwargs['image_id'] for c in mock.call_args_list], ['MetaTrain', 'Tune'])


if __name__ == '__main__': unittest.main()
