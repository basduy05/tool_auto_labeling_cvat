"""Pre-label a NEW image with the profile's own checkpoint and extract pre_nms_count the way S1 declares it.

Path: image bytes -> detector (same checkpoint/config as the S1 bundle) -> pre-NMS candidates -> final boxes
-> pre_nms_count per final box -> S1-shaped record -> CLC/ACE/correction scorers (unchanged).

S1 of PAL round 5 declares ``pre_nms_method = approximate_relaxed_nms`` with ``relaxed_nms_iou = 0.99`` and
``pre_nms_topk / pre_nms_assign_iou / pre_nms_same_class``. P1's extraction code is not in this repository,
so this module implements that declaration and NEVER scores with it until an offline validation report
(tools/prenms_validate.py) shows that, with the same checkpoint, it reproduces S1's boxes and counts on
S1 images. Without such a report every live image is "unavailable" with the reason; there is no fallback
(no count from the number of final boxes, no default 1, no confidence substitute).
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import math
import threading
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np

from autocvat.services.detector_execution import SpaceDetector, predict_rows, space_detector

EXTRACTOR_ID = "autocvat.prenms.relaxed_nms_assign"
EXTRACTOR_VERSION = "1"
VARIANTS = ("all_overlaps", "best_iou")
VALIDATION_SCHEMA = "m31.ace.prenms_validation.v1"
LIVE_RECORD_RUN_PREFIX = "live:"
MAX_IMAGE_BYTES = 25 * 1024 * 1024
FINAL_MAX_DET = 300          # ultralytics default for the standard (final) pass

# Acceptance rule for a validation report. Fixed BEFORE any run; engineering thresholds, not a scientific claim.
ACCEPTANCE = {"min_images": 30, "min_box_recall": 0.98, "min_box_precision": 0.98,
              "min_count_exact": 0.95, "max_p_tp_abs_diff_p95": 0.02}


class LiveError(Exception):
    def __init__(self, code: str, message: str, status: int = 422):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- pure geometry (unit tested)
def iou_matrix(a: Sequence[Sequence[float]], b: Sequence[Sequence[float]]) -> np.ndarray:
    a = np.asarray(a, dtype=float).reshape(-1, 4)
    b = np.asarray(b, dtype=float).reshape(-1, 4)
    if not len(a) or not len(b):
        return np.zeros((len(a), len(b)))
    x1 = np.maximum(a[:, None, 0], b[None, :, 0]); y1 = np.maximum(a[:, None, 1], b[None, :, 1])
    x2 = np.minimum(a[:, None, 2], b[None, :, 2]); y2 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
    area_a = (a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1])
    area_b = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    union = area_a[:, None] + area_b[None, :] - inter
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(union > 0, inter / union, 0.0)


def assign_counts(finals: Sequence[Mapping[str, Any]], candidates: Sequence[Mapping[str, Any]], *,
                  assign_iou: float, same_class: bool, variant: str) -> List[Optional[int]]:
    """pre_nms_count for each final box = number of pre-NMS candidates assigned to it.

    all_overlaps: a candidate counts for every final box it overlaps with IoU >= assign_iou.
    best_iou:     a candidate counts only for the final box it overlaps most (ties -> higher-conf final).
    Same class is required when same_class. A final box with no assigned candidate gets None (not 0, not 1):
    the candidate pass did not contain it, so the feature is unknown and the scorer must refuse.
    """
    if variant not in VARIANTS:
        raise LiveError("PRENMS_VARIANT", f"variant phải thuộc {VARIANTS}")
    if not finals:
        return []
    iou = iou_matrix([c["xyxy"] for c in candidates], [f["xyxy"] for f in finals])   # (n_cand, n_final)
    if same_class and len(candidates):
        same = np.array([[c["class_name"] == f["class_name"] for f in finals] for c in candidates])
        iou = np.where(same, iou, 0.0)
    ok = iou >= assign_iou
    counts = np.zeros(len(finals), dtype=int)
    if variant == "all_overlaps":
        counts = ok.sum(axis=0)
    else:
        rank = {j: r for r, j in enumerate(np.argsort([-float(f["conf"]) for f in finals], kind="stable"))}
        for i in range(len(candidates)):
            hits = [j for j in range(len(finals)) if ok[i, j]]
            if hits:
                counts[max(hits, key=lambda j: (iou[i, j], -rank[j]))] += 1
    return [int(c) if c > 0 else None for c in counts]


# ---------------------------------------------------------------- detector passes
def _map_boxes(boxes, mapping: Mapping[str, str]) -> List[Dict[str, Any]]:
    out = []
    for xy, cls, conf in boxes:
        name = mapping.get(str(int(cls)))
        if name is None:
            raise LiveError("LIVE_CLASS_MAPPING", f"Detector xuất class id {int(cls)} ngoài class mapping của bundle", 409)
        out.append({"xyxy": [float(v) for v in xy], "class_name": name, "conf": float(conf)})
    return out


def pass_configs(manifest: Mapping[str, Any], device: str = "cpu") -> Tuple[Dict[str, Any], Dict[str, Any]]:
    cfg = manifest.get("inference_config") or {}
    p1 = (manifest.get("extensions") or {}).get("p1") or {}
    need = ("imgsz", "conf_threshold", "nms_iou", "pre_nms_topk", "pre_nms_assign_iou", "pre_nms_same_class")
    missing = [k for k in need if cfg.get(k) is None] + ([] if p1.get("relaxed_nms_iou") is not None else ["relaxed_nms_iou"])
    if missing:
        raise LiveError("LIVE_CONFIG_INCOMPLETE", f"Bundle thiếu cấu hình để trích pre_nms_count: {missing}", 409)
    common = {"imgsz": int(cfg["imgsz"]), "conf": float(cfg["conf_threshold"]), "device": device,
              "verbose": False, "save": False, "agnostic_nms": False, "half": False, "augment": False}
    final = {**common, "iou": float(cfg["nms_iou"]), "max_det": FINAL_MAX_DET}
    relaxed = {**common, "iou": float(p1["relaxed_nms_iou"]), "max_det": int(cfg["pre_nms_topk"])}
    return final, relaxed


def extract(detector, image, manifest: Mapping[str, Any], variant: str, device: str = "cpu") -> Dict[str, Any]:
    """Two passes of the same detector on the same image: standard NMS -> final boxes (the pre-label);
    relaxed NMS (top-k) -> pre-NMS candidate approximation. Returns final boxes with pre_nms_count."""
    return with_counts(run_passes(detector, image, manifest, device), manifest, variant)


def run_passes(detector, image, manifest: Mapping[str, Any], device: str = "cpu") -> Dict[str, Any]:
    mapping = ((manifest.get("extensions") or {}).get("p1") or {}).get("detector_class_mapping") or {}
    if isinstance(detector, SpaceDetector):
        device = "cuda"
    final_cfg, relaxed_cfg = pass_configs(manifest, device)
    (final_rows, candidate_rows), used_device = predict_rows(detector, image, [final_cfg, relaxed_cfg])
    final_cfg['device'] = relaxed_cfg['device'] = used_device
    finals = _map_boxes(final_rows, mapping)
    cands = _map_boxes(candidate_rows, mapping)
    return {"finals": finals, "candidates": cands, "pass_configs": {"final": final_cfg, "relaxed": relaxed_cfg}}


def with_counts(passes: Mapping[str, Any], manifest: Mapping[str, Any], variant: str) -> Dict[str, Any]:
    cfg = manifest["inference_config"]
    finals, cands = passes["finals"], passes["candidates"]
    counts = assign_counts(finals, cands, assign_iou=float(cfg["pre_nms_assign_iou"]),
                           same_class=bool(cfg["pre_nms_same_class"]), variant=variant)
    order = sorted(range(len(finals)), key=lambda i: -finals[i]["conf"])
    boxes = [{**finals[i], "pre_nms_count": counts[i]} for i in order]
    return {"boxes": boxes, "n_candidates": len(cands), "pass_configs": passes["pass_configs"]}


def extractor_identity(manifest: Mapping[str, Any], variant: str) -> Dict[str, Any]:
    p1 = (manifest.get("extensions") or {}).get("p1") or {}
    return {"extractor_id": EXTRACTOR_ID, "extractor_version": EXTRACTOR_VERSION, "variant": variant,
            "implements_pre_nms_method": p1.get("pre_nms_method") or manifest.get("pre_nms_method"),
            "weights_sha256": manifest.get("weights_sha256"), "class_mapping_id": manifest.get("class_mapping_id"),
            "detector_class_mapping": p1.get("detector_class_mapping"),
            "inference_config": manifest.get("inference_config"), "relaxed_nms_iou": p1.get("relaxed_nms_iou"),
            "final_max_det": FINAL_MAX_DET}


def build_record(manifest: Mapping[str, Any], image_id: str, image_bytes: bytes, width: int, height: int,
                 extraction: Mapping[str, Any], ident: Mapping[str, Any], validation_sha: str) -> Dict[str, Any]:
    """S1-shaped record (m31.pal.prediction.v1) for a live prediction. box ids use ':live:' so they can never
    be confused with S1's ':det:' ids; run_id marks the source."""
    p1 = (manifest.get("extensions") or {}).get("p1") or {}
    return {"schema_version": "m31.pal.prediction.v1",
            "run_id": f"{LIVE_RECORD_RUN_PREFIX}{EXTRACTOR_ID}@{EXTRACTOR_VERSION}",
            "round_id": manifest.get("round_id"), "detector_id": manifest.get("detector_id"),
            "weights_sha256": manifest.get("weights_sha256"), "is_fixture": False,
            "image_id": image_id, "image_sha256": sha256_bytes(image_bytes),
            "image_width": int(width), "image_height": int(height),
            "pre_nms_method": p1.get("pre_nms_method") or "approximate_relaxed_nms",
            "boxes": [{"box_id": f"{image_id}:live:{k:04d}", "xyxy": b["xyxy"], "class_name": b["class_name"],
                       "conf": b["conf"], "pre_nms_count": b["pre_nms_count"]}
                      for k, b in enumerate(extraction["boxes"])],
            "extensions": {"live": {**ident, "validation_report_sha256": validation_sha,
                                    "n_candidates": extraction.get("n_candidates"),
                                    "pass_configs": extraction.get("pass_configs"), "source": "live_detector"}}}


# ---------------------------------------------------------------- compatibility gate
def _resolve(root: Path, value: Optional[str]) -> Optional[Path]:
    if not value:
        return None
    p = Path(value)
    return (p if p.is_absolute() else Path(root) / p).resolve()


def live_status(root: Path, profile: Mapping[str, Any], manifest: Mapping[str, Any], s1_sha: str,
                clc_sha: str) -> Dict[str, Any]:
    """Can this profile score new images? Every check names its reason; nothing is assumed."""
    cfg = profile.get("live_detector") or {}
    out: Dict[str, Any] = {"status": "unavailable", "extractor_id": EXTRACTOR_ID, "extractor_version": EXTRACTOR_VERSION,
                           "weights_path": None, "weights_sha256": None, "validation_report": None,
                           "validation_report_sha256": None, "variant": None, "validation": None, "reasons": []}
    reasons = out["reasons"]
    p1 = (manifest.get("extensions") or {}).get("p1") or {}
    if (p1.get("pre_nms_method") or manifest.get("pre_nms_method")) != "approximate_relaxed_nms":
        reasons.append({"code": "LIVE_METHOD_UNSUPPORTED",
                        "message": f"S1 dùng pre_nms_method {p1.get('pre_nms_method')!r}; bộ trích này chỉ cài approximate_relaxed_nms"})
    try:
        pass_configs(manifest)
    except LiveError as exc:
        reasons.append({"code": exc.code, "message": exc.message})
    mapping = p1.get("detector_class_mapping") or {}
    if not mapping or sorted(mapping.values()) != sorted(manifest.get("class_names") or []):
        reasons.append({"code": "LIVE_CLASS_MAPPING", "message": "Bundle không có detector_class_mapping khớp class_names"})
    weights = _resolve(root, cfg.get("weights") or profile.get("proposal_weights"))
    out["weights_path"] = str(weights) if weights else None
    if not weights or not weights.is_file():
        reasons.append({"code": "LIVE_WEIGHTS_MISSING",
                        "message": f"Chưa có file weights của checkpoint {str(manifest.get('weights_sha256'))[:12]} "
                                   f"({weights or 'chưa cấu hình live_detector.weights'}); không dùng model khác thay thế"})
    report_path = _resolve(root, cfg.get("extractor_validation"))
    out["validation_report"] = str(report_path) if report_path else None
    if not report_path or not report_path.is_file():
        reasons.append({"code": "LIVE_EXTRACTOR_NOT_VALIDATED",
                        "message": "Chưa có báo cáo đối chiếu bộ trích pre_nms_count với S1 (tools/prenms_validate.py); "
                                   "chưa chứng minh đặc trưng tương thích với CLC nên không chấm"})
    if reasons:
        return out
    report = json.loads(report_path.read_text(encoding="utf-8"))
    out["validation_report_sha256"] = _sha_file(report_path)
    problems = validate_report(report, manifest, s1_sha, clc_sha)
    if problems:
        reasons.extend({"code": "LIVE_VALIDATION_MISMATCH", "message": p} for p in problems)
        return out
    variant = report["selected_variant"]
    out.update(variant=variant, validation={"selected_variant": variant, "acceptance": report["acceptance"],
                                            "metrics": report["variants"][variant]["metrics"],
                                            "n_images": report["variants"][variant]["metrics"]["n_images"],
                                            "created_at": report.get("created_at"),
                                            "device": report.get("device")})
    weights_sha = _sha_file(weights)
    out["weights_sha256"] = weights_sha
    if weights_sha != manifest.get("weights_sha256"):
        reasons.append({"code": "LIVE_WEIGHTS_MISMATCH",
                        "message": f"Weights {weights_sha[:12]} không phải checkpoint của S1/CLC/policy "
                                   f"{str(manifest.get('weights_sha256'))[:12]}; không fallback"})
        return out
    out["status"] = "available"
    return out


def validate_report(report: Mapping[str, Any], manifest: Mapping[str, Any], s1_sha: str, clc_sha: str) -> List[str]:
    problems = []
    if report.get("schema_version") != VALIDATION_SCHEMA:
        problems.append(f"schema báo cáo phải là {VALIDATION_SCHEMA}")
        return problems
    if report.get("extractor_id") != EXTRACTOR_ID or str(report.get("extractor_version")) != EXTRACTOR_VERSION:
        problems.append(f"báo cáo dành cho bộ trích {report.get('extractor_id')}@{report.get('extractor_version')}, "
                        f"mã hiện tại là {EXTRACTOR_ID}@{EXTRACTOR_VERSION}: chạy lại đối chiếu")
    if report.get("weights_sha256") != manifest.get("weights_sha256"):
        problems.append("báo cáo đối chiếu chạy bằng checkpoint khác bundle")
    if report.get("inference_config") != manifest.get("inference_config"):
        problems.append("báo cáo đối chiếu dùng inference_config khác bundle")
    p1 = (manifest.get("extensions") or {}).get("p1") or {}
    if report.get("relaxed_nms_iou") != p1.get("relaxed_nms_iou"):
        problems.append("báo cáo đối chiếu dùng relaxed_nms_iou khác bundle")
    if report.get("class_mapping_id") != manifest.get("class_mapping_id"):
        problems.append("báo cáo đối chiếu dùng class mapping khác")
    if report.get("s1_sha256") != s1_sha:
        problems.append("báo cáo đối chiếu với S1 khác S1 hiện tại")
    if report.get("clc_params_sha256") != clc_sha:
        problems.append("báo cáo tính chênh lệch p_tp bằng CLC khác CLC hiện tại")
    if report.get("acceptance") != ACCEPTANCE:
        problems.append("báo cáo dùng ngưỡng chấp nhận khác ngưỡng cố định của mã")
    variant = report.get("selected_variant")
    if variant not in VARIANTS or variant not in (report.get("variants") or {}):
        problems.append("báo cáo không chọn được biến thể nào đạt ngưỡng")
    elif not passes(report["variants"][variant].get("metrics") or {}):
        problems.append(f"biến thể {variant} không đạt ngưỡng chấp nhận")
    return problems


def passes(m: Mapping[str, Any]) -> bool:
    try:
        return (m["n_images"] >= ACCEPTANCE["min_images"] and m["box_recall"] >= ACCEPTANCE["min_box_recall"]
                and m["box_precision"] >= ACCEPTANCE["min_box_precision"]
                and m["count_exact"] >= ACCEPTANCE["min_count_exact"]
                and m["p_tp_abs_diff_p95"] is not None and m["p_tp_abs_diff_p95"] <= ACCEPTANCE["max_p_tp_abs_diff_p95"])
    except (KeyError, TypeError):
        return False


# ---------------------------------------------------------------- detector loading (lazy; never at server start)
_DETECTORS: Dict[str, Any] = {}
_DETECT_LOCK = threading.Lock()


def load_detector(weights: Path, expected_sha: str, mapping: Mapping[str, str]):
    sha = _sha_file(weights)
    if sha != expected_sha:
        raise LiveError("LIVE_WEIGHTS_MISMATCH", "Weights không đúng checkpoint của bundle; không fallback", 409)
    det = space_detector(sha)
    if det is None and sha in _DETECTORS:
        return _DETECTORS[sha]
    if det is None:
        from ultralytics import YOLO

        det = YOLO(str(weights))
    if len(det.names) != len(mapping):
        raise LiveError("LIVE_CLASS_MAPPING", f"Detector có {len(det.names)} lớp, mapping bundle có {len(mapping)}", 409)
    if not isinstance(det, SpaceDetector):
        _DETECTORS[sha] = det
    return det


def decode_image(b64: str) -> Tuple[bytes, Any]:
    if not isinstance(b64, str) or not b64:
        raise LiveError("LIVE_IMAGE_MISSING", "Thiếu ảnh (image_base64)")
    if b64.startswith("data:"):
        b64 = b64.split(",", 1)[-1]
    try:
        data = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise LiveError("LIVE_IMAGE_INVALID", "image_base64 không hợp lệ") from exc
    if not data or len(data) > MAX_IMAGE_BYTES:
        raise LiveError("LIVE_IMAGE_INVALID", "Ảnh rỗng hoặc quá lớn")
    import cv2
    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise LiveError("LIVE_IMAGE_INVALID", "Không giải mã được ảnh")
    return data, image


def finite_box(b: Mapping[str, Any], w: int, h: int) -> bool:
    try:
        x1, y1, x2, y2 = map(float, b["xyxy"])
    except (KeyError, TypeError, ValueError):
        return False
    return all(map(math.isfinite, (x1, y1, x2, y2))) and 0 <= x1 < x2 <= w and 0 <= y1 < y2 <= h
