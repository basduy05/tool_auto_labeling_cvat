"""Scoring NEW images (not in S1): image -> detector passes -> pre_nms_count -> S1-shaped record -> CLC/ACE.

A fake detector stands in for YOLO (no checkpoint in CI). What is tested is the contract around it:
pre/post-NMS assignment, every compatibility gate (weights, extractor version, config, class mapping, CLC, S1),
no score without a passing validation report, no count invented, no S1 score reused, nothing written to S1.
"""
import base64
import hashlib
import json
import types

import cv2
import numpy as np
import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response
from fastapi.testclient import TestClient
from starlette.concurrency import run_in_threadpool

from autocvat.services import ace_review as AR
from autocvat.services import live_prelabel as LP
from m31_core.ace.common import sha256_file
from m31_core.guards import reject_ground_truth

import test_ace_review_service as T

MAPPING = {"0": "car", "1": "truck", "2": "pedestrian"}
CFG = {"imgsz": 640, "conf_threshold": 0.3, "nms_iou": 0.5, "pre_nms_topk": 1000, "pre_nms_assign_iou": 0.5,
       "pre_nms_same_class": True}
P1 = {"pre_nms_method": "approximate_relaxed_nms", "relaxed_nms_iou": 0.99, "detector_class_mapping": MAPPING}


# ---------------------------------------------------------------- fake detector
class _T(list):
    def cpu(self):
        return self

    def tolist(self):
        return list(self)


def _result(boxes):
    if boxes is None:
        return types.SimpleNamespace(boxes=None)
    return types.SimpleNamespace(boxes=types.SimpleNamespace(
        xyxy=_T([b[0] for b in boxes]), cls=_T([b[1] for b in boxes]), conf=_T([b[2] for b in boxes])))


class FakeDetector:
    """final pass (iou 0.5) -> `final`; relaxed pass (iou 0.99) -> `relaxed`."""

    def __init__(self, final, relaxed, fail=False):
        self.final, self.relaxed, self.fail, self.calls = final, relaxed, fail, []

    def predict(self, source, **cfg):
        self.calls.append(cfg)
        if self.fail:
            raise RuntimeError("CUDA out of memory")
        return [_result(self.relaxed if cfg["iou"] == 0.99 else self.final)]


CAR = ([100, 100, 200, 200], 0, 0.9)
CAR_B = ([102, 101, 201, 199], 0, 0.6)
TRUCK = ([100, 100, 200, 198], 1, 0.5)
PED = ([500, 100, 540, 200], 2, 0.8)
DEFAULT_FINAL = [CAR, TRUCK, PED]
DEFAULT_RELAXED = [CAR, CAR_B, ([99, 100, 199, 201], 0, 0.4), TRUCK, ([101, 100, 200, 197], 1, 0.35), PED]


def img_b64(w=1280, h=720):
    ok, buf = cv2.imencode(".jpg", np.zeros((h, w, 3), dtype=np.uint8))
    assert ok
    return base64.b64encode(buf.tobytes()).decode()


# ---------------------------------------------------------------- repo with a real (fake) weights file
def repo(tmp_path, *, report=True, report_patch=None, weights_bytes=b"fake-weights", wrong_weights=False):
    weights = tmp_path / "w.pt"
    weights.write_bytes(weights_bytes)
    sha = hashlib.sha256(weights_bytes).hexdigest()
    s1 = [{**r, "weights_sha256": sha} for r in T.S1]
    root = T.write_repo(tmp_path, s1=s1, manifest_extra={"weights_sha256": sha, "inference_config": CFG,
                                                          "extensions": {"p1": P1}},
                        policy_extra={"checkpoint_sha256": sha})
    if wrong_weights:
        weights.write_bytes(b"other-weights")
    prof_path = root / "configs" / "ace_profiles.json"
    prof = json.loads(prof_path.read_text(encoding="utf-8"))
    report_path = tmp_path / "prenms_validation.json"
    prof["profiles"][0]["live_detector"] = {"weights": str(weights), "extractor_validation": str(report_path)}
    prof_path.write_text(json.dumps(prof), encoding="utf-8")
    if report:
        metrics = {"n_images": 40, "box_recall": 0.995, "box_precision": 0.99, "count_exact": 0.97,
                   "p_tp_abs_diff_p95": 0.004}
        data = {"schema_version": LP.VALIDATION_SCHEMA, "extractor_id": LP.EXTRACTOR_ID,
                "extractor_version": LP.EXTRACTOR_VERSION, "weights_sha256": sha, "inference_config": CFG,
                "relaxed_nms_iou": 0.99, "class_mapping_id": "fake3",
                "s1_sha256": sha256_file(tmp_path / "bundle" / "predictions.jsonl"),
                "clc_params_sha256": sha256_file(tmp_path / "clc.json"), "acceptance": LP.ACCEPTANCE,
                "selected_variant": "all_overlaps",
                "variants": {"all_overlaps": {"metrics": metrics, "passes": True}}}
        for k, v in (report_patch or {}).items():
            data[k] = v
        report_path.write_text(json.dumps(data), encoding="utf-8")
    return root, sha


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    monkeypatch.delenv("AUTOCVAT_ACE_PROFILES", raising=False)
    monkeypatch.delenv("AUTOCVAT_ACE_STORE", raising=False)
    AR._RUNTIMES.clear()
    LP._DETECTORS.clear()
    yield
    AR._RUNTIMES.clear()


def loader_for(det):
    return lambda weights, sha, mapping: det


def run(root, det, **body):
    rt = AR.runtime_for(root, "p")
    return AR.score_live(rt, {"profile": "p", "image_base64": img_b64(), **body}, repo_root=root, loader=loader_for(det))


# ---------------------------------------------------------------- pure assignment
def fb(xyxy, cls, conf=0.9):
    return {"xyxy": xyxy, "class_name": cls, "conf": conf}


def test_assign_counts_overlap_class_and_missing():
    finals = [fb([0, 0, 10, 10], "car", 0.9), fb([1, 0, 11, 10], "car", 0.8), fb([0, 0, 10, 10], "truck", 0.7)]
    cands = [fb([0, 0, 10, 10], "car"), fb([1, 0, 11, 10], "car"), fb([0.5, 0, 10.5, 10], "car"),
             fb([0, 0, 10, 10], "truck"), fb([50, 50, 60, 60], "car")]
    # overlapping same-class finals: all_overlaps counts a shared candidate for both, best_iou only once
    assert LP.assign_counts(finals, cands, assign_iou=0.5, same_class=True, variant="all_overlaps") == [3, 3, 1]
    best = LP.assign_counts(finals, cands, assign_iou=0.5, same_class=True, variant="best_iou")
    assert sum(best[:2]) == 3 and best[2] == 1
    # different class never counted when same_class
    assert LP.assign_counts([finals[2]], cands[:3], assign_iou=0.5, same_class=True, variant="all_overlaps") == [None]
    assert LP.assign_counts([finals[2]], cands[:3], assign_iou=0.5, same_class=False, variant="all_overlaps") == [3]
    # no detection; a final with no candidate is unknown (None), never 0/1
    assert LP.assign_counts([], cands, assign_iou=0.5, same_class=True, variant="all_overlaps") == []
    assert LP.assign_counts(finals, [], assign_iou=0.5, same_class=True, variant="best_iou") == [None, None, None]
    with pytest.raises(LP.LiveError):
        LP.assign_counts(finals, cands, assign_iou=0.5, same_class=True, variant="conf_proxy")


def test_extract_uses_bundle_config_for_both_passes():
    manifest = {"inference_config": CFG, "extensions": {"p1": P1}}
    det = FakeDetector(DEFAULT_FINAL, DEFAULT_RELAXED)
    out = LP.extract(det, object(), manifest, "all_overlaps")
    final, relaxed = det.calls
    assert (final["iou"], final["conf"], final["imgsz"]) == (0.5, 0.3, 640)
    assert (relaxed["iou"], relaxed["max_det"], relaxed["conf"]) == (0.99, 1000, 0.3)
    counts = {(b["class_name"]): b["pre_nms_count"] for b in out["boxes"]}
    assert counts == {"car": 3, "truck": 2, "pedestrian": 1}
    assert out["n_candidates"] == len(DEFAULT_RELAXED)
    with pytest.raises(LP.LiveError) as exc:
        LP.extract(FakeDetector([([0, 0, 5, 5], 7, 0.9)], []), object(), manifest, "all_overlaps")
    assert exc.value.code == "LIVE_CLASS_MAPPING"
    with pytest.raises(LP.LiveError) as exc:
        LP.pass_configs({"inference_config": {**CFG, "pre_nms_topk": None}, "extensions": {"p1": P1}})
    assert exc.value.code == "LIVE_CONFIG_INCOMPLETE"


# ---------------------------------------------------------------- gates
def test_no_weights_or_no_report_means_no_score_and_no_detector(tmp_path):
    root, _ = repo(tmp_path, report=False)
    (tmp_path / "w.pt").unlink()
    det = FakeDetector(DEFAULT_FINAL, DEFAULT_RELAXED)
    out = run(root, det)
    assert out["status"] == "unavailable" and out["result"] is None and out["record"] is None
    assert {r["code"] for r in out["reasons"]} == {"LIVE_WEIGHTS_MISSING", "LIVE_EXTRACTOR_NOT_VALIDATED"}
    assert det.calls == []                                   # nothing was run, nothing substituted


@pytest.mark.parametrize("patch, text", [
    ({"extractor_version": "0"}, "chạy lại đối chiếu"),
    ({"inference_config": {**CFG, "nms_iou": 0.7}}, "inference_config"),
    ({"relaxed_nms_iou": 0.9}, "relaxed_nms_iou"),
    ({"clc_params_sha256": "0" * 64}, "CLC"),
    ({"s1_sha256": "0" * 64}, "S1"),
    ({"acceptance": {**LP.ACCEPTANCE, "min_count_exact": 0.5}}, "ngưỡng"),
    ({"variants": {"all_overlaps": {"metrics": {"n_images": 40, "box_recall": 0.99, "box_precision": 0.99,
                                                "count_exact": 0.6, "p_tp_abs_diff_p95": 0.01}}}}, "không đạt"),
    ({"selected_variant": None}, "không chọn"),
])
def test_report_that_does_not_match_this_extractor_or_inputs_is_refused(tmp_path, patch, text):
    root, _ = repo(tmp_path, report_patch=patch)
    det = FakeDetector(DEFAULT_FINAL, DEFAULT_RELAXED)
    out = run(root, det)
    assert out["status"] == "unavailable" and det.calls == []
    assert out["reasons"][0]["code"] == "LIVE_VALIDATION_MISMATCH" and any(text in r["message"] for r in out["reasons"])


def test_wrong_weights_file_is_refused_not_used(tmp_path):
    root, _ = repo(tmp_path, wrong_weights=True)
    out = run(root, FakeDetector(DEFAULT_FINAL, DEFAULT_RELAXED))
    assert out["status"] == "unavailable" and out["reasons"][0]["code"] == "LIVE_WEIGHTS_MISMATCH"


# ---------------------------------------------------------------- scoring
def test_new_image_scored_with_extracted_counts_and_provenance(tmp_path):
    root, sha = repo(tmp_path)
    s1_before = (tmp_path / "bundle" / "predictions.jsonl").read_bytes()
    out = run(root, FakeDetector(DEFAULT_FINAL, DEFAULT_RELAXED), name="cam/new_street_001.jpg")
    assert out["status"] == "ok" and out["image_id"] == "new_street_001" and out["in_s1"] is None
    rec = out["record"]
    assert rec["weights_sha256"] == sha and rec["run_id"].startswith("live:") and rec["round_id"] == 5
    assert rec["extensions"]["live"]["extractor_id"] == LP.EXTRACTOR_ID
    assert rec["extensions"]["live"]["variant"] == "all_overlaps" and rec["extensions"]["live"]["inference_config"] == CFG
    assert [b["pre_nms_count"] for b in rec["boxes"]] == [3, 1, 2]           # sorted by conf: car, ped, truck
    assert all(":live:" in b["box_id"] for b in rec["boxes"])
    score = out["result"]["score"]
    assert score["assessment_status"] == "ok" and len(score["boxes"]) == 3
    assert all(0 <= b["p_tp"] <= 1 for b in score["boxes"])
    assert score["ace"]["policy_id"] and out["semantics"]["effort_validated"] is False
    assert out["result"]["correction"]["status"] == "unavailable"           # no artifact in this repo: said so
    assert out["extractor"]["status"] == "available" and out["acceptance"] == "chưa nghiệm thu trên CVAT thật"
    reject_ground_truth(out)                                                 # no GT field anywhere in the answer
    assert (tmp_path / "bundle" / "predictions.jsonl").read_bytes() == s1_before   # S1 untouched
    saved = list((root / AR.LIVE_SUBDIR).glob("*.json"))
    assert len(saved) == 1 and json.loads(saved[0].read_text(encoding="utf-8"))["image_id"] == "new_street_001"


def test_same_name_as_s1_image_is_rescored_not_copied(tmp_path):
    root, _ = repo(tmp_path)
    out = run(root, FakeDetector([PED], [PED, PED]), name="dup.jpg")
    assert out["in_s1"] == {"same_bytes": False, "note": out["in_s1"]["note"]}
    s1_box_ids = {b["box_id"] for b in T.S1[2]["boxes"]}
    assert not s1_box_ids & {b["box_id"] for b in out["result"]["score"]["boxes"]}
    assert out["record"]["boxes"][0]["pre_nms_count"] == 2


def test_no_detection_and_missing_count_and_detector_failure(tmp_path):
    root, _ = repo(tmp_path)
    empty = run(root, FakeDetector([], []))
    assert empty["status"] == "no_detection" and empty["result"]["score"]["expected_fp"] == 0
    none = run(root, FakeDetector(None, None))
    assert none["status"] == "no_detection"
    # a final box the relaxed pass did not contain: count unknown -> not scored, never defaulted
    missing = run(root, FakeDetector([CAR, PED], [CAR]))
    assert missing["status"] == "unavailable"
    assert [b["pre_nms_count"] for b in missing["record"]["boxes"]] == [3 - 2, None]
    assert "PAL_PRE_NMS_COUNT_MISSING" in missing["result"]["score"]["reasons"]
    assert missing["result"]["score"]["quality_score"] is None
    with pytest.raises(AR.ReviewError) as exc:
        run(root, FakeDetector(DEFAULT_FINAL, DEFAULT_RELAXED, fail=True))
    assert exc.value.code == "LIVE_DETECTOR_FAILED" and exc.value.status == 500
    with pytest.raises(AR.ReviewError) as exc:
        run(root, FakeDetector([([0, 0, 5, 5], 9, 0.9)], [([0, 0, 5, 5], 9, 0.9)]))
    assert exc.value.code == "LIVE_CLASS_MAPPING"


def test_bad_input_and_gt_are_rejected(tmp_path):
    root, _ = repo(tmp_path)
    det = FakeDetector(DEFAULT_FINAL, DEFAULT_RELAXED)
    rt = AR.runtime_for(root, "p")
    for body, code in (({"image_base64": "@@@"}, "LIVE_IMAGE_INVALID"), ({}, "LIVE_IMAGE_MISSING"),
                       ({"image_base64": base64.b64encode(b"not an image").decode()}, "LIVE_IMAGE_INVALID"),
                       ({"image_base64": img_b64(), "gt_boxes": []}, "GROUND_TRUTH_FORBIDDEN")):
        with pytest.raises(AR.ReviewError) as exc:
            AR.score_live(rt, body, repo_root=root, loader=loader_for(det))
        assert exc.value.code == code
    assert det.calls == []


def test_http_live_routes(tmp_path, monkeypatch):
    root, _ = repo(tmp_path)
    from autocvat.api.routes import ace_review as routes
    det = FakeDetector(DEFAULT_FINAL, DEFAULT_RELAXED)
    monkeypatch.setattr(LP, "load_detector", loader_for(det))
    runtime = types.SimpleNamespace(ROOT=str(root), app=FastAPI(), HTTPException=HTTPException, Request=Request,
                                    Response=Response, run_in_threadpool=run_in_threadpool,
                                    resolve_weights=lambda name, allow_fallback=False: ("w.pt", "x", False))
    routes.bind(runtime)
    client = TestClient(runtime.app)
    st = client.get("/m31/ace/live/status", params={"profile": "p"}).json()
    assert st["status"] == "available" and st["variant"] == "all_overlaps"
    r = client.post("/m31/ace/live/score", json={"profile": "p", "name": "a.jpg", "image_base64": img_b64()})
    assert r.status_code == 200 and r.json()["status"] == "ok"
    bad = client.post("/m31/ace/live/score", json={"profile": "p", "image_base64": "@@"})
    assert bad.status_code == 422 and bad.json()["detail"]["error_code"] == "LIVE_IMAGE_INVALID"
