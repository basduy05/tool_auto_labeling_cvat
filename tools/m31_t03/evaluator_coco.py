"""Class-strict detection evaluator (0..100% matching m31_core/evaluator.py) + dual-scope, slice & edit-units proxy for T-03."""

from __future__ import annotations

import contextlib
import io
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence

import numpy as np
from pycocotools.coco import COCO
from pycocotools.cocoeval import COCOeval

from m31_core.evaluator import box_iou as compute_iou_xyxy


def normalize_box_items(items: Sequence[Dict[str, Any]], *, is_prediction: bool = False) -> List[Dict[str, Any]]:
    """Adapt either m31.prediction.v1 boxes or flat evaluation dicts into uniform box records."""
    normalized: List[Dict[str, Any]] = []
    for item in items:
        label = str(item.get("class_canonical", item.get("label", ""))).strip().lower()
        coords = item.get("xyxy") or item.get("bbox_xyxy") or item.get("box") or []
        if len(coords) != 4:
            continue
        x1, y1, x2, y2 = [float(v) for v in coords]
        if (x2 - x1) <= 0.0 or (y2 - y1) <= 0.0:
            continue
        rec: Dict[str, Any] = {
            "label": label,
            "xyxy": [x1, y1, x2, y2],
        }
        if is_prediction:
            rec["confidence"] = float(item.get("confidence", item.get("score", 0.0)))
        else:
            rec["iscrowd"] = int(item.get("iscrowd", 0))
        normalized.append(rec)
    return normalized


def predictions_dict_from_records(records: Iterable[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """Extract normalized prediction boxes keyed by image_id from m31.prediction.v1 records."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for rec in records:
        img_id = str(rec["image_id"])
        raw_boxes = rec.get("boxes") if "boxes" in rec else rec.get("detections", [])
        out[img_id] = normalize_box_items(raw_boxes or [], is_prediction=True)
    return out


def _filter_positive_gts(gts: Sequence[Dict[str, Any]]) -> tuple[List[Dict[str, Any]], int]:
    """Filter nonpositive-extent GT boxes consistently across COCOeval and TP/FP/FN counts."""
    valid: List[Dict[str, Any]] = []
    ignored = 0
    for g in gts:
        coords = g.get("xyxy") or g.get("bbox_xyxy") or g.get("box") or []
        if len(coords) != 4:
            ignored += 1
            continue
        x1, y1, x2, y2 = [float(v) for v in coords]
        if (x2 - x1) <= 0.0 or (y2 - y1) <= 0.0:
            ignored += 1
            continue
        valid.append({
            "label": str(g.get("label", "")).strip().lower(),
            "xyxy": [x1, y1, x2, y2],
            "iscrowd": int(g.get("iscrowd", 0)),
        })
    return valid, ignored


def match_image_same_class(
    preds: Sequence[Dict[str, Any]],
    gts: Sequence[Dict[str, Any]],
    iou_thresh: float = 0.50,
) -> Dict[str, Any]:
    """Match predictions to ground truth requiring identical canonical class and IoU >= iou_thresh."""
    sorted_preds = sorted(
        list(preds),
        key=lambda item: float(item.get("confidence", item.get("score", 0.0))),
        reverse=True,
    )
    matched_gt_indices = set()
    matched_pairs = []
    unmatched_preds = []

    for pred in sorted_preds:
        p_lbl = str(pred.get("class_canonical", pred.get("label", ""))).strip().lower()
        p_box = pred.get("xyxy") or pred.get("bbox_xyxy") or pred.get("box") or []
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
            g_box = gt.get("xyxy") or gt.get("bbox_xyxy") or gt.get("box") or []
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
    """Compute COCOeval AP50 and AP50:95 in percentage scale (0..100)."""
    classes = [str(c).strip().lower() for c in eval_classes]
    cat_to_id = {name: idx + 1 for idx, name in enumerate(classes)}
    id_to_cat = {idx + 1: name for idx, name in enumerate(classes)}

    coco_images = []
    img_id_to_int: Dict[str, int] = {}
    for idx, meta in enumerate(images_meta, start=1):
        img_id = str(meta["image_id"])
        img_id_to_int[img_id] = idx
        coco_images.append({
            "id": idx,
            "width": int(meta["width"]),
            "height": int(meta["height"]),
            "file_name": img_id,
        })

    gt_annotations = []
    gt_count_by_class: Dict[str, int] = {c: 0 for c in classes}
    ann_id = 1
    for meta in images_meta:
        img_id = str(meta["image_id"])
        int_id = img_id_to_int[img_id]
        for gt in gts_by_img.get(img_id, []):
            lbl = str(gt.get("label", "")).strip().lower()
            if lbl not in cat_to_id:
                continue
            coords = gt.get("xyxy") or gt.get("bbox_xyxy") or gt.get("box") or []
            x1, y1, x2, y2 = [float(v) for v in coords]
            w, h = x2 - x1, y2 - y1
            if w <= 0.0 or h <= 0.0:
                continue
            gt_count_by_class[lbl] += 1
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
            "ap50_pct": None,
            "ap50_95_pct": None,
            "per_class_ap": {c: {"ap50_pct": None, "ap50_95_pct": None} for c in classes},
            "status": "no_gt_annotations",
        }

    dt_annotations = []
    for meta in images_meta:
        img_id = str(meta["image_id"])
        int_id = img_id_to_int[img_id]
        for pred in preds_by_img.get(img_id, []):
            lbl = str(pred.get("class_canonical", pred.get("label", ""))).strip().lower()
            if lbl not in cat_to_id:
                continue
            coords = pred.get("xyxy") or pred.get("bbox_xyxy") or pred.get("box") or []
            x1, y1, x2, y2 = [float(v) for v in coords]
            w, h = x2 - x1, y2 - y1
            if w <= 0.0 or h <= 0.0:
                continue
            dt_annotations.append({
                "image_id": int_id,
                "category_id": cat_to_id[lbl],
                "bbox": [x1, y1, w, h],
                "score": float(pred.get("confidence", pred.get("score", 0.0))),
            })

    if not dt_annotations:
        return {
            "ap50_pct": 0.0,
            "ap50_95_pct": 0.0,
            "per_class_ap": {
                c: {
                    "ap50_pct": 0.0 if gt_count_by_class[c] > 0 else None,
                    "ap50_95_pct": 0.0 if gt_count_by_class[c] > 0 else None,
                }
                for c in classes
            },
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

    ap50_95_pct = round(float(coco_eval.stats[0]) * 100.0, 2) if coco_eval.stats[0] >= 0 else None
    ap50_pct = round(float(coco_eval.stats[1]) * 100.0, 2) if coco_eval.stats[1] >= 0 else None

    precisions = coco_eval.eval.get("precision")
    per_class_ap: Dict[str, Dict[str, Optional[float]]] = {}
    cat_ids_order = list(coco_eval.params.catIds)
    for k_idx, cat_id in enumerate(cat_ids_order):
        cls_name = id_to_cat[cat_id]
        if precisions is None or gt_count_by_class.get(cls_name, 0) == 0:
            per_class_ap[cls_name] = {"ap50_pct": None, "ap50_95_pct": None}
            continue
        p_all = precisions[:, :, k_idx, 0, 2]
        valid_all = p_all[p_all > -1]
        p_50 = precisions[0, :, k_idx, 0, 2]
        valid_50 = p_50[p_50 > -1]
        per_class_ap[cls_name] = {
            "ap50_pct": round(float(np.mean(valid_50)) * 100.0, 2) if valid_50.size > 0 else None,
            "ap50_95_pct": round(float(np.mean(valid_all)) * 100.0, 2) if valid_all.size > 0 else None,
        }

    return {
        "ap50_pct": ap50_pct,
        "ap50_95_pct": ap50_95_pct,
        "per_class_ap": per_class_ap,
        "status": "cocoeval",
    }


def compute_operational_edit_units(
    images_meta: Sequence[Dict[str, Any]],
    preds_by_img: Dict[str, List[Dict[str, Any]]],
    gts_by_img: Dict[str, List[Dict[str, Any]]],
    eval_classes: Optional[Sequence[str]] = None,
    iou_thresh: float = 0.50,
) -> Dict[str, Any]:
    """Compute pre-T-04 operational edit-units proxy separately from COCOeval metrics."""
    allowed = {str(c).strip().lower() for c in eval_classes} if eval_classes is not None else None
    clean_tp = 0
    wrong_class_overlap = 0
    fp_delete = 0
    fn_add = 0

    for meta in images_meta:
        img_id = str(meta["image_id"])
        preds = [
            p for p in normalize_box_items(preds_by_img.get(img_id, []), is_prediction=True)
            if allowed is None or p["label"] in allowed
        ]
        raw_gts = [
            g for g in gts_by_img.get(img_id, [])
            if allowed is None or str(g.get("label", "")).strip().lower() in allowed
        ]
        gts, _ = _filter_positive_gts(raw_gts)

        same_res = match_image_same_class(preds, gts, iou_thresh=iou_thresh)
        clean_tp += same_res["tp"]

        rem_preds = same_res["unmatched_preds"]
        rem_gts = same_res["unmatched_gts"]
        used_gt = set()
        img_wrong_class = 0

        for pred in rem_preds:
            p_box = pred["xyxy"]
            best_iou = 0.0
            best_idx = -1
            for g_idx, gt in enumerate(rem_gts):
                if g_idx in used_gt:
                    continue
                iou_val = compute_iou_xyxy(p_box, gt["xyxy"])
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


def _update_slice_bucket(
    bucket: Dict[str, Any],
    n_gt: int,
    n_pred: int,
    match_res: Dict[str, Any],
) -> None:
    bucket["images"] += 1
    bucket["gt"] += n_gt
    bucket["pred"] += n_pred
    bucket["tp"] += match_res["tp"]
    bucket["fp"] += match_res["fp"]
    bucket["fn"] += match_res["fn"]


def _finalize_slice_buckets(raw_buckets: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    finalized: Dict[str, Dict[str, Any]] = {}
    for key, st in sorted(raw_buckets.items()):
        tp, fp, fn = st["tp"], st["fp"], st["fn"]
        prec = round(tp / (tp + fp) * 100.0, 2) if (tp + fp) > 0 else (None if st["pred"] == 0 else 0.0)
        rec = round(tp / (tp + fn) * 100.0, 2) if (tp + fn) > 0 else None
        finalized[key] = {**st, "precision_pct": prec, "recall_pct": rec}
    return finalized


def evaluate_detection_metrics(
    images_meta: Sequence[Dict[str, Any]],
    preds_by_img: Dict[str, List[Dict[str, Any]]],
    gts_by_img: Dict[str, List[Dict[str, Any]]],
    eval_classes: Iterable[str],
    iou_thresh: float = 0.50,
) -> Dict[str, Any]:
    """Evaluate class-strict TP/FP/FN, N/A (n=0), attribute slices, COCOeval AP (0..100%), and edit-units."""
    classes = [str(c).strip().lower() for c in eval_classes]
    allowed = set(classes)

    filtered_preds: Dict[str, List[Dict[str, Any]]] = {}
    filtered_gts: Dict[str, List[Dict[str, Any]]] = {}

    per_class: Dict[str, Dict[str, Any]] = {
        c: {"gt": 0, "pred": 0, "tp": 0, "fp": 0, "fn": 0} for c in classes
    }
    by_scene_type: Dict[str, Dict[str, int]] = defaultdict(lambda: {"images": 0, "gt": 0, "pred": 0, "tp": 0, "fp": 0, "fn": 0})
    by_weather: Dict[str, Dict[str, int]] = defaultdict(lambda: {"images": 0, "gt": 0, "pred": 0, "tp": 0, "fp": 0, "fn": 0})
    by_timeofday: Dict[str, Dict[str, int]] = defaultdict(lambda: {"images": 0, "gt": 0, "pred": 0, "tp": 0, "fp": 0, "fn": 0})

    total_tp = 0
    total_fp = 0
    total_fn = 0
    ignored_nonpositive_gt_count = 0

    for meta in images_meta:
        img_id = str(meta["image_id"])
        attrs = meta.get("attributes") or {}

        img_preds = [
            p for p in normalize_box_items(preds_by_img.get(img_id, []), is_prediction=True)
            if p["label"] in allowed
        ]
        raw_img_gts = [
            g for g in gts_by_img.get(img_id, [])
            if str(g.get("label", "")).strip().lower() in allowed
        ]
        img_gts, ignored = _filter_positive_gts(raw_img_gts)
        ignored_nonpositive_gt_count += ignored

        filtered_preds[img_id] = img_preds
        filtered_gts[img_id] = img_gts

        for g in img_gts:
            per_class[g["label"]]["gt"] += 1
        for p in img_preds:
            per_class[p["label"]]["pred"] += 1

        match_res = match_image_same_class(img_preds, img_gts, iou_thresh=iou_thresh)
        total_tp += match_res["tp"]
        total_fp += match_res["fp"]
        total_fn += match_res["fn"]

        for pred, _, _ in match_res["matched_pairs"]:
            per_class[pred["label"]]["tp"] += 1
        for pred in match_res["unmatched_preds"]:
            per_class[pred["label"]]["fp"] += 1
        for gt in match_res["unmatched_gts"]:
            per_class[gt["label"]]["fn"] += 1

        _update_slice_bucket(by_scene_type[str(attrs.get("scene", meta.get("scene_id", "unknown")))], len(img_gts), len(img_preds), match_res)
        _update_slice_bucket(by_weather[str(attrs.get("weather", "unknown"))], len(img_gts), len(img_preds), match_res)
        _update_slice_bucket(by_timeofday[str(attrs.get("timeofday", "unknown"))], len(img_gts), len(img_preds), match_res)

    precision_pct = round(total_tp / (total_tp + total_fp) * 100.0, 2) if (total_tp + total_fp) > 0 else 0.0
    recall_pct = round(total_tp / (total_tp + total_fn) * 100.0, 2) if (total_tp + total_fn) > 0 else 0.0
    f1_pct = (
        round(2.0 * precision_pct * recall_pct / (precision_pct + recall_pct), 2)
        if (precision_pct + recall_pct) > 0
        else 0.0
    )

    coco_res = compute_coco_ap(images_meta, filtered_preds, filtered_gts, classes)
    edit_res = compute_operational_edit_units(
        images_meta, filtered_preds, filtered_gts, eval_classes=classes, iou_thresh=iou_thresh
    )

    for cls_name in classes:
        st = per_class[cls_name]
        ap_info = coco_res["per_class_ap"].get(cls_name, {})
        c_tp, c_fp, c_fn = st["tp"], st["fp"], st["fn"]
        if st["gt"] == 0:
            st["status"] = "N/A (n=0)"
            st["precision_pct"] = 0.0 if c_fp > 0 else None
            st["recall_pct"] = None
            st["f1_pct"] = None
            st["ap50_pct"] = None
            st["ap50_95_pct"] = None
        else:
            st["status"] = "active"
            c_prec = round(c_tp / (c_tp + c_fp) * 100.0, 2) if (c_tp + c_fp) > 0 else 0.0
            c_rec = round(c_tp / (c_tp + c_fn) * 100.0, 2) if (c_tp + c_fn) > 0 else 0.0
            c_f1 = round(2.0 * c_prec * c_rec / (c_prec + c_rec), 2) if (c_prec + c_rec) > 0 else 0.0
            st["precision_pct"] = c_prec
            st["recall_pct"] = c_rec
            st["f1_pct"] = c_f1
            st["ap50_pct"] = ap_info.get("ap50_pct")
            st["ap50_95_pct"] = ap_info.get("ap50_95_pct")

    active_classes = [c for c in classes if per_class[c]["gt"] > 0]

    return {
        "metric_scale": "pct_0_100",
        "eval_classes": classes,
        "active_gt_classes": active_classes,
        "zero_gt_classes": [c for c in classes if per_class[c]["gt"] == 0],
        "num_images": len(images_meta),
        "total_gt": sum(st["gt"] for st in per_class.values()),
        "ignored_nonpositive_gt_count": ignored_nonpositive_gt_count,
        "total_pred": sum(st["pred"] for st in per_class.values()),
        "tp": total_tp,
        "fp": total_fp,
        "fn": total_fn,
        "precision_pct": precision_pct,
        "recall_pct": recall_pct,
        "f1_pct": f1_pct,
        "ap50_pct": coco_res["ap50_pct"],
        "ap50_95_pct": coco_res["ap50_95_pct"],
        "coco_status": coco_res["status"],
        "per_class_ap": coco_res["per_class_ap"],
        "per_class": per_class,
        "per_slice": {
            "scene": _finalize_slice_buckets(by_scene_type),
            "weather": _finalize_slice_buckets(by_weather),
            "timeofday": _finalize_slice_buckets(by_timeofday),
        },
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
    """Compare common-scope intersection fairly against full 10-class BDD10 scope."""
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
