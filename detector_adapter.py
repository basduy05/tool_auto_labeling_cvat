"""Detector adapter for AutoCVAT + M31.

Provides fail-closed model weight resolution, SHA-256 provenance tracking,
installed-vs-catalog inspection, prediction normalization (xyxy in original
image pixels, confidence in [0.0, 1.0]), and prediction cache I/O.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


BASE_DIR = Path(__file__).resolve().parent

DEFAULT_MODEL_CATALOG: Tuple[str, ...] = (
    "bdd10_best.pt",
    "yolo11m.pt",
    "yolo11s.pt",
    "yolo11n.pt",
    "yolo26m.pt",
    "yoloe-26s.pt",
    "yoloe-26s-seg-pf.pt",
    "vinai_vehicle_best.pt",
    "yolo11_face_dms.pt",
    "yolo11n-pose.pt",
    "yolo11m-pose.pt",
    "yolov8m-seg.pt",
    "yolo11n-seg.pt",
    "sam2.1_b.pt",
    "mobile_sam.pt",
)

BDD10_VERIFIED_SHA256 = "47a879aff374b22093da1744812f15b8b586e3b15b7a9b52a099f4c7d1e43ac0"
BDD10_VERIFIED_PRED_ALIASES: Dict[str, str] = {
    "person": "pedestrian",
    "bike": "bicycle",
    "motor": "motorcycle",
}

BDD10_CLASSES: Tuple[str, ...] = (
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
)

COCO7_FALLBACK_CLASSES: Tuple[str, ...] = (
    "car",
    "truck",
    "bus",
    "train",
    "motorcycle",
    "bicycle",
    "traffic light",
)

_SHA256_CACHE: Dict[Tuple[str, int, int], str] = {}


class ModelWeightsNotFoundError(FileNotFoundError):
    """Raised when requested model weights cannot be resolved on disk."""


class ModelIdentityMismatchError(ValueError):
    """Raised when resolved model weights do not match expected SHA-256."""


@dataclass(frozen=True)
class ModelIdentity:
    """Verified provenance metadata for a resolved model weights file."""

    model_requested: str
    model_resolved: str
    resolved_path: str
    weights_sha256: str
    fallback_used: bool
    task: Optional[str]
    class_names: Dict[str, str]
    class_names_source: str = "model_weights_metadata"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def compute_file_sha256(path: str | Path) -> str:
    """Compute and cache SHA-256 hex digest keyed by (abs_path, size, mtime_ns)."""
    p = Path(path).resolve()
    st = p.stat()
    key = (str(p), st.st_size, st.st_mtime_ns)
    cached = _SHA256_CACHE.get(key)
    if cached is not None:
        return cached
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    digest = h.hexdigest()
    _SHA256_CACHE[key] = digest
    return digest


def _default_search_dirs(base_dir: Optional[Path] = None) -> List[Path]:
    root = Path(base_dir) if base_dir is not None else BASE_DIR
    return [
        root / "weights",
        root,
        root.parent,
        Path.cwd(),
    ]


def find_weights_path(model_name: str, search_dirs: Optional[Sequence[Path]] = None) -> Optional[Path]:
    """Locate an exact weights file on disk without silent fallback."""
    if not model_name or not str(model_name).strip():
        return None
    candidate = Path(model_name)
    if candidate.is_file():
        return candidate.resolve()

    dirs = list(search_dirs) if search_dirs is not None else _default_search_dirs()
    for d in dirs:
        p = Path(d) / model_name
        if p.is_file():
            return p.resolve()
    return None


def inspect_model_catalog(
    known_catalog: Sequence[str] = DEFAULT_MODEL_CATALOG,
    base_dir: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Return installed vs catalog-available status for every model."""
    root = Path(base_dir) if base_dir is not None else BASE_DIR
    search_dirs = [root / "weights", root, root.parent]
    discovered: Dict[str, Path] = {}
    for d in search_dirs:
        if d.is_dir():
            for pt_file in sorted(d.glob("*.pt")):
                discovered.setdefault(pt_file.name, pt_file.resolve())

    all_names = sorted(set(known_catalog) | set(discovered.keys()))
    catalog: List[Dict[str, Any]] = []
    for name in all_names:
        resolved = discovered.get(name) or find_weights_path(name, search_dirs=search_dirs)
        installed = resolved is not None and resolved.is_file()
        catalog.append(
            {
                "name": name,
                "installed": installed,
                "available": True,
                "status": "installed" if installed else "available_not_installed",
                "resolved_path": str(resolved) if installed else None,
                "sha256": compute_file_sha256(resolved) if installed else None,
            }
        )
    return catalog


def get_installed_model_names(
    known_catalog: Sequence[str] = DEFAULT_MODEL_CATALOG,
    base_dir: Optional[Path] = None,
) -> List[str]:
    """Return sorted list of model filenames actually present on disk."""
    return [item["name"] for item in inspect_model_catalog(known_catalog, base_dir) if item["installed"]]


def extract_model_class_names(model_obj: Any) -> Dict[str, str]:
    """Read class names directly from loaded model metadata (never from filename)."""
    names = getattr(model_obj, "names", None)
    if isinstance(names, dict):
        return {str(k): str(v) for k, v in names.items()}
    if isinstance(names, (list, tuple)):
        return {str(i): str(v) for i, v in enumerate(names)}
    return {}


def resolve_weights(
    model_name: str,
    allow_fallback: bool = False,
    expected_sha256: Optional[str] = None,
    search_dirs: Optional[Sequence[Path]] = None,
) -> Tuple[Path, str, bool]:
    """Resolve weights path and SHA-256; fail closed when allow_fallback=False."""
    target = find_weights_path(model_name, search_dirs=search_dirs)
    fallback_used = False

    if target is None:
        if not allow_fallback:
            raise ModelWeightsNotFoundError(
                f"Requested weights '{model_name}' not found on disk (fail-closed mode)."
            )
        lower = model_name.lower()
        if "-seg" in lower or "sam" in lower:
            fallback_name = "yolo11n-seg.pt"
        elif "-pose" in lower:
            fallback_name = "yolo11n-pose.pt"
        else:
            fallback_name = "yolo11m.pt"
        target = find_weights_path(fallback_name, search_dirs=search_dirs)
        if target is None:
            raise ModelWeightsNotFoundError(
                f"Requested weights '{model_name}' and fallback '{fallback_name}' not found on disk."
            )
        fallback_used = True

    actual_sha = compute_file_sha256(target)
    if expected_sha256 and actual_sha.lower() != expected_sha256.strip().lower():
        raise ModelIdentityMismatchError(
            f"SHA-256 mismatch for '{model_name}' ({target}): expected {expected_sha256}, got {actual_sha}."
        )
    return target, actual_sha, fallback_used


def canonicalize_class_name(
    raw_label: str,
    *,
    scope_id: str,
    weights_sha256: str = "",
) -> Tuple[str, bool]:
    """Normalize a raw predicted class name without inventing COCO->BDD mappings.

    Applies verified BDD10 weight aliases (person->pedestrian, bike->bicycle,
    motor->motorcycle) only for verified BDD10 checkpoints under bdd10 scope.
    """
    canon = str(raw_label).strip().lower()
    if (
        scope_id == "bdd10"
        and str(weights_sha256).strip().lower() == BDD10_VERIFIED_SHA256
        and canon in BDD10_VERIFIED_PRED_ALIASES
    ):
        return BDD10_VERIFIED_PRED_ALIASES[canon], True
    return canon, False


def supported_classes_for_scope(scope_id: str) -> Tuple[str, ...]:
    """Return canonical supported class names for a declared scope_id."""
    if scope_id == "bdd10":
        return BDD10_CLASSES
    if scope_id == "coco7_bdd10_fallback":
        return COCO7_FALLBACK_CLASSES
    raise ValueError(f"Unsupported scope_id '{scope_id}'. Expected 'bdd10' or 'coco7_bdd10_fallback'.")


def _normalize_confidence(raw_conf: Any, raw_scale: str) -> float:
    val = float(raw_conf)
    if raw_scale == "0_100":
        val = val / 100.0
    elif raw_scale != "0_1":
        raise ValueError(f"Invalid raw_confidence_scale '{raw_scale}'.")
    return max(0.0, min(1.0, round(val, 6)))


def _clamp_xyxy(coords: Sequence[Any], img_w: int, img_h: int) -> Optional[List[float]]:
    if len(coords) != 4:
        return None
    x1, y1, x2, y2 = [float(v) for v in coords]
    if x1 > x2:
        x1, x2 = x2, x1
    if y1 > y2:
        y1, y2 = y2, y1
    x1 = max(0.0, min(float(img_w), x1))
    x2 = max(0.0, min(float(img_w), x2))
    y1 = max(0.0, min(float(img_h), y1))
    y2 = max(0.0, min(float(img_h), y2))
    if x2 <= x1 or y2 <= y1:
        return None
    return [round(x1, 2), round(y1, 2), round(x2, 2), round(y2, 2)]


def adapt_autocvat_predict_response(
    raw_response: Dict[str, Any],
    *,
    image_id: str,
    image_hash: str,
    model_requested: str,
    model_resolved: str,
    weights_sha256: str,
    scope_id: str = "coco7_bdd10_fallback",
    inference_config: Optional[Dict[str, Any]] = None,
    class_names_source: str = "model_weights_metadata",
) -> Dict[str, Any]:
    """Normalize an AutoCVAT /predict response into m31.prediction.v1 schema."""
    img_w = int(raw_response.get("image_width") or 0)
    img_h = int(raw_response.get("image_height") or 0)
    if img_w <= 0 or img_h <= 0:
        raise ValueError("image_width and image_height must be positive integers.")

    supported = set(supported_classes_for_scope(scope_id))
    shapes = raw_response.get("shapes") or []

    # AutoCVAT /predict emits 0..100 integer confidence; detect cleanly.
    raw_confs = [s.get("confidence", 0.0) for s in shapes if s.get("confidence") is not None]
    raw_scale = "0_100" if any(float(c) > 1.0 for c in raw_confs) or all(isinstance(c, int) for c in raw_confs) and raw_confs else "0_1"
    # If explicitly zero-box, AutoCVAT /predict uses 0..100 convention.
    if not raw_confs:
        raw_scale = "0_100"

    used_verified_alias = False
    boxes: List[Dict[str, Any]] = []
    for idx, shape in enumerate(shapes):
        if shape.get("type", "rectangle") != "rectangle":
            continue
        xyxy = _clamp_xyxy(shape.get("points") or [], img_w, img_h)
        if xyxy is None:
            continue
        cls_orig = str(shape.get("label_name") or "object").strip()
        cls_canon, mapped = canonicalize_class_name(
            cls_orig,
            scope_id=scope_id,
            weights_sha256=weights_sha256,
        )
        used_verified_alias = used_verified_alias or mapped
        conf_norm = _normalize_confidence(shape.get("confidence", 0.0), raw_scale)
        boxes.append(
            {
                "box_id": f"b{idx}",
                "xyxy": xyxy,
                "confidence": conf_norm,
                "class_canonical": cls_canon,
                "class_original": cls_orig,
                "in_supported_scope": cls_canon in supported,
                "raw_immutable": True,
            }
        )

    effective_source = "explicit_mapping_verified" if used_verified_alias else class_names_source

    cfg = inference_config or {
        "imgsz": 640,
        "conf_threshold": 0.25,
        "iou_threshold": 0.65,
        "device": "cpu",
    }
    timing = raw_response.get("timing") or {}
    latency_ms = timing.get("inference_ms", timing.get("total_ms"))

    return {
        "schema_version": "m31.prediction.v1",
        "image_id": image_id,
        "image_hash": image_hash,
        "image_width": img_w,
        "image_height": img_h,
        "model_requested": model_requested,
        "model_resolved": model_resolved,
        "weights_sha256": weights_sha256,
        "class_names_source": effective_source,
        "scope_id": scope_id,
        "inference_config": cfg,
        "raw_confidence_scale": raw_scale,
        "latency_ms": float(latency_ms) if latency_ms is not None else None,
        "boxes": boxes,
    }


def run_yolo_inference(
    image_path: str | Path,
    model_name: str,
    *,
    image_id: Optional[str] = None,
    conf: float = 0.25,
    iou: float = 0.65,
    imgsz: int = 640,
    device: str = "cpu",
    scope_id: str = "coco7_bdd10_fallback",
    allow_fallback: bool = False,
    expected_sha256: Optional[str] = None,
    model_cache: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], ModelIdentity]:
    """Run local YOLO inference fail-closed and return normalized m31.prediction.v1."""
    import cv2
    from ultralytics import YOLO

    img_p = Path(image_path)
    if not img_p.is_file():
        raise FileNotFoundError(f"Image not found: {img_p}")
    img = cv2.imread(str(img_p))
    if img is None:
        raise ValueError(f"Failed to decode image: {img_p}")
    img_h, img_w = img.shape[:2]
    img_hash = compute_file_sha256(img_p)

    weights_path, weights_sha, fallback_used = resolve_weights(
        model_name,
        allow_fallback=allow_fallback,
        expected_sha256=expected_sha256,
    )
    cache = model_cache if model_cache is not None else {}
    cache_key = str(weights_path)
    if cache_key not in cache:
        cache[cache_key] = YOLO(str(weights_path))
    model = cache[cache_key]

    class_names = extract_model_class_names(model)
    identity = ModelIdentity(
        model_requested=model_name,
        model_resolved=weights_path.name,
        resolved_path=str(weights_path),
        weights_sha256=weights_sha,
        fallback_used=fallback_used,
        task=getattr(model, "task", None),
        class_names=class_names,
    )

    import time

    t0 = time.perf_counter()
    results = model.predict(img, imgsz=imgsz, conf=conf, iou=iou, device=device, verbose=False)
    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    used_verified_alias = False
    supported = set(supported_classes_for_scope(scope_id))
    boxes: List[Dict[str, Any]] = []
    if results and results[0].boxes is not None:
        r0 = results[0]
        xyxys = r0.boxes.xyxy.cpu().numpy().tolist()
        confs = r0.boxes.conf.cpu().numpy().tolist()
        clss = r0.boxes.cls.cpu().numpy().astype(int).tolist()
        for idx, (coords, score, cls_id) in enumerate(zip(xyxys, confs, clss)):
            xyxy = _clamp_xyxy(coords, img_w, img_h)
            if xyxy is None:
                continue
            cls_orig = class_names.get(str(cls_id), f"class_{cls_id}")
            cls_canon, mapped = canonicalize_class_name(
                cls_orig,
                scope_id=scope_id,
                weights_sha256=weights_sha,
            )
            used_verified_alias = used_verified_alias or mapped
            boxes.append(
                {
                    "box_id": f"b{idx}",
                    "xyxy": xyxy,
                    "confidence": _normalize_confidence(score, "0_1"),
                    "class_canonical": cls_canon,
                    "class_original": cls_orig,
                    "in_supported_scope": cls_canon in supported,
                    "raw_immutable": True,
                }
            )

    effective_source = "explicit_mapping_verified" if used_verified_alias else identity.class_names_source
    pred = {
        "schema_version": "m31.prediction.v1",
        "image_id": image_id or img_p.stem,
        "image_hash": img_hash,
        "image_width": img_w,
        "image_height": img_h,
        "model_requested": model_name,
        "model_resolved": identity.model_resolved,
        "weights_sha256": weights_sha,
        "class_names_source": effective_source,
        "scope_id": scope_id,
        "inference_config": {
            "imgsz": int(imgsz),
            "conf_threshold": float(conf),
            "iou_threshold": float(iou),
            "device": str(device),
        },
        "raw_confidence_scale": "0_1",
        "latency_ms": latency_ms,
        "boxes": boxes,
    }
    return pred, identity


def read_prediction_cache(cache_path: str | Path) -> List[Dict[str, Any]]:
    """Read normalized predictions from JSONL or JSON file."""
    p = Path(cache_path)
    text = p.read_text(encoding="utf-8").strip()
    if not text:
        return []
    if p.suffix.lower() == ".jsonl" or ("\n" in text and not text.startswith("[")):
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    data = json.loads(text)
    if isinstance(data, list):
        return data
    if isinstance(data, dict) and "predictions" in data:
        return list(data["predictions"])
    return [data]


def write_prediction_cache(predictions: Iterable[Dict[str, Any]], out_path: str | Path) -> int:
    """Write normalized predictions as JSONL."""
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with p.open("w", encoding="utf-8") as f:
        for item in predictions:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
            count += 1
    return count
