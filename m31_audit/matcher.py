"""Offline one-to-one matching for M31 R2 edit-unit targets."""

from collections import Counter
from dataclasses import dataclass
from math import isclose, isfinite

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


def _run_matching(
    predictions,
    ground_truth,
    supported_classes,
    *,
    pair_iou: float,
    keep_iou: float,
    four_stage_priority: bool,
    ignore_iou: float,
):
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
    same_cls = np.array(
        [predictions[p].label == ground_truth[g].label for p in pred_indices for g in gt_indices],
        dtype=bool,
    ).reshape(len(pred_indices), len(gt_indices))

    matched_pred, matched_gt = set(), set()

    if not four_stage_priority:
        # T-04 v2 single-stage Hungarian matching (pair_iou=0.50, keep_iou=0.75)
        scores = np.where(overlaps >= pair_iou, overlaps, 0.0)
        for row, col in zip(*linear_sum_assignment(scores, maximize=True)):
            overlap = float(scores[row, col])
            if not overlap:
                continue
            pred_index, gt_index = pred_indices[row], gt_indices[col]
            matched_pred.add(pred_index)
            matched_gt.add(gt_index)
            kind = _pair_kind(bool(same_cls[row, col]), overlap >= keep_iou)
            operations.append({"kind": kind, "pred_index": pred_index, "gt_index": gt_index, "iou": overlap})
            row_ties = sum(isclose(value, overlap, rel_tol=0.0, abs_tol=1e-12) for value in scores[row])
            col_ties = sum(isclose(value, overlap, rel_tol=0.0, abs_tol=1e-12) for value in scores[:, col])
            if row_ties > 1 or col_ties > 1:
                review_reasons.add(f"pred_index:{pred_index}:gt_index:{gt_index}:equal_iou_candidate")
    else:
        # R2 spec 4-stage priority: (1) TP -> (2) relabel -> (3) resize -> (4) both
        rem_preds = list(range(len(pred_indices)))
        rem_gts = list(range(len(gt_indices)))
        stages = [
            ("TP", True, keep_iou, None),
            ("relabel", False, keep_iou, None),
            ("resize", True, pair_iou, keep_iou),
            ("both", False, pair_iou, keep_iou),
        ]
        for kind, want_same_cls, min_iou, max_iou in stages:
            if not rem_preds or not rem_gts:
                break
            sub_overlaps = overlaps[np.ix_(rem_preds, rem_gts)]
            sub_same = same_cls[np.ix_(rem_preds, rem_gts)]
            eligible = (sub_same == want_same_cls) & (sub_overlaps >= min_iou)
            if max_iou is not None:
                eligible &= sub_overlaps < max_iou
            if not eligible.any():
                continue
            scores = np.where(eligible, 1.0 + sub_overlaps, 0.0)
            newly_matched_rows, newly_matched_cols = set(), set()
            for r_idx, c_idx in zip(*linear_sum_assignment(scores, maximize=True)):
                if not eligible[r_idx, c_idx]:
                    continue
                overlap = float(sub_overlaps[r_idx, c_idx])
                orig_row, orig_col = rem_preds[r_idx], rem_gts[c_idx]
                pred_index, gt_index = pred_indices[orig_row], gt_indices[orig_col]
                matched_pred.add(pred_index)
                matched_gt.add(gt_index)
                newly_matched_rows.add(r_idx)
                newly_matched_cols.add(c_idx)
                operations.append({"kind": kind, "pred_index": pred_index, "gt_index": gt_index, "iou": overlap})
                row_ties = sum(
                    bool(eligible[r_idx, j]) and isclose(float(sub_overlaps[r_idx, j]), overlap, rel_tol=0.0, abs_tol=1e-12)
                    for j in range(len(rem_gts))
                )
                col_ties = sum(
                    bool(eligible[i, c_idx]) and isclose(float(sub_overlaps[i, c_idx]), overlap, rel_tol=0.0, abs_tol=1e-12)
                    for i in range(len(rem_preds))
                )
                if row_ties > 1 or col_ties > 1:
                    review_reasons.add(f"pred_index:{pred_index}:gt_index:{gt_index}:equal_iou_candidate")
            rem_preds = [r for i, r in enumerate(rem_preds) if i not in newly_matched_rows]
            rem_gts = [c for j, c in enumerate(rem_gts) if j not in newly_matched_cols]

    ignore_regions = [box for box in ground_truth if box.ignored and box.has_area]
    for index in pred_indices:
        if index in matched_pred:
            continue
        pred = predictions[index]
        kind = "ignore" if any(inside_ignore_region(pred, region, ignore_iou) for region in ignore_regions) else "delete"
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


def edit_targets(predictions, ground_truth, supported_classes, *, pair_iou=0.50, keep_iou=0.75):
    """T-04 v2 operational matcher (single-stage Hungarian IoU>=0.50, TP/relabel keep_iou=0.75)."""
    return _run_matching(
        predictions,
        ground_truth,
        supported_classes,
        pair_iou=pair_iou,
        keep_iou=keep_iou,
        four_stage_priority=False,
        ignore_iou=pair_iou,
    )


def edit_targets_r2_four_stage(predictions, ground_truth, supported_classes, *, pair_iou=0.10, keep_iou=0.50):
    """Original R2 spec 4-stage matcher (TP>=0.5 -> relabel>=0.5 -> resize[0.1,0.5) -> both[0.1,0.5))."""
    return _run_matching(
        predictions,
        ground_truth,
        supported_classes,
        pair_iou=pair_iou,
        keep_iou=keep_iou,
        four_stage_priority=True,
        ignore_iou=keep_iou,
    )


def _pair_kind(same_class, adequate_overlap):
    if same_class:
        return "TP" if adequate_overlap else "resize"
    return "relabel" if adequate_overlap else "both"


def _excluded_reason(box, supported_classes):
    if box.ignored:
        return "ignore"
    if not box.has_area:
        return "invalid_geometry"
    if box.label not in supported_classes:
        return "unsupported"
    return None

