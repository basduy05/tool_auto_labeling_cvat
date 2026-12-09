"""Unit tests for m31_core.pal.lius (P3)."""

from __future__ import annotations

import json
import math

import numpy as np
import pytest

from m31_core.pal import lius as L


def _box(bid, cls, conf, xyxy=(0, 0, 10, 10), count=5):
    return {"box_id": bid, "class_name": cls, "conf": conf, "xyxy": list(xyxy), "pre_nms_count": count}


def _rec(img, boxes, method="exact_iou_assigned"):
    return {"image_id": img, "pre_nms_method": method, "boxes": boxes}


def _synthetic(n_img=60, seed=0, cls="car"):
    """TP boxes: high conf / many pre-NMS candidates; FP: low conf / few."""
    rng = np.random.default_rng(seed)
    records, gt, split = [], {}, []
    for k in range(n_img):
        img = f"img{k}"
        tp = _box(f"{img}_tp", cls, float(rng.uniform(0.6, 0.95)), (0, 0, 10, 10), int(rng.integers(10, 30)))
        fp = _box(f"{img}_fp", cls, float(rng.uniform(0.3, 0.6)), (50, 50, 60, 60), int(rng.integers(1, 5)))
        records.append(_rec(img, [tp, fp]))
        gt[img] = [{"xyxy": [0, 0, 10, 10], "class_name": cls}]
        split.append({"image_id": img, "split": "calib", "labeled_round": None})
    return records, gt, split


def test_binary_entropy_values():
    assert L.binary_entropy(0.5) == pytest.approx(math.log(2))
    assert L.binary_entropy(1.0) == pytest.approx(0.0, abs=1e-4)
    assert L.binary_entropy(0.0) == pytest.approx(0.0, abs=1e-4)
    h = L.binary_entropy([0.1, 0.9])
    assert h[0] == pytest.approx(h[1])
    assert np.all((h >= 0) & (h <= math.log(2)))


def test_match_tp_fp_class_duplicate_and_ignore():
    gt = [{"xyxy": [0, 0, 10, 10], "class_name": "car"},
          {"xyxy": [100, 100, 110, 110], "class_name": "car", "ignore": True}]
    preds = [_box("a", "car", 0.9), _box("b", "car", 0.8),           # duplicate -> b is FP
             _box("c", "truck", 0.9),                                  # wrong class -> FP
             _box("d", "car", 0.7, (100, 100, 110, 110))]              # only ignored GT -> excluded
    lab = L.match_tp_fp(preds, gt)
    assert lab == {"a": 1, "b": 0, "c": 0, "d": None}


def test_guard_blocks_unlabeled_pool_and_test():
    split = [{"image_id": "c1", "split": "calib"},
             {"image_id": "p1", "split": "pool", "labeled_round": 2},
             {"image_id": "p2", "split": "pool", "labeled_round": None},
             {"image_id": "t1", "split": "test"}]
    L.guard_gt_access(["c1", "p1"], split, round_id=2)
    with pytest.raises(L.LiusLeakageError):
        L.guard_gt_access(["p1"], split, round_id=1)  # labeled later than current round
    for bad in ("p2", "t1", "unknown"):
        with pytest.raises(L.LiusLeakageError):
            L.guard_gt_access([bad], split, round_id=5)


def test_label_calibration_rejects_gt_for_pool_image():
    records, gt, split = _synthetic(3)
    gt["pool_x"] = []
    with pytest.raises(L.LiusLeakageError):
        L.label_calibration_boxes(records, gt, split, round_id=1)


def test_separable_data_ranks_tp_above_fp():
    records, gt, split = _synthetic(60)
    out = L.run_lius(records, gt, split, records, round_id=1)
    assert out["model"].per_class["car"].source == "class"
    flat = [b for boxes in out["box_scores"].values() for b in boxes]
    tp = [b["p_tp"] for b in flat if b["box_id"].endswith("_tp")]
    fp = [b["p_tp"] for b in flat if b["box_id"].endswith("_fp")]
    assert np.mean(tp) > 0.8 and np.mean(fp) < 0.2
    for b in flat:
        assert 0.0 <= b["lius"] <= math.log(2) + 1e-12


def test_small_class_uses_pooled_fallback():
    records, gt, split = _synthetic(60)
    records[0]["boxes"].append(_box("bus1", "bus", 0.7, (20, 20, 30, 30), 8))
    model = L.fit_clc(L.label_calibration_boxes(records, gt, split, 1), L.FEATURE_MODE_COUNT_CONF, 1)
    assert model.per_class["bus"].source == "pooled"
    assert L.REASON_POOLED_FALLBACK in model.reasons
    _, reasons = model.predict_p_tp([_box("q", "bus", 0.7)])
    assert L.REASON_POOLED_FALLBACK in reasons[0]


def test_single_label_gives_prior():
    records = [_rec("i0", [_box("x", "car", 0.9)])]
    gt = {"i0": [{"xyxy": [0, 0, 10, 10], "class_name": "car"}]}
    split = [{"image_id": "i0", "split": "calib"}]
    model = L.fit_clc(L.label_calibration_boxes(records, gt, split, 1), L.FEATURE_MODE_COUNT_CONF, 1)
    assert model.pooled.kind == "prior" and 0 < model.pooled.prior < 1


def test_conf_only_mode_when_any_count_missing():
    records, gt, split = _synthetic(30)
    pool = [_rec("p0", [_box("pb", "car", 0.5, count=None)])]
    assert L.choose_feature_mode(records, pool) == L.FEATURE_MODE_CONF_ONLY
    assert L.choose_feature_mode(records, [_rec("p", [], method="unavailable")]) == L.FEATURE_MODE_CONF_ONLY
    out = L.run_lius(records, gt, split, pool, round_id=1)
    assert out["params"]["features"] == ["conf"]
    assert L.REASON_CONF_ONLY in out["box_scores"]["p0"][0]["reasons"]
    with pytest.raises(ValueError):
        L.box_features({"box_id": "z", "conf": 0.5, "pre_nms_count": None}, L.FEATURE_MODE_COUNT_CONF)


def test_params_json_and_determinism():
    records, gt, split = _synthetic(40, seed=3)
    a = L.run_lius(records, gt, split, records, round_id=1)
    b = L.run_lius(records, gt, split, records, round_id=1)
    json.dumps(a["params"])
    assert a["estimator_id"] == b["estimator_id"]
    assert a["estimator_id"].startswith("lius_clc_v1:")
    assert a["box_scores"] == b["box_scores"]


def test_aggregate_image():
    scores = {"i": [{"box_id": "b000", "class_name": "car", "lius": 0.2},
                    {"box_id": "b001", "class_name": "bus", "lius": 0.6}],
              "empty": []}
    agg = L.aggregate_image(scores)
    assert agg["i"]["lius"] == pytest.approx(0.6)  # default max = S2 difficulty
    assert agg["i"]["per_class"] == {"bus": 0.6, "car": 0.2}
    assert L.aggregate_image(scores, "mean")["i"]["lius"] == pytest.approx(0.4)
    assert agg["empty"]["lius"] is None


def test_same_box_id_in_two_images_does_not_collide():
    records, gt, split = _synthetic(40)
    pool = [_rec("a", [_box("b000", "car", 0.9, count=25)]),
            _rec("b", [_box("b000", "car", 0.35, (50, 50, 60, 60), 2)])]
    out = L.run_lius(records, gt, split, pool, round_id=1)
    assert out["box_scores"]["a"][0]["p_tp"] > out["box_scores"]["b"][0]["p_tp"]


def test_quality_fields_null_rules():
    assert L.quality_fields([]) == {"quality_score": None, "expected_fp": 0.0}
    assert L.quality_fields([{"p_tp": 0.5}, {"p_tp": None}]) == {"quality_score": None, "expected_fp": None}
    q = L.quality_fields([{"p_tp": 0.8}, {"p_tp": 0.6}])
    assert q["quality_score"] == pytest.approx(70.0) and q["expected_fp"] == pytest.approx(0.6)


def test_contract_fixture_bundle_round1():
    from pathlib import Path
    root = Path(__file__).parent / "fixtures" / "pal_v223"
    b = L.load_bundle(root, round_id=1)
    labeled_ids = {r["image_id"] for r in b["labeled"]}
    assert "fixture_017" not in b["gt"] and "fixture_007" not in b["gt"]  # test + unlabeled pool
    assert {"fixture_001", "fixture_013"} <= labeled_ids
    out = L.run_lius(b["labeled"], b["gt"], b["split"], b["pool"], round_id=1)
    assert set(out["box_scores"]) == {r["image_id"] for r in b["pool"]}
    for rec in b["pool"]:
        assert [x["box_id"] for x in out["box_scores"][rec["image_id"]]] == [x["box_id"] for x in rec["boxes"]]
    lab = L.match_tp_fp(b["labeled"][2]["boxes"], b["gt"][b["labeled"][2]["image_id"]])
    assert sorted(lab.values(), key=str) == [0, 1]  # fixture_003 duplicate prediction


def test_logistic_matches_closed_form_gradient_zero():
    rng = np.random.default_rng(1)
    X = rng.normal(size=(200, 2))
    y = (X[:, 0] + 0.5 * rng.normal(size=200) > 0).astype(float)
    coef, b = L.fit_logistic_l2(X, y, C=1.0)
    p = 1 / (1 + np.exp(-(X @ coef + b)))
    grad_w = X.T @ (p - y) + coef
    grad_b = np.sum(p - y)
    assert np.max(np.abs(grad_w)) < 1e-6 and abs(grad_b) < 1e-6
