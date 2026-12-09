"""ACE P2: review-hint rules, hint scoring vs matcher kinds, policy identity, thresholds."""
import copy
import importlib.util
from pathlib import Path

import numpy as np
import pytest

from m31_core.ace import review_hints as RH
from m31_core.ace import stats as ST

ROOT = Path(__file__).resolve().parents[1]
PARAMS = {"t_fp": 0.4, "t_dup": 0.7, "t_cc": 0.7, "t_ar": 3.0, "edge_p_tp": 0.7}


def _tool(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def box(bid, cls, xyxy, conf=0.9):
    return {"box_id": bid, "class_name": cls, "xyxy": list(map(float, xyxy)), "conf": conf, "pre_nms_count": 3}


def rec(boxes, iid="img"):
    return {"image_id": iid, "image_width": 1280, "image_height": 720, "boxes": boxes}


def test_percentile_thresholds_on_fake_data():
    pol = _tool("ace_policy")
    vals = list(range(1, 101))
    assert pol.percentile(vals, 50) == pytest.approx(np.percentile(vals, 50))
    assert pol.percentile(vals, 85) == pytest.approx(85.15)
    th = {"t50": 2.0, "t85": 5.0}
    assert [RH.effort_level(x, th) for x in (1.9, 2.0, 4.99, 5.0)] == ["low", "medium", "medium", "high"]


def test_class_conflict_and_duplicate_rules():
    # car/truck IoU 0.85 -> both boxes class_conflict; same-class IoU 0.9 -> only the lower-conf one duplicate
    r = rec([box("a", "car", (0, 0, 100, 100), 0.9), box("b", "truck", (0, 0, 100, 85), 0.8),
             box("c", "person", (500, 100, 540, 200), 0.95), box("d", "person", (500, 100, 540, 190), 0.6)])
    geo = RH.ImageGeometry(r, {"a": 0.9, "b": 0.9, "c": 0.9, "d": 0.9})
    hints, comp = RH.box_hints(geo, PARAMS, {})
    types = {k: {h["type"] for h in v} for k, v in hints.items()}
    assert "class_conflict" in types["a"] and "class_conflict" in types["b"]
    assert comp == {"a": "truck", "b": "car"}
    assert "suspected_duplicate" in types["d"] and "suspected_duplicate" not in types["c"]


def test_spurious_and_edge_rules():
    r = rec([box("lo", "car", (300, 300, 400, 400)), box("edge", "car", (0, 300, 100, 400))])
    geo = RH.ImageGeometry(r, {"lo": 0.2, "edge": 0.6})
    hints, _ = RH.box_hints(geo, PARAMS, {})
    assert [h["type"] for h in hints["lo"]] == ["suspected_spurious"]
    assert [h["reason"] for h in hints["edge"]] == ["EDGE_TRUNCATED_REVIEW"]


def test_both_counts_for_class_conflict_and_localization():
    r = rec([box("x", "car", (0, 0, 100, 100)), box("y", "truck", (0, 0, 100, 90)),
             box("z", "car", (300, 300, 700, 310))])  # very flat car -> aspect outlier
    geo = RH.ImageGeometry(r, {"x": 0.9, "y": 0.9, "z": 0.9})
    aspect = {"car": {"mean": 0.3, "sd": 0.3, "n": 100}}
    iid = r["image_id"]
    conf = RH.hint_confusion([geo], {(iid, "x"): "both", (iid, "y"): "TP", (iid, "z"): "both"}, PARAMS, aspect)
    assert conf["class_conflict"]["tp"] == 1 and conf["class_conflict"]["fp"] == 1   # x hit, y is TP
    assert conf["class_conflict"]["fn"] == 1                                        # z both, no conflict
    assert conf["localization_mismatch"]["tp"] == 1 and conf["localization_mismatch"]["fn"] == 1
    assert conf["class_conflict"]["tp_box_hint_rate"] == 1.0


def test_policy_id_stable_and_tamper_detected():
    pol = {"schema_version": RH.POLICY_SCHEMA, "effort": {"thresholds": {"t50": 1.0, "t85": 2.0}}, "x": [1, 2]}
    pol["policy_id"] = RH.policy_id_of(pol)
    again = dict(reversed(list(copy.deepcopy(pol).items())))   # key order does not matter
    assert RH.policy_id_of(again) == pol["policy_id"]
    RH.verify_policy(pol)
    bad = copy.deepcopy(pol)
    bad["effort"]["thresholds"]["t50"] = 1.5
    with pytest.raises(ValueError):
        RH.verify_policy(bad)


def test_ace_block_empty_and_unavailable():
    pol = {"policy_id": "p", "effort": {"thresholds": {"t50": 1.0, "t85": 2.0}},
           "review_hint_rules": {"params": PARAMS, "aspect_stats": {}}}
    empty = RH.ace_block({"image_id": "e", "assessment_status": "ok", "expected_fp": 0.0, "boxes": []},
                         rec([], "e"), pol)
    assert empty["route_proxy"] == "Manual" and empty["region_hints"][0]["type"] == "suspected_missed"
    assert empty["decision"] == ["review"] and empty["effort_validated"] is False
    un = RH.ace_block({"image_id": "u", "assessment_status": "unavailable", "expected_fp": None, "boxes": []},
                      rec([box("b", "car", (0, 0, 10, 10))], "u"), pol)
    assert un["route_proxy"] == "Manual" and un["effort_score"] is None and un["boxes"][0]["p_tp"] is None


def test_weak_status_rules():
    rule = {"n_min_pool": 200, "n_min_labelled": 30, "ratio_to_median": 1.5, "min_abs_diff": 0.05}
    counts = {"a": {"k": 0, "n": 100}, "b": {"k": 0, "n": 100}, "c": {"k": 0, "n": 100},
              "d": {"k": 40, "n": 100}, "e": {"k": 1, "n": 10}}
    out = ST.weak_status(counts, rule, labelled=True)
    assert out["d"]["status"] == "confirmed_weak"
    assert out["a"]["status"] == "not_flagged"            # median 0: rate 0 never flagged
    assert out["e"]["status"] == "insufficient_evidence"
    pool = ST.weak_status({c: {"k": v["k"] * 3, "n": v["n"] * 3} for c, v in counts.items()}, rule, labelled=False)
    assert "confirmed_weak" not in {v["status"] for v in pool.values()}
    assert pool["d"]["status"] == "suspected_weak"


def test_wilson_and_spearman():
    lo, hi = ST.wilson(5, 10)
    assert lo < 0.5 < hi and ST.wilson(0, 0) is None
    assert ST.spearman([1, 2, 3, 4], [2, 4, 6, 8])["rho"] == pytest.approx(1.0)
    assert ST.spearman([1, 1, 1], [1, 2, 3])["rho"] is None
    ci = ST.group_bootstrap_spearman(np.arange(40), np.arange(40), [i // 2 for i in range(40)], n_boot=200)
    assert ci["ci95"][0] == pytest.approx(1.0) and ci["n_groups"] == 20
