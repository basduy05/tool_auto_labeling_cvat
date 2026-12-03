"""Real adapter, core, and server edge-case smoke tests for M31 T-07.

Exercises the actual T-05 and T-03 implementations:
  1. missing_weights: detector_adapter.resolve_weights, FailClosedDetector, server.load_model_with_identity
  2. resolved_mismatch: SHA-256 mismatch fail-closed across adapter, runner, and server
  3. zero_box: m31.prediction.v1 -> m31_core.estimate_and_route -> build_cvat_xml round-trip
  4. corrupt_input_and_gt_guard: unreadable image handling + GT field rejection
  5. confidence_0_100: legacy AutoCVAT /predict 0..100 integer scale normalization + raw immutability
  6. bdd10_pred_aliases: explicit person/bike/motor -> pedestrian/bicycle/motorcycle mapping check
"""

from __future__ import annotations

import copy
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import cv2
import numpy as np

from tools.m31_t03.detector_runner import (
    DetectorSpec,
    FailClosedDetector,
    ensure_ultralytics_config_dir,
)

# Set writable YOLO_CONFIG_DIR before importing ultralytics / server.
ensure_ultralytics_config_dir()

from detector_adapter import (  # noqa: E402
    ModelIdentityMismatchError,
    ModelWeightsNotFoundError,
    adapt_autocvat_predict_response,
    compute_file_sha256,
    resolve_weights,
    run_yolo_inference,
)
from m31_core.estimator import estimate_and_route  # noqa: E402
from m31_core.exporter import build_cvat_xml, verify_cvat_xml_roundtrip  # noqa: E402
from m31_core.guards import (  # noqa: E402
    GroundTruthForbiddenError,
    reject_ground_truth,
    validate_inference_request,
    validate_normalized_prediction,
)
from tools.m31_t03.export_prelabels import load_inference_manifest  # noqa: E402


def _make_dummy_model_with_names(names: Dict[int, str], boxes: Optional[List[Dict[str, Any]]] = None) -> Any:
    """Create a lightweight Ultralytics-compatible stub for deterministic adapter smoke tests."""
    class _TensorStub:
        def __init__(self, arr: np.ndarray) -> None:
            self._arr = arr

        def cpu(self) -> "_TensorStub":
            return self

        def int(self) -> "_TensorStub":
            self._arr = self._arr.astype(int)
            return self

        def tolist(self) -> List[Any]:
            return self._arr.tolist()

    class _BoxesStub:
        def __init__(self, rows: List[Dict[str, Any]]) -> None:
            self._rows = rows
            self.xyxy = _TensorStub(np.array([r["xyxy"] for r in rows], dtype=float))
            self.conf = _TensorStub(np.array([r["conf"] for r in rows], dtype=float))
            self.cls = _TensorStub(np.array([r["cls"] for r in rows], dtype=int))

        def __len__(self) -> int:
            return len(self._rows)

    class _ResStub:
        def __init__(self, rows: List[Dict[str, Any]]) -> None:
            self.boxes = _BoxesStub(rows) if rows else None

    class _ModelStub:
        def __init__(self) -> None:
            self.names = names
            self.task = "detect"

        def predict(self, **kwargs: Any) -> List[_ResStub]:
            src = kwargs.get("source")
            if isinstance(src, list):
                return [_ResStub(boxes or []) for _ in src]
            return [_ResStub(boxes or [])]

    return _ModelStub()


def _check_missing_weights(
    work_dir: Path,
    server_mod: Any,
    log_lines: List[str],
) -> str:
    missing_path = work_dir / "non_existent_t07_weights.pt"
    try:
        resolve_weights(str(missing_path), allow_fallback=False)
        return "FAIL (detector_adapter.resolve_weights did not raise)"
    except ModelWeightsNotFoundError as exc_adapter:
        pass

    spec = DetectorSpec(
        candidate_id="smoke_missing",
        family="BDD10",
        weights_path=str(missing_path),
        scope_id="bdd10",
    )
    try:
        FailClosedDetector(spec=spec, model_loader=lambda p, s: _make_dummy_model_with_names({0: "car"}))
        return "FAIL (FailClosedDetector did not raise)"
    except FileNotFoundError as exc_det:
        det_msg = str(exc_det)

    try:
        server_mod.load_model_with_identity("non_existent_t07_weights.pt", strict=True)
        return "FAIL (server.load_model_with_identity strict=True did not raise)"
    except ModelWeightsNotFoundError as exc_srv:
        srv_msg = str(exc_srv)

    log_lines.append(
        "[PASS] missing_weights: "
        f"resolve_weights->ModelWeightsNotFoundError; "
        f"FailClosedDetector->FileNotFoundError({det_msg}); "
        f"server.load_model_with_identity(strict=True)->ModelWeightsNotFoundError({srv_msg})"
    )
    return "PASS"


def _check_resolved_mismatch(
    weights_path: Path,
    expected_sha256: Optional[str],
    server_mod: Any,
    log_lines: List[str],
) -> str:
    actual_sha = compute_file_sha256(weights_path)
    if expected_sha256 and actual_sha.lower() != expected_sha256.strip().lower():
        raise ValueError(
            f"Provided expected_sha256 does not match weights on disk: {expected_sha256} vs {actual_sha}"
        )

    wrong_sha = ("0" if actual_sha[0] != "0" else "f") * 64
    try:
        resolve_weights(str(weights_path), allow_fallback=False, expected_sha256=wrong_sha)
        return "FAIL (resolve_weights did not reject wrong SHA-256)"
    except ModelIdentityMismatchError:
        pass

    spec = DetectorSpec(
        candidate_id="smoke_bad_sha",
        family="BDD10",
        weights_path=str(weights_path),
        expected_sha256=wrong_sha,
        scope_id="bdd10",
    )
    try:
        FailClosedDetector(spec=spec, model_loader=lambda p, s: _make_dummy_model_with_names({0: "car"}))
        return "FAIL (FailClosedDetector did not reject wrong SHA-256)"
    except ValueError as exc_det:
        det_msg = str(exc_det)

    try:
        server_mod.load_model_with_identity(str(weights_path), strict=True, expected_sha256=wrong_sha)
        return "FAIL (server.load_model_with_identity did not reject wrong SHA-256)"
    except ModelIdentityMismatchError:
        pass

    log_lines.append(
        "[PASS] resolved_mismatch: "
        f"actual_sha256={actual_sha[:12]}... rejected wrong_sha={wrong_sha[:12]}... "
        f"across detector_adapter, FailClosedDetector ({det_msg}), and server.load_model_with_identity"
    )
    return "PASS"


def _check_zero_box(
    work_dir: Path,
    weights_path: Path,
    scope_id: str,
    log_lines: List[str],
) -> str:
    actual_sha = compute_file_sha256(weights_path)
    zero_img_path = work_dir / "smoke_zero_box.jpg"
    cv2.imwrite(str(zero_img_path), np.zeros((160, 160, 3), dtype=np.uint8))
    img_sha = compute_file_sha256(zero_img_path)

    # 1. Adapter response normalization with zero shapes
    zero_pred = adapt_autocvat_predict_response(
        {"image_width": 160, "image_height": 160, "shapes": [], "timing": {"inference_ms": 1.2}},
        image_id="smoke_zero_box",
        image_hash=img_sha,
        model_requested=str(weights_path),
        model_resolved=weights_path.name,
        weights_sha256=actual_sha,
        scope_id=scope_id,
    )
    validate_normalized_prediction(zero_pred)
    core_out = estimate_and_route(zero_pred)
    if core_out["quality_score"] is not None or core_out["route"] != "Manual" or core_out["reasons"] != ["no_predictions"]:
        return f"FAIL (unexpected zero_box core_out: {core_out})"

    xml_text = build_cvat_xml([zero_pred], core_outputs={"smoke_zero_box": core_out}, include_drop_candidates=True)
    rt = verify_cvat_xml_roundtrip([zero_pred], xml_text)
    if not rt.get("passed") or rt.get("boxes") != 0:
        return f"FAIL (zero_box CVAT XML round-trip failed: {rt})"

    # 2. FailClosedDetector zero-box prediction path
    det = FailClosedDetector(
        spec=DetectorSpec(
            candidate_id="smoke_zero_det",
            family="BDD10",
            weights_path=str(weights_path),
            expected_sha256=actual_sha,
            scope_id=scope_id,
        ),
        model_loader=lambda p, s: _make_dummy_model_with_names({0: "car"}, boxes=[]),
    )
    run_res = det.predict_image(zero_img_path, "smoke_zero_box_det", image_sha256=img_sha)
    if run_res.total_box_count != 0:
        return "FAIL (FailClosedDetector zero-box expected 0 boxes)"
    core_det = estimate_and_route(run_res.prediction)
    if core_det["route"] != "Manual" or core_det["qc_flag"] is not True:
        return "FAIL (FailClosedDetector zero-box did not route Manual+QC)"

    log_lines.append(
        "[PASS] zero_box: quality_score=None, route=Manual, qc_flag=True, "
        "reasons=['no_predictions'], xml_roundtrip=passed (0 boxes)"
    )
    return "PASS"


def _check_corrupt_input_and_gt_guard(
    work_dir: Path,
    weights_path: Path,
    scope_id: str,
    server_mod: Any,
    log_lines: List[str],
) -> str:
    actual_sha = compute_file_sha256(weights_path)
    corrupt_path = work_dir / "corrupt_image.jpg"
    corrupt_bytes = b"not-a-valid-jpeg-stream"
    corrupt_path.write_bytes(corrupt_bytes)

    # 1. detector_adapter.run_yolo_inference must raise ValueError on corrupt bytes
    try:
        run_yolo_inference(corrupt_path, str(weights_path), scope_id=scope_id)
        return "FAIL (run_yolo_inference did not raise on corrupt image)"
    except ValueError as exc_ra:
        ra_msg = str(exc_ra)

    # 2. FailClosedDetector.predict_image must raise ValueError on corrupt image
    det = FailClosedDetector(
        spec=DetectorSpec(
            candidate_id="smoke_corrupt",
            family="BDD10",
            weights_path=str(weights_path),
            expected_sha256=actual_sha,
            scope_id=scope_id,
        ),
        model_loader=lambda p, s: _make_dummy_model_with_names({0: "car"}, boxes=[]),
    )
    try:
        det.predict_image(corrupt_path, "smoke_corrupt")
        return "FAIL (FailClosedDetector did not raise on corrupt image)"
    except ValueError:
        pass

    # 3. server.decode_image_bytes must raise ValueError on corrupt bytes
    try:
        server_mod.decode_image_bytes(corrupt_bytes)
        return "FAIL (server.decode_image_bytes did not raise on corrupt bytes)"
    except ValueError:
        pass

    # 4. GT guard on online inference request + inference manifest
    gt_payload = {
        "schema_version": "m31.inference_request.v1",
        "image_id": "gt_leak_probe",
        "image_width": 640,
        "image_height": 480,
        "prediction": {
            "schema_version": "m31.prediction.v1",
            "image_id": "gt_leak_probe",
            "image_hash": "a" * 64,
            "image_width": 640,
            "image_height": 480,
            "model_requested": weights_path.name,
            "model_resolved": weights_path.name,
            "weights_sha256": actual_sha,
            "class_names_source": "model_weights_metadata",
            "scope_id": scope_id,
            "inference_config": {"imgsz": 640, "conf_threshold": 0.25, "iou_threshold": 0.65, "device": "cpu"},
            "raw_confidence_scale": "0_1",
            "boxes": [],
        },
        "ground_truth": [{"label": "car", "box": [10, 10, 50, 50]}],
    }
    try:
        validate_inference_request(gt_payload)
        return "FAIL (validate_inference_request did not reject ground_truth)"
    except GroundTruthForbiddenError:
        pass

    bad_manifest = work_dir / "bad_gt_manifest.jsonl"
    bad_img = work_dir / "ok_placeholder.jpg"
    cv2.imwrite(str(bad_img), np.zeros((32, 32, 3), dtype=np.uint8))
    bad_manifest.write_text(
        json.dumps({"image_id": "x1", "image_path": str(bad_img), "gt_json_path": "fake.json"}) + "\n",
        encoding="utf-8",
    )
    try:
        load_inference_manifest(bad_manifest, verify_sha256=False)
        return "FAIL (load_inference_manifest did not reject gt_json_path)"
    except GroundTruthForbiddenError:
        pass

    log_lines.append(
        "[PASS] corrupt_input: "
        f"run_yolo_inference/FailClosedDetector/server.decode_image_bytes->ValueError({ra_msg}); "
        "GT guard rejected 'ground_truth' & 'gt_json_path'->GroundTruthForbiddenError"
    )
    return "PASS"


def _check_legacy_confidence_0_100(
    weights_path: Path,
    scope_id: str,
    log_lines: List[str],
) -> str:
    actual_sha = compute_file_sha256(weights_path)
    # Emulates exact server.py:execute_model_inference (line 2061: int(d["conf"] * 100))
    raw_legacy_response = {
        "image_width": 1280,
        "image_height": 720,
        "timing": {"inference_ms": 210.0},
        "shapes": [
            {"type": "rectangle", "label_name": "car", "points": [100.0, 200.0, 300.0, 400.0], "confidence": 87},
            {"type": "rectangle", "label_name": "truck", "points": [400.0, 220.0, 620.0, 450.0], "confidence": 42},
            {"type": "rectangle", "label_name": "bus", "points": [700.0, 180.0, 920.0, 460.0], "confidence": 100},
            {"type": "rectangle", "label_name": "bicycle", "points": [50.0, 300.0, 90.0, 390.0], "confidence": 1},
        ],
    }
    raw_snapshot = copy.deepcopy(raw_legacy_response)
    norm_pred = adapt_autocvat_predict_response(
        raw_legacy_response,
        image_id="smoke_legacy_conf",
        image_hash="b" * 64,
        model_requested=weights_path.name,
        model_resolved=weights_path.name,
        weights_sha256=actual_sha,
        scope_id=scope_id,
    )
    if raw_legacy_response != raw_snapshot:
        return "FAIL (raw_legacy_response was mutated)"
    if norm_pred["raw_confidence_scale"] != "0_100":
        return f"FAIL (expected raw_confidence_scale='0_100', got {norm_pred['raw_confidence_scale']})"

    confs = [b["confidence"] for b in norm_pred["boxes"]]
    expected = [0.87, 0.42, 1.0, 0.01]
    if any(abs(a - b) > 1e-6 for a, b in zip(confs, expected)):
        return f"FAIL (normalized confidences mismatch: got {confs}, expected {expected})"
    if not all(b["raw_immutable"] is True for b in norm_pred["boxes"]):
        return "FAIL (raw_immutable flag missing)"

    validate_normalized_prediction(norm_pred)
    core_out = estimate_and_route(norm_pred)
    if core_out["score_kind"] != "heuristic" or len(core_out["box_decisions"]) != 4:
        return f"FAIL (unexpected m31_core output on normalized legacy pred: {core_out})"

    log_lines.append(
        "[PASS] confidence_0_100: legacy [87, 42, 100, 1] -> [0.87, 0.42, 1.0, 0.01], "
        "raw_confidence_scale='0_100', raw_immutable=True, input_unchanged=True, "
        f"m31_core route={core_out['route']}"
    )
    return "PASS"


def _check_bdd10_pred_aliases(
    work_dir: Path,
    weights_path: Path,
    pred_aliases: Dict[str, str],
    log_lines: List[str],
) -> str:
    actual_sha = compute_file_sha256(weights_path)
    img_path = work_dir / "smoke_alias.jpg"
    cv2.imwrite(str(img_path), np.zeros((160, 160, 3), dtype=np.uint8))

    stub = _make_dummy_model_with_names(
        {
            0: "person",
            1: "rider",
            2: "car",
            3: "truck",
            4: "bus",
            5: "train",
            6: "motor",
            7: "bike",
            8: "traffic light",
            9: "traffic sign",
        },
        boxes=[
            {"xyxy": [10.0, 10.0, 40.0, 80.0], "conf": 0.90, "cls": 0},
            {"xyxy": [50.0, 20.0, 90.0, 70.0], "conf": 0.85, "cls": 6},
            {"xyxy": [100.0, 20.0, 140.0, 70.0], "conf": 0.80, "cls": 7},
        ],
    )
    det = FailClosedDetector(
        spec=DetectorSpec(
            candidate_id="smoke_bdd10_alias",
            family="BDD10",
            weights_path=str(weights_path),
            expected_sha256=actual_sha,
            scope_id="bdd10",
            class_names_source="explicit_mapping_verified",
            pred_aliases=pred_aliases,
        ),
        pred_aliases=pred_aliases,
        model_loader=lambda p, s: stub,
    )
    res = det.predict_image(img_path, "smoke_alias")
    mapped = [(b["class_original"], b["class_canonical"], b["in_supported_scope"]) for b in res.prediction["boxes"]]
    expected = [
        ("person", "pedestrian", True),
        ("motor", "motorcycle", True),
        ("bike", "bicycle", True),
    ]
    if mapped != expected:
        return f"FAIL (bdd10 pred_aliases mismatch: got {mapped}, expected {expected})"

    log_lines.append(
        "[PASS] bdd10_pred_aliases: person->pedestrian, motor->motorcycle, bike->bicycle (all in_supported_scope=True)"
    )
    return "PASS"


def _check_fastapi_client_optional(weights_path: Path, log_lines: List[str]) -> str:
    """Optional live FastAPI TestClient verification (HTTP 404/409/400/200)."""
    from fastapi.testclient import TestClient
    import server

    client = TestClient(server.app)
    r_404 = client.post("/load_model", data={"model_name": "nonexistent_t07.pt", "strict": "true"})
    if r_404.status_code != 404:
        return f"FAIL (expected HTTP 404 on missing weights, got {r_404.status_code})"

    r_409 = client.post(
        "/load_model",
        data={"model_name": str(weights_path), "strict": "true", "expected_sha256": "0" * 64},
    )
    if r_409.status_code != 409:
        return f"FAIL (expected HTTP 409 on SHA mismatch, got {r_409.status_code})"

    r_gt = client.post(
        "/m31/audit",
        json={"image_id": "bad", "prediction": {}, "ground_truth": []},
    )
    if r_gt.status_code != 400:
        return f"FAIL (expected HTTP 400 on GT payload, got {r_gt.status_code})"

    log_lines.append("[PASS] fastapi_testclient: /load_model->404/409, /m31/audit(GT)->400")
    return "PASS"


def run_edge_case_smoke_suite(
    work_dir: Path,
    weights_path: Path,
    log_path: Path,
    *,
    expected_sha256: Optional[str] = None,
    scope_id: str = "bdd10",
    pred_aliases: Optional[Dict[str, str]] = None,
    test_fastapi_client: bool = False,
) -> Dict[str, Any]:
    """Run all T-07 edge cases against real T-05/T-03 components and write smoke_log.txt."""
    import server

    work_dir.mkdir(parents=True, exist_ok=True)
    effective_aliases = (
        dict(pred_aliases)
        if pred_aliases is not None
        else {"person": "pedestrian", "bike": "bicycle", "motor": "motorcycle"}
    )

    log_lines: List[str] = [
        f"# M31 T-07 Model Adapter & Core Smoke Log ({datetime.now(timezone.utc).isoformat()})",
        f"# weights={weights_path} scope_id={scope_id}",
    ]
    results: Dict[str, str] = {}

    results["missing_weights"] = _check_missing_weights(work_dir, server, log_lines)
    results["resolved_mismatch"] = _check_resolved_mismatch(weights_path, expected_sha256, server, log_lines)
    results["zero_box"] = _check_zero_box(work_dir, weights_path, scope_id, log_lines)
    results["corrupt_input"] = _check_corrupt_input_and_gt_guard(
        work_dir, weights_path, scope_id, server, log_lines
    )
    results["confidence_0_100"] = _check_legacy_confidence_0_100(weights_path, scope_id, log_lines)
    if scope_id == "bdd10":
        results["bdd10_pred_aliases"] = _check_bdd10_pred_aliases(
            work_dir, weights_path, effective_aliases, log_lines
        )

    if test_fastapi_client:
        results["fastapi_testclient"] = _check_fastapi_client_optional(weights_path, log_lines)

    for case_name, status in results.items():
        if status != "PASS" and not any(line.startswith(f"[FAIL] {case_name}") for line in log_lines):
            log_lines.append(f"[FAIL] {case_name}: {status}")

    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
    all_pass = all(v == "PASS" for v in results.values())
    return {"all_pass": all_pass, "cases": results, "smoke_log": str(log_path)}
