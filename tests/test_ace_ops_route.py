"""Operational Full/Hybrid/Manual routing (m31_core.ace.ops_route + autocvat.services.ops_route_service).
Synthetic inputs only: no GT, no detector, no CVAT."""
import copy
import json
from pathlib import Path

import pytest

from m31_core.ace import ops_route as OR

CLASSES = ["car", "truck", "pedestrian"]


def policy(**full):
    p = {"schema_version": OR.POLICY_SCHEMA, "status": "experimental_unvalidated", "validated": False,
         "binds": {"estimator_id": "e", "clc_params_sha256": "c", "checkpoint_sha256": "k", "round_id": 5,
                   "correction_artifact_id": "a"},
         "box": {"keep_min_p_tp": 0.8, "drop_max_p_tp": 0.45, "review_hint_types": list(OR.SERIOUS_HINTS)},
         "full": {"min_keep_fraction": 0.8, "max_total_edit_units": 9.0, "max_add_boxes": 5.0, **full},
         "manual": {"min_edit_to_redraw_ratio": 1.0}}
    p["policy_id"] = OR.policy_id_of(p)
    return p


def box(i, p, cls="car", xyxy=None, hints=()):
    return {"box_id": f"b{i}", "class_name": cls, "xyxy": xyxy or [10 * i, 10, 10 * i + 8, 30], "p_tp": p,
            "review_hints": [{"type": h, "score": 1} for h in hints], "conf": 0.9}


def corr(total=1.5, add=0.5, delete=0.2, status="available"):
    est = {"delete_boxes": delete, "edited_boxes": 1, "relabel_operations": 0.2, "resize_operations": 0.8,
           "both_boxes": 0, "add_boxes": add, "visible_edit_units": None if total is None or add is None else total - add,
           "total_edit_units": total}
    return {"status": status, "estimates": est,
            "component_status": {k: ("unavailable" if v is None else "available") for k, v in est.items()}}


def decide(boxes, c=None, status="ok", pol=None, **kw):
    row = {"quality_score": 90.0}
    return OR.decide(image_id="img", score_status=status, score_row=row, ace={"boxes": boxes, "route_proxy": "Full-assisted"},
                     correction=corr() if c is None else c, policy=pol or policy(), classes=CLASSES,
                     width=100, height=100, **kw)


def test_full_when_all_conditions_hold():
    d = decide([box(i, 0.95) for i in range(5)])
    assert d["route"] == "Full" and d["draft"]["Full"] == [f"b{i}" for i in range(5)]
    assert {r["code"] for r in d["reasons"]} >= {"FULL_OK", "POLICY_EXPERIMENTAL"}
    assert d["policy"]["label"].startswith("Policy thử nghiệm")


def test_high_score_but_many_missing_is_not_full():
    d = decide([box(i, 0.99) for i in range(5)], c=corr(total=8.0, add=7.0))
    assert d["image"]["quality_score"] == 90.0 and d["route"] == "Hybrid"
    assert "ADD_HIGH" in {r["code"] for r in d["reasons"]}


def test_few_very_low_boxes_not_hidden_by_mean():
    boxes = [box(i, 0.99) for i in range(9)] + [box(9, 0.30)]
    d = decide(boxes)
    assert d["route"] == "Hybrid" and d["image"]["n_exclude"] == 1
    assert "b9" not in d["draft"]["Hybrid"] and "HAS_EXCLUDED_BOX" in {r["code"] for r in d["reasons"]}


def test_threshold_boundaries():
    d = decide([box(0, 0.8), box(1, 0.45), box(2, 0.6)])
    by = {b["box_id"]: b["decision"] for b in d["boxes"]}
    assert by == {"b0": "keep", "b1": "exclude", "b2": "review"}


def test_hybrid_draft_and_manual_sends_nothing():
    d = decide([box(0, 0.9), box(1, 0.6), box(2, 0.2)])
    assert d["route"] == "Hybrid"
    assert OR.draft_for(d, "Hybrid") == ["b0"]
    assert OR.draft_for(d, "Hybrid", ["b0", "b1"]) == ["b0", "b1"]
    assert OR.draft_for(d, "Manual") == []
    with pytest.raises(OR.OpsPolicyError):
        OR.draft_for(d, "Hybrid", [])
    with pytest.raises(OR.OpsPolicyError):
        OR.draft_for(d, "Hybrid", ["nope"])


def test_invalid_geometry_never_sent_even_in_full():
    d = decide([box(1, 0.95, xyxy=[50, 50, 40, 60])] + [box(i, 0.95) for i in range(2, 7)])
    assert d["boxes"][0]["decision"] == "exclude" and "b1" not in d["draft"]["Full"]
    assert d["route"] == "Hybrid"


def test_no_detection_is_manual_not_clean():
    d = decide([], status="no_detection")
    assert d["route"] == "Manual" and d["reasons"][0]["code"] == "NO_DETECTION"
    assert d["draft"]["Manual"] == []


def test_unscored_blocks_full_and_hybrid():
    for status in ("unavailable", "failed", "missing"):
        d = decide([box(0, None)], status=status)
        # no recommendation at all (not a Manual verdict); the user may still choose Manual (sends nothing)
        assert d["route"] is None and d["auto_blocked"] and d["recommendation"]["status"] == "none"
        assert "không phải kết luận ảnh kém" in d["reasons"][0]["text"]
        assert d["allowed_routes"] == {"Full": False, "Hybrid": False, "Manual": True}
        with pytest.raises(OR.OpsPolicyError):
            OR.draft_for(d, "Full")


def test_wrong_checkpoint_binding_blocks():
    d = decide([box(0, 0.95)], binding_errors=["checkpoint khác policy vận hành"])
    assert d["route"] is None and d["auto_blocked"]


def test_edit_not_cheaper_than_redraw_is_manual():
    # 4 boxes, E[delete]=3.5, E[add]=0.4 -> redraw ~0.9; total 4.0 >= redraw
    d = decide([box(i, 0.9) for i in range(4)], c=corr(total=4.0, add=0.4, delete=3.5))
    assert d["route"] == "Manual" and d["reasons"][0]["code"] == "EDIT_NOT_CHEAPER"


def test_many_objects_alone_do_not_force_manual():
    boxes = [box(i, 0.95, xyxy=[i, 0, i + 0.9, 5]) for i in range(40)]
    d = decide(boxes, c=corr(total=12.0, add=4.0, delete=2.0))
    assert d["route"] == "Hybrid" and d["estimates"]["edit_to_redraw_ratio"] < 1


def test_estimator_incomplete_blocks_full_only():
    d = decide([box(i, 0.95) for i in range(3)], c=corr(total=None, add=None, status="partial"))
    assert d["route"] == "Hybrid" and "ESTIMATOR_INCOMPLETE" in {r["code"] for r in d["reasons"]}
    assert d["estimates"]["after_filter"] is None


def test_serious_hint_goes_to_review_and_blocks_full():
    d = decide([box(0, 0.95), box(1, 0.95, hints=["class_conflict"])])
    assert d["boxes"][1]["decision"] == "review" and d["route"] == "Hybrid"


def test_full_with_some_review_boxes_explains():
    boxes = [box(i, 0.95) for i in range(9)] + [box(9, 0.7)]
    d = decide(boxes)
    assert d["route"] == "Full" and d["reasons"][0]["code"] == "FULL_WITH_REVIEW_BOXES"
    assert "b9" in d["draft"]["Full"]


def test_policy_verification():
    p = policy()
    OR.verify_policy(p)
    bad = copy.deepcopy(p); bad["box"]["keep_min_p_tp"] = 0.3
    with pytest.raises(OR.OpsPolicyError):
        OR.verify_policy(bad)
    claim = copy.deepcopy(p); claim["validated"] = True; claim["policy_id"] = OR.policy_id_of(claim)
    with pytest.raises(OR.OpsPolicyError):
        OR.verify_policy(claim)


# ---------------------------------------------------------------- service: snapshot, log, job summary
def snap(tmp_path, frame, boxes, job="7", **kw):
    from autocvat.services import ops_route_service as OPS
    d = decide(boxes, **kw)
    return OPS._save_snapshot(tmp_path, job, frame, {"source": "test", "image_name": f"f{frame}", "prediction": [],
                                                    "decision": d, "model": {}, "scorer": {}, "ops_policy": {}})


def test_log_rechecks_route_selection_and_override(tmp_path):
    from autocvat.services import ops_route_service as OPS
    from autocvat.services.ace_review import ReviewError
    s = snap(tmp_path, 0, [box(0, 0.9), box(1, 0.6), box(2, 0.2)])
    base = {"job_id": "7", "frame": 0, "snapshot_id": s["snapshot_id"]}
    OPS.log_event(tmp_path, {**base, "event": "intent", "route": "Hybrid", "selected_box_ids": ["b0"], "sent_box_ids": ["b0"]})
    with pytest.raises(ReviewError) as e:
        OPS.log_event(tmp_path, {**base, "event": "intent", "route": "Hybrid", "selected_box_ids": ["b0", "b1"], "sent_box_ids": ["b0", "b1"]})
    assert e.value.code == "OPS_OVERRIDE_REASON"
    with pytest.raises(ReviewError) as e:
        OPS.log_event(tmp_path, {**base, "event": "intent", "route": "Hybrid", "selected_box_ids": ["b0"], "sent_box_ids": ["b0", "b2"]})
    assert e.value.code == "OPS_DRAFT_MISMATCH"
    with pytest.raises(ReviewError) as e:
        OPS.log_event(tmp_path, {**base, "frame": 1, "event": "manual", "route": "Manual"})
    assert e.value.code == "OPS_FRAME_MISMATCH"
    # Full = every valid box of the pre-label, low ones included (that is why it is only suggested without exclusions)
    r = OPS.log_event(tmp_path, {**base, "event": "intent", "route": "Full", "sent_box_ids": ["b0", "b1", "b2"], "override_reason": "đã kiểm tra"})
    assert r["logged"]["override"] and r["logged"]["boxes"]["not_sent"] == []
    rows = [json.loads(l) for l in (tmp_path / OPS.STORE / "job_7" / "log.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [x["chosen_route"] for x in rows] == ["Hybrid", "Full"] and rows[0]["suggested_route"] == "Hybrid"


def test_manual_logged_and_blocked_routes_rejected(tmp_path):
    from autocvat.services import ops_route_service as OPS
    from autocvat.services.ace_review import ReviewError
    s = snap(tmp_path, 3, [box(0, None)], status="unavailable")
    base = {"job_id": "7", "frame": 3, "snapshot_id": s["snapshot_id"]}
    OPS.log_event(tmp_path, {**base, "event": "manual", "route": "Manual"})
    with pytest.raises(ReviewError) as e:
        OPS.log_event(tmp_path, {**base, "event": "intent", "route": "Full", "sent_box_ids": ["b0"], "override_reason": "x"})
    assert e.value.code == "OPS_ROUTE_REJECTED"


def test_job_summary_per_frame_no_mixing(tmp_path):
    from autocvat.services import ops_route_service as OPS
    snap(tmp_path, 0, [box(i, 0.95) for i in range(5)])
    snap(tmp_path, 1, [box(0, 0.9), box(1, 0.2)])
    snap(tmp_path, 2, [], status="no_detection")
    snap(tmp_path, 4, [box(0, None)], status="unavailable")
    snap(tmp_path, 0, [box(0, 0.9), box(1, 0.2)], job="8")
    s = OPS.job_summary(tmp_path, "7", n_frames=6)
    # the unscored frame has no route: counted as unscored, never as Manual
    assert s["counts_by_route"] == {"Full": 1, "Hybrid": 1, "Manual": 1}
    assert s["n_unscored"] == 1 and s["n_frames_not_routed"] == 2
    assert len(OPS.job_summary(tmp_path, "7", route="Manual")["items"]) == 1
    assert OPS.job_summary(tmp_path, "8")["counts_by_route"]["Hybrid"] == 1


def test_bad_ids_rejected(tmp_path):
    from autocvat.services import ops_route_service as OPS
    from autocvat.services.ace_review import ReviewError
    for job in ("../x", "a/b", ""):
        with pytest.raises(ReviewError):
            OPS.job_summary(tmp_path, job)
    with pytest.raises(ReviewError):
        OPS.load_snapshot(tmp_path, "7", "../../etc")


def test_profile_without_ops_policy_is_manual_only(tmp_path):
    from autocvat.services import ops_route_service as OPS

    class FakeRT:
        profile = {"name": "old"}
        root = tmp_path
    info = OPS.ops_policy(FakeRT())
    assert info["status"] == "unavailable" and info["policy"] is None


def test_real_profile_policy_binds_when_present():
    root = Path(__file__).resolve().parents[1]
    if not (root / "runs/ace_ops/ops_policy.json").is_file() or not (root / "runs/pal_v223_archive/round5/p1/predictions.jsonl").is_file():
        pytest.skip("local artifacts not present")
    from autocvat.services import ace_review as AR, ops_route_service as OPS
    rt = AR.runtime_for(root, "bdd10_round5")
    assert OPS.ops_policy(rt)["status"] == "available"
    pol = json.loads((root / "runs/ace_ops/ops_policy.json").read_text(encoding="utf-8"))
    assert pol["validated"] is False and pol["status"] == "experimental_unvalidated"


def test_legacy_unscored_manual_is_read_as_no_recommendation():
    old = {"route": "Manual", "auto_blocked": True, "boxes": [], "draft": {"Full": [], "Hybrid": [], "Manual": []},
           "allowed_routes": {"Full": False, "Hybrid": False, "Manual": True}}
    d = OR.normalize_decision(old)
    assert d["route"] is None and d["legacy_schema"] and d["recommendation"]["status"] == "none"
    scored_manual = {**old, "auto_blocked": False}
    assert OR.normalize_decision(scored_manual)["route"] == "Manual"   # a real Manual recommendation is untouched
    new = decide([box(0, None)], status="unavailable")
    assert OR.normalize_decision(new) == new
