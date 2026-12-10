"""Full/Hybrid/Manual inside ACE Review: one decision source (autocvat.services.ace_review_ops) on the evaluation's
own scores. Fake runtime from test_ace_review_service (no real data, no CVAT)."""
import json

import pytest

from autocvat.services import ace_review as AR
from autocvat.services import ace_review_ops as OPSR
from m31_core.ace import ops_route as OR
from tests.test_ace_review_service import LABELS, _isolate, evaluate, shapes_for, write_repo  # noqa: F401


def add_ops_policy(root, **over):
    rt = AR.runtime_for(root, "p")
    pol = {"schema_version": OR.POLICY_SCHEMA, "status": "experimental_unvalidated", "validated": False,
           "box": {"keep_min_p_tp": 0.6, "drop_max_p_tp": 0.2, "review_hint_types": list(OR.SERIOUS_HINTS)},
           "full": {"min_keep_fraction": 0.8, "max_total_edit_units": 100, "max_add_boxes": 100},
           "manual": {"min_edit_to_redraw_ratio": 1.0},
           "threshold_source": "test fixture", **over,
           "binds": {"estimator_id": rt.model.estimator_id, "clc_params_sha256": rt.clc_sha,
                     "checkpoint_sha256": rt.manifest.get("weights_sha256"), "round_id": rt.model.round_id,
                     "correction_artifact_id": rt.correction.info.get("artifact_id")}}
    pol["policy_id"] = OR.policy_id_of(pol)
    (root / "ops.json").write_text(json.dumps(pol), encoding="utf-8")
    cfg = json.loads((root / "configs" / "ace_profiles.json").read_text(encoding="utf-8"))
    cfg["profiles"][0]["ops_policy"] = str(root / "ops.json")
    (root / "configs" / "ace_profiles.json").write_text(json.dumps(cfg), encoding="utf-8")
    AR._RUNTIMES.clear()
    return pol


def setup(tmp_path, ids=("dup", "dup2"), policy=True, sync=True):
    root = write_repo(tmp_path)
    if policy:
        add_ops_policy(root)
    store = AR.Store(root)
    eid = evaluate(store, list(ids))
    if sync:
        AR.cvat_sync(store, eid, {"job_id": 2, "version": 1, "labels": LABELS, "shapes": shapes_for(store.results(eid)),
                                  "frames": list(range(len(ids))), "phase": "baseline"})
    return root, store, eid


def detail(store, eid, iid="dup"):
    return AR.image_detail(store, eid, iid)


def test_matching_job_gets_a_recommendation_from_the_ops_policy(tmp_path):
    _, store, eid = setup(tmp_path)
    d = detail(store, eid)
    ops = d["ops"]
    assert ops["route"] in OR.ROUTES and ops["recommendation"]["status"] == "suggested"
    assert ops["score_source"]["status"] == "match" and ops["score_source"]["n_matched"] == 3
    assert ops["policy"]["validated"] is False   # experimental policy is said, never flipped
    # the draft is fed by the same decision: default kept set == policy draft of the suggested route
    assert d["ops_draft"]["sent_box_ids"] == OR.draft_for(ops, ops["route"])
    q = AR.queue(store, eid, {})
    assert sum(q["totals"]["ops"].values()) == 2
    row = next(r for r in q["rows"] if r["image_id"] == "dup")
    assert row["ops_route"] == ops["route"] and row["route_proxy"] is not None   # proxy kept as detail only


def test_no_policy_means_no_recommendation_not_manual(tmp_path):
    _, store, eid = setup(tmp_path, policy=False)
    ops = detail(store, eid)["ops"]
    assert ops["route"] is None and ops["recommendation"]["status"] == "none"
    assert "policy vận hành" in ops["recommendation"]["why"]
    q = AR.queue(store, eid, {})
    assert q["totals"]["ops"]["none"] == 2 and q["totals"]["ops"]["Manual"] == 0
    assert len(AR.queue(store, eid, {"ops": "none"})["rows"]) == 2


def test_unscored_image_is_not_a_manual_verdict(tmp_path):
    _, store, eid = setup(tmp_path, ids=("dup", "nocount"))
    d = detail(store, eid, "nocount")
    assert d["status"] != "ok" and d["ops"]["route"] is None
    assert all(b["score_100"] is None for b in d["boxes"]), "no score is never shown as 0"
    assert d["ops"]["allowed_routes"] == {"Full": False, "Hybrid": False, "Manual": True}


def test_scores_do_not_belong_to_other_boxes_on_the_job(tmp_path):
    root, store, eid = setup(tmp_path, sync=False)
    assert detail(store, eid)["ops"]["route"] is None   # not compared with the Job yet
    assert detail(store, eid)["ops"]["score_source"]["status"] == "not_synced"
    shapes = shapes_for(store.results(eid))
    shapes.append({"id": 999, "type": "rectangle", "frame": 0, "label_id": LABELS[0]["id"], "points": [1, 1, 30, 30],
                   "rotation": 0, "attributes": [], "source": "manual"})
    AR.cvat_sync(store, eid, {"job_id": 2, "version": 1, "labels": LABELS, "shapes": shapes, "frames": [0, 1], "phase": "baseline"})
    ops = detail(store, eid)["ops"]
    assert ops["score_source"]["status"] == "mismatch" and ops["score_source"]["n_cvat_without_score"] == 1
    assert ops["route"] is None and "khác box đã chấm" in ops["recommendation"]["why"]
    assert detail(store, eid, "dup2")["ops"]["score_source"]["status"] == "match"   # images do not mix


def test_edit_after_scoring_invalidates_the_recommendation(tmp_path):
    _, store, eid = setup(tmp_path)
    before = detail(store, eid)["ops"]
    shapes = [s for s in shapes_for(store.results(eid)) if not (s["frame"] == 0 and s["id"] == 100)]
    AR.cvat_sync(store, eid, {"job_id": 2, "version": 2, "labels": LABELS, "shapes": shapes, "frames": [0], "phase": "refresh"})
    after = detail(store, eid)["ops"]
    assert before["route"] is not None and after["route"] is None and after["score_source"]["stale"]
    assert after["decision_id"] != before["decision_id"]


def test_draft_hybrid_selection_manual_and_reset(tmp_path):
    root, store, eid = setup(tmp_path)
    d = detail(store, eid)
    ops = d["ops"]
    ids = [b["box_id"] for b in ops["boxes"]]
    sendable = ops["draft"]["Full"]
    # Hybrid with a hand-picked set different from the policy one = override, needs a reason
    pick = [i for i in sendable if i not in ops["draft"]["Hybrid"]][:1] or sendable[:1]
    body = {"decision_id": ops["decision_id"], "route": "Hybrid", "selected_box_ids": pick}
    if set(pick) != set(ops["draft"]["Hybrid"]):
        with pytest.raises(AR.ReviewError) as e:
            OPSR.save_draft(store, eid, "dup", body)
        assert e.value.code == "ACE_OPS_OVERRIDE_REASON"
    dr = OPSR.save_draft(store, eid, "dup", {**body, "override_reason": "đã xem ảnh"})
    assert dr["sent_box_ids"] == pick and dr["n_sent"] == 1 and dr["n_not_sent"] == len(ids) - 1
    # Manual: draft sends 0; stored shapes are only *candidates* for the separate delete operation
    before = (store.dir(eid) / "cvat.jsonl").read_text(encoding="utf-8")
    m = OPSR.save_draft(store, eid, "dup", {"decision_id": ops["decision_id"], "route": "Manual",
                                             "override_reason": "vẽ lại" if ops["route"] != "Manual" else None})
    assert m["n_sent"] == 0 and sorted(m["unused_box_ids"]) == sorted(ids)
    assert sorted(m["cvat_delete_candidates"]) == sorted(ids) and "không ghi gì lên CVAT" in m["cvat_effect"]
    assert (store.dir(eid) / "cvat.jsonl").read_text(encoding="utf-8") == before, "Manual never writes/deletes"
    assert detail(store, eid)["ops_draft"]["route"] == "Manual" and detail(store, eid, "dup2")["ops_draft"]["saved"] is False
    # back to the recommendation; original boxes intact
    OPSR.reset_draft(store, eid, "dup")
    d2 = detail(store, eid)
    assert d2["ops_draft"]["route"] == ops["route"] and not d2["ops_draft"]["saved"] and len(d2["boxes"]) == len(ids)
    ev = [json.loads(l) for l in (store.dir(eid) / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [e["type"] for e in ev if e["type"].startswith("ops_draft")] == ["ops_draft", "ops_draft", "ops_draft_reset"]


def test_stale_decision_and_invalid_selection_refused(tmp_path):
    _, store, eid = setup(tmp_path)
    ops = detail(store, eid)["ops"]
    with pytest.raises(AR.ReviewError) as e:
        OPSR.save_draft(store, eid, "dup", {"decision_id": "old", "route": "Manual"})
    assert e.value.code == "ACE_OPS_STALE"
    with pytest.raises(AR.ReviewError) as e:
        OPSR.save_draft(store, eid, "dup", {"decision_id": ops["decision_id"], "route": "Hybrid", "selected_box_ids": ["nope"],
                                            "override_reason": "x"})
    assert e.value.code == "ACE_OPS_ROUTE_REJECTED"
    with pytest.raises(AR.ReviewError) as e:
        OPSR.save_draft(store, eid, "dup", {"decision_id": ops["decision_id"], "route": "Hybrid", "selected_box_ids": [],
                                            "override_reason": "x"})
    assert "Manual" in e.value.message


def test_unscored_image_draft_allows_only_manual(tmp_path):
    _, store, eid = setup(tmp_path, ids=("dup", "nocount"))
    ops = detail(store, eid, "nocount")["ops"]
    with pytest.raises(AR.ReviewError):
        OPSR.save_draft(store, eid, "nocount", {"decision_id": ops["decision_id"], "route": "Full", "override_reason": "x"})
    m = OPSR.save_draft(store, eid, "nocount", {"decision_id": ops["decision_id"], "route": "Manual"})
    assert m["override"] is False and m["n_sent"] == 0


def test_export_uses_the_same_decision_and_draft(tmp_path):
    _, store, eid = setup(tmp_path)
    ops = detail(store, eid)["ops"]
    OPSR.save_draft(store, eid, "dup", {"decision_id": ops["decision_id"], "route": "Manual",
                                        "override_reason": "vẽ lại" if ops["route"] != "Manual" else None})
    name, media, text = AR.export(store, eid, "ops", "jsonl")
    rows = {r["image_id"]: r for r in map(json.loads, text.splitlines())}
    assert rows["dup"]["suggested_route"] == ops["route"] and rows["dup"]["decision_id"] == ops["decision_id"]
    assert rows["dup"]["draft"]["route"] == "Manual" and rows["dup"]["draft"]["sent_box_ids"] == []
    assert rows["dup2"]["draft"]["saved"] is False and rows["dup2"]["policy"]["validated"] is False
