"""Regression & unit tests for M31 T-03 detector benchmark & prelabel export."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Dict, List

import cv2
import numpy as np
import pytest

from tools.m31_t03.benchmark_t03 import run_benchmark, validate_benchmark_split
from tools.m31_t03.detector_runner import DetectorSpec, FailClosedDetector, compute_sha256
from tools.m31_t03.evaluator_coco import evaluate_detection_metrics, evaluate_dual_scope
from tools.m31_t03.export_prelabels import export_prelabels
from tools.m31_t03.select_detector import create_selection_file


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


def _make_dummy_image(path: Path, width: int = 120, height: int = 100) -> None:
    img = np.zeros((height, width, 3), dtype=np.uint8)
    cv2.imwrite(str(path), img)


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


def test_same_class_regression_wrong_class_gives_fp1_fn1() -> None:
    """Reproduces and guards against AutoCVAT server.py:3845 cross-class false TP bug."""
    images_meta = [{"image_id": "img_1", "scene_id": "s1", "width": 640, "height": 480}]
    gts = {"img_1": [{"label": "pedestrian", "bbox_xyxy": [10.0, 10.0, 100.0, 200.0]}]}
    preds = {"img_1": [{"label": "car", "bbox_xyxy": [10.0, 10.0, 100.0, 200.0], "confidence": 0.95}]}

    res = evaluate_detection_metrics(
        images_meta=images_meta,
        preds_by_img=preds,
        gts_by_img=gts,
        eval_classes=["pedestrian", "car"],
    )
    assert res["tp"] == 0
    assert res["fp"] == 1
    assert res["fn"] == 1
    assert res["f1"] == 0.0
    assert res["ap50"] == 0.0
    assert res["edit_units"]["wrong_class_overlap_relabel"] == 1


def test_coco_ap_confidence_ranking_and_dual_scope() -> None:
    images_meta = [{"image_id": "img_1", "scene_id": "day", "width": 640, "height": 480}]
    gts = {
        "img_1": [
            {"label": "car", "bbox_xyxy": [10.0, 10.0, 110.0, 110.0]},
            {"label": "rider", "bbox_xyxy": [200.0, 50.0, 260.0, 180.0]},
        ]
    }
    preds = {
        "img_1": [
            {"label": "car", "bbox_xyxy": [10.0, 10.0, 110.0, 110.0], "confidence": 0.90},
        ]
    }

    dual = evaluate_dual_scope(
        images_meta=images_meta,
        preds_by_img=preds,
        gts_by_img=gts,
        target_classes=["car", "rider"],
        supported_classes=["car"],
        common_classes=["car"],
    )
    assert dual["has_scope_gap"] is True
    assert dual["unsupported_classes"] == ["rider"]
    assert dual["common_scope"]["ap50"] == 1.0
    assert dual["common_scope"]["fn"] == 0
    # Full scope keeps unsupported GT 'rider' as FN instead of dropping it
    assert dual["full_scope"]["fn"] == 1
    assert dual["full_scope"]["total_gt"] == 2
    assert dual["full_scope"]["ap50"] == pytest.approx(0.5, abs=0.01)


def test_leakage_guard_blocks_calib_test_pilot() -> None:
    for forbidden in ("calib", "test", "pilot", "Calib", "TEST"):
        with pytest.raises(ValueError, match="LEAKAGE GUARD"):
            validate_benchmark_split(forbidden)
    assert validate_benchmark_split("tune") == "tune"


def test_end_to_end_benchmark_select_and_resumable_prelabels(tmp_path: Path) -> None:
    img_tune_1 = tmp_path / "tune_1.jpg"
    img_tune_zero = tmp_path / "tune_zero.jpg"
    img_train_1 = tmp_path / "train_1.jpg"
    _make_dummy_image(img_tune_1, width=120, height=100)
    _make_dummy_image(img_tune_zero, width=121, height=100)
    _make_dummy_image(img_train_1, width=122, height=100)

    w_ok = tmp_path / "yolo_ok.pt"
    w_ok.write_bytes(b"ok-weights")
    sha_ok = compute_sha256(w_ok)

    manifest_path = tmp_path / "manifest.jsonl"
    manifest_rows = [
        {
            "image_id": "t1",
            "image_path": str(img_tune_1),
            "scene_id": "scene_a",
            "width": 120,
            "height": 100,
            "annotations": [{"label": "car", "bbox_xyxy": [10, 10, 60, 60]}],
        },
        {
            "image_id": "t2",
            "image_path": str(img_tune_zero),
            "scene_id": "scene_b",
            "width": 121,
            "height": 100,
            "annotations": [],
        },
        {
            "image_id": "m1",
            "image_path": str(img_train_1),
            "scene_id": "scene_c",
            "width": 122,
            "height": 100,
            "annotations": [{"label": "pedestrian", "bbox_xyxy": [5, 5, 30, 80]}],
        },
    ]
    manifest_path.write_text("\n".join(json.dumps(r) for r in manifest_rows) + "\n", encoding="utf-8")

    split_path = tmp_path / "split_registry.json"
    split_path.write_text(
        json.dumps({"splits": {"tune": ["t1", "t2"], "metatrain": ["m1"], "calib": [], "test": []}}),
        encoding="utf-8",
    )

    scope_path = tmp_path / "scope.json"
    scope_path.write_text(
        json.dumps({"target_classes": ["car", "pedestrian", "rider"], "aliases_to_target": {"person": "pedestrian"}}),
        encoding="utf-8",
    )

    candidates_path = tmp_path / "candidates.json"
    candidates_path.write_text(
        json.dumps({
            "timebox_seconds_per_candidate": 60,
            "candidates": [
                {"candidate_id": "cand_ok", "family": "YOLO11", "weights_path": str(w_ok)},
                {"candidate_id": "cand_missing", "family": "BDD10", "weights_path": str(tmp_path / "absent.pt")},
            ],
        }),
        encoding="utf-8",
    )

    dummy_model = _DummyModel(
        names={0: "person", 2: "car"},
        pred_by_size={
            120: [{"xyxy": [10.0, 10.0, 60.0, 60.0], "conf": 0.9, "cls": 2}],
            121: [],  # Zero-box image
            122: [{"xyxy": [5.0, 5.0, 30.0, 80.0], "conf": 0.88, "cls": 0}],
        },
    )

    out_dir = tmp_path / "out"
    bench = run_benchmark(
        manifest_path=manifest_path,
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
    assert statuses[("cand_ok", "full_10_scope")]["eval_classes_count"] == "3"
    assert statuses[("cand_missing", "none")]["status"] == "unavailable"

    selection_path = out_dir / "selection.json"
    sel = create_selection_file(
        manifest_path=Path(bench["detector_manifest"]),
        scope_path=Path(bench["scope_json"]),
        candidate_id="cand_ok",
        rationale="Verified on Tune with explicit rider gap",
        output_path=selection_path,
    )
    assert sel["selected_detector"]["sha256"] == sha_ok
    assert sel["unsupported_classes_gap"] == ["rider"]

    # Simulate partial prelabels with 1 image already exported (zero-box t2), then resume
    prelabels_file = out_dir / "prelabels.jsonl"
    prelabels_file.write_text(
        json.dumps({"image_id": "t2", "split": "tune", "status": "ok", "num_detections": 0, "detections": []}) + "\n",
        encoding="utf-8",
    )
    export_res = export_prelabels(
        selection_path=selection_path,
        manifest_path=manifest_path,
        split_registry_path=split_path,
        scope_path=scope_path,
        output_dir=out_dir,
        splits=("metatrain", "tune"),
        resume=True,
        model_loader=lambda p, s: dummy_model,
    )
    assert export_res["skipped_resume"] == 1
    assert export_res["written_now"] == 2
    lines = [json.loads(line) for line in prelabels_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert {row["image_id"] for row in lines} == {"t1", "t2", "m1"}
