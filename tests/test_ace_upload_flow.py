"""Upload -> score -> route -> draft -> confirm -> CVAT flow (ace_pipeline, ace_dataset, cvat_apply).
Uses the local profile runtime when its artifacts exist; the detector and CVAT are fakes (never a real CVAT)."""
import copy
import io
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HAVE_RT = (ROOT / "runs/pal_v223_archive/round5/p1/predictions.jsonl").is_file() and (ROOT / "runs/ace_ops/ops_policy.json").is_file()
needs_rt = pytest.mark.skipif(not HAVE_RT, reason="local profile artifacts not present")
PROFILE = "bdd10_round5"


# ---------------------------------------------------------------- fakes
class _T:
    def __init__(self, v): self.v = v
    def cpu(self): return self
    def tolist(self): return self.v


class _Boxes:
    def __init__(self, rows):
        self.xyxy = _T([r[0] for r in rows]); self.cls = _T([r[1] for r in rows]); self.conf = _T([r[2] for r in rows])


class FakeDetector:
    """rows: [(xyxy, class_id, conf)] for the final pass; the relaxed pass returns the same boxes duplicated."""
    def __init__(self, rows, fail=False):
        self.rows, self.fail = rows, fail

    def predict(self, source, **cfg):
        if self.fail:
            raise RuntimeError("CUDA out of memory (fake)")
        final = cfg["max_det"] == 300   # LP.FINAL_MAX_DET: standard pass; otherwise the relaxed top-k pass
        return [type("R", (), {"boxes": _Boxes(self.rows if final else self.rows + self.rows)})()]


def loader_for(det):
    return lambda path, sha, mapping: det


def png(w=200, h=100):
    from PIL import Image
    b = io.BytesIO(); Image.new("RGB", (w, h), (90, 90, 90)).save(b, "PNG"); return b.getvalue()


@pytest.fixture
def rt():
    from autocvat.services import ace_review as AR
    from autocvat.services import ops_route_service as OPS
    r = AR.runtime_for(ROOT, PROFILE)
    AR.live_info(r); OPS.ops_policy(r)
    saved = (r._live, r._ops, r.profile)
    r.profile = {**r.profile, 'prelabel_pipeline':'pal5_clc'}  # these are the unchanged legacy pipeline cases
    yield r
    r._live, r._ops, r.profile = saved


@pytest.fixture
def store(tmp_path, monkeypatch):
    from autocvat.services import ace_dataset as DS, ops_route_service as OPS
    from autocvat.services import annotation_review as ANN
    from autocvat.services import annotation_clc as CLC
    # Compatibility cases exercise unavailable assessment, without a real model.
    # Enabled reference assessment is covered in test_annotation_review.py.
    monkeypatch.setattr(ANN, "process", lambda *a, **k: None)
    monkeypatch.setattr(CLC, "process", lambda *a, **k: None)  # never run a real detector in compatibility tests
    monkeypatch.setattr(DS, "STORE", tmp_path / "ds")
    monkeypatch.setattr(OPS, "STORE", tmp_path / "ops")
    return tmp_path


def car_id(rt):
    m = rt.manifest["extensions"]["p1"]["detector_class_mapping"]
    return int(next(k for k, v in m.items() if v == "car"))


def decode(data):
    import cv2, numpy as np
    return cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)


# ---------------------------------------------------------------- pipeline stages
@needs_rt
def test_detector_blocked_is_not_zero_detection(rt, monkeypatch):
    from autocvat.services import ace_pipeline as P
    monkeypatch.setattr(P, "detector_status", lambda r: P._comp("missing", "Chưa có file weights", "Chép checkpoint"))
    data = png()
    r = P.prelabel_and_route(rt, data, decode(data), "img1", loader=loader_for(FakeDetector([])))
    assert r["outcome"] == "PRELABEL_NOT_RUN"
    assert r["stages"]["prelabel"]["status"] == "not_run" and r["stages"]["prelabel"]["message"].startswith("Chưa tạo pre-label:")
    assert r["stages"]["scoring"]["status"] == "not_run" and r["decision"]["route"] is None and r["decision"]["auto_blocked"]


@needs_rt
def test_extractor_unvalidated_keeps_prediction_but_never_scored(rt):
    from autocvat.services import ace_pipeline as P
    from m31_core.ace import ops_route as OR
    rt._live = {**rt._live, "status": "unavailable", "variant": None,
                "reasons": [{"code": "LIVE_EXTRACTOR_NOT_VALIDATED", "message": "Chưa có báo cáo đối chiếu"}]}
    det = FakeDetector([([10, 10, 60, 50], car_id(rt), 0.9), ([100, 20, 150, 80], car_id(rt), 0.5)])
    data = png()
    r = P.prelabel_and_route(rt, data, decode(data), "img2", loader=loader_for(det))
    assert r["outcome"] == "PREDICTION_UNSCORED"
    assert r["stages"]["prelabel"]["status"] == "ok" and r["stages"]["scoring"]["status"] == "blocked"
    assert len(r["prediction"]) == 2 and all(b["pre_nms_count"] is None for b in r["prediction"]), "no count is invented"
    assert len(r["decision"]["boxes"]) == 2 and all(b["p_tp"] is None for b in r["decision"]["boxes"])
    assert r["decision"]["allowed_routes"] == {"Full": False, "Hybrid": False, "Manual": True}
    assert OR.draft_for(r["decision"], "Manual") == []
    with pytest.raises(OR.OpsPolicyError):
        OR.draft_for(r["decision"], "Hybrid", [r["decision"]["boxes"][0]["box_id"]])


@needs_rt
def test_real_zero_detection_is_distinct(rt):
    from autocvat.services import ace_pipeline as P
    data = png()
    r = P.prelabel_and_route(rt, data, decode(data), "img3", loader=loader_for(FakeDetector([])))
    assert r["stages"]["prelabel"]["status"] == "no_detection" and "chạy thật" in r["stages"]["prelabel"]["message"]
    assert r["outcome"] in ("NO_DETECTION", "EMPTY_UNSCORED") and r["outcome"] != "PRELABEL_NOT_RUN"


@needs_rt
def test_detector_crash_is_technical_error(rt):
    from autocvat.services import ace_pipeline as P
    data = png()
    r = P.prelabel_and_route(rt, data, decode(data), "img4", loader=loader_for(FakeDetector([], fail=True)))
    assert r["outcome"] == "TECHNICAL_ERROR" and "CUDA" in r["stages"]["prelabel"]["message"]


@needs_rt
def test_scored_path_when_extractor_validated(rt):
    from autocvat.services import ace_pipeline as P
    if rt._live["status"] != "available":
        pytest.skip("extractor report not present on this machine")
    det = FakeDetector([([10, 10, 60, 50], car_id(rt), 0.9)])
    data = png()
    r = P.prelabel_and_route(rt, data, decode(data), "img5", loader=loader_for(det))
    assert r["outcome"] == "SCORED" and r["stages"]["scoring"]["status"] == "ok"
    assert r["prediction"][0]["pre_nms_count"] == 2, "count comes from the relaxed pass assignment"
    assert r["decision"]["boxes"][0]["p_tp"] is not None


@needs_rt
def test_class_mapping_error_reported(rt):
    from autocvat.services import ace_pipeline as P
    det = FakeDetector([([10, 10, 60, 50], 999, 0.9)])
    data = png()
    r = P.prelabel_and_route(rt, data, decode(data), "img6", loader=loader_for(det))
    assert r["outcome"] == "TECHNICAL_ERROR" and "LIVE_CLASS_MAPPING" in r["stages"]["prelabel"]["message"]


@needs_rt
def test_preflight_components_independent(rt, monkeypatch, tmp_path):
    from autocvat.services import ace_pipeline as P, ace_review as AR
    pf = P.preflight(ROOT, PROFILE)
    assert set(pf["components"]) == {"detector", "extractor", "scorer", "correction", "ops_policy", "annotation_review",'annotation_review_reference','prelabel_generator','annotation_evaluator'}
    assert all("status" in c and "message" in c for c in pf["components"].values())
    # missing ops policy + missing extractor report -> each named, capability derived, no blanket ready
    rt._ops = {"status": "unavailable", "policy": None, "errors": ["Thiếu file ops policy runs/ace_ops/ops_policy.json"]}
    rt._live = {**rt._live, "status": "unavailable", "reasons": [{"code": "LIVE_EXTRACTOR_NOT_VALIDATED", "message": "Chưa có báo cáo"}]}
    monkeypatch.setattr(AR, "runtime_for", lambda root, name: rt)
    pf = P.preflight(ROOT, PROFILE)
    assert pf["components"]["ops_policy"]["status"] == "missing" and "tools\\ace_ops_policy.py" in pf["components"]["ops_policy"]["fix"]
    assert pf["components"]["extractor"]["status"] == "missing" and "prenms_validate.py" in pf["components"]["extractor"]["fix"]
    assert pf["capabilities"] == {"prelabel": pf["components"]["detector"]["status"] == "ok", "score": False,
                                  "route_full_hybrid": False,
                                  "score_uploaded_annotation": pf["components"]["annotation_review"]["status"] == "ok",
                                  'score_uploaded_annotation_reference':pf['components']['annotation_review_reference']['status']=='ok',
                                  'score_uploaded_annotation_audit':pf['components']['annotation_evaluator']['status']=='ok'}


def test_preflight_profile_missing():
    from autocvat.services import ace_pipeline as P
    pf = P.preflight(ROOT, "no_such_profile")
    assert pf["components"]["scorer"]["status"] == "unavailable" and not any(pf["capabilities"].values())


@needs_rt
def test_weights_hash_mismatch(rt, monkeypatch, tmp_path):
    from autocvat.services import ace_pipeline as P
    fake = tmp_path / "w.pt"; fake.write_bytes(b"not the checkpoint")
    rt.profile = {**rt.profile, "live_detector": {**(rt.profile.get("live_detector") or {}), "weights": str(fake)}}
    try:
        st = P.detector_status(rt)
        assert st["status"] == "mismatch" and "không phải checkpoint" in st["message"]
    finally:
        from autocvat.services import ace_review as AR
        AR._RUNTIMES.clear()


# ---------------------------------------------------------------- standalone dataset
def coco(images, anns, cats=({"id": 1, "name": "car"}, {"id": 2, "name": "truck"}, {"id": 7, "name": "unicorn"})):
    return json.dumps({"images": images, "annotations": anns, "categories": list(cats)}).encode()


@pytest.fixture
def ds(store):
    from autocvat.services import ace_dataset as DS
    files = [("a.png", png(200, 100)), ("b.png", png(300, 150)),
             ("ann.json", coco([{"id": 1, "file_name": "a.png"}, {"id": 2, "file_name": "b.png"}, {"id": 3, "file_name": "zz.png"}],
                               [{"id": 1, "image_id": 1, "category_id": 1, "bbox": [10.5, 20.25, 30, 40]},
                                {"id": 2, "image_id": 1, "category_id": 7, "bbox": [50, 10, 20, 20]},
                                {"id": 3, "image_id": 2, "category_id": 2, "bbox": [290, 10, 30, 30]},
                                {"id": 4, "image_id": 2, "category_id": 1, "bbox": [5, 5, -3, 10]}]))]
    out = DS.create_dataset(ROOT, PROFILE, files, "t")
    return out["dataset"]["dataset_id"], out


@needs_rt
def test_upload_keeps_user_boxes_exactly(ds, store):
    from autocvat.services import ace_dataset as DS
    ds_id, out = ds
    v = out["dataset"]["validation"]
    assert v["format"] == "coco_json" and v["n_images"] == 2 and v["n_boxes"] == 4
    assert v["n_invalid_geometry"] == 2 and v["n_unsupported_class"] == 1 and v["n_missing_confidence"] == 4
    assert v["unmatched_annotation_entries"] == ["zz.png"]
    item = DS.get_item(ROOT, ds_id, "a")
    b0 = item["annotation_original"]["boxes"][0]
    assert b0["xyxy"] == [10.5, 20.25, 40.5, 60.25] and b0["confidence"] is None, "no clipping, no default 0.55"
    assert item["annotation_original"]["boxes"][1]["class_name"] is None
    # original file is immutable: tampering is detected
    p = Path(store) / "ds" / ds_id / "annotations_original.json"
    raw = p.read_text(encoding="utf-8"); p.write_text(raw.replace("10.5", "11.5"), encoding="utf-8")
    with pytest.raises(Exception) as e:
        DS.get_item(ROOT, ds_id, "a")
    assert getattr(e.value, "code", "") == "DS_ORIGINAL_CHANGED"
    p.write_text(raw, encoding="utf-8")


@needs_rt
def test_unscored_annotation_has_no_recommendation_and_is_not_faked(ds):
    from autocvat.services import ace_dataset as DS
    ds_id, _ = ds
    r = DS.process_item(ROOT, ds_id, "a", "annotation")
    dec = r["decision"]
    assert r["outcome"] == "ANNOTATION_UNSCORED" and r["stages"]["scoring"]["status"] == "unsupported"
    assert all(b["p_tp"] is None for b in dec["boxes"]) and r["score"] is None
    # no score -> no automatic verdict (not "Manual = bad image"); nothing is sent until the user chooses
    assert dec["route"] is None and dec["recommendation"]["status"] == "none"
    assert r["draft"]["route"] is None and r["draft"]["n_sent"] == 0
    # CLC default: missing feature provenance cannot be overridden into Full/Hybrid.
    ok_id = dec["boxes"][0]["box_id"]; bad_id = dec["boxes"][1]["box_id"]   # bad: unsupported class
    assert dec["allowed_routes"] == {"Full": False, "Hybrid": False, "Manual": True}
    with pytest.raises(Exception) as e:
        DS.save_draft(ROOT, ds_id, "a", {"source": "annotation", "result_id": r["result_id"], "route": "Hybrid", "selected_box_ids": [ok_id]})
    assert getattr(e.value, "code", "") == "DS_ROUTE_REJECTED"
    with pytest.raises(Exception) as e:
        DS.save_draft(ROOT, ds_id, "a", {"source": "annotation", "result_id": r["result_id"], "route": "Hybrid",
                                          "selected_box_ids": [bad_id], "override_reason": "x"})
    assert getattr(e.value, "code", "") == "DS_ROUTE_REJECTED"
    with pytest.raises(Exception):
        DS.save_draft(ROOT, ds_id, "a", {"source": "annotation", "result_id": r["result_id"], "route": "Hybrid",
                                          "selected_box_ids": [ok_id], "override_reason": "Không được bỏ qua guard CLC"})
    dr = DS.save_draft(ROOT, ds_id, "a", {"source": "annotation", "result_id": r["result_id"], "route": "Manual"})
    assert dr["n_sent"] == 0 and dr["override"] is False
    s = DS.summary(ROOT, ds_id)
    assert s["counts"]["annotation"]["no_recommendation"] == 1 and s["counts"]["annotation"]["Manual"] == 0


def test_unscored_detector_prediction_never_sendable():
    from m31_core.ace import ops_route as OR
    pol = {"policy_id": "x", "validated": False, "box": {"keep_min_p_tp": .8, "drop_max_p_tp": .45},
           "full": {"min_keep_fraction": .8, "max_total_edit_units": 9, "max_add_boxes": 5}, "manual": {"min_edit_to_redraw_ratio": 1}}
    d = OR.decide(image_id="i", score_status="unavailable", score_row=None, ace={"boxes": [{"box_id": "b", "class_name": "car", "xyxy": [1, 1, 9, 9]}]},
                  correction=None, policy=pol, classes=["car"])
    assert d["route"] is None and d["allowed_routes"] == {"Full": False, "Hybrid": False, "Manual": True}


@needs_rt
def test_record_from_other_checkpoint_not_scored(store, rt):
    from autocvat.services import ace_dataset as DS
    img = png()
    rec = {"schema_version": "m31.pal.prediction.v1", "run_id": "live:x", "image_id": "c", "weights_sha256": "0" * 64,
           "image_sha256": "1" * 64, "boxes": [{"box_id": "c:live:0000", "class_name": "car", "xyxy": [1, 1, 20, 20], "conf": 0.9, "pre_nms_count": 3}]}
    out = DS.create_dataset(ROOT, PROFILE, [("c.png", img), ("p.jsonl", (json.dumps(rec) + "\n").encode())], "")
    r = DS.process_item(ROOT, out["dataset"]["dataset_id"], "c", "annotation")
    assert r["outcome"] == "ANNOTATION_UNSCORED"
    assert any("checkpoint" in w for w in r["stages"]["scoring"]["reasons"]) and any("image_sha256" in w for w in r["stages"]["scoring"]["reasons"])


@needs_rt
def test_detector_source_draft_edit_and_isolation(ds, rt, monkeypatch):
    from autocvat.services import ace_dataset as DS, ace_review as AR
    if rt._live["status"] != "available":
        pytest.skip("extractor report not present")
    ds_id, _ = ds
    cid = car_id(rt)
    det = FakeDetector([([10, 10, 60, 50], cid, 0.9), ([100, 20, 150, 80], cid, 0.6)])
    monkeypatch.setattr(DS.PIPE.LP, "load_detector", lambda *a: det)
    ra = DS.process_item(ROOT, ds_id, "a", "detector")
    det.rows = [([5, 5, 30, 30], cid, 0.8)]
    rb = DS.process_item(ROOT, ds_id, "b", "detector")
    assert [b["xyxy"] for b in rb["prediction"]] == [[5, 5, 30, 30]], "images do not mix"
    assert len(ra["prediction"]) == 2
    dec = ra["decision"]
    if not dec["draft"]["Full"]:
        pytest.skip("no sendable box")
    bid = dec["draft"]["Full"][0]
    dr = DS.save_draft(ROOT, ds_id, "a", {"source": "detector", "result_id": ra["result_id"], "route": "Full",
                                          "override_reason": "kiểm tra", "edits": {bid: {"class_name": "truck", "xyxy": [11, 11, 59, 49]}}})
    sent = {b["box_id"]: b for b in dr["sent_boxes"]}
    assert sent[bid]["class_name"] == "truck" and sent[bid]["edited"] and sent[bid]["score_valid"] is False
    assert sent[bid]["score_before_edit"] == next(b["p_tp"] for b in dec["boxes"] if b["box_id"] == bid)
    with pytest.raises(Exception):
        DS.save_draft(ROOT, ds_id, "a", {"source": "detector", "result_id": ra["result_id"], "route": "Full", "override_reason": "x",
                                         "edits": {bid: {"xyxy": [50, 50, 40, 60]}}})
    # reprocessing invalidates the old draft
    det.rows = [([10, 10, 60, 50], cid, 0.9)]
    ra2 = DS.process_item(ROOT, ds_id, "a", "detector")
    assert ra2["draft"].get("stale_draft") and ra2["draft"]["saved"] is False
    s = DS.summary(ROOT, ds_id)
    assert s["counts"]["detector"]["processed"] == 2 and s["counts"]["annotation"]["processed"] == 0


def test_bad_dataset_ids_rejected(store):
    from autocvat.services import ace_dataset as DS
    for bad in ("../x", "ds_1", ""):
        with pytest.raises(Exception):
            DS.ds_dir(ROOT, bad)


# ---------------------------------------------------------------- CVAT (fake server only)
class Resp:
    def __init__(self, code, data=None):
        self.status_code = code; self._d = data; self.text = "" if data is None else json.dumps(data)
    def json(self): return self._d


class FakeCVAT:
    def __init__(self, frames=("a.png", "b.png"), *, lose_after_write=False, reject=None):
        self.frames = list(frames)
        self.labels = [{"id": 4, "name": "car", "attributes": [], "type": "rectangle"},
                       {"id": 6, "name": "truck", "attributes": [], "type": "rectangle"}]
        self.ann = {"version": 3, "shapes": [{"id": 1, "type": "rectangle", "frame": 1, "label_id": 4, "points": [0, 0, 5, 5],
                                              "attributes": [], "occluded": False, "z_order": 0, "rotation": 0, "outside": False,
                                              "source": "manual", "group": 0}], "tracks": [], "tags": []}
        self.writes, self.next_id = [], 100
        self.lose, self.reject, self.tasks = lose_after_write, reject, {}

    def request(self, method, url, headers=None, timeout=None, params=None, json=None, files=None, data=None):
        assert headers["Authorization"] == "Token secret"
        path = url.split("://", 1)[1].split("/", 1)[1]
        path = "/" + path
        if method == 'GET' and path == '/api/users/self':
            return Resp(200,{'id':1,'username':'test-user'})
        if method == "GET" and re.fullmatch(r"/api/jobs/\d+", path):
            return Resp(200, {"id": 7, "task_id": 3, "start_frame": 0, "stage": "annotation", "state": "new"})
        if method == "GET" and path.endswith("/data/meta"):
            return Resp(200, {"frames": [{"name": "dir/" + f} for f in self.frames], "deleted_frames": []})
        if method == "GET" and path == "/api/labels":
            return Resp(200, {"results": self.labels, "next": None})
        if method == "GET" and path == "/api/jobs":
            return Resp(200, {"results": [{"id": 70}], "next": None})
        if method == "GET" and "/annotations" in path:
            return Resp(200, copy.deepcopy(self.ann))
        if method == "GET" and path.endswith("/status"):
            return Resp(200, {"state": "Finished"})
        if method == "POST" and path == "/api/tasks":
            self.writes.append(("task", json)); self.tasks[30] = json
            return Resp(201, {"id": 30})
        if method == "POST" and path.endswith("/data"):
            self.writes.append(("data", [f[1][0] for f in files])); self.frames = [f[1][0] for f in files]
            self.ann["shapes"] = []
            return Resp(202, {})
        if method == "PATCH" and "/annotations" in path:
            self.writes.append((path, json))
            if self.reject:
                return Resp(self.reject, {"detail": "nope"})
            if "action=create" in path:
                for s in json["shapes"]:
                    self.ann["shapes"].append({**s, "id": self.next_id}); self.next_id += 1
            else:
                ids = {s["id"] for s in json["shapes"]}
                self.ann["shapes"] = [s for s in self.ann["shapes"] if s["id"] not in ids]
            self.ann["version"] += 1
            if self.lose:
                raise TimeoutError("read timed out")
            return Resp(200, {})
        raise AssertionError(f"unexpected {method} {path}")


@pytest.fixture
def routed(ds, rt, monkeypatch):
    """Image a: detector draft with 2 sendable boxes (Full); image b: Manual."""
    from autocvat.services import ace_dataset as DS
    if rt._live["status"] != "available":
        pytest.skip("extractor report not present")
    ds_id, _ = ds
    cid = car_id(rt)
    det = FakeDetector([([10, 10, 60, 50], cid, 0.9), ([100, 20, 150, 80], cid, 0.9)])
    monkeypatch.setattr(DS.PIPE.LP, "load_detector", lambda *a: det)
    ra = DS.process_item(ROOT, ds_id, "a", "detector")
    rb = DS.process_item(ROOT, ds_id, "b", "detector")
    DS.save_draft(ROOT, ds_id, "a", {"source": "detector", "result_id": ra["result_id"], "route": "Full", "override_reason": "demo"})
    DS.save_draft(ROOT, ds_id, "b", {"source": "detector", "result_id": rb["result_id"], "route": "Manual",
                                     "override_reason": "vẽ tay" if rb["decision"]["route"] != "Manual" else None})
    return ds_id, ra


def client(fake):
    from autocvat.services import cvat_apply as CA
    return CA.Client("http://cvat.local:8080", "secret", http=fake)


@needs_rt
def test_cvat_existing_job_plan_apply_verify_undo(routed):
    from autocvat.services import cvat_apply as CA
    ds_id, ra = routed
    fake = FakeCVAT()
    p = CA.plan(ROOT, ds_id, {"source": "detector", "target": {"mode": "existing_job", "job_id": 7}}, client(fake))
    assert fake.writes == [], "plan never writes"
    assert p["ready"] and p["counts"]["boxes_to_send"] == 2 and p["counts"]["images_manual"] == 1
    assert {i["file_name"]: i["frame"] for i in p["items"]} == {"a.png": 0, "b.png": 1}
    with pytest.raises(Exception):
        CA.apply(ROOT, ds_id, {"plan_id": p["plan_id"]}, client(fake))   # no confirm
    j = CA.apply(ROOT, ds_id, {"plan_id": p["plan_id"], "confirm": True}, client(fake))
    assert j["phase"] == "verified" and len(j["box_to_shape"]) == 2
    created = [s for s in fake.ann["shapes"] if s["id"] >= 100]
    assert len(created) == 2 and all(s["frame"] == 0 and s["label_id"] == 4 for s in created)
    assert any(s["id"] == 1 for s in fake.ann["shapes"]), "existing annotation kept"
    with pytest.raises(Exception) as e:
        CA.apply(ROOT, ds_id, {"plan_id": p["plan_id"], "confirm": True}, client(fake))
    assert getattr(e.value, "code", "") == "CVAT_ALREADY_APPLIED"
    u = CA.undo(ROOT, ds_id, p["plan_id"], client(fake))
    assert u["phase"] == "undone" and [s["id"] for s in fake.ann["shapes"]] == [1]


@needs_rt
def test_cvat_stale_duplicate_missing_label_and_frame(routed):
    from autocvat.services import cvat_apply as CA
    ds_id, ra = routed
    fake = FakeCVAT()
    p = CA.plan(ROOT, ds_id, {"source": "detector", "target": {"mode": "existing_job", "job_id": 7}}, client(fake))
    fake.ann["shapes"].append({"id": 2, "type": "rectangle", "frame": 1, "label_id": 4, "points": [1, 1, 3, 3], "attributes": []})
    j = CA.apply(ROOT, ds_id, {"plan_id": p["plan_id"], "confirm": True}, client(fake))
    assert j["phase"] == "failed" and "thay đổi" in j["message"] and not any(w[0].startswith("/api") for w in fake.writes)
    # duplicate with an existing box blocks the plan
    fake2 = FakeCVAT(); fake2.ann["shapes"].append({"id": 9, "type": "rectangle", "frame": 0, "label_id": 4, "points": [10, 10, 60, 50]})
    p2 = CA.plan(ROOT, ds_id, {"source": "detector", "target": {"mode": "existing_job", "job_id": 7}}, client(fake2))
    assert not p2["ready"] and any("Trùng" in x for it in p2["items"] for x in it["problems"])
    fake3 = FakeCVAT(); fake3.labels = [{"id": 6, "name": "truck", "attributes": []}]
    assert not CA.plan(ROOT, ds_id, {"source": "detector", "target": {"mode": "existing_job", "job_id": 7}}, client(fake3))["ready"]
    fake4 = FakeCVAT(frames=("other.png", "b.png"))
    p4 = CA.plan(ROOT, ds_id, {"source": "detector", "target": {"mode": "existing_job", "job_id": 7}}, client(fake4))
    assert not p4["ready"] and any("Không tìm thấy ảnh" in x for it in p4["items"] for x in it["problems"])


@needs_rt
def test_cvat_lost_response_never_resends(routed):
    from autocvat.services import cvat_apply as CA
    ds_id, _ = routed
    fake = FakeCVAT(lose_after_write=True)
    p = CA.plan(ROOT, ds_id, {"source": "detector", "target": {"mode": "existing_job", "job_id": 7}}, client(fake))
    j = CA.apply(ROOT, ds_id, {"plan_id": p["plan_id"], "confirm": True}, client(fake))
    assert j["phase"] == "unknown"
    n = sum(1 for w in fake.writes if "action=create" in w[0])
    j = CA.reconcile(ROOT, ds_id, p["plan_id"], client(fake))
    assert j["phase"] == "verified" and sum(1 for w in fake.writes if "action=create" in w[0]) == n == 1


@needs_rt
def test_cvat_rejected(routed):
    from autocvat.services import cvat_apply as CA
    ds_id, _ = routed
    fake = FakeCVAT(reject=400)
    p = CA.plan(ROOT, ds_id, {"source": "detector", "target": {"mode": "existing_job", "job_id": 7}}, client(fake))
    j = CA.apply(ROOT, ds_id, {"plan_id": p["plan_id"], "confirm": True}, client(fake))
    assert j["phase"] == "failed" and [s["id"] for s in fake.ann["shapes"]] == [1]


@needs_rt
def test_cvat_new_task_flow(routed):
    from autocvat.services import cvat_apply as CA
    ds_id, _ = routed
    fake = FakeCVAT()
    p = CA.plan(ROOT, ds_id, {"source": "detector", "target": {"mode": "new_task", "task_name": "demo"}}, client(fake))
    assert p["ready"] and fake.writes == []
    j = CA.apply(ROOT, ds_id, {"plan_id": p["plan_id"], "confirm": True}, client(fake), sleep=lambda s: None)
    assert j["phase"] == "verified" and j["task_id"] == 30
    assert [w[0] for w in fake.writes][:2] == ["task", "data"] and sorted(fake.writes[1][1]) == ["a.png", "b.png"]
    assert len([s for s in fake.ann["shapes"]]) == 2 and all(s["frame"] == j["frames"]["a"] for s in fake.ann["shapes"])


def test_client_requires_url_and_token():
    from autocvat.services import cvat_apply as CA
    with pytest.raises(Exception):
        CA.Client("cvat.local", "x")
    with pytest.raises(Exception):
        CA.Client("http://cvat.local", "")


# ---------------------------------------------------------------- legacy bridge
def test_legacy_hybrid_filter_sends_only_keep():
    from m31_core.cvat_bridge import _filtered_boxes_for_item

    class It:
        prediction = {"boxes": [{"box_id": "k"}, {"box_id": "r"}, {"box_id": "d"}, {"box_id": "n"}]}
        audit = {"route": "Hybrid", "box_decisions": [{"box_id": "k", "action": "keep"}, {"box_id": "r", "action": "review"},
                                                       {"box_id": "d", "action": "drop_candidate"}]}
    assert [b["box_id"] for b in _filtered_boxes_for_item(It, hybrid_filter=True)] == ["k"]
    It.audit = {**It.audit, "route": "Manual"}
    assert _filtered_boxes_for_item(It, hybrid_filter=True) == []


@needs_rt
def test_reset_draft_and_legacy_result_read(ds, store):
    from autocvat.services import ace_dataset as DS
    ds_id, _ = ds
    r = DS.process_item(ROOT, ds_id, "a", "annotation")
    DS.save_draft(ROOT, ds_id, "a", {"source": "annotation", "result_id": r["result_id"], "route": "Manual"})
    assert DS.get_item(ROOT, ds_id, "a")["results"]["annotation"]["draft"]["route"] == "Manual"
    assert DS.reset_draft(ROOT, ds_id, "a", "annotation") == {"reset": True}
    it = DS.get_item(ROOT, ds_id, "a")
    assert it["results"]["annotation"]["draft"]["route"] is None and it["annotation_original"]["boxes"][0]["xyxy"] == [10.5, 20.25, 40.5, 60.25]
    # a result written by the old contract (unscored saved as Manual) is read as "no recommendation"
    p = Path(store) / "ds" / ds_id / "items" / "a__annotation.json"
    old = json.loads(p.read_text(encoding="utf-8"))
    old["decision"]["route"] = "Manual"; old["decision"].pop("recommendation")
    p.write_text(json.dumps(old), encoding="utf-8")
    res = DS.get_item(ROOT, ds_id, "a")["results"]["annotation"]
    assert res["decision"]["route"] is None and res["decision"]["legacy_schema"] and res["draft"]["route"] is None


@needs_rt
def test_cvat_plan_blocks_images_without_a_chosen_route(ds):
    from autocvat.services import ace_dataset as DS, cvat_apply as CA
    ds_id, _ = ds
    DS.process_item(ROOT, ds_id, "a", "annotation")
    p = CA.plan(ROOT, ds_id, {"source": "annotation", "image_ids": ["a"], "target": {"mode": "existing_job", "job_id": 7}}, client(FakeCVAT()))
    assert not p["ready"] and "chưa chọn tuyến" in p["items"][0]["problems"][0]
    assert "không gửi DELETE" in p["existing_annotations"]
