"""ACE review sessions (autocvat/services/ace_review.py + /m31/ace routes) on a small synthetic bundle.

Covers the acceptance cases of the review flow: wrong checkpoint/policy/class mapping, missing features,
images without detections, failed and missing images, box_ids repeated across images, CVAT mapping and
observed edits, stale scores after an edit, undo, review confirmation, label report, export and import.
"""
import json
import time
import types
from pathlib import Path

import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response
from fastapi.testclient import TestClient
from starlette.concurrency import run_in_threadpool

from autocvat.services import ace_review as AR
from m31_core.ace import review_hints as RH
from m31_core.ace.common import sha256_file
from m31_core.pal import lius as L

CKPT = "ab" * 32
IDENT = {"run_id": "fake_r5", "round_id": 5, "weights_sha256": CKPT}
CLASSES = ["car", "truck", "pedestrian"]


def box(bid, cls, xyxy, conf=0.9, cnt=3):
    return {"box_id": bid, "class_name": cls, "xyxy": list(map(float, xyxy)), "conf": conf, "pre_nms_count": cnt}


def rec(iid, boxes):
    return {**IDENT, "schema_version": "m31.pal.prediction.v1", "image_id": iid, "image_width": 1280,
            "image_height": 720, "pre_nms_method": "ultralytics_pre_nms", "boxes": boxes}


S1 = [
    rec("empty", []),
    rec("conflict", [box("c:a", "car", (100, 100, 200, 200), 0.9), box("c:b", "truck", (100, 100, 200, 185), 0.8)]),
    rec("dup", [box("x:0", "pedestrian", (500, 100, 540, 200), 0.95), box("x:1", "pedestrian", (500, 100, 540, 190), 0.6),
                box("x:2", "car", (800, 300, 860, 340), 0.05)]),
    # same box_ids as "dup" on purpose: every join must use (image_id, box_id)
    rec("dup2", [box("x:0", "truck", (10, 10, 60, 60), 0.9), box("x:1", "car", (300, 300, 400, 380), 0.08)]),
    rec("nocount", [{**box("n:0", "car", (5, 5, 50, 50)), "pre_nms_count": None}]),
]


def write_repo(tmp_path, *, s1=S1, manifest_extra=None, classes=CLASSES, policy_extra=None):
    labelled = []
    for i in range(400):
        conf = (i % 100) / 100
        for cls in CLASSES:
            labelled.append((box(f"{cls}{i}", cls, (0, 0, 10, 10), conf, 1 + i % 7), int(conf > 0.45 or i % 9 == 0)))
    model = L.fit_clc(labelled, L.FEATURE_MODE_COUNT_CONF, 5)
    clc = tmp_path / "clc.json"
    clc.write_text(json.dumps({"estimator_id": model.estimator_id, "score_definition_id": "tp_iou50_same_class_v1",
                               **model.export_params()}), encoding="utf-8")
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "predictions.jsonl").write_text("".join(json.dumps(r) + "\n" for r in s1), encoding="utf-8")
    manifest = {"round_id": 5, "run_id": "fake_r5", "detector_id": "fake", "weights_sha256": CKPT,
                "class_mapping_id": "fake3", "class_names": classes, "files": {"s1": "predictions.jsonl"},
                **(manifest_extra or {})}
    (bundle / "contract_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    policy = {"schema_version": RH.POLICY_SCHEMA, "round_id": 5, "estimator_id": model.estimator_id,
              "clc_params_sha256": sha256_file(clc), "checkpoint_sha256": CKPT, "effort_validated": False,
              "effort": {"thresholds": {"t50": 0.5, "t85": 1.0}},
              "review_hint_rules": {"params": {"t_fp": 0.4, "t_dup": 0.8, "t_cc": 0.8, "t_ar": 3.0, "edge_p_tp": 0.7},
                                    "aspect_stats": {}}, **(policy_extra or {})}
    policy["policy_id"] = RH.policy_id_of(policy)
    (tmp_path / "policy.json").write_text(json.dumps(policy), encoding="utf-8")
    calib = tmp_path / "class_report_calib.json"
    calib.write_text(json.dumps({"schema_version": "m31.ace.class_report.v1", "round_id": 5, "n_images": 7,
                                 "header": "Calib", "classes": {"car": {"kinds": {"spurious": {
                                     "k": 1, "n": 3, "rate": 0.33, "status": "insufficient_evidence", "reason": "n<30"}}}}}),
                     encoding="utf-8")
    (tmp_path / "configs").mkdir()
    (tmp_path / "configs" / "ace_profiles.json").write_text(json.dumps({
        "schema_version": AR.PROFILES_SCHEMA,
        "profiles": [{"name": "p", "label": "fake", "bundle_dir": str(bundle), "clc_params": str(clc),
                      "policy": str(tmp_path / "policy.json"),
                      "gt_reports": [{"scope": "Calib", "purpose": "chọn ngưỡng", "path": str(calib)}]}]}),
        encoding="utf-8")
    return tmp_path


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    monkeypatch.delenv("AUTOCVAT_ACE_PROFILES", raising=False)
    monkeypatch.delenv("AUTOCVAT_ACE_STORE", raising=False)
    AR._RUNTIMES.clear()
    yield
    AR._RUNTIMES.clear()


def frames(*ids):
    return [{"frame": i, "name": f"folder/{iid}.jpg"} for i, iid in enumerate(ids)]


def evaluate(store, ids, **extra):
    st = store.create({"profile": "p", "scope": "dataset", "frames": frames(*ids),
                       "cvat": {"job_id": 2, "task_id": 1, "annotation_version": 1}, **extra}, start=False)
    store.run_sync(st["eval_id"])
    return st["eval_id"]


def test_profile_ready_and_compatibility_errors(tmp_path):
    root = write_repo(tmp_path)
    [p] = AR.profile_summary(root)
    assert p["ready"] and p["policy_id"] and p["n_images_s1"] == len(S1)


@pytest.mark.parametrize("kind,needle", [
    ("checkpoint", "checkpoint"), ("round", "round"), ("classes", "class mapping"), ("policy_clc", "clc_params_sha256")])
def test_incompatible_inputs_are_refused_with_the_reason(tmp_path, kind, needle):
    kw = {"checkpoint": {"manifest_extra": {"weights_sha256": "cd" * 32}},
          "round": {"manifest_extra": {"round_id": 4}},
          "classes": {"classes": CLASSES + ["horse"]},
          "policy_clc": {"policy_extra": {"clc_params_sha256": "0" * 64}}}[kind]
    root = write_repo(tmp_path, **kw)
    [p] = AR.profile_summary(root)
    assert not p["ready"] and p["error"]["code"] in ("ACE_INCOMPATIBLE_INPUTS", "ACE_POLICY_INVALID")
    assert needle in p["error"]["message"]
    with pytest.raises(AR.ReviewError):
        AR.Store(root).create({"profile": "p", "frames": frames("dup")}, start=False)


def test_evaluation_keeps_every_image_and_its_status(tmp_path):
    root = write_repo(tmp_path)
    store = AR.Store(root)
    eid = evaluate(store, ["dup", "empty", "nocount", "khong-co", "conflict"])
    st = store.status(eid)
    assert st["state"] == "done"
    assert st["counts"] == {"ok": 2, "no_detection": 1, "unavailable": 1, "missing": 1}
    q = AR.queue(store, eid, {})
    assert {r["image_id"] for r in q["rows"]} == {"dup", "empty", "nocount", "khong-co", "conflict"}
    empty = next(r for r in q["rows"] if r["image_id"] == "empty")
    assert empty["route_proxy"] == "Manual" and empty["region_hints"][0]["type"] == "suspected_missed"
    # no-detection images are not ranked as "nothing to fix": Manual route sorts before scored Full-assisted ones
    order = [r["image_id"] for r in q["rows"]]
    assert order.index("empty") < order.index("conflict") or q["rows"][-1]["route_proxy"] != "Full-assisted"
    miss = next(r for r in q["rows"] if r["image_id"] == "khong-co")
    assert miss["status"] == "missing" and miss["error"]["code"] == "IMAGE_NOT_IN_S1"
    det = AR.image_detail(store, eid, "nocount")
    assert det["boxes"][0]["p_tp"] is None and det["boxes"][0]["score_100"] is None
    assert "PAL_PRE_NMS_COUNT_MISSING" in det["boxes"][0]["unscored_reason"]
    assert det["boxes"][0]["priority"]["label"] == "Chưa có điểm"
    assert q["totals"]["by_status"]["failed"] == 0 and q["next_image"]


def test_one_failed_image_does_not_lose_the_rest(tmp_path):
    bad = rec("leak", [box("l:0", "car", (1, 1, 9, 9))])
    bad["gt_boxes"] = [{"xyxy": [1, 1, 9, 9]}]
    root = write_repo(tmp_path, s1=S1 + [bad])
    store = AR.Store(root)
    eid = evaluate(store, ["dup", "leak", "conflict"])
    res = {r["image_id"]: r for r in store.results(eid)}
    assert res["leak"]["status"] == "failed" and res["leak"]["error"]["code"] == "GROUND_TRUTH_FORBIDDEN"
    assert res["dup"]["status"] == res["conflict"]["status"] == "ok"
    with pytest.raises(AR.ReviewError) as exc:
        store.create({"profile": "p", "frames": frames("dup"), "gt_boxes": []}, start=False)
    assert exc.value.code == "GROUND_TRUTH_FORBIDDEN"


def test_interrupted_run_resumes_without_redoing_images(tmp_path):
    root = write_repo(tmp_path)
    store = AR.Store(root)
    st = store.create({"profile": "p", "frames": frames("dup", "conflict", "empty")}, start=False)
    d = store.root / st["eval_id"]
    first = AR.score_image(AR.runtime_for(root, "p"), "dup", {"round_id": set(), "weights_sha256": set(), "run_id": set()})
    first.update(frame=0, name="dup.jpg")
    (d / "results.jsonl").write_text(json.dumps(first) + "\n", encoding="utf-8")
    status = json.loads((d / "status.json").read_text(encoding="utf-8"))
    status.update(state="running", started_at="x", processed=1, counts={"ok": 1})
    (d / "status.json").write_text(json.dumps(status), encoding="utf-8")
    assert store.status(st["eval_id"])["state"] == "interrupted"
    store.run_sync(st["eval_id"])
    ids = [r["image_id"] for r in store.results(st["eval_id"])]
    assert sorted(ids) == ["conflict", "dup", "empty"] and len(ids) == 3
    assert store.status(st["eval_id"])["state"] == "done"


def test_changed_inputs_after_creation_fail_instead_of_mixing(tmp_path):
    root = write_repo(tmp_path)
    store = AR.Store(root)
    st = store.create({"profile": "p", "frames": frames("dup")}, start=False)
    with open(tmp_path / "bundle" / "predictions.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec("late", [])) + "\n")
    AR._RUNTIMES.clear()
    store.run_sync(st["eval_id"])
    s = store.status(st["eval_id"])
    assert s["state"] == "failed" and s["error"]["code"] == "ACE_INPUTS_CHANGED"
    assert store.results(st["eval_id"]) == []


def test_new_evaluation_has_its_own_results(tmp_path):
    root = write_repo(tmp_path)
    store = AR.Store(root)
    a = evaluate(store, ["dup"])
    b = evaluate(store, ["conflict"])
    assert a != b
    assert [r["image_id"] for r in store.results(a)] == ["dup"]
    assert [r["image_id"] for r in store.results(b)] == ["conflict"]


LABELS = [{"id": 1, "name": "car"}, {"id": 2, "name": "truck"}, {"id": 3, "name": "pedestrian"}]


def shapes_for(results, start_id=100):
    out, sid = [], start_id
    lid = {l["name"]: l["id"] for l in LABELS}
    for r in results:
        for b in r["score"]["ace"]["boxes"]:
            out.append({"id": sid, "type": "rectangle", "frame": r["frame"], "label_id": lid[b["class_name"]],
                        "points": [round(v, 2) for v in b["xyxy"]], "rotation": 0, "occluded": False, "outside": False,
                        "z_order": 0, "attributes": [{"spec_id": 9, "value": "x"}], "group": 0, "source": "auto"})
            sid += 1
    return out


def test_box_ids_repeated_across_images_map_to_their_own_shapes(tmp_path):
    root = write_repo(tmp_path)
    store = AR.Store(root)
    eid = evaluate(store, ["dup", "dup2"])
    res = store.results(eid)
    shapes = shapes_for(res)
    out = AR.cvat_sync(store, eid, {"job_id": 2, "version": 1, "labels": LABELS, "shapes": shapes, "frames": [0, 1],
                                     "phase": "baseline"})
    m0, m1 = out["images"]["dup"]["mapping"], out["images"]["dup2"]["mapping"]
    assert m0["x:0"]["state"] == m1["x:0"]["state"] == "mapped"
    assert m0["x:0"]["shape_id"] != m1["x:0"]["shape_id"]
    d0, d1 = AR.image_detail(store, eid, "dup"), AR.image_detail(store, eid, "dup2")
    assert d0["boxes"][0]["class_name"] == "pedestrian" and d1["boxes"][0]["class_name"] == "truck"
    assert d0["boxes"][0]["cvat"]["shape_id"] == shapes[0]["id"] and d1["boxes"][0]["cvat"]["shape_id"] == shapes[3]["id"]


def test_mapping_refuses_ambiguous_and_missing_labels(tmp_path):
    root = write_repo(tmp_path)
    store = AR.Store(root)
    eid = evaluate(store, ["dup"])
    res = store.results(eid)
    shapes = shapes_for(res)
    shapes.append({**shapes[0], "id": 999})               # two identical shapes for box x:0
    shapes = [s for s in shapes if s["id"] != 101]          # x:1 has no shape any more
    labels = [l for l in LABELS if l["name"] != "car"]      # job without the "car" label
    m = AR.cvat_sync(store, eid, {"job_id": 2, "version": 1, "labels": labels, "shapes": shapes,
                                   "frames": [0]})["images"]["dup"]["mapping"]
    assert m["x:0"]["state"] == "ambiguous" and m["x:1"]["state"] == "unmapped" and m["x:2"]["state"] == "label_missing"
    with pytest.raises(AR.ReviewError):
        AR.cvat_sync(store, eid, {"job_id": 3, "version": 1, "labels": LABELS, "shapes": [], "frames": [0]})


def test_edits_are_observed_scores_go_stale_and_undo_is_not_an_add(tmp_path):
    root = write_repo(tmp_path)
    store = AR.Store(root)
    eid = evaluate(store, ["dup"])
    res = store.results(eid)
    base = shapes_for(res)
    AR.cvat_sync(store, eid, {"job_id": 2, "version": 1, "labels": LABELS, "shapes": base, "frames": [0]})
    before_lines = (store.root / eid / "results.jsonl").read_text(encoding="utf-8")
    # user: deletes x:2 via the widget, relabels x:1, moves x:0, draws a new box
    AR.add_event(store, eid, {"type": "widget_delete", "op_id": "op-d1", "verified": True, "job_id": 2,
                              "shapes": [base[2]], "boxes": [{"image_id": "dup", "box_id": "x:2"}]})
    after = [dict(base[0], points=[501, 100, 540, 200]), dict(base[1], label_id=2),
             {"id": 300, "type": "rectangle", "frame": 0, "label_id": 1, "points": [1, 1, 20, 20], "rotation": 0}]
    out = AR.cvat_sync(store, eid, {"job_id": 2, "version": 2, "labels": LABELS, "shapes": after, "frames": [0],
                                     "phase": "after_review"})
    ops = sorted(o["op"] for o in out["images"]["dup"]["ops"])
    assert ops == ["add", "delete", "geometry", "relabel"]
    det = AR.image_detail(store, eid, "dup")
    by = {b["box_id"]: b for b in det["boxes"]}
    for bid, state in (("x:0", "geometry_changed"), ("x:1", "relabeled"), ("x:2", "deleted")):
        assert by[bid]["cvat"]["state"] == state
        assert by[bid]["p_tp"] is None and by[bid]["score_100"] is None
        assert by[bid]["unscored_reason"] == "Đã sửa thủ công/chưa chấm lại"
        assert by[bid]["p_tp_before_edit"] is not None
        assert by[bid]["conf"] is None and by[bid]["conf_before_edit"] is not None   # old detector conf not shown as current
    # image-level route/effort of the original prediction must not look current after an edit
    assert det["image_stale"] and det["effort_score"] is None and det["effort_score_before_edit"] is not None
    assert det["route"]["stale"] and "không còn hiện hành" in det["route"]["label"]
    assert det["added_shapes_unscored"][0]["status"] == "Đã sửa thủ công/chưa chấm lại"
    assert (store.root / eid / "results.jsonl").read_text(encoding="utf-8") == before_lines  # pre-edit result kept
    # undo of the delete re-creates the shape with a new id: not counted as a user add
    AR.add_event(store, eid, {"type": "widget_undo_delete", "op_id": "op-u1", "verified": True, "job_id": 2,
                              "shapes": [base[2]], "restored": [777]})
    undone = after + [dict(base[2], id=777)]
    out = AR.cvat_sync(store, eid, {"job_id": 2, "version": 3, "labels": LABELS, "shapes": undone, "frames": [0]})
    ops = sorted(o["op"] for o in out["images"]["dup"]["ops"])
    assert ops == ["add", "geometry", "relabel"]
    det = AR.image_detail(store, eid, "dup")
    x2 = next(b for b in det["boxes"] if b["box_id"] == "x:2")
    assert x2["cvat"]["state"] == "mapped" and x2["cvat"]["current_shape_id"] == 777 and x2["p_tp"] is not None
    w = AR.work_log(store, eid)
    assert w["observed_ops"] == {"delete": 0, "add": 1, "relabel": 1, "geometry": 1, "attributes": 0}
    assert w["widget_actions"]["widget_delete"] == 1 and w["widget_actions"]["widget_undo_delete"] == 1
    assert AR.queue(store, eid, {})["rows"][0]["stale"]


def _sync(store, eid, shapes, phase="refresh"):
    return AR.cvat_sync(store, eid, {"job_id": 2, "version": 0, "labels": LABELS, "shapes": shapes, "frames": [0],
                                     "phase": phase})


def test_delete_undo_chain_twice_resolves_to_original_and_is_not_an_add(tmp_path):
    """CVAT 2.74 reports version 0 always; the chain must be resolved from verified undo events only."""
    root = write_repo(tmp_path)
    store = AR.Store(root)
    eid = evaluate(store, ["dup"])
    base = shapes_for(store.results(eid))
    _sync(store, eid, base, "baseline")
    x1 = base[1]
    others = [base[0], base[2]]
    shapes, current = list(base), x1
    for cycle, new_id in enumerate((501, 502), 1):
        AR.add_event(store, eid, {"type": "widget_delete", "op_id": f"d{cycle}", "verified": True, "job_id": 2,
                                  "shapes": [current], "boxes": [{"image_id": "dup", "box_id": "x:1"}]})
        shapes = others[:]
        out = _sync(store, eid, shapes, "after_delete")
        assert [o["op"] for o in out["images"]["dup"]["ops"]] == ["delete"]
        det = {b["box_id"]: b for b in AR.image_detail(store, eid, "dup")["boxes"]}
        assert det["x:1"]["cvat"]["state"] == "deleted" and det["x:1"]["p_tp"] is None
        assert det["x:1"]["p_tp_before_edit"] is not None                      # kept for comparison only
        assert AR.queue(store, eid, {})["rows"][0]["n_boxes_removed"] == 1
        with pytest.raises(AR.ReviewError) as exc:                            # never "Giữ" on a deleted box
            AR.set_review(store, eid, {"image_id": "dup", "box_decisions": {"x:1": "keep"}})
        assert exc.value.code == "ACE_BOX_DELETED"
        restored = dict(current, id=new_id)                                  # same content, new id
        AR.add_event(store, eid, {"type": "widget_undo_delete", "op_id": f"u{cycle}", "undo_of": f"d{cycle}",
                                  "verified": True, "job_id": 2, "shapes": [current], "restored": [new_id]})
        shapes = others + [restored]
        out = _sync(store, eid, shapes, "after_undo")
        assert out["images"]["dup"]["ops"] == [], cycle                        # back to baseline: no add, no delete
        det = {b["box_id"]: b for b in AR.image_detail(store, eid, "dup")["boxes"]}
        assert det["x:1"]["cvat"]["state"] == "mapped" and det["x:1"]["cvat"]["current_shape_id"] == new_id
        assert det["x:1"]["cvat"]["shape_id"] == x1["id"]                     # original annotation, not 501
        assert det["x:1"]["p_tp"] is not None
        assert det["x:0"]["cvat"]["current_shape_id"] == base[0]["id"]        # others untouched
        assert AR.queue(store, eid, {})["rows"][0]["n_boxes_removed"] == 0
        current = restored
    assert AR._restored_ids(store.root / eid) == {501: x1["id"], 502: x1["id"]}
    w = AR.work_log(store, eid)
    assert w["observed_ops"] == {"delete": 0, "add": 0, "relabel": 0, "geometry": 0, "attributes": 0}
    assert w["widget_actions"]["widget_delete"] == 2 and w["widget_actions"]["widget_undo_delete"] == 2


def test_widget_events_are_idempotent_and_need_verified_full_shapes(tmp_path):
    root = write_repo(tmp_path)
    store = AR.Store(root)
    eid = evaluate(store, ["dup"])
    base = shapes_for(store.results(eid))
    body = {"type": "widget_delete", "op_id": "op-1", "verified": True, "job_id": 2, "shapes": [base[0]]}
    AR.add_event(store, eid, body)
    again = AR.add_event(store, eid, body)                                    # log retried after a lost response
    assert again["duplicate"] is True
    assert AR.work_log(store, eid)["widget_actions"]["widget_delete"] == 1
    bad = [
        {**body, "op_id": "op-2", "shapes": [{"id": base[0]["id"]}]},       # id-only: what CVAT rejects
        {**body, "op_id": "op-3", "verified": False},                         # not confirmed by re-read
        {k: v for k, v in body.items() if k != "op_id"},
        {"type": "widget_undo_delete", "op_id": "op-4", "verified": True, "shapes": [base[0]], "restored": [5, 5][:1] * 2},
        {"type": "widget_undo_delete", "op_id": "op-5", "verified": True, "shapes": [base[0], base[1]], "restored": [7, 7]},
    ]
    for b in bad:
        with pytest.raises(AR.ReviewError) as exc:
            AR.add_event(store, eid, b)
        assert exc.value.status == 422, b
    with pytest.raises(AR.ReviewError) as exc:
        AR.add_event(store, eid, {**body, "type": "widget_undo_delete", "restored": [9]})
    assert exc.value.status == 409


def test_local_mark_only_for_predictions_without_cvat_shape(tmp_path):
    root = write_repo(tmp_path)
    store = AR.Store(root)
    eid = evaluate(store, ["dup"])
    base = shapes_for(store.results(eid))
    _sync(store, eid, [base[0], base[2]], "baseline")                       # x:1 has no CVAT shape
    with pytest.raises(AR.ReviewError) as exc:
        AR.set_review(store, eid, {"image_id": "dup", "box_decisions": {"x:0": "marked_delete"}})
    assert exc.value.code == "ACE_BOX_ON_CVAT"
    AR.set_review(store, eid, {"image_id": "dup", "box_decisions": {"x:1": "marked_delete"}})
    det = {b["box_id"]: b for b in AR.image_detail(store, eid, "dup")["boxes"]}
    assert det["x:1"]["decision"] == "marked_delete" and det["x:1"]["cvat"]["state"] == "unmapped"
    assert AR.queue(store, eid, {})["rows"][0]["n_boxes_removed"] == 1


def test_review_needs_explicit_confirmation(tmp_path):
    root = write_repo(tmp_path)
    store = AR.Store(root)
    eid = evaluate(store, ["dup", "conflict"])
    AR.set_review(store, eid, {"cursor": {"image_id": "dup", "box_id": "x:1"}})
    assert AR.queue(store, eid, {})["totals"]["review"]["reviewed"] == 0
    with pytest.raises(AR.ReviewError) as exc:
        AR.set_review(store, eid, {"image_id": "dup", "status": "reviewed"})
    assert exc.value.code == "ACE_CONFIRM_REQUIRED"
    AR.set_review(store, eid, {"image_id": "dup", "status": "reviewed", "confirmed_by_user": True,
                               "box_decisions": {"x:0": "keep"}})
    q = AR.queue(store, eid, {"review": "reviewed"})
    assert [r["image_id"] for r in q["rows"]] == ["dup"]
    assert q["cursor"] == {"image_id": "dup", "box_id": "x:1"}
    assert AR.queue(store, eid, {})["next_image"]["image_id"] == "conflict"
    assert AR.image_detail(store, eid, "dup")["boxes"][0]["decision"] == "keep"
    with pytest.raises(AR.ReviewError):
        AR.add_event(store, eid, {"type": "review_time", "active_seconds": -1})


def test_hint_text_and_evidence(tmp_path):
    root = write_repo(tmp_path)
    store = AR.Store(root)
    eid = evaluate(store, ["conflict", "dup"])
    c = AR.image_detail(store, eid, "conflict")
    hint = next(h for b in c["boxes"] for h in b["hints"] if h["type"] == "class_conflict")
    assert hint["label"] == "Nghi xung đột lớp" and hint["evidence"]["partners"]
    assert "không phải kết luận" in hint["note"]
    d = AR.image_detail(store, eid, "dup")
    lo = next(b for b in d["boxes"] if b["box_id"] == "x:1")
    dup = next(h for h in lo["hints"] if h["type"] == "suspected_duplicate")
    assert dup["evidence"]["partners"][0]["box_id"] == "x:0"
    fp = next(b for b in d["boxes"] if b["box_id"] == "x:2")
    assert fp["priority"]["level"] == "check_first" and "t_fp" in fp["priority"]["source"]
    assert 0 <= fp["score_100"] <= 100 and isinstance(fp["score_100"], int)
    assert "IoU ≥ 0,5" in d["tp_event"]
    assert d["route"]["decision"] == "review" and "không phải phân công" in d["route"]["note"]


def test_label_report_filters_and_gt_scope(tmp_path):
    root = write_repo(tmp_path)
    store = AR.Store(root)
    eid = evaluate(store, ["dup", "dup2", "conflict", "empty"])
    rep = AR.label_report(store, eid)
    car = next(c for c in rep["classes"] if c["class_name"] == "car")
    assert car["n_boxes"] == 3 and car["low_evidence"] and car["denominator"]
    assert set(car["risk_kinds"]) == {"spurious", "class_confusion", "geometry"}
    assert rep["missed"]["images_no_detection"] == 1 and "recall" in rep["missed"]["note"]
    assert rep["gt_reports"][0]["scope"] == "Calib" and rep["gt_reports"][0]["classes"]["car"]["spurious"]["n"] == 3
    q = AR.queue(store, eid, {"class": "truck"})
    assert {r["image_id"] for r in q["rows"]} == {"dup2", "conflict"}
    q = AR.queue(store, eid, {"hint": "suspected_missed"})
    assert [r["image_id"] for r in q["rows"]] == ["empty"]


def test_paging(tmp_path):
    many = [rec(f"im{i:02d}", [box(f"im{i:02d}:0", "car", (1, 1, 30, 30), 0.1 + i / 40)]) for i in range(30)]
    root = write_repo(tmp_path, s1=many)
    store = AR.Store(root)
    eid = evaluate(store, [r["image_id"] for r in many])
    p1 = AR.queue(store, eid, {"page": 1, "page_size": 12})
    p3 = AR.queue(store, eid, {"page": 3, "page_size": 12})
    assert len(p1["rows"]) == 12 and len(p3["rows"]) == 6 and p1["n_filtered"] == 30
    eff = [r["effort_score"] for r in AR.queue(store, eid, {"sort": "effort", "page_size": 50})["rows"]]
    assert eff == sorted(eff, reverse=True)


def test_export_formats(tmp_path):
    root = write_repo(tmp_path)
    store = AR.Store(root)
    eid = evaluate(store, ["dup", "empty"])
    name, media, text = AR.export(store, eid, "pre", "csv")
    lines = text.strip().splitlines()
    assert lines[0].split(",")[:3] == ["eval_id", "image_id", "frame"] and len(lines) == 1 + 3 + 1
    assert AR.export(store, eid, "pre", "jsonl")[2].count("\n") == 2
    assert "Nguồn" in AR.export(store, eid, "report", "md")[2]
    assert AR.export(store, eid, "post", "jsonl")[2].count("\n") == 2
    with pytest.raises(AR.ReviewError):
        AR.export(store, eid, "pre", "xlsx")


def test_import_keeps_ace_contract_and_refuses_s2(tmp_path):
    root = write_repo(tmp_path)
    store = AR.Store(root)
    eid = evaluate(store, ["dup", "conflict"])
    rows = [r["score"] for r in store.results(eid)]
    text = "".join(json.dumps(r) + "\n" for r in rows)
    st = store.import_scores({"scores_jsonl": text, "profile": "p", "file_name": "scores.jsonl",
                              "frames": [{"frame": 4, "name": "dup.jpg"}]})
    assert st["state"] == "imported" and st["provenance"]["source"] == "imported_file"
    assert AR.image_detail(store, st["eval_id"], "dup")["frame"] == 4
    s2 = json.dumps({"schema_version": "m31.pal.assessment.v1", "image_id": "a"})
    with pytest.raises(AR.ReviewError) as exc:
        store.import_scores({"scores_jsonl": s2})
    assert "S2" in exc.value.message
    other = dict(rows[1], ace=dict(rows[1]["ace"], policy_id="zzz"))
    with pytest.raises(AR.ReviewError):
        store.import_scores({"scores_jsonl": json.dumps(rows[0]) + "\n" + json.dumps(other)})


def test_detector_output_is_never_scored_even_with_client_counts(tmp_path):
    root = write_repo(tmp_path)
    rt = AR.runtime_for(root, "p")
    body = {"boxes": [{"box_id": "p:0", "class_name": "car", "conf": 0.9, "xyxy": [1, 1, 9, 9], "pre_nms_count": None}]}
    out = AR.score_detector_output(rt, body, "ff" * 32)
    assert out["status"] == "unavailable" and out["label"] == "Chưa có điểm" and not out["boxes"]
    assert {r["code"] for r in out["reasons"]} == {"CHECKPOINT_MISMATCH", "PAL_PRE_NMS_COUNT_MISSING"}
    # A count sent by the client has no provenance (method/config/checkpoint): never scored, even on the right
    # checkpoint. Scoring a new image goes through /m31/ace/live/score (server-side validated extractor).
    body["boxes"][0]["pre_nms_count"] = 4
    out = AR.score_detector_output(rt, body, CKPT)
    assert out["status"] == "unavailable" and [r["code"] for r in out["reasons"]] == ["PRE_NMS_COUNT_UNTRUSTED"]
    assert out["live_endpoint"] == "/m31/ace/live/score" and "score" not in out


def test_http_routes_round_trip(tmp_path, monkeypatch):
    root = write_repo(tmp_path)
    from autocvat.api.routes import ace_review as routes
    runtime = types.SimpleNamespace(ROOT=str(root), app=FastAPI(), HTTPException=HTTPException, Request=Request,
                                    Response=Response, run_in_threadpool=run_in_threadpool,
                                    resolve_weights=lambda name, allow_fallback=False: ("w.pt", CKPT, False))
    routes.bind(runtime)
    client = TestClient(runtime.app)
    assert client.get("/m31/ace/profiles").json()["profiles"][0]["ready"]
    r = client.post("/m31/ace/evaluations", json={"profile": "p", "frames": frames("dup", "empty"),
                                                  "cvat": {"job_id": 2, "task_id": 1, "annotation_version": 1}})
    assert r.status_code == 200, r.text
    eid = r.json()["eval_id"]
    for _ in range(100):
        if client.get(f"/m31/ace/evaluations/{eid}").json()["state"] == "done":
            break
        time.sleep(0.05)
    q = client.get(f"/m31/ace/evaluations/{eid}/queue", params={"page_size": 5}).json()
    assert q["totals"]["images_processed"] == 2
    assert client.get(f"/m31/ace/evaluations/{eid}/images/dup").json()["boxes"][0]["short_id"] == 1
    bad = client.post(f"/m31/ace/evaluations/{eid}/review", json={"image_id": "dup", "status": "reviewed"})
    assert bad.status_code == 422 and bad.json()["detail"]["error_code"] == "ACE_CONFIRM_REQUIRED"
    assert client.post("/m31/ace/evaluations", json={"profile": "p", "gt_boxes": []}).status_code == 400
    assert client.get("/m31/ace/evaluations/nope!!/queue").status_code == 422
    exp = client.get(f"/m31/ace/evaluations/{eid}/export", params={"part": "pre", "format": "csv"})
    assert exp.status_code == 200 and "attachment" in exp.headers["content-disposition"]
    det = client.post("/m31/ace/score-detector", json={"profile": "p", "model_name": "w.pt",
                                                       "boxes": [{"box_id": "a", "class_name": "car", "conf": 0.5,
                                                                  "xyxy": [1, 1, 5, 5]}]}).json()
    assert det["status"] == "unavailable" and det["reasons"][0]["code"] == "PAL_PRE_NMS_COUNT_MISSING"
