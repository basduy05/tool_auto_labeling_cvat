"""Step 1 (v2.23): Build Calib class x condition weakness matrix and write m31/scope_v2.23.json."""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from m31_core.evaluator import box_iou  # noqa: E402
from m31_core.slice_eval import build_slice_matrix, tag_image_slices  # noqa: E402
from tools.build_split_v223 import write_json_lf  # noqa: E402
from tools.validate_pal_contract import digest, load_json, load_rows  # noqa: E402

SAFETY_CLASSES = {"pedestrian", "rider", "bicycle", "motorcycle", "traffic light", "traffic sign"}


def _box_size_bucket(xyxy: Sequence[float]) -> str:
    w = max(0.0, float(xyxy[2]) - float(xyxy[0]))
    h = max(0.0, float(xyxy[3]) - float(xyxy[1]))
    area = w * h
    if area < 32.0 * 32.0:
        return "small"
    if area < 96.0 * 96.0:
        return "medium"
    return "large"


def _match_same_class_greedy(
    preds: Sequence[Dict[str, Any]],
    gts: Sequence[Dict[str, Any]],
    iou_thresh: float = 0.50,
) -> Tuple[set[int], set[int]]:
    """Greedy 1:1 same-class matching by descending confidence at IoU >= iou_thresh."""
    order = sorted(range(len(preds)), key=lambda i: float(preds[i]["conf"]), reverse=True)
    matched_preds: set[int] = set()
    matched_gts: set[int] = set()
    for p_idx in order:
        p = preds[p_idx]
        best_iou = 0.0
        best_g = -1
        for g_idx, g in enumerate(gts):
            if g_idx in matched_gts:
                continue
            if g.get("ignore") is True:
                continue
            if g["class_name"] != p["class_name"]:
                continue
            ov = box_iou(p["xyxy"], g["xyxy"])
            if ov >= iou_thresh and ov > best_iou:
                best_iou = ov
                best_g = g_idx
        if best_g >= 0:
            matched_preds.add(p_idx)
            matched_gts.add(best_g)
    return matched_preds, matched_gts


def _load_bdd_attributes_from_zip(labels_zip: Path, image_ids: set[str], source_split: str = "val") -> Dict[str, Dict[str, str]]:
    prefix = f"100k/{source_split}/"
    attrs_by_id: Dict[str, Dict[str, str]] = {}
    with zipfile.ZipFile(labels_zip, "r") as zf:
        for iid in sorted(image_ids):
            member = f"{prefix}{iid}.json"
            if member not in zf.namelist():
                continue
            raw = json.loads(zf.read(member).decode("utf-8"))
            attrs = raw.get("attributes") if isinstance(raw.get("attributes"), dict) else {}
            attrs_by_id[iid] = {
                "weather": str(attrs.get("weather") or "undefined").strip().lower(),
                "scene": str(attrs.get("scene") or "undefined").strip().lower(),
                "timeofday": str(attrs.get("timeofday") or "undefined").strip().lower(),
            }
    return attrs_by_id


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build Step 1 Calib weakness matrix and m31/scope_v2.23.json.")
    parser.add_argument("--split-manifest", type=Path, default=REPO_ROOT / "data" / "v223" / "split_manifest.jsonl")
    parser.add_argument("--predictions", type=Path, required=True, help="S1 predictions.jsonl containing Calib split.")
    parser.add_argument("--gt-root", type=Path, required=True, help="Root containing gt_path (e.g. dist/P4_to_P2 or BDD data-root).")
    parser.add_argument("--labels-zip", type=Path, required=True, help="BDD100K labels ZIP to read image-level weather/scene/timeofday.")
    parser.add_argument("--min-objects", type=int, default=30, help="Minimum GT objects per cell (Step 1: 30).")
    parser.add_argument("--iou-thresh", type=float, default=0.50, help="Same-class IoU threshold for recall/FP.")
    parser.add_argument("--scope-out", type=Path, default=REPO_ROOT / "m31" / "scope_v2.23.json")
    parser.add_argument("--matrix-out", type=Path, default=REPO_ROOT / "reports" / "m31_v223" / "calib_slice_matrix_round1.json")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    s3_rows = load_rows(args.split_manifest)
    calib_s3 = {r["image_id"]: r for r in s3_rows if r["split"] == "calib"}
    if not calib_s3:
        raise RuntimeError("No calib rows found in split_manifest.jsonl")

    preds_by_id: Dict[str, Dict[str, Any]] = {}
    for row in load_rows(args.predictions):
        iid = row["image_id"]
        if iid in calib_s3:
            preds_by_id[iid] = row
    if len(preds_by_id) != len(calib_s3):
        raise RuntimeError(f"Expected {len(calib_s3)} calib predictions, found {len(preds_by_id)}")

    attrs_by_id = _load_bdd_attributes_from_zip(args.labels_zip.resolve(), set(calib_s3.keys()), source_split="val")

    # Accumulate class x {weather, timeofday, scene, box_size}
    cell_stats: Dict[Tuple[str, str, str], Dict[str, Any]] = defaultdict(
        lambda: {"n_gt": 0, "n_tp": 0, "n_fp": 0, "image_ids": set()}
    )
    cond_image_counts: Dict[Tuple[str, str], int] = defaultdict(int)
    slice_eval_records: List[Dict[str, Any]] = []

    sample_pred_meta: Dict[str, Any] = {}
    for iid in sorted(calib_s3.keys()):
        s3 = calib_s3[iid]
        pred_row = preds_by_id[iid]
        if not sample_pred_meta:
            sample_pred_meta = {
                "run_id": pred_row.get("run_id"),
                "round_id": pred_row.get("round_id"),
                "detector_id": pred_row.get("detector_id"),
                "weights_sha256": pred_row.get("weights_sha256"),
                "pre_nms_method": pred_row.get("pre_nms_method"),
            }

        gt_obj = load_json(args.gt_root.resolve() / s3["gt_path"])
        gts = [b for b in gt_obj["boxes"] if b.get("ignore") is not True]
        preds = pred_row["boxes"]
        attrs = attrs_by_id.get(iid, {"weather": "undefined", "scene": "undefined", "timeofday": "undefined"})

        matched_preds, matched_gts = _match_same_class_greedy(preds, gts, iou_thresh=args.iou_thresh)

        # Also build standard 2D slice_eval record for reference
        si = tag_image_slices(
            None,
            preds,
            image_width=int(s3["image_width"]),
            image_height=int(s3["image_height"]),
            metadata=attrs,
        )
        slice_eval_records.append(
            {
                "image_id": iid,
                "slice_info": si,
                "quality_score": None,
                "uncertainty_u": 0.0,
                "n_tide_errors": (len(preds) - len(matched_preds)) + (len(gts) - len(matched_gts)),
            }
        )

        # Image-level condition counts
        for axis in ("weather", "timeofday", "scene"):
            cond_image_counts[(axis, attrs[axis])] += 1
        for size_b in ("small", "medium", "large"):
            cond_image_counts[("box_size", size_b)] += 1

        # GT -> n_gt and n_tp
        for g_idx, g in enumerate(gts):
            cls = g["class_name"]
            is_tp = g_idx in matched_gts
            size_b = _box_size_bucket(g["xyxy"])
            for axis, val in (
                ("weather", attrs["weather"]),
                ("timeofday", attrs["timeofday"]),
                ("scene", attrs["scene"]),
                ("box_size", size_b),
            ):
                st = cell_stats[(cls, axis, val)]
                st["n_gt"] += 1
                if is_tp:
                    st["n_tp"] += 1
                st["image_ids"].add(iid)

        # Unmatched preds -> n_fp
        for p_idx, p in enumerate(preds):
            if p_idx in matched_preds:
                continue
            cls = p["class_name"]
            size_b = _box_size_bucket(p["xyxy"])
            for axis, val in (
                ("weather", attrs["weather"]),
                ("timeofday", attrs["timeofday"]),
                ("scene", attrs["scene"]),
                ("box_size", size_b),
            ):
                st = cell_stats[(cls, axis, val)]
                st["n_fp"] += 1
                st["image_ids"].add(iid)

    eligible_cells: List[Dict[str, Any]] = []
    excluded_small_cells = 0
    for (cls, axis, val), st in sorted(cell_stats.items()):
        if val in ("undefined", "unknown", ""):
            continue
        n_gt = int(st["n_gt"])
        if n_gt < args.min_objects:
            excluded_small_cells += 1
            continue
        n_tp = int(st["n_tp"])
        n_fp = int(st["n_fp"])
        n_cond_imgs = max(1, cond_image_counts[(axis, val)])
        recall = n_tp / float(n_gt)
        fp_per_img = n_fp / float(n_cond_imgs)
        eligible_cells.append(
            {
                "class_name": cls,
                "condition_axis": axis,
                "condition_value": val,
                "slice_key": f"{cls} x {val}",
                "n_gt_objects": n_gt,
                "n_tp": n_tp,
                "n_fp": n_fp,
                "n_condition_images": n_cond_imgs,
                "n_images_with_class": len(st["image_ids"]),
                "recall": round(recall, 4),
                "fp_per_image": round(fp_per_img, 4),
                "is_safety_class": cls in SAFETY_CLASSES,
            }
        )

    eligible_cells.sort(key=lambda c: (c["recall"], -c["n_gt_objects"]))

    # Q13 decision rule: default pedestrian x night unless < 30 objects or recall is not weaker than others
    ped_night = next(
        (c for c in eligible_cells if c["class_name"] == "pedestrian" and c["condition_axis"] == "timeofday" and c["condition_value"] == "night"),
        None,
    )
    ped_day = next(
        (c for c in eligible_cells if c["class_name"] == "pedestrian" and c["condition_axis"] == "timeofday" and c["condition_value"] == "daytime"),
        None,
    )
    overall_recalls = [c["recall"] for c in eligible_cells]
    median_recall = float(np.median(overall_recalls)) if overall_recalls else 0.0

    keep_default_q13 = (
        ped_night is not None
        and ped_night["n_gt_objects"] >= args.min_objects
        and (
            (ped_day is None or ped_night["recall"] < ped_day["recall"])
            or ped_night["recall"] <= median_recall
        )
    )

    if keep_default_q13 and ped_night is not None:
        chosen = ped_night
        decision_reason = (
            f"Giữ nguyên phạm vi mặc định Q13 (pedestrian x night): có {ped_night['n_gt_objects']} GT objects "
            f"(>= {args.min_objects}), recall={ped_night['recall']:.4f} thấp hơn pedestrian x daytime "
            f"({ped_day['recall']:.4f} nếu có) và thấp hơn trung vị các ô đủ mẫu ({median_recall:.4f}), "
            f"đồng thời pedestrian là lớp trọng yếu an toàn giao thông (VRU)."
            if ped_day is not None
            else f"Giữ nguyên phạm vi mặc định Q13 (pedestrian x night): có {ped_night['n_gt_objects']} GT objects, recall={ped_night['recall']:.4f}."
        )
    else:
        safety_eligible = [c for c in eligible_cells if c["is_safety_class"]]
        chosen = safety_eligible[0] if safety_eligible else eligible_cells[0]
        decision_reason = (
            f"Đổi khỏi mặc định Q13 do pedestrian x night không thỏa điều kiện (< {args.min_objects} object hoặc recall không thấp); "
            f"chọn ô an toàn yếu nhất {chosen['slice_key']} (n_gt={chosen['n_gt_objects']}, recall={chosen['recall']:.4f})."
        )

    slice_2d = build_slice_matrix(slice_eval_records)

    matrix_payload = {
        "schema_version": "m31.v223.calib_slice_matrix.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "split": "calib",
        "n_calib_images": len(calib_s3),
        "split_manifest_sha256": digest(args.split_manifest),
        "predictions_sha256": digest(args.predictions),
        "detector_run": sample_pred_meta,
        "iou_thresh": args.iou_thresh,
        "min_objects_per_cell": args.min_objects,
        "n_eligible_cells": len(eligible_cells),
        "n_excluded_small_cells": excluded_small_cells,
        "median_eligible_recall": round(median_recall, 4),
        "pedestrian_night_cell": ped_night,
        "pedestrian_daytime_cell": ped_day,
        "weakest_top15": eligible_cells[:15],
        "eligible_cells": eligible_cells,
        "slice_eval_2d": slice_2d,
    }
    matrix_sha = write_json_lf(args.matrix_out, matrix_payload)

    scope_payload = {
        "schema_version": "m31.v223.scope.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "decision_rule": "Q13 (default pedestrian x night unless < 30 objects or recall not weaker)",
        "kept_q13_default": bool(keep_default_q13),
        "focus_class": chosen["class_name"],
        "focus_condition": {
            "axis": chosen["condition_axis"],
            "value": chosen["condition_value"],
        },
        "focus_slice_key": chosen["slice_key"],
        "calib_stats": {
            "n_calib_images": len(calib_s3),
            "n_gt_objects": chosen["n_gt_objects"],
            "n_tp": chosen["n_tp"],
            "n_fp": chosen["n_fp"],
            "n_condition_images": chosen["n_condition_images"],
            "n_images_with_class": chosen["n_images_with_class"],
            "recall_iou50": chosen["recall"],
            "fp_per_image": chosen["fp_per_image"],
            "pedestrian_daytime_recall_iou50": ped_day["recall"] if ped_day else None,
            "median_eligible_cell_recall_iou50": round(median_recall, 4),
        },
        "rationale": decision_reason,
        "pal_training_classes": [
            "pedestrian",
            "rider",
            "car",
            "truck",
            "bus",
            "train",
            "motorcycle",
            "bicycle",
            "traffic light",
            "traffic sign",
        ],
        "note": "PAL vẫn chạy đủ 10 lớp BDD10 cho class budget; focus_slice dùng để báo cáo trọng tâm (AP ô yếu) và demo.",
        "evidence": {
            "calib_slice_matrix_path": "reports/m31_v223/calib_slice_matrix_round1.json",
            "calib_slice_matrix_sha256": matrix_sha,
            "split_manifest_sha256": digest(args.split_manifest),
            "detector_run": sample_pred_meta,
        },
    }
    write_json_lf(args.scope_out, scope_payload)

    print(
        f"OK: scope={chosen['slice_key']} (kept_q13_default={keep_default_q13}, "
        f"n_gt={chosen['n_gt_objects']}, recall={chosen['recall']:.4f}, "
        f"ped_day_recall={ped_day['recall'] if ped_day else None}, median_recall={median_recall:.4f})"
    )
    print("Top 8 weakest eligible cells on Calib:")
    for c in eligible_cells[:8]:
        print(
            f"  - {c['class_name']:13s} | {c['condition_axis']:9s}={c['condition_value']:14s} | "
            f"n_gt={c['n_gt_objects']:4d} | recall={c['recall']:.4f} | fp/img={c['fp_per_image']:.3f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
