"""Offline detection evaluator with strict same-class matching and COCOeval AP."""

from __future__ import annotations

import contextlib
import io
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np


def box_iou(first: Sequence[float], second: Sequence[float]) -> float:
    """Compute IoU between two [x1, y1, x2, y2] boxes."""
    ix1 = max(float(first[0]), float(second[0]))
    iy1 = max(float(first[1]), float(second[1]))
    ix2 = min(float(first[2]), float(second[2]))
    iy2 = min(float(first[3]), float(second[3]))
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    area_a = max(0.0, float(first[2]) - float(first[0])) * max(0.0, float(first[3]) - float(first[1]))
    area_b = max(0.0, float(second[2]) - float(second[0])) * max(0.0, float(second[3]) - float(second[1]))
    union = area_a + area_b - inter
    return float(inter / union) if union > 0.0 else 0.0


def _normalize_conf_to_0_1(val: Any) -> float:
    score = float(val if val is not None else 0.0)
    if score > 1.0:
        score = score / 100.0
    return max(0.0, min(1.0, score))


def _compute_cocoeval_ap(
    records: List[Dict[str, Any]],
    all_categories: List[str],
    use_cocoeval: bool = True,
) -> Tuple[Optional[float], Optional[float], str, Optional[str]]:
    """Compute COCOeval AP50 and AP50:95 across confidence-ranked predictions."""
    if not use_cocoeval:
        return None, None, "unavailable", "cocoeval_disabled"

    try:
        from pycocotools.coco import COCO
        from pycocotools.cocoeval import COCOeval
    except Exception as exc:
        return None, None, "unavailable", f"pycocotools_unavailable: {exc}"

    total_gt = sum(len(rec["gts"]) for rec in records)
    if total_gt == 0 or not all_categories:
        return None, None, "unavailable", "no_ground_truth_boxes"

    cat_to_id = {name: idx + 1 for idx, name in enumerate(sorted(all_categories))}
    coco_gt_dict: Dict[str, Any] = {
        "images": [],
        "categories": [{"id": cid, "name": cname} for cname, cid in cat_to_id.items()],
        "annotations": [],
    }
    coco_dets: List[Dict[str, Any]] = []

    ann_id = 1
    for img_idx, rec in enumerate(records, start=1):
        coco_gt_dict["images"].append(
            {
                "id": img_idx,
                "file_name": rec["image_id"],
                "width": int(rec.get("width", 1280)),
                "height": int(rec.get("height", 720)),
            }
        )
        for gt in rec["gts"]:
            x1, y1, x2, y2 = [float(v) for v in gt["box"]]
            w = max(0.0, x2 - x1)
            h = max(0.0, y2 - y1)
            coco_gt_dict["annotations"].append(
                {
                    "id": ann_id,
                    "image_id": img_idx,
                    "category_id": cat_to_id[gt["label"]],
                    "bbox": [x1, y1, w, h],
                    "area": w * h,
                    "iscrowd": int(bool(gt.get("iscrowd", False))),
                }
            )
            ann_id += 1

        for pr in rec["preds"]:
            x1, y1, x2, y2 = [float(v) for v in pr["box"]]
            w = max(0.0, x2 - x1)
            h = max(0.0, y2 - y1)
            coco_dets.append(
                {
                    "image_id": img_idx,
                    "category_id": cat_to_id[pr["label"]],
                    "bbox": [x1, y1, w, h],
                    "score": float(pr["score"]),
                }
            )

    if not coco_dets:
        return 0.0, 0.0, "cocoeval", None

    with contextlib.redirect_stdout(io.StringIO()):
        coco_gt = COCO()
        coco_gt.dataset = coco_gt_dict
        coco_gt.createIndex()
        coco_dt = coco_gt.loadRes(coco_dets)
        evaluator = COCOeval(coco_gt, coco_dt, "bbox")
        evaluator.evaluate()
        evaluator.accumulate()
        evaluator.summarize()

    ap50_95 = float(evaluator.stats[0])
    ap50 = float(evaluator.stats[1])
    if np.isnan(ap50) or ap50 < 0.0:
        return None, None, "unavailable", "cocoeval_nan"
    ap50_pct = round(ap50 * 100.0, 2)
    ap50_95_pct = round(max(0.0, ap50_95) * 100.0, 2) if not np.isnan(ap50_95) else None
    return ap50_pct, ap50_95_pct, "cocoeval", None


def evaluate_detections(
    records: List[Dict[str, Any]],
    *,
    iou_thresh: float = 0.50,
    use_cocoeval: bool = True,
) -> Dict[str, Any]:
    """Evaluate object detection with strict same-class matching and COCOeval AP.

    Each item in `records` must contain:
      - image_id: str
      - width, height: int (optional, defaults 1280x720 for COCO metadata)
      - gts: list of {"label": str, "box": [x1, y1, x2, y2], "iscrowd": bool (opt)}
      - preds: list of {"label": str, "box": [x1, y1, x2, y2], "score": float}
      - latency_ms: float (optional)
    """
    class_stats: Dict[str, Dict[str, Any]] = {}
    latencies: List[float] = []
    worst_cases: List[Dict[str, Any]] = []
    total_gt = 0
    total_pred = 0
    normalized_records: List[Dict[str, Any]] = []

    def ensure_cls(lbl: str) -> Dict[str, Any]:
        if lbl not in class_stats:
            class_stats[lbl] = {"gt": 0, "pred": 0, "tp": 0, "fp": 0, "fn": 0, "ious": []}
        return class_stats[lbl]

    for rec in records:
        img_id = str(rec["image_id"])
        lat_ms = float(rec.get("latency_ms", 0.0))
        latencies.append(lat_ms)

        gts = [
            {
                "label": str(g["label"]).strip().lower(),
                "box": [float(v) for v in g["box"]],
                "iscrowd": bool(g.get("iscrowd", False)),
            }
            for g in rec.get("gts", [])
            if len(g.get("box", [])) == 4
        ]
        preds = [
            {
                "label": str(p["label"]).strip().lower(),
                "box": [float(v) for v in p["box"]],
                "score": _normalize_conf_to_0_1(p.get("score", 0.0)),
            }
            for p in rec.get("preds", [])
            if len(p.get("box", [])) == 4
        ]
        # Rank predictions by confidence descending before 1-1 greedy matching.
        preds.sort(key=lambda item: item["score"], reverse=True)

        normalized_records.append(
            {
                "image_id": img_id,
                "width": int(rec.get("width", 1280)),
                "height": int(rec.get("height", 720)),
                "gts": gts,
                "preds": preds,
            }
        )

        total_gt += len(gts)
        total_pred += len(preds)
        for g in gts:
            ensure_cls(g["label"])["gt"] += 1

        matched_gt_indices = set()
        img_tp = 0
        img_fp = 0

        for p in preds:
            p_lbl = p["label"]
            st = ensure_cls(p_lbl)
            st["pred"] += 1

            best_iou = 0.0
            best_gt_idx = -1
            for g_idx, g in enumerate(gts):
                if g_idx in matched_gt_indices:
                    continue
                # Strict same-class condition: class mismatch CANNOT become TP.
                if g["label"] != p_lbl:
                    continue
                iou_val = box_iou(p["box"], g["box"])
                if iou_val > best_iou:
                    best_iou = iou_val
                    best_gt_idx = g_idx

            if best_iou >= iou_thresh and best_gt_idx != -1:
                matched_gt_indices.add(best_gt_idx)
                st["tp"] += 1
                st["ious"].append(best_iou)
                img_tp += 1
            else:
                st["fp"] += 1
                img_fp += 1

        img_fn = 0
        for g_idx, g in enumerate(gts):
            if g_idx not in matched_gt_indices:
                ensure_cls(g["label"])["fn"] += 1
                img_fn += 1

        if (img_fn + img_fp) > 0 and len(worst_cases) < 5:
            worst_cases.append(
                {
                    "image": img_id,
                    "gt_count": len(gts),
                    "pred_count": len(preds),
                    "false_positives": img_fp,
                    "false_negatives": img_fn,
                    "latency_ms": round(lat_ms, 1),
                }
            )

    all_tp = sum(st["tp"] for st in class_stats.values())
    all_fp = sum(st["fp"] for st in class_stats.values())
    all_fn = sum(st["fn"] for st in class_stats.values())

    precision = round(all_tp / (all_tp + all_fp) * 100.0, 1) if (all_tp + all_fp) > 0 else 0.0
    recall = round(all_tp / (all_tp + all_fn) * 100.0, 1) if (all_tp + all_fn) > 0 else 0.0
    f1 = round(2.0 * precision * recall / (precision + recall), 1) if (precision + recall) > 0 else 0.0

    all_ious = [val for st in class_stats.values() for val in st["ious"]]
    mean_iou = round(float(np.mean(all_ious)) * 100.0, 1) if all_ious else 0.0

    ap50_pct, ap50_95_pct, ap_status, ap_reason = _compute_cocoeval_ap(
        normalized_records,
        list(class_stats.keys()),
        use_cocoeval=use_cocoeval,
    )

    mean_lat = round(float(np.mean(latencies)), 1) if latencies else 0.0
    fps = round(1000.0 / max(1.0, mean_lat), 1)

    per_class_table = []
    for cls_name, st in sorted(class_stats.items()):
        c_tp, c_fp, c_fn = st["tp"], st["fp"], st["fn"]
        c_prec = round(c_tp / (c_tp + c_fp) * 100.0, 1) if (c_tp + c_fp) > 0 else 0.0
        c_rec = round(c_tp / (c_tp + c_fn) * 100.0, 1) if (c_tp + c_fn) > 0 else 0.0
        c_iou = round(float(np.mean(st["ious"])) * 100.0, 1) if st["ious"] else 0.0
        per_class_table.append(
            {
                "class": cls_name,
                "gt": st["gt"],
                "pred": st["pred"],
                "tp": c_tp,
                "fp": c_fp,
                "fn": c_fn,
                "precision_pct": c_prec,
                "recall_pct": c_rec,
                "mean_iou_pct": c_iou,
            }
        )

    return {
        "metrics": {
            "total_images": len(records),
            "total_gt": total_gt,
            "total_pred": total_pred,
            "tp": all_tp,
            "fp": all_fp,
            "fn": all_fn,
            "precision_pct": precision,
            "recall_pct": recall,
            "f1_pct": f1,
            "map50_pct": ap50_pct,
            "ap50_95_pct": ap50_95_pct,
            "ap_status": ap_status,
            "ap_reason": ap_reason,
            "mean_iou_pct": mean_iou,
            "mean_latency_ms": mean_lat,
            "fps_equivalent": fps,
        },
        "per_class": per_class_table,
        "worst_cases": worst_cases,
    }
