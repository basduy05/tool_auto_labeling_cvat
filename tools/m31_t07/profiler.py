"""Phase-separated CPU (and optional GPU) profiler for M31 T-07.

Integrates directly with:
  - T-03: FailClosedDetector, DetectorSpec, selection.json config
  - T-05: detector_adapter, m31_core.estimator.estimate_and_route,
          m31_core.exporter.build_cvat_xml / verify_cvat_xml_roundtrip,
          m31_core.guards.validate_normalized_prediction

Measures separately:
  - model_load_ms & cold_warmup vs warm_batch vs cache_only
  - Inference (O01) vs Audit (O02, no detector) vs Export
  - retry_timeout_total_ms & preparation_wall_ms (O03, O08)
  - CPU RAM RSS via psutil or explicit 'unavailable' (O04, never fake 0MB)
  - Optional GPU/VRAM when CUDA is available; strictly 'N/A' on CPU (O05)
  - Identity-checked --resume preserving all image_ids including zero-box & errors
"""

from __future__ import annotations

import csv
import json
import os
import platform
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import cv2
import numpy as np

from tools.m31_t03.detector_runner import (
    DetectorSpec,
    FailClosedDetector,
    ensure_ultralytics_config_dir,
)

ensure_ultralytics_config_dir()

from detector_adapter import (  # noqa: E402
    _clamp_xyxy,
    _normalize_confidence,
    compute_file_sha256,
    read_prediction_cache,
    supported_classes_for_scope,
)
from m31_core.estimator import estimate_and_route  # noqa: E402
from m31_core.exporter import build_cvat_xml, verify_cvat_xml_roundtrip  # noqa: E402
from m31_core.guards import reject_ground_truth, validate_normalized_prediction  # noqa: E402
from tools.m31_t03.detector_runner import normalize_label_name  # noqa: E402

try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None


PERF_CPU_FIELDS: List[str] = [
    "run_tag",
    "phase_mode",
    "model_resolved",
    "weights_sha256",
    "scope_id",
    "device",
    "precision",
    "imgsz",
    "batch_size",
    "n_target",
    "n_processed",
    "resumed_skipped",
    "zero_box_count",
    "model_load_ms",
    "cache_read_ms",
    "inference_p50_ms",
    "inference_p95_ms",
    "inference_mean_ms",
    "inference_total_ms",
    "audit_p50_ms",
    "audit_p95_ms",
    "audit_mean_ms",
    "audit_total_ms",
    "export_p50_ms",
    "export_p95_ms",
    "export_total_ms",
    "export_batch_xml_ms",
    "retry_timeout_total_ms",
    "preparation_wall_ms",
    "errors_o08_count",
    "cpu_model",
    "cpu_logical_cores",
    "rss_peak_mb",
    "ram_status",
    "gpu_name",
    "gpu_vram_mb",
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


def mean_ms(values: Sequence[float]) -> Any:
    """Compute arithmetic mean in ms or return 'N/A' if empty."""
    if not values:
        return "N/A"
    return round(float(np.mean(values)), 3)


def get_cpu_device_info() -> Tuple[str, int]:
    """Return CPU identifier and logical core count."""
    cpu_name = platform.processor() or platform.machine() or "unknown"
    cores = os.cpu_count() or 1
    return cpu_name, int(cores)


def inspect_gpu_runtime(device: str) -> Tuple[str, Any]:
    """Return (gpu_name, gpu_vram_mb) or ('N/A', 'N/A') on CPU mode / absent CUDA."""
    if str(device).strip().lower() == "cpu":
        return "N/A", "N/A"
    try:
        import torch

        if not torch.cuda.is_available():
            return "N/A", "N/A"
        dev_idx = 0
        if ":" in str(device):
            try:
                dev_idx = int(str(device).split(":")[1])
            except ValueError:
                dev_idx = 0
        torch.cuda.synchronize(dev_idx)
        name = torch.cuda.get_device_name(dev_idx)
        vram_mb = round(torch.cuda.max_memory_allocated(dev_idx) / (1024.0 * 1024.0), 2)
        return name, vram_mb
    except Exception:
        return "N/A", "N/A"


def _reset_cuda_peak_memory(device: str) -> None:
    if str(device).strip().lower() == "cpu":
        return
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.reset_peak_memory_stats()
    except Exception:
        pass


@dataclass
class ProfileConfig:
    run_tag: str
    device: str = "cpu"
    precision: str = "fp32"
    imgsz: int = 640
    batch_size: int = 1
    warmup_images: int = 5
    resume: bool = True
    max_retries: int = 1
    image_timeout_sec: float = 0.0
    retry_backoff_sec: float = 0.0
    verify_xml_roundtrip: bool = True


def _load_resume_state(
    state_file: Path,
    *,
    expected_sha256: str,
    expected_scope_id: str,
    phase_mode: str,
) -> Set[str]:
    """Read completed image_ids for a given phase_mode while enforcing model/scope identity."""
    completed: Set[str] = set()
    if not state_file.exists():
        return completed
    with open(state_file, "r", encoding="utf-8") as fh:
        for line in fh:
            text = line.strip()
            if not text:
                continue
            try:
                rec = json.loads(text)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Corrupt resume_state JSONL line in '{state_file}': {exc}") from exc

            rec_sha = str(rec.get("weights_sha256", "")).lower()
            rec_scope = str(rec.get("scope_id", ""))
            if rec_sha and rec_sha != expected_sha256.lower():
                raise ValueError(
                    f"RESUME MISMATCH: '{state_file}' has weights_sha256={rec_sha}, "
                    f"expected {expected_sha256}."
                )
            if rec_scope and rec_scope != expected_scope_id:
                raise ValueError(
                    f"RESUME MISMATCH: '{state_file}' has scope_id={rec_scope}, "
                    f"expected {expected_scope_id}."
                )
            if rec.get("phase_mode") == phase_mode and rec.get("status") == "ok" and "image_id" in rec:
                completed.add(str(rec["image_id"]))
    return completed


def _execute_with_retry_and_timeout(
    fn: Callable[[], Any],
    *,
    max_retries: int = 1,
    image_timeout_sec: float = 0.0,
    retry_backoff_sec: float = 0.0,
) -> Tuple[bool, Any, int, float, float]:
    """Run callable with retry and soft timeout check, tracking true failed/retry wall ms."""
    attempts_limit = max(1, int(max_retries) + 1)
    t_total_start = time.perf_counter()
    last_exc: Optional[Exception] = None

    for attempt in range(1, attempts_limit + 1):
        t_attempt_start = time.perf_counter()
        try:
            res = fn()
            attempt_ms = (time.perf_counter() - t_attempt_start) * 1000.0
            if image_timeout_sec > 0.0 and (attempt_ms / 1000.0) > image_timeout_sec:
                raise TimeoutError(
                    f"Attempt {attempt} exceeded timeout {image_timeout_sec:.3f}s "
                    f"(took {attempt_ms / 1000.0:.3f}s)"
                )
            total_ms = (time.perf_counter() - t_total_start) * 1000.0
            # First-attempt clean success has 0 retry overhead; retried success counts prior failed+backoff ms.
            retry_overhead_ms = 0.0 if attempt == 1 else max(0.0, total_ms - attempt_ms)
            return True, res, attempt, retry_overhead_ms, total_ms
        except Exception as exc:
            last_exc = exc
            if attempt < attempts_limit and retry_backoff_sec > 0.0:
                time.sleep(retry_backoff_sec)

    total_ms = (time.perf_counter() - t_total_start) * 1000.0
    return False, last_exc, attempts_limit, total_ms, total_ms


def _build_prediction_from_yolo_result(
    res_obj: Any,
    *,
    detector: FailClosedDetector,
    image_id: str,
    image_hash: str,
    width: int,
    height: int,
    latency_ms: float,
) -> Dict[str, Any]:
    """Normalize a single Ultralytics Results object into strict m31.prediction.v1."""
    supported_set = set(supported_classes_for_scope(detector.scope_id))
    norm_boxes: List[Dict[str, Any]] = []
    raw_boxes = getattr(res_obj, "boxes", None)
    if raw_boxes is not None and len(raw_boxes) > 0:
        xyxy_list = raw_boxes.xyxy.cpu().tolist()
        conf_list = raw_boxes.conf.cpu().tolist()
        cls_list = raw_boxes.cls.cpu().int().tolist()
        for idx, (coords, raw_conf, raw_cls) in enumerate(zip(xyxy_list, conf_list, cls_list)):
            clamped = _clamp_xyxy(coords, width, height)
            if clamped is None:
                continue
            cls_orig = detector.raw_class_names.get(str(int(raw_cls)), f"class_{int(raw_cls)}")
            cls_canon = normalize_label_name(cls_orig, detector.pred_aliases)
            norm_boxes.append(
                {
                    "box_id": f"b{idx}",
                    "xyxy": clamped,
                    "confidence": _normalize_confidence(raw_conf, "0_1"),
                    "class_canonical": cls_canon,
                    "class_original": cls_orig,
                    "in_supported_scope": cls_canon in supported_set,
                    "raw_immutable": True,
                }
            )

    prediction: Dict[str, Any] = {
        "schema_version": "m31.prediction.v1",
        "image_id": str(image_id),
        "image_hash": image_hash,
        "image_width": int(width),
        "image_height": int(height),
        "model_requested": detector.spec.weights_path,
        "model_resolved": detector.model_resolved,
        "weights_sha256": detector.sha256,
        "class_names_source": detector.class_names_source,
        "scope_id": detector.scope_id,
        "inference_config": {
            "imgsz": int(detector.spec.imgsz),
            "conf_threshold": float(detector.spec.conf),
            "iou_threshold": float(detector.spec.iou),
            "device": str(detector.spec.device),
        },
        "raw_confidence_scale": "0_1",
        "latency_ms": round(float(latency_ms), 3),
        "boxes": norm_boxes,
    }
    validate_normalized_prediction(prediction)
    return prediction


def _infer_chunk_with_detector(
    detector: FailClosedDetector,
    chunk_items: Sequence[Dict[str, Any]],
) -> List[Tuple[Dict[str, Any], float]]:
    """Decode and run single or batched YOLO inference via FailClosedDetector, returning [(pred, per_img_ms)]."""
    if not chunk_items:
        return []

    t0 = time.perf_counter()
    decoded: List[Tuple[Dict[str, Any], np.ndarray, int, int, str]] = []
    for item in chunk_items:
        img_p = Path(item["image_path"])
        if not img_p.is_file():
            raise FileNotFoundError(f"Image not found: '{img_p}'")
        img = cv2.imread(str(img_p))
        if img is None:
            raise ValueError(f"Failed to decode image '{img_p}' with OpenCV.")
        h, w = img.shape[:2]
        img_hash = item.get("image_sha256") or compute_file_sha256(img_p)
        decoded.append((item, img, w, h, img_hash))

    imgs = [entry[1] for entry in decoded]
    predict_kwargs: Dict[str, Any] = {
        "source": imgs[0] if len(imgs) == 1 else imgs,
        "imgsz": detector.spec.imgsz,
        "conf": detector.spec.conf,
        "iou": detector.spec.iou,
        "device": detector.spec.device,
        "verbose": False,
    }
    if detector.spec.precision.lower() == "fp16" and detector.spec.device != "cpu":
        predict_kwargs["half"] = True

    results = detector.model.predict(**predict_kwargs)
    chunk_ms = (time.perf_counter() - t0) * 1000.0
    per_img_ms = chunk_ms / max(1, len(decoded))

    outputs: List[Tuple[Dict[str, Any], float]] = []
    for idx, (item, _img, w, h, img_hash) in enumerate(decoded):
        res_i = results[idx] if results and idx < len(results) else None
        pred = _build_prediction_from_yolo_result(
            res_i,
            detector=detector,
            image_id=str(item["image_id"]),
            image_hash=img_hash,
            width=w,
            height=h,
            latency_ms=per_img_ms,
        )
        outputs.append((pred, per_img_ms))
    return outputs


def _audit_and_export_record(
    pred: Dict[str, Any],
    *,
    audit_fh: Any,
    pred_fh: Optional[Any],
) -> Tuple[Dict[str, Any], float, float]:
    """Run m31_core audit (O02) and per-image export (JSONL + CVAT XML serialization) separately."""
    reject_ground_truth(pred)
    img_id = str(pred["image_id"])

    t_aud0 = time.perf_counter()
    audit_out = estimate_and_route(pred)
    aud_ms = (time.perf_counter() - t_aud0) * 1000.0

    t_exp0 = time.perf_counter()
    if pred_fh is not None:
        pred_fh.write(json.dumps(pred, ensure_ascii=False) + "\n")
    audit_fh.write(json.dumps(audit_out, ensure_ascii=False) + "\n")
    # Measure single-image CVAT XML 1.1 build cost per image
    _ = build_cvat_xml([pred], core_outputs={img_id: audit_out}, include_drop_candidates=True)
    exp_ms = (time.perf_counter() - t_exp0) * 1000.0
    return audit_out, aud_ms, exp_ms


def _build_perf_row(
    *,
    config: ProfileConfig,
    phase_mode: str,
    model_resolved: str,
    weights_sha256: str,
    scope_id: str,
    n_target: int,
    n_processed: int,
    resumed_skipped: int,
    zero_box_count: int,
    model_load_ms: Any,
    cache_read_ms: Any,
    inf_latencies: Sequence[float],
    aud_latencies: Sequence[float],
    exp_latencies: Sequence[float],
    export_batch_xml_ms: float,
    retry_timeout_total_ms: float,
    preparation_wall_ms: float,
    errors_o08_count: int,
    rss_samples: Sequence[float],
    gpu_name: str,
    gpu_vram_mb: Any,
) -> Dict[str, Any]:
    cpu_model, cpu_cores = get_cpu_device_info()
    rss_peak: Any = round(max(rss_samples), 2) if rss_samples else "unavailable"
    ram_status = "measured_psutil" if rss_samples else "unavailable: psutil not installed or no samples"

    return {
        "run_tag": config.run_tag,
        "phase_mode": phase_mode,
        "model_resolved": model_resolved,
        "weights_sha256": weights_sha256,
        "scope_id": scope_id,
        "device": config.device,
        "precision": config.precision,
        "imgsz": config.imgsz,
        "batch_size": config.batch_size,
        "n_target": n_target,
        "n_processed": n_processed,
        "resumed_skipped": resumed_skipped,
        "zero_box_count": zero_box_count,
        "model_load_ms": model_load_ms,
        "cache_read_ms": cache_read_ms,
        "inference_p50_ms": percentile_ms(inf_latencies, 50),
        "inference_p95_ms": percentile_ms(inf_latencies, 95),
        "inference_mean_ms": mean_ms(inf_latencies),
        "inference_total_ms": round(sum(inf_latencies), 3) if inf_latencies else ("N/A" if phase_mode == "cache_only" else 0.0),
        "audit_p50_ms": percentile_ms(aud_latencies, 50),
        "audit_p95_ms": percentile_ms(aud_latencies, 95),
        "audit_mean_ms": mean_ms(aud_latencies),
        "audit_total_ms": round(sum(aud_latencies), 3),
        "export_p50_ms": percentile_ms(exp_latencies, 50),
        "export_p95_ms": percentile_ms(exp_latencies, 95),
        "export_total_ms": round(sum(exp_latencies), 3),
        "export_batch_xml_ms": round(export_batch_xml_ms, 3),
        "retry_timeout_total_ms": round(retry_timeout_total_ms, 3),
        "preparation_wall_ms": round(preparation_wall_ms, 3),
        "errors_o08_count": errors_o08_count,
        "cpu_model": cpu_model,
        "cpu_logical_cores": cpu_cores,
        "rss_peak_mb": rss_peak,
        "ram_status": ram_status,
        "gpu_name": gpu_name,
        "gpu_vram_mb": gpu_vram_mb,
    }


def upsert_perf_cpu_csv(csv_path: Path, new_rows: Sequence[Dict[str, Any]], *, reset: bool = False) -> Path:
    """Write or update perf_cpu.csv, preserving distinct phase_mode/batch_size rows cleanly."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    existing: List[Dict[str, Any]] = []
    if not reset and csv_path.exists():
        with open(csv_path, "r", encoding="utf-8") as cfh:
            existing = list(csv.DictReader(cfh))

    def _row_key(r: Dict[str, Any]) -> Tuple[str, str, str, str]:
        return (
            str(r.get("run_tag", "")),
            str(r.get("phase_mode", "")),
            str(r.get("batch_size", "")),
            str(r.get("device", "")),
        )

    by_key: Dict[Tuple[str, str, str, str], Dict[str, Any]] = {}
    order: List[Tuple[str, str, str, str]] = []
    for row in existing:
        k = _row_key(row)
        if k not in by_key:
            order.append(k)
        by_key[k] = row
    for row in new_rows:
        k = _row_key(row)
        if k not in by_key:
            order.append(k)
        by_key[k] = row

    merged = [by_key[k] for k in order]
    with open(csv_path, "w", newline="", encoding="utf-8") as cfh:
        writer = csv.DictWriter(cfh, fieldnames=PERF_CPU_FIELDS)
        writer.writeheader()
        writer.writerows(merged)
    return csv_path


def _sample_rss(rss_samples: List[float]) -> None:
    val = measure_rss_mb()
    if val is not None:
        rss_samples.append(val)


def profile_live_pipeline(
    image_items: Sequence[Dict[str, Any]],
    *,
    detector_spec: DetectorSpec,
    target_classes: Sequence[str],
    pred_aliases: Dict[str, str],
    output_dir: Path,
    config: ProfileConfig,
    model_loader: Optional[Callable[[Path, DetectorSpec], Any]] = None,
    infer_override_fn: Optional[Callable[[Sequence[Dict[str, Any]]], List[Tuple[Dict[str, Any], float]]]] = None,
    reset_csv: bool = False,
) -> Dict[str, Any]:
    """Run live model load, cold_warmup, and warm_batch CPU/GPU profiling with resume & O08 logging."""
    output_dir.mkdir(parents=True, exist_ok=True)
    state_file = output_dir / "resume_state.jsonl"
    errors_file = output_dir / "errors_o08.jsonl"
    audit_out_path = output_dir / f"audit_{config.phase_prefix if hasattr(config, 'phase_prefix') else 'live'}_bs{config.batch_size}.jsonl"
    pred_out_path = output_dir / f"predictions_live_bs{config.batch_size}.jsonl"
    batch_xml_path = output_dir / f"export_live_bs{config.batch_size}.xml"

    if not config.resume:
        for p in (state_file, audit_out_path, pred_out_path):
            if p.exists():
                p.unlink()

    _reset_cuda_peak_memory(config.device)
    rss_before_load: List[float] = []
    _sample_rss(rss_before_load)

    t_load0 = time.perf_counter()
    detector = FailClosedDetector(
        spec=detector_spec,
        target_classes=target_classes,
        pred_aliases=pred_aliases,
        model_loader=model_loader,
    )
    model_load_ms = round((time.perf_counter() - t_load0) * 1000.0, 3)

    warm_phase_mode = f"warm_batch_bs{config.batch_size}"
    completed_ids = (
        _load_resume_state(
            state_file,
            expected_sha256=detector.sha256,
            expected_scope_id=detector.scope_id,
            phase_mode=warm_phase_mode,
        )
        if config.resume
        else set()
    )

    all_errors_o08: List[Dict[str, Any]] = []

    def _run_phase(
        items: Sequence[Dict[str, Any]],
        *,
        phase_mode: str,
        skip_completed: bool,
        persist_resume: bool,
        load_ms_val: Any,
    ) -> Dict[str, Any]:
        inf_lat: List[float] = []
        aud_lat: List[float] = []
        exp_lat: List[float] = []
        phase_rss: List[float] = []
        _sample_rss(phase_rss)

        phase_preds: List[Dict[str, Any]] = []
        phase_audits: Dict[str, Dict[str, Any]] = {}
        phase_errors: List[Dict[str, Any]] = []
        retry_timeout_ms = 0.0
        skipped = 0
        processed = 0
        zero_box_count = 0

        pending_items: List[Dict[str, Any]] = []
        for item in items:
            img_id = str(item["image_id"])
            if skip_completed and img_id in completed_ids:
                skipped += 1
            else:
                pending_items.append(item)

        wall_start = time.perf_counter()
        batch_n = max(1, int(config.batch_size))

        # For warmup (cold_warmup), discard intermediate files into a throwaway path
        p_audit = audit_out_path if persist_resume else (output_dir / "_warmup_audit.jsonl")
        p_pred = pred_out_path if persist_resume else (output_dir / "_warmup_preds.jsonl")
        audit_mode = "a" if (persist_resume and p_audit.exists() and config.resume) else "w"
        pred_mode = "a" if (persist_resume and p_pred.exists() and config.resume) else "w"

        with (
            open(p_audit, audit_mode, encoding="utf-8") as afh,
            open(p_pred, pred_mode, encoding="utf-8") as pfh,
            open(state_file, "a", encoding="utf-8") as sfh,
            open(errors_file, "a", encoding="utf-8") as efh,
        ):
            for start_idx in range(0, len(pending_items), batch_n):
                chunk = pending_items[start_idx : start_idx + batch_n]

                def _run_chunk() -> List[Tuple[Dict[str, Any], float]]:
                    if infer_override_fn is not None:
                        return infer_override_fn(chunk)
                    return _infer_chunk_with_detector(detector, chunk)

                ok, result_or_exc, attempts, retry_ms, _elapsed_ms = _execute_with_retry_and_timeout(
                    _run_chunk,
                    max_retries=config.max_retries,
                    image_timeout_sec=config.image_timeout_sec,
                    retry_backoff_sec=config.retry_backoff_sec,
                )
                retry_timeout_ms += retry_ms

                if not ok and len(chunk) > 1:
                    # Isolate per-image failures inside a failed multi-image batch without dropping image_ids.
                    for single_item in chunk:
                        s_ok, s_res, s_att, s_ret_ms, _ = _execute_with_retry_and_timeout(
                            lambda it=single_item: (
                                infer_override_fn([it])
                                if infer_override_fn is not None
                                else _infer_chunk_with_detector(detector, [it])
                            ),
                            max_retries=config.max_retries,
                            image_timeout_sec=config.image_timeout_sec,
                            retry_backoff_sec=config.retry_backoff_sec,
                        )
                        retry_timeout_ms += s_ret_ms
                        _record_chunk_outcomes(
                            s_ok=s_ok,
                            s_res_or_exc=s_res,
                            chunk_subset=[single_item],
                            attempts=s_att,
                            retry_ms=s_ret_ms,
                            phase_mode=phase_mode,
                            persist_resume=persist_resume,
                            detector=detector,
                            afh=afh,
                            pfh=pfh,
                            sfh=sfh,
                            efh=efh,
                            inf_lat=inf_lat,
                            aud_lat=aud_lat,
                            exp_lat=exp_lat,
                            phase_preds=phase_preds,
                            phase_audits=phase_audits,
                            phase_errors=phase_errors,
                            completed_ids=completed_ids,
                        )
                else:
                    _record_chunk_outcomes(
                        s_ok=ok,
                        s_res_or_exc=result_or_exc,
                        chunk_subset=chunk,
                        attempts=attempts,
                        retry_ms=retry_ms,
                        phase_mode=phase_mode,
                        persist_resume=persist_resume,
                        detector=detector,
                        afh=afh,
                        pfh=pfh,
                        sfh=sfh,
                        efh=efh,
                        inf_lat=inf_lat,
                        aud_lat=aud_lat,
                        exp_lat=exp_lat,
                        phase_preds=phase_preds,
                        phase_audits=phase_audits,
                        phase_errors=phase_errors,
                        completed_ids=completed_ids,
                    )
                _sample_rss(phase_rss)

        processed = len(phase_preds)
        zero_box_count = sum(1 for p in phase_preds if len(p.get("boxes", [])) == 0)

        t_bxml0 = time.perf_counter()
        if phase_preds:
            xml_text = build_cvat_xml(phase_preds, core_outputs=phase_audits, include_drop_candidates=True)
            if persist_resume:
                batch_xml_path.write_text(xml_text, encoding="utf-8")
            if config.verify_xml_roundtrip:
                verify_cvat_xml_roundtrip(phase_preds, xml_text)
        export_batch_xml_ms = (time.perf_counter() - t_bxml0) * 1000.0
        wall_ms = (time.perf_counter() - wall_start) * 1000.0
        if isinstance(load_ms_val, (int, float)) and float(load_ms_val) > 0.0:
            wall_ms += float(load_ms_val)

        all_errors_o08.extend(phase_errors)
        gpu_name, gpu_vram_mb = inspect_gpu_runtime(config.device)

        return _build_perf_row(
            config=config,
            phase_mode=phase_mode,
            model_resolved=detector.model_resolved,
            weights_sha256=detector.sha256,
            scope_id=detector.scope_id,
            n_target=len(items),
            n_processed=processed,
            resumed_skipped=skipped,
            zero_box_count=zero_box_count,
            model_load_ms=load_ms_val,
            cache_read_ms="N/A",
            inf_latencies=inf_lat,
            aud_latencies=aud_lat,
            exp_latencies=exp_lat,
            export_batch_xml_ms=export_batch_xml_ms,
            retry_timeout_total_ms=retry_timeout_ms,
            preparation_wall_ms=wall_ms,
            errors_o08_count=len(phase_errors),
            rss_samples=phase_rss,
            gpu_name=gpu_name,
            gpu_vram_mb=gpu_vram_mb,
        )

    rows: List[Dict[str, Any]] = []
    warmup_n = min(max(0, int(config.warmup_images)), len(image_items))
    if warmup_n > 0:
        # Warmup never marks warm_batch image_ids as completed for --resume
        rows.append(
            _run_phase(
                image_items[:warmup_n],
                phase_mode="cold_warmup",
                skip_completed=False,
                persist_resume=False,
                load_ms_val=model_load_ms,
            )
        )

    rows.append(
        _run_phase(
            image_items,
            phase_mode=warm_phase_mode,
            skip_completed=config.resume,
            persist_resume=True,
            load_ms_val=0.0 if warmup_n > 0 else model_load_ms,
        )
    )

    csv_path = upsert_perf_cpu_csv(output_dir / "perf_cpu.csv", rows, reset=reset_csv)
    return {
        "perf_cpu_csv": str(csv_path),
        "rows": rows,
        "errors_o08": all_errors_o08,
        "model_resolved": detector.model_resolved,
        "weights_sha256": detector.sha256,
        "scope_id": detector.scope_id,
    }


def _record_chunk_outcomes(
    *,
    s_ok: bool,
    s_res_or_exc: Any,
    chunk_subset: Sequence[Dict[str, Any]],
    attempts: int,
    retry_ms: float,
    phase_mode: str,
    persist_resume: bool,
    detector: FailClosedDetector,
    afh: Any,
    pfh: Any,
    sfh: Any,
    efh: Any,
    inf_lat: List[float],
    aud_lat: List[float],
    exp_lat: List[float],
    phase_preds: List[Dict[str, Any]],
    phase_audits: Dict[str, Dict[str, Any]],
    phase_errors: List[Dict[str, Any]],
    completed_ids: Set[str],
) -> None:
    if not s_ok:
        for item in chunk_subset:
            img_id = str(item["image_id"])
            err_rec = {
                "image_id": img_id,
                "phase_mode": phase_mode,
                "attempts": attempts,
                "retry_timeout_ms": round(retry_ms, 3),
                "error": str(s_res_or_exc),
                "fallback_action": "logged_o08_kept_image_id",
            }
            phase_errors.append(err_rec)
            efh.write(json.dumps(err_rec, ensure_ascii=False) + "\n")
            efh.flush()
            if persist_resume:
                sfh.write(
                    json.dumps(
                        {
                            "image_id": img_id,
                            "weights_sha256": detector.sha256,
                            "scope_id": detector.scope_id,
                            "phase_mode": phase_mode,
                            "status": "error",
                            "error": str(s_res_or_exc),
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                sfh.flush()
        return

    for pred, per_inf_ms in s_res_or_exc:
        img_id = str(pred["image_id"])
        audit_out, aud_ms, exp_ms = _audit_and_export_record(pred, audit_fh=afh, pred_fh=pfh)
        inf_lat.append(per_inf_ms)
        aud_lat.append(aud_ms)
        exp_lat.append(exp_ms)
        phase_preds.append(pred)
        phase_audits[img_id] = audit_out

        if persist_resume:
            boxes = pred.get("boxes", [])
            supp = sum(1 for b in boxes if b.get("in_supported_scope"))
            sfh.write(
                json.dumps(
                    {
                        "image_id": img_id,
                        "weights_sha256": detector.sha256,
                        "scope_id": detector.scope_id,
                        "phase_mode": phase_mode,
                        "status": "ok",
                        "total_boxes": len(boxes),
                        "supported_boxes": supp,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
            sfh.flush()
            completed_ids.add(img_id)


def profile_cache_pipeline(
    image_items: Sequence[Dict[str, Any]],
    *,
    prelabels_path: Path,
    expected_weights_sha256: Optional[str],
    expected_scope_id: Optional[str],
    output_dir: Path,
    config: ProfileConfig,
    reset_csv: bool = False,
) -> Dict[str, Any]:
    """Profile cache-only audit + export (O02 + Export + cache_read_ms) without re-running detector."""
    output_dir.mkdir(parents=True, exist_ok=True)
    rss_samples: List[float] = []
    _sample_rss(rss_samples)

    wall_start = time.perf_counter()
    t_read0 = time.perf_counter()
    all_cached = read_prediction_cache(prelabels_path)
    cache_read_ms = round((time.perf_counter() - t_read0) * 1000.0, 3)

    by_id: Dict[str, Dict[str, Any]] = {}
    resolved_model = "unknown"
    resolved_sha = expected_weights_sha256 or "unknown"
    resolved_scope = expected_scope_id or "unknown"

    for rec in all_cached:
        validate_normalized_prediction(rec)
        rec_sha = str(rec["weights_sha256"]).lower()
        rec_scope = str(rec["scope_id"])
        if expected_weights_sha256 and rec_sha != expected_weights_sha256.lower():
            raise ValueError(
                f"CACHE IDENTITY MISMATCH: '{prelabels_path}' uses weights_sha256={rec_sha}, "
                f"expected {expected_weights_sha256}."
            )
        if expected_scope_id and rec_scope != expected_scope_id:
            raise ValueError(
                f"CACHE SCOPE MISMATCH: '{prelabels_path}' uses scope_id={rec_scope}, "
                f"expected {expected_scope_id}."
            )
        resolved_model = str(rec["model_resolved"])
        resolved_sha = str(rec["weights_sha256"])
        resolved_scope = rec_scope
        by_id[str(rec["image_id"])] = rec

    aud_lat: List[float] = []
    exp_lat: List[float] = []
    matched_preds: List[Dict[str, Any]] = []
    audits_by_id: Dict[str, Dict[str, Any]] = {}
    errors_o08: List[Dict[str, Any]] = []

    audit_out_path = output_dir / "audit_cache_only.jsonl"
    xml_out_path = output_dir / "export_cache_only.xml"
    with open(audit_out_path, "w", encoding="utf-8") as afh:
        for item in image_items:
            img_id = str(item["image_id"])
            pred = by_id.get(img_id)
            if pred is None:
                errors_o08.append(
                    {
                        "image_id": img_id,
                        "phase_mode": "cache_only",
                        "error": f"missing_in_cache: {prelabels_path}",
                        "fallback_action": "logged_o08_kept_image_id",
                    }
                )
                continue
            audit_out, aud_ms, exp_ms = _audit_and_export_record(pred, audit_fh=afh, pred_fh=None)
            aud_lat.append(aud_ms)
            exp_lat.append(exp_ms)
            matched_preds.append(pred)
            audits_by_id[img_id] = audit_out
            _sample_rss(rss_samples)

    t_bxml0 = time.perf_counter()
    if matched_preds:
        xml_text = build_cvat_xml(matched_preds, core_outputs=audits_by_id, include_drop_candidates=True)
        xml_out_path.write_text(xml_text, encoding="utf-8")
        if config.verify_xml_roundtrip:
            verify_cvat_xml_roundtrip(matched_preds, xml_text)
    export_batch_xml_ms = (time.perf_counter() - t_bxml0) * 1000.0
    wall_ms = (time.perf_counter() - wall_start) * 1000.0

    zero_box_count = sum(1 for p in matched_preds if len(p.get("boxes", [])) == 0)
    row = _build_perf_row(
        config=config,
        phase_mode="cache_only",
        model_resolved=resolved_model,
        weights_sha256=resolved_sha,
        scope_id=resolved_scope,
        n_target=len(image_items),
        n_processed=len(matched_preds),
        resumed_skipped=0,
        zero_box_count=zero_box_count,
        model_load_ms="N/A",
        cache_read_ms=cache_read_ms,
        inf_latencies=[],
        aud_latencies=aud_lat,
        exp_latencies=exp_lat,
        export_batch_xml_ms=export_batch_xml_ms,
        retry_timeout_total_ms=0.0,
        preparation_wall_ms=wall_ms,
        errors_o08_count=len(errors_o08),
        rss_samples=rss_samples,
        gpu_name="N/A",
        gpu_vram_mb="N/A",
    )

    csv_path = upsert_perf_cpu_csv(output_dir / "perf_cpu.csv", [row], reset=reset_csv)
    return {
        "perf_cpu_csv": str(csv_path),
        "rows": [row],
        "errors_o08": errors_o08,
        "model_resolved": resolved_model,
        "weights_sha256": resolved_sha,
        "scope_id": resolved_scope,
    }
