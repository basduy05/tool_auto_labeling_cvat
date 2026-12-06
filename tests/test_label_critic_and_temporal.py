"""Unit & API tests for Phase A: Heterogeneous Label Critic, Anti-Circularity Guard, and Temporal Video Mining."""

from __future__ import annotations

import base64
import json

import cv2
import numpy as np
from fastapi.testclient import TestClient

import server
from m31_core.label_critic import (
    audit_cvat_labels_with_committee,
    check_critic_independence,
    normalize_ontology_label,
)
from m31_core.temporal_mining import mine_temporal_inconsistencies


def test_anti_circularity_self_referential_guard():
    src = {"model_resolved": "bdd10_best.pt", "weights_sha256": "a" * 64, "family": "yolo26s_bdd10"}
    # Same weights -> strict self_referential_warning
    same = check_critic_independence([{"model_resolved": "bdd10_best.pt", "weights_sha256": "a" * 64, "family": "yolo26s_bdd10"}], src)
    assert same["self_referential_warning"] is True
    assert same["independent"] is False
    assert any("SELF-REFERENTIAL" in w for w in same["warnings"])

    # Heterogeneous committee (different family + SHA) -> independent
    diff = check_critic_independence(
        [
            {"model_resolved": "yolo11m.pt", "weights_sha256": "b" * 64, "family": "yolo11_coco"},
            {"model_resolved": "yolov8m-seg.pt", "weights_sha256": "c" * 64, "family": "yolov8_seg_coco"},
        ],
        src,
    )
    assert diff["self_referential_warning"] is False
    assert diff["independent"] is True
    assert len(diff["unique_families"]) == 2


def test_label_critic_4_tide_errors_sam_and_custom_ontology():
    assert normalize_ontology_label("Person") == "pedestrian"
    assert normalize_ontology_label("traffic_sign") == "traffic sign"
    assert normalize_ontology_label("custom_forklift") == "custom forklift"

    cvat_boxes = [
        {"box_id": "c_ok", "label": "car", "xyxy": [100, 100, 220, 200]},
        {"box_id": "c_spurious", "label": "car", "xyxy": [900, 500, 1020, 620]},
        {"box_id": "c_cls_err", "label": "truck", "xyxy": [300, 120, 440, 240]},
        {"box_id": "c_loc_err", "label": "pedestrian", "xyxy": [500, 200, 580, 340]},
        {"box_id": "c_custom", "label": "custom_forklift", "xyxy": [650, 300, 740, 400]},
    ]
    critic_a = {
        "model_name": "weights/bdd10_best.pt",
        "model_resolved": "bdd10_best.pt",
        "weights_sha256": "a" * 64,
        "family": "yolo26s_bdd10",
        "supported_classes": ["car", "truck", "bus", "pedestrian"],
        "boxes": [
            {"box_id": "a0", "xyxy": [102, 100, 218, 198], "confidence": 0.90, "class_canonical": "car"},
            {"box_id": "a1", "xyxy": [302, 120, 438, 240], "confidence": 0.88, "class_canonical": "bus"},
            {"box_id": "a2", "xyxy": [500, 200, 580, 340], "confidence": 0.85, "class_canonical": "pedestrian"},
            {"box_id": "a3", "xyxy": [20, 20, 90, 90], "confidence": 0.87, "class_canonical": "car"},
        ],
    }
    critic_b = {
        "model_name": "yolo11m.pt",
        "model_resolved": "yolo11m.pt",
        "weights_sha256": "b" * 64,
        "family": "yolo11_coco",
        "supported_classes": ["car", "truck", "bus", "pedestrian"],
        "boxes": [
            {"box_id": "b0", "xyxy": [99, 102, 221, 200], "confidence": 0.89, "class_canonical": "car"},
            {"box_id": "b1", "xyxy": [300, 122, 440, 238], "confidence": 0.84, "class_canonical": "bus"},
            {"box_id": "b2", "xyxy": [502, 202, 578, 338], "confidence": 0.86, "class_canonical": "pedestrian"},
            {"box_id": "b3", "xyxy": [22, 22, 88, 88], "confidence": 0.82, "class_canonical": "car"},
        ],
    }
    # MobileSAM says c_loc_err mask is much tighter (IoU 0.42 < 0.55) -> triggers localization_mismatch!
    sam_map = {"c_loc_err": {"sam_tight_xyxy": [515, 220, 565, 320], "box_mask_iou": 0.42, "mask_area_px": 5000}}

    report = audit_cvat_labels_with_committee(
        image_id="img_tide_01",
        cvat_boxes=cvat_boxes,
        critic_runs=[critic_a, critic_b],
        sam_boundaries=sam_map,
    )
    tc = report["tide_counts"]
    assert tc["verified_ok"] == 1
    assert tc["suspected_missed"] == 1
    assert tc["suspected_spurious"] == 1
    assert tc["class_conflict"] == 1
    assert tc["localization_mismatch"] == 1
    assert tc["unsupported_by_critic"] == 1  # custom_forklift preserved, not falsely called FP!
    assert report["candidates"]["class_conflict"][0]["critic_label"] == "bus"
    assert report["candidates"]["localization_mismatch"][0]["source"] == "mobile_sam"


def test_temporal_mining_all_4_video_anomalies():
    frames = [
        {
            "frame": 0,
            "file_name": "f0.jpg",
            "boxes": [
                {"box_id": "g0", "label": "car", "xyxy": [100, 100, 200, 200]},       # will vanish at frame 1 (gap)
                {"box_id": "cf0", "label": "car", "xyxy": [400, 100, 500, 200]},      # will flip to truck at frame 1
                {"box_id": "j0", "label": "person", "xyxy": [700, 200, 760, 320]},    # will jump area at frame 1
            ],
        },
        {
            "frame": 1,
            "file_name": "f1.jpg",
            "boxes": [
                {"box_id": "fl1", "label": "bicycle", "xyxy": [20, 20, 70, 70]},      # 1-frame flicker
                {"box_id": "cf1", "label": "truck", "xyxy": [402, 100, 502, 200]},    # class flip!
                {"box_id": "j1", "label": "person", "xyxy": [690, 175, 795, 345]},    # IoU ~0.40, area jump ~2.48x > 2.1x!
            ],
        },
        {
            "frame": 2,
            "file_name": "f2.jpg",
            "boxes": [
                {"box_id": "g2", "label": "car", "xyxy": [104, 100, 204, 200]},
                {"box_id": "cf2", "label": "car", "xyxy": [404, 100, 504, 200]},
                {"box_id": "j2", "label": "person", "xyxy": [702, 200, 762, 320]},
            ],
        },
    ]
    res = mine_temporal_inconsistencies(frames)
    s = res["summary"]
    assert s["temporal_gap"] == 1
    assert s["temporal_flicker"] == 1
    assert s["class_flip"] == 1
    assert s["bbox_jump"] == 1
    assert res["clip_review_queue"][0]["frame"] == 1
    assert res["clip_review_queue"][0]["clip_window"] == [0, 2]


def test_critic_api_endpoints_catalog_frame_and_job(monkeypatch):
    client = TestClient(server.app)

    r_cat = client.get("/m31/critic/catalog")
    assert r_cat.status_code == 200
    assert "critics" in r_cat.json()

    def fake_critic(img, model_name, **kwargs):
        return {
            "model_name": model_name,
            "model_resolved": model_name.split("/")[-1],
            "weights_sha256": "f" * 64 if "yolo11" in model_name else "a" * 64,
            "family": "yolo11_coco" if "yolo11" in model_name else "yolo26s_bdd10",
            "supported_classes": ["car", "truck", "pedestrian"],
            "boxes": [{"box_id": "d0", "xyxy": [50.0, 50.0, 180.0, 160.0], "confidence": 0.91, "class_canonical": "car"}],
        }

    monkeypatch.setattr(server, "_run_single_critic_on_image", fake_critic)

    img = np.zeros((320, 480, 3), dtype=np.uint8)
    ok, enc = cv2.imencode(".jpg", img)
    assert ok
    b64 = base64.b64encode(enc.tobytes()).decode("ascii")

    r_fr = client.post(
        "/m31/critic/audit_frame",
        json={
            "image_base64": b64,
            "image_id": "api_f0",
            "existing_boxes": [],
            "critic_models": ["weights/bdd10_best.pt", "yolo11m.pt"],
            "source_model_name": "weights/bdd10_best.pt",
            "use_mobilesam": False,
        },
    )
    assert r_fr.status_code == 200, r_fr.text
    ca = r_fr.json()["critic_audit"]
    assert ca["tide_counts"]["suspected_missed"] == 1
    assert ca["independence"]["self_referential_warning"] is False

    r_job = client.post(
        "/m31/critic/audit_job",
        json={
            "job_id": 55,
            "frames": [
                {"frame": 0, "file_name": "f0.jpg", "boxes": [{"label": "car", "xyxy": [10, 10, 80, 80]}]},
                {"frame": 1, "file_name": "f1.jpg", "boxes": []},
                {"frame": 2, "file_name": "f2.jpg", "boxes": [{"label": "car", "xyxy": [12, 10, 82, 80]}]},
            ],
        },
    )
    assert r_job.status_code == 200, r_job.text
    assert r_job.json()["temporal_mining"]["summary"]["temporal_gap"] == 1


def test_strict_source_detector_exclusion_and_wbf_objectlab():
    """Source detector in critic_runs must be auto-excluded so it cannot self-confirm its own FP."""
    src_sha = "1" * 64
    indep_sha = "2" * 64
    source_id = {"model_resolved": "bdd10_best.pt", "weights_sha256": src_sha, "family": "yolo26s_bdd10"}

    # CVAT pre-labels produced by bdd10_best.pt: 1 real car + 1 spurious phantom car
    cvat_boxes = [
        {"box_id": "p0", "label": "car", "xyxy": [100, 100, 220, 200], "confidence": 0.92},
        {"box_id": "p_fp", "label": "car", "xyxy": [700, 400, 820, 500], "confidence": 0.78},
    ]
    run_source = {
        "model_name": "weights/bdd10_best.pt",
        "model_resolved": "bdd10_best.pt",
        "weights_sha256": src_sha,
        "family": "yolo26s_bdd10",
        "supported_classes": ["car", "truck", "pedestrian"],
        "boxes": [
            {"box_id": "s0", "xyxy": [100, 100, 220, 200], "confidence": 0.92, "class_canonical": "car"},
            {"box_id": "s1", "xyxy": [700, 400, 820, 500], "confidence": 0.78, "class_canonical": "car"},
        ],
    }
    run_indep = {
        "model_name": "yolo11m.pt",
        "model_resolved": "yolo11m.pt",
        "weights_sha256": indep_sha,
        "family": "yolo11_coco",
        "supported_classes": ["car", "truck", "pedestrian"],
        "boxes": [
            {"box_id": "i0", "xyxy": [102, 101, 219, 199], "confidence": 0.90, "class_canonical": "car"},
            {"box_id": "i_miss", "xyxy": [320, 160, 400, 250], "confidence": 0.84, "class_canonical": "pedestrian"},
        ],
    }

    report = audit_cvat_labels_with_committee(
        image_id="excl_01",
        cvat_boxes=cvat_boxes,
        critic_runs=[run_source, run_indep],
        source_identity=source_id,
    )
    assert report["independence"]["excluded_source_critics"] == ["bdd10_best.pt"]
    assert report["independence"]["effective_committee_size"] == 1
    assert report["independence"]["self_referential_warning"] is False
    assert report["tide_counts"]["suspected_spurious"] == 1
    assert report["candidates"]["suspected_spurious"][0]["box_id"] == "p_fp"
    assert "objectlab_score" in report["candidates"]["suspected_spurious"][0]
    assert report["tide_counts"]["suspected_missed"] == 1
    assert "objectlab_score" in report["candidates"]["suspected_missed"][0]
    assert isinstance(report["objectlab_image_quality"], float)

