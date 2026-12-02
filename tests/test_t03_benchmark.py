"""Regression & unit tests for M31 T-03 detector benchmark, T-02 manifests, and T-05 compatibility."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

import cv2
import jsonschema
import numpy as np
import pytest
from referencing import Registry, Resource

from m31_core.guards import GroundTruthForbiddenError, validate_normalized_prediction
from tools.m31_t03.benchmark_t03 import run_benchmark, validate_benchmark_split
from tools.m31_t03.detector_runner import DetectorSpec, FailClosedDetector, compute_sha256
from tools.m31_t03.evaluator_coco import evaluate_detection_metrics, evaluate_dual_scope
from tools.m31_t03.export_prelabels import export_prelabels
from tools.m31_t03.select_detector import create_selection_file

ROOT = Path(__file__).resolve().parent.parent


class _TensorStub:
    def __init__(self, data: List[Any]) -> None:
        self._arr = np.array(data)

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
        self.xyxy = _TensorStub([r["xyxy"] for r in rows])
        self.conf = _TensorStub([r["conf"] for r in rows])
        self.cls = _TensorStub([r["cls"] for r in rows])

    def __len__(self) -> int:
        return len(self._rows)


class _ResultStub:
    def __init__(self, rows: List[Dict[str, Any]]) -> None:
        self.boxes = _BoxesStub(rows) if rows else None


class _DummyModel:
    def __init__(self, names: Dict[int, str], pred_by_size: Dict[int, List[Dict[str, Any]]]) -> None:
        self.names = names
        self._pred_by_size = pred_by_size

    def predict(self, source: np.ndarray, **kwargs: Any) -> List[_ResultStub]:
        width = int(source.shape[1])
        return [_ResultStub(self._pred_by_size.get(width, []))]


def _make_dummy_image(path: Path, width: int = 120, height: int = 100) -> str:
    img = np.zeros((height, width, 3), dtype=np.uint8)
    cv2.imwrite(str(path), img)
    return compute_sha256(path)


def _load_pred_validator() -> jsonschema.Draft202012Validator:
    schema_dir = ROOT / "m31" / "schema"
    schema = json.loads((schema_dir / "prediction_normalized.schema.json").read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator(schema, registry=Registry())


def test_fail_closed_missing_weights_never_fallbacks(tmp_path: Path) -> None:
    spec = DetectorSpec(
        candidate_id="missing_bdd10",
        family="BDD10",
        weights_path=str(tmp_path / "does_not_exist.pt"),
    )
    with pytest.raises(FileNotFoundError, match="FAIL-CLOSED"):
        FailClosedDetector(spec=spec, target_classes=["car", "pedestrian"])


def test_fail_closed_sha256_mismatch(tmp_path: Path) -> None:
    w_path = tmp_path / "dummy.pt"
    w_path.write_bytes(b"fake-weights-content")
    spec = DetectorSpec(
        candidate_id="bad_hash",
        family="YOLO11",
        weights_path=str(w_path),
        expected_sha256="0" * 64,
    )
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        FailClosedDetector(
            spec=spec,
            target_classes=["car"],
            model_loader=lambda p, s: _DummyModel({0: "car"}, {}),
        )


def test_forbidden_coco_substitution_is_blocked(tmp_path: Path) -> None:
    w_path = tmp_path / "coco.pt"
    w_path.write_bytes(b"coco-weights")
    spec = DetectorSpec(
        candidate_id="coco_bad_alias",
        family="YOLO11",
        weights_path=str(w_path),
        scope_id="coco7_bdd10_fallback",
    )
    with pytest.raises(ValueError, match="POLICY VIOLATION"):
        FailClosedDetector(
            spec=spec,
            target_classes=["car", "pedestrian"],
            pred_aliases={"person": "pedestrian"},
            model_loader=lambda p, s: _DummyModel({0: "person", 2: "car"}, {}),
        )


def test_same_class_regression_gives_fp1_fn1_pct_units() -> None:
    """Reproduces and guards against AutoCVAT server.py:3845 cross-class false TP bug."""
    images_meta = [{"image_id": "img_1", "scene_id": "s1", "width": 640, "height": 480}]
    gts = {"img_1": [{"label": "pedestrian", "xyxy": [10.0, 10.0, 100.0, 200.0]}]}
    preds = {"img_1": [{"class_canonical": "car", "xyxy": [10.0, 10.0, 100.0, 200.0], "confidence": 0.95}]}

    res = evaluate_detection_metrics(
        images_meta=images_meta,
        preds_by_img=preds,
        gts_by_img=gts,
        eval_classes=["pedestrian", "car"],
    )
    assert res["metric_scale"] == "pct_0_100"
    assert res["tp"] == 0
    assert res["fp"] == 1
    assert res["fn"] == 1
    assert res["f1_pct"] == 0.0
    assert res["ap50_pct"] == 0.0
    assert res["edit_units"]["wrong_class_overlap_relabel"] == 1


def test_coco_ap_dual_scope_train_zero_gt_and_nonpositive_filter() -> None:
    images_meta = [{"image_id": "img_1", "scene_id": "day", "attributes": {"scene": "city street", "weather": "clear", "timeofday": "daytime"}, "width": 640, "height": 480}]
    gts = {
        "img_1": [
            {"label": "car", "xyxy": [10.0, 10.0, 110.0, 110.0]},
            {"label": "rider", "xyxy": [200.0, 50.0, 260.0, 180.0]},
            {"label": "car", "xyxy": [50.0, 50.0, 50.0, 100.0]},  # nonpositive extent filtered consistently
        ]
    }
    preds = {
        "img_1": [
            {"class_canonical": "car", "xyxy": [10.0, 10.0, 110.0, 110.0], "confidence": 0.90},
        ]
    }

    dual = evaluate_dual_scope(
        images_meta=images_meta,
        preds_by_img=preds,
        gts_by_img=gts,
        target_classes=["car", "rider", "train"],
        supported_classes=["car"],
        common_classes=["car"],
    )
    assert dual["has_scope_gap"] is True
    assert dual["unsupported_classes"] == ["rider", "train"]
    assert dual["common_scope"]["ap50_pct"] == 100.0
    assert dual["common_scope"]["fn"] == 0
    assert dual["common_scope"]["ignored_nonpositive_gt_count"] == 1
    assert dual["full_scope"]["fn"] == 1
    assert dual["full_scope"]["total_gt"] == 2
    assert dual["full_scope"]["per_class"]["train"]["status"] == "N/A (n=0)"
    assert dual["full_scope"]["per_class"]["train"]["ap50_pct"] is None
    assert dual["full_scope"]["ap50_pct"] == pytest.approx(50.0, abs=1.0)


def test_leakage_guard_blocks_non_tune_splits() -> None:
    for forbidden in ("calib", "test", "pilot", "metatrain", "Calib", "TEST"):
        with pytest.raises(ValueError, match="LEAKAGE GUARD"):
            validate_benchmark_split(forbidden)
    for allowed in ("tune", "tune200", "smoke"):
        assert validate_benchmark_split(allowed) == allowed


def test_t02_manifest_m31_prediction_export_and_audit_cache_cli(tmp_path: Path) -> None:
    img_t1 = tmp_path / "tune_1.jpg"
    img_t2 = tmp_path / "tune_zero.jpg"
    img_m1 = tmp_path / "train_1.jpg"
    img_p1 = tmp_path / "pilot_1.jpg"
    sha_t1 = _make_dummy_image(img_t1, width=120, height=100)
    sha_t2 = _make_dummy_image(img_t2, width=121, height=100)
    sha_m1 = _make_dummy_image(img_m1, width=122, height=100)
    sha_p1 = _make_dummy_image(img_p1, width=123, height=100)

    # Create T-02 style external BDD100K 2018 GT JSON files using 'person'/'bike'/'motor'
    gt_t1 = tmp_path / "tune_1.json"
    gt_t1.write_text(json.dumps({
        "name": "t1",
        "frames": [{"objects": [
            {"category": "car", "box2d": {"x1": 10, "y1": 10, "x2": 60, "y2": 60}},
            {"category": "person", "box2d": {"x1": 70, "y1": 10, "x2": 95, "y2": 80}},
            {"category": "motor", "box2d": {"x1": 15, "y1": 70, "x2": 45, "y2": 95}},
        ]}],
    }), encoding="utf-8")
    gt_t2 = tmp_path / "tune_zero.json"
    gt_t2.write_text(json.dumps({"name": "t2", "frames": [{"objects": []}]}), encoding="utf-8")

    gt_sha_t1 = compute_sha256(gt_t1)
    gt_sha_t2 = compute_sha256(gt_t2)

    w_ok = tmp_path / "yolo_ok.pt"
    w_ok.write_bytes(b"ok-weights")
    sha_ok = compute_sha256(w_ok)

    tune_manifest = tmp_path / "tune200_manifest.jsonl"
    tune_manifest.write_text("\n".join(json.dumps(r) for r in [
        {
            "image_id": "t1",
            "scene_id": "scene_a",
            "image_path": str(img_t1),
            "gt_json_path": str(gt_t1),
            "image_sha256": sha_t1,
            "gt_sha256": gt_sha_t1,
            "attributes": {"weather": "clear", "scene": "city street", "timeofday": "daytime"},
            "usage_status": "exploratory",
            "split": "Tune",
            "benchmark_tune": True,
            "benchmark_smoke": True,
        },
        {
            "image_id": "t2",
            "scene_id": "scene_b",
            "image_path": str(img_t2),
            "gt_json_path": str(gt_t2),
            "image_sha256": sha_t2,
            "gt_sha256": gt_sha_t2,
            "attributes": {"weather": "rainy", "scene": "highway", "timeofday": "night"},
            "usage_status": "exploratory",
            "split": "Tune",
            "benchmark_tune": True,
            "benchmark_smoke": False,
        },
    ]) + "\n", encoding="utf-8")

    # Separate GT-free inference manifest matching T-02 development2000_inference.jsonl
    inf_manifest = tmp_path / "development2000_inference.jsonl"
    inf_manifest.write_text("\n".join(json.dumps(r) for r in [
        {"image_id": "t1", "image_path": str(img_t1), "split": "Tune", "image_sha256": sha_t1},
        {"image_id": "t2", "image_path": str(img_t2), "split": "Tune", "image_sha256": sha_t2},
        {"image_id": "m1", "image_path": str(img_m1), "split": "MetaTrain", "image_sha256": sha_m1},
        {"image_id": "p1", "image_path": str(img_p1), "split": "Pilot", "image_sha256": sha_p1},
    ]) + "\n", encoding="utf-8")

    split_path = tmp_path / "split_registry.json"
    split_path.write_text(json.dumps({
        "splits": {
            "MetaTrain": [{"image_id": "m1", "scene_id": "s3", "image_sha256": sha_m1}],
            "Tune": [
                {"image_id": "t1", "scene_id": "scene_a", "image_sha256": sha_t1},
                {"image_id": "t2", "scene_id": "scene_b", "image_sha256": sha_t2},
            ],
            "Calib": [],
            "Test": [],
            "Pilot": [{"image_id": "p1", "scene_id": "sp", "image_sha256": sha_p1}],
        },
        "tune_benchmark_image_ids": ["t1", "t2"],
        "smoke_image_ids": ["t1"],
    }), encoding="utf-8")

    scope_path = tmp_path / "scope_bdd10.json"
    scope_path.write_text(json.dumps({
        "target_classes": ["pedestrian", "car", "motorcycle", "train"],
        "common_scope": {"scope_id": "coco7_bdd10_fallback", "classes": ["car", "motorcycle", "train"]},
        "gt_aliases": {"person": "pedestrian", "motor": "motorcycle"},
        "pred_aliases_by_scope": {"coco7_bdd10_fallback": {}, "bdd10": {}},
    }), encoding="utf-8")

    candidates_path = tmp_path / "candidates.json"
    candidates_path.write_text(json.dumps({
        "timebox_seconds_per_candidate": 60,
        "candidates": [
            {
                "candidate_id": "cand_ok",
                "family": "YOLO11",
                "weights_path": str(w_ok),
                "expected_sha256": sha_ok,
                "scope_id": "coco7_bdd10_fallback",
                "imgsz": 640,
                "conf": 0.25,
                "iou": 0.65,
            },
            {
                "candidate_id": "cand_missing",
                "family": "BDD10",
                "weights_path": str(tmp_path / "absent.pt"),
                "scope_id": "bdd10",
            },
        ],
    }), encoding="utf-8")

    # Note: out-of-bounds box on x2=150 (clamped to width=120), plus COCO 'person' which must NOT map to pedestrian
    dummy_model = _DummyModel(
        names={0: "person", 2: "car", 11: "stop sign"},
        pred_by_size={
            120: [
                {"xyxy": [10.0, 10.0, 60.0, 60.0], "conf": 0.9, "cls": 2},
                {"xyxy": [68.0, 8.0, 150.0, 80.0], "conf": 0.85, "cls": 0},
            ],
            121: [],  # Zero-box image
            122: [{"xyxy": [5.0, 5.0, 60.0, 60.0], "conf": 0.88, "cls": 11}],
        },
    )

    out_dir = tmp_path / "out"
    bench = run_benchmark(
        manifest_path=tune_manifest,
        split_registry_path=split_path,
        scope_path=scope_path,
        candidates_path=candidates_path,
        output_dir=out_dir,
        split="tune",
        model_loader=lambda p, s: dummy_model,
    )

    with open(bench["benchmark_csv"], "r", encoding="utf-8") as cfh:
        rows = list(csv.DictReader(cfh))
    statuses = {(r["candidate_id"], r["scope_view"]): r for r in rows}
    assert statuses[("cand_ok", "common_scope")]["zero_box_images"] == "1"
    assert statuses[("cand_ok", "full_10_scope")]["zero_gt_classes"] == "train"
    assert statuses[("cand_missing", "none")]["status"] == "unavailable"

    # Verify tune cache preserves COCO 'person' as non-substituted & out-of-scope, clamped to width=120
    pred_validator = _load_pred_validator()
    tune_cache = [
        json.loads(line)
        for line in (out_dir / "tune_predictions_cand_ok.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(tune_cache) == 2
    for rec in tune_cache:
        validate_normalized_prediction(rec)
        pred_validator.validate(rec)
    t1_boxes = {b["class_canonical"]: b for b in tune_cache[0]["boxes"]}
    assert "person" in t1_boxes and t1_boxes["person"]["in_supported_scope"] is False
    assert t1_boxes["person"]["xyxy"][2] == 120.0

    selection_path = out_dir / "selection.json"
    sel = create_selection_file(
        manifest_path=Path(bench["detector_manifest"]),
        scope_path=Path(bench["scope_json"]),
        candidate_id="cand_ok",
        rationale="Verified on Tune with explicit scope gap",
        output_path=selection_path,
    )
    assert sel["scope_id"] == "coco7_bdd10_fallback"
    assert sel["selected_detector"]["weights_sha256"] == sha_ok
    assert sel["selected_detector"]["inference_config"]["iou_threshold"] == 0.65

    # Export must reject GT-bearing tune_manifest
    with pytest.raises(GroundTruthForbiddenError):
        export_prelabels(
            selection_path=selection_path,
            manifest_path=tune_manifest,
            split_registry_path=split_path,
            scope_path=scope_path,
            output_dir=out_dir,
            splits=("metatrain", "tune"),
            resume=False,
            model_loader=lambda p, s: dummy_model,
        )

    # First partial export (only tune -> includes zero-box t2), then resume including metatrain (skips t1, t2)
    res_part1 = export_prelabels(
        selection_path=selection_path,
        manifest_path=inf_manifest,
        split_registry_path=split_path,
        scope_path=scope_path,
        output_dir=out_dir,
        splits=("tune",),
        resume=False,
        model_loader=lambda p, s: dummy_model,
    )
    assert res_part1["written_now"] == 2
    assert res_part1["zero_box_written"] == 1

    res_part2 = export_prelabels(
        selection_path=selection_path,
        manifest_path=inf_manifest,
        split_registry_path=split_path,
        scope_path=scope_path,
        output_dir=out_dir,
        splits=("metatrain", "tune"),
        resume=True,
        model_loader=lambda p, s: dummy_model,
    )
    assert res_part2["skipped_resume"] == 2
    assert res_part2["written_now"] == 1

    prelabels_file = out_dir / "prelabels.jsonl"
    exported = [json.loads(line) for line in prelabels_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert [r["image_id"] for r in exported] == ["t1", "t2", "m1"]  # Pilot p1 excluded
    for row in exported:
        validate_normalized_prediction(row)
        pred_validator.validate(row)
    assert exported[2]["boxes"][0]["class_canonical"] == "stop sign"
    assert exported[2]["boxes"][0]["in_supported_scope"] is False

    # Cross-check with T-05 shared CLI audit-cache
    audit_out = out_dir / "audit_out.jsonl"
    proc = subprocess.run(
        [sys.executable, "-m", "m31_core.cli", "audit-cache", "--predictions", str(prelabels_file), "--out", str(audit_out)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["audited"] == 3
