"""Class-aware detection evaluator using pycocotools COCOeval and separate operational edit-units."""

from __future__ import annotations

import contextlib
import io
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
from pycocotools.coco import COCO
from pycocotools.cocoeval import COCOeval


def compute_iou_xyxy(box_a: Sequence[float], box_b: Sequence[float]) -> float:
    """Compute IoU between two [x1, y1, x2, y2] boxes."""
    ax1, ay1, ax2, ay2 = [float(v) for v in box_a]
    bx1, by1, bx2, by2 = [float(v) for v in box_b]

    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)

    iw = max(0.0, ix2 - ix1)
    ih = max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0

    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter
    if union <= 0.0:
        return 0.0
    return inter / union


def match_image_same_class(
    preds: Sequence[Dict[str, Any]],
    gts: Sequence[Dict[str, Any]],
    iou_thresh: float = 0.50,
) -> Dict[str, Any]:
    """Match predictions to ground truth strictly requiring same class label and IoU >= iou_thresh."""
    sorted_preds = sorted(
        list(preds),
        key=lambda item: float(item.get("confidence", 0.0)),
        reverse=True,
    )
    matched_gt_indices = set()
    matched_pairs: List[Tuple[Dict[str, Any], Dict[str, Any], float]] = []
    unmatched_preds: List[Dict[str, Any]] = []

    for pred in sorted_preds:
        p_lbl = str(pred.get("label", "")).strip().lower()
        p_box = pred.get("bbox_xyxy") or pred.get("box") or []
        if len(p_box) != 4:
            unmatched_preds.append(pred)
            continue

        best_iou = 0.0
        best_gt_idx = -1
        for g_idx, gt in enumerate(gts):
            if g_idx in matched_gt_indices:
                continue
            g_lbl = str(gt.get("label", "")).strip().lower()
            if p_lbl != g_lbl:
                continue
            g_box = gt.get("bbox_xyxy") or gt.get("box") or []
            if len(g_box) != 4:
                continue
            iou_val = compute_iou_xyxy(p_box, g_box)
            if iou_val >= iou_thresh and iou_val > best_iou:
                best_iou = iou_val
                best_gt_idx = g_idx

        if best_gt_idx != -1:
            matched_gt_indices.add(best_gt_idx)
            matched_pairs.append((pred, gts[best_gt_idx], best_iou))
        else:
            unmatched_preds.append(pred)

    unmatched_gts = [gt for idx, gt in enumerate(gts) if idx not in matched_gt_indices]
    return {
        "tp": len(matched_pairs),
        "fp": len(unmatched_preds),
        "fn": len(unmatched_gts),
        "matched_pairs": matched_pairs,
        "unmatched_preds": unmatched_preds,
        "unmatched_gts": unmatched_gts,
    }


def compute_coco_ap(
    images_meta: Sequence[Dict[str, Any]],
    preds_by_img: Dict[str, List[Dict[str, Any]]],
    gts_by_img: Dict[str, List[Dict[str, Any]]],
    eval_classes: Sequence[str],
) -> Dict[str, Any]:
    """Compute COCO AP50 and AP50:95 using pycocotools COCOeval with confidence ranking."""
    classes = [str(c).strip().lower() for c in eval_classes]
    cat_to_id = {name: idx + 1 for idx, name in enumerate(classes)}

    coco_images = []
    img_id_to_int: Dict[str, int] = {}
    for idx, meta in enumerate(images_meta, start=1):
        img_id = str(meta["image_id"])
        img_id_to_int[img_id] = idx
        coco_images.append({
            "id": idx,
            "width": int(meta.get("width", 1280)),
            "height": int(meta.get("height", 720)),
            "file_name": img_id,
        })

    gt_annotations = []
    ann_id = 1
    for meta in images_meta:
        img_id = str(meta["image_id"])
        int_id = img_id_to_int[img_id]
        for gt in gts_by_img.get(img_id, []):
            lbl = str(gt.get("label", "")).strip().lower()
            if lbl not in cat_to_id:
                continue
            x1, y1, x2, y2 = [float(v) for v in (gt.get("bbox_xyxy") or gt.get("box"))]
            w = max(0.0, x2 - x1)
            h = max(0.0, y2 - y1)
            if w <= 0.0 or h <= 0.0:
                continue
            gt_annotations.append({
                "id": ann_id,
                "image_id": int_id,
                "category_id": cat_to_id[lbl],
                "bbox": [x1, y1, w, h],
                "area": w * h,
                "iscrowd": int(gt.get("iscrowd", 0)),
            })
            ann_id += 1

    if not gt_annotations:
        return {
            "ap50": None,
            "ap50_95": None,
            "per_class_ap": {c: {"ap50": None, "ap50_95": None} for c in classes},
            "status": "no_gt_annotations",
        }

    dt_annotations = []
    for meta in images_meta:
        img_id = str(meta["image_id"])
        int_id = img_id_to_int[img_id]
        for pred in preds_by_img.get(img_id, []):
            lbl = str(pred.get("label", "")).strip().lower()
            if lbl not in cat_to_id:
                continue
            x1, y1, x2, y2 = [float(v) for v in (pred.get("bbox_xyxy") or pred.get("box"))]
            w = max(0.0, x2 - x1)
            h = max(0.0, y2 - y1)
            if w <= 0.0 or h <= 0.0:
                continue
            dt_annotations.append({
                "image_id": int_id,
                "category_id": cat_to_id[lbl],
                "bbox": [x1, y1, w, h],
                "score": float(pred.get("confidence", 0.0)),
            })

    if not dt_annotations:
        return {
            "ap50": 0.0,
            "ap50_95": 0.0,
            "per_class_ap": {c: {"ap50": 0.0, "ap50_95": 0.0} for c in classes},
            "status": "zero_predictions",
        }

    gt_dataset = {
        "info": {"description": "M31 T-03 COCOeval"},
        "images": coco_images,
        "annotations": gt_annotations,
        "categories": [{"id": cid, "name": name} for name, cid in cat_to_id.items()],
    }

    with contextlib.redirect_stdout(io.StringIO()):
        coco_gt = COCO()
        coco_gt.dataset = gt_dataset
        coco_gt.createIndex()
        coco_dt = coco_gt.loadRes(dt_annotations)
        coco_eval = COCOeval(coco_gt, coco_dt, iouType="bbox")
        coco_eval.evaluate()
        coco_eval.accumulate()
        coco_eval.summarize()

    ap50_95 = round(float(coco_eval.stats[0]), 4) if coco_eval.stats[0] >= 0 else None
    ap50 = round(float(coco_eval.stats[1]), 4) if coco_eval.stats[1] >= 0 else None

    precisions = coco_eval.eval.get("precision")
    per_class_ap: Dict[str, Dict[str, Optional[float]]] = {}
    for k_idx, cls_name in enumerate(classes):
        if precisions is None:
            per_class_ap[cls_name] = {"ap50": None, "ap50_95": None}
            continue
        p_all = precisions[:, :, k_idx, 0, 2]
        valid_all = p_all[p_all > -1]
        p_50 = precisions[0, :, k_idx, 0, 2]
        valid_50 = p_50[p_50 > -1]
        per_class_ap[cls_name] = {
            "ap50": round(float(np.mean(valid_50)), 4) if valid_50.size > 0 else None,
            "ap50_95": round(float(np.mean(valid_all)), 4) if valid_all.size > 0 else None,
        }

    return {
        "ap50": ap50,
        "ap50_95": ap50_95,
        "per_class_ap": per_class_ap,
        "status": "ok",
    }


def compute_operational_edit_units(
    images_meta: Sequence[Dict[str, Any]],
    preds_by_img: Dict[str, List[Dict[str, Any]]],
    gts_by_img: Dict[str, List[Dict[str, Any]]],
    eval_classes: Optional[Sequence[str]] = None,
    iou_thresh: float = 0.50,
) -> Dict[str, Any]:
    """Compute operational edit-unit proxy separately from detection AP/F1 (pre-T-04 proxy)."""
    allowed = {str(c).strip().lower() for c in eval_classes} if eval_classes is not None else None
    clean_tp = 0
    wrong_class_overlap = 0
    fp_delete = 0
    fn_add = 0

    for meta in images_meta:
        img_id = str(meta["image_id"])
        preds = [
            p for p in preds_by_img.get(img_id, [])
            if allowed is None or str(p.get("label", "")).strip().lower() in allowed
        ]
        gts = [
            g for g in gts_by_img.get(img_id, [])
            if allowed is None or str(g.get("label", "")).strip().lower() in allowed
        ]

        same_res = match_image_same_class(preds, gts, iou_thresh=iou_thresh)
        clean_tp += same_res["tp"]

        rem_preds = same_res["unmatched_preds"]
        rem_gts = same_res["unmatched_gts"]
        used_gt = set()
        img_wrong_class = 0

        for pred in rem_preds:
            p_box = pred.get("bbox_xyxy") or pred.get("box") or []
            if len(p_box) != 4:
                continue
            best_iou = 0.0
            best_idx = -1
            for g_idx, gt in enumerate(rem_gts):
                if g_idx in used_gt:
                    continue
                g_box = gt.get("bbox_xyxy") or gt.get("box") or []
                if len(g_box) != 4:
                    continue
                iou_val = compute_iou_xyxy(p_box, g_box)
                if iou_val >= iou_thresh and iou_val > best_iou:
                    best_iou = iou_val
                    best_idx = g_idx
            if best_idx != -1:
                used_gt.add(best_idx)
                img_wrong_class += 1

        wrong_class_overlap += img_wrong_class
        fp_delete += len(rem_preds) - img_wrong_class
        fn_add += len(rem_gts) - img_wrong_class

    total_edits = wrong_class_overlap + fp_delete + fn_add
    n_imgs = max(1, len(images_meta))
    return {
        "metric_kind": "operational_proxy_pre_t04",
        "clean_tp": clean_tp,
        "wrong_class_overlap_relabel": wrong_class_overlap,
        "fp_delete": fp_delete,
        "fn_add": fn_add,
        "total_edit_units": total_edits,
        "mean_edit_units_per_image": round(total_edits / n_imgs, 4),
    }


def evaluate_detection_metrics(
    images_meta: Sequence[Dict[str, Any]],
    preds_by_img: Dict[str, List[Dict[str, Any]]],
    gts_by_img: Dict[str, List[Dict[str, Any]]],
    eval_classes: Iterable[str],
    iou_thresh: float = 0.50,
) -> Dict[str, Any]:
    """Evaluate class-strict TP/FP/FN, per-class/per-scene counts, COCOeval AP, and edit-units."""
    classes = [str(c).strip().lower() for c in eval_classes]
    allowed = set(classes)

    filtered_preds: Dict[str, List[Dict[str, Any]]] = {}
    filtered_gts: Dict[str, List[Dict[str, Any]]] = {}

    per_class: Dict[str, Dict[str, int]] = {
        c: {"gt": 0, "pred": 0, "tp": 0, "fp": 0, "fn": 0} for c in classes
    }
    per_scene: Dict[str, Dict[str, int]] = defaultdict(lambda: {"images": 0, "gt": 0, "pred": 0, "tp": 0, "fp": 0, "fn": 0})

    total_tp = 0
    total_fp = 0
    total_fn = 0

    for meta in images_meta:
        img_id = str(meta["image_id"])
        scene_id = str(meta.get("scene_id", "unknown"))

        img_preds = [
            p for p in preds_by_img.get(img_id, [])
            if str(p.get("label", "")).strip().lower() in allowed
        ]
        img_gts = [
            g for g in gts_by_img.get(img_id, [])
            if str(g.get("label", "")).strip().lower() in allowed
        ]
        filtered_preds[img_id] = img_preds
        filtered_gts[img_id] = img_gts

        for g in img_gts:
            per_class[str(g["label"]).strip().lower()]["gt"] += 1
        for p in img_preds:
            per_class[str(p["label"]).strip().lower()]["pred"] += 1

        match_res = match_image_same_class(img_preds, img_gts, iou_thresh=iou_thresh)
        total_tp += match_res["tp"]
        total_fp += match_res["fp"]
        total_fn += match_res["fn"]

        for pred, _, _ in match_res["matched_pairs"]:
            per_class[str(pred["label"]).strip().lower()]["tp"] += 1
        for pred in match_res["unmatched_preds"]:
            per_class[str(pred["label"]).strip().lower()]["fp"] += 1
        for gt in match_res["unmatched_gts"]:
            per_class[str(gt["label"]).strip().lower()]["fn"] += 1

        sc = per_scene[scene_id]
        sc["images"] += 1
        sc["gt"] += len(img_gts)
        sc["pred"] += len(img_preds)
        sc["tp"] += match_res["tp"]
        sc["fp"] += match_res["fp"]
        sc["fn"] += match_res["fn"]

    precision = round(total_tp / (total_tp + total_fp), 4) if (total_tp + total_fp) > 0 else 0.0
    recall = round(total_tp / (total_tp + total_fn), 4) if (total_tp + total_fn) > 0 else 0.0
    f1 = round(2 * precision * recall / (precision + recall), 4) if (precision + recall) > 0 else 0.0

    coco_res = compute_coco_ap(images_meta, filtered_preds, filtered_gts, classes)
    edit_res = compute_operational_edit_units(
        images_meta, filtered_preds, filtered_gts, eval_classes=classes, iou_thresh=iou_thresh
    )

    return {
        "eval_classes": classes,
        "num_images": len(images_meta),
        "total_gt": sum(st["gt"] for st in per_class.values()),
        "total_pred": sum(st["pred"] for st in per_class.values()),
        "tp": total_tp,
        "fp": total_fp,
        "fn": total_fn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "ap50": coco_res["ap50"],
        "ap50_95": coco_res["ap50_95"],
        "coco_status": coco_res["status"],
        "per_class_ap": coco_res["per_class_ap"],
        "per_class": per_class,
        "per_scene": dict(per_scene),
        "edit_units": edit_res,
    }


def evaluate_dual_scope(
    images_meta: Sequence[Dict[str, Any]],
    preds_by_img: Dict[str, List[Dict[str, Any]]],
    gts_by_img: Dict[str, List[Dict[str, Any]]],
    target_classes: Sequence[str],
    supported_classes: Sequence[str],
    common_classes: Sequence[str],
    iou_thresh: float = 0.50,
) -> Dict[str, Any]:
    """Compare fair common-scope intersection separately from full 10-class scope."""
    target_norm = [str(c).strip().lower() for c in target_classes]
    supported_norm = sorted(set(str(c).strip().lower() for c in supported_classes) & set(target_norm))
    common_norm = [c for c in target_norm if c in set(str(x).strip().lower() for x in common_classes)]
    unsupported = sorted(set(target_norm) - set(supported_norm))

    common_eval = (
        evaluate_detection_metrics(images_meta, preds_by_img, gts_by_img, common_norm, iou_thresh=iou_thresh)
        if common_norm
        else None
    )
    full_eval = evaluate_detection_metrics(
        images_meta, preds_by_img, gts_by_img, target_norm, iou_thresh=iou_thresh
    )

    return {
        "target_classes": target_norm,
        "supported_classes": supported_norm,
        "unsupported_classes": unsupported,
        "has_scope_gap": len(unsupported) > 0,
        "common_scope": common_eval,
        "full_scope": full_eval,
    }
