"""Publication-ready matplotlib plots for PAL v2.23 evaluation and demo slides (P5)."""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.eval_v223 import (  # noqa: E402
    fraction_to_percent,
    load_al_metrics,
    match_clc_tp_fp,
    safe_spearman,
)
from tools.validate_pal_contract import load_json, load_rows  # noqa: E402

DEFAULT_OUT_DIR = REPO_ROOT / "reports" / "m31_v223" / "plots"


def _pca_2d_numpy(matrix: np.ndarray) -> np.ndarray:
    """Project (N, D) feature matrix to 2D deterministically via SVD."""
    if len(matrix) == 0:
        return np.zeros((0, 2), dtype=np.float64)
    if matrix.shape[1] == 2:
        return matrix.astype(np.float64)
    if matrix.shape[1] == 1:
        return np.column_stack([matrix[:, 0], np.zeros(len(matrix))])
    centered = matrix - np.mean(matrix, axis=0, keepdims=True)
    _, _, vt = np.linalg.svd(centered, full_matrices=False)
    comps = vt[:2] if vt.shape[0] >= 2 else np.vstack([vt, np.zeros((2 - vt.shape[0], vt.shape[1]))])
    return centered @ comps.T


def plot_calibration_curve(eval_summary: Dict[str, Any], out_path: Path) -> bool:
    """Render 10-bin reliability diagram comparing PAL p_tp vs raw detector conf."""
    cal_root = eval_summary.get("calibration", {})
    cal_all = cal_root.get("all", {})
    if cal_all.get("status") != "ok":
        return False

    cal_slice = cal_root.get("target_slice", {})
    cal_cls = cal_root.get("target_class_all", {})
    scope_label = eval_summary.get("scope", {}).get("label", "pedestrian × night")
    cls_name = eval_summary.get("scope", {}).get("class_name", "pedestrian")

    panels: List[Tuple[str, Dict[str, Any]]] = [("All Test (10 BDD10 classes)", cal_all)]
    if cal_slice.get("status") == "ok":
        panels.append((f"Target Slice: {scope_label}", cal_slice))
    elif cal_cls.get("status") == "ok":
        panels.append((f"Target Class: {cls_name} (all conditions)", cal_cls))

    fig, axes = plt.subplots(1, len(panels), figsize=(6.2 * len(panels), 5.2), dpi=160)
    if len(panels) == 1:
        axes = [axes]

    for ax, (title, cal) in zip(axes, panels):
        bins = cal.get("bins", [])
        px = [b["mean_p_tp"] for b in bins if b["mean_p_tp"] is not None and b["empirical_tp_rate"] is not None]
        py = [b["empirical_tp_rate"] for b in bins if b["mean_p_tp"] is not None and b["empirical_tp_rate"] is not None]
        cx = [b["mean_conf"] for b in bins if b["mean_conf"] is not None and b["empirical_tp_rate_conf"] is not None]
        cy = [b["empirical_tp_rate_conf"] for b in bins if b["mean_conf"] is not None and b["empirical_tp_rate_conf"] is not None]

        ax.plot([0, 1], [0, 1], linestyle=":", color="#555555", linewidth=1.3, label="Ideal Calibration (y = x)")
        if px:
            ax.plot(
                px,
                py,
                marker="o",
                linewidth=2.2,
                color="#1f77b4",
                label=f"PAL CLC p_tp (Brier={cal['brier_p_tp']:.4f}, ECE={cal['ece_p_tp']:.4f})",
            )
            for b in bins:
                if b["mean_p_tp"] is not None and b["empirical_tp_rate"] is not None and b["count_p_tp"] > 0:
                    ax.annotate(
                        f"n={b['count_p_tp']}",
                        (b["mean_p_tp"], b["empirical_tp_rate"]),
                        textcoords="offset points",
                        xytext=(0, 6),
                        ha="center",
                        fontsize=7,
                        color="#1f4e79",
                    )
        if cx:
            ax.plot(
                cx,
                cy,
                marker="s",
                linestyle="--",
                linewidth=1.8,
                color="#d95f02",
                label=f"Raw conf (Brier={cal['brier_conf']:.4f}, ECE={cal['ece_conf']:.4f})",
            )

        ax.set_xlim(-0.02, 1.02)
        ax.set_ylim(-0.02, 1.05)
        ax.set_xlabel("Mean Predicted Probability")
        ax.set_ylabel("Empirical TP Rate (IoU >= 0.50, same class)")
        ax.set_title(f"{title}\n(scored boxes = {cal['n_boxes_scored']}, TP rate = {cal['tp_rate']:.3f})")
        ax.grid(True, linestyle="--", alpha=0.35)
        ax.legend(loc="upper left", fontsize=8.5, frameon=True)

    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)
    return True


def plot_al_map_curve(al_summary: Dict[str, Any], scope_label: str, out_path: Path) -> bool:
    """Render Active Learning mAP@0.5 curve across rounds (Random vs Entropy vs PAL)."""
    rows = al_summary.get("aggregated") or []
    if not rows or not any(r.get("map50_mean") is not None for r in rows):
        return False

    has_slice = any(r.get("slice_ap50_mean") is not None for r in rows)
    n_panels = 2 if has_slice else 1
    fig, axes = plt.subplots(1, n_panels, figsize=(6.2 * n_panels, 4.8), dpi=160)
    if n_panels == 1:
        axes = [axes]

    palette = {
        "random": ("#7f7f7f", "o", "--", "Random"),
        "entropy": ("#d95f02", "s", "-.", "Entropy"),
        "pal": ("#1b9e77", "^", "-", "PAL"),
        "lius_only": ("#7570b3", "d", ":", "LIUS_only"),
        "ppal": ("#e7298a", "v", "-.", "PPAL"),
        "initial_shared": ("#1f77b4", "*", "-", "Initial (r1)"),
    }

    methods = sorted(
        {r["method"] for r in rows},
        key=lambda m: (
            {"initial_shared": 0, "random": 1, "entropy": 2, "lius_only": 3, "ppal": 4, "pal": 5}.get(
                m.lower(), 99
            ),
            m,
        ),
    )

    shared_r1 = [r for r in rows if r["method"].lower() == "initial_shared" and r["round_id"] == 1]
    branch_methods = [m for m in methods if m.lower() != "initial_shared"] or methods

    def _draw_panel(ax: Any, mean_key: str, std_key: str, ylabel: str, title: str) -> None:
        for method in branch_methods:
            mrows = sorted([r for r in rows if r["method"] == method and r.get(mean_key) is not None], key=lambda x: x["round_id"])
            if shared_r1 and not any(r["round_id"] == 1 for r in mrows):
                r1_valid = [r for r in shared_r1 if r.get(mean_key) is not None]
                mrows = sorted(r1_valid + mrows, key=lambda x: x["round_id"])
            if not mrows:
                continue
            xs = [r["n_labeled"] if r.get("n_labeled") is not None else r["round_id"] for r in mrows]
            # mAP/AP are stored as fractions (<= 1) in al_round_metrics.csv and drawn in percent.
            ys = np.array([float(fraction_to_percent(r[mean_key])) for r in mrows], dtype=np.float64)
            stds = np.array([float(fraction_to_percent(r.get(std_key)) or 0.0) for r in mrows], dtype=np.float64)
            color, marker, ls, display_lbl = palette.get(method.lower(), ("#333333", "o", "-", method))
            ax.plot(xs, ys, label=display_lbl, color=color, marker=marker, linestyle=ls, linewidth=2.2, markersize=6.5)
            if np.any(stds > 0):
                ax.fill_between(xs, ys - stds, ys + stds, color=color, alpha=0.16)
        xlabel = "Labeled Images" if any(r.get("n_labeled") is not None for r in rows) else "AL Round"
        ax.set_xlabel(xlabel)
        ax.set_ylabel(ylabel)
        ax.set_title(title)
        ax.grid(True, linestyle="--", alpha=0.35)
        ax.legend(loc="lower right", fontsize=9, frameon=True)

    _draw_panel(axes[0], "map50_mean", "map50_std", "mAP@0.5 (%)", "Overall BDD10 Active Learning Curve")
    if has_slice:
        _draw_panel(axes[1], "slice_ap50_mean", "slice_ap50_std", "AP@0.5 (%)", f"Target Slice: {scope_label}")

    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)
    return True


def _load_structured_records(path: Path) -> Any:
    if path.suffix.lower() == ".jsonl":
        return load_rows(path)
    if path.suffix.lower() == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle))
    return load_json(path)


def _normalize_fig2_payload(
    raw: Any,
    target_class: str,
) -> Tuple[Dict[int, List[Dict[str, Any]]], Dict[int, Dict[str, Any]]]:
    """Parse Fig. 2 box records and optional CLC decision-boundary parameters by round."""
    boundaries: Dict[int, Dict[str, Any]] = {}
    if isinstance(raw, dict):
        for b in raw.get("decision_boundaries", []) or []:
            boundaries[int(b["round_id"])] = b
        for b in raw.get("decision_boundaries_fig2", []) or []:
            rid_b = int(b.get("round_id", raw.get("round_id", 1)))
            if b.get("class_name") == target_class or rid_b not in boundaries:
                boundaries[rid_b] = b
        if isinstance(raw.get("per_class"), dict) and "round_id" in raw:
            rid_raw = int(raw["round_id"])
            if rid_raw not in boundaries:
                chosen = raw["per_class"].get(target_class) or raw.get("pooled")
                if isinstance(chosen, dict):
                    boundaries[rid_raw] = chosen
        records = raw.get("boxes") or raw.get("records") or raw.get("points") or []
    elif isinstance(raw, list):
        records = raw
    else:
        raise ValueError("Unsupported Fig. 2 payload structure")

    by_round: Dict[int, List[Dict[str, Any]]] = {}
    for rec in records:
        rid = int(rec.get("round_id", rec.get("round", 1)))
        is_tp_raw = rec.get("is_tp", rec.get("y_tp"))
        if is_tp_raw is None and rec.get("label") in ("TP", "FP"):
            is_tp_raw = 1 if rec["label"] == "TP" else 0
        if is_tp_raw is None or rec.get("pre_nms_count") is None:
            continue
        by_round.setdefault(rid, []).append(
            {
                "round_id": rid,
                "class_name": str(rec.get("class_name", "")),
                "conf": float(rec["conf"]),
                "pre_nms_count": float(rec["pre_nms_count"]),
                "is_tp": int(bool(int(is_tp_raw))) if not isinstance(is_tp_raw, bool) else int(is_tp_raw),
            }
        )

    # Filter to target_class when sufficient samples exist, otherwise retain all classes cleanly
    filtered: Dict[int, List[Dict[str, Any]]] = {}
    for rid, items in by_round.items():
        cls_items = [it for it in items if it["class_name"] == target_class]
        filtered[rid] = cls_items if len(cls_items) >= 5 else items
    return filtered, boundaries


def build_fig2_from_s1_gt(
    round_specs: Sequence[Tuple[int, Path, Path]],
    target_class: str,
) -> Tuple[Dict[int, List[Dict[str, Any]]], Dict[int, Dict[str, Any]]]:
    """Extract Fig. 2 TP/FP scatter records directly from per-round (round_id, s1_jsonl, gt_dir)."""
    raw_records: List[Dict[str, Any]] = []
    for rid, s1_path, gt_dir in round_specs:
        for s1_row in load_rows(s1_path):
            gt_path = gt_dir / f"{s1_row['image_id']}.json"
            if not gt_path.is_file():
                continue
            gt_doc = load_json(gt_path)
            outcomes = match_clc_tp_fp(s1_row["boxes"], gt_doc["boxes"], iou_thresh=0.50)
            for box in s1_row["boxes"]:
                bid = str(box["box_id"])
                y_tp = outcomes.get(bid)
                if y_tp in (0, 1) and box.get("pre_nms_count") is not None:
                    raw_records.append(
                        {
                            "round_id": rid,
                            "class_name": box["class_name"],
                            "conf": float(box["conf"]),
                            "pre_nms_count": int(box["pre_nms_count"]),
                            "is_tp": int(y_tp),
                        }
                    )
    return _normalize_fig2_payload(raw_records, target_class)


def _predict_boundary_grid(
    confs: np.ndarray,
    counts: np.ndarray,
    is_tp: np.ndarray,
    boundary_cfg: Optional[Dict[str, Any]],
    xx: np.ndarray,
    yy: np.ndarray,
) -> Optional[np.ndarray]:
    """Evaluate P(TP) on (xx=conf, yy=pre_nms_count) grid from saved beta or fitted LogisticRegression."""
    use_log1p = True if boundary_cfg is None else bool(boundary_cfg.get("use_log1p", True))
    x1_grid = np.log1p(np.maximum(0.0, yy)) if use_log1p else yy
    x2_grid = xx

    if boundary_cfg and (
        all(k in boundary_cfg for k in ("beta0", "beta1", "beta2"))
        or ("intercept" in boundary_cfg and isinstance(boundary_cfg.get("coef"), list) and len(boundary_cfg["coef"]) >= 2)
    ):
        mean = boundary_cfg.get("scaler_mean", boundary_cfg.get("mean", [0.0, 0.0]))
        scale = boundary_cfg.get("scaler_scale", boundary_cfg.get("scale", [1.0, 1.0]))
        beta0 = float(boundary_cfg.get("beta0", boundary_cfg.get("intercept")))
        coef = boundary_cfg.get("coef")
        beta1 = float(boundary_cfg["beta1"]) if "beta1" in boundary_cfg else float(coef[0])
        beta2 = float(boundary_cfg["beta2"]) if "beta2" in boundary_cfg else float(coef[1])
        z1 = (x1_grid - float(mean[0])) / max(1e-8, float(scale[0]))
        z2 = (x2_grid - float(mean[1])) / max(1e-8, float(scale[1]))
        logits = beta0 + beta1 * z1 + beta2 * z2
        return 1.0 / (1.0 + np.exp(-np.clip(logits, -30.0, 30.0)))

    if len(np.unique(is_tp)) < 2 or len(is_tp) < 4:
        return None

    x1_train = np.log1p(np.maximum(0.0, counts)) if use_log1p else counts
    X_train = np.column_stack([x1_train, confs])
    pipe = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=1000, random_state=42))
    pipe.fit(X_train, is_tp)
    grid = np.column_stack([x1_grid.ravel(), x2_grid.ravel()])
    probs = pipe.predict_proba(grid)
    classes = list(pipe.classes_)
    col = classes.index(1) if 1 in classes else 0
    return probs[:, col].reshape(xx.shape)


def plot_fig2_clc_boundary(
    by_round: Dict[int, List[Dict[str, Any]]],
    boundaries: Dict[int, Dict[str, Any]],
    target_class: str,
    out_path: Path,
) -> bool:
    """Render PAL Fig. 2: TP/FP scatter in (conf, pre_nms_count) + CLC boundary across rounds."""
    rounds = sorted(by_round.keys())
    if not rounds:
        return False

    n_panels = len(rounds)
    fig, axes = plt.subplots(1, n_panels, figsize=(4.8 * n_panels, 4.4), dpi=160, squeeze=False)
    axes_flat = axes[0]

    all_counts = [it["pre_nms_count"] for items in by_round.values() for it in items]
    max_cnt = max(all_counts) if all_counts else 10.0
    y_top = max(5.0, max_cnt * 1.12)

    gx = np.linspace(0.25, 1.0, 120)
    gy = np.linspace(0.0, y_top, 120)
    xx, yy = np.meshgrid(gx, gy)

    for ax, rid in zip(axes_flat, rounds):
        items = by_round[rid]
        confs = np.array([it["conf"] for it in items], dtype=np.float64)
        counts = np.array([it["pre_nms_count"] for it in items], dtype=np.float64)
        is_tp = np.array([it["is_tp"] for it in items], dtype=np.int64)

        prob_grid = _predict_boundary_grid(confs, counts, is_tp, boundaries.get(rid), xx, yy)
        if prob_grid is not None:
            ax.contourf(xx, yy, prob_grid, levels=np.linspace(0.0, 1.0, 11), cmap="RdYlBu", alpha=0.22)
            cs = ax.contour(xx, yy, prob_grid, levels=[0.5], colors=["#111111"], linewidths=[2.0], linestyles=["-"])
            ax.clabel(cs, fmt={0.5: "CLC p_tp=0.5"}, fontsize=8)

        tp_mask = is_tp == 1
        fp_mask = is_tp == 0
        if np.any(tp_mask):
            ax.scatter(confs[tp_mask], counts[tp_mask], s=26, color="#1f77b4", alpha=0.8, label=f"TP (n={int(np.sum(tp_mask))})")
        if np.any(fp_mask):
            ax.scatter(confs[fp_mask], counts[fp_mask], s=26, color="#d62728", marker="x", alpha=0.85, label=f"FP (n={int(np.sum(fp_mask))})")

        cls_set = {it["class_name"] for it in items}
        cls_tag = target_class if cls_set == {target_class} else "all classes (fallback)"
        ax.set_xlim(0.25, 1.02)
        ax.set_ylim(-0.3, y_top)
        ax.set_xlabel("Confidence")
        ax.set_ylabel("Pre-NMS Count")
        ax.set_title(f"Round {rid} — {cls_tag}")
        ax.grid(True, linestyle="--", alpha=0.3)
        ax.legend(loc="upper left", fontsize=8, frameon=True)

    fig.suptitle("PAL Fig. 2: CLC Decision Boundary & TP/FP Distribution Across AL Rounds", fontsize=11.5, y=1.02)
    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)
    return True


def _normalize_fig3_payload(
    raw: Any,
    top_k: int = 100,
) -> Dict[int, List[Dict[str, Any]]]:
    """Parse Fig. 3 feature-space records with LIUS and top-k selection flags."""
    if isinstance(raw, dict):
        records = raw.get("boxes") or raw.get("records") or raw.get("points") or []
    elif isinstance(raw, list):
        records = raw
    else:
        raise ValueError("Unsupported Fig. 3 payload structure")

    grouped: Dict[int, List[Dict[str, Any]]] = {}
    for rec in records:
        if rec.get("lius") is None:
            continue
        rid = int(rec.get("round_id", rec.get("round", 1)))
        grouped.setdefault(rid, []).append(rec)

    out: Dict[int, List[Dict[str, Any]]] = {}
    for rid, items in grouped.items():
        if any(k in items[0] for k in ("x", "y", "coord_x")):
            coords = np.array(
                [[float(it.get("x", it.get("coord_x"))), float(it.get("y", it.get("coord_y")))] for it in items],
                dtype=np.float64,
            )
            x_label, y_label = str(items[0].get("x_label", "Feature Dim 1")), str(items[0].get("y_label", "Feature Dim 2"))
        elif "features" in items[0]:
            mat = np.array([it["features"] for it in items], dtype=np.float64)
            coords = _pca_2d_numpy(mat)
            x_label, y_label = "Feature PC1", "Feature PC2"
        elif "conf" in items[0] and items[0].get("pre_nms_count") is not None:
            coords = np.array(
                [[float(it["conf"]), math.log1p(max(0.0, float(it["pre_nms_count"])))] for it in items],
                dtype=np.float64,
            )
            x_label, y_label = "Confidence", "log1p(Pre-NMS Count)"
        else:
            continue

        has_selected = any("selected" in it for it in items)
        if not has_selected:
            ranked_indices = sorted(range(len(items)), key=lambda i: float(items[i]["lius"]), reverse=True)
            k_eff = min(top_k, max(1, len(items) // 5)) if len(items) < top_k else top_k
            selected_set = set(ranked_indices[:k_eff])
        else:
            selected_set = {i for i, it in enumerate(items) if bool(it.get("selected"))}

        parsed: List[Dict[str, Any]] = []
        for idx, it in enumerate(items):
            parsed.append(
                {
                    "x": float(coords[idx, 0]),
                    "y": float(coords[idx, 1]),
                    "lius": float(it["lius"]),
                    "selected": idx in selected_set,
                    "x_label": x_label,
                    "y_label": y_label,
                }
            )
        out[rid] = parsed
    return out


def build_fig3_from_s1_s2(s1_path: Path, s2_path: Path, top_k: int = 100) -> Dict[int, List[Dict[str, Any]]]:
    """Build Fig. 3 records directly from S1 + S2 JSONL files."""
    s1_map = {str(r["image_id"]): r for r in load_rows(s1_path)}
    s2_map = {str(r["image_id"]): r for r in load_rows(s2_path)}
    records: List[Dict[str, Any]] = []
    for iid, s1_row in s1_map.items():
        s2_row = s2_map.get(iid)
        if s2_row is None:
            continue
        s2_boxes = {str(b["box_id"]): b for b in s2_row.get("boxes", [])}
        img_selected = "train" in s2_row.get("decision", []) or s2_row.get("priority_level") == "high"
        for b in s1_row.get("boxes", []):
            s2b = s2_boxes.get(str(b["box_id"]))
            if not s2b or s2b.get("lius") is None or b.get("pre_nms_count") is None:
                continue
            records.append(
                {
                    "round_id": int(s1_row["round_id"]),
                    "box_id": str(b["box_id"]),
                    "conf": float(b["conf"]),
                    "pre_nms_count": float(b["pre_nms_count"]),
                    "lius": float(s2b["lius"]),
                    "img_selected": img_selected,
                }
            )
    return _normalize_fig3_payload(records, top_k=top_k)


def plot_fig3_lius_feature_space(
    by_round: Dict[int, List[Dict[str, Any]]],
    out_path: Path,
    selection_label: str = "Selected top-k",
) -> bool:
    """Render PAL Fig. 3: Feature space colored by LIUS + white borders on top-k selected boxes."""
    rounds = sorted(by_round.keys())
    if not rounds:
        return False

    fig, axes = plt.subplots(
        1, len(rounds), figsize=(5.2 * len(rounds), 4.6), dpi=160, squeeze=False, layout="constrained"
    )
    axes_flat = axes[0]
    vmax = math.log(2.0)

    last_sc = None
    for ax, rid in zip(axes_flat, rounds):
        items = by_round[rid]
        xs = np.array([it["x"] for it in items], dtype=np.float64)
        ys = np.array([it["y"] for it in items], dtype=np.float64)
        lius = np.array([it["lius"] for it in items], dtype=np.float64)
        sel = np.array([it["selected"] for it in items], dtype=bool)

        ax.set_facecolor("#1e222a")
        if np.any(~sel):
            last_sc = ax.scatter(xs[~sel], ys[~sel], c=lius[~sel], cmap="viridis", vmin=0.0, vmax=vmax, s=22, alpha=0.82)
        if np.any(sel):
            last_sc = ax.scatter(
                xs[sel],
                ys[sel],
                c=lius[sel],
                cmap="viridis",
                vmin=0.0,
                vmax=vmax,
                s=52,
                edgecolors="white",
                linewidths=1.3,
                alpha=0.98,
                label=f"{selection_label} (n={int(np.sum(sel))})",
            )
        ax.set_xlabel(items[0]["x_label"])
        ax.set_ylabel(items[0]["y_label"])
        ax.set_title(f"Round {rid} — LIUS Feature Space")
        ax.grid(True, linestyle="--", alpha=0.2, color="#aaaaaa")
        if np.any(sel):
            ax.legend(loc="lower right", fontsize=8, frameon=True, facecolor="#2b303b", labelcolor="white")

    if last_sc is not None:
        cbar = fig.colorbar(last_sc, ax=list(axes_flat), fraction=0.025, pad=0.03)
        cbar.set_label("LIUS (Binary Entropy of p_tp)")

    fig.suptitle(
        f"PAL Fig. 3: Feature Space Colored by LIUS (White Border = {selection_label})", fontsize=11.5
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)
    return True


def plot_effort_vs_bfull(eval_summary: Dict[str, Any], out_path: Path) -> bool:
    """Render Step 6.3 diagnostics: expected_fp vs B_full + FN blindness comparison."""
    rows = eval_summary.get("per_image") or []
    assessed = [
        r for r in rows
        if r.get("B_full") is not None and r.get("expected_fp") is not None and r.get("assessment_status") in ("ok", "partial")
    ]
    if len(assessed) < 3:
        return False

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.2, 4.8), dpi=160)

    tier_colors = {"low": "#2ca02c", "medium": "#ff7f0e", "high": "#d62728", None: "#7f7f7f"}
    for tier in ("low", "medium", "high", None):
        pts = [r for r in assessed if r.get("effort_proxy") == tier and r.get("n_boxes", 0) > 0]
        if not pts:
            continue
        ax1.scatter(
            [r["expected_fp"] for r in pts],
            [r["B_full"] for r in pts],
            c=tier_colors[tier],
            s=32,
            alpha=0.78,
            label=f"effort_proxy={tier or 'null'} (n={len(pts)})",
        )
    zero_pts = [r for r in assessed if r.get("n_boxes", 0) == 0]
    if zero_pts:
        ax1.scatter(
            [r["expected_fp"] for r in zero_pts],
            [r["B_full"] for r in zero_pts],
            c="#111111",
            marker="^",
            s=52,
            label=f"0-box (quality=null, n={len(zero_pts)})",
        )

    q11 = eval_summary.get("gates", {}).get("q11_all_assessed", {})
    stat_efp = safe_spearman([float(r["expected_fp"]) for r in assessed], [float(r["B_full"]) for r in assessed])
    q11_txt = f"Q11 effort_proxy ρ={q11['rho']:.3f} (p={q11['p_value']:.2e})" if q11.get("rho") is not None else "Q11: N/A"
    efp_txt = f"expected_fp ρ={stat_efp['rho']:.3f}" if stat_efp.get("rho") is not None else "expected_fp ρ=N/A"
    ax1.set_xlabel("expected_fp = sum(1 - p_tp)")
    ax1.set_ylabel("True T-04 Edit Burden (B_full)")
    ax1.set_title(f"Predicted Effort Proxy vs True B_full\n{q11_txt} | {efp_txt}")
    ax1.grid(True, linestyle="--", alpha=0.35)
    ax1.legend(loc="upper left", fontsize=8, frameon=True)

    # Panel 2: |Spearman rho| for B_full vs B_existing vs B_missed (FN blindness check)
    corr = eval_summary.get("correlations", {})
    signals = [
        ("expected_fp", corr.get("expected_fp_with_boxes", {})),
        ("100 - quality", corr.get("inv_quality_score", {})),
        ("effort_proxy", corr.get("effort_proxy_with_boxes", {})),
        ("B0 (mean conf)", corr.get("B0_score", {})),
        ("B1 (health cap)", corr.get("B1_score", {})),
    ]
    labels = [s[0] for s in signals]
    x_pos = np.arange(len(labels))
    width = 0.26
    for offset, (tkey, tlabel, color) in enumerate(
        (
            ("B_full", "Total B_full", "#1f77b4"),
            ("B_existing", "Existing Boxes (del/rel/res/both)", "#1b9e77"),
            ("B_missed", "Missed Objects (add / FN)", "#d95f02"),
        )
    ):
        vals = [abs(float(s[1].get(tkey, {}).get("rho"))) if s[1].get(tkey, {}).get("rho") is not None else 0.0 for s in signals]
        ax2.bar(x_pos + (offset - 1) * width, vals, width=width, label=tlabel, color=color, alpha=0.88)

    ax2.axhline(0.5, linestyle="--", color="#444444", linewidth=1.1, label="Q11 |ρ| = 0.50 threshold")
    ax2.set_xticks(x_pos)
    ax2.set_xticklabels(labels, rotation=15, ha="right", fontsize=8.5)
    ax2.set_ylim(0.0, 1.05)
    ax2.set_ylabel("|Spearman ρ|")
    ax2.set_title("Structural Decomposition: Existing-Box Errors vs Missed FN")
    ax2.grid(True, axis="y", linestyle="--", alpha=0.35)
    ax2.legend(loc="upper right", fontsize=8, frameon=True)

    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)
    return True


def generate_plots(
    *,
    eval_json_path: Optional[Path] = None,
    al_metrics_path: Optional[Path] = None,
    fig2_data_path: Optional[Path] = None,
    fig3_data_path: Optional[Path] = None,
    s1_path: Optional[Path] = None,
    s2_path: Optional[Path] = None,
    target_class: Optional[str] = None,
    out_dir: Path = DEFAULT_OUT_DIR,
    eval_summary: Optional[Dict[str, Any]] = None,
    clc_params: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Generate all available PAL v2.23 diagnostic and paper plots into out_dir.

    ``eval_summary`` (already loaded) and ``clc_params`` (P3's CLC bundle, source of the Fig. 2
    decision boundary) let tools/eval_v223.py render every figure in the same one-command run.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest: Dict[str, Any] = {"out_dir": str(out_dir), "generated": {}, "skipped": {}}

    eval_summary = eval_summary or (load_json(eval_json_path) if eval_json_path else None)
    resolved_class = target_class or (
        eval_summary.get("scope", {}).get("class_name") if eval_summary else "pedestrian"
    )
    scope_label = (
        eval_summary.get("scope", {}).get("label") if eval_summary else f"{resolved_class} × night"
    )

    if eval_summary is not None:
        cal_path = out_dir / "calibration_curve.png"
        if plot_calibration_curve(eval_summary, cal_path):
            manifest["generated"]["calibration_curve"] = str(cal_path)
        else:
            manifest["skipped"]["calibration_curve"] = "calibration status != ok (no scored boxes)"

        eff_path = out_dir / "effort_vs_bfull.png"
        if plot_effort_vs_bfull(eval_summary, eff_path):
            manifest["generated"]["effort_vs_bfull"] = str(eff_path)
        else:
            manifest["skipped"]["effort_vs_bfull"] = "insufficient assessed images with B_full"
    else:
        manifest["skipped"]["calibration_curve"] = "eval_json not provided"
        manifest["skipped"]["effort_vs_bfull"] = "eval_json not provided"

    al_summary = load_al_metrics(al_metrics_path) if al_metrics_path else (
        eval_summary.get("active_learning") if eval_summary else None
    )
    if al_summary:
        al_path = out_dir / "al_map_curve.png"
        if plot_al_map_curve(al_summary, scope_label, al_path):
            manifest["generated"]["al_map_curve"] = str(al_path)
        else:
            manifest["skipped"]["al_map_curve"] = "empty AL aggregated rows"
    else:
        manifest["skipped"]["al_map_curve"] = "no AL metrics provided"

    if fig2_data_path is not None:
        if fig2_data_path.stat().st_size == 0:
            # Written by eval_v223.py as an empty file when no GT was available to label boxes TP/FP.
            manifest["skipped"]["fig2_clc_boundary"] = "no labelled TP/FP records yet (requires GT)"
        else:
            raw_fig2 = _load_structured_records(Path(fig2_data_path))
            by_round, boundaries = _normalize_fig2_payload(raw_fig2, resolved_class)
            if clc_params:
                # P3's CLC bundle carries the locked decision boundary of the target class per round.
                _, clc_boundaries = _normalize_fig2_payload(clc_params, resolved_class)
                boundaries = {**clc_boundaries, **boundaries}
            fig2_path = out_dir / "fig2_clc_boundary.png"
            if plot_fig2_clc_boundary(by_round, boundaries, resolved_class, fig2_path):
                manifest["generated"]["fig2_clc_boundary"] = str(fig2_path)
            else:
                manifest["skipped"]["fig2_clc_boundary"] = "no valid TP/FP records with pre_nms_count"
    else:
        manifest["skipped"]["fig2_clc_boundary"] = "fig2_data not provided"

    fig3_by_round: Optional[Dict[int, List[Dict[str, Any]]]] = None
    if fig3_data_path is not None:
        if fig3_data_path.stat().st_size == 0:
            manifest["skipped"]["fig3_lius_feature_space"] = "no scored boxes with LIUS (empty file)"
        else:
            raw_fig3 = _load_structured_records(Path(fig3_data_path))
            fig3_by_round = _normalize_fig3_payload(raw_fig3)
    elif s1_path is not None and s2_path is not None:
        fig3_by_round = build_fig3_from_s1_s2(Path(s1_path), Path(s2_path))

    if fig3_by_round:
        fig3_path = out_dir / "fig3_lius_feature_space.png"
        evaluated_splits = set(((eval_summary or {}).get("run_metadata") or {}).get("splits_evaluated") or [])
        selection_label = "Selected top-k"
        if evaluated_splits and "pool" not in evaluated_splits:
            # Calib/Test images are never selected for labelling: the highlight only illustrates the LIUS ranking.
            selection_label = "Top-k LIUS (illustrative)"
        if plot_fig3_lius_feature_space(fig3_by_round, fig3_path, selection_label):
            manifest["generated"]["fig3_lius_feature_space"] = str(fig3_path)
        else:
            manifest["skipped"]["fig3_lius_feature_space"] = "no scored boxes with LIUS available"
    else:
        manifest["skipped"]["fig3_lius_feature_space"] = "no fig3_data or S1/S2 with LIUS provided"

    (out_dir / "plot_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return manifest


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eval-json", type=Path, help="Structured eval_summary.json emitted by tools/eval_v223.py")
    parser.add_argument("--al-metrics", type=Path, help="Optional AL round-by-round mAP CSV/JSON")
    parser.add_argument("--fig2-data", type=Path, help="Optional Fig. 2 CLC TP/FP + boundary JSON/JSONL")
    parser.add_argument("--fig3-data", type=Path, help="Optional Fig. 3 feature-space + LIUS JSON/JSONL")
    parser.add_argument("--s1", type=Path, help="Optional S1 predictions.jsonl for Fig. 3 fallback")
    parser.add_argument("--s2", type=Path, help="Optional S2 assessments.jsonl for Fig. 3 fallback")
    parser.add_argument("--target-class", help="Target class filter for Fig. 2 (default from eval-json or pedestrian)")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="Output directory for PNG plots")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_arg_parser().parse_args(argv)
    manifest = generate_plots(
        eval_json_path=args.eval_json,
        al_metrics_path=args.al_metrics,
        fig2_data_path=args.fig2_data,
        fig3_data_path=args.fig3_data,
        s1_path=args.s1,
        s2_path=args.s2,
        target_class=args.target_class,
        out_dir=args.out_dir,
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
