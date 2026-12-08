"""Comprehensive unit & integration tests for M31 T-07 CPU profiler and adapter smoke suite."""

from __future__ import annotations

import csv
import json
import time
from pathlib import Path
from typing import Any, Dict, List

import cv2
import numpy as np
import pytest

from m31_core.guards import GroundTruthForbiddenError
from tools.m31_t07.profile_cpu import _load_target_image_items
from tools.m31_t03.detector_runner import DetectorSpec, compute_sha256
from tools.m31_t07 import profiler
from tools.m31_t07.profiler import (
    ProfileConfig,
    profile_cache_pipeline,
    profile_live_pipeline,
)
from tools.m31_t07.smoke_adapter import _make_dummy_model_with_names, run_edge_case_smoke_suite


def _make_images(folder: Path, count: int, *, corrupt_indices: set[int] | None = None) -> List[Dict[str, Any]]:
    folder.mkdir(parents=True, exist_ok=True)
    corrupt_indices = corrupt_indices or set()
    items: List[Dict[str, Any]] = []
    for idx in range(count):
        img_path = folder / f"img_{idx:03d}.jpg"
        if idx in corrupt_indices:
            img_path.write_bytes(b"corrupt-jpeg-payload")
        else:
            # Draw distinct deterministic brightness per index
            arr = np.full((64, 64, 3), idx % 200, dtype=np.uint8)
            cv2.imwrite(str(img_path), arr)
        items.append({"image_id": f"id_{idx:03d}", "image_path": str(img_path)})
    return items


class _DynamicStubModel:
    """Stub returning 0 boxes when top-left pixel == 0, else raw BDD10 alias labels."""

    def __init__(self) -> None:
        self.names = {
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
        }
        self.task = "detect"

    def predict(self, **kwargs: Any) -> List[Any]:
        src = kwargs.get("source")
        imgs = src if isinstance(src, list) else [src]
        outs = []
        for im in imgs:
            pixel0 = int(im[0, 0, 0])
            if pixel0 == 0:
                boxes = []
            else:
                # Include one box <= 0.30 (0.27) to exercise drop_candidate vs CVAT XML round-trip
                boxes = [
                    {"xyxy": [4.0, 4.0, 30.0, 40.0], "conf": 0.90, "cls": 0},
                    {"xyxy": [32.0, 10.0, 60.0, 50.0], "conf": 0.27, "cls": 6},
                ]
            stub = _make_dummy_model_with_names(self.names, boxes=boxes).predict(source=im)[0]
            outs.append(stub)
        return outs


def test_smoke_suite_real_adapter_core_and_server(tmp_path: Path) -> None:
    weights = tmp_path / "bdd10_dummy.pt"
    weights.write_bytes(b"frozen-bdd10-model-bytes")
    sha = compute_sha256(weights)
    log_path = tmp_path / "smoke_log.txt"

    res = run_edge_case_smoke_suite(
        work_dir=tmp_path / "smoke_tmp",
        weights_path=weights,
        log_path=log_path,
        expected_sha256=sha,
        scope_id="bdd10",
        pred_aliases={"person": "pedestrian", "bike": "bicycle", "motor": "motorcycle"},
        test_fastapi_client=False,
    )
    assert res["all_pass"] is True
    assert set(res["cases"].keys()) == {
        "missing_weights",
        "resolved_mismatch",
        "zero_box",
        "corrupt_input",
        "confidence_0_100",
        "bdd10_pred_aliases",
    }
    log_txt = log_path.read_text(encoding="utf-8")
    assert "[PASS] missing_weights" in log_txt
    assert "[PASS] resolved_mismatch" in log_txt
    assert "[PASS] zero_box" in log_txt
    assert "[PASS] corrupt_input" in log_txt
    assert "[PASS] confidence_0_100" in log_txt
    assert "[PASS] bdd10_pred_aliases" in log_txt


def test_live_profiler_100_images_resume_zero_box_and_corrupt_o08(tmp_path: Path) -> None:
    items = _make_images(tmp_path / "imgs", 100, corrupt_indices={55})
    weights = tmp_path / "bdd10_stub.pt"
    weights.write_bytes(b"stub-weights")
    sha = compute_sha256(weights)

    spec = DetectorSpec(
        candidate_id="bdd10_stub",
        family="BDD10",
        weights_path=str(weights),
        expected_sha256=sha,
        scope_id="bdd10",
        scope_kind="bdd10_full",
        class_names_source="explicit_mapping_verified",
        pred_aliases={"person": "pedestrian", "bike": "bicycle", "motor": "motorcycle"},
    )
    out_dir = tmp_path / "out"
    aliases = {"person": "pedestrian", "bike": "bicycle", "motor": "motorcycle"}
    target_classes = ["pedestrian", "rider", "car", "truck", "bus", "train", "motorcycle", "bicycle", "traffic light", "traffic sign"]

    # Part 1: Interrupted run after 40 images
    res_part1 = profile_live_pipeline(
        items[:40],
        detector_spec=spec,
        target_classes=target_classes,
        pred_aliases=aliases,
        output_dir=out_dir,
        config=ProfileConfig(run_tag="stub_cpu", device="cpu", batch_size=1, warmup_images=3, resume=True, max_retries=0),
        model_loader=lambda p, s: _DynamicStubModel(),
    )
    assert len(res_part1["rows"]) == 2
    assert res_part1["rows"][0]["phase_mode"] == "cold_warmup"
    assert res_part1["rows"][1]["phase_mode"] == "warm_batch_bs1"
    assert res_part1["rows"][1]["n_processed"] == 40
    assert res_part1["rows"][1]["zero_box_count"] >= 1  # id_000 is zero-box

    # Part 2: Resume up to 100 images (40 skipped, 59 processed, 1 corrupt id_055 logged to O08)
    res_part2 = profile_live_pipeline(
        items,
        detector_spec=spec,
        target_classes=target_classes,
        pred_aliases=aliases,
        output_dir=out_dir,
        config=ProfileConfig(run_tag="stub_cpu", device="cpu", batch_size=1, warmup_images=3, resume=True, max_retries=0),
        model_loader=lambda p, s: _DynamicStubModel(),
    )
    warm = res_part2["rows"][1]
    assert warm["resumed_skipped"] == 40
    assert warm["n_processed"] == 59
    assert warm["errors_o08_count"] == 1
    assert warm["gpu_name"] == "N/A"
    assert warm["gpu_vram_mb"] == "N/A"

    # Verify all 100 image_ids accounted for in resume_state (99 ok + 1 error)
    state_rows = [
        json.loads(line)
        for line in (out_dir / "resume_state.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    ids_seen = {r["image_id"] for r in state_rows if r.get("phase_mode") == "warm_batch_bs1"}
    assert len(ids_seen) == 100
    err_rows = [
        json.loads(line)
        for line in (out_dir / "errors_o08.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert [e["image_id"] for e in err_rows] == ["id_055"]


def test_resume_fails_closed_on_weights_mismatch(tmp_path: Path) -> None:
    items = _make_images(tmp_path / "imgs_mismatch", 4)
    w = tmp_path / "w.pt"
    w.write_bytes(b"weights-v2")
    sha = compute_sha256(w)
    out_dir = tmp_path / "out_mismatch"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "resume_state.jsonl").write_text(
        json.dumps({"image_id": "id_000", "weights_sha256": "0" * 64, "scope_id": "bdd10", "phase_mode": "warm_batch_bs1", "status": "ok"}) + "\n",
        encoding="utf-8",
    )

    spec = DetectorSpec(candidate_id="w2", family="BDD10", weights_path=str(w), expected_sha256=sha, scope_id="bdd10")
    with pytest.raises(ValueError, match="RESUME MISMATCH"):
        profile_live_pipeline(
            items,
            detector_spec=spec,
            target_classes=["car", "pedestrian"],
            pred_aliases={},
            output_dir=out_dir,
            config=ProfileConfig(run_tag="mismatch", warmup_images=0, resume=True),
            model_loader=lambda p, s: _DynamicStubModel(),
        )


def test_batched_inference_bs4_and_retry_timeout_accounting(tmp_path: Path) -> None:
    items = _make_images(tmp_path / "imgs_bs4", 8)
    w = tmp_path / "w_bs4.pt"
    w.write_bytes(b"weights-bs4")
    sha = compute_sha256(w)
    spec = DetectorSpec(candidate_id="bs4", family="BDD10", weights_path=str(w), expected_sha256=sha, scope_id="bdd10")

    res_bs4 = profile_live_pipeline(
        items,
        detector_spec=spec,
        target_classes=["pedestrian", "car", "motorcycle", "bicycle"],
        pred_aliases={"person": "pedestrian", "bike": "bicycle", "motor": "motorcycle"},
        output_dir=tmp_path / "out_bs4",
        config=ProfileConfig(run_tag="bs4_cpu", batch_size=4, warmup_images=0, resume=False),
        model_loader=lambda p, s: _DynamicStubModel(),
    )
    row_bs4 = res_bs4["rows"][0]
    assert row_bs4["phase_mode"] == "warm_batch_bs4"
    assert row_bs4["batch_size"] == 4
    assert row_bs4["n_processed"] == 8

    # Retry overhead & backoff test
    calls: Dict[str, int] = {"n": 0}

    def _flaky_infer(chunk: List[Dict[str, Any]]) -> List[tuple[Dict[str, Any], float]]:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("transient_failure")
        it = chunk[0]
        pred = {
            "schema_version": "m31.prediction.v1",
            "image_id": it["image_id"],
            "image_hash": "a" * 64,
            "image_width": 64,
            "image_height": 64,
            "model_requested": str(w),
            "model_resolved": w.name,
            "weights_sha256": sha,
            "class_names_source": "explicit_mapping_verified",
            "scope_id": "bdd10",
            "inference_config": {"imgsz": 640, "conf_threshold": 0.25, "iou_threshold": 0.65, "device": "cpu"},
            "raw_confidence_scale": "0_1",
            "latency_ms": 1.0,
            "boxes": [],
        }
        return [(pred, 1.0)]

    res_retry = profile_live_pipeline(
        items[:2],
        detector_spec=spec,
        target_classes=["car"],
        pred_aliases={},
        output_dir=tmp_path / "out_retry",
        config=ProfileConfig(
            run_tag="retry_test",
            batch_size=1,
            warmup_images=0,
            resume=False,
            max_retries=1,
            retry_backoff_sec=0.05,
        ),
        model_loader=lambda p, s: _DynamicStubModel(),
        infer_override_fn=_flaky_infer,
    )
    row_retry = res_retry["rows"][0]
    assert row_retry["retry_timeout_total_ms"] >= 40.0
    assert row_retry["preparation_wall_ms"] >= row_retry["retry_timeout_total_ms"]

    # Soft timeout test causing O08 error after exhausting retries
    def _slow_infer(chunk: List[Dict[str, Any]]) -> List[tuple[Dict[str, Any], float]]:
        time.sleep(0.03)
        return _flaky_infer(chunk)

    res_to = profile_live_pipeline(
        items[:1],
        detector_spec=spec,
        target_classes=["car"],
        pred_aliases={},
        output_dir=tmp_path / "out_timeout",
        config=ProfileConfig(
            run_tag="timeout_test",
            batch_size=1,
            warmup_images=0,
            resume=False,
            max_retries=1,
            image_timeout_sec=0.01,
        ),
        model_loader=lambda p, s: _DynamicStubModel(),
        infer_override_fn=_slow_infer,
    )
    assert res_to["rows"][0]["errors_o08_count"] == 1
    assert res_to["rows"][0]["retry_timeout_total_ms"] >= 40.0


def test_cache_only_mode_and_psutil_missing_never_fakes_0mb(tmp_path: Path, monkeypatch: Any) -> None:
    items = _make_images(tmp_path / "imgs_cache", 3)
    sha = "a" * 64
    cache_path = tmp_path / "prelabels.jsonl"
    cached_rows = [
        {
            "schema_version": "m31.prediction.v1",
            "image_id": items[0]["image_id"],
            "image_hash": "b" * 64,
            "image_width": 64,
            "image_height": 64,
            "model_requested": "weights/bdd10_best.pt",
            "model_resolved": "bdd10_best.pt",
            "weights_sha256": sha,
            "class_names_source": "explicit_mapping_verified",
            "scope_id": "bdd10",
            "inference_config": {"imgsz": 640, "conf_threshold": 0.25, "iou_threshold": 0.65, "device": "cpu"},
            "raw_confidence_scale": "0_1",
            "latency_ms": 250.0,
            "boxes": [
                {
                    "box_id": "b0",
                    "xyxy": [5.0, 5.0, 40.0, 40.0],
                    "confidence": 0.28,  # triggers drop_candidate; tests include_drop_candidates=True
                    "class_canonical": "car",
                    "class_original": "car",
                    "in_supported_scope": True,
                    "raw_immutable": True,
                }
            ],
        },
        {
            "schema_version": "m31.prediction.v1",
            "image_id": items[1]["image_id"],
            "image_hash": "c" * 64,
            "image_width": 64,
            "image_height": 64,
            "model_requested": "weights/bdd10_best.pt",
            "model_resolved": "bdd10_best.pt",
            "weights_sha256": sha,
            "class_names_source": "explicit_mapping_verified",
            "scope_id": "bdd10",
            "inference_config": {"imgsz": 640, "conf_threshold": 0.25, "iou_threshold": 0.65, "device": "cpu"},
            "raw_confidence_scale": "0_1",
            "latency_ms": 240.0,
            "boxes": [],
        },
    ]
    cache_path.write_text("\n".join(json.dumps(r) for r in cached_rows) + "\n", encoding="utf-8")

    monkeypatch.setattr(profiler, "psutil", None)
    res_cache = profile_cache_pipeline(
        items,
        prelabels_path=cache_path,
        expected_weights_sha256=sha,
        expected_scope_id="bdd10",
        output_dir=tmp_path / "out_cache",
        config=ProfileConfig(run_tag="cache_nopsutil", warmup_images=0, resume=False),
    )
    row = res_cache["rows"][0]
    assert row["phase_mode"] == "cache_only"
    assert row["inference_p50_ms"] == "N/A"
    assert row["n_processed"] == 2
    assert row["errors_o08_count"] == 1  # items[2] missing in cache
    assert row["zero_box_count"] == 1
    assert row["rss_peak_mb"] == "unavailable"
    assert "psutil" in row["ram_status"]

    with pytest.raises(ValueError, match="CACHE IDENTITY MISMATCH"):
        profile_cache_pipeline(
            items,
            prelabels_path=cache_path,
            expected_weights_sha256="f" * 64,
            expected_scope_id="bdd10",
            output_dir=tmp_path / "out_cache_bad",
            config=ProfileConfig(run_tag="cache_bad", warmup_images=0, resume=False),
        )


def test_cli_guards_forbid_pilot_and_gt_manifest(tmp_path: Path) -> None:
    dummy_manifest = tmp_path / "inf.jsonl"
    dummy_manifest.write_text('{"image_id":"x","image_path":"x.jpg"}\n', encoding="utf-8")

    with pytest.raises(ValueError, match="LEAKAGE GUARD"):
        _load_target_image_items(
            manifest_path=dummy_manifest,
            split_registry_path=None,
            splits=["pilot"],
            limit=10,
            verify_sha256=False,
        )

    gt_manifest = tmp_path / "gt_manifest.jsonl"
    gt_manifest.write_text('{"image_id":"x","image_path":"x.jpg","gt_json_path":"gt.json"}\n', encoding="utf-8")
    with pytest.raises(GroundTruthForbiddenError):
        _load_target_image_items(
            manifest_path=gt_manifest,
            split_registry_path=None,
            splits=["metatrain"],
            limit=10,
            verify_sha256=False,
        )
