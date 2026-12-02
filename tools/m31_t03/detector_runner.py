"""Fail-closed detector loading and CPU inference runner for M31 T-03.

Reuses T-05 detector_adapter and m31_core.guards to ensure identical weight resolution,
SHA-256 verification, clamped xyxy coordinates, forbidden-substitution checks, and
m31.prediction.v1 schema emission while adding CPU latency and psutil RSS telemetry.
"""

from __future__ import annotations

import os
import platform
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

import cv2

from detector_adapter import (
    BDD10_CLASSES,
    ModelIdentityMismatchError,
    ModelWeightsNotFoundError,
    _clamp_xyxy,
    _normalize_confidence,
    compute_file_sha256,
    extract_model_class_names,
    resolve_weights,
    supported_classes_for_scope,
)
from m31_core.guards import validate_normalized_prediction

try:
    import psutil
except ImportError:  # pragma: no cover - fallback when psutil is absent
    psutil = None

FORBIDDEN_COCO_SUBSTITUTIONS: Dict[str, tuple[str, ...]] = {
    "person": ("pedestrian", "rider"),
    "stop sign": ("traffic sign",),
}


def ensure_ultralytics_config_dir(config_dir: Optional[Path] = None) -> Path:
    """Point YOLO_CONFIG_DIR to a writable workspace folder before importing ultralytics."""
    target = config_dir or Path.cwd() / "scratch" / "yolo_cfg"
    target.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("YOLO_CONFIG_DIR", str(target.resolve()))
    return target


def get_rss_memory_mb() -> Optional[float]:
    """Return current process RSS memory in MiB, or None if psutil is unavailable."""
    if psutil is None:
        return None
    proc = psutil.Process(os.getpid())
    return round(proc.memory_info().rss / (1024.0 * 1024.0), 2)


def get_dependency_versions() -> Dict[str, str]:
    """Collect installed runtime and evaluation package versions."""
    import importlib.metadata

    versions: Dict[str, str] = {
        "python": platform.python_version(),
        "opencv": getattr(cv2, "__version__", "unknown"),
        "psutil": getattr(psutil, "__version__", "unavailable") if psutil else "unavailable",
    }
    for pkg in ("torch", "ultralytics", "pycocotools", "numpy", "pandas", "jsonschema"):
        try:
            versions[pkg] = importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            versions[pkg] = "unavailable"
    return versions


def compute_sha256(file_path: Path | str) -> str:
    """Delegate SHA-256 calculation to T-05 detector_adapter."""
    return compute_file_sha256(file_path)


def normalize_label_name(
    raw_label: str,
    aliases_to_target: Optional[Dict[str, str]] = None,
) -> str:
    """Normalize a class name, optionally applying explicit alias overrides."""
    cleaned = str(raw_label).strip().lower()
    if not aliases_to_target:
        return cleaned
    lower_map = {str(k).strip().lower(): str(v).strip().lower() for k, v in aliases_to_target.items()}
    return lower_map.get(cleaned, cleaned)


def resolve_scope_id(scope_id: Optional[str], scope_kind: Optional[str] = None) -> str:
    """Normalize scope identifier to canonical T-05 scope_id ('bdd10' or 'coco7_bdd10_fallback')."""
    if scope_id in ("bdd10", "coco7_bdd10_fallback"):
        return str(scope_id)
    kind = str(scope_kind or "").strip().lower()
    if kind in ("bdd10", "bdd10_full"):
        return "bdd10"
    if kind in ("coco7", "coco_mapped", "coco7_bdd10_fallback", "", "unknown"):
        return "coco7_bdd10_fallback"
    raise ValueError(f"Unsupported detector scope '{scope_id or scope_kind}'.")


def validate_prediction_aliases(
    scope_id: str,
    raw_class_names: Dict[str, str],
    pred_aliases: Dict[str, str],
) -> None:
    """Enforce m31/scope_policy.json: prohibit sneaky COCO->BDD10 class substitutions."""
    lower_aliases = {str(k).strip().lower(): str(v).strip().lower() for k, v in pred_aliases.items()}
    if scope_id == "coco7_bdd10_fallback":
        for src, forbidden_targets in FORBIDDEN_COCO_SUBSTITUTIONS.items():
            target = lower_aliases.get(src)
            if target in forbidden_targets:
                raise ValueError(
                    f"POLICY VIOLATION: COCO scope forbids mapping '{src}' -> '{target}'."
                )
        return

    raw_lower_values = {str(v).strip().lower() for v in raw_class_names.values()}
    if lower_aliases.get("person") == "pedestrian":
        if "rider" not in raw_lower_values or "traffic sign" not in raw_lower_values:
            raise ValueError(
                "POLICY VIOLATION: Mapping 'person' -> 'pedestrian' under scope 'bdd10' is only allowed "
                "for checkpoints whose metadata defines separate 'rider' and 'traffic sign' classes."
            )


@dataclass
class DetectorSpec:
    """Configuration for one detector candidate synced with T-05 defaults."""

    candidate_id: str
    family: str
    weights_path: str
    expected_sha256: Optional[str] = None
    imgsz: int = 640
    conf: float = 0.25
    iou: float = 0.65
    precision: str = "fp32"
    device: str = "cpu"
    scope_id: Optional[str] = None
    scope_kind: str = "coco_mapped"
    class_names_source: str = "model_weights_metadata"
    pred_aliases: Dict[str, str] = field(default_factory=dict)
    train_data_provenance: str = "unspecified"
    usage_status: str = "exploratory"
    task: str = "detect"


@dataclass
class InferenceRunResult:
    """Container pairing strict m31.prediction.v1 payload with CPU profiler telemetry."""

    prediction: Dict[str, Any]
    split: str
    scene_id: str
    candidate_id: str
    image_path: str
    rss_mb: Optional[float]
    supported_box_count: int
    total_box_count: int
    status: str = "ok"
    error: Optional[str] = None


class FailClosedDetector:
    """Fail-closed YOLO detector wrapper delegating identity/normalization to T-05 detector_adapter."""

    def __init__(
        self,
        spec: DetectorSpec,
        target_classes: Iterable[str] = BDD10_CLASSES,
        pred_aliases: Optional[Dict[str, str]] = None,
        model_loader: Optional[Callable[[Path, DetectorSpec], Any]] = None,
    ) -> None:
        self.spec = spec
        self.scope_id = resolve_scope_id(spec.scope_id, spec.scope_kind)
        self.target_classes = [str(c).strip().lower() for c in target_classes]
        self.pred_aliases = dict(pred_aliases if pred_aliases is not None else (spec.pred_aliases or {}))

        try:
            weights_file, actual_sha, fallback_used = resolve_weights(
                spec.weights_path,
                allow_fallback=False,
                expected_sha256=spec.expected_sha256,
            )
        except ModelWeightsNotFoundError as exc:
            raise FileNotFoundError(
                f"FAIL-CLOSED: Missing weights for '{spec.candidate_id}' at '{spec.weights_path}'. {exc}"
            ) from exc
        except ModelIdentityMismatchError as exc:
            raise ValueError(f"FAIL-CLOSED: SHA-256 mismatch for '{spec.candidate_id}': {exc}") from exc

        self.weights_file = weights_file
        self.model_resolved_path = str(weights_file)
        repo_root = Path(__file__).resolve().parent.parent.parent
        try:
            self.weights_portable_path = weights_file.resolve().relative_to(repo_root.resolve()).as_posix()
        except ValueError:
            self.weights_portable_path = str(weights_file)
        self.model_resolved = weights_file.name
        self.sha256 = actual_sha
        self.fallback_used = fallback_used

        if model_loader is not None:
            self.model = model_loader(weights_file, spec)
        else:
            ensure_ultralytics_config_dir()
            from ultralytics import YOLO

            self.model = YOLO(self.model_resolved_path, task=spec.task)

        self.raw_class_names = extract_model_class_names(self.model)
        validate_prediction_aliases(self.scope_id, self.raw_class_names, self.pred_aliases)

        self.class_names_source = (
            "explicit_mapping_verified"
            if (self.pred_aliases or spec.class_names_source == "explicit_mapping_verified")
            else "model_weights_metadata"
        )
        self.mapped_class_names = {
            cid: normalize_label_name(name, self.pred_aliases)
            for cid, name in self.raw_class_names.items()
        }

        scope_supported = set(supported_classes_for_scope(self.scope_id))
        target_set = set(self.target_classes)
        mapped_set = set(self.mapped_class_names.values())
        self.supported_target_classes = sorted(target_set & scope_supported & mapped_set)
        self.unsupported_target_classes = sorted(target_set - set(self.supported_target_classes))
        self.dependency_versions = get_dependency_versions()

    def build_manifest(self) -> Dict[str, Any]:
        """Build complete provenance and configuration manifest matching T-03 + T-05."""
        return {
            "candidate_id": self.spec.candidate_id,
            "family": self.spec.family,
            "model_requested": self.spec.weights_path,
            "model_resolved": self.model_resolved,
            "weights_path": self.weights_portable_path,
            "weights_sha256": self.sha256,
            "scope_id": self.scope_id,
            "scope_mode": "bdd10_full" if not self.unsupported_target_classes else "coco_fallback_with_gap",
            "class_names_source": self.class_names_source,
            "inference_config": {
                "imgsz": int(self.spec.imgsz),
                "conf_threshold": float(self.spec.conf),
                "iou_threshold": float(self.spec.iou),
                "device": str(self.spec.device),
            },
            "precision": self.spec.precision,
            "raw_class_names": self.raw_class_names,
            "mapped_class_names": self.mapped_class_names,
            "supported_target_classes": self.supported_target_classes,
            "unsupported_target_classes": self.unsupported_target_classes,
            "train_data_provenance": self.spec.train_data_provenance,
            "usage_status": self.spec.usage_status,
            "dependency_versions": self.dependency_versions,
        }

    def predict_image(
        self,
        image_path: Path,
        image_id: str,
        split: str = "tune",
        scene_id: str = "unknown",
        image_sha256: Optional[str] = None,
    ) -> InferenceRunResult:
        """Run inference and emit strict m31.prediction.v1 payload + profiler telemetry."""
        img_p = Path(image_path)
        if not img_p.is_file():
            raise FileNotFoundError(f"Image not found: '{img_p}'")

        img = cv2.imread(str(img_p))
        if img is None:
            raise ValueError(f"Failed to decode image '{img_p}' with OpenCV.")
        height, width = img.shape[:2]
        img_hash = image_sha256 or compute_file_sha256(img_p)

        t0 = time.perf_counter()
        predict_kwargs: Dict[str, Any] = {
            "source": img,
            "imgsz": self.spec.imgsz,
            "conf": self.spec.conf,
            "iou": self.spec.iou,
            "device": self.spec.device,
            "verbose": False,
        }
        if self.spec.precision.lower() == "fp16" and self.spec.device != "cpu":
            predict_kwargs["half"] = True
        results = self.model.predict(**predict_kwargs)
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        rss_mb = get_rss_memory_mb()

        supported_set = set(supported_classes_for_scope(self.scope_id))
        norm_boxes: List[Dict[str, Any]] = []
        res0 = results[0] if results else None
        raw_boxes = getattr(res0, "boxes", None)
        if raw_boxes is not None and len(raw_boxes) > 0:
            xyxy_list = raw_boxes.xyxy.cpu().tolist()
            conf_list = raw_boxes.conf.cpu().tolist()
            cls_list = raw_boxes.cls.cpu().int().tolist()

            for idx, (coords, raw_conf, raw_cls) in enumerate(zip(xyxy_list, conf_list, cls_list)):
                clamped = _clamp_xyxy(coords, width, height)
                if clamped is None:
                    continue
                cls_orig = self.raw_class_names.get(str(int(raw_cls)), f"class_{int(raw_cls)}")
                cls_canon = normalize_label_name(cls_orig, self.pred_aliases)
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
            "image_hash": img_hash,
            "image_width": int(width),
            "image_height": int(height),
            "model_requested": self.spec.weights_path,
            "model_resolved": self.model_resolved,
            "weights_sha256": self.sha256,
            "class_names_source": self.class_names_source,
            "scope_id": self.scope_id,
            "inference_config": {
                "imgsz": int(self.spec.imgsz),
                "conf_threshold": float(self.spec.conf),
                "iou_threshold": float(self.spec.iou),
                "device": str(self.spec.device),
            },
            "raw_confidence_scale": "0_1",
            "latency_ms": latency_ms,
            "boxes": norm_boxes,
        }
        validate_normalized_prediction(prediction)

        supported_count = sum(1 for b in norm_boxes if b["in_supported_scope"])
        return InferenceRunResult(
            prediction=prediction,
            split=split,
            scene_id=scene_id,
            candidate_id=self.spec.candidate_id,
            image_path=str(img_p),
            rss_mb=rss_mb,
            supported_box_count=supported_count,
            total_box_count=len(norm_boxes),
            status="ok",
            error=None,
        )
