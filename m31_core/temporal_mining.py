"""Video / Sequence Temporal Inconsistency Mining (Slide 8, 15, 16).

Detects annotation or detector temporal inconsistencies across ordered CVAT frames
without requiring Ground Truth or heavy external trackers:
  - temporal_gap      : object stably present at t-1 and t+1, missing at t (includes interpolated box)
  - temporal_flicker  : isolated single-frame box at t absent at both t-1 and t+1
  - bbox_jump         : sudden abnormal centroid/size jump at t relative to smooth t-1 -> t+1 trajectory
  - class_flip        : label flips for a single frame t inside a consistent track (A -> B -> A)
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from m31_core.evaluator import box_iou
from m31_core.label_critic import normalize_ontology_label


def _center_wh(xyxy: Sequence[float]) -> Tuple[float, float, float, float]:
    x1, y1, x2, y2 = [float(v) for v in xyxy]
    w = max(1e-3, x2 - x1)
    h = max(1e-3, y2 - y1)
    return (x1 + x2) * 0.5, (y1 + y2) * 0.5, w, h


def _interp_box(a: Sequence[float], b: Sequence[float]) -> List[float]:
    return [round(0.5 * (float(a[i]) + float(b[i])), 2) for i in range(4)]


def _match_boxes(
    boxes_a: Sequence[Dict[str, Any]],
    boxes_b: Sequence[Dict[str, Any]],
    *,
    iou_thresh: float = 0.35,
    require_same_class: bool = False,
) -> Tuple[List[Tuple[int, int, float]], List[int], List[int]]:
    """Greedy maximum-IoU bipartite matching between two frame box lists."""
    pairs: List[Tuple[float, int, int]] = []
    for i, ba in enumerate(boxes_a):
        for j, bb in enumerate(boxes_b):
            if require_same_class and ba["label"] != bb["label"]:
                continue
            ov = box_iou(ba["xyxy"], bb["xyxy"])
            if ov >= iou_thresh:
                pairs.append((ov, i, j))
    pairs.sort(key=lambda x: x[0], reverse=True)
    used_a, used_b = set(), set()
    matches: List[Tuple[int, int, float]] = []
    for ov, i, j in pairs:
        if i in used_a or j in used_b:
            continue
        used_a.add(i)
        used_b.add(j)
        matches.append((i, j, ov))
    unmatched_a = [i for i in range(len(boxes_a)) if i not in used_a]
    unmatched_b = [j for j in range(len(boxes_b)) if j not in used_b]
    return matches, unmatched_a, unmatched_b


def mine_temporal_inconsistencies(
    frames: Sequence[Dict[str, Any]],
    *,
    match_iou: float = 0.35,
    gap_iou: float = 0.35,
    jump_center_ratio: float = 0.55,
    jump_area_ratio: float = 2.1,
    context_radius: int = 2,
) -> Dict[str, Any]:
    """Analyze ordered frame annotations for temporal anomalies and produce clip review queue."""
    ordered = sorted(frames, key=lambda f: int(f.get("frame", 0)))
    norm_frames: List[Dict[str, Any]] = []
    for f in ordered:
        fnum = int(f.get("frame", 0))
        boxes_out: List[Dict[str, Any]] = []
        for idx, b in enumerate(f.get("boxes") or []):
            xyxy = b.get("xyxy") or b.get("bbox") or b.get("points")
            if not isinstance(xyxy, (list, tuple)) or len(xyxy) != 4:
                continue
            x1, y1, x2, y2 = [float(v) for v in xyxy]
            if x2 <= x1 or y2 <= y1:
                continue
            boxes_out.append(
                {
                    "box_id": str(b.get("box_id") or f"f{fnum}_b{idx}"),
                    "label": normalize_ontology_label(b.get("label") or b.get("class_canonical")),
                    "raw_label": str(b.get("label") or b.get("class_canonical") or "unknown"),
                    "xyxy": [round(x1, 2), round(y1, 2), round(x2, 2), round(y2, 2)],
                }
            )
        norm_frames.append(
            {
                "frame": fnum,
                "file_name": str(f.get("file_name") or f"frame_{fnum}.jpg"),
                "boxes": boxes_out,
            }
        )

    anomalies: List[Dict[str, Any]] = []
    counts = {"temporal_gap": 0, "temporal_flicker": 0, "bbox_jump": 0, "class_flip": 0}
    per_frame_scores: Dict[int, float] = {f["frame"]: 0.0 for f in norm_frames}

    if len(norm_frames) < 3:
        return {
            "schema_version": "m31.v2.temporal_mining.v1",
            "n_frames_analyzed": len(norm_frames),
            "summary": {**counts, "total_anomalies": 0},
            "anomalies": [],
            "clip_review_queue": [],
            "frame_temporal_scores": per_frame_scores,
            "note": "Cần tối thiểu 3 frame liên tiếp để phát hiện bất thường chuỗi thời gian [t-1, t, t+1].",
        }

    min_frame = norm_frames[0]["frame"]
    max_frame = norm_frames[-1]["frame"]

    for idx in range(1, len(norm_frames) - 1):
        prev_f = norm_frames[idx - 1]
        curr_f = norm_frames[idx]
        next_f = norm_frames[idx + 1]

        # Skip non-adjacent jumps if frame numbers are far apart (> 3 frames gap)
        if (curr_f["frame"] - prev_f["frame"]) > 3 or (next_f["frame"] - curr_f["frame"]) > 3:
            continue

        m_prev_curr, unm_prev, unm_curr_from_prev = _match_boxes(prev_f["boxes"], curr_f["boxes"], iou_thresh=match_iou)
        m_curr_next, unm_curr_from_next, unm_next = _match_boxes(curr_f["boxes"], next_f["boxes"], iou_thresh=match_iou)

        prev_to_curr = {i: (j, ov) for i, j, ov in m_prev_curr}
        curr_to_prev = {j: (i, ov) for i, j, ov in m_prev_curr}
        curr_to_next = {j: (k, ov) for j, k, ov in m_curr_next}

        win = [max(min_frame, curr_f["frame"] - context_radius), min(max_frame, curr_f["frame"] + context_radius)]

        # 1) Temporal Gap: unmatched box in t-1 matches unmatched box in t+1 (same class & spatial continuity)
        unm_prev_boxes = [prev_f["boxes"][i] for i in unm_prev]
        unm_next_boxes = [next_f["boxes"][k] for k in unm_next]
        gap_matches, _, _ = _match_boxes(unm_prev_boxes, unm_next_boxes, iou_thresh=gap_iou, require_same_class=True)
        for gi, gk, gov in gap_matches:
            b_prev = unm_prev_boxes[gi]
            b_next = unm_next_boxes[gk]
            interp = _interp_box(b_prev["xyxy"], b_next["xyxy"])
            # Double check current frame truly has no overlapping box near interpolated location
            if any(box_iou(interp, cb["xyxy"]) >= 0.18 for cb in curr_f["boxes"]):
                continue
            sev = round(min(1.0, 0.65 + 0.35 * gov), 3)
            anomalies.append(
                {
                    "anomaly_type": "temporal_gap",
                    "frame": curr_f["frame"],
                    "file_name": curr_f["file_name"],
                    "clip_window": win,
                    "label": b_prev["raw_label"],
                    "suggested_xyxy": interp,
                    "severity": sev,
                    "reason": f"Mất box '{b_prev['raw_label']}' ở frame {curr_f['frame']} (có mặt liên tục ở F.{prev_f['frame']} & F.{next_f['frame']}, IoU={gov:.2f}).",
                }
            )
            counts["temporal_gap"] += 1

        # 2) Temporal Flicker: box at frame t unmatched in BOTH t-1 and t+1
        isolated_curr = set(unm_curr_from_prev) & set(unm_curr_from_next)
        for j in sorted(isolated_curr):
            cb = curr_f["boxes"][j]
            anomalies.append(
                {
                    "anomaly_type": "temporal_flicker",
                    "frame": curr_f["frame"],
                    "file_name": curr_f["file_name"],
                    "clip_window": win,
                    "box_id": cb["box_id"],
                    "label": cb["raw_label"],
                    "xyxy": cb["xyxy"],
                    "severity": 0.70,
                    "reason": f"Box '{cb['raw_label']}' chỉ lóe đúng 1 frame {curr_f['frame']} (không có ở F.{prev_f['frame']} và F.{next_f['frame']}) — nghi nhiễu FP.",
                }
            )
            counts["temporal_flicker"] += 1

        # 3) Class Flip & Bbox Jump inside continuous 3-frame tracks (t-1 -> t -> t+1)
        for j, (i_prev, ov_pc) in curr_to_prev.items():
            if j not in curr_to_next:
                continue
            k_next, ov_cn = curr_to_next[j]
            b_prev = prev_f["boxes"][i_prev]
            b_curr = curr_f["boxes"][j]
            b_next = next_f["boxes"][k_next]

            # Class Flip: A -> B -> A
            if b_prev["label"] == b_next["label"] and b_curr["label"] != b_prev["label"]:
                anomalies.append(
                    {
                        "anomaly_type": "class_flip",
                        "frame": curr_f["frame"],
                        "file_name": curr_f["file_name"],
                        "clip_window": win,
                        "box_id": b_curr["box_id"],
                        "label": b_curr["raw_label"],
                        "expected_label": b_prev["raw_label"],
                        "xyxy": b_curr["xyxy"],
                        "severity": 0.85,
                        "reason": f"Đổi nhãn bất thường ở F.{curr_f['frame']}: '{b_prev['raw_label']}' → '{b_curr['raw_label']}' → '{b_next['raw_label']}'.",
                    }
                )
                counts["class_flip"] += 1

            # Bbox Jump: t deviates sharply from midpoint of (t-1, t+1) while t-1 & t+1 are close
            interp = _interp_box(b_prev["xyxy"], b_next["xyxy"])
            cx_i, cy_i, w_i, h_i = _center_wh(interp)
            cx_c, cy_c, w_c, h_c = _center_wh(b_curr["xyxy"])
            diag = max(12.0, (w_i * w_i + h_i * h_i) ** 0.5)
            disp_ratio = (((cx_c - cx_i) ** 2 + (cy_c - cy_i) ** 2) ** 0.5) / diag
            area_i = w_i * h_i
            area_c = w_c * h_c
            area_ratio = max(area_c / max(1.0, area_i), area_i / max(1.0, area_c))
            prev_next_iou = box_iou(b_prev["xyxy"], b_next["xyxy"])
            if prev_next_iou >= 0.45 and (disp_ratio >= jump_center_ratio or area_ratio >= jump_area_ratio):
                sev = round(min(1.0, 0.55 + 0.3 * min(1.5, disp_ratio) + 0.15 * min(2.0, area_ratio - 1.0)), 3)
                anomalies.append(
                    {
                        "anomaly_type": "bbox_jump",
                        "frame": curr_f["frame"],
                        "file_name": curr_f["file_name"],
                        "clip_window": win,
                        "box_id": b_curr["box_id"],
                        "label": b_curr["raw_label"],
                        "xyxy": b_curr["xyxy"],
                        "suggested_xyxy": interp,
                        "severity": sev,
                        "reason": f"Box '{b_curr['raw_label']}' nhảy vị trí/kích thước bất thường tại F.{curr_f['frame']} (lệch tâm {disp_ratio:.2f}, tỉ lệ diện tích {area_ratio:.2f}×).",
                    }
                )
                counts["bbox_jump"] += 1

    # Aggregate frame-level scores and build prioritized Clip Review Queue (Slide 16)
    by_frame: Dict[int, List[Dict[str, Any]]] = {}
    for a in anomalies:
        fnum = int(a["frame"])
        by_frame.setdefault(fnum, []).append(a)
        per_frame_scores[fnum] = round(min(1.0, max(per_frame_scores.get(fnum, 0.0), float(a["severity"]))), 4)

    clip_queue: List[Dict[str, Any]] = []
    for fnum, items in by_frame.items():
        items.sort(key=lambda x: x["severity"], reverse=True)
        reasons = sorted(set(x["anomaly_type"] for x in items))
        clip_queue.append(
            {
                "frame": fnum,
                "file_name": items[0]["file_name"],
                "clip_window": items[0]["clip_window"],
                "n_anomalies": len(items),
                "reasons": reasons,
                "top_reason": items[0]["reason"],
                "priority_score": round(min(1.0, items[0]["severity"] + 0.08 * (len(items) - 1)), 3),
            }
        )
    clip_queue.sort(key=lambda x: (-x["priority_score"], x["frame"]))
    for rank, row in enumerate(clip_queue, start=1):
        row["rank"] = rank

    return {
        "schema_version": "m31.v2.temporal_mining.v1",
        "n_frames_analyzed": len(norm_frames),
        "summary": {**counts, "total_anomalies": len(anomalies)},
        "anomalies": anomalies,
        "clip_review_queue": clip_queue,
        "frame_temporal_scores": per_frame_scores,
    }
