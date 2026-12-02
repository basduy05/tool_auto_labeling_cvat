"""Benchmark CLI for M31 T-03: smoke 20 or Tune 200 evaluation with dual-scope COCOeval."""

from __future__ import annotations

import argparse
import csv
import json
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

from tools.m31_t03.detector_runner import DetectorSpec, FailClosedDetector
from tools.m31_t03.evaluator_coco import evaluate_dual_scope

ALLOWED_BENCHMARK_SPLITS = {"tune"}
FORBIDDEN_BENCHMARK_SPLITS = {"calib", "test", "pilot"}


def load_scope_config(scope_path: Path) -> Tuple[List[str], Dict[str, str]]:
    """Load target classes and label alias mapping from scope.json."""
    with open(scope_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    target_classes = [str(c).strip().lower() for c in data.get("target_classes", [])]
    if not target_classes:
        raise ValueError(f"Scope file '{scope_path}' must define non-empty 'target_classes'.")
    aliases = {
        str(k).strip().lower(): str(v).strip().lower()
        for k, v in data.get("aliases_to_target", {}).items()
    }
    return target_classes, aliases


def load_split_registry(registry_path: Path) -> Dict[str, str]:
    """Load image_id -> split mapping from T-02 split_registry.json."""
    with open(registry_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)

    img_to_split: Dict[str, str] = {}
    if isinstance(data.get("image_to_split"), dict):
        for img_id, split in data["image_to_split"].items():
            img_to_split[str(img_id)] = str(split).strip().lower()
        return img_to_split

    splits_obj = data.get("splits") if isinstance(data.get("splits"), dict) else data
    for split_name, ids in splits_obj.items():
        if isinstance(ids, list):
            norm_split = str(split_name).strip().lower()
            for img_id in ids:
                img_to_split[str(img_id)] = norm_split
    return img_to_split


def _normalize_gt_box(gt: Dict[str, Any], aliases: Dict[str, str]) -> Dict[str, Any]:
    raw_lbl = str(gt.get("label", gt.get("category", ""))).strip().lower()
    lbl = aliases.get(raw_lbl, raw_lbl)
    if "bbox_xyxy" in gt:
        box = [float(v) for v in gt["bbox_xyxy"]]
    elif "box" in gt:
        box = [float(v) for v in gt["box"]]
    elif "bbox" in gt and len(gt["bbox"]) == 4:
        x, y, w, h = [float(v) for v in gt["bbox"]]
        box = [x, y, x + w, y + h]
    else:
        raise ValueError(f"GT annotation missing bbox_xyxy/box/bbox: {gt}")
    return {"label": lbl, "bbox_xyxy": box, "iscrowd": int(gt.get("iscrowd", 0))}


def load_manifest_records(
    manifest_path: Path,
    split_map: Optional[Dict[str, str]] = None,
    aliases: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """Read T-02 manifest.jsonl records and attach canonical split and GT boxes."""
    split_map = split_map or {}
    aliases = aliases or {}
    records: List[Dict[str, Any]] = []

    with open(manifest_path, "r", encoding="utf-8") as fh:
        for line in fh:
            text = line.strip()
            if not text:
                continue
            item = json.loads(text)
            img_id = str(item["image_id"])
            split = str(split_map.get(img_id, item.get("split", "unknown"))).strip().lower()
            raw_path = item.get("image_path") or item.get("file_path") or item.get("path")
            if not raw_path:
                raise ValueError(f"Manifest entry '{img_id}' missing image_path.")
            raw_gts = item.get("annotations") or item.get("gt_boxes") or item.get("gt") or []
            norm_gts = [_normalize_gt_box(g, aliases) for g in raw_gts]
            records.append({
                "image_id": img_id,
                "image_path": str(raw_path),
                "split": split,
                "scene_id": str(item.get("scene_id", "unknown")),
                "width": int(item.get("width", 1280)),
                "height": int(item.get("height", 720)),
                "gt": norm_gts,
            })
    return records


def load_candidate_specs(candidates_path: Path) -> Tuple[List[DetectorSpec], int]:
    """Load candidate configurations and enforce T-03 max-3 candidate limit."""
    with open(candidates_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    raw_list = data.get("candidates", [])
    if not raw_list:
        raise ValueError(f"No candidates listed in '{candidates_path}'.")
    if len(raw_list) > 3:
        raise ValueError(
            f"T-03 permits at most 3 candidate configurations; got {len(raw_list)}."
        )
    timebox_sec = int(data.get("timebox_seconds_per_candidate", 3600))
    specs = [DetectorSpec(**item) for item in raw_list]
    return specs, timebox_sec


def validate_benchmark_split(split: str) -> str:
    """Enforce zero-leakage rule: never benchmark or select models on Calib/Test/Pilot."""
    norm = str(split).strip().lower()
    if norm in FORBIDDEN_BENCHMARK_SPLITS or norm not in ALLOWED_BENCHMARK_SPLITS:
        raise ValueError(
            f"LEAKAGE GUARD: Split '{split}' is forbidden for detector selection. "
            f"Allowed benchmark splits: {sorted(ALLOWED_BENCHMARK_SPLITS)}."
        )
    return norm


def run_benchmark(
    manifest_path: Path,
    split_registry_path: Path,
    scope_path: Path,
    candidates_path: Path,
    output_dir: Path,
    split: str = "tune",
    smoke_limit: int = 0,
    timebox_override_sec: Optional[int] = None,
    iou_thresh: float = 0.50,
    model_loader: Optional[Callable[[Path, DetectorSpec], Any]] = None,
) -> Dict[str, Any]:
    """Execute T-03 benchmark on Tune split (or smoke subset) and emit benchmark artifacts."""
    norm_split = validate_benchmark_split(split)
    target_classes, aliases = load_scope_config(scope_path)
    split_map = load_split_registry(split_registry_path)
    all_records = load_manifest_records(manifest_path, split_map=split_map, aliases=aliases)

    split_records = [r for r in all_records if r["split"] == norm_split]
    if not split_records:
        raise ValueError(f"No images found for split '{norm_split}' in manifest.")
    if smoke_limit > 0:
        split_records = split_records[:smoke_limit]

    specs, default_timebox = load_candidate_specs(candidates_path)
    timebox_sec = timebox_override_sec if timebox_override_sec is not None else default_timebox

    output_dir.mkdir(parents=True, exist_ok=True)
    gts_by_img = {r["image_id"]: r["gt"] for r in split_records}

    candidate_runs: List[Dict[str, Any]] = []
    manifest_entries: Dict[str, Any] = {}

    for spec in specs:
        t_cand_start = time.perf_counter()
        try:
            detector = FailClosedDetector(
                spec=spec,
                target_classes=target_classes,
                aliases_to_target=aliases,
                model_loader=model_loader,
            )
        except Exception as exc:
            manifest_entries[spec.candidate_id] = {
                "candidate_id": spec.candidate_id,
                "family": spec.family,
                "model_requested": spec.weights_path,
                "status": "unavailable",
                "error": str(exc),
            }
            candidate_runs.append({
                "spec": spec,
                "status": "unavailable",
                "error": str(exc),
                "detector": None,
                "records": [],
            })
            continue

        manifest_entries[spec.candidate_id] = {
            **detector.build_manifest(),
            "status": "verified",
        }

        inf_records = []
        timed_out = False
        pred_error: Optional[str] = None
        for rec in split_records:
            if (time.perf_counter() - t_cand_start) > timebox_sec:
                timed_out = True
                pred_error = f"Exceeded timebox of {timebox_sec}s"
                break
            try:
                out = detector.predict_image(
                    image_path=Path(rec["image_path"]),
                    image_id=rec["image_id"],
                    split=norm_split,
                    scene_id=rec["scene_id"],
                )
                inf_records.append(out)
            except Exception as exc:
                pred_error = str(exc)
                break

        if timed_out or pred_error is not None:
            manifest_entries[spec.candidate_id]["status"] = "unavailable"
            manifest_entries[spec.candidate_id]["error"] = pred_error
            candidate_runs.append({
                "spec": spec,
                "status": "unavailable",
                "error": pred_error,
                "detector": detector,
                "records": inf_records,
            })
            continue

        # Save cached tune predictions for auditability
        pred_cache_path = output_dir / f"tune_predictions_{spec.candidate_id}.jsonl"
        with open(pred_cache_path, "w", encoding="utf-8") as pfh:
            for out in inf_records:
                pfh.write(json.dumps(out.to_dict(), ensure_ascii=False) + "\n")

        candidate_runs.append({
            "spec": spec,
            "status": "verified",
            "error": None,
            "detector": detector,
            "records": inf_records,
            "elapsed_sec": round(time.perf_counter() - t_cand_start, 3),
        })

    # Compute common scope intersection across all verified candidates
    verified_runs = [run for run in candidate_runs if run["status"] == "verified"]
    if verified_runs:
        common_set = set(verified_runs[0]["detector"].supported_target_classes)
        for run in verified_runs[1:]:
            common_set &= set(run["detector"].supported_target_classes)
        common_classes = [c for c in target_classes if c in common_set]
    else:
        common_classes = []

    csv_rows: List[Dict[str, Any]] = []
    scope_report_candidates: Dict[str, Any] = {}
    detailed_reports: Dict[str, Any] = {}

    for run in candidate_runs:
        spec = run["spec"]
        if run["status"] != "verified":
            csv_rows.append({
                "candidate_id": spec.candidate_id,
                "family": spec.family,
                "status": "unavailable",
                "scope_view": "none",
                "num_images": len(split_records),
                "eval_classes_count": 0,
                "ap50": "",
                "ap50_95": "",
                "tp": "",
                "fp": "",
                "fn": "",
                "precision": "",
                "recall": "",
                "f1": "",
                "edit_units_total": "",
                "edit_units_per_img": "",
                "zero_box_images": "",
                "latency_mean_ms": "",
                "latency_p50_ms": "",
                "latency_p95_ms": "",
                "rss_peak_mb": "",
                "error": run["error"],
            })
            continue

        detector = run["detector"]
        inf_records = run["records"]
        preds_by_img = {r.image_id: r.detections for r in inf_records}
        latencies = [r.inference_ms for r in inf_records]
        rss_vals = [r.rss_mb for r in inf_records if r.rss_mb is not None]
        zero_box_count = sum(1 for r in inf_records if r.num_detections == 0)

        lat_mean = round(float(np.mean(latencies)), 3) if latencies else 0.0
        lat_p50 = round(float(np.percentile(latencies, 50)), 3) if latencies else 0.0
        lat_p95 = round(float(np.percentile(latencies, 95)), 3) if latencies else 0.0
        rss_peak: Any = round(max(rss_vals), 2) if rss_vals else "N/A"

        dual = evaluate_dual_scope(
            images_meta=split_records,
            preds_by_img=preds_by_img,
            gts_by_img=gts_by_img,
            target_classes=target_classes,
            supported_classes=detector.supported_target_classes,
            common_classes=common_classes,
            iou_thresh=iou_thresh,
        )
        detailed_reports[spec.candidate_id] = dual
        scope_report_candidates[spec.candidate_id] = {
            "supported_classes": dual["supported_classes"],
            "unsupported_classes": dual["unsupported_classes"],
            "has_scope_gap": dual["has_scope_gap"],
        }

        for view_name, metrics in (("common_scope", dual["common_scope"]), ("full_10_scope", dual["full_scope"])):
            if metrics is None:
                continue
            csv_rows.append({
                "candidate_id": spec.candidate_id,
                "family": spec.family,
                "status": "verified",
                "scope_view": view_name,
                "num_images": metrics["num_images"],
                "eval_classes_count": len(metrics["eval_classes"]),
                "ap50": metrics["ap50"] if metrics["ap50"] is not None else "N/A",
                "ap50_95": metrics["ap50_95"] if metrics["ap50_95"] is not None else "N/A",
                "tp": metrics["tp"],
                "fp": metrics["fp"],
                "fn": metrics["fn"],
                "precision": metrics["precision"],
                "recall": metrics["recall"],
                "f1": metrics["f1"],
                "edit_units_total": metrics["edit_units"]["total_edit_units"],
                "edit_units_per_img": metrics["edit_units"]["mean_edit_units_per_image"],
                "zero_box_images": zero_box_count,
                "latency_mean_ms": lat_mean,
                "latency_p50_ms": lat_p50,
                "latency_p95_ms": lat_p95,
                "rss_peak_mb": rss_peak,
                "error": "",
            })

        breakdown_path = output_dir / f"breakdown_{spec.candidate_id}.json"
        with open(breakdown_path, "w", encoding="utf-8") as bfh:
            json.dump(dual, bfh, indent=2, ensure_ascii=False)

    csv_path = output_dir / "detector_benchmark.csv"
    if csv_rows:
        fieldnames = list(csv_rows[0].keys())
        with open(csv_path, "w", newline="", encoding="utf-8") as cfh:
            writer = csv.DictWriter(cfh, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(csv_rows)

    manifest_out = {
        "split_evaluated": norm_split,
        "num_images_evaluated": len(split_records),
        "smoke_limit": smoke_limit,
        "candidates": manifest_entries,
    }
    manifest_out_path = output_dir / "detector_manifest.json"
    with open(manifest_out_path, "w", encoding="utf-8") as mfh:
        json.dump(manifest_out, mfh, indent=2, ensure_ascii=False)

    scope_out = {
        "target_classes": target_classes,
        "common_intersection_classes": common_classes,
        "candidates": scope_report_candidates,
        "final_qc_policy": "All 10 target classes must be present in final Pilot/QC labels; unsupported detector classes require explicit gap logging and manual completion.",
    }
    scope_out_path = output_dir / "scope.json"
    with open(scope_out_path, "w", encoding="utf-8") as sfh:
        json.dump(scope_out, sfh, indent=2, ensure_ascii=False)

    return {
        "benchmark_csv": str(csv_path),
        "detector_manifest": str(manifest_out_path),
        "scope_json": str(scope_out_path),
        "common_classes": common_classes,
        "rows": csv_rows,
    }


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(description="M31 T-03 Detector Benchmark CLI")
    parser.add_argument("--manifest", type=Path, required=True, help="Path to T-02 data/manifest.jsonl")
    parser.add_argument("--split-registry", type=Path, required=True, help="Path to T-02 data/split_registry.json")
    parser.add_argument("--scope", type=Path, required=True, help="Path to scope.json")
    parser.add_argument("--candidates", type=Path, required=True, help="Path to candidates config JSON (max 3)")
    parser.add_argument("--output-dir", type=Path, default=Path("reports/m31_t03"), help="Output directory")
    parser.add_argument("--split", type=str, default="tune", help="Only 'tune' is allowed for selection")
    parser.add_argument("--smoke", type=int, default=0, help="If >0, limit to first N Tune images")
    parser.add_argument("--timebox-sec", type=int, default=None, help="Override per-candidate timebox (seconds)")
    parser.add_argument("--iou-thresh", type=float, default=0.50, help="IoU threshold for TP/FP/FN & edit proxy")
    args = parser.parse_args(argv)

    result = run_benchmark(
        manifest_path=args.manifest,
        split_registry_path=args.split_registry,
        scope_path=args.scope,
        candidates_path=args.candidates,
        output_dir=args.output_dir,
        split=args.split,
        smoke_limit=args.smoke,
        timebox_override_sec=args.timebox_sec,
        iou_thresh=args.iou_thresh,
    )
    print(json.dumps({
        "benchmark_csv": result["benchmark_csv"],
        "detector_manifest": result["detector_manifest"],
        "scope_json": result["scope_json"],
        "common_classes": result["common_classes"],
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
