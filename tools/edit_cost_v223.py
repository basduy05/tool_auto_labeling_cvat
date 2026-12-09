"""Step 6.1 (v2.23): Offline edit-cost (B_full) computation using frozen T-04 primary matcher.

Primary contract (T-04 / Q10):
  - pair_iou = 0.50, keep_iou = 0.75, 1:1 Hungarian assignment
  - B_full = delete + add + relabel + resize + 2 * both
  - B_visible = delete + relabel + resize + 2 * both  (errors visible on existing boxes)
  - B_add = add                                        (missed GT objects / FN)
Diagnostic comparison:
  - edit_targets_r2_four_pass() recorded separately under r2_diagnostic (never replaces primary).
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.build_split_v223 import write_json_lf, write_jsonl_lf  # noqa: E402
from tools.m31_t04_compare.primary_snapshot import Box, edit_targets  # noqa: E402
from tools.m31_t04_compare.r2 import PRIMARY_POLICY, edit_targets_r2_four_pass  # noqa: E402
from tools.validate_pal_contract import child_path, digest, load_json, load_rows  # noqa: E402


def _load_supported_classes(scope_path: Path) -> set[str]:
    cfg = load_json(scope_path)
    return set(cfg["target_classes"])


def compute_image_edit_cost(
    pred_row: Dict[str, Any],
    gt_obj: Dict[str, Any],
    supported_classes: set[str],
    *,
    split: str,
    include_r2: bool = True,
) -> Dict[str, Any]:
    """Compute primary T-04 B_full (and optional R2 four-pass diagnostic) for a single image."""
    pred_boxes = [
        Box(
            label=str(b["class_name"]),
            xyxy=tuple(float(v) for v in b["xyxy"]),
            confidence=float(b["conf"]) if b.get("conf") is not None else None,
            ignored=False,
        )
        for b in pred_row.get("boxes", [])
    ]
    gt_boxes = [
        Box(
            label=str(b["class_name"]),
            xyxy=tuple(float(v) for v in b["xyxy"]),
            confidence=None,
            ignored=bool(b.get("ignore", False)),
        )
        for b in gt_obj.get("boxes", [])
    ]

    primary = edit_targets(pred_boxes, gt_boxes, supported_classes, **PRIMARY_POLICY)
    c = primary["counts"]
    n_delete = int(c.get("delete", 0))
    n_add = int(c.get("add", 0))
    n_relabel = int(c.get("relabel", 0))
    n_resize = int(c.get("resize", 0))
    n_both = int(c.get("both", 0))
    n_tp = int(c.get("TP", 0))

    b_full = n_delete + n_add + n_relabel + n_resize + 2 * n_both
    assert b_full == int(primary["B_full"]), "B_full formula mismatch"
    b_visible = n_delete + n_relabel + n_resize + 2 * n_both

    out: Dict[str, Any] = {
        "schema_version": "m31.v223.edit_cost.v1",
        "image_id": pred_row["image_id"],
        "split": split,
        "run_id": pred_row.get("run_id"),
        "round_id": pred_row.get("round_id"),
        "detector_id": pred_row.get("detector_id"),
        "weights_sha256": pred_row.get("weights_sha256"),
        "matching_policy": {
            "method": "t04_hungarian_primary",
            "pair_iou": PRIMARY_POLICY["pair_iou"],
            "keep_iou": PRIMARY_POLICY["keep_iou"],
            "formula": "delete + add + relabel + resize + 2 * both",
        },
        "n_pred": len(pred_boxes),
        "n_gt_supported": int(primary["N_GT_supported"]),
        "is_zero_detection": len(pred_boxes) == 0,
        "B_full": b_full,
        "B_visible": b_visible,
        "B_add": n_add,
        "counts": {
            "TP": n_tp,
            "delete": n_delete,
            "add": n_add,
            "relabel": n_relabel,
            "resize": n_resize,
            "both": n_both,
            "ignore": int(c.get("ignore", 0)),
            "invalid_geometry": int(c.get("invalid_geometry", 0)),
            "unsupported": int(c.get("unsupported", 0)),
        },
        "needs_adjudication": bool(primary["needs_adjudication"]),
    }

    if include_r2:
        r2 = edit_targets_r2_four_pass(pred_boxes, gt_boxes, supported_classes)
        rc = r2["counts"]
        out["r2_diagnostic"] = {
            "B_full_r2": int(r2["B_full"]),
            "delta_r2_minus_primary": int(r2["B_full"]) - b_full,
            "counts": {
                "TP": int(rc.get("TP", 0)),
                "delete": int(rc.get("delete", 0)),
                "add": int(rc.get("add", 0)),
                "relabel": int(rc.get("relabel", 0)),
                "resize": int(rc.get("resize", 0)),
                "both": int(rc.get("both", 0)),
            },
        }
    return out


def summarize_edit_costs(
    records: Sequence[Dict[str, Any]],
    *,
    split: str,
    s1_sha256: str,
    s3_sha256: str,
    out_jsonl_sha256: str,
) -> Dict[str, Any]:
    b_fulls = np.array([r["B_full"] for r in records], dtype=np.float64)
    b_vis = np.array([r["B_visible"] for r in records], dtype=np.float64)
    b_add = np.array([r["B_add"] for r in records], dtype=np.float64)
    zero_det = [r for r in records if r["is_zero_detection"]]

    totals = Counter()
    for r in records:
        for k, v in r["counts"].items():
            totals[k] += int(v)

    summary: Dict[str, Any] = {
        "schema_version": "m31.v223.edit_cost_summary.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "split": split,
        "n_images": len(records),
        "matching_policy": {
            "method": "t04_hungarian_primary",
            "pair_iou": PRIMARY_POLICY["pair_iou"],
            "keep_iou": PRIMARY_POLICY["keep_iou"],
            "formula": "delete + add + relabel + resize + 2 * both",
        },
        "detector_run": {
            "run_id": records[0]["run_id"] if records else None,
            "round_id": records[0]["round_id"] if records else None,
            "detector_id": records[0]["detector_id"] if records else None,
            "weights_sha256": records[0]["weights_sha256"] if records else None,
        },
        "B_full_stats": {
            "total": int(b_fulls.sum()) if len(records) else 0,
            "mean": round(float(b_fulls.mean()), 4) if len(records) else None,
            "std": round(float(b_fulls.std()), 4) if len(records) else None,
            "median": round(float(np.median(b_fulls)), 4) if len(records) else None,
            "p90": round(float(np.percentile(b_fulls, 90)), 4) if len(records) else None,
            "max": int(b_fulls.max()) if len(records) else None,
        },
        "B_visible_stats": {
            "total": int(b_vis.sum()) if len(records) else 0,
            "mean": round(float(b_vis.mean()), 4) if len(records) else None,
            "share_of_B_full": round(float(b_vis.sum() / max(1.0, b_fulls.sum())), 4) if len(records) else None,
        },
        "B_add_stats": {
            "total": int(b_add.sum()) if len(records) else 0,
            "mean": round(float(b_add.mean()), 4) if len(records) else None,
            "share_of_B_full": round(float(b_add.sum() / max(1.0, b_fulls.sum())), 4) if len(records) else None,
        },
        "zero_detection_group": {
            "n_images": len(zero_det),
            "mean_B_full": round(float(np.mean([r["B_full"] for r in zero_det])), 4) if zero_det else None,
        },
        "disposition_totals": dict(totals),
        "hashes": {
            "predictions_sha256": s1_sha256,
            "split_manifest_sha256": s3_sha256,
            "edit_cost_jsonl_sha256": out_jsonl_sha256,
        },
    }

    if records and "r2_diagnostic" in records[0]:
        r2_vals = np.array([r["r2_diagnostic"]["B_full_r2"] for r in records], dtype=np.float64)
        deltas = r2_vals - b_fulls
        summary["r2_diagnostic_summary"] = {
            "total_B_full_r2": int(r2_vals.sum()),
            "mean_B_full_r2": round(float(r2_vals.mean()), 4),
            "mean_delta_r2_minus_primary": round(float(deltas.mean()), 4),
            "note": "Diagnostic comparison only (T-04); never replaces primary B_full.",
        }
    return summary


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compute offline T-04 primary B_full edit cost for PAL v2.23.")
    parser.add_argument("--split-manifest", type=Path, required=True, help="Path to S3 split_manifest.jsonl.")
    parser.add_argument("--predictions", type=Path, required=True, help="Path to S1 predictions.jsonl.")
    parser.add_argument("--data-root", type=Path, required=True, help="Root directory containing gt_path.")
    parser.add_argument("--split", choices=("test", "calib", "pool", "all"), default="test")
    parser.add_argument("--scope-config", type=Path, default=REPO_ROOT / "configs" / "m31" / "scope_bdd10.json")
    parser.add_argument("--out", type=Path, required=True, help="Output per-image edit_cost JSONL.")
    parser.add_argument("--summary-out", type=Path, default=None, help="Optional summary JSON output path.")
    parser.add_argument("--no-r2", action="store_true", help="Skip R2 four-pass diagnostic comparison.")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    data_root = args.data_root.resolve()
    supported_classes = _load_supported_classes(args.scope_config.resolve())

    s3_rows = load_rows(args.split_manifest)
    if args.split != "all":
        s3_rows = [r for r in s3_rows if r["split"] == args.split]
    s3_by_id = {r["image_id"]: r for r in s3_rows}
    if not s3_by_id:
        raise RuntimeError(f"No rows for split='{args.split}' in {args.split_manifest}")

    pred_by_id: Dict[str, Dict[str, Any]] = {}
    for row in load_rows(args.predictions):
        iid = row["image_id"]
        if iid in s3_by_id:
            if row["image_sha256"] != s3_by_id[iid]["sha256"]:
                raise ValueError(f"image_sha256 mismatch for {iid}")
            pred_by_id[iid] = row
    if len(pred_by_id) != len(s3_by_id):
        missing = sorted(set(s3_by_id) - set(pred_by_id))
        raise RuntimeError(f"Missing {len(missing)} predictions for split='{args.split}': {missing[:5]}")

    results: List[Dict[str, Any]] = []
    for iid in sorted(s3_by_id.keys()):
        s3 = s3_by_id[iid]
        gt_path = child_path(data_root, s3["gt_path"])
        if digest(gt_path) != s3["gt_sha256"]:
            raise ValueError(f"GT SHA-256 mismatch for {iid}: {gt_path}")
        gt_obj = load_json(gt_path)
        results.append(
            compute_image_edit_cost(
                pred_by_id[iid],
                gt_obj,
                supported_classes,
                split=s3["split"],
                include_r2=not args.no_r2,
            )
        )

    out_sha = write_jsonl_lf(args.out, results)
    summary = summarize_edit_costs(
        results,
        split=args.split,
        s1_sha256=digest(args.predictions),
        s3_sha256=digest(args.split_manifest),
        out_jsonl_sha256=out_sha,
    )
    summary_path = args.summary_out or args.out.with_name(args.out.stem + "_summary.json")
    write_json_lf(summary_path, summary)

    print(
        f"OK: edit_cost computed for {len(results)} '{args.split}' images | "
        f"total B_full={summary['B_full_stats']['total']} (mean={summary['B_full_stats']['mean']}, "
        f"median={summary['B_full_stats']['median']}) | "
        f"visible={summary['B_visible_stats']['total']} ({summary['B_visible_stats']['share_of_B_full']*100:.1f}%), "
        f"add(FN)={summary['B_add_stats']['total']} ({summary['B_add_stats']['share_of_B_full']*100:.1f}%), "
        f"zero_det={summary['zero_detection_group']['n_images']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
