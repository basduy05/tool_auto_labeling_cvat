"""Unit & API tests for Phase B: Embedding Dedup, Anti-Leakage Gate, Auto-Slice Matrix, and Mining Queue P(x)."""

from __future__ import annotations

import cv2
import numpy as np
from fastapi.testclient import TestClient

import server
from m31_core.embedding_mining import (
    check_grouped_split_leakage,
    compute_dhash64,
    deduplicate_and_score_novelty,
    extract_image_embedding,
)
from m31_core.mining_queue import build_mining_queue, estimate_annotation_cost_units
from m31_core.slice_eval import build_slice_matrix, tag_image_slices


def _synthetic_img(seed: int, brightness: int = 120) -> np.ndarray:
    rng = np.random.default_rng(seed)
    img = np.full((240, 320, 3), brightness, dtype=np.uint8)
    for _ in range(12):
        x1, y1 = int(rng.integers(0, 260)), int(rng.integers(0, 180))
        x2, y2 = x1 + int(rng.integers(20, 60)), y1 + int(rng.integers(20, 60))
        col = tuple(int(v) for v in rng.integers(10, 245, size=3))
        cv2.rectangle(img, (x1, y1), (x2, y2), col, -1)
    return img


def test_embedding_dedup_and_anti_leakage_gate():
    im_a = _synthetic_img(1, 140)
    im_a_dup = np.clip(im_a.astype(np.int16) + 1, 0, 255).astype(np.uint8)
    im_b = _synthetic_img(99, 40)

    items = []
    for iid, im in (("a1", im_a), ("a2_dup", im_a_dup), ("b1", im_b)):
        emb, backend = extract_image_embedding(im, backend="fast_descriptor")
        assert backend == "fast_descriptor"
        items.append({"image_id": iid, "embedding": emb, "dhash": compute_dhash64(im)})

    dedup = deduplicate_and_score_novelty(items, cosine_thresh=0.95, dhash_hamming_thresh=4)
    assert dedup["n_total"] == 3
    assert dedup["n_duplicates"] == 1
    assert dedup["n_unique"] == 2

    # Anti-leakage: session group leak AND cross-split visual duplicate leak must both be caught!
    leak_res = check_grouped_split_leakage(
        [
            {"image_id": "a1", "file_name": "trip01_frame_0001.jpg", "split": "train", "embedding": items[0]["embedding"], "dhash": items[0]["dhash"]},
            {"image_id": "a2_dup", "file_name": "trip01_frame_0002.jpg", "split": "test", "embedding": items[1]["embedding"], "dhash": items[1]["dhash"]},
            {"image_id": "b1", "file_name": "trip02_frame_0001.jpg", "split": "val", "embedding": items[2]["embedding"], "dhash": items[2]["dhash"]},
        ]
    )
    assert leak_res["passed"] is False
    assert leak_res["group_leakage_count"] == 1
    assert leak_res["cross_split_duplicate_count"] == 1


def test_auto_slice_matrix_and_mining_queue_guardrails():
    dark_img = _synthetic_img(7, 30)
    bright_img = _synthetic_img(8, 190)

    # Dark image with small & overlapping boxes
    s_dark = tag_image_slices(
        dark_img,
        [
            {"xyxy": [10, 10, 30, 28]},     # small < 32px
            {"xyxy": [12, 12, 32, 30]},     # overlapping IoU > 0.45
        ],
    )
    assert s_dark["lighting"] == "night"
    assert s_dark["flags"]["small"] is True
    assert s_dark["flags"]["occluded"] is True

    s_day = tag_image_slices(bright_img, [{"xyxy": [40, 40, 200, 180]}])
    assert s_day["lighting"] == "day"
    assert s_day["flags"]["large"] is True

    mat = build_slice_matrix(
        [
            {"image_id": "d1", "slice_info": s_dark, "quality_score": 45.0, "uncertainty_u": 0.75},
            {"image_id": "b1", "slice_info": s_day, "quality_score": 92.0, "uncertainty_u": 0.10},
        ]
    )
    assert len(mat["weak_slices"]) >= 1
    assert mat["per_image_relevance"]["d1"] > mat["per_image_relevance"]["b1"]

    # Mining Queue: suppresses duplicate, enforces temporal spacing & exploration reserve
    cands = [
        {"image_id": f"f{i}", "file_name": f"f{i}.jpg", "session_id": "s1", "frame": i,
         "uncertainty_u": 0.9 - 0.04 * i, "novelty_n": 0.8, "relevance_r": 0.7,
         "cost_c": estimate_annotation_cost_units(n_boxes=4), "is_duplicate": (i == 0),
         "primary_slice": "night+small" if i % 2 == 0 else "day+large", "weak_tags": ["night+small"] if i % 2 == 0 else []}
        for i in range(14)
    ]
    q = build_mining_queue(cands, budget_count=5, exploration_pct=0.20, temporal_spacing=2, max_slice_share=0.65)
    assert q["summary"]["duplicates_suppressed"] == 1
    assert q["summary"]["selected_total"] <= 5
    assert q["summary"]["selected_exploration"] >= 1
    sel_frames = sorted(r["frame"] for r in q["selected_batch"])
    assert all(sel_frames[k + 1] - sel_frames[k] >= 2 for k in range(len(sel_frames) - 1))


def test_mining_endpoints_and_hub_ui():
    client = TestClient(server.app)
    r_hub = client.get("/hub")
    assert r_hub.status_code == 200
    assert "btn-run-mining" in r_hub.text

    # Create a widget job batch and run /m31/mining/analyze_batch on it
    r_job = client.post(
        "/m31/job/audit_batch",
        json={
            "job_id": 108,
            "scope_id": "bdd10",
            "baseline": "r2",
            "frames": [
                {"frame": i, "file_name": f"clipA_frame_{i:04d}.jpg", "image_width": 640, "image_height": 480,
                 "boxes": [{"label": "car", "xyxy": [20 + i * 5, 20, 120 + i * 5, 110], "confidence": 0.8}]}
                for i in range(6)
            ],
        },
    )
    assert r_job.status_code == 200
    bid = r_job.json()["batch_id"]

    r_mine = client.post("/m31/mining/analyze_batch", json={"batch_id": bid, "budget_pct": 50, "exploration_pct": 20})
    assert r_mine.status_code == 200, r_mine.text
    md = r_mine.json()
    assert md["deduplication"]["n_total"] == 6
    assert "rows" in md["slice_matrix"]
    assert len(md["mining_queue"]["selected_batch"]) >= 1

    r_leak = client.post(
        "/m31/mining/check_split_leakage",
        json={
            "records": [
                {"image_id": "x1", "file_name": "sessA_0001.jpg", "split": "train"},
                {"image_id": "x2", "file_name": "sessA_0002.jpg", "split": "test"},
            ]
        },
    )
    assert r_leak.status_code == 200
    assert r_leak.json()["passed"] is False
    assert r_leak.json()["group_leakage_count"] == 1


def test_mining_queue_no_cost_paradox_and_ppal_rare_class_boost():
    """High-error frames must outrank low-error frames, and PPAL rare classes must boost P(x)."""
    high_err_cost = estimate_annotation_cost_units(n_boxes=6, expected_edit_burden=14.0)
    low_err_cost = estimate_annotation_cost_units(n_boxes=6, expected_edit_burden=1.0)
    q1 = build_mining_queue(
        [
            {
                "image_id": "low_err",
                "uncertainty_u": 0.20,
                "novelty_n": 0.50,
                "relevance_r": 0.50,
                "expected_edit_burden": 1.0,
                "cost_c": low_err_cost,
                "primary_slice": "day+normal",
            },
            {
                "image_id": "high_err",
                "uncertainty_u": 0.85,
                "novelty_n": 0.50,
                "relevance_r": 0.50,
                "expected_edit_burden": 14.0,
                "cost_c": high_err_cost,
                "primary_slice": "day+normal",
            },
        ],
        budget_count=2,
        exploration_pct=0.0,
        temporal_spacing=0,
    )
    by_id = {row["sample"]: row for row in q1["selected_batch"]}
    assert by_id["high_err"]["P"] > by_id["low_err"]["P"]

    same_cost = estimate_annotation_cost_units(n_boxes=3, expected_edit_burden=2.0)
    q2 = build_mining_queue(
        [
            {
                "image_id": "car_only",
                "uncertainty_u": 0.50,
                "novelty_n": 0.50,
                "relevance_r": 0.40,
                "cost_c": same_cost,
                "categories": ["car", "car", "car"],
                "primary_slice": "day+normal",
            },
            {
                "image_id": "with_rider",
                "uncertainty_u": 0.50,
                "novelty_n": 0.50,
                "relevance_r": 0.40,
                "cost_c": same_cost,
                "categories": ["car", "rider"],
                "primary_slice": "day+normal",
            },
        ],
        budget_count=2,
        exploration_pct=0.0,
        temporal_spacing=0,
    )
    by_id_2 = {row["sample"]: row for row in q2["selected_batch"]}
    assert by_id_2["with_rider"]["ppal_diff_mult"] > by_id_2["car_only"]["ppal_diff_mult"]
    assert by_id_2["with_rider"]["P"] > by_id_2["car_only"]["P"]

