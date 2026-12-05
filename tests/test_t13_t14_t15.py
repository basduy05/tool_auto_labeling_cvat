"""Comprehensive T-13, T-14, and T-15 R2 estimator, Split Conformal, and integration tests."""

from __future__ import annotations

import base64
import copy
import json
import math
from pathlib import Path

import jsonschema
import pytest
from fastapi.testclient import TestClient
from referencing import Registry, Resource

import server
from detector_adapter import BDD10_VERIFIED_SHA256
from m31_core.estimator import compute_r2_cache_key, estimate_and_route, load_r2_release_bundle
from m31_core.features import TRACK_A_BOX_FEATURES, extract_box_and_image_features
from m31_core.guards import GroundTruthForbiddenError
from m31_core.router_rules import load_rules
from m31_core.telemetry import build_pilot_telemetry_records

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def sample_image() -> Path:
    """Only the detector integration test needs an external BDD100K image."""
    image_dir = ROOT / "data" / "raw" / "bdd100k" / "images" / "100k" / "val"
    image = next(image_dir.glob("*.jpg"), None)
    if image is None:
        pytest.skip(f"BDD100K detector integration requires a local JPEG in {image_dir}")
    return image


def _schema_validator(schema_name: str) -> jsonschema.Draft202012Validator:
    schema_dir = ROOT / "m31" / "schema"
    pred_schema = json.loads((schema_dir / "prediction_normalized.schema.json").read_text(encoding="utf-8"))
    target_schema = json.loads((schema_dir / schema_name).read_text(encoding="utf-8"))
    registry = Registry().with_resource(
        "prediction_normalized.schema.json", Resource.from_contents(pred_schema)
    )
    return jsonschema.Draft202012Validator(target_schema, registry=registry)


def test_t13_and_t14_frozen_artifacts_and_conformal_invariants():
    sel = json.loads((ROOT / "reports" / "m31_t13" / "selection.json").read_text(encoding="utf-8"))
    cal = json.loads((ROOT / "reports" / "m31_t14" / "calibration.json").read_text(encoding="utf-8"))
    pol = json.loads((ROOT / "configs" / "policy_v1.json").read_text(encoding="utf-8"))

    assert sel["splits"] == {"MetaTrain_fit": 996, "Tune_select": 400, "Calib": 0, "Test": 0, "Pilot": 0}
    assert sel["beats_B1_on_tune"] is True
    assert sel["model_mode"] == "ml_uncalibrated"

    assert cal["n_cal"] == 300
    assert cal["k_order_statistic"] == math.ceil((300 + 1) * 0.90)
    assert cal["interval_status"] == "calibrated"
    assert cal["pre_clip_width"] == pytest.approx(2.0 * cal["q"], abs=1e-4)

    assert pol["status"] == "locked_on_tune_before_test"
    assert pol["qc_always_on"] is True


def test_r2_bundle_hash_verification_fails_closed(synthetic_release_root):
    bundle = load_r2_release_bundle(synthetic_release_root, verify_hashes=True, use_cache=False)
    assert bundle["calibration"]["q"] > 0

    tampered = copy.deepcopy(bundle)
    # Also test verify flag on fake directory
    with pytest.raises((FileNotFoundError, ValueError)):
        load_r2_release_bundle(ROOT / "nonexistent_dir", verify_hashes=True, use_cache=False)

    # Cache key changes cleanly when detector or widget hash changes
    dummy_pred = {"image_hash": "a" * 64, "weights_sha256": BDD10_VERIFIED_SHA256, "scope_id": "bdd10", "inference_config": {"imgsz": 640}}
    k1 = compute_r2_cache_key(dummy_pred, tampered, widget_bundle_sha256="1" * 64)
    k2 = compute_r2_cache_key(dummy_pred, tampered, widget_bundle_sha256="2" * 64)
    assert k1 != k2

    # Mutating a declared file must fail hash verification, even when its JSON remains valid.
    policy = synthetic_release_root / 'configs/policy_v1.json'
    policy.write_bytes(policy.read_bytes() + b'\n')
    with pytest.raises(ValueError, match='Checksum mismatch'):
        load_r2_release_bundle(synthetic_release_root, verify_hashes=True, use_cache=False)


def test_no_gt_features_reject_gt():
    rules = load_rules()
    pred = {
        "schema_version": "m31.prediction.v1",
        "image_id": "x1",
        "image_hash": "a" * 64,
        "image_width": 1280,
        "image_height": 720,
        "model_requested": "weights/bdd10_best.pt",
        "model_resolved": "bdd10_best.pt",
        "weights_sha256": BDD10_VERIFIED_SHA256,
        "class_names_source": "explicit_mapping_verified",
        "scope_id": "bdd10",
        "inference_config": {"imgsz": 640, "conf_threshold": 0.25, "iou_threshold": 0.65, "device": "cpu"},
        "raw_confidence_scale": "0_1",
        "boxes": [
            {
                "box_id": "b0",
                "xyxy": [10.0, 20.0, 120.0, 160.0],
                "confidence": 0.85,
                "class_canonical": "car",
                "class_original": "car",
                "in_supported_scope": True,
                "raw_immutable": True,
            }
        ],
    }
    b_rows, _ = extract_box_and_image_features(pred, rules=rules)
    assert len(b_rows) == 1
    assert all(col in b_rows[0] for col in TRACK_A_BOX_FEATURES)

    with pytest.raises(GroundTruthForbiddenError):
        extract_box_and_image_features(pred, rules=rules, image_metadata={"gt": []})


def test_t15_api_r2_calibrated_end_to_end_and_edge_cases(sample_image: Path):
    client = TestClient(server.app)
    img_b64 = base64.b64encode(sample_image.read_bytes()).decode("ascii")
    payload = {
        "image_base64": f"data:image/jpeg;base64,{img_b64}",
        "image_id": sample_image.stem,
        "model_name": "weights/bdd10_best.pt",
        "scope_id": "bdd10",
        "baseline": "r2",
        "export_xml": False,
        "image_metadata": {"weather": "clear", "scene": "city street", "timeofday": "daytime"},
    }
    resp = client.post("/m31/audit", json=payload)
    assert resp.status_code == 200, resp.text
    audit = resp.json()["m31_audit"]
    _schema_validator("m31_core_output.schema.json").validate(audit)
    assert audit["score_kind"] == "ml_uncalibrated"  # C90 calibrates burden, not box probabilities.
    assert audit["interval_status"] == "calibrated"
    assert audit["qc_flag"] is True
    assert audit["artifact_versions"]["calibration_id"].startswith("split_conformal_r2_")
    assert audit["artifact_versions"]["cache_key"]
    lo, hi = audit["interval"]
    q = load_r2_release_bundle()["calibration"]["q"]
    assert lo == pytest.approx(max(0.0, audit["expected_edit_burden"] - q), abs=1e-4)
    assert hi == pytest.approx(audit["expected_edit_burden"] + q, abs=1e-4)

    # Zero-box under R2 must force Manual and unavailable interval
    zero_pred = {
        "schema_version": "m31.prediction.v1",
        "image_id": "zero_r2",
        "image_hash": "b" * 64,
        "image_width": 1280,
        "image_height": 720,
        "model_requested": "weights/bdd10_best.pt",
        "model_resolved": "bdd10_best.pt",
        "weights_sha256": BDD10_VERIFIED_SHA256,
        "class_names_source": "explicit_mapping_verified",
        "scope_id": "bdd10",
        "inference_config": {"imgsz": 640, "conf_threshold": 0.25, "iou_threshold": 0.65, "device": "cpu"},
        "raw_confidence_scale": "0_1",
        "boxes": [],
    }
    z_out = estimate_and_route(zero_pred, image_metadata=payload["image_metadata"], baseline="r2")
    _schema_validator("m31_core_output.schema.json").validate(z_out)
    assert z_out["route"] == "Manual"
    assert z_out["interval"] is None
    assert z_out["interval_status"] == "unavailable"


def test_pilot_telemetry_conversion_matches_schema():
    events = [
        {"event": "session_start", "session_id": "s1", "person": "kien", "block_id": "A", "condition": "m31", "ts": "2026-12-09T09:00:00Z"},
        {"event": "estimate_loaded", "session_id": "s1", "image": "img1.jpg", "frame": 0, "latency_ms": 140.0, "model": "bdd10_best.pt", "ts": "2026-12-09T09:00:01Z"},
        {"event": "preview", "session_id": "s1", "image": "img1.jpg", "frame": 0, "route": "Hybrid-assisted", "ts": "2026-12-09T09:00:02Z"},
        {"event": "apply", "session_id": "s1", "image": "img1.jpg", "frame": 0, "route": "Hybrid-assisted", "ts": "2026-12-09T09:00:04Z"},
        {"event": "pause", "session_id": "s1", "image": "img1.jpg", "frame": 0, "ts": "2026-12-09T09:00:05Z"},
        {"event": "resume", "session_id": "s1", "image": "img1.jpg", "frame": 0, "ts": "2026-12-09T09:00:08Z"},
        {"event": "image_end", "session_id": "s1", "image": "img1.jpg", "frame": 0, "active_ms": 12000.0, "ts": "2026-12-09T09:00:15Z"},
        {"event": "telemetry_export", "session_id": "s1", "image": "img1.jpg", "frame": 0, "export_ms": 12.5, "ts": "2026-12-09T09:00:16Z"},
        {"event": "session_end", "session_id": "s1", "person": "kien", "block_id": "A", "condition": "m31", "ts": "2026-12-09T09:00:17Z"},
    ]
    recs = build_pilot_telemetry_records(events, default_widget_sha256="a" * 64)
    assert len(recs) == 1
    schema = json.loads((ROOT / "m31" / "schema" / "pilot_telemetry.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(recs[0], schema)
    assert recs[0]["import_ms"] == 140.0
    assert recs[0]["export_ms"] == 12.5
    assert recs[0]["condition"] == "AutoCVAT+M31"
    assert len(recs[0]["pauses"]) == 1
