"""Regression and integration tests for M31 T-05 deliverables."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import jsonschema
from fastapi.testclient import TestClient
from PIL import Image
from referencing import Registry, Resource

import server
from detector_adapter import (
    ModelIdentityMismatchError,
    ModelWeightsNotFoundError,
    adapt_autocvat_predict_response,
    compute_file_sha256,
    inspect_model_catalog,
    resolve_weights,
)
from m31_core.estimator import estimate_and_route
from m31_core.evaluator import evaluate_detections
from m31_core.exporter import (
    build_cvat_xml,
    export_with_existing_coco_converter,
    verify_coco_roundtrip,
    verify_cvat_xml_roundtrip,
)
from m31_core.guards import GroundTruthForbiddenError, validate_inference_request


ROOT = Path(__file__).resolve().parent.parent


def _make_dummy_zip(gt_label: str = "pedestrian") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (640, 480), (120, 120, 120)).save(buf, format="JPEG")
    cvat_xml = f"""<?xml version="1.0" encoding="utf-8"?>
<annotations><version>1.1</version>
  <image id="0" name="test.jpg" width="640" height="480">
    <box label="{gt_label}" source="manual" occluded="0" xtl="100.0" ytl="100.0" xbr="200.0" ybr="250.0" z_order="0"/>
  </image>
</annotations>"""
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w") as zf:
        zf.writestr("images/test.jpg", buf.getvalue())
        zf.writestr("annotations.xml", cvat_xml)
    return zbuf.getvalue()


def _schema_validator(schema_name: str) -> jsonschema.Draft202012Validator:
    schema_dir = ROOT / "m31" / "schema"
    pred_schema = json.loads((schema_dir / "prediction_normalized.schema.json").read_text(encoding="utf-8"))
    target_schema = json.loads((schema_dir / schema_name).read_text(encoding="utf-8"))
    registry = Registry().with_resource(
        "prediction_normalized.schema.json", Resource.from_contents(pred_schema)
    )
    return jsonschema.Draft202012Validator(target_schema, registry=registry)


class TestM31T05EvaluatorAndIdentity(unittest.TestCase):
    def test_class_mismatch_regression_yields_fp1_fn1_tp0(self):
        # Core evaluator: GT pedestrian vs Pred car at IoU=1.0 -> TP=0, FP=1, FN=1
        res = evaluate_detections(
            [
                {
                    "image_id": "img_1",
                    "width": 640,
                    "height": 480,
                    "gts": [{"label": "pedestrian", "box": [100.0, 100.0, 200.0, 250.0]}],
                    "preds": [{"label": "car", "box": [100.0, 100.0, 200.0, 250.0], "score": 0.95}],
                }
            ],
            iou_thresh=0.50,
            use_cocoeval=True,
        )
        m = res["metrics"]
        self.assertEqual(m["tp"], 0)
        self.assertEqual(m["fp"], 1)
        self.assertEqual(m["fn"], 1)
        self.assertEqual(m["precision_pct"], 0.0)
        self.assertEqual(m["recall_pct"], 0.0)
        self.assertEqual(m["f1_pct"], 0.0)
        self.assertEqual(m["ap_status"], "cocoeval")
        self.assertEqual(m["map50_pct"], 0.0)

        by_cls = {row["class"]: row for row in res["per_class"]}
        self.assertEqual(by_cls["car"]["fp"], 1)
        self.assertEqual(by_cls["car"]["tp"], 0)
        self.assertEqual(by_cls["pedestrian"]["fn"], 1)
        self.assertEqual(by_cls["pedestrian"]["tp"], 0)

    def test_golden_endpoint_class_mismatch_regression(self):
        zip_bytes = _make_dummy_zip("pedestrian")
        fake_pred = {
            "shapes": [
                {
                    "type": "rectangle",
                    "label_name": "car",
                    "points": [100.0, 100.0, 200.0, 250.0],
                    "confidence": 95,
                }
            ],
            "timing": {"inference_ms": 5.0},
        }
        client = TestClient(server.app)
        with patch.object(server, "load_model", return_value=object()), patch.object(
            server, "execute_model_inference", return_value=fake_pred
        ):
            resp = client.post(
                "/qa/golden_dataset/evaluate",
                files={"file": ("repro.zip", zip_bytes, "application/zip")},
                data={"model_name": "yolo11n.pt", "conf": "0.25", "iou_thresh": "0.5"},
            )
        self.assertEqual(resp.status_code, 200)
        m = resp.json()["metrics"]
        self.assertEqual(m["tp"], 0)
        self.assertEqual(m["fp"], 1)
        self.assertEqual(m["fn"], 1)
        self.assertEqual(m["f1_pct"], 0.0)

    def test_cocoeval_confidence_ranking_and_unavailable_na(self):
        # High-conf FP followed by low-conf TP yields AP50 = 0.5 (50.0%), NOT mean precision
        records = [
            {
                "image_id": "img_rank",
                "width": 640,
                "height": 480,
                "gts": [{"label": "car", "box": [10.0, 10.0, 110.0, 110.0]}],
                "preds": [
                    {"label": "car", "box": [300.0, 300.0, 400.0, 400.0], "score": 0.95},
                    {"label": "car", "box": [10.0, 10.0, 110.0, 110.0], "score": 0.40},
                ],
            }
        ]
        res_coco = evaluate_detections(records, use_cocoeval=True)
        self.assertEqual(res_coco["metrics"]["ap_status"], "cocoeval")
        self.assertAlmostEqual(res_coco["metrics"]["map50_pct"], 50.0, delta=1.0)

        # When COCOeval unavailable -> N/A (None) instead of fake mean precision
        res_na = evaluate_detections(records, use_cocoeval=False)
        self.assertEqual(res_na["metrics"]["ap_status"], "unavailable")
        self.assertIsNone(res_na["metrics"]["map50_pct"])

    def test_model_identity_fail_closed_and_health_catalog(self):
        with self.assertRaises(ModelWeightsNotFoundError):
            resolve_weights("nonexistent_bdd10_fake.pt", allow_fallback=False)

        yolo11n_path, yolo11n_sha, fallback = resolve_weights("yolo11n.pt", allow_fallback=False)
        self.assertFalse(fallback)
        self.assertEqual(yolo11n_path.name, "yolo11n.pt")

        with self.assertRaises(ModelIdentityMismatchError):
            resolve_weights("yolo11n.pt", allow_fallback=False, expected_sha256="0" * 64)

        client = TestClient(server.app)
        # Strict /load_model rejects missing weights with HTTP 404
        r_miss = client.post(
            "/load_model", data={"model_name": "nonexistent_bdd10_fake.pt", "strict": "true"}
        )
        self.assertEqual(r_miss.status_code, 404)

        # Strict /qa/golden_dataset/evaluate rejects missing weights with HTTP 404
        r_eval_miss = client.post(
            "/qa/golden_dataset/evaluate",
            files={"file": ("repro.zip", _make_dummy_zip(), "application/zip")},
            data={"model_name": "nonexistent_bdd10_fake.pt"},
        )
        self.assertEqual(r_eval_miss.status_code, 404)

        # Valid /load_model returns requested/resolved/hash/class_names
        r_ok = client.post("/load_model", data={"model_name": "yolo11n.pt", "strict": "true"})
        self.assertEqual(r_ok.status_code, 200)
        body = r_ok.json()
        self.assertEqual(body["model_requested"], "yolo11n.pt")
        self.assertEqual(body["model_resolved"], "yolo11n.pt")
        self.assertEqual(body["weights_sha256"], yolo11n_sha)
        self.assertFalse(body["fallback_used"])
        self.assertIn("0", body["class_names"])

        # /health distinguishes installed_models vs available_models/model_catalog
        r_health = client.get("/health").json()
        self.assertNotIn("yolo26m.pt", r_health["installed_models"])
        self.assertIn("yolo26m.pt", r_health["available_models"])
        self.assertIn("yolo11n.pt", r_health["installed_models"])
        catalog_map = {c["name"]: c for c in r_health["model_catalog"]}
        self.assertTrue(catalog_map["yolo11n.pt"]["installed"])
        self.assertFalse(catalog_map["yolo26m.pt"]["installed"])
        self.assertTrue(catalog_map["yolo26m.pt"]["available"])


class TestM31T05AdapterCoreCLIRoundTrip(unittest.TestCase):
    def test_adapter_normalization_schema_and_coco7_scope(self):
        raw_resp = {
            "image_width": 960,
            "image_height": 540,
            "timing": {"inference_ms": 120.5},
            "shapes": [
                {"type": "rectangle", "label_name": "car", "points": [10.0, 20.0, 200.0, 180.0], "confidence": 87},
                {"type": "rectangle", "label_name": "person", "points": [50.0, 50.0, 90.0, 150.0], "confidence": 42},
                {"type": "rectangle", "label_name": "stop sign", "points": [300.0, 40.0, 340.0, 80.0], "confidence": 75},
            ],
        }
        pred = adapt_autocvat_predict_response(
            raw_resp,
            image_id="sample_01",
            image_hash="a" * 64,
            model_requested="yolo11n.pt",
            model_resolved="yolo11n.pt",
            weights_sha256="b" * 64,
            scope_id="coco7_bdd10_fallback",
        )
        _schema_validator("prediction_normalized.schema.json").validate(pred)
        self.assertEqual(pred["raw_confidence_scale"], "0_100")
        self.assertAlmostEqual(pred["boxes"][0]["confidence"], 0.87, places=4)
        self.assertTrue(pred["boxes"][0]["in_supported_scope"])
        # COCO person and stop sign must NOT be silently mapped or marked supported in COCO7 scope
        self.assertEqual(pred["boxes"][1]["class_canonical"], "person")
        self.assertFalse(pred["boxes"][1]["in_supported_scope"])
        self.assertEqual(pred["boxes"][2]["class_canonical"], "stop sign")
        self.assertFalse(pred["boxes"][2]["in_supported_scope"])

        core_out = estimate_and_route(pred)
        _schema_validator("m31_core_output.schema.json").validate(core_out)
        self.assertEqual(core_out["score_kind"], "heuristic")
        self.assertEqual(core_out["interval_status"], "uncalibrated")
        self.assertTrue(core_out["qc_flag"])

    def test_zero_box_and_gt_rejection(self):
        zero_pred = adapt_autocvat_predict_response(
            {"image_width": 640, "image_height": 480, "shapes": []},
            image_id="empty_img",
            image_hash="c" * 64,
            model_requested="yolo11n.pt",
            model_resolved="yolo11n.pt",
            weights_sha256="d" * 64,
            scope_id="coco7_bdd10_fallback",
        )
        core_zero = estimate_and_route(zero_pred)
        _schema_validator("m31_core_output.schema.json").validate(core_zero)
        self.assertIsNone(core_zero["quality_score"])
        self.assertEqual(core_zero["route"], "Manual")
        self.assertEqual(core_zero["reasons"], ["no_predictions"])
        self.assertTrue(core_zero["qc_flag"])

        bad_req = {
            "schema_version": "m31.inference_request.v1",
            "image_id": "empty_img",
            "image_width": 640,
            "image_height": 480,
            "prediction": zero_pred,
            "ground_truth": [{"label": "car", "xyxy": [1, 2, 3, 4]}],
        }
        with self.assertRaises(GroundTruthForbiddenError):
            validate_inference_request(bad_req)

        client = TestClient(server.app)
        r_gt = client.post("/m31/audit", json=bad_req)
        self.assertEqual(r_gt.status_code, 400)

    def test_exporter_roundtrip_and_cli_cache_and_live_m31_endpoint(self):
        pred = adapt_autocvat_predict_response(
            {
                "image_width": 960,
                "image_height": 540,
                "shapes": [
                    {"type": "rectangle", "label_name": "car", "points": [12.5, 34.0, 212.5, 194.0], "confidence": 91},
                    {"type": "rectangle", "label_name": "truck", "points": [300.0, 50.0, 500.0, 250.0], "confidence": 82},
                ],
            },
            image_id="rt_01",
            image_hash="e" * 64,
            model_requested="yolo11n.pt",
            model_resolved="yolo11n.pt",
            weights_sha256="f" * 64,
            scope_id="coco7_bdd10_fallback",
        )
        metadata = {"weather": "clear", "scene": "city street", "timeofday": "daytime"}
        core_out = estimate_and_route(pred, image_metadata=metadata)

        xml_text = build_cvat_xml([pred], core_outputs={"rt_01": core_out})
        xml_rt = verify_cvat_xml_roundtrip([pred], xml_text)
        self.assertTrue(xml_rt["passed"])
        self.assertEqual(xml_rt["boxes"], 2)

        coco_json = export_with_existing_coco_converter([pred])
        coco_rt = verify_coco_roundtrip([pred], coco_json)
        self.assertTrue(coco_rt["passed"])
        self.assertEqual(coco_rt["boxes"], 2)

        # Test shared CLI reading prediction cache
        tmp_dir = ROOT / "m31" / "_t05_tmp_test"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        cache_path = tmp_dir / "cache.jsonl"
        out_path = tmp_dir / "audit.jsonl"
        xml_path = tmp_dir / "export.xml"
        coco_path = tmp_dir / "export_coco.json"
        metadata_path = tmp_dir / "metadata.jsonl"
        cache_path.write_text(json.dumps(pred) + "\n", encoding="utf-8")
        metadata_path.write_text(json.dumps({"image_id": pred["image_id"], "image_sha256": pred["image_hash"],
                                             "split": "Tune", "attributes": metadata}) + "\n", encoding="utf-8")

        try:
            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "m31_core.cli",
                    "audit-cache",
                    "--predictions",
                    str(cache_path),
                    "--manifest",
                    str(metadata_path),
                    "--out",
                    str(out_path),
                    "--export-xml",
                    str(xml_path),
                    "--export-coco",
                    str(coco_path),
                ],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            audited_rows = [json.loads(l) for l in out_path.read_text(encoding="utf-8").splitlines() if l.strip()]
            self.assertEqual(len(audited_rows), 1)
            _schema_validator("m31_core_output.schema.json").validate(audited_rows[0])
            self.assertTrue(verify_cvat_xml_roundtrip([pred], xml_path.read_text(encoding="utf-8"))["passed"])
            self.assertTrue(verify_coco_roundtrip([pred], coco_path.read_text(encoding="utf-8"))["passed"])
        finally:
            for p in (cache_path, out_path, xml_path, coco_path, metadata_path):
                if p.exists():
                    p.unlink()
            if tmp_dir.exists():
                tmp_dir.rmdir()

        # Test /m31/audit endpoint with real image sample_01.jpg + yolo11n.pt
        sample_img = ROOT.parent.parent / "hackathon" / "sample_data" / "images" / "sample_01.jpg"
        if sample_img.is_file():
            client = TestClient(server.app)
            with sample_img.open("rb") as f:
                r = client.post(
                    "/m31/audit",
                    files={"file": ("sample_01.jpg", f, "image/jpeg")},
                    data={"model_name": "yolo11n.pt", "conf": "0.25", "export_xml": "true"},
                )
            self.assertEqual(r.status_code, 200)
            payload = r.json()
            _schema_validator("prediction_normalized.schema.json").validate(payload["prediction"])
            _schema_validator("m31_core_output.schema.json").validate(payload["m31_audit"])
            self.assertIn("cvat_xml", payload)
            self.assertEqual(payload["model_identity"]["weights_sha256"], compute_file_sha256(ROOT / "weights" / "yolo11n.pt"))


if __name__ == "__main__":
    unittest.main()
