"""Offline one-to-one matching for M31 R2 edit-unit targets."""

from collections import Counter
from dataclasses import dataclass
from math import isfinite

import numpy as np
from scipy.optimize import linear_sum_assignment


@dataclass(frozen=True)
class Box:
    label: str
    xyxy: tuple[float, float, float, float]
    confidence: float | None = None
    ignored: bool = False

    def __post_init__(self):
        if not self.label or len(self.xyxy) != 4 or not all(isfinite(v) for v in self.xyxy):
            raise ValueError("Expected a class name and four finite xyxy coordinates")
        if self.confidence is not None and not 0 <= self.confidence <= 1:
            raise ValueError("Confidence must be in [0, 1]")

    @property
    def has_area(self):
        x1, y1, x2, y2 = self.xyxy
        return x1 < x2 and y1 < y2


def _intersection_area(left, right):
    ax1, ay1, ax2, ay2 = left.xyxy
    bx1, by1, bx2, by2 = right.xyxy
    return max(0, min(ax2, bx2) - max(ax1, bx1)) * max(0, min(ay2, by2) - max(ay1, by1))


def _area(box):
    x1, y1, x2, y2 = box.xyxy
    return (x2 - x1) * (y2 - y1)


def box_iou(left, right):
    intersection = _intersection_area(left, right)
    return intersection / (_area(left) + _area(right) - intersection) if intersection else 0.0


def inside_ignore_region(pred, region, threshold):
    return pred.label == region.label and _intersection_area(pred, region) / _area(pred) >= threshold


def edit_targets(predictions, ground_truth, supported_classes, *, pair_iou, keep_iou):
    """Return matched edits and one disposition per input box.

    Index fields point back to positions in the original lists. Invalid geometry,
    explicit ignores, and classes outside the detector scope stay visible.
    """
    if not 0 < pair_iou <= keep_iou <= 1:
        raise ValueError("Expected 0 < pair_iou <= keep_iou <= 1")
    if not supported_classes:
        raise ValueError("The detector scope must contain at least one class")

    operations = []
    review_reasons = set()

    def collect_valid(boxes, index_key):
        valid = []
        for index, box in enumerate(boxes):
            reason = _excluded_reason(box, supported_classes)
            if reason is None:
                valid.append(index)
            else:
                operations.append({"kind": reason, index_key: index, "label": box.label})
                if reason == "invalid_geometry":
                    review_reasons.add(f"{index_key}:{index}:invalid_geometry")
        return valid

    pred_indices = collect_valid(predictions, "pred_index")
    gt_indices = collect_valid(ground_truth, "gt_index")
    overlaps = np.array(
        [box_iou(predictions[p], ground_truth[g]) for p in pred_indices for g in gt_indices],
        dtype=float,
    ).reshape(len(pred_indices), len(gt_indices))
    same = np.array([predictions[p].label == ground_truth[g].label
                     for p in pred_indices for g in gt_indices], dtype=bool).reshape(overlaps.shape)
    high = overlaps >= keep_iou
    low = (overlaps >= pair_iou) & ~high
    matched_pred, matched_gt = set(), set()
    for kind, eligible in (("TP", high & same), ("relabel", high & ~same),
                           ("resize", low & same), ("both", low & ~same)):
        rows = [i for i, p in enumerate(pred_indices) if p not in matched_pred]
        cols = [j for j, g in enumerate(gt_indices) if g not in matched_gt]
        active = np.ix_(rows, cols)
        if not eligible[active].any():
            continue
        scores = np.where(eligible[active], overlaps[active], -np.inf)
        # Each prediction may instead take an unmatched column worth zero.
        padded = np.column_stack((scores, np.zeros((len(rows), len(rows)))))
        for row, col in zip(*linear_sum_assignment(padded, maximize=True)):
            if col >= len(cols):
                continue
            overlap = float(scores[row, col])
            p, g = pred_indices[rows[row]], gt_indices[cols[col]]
            matched_pred.add(p)
            matched_gt.add(g)
            operations.append({"kind": kind, "pred_index": p, "gt_index": g, "iou": overlap})
            if any(np.isclose(axis, overlap, rtol=0, atol=1e-12).sum() > 1
                   for axis in (scores[row], scores[:, col])):
                review_reasons.add(f"pred_index:{p}:gt_index:{g}:equal_iou_candidate")

    ignore_regions = [box for box in ground_truth if box.ignored and box.has_area]
    for index in pred_indices:
        if index in matched_pred:
            continue
        pred = predictions[index]
        kind = "ignore" if any(inside_ignore_region(pred, region, 0.5) for region in ignore_regions) else "delete"
        operations.append({"kind": kind, "pred_index": index})
    operations.extend({"kind": "add", "gt_index": g} for g in gt_indices if g not in matched_gt)
    counts = Counter(op["kind"] for op in operations)
    unsupported_gt = Counter(op["label"] for op in operations if op["kind"] == "unsupported" and "gt_index" in op)
    return {
        "B_full": counts["delete"] + counts["relabel"] + counts["resize"] + 2 * counts["both"] + counts["add"],
        "N_GT_supported": len(gt_indices),
        "N_GT_unsupported_by_class": dict(unsupported_gt),
        "counts": dict(counts),
        "operations": operations,
        "needs_adjudication": bool(review_reasons),
        "review_reasons": sorted(review_reasons),
    }


def _excluded_reason(box, supported_classes):
    if box.ignored:
        return "ignore"
    if not box.has_area:
        return "invalid_geometry"
    if box.label not in supported_classes:
        return "unsupported"
    return None

