"""Meta SAM 3 FP16 Hybrid Concept & Exemplar Critic Adapter (M31 v2).

Supports three safe execution modes with a fail-closed Hardware Preflight Guard:
  1) remote        : Calls Remote GPU / Google Colab SAM 3 FP16 Worker (tools/sam3_gpu_worker.py)
                     — recommended when local machine has CPU-only or GPU < 8GB VRAM (e.g. Quadro P1000 4GB).
  2) offline_cache : Reads pre-computed SAM 3 FP16 predictions from m31.sam3_pred.v1 JSONL cache
                     (~1 ms/image locally with zero GPU required during CVAT review).
  3) local         : Runs Ultralytics SAM3SemanticPredictor directly:
                     - CUDA >= 7.5 GB VRAM & Compute Capability >= 7.0 -> half=True (FP16)
                     - GPU < 7.5 GB VRAM or Pascal (sm < 7.0) -> fail-closed refusal (prevents OOM)
                     - CPU -> blocks FP16; allows FP32 only with explicit allow_cpu_fp32=True.
"""

from __future__ import annotations

import base64
import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import requests

from m31_core.evaluator import box_iou
from m31_core.label_critic import normalize_ontology_label

SAM3_PRED_SCHEMA = "m31.sam3_pred.v1"
SAM3_FAMILY = "sam3_pcs_foundation"
DEFAULT_SAM3_IMGSZ = 1008


class Sam3HardwareError(RuntimeError):
    """Raised when local hardware cannot safely run SAM 3 in the requested precision."""


def assess_sam3_hardware_capability(
    *,
    min_vram_gb: float = 7.5,
    root: Optional[Path] = None,
    _cuda_probe: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Inspect local CUDA/RAM/Ultralytics state and return fail-closed SAM 3 FP16 readiness."""
    import psutil

    ram_gb = round(psutil.virtual_memory().total / (1024 ** 3), 1)
    has_ultralytics_sam3 = False
    try:
        import ultralytics.models.sam as usam

        has_ultralytics_sam3 = hasattr(usam, "SAM3SemanticPredictor")
    except Exception:
        has_ultralytics_sam3 = False

    weights_found: Optional[str] = None
    if root is not None:
        for cand in (root / "weights" / "sam3.pt", root / "sam3.pt"):
            if cand.is_file():
                weights_found = str(cand.relative_to(root)).replace("\\", "/")
                break

    if _cuda_probe is not None:
        cuda_avail = bool(_cuda_probe.get("cuda_available"))
        gpu_name = str(_cuda_probe.get("gpu_name") or "")
        vram_gb = float(_cuda_probe.get("vram_gb") or 0.0)
        cc_major = int(_cuda_probe.get("cc_major") or 0)
        cc_minor = int(_cuda_probe.get("cc_minor") or 0)
    else:
        cuda_avail = False
        gpu_name = ""
        vram_gb = 0.0
        cc_major = 0
        cc_minor = 0
        try:
            import torch

            if torch.cuda.is_available():
                cuda_avail = True
                props = torch.cuda.get_device_properties(0)
                gpu_name = str(props.name)
                vram_gb = round(props.total_memory / (1024 ** 3), 2)
                cc_major, cc_minor = int(props.major), int(props.minor)
        except Exception:
            pass

    can_local_fp16 = bool(cuda_avail and vram_gb >= min_vram_gb and cc_major >= 7)
    can_local_cpu_fp32 = bool(ram_gb >= 14.0)

    if can_local_fp16:
        status = "fp16_gpu_ready"
        recommended_mode = "local"
        message = f"GPU {gpu_name} ({vram_gb:.1f} GB VRAM, sm_{cc_major}{cc_minor}) sẵn sàng chạy SAM 3 FP16 (half=True)."
    elif cuda_avail:
        status = "gpu_vram_insufficient_or_no_tensor_cores"
        recommended_mode = "remote"
        reasons = []
        if vram_gb < min_vram_gb:
            reasons.append(f"VRAM {vram_gb:.1f} GB < ngưỡng an toàn {min_vram_gb:.1f} GB (dễ OOM ở imgsz=1008)")
        if cc_major < 7:
            reasons.append(f"kiến trúc sm_{cc_major}{cc_minor} không có Tensor Cores cho FP16")
        message = f"GPU {gpu_name} không phù hợp chạy local SAM 3 FP16 ({'; '.join(reasons)}). Khuyên dùng Remote GPU/Colab Worker hoặc Offline JSONL."
    else:
        status = "cpu_only_fp32_slow_use_remote"
        recommended_mode = "remote"
        message = (
            f"PyTorch đang chạy CPU ({ram_gb:.1f} GB RAM): không hỗ trợ tăng tốc FP16 trên x86 CPU. "
            "Khuyên dùng Remote GPU/Colab Worker (T4 16GB / L4) hoặc Offline JSONL Cache."
        )

    return {
        "status": status,
        "recommended_mode": recommended_mode,
        "can_run_local_fp16": can_local_fp16,
        "can_run_local_cpu_fp32": can_local_cpu_fp32,
        "cuda_available": cuda_avail,
        "gpu_name": gpu_name or None,
        "vram_gb": round(vram_gb, 2) if cuda_avail else 0.0,
        "compute_capability": f"{cc_major}.{cc_minor}" if cuda_avail else None,
        "ram_gb": ram_gb,
        "ultralytics_sam3_api": has_ultralytics_sam3,
        "local_weights_found": weights_found,
        "gated_weights_note": "facebook/sam3 yêu cầu chấp nhận Meta SAM License trên HuggingFace (hoặc cung cấp file sam3.pt).",
        "message": message,
    }


def extract_sam3_box_boundaries(
    cvat_boxes: Sequence[Dict[str, Any]],
    sam3_detections: Sequence[Dict[str, Any]],
    *,
    match_iou: float = 0.25,
) -> Dict[str, Dict[str, Any]]:
    """Map SAM 3 tight mask bounding boxes onto CVAT boxes to detect Visible vs Amodal localization drift."""
    out: Dict[str, Dict[str, Any]] = {}
    if not cvat_boxes or not sam3_detections:
        return out
    for idx, cb in enumerate(cvat_boxes):
        c_xy = cb.get("xyxy") or cb.get("bbox") or cb.get("points")
        if not isinstance(c_xy, (list, tuple)) or len(c_xy) != 4:
            continue
        bid = str(cb.get("box_id") or f"cvat_{cb.get('cvat_shape_id', idx)}")
        best_det = None
        best_iou = 0.0
        for sd in sam3_detections:
            t_xy = sd.get("mask_tight_xyxy") or sd.get("xyxy")
            if not isinstance(t_xy, (list, tuple)) or len(t_xy) != 4:
                continue
            ov = box_iou(c_xy, t_xy)
            if ov > best_iou:
                best_iou = ov
                best_det = sd
        if best_det is not None and best_iou >= match_iou:
            t_xy = best_det.get("mask_tight_xyxy") or best_det["xyxy"]
            out[bid] = {
                "sam_tight_xyxy": [round(float(v), 2) for v in t_xy],
                "box_mask_iou": round(float(best_iou), 4),
                "source": "sam3_mask",
            }
    return out


def _extract_tight_xyxy_from_mask(mask: np.ndarray, img_w: int, img_h: int) -> Optional[List[float]]:
    ys, xs = np.where(mask > 0.5)
    if len(xs) < 4 or len(ys) < 4:
        return None
    mh, mw = mask.shape[:2]
    sx = float(img_w) / float(mw) if mw > 0 else 1.0
    sy = float(img_h) / float(mh) if mh > 0 else 1.0
    return [
        round(float(xs.min()) * sx, 2),
        round(float(ys.min()) * sy, 2),
        round(float(xs.max() + 1) * sx, 2),
        round(float(ys.max() + 1) * sy, 2),
    ]


def _parse_ultralytics_sam3_results(
    results: Any,
    *,
    prompt_labels: Sequence[str],
    img_w: int,
    img_h: int,
    prefix: str = "sam3",
    fallback_label: str = "object",
) -> List[Dict[str, Any]]:
    detections: List[Dict[str, Any]] = []
    if not results:
        return detections
    res0 = results[0] if isinstance(results, (list, tuple)) else results
    r_boxes = getattr(res0, "boxes", None)
    r_masks = getattr(res0, "masks", None)
    masks_arr = r_masks.data.cpu().numpy() if (r_masks is not None and getattr(r_masks, "data", None) is not None) else None
    names_map = getattr(res0, "names", None) or {}

    if r_boxes is not None and len(r_boxes) > 0:
        xyxy_arr = r_boxes.xyxy.cpu().numpy() if hasattr(r_boxes.xyxy, "cpu") else np.asarray(r_boxes.xyxy)
        conf_arr = r_boxes.conf.cpu().numpy() if hasattr(r_boxes.conf, "cpu") else np.asarray(r_boxes.conf)
        cls_arr = r_boxes.cls.cpu().numpy() if hasattr(r_boxes.cls, "cpu") else np.asarray(r_boxes.cls)
        for idx in range(len(xyxy_arr)):
            cid = int(cls_arr[idx]) if idx < len(cls_arr) else 0
            if isinstance(names_map, dict) and cid in names_map:
                raw_lbl = str(names_map[cid])
            elif 0 <= cid < len(prompt_labels):
                raw_lbl = str(prompt_labels[cid])
            else:
                raw_lbl = fallback_label
            xy = [round(float(v), 2) for v in xyxy_arr[idx][:4]]
            tight = _extract_tight_xyxy_from_mask(masks_arr[idx], img_w, img_h) if (masks_arr is not None and idx < len(masks_arr)) else xy
            detections.append(
                {
                    "box_id": f"{prefix}_{idx}",
                    "xyxy": xy,
                    "mask_tight_xyxy": tight or xy,
                    "confidence": round(float(conf_arr[idx]), 4),
                    "class_original": raw_lbl,
                    "class_canonical": normalize_ontology_label(raw_lbl),
                }
            )
    return detections


_SAM3_LOCAL_PREDICTOR_CACHE: Dict[str, Any] = {}


def run_sam3_local_concept_critic(
    img_bgr: np.ndarray,
    *,
    text_prompts: Sequence[str],
    existing_boxes: Sequence[Dict[str, Any]] = (),
    exemplar_boxes: Optional[Sequence[Dict[str, Any]]] = None,
    weights_path: str = "weights/sam3.pt",
    conf: float = 0.25,
    imgsz: int = DEFAULT_SAM3_IMGSZ,
    allow_cpu_fp32: bool = False,
    min_vram_gb: float = 7.5,
    _cuda_probe: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], Dict[str, Dict[str, Any]], Dict[str, Any]]:
    """Run local Ultralytics SAM3SemanticPredictor with strict hardware & FP16 guard."""
    hw = assess_sam3_hardware_capability(min_vram_gb=min_vram_gb, _cuda_probe=_cuda_probe)
    if hw["can_run_local_fp16"]:
        use_fp16 = True
        device = "0"
        precision = "fp16"
    elif (not hw["cuda_available"]) and allow_cpu_fp32 and hw["can_run_local_cpu_fp32"]:
        use_fp16 = False  # Never emulate FP16 on x86 CPU
        device = "cpu"
        precision = "fp32_cpu_opt_in"
    else:
        raise Sam3HardwareError(hw["message"])

    if not Path(weights_path).is_file():
        raise FileNotFoundError(
            f"Không tìm thấy weights SAM 3 tại '{weights_path}'. Tải sam3.pt từ huggingface.co/facebook/sam3 hoặc dùng Remote GPU Worker."
        )

    from ultralytics.models.sam import SAM3SemanticPredictor

    cache_key = f"{Path(weights_path).resolve()}|{device}|{use_fp16}|{imgsz}"
    predictor = _SAM3_LOCAL_PREDICTOR_CACHE.get(cache_key)
    if predictor is None:
        overrides = dict(
            conf=float(conf),
            task="segment",
            mode="predict",
            imgsz=int(imgsz),
            model=str(weights_path),
            half=bool(use_fp16),
            device=device,
            save=False,
            verbose=False,
        )
        predictor = SAM3SemanticPredictor(overrides=overrides)
        _SAM3_LOCAL_PREDICTOR_CACHE[cache_key] = predictor

    t0 = time.perf_counter()
    h, w = img_bgr.shape[:2]
    clean_prompts = list(dict.fromkeys(str(p).strip() for p in text_prompts if str(p).strip()))
    if not clean_prompts:
        clean_prompts = ["pedestrian", "car", "truck", "bus", "bicycle", "motorcycle", "traffic light", "traffic sign"]

    predictor.set_image(img_bgr)
    res_text = predictor(text=clean_prompts)
    dets = _parse_ultralytics_sam3_results(res_text, prompt_labels=clean_prompts, img_w=w, img_h=h, prefix="sam3_txt")

    # Optional Visual Exemplar Prompt: find rare/custom objects matching verified CVAT exemplar boxes
    if exemplar_boxes:
        ex_xy = []
        ex_lbls = []
        for eb in list(exemplar_boxes)[:3]:
            xy = eb.get("xyxy") or eb.get("bbox")
            if isinstance(xy, (list, tuple)) and len(xy) == 4:
                ex_xy.append([float(v) for v in xy])
                ex_lbls.append(str(eb.get("label") or "exemplar"))
        if ex_xy:
            res_ex = predictor(bboxes=ex_xy, labels=[1] * len(ex_xy))
            ex_dets = _parse_ultralytics_sam3_results(
                res_ex, prompt_labels=ex_lbls, img_w=w, img_h=h, prefix="sam3_ex", fallback_label=ex_lbls[0]
            )
            for ed in ex_dets:
                if all(box_iou(ed["xyxy"], d["xyxy"]) < 0.55 for d in dets):
                    dets.append(ed)

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    critic_run = {
        "model_name": str(weights_path),
        "model_resolved": f"sam3_{precision}",
        "weights_sha256": f"sam3_{precision}_local",
        "family": SAM3_FAMILY,
        "supported_classes": None,  # Open-vocabulary concept prompts cover arbitrary ontology
        "boxes": dets,
    }
    sam_bounds = extract_sam3_box_boundaries(existing_boxes, dets)
    meta = {
        "mode": "local",
        "precision": precision,
        "gpu_name": hw["gpu_name"],
        "text_prompts": clean_prompts,
        "exemplars_used": len(exemplar_boxes or []),
        "latency_ms": elapsed_ms,
    }
    return critic_run, sam_bounds, meta


def check_sam3_remote_health(
    remote_url: str,
    *,
    timeout: float = 5.0,
    api_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Ping a remote GPU / Google Colab SAM 3 FP16 Worker."""
    base = str(remote_url or "").strip().rstrip("/")
    if not base.startswith(("http://", "https://")):
        raise ValueError("Remote SAM 3 URL phải bắt đầu bằng http:// hoặc https://")
    headers = {"X-AutoCVAT-Team-Key": str(api_key).strip()} if api_key else {}
    resp = requests.get(f"{base}/health", headers=headers, timeout=timeout)
    resp.raise_for_status()
    info = resp.json()
    if info.get("worker_mode") == "personal" and (not api_key or info.get("auth_verified") is not True):
        raise PermissionError("Colab cá nhân cần AUTOCVAT_TEAM_KEY khớp với khóa trên AutoCVAT.")
    return info


def run_sam3_remote_critic(
    remote_url: str,
    image_bytes: bytes,
    *,
    image_id: str,
    text_prompts: Sequence[str],
    existing_boxes: Sequence[Dict[str, Any]] = (),
    exemplar_boxes: Optional[Sequence[Dict[str, Any]]] = None,
    conf: float = 0.25,
    imgsz: int = DEFAULT_SAM3_IMGSZ,
    timeout: float = 60.0,
    api_key: Optional[str] = None,
) -> Tuple[Dict[str, Any], Dict[str, Dict[str, Any]], Dict[str, Any]]:
    """Call Remote GPU/Colab SAM 3 FP16 Worker and return standardized (critic_run, sam_boundaries, meta)."""
    base = str(remote_url or "").strip().rstrip("/")
    if not base.startswith(("http://", "https://")):
        raise ValueError("Remote SAM 3 URL phải bắt đầu bằng http:// hoặc https://")
    clean_prompts = list(dict.fromkeys(str(p).strip() for p in text_prompts if str(p).strip()))
    payload = {
        "image_id": image_id,
        "image_base64": base64.b64encode(image_bytes).decode("ascii"),
        "text_prompts": clean_prompts,
        "existing_boxes": list(existing_boxes or []),
        "exemplar_boxes": list(exemplar_boxes or []),
        "conf": float(conf),
        "imgsz": int(imgsz),
    }
    headers = {"X-AutoCVAT-Team-Key": str(api_key).strip()} if api_key else {}
    resp = requests.post(f"{base}/sam3/predict_concepts", json=payload, headers=headers, timeout=timeout)
    if not resp.ok:
        raise RuntimeError(f"Remote SAM 3 Worker trả HTTP {resp.status_code}: {resp.text[:300]}")
    data = resp.json()
    critic_run = data.get("critic_run")
    if not isinstance(critic_run, dict):
        raise ValueError("Remote SAM 3 Worker response missing 'critic_run'.")
    critic_run.setdefault("family", SAM3_FAMILY)
    critic_run.setdefault("supported_classes", None)
    sam_bounds = data.get("sam_boundaries")
    if not isinstance(sam_bounds, dict):
        sam_bounds = extract_sam3_box_boundaries(existing_boxes, critic_run.get("boxes") or [])
    meta = {
        "mode": "remote",
        "remote_url": base,
        **(data.get("meta") or {}),
    }
    return critic_run, sam_bounds, meta


def save_sam3_offline_jsonl(path: Path, records: Sequence[Dict[str, Any]]) -> Path:
    """Save batch SAM 3 FP16 predictions into m31.sam3_pred.v1 JSONL format."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for rec in records:
        row = {
            "schema_version": SAM3_PRED_SCHEMA,
            "image_id": str(rec["image_id"]),
            "precision": str(rec.get("precision") or "fp16"),
            "model_resolved": str(rec.get("model_resolved") or "sam3_fp16_offline"),
            "weights_sha256": str(rec.get("weights_sha256") or "sam3_fp16_offline"),
            "text_prompts": list(rec.get("text_prompts") or []),
            "boxes": list(rec.get("boxes") or []),
        }
        lines.append(json.dumps(row, ensure_ascii=False))
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return path


def parse_sam3_offline_jsonl_text(text: str) -> Dict[str, Dict[str, Any]]:
    """Parse m31.sam3_pred.v1 JSONL text into {image_id -> critic_run} lookup dictionary."""
    cache: Dict[str, Dict[str, Any]] = {}
    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        rec = json.loads(line)
        if not isinstance(rec, dict) or not rec.get("image_id"):
            raise ValueError(f"SAM 3 JSONL line {line_no} missing 'image_id'.")
        iid = str(rec["image_id"])
        norm_boxes: List[Dict[str, Any]] = []
        for idx, b in enumerate(rec.get("boxes") or []):
            xy = b.get("xyxy") or b.get("bbox")
            if not isinstance(xy, (list, tuple)) or len(xy) != 4:
                continue
            raw_lbl = str(b.get("class_original") or b.get("label") or b.get("class_canonical") or "object")
            norm_boxes.append(
                {
                    "box_id": str(b.get("box_id") or f"sam3_{idx}"),
                    "xyxy": [round(float(v), 2) for v in xy],
                    "mask_tight_xyxy": [round(float(v), 2) for v in (b.get("mask_tight_xyxy") or xy)],
                    "confidence": round(max(0.0, min(1.0, float(b.get("confidence", 0.75)))), 4),
                    "class_original": raw_lbl,
                    "class_canonical": normalize_ontology_label(b.get("class_canonical") or raw_lbl),
                }
            )
        cache[iid] = {
            "model_name": "sam3_fp16_offline_cache",
            "model_resolved": str(rec.get("model_resolved") or "sam3_fp16_offline"),
            "weights_sha256": str(rec.get("weights_sha256") or "sam3_fp16_offline"),
            "family": SAM3_FAMILY,
            "supported_classes": None,
            "precision": str(rec.get("precision") or "fp16"),
            "text_prompts": list(rec.get("text_prompts") or []),
            "boxes": norm_boxes,
        }
    return cache


def load_sam3_offline_jsonl(path: Path) -> Dict[str, Dict[str, Any]]:
    return parse_sam3_offline_jsonl_text(Path(path).read_text(encoding="utf-8"))
