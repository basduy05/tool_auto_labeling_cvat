"""Offline evaluation, Q11 statistical gating, and results.md generator for PAL v2.23 (P5)."""
from __future__ import annotations

import argparse
from collections import defaultdict
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import sys
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple, Union
import zipfile

import numpy as np
from scipy.stats import spearmanr

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from detector_adapter import BDD10_CLASSES  # noqa: E402
from m31_core.baselines import baseline_signals  # noqa: E402
from m31_core.evaluator import box_iou  # noqa: E402
from m31_core.features import baseline_readout_features, extract_features  # noqa: E402
from m31_core.router_rules import load_rules  # noqa: E402
from tools.m31_t04_compare.primary_snapshot import Box, edit_targets, inside_ignore_region  # noqa: E402
from tools.validate_pal_contract import (  # noqa: E402
    ContractError,
    check_boxes,
    check_schema,
    child_path,
    digest as sha256_file,
    load_json,
    load_rows,
    no_ground_truth,
)

EFFORT_ORDINAL: Dict[str, float] = {"low": 0.0, "medium": 1.0, "high": 2.0}
DEFAULT_SCOPE: Dict[str, Any] = {
    "class_name": "pedestrian",
    "condition_key": "timeofday",
    "condition_value": "night",
    "label": "pedestrian × night",
}
DEFAULT_PREREG = REPO_ROOT / "reports" / "m31_v223" / "thresholds_prereg.md"
DEFAULT_OUT_MD = REPO_ROOT / "reports" / "m31_v223" / "results.md"
BDD10_SET = set(BDD10_CLASSES)


def _index_by_image_id(rows: Sequence[Dict[str, Any]], schema_name: str) -> Dict[str, Dict[str, Any]]:
    indexed: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        check_schema(row, schema_name, schema_name)
        iid = str(row["image_id"])
        if iid in indexed:
            raise ContractError(f"{schema_name}: duplicate image_id {iid}")
        indexed[iid] = row
    return indexed


def load_scope_config(scope: Optional[Union[Path, Dict[str, Any]]]) -> Dict[str, Any]:
    """Load target focus slice (Q13) from scope_v2.23.json (path or pre-loaded dict) or fall back to pedestrian x night.

    Accepts P4's m31.v223.scope.v1 layout (focus_class + focus_condition{axis, value}) and the flat
    class_name/condition_key/condition_value layout used by the synthetic tests.
    """
    doc: Dict[str, Any] = {}
    if isinstance(scope, dict):
        doc = scope
    elif scope is not None and Path(scope).is_file():
        doc = load_json(Path(scope))
    focus = doc.get("focus_condition") if isinstance(doc.get("focus_condition"), dict) else {}
    cls_name = str(
        doc.get("focus_class")
        or doc.get("class_name")
        or doc.get("target_class")
        or doc.get("primary_class")
        or DEFAULT_SCOPE["class_name"]
    ).strip()
    cond_key = str(
        focus.get("axis") or doc.get("condition_key") or doc.get("attribute") or DEFAULT_SCOPE["condition_key"]
    ).strip()
    cond_val = str(
        focus.get("value")
        or doc.get("condition_value")
        or doc.get("condition")
        or doc.get(cond_key)
        or DEFAULT_SCOPE["condition_value"]
    ).strip()
    label = str(doc.get("label") or f"{cls_name} × {cond_val}")
    return {
        "class_name": cls_name,
        "condition_key": cond_key,
        "condition_value": cond_val,
        "label": label,
        "source_schema": doc.get("schema_version"),
        "kept_q13_default": doc.get("kept_q13_default"),
        "rationale": doc.get("rationale"),
    }


def load_metadata_map(path: Optional[Path]) -> Dict[str, Dict[str, Any]]:
    """Load image-level attributes (weather, scene, timeofday) from JSON or JSONL."""
    if path is None:
        return {}
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Metadata file not found: {p}")
    meta: Dict[str, Dict[str, Any]] = {}
    if p.suffix.lower() == ".jsonl":
        for row in load_rows(p):
            iid = str(row["image_id"])
            attrs = row.get("attributes") if isinstance(row.get("attributes"), dict) else row
            meta[iid] = {
                k: attrs.get(k)
                for k in ("weather", "scene", "timeofday")
                if attrs.get(k) is not None
            }
        return meta

    doc = load_json(p)
    if isinstance(doc, dict) and "images" in doc and isinstance(doc["images"], list):
        items = doc["images"]
    elif isinstance(doc, dict):
        for iid, attrs in doc.items():
            if isinstance(attrs, dict):
                meta[str(iid)] = {
                    k: attrs.get(k)
                    for k in ("weather", "scene", "timeofday")
                    if attrs.get(k) is not None
                }
        return meta
    elif isinstance(doc, list):
        items = doc
    else:
        raise ValueError(f"Unsupported metadata JSON structure in {p}")

    for row in items:
        iid = str(row["image_id"])
        attrs = row.get("attributes") if isinstance(row.get("attributes"), dict) else row
        meta[iid] = {
            k: attrs.get(k)
            for k in ("weather", "scene", "timeofday")
            if attrs.get(k) is not None
        }
    return meta


def resolve_image_metadata(
    image_id: str,
    s3_row: Dict[str, Any],
    s1_row: Dict[str, Any],
    external_meta: Dict[str, Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Resolve image weather/scene/timeofday from external metadata or S3/S1 extensions."""
    merged: Dict[str, Any] = {}
    for source in (s1_row.get("extensions"), s3_row.get("extensions")):
        if not isinstance(source, dict):
            continue
        attrs = source.get("attributes") if isinstance(source.get("attributes"), dict) else source
        for key in ("weather", "scene", "timeofday"):
            val = attrs.get(key) if isinstance(attrs, dict) else None
            if isinstance(val, str) and val.strip():
                merged[key] = val.strip()
    ext = external_meta.get(image_id)
    if ext:
        for key in ("weather", "scene", "timeofday"):
            val = ext.get(key)
            if isinstance(val, str) and val.strip():
                merged[key] = val.strip()
    return merged or None


def match_clc_tp_fp(
    pred_boxes: Sequence[Dict[str, Any]],
    gt_boxes: Sequence[Dict[str, Any]],
    *,
    iou_thresh: float = 0.50,
) -> Dict[str, Optional[int]]:
    """Assign CLC labels under tp_iou50_same_class_v1 (greedy by conf descending).

    Returns mapping box_id -> 1 (TP), 0 (FP), or None (inside same-class ignore region).
    """
    valid_gts = [g for g in gt_boxes if not g.get("ignore", False)]
    ignore_regions = [
        Box(str(g["class_name"]), tuple(float(v) for v in g["xyxy"]), ignored=True)
        for g in gt_boxes
        if g.get("ignore", False) and len(g.get("xyxy", [])) == 4
    ]
    ignore_regions = [r for r in ignore_regions if r.has_area]

    ranked = sorted(
        enumerate(pred_boxes),
        key=lambda pair: (-float(pair[1]["conf"]), pair[0]),
    )
    matched_gt: set[int] = set()
    outcomes: Dict[str, Optional[int]] = {}
    for _, pred in ranked:
        bid = str(pred["box_id"])
        p_cls = str(pred["class_name"])
        p_xyxy = [float(v) for v in pred["xyxy"]]
        best_iou = 0.0
        best_gt_idx = -1
        for g_idx, gt in enumerate(valid_gts):
            if g_idx in matched_gt or str(gt["class_name"]) != p_cls:
                continue
            ov = box_iou(p_xyxy, gt["xyxy"])
            if ov > best_iou:
                best_iou = ov
                best_gt_idx = g_idx
        if best_iou >= iou_thresh and best_gt_idx != -1:
            matched_gt.add(best_gt_idx)
            outcomes[bid] = 1
        else:
            p_box = Box(p_cls, tuple(p_xyxy), float(pred["conf"]))
            if p_box.has_area and any(inside_ignore_region(p_box, reg, iou_thresh) for reg in ignore_regions):
                outcomes[bid] = None
            else:
                outcomes[bid] = 0
    return outcomes


def compute_b_full_t04(
    pred_boxes: Sequence[Dict[str, Any]],
    gt_boxes: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    """Compute exact T-04 primary B_full (pair_iou=0.50, keep_iou=0.75) and operation breakdown."""
    preds = [
        Box(str(b["class_name"]), tuple(float(v) for v in b["xyxy"]), float(b["conf"]))
        for b in pred_boxes
    ]
    gts = [
        Box(
            str(g["class_name"]),
            tuple(float(v) for v in g["xyxy"]),
            ignored=bool(g.get("ignore", False)),
        )
        for g in gt_boxes
    ]
    res = edit_targets(preds, gts, BDD10_SET, pair_iou=0.50, keep_iou=0.75)
    counts = res["counts"]
    delete_n = int(counts.get("delete", 0))
    add_n = int(counts.get("add", 0))
    relabel_n = int(counts.get("relabel", 0))
    resize_n = int(counts.get("resize", 0))
    both_n = int(counts.get("both", 0))
    tp_n = int(counts.get("TP", 0))
    b_existing = delete_n + relabel_n + resize_n + 2 * both_n
    b_missed = add_n
    b_full = int(res["B_full"])
    return {
        "B_full": b_full,
        "B_existing": b_existing,
        "B_missed": b_missed,
        "TP": tp_n,
        "delete": delete_n,
        "add": add_n,
        "relabel": relabel_n,
        "resize": resize_n,
        "both": both_n,
        "N_GT_supported": int(res["N_GT_supported"]),
        "source": "t04_primary_snapshot",
    }


def _normalize_b_full_row(raw: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    iid = str(raw["image_id"])
    counts = raw.get("counts") if isinstance(raw.get("counts"), dict) else raw
    delete_n = int(counts.get("delete", 0) or 0)
    add_n = int(counts.get("add", 0) or 0)
    relabel_n = int(counts.get("relabel", 0) or 0)
    resize_n = int(counts.get("resize", 0) or 0)
    both_n = int(counts.get("both", 0) or 0)
    tp_n = int(counts.get("TP", counts.get("tp", 0)) or 0)
    raw_b_full = raw.get("B_full", raw.get("b_full"))
    has_op_breakdown = any(k in counts for k in ("delete", "add", "relabel", "resize", "both"))
    b_existing = (
        int(raw["B_existing"])
        if raw.get("B_existing") is not None
        else (delete_n + relabel_n + resize_n + 2 * both_n if has_op_breakdown else None)
    )
    b_missed = (
        int(raw["B_missed"])
        if raw.get("B_missed") is not None
        else (add_n if has_op_breakdown else None)
    )
    if raw_b_full is not None and raw_b_full != "":
        b_full = int(raw_b_full)
    elif has_op_breakdown:
        b_full = delete_n + add_n + relabel_n + resize_n + 2 * both_n
    else:
        raise ValueError(f"Row for image_id={iid} lacks B_full and operation counts")
    return iid, {
        "B_full": b_full,
        "B_existing": b_existing,
        "B_missed": b_missed,
        "TP": tp_n,
        "delete": delete_n,
        "add": add_n,
        "relabel": relabel_n,
        "resize": resize_n,
        "both": both_n,
        "source": "external_b_full_table",
        # Provenance fields of a P4 edit_cost row, used to prove the table describes the evaluated S1
        **({"n_pred": int(raw["n_pred"])} if raw.get("n_pred") is not None else {}),
        **({"weights_sha256": str(raw["weights_sha256"])} if raw.get("weights_sha256") else {}),
    }


def load_b_full_table(source: Optional[Union[Path, Sequence[Dict[str, Any]]]]) -> Dict[str, Dict[str, Any]]:
    """Load precomputed B_full table from CSV, JSON, JSONL, or already-loaded rows."""
    if source is None:
        return {}
    if isinstance(source, (list, tuple)):
        rows: List[Dict[str, Any]] = [dict(r) for r in source]
    else:
        p = Path(source)
        if not p.is_file():
            raise FileNotFoundError(f"B_full table not found: {p}")
        suffix = p.suffix.lower()
        if suffix == ".csv":
            with p.open("r", encoding="utf-8-sig", newline="") as handle:
                rows = list(csv.DictReader(handle))
        elif suffix == ".jsonl":
            rows = load_rows(p)
        else:
            doc = load_json(p)
            if isinstance(doc, list):
                rows = doc
            elif isinstance(doc, dict) and isinstance(doc.get("rows"), list):
                rows = doc["rows"]
            elif isinstance(doc, dict):
                rows = [{"image_id": k, **v} for k, v in doc.items() if isinstance(v, dict)]
            else:
                raise ValueError(f"Unsupported B_full JSON structure: {p}")

    table: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        iid, normalized = _normalize_b_full_row(row)
        table[iid] = normalized
    return table


def safe_spearman(x: Sequence[float], y: Sequence[float]) -> Dict[str, Any]:
    """Compute Spearman rho and two-sided p-value without NaN or constant-input warnings."""
    n = len(x)
    if n < 3:
        return {"n": n, "rho": None, "p_value": None, "status": "insufficient_samples"}
    ax = np.asarray(x, dtype=np.float64)
    ay = np.asarray(y, dtype=np.float64)
    if not (np.all(np.isfinite(ax)) and np.all(np.isfinite(ay))):
        return {"n": n, "rho": None, "p_value": None, "status": "non_finite_values"}
    if np.ptp(ax) == 0.0 or np.ptp(ay) == 0.0:
        return {"n": n, "rho": None, "p_value": None, "status": "constant_input"}
    res = spearmanr(ax, ay)
    rho = float(res.statistic)
    pval = float(res.pvalue)
    if not (math.isfinite(rho) and math.isfinite(pval)):
        return {"n": n, "rho": None, "p_value": None, "status": "non_finite_result"}
    return {"n": n, "rho": round(rho, 6), "p_value": pval, "status": "ok"}


def evaluate_q11_gate(effort_vals: Sequence[float], b_full_vals: Sequence[float]) -> Dict[str, Any]:
    """Check pre-registered Q11 criterion: Spearman rho >= 0.5 and p < 0.01."""
    stat = safe_spearman(effort_vals, b_full_vals)
    if stat["status"] != "ok":
        return {
            **stat,
            "rho_threshold": 0.5,
            "p_threshold": 0.01,
            "effort_level_enabled": False,
            "gate_status": "NOT_EVALUABLE_MISSING_OR_CONSTANT",
            "display_field": "effort_proxy",
        }
    passed = bool(stat["rho"] >= 0.5 and stat["p_value"] < 0.01)
    return {
        **stat,
        "rho_threshold": 0.5,
        "p_threshold": 0.01,
        "effort_level_enabled": passed,
        "gate_status": "PASSED_ENABLE_EFFORT_LEVEL" if passed else "FAILED_KEEP_EFFORT_PROXY",
        "display_field": "effort_level" if passed else "effort_proxy",
    }


def compute_calibration_metrics(box_records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute Brier score and 10-bin calibration reliability table on scored boxes."""
    scored = [
        r for r in box_records
        if r.get("p_tp") is not None and r.get("y_tp") in (0, 1)
    ]
    n_total = len([r for r in box_records if r.get("y_tp") in (0, 1)])
    n_scored = len(scored)
    n_null = n_total - n_scored
    if n_scored == 0:
        return {
            "n_boxes_total": n_total,
            "n_boxes_scored": 0,
            "n_boxes_null": n_null,
            "status": "unavailable",
            "brier_p_tp": None,
            "brier_conf": None,
            "brier_improvement": None,
            "ece_p_tp": None,
            "ece_conf": None,
            "acc_at_05_p_tp": None,
            "acc_at_05_conf": None,
            "tp_rate": None,
            "bins": [],
        }

    p_arr = np.asarray([float(r["p_tp"]) for r in scored], dtype=np.float64)
    c_arr = np.asarray([float(r["conf"]) for r in scored], dtype=np.float64)
    y_arr = np.asarray([float(r["y_tp"]) for r in scored], dtype=np.float64)

    brier_p = float(np.mean((p_arr - y_arr) ** 2))
    brier_c = float(np.mean((c_arr - y_arr) ** 2))
    acc_p = float(np.mean((p_arr >= 0.5) == y_arr))
    acc_c = float(np.mean((c_arr >= 0.5) == y_arr))

    bins: List[Dict[str, Any]] = []
    ece_p = 0.0
    ece_c = 0.0
    for idx in range(10):
        lo = idx * 0.1
        hi = (idx + 1) * 0.1
        if idx < 9:
            mask_p = (p_arr >= lo) & (p_arr < hi)
            mask_c = (c_arr >= lo) & (c_arr < hi)
        else:
            mask_p = (p_arr >= lo) & (p_arr <= 1.0 + 1e-12)
            mask_c = (c_arr >= lo) & (c_arr <= 1.0 + 1e-12)
        cnt_p = int(np.sum(mask_p))
        cnt_c = int(np.sum(mask_c))
        mean_p = float(np.mean(p_arr[mask_p])) if cnt_p else None
        emp_p = float(np.mean(y_arr[mask_p])) if cnt_p else None
        gap_p = abs(mean_p - emp_p) if (mean_p is not None and emp_p is not None) else None
        if gap_p is not None:
            ece_p += (cnt_p / n_scored) * gap_p

        mean_c = float(np.mean(c_arr[mask_c])) if cnt_c else None
        emp_c = float(np.mean(y_arr[mask_c])) if cnt_c else None
        gap_c = abs(mean_c - emp_c) if (mean_c is not None and emp_c is not None) else None
        if gap_c is not None:
            ece_c += (cnt_c / n_scored) * gap_c

        bins.append(
            {
                "bin_index": idx,
                "bin_label": f"[{lo:.1f}, {hi:.1f}{']' if idx == 9 else ')'}",
                "count_p_tp": cnt_p,
                "mean_p_tp": round(mean_p, 6) if mean_p is not None else None,
                "empirical_tp_rate": round(emp_p, 6) if emp_p is not None else None,
                "abs_gap_p_tp": round(gap_p, 6) if gap_p is not None else None,
                "count_conf": cnt_c,
                "mean_conf": round(mean_c, 6) if mean_c is not None else None,
                "empirical_tp_rate_conf": round(emp_c, 6) if emp_c is not None else None,
            }
        )

    return {
        "n_boxes_total": n_total,
        "n_boxes_scored": n_scored,
        "n_boxes_null": n_null,
        "status": "ok",
        "brier_p_tp": round(brier_p, 6),
        "brier_conf": round(brier_c, 6),
        "brier_improvement": round(brier_c - brier_p, 6),
        "ece_p_tp": round(ece_p, 6),
        "ece_conf": round(ece_c, 6),
        "acc_at_05_p_tp": round(acc_p, 6),
        "acc_at_05_conf": round(acc_c, 6),
        "tp_rate": round(float(np.mean(y_arr)), 6),
        "bins": bins,
    }


def compute_precision_at_k(
    rows: Sequence[Dict[str, Any]],
    sort_key_fn: Any,
    *,
    k_values: Sequence[int] = (25, 50, 100),
    high_threshold: Optional[float] = None,
) -> Dict[str, Any]:
    """Compute Precision@k for high true edit burden (B_full >= P85) and any edit (B_full > 0)."""
    if not rows:
        return {"n_ranked": 0, "high_b_full_threshold": high_threshold, "k_metrics": {}}
    if high_threshold is None:
        high_threshold = float(np.percentile([float(r["B_full"]) for r in rows], 85))
    ordered = sorted(rows, key=sort_key_fn, reverse=True)
    n_ranked = len(ordered)
    k_metrics: Dict[str, Any] = {}
    for k in k_values:
        k_eff = min(int(k), n_ranked)
        top = ordered[:k_eff]
        p_high = sum(1 for r in top if float(r["B_full"]) >= high_threshold) / k_eff
        p_any = sum(1 for r in top if float(r["B_full"]) > 0) / k_eff
        mean_bf = float(np.mean([float(r["B_full"]) for r in top]))
        k_metrics[str(k)] = {
            "k_requested": int(k),
            "k_effective": k_eff,
            "truncated": n_ranked < int(k),
            "precision_high_burden": round(p_high, 6),
            "precision_any_edit": round(p_any, 6),
            "mean_b_full": round(mean_bf, 4),
        }
    return {
        "n_ranked": n_ranked,
        "high_b_full_threshold": round(float(high_threshold), 4),
        "k_metrics": k_metrics,
    }


def s1_to_m31_prediction(
    s1_row: Dict[str, Any],
    *,
    inference_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Adapt an S1 (m31.pal.prediction.v1) record into m31.prediction.v1 for B0/B1/T-13 helpers."""
    cfg = inference_config or {}
    weights_sha = s1_row.get("weights_sha256") or ("0" * 64)
    boxes = []
    for box in s1_row.get("boxes", []):
        cls_name = str(box["class_name"])
        boxes.append(
            {
                "box_id": str(box["box_id"]),
                "xyxy": [float(v) for v in box["xyxy"]],
                "class_canonical": cls_name,
                "class_original": cls_name,
                "confidence": float(box["conf"]),
                "in_supported_scope": cls_name in BDD10_SET,
                "raw_immutable": True,
            }
        )
    return {
        "schema_version": "m31.prediction.v1",
        "image_id": str(s1_row["image_id"]),
        "image_hash": str(s1_row["image_sha256"]),
        "image_width": int(s1_row["image_width"]),
        "image_height": int(s1_row["image_height"]),
        "model_requested": str(s1_row["detector_id"]),
        "model_resolved": str(s1_row["detector_id"]),
        "weights_sha256": str(weights_sha),
        "scope_id": "bdd10",
        "class_names_source": "explicit_mapping_verified",
        "raw_confidence_scale": "0_1",
        "inference_config": {
            "imgsz": int(cfg.get("imgsz", 640)),
            "conf_threshold": float(cfg.get("conf_threshold", 0.3)),
            "iou_threshold": float(cfg.get("nms_iou", cfg.get("iou_threshold", 0.5))),
            "device": str(cfg.get("device", "cpu")),
        },
        "boxes": boxes,
    }


def load_al_metrics(path: Optional[Path]) -> Optional[Dict[str, Any]]:
    """Load AL round-by-round mAP@0.5 results from CSV or JSON and aggregate mean +- std."""
    if path is None:
        return None
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"AL metrics file not found: {p}")

    raw_rows: List[Dict[str, Any]] = []
    if p.suffix.lower() == ".csv":
        with p.open("r", encoding="utf-8-sig", newline="") as handle:
            raw_rows = list(csv.DictReader(handle))
    elif p.suffix.lower() == ".jsonl":
        raw_rows = load_rows(p)
    else:
        doc = load_json(p)
        if isinstance(doc, list):
            raw_rows = doc
        elif isinstance(doc, dict) and isinstance(doc.get("rows"), list):
            raw_rows = doc["rows"]
        else:
            raise ValueError(f"Unsupported AL metrics JSON structure in {p}")

    grouped: Dict[Tuple[str, int], List[Dict[str, Any]]] = defaultdict(list)
    for row in raw_rows:
        method = str(row.get("method") or row.get("strategy") or "").strip()
        round_id = int(row.get("round") or row.get("round_id"))
        if not method:
            continue
        grouped[(method, round_id)].append(row)

    aggregated: List[Dict[str, Any]] = []
    for (method, round_id), items in sorted(grouped.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        def _stats(keys: Sequence[str]) -> Tuple[Optional[float], Optional[float]]:
            vals: List[float] = []
            for item in items:
                for k in keys:
                    if item.get(k) not in (None, ""):
                        vals.append(float(item[k]))
                        break
            if not vals:
                return None, None
            mean_v = float(np.mean(vals))
            std_v = float(np.std(vals, ddof=1)) if len(vals) > 1 else 0.0
            return round(mean_v, 4), round(std_v, 4)

        map_mean, map_std = _stats(("map50_all", "map50", "mAP50", "map_50", "mAP_50", "test_map50"))
        slice_mean, slice_std = _stats(("ap50_scope", "slice_ap50", "target_slice_ap50", "ap50_slice"))
        rare_mean, _ = _stats(("rare_class_selected_pct", "rare_class_pct", "rare_pct"))
        sec_mean, _ = _stats(("selection_time_sec", "select_seconds", "selection_seconds"))
        train_min_mean, _ = _stats(("train_time_min",))
        calib_map_mean, _ = _stats(("calib_map50",))
        n_labeled_vals = [int(it["n_labeled"]) for it in items if it.get("n_labeled") not in (None, "")]
        aggregated.append(
            {
                "method": method,
                "round_id": round_id,
                "n_labeled": n_labeled_vals[0] if n_labeled_vals else None,
                "n_seeds": len(items),
                "map50_mean": map_mean,
                "map50_std": map_std,
                "slice_ap50_mean": slice_mean,
                "slice_ap50_std": slice_std,
                "rare_class_pct_mean": rare_mean,
                "select_seconds_mean": sec_mean,
                "train_time_min_mean": train_min_mean,
                "calib_map50_mean": calib_map_mean,
            }
        )
    return {"source": str(p), "n_raw_rows": len(raw_rows), "aggregated": aggregated}


FAULT_INJECTION_SCHEMA_P4 = "m31.v223.fault_injection_report.v1"


def _normalize_p4_fault_scenarios(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Flatten P4's fault_injection_round*.json scenarios into the row shape used by results.md."""
    rows: List[Dict[str, Any]] = []
    for scenario in doc.get("scenarios") or []:
        if not isinstance(scenario, dict):
            continue
        image_level = scenario.get("image_level") or {}
        box_level = scenario.get("box_level") or {}
        rows.append(
            {
                "fault_type": scenario.get("scenario"),
                "count": scenario.get("n_injected_boxes"),
                "n_injected_images": scenario.get("n_injected_images"),
                "recall": image_level.get("combined_calib_thr_recall"),
                "recall_kind": "image_level_combined_calib_threshold",
                "recall_autoqc": image_level.get("autoqc_delta_recall"),
                "recall_pal": image_level.get("pal_calib_thr_recall"),
                "box_recall_combined": box_level.get("combined_calib_thr_recall"),
                "false_alarm_clean": image_level.get("clean_false_alarm_combined"),
                "false_alarm_clean_autoqc": image_level.get("clean_false_alarm_autoqc"),
                "false_alarm_clean_pal": image_level.get("clean_false_alarm_pal"),
                "note": scenario.get("note"),
            }
        )
    return rows


def load_fault_injection(source: Optional[Union[Path, Dict[str, Any]]]) -> Optional[Dict[str, Any]]:
    """Load Step 6.4 fault-injection results from P4's report (path or dict), a CSV, or a legacy {by_fault} dict."""
    if source is None:
        return None
    if isinstance(source, dict):
        doc: Any = source
        src = str(doc.get("schema_version") or "preloaded_dict")
    else:
        p = Path(source)
        if not p.is_file():
            raise FileNotFoundError(f"Fault injection file not found: {p}")
        src = str(p)
        if p.suffix.lower() == ".csv":
            with p.open("r", encoding="utf-8-sig", newline="") as handle:
                return {"source": src, "by_fault": list(csv.DictReader(handle)), "false_alarm_clean": None}
        doc = load_json(p)

    if isinstance(doc, list):
        return {"source": src, "by_fault": doc, "false_alarm_clean": None}
    if isinstance(doc, dict):
        rows = doc.get("by_fault") or doc.get("rows") or []
        if not rows and isinstance(doc.get("scenarios"), list):
            rows = _normalize_p4_fault_scenarios(doc)
        alarms = [float(r["false_alarm_clean"]) for r in rows if isinstance(r, dict) and r.get("false_alarm_clean") is not None]
        return {
            "source": src,
            "schema_version": doc.get("schema_version"),
            "by_fault": rows,
            "false_alarm_clean": doc.get("false_alarm_clean"),
            "false_alarm_clean_range": [min(alarms), max(alarms)] if alarms else None,
            "split": doc.get("split"),
            "n_test_images": doc.get("n_test_images"),
            "estimator": doc.get("estimator"),
            "calib_thresholds": doc.get("calib_thresholds"),
            "notes": doc.get("notes"),
        }
    raise ValueError(f"Unsupported fault injection format in {src}")


# ---------------------------------------------------------------- Test mAP@0.5 (P1 ap_test_eval cache + GT Test)
# Convention locked in reports/m31_v223/ap_test_prereg_addendum.md before any GT Test was available:
# it replicates Ultralytics 8.4.x DetectionValidator.match_predictions + ap_per_class/compute_ap at IoU 0.50.
AP_IOU_EVAL = 0.5
AP_RECALL_POINTS = np.linspace(0.0, 1.0, 101)
AP_CONVENTION_ID = "ultralytics_8.4_ap_per_class_replica_iou50"


def pairwise_iou(first: np.ndarray, second: np.ndarray) -> np.ndarray:
    """Pairwise IoU of two (N, 4)/(M, 4) xyxy arrays with the eps used by Ultralytics box_iou."""
    if len(first) == 0 or len(second) == 0:
        return np.zeros((len(first), len(second)), dtype=np.float64)
    tl = np.maximum(first[:, None, :2], second[None, :, :2])
    br = np.minimum(first[:, None, 2:], second[None, :, 2:])
    wh = np.clip(br - tl, 0.0, None)
    inter = wh[..., 0] * wh[..., 1]
    area_first = (first[:, 2] - first[:, 0]) * (first[:, 3] - first[:, 1])
    area_second = (second[:, 2] - second[:, 0]) * (second[:, 3] - second[:, 1])
    return inter / (area_first[:, None] + area_second[None, :] - inter + 1e-7)


def match_tp_greedy_conf_desc(
    gt_xyxy: np.ndarray,
    gt_cls: np.ndarray,
    pred_xyxy: np.ndarray,
    pred_cls: np.ndarray,
    pred_conf: np.ndarray,
    *,
    iou_thr: float = AP_IOU_EVAL,
) -> np.ndarray:
    """Per-image TP flags replicating Ultralytics match_predictions at one IoU threshold.

    Detections are visited in descending confidence; each one claims the best still-unclaimed
    same-class ground-truth box with IoU >= iou_thr (1 GT is claimed at most once).
    """
    tp = np.zeros(len(pred_conf), dtype=bool)
    if len(pred_conf) == 0 or len(gt_cls) == 0:
        return tp
    iou = pairwise_iou(gt_xyxy, pred_xyxy) * (gt_cls[:, None] == pred_cls[None, :])
    claimed = np.zeros(len(gt_cls), dtype=bool)
    for j in np.argsort(-pred_conf, kind="stable"):
        available = np.where(claimed, 0.0, iou[:, j])
        k = int(available.argmax())
        if available[k] >= iou_thr:
            tp[j] = True
            claimed[k] = True
    return tp


def ap_101_points(recall: np.ndarray, precision: np.ndarray) -> float:
    """AP from a PR curve exactly as Ultralytics 8.4.x compute_ap: precision envelope, 101-point
    trapezoid, and zero precision beyond the last attained recall."""
    mrec = np.concatenate(([0.0], recall, [recall[-1] if len(recall) else 1.0], [1.0]))
    mpre = np.concatenate(([1.0], precision, [0.0], [0.0]))
    mpre = np.flip(np.maximum.accumulate(np.flip(mpre)))
    trapz = getattr(np, "trapezoid", None) or np.trapz
    return float(trapz(np.interp(AP_RECALL_POINTS, mrec, mpre), AP_RECALL_POINTS))


def compute_ap50_per_class(
    tp: np.ndarray,
    conf: np.ndarray,
    pred_cls: np.ndarray,
    target_cls: np.ndarray,
    *,
    eps: float = 1e-16,
) -> Dict[int, Dict[str, Any]]:
    """Per-class AP@0.50 with the Ultralytics 8.4.x ap_per_class convention.

    Classes without any ground truth are absent from the result and therefore do not enter the mean;
    a class with ground truth but no predictions scores 0.
    """
    order = np.argsort(-conf)
    tp, conf, pred_cls = tp[order], conf[order], pred_cls[order]
    out: Dict[int, Dict[str, Any]] = {}
    for c in np.unique(target_cls):
        mask = pred_cls == c
        n_gt = int(np.sum(target_cls == c))
        ap_value = 0.0
        if np.any(mask):
            tpc = np.cumsum(tp[mask].astype(np.float64))
            fpc = np.cumsum(~tp[mask])
            ap_value = ap_101_points(tpc / (n_gt + eps), tpc / (tpc + fpc))
        out[int(c)] = {"ap50": ap_value, "n_gt": n_gt, "n_pred": int(np.sum(mask))}
    return out


def compute_map50(
    image_ids: Sequence[str],
    get_predictions: Callable[[str], Tuple[np.ndarray, np.ndarray, np.ndarray]],
    gt_docs: Mapping[str, Dict[str, Any]],
    class_names: Sequence[str] = BDD10_CLASSES,
) -> Dict[str, Any]:
    """mAP@0.5 over ``image_ids`` from cached predictions and GT documents.

    ``get_predictions(image_id)`` returns (xyxy, class_index, conf) arrays in original-image pixels.
    GT boxes flagged ``ignore`` or outside ``class_names`` are excluded, as in the Ultralytics dataset.
    """
    name_to_idx = {name: idx for idx, name in enumerate(class_names)}
    tp_all, conf_all, pred_cls_all, target_cls_all = [], [], [], []
    n_ignored_gt = 0
    for iid in image_ids:
        gt_doc = gt_docs.get(iid)
        if gt_doc is None:
            raise ContractError(f"compute_map50: missing GT document for image_id={iid}")
        gt_xyxy, gt_cls = [], []
        for g in gt_doc.get("boxes", []):
            cls_idx = name_to_idx.get(str(g.get("class_name")))
            if cls_idx is None or bool(g.get("ignore", False)):
                n_ignored_gt += 1
                continue
            gt_xyxy.append([float(v) for v in g["xyxy"]])
            gt_cls.append(cls_idx)
        gt_cls_arr = np.asarray(gt_cls, dtype=np.int64)
        target_cls_all.append(gt_cls_arr)
        xyxy, cls_idx, conf = get_predictions(iid)
        if len(conf) == 0:
            continue
        tp_all.append(match_tp_greedy_conf_desc(np.asarray(gt_xyxy, dtype=np.float64).reshape(-1, 4), gt_cls_arr, xyxy, cls_idx, conf))
        conf_all.append(np.asarray(conf, dtype=np.float64))
        pred_cls_all.append(np.asarray(cls_idx, dtype=np.int64))

    target_cls = np.concatenate(target_cls_all) if target_cls_all else np.zeros(0, dtype=np.int64)
    if tp_all:
        per_class = compute_ap50_per_class(np.concatenate(tp_all), np.concatenate(conf_all), np.concatenate(pred_cls_all), target_cls)
    else:
        per_class = {int(c): {"ap50": 0.0, "n_gt": int(np.sum(target_cls == c)), "n_pred": 0} for c in np.unique(target_cls)}
    ap_values = [v["ap50"] for v in per_class.values()]
    return {
        "convention": AP_CONVENTION_ID,
        "iou": AP_IOU_EVAL,
        "n_images": len(image_ids),
        "n_gt_boxes": int(len(target_cls)),
        "n_pred_boxes": int(sum(len(c) for c in conf_all)),
        "n_ignored_gt_boxes": n_ignored_gt,
        "map50": round(float(np.mean(ap_values)), 6) if ap_values else None,
        "n_classes_with_gt": len(ap_values),
        "ap50": {class_names[c]: round(v["ap50"], 6) for c, v in sorted(per_class.items())},
        "n_gt": {class_names[c]: v["n_gt"] for c, v in sorted(per_class.items())},
    }


BDD10_RARE_CLASSES = frozenset({"train", "bus", "motorcycle", "bicycle", "rider"})


def _open_handoff_reader(path: Path):
    """Return (names_list, read_bytes_fn, close_fn) for a P2 handoff ZIP or directory."""
    if path.is_dir():
        root = path.resolve()
        names = [
            p.relative_to(root).as_posix()
            for p in sorted(root.rglob("*"))
            if p.is_file()
        ]
        return names, lambda rel: (root / rel).read_bytes(), lambda: None
    if path.is_file() and path.suffix.lower() == ".zip":
        zf = zipfile.ZipFile(path, "r")
        names = [info.filename for info in zf.infolist() if not info.is_dir()]
        return names, zf.read, zf.close
    raise FileNotFoundError(f"Handoff must be a .zip file or a directory: {path}")


AL_METRICS_FIELDNAMES = [
    "method",
    "seed",
    "round_id",
    "n_labeled",
    "map50_all",
    "ap50_scope",
    "rare_class_selected_pct",
    "selection_time_sec",
    "train_time_min",
    "calib_map50",
    "test_evaluated",
    "checkpoint_sha256",
    "test_predictions_verified",
]


def verify_and_ingest_p2_handoff(
    handoff_paths: Sequence[Path],
    *,
    pool_gt_dir: Optional[Path] = None,
    out_dir: Optional[Path] = None,
    audit_md_path: Optional[Path] = None,
    csv_out_path: Optional[Path] = None,
    selected_ids_out_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Verify SHA-256 hashes & selection-chain integrity of P2 AL handoff ZIP(s)/dir(s)."""
    if not handoff_paths:
        raise ValueError("At least one P2 handoff path is required")

    metrics_rows: List[Dict[str, Any]] = []
    selected_by_method: Dict[str, Dict[str, Any]] = {}
    package_audits: List[Dict[str, Any]] = []

    for hpath in handoff_paths:
        hp = Path(hpath)
        names, read_bytes, close_fn = _open_handoff_reader(hp)
        try:
            name_set = set(names)
            # 1. Verify file_hashes.json if present
            file_hashes_checked = 0
            if "file_hashes.json" in name_set:
                expected_hashes = json.loads(read_bytes("file_hashes.json").decode("utf-8-sig"))
                for rel, exp_sha in expected_hashes.items():
                    if rel not in name_set:
                        raise ContractError(f"{hp.name}: missing hashed file {rel}")
                    actual = hashlib.sha256(read_bytes(rel)).hexdigest()
                    if actual != exp_sha:
                        raise ContractError(f"{hp.name}: SHA-256 mismatch on {rel}")
                    file_hashes_checked += 1

            # 2. Locate handoff manifest
            manifest_candidates = [
                n for n in names
                if n.endswith("_handoff_manifest.json") or n == "handoff_manifest.json"
            ]
            if not manifest_candidates:
                raise ContractError(f"{hp.name}: missing *_handoff_manifest.json")
            manifest_name = manifest_candidates[0]
            manifest = json.loads(read_bytes(manifest_name).decode("utf-8-sig"))

            # 3. Verify P4 split/lock/leakage evidence inside handoff
            s3_rel = "p4/split_manifest.jsonl" if "p4/split_manifest.jsonl" in name_set else "split_manifest.jsonl"
            if s3_rel not in name_set:
                raise ContractError(f"{hp.name}: missing split_manifest.jsonl")
            s3_raw = read_bytes(s3_rel)
            s3_sha = hashlib.sha256(s3_raw).hexdigest()
            declared_s3_sha = manifest.get("source_split_manifest_sha256") or manifest.get("split_manifest_sha256")
            if declared_s3_sha and s3_sha != declared_s3_sha:
                raise ContractError(f"{hp.name}: split_manifest.jsonl SHA-256 mismatch")

            s3_rows = [json.loads(line) for line in s3_raw.decode("utf-8").splitlines() if line.strip()]
            pool_ids = {str(r["image_id"]) for r in s3_rows if r["split"] == "pool"}
            holdout_ids = {str(r["image_id"]) for r in s3_rows if r["split"] in ("calib", "test")}
            test_ids = {str(r["image_id"]) for r in s3_rows if r["split"] == "test"}

            leak_rel = "p4/leakage.json" if "p4/leakage.json" in name_set else "leakage.json"
            if leak_rel in name_set:
                leak_doc = json.loads(read_bytes(leak_rel).decode("utf-8-sig"))
                if not leak_doc.get("passed"):
                    raise ContractError(f"{hp.name}: p4/leakage.json passed is false")

            lock_rel = "p4/test.lock.json" if "p4/test.lock.json" in name_set else "test.lock.json"
            if lock_rel in name_set:
                lock_doc = json.loads(read_bytes(lock_rel).decode("utf-8-sig"))
                lock_entries = lock_doc.get("entries") or []
                if {str(e["image_id"]) for e in lock_entries} != test_ids:
                    raise ContractError(f"{hp.name}: p4/test.lock.json entries != S3 test IDs")

            # 4. Verify each round's weights/selection chain
            test_evaluated = bool(manifest.get("Test_evaluated", False))
            rounds_sorted = sorted(manifest.get("rounds", []), key=lambda item: int(item["round_id"]))
            prev_labeled: set[str] = set()
            round_summaries: List[Dict[str, Any]] = []

            for rinfo in rounds_sorted:
                rid = int(rinfo["round_id"])
                method = str(rinfo["method"]).strip()
                seed = int(rinfo.get("seed", manifest.get("recipe", {}).get("seed", 31)))

                ckpt_rel = str(rinfo["checkpoint_path"])
                run_rel = str(rinfo["run_path"])
                sel_rel = str(rinfo["selection_path"])
                for rel, sha_key in (
                    (ckpt_rel, "checkpoint_sha256"),
                    (run_rel, "run_sha256"),
                    (sel_rel, "selection_sha256"),
                ):
                    if rel not in name_set:
                        raise ContractError(f"{hp.name}: missing round {rid} file {rel}")
                    if rinfo.get(sha_key):
                        actual = hashlib.sha256(read_bytes(rel)).hexdigest()
                        if actual != rinfo[sha_key]:
                            raise ContractError(f"{hp.name}: round {rid} {sha_key} mismatch on {rel}")

                sel_doc = json.loads(read_bytes(sel_rel).decode("utf-8-sig"))
                selected_ids = [str(x) for x in sel_doc.get("selected_ids", [])]
                labeled_ids = [str(x) for x in sel_doc.get("labeled_ids", [])]

                if len(selected_ids) != len(set(selected_ids)):
                    raise ContractError(f"{hp.name}: round {rid} duplicate selected_ids")
                if prev_labeled and not set(selected_ids).isdisjoint(prev_labeled):
                    raise ContractError(f"{hp.name}: round {rid} re-selected already labeled IDs")
                expected_labeled = prev_labeled | set(selected_ids)
                if labeled_ids and set(labeled_ids) != expected_labeled:
                    raise ContractError(f"{hp.name}: round {rid} labeled_ids != cumulative selected_ids")
                effective_labeled = set(labeled_ids) if labeled_ids else expected_labeled
                if not effective_labeled.issubset(pool_ids) or not effective_labeled.isdisjoint(holdout_ids):
                    raise ContractError(f"{hp.name}: round {rid} labeled_ids leaked outside pool")
                prev_labeled = effective_labeled

                # Rare class % if pool GT is available
                rare_pct: Optional[float] = None
                if pool_gt_dir is not None and selected_ids:
                    n_rare_imgs = 0
                    n_gt_found = 0
                    for iid in selected_ids:
                        gt_file = Path(pool_gt_dir) / f"{iid}.json"
                        if gt_file.is_file():
                            n_gt_found += 1
                            gdoc = load_json(gt_file)
                            if any(str(b.get("class_name")) in BDD10_RARE_CLASSES for b in gdoc.get("boxes", [])):
                                n_rare_imgs += 1
                    if n_gt_found == len(selected_ids):
                        rare_pct = round(100.0 * n_rare_imgs / len(selected_ids), 2)

                acq = sel_doc.get("acquisition") if isinstance(sel_doc.get("acquisition"), dict) else {}
                sel_sec = acq.get("selection_time_sec", acq.get("elapsed_seconds", acq.get("seconds")))
                train_sec = rinfo.get("seconds")
                train_min = round(float(train_sec) / 60.0, 3) if train_sec is not None else None
                calib_csv = rinfo.get("calib_csv_epoch20") if isinstance(rinfo.get("calib_csv_epoch20"), dict) else {}
                calib_map50 = calib_csv.get("metrics/mAP50(B)")
                # Keep Test metrics strictly null until evaluated on locked Test
                test_map50 = rinfo.get("test_map50") if test_evaluated else None
                test_slice_ap50 = rinfo.get("test_ap50_scope") if test_evaluated else None

                row_metric = {
                    "method": method,
                    "seed": seed,
                    "round_id": rid,
                    "n_labeled": int(rinfo.get("train_images", len(effective_labeled))),
                    "map50_all": test_map50,
                    "ap50_scope": test_slice_ap50,
                    "rare_class_selected_pct": rare_pct,
                    "selection_time_sec": round(float(sel_sec), 3) if sel_sec is not None else None,
                    "train_time_min": train_min,
                    "calib_map50": round(float(calib_map50), 5) if calib_map50 is not None else None,
                    "test_evaluated": test_evaluated,
                    "checkpoint_sha256": str(rinfo["checkpoint_sha256"]),
                    # Turned on by verify_and_ingest_p1_handoff once P1's Test predictions for this checkpoint pass verification
                    "test_predictions_verified": False,
                }
                metrics_rows.append(row_metric)
                round_summaries.append(row_metric)

                method_bucket = selected_by_method.setdefault(method, {})
                method_bucket[str(rid)] = {
                    "round_id": rid,
                    "seed": seed,
                    "n_selected": len(selected_ids),
                    "n_labeled": len(effective_labeled),
                    "checkpoint_path": ckpt_rel,
                    "checkpoint_sha256": str(rinfo["checkpoint_sha256"]),
                    "selected_ids": selected_ids,
                }

            package_audits.append(
                {
                    "package": str(hp),
                    "manifest": manifest_name,
                    "experiment": manifest.get("experiment"),
                    "training_status": manifest.get("training_status"),
                    "test_evaluation_status": manifest.get("test_evaluation_status"),
                    "test_evaluated": test_evaluated,
                    "file_hashes_verified": file_hashes_checked,
                    "n_rounds": len(round_summaries),
                    "rounds": round_summaries,
                    "limits": manifest.get("limits", []),
                }
            )
        finally:
            close_fn()

    # Emit lightweight Git-committable artifacts (never copying .pt binaries)
    if out_dir is not None:
        odir = Path(out_dir)
        odir.mkdir(parents=True, exist_ok=True)
        csv_out_path = csv_out_path or (odir / "al_round_metrics.csv")
        selected_ids_out_path = selected_ids_out_path or (odir / "al_selected_ids_by_round.json")
        audit_md_path = audit_md_path or (odir / "p2_handoff_audit.md")

    if csv_out_path is not None:
        cp = Path(csv_out_path)
        cp.parent.mkdir(parents=True, exist_ok=True)
        fieldnames = list(AL_METRICS_FIELDNAMES)
        with cp.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            for r in metrics_rows:
                writer.writerow({k: ("" if r[k] is None else r[k]) for k in fieldnames})

    if selected_ids_out_path is not None:
        sp = Path(selected_ids_out_path)
        sp.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": "m31.v223.al_selected_ids.v1",
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "methods": selected_by_method,
        }
        sp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )

    if audit_md_path is not None:
        ap = Path(audit_md_path)
        ap.parent.mkdir(parents=True, exist_ok=True)
        now_str = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M (%Z)")
        md_lines = [
            "# Báo cáo tiếp nhận & kiểm chứng gói huấn luyện AL từ P2",
            "",
            f"> **Thời điểm kiểm tra:** `{now_str}`  ",
            "> **Người thực hiện (P5):** Đỗ Huy Kiên (`v223/eval`)  ",
            "> **Lưu ý nguyên tắc:** Số liệu `calib_map50` dưới đây chỉ là chỉ số tham chiếu trên `Calib` từ `results.csv` của Colab, **KHÔNG** phải kết quả trên tập `Test` khóa (`map50_all = null` cho tới khi chấm 5 checkpoint trên 1.000 ảnh `Test`).",
            "",
        ]
        for pkg in package_audits:
            md_lines.extend([
                f"## Gói: `{Path(pkg['package']).name}`",
                "",
                f"- **Thí nghiệm:** {pkg['experiment']}",
                f"- **Trạng thái huấn luyện / Test:** `{pkg['training_status']}` · `test_evaluated={pkg['test_evaluated']}`",
                f"- **Kiểm tra toàn vẹn SHA-256:** `{pkg['file_hashes_verified']}` tệp khớp 100% (bao gồm toàn bộ checkpoint `last.pt` — không commit nhị phân `.pt` lên Git).",
                "- **Kiểm tra chuỗi chọn ảnh & chống lộ dữ liệu:** 0 trùng lặp giữa các vòng, `labeled_ids` tăng lũy tiến `250 → 500 → 750 → 1000 → 1250`, 0 ảnh `calib`/`test` lọt vào tập train.",
                "",
                "| Vòng | Method | Seed | Số ảnh train | `map50_all` (Test) | `ap50_scope` | `calib_map50` *(tham chiếu)* | Thời gian train (phút) | Checkpoint SHA-256 (12 ký tự đầu) |",
                "|---:|---|---:|---:|---:|---:|---:|---:|---|",
            ])
            for rr in pkg["rounds"]:
                m_test = f"{rr['map50_all']:.4f}" if rr["map50_all"] is not None else "*(chờ Test)*"
                s_test = f"{rr['ap50_scope']:.4f}" if rr["ap50_scope"] is not None else "*(chờ Test)*"
                c_ref = f"{rr['calib_map50']:.5f}" if rr["calib_map50"] is not None else "N/A"
                t_min = f"{rr['train_time_min']:.2f}" if rr["train_time_min"] is not None else "N/A"
                md_lines.append(
                    f"| {rr['round_id']} | `{rr['method']}` | {rr['seed']} | {rr['n_labeled']} | "
                    f"{m_test} | {s_test} | {c_ref} | {t_min} | `{rr['checkpoint_sha256'][:12]}` |"
                )
            md_lines.append("")
        ap.write_text("\n".join(md_lines), encoding="utf-8", newline="\n")

    return {
        "schema_version": "m31.v223.p2_handoff_audit.v1",
        "packages": package_audits,
        "al_round_metrics_rows": metrics_rows,
        "selected_by_method": selected_by_method,
    }


def _find_zip_or_dir_member(names: Sequence[str], filename: str, label: str = "P3 handoff") -> str:
    """Locate a member either at archive root or inside a single top-level directory."""
    matches = [n for n in names if n == filename or n.endswith("/" + filename)]
    if len(matches) != 1:
        raise ContractError(f"Expected exactly 1 '{filename}' in {label}, found {len(matches)}: {matches}")
    return matches[0]


P4_DATA_REF = "origin/v223/data"


def _git_show(ref: str, rel_path: str) -> bytes:
    """Read one blob straight out of a git ref without touching the working tree."""
    import subprocess

    try:
        return subprocess.check_output(
            ["git", "-C", str(REPO_ROOT), "show", f"{ref}:{rel_path}"],
            stderr=subprocess.DEVNULL,
        )
    except subprocess.CalledProcessError as exc:
        raise ContractError(f"Cannot read '{rel_path}' from git ref '{ref}' in {REPO_ROOT}") from exc


def _git_rev_parse(ref: str) -> str:
    import subprocess

    try:
        return subprocess.check_output(
            ["git", "-C", str(REPO_ROOT), "rev-parse", ref], stderr=subprocess.DEVNULL
        ).decode().strip()
    except subprocess.CalledProcessError as exc:
        raise ContractError(f"Unknown git ref '{ref}' in {REPO_ROOT}") from exc


def _normalize_lf_bytes(raw: bytes) -> bytes:
    """Handoff hashes (lock, pal_report, manifests) are recorded over LF bytes; a Windows
    checkout with `core.autocrlf=true` exposes CRLF on disk. Always hash normalized bytes."""
    return raw.replace(b"\r\n", b"\n")


def _load_s3_rows_with_fallback(s3_path: Optional[Path]) -> Tuple[Dict[str, Dict[str, Any]], str]:
    """Load S3 split_manifest.jsonl from explicit path, local data/v223, or the P4 data branch."""
    if s3_path is not None:
        raw = Path(s3_path).read_bytes()
    else:
        local_s3 = REPO_ROOT / "data" / "v223" / "split_manifest.jsonl"
        raw = (
            local_s3.read_bytes()
            if local_s3.is_file()
            else _git_show(P4_DATA_REF, "data/v223/split_manifest.jsonl")
        )
    raw = _normalize_lf_bytes(raw)
    s3_sha = hashlib.sha256(raw).hexdigest()
    rows = [json.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]
    return _index_by_image_id(rows, "s3_split"), s3_sha


def _classify_effort_proxy(expected_fp: float, p50: float, p85: float) -> str:
    if expected_fp < p50:
        return "low"
    if expected_fp < p85:
        return "medium"
    return "high"


P3_DOWNSTREAM_INPUTS: Tuple[Tuple[str, str], ...] = (
    ("`S1` trên `Test` cùng vòng — P1 (Duy)", "lấy `xyxy`, `conf`, `class_name`, `pre_nms_count` qua `box_id`"),
    ("`B_full` / `GT` tập `Test` — P4 (Hùng)", "cổng Q11 (`effort_proxy` vs `B_full`), `Precision@k`, Brier trên `Test`"),
)
P3_INPUT_PENDING = "*(chưa nhận — chưa có trên gói P4 hay nhánh dữ liệu P4)*"


def _describe_clc_per_class(
    clc_params: Dict[str, Any], target_class: str
) -> Dict[str, Any]:
    """Summarize which classes received a class-specific CLC versus the pooled fallback."""
    per_class = clc_params.get("per_class") if isinstance(clc_params.get("per_class"), dict) else {}
    pooled = clc_params.get("pooled") if isinstance(clc_params.get("pooled"), dict) else {}
    params = {c: p for c, p in per_class.items() if isinstance(p, dict)}
    own = sorted(c for c, p in params.items() if p.get("source") == "class")
    fallback = sorted(c for c, p in params.items() if p.get("source") != "class")
    target = params.get(target_class, {})
    if target.get("source") == "class":
        target_txt = f"`{target_class}` dùng CLC riêng: `{target.get('n_tp')} TP / {target.get('n_fp')} FP`"
    elif target:
        target_txt = f"`{target_class}` fallback sang `pooled` (thiếu mẫu)"
    else:
        target_txt = f"`{target_class}` không có trong `per_class`"
    pooled_txt = (
        f"`pooled`: `{pooled.get('n_tp')} TP / {pooled.get('n_fp')} FP`" if pooled else "`pooled`: N/A"
    )
    return {"own": own, "fallback": fallback, "target_txt": target_txt, "pooled_txt": pooled_txt}


def render_p3_handoff_audit_md(audit: Dict[str, Any], handoff_status: Optional[Dict[str, str]] = None) -> str:
    """Render p3_handoff_audit.md; handoff_status overrides the default 'pending' notes per downstream input."""
    status = handoff_status or {}
    pol = audit["calib_effort_policy"]
    q = pol["quantiles"]
    p50_efp, p85_efp = float(q["low_lt_p50"]), float(q["high_ge_p85"])
    split_counts, zero = audit["split_counts"], audit["zero_box_by_split"]

    def _count(bucket: Dict[str, int], split: str) -> int:
        return int(bucket.get(split, 0))

    clc, rare = audit["clc"], audit["rare"]
    frozen_from = audit.get("frozen_policy_reused_from_round")
    rare_line = (
        f"- **Tỷ lệ chọn lớp hiếm (`train/bus/motorcycle/bicycle/rider`):** `{rare['pct']}%` (`{rare['n_rare']}/{audit['n_selected']}` ảnh — "
        + ", ".join(f"{c}={rare['per_class'].get(c, 0)}" for c in ("motorcycle", "rider", "bicycle", "bus", "truck"))
        + ")."
        if rare["pct"] is not None
        else "- **Tỷ lệ chọn lớp hiếm (`train/bus/motorcycle/bicycle/rider`):** N/A (gói không kèm `per_class` trong `pal_report.json`)."
    )

    md_lines = [
        f"# Báo cáo tiếp nhận & kiểm chứng gói PAL từ P3 (`{audit['package']}`)",
        "",
        f"> **Thời điểm kiểm tra:** `{audit['generated_at']}`  ",
        "> **Người thực hiện (P5):** Đỗ Huy Kiên (`v223/eval`)  ",
        f"> **Run / Source Round:** `{audit['run_id']}` (vòng `{audit['source_round_id']}` → chọn vòng `{audit['next_labeled_round']}`) · Checkpoint SHA-256: `{str(audit['checkpoint_sha256'])[:12]}`",
        "",
        "## 1. Kiểm chứng hợp đồng S2 & chống lộ dữ liệu",
        "",
        f"- **Kiểm tra schema `s2_assessment.schema.json` + `no_ground_truth`:** **{audit['n_s2_rows']} / {audit['n_s3_rows']}** dòng hợp lệ 100% (`pool={_count(split_counts, 'pool')}`, `calib={_count(split_counts, 'calib')}`, `test={_count(split_counts, 'test')}`).",
        f"- **Khớp `split_manifest_sha256`:** `True` (`{audit['split_manifest_sha256'][:12]}...`).",
        f"- **Kiểm tra tập chọn vòng {audit['next_labeled_round']}:** `{audit['n_selected']}` ảnh mới (`labeled_ids={audit['n_labeled']}`), **0 ảnh `calib`/`test` lọt vào tập chọn**.",
        rare_line,
        f"- **Ảnh 0-box (`quality_score=null`):** `test={_count(zero, 'test')}`, `pool={_count(zero, 'pool')}`, `calib={_count(zero, 'calib')}`.",
        "",
        f"## 2. Khóa ngưỡng `Calib` (`effort_policy_id`) & CLC vòng {audit['source_round_id']}",
        "",
        "- **Trạng thái trong `assessments.jsonl` gốc:** `calibration_status='uncalibrated'`, `effort_proxy=null` (`EFFORT_POLICY_NOT_LOCKED`).",
        f"- **Ngưỡng `effort_policy_id` đang khóa (không chạm `Test`):** `{pol['effort_policy_id']}`",
    ]
    if frozen_from is not None:
        later = pol.get("later_round_diagnostics", {})
        lq = later.get("quantiles_not_applied", {})
        md_lines.append(
            f"  - **GIỮ NGUYÊN chính sách khóa từ vòng `{frozen_from}`** (nguyên tắc đăng ký trước: ngưỡng không tái fit sau khi đã có kết quả `Test`). "
            f"Phân vị Calib của vòng `{audit['source_round_id']}` (`p50={lq.get('low_lt_p50')}`, `p85={lq.get('high_ge_p85')}`) "
            f"trên `{later.get('n_calib_images')}` ảnh chỉ ghi nhận chẩn đoán, **không** dùng."
        )
    md_lines.extend(
        [
            f"  - `low`: `expected_fp < {p50_efp:.6f}` (`p50 Calib`)",
            f"  - `medium`: `{p50_efp:.6f} <= expected_fp < {p85_efp:.6f}`",
            f"  - `high`: `expected_fp >= {p85_efp:.6f}` (`p85 Calib`)",
            f"- **Diagnostic `Calib` holdout từ P3 (`{audit['n_calib_images']}` ảnh, `{clc['holdout_n_boxes']}` box):** Brier tổng = `{clc['holdout_brier']:.4f}` (TP rate `{clc['holdout_tp_rate']:.4f}`); riêng lớp `{DEFAULT_SCOPE['class_name']}` (`n={clc['target_holdout_n']}` box) Brier = `{clc['target_holdout_brier']:.4f}`.",
            f"- **Hệ số CLC (`{clc['estimator_id']}`):** Đã trích xuất và chuẩn hóa cho Fig. 2 tại `clc_params_r{audit['source_round_id']}.json` ({clc['per_class']['target_txt']}; fallback {clc['per_class']['pooled_txt']}).",
            f"- **Lớp dùng CLC riêng:** {', '.join(clc['per_class']['own']) or 'không có'} · **Lớp fallback `pooled`:** {', '.join(clc['per_class']['fallback']) or 'không có'}.",
            "",
            "## 3. Ghép nối để chạy `eval_v223.py` trên 1.000 ảnh `Test`",
            "",
            "| Đầu vào cần ghép | Dùng để | Trạng thái |",
            "|---|---|---|",
        ]
    )
    for label, purpose in P3_DOWNSTREAM_INPUTS:
        md_lines.append(f"| {label} | {purpose} | {status.get(label, P3_INPUT_PENDING)} |")
    md_lines.append("")
    return "\n".join(md_lines)


def _pool_rare_pct(selected_ids: Iterable[str], pool_gt_dir: Optional[Path]) -> Optional[float]:
    """Share of selected images whose GT contains >=1 rare class — counted per IMAGE so an
    image holding two rare classes contributes once (pal_report.per_class would double-count)."""
    if pool_gt_dir is None or not selected_ids:
        return None
    root = Path(pool_gt_dir)
    n_rare = 0
    for iid in selected_ids:
        gt_file = root / f"{iid}.json"
        if not gt_file.is_file():
            return None
        gdoc = load_json(gt_file)
        if any(str(b.get("class_name")) in BDD10_RARE_CLASSES for b in gdoc.get("boxes", [])):
            n_rare += 1
    return round(100.0 * n_rare / len(selected_ids), 2)


def verify_and_ingest_p3_handoff(
    handoff_path: Path,
    *,
    s3_path: Optional[Path] = None,
    out_dir: Optional[Path] = None,
    merge_selected_ids_path: Optional[Path] = None,
    handoff_status: Optional[Dict[str, str]] = None,
    pool_gt_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Validate P3 PAL handoff ZIP/dir, freeze Calib effort_policy_id, and emit Fig.2 CLC config."""
    hp = Path(handoff_path)
    names, read_bytes, close_fn = _open_handoff_reader(hp)
    try:
        sel_name = _find_zip_or_dir_member(names, "selection.json", hp.name)
        rep_name = _find_zip_or_dir_member(names, "pal_report.json", hp.name)
        clc_name = _find_zip_or_dir_member(names, "clc_params.json", hp.name)
        s2_name = _find_zip_or_dir_member(names, "assessments.jsonl", hp.name)

        raw_sel, raw_rep, raw_clc, raw_s2 = (read_bytes(n) for n in (sel_name, rep_name, clc_name, s2_name))

        selection = json.loads(raw_sel.decode("utf-8-sig"))
        pal_report = json.loads(raw_rep.decode("utf-8-sig"))
        clc_params = json.loads(raw_clc.decode("utf-8-sig"))
        s2_lines = [line for line in raw_s2.decode("utf-8").splitlines() if line.strip()]
        member_sha256 = {
            n.rsplit("/", 1)[-1]: hashlib.sha256(raw).hexdigest()
            for n, raw in ((s2_name, raw_s2), (sel_name, raw_sel), (rep_name, raw_rep), (clc_name, raw_clc))
        }
    finally:
        close_fn()

    s3_all, s3_sha = _load_s3_rows_with_fallback(s3_path)
    for label, obj in (("pal_report", pal_report), ("selection", selection)):
        decl_sha = obj.get("split_manifest_sha256")
        if decl_sha and decl_sha != s3_sha:
            raise ContractError(f"{hp.name}: {label} split_manifest_sha256 mismatch")

    pool_ids = {iid for iid, r in s3_all.items() if r["split"] == "pool"}
    calib_ids = {iid for iid, r in s3_all.items() if r["split"] == "calib"}
    test_ids = {iid for iid, r in s3_all.items() if r["split"] == "test"}

    selected_ids = [str(x) for x in selection.get("selected_ids", [])]
    labeled_ids = [str(x) for x in selection.get("labeled_ids", [])]
    if len(selected_ids) != len(set(selected_ids)):
        raise ContractError(f"{hp.name}: duplicate selected_ids in selection.json")
    if not set(selected_ids).issubset(pool_ids) or not set(labeled_ids).issubset(pool_ids):
        raise ContractError(f"{hp.name}: PAL selection leaked outside pool into calib/test")

    # Validate all S2 rows strictly against s2_assessment.schema.json and no_ground_truth
    s2_by_id: Dict[str, Dict[str, Any]] = {}
    split_counts: Dict[str, int] = defaultdict(int)
    zero_box_by_split: Dict[str, int] = defaultdict(int)
    calib_efps: List[float] = []
    calib_qscores: List[float] = []
    priority_policies: set[str] = set()

    for line in s2_lines:
        row = json.loads(line)
        check_schema(row, "s2_assessment", "S2/" + str(row.get("image_id")))
        no_ground_truth(row, "S2/" + str(row.get("image_id")))
        iid = str(row["image_id"])
        if iid in s2_by_id:
            raise ContractError(f"{hp.name}: duplicate image_id in S2: {iid}")
        if iid not in s3_all:
            raise ContractError(f"{hp.name}: S2 image_id not in S3: {iid}")
        s2_by_id[iid] = row

        sp = s3_all[iid]["split"]
        split_counts[sp] += 1
        if len(row["boxes"]) == 0:
            zero_box_by_split[sp] += 1
        if row.get("priority_policy_id"):
            priority_policies.add(str(row["priority_policy_id"]))
        if sp == "calib" and row["assessment_status"] in ("ok", "partial"):
            if row["expected_fp"] is not None:
                calib_efps.append(float(row["expected_fp"]))
            if row["quality_score"] is not None:
                calib_qscores.append(float(row["quality_score"]))

    if set(s2_by_id) != set(s3_all):
        raise ContractError(
            f"{hp.name}: S2 coverage ({len(s2_by_id)}) does not match S3 ({len(s3_all)})"
        )
    if len(calib_efps) < 10:
        raise ContractError(f"{hp.name}: insufficient Calib expected_fp samples ({len(calib_efps)})")

    p50_efp = float(np.percentile(calib_efps, 50))
    p85_efp = float(np.percentile(calib_efps, 85))
    p15_qs = float(np.percentile(calib_qscores, 15)) if calib_qscores else None
    p50_qs = float(np.percentile(calib_qscores, 50)) if calib_qscores else None

    policy_core = {
        "schema_version": "m31.v223.calib_effort_policy.v1",
        "frozen_on_split": "calib",
        "n_calib_images": len(calib_efps),
        "n_calib_with_quality_score": len(calib_qscores),
        "source_run_id": pal_report.get("run_id"),
        "source_round_id": int(pal_report.get("source_round_id", 1)),
        "checkpoint_sha256": pal_report.get("checkpoint_sha256"),
        "estimator_id": clc_params.get("estimator_id"),
        "priority_policy_id": sorted(priority_policies)[0] if priority_policies else None,
        "priority_policy_note": "Batch AL selection uses pal_rank_v1; Calib pal_score is null without candidate context.",
        "effort_metric": "expected_fp",
        "quantiles": {"low_lt_p50": round(p50_efp, 6), "high_ge_p85": round(p85_efp, 6)},
        "quality_score_calib_quantiles": {
            "p15": round(p15_qs, 6) if p15_qs is not None else None,
            "p50": round(p50_qs, 6) if p50_qs is not None else None,
        },
        "zero_detection_rule": "Images with 0 predicted boxes keep quality_score=null and decision=['review'] regardless of expected_fp=0.",
    }
    policy_digest = hashlib.sha256(
        json.dumps(policy_core, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()[:12]
    calib_policy = {
        "effort_policy_id": f"calib_efp_q50_q85_r{policy_core['source_round_id']}:{policy_digest}",
        **policy_core,
    }

    # Build Fig.2-compatible decision boundaries alongside original clc_params
    src_round = int(clc_params.get("round_id", pal_report.get("source_round_id", 1)))
    fig2_boundaries = []
    for cls_name, params in clc_params.get("per_class", {}).items():
        fig2_boundaries.append(
            {
                "round_id": src_round,
                "class_name": cls_name,
                "source": params.get("source"),
                "beta0": params["intercept"],
                "beta1": params["coef"][0],
                "beta2": params["coef"][1],
                "scaler_mean": params["mean"],
                "scaler_scale": params["scale"],
                "use_log1p": True,
                "n_tp": params.get("n_tp"),
                "n_fp": params.get("n_fp"),
            }
        )
    clc_bundle = {
        **clc_params,
        "source_run_id": pal_report.get("run_id"),
        "checkpoint_sha256": pal_report.get("checkpoint_sha256"),
        "decision_boundaries_fig2": fig2_boundaries,
    }

    per_class_sel = {k: len(v) for k, v in pal_report.get("per_class", {}).items()}
    gt_rare_pct = _pool_rare_pct(selected_ids, pool_gt_dir)
    if gt_rare_pct is not None:
        # Per-image GT count: an image with two rare classes counts once.
        n_rare_sel = round(gt_rare_pct * len(selected_ids) / 100.0)
        rare_sel_pct, rare_method = gt_rare_pct, "per_image_gt"
    else:
        n_rare_sel = sum(cnt for cls_n, cnt in per_class_sel.items() if cls_n in BDD10_RARE_CLASSES)
        rare_sel_pct = round(100.0 * n_rare_sel / len(selected_ids), 2) if (per_class_sel and selected_ids) else None
        rare_method = "per_class_sum_approx"

    cal_hold = pal_report.get("calibration_holdout") or {}
    ped_cal = (cal_hold.get("per_class") or {}).get(DEFAULT_SCOPE["class_name"]) or {}
    audit: Dict[str, Any] = {
        "schema_version": "m31.v223.p3_handoff_audit.v1",
        "package": hp.name,
        "generated_at": datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M (%Z)"),
        "run_id": pal_report.get("run_id"),
        "source_round_id": src_round,
        "next_labeled_round": int(selection["round_id"]),
        "checkpoint_sha256": pal_report.get("checkpoint_sha256"),
        "split_manifest_sha256": s3_sha,
        "n_s2_rows": len(s2_by_id),
        "n_s3_rows": len(s3_all),
        "split_counts": dict(split_counts),
        "zero_box_by_split": dict(zero_box_by_split),
        "n_labeled": len(labeled_ids),
        "n_selected": len(selected_ids),
        "n_calib_images": len(calib_efps),
        "rare_class_selected_pct": rare_sel_pct,
        "rare": {"pct": rare_sel_pct, "n_rare": n_rare_sel, "per_class": per_class_sel, "method": rare_method},
        "calib_effort_policy": calib_policy,
        "frozen_policy_reused_from_round": None,
        "clc": {
            "estimator_id": clc_params.get("estimator_id"),
            "per_class": _describe_clc_per_class(clc_params, DEFAULT_SCOPE["class_name"]),
            "holdout_n_boxes": cal_hold.get("n_boxes"),
            "holdout_brier": float(cal_hold.get("brier") or 0.0),
            "holdout_tp_rate": float(cal_hold.get("tp_rate") or 0.0),
            "target_holdout_n": ped_cal.get("n"),
            "target_holdout_brier": float(ped_cal.get("brier") or 0.0),
        },
        "clc_bundle": clc_bundle,
    }
    if out_dir is not None:
        odir = Path(out_dir)
        odir.mkdir(parents=True, exist_ok=True)

        # Pre-registration guard: a policy frozen on an earlier round is never re-fit on a later one.
        policy_path = odir / "calib_effort_policy_v1.json"
        frozen = _load_frozen_effort_policy(policy_path)
        if frozen is not None and int(frozen.get("source_round_id") or 0) < policy_core["source_round_id"]:
            calib_policy = dict(frozen)
            calib_policy["later_round_diagnostics"] = {
                "source_round_id": policy_core["source_round_id"],
                "n_calib_images": policy_core["n_calib_images"],
                "quantiles_not_applied": policy_core["quantiles"],
                "note": "Thresholds stay frozen at the first locked round; later Calib quantiles are diagnostics only.",
            }
            audit["frozen_policy_reused_from_round"] = int(frozen["source_round_id"])
        else:
            policy_path.write_text(
                json.dumps(calib_policy, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                encoding="utf-8",
                newline="\n",
            )
        audit["calib_effort_policy"] = calib_policy
        (odir / f"clc_params_r{src_round}.json").write_text(
            json.dumps(clc_bundle, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )

        # Optionally merge PAL Round 2 selected IDs into al_selected_ids_by_round.json
        sel_target = merge_selected_ids_path or (odir / "al_selected_ids_by_round.json")
        if sel_target.is_file():
            existing_sel = json.loads(sel_target.read_text(encoding="utf-8"))
        else:
            existing_sel = {"schema_version": "m31.v223.al_selected_ids.v1", "methods": {}}
        existing_sel["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
        pal_bucket = existing_sel.setdefault("methods", {}).setdefault("pal", {})
        pal_bucket[str(selection["round_id"])] = {
            "round_id": int(selection["round_id"]),
            "seed": int(selection.get("seed", 31)),
            "n_selected": len(selected_ids),
            "n_labeled": len(labeled_ids),
            "source_round_id": src_round,
            "checkpoint_sha256": pal_report.get("checkpoint_sha256"),
            "selection_context_id": pal_report.get("selection_context_id"),
            "per_class_selected_counts": per_class_sel,
            "rare_class_selected_pct": rare_sel_pct,
            "selected_ids": selected_ids,
        }
        sel_target.write_text(
            json.dumps(existing_sel, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )

        (odir / "p3_handoff_audit.md").write_text(
            render_p3_handoff_audit_md(audit, handoff_status) + "\n",
            encoding="utf-8",
            newline="\n",
        )

    audit["member_sha256"] = member_sha256
    # Test/Calib rows are kept for the one-command round evaluation; the 10k pool rows are not retained.
    audit["s2_rows_by_split"] = {
        sp: [s2_by_id[iid] for iid in sorted(s3_all) if s3_all[iid]["split"] == sp]
        for sp in ("test", "calib")
    }
    audit["calibration_holdout"] = cal_hold
    return audit


def _load_frozen_effort_policy(path: Path) -> Optional[Dict[str, Any]]:
    """Return an existing frozen policy document, or None when absent or unreadable."""
    if not path.is_file():
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        round_id = int(doc.get("source_round_id") or 0)
        float(doc["quantiles"]["low_lt_p50"])
        float(doc["quantiles"]["high_ge_p85"])
    except (ValueError, KeyError, TypeError, AttributeError, OSError):
        return None
    doc["source_round_id"] = round_id
    return doc


def _update_al_metrics_csv(path: Path, updates: Mapping[Tuple[str, int], Dict[str, Any]]) -> None:
    """Merge verified Test results into al_round_metrics.csv, keeping row order and adding columns as needed."""
    path = Path(path)
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)
    if not fieldnames:
        fieldnames = list(AL_METRICS_FIELDNAMES)
    for values in updates.values():
        for key in values:
            if key not in fieldnames:
                fieldnames.append(key)
    for (method, round_id), values in updates.items():
        hits = [r for r in rows if r.get("method") == method and str(r.get("round_id")) == str(round_id)]
        if not hits:
            raise ContractError(f"{path.name}: no row for method={method} round_id={round_id}")
        for row in hits:
            row.update({k: ("" if v is None else v) for k, v in values.items()})
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def merge_p3_selection_row(al_metrics_path: Path, p3_audit: Dict[str, Any]) -> bool:
    """Upsert the PAL next-round selection row (method=pal) in al_round_metrics.csv.

    The P3 acquisition for the next PAL round is a completed AL step (class-budget
    selection) even though that round's model has not been trained yet, so the row
    carries rare_class_selected_pct and leaves every Test column empty.
    """
    rare = (p3_audit.get("rare") or {}).get("pct", p3_audit.get("rare_class_selected_pct"))
    round_id = p3_audit.get("next_labeled_round")
    if rare is None or round_id is None or not Path(al_metrics_path).is_file():
        return False
    path = Path(al_metrics_path)
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = list(reader.fieldnames or AL_METRICS_FIELDNAMES)
        rows = list(reader)
    values = {
        "method": "pal",
        "seed": p3_audit.get("seed") or 31,
        "round_id": int(round_id),
        "n_labeled": p3_audit.get("n_labeled"),
        "rare_class_selected_pct": rare,
        "test_evaluated": "False",
        "checkpoint_sha256": p3_audit.get("checkpoint_sha256"),
        "test_predictions_verified": "False",
    }
    for key in values:
        if key not in fieldnames:
            fieldnames.append(key)
    hits = [r for r in rows if r.get("method") == "pal" and str(r.get("round_id")) == str(round_id)]
    if hits:
        for row in hits:
            row.update({k: ("" if v is None else v) for k, v in values.items()})
    else:
        rows.append({**{k: "" for k in fieldnames}, **{k: ("" if v is None else v) for k, v in values.items()}})
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return True


def merge_pal_checkpoint_rows(al_metrics_path: Path, meta_path: Path) -> int:
    """Upsert method=pal rows for PAL rounds with *trained* checkpoints (P2 handoff metadata).

    The JSON records, per round: the trained checkpoint SHA-256, labeled-image count, the
    per-image rare-class share of that round's selection, and P2's recorded Calib mAP@0.5.
    Test columns stay empty until the locked Test evaluation actually runs for that round;
    a row already marked test_evaluated=True keeps its Test values and only gets its
    selection-side fields refreshed.
    """
    meta = json.loads(Path(meta_path).read_text(encoding="utf-8-sig"))
    rounds = meta.get("rounds") or []
    if not rounds or not Path(al_metrics_path).is_file():
        return 0
    path = Path(al_metrics_path)
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = list(reader.fieldnames or AL_METRICS_FIELDNAMES)
        rows = list(reader)
    for key in (
        "map50_all",
        "ap50_scope",
        "rare_class_selected_pct",
        "selection_time_sec",
        "train_time_min",
        "calib_map50",
        "test_evaluated",
        "checkpoint_sha256",
        "test_predictions_verified",
    ):
        if key not in fieldnames:
            fieldnames.append(key)
    touched = 0
    for entry in rounds:
        rid = int(entry["round_id"])
        values = {
            "method": "pal",
            "seed": entry.get("seed", 31),
            "round_id": rid,
            "n_labeled": entry.get("n_labeled"),
            "map50_all": entry.get("map50_all"),
            "ap50_scope": entry.get("ap50_scope"),
            "rare_class_selected_pct": entry.get("rare_class_selected_pct"),
            "selection_time_sec": entry.get("selection_time_sec"),
            "train_time_min": entry.get("train_time_min"),
            "calib_map50": entry.get("calib_map50"),
            "test_evaluated": "True" if entry.get("test_evaluated") else "False",
            "checkpoint_sha256": entry.get("checkpoint_sha256"),
            "test_predictions_verified": "True" if entry.get("test_predictions_verified") else "False",
        }
        hits = [r for r in rows if r.get("method") == "pal" and str(r.get("round_id")) == str(rid)]
        payload = {k: ("" if v is None else v) for k, v in values.items()}
        if hits:
            for row in hits:
                already_evaluated = str(row.get("test_evaluated")).strip().lower() == "true"
                merge_keys = {k: v for k, v in payload.items() if not (already_evaluated and k in ("map50_all", "ap50_scope", "test_evaluated", "test_predictions_verified"))}
                row.update(merge_keys)
        else:
            rows.append({**{k: "" for k in fieldnames}, **payload})
        touched += 1
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return touched


class GtStore:
    """Read-only lookup of GT documents (<image_id>.json) inside a directory or a ZIP archive.

    Behaves like a mapping keyed by image_id so it can be passed wherever GT documents are expected.
    """

    def __init__(self, path: Union[Path, str]) -> None:
        self.path = Path(path)
        self._names, self._read, self._close = _open_handoff_reader(self.path)
        self._members: Dict[str, str] = {}
        for name in self._names:
            if name.lower().endswith(".json"):
                stem = name.replace("\\", "/").rsplit("/", 1)[-1][:-5]
                if stem in self._members:
                    self.close()
                    raise ContractError(f"{self.path.name}: duplicate GT document for image_id {stem}")
                self._members[stem] = name

    def __contains__(self, image_id: str) -> bool:
        return image_id in self._members

    def missing(self, image_ids: Iterable[str]) -> List[str]:
        return [str(iid) for iid in image_ids if str(iid) not in self._members]

    def get_bytes(self, image_id: str) -> Optional[bytes]:
        member = self._members.get(str(image_id))
        return self._read(member) if member is not None else None

    def get(self, image_id: str, default: Any = None) -> Any:
        raw = self.get_bytes(image_id)
        if raw is None:
            return default
        return json.loads(raw.decode("utf-8-sig"))

    def close(self) -> None:
        self._close()


P1_PROFILES = ("s1_pal_eval", "ap_test_eval")
# Frozen by P2 + P5 in test_inference_config.json; any drift voids comparability across checkpoints and AL branches.
EXPECTED_TEST_INFERENCE_CONFIG: Dict[str, Dict[str, Any]] = {
    "s1_pal_eval": {
        "imgsz": 640,
        "conf_threshold": 0.3,
        "nms_iou": 0.5,
        "max_det": 300,
        "agnostic_nms": False,
        "pre_nms_topk": 1000,
        "pre_nms_assign_iou": 0.5,
        "pre_nms_same_class": True,
    },
    "ap_test_eval": {
        "imgsz": 640,
        "conf_threshold": 0.001,
        "nms_iou": 0.7,
        "max_det": 300,
        "agnostic_nms": False,
        "rect": True,
        "augment": False,
    },
}
MAP_STATUS_TEXT = {
    "COMPUTED": "Đã tính trên `Test`",
    "PENDING_GT_TEST": "**CHƯA tính — chờ `GT Test` từ P4**",
}
_EMPTY_PRED = (np.zeros((0, 4), dtype=np.float64), np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.float64))


def _vn(number: Any) -> str:
    """Format an integer with Vietnamese thousands separators (1.000)."""
    return f"{int(number):,}".replace(",", ".")


def _al_metrics_checkpoint_index(path: Optional[Path]) -> Dict[Tuple[str, int], str]:
    """Index al_round_metrics.csv rows as (method, round_id) -> checkpoint_sha256."""
    if path is None or not Path(path).is_file():
        return {}
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        return {
            (str(r["method"]), int(r["round_id"])): str(r["checkpoint_sha256"])
            for r in csv.DictReader(handle)
            if r.get("checkpoint_sha256")
        }


def render_p1_handoff_audit_md(audit: Dict[str, Any]) -> str:
    """Render p1_handoff_audit.md from the verification result."""
    chain = audit["chain"]
    join = audit["s2_join"]
    lines = [
        f"# Báo cáo tiếp nhận & kiểm chứng gói inference `Test` từ P1 (`{audit['package']}`)",
        "",
        f"> **Thời điểm kiểm tra:** `{audit['generated_at']}`  ",
        "> **Người thực hiện (P5):** Đỗ Huy Kiên (`v223/eval`)  ",
        f"> **Nhánh AL:** `{audit['method']}` · seed `{audit['seed']}` · **{len(audit['rounds'])}** checkpoint trên **{_vn(audit['n_test_images'])}** ảnh `Test` đã khóa",
        "",
        "## 1. Chuỗi khóa & toàn vẹn (khớp 100%)",
        "",
        "| Thành phần | SHA-256 (16 ký tự đầu) | Khớp với |",
        "|---|---|---|",
        f"| `test.lock.json` | `{chain['test_lock_sha256'][:16]}` | "
        + (
            f"`{P4_DATA_REF}:data/v223/test.lock.json` (P4) và S3"
            if chain.get("lock_matches_p4_branch")
            else "S3 của P4 (tập `test` + `image_sha256` / `gt_sha256`)"
        )
        + " |",
        f"| `split_manifest.jsonl` | `{chain['split_manifest_sha256'][:16]}` | S3 của P4 |",
        f"| `test_inference_config.json` (khóa bởi P2 + P5) | `{chain['locked_config_sha256'][:16]}` | `locked_config_sha256` trong cả 2 profile |",
        "",
        "- **Cấu hình inference:** không lệch khỏi đặc tả đã khóa (S1: `conf=0.30`, NMS `0.50`, `max_det=300`; AP: `conf=0.001`, NMS `0.70`, `max_det=300`, `rect`) — so sánh cả trong `test_inference.json` của từng profile.",
        f"- **Tập ảnh:** đúng {_vn(audit['n_test_images'])} `image_id` của split `test`; `image_sha256` và kích thước từng ảnh khớp S3 và `test.lock.json` ở cả 2 profile, mọi vòng.",
        "",
        "## 2. S1 (`s1_pal_eval`) theo từng vòng",
        "",
        "| Vòng | `run_id` | Checkpoint SHA-256 (12) | Ảnh | Box | Ảnh 0-box | `pre_nms_method` | SHA-256 tệp prediction (12) | Khớp checkpoint P2 |",
        "|---:|---|---|---:|---:|---:|---|---|---|",
    ]
    for r in audit["rounds"]:
        s1 = r["s1"]
        lines.append(
            f"| {r['round_id']} | `{s1['run_id']}` | `{r['weights_sha256'][:12]}` | {_vn(s1['images'])} | {_vn(s1['boxes'])} | {_vn(s1['empty_images'])} | "
            f"`{s1['pre_nms_method']}` | `{s1['sha256'][:12]}` | {'✅' if r['checkpoint_matches_p2'] else '❌'} |"
        )
    lines += [
        "",
        "- Mỗi dòng S1 qua `s1_prediction.schema.json` + `no_ground_truth`, hình học box hợp lệ, `conf >= 0.30`; `run_id`/`round_id`/`detector_id`/`weights_sha256` của dòng trùng với khai báo của vòng.",
        "",
        "## 3. Cache `ap_test_eval` (dùng cho mAP@0.5)",
        "",
        "| Vòng | Ảnh | Box | Box ngoài biên ảnh (chưa clip) | SHA-256 tệp (12) |",
        "|---:|---:|---:|---:|---|",
    ]
    for r in audit["rounds"]:
        ap = r["ap"]
        lines.append(
            f"| {r['round_id']} | {_vn(ap['images'])} | {_vn(ap['boxes'])} | {_vn(ap['n_boxes_outside_image'])} | `{ap['sha256'][:12]}` |"
        )
    lines += [
        "",
        f"- Thống kê từng tệp (ảnh / box / 0-box / checkpoint) khớp `validation.json` do P1 khai báo: **{audit['validation_crosschecked']}**.",
        "",
        "## 4. Ghép `box_id` với `S2` của P3",
        "",
    ]
    if join["checked"]:
        lines += [
            f"- Vòng {join['round_id']}: **{_vn(join['images_matched'])} / {_vn(join['images_compared'])}** ảnh `Test` có tập `box_id` S1(P1) trùng khớp S2(P3)"
            + (f" (trùng cả thứ tự ở {_vn(join['images_identical_order'])} ảnh)" if join["images_identical_order"] is not None else "")
            + " → có thể ghép `p_tp`/`lius` với `xyxy`/`conf` để chấm Brier, LIUS và Fig. 2/3."
        ]
    else:
        lines.append("- *(chưa kiểm tra — cần `S2` của cùng vòng từ P3)*")
    lines += [
        "",
        "## 5. mAP@0.5 trên `Test` & quy ước đã khóa trước",
        "",
        f"- **Trạng thái:** {MAP_STATUS_TEXT[audit['map_status']]}"
        + (f" (`{_vn(audit['gt_missing'])} / {_vn(audit['n_test_images'])}` ảnh chưa có GT)" if audit["map_status"] != "COMPUTED" else "")
        + ".",
        f"- **Quy ước** (khóa tại `reports/m31_v223/ap_test_prereg_addendum.md` *trước khi* có GT Test): quy ước `ap_per_class` của Ultralytics 8.4 — ghép tham lam theo `conf` giảm dần, cùng lớp, IoU ≥ 0.50; bao lồi precision; trapz 101 điểm; precision = 0 sau recall đạt được cuối; lớp không có GT không vào trung bình (`{AP_CONVENTION_ID}`).",
        "- `map50_all` = trung bình AP@0.5 trên 10 lớp BDD10, toàn bộ 1.000 ảnh `Test` (từ cache `conf=0.001`). **Tuyệt đối không** dùng S1 `conf=0.30` để tính mAP.",
        "- `ap50_scope` = AP@0.5 của lớp trọng tâm trên các ảnh thuộc điều kiện trọng tâm (mặc định `pedestrian × night`) — cần `timeofday` của từng ảnh `Test` từ P4.",
    ]
    if audit.get("scope_metadata_images") is not None:
        lines.append(f"- Số ảnh `Test` thuộc điều kiện trọng tâm: `{_vn(audit['scope_metadata_images'])}`.")
    for r in audit["rounds"]:
        if r.get("map50"):
            m = r["map50"]
            scope_txt = (
                f"`ap50_scope={m['scope']['ap50_focus_class']}`"
                if m["scope"] and m["scope"]["ap50_focus_class"] is not None
                else "`ap50_scope`=*(chưa có GT của lớp trọng tâm trong ô hoặc chưa có metadata điều kiện)*"
            )
            lines.append(
                f"- Vòng {r['round_id']}: `map50_all={m['all']['map50']}` ({_vn(m['all']['n_gt_boxes'])} GT, {_vn(m['all']['n_pred_boxes'])} prediction), {scope_txt}."
            )
    lines += [
        "",
        "## 6. Cập nhật `al_round_metrics.csv`",
        "",
        f"- Cột `test_predictions_verified=True` cho {len(audit['rounds'])} vòng (prediction trên `Test` của đúng checkpoint P2 bàn giao đã qua kiểm chứng); "
        + ("`map50_all` / `ap50_scope` đã điền và `test_evaluated=True`." if audit["map_status"] == "COMPUTED" else "`map50_all` / `ap50_scope` vẫn để trống và `test_evaluated=False` cho tới khi có GT Test."),
        "",
    ]
    return "\n".join(lines)


def verify_and_ingest_p1_handoff(
    handoff_path: Path,
    *,
    method: str = "random",
    s3_path: Optional[Path] = None,
    s2_rows: Optional[Sequence[Dict[str, Any]]] = None,
    s2_round_id: Optional[int] = None,
    al_metrics_path: Optional[Path] = None,
    gt_store: Optional[GtStore] = None,
    metadata_map: Optional[Mapping[str, Dict[str, Any]]] = None,
    scope_cfg: Optional[Dict[str, Any]] = None,
    out_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Verify P1's Test inference package (S1 + ap_test_eval cache for every checkpoint of one AL branch).

    Checks the locked chain (config -> test.lock.json -> split_manifest -> image hashes), the hash of
    every prediction file, schema/identity of each row, the S1<->S2 box_id join, and the checkpoint
    chain against the P2 handoff. mAP@0.5 is computed only when GT Test is supplied; the scope cell
    additionally needs per-image condition metadata.
    """
    hp = Path(handoff_path)
    names, read_bytes, close_fn = _open_handoff_reader(hp)
    try:
        name_set = set(names)
        required = ["test_inference_config.json", "test.lock.json"] + [f"{p}/test_inference.json" for p in P1_PROFILES]
        absent = [n for n in required if n not in name_set]
        if absent:
            raise ContractError(f"{hp.name}: missing required member(s): {absent}")

        config_raw, lock_raw = read_bytes("test_inference_config.json"), read_bytes("test.lock.json")
        config = json.loads(config_raw.decode("utf-8-sig"))
        lock_doc = json.loads(lock_raw.decode("utf-8-sig"))
        validation = json.loads(read_bytes("validation.json").decode("utf-8-sig")) if "validation.json" in name_set else {}
        metas = {p: json.loads(read_bytes(f"{p}/test_inference.json").decode("utf-8-sig")) for p in P1_PROFILES}

        s3_all, s3_sha = _load_s3_rows_with_fallback(s3_path)
        s3_test = {iid: r for iid, r in s3_all.items() if r["split"] == "test"}
        test_ids = sorted(s3_test)

        # 1. Locked chain: config <-> both profiles, lock <-> S3 Test ids/hashes <-> P4's published lock.
        config_sha = hashlib.sha256(config_raw).hexdigest()
        lock_sha = hashlib.sha256(lock_raw).hexdigest()
        lock_matches_p4_branch: Optional[bool] = None
        if s3_path is None:
            try:
                lock_matches_p4_branch = (
                    hashlib.sha256(_git_show(P4_DATA_REF, "data/v223/test.lock.json")).hexdigest() == lock_sha
                )
            except ContractError:
                lock_matches_p4_branch = None
            if lock_matches_p4_branch is False:
                raise ContractError(f"{hp.name}: test.lock.json differs from the one published by P4 on {P4_DATA_REF}")
        lock_rows = {str(e["image_id"]): e for e in lock_doc.get("entries") or []}
        if set(lock_rows) != set(test_ids):
            raise ContractError(f"{hp.name}: test.lock.json covers {len(lock_rows)} images, S3 has {len(test_ids)} Test images")
        if lock_doc.get("split_manifest_sha256") and lock_doc["split_manifest_sha256"] != s3_sha:
            raise ContractError(f"{hp.name}: test.lock.json split_manifest_sha256 mismatch")
        if int(config.get("n_test_images", len(test_ids))) != len(test_ids):
            raise ContractError(f"{hp.name}: test_inference_config.json n_test_images != {len(test_ids)}")
        class_names = [str(c) for c in config.get("class_names_order") or []]
        if class_names != list(BDD10_CLASSES):
            raise ContractError(f"{hp.name}: class_names_order differs from the BDD10 contract order")
        for iid, entry in lock_rows.items():
            if entry.get("sha256") and entry["sha256"] != s3_test[iid]["sha256"]:
                raise ContractError(f"{hp.name}: test.lock.json image sha256 mismatch for {iid}")
            if entry.get("gt_sha256") and entry["gt_sha256"] != s3_test[iid].get("gt_sha256"):
                raise ContractError(f"{hp.name}: test.lock.json gt_sha256 mismatch for {iid}")
        for profile, expected in EXPECTED_TEST_INFERENCE_CONFIG.items():
            block = config.get(profile) or {}
            for key, value in expected.items():
                if key not in block:
                    raise ContractError(f"{hp.name}: test_inference_config.json lacks {profile}.{key}")
                if block[key] != value:
                    raise ContractError(
                        f"{hp.name}: {profile}.{key}={block[key]!r} drifted from the locked spec ({value!r})"
                    )
        for profile, meta in metas.items():
            if meta.get("locked_config_sha256") != config_sha:
                raise ContractError(f"{hp.name}: {profile}/test_inference.json locked_config_sha256 mismatch")
            if meta.get("test_lock_sha256") != lock_sha:
                raise ContractError(f"{hp.name}: {profile}/test_inference.json test_lock_sha256 mismatch")
            if meta.get("split_manifest_sha256") != s3_sha:
                raise ContractError(f"{hp.name}: {profile}/test_inference.json split_manifest_sha256 mismatch")
            if str(meta.get("split")) != "test":
                raise ContractError(f"{hp.name}: {profile} profile is not the test split")
            for key, value in EXPECTED_TEST_INFERENCE_CONFIG[profile].items():
                if (meta.get("inference_config") or {}).get(key) != value:
                    raise ContractError(f"{hp.name}: {profile}/test_inference.json inference_config.{key} drifted from the locked spec")

        # 2. Every prediction file: hash, coverage, identity, schema.
        def _verify_file(profile: str, rmeta: Dict[str, Any]) -> Dict[str, Any]:
            member = f"{profile}/{rmeta.get('file')}"
            if member not in name_set:
                raise ContractError(f"{hp.name}: missing {member}")
            raw = read_bytes(member)
            actual_sha = hashlib.sha256(raw).hexdigest()
            if not rmeta.get("predictions_sha256") or rmeta["predictions_sha256"] != actual_sha:
                raise ContractError(f"{hp.name}: {member} predictions_sha256 mismatch")
            expected_cfg = EXPECTED_TEST_INFERENCE_CONFIG[profile]
            conf_floor = float(expected_cfg["conf_threshold"])
            seen: set = set()
            rows_out: List[Dict[str, Any]] = []
            arrays: Dict[str, Tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
            n_boxes = n_empty = n_outside = 0
            for number, line in enumerate(raw.decode("utf-8").splitlines(), 1):
                if not line.strip():
                    raise ContractError(f"{hp.name}:{member}:{number}: blank JSONL line")
                row = json.loads(line)
                iid = str(row["image_id"])
                label = f"{member}:{number}"
                if iid in seen:
                    raise ContractError(f"{label}: duplicate image_id {iid}")
                if iid not in s3_test:
                    raise ContractError(f"{label}: image_id {iid} is not a locked Test image")
                seen.add(iid)
                for key in ("run_id", "round_id", "detector_id", "weights_sha256"):
                    if row.get(key) != rmeta.get(key):
                        raise ContractError(f"{label}: {key} differs from {profile}/test_inference.json")
                s3_row = s3_test[iid]
                if row.get("image_sha256") != s3_row["sha256"]:
                    raise ContractError(f"{label}: image_sha256 differs from S3/test.lock.json")
                if (row["image_width"], row["image_height"]) != (s3_row["image_width"], s3_row["image_height"]):
                    raise ContractError(f"{label}: image size differs from S3")
                boxes = row["boxes"]
                n_boxes += len(boxes)
                n_empty += int(len(boxes) == 0)
                if profile == "s1_pal_eval":
                    check_schema(row, "s1_prediction", label)
                    no_ground_truth(row, label)
                    check_boxes(boxes, row["image_width"], row["image_height"], "box_id", label)
                    if any(float(b["conf"]) < conf_floor for b in boxes):
                        raise ContractError(f"{label}: a box has conf below the declared cache floor {conf_floor}")
                    rows_out.append(row)
                    continue
                if len(boxes) > int(expected_cfg["max_det"]):
                    raise ContractError(f"{label}: {len(boxes)} boxes exceed max_det")
                xyxy, cls_idx, conf = [], [], []
                for b in boxes:
                    cid = int(b["class_id"])
                    if not 0 <= cid < len(class_names) or b.get("class_name") != class_names[cid]:
                        raise ContractError(f"{label}: class_id/class_name pair is not the locked BDD10 order")
                    x1, y1, x2, y2 = (float(v) for v in b["xyxy"])
                    c = float(b["conf"])
                    if not all(math.isfinite(v) for v in (x1, y1, x2, y2, c)):
                        raise ContractError(f"{label}: non-finite box")
                    if c < conf_floor:
                        raise ContractError(f"{label}: conf below the declared cache floor {conf_floor}")
                    if x1 < 0 or y1 < 0 or x2 > row["image_width"] or y2 > row["image_height"]:
                        n_outside += 1
                    xyxy.append([x1, y1, x2, y2])
                    cls_idx.append(cid)
                    conf.append(c)
                if boxes:
                    arrays[iid] = (
                        np.asarray(xyxy, dtype=np.float64).reshape(-1, 4),
                        np.asarray(cls_idx, dtype=np.int64),
                        np.asarray(conf, dtype=np.float64),
                    )
            if seen != set(test_ids):
                raise ContractError(f"{hp.name}:{member}: covers {len(seen)}/{len(test_ids)} locked Test images")
            for key, actual in (("images", len(seen)), ("boxes", n_boxes), ("empty_images", n_empty)):
                if rmeta.get(key) is not None and int(rmeta[key]) != actual:
                    raise ContractError(f"{hp.name}:{member}: {key} declared {rmeta[key]}, found {actual}")
            return {
                "member": member,
                "sha256": actual_sha,
                "round_id": int(rmeta["round_id"]),
                "run_id": rmeta.get("run_id"),
                "detector_id": rmeta.get("detector_id"),
                "weights_sha256": str(rmeta.get("weights_sha256")),
                "training_images": rmeta.get("training_images"),
                "images": len(seen),
                "boxes": n_boxes,
                "empty_images": n_empty,
                "n_boxes_outside_image": n_outside,
                "rows": rows_out,
                "arrays": arrays,
            }

        verified = {
            p: [
                _verify_file(p, rmeta)
                for rmeta in sorted(metas[p].get("rounds") or [], key=lambda r: int(r["round_id"]))
            ]
            for p in P1_PROFILES
        }
    finally:
        close_fn()

    if not verified["s1_pal_eval"]:
        raise ContractError(f"{hp.name}: s1_pal_eval/test_inference.json lists no rounds")
    s1_rounds, ap_rounds = verified["s1_pal_eval"], verified["ap_test_eval"]
    ap_by_round = {v["round_id"]: v for v in ap_rounds}
    if [v["round_id"] for v in s1_rounds] != [v["round_id"] for v in ap_rounds]:
        raise ContractError(f"{hp.name}: s1_pal_eval and ap_test_eval cover different rounds")
    rounds = []
    for s1v in s1_rounds:
        apv = ap_by_round[s1v["round_id"]]
        if s1v["weights_sha256"] != apv["weights_sha256"]:
            raise ContractError(f"{hp.name}: round {s1v['round_id']} weights differ between s1_pal_eval and ap_test_eval")
        s1v["pre_nms_method"] = metas["s1_pal_eval"].get("pre_nms_method")
        rounds.append({"round_id": s1v["round_id"], "weights_sha256": s1v["weights_sha256"], "s1": s1v, "ap": apv, "map50": None})

    # 3. Cross-check against P1's own validation.json and against the P2 handoff checkpoints.
    declared = {p: {int(v["round_id"]): v for v in (validation.get("profiles") or {}).get(p, []) if isinstance(v, dict)} for p in P1_PROFILES}
    for p in P1_PROFILES:
        if not declared[p]:
            continue
        for v in verified[p]:
            d = declared[p].get(v["round_id"])
            if d is None:
                raise ContractError(f"{hp.name}: validation.json lacks {p} round {v['round_id']}")
            for key in ("images", "boxes", "empty_images"):
                if d.get(key) is not None and int(d[key]) != v[key]:
                    raise ContractError(f"{hp.name}: validation.json {p} round {v['round_id']} {key} mismatch")
            if d.get("weights_sha256") and d["weights_sha256"] != v["weights_sha256"]:
                raise ContractError(f"{hp.name}: validation.json {p} round {v['round_id']} weights_sha256 mismatch")

    ckpt_index = _al_metrics_checkpoint_index(al_metrics_path)
    for r in rounds:
        row_method = method if r["round_id"] > 1 else "initial_shared"
        r["al_metrics_method"] = row_method
        expected_sha = ckpt_index.get((row_method, r["round_id"]))
        if ckpt_index:
            if expected_sha is None:
                raise ContractError(f"{hp.name}: al_round_metrics.csv has no row for {row_method} round {r['round_id']}")
            if expected_sha != r["weights_sha256"]:
                raise ContractError(
                    f"{hp.name}: round {r['round_id']} weights {r['weights_sha256'][:12]} is not the checkpoint P2 handed off for {row_method} ({expected_sha[:12]})"
                )
        r["checkpoint_matches_p2"] = bool(expected_sha == r["weights_sha256"]) if ckpt_index else None

    # 4. S1 <-> S2 box_id join (same round only): a mismatch means p_tp cannot be attached to S1 boxes.
    s2_join: Dict[str, Any] = {"checked": False}
    if s2_rows is not None and s2_round_id is not None:
        target = next((r for r in rounds if r["round_id"] == s2_round_id), None)
        if target is None:
            raise ContractError(f"{hp.name}: package has no S1 round {s2_round_id} to join with S2")
        expected_ids = {str(row["image_id"]): [str(b["box_id"]) for b in row["boxes"]] for row in s2_rows}
        if set(expected_ids) != {str(row["image_id"]) for row in target["s1"]["rows"]}:
            raise ContractError(f"{hp.name}: S2 round {s2_round_id} and S1 cover different Test images")
        mismatched, same_order = [], 0
        for row in target["s1"]["rows"]:
            ids = [str(b["box_id"]) for b in row["boxes"]]
            if set(ids) != set(expected_ids[str(row["image_id"])]):
                mismatched.append(str(row["image_id"]))
            elif ids == expected_ids[str(row["image_id"])]:
                same_order += 1
        if mismatched:
            raise ContractError(
                f"{hp.name}: S1/P1 round {s2_round_id} box_id sets differ from S2/P3 on {len(mismatched)} Test images (e.g. {mismatched[:3]})"
            )
        s2_join = {
            "checked": True,
            "round_id": s2_round_id,
            "images_compared": len(target["s1"]["rows"]),
            "images_matched": len(target["s1"]["rows"]),
            "images_identical_order": same_order,
        }

    # 5. mAP@0.5 only with GT Test (and image metadata for the scope cell).
    gt_missing = gt_store.missing(test_ids) if gt_store is not None else list(test_ids)
    map_status = "COMPUTED" if (gt_store is not None and not gt_missing) else "PENDING_GT_TEST"
    metadata = metadata_map or {}
    scope_ids: List[str] = []
    if scope_cfg is not None and metadata:
        cond_key, cond_val = str(scope_cfg["condition_key"]), str(scope_cfg["condition_value"])
        scope_ids = [
            iid for iid in test_ids
            if str((metadata.get(iid) or {}).get(cond_key, "")).strip().lower() == cond_val.lower()
        ]
    if map_status == "COMPUTED":
        for r in rounds:
            arrays = r["ap"]["arrays"]
            overall = compute_map50(test_ids, lambda iid, _a=arrays: _a.get(iid, _EMPTY_PRED), gt_store)
            scope_cell = None
            if scope_ids:
                cell = compute_map50(scope_ids, lambda iid, _a=arrays: _a.get(iid, _EMPTY_PRED), gt_store)
                focus = scope_cfg["class_name"] if scope_cfg else DEFAULT_SCOPE["class_name"]
                scope_cell = {
                    "n_images": len(scope_ids),
                    "focus_class": focus,
                    "ap50_focus_class": (cell["ap50"].get(focus) if focus in cell["n_gt"] else None),
                    "map50_all_classes": cell["map50"],
                    "n_gt_focus_class": cell["n_gt"].get(focus, 0),
                }
            r["map50"] = {"all": overall, "scope": scope_cell}
    for r in rounds:
        # The compact prediction arrays are only needed for mAP; drop them so the audit stays JSON-serializable.
        r["ap"].pop("arrays", None)

    audit: Dict[str, Any] = {
        "schema_version": "m31.v223.p1_handoff_audit.v1",
        "package": hp.name,
        "generated_at": datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M (%Z)"),
        "method": method,
        "seed": metas["s1_pal_eval"].get("seed"),
        "n_test_images": len(test_ids),
        "chain": {
            "test_lock_sha256": lock_sha,
            "split_manifest_sha256": s3_sha,
            "locked_config_sha256": config_sha,
            "lock_matches_p4_branch": lock_matches_p4_branch,
        },
        "config": config,
        "lock_doc": lock_doc,
        "s3_all": s3_all,
        "runtime": {p: metas[p].get("runtime") for p in P1_PROFILES},
        "rounds": rounds,
        "validation_crosschecked": "có" if any(declared[p] for p in P1_PROFILES) else "không có `validation.json`",
        "s2_join": s2_join,
        "map_status": map_status,
        "gt_missing": len(gt_missing),
        "scope_metadata_images": len(scope_ids) if (scope_cfg is not None and metadata) else None,
    }

    # The metrics table is only rewritten when outputs were requested (audit-only calls stay side-effect free).
    if al_metrics_path is not None and out_dir is not None:
        updates: Dict[Tuple[str, int], Dict[str, Any]] = {}
        for r in rounds:
            values: Dict[str, Any] = {"test_predictions_verified": True}
            if r["map50"]:
                values.update(
                    {
                        "map50_all": r["map50"]["all"]["map50"],
                        "ap50_scope": r["map50"]["scope"]["ap50_focus_class"] if r["map50"]["scope"] else None,
                        "test_evaluated": True,
                    }
                )
            updates[(r["al_metrics_method"], r["round_id"])] = values
        _update_al_metrics_csv(Path(al_metrics_path), updates)
        audit["al_metrics_path"] = str(al_metrics_path)

    if out_dir is not None:
        odir = Path(out_dir)
        odir.mkdir(parents=True, exist_ok=True)
        (odir / "p1_handoff_audit.md").write_text(
            render_p1_handoff_audit_md(audit) + "\n", encoding="utf-8", newline="\n"
        )
    return audit


P4_T04_POLICY = {
    "method": "t04_hungarian_primary",
    "pair_iou": 0.5,
    "keep_iou": 0.75,
    "formula": "delete + add + relabel + resize + 2 * both",
}
# P4 publishes evaluation inputs on its data branch with the repo layout below (round-specific ones use {round_id}).
P4_ARTIFACT_PATHS = {
    "scope": "m31/scope_v2.23.json",
    "edit_cost": "reports/m31_v223/edit_cost_test_round{round_id}.jsonl",
    "edit_cost_summary": "reports/m31_v223/edit_cost_test_round{round_id}_summary.json",
    "fault_injection": "reports/m31_v223/fault_injection_round{round_id}.json",
    "leakage": "reports/m31_v223/leakage.json",
    "calib_slice_matrix": "reports/m31_v223/calib_slice_matrix_round{round_id}.json",
    "result_status": "reports/m31_v223/result_status.md",
}


def load_p4_published_inputs(
    *,
    round_id: int,
    ref: str = P4_DATA_REF,
    local_dir: Optional[Path] = None,
    s3_sha: Optional[str] = None,
) -> Dict[str, Any]:
    """Load P4's published v2.23 evaluation inputs for one round and check they describe the same run.

    ``local_dir`` (an unpacked P4 handoff that keeps the repo layout) wins over reading the git data
    branch. Only integrity and mutual consistency are checked here; GT itself never passes through.
    """
    if local_dir is not None:
        root = Path(local_dir).resolve()

        def _read(rel: str) -> bytes:
            path = (root / rel).resolve()
            if not path.is_relative_to(root):
                raise ContractError(f"P4 input escapes {root}: {rel}")
            if not path.is_file():
                raise FileNotFoundError(rel)
            return path.read_bytes()

        source = {"kind": "directory", "ref": str(root), "commit": None}
    else:
        commit = _git_rev_parse(ref)
        source = {"kind": "git", "ref": ref, "commit": commit}

        def _read(rel: str) -> bytes:
            return _git_show(commit, rel)

    blobs: Dict[str, Dict[str, Any]] = {}

    def _load(key: str, required: bool = True) -> Optional[bytes]:
        rel = P4_ARTIFACT_PATHS[key].format(round_id=round_id)
        try:
            raw = _read(rel)
        except (ContractError, FileNotFoundError) as exc:
            if required:
                raise ContractError(f"P4 input '{rel}' for round {round_id} is not published at {source['ref']}") from exc
            return None
        blobs[key] = {"rel_path": rel, "sha256": hashlib.sha256(raw).hexdigest(), "n_bytes": len(raw)}
        return raw

    scope = json.loads(_load("scope").decode("utf-8-sig"))
    edit_cost_raw = _load("edit_cost")
    summary = json.loads(_load("edit_cost_summary").decode("utf-8-sig"))

    # Integrity and mutual consistency of the external B_full table.
    declared_sha = (summary.get("hashes") or {}).get("edit_cost_jsonl_sha256")
    if declared_sha and declared_sha != blobs["edit_cost"]["sha256"]:
        raise ContractError("P4 edit_cost jsonl SHA-256 differs from its own summary")
    if summary.get("matching_policy") != P4_T04_POLICY:
        raise ContractError(f"P4 edit_cost matching_policy is not the T-04 primary matcher: {summary.get('matching_policy')}")
    if summary.get("split") != "test":
        raise ContractError(f"P4 edit_cost summary split is '{summary.get('split')}', expected 'test'")
    rows = [json.loads(line) for line in edit_cost_raw.decode("utf-8").splitlines() if line.strip()]
    if len(rows) != int(summary.get("n_images", len(rows))):
        raise ContractError(f"P4 edit_cost has {len(rows)} rows, summary declares {summary.get('n_images')}")
    totals: Dict[str, int] = defaultdict(int)
    for row in rows:
        counts = row.get("counts") or {}
        for key in ("TP", "delete", "add", "relabel", "resize", "both", "ignore", "invalid_geometry", "unsupported"):
            totals[key] += int(counts.get(key, 0))
        if row.get("matching_policy") != P4_T04_POLICY:
            raise ContractError(f"P4 edit_cost row {row.get('image_id')} uses a different matcher policy")
        if row.get("B_full") != row["B_visible"] + row["B_add"]:
            raise ContractError(f"P4 edit_cost row {row.get('image_id')}: B_full != B_visible + B_add")
    if summary.get("disposition_totals") and dict(totals) != summary["disposition_totals"]:
        raise ContractError("P4 edit_cost disposition totals differ from the summary")
    detector_run = summary.get("detector_run") or {}
    if detector_run.get("weights_sha256") and any(r.get("weights_sha256") != detector_run["weights_sha256"] for r in rows):
        raise ContractError("P4 edit_cost mixes rows from different checkpoints")

    if scope.get("schema_version") != "m31.v223.scope.v1":
        raise ContractError(f"Unexpected scope schema: {scope.get('schema_version')}")
    evidence = scope.get("evidence") or {}
    if s3_sha and evidence.get("split_manifest_sha256") and evidence["split_manifest_sha256"] != s3_sha:
        raise ContractError("P4 scope_v2.23.json was built on a different split_manifest")
    scope_weights = (evidence.get("detector_run") or {}).get("weights_sha256")
    if scope_weights and detector_run.get("weights_sha256") and scope_weights != detector_run["weights_sha256"]:
        raise ContractError("P4 scope_v2.23.json and edit_cost describe different checkpoints")

    fault_raw = _load("fault_injection", required=False)
    fault_injection = load_fault_injection(json.loads(fault_raw.decode("utf-8-sig"))) if fault_raw is not None else None
    leak_raw = _load("leakage", required=False)
    leakage = json.loads(leak_raw.decode("utf-8-sig")) if leak_raw is not None else None
    matrix_raw = _load("calib_slice_matrix", required=False)
    status_raw = _load("result_status", required=False)
    matrix_sha = (evidence.get("calib_slice_matrix_sha256") or scope.get("evidence", {}).get("calib_slice_matrix_sha256"))
    if matrix_raw is not None and matrix_sha and matrix_sha != blobs["calib_slice_matrix"]["sha256"]:
        raise ContractError("P4 scope_v2.23.json references a different calib_slice_matrix file")

    return {
        "schema_version": "m31.v223.p4_inputs.v1",
        "round_id": round_id,
        "source": source,
        "blobs": blobs,
        "scope": scope,
        "b_full_rows": rows,
        "b_full_summary": summary,
        "fault_injection": fault_injection,
        "leakage": leakage,
        "calib_slice_matrix": json.loads(matrix_raw.decode("utf-8-sig")) if matrix_raw is not None else None,
        "result_status_md": status_raw.decode("utf-8-sig") if status_raw is not None else None,
    }


def _load_gt_doc(
    image_id: str,
    s3_row: Dict[str, Any],
    data_root: Path,
    gt_store: Optional[GtStore],
) -> Optional[Dict[str, Any]]:
    """Load one GT document from the GT store (dir/ZIP) or S3's gt_path, verifying its SHA-256."""
    raw = gt_store.get_bytes(image_id) if gt_store is not None else None
    gt_file: Optional[Path] = None
    if raw is None:
        gt_file = _resolve_gt_file(image_id, s3_row, data_root, None)
        if gt_file is None:
            return None
        raw = gt_file.read_bytes()
    if s3_row.get("gt_sha256") and hashlib.sha256(raw).hexdigest() != s3_row["gt_sha256"]:
        raise ContractError(f"GT SHA-256 mismatch for image_id={image_id}: {gt_file or gt_store.path}")
    gt_doc = json.loads(raw.decode("utf-8-sig"))
    check_schema(gt_doc, "ground_truth", f"GT/{image_id}")
    return gt_doc


def _resolve_gt_file(
    image_id: str,
    s3_row: Dict[str, Any],
    data_root: Path,
    gt_dir: Optional[Path],
) -> Optional[Path]:
    if gt_dir is not None:
        candidate = Path(gt_dir) / f"{image_id}.json"
        if candidate.is_file():
            return candidate
    rel = s3_row.get("gt_path")
    if rel:
        candidate = (data_root / rel).resolve()
        if candidate.is_file():
            return candidate
    return None


def run_step07_before_after(
    *,
    calib_s1_path: Path,
    calib_s3_rows: Dict[str, Dict[str, Any]],
    calib_gt_dir: Optional[Path],
    test_s1_rows: Dict[str, Dict[str, Any]],
    test_s3_rows: Dict[str, Dict[str, Any]],
    test_gt_map: Dict[str, Dict[str, Any]],
    test_b_full_map: Dict[str, Dict[str, Any]],
    data_root: Path,
    metadata_map: Dict[str, Dict[str, Any]],
    out_md_path: Path,
) -> Dict[str, Any]:
    """Run Step 0.7 (T-13 linear_cpu + B0/B1 fitted strictly on new Calib, evaluated on Test)."""
    from sklearn.dummy import DummyClassifier
    from sklearn.linear_model import LogisticRegression, Ridge
    from sklearn.metrics import roc_auc_score
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    rules = load_rules()
    calib_s1 = _index_by_image_id(load_rows(calib_s1_path), "s1_prediction")
    for row in calib_s1.values():
        no_ground_truth(row, f"CalibS1/{row['image_id']}")

    def _build_t13_samples(
        s1_dict: Dict[str, Dict[str, Any]],
        s3_dict: Dict[str, Dict[str, Any]],
        gt_cache: Dict[str, Dict[str, Any]],
        b_full_cache: Optional[Dict[str, Dict[str, Any]]] = None,
        gt_override_dir: Optional[Path] = None,
    ) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        img_x, img_y, b0_readout, b1_readout = [], [], [], []
        box_x, box_y, b0_box, b1_box = [], [], [], []
        for iid, s1_row in sorted(s1_dict.items()):
            if iid not in s3_dict:
                continue
            s3_row = s3_dict[iid]
            gt_doc = gt_cache.get(iid)
            if gt_doc is None:
                gt_file = _resolve_gt_file(iid, s3_row, data_root, gt_override_dir)
                if gt_file is None:
                    continue
                gt_doc = load_json(gt_file)
                check_schema(gt_doc, "ground_truth", f"GT/{iid}")
            pred_v1 = s1_to_m31_prediction(s1_row)
            meta = resolve_image_metadata(iid, s3_row, s1_row, metadata_map)
            feats = extract_features(pred_v1, image_metadata=meta, rules=rules)
            b_full_info = b_full_cache.get(iid) if b_full_cache else None
            if b_full_info is None:
                b_full_info = compute_b_full_t04(s1_row["boxes"], gt_doc["boxes"])
            img_x.append(feats["image"])
            img_y.append(float(b_full_info["B_full"]))
            b0_readout.append(baseline_readout_features(pred_v1, meta, rules, "B0"))
            b1_readout.append(baseline_readout_features(pred_v1, meta, rules, "B1"))

            b0_sig = baseline_signals(pred_v1, meta, rules, "B0")["box_scores"]
            b1_sig = baseline_signals(pred_v1, meta, rules, "B1")["box_scores"]
            tp_map = match_clc_tp_fp(s1_row["boxes"], gt_doc["boxes"], iou_thresh=0.50)
            for box, vec in zip(s1_row["boxes"], feats["boxes"]):
                bid = str(box["box_id"])
                y_tp = tp_map.get(bid)
                if y_tp in (0, 1):
                    box_x.append(vec)
                    box_y.append(int(y_tp))
                    b0_box.append(float(b0_sig[bid]))
                    b1_box.append(float(b1_sig[bid]))
        return (
            np.asarray(img_x, dtype=np.float64),
            np.asarray(img_y, dtype=np.float64),
            np.asarray(b0_readout, dtype=np.float64),
            np.asarray(b1_readout, dtype=np.float64),
            np.asarray(box_x, dtype=np.float64),
            np.asarray(box_y, dtype=np.int64),
            np.asarray(b0_box, dtype=np.float64),
            np.asarray(b1_box, dtype=np.float64),
        )

    c_ix, c_iy, c_b0r, c_b1r, c_bx, c_by, _, _ = _build_t13_samples(
        calib_s1, calib_s3_rows, {}, gt_override_dir=calib_gt_dir
    )
    t_ix, t_iy, t_b0r, t_b1r, t_bx, t_by, t_b0b, t_b1b = _build_t13_samples(
        test_s1_rows, test_s3_rows, test_gt_map, b_full_cache=test_b_full_map
    )
    if len(c_ix) == 0 or len(t_ix) == 0 or len(c_bx) == 0 or len(t_bx) == 0:
        raise ValueError("Step 0.7 requires non-empty Calib and Test S1 + GT samples with boxes")

    if len(np.unique(c_by)) < 2:
        clf = DummyClassifier(strategy="prior")
    else:
        clf = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=1000, random_state=42))
    clf.fit(c_bx, c_by)
    reg = make_pipeline(StandardScaler(), Ridge(alpha=1.0))
    reg.fit(c_ix, c_iy)

    ro_b0 = make_pipeline(StandardScaler(), Ridge(alpha=1.0)).fit(c_b0r, c_iy)
    ro_b1 = make_pipeline(StandardScaler(), Ridge(alpha=1.0)).fit(c_b1r, c_iy)

    probs = clf.predict_proba(t_bx)
    classes = list(clf.classes_)
    p_tp_lin = probs[:, classes.index(1)] if 1 in classes else np.zeros(len(t_bx))
    pred_b_lin = np.maximum(0.0, reg.predict(t_ix))
    pred_b_b0 = np.maximum(0.0, ro_b0.predict(t_b0r))
    pred_b_b1 = np.maximum(0.0, ro_b1.predict(t_b1r))

    two_cls = len(np.unique(t_by)) == 2
    metrics = {
        "n_calib_images": int(len(c_ix)),
        "n_test_images": int(len(t_ix)),
        "n_test_boxes": int(len(t_by)),
        "B0_box_brier": round(float(np.mean((t_b0b - t_by) ** 2)), 4),
        "B0_box_auroc": round(float(roc_auc_score(t_by, t_b0b)), 4) if two_cls else None,
        "B0_readout_mae": round(float(np.mean(np.abs(t_iy - pred_b_b0))), 4),
        "B0_readout_spearman": safe_spearman(pred_b_b0.tolist(), t_iy.tolist())["rho"],
        "B1_box_brier": round(float(np.mean((t_b1b - t_by) ** 2)), 4),
        "B1_box_auroc": round(float(roc_auc_score(t_by, t_b1b)), 4) if two_cls else None,
        "B1_readout_mae": round(float(np.mean(np.abs(t_iy - pred_b_b1))), 4),
        "B1_readout_spearman": safe_spearman(pred_b_b1.tolist(), t_iy.tolist())["rho"],
        "linear_cpu_box_brier": round(float(np.mean((p_tp_lin - t_by) ** 2)), 4),
        "linear_cpu_box_auroc": round(float(roc_auc_score(t_by, p_tp_lin)), 4) if two_cls else None,
        "linear_cpu_box_acc": round(float(np.mean((p_tp_lin >= 0.5) == t_by)), 4),
        "linear_cpu_mae": round(float(np.mean(np.abs(t_iy - pred_b_lin))), 4),
        "linear_cpu_spearman": safe_spearman(pred_b_lin.tolist(), t_iy.tolist())["rho"],
        "test_total_b_full": int(np.sum(t_iy)),
    }

    now_str = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M (%Z)")
    def _fmt(v: Any) -> str:
        return "N/A" if v is None else f"{v}"

    md = "\n".join([
        "# Báo cáo đối chiếu Trước / Sau khắc phục Leakage (Bước 0.7 — v2.23)",
        "",
        f"> **Thời điểm cập nhật:** `{now_str}`  ",
        "> **Người phụ trách (P5):** Đỗ Huy Kiên (`v223/eval`)  ",
        f"> **Trạng thái:** Đã chạy lại T-13 (`linear_cpu` + `B0`/`B1`) fit hoàn toàn trên `Calib` mới ({metrics['n_calib_images']} ảnh) và đánh giá trên `Test` mới ({metrics['n_test_images']} ảnh, {metrics['n_test_boxes']} box).",
        "",
        "## Bảng đối chiếu Trước (Split cũ có leakage) vs Sau (Split v2.23 sạch)",
        "",
        "| Chỉ số | Trước — T-13 v3 trên `Tune` cũ (400 ảnh) | Trạng thái số liệu cũ | Sau — Split mới v2.23 trên `Test` |",
        "|---|---|---|---|",
        "| **Chia tách dữ liệu** | Keyframe BDD `val` (tương đương ngẫu nhiên) | Đã xác nhận leakage | Chia theo nhóm phiên + `dHash <= 6`, `Test` khóa SHA-256 |",
        f"| **`B0` (`mean(conf)`) — Box Brier / AUROC** | `0.1908` / `0.8241` | Chưa xác minh provenance | `{_fmt(metrics['B0_box_brier'])}` / `{_fmt(metrics['B0_box_auroc'])}` |",
        f"| **`B0_readout` — MAE `B_full` / Spearman ρ** | `3.6018` / `0.8095` | Chưa xác minh provenance | `{_fmt(metrics['B0_readout_mae'])}` / `{_fmt(metrics['B0_readout_spearman'])}` |",
        f"| **`B1` (`health_score` cap) — Box Brier / AUROC** | `0.1921` / `0.8235` | Chưa xác minh provenance | `{_fmt(metrics['B1_box_brier'])}` / `{_fmt(metrics['B1_box_auroc'])}` |",
        f"| **`B1_readout` — MAE `B_full` / Spearman ρ** | `3.5674` / `0.8073` | Chưa xác minh provenance | `{_fmt(metrics['B1_readout_mae'])}` / `{_fmt(metrics['B1_readout_spearman'])}` |",
        f"| **`linear_cpu` — Box Brier / AUROC / Acc@0.5** | `0.1147` / `0.8334` / `0.8297` | Chưa xác minh provenance | `{_fmt(metrics['linear_cpu_box_brier'])}` / `{_fmt(metrics['linear_cpu_box_auroc'])}` / `{_fmt(metrics['linear_cpu_box_acc'])}` |",
        f"| **`linear_cpu` — MAE `B_full` / Spearman ρ** | `3.5395` / `0.8023` | Chưa xác minh provenance | `{_fmt(metrics['linear_cpu_mae'])}` / `{_fmt(metrics['linear_cpu_spearman'])}` |",
        f"| **Tổng `B_full` T-04 primary (`0.50/0.75`)** | `4.046` *(300 Test cũ)* | Dữ liệu cũ `bdd10_best.pt` | `{metrics['test_total_b_full']}` *({metrics['n_test_images']} Test mới)* |",
        "",
    ])
    out_md_path.parent.mkdir(parents=True, exist_ok=True)
    out_md_path.write_text(md, encoding="utf-8", newline="\n")
    return metrics


def _write_figure_data(out_dir: Path, round_id: int, box_records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Emit per-box Fig. 2 (CLC TP/FP) and Fig. 3 (LIUS feature-space) records as compact JSONL for plot_v223.py."""
    out_dir.mkdir(parents=True, exist_ok=True)
    fig2_path = out_dir / f"fig2_clc_tp_fp_round{round_id}.jsonl"
    fig3_path = out_dir / f"fig3_lius_feature_space_round{round_id}.jsonl"
    n_fig2 = n_fig3 = 0
    with fig2_path.open("w", encoding="utf-8", newline="\n") as f2, fig3_path.open("w", encoding="utf-8", newline="\n") as f3:
        for r in box_records:
            if r.get("pre_nms_count") is None:
                continue
            base = {"round_id": round_id, "class_name": r["class_name"], "conf": r["conf"],
                    "pre_nms_count": r["pre_nms_count"], "in_target_slice": r["in_target_slice"]}
            if r["y_tp"] in (0, 1):
                f2.write(json.dumps({**base, "is_tp": int(r["y_tp"])}, ensure_ascii=False) + "\n")
                n_fig2 += 1
            if r["lius"] is not None:
                f3.write(json.dumps({**base, "box_id": r["box_id"], "lius": r["lius"]}, ensure_ascii=False) + "\n")
                n_fig3 += 1
    return {
        "fig2": {"path": str(fig2_path), "n_records": n_fig2},
        "fig3": {"path": str(fig3_path), "n_records": n_fig3},
    }


def evaluate_bundle(
    *,
    bundle_dir: Optional[Path] = None,
    s1_path: Optional[Path] = None,
    s2_path: Optional[Path] = None,
    s3_path: Optional[Path] = None,
    data_root: Optional[Path] = None,
    gt_dir: Optional[Path] = None,
    b_full_path: Optional[Union[Path, Sequence[Dict[str, Any]]]] = None,
    scope_path: Optional[Union[Path, Dict[str, Any]]] = None,
    metadata_path: Optional[Path] = None,
    al_metrics_path: Optional[Path] = None,
    fault_injection_path: Optional[Union[Path, Dict[str, Any]]] = None,
    test_lock_path: Optional[Path] = None,
    leakage_path: Optional[Path] = None,
    prereg_path: Optional[Path] = DEFAULT_PREREG,
    splits: Sequence[str] = ("test",),
    allow_partial_split: bool = False,
    calib_s1_path: Optional[Path] = None,
    calib_gt_dir: Optional[Path] = None,
    effort_policy_path: Optional[Path] = None,
    before_after_out: Optional[Path] = None,
    out_md: Optional[Path] = DEFAULT_OUT_MD,
    json_out: Optional[Path] = None,
    s1_rows: Optional[Mapping[str, Dict[str, Any]]] = None,
    s2_rows: Optional[Mapping[str, Dict[str, Any]]] = None,
    s3_rows: Optional[Mapping[str, Dict[str, Any]]] = None,
    test_lock_doc: Optional[Dict[str, Any]] = None,
    leakage_doc: Optional[Dict[str, Any]] = None,
    s3_sha256: Optional[str] = None,
    inference_config: Optional[Dict[str, Any]] = None,
    inputs_provenance: Optional[Dict[str, Any]] = None,
    fig_data_out_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Run full PAL v2.23 offline evaluation and generate results.md + structured JSON.

    S1/S2/S3, the Test lock, the leakage report and the scope can also be passed pre-loaded
    (``*_rows`` / ``*_doc``) by the handoff ingest functions, in which case no file is read.
    """
    manifest: Optional[Dict[str, Any]] = None
    if bundle_dir is not None:
        bdir = Path(bundle_dir).resolve()
        manifest = load_json(bdir / "contract_manifest.json")
        check_schema(manifest, "bundle_manifest", "contract_manifest")
        resolved_root = Path(data_root).resolve() if data_root else bdir
        files = manifest["files"]
        s1_file = s1_path or child_path(bdir, files["s1"])
        s2_file = s2_path or child_path(bdir, files["s2"])
        s3_file = s3_path or child_path(bdir, files["s3"])
    else:
        supplied = (s1_rows is not None or s1_path is not None) and (s2_rows is not None or s2_path is not None) \
            and (s3_rows is not None or s3_path is not None)
        if not supplied:
            raise ValueError("Provide either --bundle or all of --s1, --s2, and --s3")
        s1_file = Path(s1_path) if s1_path is not None else None
        s2_file = Path(s2_path) if s2_path is not None else None
        s3_file = Path(s3_path) if s3_path is not None else None
        resolved_root = Path(data_root).resolve() if data_root else (s3_file.resolve().parent if s3_file else REPO_ROOT)

    s1_all = s1_rows if s1_rows is not None else _index_by_image_id(load_rows(s1_file), "s1_prediction")
    s2_all = s2_rows if s2_rows is not None else _index_by_image_id(load_rows(s2_file), "s2_assessment")
    s3_all = s3_rows if s3_rows is not None else _index_by_image_id(load_rows(s3_file), "s3_split")
    if s3_sha256 is None and s3_file is not None:
        s3_sha256 = sha256_file(s3_file)

    for iid, row in s1_all.items():
        no_ground_truth(row, f"S1/{iid}")
    for iid, row in s2_all.items():
        no_ground_truth(row, f"S2/{iid}")

    split_set = {s.strip().lower() for s in splits}
    eval_all = "all" in split_set
    target_ids = sorted(
        iid for iid, row in s3_all.items()
        if eval_all or row["split"].lower() in split_set
    )
    if not target_ids:
        raise ValueError(f"No images in S3 match splits={sorted(split_set)}")

    if not allow_partial_split:
        missing_s1 = [iid for iid in target_ids if iid not in s1_all]
        missing_s2 = [iid for iid in target_ids if iid not in s2_all]
        if missing_s1 or missing_s2:
            raise ContractError(
                f"Target split images missing in S1 ({len(missing_s1)}) or S2 ({len(missing_s2)})"
            )
    else:
        target_ids = [iid for iid in target_ids if iid in s1_all and iid in s2_all]
        if not target_ids:
            raise ContractError("No overlapping image_ids across S1, S2, and target S3 split")

    # Verify Test lock if provided
    test_lock_status: Dict[str, Any] = {"checked": False, "passed": None, "detail": "not_provided"}
    if test_lock_path is not None or test_lock_doc is not None:
        lock_doc = test_lock_doc if test_lock_doc is not None else load_json(test_lock_path)
        raw_entries = lock_doc.get("entries")
        if raw_entries is None:
            raw_entries = lock_doc.get("images")
        if raw_entries is None:
            raw_entries = lock_doc.get("rows")
        if not isinstance(raw_entries, list) or not raw_entries:
            raise ContractError(f"test.lock.json lacks non-empty 'entries' list: {test_lock_path}")
        locked_rows = {str(r["image_id"]): r for r in raw_entries}
        s3_test_ids = {iid for iid, r in s3_all.items() if r["split"] == "test"}
        mismatches: List[str] = []
        if lock_doc.get("split_manifest_sha256") and s3_sha256 and s3_sha256 != lock_doc["split_manifest_sha256"]:
            mismatches.append("split_manifest_sha256")
        if s3_test_ids != set(locked_rows):
            mismatches.append(f"test_id_count_mismatch(s3={len(s3_test_ids)}, lock={len(locked_rows)})")
        for iid, lrow in locked_rows.items():
            if iid not in s3_all:
                continue
            srow = s3_all[iid]
            for key in ("group_id", "sha256", "gt_sha256"):
                if lrow.get(key) and srow.get(key) != lrow.get(key):
                    mismatches.append(f"{iid}:{key}")
        test_lock_status = {
            "checked": True,
            "passed": len(mismatches) == 0,
            "n_locked": len(locked_rows),
            "mismatches": mismatches[:10],
        }
        if mismatches:
            raise ContractError(f"test.lock.json verification failed: {mismatches[:5]}")

    leakage_status: Dict[str, Any] = {"checked": False, "passed": None, "detail": "not_provided"}
    if leakage_path is not None or leakage_doc is not None:
        ldoc = leakage_doc if leakage_doc is not None else load_json(leakage_path)
        leakage_status = {
            "checked": True,
            "passed": bool(ldoc.get("passed")),
            "group_leakage_count": ldoc.get("group_leakage_count"),
            "cross_split_duplicate_count": ldoc.get("cross_split_duplicate_count"),
        }
        if not leakage_status["passed"]:
            raise ContractError("Leakage gate report indicates passed=false; refusing evaluation")

    scope_cfg = load_scope_config(scope_path)
    external_meta = load_metadata_map(metadata_path)
    external_b_full = load_b_full_table(b_full_path)
    rules = load_rules()
    inf_cfg = manifest.get("inference_config", {}) if manifest else (inference_config or {})
    effort_policy_cfg: Optional[Dict[str, Any]] = None
    if effort_policy_path is not None:
        ep_raw = json.loads(Path(effort_policy_path).read_text(encoding="utf-8"))
        q_block = ep_raw.get("quantiles", ep_raw)
        effort_policy_cfg = {
            "effort_policy_id": ep_raw.get("effort_policy_id"),
            "frozen_on_split": ep_raw.get("frozen_on_split"),
            "source_round_id": ep_raw.get("source_round_id"),
            "low_lt_p50": float(q_block["low_lt_p50"]),
            "high_ge_p85": float(q_block["high_ge_p85"]),
        }
    gt_store = GtStore(gt_dir) if gt_dir is not None else None

    gt_map: Dict[str, Dict[str, Any]] = {}
    b_full_map: Dict[str, Dict[str, Any]] = {}
    box_records: List[Dict[str, Any]] = []
    image_records: List[Dict[str, Any]] = []

    sample_s1 = s1_all[target_ids[0]]
    run_id = manifest["run_id"] if manifest else sample_s1["run_id"]
    round_id = manifest["round_id"] if manifest else sample_s1["round_id"]
    detector_id = manifest["detector_id"] if manifest else sample_s1["detector_id"]
    weights_sha = manifest["weights_sha256"] if manifest else sample_s1["weights_sha256"]
    is_fixture = bool(manifest["is_fixture"] if manifest else sample_s1["is_fixture"])

    # An external B_full table must describe the very predictions being evaluated; a P4-style table
    # (rows carry n_pred) additionally has to cover every evaluated image instead of a silent subset.
    if external_b_full:
        for iid in target_ids:
            info = external_b_full.get(iid)
            if info is None:
                continue
            if info.get("weights_sha256") and info["weights_sha256"] != weights_sha:
                raise ContractError(
                    f"External B_full for image_id={iid} comes from checkpoint {info['weights_sha256'][:12]}, "
                    f"S1 from {str(weights_sha)[:12]}"
                )
            if info.get("n_pred") is not None and info["n_pred"] != len(s1_all[iid]["boxes"]):
                raise ContractError(
                    f"External B_full for image_id={iid} was computed on {info['n_pred']} predictions, "
                    f"S1 has {len(s1_all[iid]['boxes'])} boxes"
                )
        declares_n_pred = any(external_b_full[i].get("n_pred") is not None for i in target_ids if i in external_b_full)
        if declares_n_pred and not set(target_ids).issubset(external_b_full):
            covered = sum(1 for i in target_ids if i in external_b_full)
            raise ContractError(
                f"External B_full covers {covered}/{len(target_ids)} evaluated images; refusing a partial table"
            )

    n_with_metadata = 0
    n_target_slice_images = 0

    for iid in target_ids:
        s3_row = s3_all[iid]
        s1_row = s1_all[iid]
        s2_row = s2_all[iid]

        # Join boxes strictly by box_id
        s1_boxes = s1_row["boxes"]
        s2_boxes_map = {str(b["box_id"]): b for b in s2_row["boxes"]}
        if set(s2_boxes_map) != {str(b["box_id"]) for b in s1_boxes}:
            raise ContractError(f"S1/S2 box_id mismatch for image_id={iid}")

        meta = resolve_image_metadata(iid, s3_row, s1_row, external_meta)
        if meta is not None:
            n_with_metadata += 1
        cond_key = scope_cfg["condition_key"]
        cond_val = scope_cfg["condition_value"]
        in_target_condition = bool(meta and str(meta.get(cond_key, "")).strip().lower() == cond_val.lower())
        if in_target_condition:
            n_target_slice_images += 1

        gt_doc = _load_gt_doc(iid, s3_row, resolved_root, gt_store)
        if gt_doc is not None:
            gt_map[iid] = gt_doc

        b_full_info = external_b_full.get(iid)
        if b_full_info is None and gt_doc is not None:
            b_full_info = compute_b_full_t04(s1_boxes, gt_doc["boxes"])
        if b_full_info is not None:
            b_full_map[iid] = b_full_info

        tp_map: Dict[str, Optional[int]] = {}
        if gt_doc is not None:
            tp_map = match_clc_tp_fp(s1_boxes, gt_doc["boxes"], iou_thresh=0.50)

        for b in s1_boxes:
            bid = str(b["box_id"])
            s2_b = s2_boxes_map[bid]
            box_records.append(
                {
                    "image_id": iid,
                    "box_id": bid,
                    "class_name": str(b["class_name"]),
                    "conf": float(b["conf"]),
                    "pre_nms_count": b.get("pre_nms_count"),
                    "p_tp": float(s2_b["p_tp"]) if s2_b["p_tp"] is not None else None,
                    "lius": float(s2_b["lius"]) if s2_b["lius"] is not None else None,
                    "y_tp": tp_map.get(bid) if gt_doc is not None else None,
                    "in_target_class": str(b["class_name"]) == scope_cfg["class_name"],
                    "in_target_slice": (str(b["class_name"]) == scope_cfg["class_name"]) and in_target_condition,
                }
            )

        # Baselines B0 & B1 via existing m31_core.baselines
        pred_v1 = s1_to_m31_prediction(s1_row, inference_config=inf_cfg)
        b0_sig = baseline_signals(pred_v1, meta, rules, "B0")
        b1_sig = baseline_signals(pred_v1, meta, rules, "B1")

        quality_val = float(s2_row["quality_score"]) if s2_row["quality_score"] is not None else None
        expected_fp_val = float(s2_row["expected_fp"]) if s2_row["expected_fp"] is not None else None
        effort_proxy_val = s2_row["effort_proxy"]
        effort_proxy_assigned = False
        if (
            effort_proxy_val is None
            and effort_policy_cfg is not None
            and expected_fp_val is not None
            and s2_row["assessment_status"] in ("ok", "partial")
        ):
            effort_proxy_val = _classify_effort_proxy(
                expected_fp_val,
                effort_policy_cfg["low_lt_p50"],
                effort_policy_cfg["high_ge_p85"],
            )
            effort_proxy_assigned = True
        b0_val = b0_sig["quality_score"]
        b1_val = b1_sig["quality_score"]

        image_records.append(
            {
                "image_id": iid,
                "split": s3_row["split"],
                "n_boxes": len(s1_boxes),
                "assessment_status": s2_row["assessment_status"],
                "calibration_status": s2_row["calibration_status"],
                "quality_score": quality_val,
                "neg_quality_score": (100.0 - quality_val) if quality_val is not None else None,
                "expected_fp": expected_fp_val,
                "effort_proxy": effort_proxy_val,
                "effort_proxy_assigned": effort_proxy_assigned,
                "effort_proxy_ord": EFFORT_ORDINAL.get(str(effort_proxy_val)) if effort_proxy_val is not None else None,
                "effort_level": s2_row["effort_level"],
                "pal_score": float(s2_row["pal_score"]) if s2_row["pal_score"] is not None else None,
                "priority_level": s2_row["priority_level"],
                "B0_score": b0_val,
                "neg_B0_score": (100.0 - b0_val) if b0_val is not None else None,
                "B1_score": b1_val,
                "neg_B1_score": (100.0 - b1_val) if b1_val is not None else None,
                "B0_sum_1_minus_conf": round(sum(1.0 - float(b["conf"]) for b in s1_boxes), 6),
                "B_full": b_full_info["B_full"] if b_full_info else None,
                "B_existing": b_full_info["B_existing"] if b_full_info else None,
                "B_missed": b_full_info["B_missed"] if b_full_info else None,
                "add": b_full_info["add"] if b_full_info else None,
                "in_target_condition": in_target_condition,
            }
        )

    # Step 6.2: p_tp Calibration (All Test, Target Class All, Target Slice)
    calib_all = compute_calibration_metrics(box_records)
    calib_target_class = compute_calibration_metrics([r for r in box_records if r["in_target_class"]])
    calib_target_slice = compute_calibration_metrics([r for r in box_records if r["in_target_slice"]])

    # Step 6.3: Image-level partitioning (strict null handling)
    with_b_full = [r for r in image_records if r["B_full"] is not None]
    zero_det_rows = [r for r in with_b_full if r["n_boxes"] == 0]
    unscored_box_rows = [
        r for r in with_b_full
        if r["n_boxes"] > 0 and (r["quality_score"] is None or r["assessment_status"] in ("not_run", "unavailable"))
    ]
    scored_box_rows = [
        r for r in with_b_full
        if r["n_boxes"] > 0 and r["quality_score"] is not None and r["assessment_status"] in ("ok", "partial")
    ]
    all_assessed_ok_rows = [
        r for r in with_b_full
        if r["expected_fp"] is not None and r["assessment_status"] in ("ok", "partial")
    ]

    zero_det_summary = {
        "n_images": len([r for r in image_records if r["n_boxes"] == 0]),
        "n_with_b_full": len(zero_det_rows),
        "pct_of_eval": round(100.0 * len([r for r in image_records if r["n_boxes"] == 0]) / len(image_records), 2),
        "mean_b_full": round(float(np.mean([r["B_full"] for r in zero_det_rows])), 4) if zero_det_rows else None,
        "median_b_full": round(float(np.median([r["B_full"] for r in zero_det_rows])), 4) if zero_det_rows else None,
        "mean_add": round(
            float(np.mean([r["B_missed"] for r in zero_det_rows if r["B_missed"] is not None])), 4
        ) if any(r["B_missed"] is not None for r in zero_det_rows) else None,
        "total_b_full": int(sum(r["B_full"] for r in zero_det_rows)) if zero_det_rows else 0,
    }

    def _corr_bundle(rows: Sequence[Dict[str, Any]], pred_key: str) -> Dict[str, Any]:
        valid = [r for r in rows if r.get(pred_key) is not None]
        res: Dict[str, Any] = {}
        for target_key in ("B_full", "B_existing", "B_missed"):
            sub = [r for r in valid if r.get(target_key) is not None]
            res[target_key] = safe_spearman(
                [float(r[pred_key]) for r in sub],
                [float(r[target_key]) for r in sub],
            )
        return res

    # Compare both quality_score, expected_fp, effort_proxy, and B0/B1 baselines against B_full/B_existing/B_missed
    correlations = {
        "scored_with_boxes_n": len(scored_box_rows),
        "all_assessed_ok_n": len(all_assessed_ok_rows),
        "quality_score": _corr_bundle(scored_box_rows, "quality_score"),
        "inv_quality_score": _corr_bundle(scored_box_rows, "neg_quality_score"),
        "expected_fp_with_boxes": _corr_bundle(scored_box_rows, "expected_fp"),
        "expected_fp_all_assessed": _corr_bundle(all_assessed_ok_rows, "expected_fp"),
        "effort_proxy_with_boxes": _corr_bundle(scored_box_rows, "effort_proxy_ord"),
        "effort_proxy_all_assessed": _corr_bundle(all_assessed_ok_rows, "effort_proxy_ord"),
        "B0_score": _corr_bundle([r for r in with_b_full if r["B0_score"] is not None], "B0_score"),
        "B0_sum_1_minus_conf": _corr_bundle(with_b_full, "B0_sum_1_minus_conf"),
        "B1_score": _corr_bundle([r for r in with_b_full if r["B1_score"] is not None], "B1_score"),
    }

    q11_rows = [r for r in all_assessed_ok_rows if r["effort_proxy_ord"] is not None]
    q11_gate = evaluate_q11_gate(
        [float(r["effort_proxy_ord"]) for r in q11_rows],
        [float(r["B_full"]) for r in q11_rows],
    )
    q11_with_boxes_rows = [r for r in scored_box_rows if r["effort_proxy_ord"] is not None]
    q11_gate_with_boxes = evaluate_q11_gate(
        [float(r["effort_proxy_ord"]) for r in q11_with_boxes_rows],
        [float(r["B_full"]) for r in q11_with_boxes_rows],
    )

    high_thr = float(np.percentile([float(r["B_full"]) for r in with_b_full], 85)) if with_b_full else None
    precision_at_k = {
        "pal_effort_proxy_and_expected_fp": compute_precision_at_k(
            all_assessed_ok_rows,
            lambda r: (
                r["effort_proxy_ord"] if r["effort_proxy_ord"] is not None else -1.0,
                r["expected_fp"] if r["expected_fp"] is not None else -1.0,
                r["neg_quality_score"] if r["neg_quality_score"] is not None else -1.0,
                r["image_id"],
            ),
            high_threshold=high_thr,
        ),
        "pal_expected_fp": compute_precision_at_k(
            all_assessed_ok_rows,
            lambda r: (r["expected_fp"], r["image_id"]),
            high_threshold=high_thr,
        ),
        "pal_inv_quality_score": compute_precision_at_k(
            scored_box_rows,
            lambda r: (r["neg_quality_score"], r["image_id"]),
            high_threshold=high_thr,
        ),
        "baseline_B0_inv_mean_conf": compute_precision_at_k(
            [r for r in with_b_full if r["neg_B0_score"] is not None],
            lambda r: (r["neg_B0_score"], r["image_id"]),
            high_threshold=high_thr,
        ),
        "baseline_B0_sum_1_minus_conf": compute_precision_at_k(
            with_b_full,
            lambda r: (r["B0_sum_1_minus_conf"], r["image_id"]),
            high_threshold=high_thr,
        ),
        "baseline_B1_inv_health_cap": compute_precision_at_k(
            [r for r in with_b_full if r["neg_B1_score"] is not None],
            lambda r: (r["neg_B1_score"], r["image_id"]),
            high_threshold=high_thr,
        ),
    }

    # Edit burden aggregate breakdown
    b_full_totals = {
        "n_images_with_b_full": len(with_b_full),
        "total_b_full": int(sum(r["B_full"] for r in with_b_full)),
        "mean_b_full": round(float(np.mean([r["B_full"] for r in with_b_full])), 4) if with_b_full else None,
        "total_b_existing": int(sum(r["B_existing"] for r in with_b_full if r["B_existing"] is not None)),
        "total_b_missed": int(sum(r["B_missed"] for r in with_b_full if r["B_missed"] is not None)),
    }

    # With GT Test available, P4's external B_full table is cross-checked against an independent
    # recomputation through the same T-04 primary matcher (the table itself stays the source).
    b_full_recheck: Dict[str, Any] = {"performed": False}
    if external_b_full and gt_map:
        recheck_ids = [iid for iid in target_ids if iid in external_b_full and iid in gt_map]
        mismatches: List[Tuple[str, int, int]] = []
        for iid in recheck_ids:
            mine = compute_b_full_t04(s1_all[iid]["boxes"], gt_map[iid]["boxes"])
            if mine["B_full"] != external_b_full[iid]["B_full"]:
                mismatches.append((iid, int(external_b_full[iid]["B_full"]), mine["B_full"]))
        b_full_recheck = {
            "performed": True,
            "n_images": len(recheck_ids),
            "n_mismatch": len(mismatches),
            "match_pct": round(100.0 * (len(recheck_ids) - len(mismatches)) / len(recheck_ids), 2) if recheck_ids else None,
            "mismatch_examples": [
                {"image_id": iid, "p4_b_full": p4_val, "recomputed_b_full": my_val}
                for iid, p4_val, my_val in mismatches[:10]
            ],
        }

    al_summary = load_al_metrics(al_metrics_path)
    fault_summary = load_fault_injection(fault_injection_path)

    step07_metrics: Optional[Dict[str, Any]] = None
    if calib_s1_path is not None:
        calib_s3_rows = {iid: r for iid, r in s3_all.items() if r["split"] == "calib"}
        test_s3_rows = {iid: s3_all[iid] for iid in target_ids}
        test_s1_subset = {iid: s1_all[iid] for iid in target_ids}
        step07_metrics = run_step07_before_after(
            calib_s1_path=Path(calib_s1_path),
            calib_s3_rows=calib_s3_rows,
            calib_gt_dir=calib_gt_dir,
            test_s1_rows=test_s1_subset,
            test_s3_rows=test_s3_rows,
            test_gt_map=gt_map,
            test_b_full_map=b_full_map,
            data_root=resolved_root,
            metadata_map=external_meta,
            out_md_path=before_after_out or (REPO_ROOT / "reports" / "m31_v223" / "before_after.md"),
        )

    prereg_sha = sha256_file(prereg_path) if (prereg_path and Path(prereg_path).is_file()) else None

    inputs = dict(inputs_provenance or {})
    inputs["gt_test"] = {
        **(inputs.get("gt_test") or {}),
        "status": "available" if gt_map else "MISSING",
        "source": (inputs.get("gt_test") or {}).get("source") or (str(gt_dir) if gt_dir is not None else None),
        "n_images": len(gt_map),
        "n_images_evaluated": len(image_records),
    }
    if gt_map and len(gt_map) != len(image_records):
        raise ContractError(
            f"GT available for {len(gt_map)}/{len(image_records)} evaluated images; refusing a partial GT set"
        )
    if external_b_full:
        declared = next(iter(external_b_full.values()))
        inputs["b_full"] = {
            **(inputs.get("b_full") or {}),
            "source": (inputs.get("b_full") or {}).get("source")
            or ("preloaded_rows" if isinstance(b_full_path, (list, tuple)) else str(b_full_path)),
            "n_images": sum(1 for iid in target_ids if iid in external_b_full),
            "computed_by": "P4 (external T-04 primary table)" if declared.get("n_pred") is not None else "external table",
        }
    inputs.setdefault("effort_policy", effort_policy_cfg or {"status": "MISSING"})
    n_assigned = sum(1 for r in image_records if r["effort_proxy_assigned"])

    figure_data: Dict[str, Any] = {}
    if fig_data_out_dir is not None:
        figure_data = _write_figure_data(Path(fig_data_out_dir), round_id, box_records)

    if gt_store is not None:
        gt_store.close()

    summary: Dict[str, Any] = {
        "schema_version": "m31.v223.eval_summary.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "run_metadata": {
            "run_id": run_id,
            "round_id": round_id,
            "detector_id": detector_id,
            "weights_sha256": weights_sha,
            "is_fixture": is_fixture,
            "splits_evaluated": sorted(split_set),
            "n_images_evaluated": len(image_records),
            "n_images_with_gt": len(gt_map),
            "n_images_with_metadata": n_with_metadata,
            "n_target_slice_images": n_target_slice_images,
            "prereg_path": str(prereg_path) if prereg_path else None,
            "prereg_sha256": prereg_sha,
            "effort_policy_id": effort_policy_cfg["effort_policy_id"] if effort_policy_cfg else None,
            "n_effort_proxy_assigned_by_frozen_policy": n_assigned,
            "n_effort_proxy_from_s2": len(image_records) - n_assigned,
        },
        "inputs": inputs,
        "figure_data": figure_data,
        "scope": scope_cfg,
        "gates": {
            "test_lock": test_lock_status,
            "leakage_report": leakage_status,
            "q11_all_assessed": q11_gate,
            "q11_with_boxes": q11_gate_with_boxes,
        },
        "image_groups": {
            "n_total": len(image_records),
            "n_scored_with_boxes": len(scored_box_rows),
            "n_unscored_with_boxes": len(unscored_box_rows),
            "zero_detection": zero_det_summary,
        },
        "b_full_totals": b_full_totals,
        "b_full_source": {
            "external_table": bool(external_b_full),
            "computed_from_gt": int(sum(1 for iid in target_ids if iid in b_full_map and iid not in external_b_full)),
            "recheck_against_gt": b_full_recheck,
        },
        "correlations": correlations,
        "precision_at_k": precision_at_k,
        "calibration": {
            "all": calib_all,
            "target_class_all": calib_target_class,
            "target_slice": calib_target_slice,
        },
        "active_learning": al_summary,
        "fault_injection": fault_summary,
        "step07_before_after": step07_metrics,
        "per_image": image_records,
    }

    if out_md is not None:
        out_md_path = Path(out_md)
        out_md_path.parent.mkdir(parents=True, exist_ok=True)
        out_md_path.write_text(render_results_markdown(summary), encoding="utf-8", newline="\n")

    if json_out is not None:
        json_path = Path(json_out)
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    return summary


def _fmt_num(val: Optional[float], digits: int = 4) -> str:
    if val is None:
        return "N/A"
    return f"{val:.{digits}f}"


def _fmt_stat(stat: Dict[str, Any]) -> str:
    if stat.get("status") != "ok":
        return f"N/A (`{stat.get('status')}`, n={stat.get('n', 0)})"
    return f"`{stat['rho']:.4f}` (p={stat['p_value']:.2e}, n={stat['n']})"


def fraction_to_percent(value: Optional[float]) -> Optional[float]:
    """Fractions (<= 1, the Ultralytics/P2 convention) become percent; values already in percent pass through."""
    return None if value is None else (value * 100.0 if value <= 1.0 else value)


INPUT_ROWS: Tuple[Tuple[str, str, str], ...] = (
    ("s1", "S1 — prediction trên `Test` (P1)", "P1"),
    ("s2", "S2 — `p_tp` / `lius` theo `box_id` (P3)", "P3"),
    ("calib_s1", "`S1` trên `Calib` (500 ảnh) — Bước 0.7 (P1)", "P1"),
    ("b_full", "`B_full` T-04 primary (`0.50/0.75`) từng ảnh (P4)", "P4"),
    ("gt_test", "`GT Test` — cần cho Brier/ECE, mAP@0.5, Fig. 2 (P4)", "P4"),
    ("metadata", "Thuộc tính ảnh `timeofday`/`weather`/`scene` — cần cho ô phạm vi (P4)", "P4"),
    ("effort_policy", "Chính sách `effort_proxy` (khóa trên `Calib`)", "P5"),
    ("scope", "Phạm vi trọng tâm Q13 (`scope_v2.23.json`)", "P4"),
    ("fault_injection", "Tiêm lỗi bản nhỏ — Bước 6.4", "P4"),
)
_INPUT_STATUS_TEXT = {
    "available": "CÓ",
    "verified": "ĐÃ KIỂM CHỨNG",
    "frozen_on_calib": "ĐÃ KHÓA TRÊN `CALIB`",
    "kept_q13_default": "GIỮ MẶC ĐỊNH Q13",
    "changed": "ĐÃ THAY ĐỔI Q13",
    "MISSING": "**CHƯA CÓ**",
}


def _render_inputs_table(inputs: Dict[str, Any]) -> List[str]:
    """Render the provenance table of every input that produced this report (or marks it as missing)."""
    lines = ["| Đầu vào | Từ | Nguồn / dấu vết (SHA-256, commit) | Trạng thái |", "|---|---|---|---|"]
    for key, label, owner in INPUT_ROWS:
        entry = inputs.get(key)
        if not entry:
            lines.append(f"| {label} | {owner} | — | *({key} chưa cung cấp)* |")
            continue
        trace: List[str] = []
        if entry.get("member"):
            trace.append(f"`{entry['member']}`")
        if entry.get("sha256"):
            trace.append(f"SHA-256 `{str(entry['sha256'])[:12]}`")
        if entry.get("n_images") is not None:
            trace.append(f"{entry['n_images']} ảnh")
        source = str(entry.get("source") or "—")
        status_raw = str(entry.get("status") or "—")
        status = _INPUT_STATUS_TEXT.get(status_raw, status_raw)
        if key == "effort_policy" and entry.get("effort_policy_id"):
            trace = [f"`{entry['effort_policy_id']}`", f"khóa trên `{entry.get('frozen_on_split')}`"]
        lines.append(f"| {label} | {owner} | {source}{' · ' if trace else ''}{' · '.join(trace) or '—'} | {status} |")
    return lines


def _fmt_pct_pair(mean: Optional[float], std: Optional[float]) -> str:
    mean_pct = fraction_to_percent(mean)
    if mean_pct is None:
        return "N/A"
    std_pct = fraction_to_percent(std) if std else 0.0
    return f"{mean_pct:.2f} ± {std_pct:.2f}" if std_pct else f"{mean_pct:.2f}"


def render_results_markdown(summary: Dict[str, Any]) -> str:
    """Render auto-generated reports/m31_v223/results.md from evaluation summary."""
    meta = summary["run_metadata"]
    scope = summary["scope"]
    gates = summary["gates"]
    groups = summary["image_groups"]
    zero = groups["zero_detection"]
    corr = summary["correlations"]
    pak = summary["precision_at_k"]
    q11 = gates["q11_all_assessed"]
    cal_all = summary["calibration"]["all"]
    cal_cls = summary["calibration"]["target_class_all"]
    cal_slc = summary["calibration"]["target_slice"]
    bf = summary["b_full_totals"]
    inputs = summary.get("inputs") or {}
    data_kind = (
        "SYNTHETIC FIXTURE (chỉ dùng kiểm thử hợp đồng, KHÔNG phải số liệu nghiên cứu)"
        if meta["is_fixture"]
        else "DỮ LIỆU THẬT — ghép từ các gói bàn giao P1 · P3 · P4 (bảng Mục 0)"
    )

    lines: List[str] = [
        "# Báo cáo đánh giá tự sinh M31 × PAL (v2.23)",
        "",
        f"> **Tạo tự động lúc:** `{summary['generated_at_utc']}`  ",
        f"> **Run / Round:** `{meta['run_id']}` (round `{meta['round_id']}`) · **Detector:** `{meta['detector_id']}` (`weights_sha256={meta['weights_sha256']}`)  ",
        f"> **Loại dữ liệu:** `{data_kind}`  ",
        f"> **Phạm vi trọng tâm (Q13):** `{scope['label']}` · **Split đánh giá:** `{','.join(meta['splits_evaluated'])}` (`N={meta['n_images_evaluated']}` ảnh)  ",
        f"> **Pre-registration:** `{meta['prereg_path']}` (SHA-256: `{meta['prereg_sha256'] or 'missing'}`)",
        "",
        "---",
        "",
        "## 0. Nguồn dữ liệu & tính toàn vẹn",
        "",
    ]
    if inputs:
        lines.extend(_render_inputs_table(inputs))
        blocked: List[str] = []
        if meta["n_images_with_gt"] == 0:
            blocked.append("Brier/ECE trên `Test`, mAP@0.5 trên `Test` và Fig. 2 (cần `GT Test`)")
        if meta["n_images_with_metadata"] == 0:
            blocked.append(f"ô phạm vi `{scope['label']}` và `ap50_scope` (cần thuộc tính ảnh của `Test`)")
        if blocked:
            lines.extend(
                [
                    "",
                    "**Đang chặn các phép đo sau** (không suy diễn, không thay thế bằng số giả): "
                    + "; ".join(blocked) + ".",
                ]
            )
    else:
        lines.append("*(Chạy trực tiếp từ bundle — không qua hàm ingest gói bàn giao.)*")
    lines.extend([
        "",
        "---",
        "",
        "## 1. Trạng thái cổng chống lộ dữ liệu & hợp đồng",
        "",
        f"- **`test.lock.json`:** `checked={gates['test_lock']['checked']}`, `passed={gates['test_lock']['passed']}`",
        f"- **`leakage.json`:** `checked={gates['leakage_report']['checked']}`, `passed={gates['leakage_report']['passed']}`",
        f"- **Nhóm ảnh đánh giá:** Tổng `{groups['n_total']}` ảnh — có box đã chấm: `{groups['n_scored_with_boxes']}`, có box chưa chấm (`not_run`/`unavailable`/`null`): `{groups['n_unscored_with_boxes']}`, không có detection (`quality_score=null`): `{zero['n_images']}` ({zero['pct_of_eval']}%).",
        f"- **Tổng công sửa T-04 (`B_full`):** `{bf['total_b_full']}` thao tác trên `{bf['n_images_with_b_full']}` ảnh (TB `{_fmt_num(bf['mean_b_full'], 2)}`/ảnh) = lỗi trên box đang có `B_existing={bf['total_b_existing']}` + vật bỏ sót FN `B_missed (add)={bf['total_b_missed']}`.",
        f"- **`B_full` được tính bởi:** " + (
            "`P4` — bảng T-04 primary ngoài, đã đối chiếu `n_pred` từng ảnh với S1 đang đánh giá"
            if summary.get("b_full_source", {}).get("external_table")
            else "`P5` — tính trực tiếp từ `GT` qua `tools/m31_t04_compare/primary_snapshot.py`"
        ) + ".",
        "",
        "---",
        "",
        "## 2. Kiểm chứng `quality_score` / `effort_proxy` vs `B_full` & Cổng Q11 (Bước 6.3)",
        "",
        f"- **Kết luận cổng Q11 (`Spearman ρ >= 0.50` & `p < 0.01` giữa `effort_proxy` và `B_full`):** **{q11['gate_status']}** (`ρ={_fmt_num(q11.get('rho'))}`, `p={q11.get('p_value')}` → trường hiển thị được phép: **`{q11['display_field']}`**, `effort_level_enabled={q11['effort_level_enabled']}`).",
        f"- **Nguồn `effort_proxy`:** `{meta['n_effort_proxy_assigned_by_frozen_policy']}` ảnh được P5 gán theo chính sách Calib đã khóa (`{meta['effort_policy_id']}`), `{meta['n_effort_proxy_from_s2']}` ảnh lấy trực tiếp từ S2 của P3.",
        "",
        "### 2.1 Tương quan thứ hạng Spearman (tách riêng lỗi box đang có vs FN `add`)",
        "",
        "| Tín hiệu đánh giá | vs `B_full` (tổng) | vs `B_existing` (`delete+relabel+resize+2×both`) | vs `B_missed` (`add` — FN) |",
        "|---|---|---|---|",
        f"| **`quality_score`** *(càng cao càng ít lỗi box)* | {_fmt_stat(corr['quality_score']['B_full'])} | {_fmt_stat(corr['quality_score']['B_existing'])} | {_fmt_stat(corr['quality_score']['B_missed'])} |",
        f"| **`100 - quality_score`** *(chiều tăng công sửa)* | {_fmt_stat(corr['inv_quality_score']['B_full'])} | {_fmt_stat(corr['inv_quality_score']['B_existing'])} | {_fmt_stat(corr['inv_quality_score']['B_missed'])} |",
        f"| **`expected_fp`** *(ảnh có box)* | {_fmt_stat(corr['expected_fp_with_boxes']['B_full'])} | {_fmt_stat(corr['expected_fp_with_boxes']['B_existing'])} | {_fmt_stat(corr['expected_fp_with_boxes']['B_missed'])} |",
        f"| **`expected_fp`** *(gồm ảnh 0-box `status=ok`)* | {_fmt_stat(corr['expected_fp_all_assessed']['B_full'])} | {_fmt_stat(corr['expected_fp_all_assessed']['B_existing'])} | {_fmt_stat(corr['expected_fp_all_assessed']['B_missed'])} |",
        f"| **`effort_proxy`** *(ordinal `0/1/2`)* | {_fmt_stat(corr['effort_proxy_all_assessed']['B_full'])} | {_fmt_stat(corr['effort_proxy_all_assessed']['B_existing'])} | {_fmt_stat(corr['effort_proxy_all_assessed']['B_missed'])} |",
        f"| **Baseline `B0`** *(`100 × mean(conf)`)* | {_fmt_stat(corr['B0_score']['B_full'])} | {_fmt_stat(corr['B0_score']['B_existing'])} | {_fmt_stat(corr['B0_score']['B_missed'])} |",
        f"| **Baseline `B0 sum(1 - conf)`** | {_fmt_stat(corr['B0_sum_1_minus_conf']['B_full'])} | {_fmt_stat(corr['B0_sum_1_minus_conf']['B_existing'])} | {_fmt_stat(corr['B0_sum_1_minus_conf']['B_missed'])} |",
        f"| **Baseline `B1`** *(`health_score` cap)* | {_fmt_stat(corr['B1_score']['B_full'])} | {_fmt_stat(corr['B1_score']['B_existing'])} | {_fmt_stat(corr['B1_score']['B_missed'])} |",
        "",
        "### 2.2 Precision@k (chỉ số công sửa cao $B_{\\text{full}} \\ge P_{85}$ và có lỗi $B_{\\text{full}} > 0$)",
        "",
        "| Phương pháp xếp hạng | $k$ (thực tế) | $B_{\\text{full}} \\ge P_{85}$ | $B_{\\text{full}} > 0$ | TB $B_{\\text{full}}$ trong top-k |",
        "|---|---:|---:|---:|---:|",
    ])

    for rank_label, key in (
        ("PAL (`effort_proxy` + `expected_fp`)", "pal_effort_proxy_and_expected_fp"),
        ("PAL (`expected_fp`)", "pal_expected_fp"),
        ("PAL (`100 - quality_score`)", "pal_inv_quality_score"),
        ("Baseline `B0` (`100 - mean_conf`)", "baseline_B0_inv_mean_conf"),
        ("Baseline `B0` (`sum(1 - conf)`)", "baseline_B0_sum_1_minus_conf"),
        ("Baseline `B1` (`100 - health_cap`)", "baseline_B1_inv_health_cap"),
    ):
        entry = pak[key]
        if entry["n_ranked"] == 0:
            lines.append(f"| {rank_label} | 0 | N/A | N/A | N/A |")
            continue
        for k_str in ("25", "50", "100"):
            km = entry["k_metrics"][k_str]
            note = f"{km['k_effective']} *(N<{k_str})*" if km["truncated"] else f"{km['k_effective']}"
            lines.append(
                f"| {rank_label} | {note} | {km['precision_high_burden']:.3f} | {km['precision_any_edit']:.3f} | {km['mean_b_full']:.2f} |"
            )

    lines.extend([
        "",
        "### 2.3 Nhóm ảnh không có detection (`quality_score = null`)",
        "",
        f"- **Số ảnh không có box dự đoán:** `{zero['n_images']}` ({zero['pct_of_eval']}% tổng tập đánh giá; có `B_full`: `{zero['n_with_b_full']}` ảnh).",
        f"- **`B_full` trung bình nhóm 0-box:** `{_fmt_num(zero['mean_b_full'], 2)}` (trung vị `{_fmt_num(zero['median_b_full'], 2)}`, TB vật bỏ sót `add`: `{_fmt_num(zero['mean_add'], 2)}`, tổng thao tác nhóm 0-box: `{zero['total_b_full']}`).",
        "- **Kết luận bắt buộc:** Ảnh không có detection luôn giữ `decision=[\"review\"]`; không được suy diễn `expected_fp=0` là không cần sửa vì toàn bộ lỗi là FN (`add`).",
        "",
        "---",
        "",
        "## 3. Hiệu chuẩn xác suất `p_tp` (Bước 6.2 — `tp_iou50_same_class_v1`)",
        "",
        "| Tập kiểm tra | Box đã chấm / Tổng | Brier (`p_tp`) | Brier (`conf` thô) | Cải thiện Brier | ECE (`p_tp`) | ECE (`conf`) | Acc@0.5 (`p_tp` vs `conf`) |",
        "|---|---:|---:|---:|---:|---:|---:|---|",
    ])

    for title, cal in (
        ("Toàn bộ `Test` (10 lớp)", cal_all),
        (f"Riêng lớp `{scope['class_name']}` (mọi điều kiện)", cal_cls),
        (f"Ô phạm vi `{scope['label']}`", cal_slc),
    ):
        acc_str = (
            f"{_fmt_num(cal['acc_at_05_p_tp'])} vs {_fmt_num(cal['acc_at_05_conf'])}"
            if cal["status"] == "ok" else "N/A"
        )
        lines.append(
            f"| {title} | {cal['n_boxes_scored']} / {cal['n_boxes_total']} | "
            f"{_fmt_num(cal['brier_p_tp'])} | {_fmt_num(cal['brier_conf'])} | "
            f"{_fmt_num(cal['brier_improvement'])} | {_fmt_num(cal['ece_p_tp'])} | "
            f"{_fmt_num(cal['ece_conf'])} | {acc_str} |"
        )

    if cal_all["status"] == "ok":
        lines.extend([
            "",
            "### 3.1 Bảng hiệu chuẩn 10 nhóm (Toàn bộ tập đánh giá)",
            "",
            "| Khoảng `p_tp` | Số box ($n_k$) | TB `p_tp` | Tỷ lệ TP thực tế | Sai lệch tuyệt đối |",
            "|---|---:|---:|---:|---:|",
        ])
        for b in cal_all["bins"]:
            lines.append(
                f"| `{b['bin_label']}` | {b['count_p_tp']} | {_fmt_num(b['mean_p_tp'])} | "
                f"{_fmt_num(b['empirical_tp_rate'])} | {_fmt_num(b['abs_gap_p_tp'])} |"
            )
    else:
        lines.extend(
            [
                "",
                "**Chưa tính được trên `Test`:** Brier/ECE cần nhãn TP/FP thật của từng box (ghép `xyxy` với `GT Test` cùng lớp, IoU ≥ 0.50). "
                "Khi có `GT Test`, bảng trên được điền tự động; không dùng số của `Calib` thay cho `Test`.",
            ]
        )
    holdout = (inputs.get("calib_holdout") or {}) if inputs else {}
    if holdout.get("brier") is not None:
        lines.extend(
            [
                "",
                f"### 3.2 Tham chiếu chẩn đoán trên `Calib` holdout (P3, **không phải `Test`**)",
                "",
                f"`{holdout.get('n_images')}` ảnh, `{holdout.get('n_boxes')}` box — Brier `p_tp` = `{holdout['brier']:.4f}`, tỷ lệ TP = `{float(holdout.get('tp_rate') or 0):.4f}`; "
                f"`calibration_status = uncalibrated` (xác suất CLC thô, chưa hiệu chỉnh).",
                "",
                "| Lớp | Số box | Brier `p_tp` (Calib) | Tỷ lệ TP (Calib) |",
                "|---|---:|---:|---:|",
            ]
        )
        for cls_name, st in sorted((holdout.get("per_class") or {}).items()):
            lines.append(
                f"| `{cls_name}` | {st.get('n')} | `{float(st.get('brier') or 0):.4f}` | `{float(st.get('tp_rate') or 0):.4f}` |"
            )

    lines.extend(["", "---", "", "## 4. Kết quả Active Learning theo vòng (Bước 5 — kiểu Table 1)", ""])
    al = summary.get("active_learning")
    if al and al.get("aggregated"):
        lines.extend([
            "| Phương pháp | Vòng | Số ảnh nhãn | Seeds | mAP@0.5 Test (%) | AP@0.5 ô phạm vi (%) | % ảnh lớp hiếm | TG chọn (s) | TG train (phút) |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ])
        for r in al["aggregated"]:
            m_str = _fmt_pct_pair(r["map50_mean"], r["map50_std"])
            s_str = _fmt_pct_pair(r["slice_ap50_mean"], r["slice_ap50_std"])
            rare_str = f"{r['rare_class_pct_mean']:.2f}%" if r["rare_class_pct_mean"] is not None else "N/A"
            sec_str = f"{r['select_seconds_mean']:.2f}" if r["select_seconds_mean"] is not None else "N/A"
            trn_str = f"{r['train_time_min_mean']:.2f}" if r.get("train_time_min_mean") is not None else "N/A"
            lines.append(
                f"| `{r['method']}` | {r['round_id']} | {r['n_labeled'] or 'N/A'} | {r['n_seeds']} | "
                f"{m_str} | {s_str} | {rare_str} | {sec_str} | {trn_str} |"
            )
        if all(r["map50_mean"] is None for r in al["aggregated"]):
            lines.extend(
                [
                    "",
                    "*`mAP@0.5 Test` còn để trống: prediction trên `Test` của 5 checkpoint `Random` đã được P5 kiểm chứng "
                    "(xem `p1_handoff_audit.md`), nhưng mAP chỉ tính được khi có `GT Test`.*",
                ]
            )
        elif any(r["map50_mean"] is None for r in al["aggregated"]):
            lines.extend(
                [
                    "",
                    "*Dòng có `mAP@0.5 Test` trống (các dòng `pal`) là vòng **đã train xong checkpoint** (P2 bàn giao đủ `last.pt` vòng 2–4, hash xác minh theo `checkpoint_manifest.json`; vòng 5 từ bàn giao P3 round5) "
                    "nhưng **chưa chấm trên Test** — chờ S1 Test của các vòng PAL. Cột `% ảnh lớp hiếm` đo bằng đếm theo ẢNH có ≥1 lớp hiếm trong GT pool (sửa lỗi đếm trùng per-class của bản cũ); "
                    "cột `calib mAP@0.5` là số P2 ghi trên Calib (không phải Test) — paper PAL: lớp hiếm được ưu tiên ngân sách `b_c` lớn hơn.*",
                ]
            )
        else:
            lines.extend(
                [
                    "",
                    "*Toàn bộ dòng đã có `mAP@0.5 Test` — cache AP `conf=0.001` do P1 cung cấp, chấm theo quy ước đã khóa trong `ap_test_prereg_addendum.md` (bản sao `ap_per_class` Ultralytics 8.4, kiểm chứng khớp thư viện); "
                    "PAL vòng 1 dùng chung checkpoint khởi tạo nên trùng dòng `initial_shared` (hai lần inference độc lập cùng số liệu). "
                    "Cột `% ảnh lớp hiếm` đếm theo ẢNH có ≥1 lớp hiếm trong GT pool; cột `calib mAP@0.5` là số P2 ghi trên Calib (tham chiếu, không phải Test).*",
                ]
            )
    else:
        lines.append("*Chưa có dữ liệu bảng mAP Active Learning từ P2 (`--al-metrics` chưa được cung cấp).*")

    lines.extend(["", "---", "", "## 5. Kiểm tra bổ sung: Tiêm lỗi bản nhỏ (Bước 6.4)", ""])
    fi = summary.get("fault_injection")
    if fi and fi.get("by_fault"):
        rich = any("recall_autoqc" in row for row in fi["by_fault"])

        def _pct(value: Any) -> str:
            return "N/A" if value is None else f"{100.0 * float(value):.1f}%"

        if rich:
            lines.extend([
                "| Loại lỗi tiêm | Box tiêm | Ảnh bị tiêm | Recall ảnh — M31 gộp (ngưỡng Calib) | Recall ảnh — AutoQC (Δ) | Recall ảnh — PAL (ngưỡng Calib) | Recall box — M31 gộp | Báo nhầm ảnh sạch (M31 gộp) |",
                "|---|---:|---:|---:|---:|---:|---:|---:|",
            ])
            for row in fi["by_fault"]:
                lines.append(
                    f"| `{row.get('fault_type', row.get('type', 'unknown'))}` | {row.get('count', 'N/A')} | "
                    f"{row.get('n_injected_images', 'N/A')} | {_pct(row.get('recall'))} | {_pct(row.get('recall_autoqc'))} | "
                    f"{_pct(row.get('recall_pal'))} | {_pct(row.get('box_recall_combined'))} | {_pct(row.get('false_alarm_clean'))} |"
                )
            est = (fi.get("estimator") or {}).get("estimator_id")
            if est:
                lines.append(f"\n- **Model chấm điểm:** `{est}` · **Tập:** `{fi.get('split')}` (`{fi.get('n_test_images')}` ảnh) · ngưỡng bắt lỗi khóa trên `Calib`, không tinh chỉnh trên `Test`.")
        else:
            lines.extend([
                "| Loại lỗi tiêm | Số mẫu | Recall bắt lỗi (M31) | Ghi chú |",
                "|---|---:|---:|---|",
            ])
            for row in fi["by_fault"]:
                lines.append(
                    f"| `{row.get('fault_type', row.get('type', 'unknown'))}` | "
                    f"{row.get('count', row.get('n', 'N/A'))} | "
                    f"{row.get('recall', row.get('m31_recall', 'N/A'))} | "
                    f"{row.get('note', '')} |"
                )
            if fi.get("false_alarm_clean") is not None:
                lines.append(f"\n- **Tỷ lệ báo nhầm trên bản sạch (false alarm):** `{fi['false_alarm_clean']}`")
    else:
        lines.append("*Chưa có kết quả chạy tiêm lỗi từ P4 (`--fault-injection` chưa được cung cấp).*")

    lines.extend([
        "",
        "---",
        "",
        "## 6. Giới hạn & tách bạch phương pháp",
        "",
        "1. **`quality_score` và `expected_fp` chỉ quan sát các box model đã dự đoán:** Mọi vật thể bị bỏ sót hoàn toàn (FN / `add`) không làm giảm `quality_score` trực tiếp và nằm ngoài phạm vi kiểm tra của điểm box hiện có.",
        "2. **Tách bạch PAL gốc vs biến thể CVAT (Mục 2.9):** Kết quả thí nghiệm Active Learning dùng PAL gốc (`RCSP` trong batch ứng viên `2×b_c`); điểm `novelty` trong CVAT là `1 - max cos` so với toàn bộ ảnh đã gán nhãn.",
        "3. **Ngưỡng khóa trước:** Mọi tham số phân tầng chỉ fit trên `Calib`; báo cáo này không chỉnh sửa bất kỳ ngưỡng nào sau khi quan sát `Test`.",
    ])
    extra_items: List[str] = []
    if inputs and summary.get("b_full_source", {}).get("external_table"):
        recheck = summary.get("b_full_source", {}).get("recheck_against_gt") or {}
        if recheck.get("performed"):
            extra_items.append(
                f"4. **`B_full` do P4 tính (bảng ngoài) và đã được P5 đối chiếu độc lập:** P5 tính lại `B_full` từ `GT Test` bằng cùng matcher T-04 primary "
                f"(`0.50/0.75`) cho `{recheck['n_images']}` ảnh — **khớp `{recheck['match_pct']}%`** (`{recheck['n_images'] - recheck['n_mismatch']}/{recheck['n_images']}`)."
                if recheck.get("n_mismatch") == 0
                else f"4. **`B_full` do P4 tính (bảng ngoài); P5 đối chiếu lại từ `GT Test` phát hiện `{recheck['n_mismatch']}/{recheck['n_images']}` ảnh lệch** "
                f"(ví dụ: `{recheck['mismatch_examples'][:3]}`) — cần P4 xác nhận trước khi dùng bảng này."
            )
        else:
            extra_items.append(
                "4. **`B_full` trong báo cáo này do P4 tính (bảng ngoài), P5 không tái lập từ `GT Test`:** "
                "P5 đã kiểm tra toàn vẹn SHA-256 của bảng, chính sách matcher T-04 primary (`0.50/0.75`), cùng checkpoint với S1 "
                "và khớp `n_pred` từng ảnh; việc đối chiếu `B_full` tính lại từ `GT` sẽ được thêm khi P5 nhận `GT Test`."
            )
    if inputs and meta["n_images_with_gt"] == 0:
        extra_items.append(
            "5. **Phép đo cần `GT Test` chưa có trong báo cáo này** (Brier/ECE, mAP@0.5, Fig. 2): "
            "chúng không được thay bằng số của `Calib`; Mục 3.2 chỉ là tham chiếu chẩn đoán."
        )
    if inputs and cal_all["status"] == "ok":
        extra_items.append(
            f"{3 + len(extra_items) + 1}. **`p_tp` đang ở trạng thái `uncalibrated`:** Brier/ECE đo trên xác suất CLC thô (không qua hiệu chỉnh); "
            "chưa có `calibration_id` nào được khóa."
        )
    lines.extend(extra_items)
    lines.append("")
    return "\n".join(lines)


def _figure_data_path(figure_data: Mapping[str, Any], key: str) -> Optional[Path]:
    """Path of a written figure-data file, or None when it has no records (e.g. Fig. 2 without GT)."""
    entry = figure_data.get(key) or {}
    return Path(entry["path"]) if entry.get("n_records") else None


def _p4_source_label(p4_inputs: Dict[str, Any]) -> str:
    ref = str(p4_inputs["source"]["ref"])
    commit = p4_inputs["source"].get("commit")
    return f"`{ref}@{commit[:7]}`" if commit else f"`{ref}`"


def evaluate_round_from_handoffs(
    *,
    p1_audit: Dict[str, Any],
    round_id: int,
    p3_audit: Optional[Dict[str, Any]] = None,
    p4_inputs: Optional[Dict[str, Any]] = None,
    gt_dir: Optional[Path] = None,
    metadata_path: Optional[Path] = None,
    al_metrics_path: Optional[Path] = None,
    effort_policy_path: Optional[Path] = None,
    prereg_path: Optional[Path] = DEFAULT_PREREG,
    out_md: Optional[Path] = DEFAULT_OUT_MD,
    json_out: Optional[Path] = None,
    fig_data_out_dir: Optional[Path] = None,
    calib_s1_path: Optional[Path] = None,
    calib_gt_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """One-command Test evaluation of a single round from the already verified P1/P3/P4 handoffs.

    S1 comes from P1's package, S2 from P3's package (only when P3 scored the same checkpoint),
    the external T-04 B_full table / scope / fault injection / leakage report from P4, and GT
    Test plus image attributes only when the user supplies them. ``calib_s1_path`` (+ optional
    ``calib_gt_dir``) additionally runs Step 0.7: refit T-13 ``linear_cpu`` and the ``B0``/``B1``
    readouts on the new Calib split, then score the locked Test once.
    """
    p1_round = next((r for r in p1_audit["rounds"] if r["round_id"] == round_id), None)
    if p1_round is None:
        raise ValueError(f"P1 package {p1_audit['package']} has no round {round_id}")
    s2_test_rows = None
    if p3_audit is not None and p3_audit["source_round_id"] == round_id:
        s2_test_rows = p3_audit["s2_rows_by_split"]["test"]
    if s2_test_rows is None:
        published = p3_audit["source_round_id"] if p3_audit is not None else None
        raise ValueError(
            f"Round {round_id}: P3 published S2 for round {published} only, so p_tp cannot be attached to this S1 "
            "(only the P1 audit / mAP path is available for this round)"
        )

    inputs: Dict[str, Any] = {
        "s1": {
            "source": f"`{p1_audit['package']}`",
            "member": p1_round["s1"]["member"],
            "sha256": p1_round["s1"]["sha256"],
            "status": "verified",
            "n_images": p1_round["s1"]["images"],
        },
        "s2": {
            "source": f"`{p3_audit['package']}`",
            "member": "…/assessments.jsonl",
            "sha256": p3_audit["member_sha256"].get("assessments.jsonl"),
            "status": "verified",
            "n_images": len(s2_test_rows),
        },
        "b_full": {"status": "MISSING", "source": "—"},
        "scope": {"status": "MISSING", "source": "—"},
        "fault_injection": {"status": "MISSING", "source": "—"},
        "gt_test": {"status": "available" if gt_dir is not None else "MISSING", "source": str(gt_dir) if gt_dir else "—"},
        "metadata": {"status": "available" if metadata_path is not None else "MISSING", "source": str(metadata_path) if metadata_path else "—"},
        "effort_policy": {"status": "MISSING", "source": "—"},
        "calib_holdout": (p3_audit or {}).get("calibration_holdout") or {},
    }
    if p4_inputs is not None:
        blobs = p4_inputs["blobs"]
        source = _p4_source_label(p4_inputs)
        scope_doc = p4_inputs["scope"]
        inputs["b_full"] = {
            "source": source,
            "member": blobs["edit_cost"]["rel_path"],
            "sha256": blobs["edit_cost"]["sha256"],
            "status": "verified",
            "n_images": len(p4_inputs["b_full_rows"]),
        }
        inputs["scope"] = {
            "source": source,
            "member": blobs["scope"]["rel_path"],
            "sha256": blobs["scope"]["sha256"],
            "status": "kept_q13_default" if scope_doc.get("kept_q13_default", True) else "changed",
        }
        if p4_inputs.get("fault_injection") is not None:
            inputs["fault_injection"] = {
                "source": source,
                "member": blobs["fault_injection"]["rel_path"],
                "sha256": blobs["fault_injection"]["sha256"],
                "status": "verified",
            }
    if effort_policy_path is not None:
        inputs["effort_policy"] = {
            **json.loads(Path(effort_policy_path).read_text(encoding="utf-8")),
            "source": f"`{Path(effort_policy_path).name}`",
            "status": "frozen_on_calib",
        }
    external_meta = load_metadata_map(metadata_path)
    inputs["metadata"]["n_images"] = sum(1 for row in p1_round["s1"]["rows"] if external_meta.get(str(row["image_id"])))
    if inputs["metadata"]["n_images"] == 0:
        inputs["metadata"]["status"] = "MISSING"
    if calib_s1_path is not None:
        inputs["calib_s1"] = {
            "source": f"`{Path(calib_s1_path).name}`",
            "sha256": hashlib.sha256(Path(calib_s1_path).read_bytes()).hexdigest(),
            "status": "verified",
        }
        inputs["step07"] = {
            "source": "reports/m31_v223/before_after.md",
            "status": "available",
        }
    else:
        inputs["calib_s1"] = {"status": "MISSING", "source": "—"}

    return evaluate_bundle(
        s1_rows={str(r["image_id"]): r for r in p1_round["s1"]["rows"]},
        s2_rows={str(r["image_id"]): r for r in s2_test_rows},
        s3_rows=p1_audit["s3_all"],
        s3_sha256=p1_audit["chain"]["split_manifest_sha256"],
        gt_dir=gt_dir,
        metadata_path=metadata_path,
        b_full_path=p4_inputs["b_full_rows"] if p4_inputs is not None else None,
        scope_path=p4_inputs["scope"] if p4_inputs is not None else None,
        al_metrics_path=al_metrics_path,
        fault_injection_path=p4_inputs["fault_injection"] if p4_inputs is not None else None,
        test_lock_doc=p1_audit["lock_doc"],
        leakage_doc=p4_inputs["leakage"] if p4_inputs is not None else None,
        prereg_path=prereg_path,
        splits=("test",),
        effort_policy_path=effort_policy_path,
        inference_config=p1_audit["config"].get("s1_pal_eval") or {},
        inputs_provenance=inputs,
        fig_data_out_dir=fig_data_out_dir,
        calib_s1_path=calib_s1_path,
        calib_gt_dir=calib_gt_dir,
        out_md=out_md,
        json_out=json_out,
    )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, help="Bundle directory containing contract_manifest.json")
    parser.add_argument("--s1", type=Path, help="Standalone S1 predictions.jsonl")
    parser.add_argument("--s2", type=Path, help="Standalone S2 assessments.jsonl")
    parser.add_argument("--s3", type=Path, help="Standalone S3 split_manifest.jsonl")
    parser.add_argument("--data-root", type=Path, help="Root directory for relative image/GT paths in S3")
    parser.add_argument("--gt-dir", type=Path, help="Directory with <image_id>.json GT files")
    parser.add_argument("--b-full", type=Path, help="External B_full table (CSV/JSON/JSONL) from edit_cost_v223.py")
    parser.add_argument("--scope", type=Path, help="Path to m31/scope_v2.23.json")
    parser.add_argument("--metadata", type=Path, help="Optional image attributes JSON/JSONL (weather/scene/timeofday)")
    parser.add_argument("--al-metrics", type=Path, help="AL round-by-round mAP@0.5 CSV/JSON from P2")
    parser.add_argument(
        "--p2-handoff",
        type=Path,
        action="append",
        help="P2 AL handoff ZIP or directory (repeatable for Random/Entropy/PAL)",
    )
    parser.add_argument(
        "--p2-out-dir",
        type=Path,
        help="Output directory for al_round_metrics.csv, al_selected_ids_by_round.json, and p2_handoff_audit.md",
    )
    parser.add_argument("--pool-gt-dir", type=Path, help="Optional pool GT dir for rare_class_selected_pct")
    parser.add_argument(
        "--p3-handoff",
        type=Path,
        help="P3 PAL handoff ZIP or directory (assessments.jsonl, clc_params.json, pal_report.json, selection.json)",
    )
    parser.add_argument(
        "--p3-out-dir",
        type=Path,
        help="Output directory for calib_effort_policy_v1.json, clc_params_r*.json, and p3_handoff_audit.md",
    )
    parser.add_argument(
        "--effort-policy",
        type=Path,
        help="Frozen Calib effort_policy JSON (calib_effort_policy_v1.json) to assign effort_proxy when S2 has null",
    )
    parser.add_argument(
        "--p1-handoff",
        type=Path,
        help="P1 Test inference package (ZIP or directory) with test_inference_config.json, test.lock.json, s1_pal_eval/, ap_test_eval/",
    )
    parser.add_argument("--p1-method", default="random", help="AL branch of the P1 package used for the checkpoint chain (default: random)")
    parser.add_argument("--p1-out-dir", type=Path, help="Output directory for p1_handoff_audit.md and the updated al_round_metrics.csv")
    parser.add_argument("--p4-ref", help="Git ref publishing P4 inputs (scope, edit_cost_test, fault injection, leakage); default origin/v223/data")
    parser.add_argument("--p4-dir", type=Path, help="Local P4 handoff directory with the repo layout, instead of --p4-ref")
    parser.add_argument(
        "--eval-round",
        type=int,
        help="Evaluate this round on Test in one command from --p1-handoff (+ --p3-handoff of the same round, + P4 inputs)",
    )
    parser.add_argument("--plots-dir", type=Path, help="With --eval-round: also render every available PNG into this directory")
    parser.add_argument("--fault-injection", type=Path, help="Step 6.4 fault-injection summary JSON/CSV")
    parser.add_argument("--test-lock", type=Path, help="Path to data/v223/test.lock.json")
    parser.add_argument("--leakage-report", type=Path, help="Path to reports/m31_v223/leakage.json")
    parser.add_argument("--prereg", type=Path, default=DEFAULT_PREREG, help="Pre-registration markdown path")
    parser.add_argument("--split", default="test", help="Comma-separated split(s) to evaluate or 'all' (default: test)")
    parser.add_argument("--allow-partial-split", action="store_true", help="Evaluate only overlapping IDs in S1/S2/S3")
    parser.add_argument("--calib-s1", type=Path, help="Optional Calib S1 predictions.jsonl for Step 0.7 T-13 re-eval")
    parser.add_argument("--calib-gt-dir", type=Path, help="Optional Calib GT directory for Step 0.7")
    parser.add_argument("--before-after-out", type=Path, help="Output path for Step 0.7 before_after.md")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_MD, help="Output path for results.md")
    parser.add_argument("--json-out", type=Path, help="Optional output path for structured JSON summary")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_arg_parser().parse_args(argv)
    p2_audit: Optional[Dict[str, Any]] = None
    p3_audit: Optional[Dict[str, Any]] = None
    p1_audit: Optional[Dict[str, Any]] = None
    reports_dir = REPO_ROOT / "reports" / "m31_v223"
    p2_out_dir = args.p2_out_dir or reports_dir
    p3_out_dir = args.p3_out_dir or reports_dir
    p1_out_dir = args.p1_out_dir or reports_dir
    al_metrics_path = args.al_metrics
    effort_policy_path = args.effort_policy
    if args.p2_handoff:
        p2_audit = verify_and_ingest_p2_handoff(
            args.p2_handoff,
            pool_gt_dir=args.pool_gt_dir,
            out_dir=p2_out_dir,
        )
        if al_metrics_path is None:
            al_metrics_path = p2_out_dir / "al_round_metrics.csv"

    if args.p3_handoff is not None:
        p3_audit = verify_and_ingest_p3_handoff(
            args.p3_handoff,
            s3_path=args.s3,
            out_dir=p3_out_dir,
            pool_gt_dir=args.pool_gt_dir,
        )
        if al_metrics_path is None:
            al_metrics_path = p3_out_dir / "al_round_metrics.csv"
        # The PAL next-round acquisition (class-budget selection) belongs in the AL metrics
        # table even though that round's model is not trained yet: upsert its rare-class row.
        if p3_audit.get("rare_class_selected_pct") is not None and al_metrics_path is not None:
            merge_p3_selection_row(al_metrics_path, p3_audit)
        # PAL rounds with *trained* checkpoints (P2 handoff metadata) keep the table durable
        # across re-ingestion: rounds 2-5 carry checkpoint hashes, per-image rare share and
        # P2's recorded Calib mAP; Test columns stay empty until the locked Test eval runs.
        pal_meta_path = REPO_ROOT / "reports" / "m31_v223" / "pal_round_checkpoints.json"
        if pal_meta_path.is_file() and al_metrics_path is not None:
            merge_pal_checkpoint_rows(al_metrics_path, pal_meta_path)
        if effort_policy_path is None:
            effort_policy_path = p3_out_dir / "calib_effort_policy_v1.json"

    # P4's published inputs feed the one-command round evaluation, the scope cell of mAP and the P3 audit status.
    p4_inputs: Optional[Dict[str, Any]] = None
    explicit_p4 = bool(args.p4_ref or args.p4_dir)
    if explicit_p4 or args.eval_round is not None or p3_audit is not None:
        try:
            p4_inputs = load_p4_published_inputs(
                round_id=(
                    args.eval_round
                    if args.eval_round is not None
                    else (p3_audit["source_round_id"] if p3_audit is not None else 1)
                ),
                ref=args.p4_ref or P4_DATA_REF,
                local_dir=args.p4_dir,
                s3_sha=p3_audit["split_manifest_sha256"] if p3_audit is not None else None,
            )
        except ContractError as exc:
            if explicit_p4:
                raise
            if args.eval_round is not None:
                print(f"WARNING: P4 inputs unavailable ({exc}); evaluating without external B_full / scope / fault injection.")

    if args.p1_handoff is not None:
        if al_metrics_path is None and (p1_out_dir / "al_round_metrics.csv").is_file():
            al_metrics_path = p1_out_dir / "al_round_metrics.csv"
        scope_doc = p4_inputs["scope"] if p4_inputs is not None else args.scope
        metadata_map = load_metadata_map(args.metadata)
        gt_store = GtStore(args.gt_dir) if args.gt_dir is not None else None
        try:
            p1_audit = verify_and_ingest_p1_handoff(
                args.p1_handoff,
                method=args.p1_method,
                s3_path=args.s3,
                s2_rows=p3_audit["s2_rows_by_split"]["test"] if p3_audit is not None else None,
                s2_round_id=p3_audit["source_round_id"] if p3_audit is not None else None,
                al_metrics_path=al_metrics_path,
                gt_store=gt_store,
                metadata_map=metadata_map,
                scope_cfg=load_scope_config(scope_doc) if metadata_map else None,
                out_dir=p1_out_dir,
            )
        finally:
            if gt_store is not None:
                gt_store.close()

        # Refresh the P3 audit with what has actually arrived from P1/P4 for the Test evaluation.
        if p3_audit is not None:
            s1_label, b_full_label = P3_DOWNSTREAM_INPUTS[0][0], P3_DOWNSTREAM_INPUTS[1][0]
            join = p1_audit["s2_join"]
            status: Dict[str, str] = {}
            if join["checked"]:
                status[s1_label] = (
                    f"ĐÃ NHẬN (`{p1_audit['package']}`) — khớp `box_id` **{join['images_matched']}/{join['images_compared']}** ảnh `Test` "
                    f"của vòng {join['round_id']}; chi tiết `p1_handoff_audit.md`"
                )
            if p4_inputs is not None:
                status[b_full_label] = (
                    f"`B_full` Test vòng {p4_inputs['round_id']} ĐÃ NHẬN từ {_p4_source_label(p4_inputs)} "
                    f"({len(p4_inputs['b_full_rows'])} ảnh, bảng T-04 primary của P4); `GT Test`: "
                    + ("CÓ" if args.gt_dir is not None else "**chưa có** → Brier/mAP trên `Test` chưa tính")
                )
            (p3_out_dir / "p3_handoff_audit.md").write_text(
                render_p3_handoff_audit_md(p3_audit, status) + "\n", encoding="utf-8", newline="\n"
            )

    if args.eval_round is not None:
        if p1_audit is None:
            raise ValueError("--eval-round requires --p1-handoff")
        summary = evaluate_round_from_handoffs(
            p1_audit=p1_audit,
            round_id=args.eval_round,
            p3_audit=p3_audit,
            p4_inputs=p4_inputs,
            gt_dir=args.gt_dir,
            metadata_path=args.metadata,
            al_metrics_path=al_metrics_path,
            effort_policy_path=effort_policy_path,
            prereg_path=args.prereg,
            out_md=args.out,
            json_out=args.json_out,
            fig_data_out_dir=(args.json_out or args.out).parent,
            calib_s1_path=args.calib_s1,
            calib_gt_dir=args.calib_gt_dir,
        )
        if args.plots_dir is not None:
            from tools import plot_v223

            figure_data = summary.get("figure_data") or {}
            plot_manifest = plot_v223.generate_plots(
                eval_summary=summary,
                al_metrics_path=al_metrics_path,
                fig2_data_path=_figure_data_path(figure_data, "fig2"),
                fig3_data_path=_figure_data_path(figure_data, "fig3"),
                clc_params=p3_audit["clc_bundle"] if p3_audit is not None else None,
                out_dir=args.plots_dir,
            )
            print(json.dumps({"plots": plot_manifest}, ensure_ascii=False))
        print(
            json.dumps(
                {
                    "status": "ok",
                    "mode": "round_evaluation",
                    "round_id": args.eval_round,
                    "n_images": summary["run_metadata"]["n_images_evaluated"],
                    "q11_gate": summary["gates"]["q11_all_assessed"]["gate_status"],
                    "q11_rho": summary["gates"]["q11_all_assessed"].get("rho"),
                    "brier_p_tp": summary["calibration"]["all"]["brier_p_tp"],
                    "total_b_full": summary["b_full_totals"]["total_b_full"],
                    "step07_linear_cpu_spearman": (
                        (summary.get("step07_before_after") or {}).get("linear_cpu_spearman")
                        if summary.get("step07_before_after")
                        else None
                    ),
                    "out_md": str(args.out),
                },
                ensure_ascii=False,
            )
        )
        return 0

    # Allow handoff-only audit mode when no S1/S2/bundle is provided yet
    if args.bundle is None and args.s1 is None and args.s2 is None and args.s3 is None:
        if p2_audit is None and p3_audit is None and p1_audit is None:
            raise ValueError("Provide --bundle, or --s1/--s2/--s3, or --p1-handoff, or --p2-handoff, or --p3-handoff")
        modes = [m for m, a in (("p2", p2_audit), ("p3", p3_audit), ("p1", p1_audit)) if a is not None]
        payload: Dict[str, Any] = {"status": "ok", "mode": "_".join(modes) + "_handoff_audit_only"}
        if p2_audit is not None:
            payload.update(
                {
                    "packages": len(p2_audit["packages"]),
                    "rounds_verified": len(p2_audit["al_round_metrics_rows"]),
                    "p2_out_dir": str(p2_out_dir),
                }
            )
        if p3_audit is not None:
            payload.update(
                {
                    "p3_rows_verified": p3_audit["n_s2_rows"],
                    "p3_effort_policy_id": p3_audit["calib_effort_policy"]["effort_policy_id"],
                    "p3_source_round_id": p3_audit["calib_effort_policy"]["source_round_id"],
                    "p3_n_selected": p3_audit["n_selected"],
                    "p3_out_dir": str(p3_out_dir),
                }
            )
        if p1_audit is not None:
            payload.update(
                {
                    "p1_rounds_verified": len(p1_audit["rounds"]),
                    "p1_test_images": p1_audit["n_test_images"],
                    "p1_s2_box_id_join": (
                        f"{p1_audit['s2_join']['images_matched']}/{p1_audit['s2_join']['images_compared']}"
                        if p1_audit["s2_join"]["checked"]
                        else "not_checked"
                    ),
                    "p1_map_status": p1_audit["map_status"],
                    "p1_out_dir": str(p1_out_dir),
                }
            )
        print(json.dumps(payload, ensure_ascii=False))
        return 0

    splits = [s.strip() for s in str(args.split).split(",") if s.strip()]
    summary = evaluate_bundle(
        bundle_dir=args.bundle,
        s1_path=args.s1,
        s2_path=args.s2,
        s3_path=args.s3,
        data_root=args.data_root,
        gt_dir=args.gt_dir,
        b_full_path=args.b_full,
        scope_path=args.scope,
        metadata_path=args.metadata,
        al_metrics_path=al_metrics_path,
        fault_injection_path=args.fault_injection,
        test_lock_path=args.test_lock,
        leakage_path=args.leakage_report,
        prereg_path=args.prereg,
        splits=splits,
        allow_partial_split=args.allow_partial_split,
        calib_s1_path=args.calib_s1,
        calib_gt_dir=args.calib_gt_dir,
        effort_policy_path=effort_policy_path,
        before_after_out=args.before_after_out,
        out_md=args.out,
        json_out=args.json_out,
    )
    print(
        json.dumps(
            {
                "status": "ok",
                "n_images": summary["run_metadata"]["n_images_evaluated"],
                "q11_gate": summary["gates"]["q11_all_assessed"]["gate_status"],
                "brier_p_tp": summary["calibration"]["all"]["brier_p_tp"],
                "out_md": str(args.out),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
