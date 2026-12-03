"""Reference R2 four-pass matcher, separate from the retained 0.50/0.75 primary.

Each pass maximizes admissible IoU using a 1:1 assignment with explicit dummy
unmatched nodes. Classes and IoU bands are masked BEFORE optimization.
"""
from collections import Counter
from math import isclose, isfinite

import numpy as np
from scipy.optimize import linear_sum_assignment

from tools.m31_t04_compare.primary_snapshot import (
    _excluded_reason, box_iou, edit_targets, inside_ignore_region,
)

PRIMARY_POLICY = {'pair_iou': .50, 'keep_iou': .75}


def edit_targets_r2_four_pass(predictions, ground_truth, supported_classes, *, ignore_ioa=.50):
    """Original R2 comparison only; caller must NOT replace primary targets.

    Ignore IoA stays .50 (same as primary) to isolate the four matching passes.
    R2's prose does not specify ignore handling; this convention is explicit.
    Invalid/ignored/unsupported boxes keep their original input-index disposition.
    """
    if not supported_classes:
        raise ValueError('Empty supported class scope')
    if isinstance(ignore_ioa, bool) or not isinstance(ignore_ioa, (int, float)) or not isfinite(ignore_ioa) or not 0 < ignore_ioa <= 1:
        raise ValueError('Invalid ignore IoA threshold')
    operations, review_reasons = [], set()

    def valid(boxes, key):
        indices = []
        for index, box in enumerate(boxes):
            reason = _excluded_reason(box, supported_classes)
            if reason is None:
                indices.append(index)
            else:
                operations.append({'kind': reason, key: index, 'label': box.label})
                if reason == 'invalid_geometry':
                    review_reasons.add(f'{key}:{index}:invalid_geometry')
        return indices

    pred_indices = valid(predictions, 'pred_index')
    gt_indices = valid(ground_truth, 'gt_index')
    unmatched_pred, unmatched_gt = set(pred_indices), set(gt_indices)
    overlaps = {(p, g): box_iou(predictions[p], ground_truth[g]) for p in pred_indices for g in gt_indices}
    stages = [('TP', True, .50, None), ('relabel', False, .50, None),
              ('resize', True, .10, .50), ('both', False, .10, .50)]
    for stage, same, lower, upper in stages:
        ps, gs = sorted(unmatched_pred), sorted(unmatched_gt)
        m, n = len(ps), len(gs)
        if not m or not n:
            continue
        admissible = np.zeros((m, n), dtype=bool)
        values = np.zeros((m, n), dtype=float)
        for i, p in enumerate(ps):
            for j, g in enumerate(gs):
                iou = overlaps[p, g]
                admissible[i, j] = ((predictions[p].label == ground_truth[g].label) == same and
                                    iou >= lower and (upper is None or iou < upper))
                values[i, j] = iou
        # Dummy nodes permit every pred/GT to remain unmatched. An invalid real
        # edge is strictly worse than a dummy zero edge, never selected as a pair.
        scores = np.zeros((m + n, m + n), dtype=float)
        scores[:m, :n] = np.where(admissible, values, -(m + n + 1.0))
        for i, j in zip(*linear_sum_assignment(scores, maximize=True)):
            if i >= m or j >= n or not admissible[i, j]:
                continue
            p, g, overlap = ps[i], gs[j], float(values[i, j])
            operations.append({'kind': stage, 'pred_index': p, 'gt_index': g, 'iou': overlap})
            unmatched_pred.remove(p)
            unmatched_gt.remove(g)
            row_ties = sum(admissible[i, k] and isclose(values[i, k], overlap, rel_tol=0, abs_tol=1e-12) for k in range(n))
            col_ties = sum(admissible[k, j] and isclose(values[k, j], overlap, rel_tol=0, abs_tol=1e-12) for k in range(m))
            if row_ties > 1 or col_ties > 1:
                review_reasons.add(f'pred_index:{p}:gt_index:{g}:equal_iou_candidate:{stage}')
    ignore_regions = [box for box in ground_truth if box.ignored and box.has_area]
    for p in sorted(unmatched_pred):
        kind = 'ignore' if any(inside_ignore_region(predictions[p], region, ignore_ioa) for region in ignore_regions) else 'delete'
        operations.append({'kind': kind, 'pred_index': p})
    operations.extend({'kind': 'add', 'gt_index': g} for g in sorted(unmatched_gt))
    for key, inputs in (('pred_index', predictions), ('gt_index', ground_truth)):
        if sorted(op[key] for op in operations if key in op) != list(range(len(inputs))):
            raise AssertionError('R2 consumed an input zero or multiple times')
    counts = Counter(op['kind'] for op in operations)
    unsupported = Counter(op['label'] for op in operations if op['kind'] == 'unsupported' and 'gt_index' in op)
    return {'B_full': counts['delete'] + counts['relabel'] + counts['resize'] + 2 * counts['both'] + counts['add'],
            'N_GT_supported': len(gt_indices), 'N_GT_unsupported_by_class': dict(unsupported),
            'counts': dict(counts), 'operations': operations,
            'needs_adjudication': bool(review_reasons), 'review_reasons': sorted(review_reasons)}


def compare_edit_targets(predictions, ground_truth, supported_classes):
    """Same supplied GT/predictions, two named methods; neither mutates inputs."""
    primary = edit_targets(predictions, ground_truth, supported_classes, **PRIMARY_POLICY)
    reference = edit_targets_r2_four_pass(predictions, ground_truth, supported_classes)
    return {'primary_policy': {'method': 'hungarian_iou_single_pass', **PRIMARY_POLICY},
            'reference_policy': {'method': 'r2_four_pass', 'low_iou': .10, 'high_iou': .50, 'ignore_ioa': .50},
            'primary': primary, 'r2_reference': reference,
            'delta_B_full_r2_minus_primary': reference['B_full'] - primary['B_full'],
            'reference_is_diagnostic_only': True}
