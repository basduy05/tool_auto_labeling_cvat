"""Class-aware detection counts and COCO bbox AP for offline T-04 checks."""

from contextlib import redirect_stdout
from io import StringIO

import numpy as np
from pycocotools.coco import COCO
from pycocotools.cocoeval import COCOeval

from .matcher import box_iou, inside_ignore_region


def detection_counts(predictions, ground_truth, supported_classes, *, iou_threshold=0.5):
    """Greedy confidence-ranked TP/FP/FN with class-aware one-to-one matching."""
    if not 0 < iou_threshold <= 1:
        raise ValueError("Expected 0 < iou_threshold <= 1")
    _require_confidence(predictions)
    valid_gt = {
        index: box for index, box in enumerate(ground_truth)
        if box.has_area and not box.ignored and box.label in supported_classes
    }
    ignored_gt = [
        box for box in ground_truth if box.ignored and box.has_area and box.label in supported_classes
    ]
    outcomes = [None] * len(predictions)
    for index, pred in sorted(enumerate(predictions), key=lambda item: -item[1].confidence):
        if pred.ignored or not pred.has_area or pred.label not in supported_classes:
            continue
        compatible = ((box_iou(pred, gt), gt_index) for gt_index, gt in valid_gt.items() if pred.label == gt.label)
        overlap, gt_index = max(compatible, key=lambda item: item[0], default=(0.0, None))
        if gt_index is not None and overlap >= iou_threshold:
            outcomes[index] = "TP"
            del valid_gt[gt_index]
        elif any(inside_ignore_region(pred, gt, iou_threshold) for gt in ignored_gt):
            outcomes[index] = "ignore"
        else:
            outcomes[index] = "FP"

    tp, fp, fn = outcomes.count("TP"), outcomes.count("FP"), len(valid_gt)
    denominator = 2 * tp + fp + fn
    return {"TP": tp, "FP": fp, "FN": fn, "F1": 2 * tp / denominator if denominator else None,
            "prediction_outcomes": outcomes}


def coco_bbox_ap(images, supported_classes):
    """Run pycocotools on (image ID, predictions, GT) records within one scope."""
    categories = {label: index for index, label in enumerate(sorted(supported_classes), start=1)}
    gt = COCO()
    gt.dataset = {
        "info": {},
        "images": [],
        "categories": [{"id": index, "name": label} for label, index in categories.items()],
        "annotations": [],
    }
    detections = []
    seen_images = set()
    for image_id, (name, predictions, ground_truth) in enumerate(images, start=1):
        if name in seen_images:
            raise ValueError(f"Repeated COCO image: {name}")
        seen_images.add(name)
        _require_confidence(predictions)
        gt.dataset["images"].append({"id": image_id, "file_name": name})
        for box in ground_truth:
            if box.has_area and box.label in categories:
                rect = _xywh(box)
                gt.dataset["annotations"].append({
                    "id": len(gt.dataset["annotations"]) + 1,
                    "image_id": image_id, "category_id": categories[box.label],
                    "bbox": rect, "area": rect[2] * rect[3], "iscrowd": int(box.ignored),
                })
        for box in predictions:
            if box.has_area and not box.ignored and box.label in categories:
                detections.append({
                    "image_id": image_id, "category_id": categories[box.label],
                    "bbox": _xywh(box), "score": box.confidence,
                })

    if not any(not ann["iscrowd"] for ann in gt.dataset["annotations"]):
        return {"AP50": None, "AP50_95": None, "backend": "pycocotools.COCOeval"}

    with redirect_stdout(StringIO()):
        gt.createIndex()
        if detections:
            dt = gt.loadRes(detections)
        else:
            dt = COCO()
            dt.dataset = {**gt.dataset, "annotations": []}
            dt.createIndex()
        evaluator = COCOeval(gt, dt, "bbox")
        evaluator.evaluate()
        evaluator.accumulate()

    precision = evaluator.eval["precision"]
    all_areas = evaluator.params.areaRngLbl.index("all")
    max_dets = evaluator.params.maxDets.index(100)
    return {
        "AP50": _mean_valid(precision[np.isclose(evaluator.params.iouThrs, 0.5), :, :, all_areas, max_dets]),
        "AP50_95": _mean_valid(precision[:, :, :, all_areas, max_dets]),
        "backend": "pycocotools.COCOeval",
    }


def _require_confidence(predictions):
    if any(box.confidence is None for box in predictions):
        raise ValueError("Detection evaluation requires a confidence for every prediction")


def _xywh(box):
    x1, y1, x2, y2 = box.xyxy
    return [x1, y1, x2 - x1, y2 - y1]


def _mean_valid(values):
    valid = values[values >= 0]
    return float(valid.mean()) if len(valid) else None

