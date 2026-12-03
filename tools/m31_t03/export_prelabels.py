"""Resumable prelabels exporter across 4 development splits using locked selection.json & m31.prediction.v1."""

from __future__ import annotations

import argparse
import csv
import json
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

from detector_adapter import compute_file_sha256
from m31_core.guards import GroundTruthForbiddenError, reject_ground_truth, validate_normalized_prediction
from tools.m31_t03.benchmark_t03 import _resolve_existing_path, load_scope_config, load_split_registry
from tools.m31_t03.detector_runner import DetectorSpec, FailClosedDetector

DEFAULT_SPLITS = ("metatrain", "tune", "calib", "test")
FORBIDDEN_EXPORT_SPLITS = {"pilot"}
FORBIDDEN_GT_INFERENCE_FIELDS = ("gt_json_path", "gt_sha256", "annotations")

LOG_FIELDS = [
    "split",
    "image_id",
    "image_hash",
    "scene_id",
    "candidate_id",
    "model_resolved",
    "weights_sha256",
    "scope_id",
    "status",
    "total_box_count",
    "supported_box_count",
    "latency_ms",
    "rss_mb",
    "error",
]


def load_selection_config(selection_path: Path) -> DetectorSpec:
    """Load frozen detector identity & T-05 inference parameters from selection.json."""
    with open(selection_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    selected = data.get("selected_detector") or data
    inf_cfg = selected.get("inference_config") or {}
    primary_w = selected.get("weights_path")
    req_w = selected.get("model_requested")
    if primary_w and (not Path(str(primary_w)).is_absolute() or Path(str(primary_w)).is_file()):
        chosen_w = str(primary_w)
    else:
        chosen_w = str(req_w or primary_w or selected.get("model_resolved"))
    return DetectorSpec(
        candidate_id=str(selected["candidate_id"]),
        family=str(selected.get("family", "unknown")),
        weights_path=chosen_w,
        expected_sha256=selected.get("weights_sha256") or selected.get("sha256") or selected.get("expected_sha256"),
        imgsz=int(inf_cfg.get("imgsz", selected.get("imgsz", 640))),
        conf=float(inf_cfg.get("conf_threshold", selected.get("conf", 0.25))),
        iou=float(inf_cfg.get("iou_threshold", selected.get("iou", 0.65))),
        precision=str(selected.get("precision", "fp32")),
        device=str(inf_cfg.get("device", selected.get("device", "cpu"))),
        scope_id=selected.get("scope_id") or data.get("scope_id"),
        scope_kind="bdd10_full" if (selected.get("scope_id") or data.get("scope_id")) == "bdd10" else "coco_mapped",
        class_names_source=str(selected.get("class_names_source", "model_weights_metadata")),
        pred_aliases=dict(selected.get("pred_aliases") or {}),
        train_data_provenance=str(data.get("train_data_provenance", "unspecified")),
        usage_status=str(data.get("provenance_status", "exploratory")),
    )


def load_inference_manifest(
    manifest_path: Path,
    split_map: Optional[Dict[str, str]] = None,
    verify_sha256: bool = True,
) -> List[Dict[str, Any]]:
    """Read inference manifest (e.g., data/development2000_inference.jsonl) while forbidding GT fields."""
    split_map = split_map or {}
    base_candidates = (manifest_path.parent, manifest_path.parent.parent, Path.cwd())
    records: List[Dict[str, Any]] = []

    with open(manifest_path, "r", encoding="utf-8") as fh:
        for line in fh:
            text = line.strip()
            if not text:
                continue
            item = json.loads(text)
            reject_ground_truth(item)
            for forbidden in FORBIDDEN_GT_INFERENCE_FIELDS:
                if forbidden in item and item[forbidden] is not None:
                    raise GroundTruthForbiddenError(
                        f"Inference manifest '{manifest_path}' contains forbidden GT key '{forbidden}'. "
                        "Use data/development2000_inference.jsonl without GT."
                    )

            img_id = str(item["image_id"])
            split = str(split_map.get(img_id, item.get("split", "unknown"))).strip().lower()
            raw_path = item.get("image_path") or item.get("file_path") or item.get("path")
            if not raw_path:
                raise ValueError(f"Inference entry '{img_id}' missing image_path.")
            resolved_img = _resolve_existing_path(str(raw_path), *base_candidates)

            expected_sha = item.get("image_sha256")
            if verify_sha256 and expected_sha:
                if not resolved_img.is_file():
                    raise FileNotFoundError(f"Missing image '{resolved_img}' for '{img_id}'.")
                actual_sha = compute_file_sha256(resolved_img)
                if actual_sha.lower() != str(expected_sha).strip().lower():
                    raise ValueError(f"Image SHA-256 mismatch for '{img_id}': expected {expected_sha}, got {actual_sha}.")

            records.append({
                "image_id": img_id,
                "image_path": str(resolved_img),
                "image_sha256": expected_sha,
                "split": split,
                "scene_id": str(item.get("scene_id", "unknown")),
            })
    return records


def _read_completed_ids(
    prelabels_path: Path,
    expected_weights_sha256: str,
    expected_scope_id: str,
) -> Set[str]:
    """Read already-exported m31.prediction.v1 image_ids and guard against mixing model/scope outputs."""
    completed: Set[str] = set()
    if not prelabels_path.exists():
        return completed
    with open(prelabels_path, "r", encoding="utf-8") as fh:
        for line in fh:
            text = line.strip()
            if not text:
                continue
            rec = json.loads(text)
            validate_normalized_prediction(rec)
            rec_sha = str(rec["weights_sha256"]).lower()
            rec_scope = str(rec["scope_id"])
            if rec_sha != expected_weights_sha256.lower() or rec_scope != expected_scope_id:
                raise ValueError(
                    f"RESUME MISMATCH: Existing prelabels '{prelabels_path}' uses weights_sha256={rec_sha} "
                    f"and scope_id={rec_scope}, whereas selection.json expects {expected_weights_sha256}/{expected_scope_id}."
                )
            completed.add(str(rec["image_id"]))
    return completed


def export_prelabels(
    selection_path: Path,
    manifest_path: Path,
    split_registry_path: Path,
    scope_path: Path,
    output_dir: Path,
    splits: Sequence[str] = DEFAULT_SPLITS,
    resume: bool = True,
    verify_sha256: bool = True,
    model_loader: Optional[Callable[[Path, DetectorSpec], Any]] = None,
) -> Dict[str, Any]:
    """Export pure m31.prediction.v1 prelabels.jsonl and inference_log.csv across splits with safe --resume."""
    allowed_splits = [str(s).strip().lower() for s in splits]
    for s in allowed_splits:
        if s in FORBIDDEN_EXPORT_SPLITS:
            raise ValueError("LEAKAGE GUARD: Split 'pilot' MUST NOT be exported alongside development prelabels.")

    spec = load_selection_config(selection_path)
    scope_cfg = load_scope_config(scope_path)
    target_classes = scope_cfg["target_classes"]
    resolved_scope_id = spec.scope_id or "coco7_bdd10_fallback"
    effective_aliases = dict(scope_cfg["pred_aliases_by_scope"].get(resolved_scope_id, {}))
    if spec.pred_aliases:
        effective_aliases.update({str(k).lower(): str(v).lower() for k, v in spec.pred_aliases.items()})

    detector = FailClosedDetector(
        spec=spec,
        target_classes=target_classes,
        pred_aliases=effective_aliases,
        model_loader=model_loader,
    )

    split_map = load_split_registry(split_registry_path)
    all_records = load_inference_manifest(manifest_path, split_map=split_map, verify_sha256=verify_sha256)
    target_records = [r for r in all_records if r["split"] in allowed_splits]
    if not target_records:
        raise ValueError(f"No images matched splits {allowed_splits} in inference manifest.")

    output_dir.mkdir(parents=True, exist_ok=True)
    prelabels_path = output_dir / "prelabels.jsonl"
    log_path = output_dir / "inference_log.csv"

    completed_ids = (
        _read_completed_ids(prelabels_path, detector.sha256, detector.scope_id)
        if resume
        else set()
    )
    prelabel_mode = "a" if (resume and prelabels_path.exists()) else "w"
    log_exists = resume and log_path.exists()
    log_mode = "a" if log_exists else "w"

    written_now = 0
    skipped_resume = 0
    zero_box_written = 0
    error_count = 0
    t_wall_start = time.perf_counter()

    with (
        open(prelabels_path, prelabel_mode, encoding="utf-8") as pfh,
        open(log_path, log_mode, newline="", encoding="utf-8") as lfh,
    ):
        writer = csv.DictWriter(lfh, fieldnames=LOG_FIELDS)
        if not log_exists:
            writer.writeheader()

        for rec in target_records:
            img_id = rec["image_id"]
            if img_id in completed_ids:
                skipped_resume += 1
                continue

            try:
                res = detector.predict_image(
                    image_path=Path(rec["image_path"]),
                    image_id=img_id,
                    split=rec["split"],
                    scene_id=rec["scene_id"],
                    image_sha256=rec.get("image_sha256"),
                )
                pred = res.prediction
                pfh.write(json.dumps(pred, ensure_ascii=False) + "\n")
                pfh.flush()

                writer.writerow({
                    "split": res.split,
                    "image_id": pred["image_id"],
                    "image_hash": pred["image_hash"],
                    "scene_id": res.scene_id,
                    "candidate_id": res.candidate_id,
                    "model_resolved": pred["model_resolved"],
                    "weights_sha256": pred["weights_sha256"],
                    "scope_id": pred["scope_id"],
                    "status": "ok",
                    "total_box_count": res.total_box_count,
                    "supported_box_count": res.supported_box_count,
                    "latency_ms": pred["latency_ms"],
                    "rss_mb": res.rss_mb if res.rss_mb is not None else "N/A",
                    "error": "",
                })
                lfh.flush()

                written_now += 1
                if res.total_box_count == 0:
                    zero_box_written += 1
                completed_ids.add(img_id)
            except Exception as exc:
                error_count += 1
                writer.writerow({
                    "split": rec["split"],
                    "image_id": img_id,
                    "image_hash": rec.get("image_sha256") or "",
                    "scene_id": rec["scene_id"],
                    "candidate_id": spec.candidate_id,
                    "model_resolved": detector.model_resolved,
                    "weights_sha256": detector.sha256,
                    "scope_id": detector.scope_id,
                    "status": "error",
                    "total_box_count": 0,
                    "supported_box_count": 0,
                    "latency_ms": "",
                    "rss_mb": "",
                    "error": str(exc),
                })
                lfh.flush()

    return {
        "prelabels_jsonl": str(prelabels_path),
        "inference_log_csv": str(log_path),
        "total_target_images": len(target_records),
        "written_now": written_now,
        "skipped_resume": skipped_resume,
        "zero_box_written": zero_box_written,
        "errors": error_count,
        "preparation_wall_sec": round(time.perf_counter() - t_wall_start, 3),
    }


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(description="M31 T-03 Resumable Prelabels Exporter")
    parser.add_argument("--selection", type=Path, required=True, help="Locked reports/m31_t03/selection.json")
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path("data/development2000_inference.jsonl"),
        help="Inference manifest JSONL without GT (default: data/development2000_inference.jsonl)",
    )
    parser.add_argument("--split-registry", type=Path, required=True, help="T-02 data/split_registry.json")
    parser.add_argument("--scope", type=Path, required=True, help="Scope JSON")
    parser.add_argument("--output-dir", type=Path, default=Path("reports/m31_t03"), help="Output directory")
    parser.add_argument(
        "--splits",
        nargs="+",
        default=list(DEFAULT_SPLITS),
        help="Splits to export (default: metatrain tune calib test)",
    )
    parser.add_argument("--no-resume", action="store_true", help="Overwrite existing prelabels instead of resuming")
    parser.add_argument("--no-verify-sha256", action="store_true", help="Skip input image SHA-256 verification")
    args = parser.parse_args(argv)

    summary = export_prelabels(
        selection_path=args.selection,
        manifest_path=args.manifest,
        split_registry_path=args.split_registry,
        scope_path=args.scope,
        output_dir=args.output_dir,
        splits=args.splits,
        resume=not args.no_resume,
        verify_sha256=not args.no_verify_sha256,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
