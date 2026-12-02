"""Resumable prelabel exporter across all 4 splits using frozen selection.json."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

from tools.m31_t03.benchmark_t03 import load_manifest_records, load_scope_config, load_split_registry
from tools.m31_t03.detector_runner import DetectorSpec, FailClosedDetector

DEFAULT_SPLITS = ("metatrain", "tune", "calib", "test")
LOG_FIELDS = [
    "split",
    "image_id",
    "scene_id",
    "candidate_id",
    "model_resolved",
    "sha256",
    "status",
    "num_detections",
    "inference_ms",
    "rss_mb",
    "error",
]


def load_selection_config(selection_path: Path) -> DetectorSpec:
    """Load frozen detector configuration from selection.json."""
    with open(selection_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    selected = data.get("selected_detector") or data
    return DetectorSpec(
        candidate_id=str(selected["candidate_id"]),
        family=str(selected.get("family", "unknown")),
        weights_path=str(selected.get("model_resolved") or selected["weights_path"]),
        expected_sha256=selected.get("sha256") or selected.get("expected_sha256"),
        imgsz=int(selected.get("imgsz", 640)),
        conf=float(selected.get("conf", 0.25)),
        iou=float(selected.get("iou", 0.45)),
        precision=str(selected.get("precision", "fp32")),
        device=str(selected.get("device", "cpu")),
        scope_kind=str(selected.get("scope_kind", "unknown")),
    )


def _read_completed_keys(prelabels_path: Path) -> Set[Tuple[str, str]]:
    completed: Set[Tuple[str, str]] = set()
    if not prelabels_path.exists():
        return completed
    with open(prelabels_path, "r", encoding="utf-8") as fh:
        for line in fh:
            text = line.strip()
            if not text:
                continue
            try:
                rec = json.loads(text)
            except json.JSONDecodeError:
                continue
            if rec.get("status") == "ok" and "image_id" in rec and "split" in rec:
                completed.add((str(rec["split"]).lower(), str(rec["image_id"])))
    return completed


def export_prelabels(
    selection_path: Path,
    manifest_path: Path,
    split_registry_path: Path,
    scope_path: Path,
    output_dir: Path,
    splits: Sequence[str] = DEFAULT_SPLITS,
    resume: bool = True,
    model_loader: Optional[Callable[[Path, DetectorSpec], Any]] = None,
) -> Dict[str, Any]:
    """Export prelabels.jsonl and inference_log.csv across splits with safe --resume."""
    spec = load_selection_config(selection_path)
    target_classes, aliases = load_scope_config(scope_path)
    split_map = load_split_registry(split_registry_path)
    all_records = load_manifest_records(manifest_path, split_map=split_map, aliases=aliases)

    detector = FailClosedDetector(
        spec=spec,
        target_classes=target_classes,
        aliases_to_target=aliases,
        model_loader=model_loader,
    )

    allowed_splits = [str(s).strip().lower() for s in splits]
    target_records = [r for r in all_records if r["split"] in allowed_splits]
    if not target_records:
        raise ValueError(f"No images matched splits {allowed_splits} in manifest.")

    output_dir.mkdir(parents=True, exist_ok=True)
    prelabels_path = output_dir / "prelabels.jsonl"
    log_path = output_dir / "inference_log.csv"

    completed_keys = _read_completed_keys(prelabels_path) if resume else set()
    prelabel_mode = "a" if (resume and prelabels_path.exists()) else "w"
    log_exists = resume and log_path.exists()
    log_mode = "a" if log_exists else "w"

    written_now = 0
    skipped_resume = 0
    zero_box_written = 0
    error_count = 0

    with (
        open(prelabels_path, prelabel_mode, encoding="utf-8") as pfh,
        open(log_path, log_mode, newline="", encoding="utf-8") as lfh,
    ):
        writer = csv.DictWriter(lfh, fieldnames=LOG_FIELDS)
        if not log_exists:
            writer.writeheader()

        for rec in target_records:
            key = (rec["split"], rec["image_id"])
            if key in completed_keys:
                skipped_resume += 1
                continue

            try:
                out = detector.predict_image(
                    image_path=Path(rec["image_path"]),
                    image_id=rec["image_id"],
                    split=rec["split"],
                    scene_id=rec["scene_id"],
                )
                pfh.write(json.dumps(out.to_dict(), ensure_ascii=False) + "\n")
                pfh.flush()

                writer.writerow({
                    "split": out.split,
                    "image_id": out.image_id,
                    "scene_id": out.scene_id,
                    "candidate_id": out.candidate_id,
                    "model_resolved": out.model_resolved,
                    "sha256": out.sha256,
                    "status": "ok",
                    "num_detections": out.num_detections,
                    "inference_ms": out.inference_ms,
                    "rss_mb": out.rss_mb if out.rss_mb is not None else "N/A",
                    "error": "",
                })
                lfh.flush()

                written_now += 1
                if out.num_detections == 0:
                    zero_box_written += 1
                completed_keys.add(key)
            except Exception as exc:
                error_count += 1
                writer.writerow({
                    "split": rec["split"],
                    "image_id": rec["image_id"],
                    "scene_id": rec["scene_id"],
                    "candidate_id": spec.candidate_id,
                    "model_resolved": detector.model_resolved,
                    "sha256": detector.sha256,
                    "status": "error",
                    "num_detections": 0,
                    "inference_ms": "",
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
    }


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(description="M31 T-03 Resumable Prelabels Exporter")
    parser.add_argument("--selection", type=Path, required=True, help="Locked selection.json")
    parser.add_argument("--manifest", type=Path, required=True, help="T-02 manifest.jsonl")
    parser.add_argument("--split-registry", type=Path, required=True, help="T-02 split_registry.json")
    parser.add_argument("--scope", type=Path, required=True, help="Scope JSON")
    parser.add_argument("--output-dir", type=Path, default=Path("reports/m31_t03"), help="Output directory")
    parser.add_argument(
        "--splits",
        nargs="+",
        default=list(DEFAULT_SPLITS),
        help="Splits to export (default: metatrain tune calib test)",
    )
    parser.add_argument("--no-resume", action="store_true", help="Overwrite existing prelabels instead of resuming")
    args = parser.parse_args(argv)

    summary = export_prelabels(
        selection_path=args.selection,
        manifest_path=args.manifest,
        split_registry_path=args.split_registry,
        scope_path=args.scope,
        output_dir=args.output_dir,
        splits=args.splits,
        resume=not args.no_resume,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
