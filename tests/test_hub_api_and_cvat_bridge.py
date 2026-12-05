"""Integration tests for M31 Control Hub API, telemetry conversion, and CVAT REST bridge."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import jsonschema
import pytest
from fastapi.testclient import TestClient

import server
from m31_core import cvat_bridge

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_IMAGES = sorted((ROOT / "data" / "raw" / "bdd100k" / "images" / "100k" / "val").glob("*.jpg"))[:2]


def test_hub_ui_and_telemetry_convert_endpoint():
    client = TestClient(server.app)
    r_hub = client.get("/hub")
    assert r_hub.status_code == 200
    assert "M31 Control Hub" in r_hub.text

    payload = {
        "events": [
            {"event": "session_start", "session_id": "s_hub", "person": "duy", "block_id": "A", "condition": "m31", "ts": "2026-12-09T09:00:00Z"},
            {"event": "estimate_loaded", "session_id": "s_hub", "image": "img1.jpg", "frame": 0, "latency_ms": 95.0, "model": "bdd10_best.pt", "ts": "2026-12-09T09:00:01Z"},
            {"event": "image_end", "session_id": "s_hub", "image": "img1.jpg", "frame": 0, "active_ms": 5000.0, "ts": "2026-12-09T09:00:06Z"},
            {"event": "telemetry_export", "session_id": "s_hub", "image": "img1.jpg", "frame": 0, "export_ms": 7.5, "ts": "2026-12-09T09:00:07Z"},
            {"event": "session_end", "session_id": "s_hub", "person": "duy", "block_id": "A", "condition": "m31", "ts": "2026-12-09T09:00:08Z"},
        ]
    }
    r_conv = client.post("/m31/telemetry/convert", json=payload)
    assert r_conv.status_code == 200, r_conv.text
    body = r_conv.json()
    assert body["count"] == 1
    schema = json.loads((ROOT / "m31" / "schema" / "pilot_telemetry.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(body["records"][0], schema)


def test_dataset_zip_upload_audit_split_and_exports():
    client = TestClient(server.app)

    # Build a tiny real-image ZIP (2 BDD val images)
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w") as zf:
        for p in SAMPLE_IMAGES:
            zf.write(p, arcname=p.name)

    # Reject GT in default_metadata
    bad_resp = client.post(
        "/m31/dataset/upload_audit",
        files={"file": ("bad.zip", zbuf.getvalue(), "application/zip")},
        data={"default_metadata": json.dumps({"gt": []})},
    )
    assert bad_resp.status_code == 400

    # Valid upload + detector auto inference + R2 audit
    resp = client.post(
        "/m31/dataset/upload_audit",
        files={"file": ("demo_2imgs.zip", zbuf.getvalue(), "application/zip")},
        data={
            "model_name": "weights/bdd10_best.pt",
            "scope_id": "bdd10",
            "baseline": "r2",
            "prelabel_mode": "auto",
            "qa_budget_pct": "50",
            "default_metadata": json.dumps({"weather": "clear", "scene": "city street", "timeofday": "daytime"}),
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    batch_id = data["batch_id"]
    assert data["summary"]["n_images"] == 2
    assert data["detected_format"] == "images_only_detector"
    assert len(data["qa_queue"]) == 1

    # Split plan preview
    r_plan = client.post("/m31/dataset/split_plan", json={"batch_id": batch_id, "strategy": "load_balanced_effort", "num_jobs": 2})
    assert r_plan.status_code == 200
    assert r_plan.json()["split_plan"]["total_images"] == 2

    # Export endpoints
    for fmt, ctype in [("html", "text/html"), ("csv", "text/csv"), ("json", "application/json"), ("split_xml_zip", "application/zip")]:
        er = client.get(f"/m31/dataset/{batch_id}/export", params={"format": fmt})
        assert er.status_code == 200
        assert ctype in er.headers.get("content-type", "")


def test_widget_job_audit_batch_and_gt_guard():
    client = TestClient(server.app)

    bad = client.post(
        "/m31/job/audit_batch",
        json={"job_id": 45, "frames": [{"frame": 0, "image_width": 640, "image_height": 480, "gt_boxes": []}]},
    )
    assert bad.status_code == 400

    ok = client.post(
        "/m31/job/audit_batch",
        json={
            "job_id": 45,
            "scope_id": "bdd10",
            "baseline": "r2",
            "default_metadata": {"weather": "clear", "scene": "city street", "timeofday": "daytime"},
            "frames": [
                {
                    "frame": 0,
                    "file_name": "img0.jpg",
                    "image_width": 1280,
                    "image_height": 720,
                    "boxes": [{"label": "car", "xyxy": [100, 100, 300, 250], "confidence": 0.92}],
                },
                {"frame": 1, "file_name": "img1_empty.jpg", "image_width": 1280, "image_height": 720, "boxes": []},
            ],
        },
    )
    assert ok.status_code == 200, ok.text
    res = ok.json()
    assert res["summary"]["n_images"] == 2
    assert res["summary"]["zero_box_images"] == 1
    assert res["qa_queue"][0]["frame"] == 1  # zero-box frame ranked highest risk


def test_cvat_bridge_audit_task_and_apply_tags_mocked(monkeypatch):
    def fake_req_json(method, url, headers, **kwargs):
        if method == "GET" and url.endswith("/api/jobs") and "task_id" in kwargs.get("params", {}):
            return {"results": [{"id": 101, "task_id": 77, "start_frame": 0}]}
        if method == "GET" and url.endswith("/api/tasks/77"):
            return {"id": 77, "name": "MockTask", "project_id": None}
        if method == "GET" and url.endswith("/api/labels"):
            return {"results": [{"id": 1, "name": "car"}, {"id": 2, "name": "m31:hybrid"}, {"id": 3, "name": "m31:manual"}, {"id": 4, "name": "m31:qc-required"}, {"id": 5, "name": "m31:zero-box"}, {"id": 6, "name": "m31:full"}, {"id": 7, "name": "m31:unsupported-class"}]}
        if method == "GET" and url.endswith("/api/jobs/101/data/meta"):
            return {"frames": [{"name": "a.jpg", "width": 1280, "height": 720}, {"name": "b.jpg", "width": 1280, "height": 720}]}
        if method == "GET" and url.endswith("/api/jobs/101/annotations"):
            return {"shapes": [{"id": 9, "type": "rectangle", "frame": 0, "label_id": 1, "points": [10, 10, 120, 120], "attributes": []}]}
        if method == "PATCH" and url.endswith("/api/jobs/101/annotations"):
            return {"tags": kwargs.get("json", {}).get("tags", [])}
        raise AssertionError(f"Unexpected call: {method} {url} {kwargs}")

    monkeypatch.setattr(cvat_bridge, "_req_json", fake_req_json)
    client = TestClient(server.app)

    res = client.post(
        "/m31/cvat/audit_task",
        json={
            "cvat_url": "http://localhost:8080",
            "token": "mocktok",
            "task_id": 77,
            "default_metadata": {"weather": "clear", "scene": "city street", "timeofday": "daytime"},
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["task_id"] == 77
    assert body["summary"]["n_images"] == 2
    assert body["summary"]["zero_box_images"] == 1

    tag_res = client.post(
        "/m31/cvat/apply_tags",
        json={"batch_id": body["batch_id"], "cvat_url": "http://localhost:8080", "token": "mocktok", "task_id": 77},
    )
    assert tag_res.status_code == 200, tag_res.text
    assert tag_res.json()["tags_created"] >= 2


def test_dev_local_update_check_job_export_and_zip_popup_parity():
    client = TestClient(server.app)

    r_upd = client.get("/api/update/check")
    assert r_upd.status_code == 200
    upd = r_upd.json()
    assert upd["local_mode"] == "dev_local_changes"
    assert upd["has_update"] is False

    # Audit a widget job and immediately export split_xml_zip from its generated batch_id
    r_job = client.post(
        "/m31/job/audit_batch",
        json={
            "job_id": 99,
            "scope_id": "bdd10",
            "baseline": "r2",
            "default_metadata": {"weather": "clear", "scene": "city street", "timeofday": "daytime"},
            "frames": [
                {
                    "frame": 0,
                    "file_name": "frame0.jpg",
                    "image_width": 1280,
                    "image_height": 720,
                    "boxes": [{"label": "car", "xyxy": [100, 100, 300, 260], "confidence": 0.9}],
                }
            ],
        },
    )
    assert r_job.status_code == 200, r_job.text
    bid = r_job.json()["batch_id"]
    r_zip = client.get(f"/m31/dataset/{bid}/export", params={"format": "split_xml_zip", "strategy": "by_route"})
    assert r_zip.status_code == 200
    assert "application/zip" in r_zip.headers.get("content-type", "")

    with zipfile.ZipFile(ROOT / "AutoCVAT_Extension.zip", "r") as ext_zip:
        popup_members = [n for n in ext_zip.namelist() if n.endswith("popup.html")]
        assert popup_members
        assert "btn-open-hub" in ext_zip.read(popup_members[0]).decode("utf-8")


def test_m31_audit_cvat_existing_empty_and_crosscheck(monkeypatch):
    import base64
    import cv2
    import numpy as np

    client = TestClient(server.app)
    img = np.zeros((480, 640, 3), dtype=np.uint8)
    ok, enc = cv2.imencode(".jpg", img)
    assert ok
    jpg_bytes = enc.tobytes()

    # Fake detector returns 2 boxes so we can prove empty CVAT never fabricates boxes,
    # while cross-check safely reports them as missing_candidates.
    def fake_infer(file_bytes, **kwargs):
        resolved_id = kwargs.get("image_id") or "frame_000"
        det_pred = {
            "schema_version": "m31.prediction.v1",
            "image_id": resolved_id,
            "image_hash": "a" * 64,
            "image_width": 640,
            "image_height": 480,
            "model_requested": kwargs.get("model_name", "weights/bdd10_best.pt"),
            "model_resolved": "bdd10_best.pt",
            "weights_sha256": "b" * 64,
            "class_names_source": "explicit_mapping_verified",
            "scope_id": "bdd10",
            "inference_config": {"imgsz": 640, "conf_threshold": 0.25, "iou_threshold": 0.65, "device": "cpu"},
            "raw_confidence_scale": "0_1",
            "boxes": [
                {
                    "box_id": "d0",
                    "xyxy": [100.0, 120.0, 260.0, 280.0],
                    "confidence": 0.91,
                    "class_canonical": "car",
                    "class_original": "car",
                    "in_supported_scope": True,
                    "raw_immutable": True,
                },
                {
                    "box_id": "d1",
                    "xyxy": [400.0, 140.0, 560.0, 320.0],
                    "confidence": 0.87,
                    "class_canonical": "truck",
                    "class_original": "truck",
                    "in_supported_scope": True,
                    "raw_immutable": True,
                },
            ],
        }
        return img, det_pred, {
            "model_requested": kwargs.get("model_name", "weights/bdd10_best.pt"),
            "model_resolved": "bdd10_best.pt",
            "weights_sha256": "b" * 64,
        }

    monkeypatch.setattr(server, "_infer_normalized_from_image_bytes", fake_infer)

    # 1. Empty CVAT frame with compare_detector=False -> 0 boxes, Manual, never runs detector to fabricate labels
    r_empty = client.post(
        "/m31/audit",
        files={"file": ("empty.jpg", jpg_bytes, "image/jpeg")},
        data={
            "image_id": "empty_f0",
            "scope_id": "bdd10",
            "baseline": "r2",
            "audit_mode": "cvat_existing",
            "existing_boxes_json": "[]",
            "compare_detector": "false",
        },
    )
    assert r_empty.status_code == 200, r_empty.text
    d_empty = r_empty.json()
    assert d_empty["audit_mode"] == "cvat_existing"
    assert d_empty["prediction"]["boxes"] == []
    assert d_empty["m31_audit"]["route"] == "Manual"
    assert d_empty["m31_audit"]["quality_score"] is None
    assert "no_predictions" in d_empty["m31_audit"]["reasons"]

    # 2. Empty CVAT frame with compare_detector=True -> still audits CVAT as 0 boxes / Manual,
    #    and surfaces detector boxes strictly in detector_comparison.missing_candidates
    r_empty_cmp = client.post(
        "/m31/audit",
        files={"file": ("empty.jpg", jpg_bytes, "image/jpeg")},
        data={
            "image_id": "empty_f1",
            "scope_id": "bdd10",
            "baseline": "r2",
            "audit_mode": "cvat_existing",
            "existing_boxes_json": "[]",
            "compare_detector": "true",
        },
    )
    assert r_empty_cmp.status_code == 200, r_empty_cmp.text
    d_cmp = r_empty_cmp.json()
    assert d_cmp["prediction"]["boxes"] == []
    assert d_cmp["m31_audit"]["route"] == "Manual"
    assert len(d_cmp["detector_comparison"]["missing_candidates"]) == 2

    # 3. CVAT has 1 car box via HTTPS image_base64 JSON proxy -> enriches missing conf + finds 1 missing truck
    b64 = "data:image/jpeg;base64," + base64.b64encode(jpg_bytes).decode("ascii")
    r_proxy = client.post(
        "/m31/audit",
        json={
            "image_base64": b64,
            "image_id": "cvat_f2",
            "model_name": "weights/bdd10_best.pt",
            "scope_id": "bdd10",
            "baseline": "r2",
            "audit_mode": "cvat_existing",
            "compare_detector": True,
            "existing_boxes": [{"box_id": "cvat_1", "label": "car", "xyxy": [102, 122, 258, 278]}],
        },
    )
    assert r_proxy.status_code == 200, r_proxy.text
    dp = r_proxy.json()
    assert dp["audit_mode"] == "cvat_existing"
    assert len(dp["prediction"]["boxes"]) == 1
    assert dp["prediction"]["boxes"][0]["confidence"] == pytest.approx(0.91, rel=1e-3)
    assert dp["detector_comparison"]["matched_count"] == 1
    assert len(dp["detector_comparison"]["missing_candidates"]) == 1
    assert dp["detector_comparison"]["missing_candidates"][0]["class_canonical"] == "truck"
    assert dp["m31_audit"]["quality_score"] is not None
