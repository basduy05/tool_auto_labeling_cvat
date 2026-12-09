"""Offline-only optimization and L/Calib evaluation; never imported by the server.

Training is an explicit user command. No Test option, no detector invocation,
and no access to unlabelled Pool GT. Dispositions use the frozen T-04 matcher.
"""
from __future__ import annotations

import math
from collections import Counter

import numpy as np

from .estimator import OUTCOMES, aggregate


def standardize(x):
    x = np.asarray(x, dtype=float)
    mean, scale = x.mean(axis=0), x.std(axis=0)
    scale[scale < 1e-8] = 1.0
    return (x - mean) / scale, mean.tolist(), scale.tolist()


def softmax_objective(flat, x, y, ridge):
    weights = flat.reshape(len(OUTCOMES), x.shape[1])
    z = x @ weights.T
    z -= z.max(axis=1, keepdims=True)
    exp = np.exp(z); p = exp / exp.sum(axis=1, keepdims=True)
    loss = -np.mean(z[np.arange(len(y)), y] - np.log(exp.sum(axis=1)))
    regularized = weights.copy(); regularized[:, -1] = 0  # unpenalized intercept
    grad = p.copy(); grad[np.arange(len(y)), y] -= 1
    return float(loss + ridge * np.square(regularized).sum() / 2), (grad.T @ x / len(y) + ridge * regularized).ravel()


def poisson_objective(weights, x, y, ridge):
    z = x @ weights
    # Smooth continuation beyond 25 prevents overflow during line searches;
    # accepted artifacts must make finite, unclipped predictions on L/Calib.
    cap = 25.0
    ez = np.exp(np.minimum(z, cap))
    tail = np.maximum(z - cap, 0)
    mean_term = ez * (1 + tail + tail * tail / 2)
    derivative = ez * (1 + tail)
    regularized = weights.copy(); regularized[-1] = 0
    return (float(np.mean(mean_term - y * z) + ridge * np.square(regularized).sum() / 2),
            x.T @ (derivative - y) / len(y) + ridge * regularized)


def fit_models(box_x, box_y, image_x, add_y, *, ridge=0.01, maxiter=500):
    """Called only by the explicit fit CLI, never during scoring or tests."""
    from scipy.optimize import minimize
    if not math.isfinite(ridge) or ridge <= 0 or maxiter < 1:
        raise ValueError("ridge must be positive; maxiter >= 1")
    models = {}
    target_counts = Counter(box_y)
    # Do not invent a probability for an outcome never present in training.
    if all(target_counts[i] > 0 for i in range(len(OUTCOMES))):
        x, mean, scale = standardize(box_x)
        x = np.column_stack((x, np.ones(len(x))))
        y = np.asarray(box_y, dtype=int)
        opt = minimize(softmax_objective, np.zeros(len(OUTCOMES) * x.shape[1]), args=(x, y, ridge),
                       jac=True, method="L-BFGS-B", options={"maxiter": maxiter})
        if not opt.success or not np.isfinite(opt.x).all():
            raise ValueError(f"Disposition fit did not converge: {opt.message}")
        w = opt.x.reshape(len(OUTCOMES), x.shape[1])
        models["box_model"] = {"kind": "softmax_t04", "outcomes": list(OUTCOMES), "mean": mean, "scale": scale,
                               "coef": w[:, :-1].tolist(), "intercept": w[:, -1].tolist()}
    else:
        models["box_model"] = None
    if len(image_x) and np.sum(add_y) > 0:
        x, mean, scale = standardize(image_x)
        x = np.column_stack((x, np.ones(len(x))))
        init = np.zeros(x.shape[1]); init[-1] = np.log(np.mean(add_y))
        opt = minimize(poisson_objective, init, args=(x, np.asarray(add_y, dtype=float), ridge),
                       jac=True, method="L-BFGS-B", options={"maxiter": maxiter})
        if not opt.success or not np.isfinite(opt.x).all():
            raise ValueError(f"Add-count fit did not converge: {opt.message}")
        models["add_model"] = {"kind": "poisson_log_link", "mean": mean, "scale": scale,
                               "coef": [opt.x[:-1].tolist()], "intercept": [float(opt.x[-1])]}
    else:
        models["add_model"] = None
    models["fit_notes"] = {"outcome_samples": {name: target_counts[i] for i, name in enumerate(OUTCOMES)},
                           "missing_outcomes": [name for i, name in enumerate(OUTCOMES) if not target_counts[i]],
                           "add_positive_images": int(np.count_nonzero(add_y)),
                           "note": "Missing components remain unsupported; no zero/fake model is substituted."}
    return models


def target_counts(target):
    c = target["counts"]
    return {"delete_boxes": c["delete"], "edited_boxes": c["relabel"] + c["resize"] + c["both"],
            "relabel_operations": c["relabel"] + c["both"], "resize_operations": c["resize"] + c["both"],
            "both_boxes": c["both"], "add_boxes": c["add"], "visible_edit_units": target["B_visible"],
            "total_edit_units": target["B_full"]}


def error_metrics(predictions, targets):
    p, y = np.asarray(predictions, dtype=float), np.asarray(targets, dtype=float)
    if not len(p):
        return {"n": 0, "mae": None, "rmse": None, "bias": None}
    d = p - y
    return {"n": len(p), "mae": float(np.abs(d).mean()), "rmse": float(np.sqrt(np.square(d).mean())),
            "bias": float(d.mean())}


def evaluate(estimator, rows, training_targets):
    """Calib diagnostic only; no independent-Test claim and no prediction interval."""
    from .estimator import METRICS
    pairs = {k: ([], []) for k in METRICS}
    empty = {k: ([], []) for k in METRICS}
    per_class = {c: {"n": 0, "correct_disposition": 0} for c in estimator.classes}
    n_excluded = 0
    for record, target in rows:
        pred = estimator.predict(record)
        truth = target_counts(target)
        if target["needs_adjudication"]:
            n_excluded += 1
            continue
        for k in METRICS:
            value = pred["estimates"][k]
            if value is not None:
                pairs[k][0].append(value); pairs[k][1].append(truth[k])
                if not record["boxes"]:
                    empty[k][0].append(value); empty[k][1].append(truth[k])
        gt_ops = {b["box_id"]: b for b in target["box_ops"]}
        for b in pred["boxes"]:
            t = gt_ops[b["box_id"]]
            if t["kind"] not in OUTCOMES:
                continue
            cls = t["class_name"]
            c = per_class.setdefault(cls, {"n": 0, "correct_disposition": 0})
            c["n"] += 1
            c["correct_disposition"] += max(b["probabilities"], key=b["probabilities"].get) == t["kind"]
    baselines = {}
    for k in METRICS:
        values = [target_counts(t)[k] for t in training_targets if not t["needs_adjudication"]]
        median = float(np.median(values)) if values else None
        baselines[k] = {"training_median": median, **error_metrics([median] * len(pairs[k][1]), pairs[k][1])}
    for row in per_class.values():
        row["sample_status"] = "insufficient_evidence" if row["n"] < 30 else "sample_count_reported"
        row["correct_disposition_rate"] = row["correct_disposition"] / row["n"] if row["n"] else None
    return {"status": "development_calib_only", "n_images": len(rows), "n_excluded_adjudication": n_excluded,
            "components": {k: error_metrics(*v) for k, v in pairs.items()}, "median_L_baseline": baselines,
            "no_detection": {k: error_metrics(*v) for k, v in empty.items()},
            "disposition_by_class": per_class, "interval_status": "not_supported",
            "per_class_note": "n<30 is a descriptive low-sample warning, not a scientific pass threshold. Per-class FN counts are not predicted by the image add model.",
            "note": "Calib diagnostics, not independent Test. Ranking alone does not validate numerical counts. "
                    "Detector trained on L can make its training error targets optimistic."}
