"""Step 6.4 (v2.23): Controlled fault injection into pre-labels (S1) and M31 recall evaluation.

Injects 5 fault types into pre-labels (S1 predictions.jsonl) while keeping GT clean:
  - shift      (5% boxes): translate box by 30-60% of box width/height
  - scale      (5% boxes): scale box by x0.5 or x1.8 around center
  - duplicate  (3% boxes): duplicate box with 2-4% offset, new unique box_id, same pre_nms_count
  - class_swap (5% boxes): swap to a confusing BDD10 class, same pre_nms_count
  - drop       (5% boxes): delete box from pre-label

Contract safety (P3 README):
  - Output S1 files NEVER contain GT or fault-label fields (fault manifest is written separately).
  - Every box keeps a unique box_id and non-null pre_nms_count.
  - All absolute score thresholds are locked on Calib (never tuned on Test).
"""
from __future__ import annotations

import argparse
import copy
import json
import random
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from m31_core.autoqc import geometry_features  # noqa: E402
from tools.build_split_v223 import write_json_lf, write_jsonl_lf  # noqa: E402
from tools.validate_pal_contract import check_boxes, check_schema, digest, load_json, load_rows  # noqa: E402

FAULT_RATES: Dict[str, float] = {
    "shift": 0.05,
    "scale": 0.05,
    "duplicate": 0.03,
    "class_swap": 0.05,
    "drop": 0.05,
}

CONFUSING_CLASS_SWAP: Dict[str, str] = {
    "pedestrian": "rider",
    "rider": "pedestrian",
    "car": "truck",
    "truck": "car",
    "bus": "truck",
    "train": "bus",
    "motorcycle": "bicycle",
    "bicycle": "motorcycle",
    "traffic light": "traffic sign",
    "traffic sign": "traffic light",
}


def _clamp_box(x1: float, y1: float, x2: float, y2: float, width: int, height: int) -> Optional[List[float]]:
    w_lim, h_lim = float(width), float(height)
    cx1 = max(0.0, min(w_lim, x1))
    cy1 = max(0.0, min(h_lim, y1))
    cx2 = max(0.0, min(w_lim, x2))
    cy2 = max(0.0, min(h_lim, y2))
    if cx2 - cx1 < 1.0:
        if cx1 + 1.0 <= w_lim:
            cx2 = cx1 + 1.0
        elif cx2 - 1.0 >= 0.0:
            cx1 = cx2 - 1.0
        else:
            return None
    if cy2 - cy1 < 1.0:
        if cy1 + 1.0 <= h_lim:
            cy2 = cy1 + 1.0
        elif cy2 - 1.0 >= 0.0:
            cy1 = cy2 - 1.0
        else:
            return None
    if not (0.0 <= cx1 < cx2 <= w_lim and 0.0 <= cy1 < cy2 <= h_lim):
        return None
    return [round(cx1, 4), round(cy1, 4), round(cx2, 4), round(cy2, 4)]


def _apply_shift(xyxy: Sequence[float], width: int, height: int, rng: random.Random) -> Optional[List[float]]:
    x1, y1, x2, y2 = [float(v) for v in xyxy]
    bw, bh = x2 - x1, y2 - y1
    frac_x = rng.uniform(0.30, 0.60) * rng.choice((-1.0, 1.0))
    frac_y = rng.uniform(0.30, 0.60) * rng.choice((-1.0, 1.0))
    dx, dy = bw * frac_x, bh * frac_y
    shifted = _clamp_box(x1 + dx, y1 + dy, x2 + dx, y2 + dy, width, height)
    if shifted is None or shifted == [round(x1, 4), round(y1, 4), round(x2, 4), round(y2, 4)]:
        # Flip direction if clamped against border
        shifted = _clamp_box(x1 - dx, y1 - dy, x2 - dx, y2 - dy, width, height)
    return shifted


def _apply_scale(xyxy: Sequence[float], width: int, height: int, rng: random.Random) -> Optional[List[float]]:
    x1, y1, x2, y2 = [float(v) for v in xyxy]
    cx, cy = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
    bw, bh = x2 - x1, y2 - y1
    factor = rng.choice((0.5, 1.8))
    nw, nh = bw * factor, bh * factor
    return _clamp_box(cx - 0.5 * nw, cy - 0.5 * nh, cx + 0.5 * nw, cy + 0.5 * nh, width, height)


def _apply_duplicate(xyxy: Sequence[float], width: int, height: int, rng: random.Random) -> Optional[List[float]]:
    x1, y1, x2, y2 = [float(v) for v in xyxy]
    bw, bh = x2 - x1, y2 - y1
    # Small 2-4% shift produces a realistic near-duplicate with IoU ~ 0.88-0.95
    dx = max(1.0, bw * rng.uniform(0.02, 0.04)) * rng.choice((-1.0, 1.0))
    dy = max(1.0, bh * rng.uniform(0.02, 0.04)) * rng.choice((-1.0, 1.0))
    cand = _clamp_box(x1 + dx, y1 + dy, x2 + dx, y2 + dy, width, height)
    if cand is None:
        cand = _clamp_box(x1 - dx, y1 - dy, x2 - dx, y2 - dy, width, height)
    return cand


def inject_faults_into_s1(
    clean_rows: Sequence[Dict[str, Any]],
    *,
    fault_types: Sequence[str] = ("shift", "scale", "duplicate", "class_swap", "drop"),
    seed: int = 31,
    clean_control_fraction: float = 0.20,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Inject faults into S1 rows and return (injected_s1_rows, separate_fault_manifest_rows)."""
    rng = random.Random(seed)
    n_imgs = len(clean_rows)
    sorted_rows = sorted(clean_rows, key=lambda r: r["image_id"])

    n_clean_ctrl = int(round(n_imgs * clean_control_fraction))
    ctrl_indices = set(rng.sample(range(n_imgs), k=min(n_clean_ctrl, n_imgs)))

    active_types = [t for t in fault_types if t in FAULT_RATES]
    if not active_types:
        raise ValueError(f"No valid fault types in {fault_types}")

    # Collect eligible (row_idx, box_idx) across non-control images
    eligible_slots: List[Tuple[int, int]] = []
    for r_idx, row in enumerate(sorted_rows):
        if r_idx in ctrl_indices:
            continue
        for b_idx in range(len(row.get("boxes", []))):
            eligible_slots.append((r_idx, b_idx))

    rng.shuffle(eligible_slots)
    total_boxes_all = sum(len(r.get("boxes", [])) for r in sorted_rows)
    # Assign disjoint box slots to each requested fault type at exact target rates over total boxes
    slot_fault: Dict[Tuple[int, int], str] = {}
    cursor = 0
    for ftype in active_types:
        target_n = max(1, int(round(total_boxes_all * FAULT_RATES[ftype]))) if eligible_slots else 0
        end = min(len(eligible_slots), cursor + target_n)
        for slot in eligible_slots[cursor:end]:
            slot_fault[slot] = ftype
        cursor = end

    injected_s1: List[Dict[str, Any]] = []
    manifest_rows: List[Dict[str, Any]] = []

    for r_idx, orig_row in enumerate(sorted_rows):
        row = copy.deepcopy(orig_row)
        width = int(row["image_width"])
        height = int(row["image_height"])
        new_boxes: List[Dict[str, Any]] = []
        fault_events: List[Dict[str, Any]] = []
        existing_ids = {b["box_id"] for b in orig_row.get("boxes", [])}

        for b_idx, box in enumerate(orig_row.get("boxes", [])):
            ftype = slot_fault.get((r_idx, b_idx))
            if ftype is None:
                new_boxes.append(copy.deepcopy(box))
                continue

            if ftype == "drop":
                fault_events.append(
                    {
                        "fault_type": "drop",
                        "orig_box_id": box["box_id"],
                        "new_box_id": None,
                        "orig_class": box["class_name"],
                        "new_class": None,
                        "orig_xyxy": box["xyxy"],
                        "new_xyxy": None,
                    }
                )
                continue

            if ftype == "shift":
                shifted = _apply_shift(box["xyxy"], width, height, rng)
                if shifted is not None:
                    mod = copy.deepcopy(box)
                    mod["xyxy"] = shifted
                    new_boxes.append(mod)
                    fault_events.append(
                        {
                            "fault_type": "shift",
                            "orig_box_id": box["box_id"],
                            "new_box_id": mod["box_id"],
                            "orig_class": box["class_name"],
                            "new_class": mod["class_name"],
                            "orig_xyxy": box["xyxy"],
                            "new_xyxy": shifted,
                        }
                    )
                else:
                    new_boxes.append(copy.deepcopy(box))
                continue

            if ftype == "scale":
                scaled = _apply_scale(box["xyxy"], width, height, rng)
                if scaled is not None:
                    mod = copy.deepcopy(box)
                    mod["xyxy"] = scaled
                    new_boxes.append(mod)
                    fault_events.append(
                        {
                            "fault_type": "scale",
                            "orig_box_id": box["box_id"],
                            "new_box_id": mod["box_id"],
                            "orig_class": box["class_name"],
                            "new_class": mod["class_name"],
                            "orig_xyxy": box["xyxy"],
                            "new_xyxy": scaled,
                        }
                    )
                else:
                    new_boxes.append(copy.deepcopy(box))
                continue

            if ftype == "class_swap":
                swapped_cls = CONFUSING_CLASS_SWAP.get(box["class_name"], "car")
                mod = copy.deepcopy(box)
                mod["class_name"] = swapped_cls
                new_boxes.append(mod)
                fault_events.append(
                    {
                        "fault_type": "class_swap",
                        "orig_box_id": box["box_id"],
                        "new_box_id": mod["box_id"],
                        "orig_class": box["class_name"],
                        "new_class": swapped_cls,
                        "orig_xyxy": box["xyxy"],
                        "new_xyxy": box["xyxy"],
                    }
                )
                continue

            if ftype == "duplicate":
                # Keep original box AND append jittered duplicate with unique box_id and same pre_nms_count
                new_boxes.append(copy.deepcopy(box))
                dup_xyxy = _apply_duplicate(box["xyxy"], width, height, rng)
                if dup_xyxy is not None:
                    dup_id = f"{box['box_id']}:inj_dup"
                    suffix = 1
                    while dup_id in existing_ids:
                        dup_id = f"{box['box_id']}:inj_dup_{suffix}"
                        suffix += 1
                    existing_ids.add(dup_id)
                    dup_box = copy.deepcopy(box)
                    dup_box["box_id"] = dup_id
                    dup_box["xyxy"] = dup_xyxy
                    new_boxes.append(dup_box)
                    fault_events.append(
                        {
                            "fault_type": "duplicate",
                            "orig_box_id": box["box_id"],
                            "new_box_id": dup_id,
                            "orig_class": box["class_name"],
                            "new_class": dup_box["class_name"],
                            "orig_xyxy": box["xyxy"],
                            "new_xyxy": dup_xyxy,
                            "pre_nms_count_rule": "inherited_from_source_box",
                        }
                    )

        row["boxes"] = new_boxes
        check_schema(row, "s1_prediction", f"S1_injected/{row['image_id']}")
        check_boxes(row["boxes"], width, height, "box_id", f"S1_injected/{row['image_id']}")
        injected_s1.append(row)

        manifest_rows.append(
            {
                "image_id": row["image_id"],
                "is_clean_control": r_idx in ctrl_indices,
                "is_injected": len(fault_events) > 0,
                "n_orig_boxes": len(orig_row.get("boxes", [])),
                "n_injected_boxes": len(new_boxes),
                "n_faults": len(fault_events),
                "fault_types_present": sorted({e["fault_type"] for e in fault_events}),
                "faults": fault_events,
            }
        )

    return injected_s1, manifest_rows


def _run_autoqc_on_s1(rows: Sequence[Dict[str, Any]], rules: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        adapted = {
            "image_width": row["image_width"],
            "image_height": row["image_height"],
            "boxes": [
                {
                    "box_id": b["box_id"],
                    "xyxy": b["xyxy"],
                    "confidence": b["conf"],
                }
                for b in row.get("boxes", [])
            ],
        }
        out[row["image_id"]] = geometry_features(adapted, rules)
    return out


def _run_pal_score_cli(
    s1_path: Path,
    clc_params_path: Path,
    out_path: Path,
    pal_score_script: Path,
    pal_code_root: Optional[Path] = None,
    split_manifest: Optional[Path] = None,
    split: Optional[str] = None,
) -> List[Dict[str, Any]]:
    cmd = [
        sys.executable,
        "-X",
        "utf8",
        str(pal_score_script),
        str(s1_path),
        "--clc-params",
        str(clc_params_path),
        "--out",
        str(out_path),
        "--fail-on-unavailable",
    ]
    if split_manifest and split:
        cmd.extend(["--split-manifest", str(split_manifest), "--split", split])

    env = None
    cwd = None
    if pal_code_root is not None:
        import os

        env = os.environ.copy()
        env["PYTHONPATH"] = str(pal_code_root.resolve())
        cwd = str(pal_code_root.resolve())

    proc = subprocess.run(cmd, capture_output=True, text=True, env=env, cwd=cwd, check=False)
    if proc.returncode != 0:
        raise RuntimeError(
            f"pal_score.py failed (rc={proc.returncode}):\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
        )
    return load_rows(out_path)


def _evaluate_scenario(
    scenario_name: str,
    clean_s1: Sequence[Dict[str, Any]],
    clean_pal: Dict[str, Dict[str, Any]],
    clean_qc: Dict[str, Dict[str, Any]],
    inj_s1: Sequence[Dict[str, Any]],
    inj_pal: Dict[str, Dict[str, Any]],
    inj_qc: Dict[str, Dict[str, Any]],
    manifest_rows: Sequence[Dict[str, Any]],
    *,
    calib_qs_thr: float,
    calib_efp_thr: float,
    calib_box_ptp_thr: float,
) -> Dict[str, Any]:
    """Compute per-scenario box/image recall for AutoQC, PAL quality_score/p_tp, and Combined M31."""
    manifest_by_id = {m["image_id"]: m for m in manifest_rows}
    injected_imgs = [m["image_id"] for m in manifest_rows if m["is_injected"]]
    clean_imgs = [m["image_id"] for m in manifest_rows if not m["is_injected"]]

    def _autoqc_flagged_img(qc: Dict[str, Any]) -> bool:
        c = qc["counts"]
        return (c["duplicate_shape"] > 0) or (c["degenerate_shape"] > 0)

    def _autoqc_flagged_box(qc: Dict[str, Any], box_id: str) -> bool:
        b = qc["boxes"].get(box_id)
        if not b:
            return False
        return any(f in b["flags"] for f in ("duplicate_shape", "degenerate_shape"))

    def _pal_flagged_img(sc: Dict[str, Any]) -> bool:
        qs = sc.get("quality_score")
        efp = sc.get("expected_fp")
        if qs is None:
            return True  # Zero-detection image always flagged for review
        return (float(qs) <= calib_qs_thr) or (efp is not None and float(efp) >= calib_efp_thr)

    # 1. Image-level metrics (absolute Calib-locked thresholds)
    img_autoqc_hits = 0
    img_autoqc_delta_hits = 0
    img_pal_abs_hits = 0
    img_pal_delta_hits = 0
    img_combined_abs_hits = 0
    img_combined_delta_hits = 0

    for iid in injected_imgs:
        c_qc, i_qc = clean_qc[iid], inj_qc[iid]
        c_sc, i_sc = clean_pal[iid], inj_pal[iid]

        qc_abs = _autoqc_flagged_img(i_qc)
        qc_delta = (
            i_qc["health_score"] < c_qc["health_score"]
            or i_qc["counts"]["duplicate_shape"] > c_qc["counts"]["duplicate_shape"]
            or i_qc["counts"]["degenerate_shape"] > c_qc["counts"]["degenerate_shape"]
        )
        pal_abs = _pal_flagged_img(i_sc)
        c_qs, i_qs = c_sc.get("quality_score"), i_sc.get("quality_score")
        c_efp, i_efp = c_sc.get("expected_fp"), i_sc.get("expected_fp")
        pal_delta = (
            (c_qs is not None and i_qs is not None and float(i_qs) < float(c_qs) - 1e-6)
            or (c_efp is not None and i_efp is not None and float(i_efp) > float(c_efp) + 1e-6)
            or (c_qs is not None and i_qs is None)
        )

        img_autoqc_hits += int(qc_abs)
        img_autoqc_delta_hits += int(qc_delta)
        img_pal_abs_hits += int(pal_abs)
        img_pal_delta_hits += int(pal_delta)
        img_combined_abs_hits += int(qc_abs or pal_abs)
        img_combined_delta_hits += int(qc_delta or pal_delta)

    # Clean false-alarm rate on uninjected images (using exact same Calib-locked thresholds)
    fa_autoqc = sum(int(_autoqc_flagged_img(inj_qc[iid])) for iid in clean_imgs)
    fa_pal = sum(int(_pal_flagged_img(inj_pal[iid])) for iid in clean_imgs)
    fa_combined = sum(int(_autoqc_flagged_img(inj_qc[iid]) or _pal_flagged_img(inj_pal[iid])) for iid in clean_imgs)

    # 2. Box-level metrics on injected faults
    n_faults_total = 0
    box_autoqc_hits = 0
    box_pal_abs_hits = 0
    box_pal_delta_hits = 0
    box_combined_abs_hits = 0
    box_combined_delta_hits = 0

    for iid in injected_imgs:
        m = manifest_by_id[iid]
        c_box_ptp = {b["box_id"]: b["p_tp"] for b in clean_pal[iid].get("boxes", [])}
        i_box_ptp = {b["box_id"]: b["p_tp"] for b in inj_pal[iid].get("boxes", [])}
        c_qc, i_qc = clean_qc[iid], inj_qc[iid]

        for ev in m["faults"]:
            n_faults_total += 1
            new_bid = ev["new_box_id"]
            orig_bid = ev["orig_box_id"]
            if new_bid is None:
                # Dropped box cannot be flagged at box level by prediction-only scorers
                continue

            qc_hit = _autoqc_flagged_box(i_qc, new_bid)
            p_new = i_box_ptp.get(new_bid)
            p_old = c_box_ptp.get(orig_bid)
            pal_abs_hit = (p_new is not None) and (float(p_new) <= calib_box_ptp_thr)
            pal_delta_hit = (
                (p_new is not None and p_old is not None and float(p_new) < float(p_old) - 1e-6)
            )
            qc_new_flag = (
                qc_hit
                or (
                    set(i_qc["boxes"].get(new_bid, {}).get("flags", []))
                    - set(c_qc["boxes"].get(orig_bid, {}).get("flags", []))
                    != set()
                )
            )
            box_autoqc_hits += int(qc_hit)
            box_pal_abs_hits += int(pal_abs_hit)
            box_pal_delta_hits += int(pal_delta_hit)
            box_combined_abs_hits += int(qc_hit or pal_abs_hit)
            box_combined_delta_hits += int(qc_new_flag or pal_delta_hit)

    n_inj_imgs = max(1, len(injected_imgs))
    n_clean_imgs = max(1, len(clean_imgs))
    n_faults_denom = max(1, n_faults_total)

    return {
        "scenario": scenario_name,
        "n_injected_boxes": n_faults_total,
        "n_injected_images": len(injected_imgs),
        "n_clean_images": len(clean_imgs),
        "image_level": {
            "autoqc_abs_recall": round(img_autoqc_hits / n_inj_imgs, 4),
            "autoqc_delta_recall": round(img_autoqc_delta_hits / n_inj_imgs, 4),
            "pal_calib_thr_recall": round(img_pal_abs_hits / n_inj_imgs, 4),
            "pal_delta_recall": round(img_pal_delta_hits / n_inj_imgs, 4),
            "combined_calib_thr_recall": round(img_combined_abs_hits / n_inj_imgs, 4),
            "combined_delta_recall": round(img_combined_delta_hits / n_inj_imgs, 4),
            "clean_false_alarm_autoqc": round(fa_autoqc / n_clean_imgs, 4),
            "clean_false_alarm_pal": round(fa_pal / n_clean_imgs, 4),
            "clean_false_alarm_combined": round(fa_combined / n_clean_imgs, 4),
        },
        "box_level": {
            "autoqc_flag_recall": round(box_autoqc_hits / n_faults_denom, 4),
            "pal_calib_thr_recall": round(box_pal_abs_hits / n_faults_denom, 4),
            "pal_ptp_drop_recall": round(box_pal_delta_hits / n_faults_denom, 4),
            "combined_calib_thr_recall": round(box_combined_abs_hits / n_faults_denom, 4),
            "combined_delta_recall": round(box_combined_delta_hits / n_faults_denom, 4),
        },
    }


def _render_markdown_report(report: Dict[str, Any]) -> str:
    thr = report["calib_thresholds"]
    lines = [
        "# Báo cáo tiêm lỗi pre-label & kiểm tra khả năng bắt lỗi M31 (Bước 6.4 — v2.23)",
        "",
        f"- **Ngày chạy:** {report['generated_at_utc'][:10]}",
        f"- **Model chấm điểm:** `{report['estimator']['estimator_id']}` (`{report['estimator']['feature_mode']}`, round {report['estimator']['round_id']}, `calibration_status = uncalibrated`)",
        f"- **Tập đánh giá:** `test` (`{report['n_test_images']}` ảnh, giữ nguyên GT sạch; `seed = {report['seed']}`)",
        f"- **Xác minh tái lập điểm sạch của P3:** `matches_p3_clean_scores = {report['matches_p3_clean_scores']}`",
        f"- **Ngưỡng khóa trên Calib (`n = {thr['n_calib_images']}`, không tinh chỉnh trên Test):**",
        f"  - `quality_score` phân vị 15% trên Calib: `<= {thr['quality_score_p15']:.2f}`",
        f"  - `expected_fp` phân vị 85% trên Calib: `>= {thr['expected_fp_p85']:.3f}`",
        f"  - `p_tp` cấp box phân vị 15% trên Calib: `<= {thr['box_p_tp_p15']:.4f}`",
        "- **Quy tắc `pre_nms_count` cho box tiêm thêm (`duplicate`):** kế thừa `pre_nms_count` và `conf` từ box nguồn, gắn `box_id` mới `<orig_id>:inj_dup`.",
        "",
        "## 1. Bảng Recall bắt lỗi theo từng loại (so với bản sạch)",
        "",
        "| Loại lỗi (tỷ lệ tiêm) | Số box tiêm | Ảnh bị tiêm | Box Recall — AutoQC (`duplicate/degenerate`) | Box Recall — PAL `p_tp` giảm (`Δp_tp < 0`) | Img Recall — AutoQC mới (`Δhealth`) | Img Recall — PAL (`Δqs/Δefp`) | Img Recall — M31 gộp (ngưỡng Calib) | Báo nhầm trên ảnh sạch (AutoQC / PAL / Gộp) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for sc in report["scenarios"]:
        il = sc["image_level"]
        bl = sc["box_level"]
        lines.append(
            f"| `{sc['scenario']}` | {sc['n_injected_boxes']} | {sc['n_injected_images']} "
            f"| {bl['autoqc_flag_recall']*100:.1f}% | {bl['pal_ptp_drop_recall']*100:.1f}% "
            f"| {il['autoqc_delta_recall']*100:.1f}% | {il['pal_delta_recall']*100:.1f}% "
            f"| {il['combined_calib_thr_recall']*100:.1f}% "
            f"| {il['clean_false_alarm_autoqc']*100:.1f}% / {il['clean_false_alarm_pal']*100:.1f}% / {il['clean_false_alarm_combined']*100:.1f}% |"
        )

    lines.extend(
        [
            "",
            "## 2. Phân tích giới hạn thiết kế (trung thực theo Bước 6.4)",
            "",
            "1. **Box trùng (`duplicate`, 3%):** `AutoQC` (`duplicate_shape`, IoU > 0.85) phát hiện trực tiếp ở mức hình học với độ nhạy rất cao và tỷ lệ báo nhầm rất thấp trên ảnh sạch; đồng thời `expected_fp` của PAL tăng lên do thêm box thừa.",
            "2. **Sai lớp (`class_swap`, 5%):** CLC của PAL là hồi quy logistic **riêng theo từng lớp**, nên việc đổi lớp làm thay đổi `p_tp` ở các lớp có đường cong khác nhau (ví dụ `car ↔ truck`, `pedestrian ↔ rider`), nhưng những cặp dùng chung pooled fallback hoặc có độ tự tin rất cao sẽ ít đổi điểm.",
            "3. **Dịch box (`shift`, 5%) & Sai kích thước (`scale`, 5%):** Vì `pal_score` (CLC) chỉ đọc `(pre_nms_count, conf, class_name)` mà không chạy lại detector trên pixel ảnh, nên **chỉ thay đổi tọa độ không làm đổi `p_tp`**. `AutoQC` chỉ bắt được các ca co quá nhỏ (`degenerate_shape` / `small_box`) hoặc va chạm tạo trùng lặp. Để bắt lỗi lệch vị trí cần Visual Critic độc lập hoặc ObjectLab (dời sang 10/12 theo Q17).",
            "4. **Thiếu box (`drop`, 5%):** `quality_score` chỉ tính trên các box đang có (`100 · mean(p_tp)`), **không được thiết kế để phát hiện vật thể bị bỏ sót (FN)**. Việc xóa box đôi khi còn làm `quality_score` tăng nhẹ nếu box bị xóa có `p_tp` thấp. Phần đối chứng bằng ObjectLab (*overlooked* branch) sẽ chạy ngày 10/12 (Q17).",
            "",
        ]
    )
    return "\n".join(lines)


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Step 6.4 fault injection into S1 pre-labels and M31 recall evaluation.")
    parser.add_argument("--split-manifest", type=Path, required=True, help="Path to S3 split_manifest.jsonl.")
    parser.add_argument("--predictions", type=Path, required=True, help="Path to S1 predictions.jsonl.")
    parser.add_argument("--rules", type=Path, default=REPO_ROOT / "configs" / "rules_v1.json")
    parser.add_argument("--out-dir", type=Path, required=True, help="Output dir for injected S1 & separate fault manifests.")
    parser.add_argument("--seed", type=int, default=31)
    parser.add_argument("--clean-control-fraction", type=float, default=0.20)
    parser.add_argument("--split", default="test", help="Split to inject (default: test).")
    # Optional evaluation with P3 pal_score.py
    parser.add_argument("--evaluate", action="store_true", help="Run pal_score.py + AutoQC evaluation and write report.")
    parser.add_argument("--pal-score-script", type=Path, default=None, help="Path to tools/pal_score.py.")
    parser.add_argument("--pal-code-root", type=Path, default=None, help="PYTHONPATH root containing m31_core/pal.")
    parser.add_argument("--clc-params", type=Path, default=None, help="Path to clc_params_round1_count_conf.json.")
    parser.add_argument("--p3-clean-scores-meta", type=Path, default=None, help="Optional P3 clean scores .meta.json to cross-check SHA-256.")
    parser.add_argument("--report-json", type=Path, default=REPO_ROOT / "reports" / "m31_v223" / "fault_injection_round1.json")
    parser.add_argument("--report-md", type=Path, default=REPO_ROOT / "reports" / "m31_v223" / "fault_injection_round1.md")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    s3_rows = load_rows(args.split_manifest)
    target_ids = {r["image_id"] for r in s3_rows if r["split"] == args.split}
    calib_ids = {r["image_id"] for r in s3_rows if r["split"] == "calib"}

    all_s1 = load_rows(args.predictions)
    clean_target_s1 = sorted([r for r in all_s1 if r["image_id"] in target_ids], key=lambda r: r["image_id"])
    clean_calib_s1 = sorted([r for r in all_s1 if r["image_id"] in calib_ids], key=lambda r: r["image_id"])
    if not clean_target_s1:
        raise RuntimeError(f"No S1 rows found for split='{args.split}'")

    clean_s1_path = out_dir / f"s1_{args.split}_clean.jsonl"
    write_jsonl_lf(clean_s1_path, clean_target_s1)

    # Always generate the combined 5-fault injected pre-label bundle + separate manifest
    comb_s1, comb_manifest = inject_faults_into_s1(
        clean_target_s1,
        fault_types=("shift", "scale", "duplicate", "class_swap", "drop"),
        seed=args.seed,
        clean_control_fraction=args.clean_control_fraction,
    )
    comb_s1_path = out_dir / f"s1_{args.split}_injected_combined.jsonl"
    comb_manifest_path = out_dir / f"fault_manifest_{args.split}_combined.jsonl"
    write_jsonl_lf(comb_s1_path, comb_s1)
    write_jsonl_lf(comb_manifest_path, comb_manifest)

    if not args.evaluate:
        n_faults = sum(m["n_faults"] for m in comb_manifest)
        print(f"OK: generated combined injected S1 ({len(comb_s1)} images, {n_faults} faults) at {comb_s1_path}")
        return 0

    if not args.pal_score_script or not args.clc_params:
        raise ValueError("--evaluate requires --pal-score-script and --clc-params")

    rules = load_json(args.rules)

    # 1. Lock absolute score thresholds on Calib (zero tuning on Test)
    calib_s1_path = out_dir / "s1_calib_clean.jsonl"
    write_jsonl_lf(calib_s1_path, clean_calib_s1)
    calib_scores_path = out_dir / "scores_calib_clean.jsonl"
    calib_scores = _run_pal_score_cli(
        calib_s1_path,
        args.clc_params.resolve(),
        calib_scores_path,
        args.pal_score_script.resolve(),
        pal_code_root=args.pal_code_root,
    )
    calib_qs = [float(r["quality_score"]) for r in calib_scores if r.get("quality_score") is not None]
    calib_efp = [float(r["expected_fp"]) for r in calib_scores if r.get("expected_fp") is not None]
    calib_ptp = [
        float(b["p_tp"])
        for r in calib_scores
        for b in r.get("boxes", [])
        if b.get("p_tp") is not None
    ]
    calib_qs_p15 = float(np.percentile(calib_qs, 15))
    calib_efp_p85 = float(np.percentile(calib_efp, 85))
    calib_ptp_p15 = float(np.percentile(calib_ptp, 15))

    # 2. Score clean Test S1 and cross-check SHA-256 against P3's clean score meta if provided
    clean_scores_path = out_dir / f"scores_{args.split}_clean.jsonl"
    clean_scores_list = _run_pal_score_cli(
        clean_s1_path,
        args.clc_params.resolve(),
        clean_scores_path,
        args.pal_score_script.resolve(),
        pal_code_root=args.pal_code_root,
    )
    clean_pal_by_id = {r["image_id"]: r for r in clean_scores_list}
    clean_qc_by_id = _run_autoqc_on_s1(clean_target_s1, rules)

    matches_p3_clean = None
    if args.p3_clean_scores_meta and args.p3_clean_scores_meta.is_file():
        p3_meta = load_json(args.p3_clean_scores_meta)
        # Compare per-image quality_score & expected_fp exact numeric equality (row order may differ)
        p3_scores_file = args.p3_clean_scores_meta.with_name(
            args.p3_clean_scores_meta.name.replace(".meta.json", "")
        )
        if p3_scores_file.is_file():
            p3_by_id = {r["image_id"]: r for r in load_rows(p3_scores_file)}
            matches_p3_clean = (
                set(p3_by_id) == set(clean_pal_by_id)
                and all(
                    p3_by_id[iid]["quality_score"] == clean_pal_by_id[iid]["quality_score"]
                    and p3_by_id[iid]["expected_fp"] == clean_pal_by_id[iid]["expected_fp"]
                    for iid in clean_pal_by_id
                )
            )

    # 3. Evaluate 5 isolated single-fault scenarios + 1 combined scenario
    scenario_specs: List[Tuple[str, Tuple[str, ...], int]] = [
        ("shift", ("shift",), args.seed + 1),
        ("scale", ("scale",), args.seed + 2),
        ("duplicate", ("duplicate",), args.seed + 3),
        ("class_swap", ("class_swap",), args.seed + 4),
        ("drop", ("drop",), args.seed + 5),
        ("combined_all_5", ("shift", "scale", "duplicate", "class_swap", "drop"), args.seed),
    ]

    scenario_reports: List[Dict[str, Any]] = []
    for name, ftypes, sc_seed in scenario_specs:
        if name == "combined_all_5":
            sc_s1, sc_manifest = comb_s1, comb_manifest
            sc_s1_path = comb_s1_path
        else:
            sc_s1, sc_manifest = inject_faults_into_s1(
                clean_target_s1,
                fault_types=ftypes,
                seed=sc_seed,
                clean_control_fraction=args.clean_control_fraction,
            )
            sc_s1_path = out_dir / f"s1_{args.split}_injected_{name}.jsonl"
            write_jsonl_lf(sc_s1_path, sc_s1)
            write_jsonl_lf(out_dir / f"fault_manifest_{args.split}_{name}.jsonl", sc_manifest)

        sc_scores_path = out_dir / f"scores_{args.split}_injected_{name}.jsonl"
        sc_scores = _run_pal_score_cli(
            sc_s1_path,
            args.clc_params.resolve(),
            sc_scores_path,
            args.pal_score_script.resolve(),
            pal_code_root=args.pal_code_root,
        )
        sc_pal_by_id = {r["image_id"]: r for r in sc_scores}
        sc_qc_by_id = _run_autoqc_on_s1(sc_s1, rules)

        scenario_reports.append(
            _evaluate_scenario(
                name,
                clean_target_s1,
                clean_pal_by_id,
                clean_qc_by_id,
                sc_s1,
                sc_pal_by_id,
                sc_qc_by_id,
                sc_manifest,
                calib_qs_thr=calib_qs_p15,
                calib_efp_thr=calib_efp_p85,
                calib_box_ptp_thr=calib_ptp_p15,
            )
        )

    clc_meta = load_json(args.clc_params)
    final_report = {
        "schema_version": "m31.v223.fault_injection_report.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "seed": args.seed,
        "split": args.split,
        "n_test_images": len(clean_target_s1),
        "clean_control_fraction": args.clean_control_fraction,
        "fault_rates": FAULT_RATES,
        "pre_nms_count_rule_for_duplicate": "inherited_from_source_box",
        "estimator": {
            "estimator_id": clc_meta.get("estimator_id"),
            "feature_mode": clc_meta.get("feature_mode"),
            "round_id": clc_meta.get("round_id"),
            "clc_params_sha256": digest(args.clc_params),
        },
        "matches_p3_clean_scores": matches_p3_clean,
        "calib_thresholds": {
            "n_calib_images": len(calib_scores),
            "quality_score_p15": round(calib_qs_p15, 4),
            "expected_fp_p85": round(calib_efp_p85, 4),
            "box_p_tp_p15": round(calib_ptp_p15, 6),
        },
        "scenarios": scenario_reports,
        "hashes": {
            "split_manifest_sha256": digest(args.split_manifest),
            "predictions_sha256": digest(args.predictions),
            "combined_injected_s1_sha256": digest(comb_s1_path),
            "combined_fault_manifest_sha256": digest(comb_manifest_path),
        },
    }
    write_json_lf(args.report_json, final_report)
    args.report_md.parent.mkdir(parents=True, exist_ok=True)
    args.report_md.write_bytes((_render_markdown_report(final_report) + "\n").encode("utf-8"))

    print(f"OK: fault injection report written -> {args.report_json} & {args.report_md}")
    print(f"    matches_p3_clean_scores={matches_p3_clean}, calib_qs_p15={calib_qs_p15:.2f}, calib_efp_p85={calib_efp_p85:.3f}")
    for sc in scenario_reports:
        il, bl = sc["image_level"], sc["box_level"]
        print(
            f"  - {sc['scenario']:14s}: n_box={sc['n_injected_boxes']:4d} | "
            f"box_qc={bl['autoqc_flag_recall']*100:5.1f}% | box_pal_drop={bl['pal_ptp_drop_recall']*100:5.1f}% | "
            f"img_qc_d={il['autoqc_delta_recall']*100:5.1f}% | img_pal_d={il['pal_delta_recall']*100:5.1f}% | "
            f"img_comb_cal={il['combined_calib_thr_recall']*100:5.1f}% (clean FA={il['clean_false_alarm_combined']*100:4.1f}%)"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
