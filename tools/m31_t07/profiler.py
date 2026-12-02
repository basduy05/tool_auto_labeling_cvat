"""Phase-separated CPU profiler (inference, audit, export) with cold/warm tracking and resume."""

from __future__ import annotations

import csv
import hashlib
import json
import os
import platform
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set

import cv2
import numpy as np

try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None


PERF_CPU_FIELDS = [
    "run_tag",
    "phase_mode",
    "device",
    "batch_size",
    "n_images",
    "inference_p50_ms",
    "inference_p95_ms",
    "inference_total_ms",
    "audit_p50_ms",
    "audit_p95_ms",
    "audit_total_ms",
    "export_p50_ms",
    "export_p95_ms",
    "export_total_ms",
    "retry_timeout_total_ms",
    "preparation_wall_ms",
    "rss_peak_mb",
    "ram_status",
    "gpu_name",
    "gpu_vram_mb",
    "errors_o08",
    "resumed_skipped",
]


def measure_rss_mb() -> Optional[float]:
    """Return process RSS in MiB or None when psutil is unavailable (never fake 0MB)."""
    if psutil is None:
        return None
    proc = psutil.Process(os.getpid())
    return round(proc.memory_info().rss / (1024.0 * 1024.0), 2)


def percentile_ms(values: Sequence[float], q: float) -> Any:
    """Compute percentile in ms or return 'N/A' if empty."""
    if not values:
        return "N/A"
    return round(float(np.percentile(values, q)), 3)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def normalize_confidence_01(raw_conf: float) -> Dict[str, float]:
    """Normalize legacy 0..100 confidence to 0..1 while preserving raw value immutably."""
    val = float(raw_conf)
    if 0.0 <= val <= 1.0:
        return {"confidence": val, "raw_confidence": val}
    if 1.0 < val <= 100.0:
        return {"confidence": round(val / 100.0, 6), "raw_confidence": val}
    raise ValueError(f"Invalid confidence value outside [0, 100]: {val}")


def default_audit_fn(detections: List[Dict[str, Any]], width: int, height: int) -> Dict[str, Any]:
    """Fallback deterministic geometry audit if T-05 m31_core is not yet merged."""
    normed = []
    for idx, det in enumerate(detections):
        conf_info = normalize_confidence_01(det.get("confidence", 0.0))
        box = [float(v) for v in det.get("bbox_xyxy", [0, 0, 0, 0])]
        x1 = max(0.0, min(float(width), box[0]))
        y1 = max(0.0, min(float(height), box[1]))
        x2 = max(0.0, min(float(width), box[2]))
        y2 = max(0.0, min(float(height), box[3]))
        normed.append({
            **det,
            "id": det.get("id", idx + 1),
            "bbox_xyxy": [x1, y1, x2, y2],
            "confidence": conf_info["confidence"],
            "raw_confidence": conf_info["raw_confidence"],
        })
    return {"status": "ok", "num_boxes": len(normed), "audited": normed}


def default_export_fn(image_id: str, audited: Dict[str, Any], out_dir: Path) -> Path:
    """Export per-image audited output as JSONL entry."""
    export_file = out_dir / "exported_records.jsonl"
    with open(export_file, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"image_id": image_id, **audited}, ensure_ascii=False) + "\n")
    return export_file


@dataclass
class ProfileConfig:
    run_tag: str
    device: str = "cpu"
    batch_size: int = 1
    warmup_images: int = 5
    resume: bool = True


def _load_completed_image_ids(state_file: Path) -> Set[str]:
    done: Set[str] = set()
    if not state_file.exists():
        return done
    with open(state_file, "r", encoding="utf-8") as fh:
        for line in fh:
            text = line.strip()
            if not text:
                continue
            try:
                rec = json.loads(text)
            except json.JSONDecodeError:
                continue
            if rec.get("status") == "ok" and "image_id" in rec:
                done.add(str(rec["image_id"]))
    return done


def profile_pipeline_phases(
    image_items: Sequence[Dict[str, Any]],
    infer_fn: Callable[[np.ndarray, Dict[str, Any]], List[Dict[str, Any]]],
    output_dir: Path,
    config: ProfileConfig,
    audit_fn: Callable[[List[Dict[str, Any]], int, int], Dict[str, Any]] = default_audit_fn,
    export_fn: Callable[[str, Dict[str, Any], Path], Any] = default_export_fn,
) -> Dict[str, Any]:
    """Profile cold-cache vs warm-cache, separating inference, audit, export, and retry wall times."""
    output_dir.mkdir(parents=True, exist_ok=True)
    state_file = output_dir / "resume_state.jsonl"
    completed_ids = _load_completed_image_ids(state_file) if config.resume else set()
    if not config.resume and state_file.exists():
        state_file.unlink()

    rss_samples: List[float] = []
    errors_o08: List[Dict[str, str]] = []

    def _run_batch(items: Sequence[Dict[str, Any]], phase_mode: str, skip_completed: bool) -> Dict[str, Any]:
        inf_lat: List[float] = []
        aud_lat: List[float] = []
        exp_lat: List[float] = []
        retry_ms_total = 0.0
        skipped = 0
        processed = 0

        wall_start = time.perf_counter()
        with open(state_file, "a", encoding="utf-8") as sfh:
            for item in items:
                img_id = str(item["image_id"])
                if skip_completed and img_id in completed_ids:
                    skipped += 1
                    continue

                img_path = Path(item["image_path"])
                img = cv2.imread(str(img_path))
                if img is None:
                    errors_o08.append({"image_id": img_id, "error": f"corrupt_or_unreadable: {img_path}"})
                    continue

                h, w = img.shape[:2]
                t_inf0 = time.perf_counter()
                try:
                    preds = infer_fn(img, item)
                except Exception as exc:
                    t_retry0 = time.perf_counter()
                    retry_ms_total += (time.perf_counter() - t_retry0) * 1000.0
                    errors_o08.append({"image_id": img_id, "error": str(exc)})
                    continue
                inf_ms = (time.perf_counter() - t_inf0) * 1000.0
                inf_lat.append(inf_ms)

                t_aud0 = time.perf_counter()
                audited = audit_fn(preds, w, h)
                aud_ms = (time.perf_counter() - t_aud0) * 1000.0
                aud_lat.append(aud_ms)

                t_exp0 = time.perf_counter()
                export_fn(img_id, audited, output_dir)
                exp_ms = (time.perf_counter() - t_exp0) * 1000.0
                exp_lat.append(exp_ms)

                rss_now = measure_rss_mb()
                if rss_now is not None:
                    rss_samples.append(rss_now)

                sfh.write(json.dumps({
                    "image_id": img_id,
                    "phase_mode": phase_mode,
                    "status": "ok",
                    "num_boxes": len(preds),
                }) + "\n")
                sfh.flush()
                completed_ids.add(img_id)
                processed += 1

        wall_ms = round((time.perf_counter() - wall_start) * 1000.0, 3)
        rss_peak = round(max(rss_samples), 2) if rss_samples else "unavailable"
        ram_status = "measured_psutil" if rss_samples else "unavailable: psutil not installed or no samples"

        return {
            "run_tag": config.run_tag,
            "phase_mode": phase_mode,
            "device": config.device,
            "batch_size": config.batch_size,
            "n_images": processed,
            "inference_p50_ms": percentile_ms(inf_lat, 50),
            "inference_p95_ms": percentile_ms(inf_lat, 95),
            "inference_total_ms": round(sum(inf_lat), 3),
            "audit_p50_ms": percentile_ms(aud_lat, 50),
            "audit_p95_ms": percentile_ms(aud_lat, 95),
            "audit_total_ms": round(sum(aud_lat), 3),
            "export_p50_ms": percentile_ms(exp_lat, 50),
            "export_p95_ms": percentile_ms(exp_lat, 95),
            "export_total_ms": round(sum(exp_lat), 3),
            "retry_timeout_total_ms": round(retry_ms_total, 3),
            "preparation_wall_ms": wall_ms,
            "rss_peak_mb": rss_peak,
            "ram_status": ram_status,
            "gpu_name": "N/A" if config.device == "cpu" else config.device,
            "gpu_vram_mb": "N/A" if config.device == "cpu" else "N/A",
            "errors_o08": len(errors_o08),
            "resumed_skipped": skipped,
        }

    warmup_n = min(max(0, config.warmup_images), len(image_items))
    rows: List[Dict[str, Any]] = []
    if warmup_n > 0:
        # Cold-cache warmup does NOT mark completed_ids permanently for main timed batch
        saved_completed = set(completed_ids)
        rows.append(_run_batch(image_items[:warmup_n], phase_mode="cold_warmup", skip_completed=False))
        completed_ids = saved_completed

    rows.append(_run_batch(image_items, phase_mode="warm_batch", skip_completed=config.resume))

    csv_path = output_dir / "perf_cpu.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as cfh:
        writer = csv.DictWriter(cfh, fieldnames=PERF_CPU_FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    return {
        "perf_cpu_csv": str(csv_path),
        "rows": rows,
        "errors_o08": errors_o08,
        "platform": platform.platform(),
    }
