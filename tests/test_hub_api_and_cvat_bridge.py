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


def test_cohere_explains_an_audit_with_followups_and_no_dataset_files(monkeypatch, tmp_path):
    from m31_core import cohere_explain

    monkeypatch.setattr(server, "_M31_HUB_BATCHES", {})
    monkeypatch.delenv("COHERE_API_KEY", raising=False)
    key_file = tmp_path / "cohere_api_key.local"
    monkeypatch.setattr(cohere_explain, "KEY_FILE", key_file)
    client = TestClient(server.app, base_url="http://localhost:5000", client=("127.0.0.1", 50000))
    batch = client.post("/m31/job/audit_batch", json={
        "job_id": 68,
        "scope_id": "bdd10",
        "qa_budget_pct": 100,
        "frames": [
            {"frame": 0, "file_name": "private-data-name.jpg", "image_width": 640, "image_height": 480, "boxes": []},
            {"frame": 1, "file_name": "private-frame-2.jpg", "image_width": 640, "image_height": 480,
             "boxes": [{"label": "car", "xyxy": [15, 80, 110, 170]}]},
        ],
    })
    assert batch.status_code == 200, batch.text
    route = f"/m31/dataset/{batch.json()['batch_id']}/explain"
    context = client.get(route + "/context")
    assert context.status_code == 200
    assert context.json()["dataset_name"] == "CVAT_Job_68"
    assert set(context.json()["qa_queue"][0]) == {"rank", "file_name"}
    frame_route = route.removesuffix("/explain") + "/frames/1"
    frame_report = client.get(frame_route).json()
    assert frame_report["frame"] == 1
    assert frame_report["job_id"] == "68"
    assert frame_report["file_name"] == "private-frame-2.jpg"
    assert frame_report["n_boxes"] == 1
    assert frame_report["box_decisions"] == {"review": 1}
    assert len(frame_report["box_details"]) == 1
    assert frame_report["box_details"][0]["label"] == "car"
    assert frame_report["box_details"][0]["width_px"] == 95.0
    assert frame_report["box_details"][0]["height_px"] == 90.0
    assert frame_report["box_details"][0]["action"] == "review"
    assert "missing_confidence" in frame_report["risk_reasons"]
    assert client.get(frame_route.removesuffix("/1") + "/50").status_code == 404
    assert "http://localhost:*" in client.get("/hub/cohere-embed").headers["content-security-policy"]
    assert client.get("/hub").headers["content-security-policy"] == "frame-ancestors 'self'"
    zero_box_rank = next(row["rank"] for row in batch.json()["qa_queue"] if row["n_boxes"] == 0)
    question = {"question": "Vì sao ảnh này cần xem lại?", "qa_rank": zero_box_rank}
    outgoing = []

    def fake_post(url, *, json, headers, timeout, allow_redirects):
        assert url == "https://api.cohere.com/v2/chat"
        assert headers["Authorization"] == "Bearer fixture-only-key"
        assert allow_redirects is False
        outgoing.append(json)
        user_msg = json["messages"][-1]["content"]
        if "=== FRAME" in user_msg:
            return type("CohereResponse", (), {"status_code": 200, "json": lambda self: {
                "message": {"content": [{"type": "text", "text": "=== FRAME 0 ===\nZero-box frame 0.\n=== FRAME 1 ===\nCheck Object box_0 car."}]},
            }})()
        return type("CohereResponse", (), {"status_code": 200, "json": lambda self: {
            "message": {"content": [{"type": "text", "text": "Rà xem có đối tượng bị bỏ sót."}]},
        }})()

    monkeypatch.setattr(cohere_explain.requests, "post", fake_post)
    settings = "/m31/cohere/settings"
    assert client.get(settings).json() == {"configured": False, "source": "none"}
    assert client.post(route, json=question).status_code == 503

    key = "fixture-only-key"
    external = {"Origin": "https://outside.invalid"}
    assert client.put(settings, json={"api_key": key}, headers=external).status_code == 403
    assert client.get(settings, headers={"Origin": "chrome-extension://autocvat-local-test"}).status_code == 200
    assert client.get(settings, headers={"Origin": "http://localhost:8080"}).status_code == 200
    assert not key_file.exists()
    assert client.put(settings, json={"api_key": "invalid key"}).status_code == 422
    saved = client.put(settings, json={"api_key": key})
    assert saved.status_code == 200
    assert saved.json() == {"configured": True, "source": "local"}
    assert saved.headers["cache-control"] == "no-store"
    assert key not in saved.text
    assert key_file.read_text(encoding="utf-8").strip() == key
    assert client.post(route, json=question, headers=external).status_code == 403
    assert client.post(route, json={**question, "qa_rank": 50}).status_code == 404
    assert client.post(route, json={**question, "history": [{"role": "system", "content": "x"}]}).status_code == 422
    assert outgoing == []

    initial = client.post(route, json=question)
    assert initial.status_code == 200, initial.text
    answer = initial.json()["answer"]
    assert answer == "Rà xem có đối tượng bị bỏ sót."
    system = outgoing[0]["messages"][0]["content"]
    context = json.loads(system.split("Dữ liệu audit: ", 1)[1])
    assert context["zero_box_images"] == 1
    assert context["qa_reason_counts"]["zero_box"] == 1
    assert context["qa_reason_counts"]["missing_metadata"] == 1
    assert context["qa_reason_counts"]["missing_confidence"] == 1
    assert context["focused_qa_item"]["n_boxes"] == 0
    assert "private-data-name" not in system

    followup = client.post(route, json={
        **question,
        "question": "Tôi nên kiểm tra gì trước?",
        "history": [
            {"role": "user", "content": question["question"]},
            {"role": "assistant", "content": answer},
        ],
    })
    assert followup.status_code == 200
    turns = outgoing[1]["messages"]
    assert [turn["role"] for turn in turns] == ["system", "user", "assistant", "user"]
    assert turns[2]["content"] == answer

    assert client.post(frame_route + "/explain", headers=external).status_code == 403
    assert client.post(frame_route + "/explain").json()["answer"] == answer
    focused = json.loads(outgoing[-1]["messages"][0]["content"].split("Dữ liệu audit: ", 1)[1])["focused_frame"]
    assert focused["frame"] == 1 and focused["n_boxes"] == 1
    assert focused["box_decisions"] == {"review": 1}
    assert "box_details" in focused and len(focused["box_details"]) == 1
    assert "file_name" not in focused
    calls = len(outgoing)
    assert client.post(frame_route + "/explain").json()["answer"] == answer
    assert len(outgoing) == calls

    # Test /explain with frame parameter attaches focused_frame + box_details
    frame_chat = client.post(route, json={"question": "Check frame 1 object?", "frame": 1})
    assert frame_chat.status_code == 200
    fc_sys = json.loads(outgoing[-1]["messages"][0]["content"].split("Dữ liệu audit: ", 1)[1])
    assert fc_sys["job_id"] == "68"
    assert fc_sys["focused_frame"]["frame"] == 1
    assert "file_name" not in fc_sys["focused_frame"]

    # Test multi-pass /explain_full and incremental /explain_pass endpoints without file_name leakage
    full_resp = client.post(route.removesuffix("/explain") + "/explain_full")
    assert full_resp.status_code == 200, full_resp.text
    full_json = full_resp.json()
    assert full_json["passes"] == 2
    assert "0" in full_json["frame_explanations"] and "1" in full_json["frame_explanations"]
    assert "private-data-name" not in outgoing[-1]["messages"][0]["content"]

    pass_ov = client.post(route.removesuffix("/explain") + "/explain_pass", json={"pass_type": "overview", "detail_mode": "concise"})
    assert pass_ov.status_code == 200, pass_ov.text
    assert pass_ov.json()["detail_mode"] == "concise" and pass_ov.json()["overview"]

    pass_fr = client.post(route.removesuffix("/explain") + "/explain_pass", json={"pass_type": "frames", "frames": [1], "detail_mode": "detailed"})
    assert pass_fr.status_code == 200, pass_fr.text
    assert "1" in pass_fr.json()["frame_explanations"]
    assert "private-frame-2.jpg" not in outgoing[-1]["messages"][0]["content"]

    monkeypatch.setenv("COHERE_API_KEY", "environment-fixture")
    assert client.get(settings).json() == {"configured": True, "source": "environment"}
    assert client.delete(settings).status_code == 409
    monkeypatch.delenv("COHERE_API_KEY")
    assert client.delete(settings).json() == {"configured": False, "source": "none"}
    assert not key_file.exists()
    assert client.post(route, json=question).status_code == 503


def test_false_positive_suppression_ontology_and_flip_tta():
    from m31_core.label_critic import flip_boxes_horizontal, merge_flip_tta_detections

    client = TestClient(server.app)
    crowd_valid = [
        {"box_id": "m1", "label": "motorbike", "xyxy": [100, 300, 180, 420]},
        {"box_id": "p1", "label": "pedestrian", "xyxy": [110, 290, 165, 410]},
        {"box_id": "edge_p", "label": "pedestrian", "xyxy": [1220, 360, 1280, 470]},
        {"box_id": "tw1", "label": "three wheeler", "xyxy": [700, 240, 810, 330]},
        {"box_id": "distant_m", "label": "motorbike", "xyxy": [440, 200, 462, 226]},
    ]
    errors = [
        {"box_id": "m_dup", "label": "motorbike", "xyxy": [102, 302, 178, 418]},
        {"box_id": "sliver", "label": "car", "xyxy": [500, 200, 506, 235]},
        {"box_id": "aspect", "label": "pedestrian", "xyxy": [900, 450, 1080, 465]},
    ]
    resp = client.post("/m31/job/audit_batch", json={
        "job_id": 77,
        "scope_id": "bdd10",
        "frames": [{"frame": 0, "image_width": 1280, "image_height": 720, "boxes": crowd_valid + errors}],
    })
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    details = payload["items"][0]["box_details"]
    assert all(d["in_supported_scope"] for d in details[:5])
    assert all(not d["has_actual_error"] and d["box_status"] == "unverified" for d in details[:5])
    assert all(d["has_actual_error"] and d["box_status"] == "problem" for d in details[5:])
    assert all(d["p_tp"] is not None for d in details), "box_details must resolve p_tp_or_score"

    # Per-category scores must NOT all collapse to 50.0
    cat_map = {c["category"]: c for c in payload["summary"]["per_category_metrics"]}
    assert cat_map["motorcycle"]["category_quality_score"] != 50.0
    assert cat_map["car"]["category_quality_score"] < cat_map["motorcycle"]["category_quality_score"]

    # Bundled mascot endpoints list animated GIFs first, serve GIF only, and reject invalid/traversal names
    ml = client.get("/m31/assets/mascots")
    assert ml.status_code == 200
    mascots_list = ml.json()["mascots"]
    assert {"pikachu.gif", "snorlax.gif", "kirby.gif", "nyan.gif"}.issubset(set(mascots_list))
    for gname in ("pikachu.gif", "snorlax.gif", "kirby.gif", "nyan.gif"):
        gr = client.get(f"/m31/assets/mascot/{gname}")
        assert gr.status_code == 200 and gr.headers["content-type"] == "image/gif" and gr.content.startswith(b"GIF8")
    assert client.get("/m31/assets/mascot/unknown.png").status_code == 404
    assert client.get("/m31/assets/mascot/..%2Fserver.py").status_code == 404

    # Flip-TTA boosts consistent boxes and attenuates single-view weak predictions
    orig = [
        {"box_id": "ok1", "class_canonical": "motorcycle", "xyxy": [100, 200, 180, 310], "confidence": 0.8},
        {"box_id": "noise1", "class_canonical": "car", "xyxy": [400, 80, 450, 120], "confidence": 0.4},
    ]
    back = flip_boxes_horizontal(flip_boxes_horizontal(orig[:1], 1280), 1280)
    merged, stats = merge_flip_tta_detections(orig, back, iou_thr=0.55)
    assert stats["flip_consistent_count"] == 1
    assert merged[0]["flip_consistent"] is True and merged[0]["confidence"] > 0.8
    assert merged[1]["flip_consistent"] is False and merged[1]["confidence"] < 0.30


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
            "existing_boxes": [
                {"box_id": "cvat_1", "label": "car", "xyxy": [102, 122, 258, 278]},
                {"box_id": "cvat_2", "label": "van", "xyxy": [30, 30, 45, 45]},
                {"box_id": "cvat_3", "label": "bus", "xyxy": [600, 20, 620, 42], "confidence": 0.7},
            ],
        },
    )
    assert r_proxy.status_code == 200, r_proxy.text
    dp = r_proxy.json()
    assert dp["audit_mode"] == "cvat_existing"
    assert len(dp["prediction"]["boxes"]) == 3
    assert dp["prediction"]["boxes"][0]["confidence"] == pytest.approx(0.91, rel=1e-3)
    assert dp["prediction"]["boxes"][1]["confidence"] == 0.25
    assert dp["prediction"]["boxes"][2]["confidence"] == 0.7
    assert dp["confidence_sources"] == {"cvat_1": "detector_overlap", "cvat_2": "fallback", "cvat_3": "cvat"}
    assert dp["detector_overlap_labels"] == {"cvat_1": "car"}
    assert dp["detector_comparison"]["matched_count"] == 1
    assert len(dp["detector_comparison"]["missing_candidates"]) == 1
    assert dp["detector_comparison"]["missing_candidates"][0]["class_canonical"] == "truck"
    assert dp["m31_audit"]["quality_score"] is not None


def test_per_category_dataset_evaluation_and_html_report():
    from m31_core.batch_audit import render_executive_html_report, run_batch_m31_audit

    items = [
        {
            "file_name": "img_01.jpg",
            "rel_path": "img_01.jpg",
            "metadata": {"weather": "clear", "scene": "city street", "timeofday": "daytime"},
            "prediction": {
                "schema_version": "m31.prediction.v1",
                "image_id": "img_01",
                "image_width": 1280,
                "image_height": 720,
                "detector_id": "bdd10_best.pt",
                "scope_id": "bdd10",
                "boxes": [
                    {
                        "box_id": "b1",
                        "xyxy": [100, 100, 320, 260],
                        "confidence": 0.92,
                        "class_canonical": "car",
                        "class_original": "car",
                        "in_supported_scope": True,
                        "raw_immutable": True,
                    },
                    {
                        "box_id": "b2",
                        "xyxy": [400, 200, 420, 230],
                        "confidence": 0.22,
                        "class_canonical": "pedestrian",
                        "class_original": "pedestrian",
                        "in_supported_scope": True,
                        "raw_immutable": True,
                    },
                    {
                        "box_id": "b3",
                        "xyxy": [500, 150, 620, 260],
                        "confidence": 0.80,
                        "class_canonical": "ambulance",
                        "class_original": "ambulance",
                        "in_supported_scope": False,
                        "raw_immutable": True,
                    },
                ],
            },
        },
        {
            "file_name": "img_02.jpg",
            "rel_path": "img_02.jpg",
            "metadata": {"weather": "clear", "scene": "city street", "timeofday": "daytime"},
            "prediction": {
                "schema_version": "m31.prediction.v1",
                "image_id": "img_02",
                "image_width": 1280,
                "image_height": 720,
                "detector_id": "bdd10_best.pt",
                "scope_id": "bdd10",
                "boxes": [
                    {
                        "box_id": "b4",
                        "xyxy": [200, 150, 450, 350],
                        "confidence": 0.89,
                        "class_canonical": "car",
                        "class_original": "car",
                        "in_supported_scope": True,
                        "raw_immutable": True,
                    },
                ],
            },
        },
    ]

    bundle = run_batch_m31_audit(items, baseline="r2", qa_budget_pct=50.0)
    summary = bundle["summary"]
    per_cat = summary["per_category_metrics"]
    by_cat = {row["category"]: row for row in per_cat}

    assert set(by_cat.keys()) == {"car", "pedestrian", "ambulance"}
    assert by_cat["car"]["n_boxes"] == 2
    assert by_cat["car"]["n_images_present"] == 2
    assert by_cat["car"]["image_presence_pct"] == 100.0
    assert by_cat["car"]["box_share_pct"] == 50.0
    assert by_cat["car"]["is_safety_critical"] is False

    assert by_cat["pedestrian"]["is_safety_critical"] is True
    assert by_cat["pedestrian"]["low_conf_count"] == 1
    assert by_cat["pedestrian"]["small_box_count"] == 1
    assert by_cat["pedestrian"]["risk_level"] == "HIGH_RISK"

    assert by_cat["ambulance"]["in_supported_scope"] is False
    assert by_cat["ambulance"]["risk_level"] == "HIGH_RISK"
    assert "out_of_scope" in by_cat["ambulance"]["risk_notes"]
    assert "ambulance" in summary["per_category_summary"]["high_risk_categories"]

    html_doc = render_executive_html_report("Per-Category Unit Test", bundle)
    assert "Per-Category Quality Audit" in html_doc
    assert "Keep / Review / Drop" in html_doc
    assert "pedestrian" in html_doc
    assert "ambulance" in html_doc
