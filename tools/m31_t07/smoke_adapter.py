"""Adapter edge-case smoke tests for M31 T-07: missing weights, mismatch, zero-box, corrupt, 0..100 conf."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any, Callable, Dict, List

import cv2
import numpy as np

from tools.m31_t07.profiler import default_audit_fn, normalize_confidence_01, sha256_file


def strict_load_weights(weights_path: Path, expected_sha256: str | None = None) -> Dict[str, Any]:
    """Fail-closed weights identity verification (never falls back to yolo11m.pt)."""
    if not weights_path.exists() or not weights_path.is_file():
        raise FileNotFoundError(f"FAIL-CLOSED: Missing weights at '{weights_path}'.")
    actual_sha = sha256_file(weights_path)
    if expected_sha256 and actual_sha != expected_sha256.strip().lower():
        raise ValueError(f"FAIL-CLOSED: Resolved SHA-256 mismatch: expected {expected_sha256}, got {actual_sha}.")
    return {"model_resolved": str(weights_path.resolve()), "sha256": actual_sha}


def decode_image_fail_closed(image_path: Path) -> np.ndarray:
    """Decode image and raise explicit ValueError on corrupt/unreadable input."""
    img = cv2.imread(str(image_path))
    if img is None:
        raise ValueError(f"Corrupt or unreadable image input: '{image_path}'")
    return img


def run_edge_case_smoke_suite(
    work_dir: Path,
    weights_path: Path,
    log_path: Path,
    adapter_predict_fn: Callable[[np.ndarray], List[Dict[str, Any]]] | None = None,
) -> Dict[str, Any]:
    """Run all 5 mandatory T-07 edge cases and write smoke_log.txt."""
    work_dir.mkdir(parents=True, exist_ok=True)
    log_lines: List[str] = []
    results: Dict[str, str] = {}

    # 1. Missing weights -> must fail closed
    missing_path = work_dir / "non_existent_weights.pt"
    try:
        strict_load_weights(missing_path)
        results["missing_weights"] = "FAIL (did not raise)"
    except FileNotFoundError as exc:
        results["missing_weights"] = "PASS"
        log_lines.append(f"[PASS] missing_weights: {exc}")

    # 2. Resolved SHA-256 mismatch -> must fail closed
    try:
        strict_load_weights(weights_path, expected_sha256="f" * 64)
        results["resolved_mismatch"] = "FAIL (did not raise)"
    except ValueError as exc:
        results["resolved_mismatch"] = "PASS"
        log_lines.append(f"[PASS] resolved_mismatch: {exc}")

    # 3. Zero-box output -> valid record + audit passes
    zero_img_path = work_dir / "smoke_zero_box.jpg"
    cv2.imwrite(str(zero_img_path), np.zeros((160, 160, 3), dtype=np.uint8))
    zero_img = decode_image_fail_closed(zero_img_path)
    zero_preds = adapter_predict_fn(zero_img) if adapter_predict_fn else []
    zero_audit = default_audit_fn(zero_preds, 160, 160)
    assert zero_audit["status"] == "ok"
    results["zero_box"] = "PASS"
    log_lines.append(f"[PASS] zero_box: num_boxes={zero_audit['num_boxes']}, status={zero_audit['status']}")

    # 4. Corrupt / invalid input -> explicit ValueError
    corrupt_path = work_dir / "corrupt_image.jpg"
    corrupt_path.write_bytes(b"not-a-valid-jpeg-stream")
    try:
        decode_image_fail_closed(corrupt_path)
        results["corrupt_input"] = "FAIL (did not raise)"
    except ValueError as exc:
        results["corrupt_input"] = "PASS"
        log_lines.append(f"[PASS] corrupt_input: {exc}")

    # 5. Legacy confidence scale 0..100 -> normalized to 0..1 while raw stays untouched
    raw_legacy = [{"id": 1, "label": "car", "bbox_xyxy": [10.0, 10.0, 50.0, 50.0], "confidence": 87.5}]
    raw_snapshot = copy.deepcopy(raw_legacy)
    audited_legacy = default_audit_fn(raw_legacy, 160, 160)
    assert raw_legacy == raw_snapshot  # Raw input immutable
    norm_val = audited_legacy["audited"][0]["confidence"]
    assert norm_val == 0.875
    assert audited_legacy["audited"][0]["raw_confidence"] == 87.5
    results["confidence_0_100"] = "PASS"
    log_lines.append(
        f"[PASS] confidence_0_100: raw={raw_snapshot[0]['confidence']} -> normalized={norm_val}"
    )

    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
    all_pass = all(v == "PASS" for v in results.values())
    return {"all_pass": all_pass, "cases": results, "smoke_log": str(log_path)}
