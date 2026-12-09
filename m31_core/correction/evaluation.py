"""Offline proposal localization diagnostics. No GT file access or fitting."""
from __future__ import annotations

import numpy as np
from scipy.optimize import linear_sum_assignment

from m31_core.evaluator import box_iou


def localization_report(images, *, iou_threshold=0.5):
    """One-to-one candidate vs missed GT matching; class-aware and spatial-only.

    Caller supplies permitted Calib targets. Pending/ignored decisions do not
    select the evaluated candidates: evaluate the entire original cache.
    """
    modes = {name: {"tp": 0, "fp": 0, "fn": 0} for name in ("class_aware", "location_only")}
    n_images = n_empty = 0
    for candidates, missed in images:
        n_images += 1
        n_empty += not missed
        overlaps = np.asarray([[box_iou(c["xyxy"], g["xyxy"]) for g in missed]
                               for c in candidates], dtype=float).reshape(len(candidates), len(missed))
        for mode, counts in modes.items():
            valid = overlaps >= iou_threshold
            if mode == "class_aware":
                valid &= np.asarray([[c.get("class_name") == g["class_name"] for g in missed]
                                     for c in candidates], dtype=bool).reshape(overlaps.shape)
            matched = 0
            if valid.size:
                # Maximize number of valid pairs first, IoU second.
                reward = valid * (1 + min(len(candidates), len(missed)) + overlaps)
                rows, cols = linear_sum_assignment(-reward)
                matched = int(valid[rows, cols].sum())
            counts["tp"] += matched
            counts["fp"] += len(candidates) - matched
            counts["fn"] += len(missed) - matched
    for counts in modes.values():
        tp, fp, fn = counts["tp"], counts["fp"], counts["fn"]
        counts.update(precision=tp / (tp + fp) if tp + fp else None,
                      recall=tp / (tp + fn) if tp + fn else None,
                      false_positives_per_image=fp / n_images if n_images else None)
    return {"status": "development_calib_only", "n_images_evaluated": n_images,
            "n_images_without_missed_gt": n_empty, "iou_threshold": iou_threshold,
            "matching": "one_to_one_max_cardinality_then_iou", "modes": modes,
            "note": "Only cached Calib images; no claim for uncached images or independent Test. "
                    "Proposal count is not the add-count estimator. Unknown labels fail class-aware matching."}
