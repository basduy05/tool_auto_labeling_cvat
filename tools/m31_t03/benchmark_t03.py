"""Benchmark CLI for M31 T-03: smoke 20 & Tune 200 evaluation with T-02 manifests & T-05 adapter."""

from __future__ import annotations

import argparse
import csv
import json
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

import cv2
import numpy as np
from PIL import Image

from detector_adapter import BDD10_CLASSES, COCO7_FALLBACK_CLASSES, compute_file_sha256
from tools.m31_t03.detector_runner import DetectorSpec, FailClosedDetector
from tools.m31_t03.evaluator_coco import evaluate_dual_scope

ALLOWED_BENCHMARK_SPLITS = {"tune", "tune200", "smoke"}
FORBIDDEN_BENCHMARK_SPLITS = {"calib", "test", "pilot", "metatrain"}


def _resolve_existing_path(raw_path: str, *base_dirs: Path) -> Path:
    p = Path(raw_path)
    if p.is_file():
        return p
    for base in base_dirs:
        cand = base / raw_path
        if cand.is_file():
            return cand
    return p


def _probe_image_dimensions(img_path: Path) -> Tuple[int, int]:
    """Read (width, height) from actual image header without hardcoding dimensions."""
    try:
        with Image.open(img_path) as im:
            w, h = im.size
            if w > 0 and h > 0:
                return int(w), int(h)
    except Exception:
        pass
    img = cv2.imread(str(img_path))
    if img is None:
        raise ValueError(f"Failed to probe image dimensions for '{img_path}'.")
    h, w = img.shape[:2]
    return int(w), int(h)


def load_scope_config(scope_path: Path) -> Dict[str, Any]:
    """Load T-03/T-05 unified scope config keeping gt_aliases separate from pred_aliases_by_scope."""
    with open(scope_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)

    target_classes = [str(c).strip().lower() for c in data.get("target_classes", BDD10_CLASSES)]
    if not target_classes:
        raise ValueError(f"Scope file '{scope_path}' must define non-empty 'target_classes'.")

    common_block = data.get("common_scope") or {}
    common_classes = [
        str(c).strip().lower() for c in common_block.get("classes", COCO7_FALLBACK_CLASSES)
    ]

    raw_gt_aliases = data.get("gt_aliases") or data.get("aliases_to_target") or {}
    gt_aliases = {str(k).strip().lower(): str(v).strip().lower() for k, v in raw_gt_aliases.items()}

    raw_pred_aliases = data.get("pred_aliases_by_scope") or {}
    pred_aliases_by_scope: Dict[str, Dict[str, str]] = {}
    for s_id, amap in raw_pred_aliases.items():
        if isinstance(amap, dict):
            pred_aliases_by_scope[str(s_id)] = {
                str(k).strip().lower(): str(v).strip().lower() for k, v in amap.items()
            }

    return {
        "target_classes": target_classes,
        "common_classes": common_classes,
        "gt_aliases": gt_aliases,
        "pred_aliases_by_scope": pred_aliases_by_scope,
        "forbidden_pred_substitutions": data.get("forbidden_pred_substitutions", {}),
        "inference_defaults": data.get("inference_defaults", {}),
        "raw": data,
    }


def load_split_registry(registry_path: Path) -> Dict[str, str]:
    """Load image_id -> split mapping supporting T-02 list-of-dicts and legacy list-of-strings."""
    with open(registry_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)

    img_to_split: Dict[str, str] = {}
    if isinstance(data.get("image_to_split"), dict):
        for img_id, split in data["image_to_split"].items():
            img_to_split[str(img_id)] = str(split).strip().lower()
        return img_to_split

    splits_obj = data.get("splits") if isinstance(data.get("splits"), dict) else data
    for split_name, entries in splits_obj.items():
        if not isinstance(entries, list):
            continue
        norm_split = str(split_name).strip().lower()
        for entry in entries:
            if isinstance(entry, dict) and "image_id" in entry:
                img_to_split[str(entry["image_id"])] = norm_split
            elif isinstance(entry, str):
                img_to_split[entry] = norm_split
    return img_to_split


def load_split_subsets(registry_path: Path) -> Dict[str, List[str]]:
    """Extract ordered T-02 benchmark subsets (tune_benchmark_image_ids and smoke_image_ids)."""
    with open(registry_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    return {
        "tune_benchmark_ids": [str(x) for x in data.get("tune_benchmark_image_ids", [])],
        "smoke_ids": [str(x) for x in data.get("smoke_image_ids", [])],
    }


def _normalize_gt_box(gt: Dict[str, Any], gt_aliases: Dict[str, str]) -> Dict[str, Any]:
    raw_lbl = str(gt.get("label", gt.get("category", ""))).strip().lower()
    lbl = gt_aliases.get(raw_lbl, raw_lbl)
    if "box2d" in gt and isinstance(gt["box2d"], dict):
        b = gt["box2d"]
        box = [float(b["x1"]), float(b["y1"]), float(b["x2"]), float(b["y2"])]
    elif "xyxy" in gt:
        box = [float(v) for v in gt["xyxy"]]
    elif "bbox_xyxy" in gt:
        box = [float(v) for v in gt["bbox_xyxy"]]
    elif "box" in gt:
        box = [float(v) for v in gt["box"]]
    elif "bbox" in gt and len(gt["bbox"]) == 4:
        x, y, w, h = [float(v) for v in gt["bbox"]]
        box = [x, y, x + w, y + h]
    else:
        raise ValueError(f"GT annotation missing box coordinates: {gt}")
    return {"label": lbl, "raw_label": raw_lbl, "xyxy": box, "iscrowd": int(gt.get("iscrowd", 0))}


def _parse_bdd_gt_json(
    gt_path: Path,
    gt_aliases: Dict[str, str],
    expected_sha256: Optional[str] = None,
    verify_sha256: bool = True,
) -> List[Dict[str, Any]]:
    if not gt_path.is_file():
        raise FileNotFoundError(f"Missing BDD100K GT JSON file: '{gt_path}'.")
    if verify_sha256 and expected_sha256:
        actual = compute_file_sha256(gt_path)
        if actual.lower() != expected_sha256.strip().lower():
            raise ValueError(f"GT SHA-256 mismatch for '{gt_path}': expected {expected_sha256}, got {actual}.")
    data = json.loads(gt_path.read_text(encoding="utf-8"))
    gts: List[Dict[str, Any]] = []
    for frame in data.get("frames", []):
        for obj in frame.get("objects", []):
            if "box2d" in obj and isinstance(obj["box2d"], dict):
                gts.append(_normalize_gt_box(obj, gt_aliases))
    return gts


def load_manifest_records(
    manifest_path: Path,
    split_map: Optional[Dict[str, str]] = None,
    gt_aliases: Optional[Dict[str, str]] = None,
    verify_sha256: bool = True,
) -> List[Dict[str, Any]]:
    """Read T-02 manifest.jsonl / tune200_manifest.jsonl and resolve BDD100K 2018 GT JSONs."""
    split_map = split_map or {}
    gt_aliases = gt_aliases or {}
    records: List[Dict[str, Any]] = []
    base_candidates = (manifest_path.parent, manifest_path.parent.parent, Path.cwd())

    with open(manifest_path, "r", encoding="utf-8") as fh:
        for line in fh:
            text = line.strip()
            if not text:
                continue
            item = json.loads(text)
            img_id = str(item["image_id"])
            split = str(split_map.get(img_id, item.get("split", "unknown"))).strip().lower()
            raw_img_path = item.get("image_path") or item.get("file_path") or item.get("path")
            if not raw_img_path:
                raise ValueError(f"Manifest entry '{img_id}' missing image_path.")
            resolved_img = _resolve_existing_path(str(raw_img_path), *base_candidates)

            expected_img_sha = item.get("image_sha256")
            if verify_sha256 and expected_img_sha:
                if not resolved_img.is_file():
                    raise FileNotFoundError(f"Missing image '{resolved_img}' for '{img_id}'.")
                actual_sha = compute_file_sha256(resolved_img)
                if actual_sha.lower() != str(expected_img_sha).strip().lower():
                    raise ValueError(f"Image SHA-256 mismatch for '{img_id}': expected {expected_img_sha}, got {actual_sha}.")

            if "width" in item and "height" in item:
                width, height = int(item["width"]), int(item["height"])
            else:
                width, height = _probe_image_dimensions(resolved_img)

            if item.get("gt_json_path"):
                gt_path = _resolve_existing_path(str(item["gt_json_path"]), *base_candidates)
                norm_gts = _parse_bdd_gt_json(
                    gt_path,
                    gt_aliases=gt_aliases,
                    expected_sha256=item.get("gt_sha256"),
                    verify_sha256=verify_sha256,
                )
            else:
                raw_gts = item.get("annotations") or item.get("gt_boxes") or item.get("gt") or []
                norm_gts = [_normalize_gt_box(g, gt_aliases) for g in raw_gts]

            records.append({
                "image_id": img_id,
                "image_path": str(resolved_img),
                "image_sha256": expected_img_sha,
                "split": split,
                "scene_id": str(item.get("scene_id", "unknown")),
                "attributes": item.get("attributes") or {},
                "usage_status": str(item.get("usage_status", "exploratory")),
                "benchmark_tune": bool(item.get("benchmark_tune", False)),
                "benchmark_smoke": bool(item.get("benchmark_smoke", False)),
                "width": width,
                "height": height,
                "gt": norm_gts,
            })
    return records


def load_candidate_specs(candidates_path: Path) -> Tuple[List[DetectorSpec], int]:
    """Load candidate configurations and strictly enforce T-03 max-3 candidate limit."""
    with open(candidates_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    raw_list = data.get("candidates", [])
    if not raw_list:
        raise ValueError(f"No candidates listed in '{candidates_path}'.")
    if len(raw_list) > 3:
        raise ValueError(f"T-03 permits at most 3 candidate configurations; got {len(raw_list)}.")
    timebox_sec = int(data.get("timebox_seconds_per_candidate", 3600))
    specs = [DetectorSpec(**item) for item in raw_list]
    return specs, timebox_sec


def validate_benchmark_split(split: str) -> str:
    """Enforce zero-leakage rule: block benchmark on Calib, Test, Pilot, or MetaTrain."""
    norm = str(split).strip().lower()
    if norm in FORBIDDEN_BENCHMARK_SPLITS or norm not in ALLOWED_BENCHMARK_SPLITS:
        raise ValueError(
            f"LEAKAGE GUARD: Split '{split}' is forbidden for detector benchmarking/selection. "
            f"Allowed benchmark splits: {sorted(ALLOWED_BENCHMARK_SPLITS)}."
        )
    return norm


def _select_benchmark_records(
    all_records: List[Dict[str, Any]],
    norm_split: str,
    subsets: Dict[str, List[str]],
    smoke_limit: int,
) -> List[Dict[str, Any]]:
    tune_pool = [r for r in all_records if r["split"] == "tune"]
    if not tune_pool:
        raise ValueError("No images found with split == 'tune' in manifest.")

    tune_id_set = set(subsets.get("tune_benchmark_ids", []))
    smoke_id_order = subsets.get("smoke_ids", [])

    if norm_split in ("tune", "tune200") and tune_id_set:
        selected = [r for r in tune_pool if r["image_id"] in tune_id_set]
    elif norm_split == "smoke":
        if smoke_id_order:
            by_id = {r["image_id"]: r for r in tune_pool}
            selected = [by_id[i] for i in smoke_id_order if i in by_id]
        else:
            selected = [r for r in tune_pool if r.get("benchmark_smoke")] or tune_pool[:20]
    else:
        selected = tune_pool

    if not selected:
        raise ValueError(f"No matching benchmark records selected for split '{norm_split}'.")

    if smoke_limit > 0:
        if smoke_id_order:
            smoke_set = set(smoke_id_order)
            smoke_first = [r for r in selected if r["image_id"] in smoke_set]
            rest = [r for r in selected if r["image_id"] not in smoke_set]
            selected = (smoke_first + rest)[:smoke_limit]
        else:
            flagged = [r for r in selected if r.get("benchmark_smoke")]
            rest = [r for r in selected if not r.get("benchmark_smoke")]
            selected = (flagged + rest)[:smoke_limit]

    return selected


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
    verify_sha256: bool = True,
    model_loader: Optional[Callable[[Path, DetectorSpec], Any]] = None,
) -> Dict[str, Any]:
    """Execute T-03 benchmark on Tune200 / Smoke 20 and emit CSV, manifest, and scope reports."""
    norm_split = validate_benchmark_split(split)
    scope_cfg = load_scope_config(scope_path)
    target_classes = scope_cfg["target_classes"]
    scope_common_classes = scope_cfg["common_classes"]
    gt_aliases = scope_cfg["gt_aliases"]
    pred_aliases_by_scope = scope_cfg["pred_aliases_by_scope"]

    split_map = load_split_registry(split_registry_path)
    subsets = load_split_subsets(split_registry_path)
    all_records = load_manifest_records(
        manifest_path,
        split_map=split_map,
        gt_aliases=gt_aliases,
        verify_sha256=verify_sha256,
    )
    split_records = _select_benchmark_records(all_records, norm_split, subsets, smoke_limit)

    specs, default_timebox = load_candidate_specs(candidates_path)
    timebox_sec = timebox_override_sec if timebox_override_sec is not None else default_timebox

    output_dir.mkdir(parents=True, exist_ok=True)
    gts_by_img = {r["image_id"]: r["gt"] for r in split_records}

    candidate_runs: List[Dict[str, Any]] = []
    manifest_entries: Dict[str, Any] = {}

    for spec in specs:
        t_cand_start = time.perf_counter()
        resolved_scope_id = (
            spec.scope_id
            if spec.scope_id in ("bdd10", "coco7_bdd10_fallback")
            else ("bdd10" if spec.scope_kind in ("bdd10", "bdd10_full") else "coco7_bdd10_fallback")
        )
        effective_pred_aliases = dict(pred_aliases_by_scope.get(resolved_scope_id, {}))
        if spec.pred_aliases:
            effective_pred_aliases.update({str(k).lower(): str(v).lower() for k, v in spec.pred_aliases.items()})

        try:
            detector = FailClosedDetector(
                spec=spec,
                target_classes=target_classes,
                pred_aliases=effective_pred_aliases,
                model_loader=model_loader,
            )
        except Exception as exc:
            manifest_entries[spec.candidate_id] = {
                "candidate_id": spec.candidate_id,
                "family": spec.family,
                "model_requested": spec.weights_path,
                "scope_id": resolved_scope_id,
                "train_data_provenance": spec.train_data_provenance,
                "usage_status": spec.usage_status,
                "status": "unavailable",
                "error": str(exc),
            }
            candidate_runs.append({
                "spec": spec,
                "status": "unavailable",
                "error": str(exc),
                "detector": None,
                "run_results": [],
                "warmup_ms": None,
            })
            continue

        # Warm-up 1 pass before timed per-image benchmark (O01 warm-up separation)
        warmup_ms = None
        if split_records:
            try:
                warm = detector.predict_image(
                    image_path=Path(split_records[0]["image_path"]),
                    image_id=split_records[0]["image_id"],
                    split=norm_split,
                    scene_id=split_records[0]["scene_id"],
                    image_sha256=split_records[0].get("image_sha256"),
                )
                warmup_ms = warm.prediction["latency_ms"]
            except Exception:
                warmup_ms = None

        run_results = []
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
                    image_sha256=rec.get("image_sha256"),
                )
                run_results.append(out)
            except Exception as exc:
                pred_error = str(exc)
                break

        elapsed_sec = round(time.perf_counter() - t_cand_start, 3)
        if timed_out or pred_error is not None:
            manifest_entries[spec.candidate_id] = {
                **detector.build_manifest(),
                "status": "unavailable",
                "error": pred_error,
                "warmup_ms": warmup_ms,
                "elapsed_sec": elapsed_sec,
            }
            candidate_runs.append({
                "spec": spec,
                "status": "unavailable",
                "error": pred_error,
                "detector": detector,
                "run_results": run_results,
                "warmup_ms": warmup_ms,
            })
            continue

        manifest_entries[spec.candidate_id] = {
            **detector.build_manifest(),
            "status": "verified",
            "warmup_ms": warmup_ms,
            "elapsed_sec": elapsed_sec,
        }

        pred_cache_path = output_dir / f"tune_predictions_{spec.candidate_id}.jsonl"
        with open(pred_cache_path, "w", encoding="utf-8") as pfh:
            for res in run_results:
                pfh.write(json.dumps(res.prediction, ensure_ascii=False) + "\n")

        candidate_runs.append({
            "spec": spec,
            "status": "verified",
            "error": None,
            "detector": detector,
            "run_results": run_results,
            "warmup_ms": warmup_ms,
            "elapsed_sec": elapsed_sec,
        })

    verified_runs = [run for run in candidate_runs if run["status"] == "verified"]
    if verified_runs:
        common_set = set(verified_runs[0]["detector"].supported_target_classes)
        for run in verified_runs[1:]:
            common_set &= set(run["detector"].supported_target_classes)
        common_classes = [c for c in target_classes if c in common_set]
        if not common_classes:
            common_classes = [c for c in scope_common_classes if c in common_set]
    else:
        common_classes = []

    csv_rows: List[Dict[str, Any]] = []
    scope_report_candidates: Dict[str, Any] = {}

    for run in candidate_runs:
        spec = run["spec"]
        if run["status"] != "verified":
            csv_rows.append({
                "candidate_id": spec.candidate_id,
                "family": spec.family,
                "status": "unavailable",
                "scope_id": spec.scope_id or "",
                "scope_view": "none",
                "num_images": len(split_records),
                "eval_classes_count": 0,
                "zero_gt_classes": "",
                "ap50_pct": "",
                "ap50_95_pct": "",
                "tp": "",
                "fp": "",
                "fn": "",
                "precision_pct": "",
                "recall_pct": "",
                "f1_pct": "",
                "edit_units_total": "",
                "edit_units_per_img": "",
                "zero_box_images": "",
                "warmup_ms": run.get("warmup_ms") or "",
                "latency_mean_ms": "",
                "latency_p50_ms": "",
                "latency_p95_ms": "",
                "rss_peak_mb": "",
                "gpu_vram_peak_mb": "N/A",
                "elapsed_sec": "",
                "usage_status": spec.usage_status,
                "error": run["error"],
            })
            continue

        detector = run["detector"]
        run_results = run["run_results"]
        preds_by_img = {res.prediction["image_id"]: res.prediction["boxes"] for res in run_results}
        latencies = [res.prediction["latency_ms"] for res in run_results if res.prediction["latency_ms"] is not None]
        rss_vals = [res.rss_mb for res in run_results if res.rss_mb is not None]
        zero_box_count = sum(1 for res in run_results if res.total_box_count == 0)

        lat_mean = round(float(np.mean(latencies)), 2) if latencies else 0.0
        lat_p50 = round(float(np.percentile(latencies, 50)), 2) if latencies else 0.0
        lat_p95 = round(float(np.percentile(latencies, 95)), 2) if latencies else 0.0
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
        scope_report_candidates[spec.candidate_id] = {
            "scope_id": detector.scope_id,
            "scope_mode": "bdd10_full" if not dual["has_scope_gap"] else "coco_fallback_with_gap",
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
                "scope_id": detector.scope_id,
                "scope_view": view_name,
                "num_images": metrics["num_images"],
                "eval_classes_count": len(metrics["eval_classes"]),
                "zero_gt_classes": ",".join(metrics["zero_gt_classes"]),
                "ap50_pct": metrics["ap50_pct"] if metrics["ap50_pct"] is not None else "N/A",
                "ap50_95_pct": metrics["ap50_95_pct"] if metrics["ap50_95_pct"] is not None else "N/A",
                "tp": metrics["tp"],
                "fp": metrics["fp"],
                "fn": metrics["fn"],
                "precision_pct": metrics["precision_pct"],
                "recall_pct": metrics["recall_pct"],
                "f1_pct": metrics["f1_pct"],
                "edit_units_total": metrics["edit_units"]["total_edit_units"],
                "edit_units_per_img": metrics["edit_units"]["mean_edit_units_per_image"],
                "zero_box_images": zero_box_count,
                "warmup_ms": run.get("warmup_ms") or "",
                "latency_mean_ms": lat_mean,
                "latency_p50_ms": lat_p50,
                "latency_p95_ms": lat_p95,
                "rss_peak_mb": rss_peak,
                "gpu_vram_peak_mb": "N/A",
                "elapsed_sec": run["elapsed_sec"],
                "usage_status": spec.usage_status,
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
        "schema_version": "m31.detector_manifest.v1",
        "split_evaluated": norm_split,
        "num_images_evaluated": len(split_records),
        "smoke_limit": smoke_limit,
        "candidates": manifest_entries,
    }
    manifest_out_path = output_dir / "detector_manifest.json"
    with open(manifest_out_path, "w", encoding="utf-8") as mfh:
        json.dump(manifest_out, mfh, indent=2, ensure_ascii=False)

    scope_out = {
        "schema_version": "m31.scope.v1",
        "target_classes": target_classes,
        "common_intersection_classes": common_classes,
        "gt_aliases": gt_aliases,
        "pred_aliases_by_scope": pred_aliases_by_scope,
        "forbidden_pred_substitutions": scope_cfg["forbidden_pred_substitutions"],
        "candidates": scope_report_candidates,
        "final_qc_policy": "Final Pilot & QC labels MUST cover all 10 BDD10 classes; unsupported detector classes require explicit gap logging and manual completion.",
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
    parser.add_argument("--manifest", type=Path, required=True, help="Path to T-02 tune200_manifest.jsonl / manifest.jsonl")
    parser.add_argument("--split-registry", type=Path, required=True, help="Path to T-02 data/split_registry.json")
    parser.add_argument("--scope", type=Path, required=True, help="Path to configs/m31/scope_bdd10.json")
    parser.add_argument("--candidates", type=Path, required=True, help="Path to candidates config JSON (max 3)")
    parser.add_argument("--output-dir", type=Path, default=Path("reports/m31_t03"), help="Output directory")
    parser.add_argument("--split", type=str, default="tune", help="Only 'tune', 'tune200', or 'smoke' allowed")
    parser.add_argument("--smoke", type=int, default=0, help="If >0, limit to N smoke images")
    parser.add_argument("--timebox-sec", type=int, default=None, help="Override per-candidate timebox (seconds)")
    parser.add_argument("--iou-thresh", type=float, default=0.50, help="IoU threshold for matching & edit-units")
    parser.add_argument("--no-verify-sha256", action="store_true", help="Skip input image/GT SHA-256 verification")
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
        verify_sha256=not args.no_verify_sha256,
    )
    print(json.dumps({
        "benchmark_csv": result["benchmark_csv"],
        "detector_manifest": result["detector_manifest"],
        "scope_json": result["scope_json"],
        "common_classes": result["common_classes"],
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
