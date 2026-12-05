"""Domain-Agnostic Auto-Slice Tagger & 2D Slice Coverage / Weakness Matrix (Slide 5, 9, 10).

Works on ANY CVAT dataset even without BDD100K metadata by deriving condition & object
slices automatically from image pixel statistics and bounding-box geometry, while seamlessly
merging explicit metadata (weather, scene, timeofday) when provided.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

from m31_core.evaluator import box_iou


def tag_image_slices(
    img_bgr: Optional[np.ndarray],
    boxes: Sequence[Dict[str, Any]],
    *,
    image_width: int = 1280,
    image_height: int = 720,
    metadata: Optional[Dict[str, Any]] = None,
    small_side_px: float = 32.0,
    occlusion_iou: float = 0.45,
    crowded_count: int = 12,
) -> Dict[str, Any]:
    """Tag lighting, blur, density, small-object, occlusion, and explicit metadata slices."""
    meta = metadata if isinstance(metadata, dict) else {}

    mean_luma: Optional[float] = None
    std_luma: Optional[float] = None
    lap_var: Optional[float] = None
    if img_bgr is not None and img_bgr.size > 0:
        h, w = img_bgr.shape[:2]
        image_width, image_height = int(w), int(h)
        gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY) if img_bgr.ndim == 3 else img_bgr
        mean_luma = float(np.mean(gray))
        std_luma = float(np.std(gray))
        lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())

    # Lighting condition (explicit metadata timeofday if present, else auto from pixel luma)
    tod = str(meta.get("timeofday") or "").strip().lower()
    if tod in ("night",):
        lighting = "night"
    elif tod in ("dawn/dusk", "dusk", "dawn"):
        lighting = "dusk"
    elif tod in ("daytime", "day"):
        lighting = "day"
    elif mean_luma is not None:
        if mean_luma < 65.0:
            lighting = "night"
        elif mean_luma < 110.0:
            lighting = "dusk"
        else:
            lighting = "day"
    else:
        lighting = "unknown"

    weather = str(meta.get("weather") or "").strip().lower()
    adverse_weather = weather in ("rainy", "snowy", "foggy")
    blurry = bool(lap_var is not None and lap_var < 85.0)
    backlit = bool(std_luma is not None and std_luma >= 72.0 and mean_luma is not None and 70.0 <= mean_luma <= 150.0)

    # Geometric object slices from boxes
    coords: List[List[float]] = []
    n_small = 0
    n_large = 0
    n_edge = 0
    for b in boxes or []:
        xy = b.get("xyxy") or b.get("bbox") or b.get("points")
        if not isinstance(xy, (list, tuple)) or len(xy) != 4:
            continue
        x1, y1, x2, y2 = [float(v) for v in xy]
        bw, bh = x2 - x1, y2 - y1
        if bw <= 0 or bh <= 0:
            continue
        coords.append([x1, y1, x2, y2])
        if min(bw, bh) < small_side_px:
            n_small += 1
        elif min(bw, bh) >= 96.0:
            n_large += 1
        if x1 <= 4.0 or y1 <= 4.0 or x2 >= (image_width - 4.0) or y2 >= (image_height - 4.0):
            n_edge += 1

    n_occluded_pairs = 0
    max_ov = 0.0
    for i in range(len(coords)):
        for j in range(i + 1, len(coords)):
            ov = box_iou(coords[i], coords[j])
            if ov > max_ov:
                max_ov = ov
            if ov >= occlusion_iou:
                n_occluded_pairs += 1

    n_boxes = len(coords)
    flags = {
        "large": n_large > 0,
        "small": n_small > 0,
        "occluded": n_occluded_pairs > 0,
        "blurry": blurry,
        "backlit": backlit,
        "crowded": n_boxes >= crowded_count,
        "adverse_weather": adverse_weather,
        "zero_box": n_boxes == 0,
        "edge_cut": n_edge > 0,
    }

    active_tags = [f"lighting:{lighting}"]
    if weather:
        active_tags.append(f"weather:{weather}")
    for key, val in flags.items():
        if val:
            active_tags.append(f"attr:{key}")

    return {
        "lighting": lighting,
        "weather": weather or "unspecified",
        "flags": flags,
        "tags": active_tags,
        "stats": {
            "n_boxes": n_boxes,
            "n_small": n_small,
            "n_occluded_pairs": n_occluded_pairs,
            "max_overlap_iou": round(max_ov, 4),
            "mean_luma": round(mean_luma, 2) if mean_luma is not None else None,
            "laplacian_var": round(lap_var, 2) if lap_var is not None else None,
        },
    }


def build_slice_matrix(
    records: Sequence[Dict[str, Any]],
    *,
    weak_score_thresh: float = 70.0,
    low_count_thresh: int = 5,
) -> Dict[str, Any]:
    """Build Slide 5 & 9 style 2D Slice Matrix: Lighting (day/dusk/night/adverse_weather) x Object Attributes.

    Each record expects:
      {
        'image_id': str,
        'slice_info': output of tag_image_slices(),
        'quality_score': float [0..100] or None,
        'uncertainty_u': float [0..1] (optional),
        'n_tide_errors': int (optional),
      }
    """
    row_defs = [
        ("day", "Ngày"),
        ("dusk", "Hoàng hôn"),
        ("night", "Đêm"),
        ("adverse_weather", "Mưa / Thời tiết xấu"),
    ]
    col_defs = [
        ("large", "Lớn"),
        ("small", "Nhỏ (<32px)"),
        ("occluded", "Bị che (IoU≥0.45)"),
        ("blurry", "Mờ"),
        ("backlit", "Ngược sáng"),
        ("crowded", "Đông (≥12 box)"),
    ]

    matrix_rows: List[Dict[str, Any]] = []
    weak_slices: List[Dict[str, Any]] = []

    for r_key, r_label in row_defs:
        cells: List[Dict[str, Any]] = []
        for c_key, c_label in col_defs:
            matched = []
            for rec in records:
                si = rec.get("slice_info") or {}
                flags = si.get("flags") or {}
                row_hit = (flags.get("adverse_weather") is True) if r_key == "adverse_weather" else (si.get("lighting") == r_key)
                col_hit = bool(flags.get(c_key))
                if row_hit and col_hit:
                    matched.append(rec)

            n_samples = len(matched)
            scores = [float(m["quality_score"]) for m in matched if m.get("quality_score") is not None]
            uncs = [float(m.get("uncertainty_u", 0.0)) for m in matched]
            errs = [int(m.get("n_tide_errors", 0)) for m in matched]

            mean_score = round(float(np.mean(scores)), 1) if scores else None
            mean_unc = round(float(np.mean(uncs)), 3) if uncs else None
            mean_err = round(float(np.mean(errs)), 2) if errs else 0.0

            is_weak = False
            weak_reasons: List[str] = []
            if n_samples == 0:
                is_weak = True
                weak_reasons.append("zero_coverage")
            else:
                if n_samples < low_count_thresh:
                    is_weak = True
                    weak_reasons.append("sparse_slice")
                if mean_score is not None and mean_score < weak_score_thresh:
                    is_weak = True
                    weak_reasons.append("low_quality_score")
                if mean_unc is not None and mean_unc >= 0.45:
                    is_weak = True
                    weak_reasons.append("high_uncertainty")

            slice_id = f"{r_key}+{c_key}"
            cell = {
                "slice_id": slice_id,
                "row": r_key,
                "col": c_key,
                "label": f"{r_label} + {c_label}",
                "n_samples": n_samples,
                "mean_quality_score": mean_score,
                "mean_uncertainty": mean_unc,
                "mean_tide_errors": mean_err,
                "is_weak": is_weak,
                "weak_reasons": weak_reasons,
            }
            cells.append(cell)
            if is_weak and n_samples > 0:
                weak_slices.append(cell)

        matrix_rows.append({"row_key": r_key, "row_label": r_label, "cells": cells})

    weak_slices.sort(key=lambda c: (c["mean_quality_score"] if c["mean_quality_score"] is not None else 50.0, -(c["mean_uncertainty"] or 0.0)))

    # Compute per-image Relevance R(x) based on membership in weak slices (Slide 5 & 13)
    weak_set = {c["slice_id"] for c in weak_slices}
    per_image_relevance: Dict[str, float] = {}
    per_image_weak_tags: Dict[str, List[str]] = {}
    for rec in records:
        iid = str(rec["image_id"])
        si = rec.get("slice_info") or {}
        flags = si.get("flags") or {}
        hits: List[str] = []
        row_keys = [si.get("lighting", "unknown")]
        if flags.get("adverse_weather"):
            row_keys.append("adverse_weather")
        for rk in row_keys:
            for ck, _ in col_defs:
                sid = f"{rk}+{ck}"
                if flags.get(ck) and sid in weak_set:
                    hits.append(sid)
        # Harder slices (night/dusk/adverse + small/occluded/crowded) get higher relevance R(x)
        hard_bonus = 0.20 if si.get("lighting") in ("night", "dusk") or flags.get("adverse_weather") else 0.0
        attr_bonus = 0.15 * sum(1 for k in ("small", "occluded", "blurry", "crowded") if flags.get(k))
        hit_bonus = min(0.55, 0.25 * len(hits))
        per_image_relevance[iid] = round(min(1.0, 0.10 + hard_bonus + attr_bonus + hit_bonus), 4)
        per_image_weak_tags[iid] = sorted(set(hits))

    return {
        "schema_version": "m31.v2.slice_matrix.v1",
        "n_records": len(records),
        "columns": [{"key": k, "label": lbl} for k, lbl in col_defs],
        "rows": matrix_rows,
        "weak_slices": weak_slices[:12],
        "per_image_relevance": per_image_relevance,
        "per_image_weak_tags": per_image_weak_tags,
    }
