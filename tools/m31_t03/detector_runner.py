"""Fail-closed detector loading and CPU inference runner for M31 T-03."""

from __future__ import annotations

import hashlib
import os
import platform
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

import cv2

try:
    import psutil
except ImportError:  # pragma: no cover - fallback when psutil is absent
    psutil = None


def ensure_ultralytics_config_dir(config_dir: Optional[Path] = None) -> Path:
    """Ensure YOLO_CONFIG_DIR points to a writable directory before importing ultralytics."""
    target = config_dir or Path.cwd() / "scratch" / "yolo_cfg"
    target.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("YOLO_CONFIG_DIR", str(target.resolve()))
    return target


def compute_sha256(file_path: Path) -> str:
    """Compute lowercase SHA-256 hex digest of a file."""
    digest = hashlib.sha256()
    with open(file_path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def get_rss_memory_mb() -> Optional[float]:
    """Return current process RSS memory in MiB, or None if psutil is unavailable."""
    if psutil is None:
        return None
    proc = psutil.Process(os.getpid())
    return round(proc.memory_info().rss / (1024.0 * 1024.0), 2)


def get_dependency_versions() -> Dict[str, str]:
    """Collect actual installed runtime and evaluation dependency versions without side effects."""
    import importlib.metadata

    versions: Dict[str, str] = {
        "python": platform.python_version(),
        "opencv": getattr(cv2, "__version__", "unknown"),
        "psutil": getattr(psutil, "__version__", "unavailable") if psutil else "unavailable",
    }
    for pkg in ("torch", "ultralytics", "pycocotools", "numpy", "pandas"):
        try:
            versions[pkg] = importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            versions[pkg] = "unavailable"
    return versions


def normalize_confidence(value: float, allow_legacy_percent: bool = False) -> float:
    """Validate and normalize confidence score into [0.0, 1.0]."""
    conf = float(value)
    if 0.0 <= conf <= 1.0:
        return conf
    if allow_legacy_percent and 1.0 < conf <= 100.0:
        return round(conf / 100.0, 6)
    raise ValueError(f"Confidence score {conf} outside valid [0.0, 1.0] range.")


def normalize_label_name(
    raw_label: str,
    aliases_to_target: Optional[Dict[str, str]] = None,
) -> str:
    """Normalize a raw detector class name using explicit alias mapping."""
    cleaned = str(raw_label).strip().lower()
    if not aliases_to_target:
        return cleaned
    lower_map = {str(k).strip().lower(): str(v).strip().lower() for k, v in aliases_to_target.items()}
    return lower_map.get(cleaned, cleaned)


@dataclass
class DetectorSpec:
    """Configuration for one detector benchmark candidate."""

    candidate_id: str
    family: str
    weights_path: str
    expected_sha256: Optional[str] = None
    imgsz: int = 640
    conf: float = 0.25
    iou: float = 0.45
    precision: str = "fp32"
    device: str = "cpu"
    scope_kind: str = "unknown"
    task: str = "detect"


@dataclass
class DetectionBox:
    """Single detection prediction in original-image xyxy pixel coordinates."""

    label: str
    raw_label: str
    raw_class_id: int
    confidence: float
    bbox_xyxy: List[float]
    is_supported_target: bool = True


@dataclass
class InferenceRecord:
    """Per-image inference output, preserving zero-box records explicitly."""

    image_id: str
    split: str
    scene_id: str
    image_path: str
    width: int
    height: int
    candidate_id: str
    model_requested: str
    model_resolved: str
    sha256: str
    inference_ms: float
    rss_mb: Optional[float]
    num_detections: int
    detections: List[Dict[str, Any]] = field(default_factory=list)
    status: str = "ok"
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _extract_ultralytics_names(model: Any) -> Dict[int, str]:
    raw_names = getattr(model, "names", None)
    if isinstance(raw_names, dict):
        return {int(k): str(v) for k, v in raw_names.items()}
    if isinstance(raw_names, (list, tuple)):
        return {idx: str(name) for idx, name in enumerate(raw_names)}
    return {}


class FailClosedDetector:
    """Strict fail-closed detector wrapper with identity verification and CPU profiling."""

    def __init__(
        self,
        spec: DetectorSpec,
        target_classes: Iterable[str],
        aliases_to_target: Optional[Dict[str, str]] = None,
        model_loader: Optional[Callable[[Path, DetectorSpec], Any]] = None,
    ) -> None:
        self.spec = spec
        self.target_classes = [str(c).strip().lower() for c in target_classes]
        self.aliases_to_target = aliases_to_target or {}

        weights_file = Path(spec.weights_path)
        if not weights_file.exists() or not weights_file.is_file():
            raise FileNotFoundError(
                f"FAIL-CLOSED: Missing weights for '{spec.candidate_id}' at '{weights_file}'. "
                "Silent fallback is strictly prohibited."
            )

        self.model_resolved = str(weights_file.resolve())
        self.sha256 = compute_sha256(weights_file)

        if spec.expected_sha256:
            expected_clean = spec.expected_sha256.strip().lower()
            if self.sha256 != expected_clean:
                raise ValueError(
                    f"FAIL-CLOSED: SHA-256 mismatch for '{spec.candidate_id}'. "
                    f"Expected {expected_clean}, got {self.sha256}."
                )

        if model_loader is not None:
            self.model = model_loader(weights_file, spec)
        else:
            ensure_ultralytics_config_dir()
            from ultralytics import YOLO

            self.model = YOLO(self.model_resolved, task=spec.task)

        self.raw_class_names = _extract_ultralytics_names(self.model)
        self.mapped_class_names = {
            cid: normalize_label_name(name, self.aliases_to_target)
            for cid, name in self.raw_class_names.items()
        }
        target_set = set(self.target_classes)
        self.supported_target_classes = sorted(
            {mapped for mapped in self.mapped_class_names.values() if mapped in target_set}
        )
        self.unsupported_target_classes = sorted(target_set - set(self.supported_target_classes))
        self.dependency_versions = get_dependency_versions()

    def build_manifest(self) -> Dict[str, Any]:
        """Return full model provenance and configuration manifest."""
        return {
            "candidate_id": self.spec.candidate_id,
            "family": self.spec.family,
            "model_requested": self.spec.weights_path,
            "model_resolved": self.model_resolved,
            "sha256": self.sha256,
            "imgsz": self.spec.imgsz,
            "conf": self.spec.conf,
            "iou": self.spec.iou,
            "precision": self.spec.precision,
            "device": self.spec.device,
            "raw_class_names": self.raw_class_names,
            "mapped_class_names": self.mapped_class_names,
            "supported_target_classes": self.supported_target_classes,
            "unsupported_target_classes": self.unsupported_target_classes,
            "dependency_versions": self.dependency_versions,
        }

    def predict_image(
        self,
        image_path: Path,
        image_id: str,
        split: str = "tune",
        scene_id: str = "unknown",
        allow_legacy_percent: bool = False,
    ) -> InferenceRecord:
        """Run inference on a single image, returning normalized xyxy boxes or a valid zero-box record."""
        if not image_path.exists() or not image_path.is_file():
            raise FileNotFoundError(f"Image not found: '{image_path}'")

        img = cv2.imread(str(image_path))
        if img is None:
            raise ValueError(f"Failed to decode image '{image_path}' with OpenCV.")
        height, width = img.shape[:2]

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
        inference_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        rss_mb = get_rss_memory_mb()

        detections: List[Dict[str, Any]] = []
        target_set = set(self.target_classes)
        res0 = results[0] if results else None
        boxes = getattr(res0, "boxes", None)
        if boxes is not None and len(boxes) > 0:
            xyxy_list = boxes.xyxy.cpu().tolist()
            conf_list = boxes.conf.cpu().tolist()
            cls_list = boxes.cls.cpu().int().tolist()

            for xyxy, raw_conf, raw_cls in zip(xyxy_list, conf_list, cls_list):
                cid = int(raw_cls)
                raw_lbl = self.raw_class_names.get(cid, f"class_{cid}")
                mapped_lbl = normalize_label_name(raw_lbl, self.aliases_to_target)
                conf_val = normalize_confidence(raw_conf, allow_legacy_percent=allow_legacy_percent)
                x1, y1, x2, y2 = [round(float(v), 2) for v in xyxy]
                det = DetectionBox(
                    label=mapped_lbl,
                    raw_label=raw_lbl,
                    raw_class_id=cid,
                    confidence=round(conf_val, 6),
                    bbox_xyxy=[x1, y1, x2, y2],
                    is_supported_target=(mapped_lbl in target_set),
                )
                detections.append(asdict(det))

        return InferenceRecord(
            image_id=image_id,
            split=split,
            scene_id=scene_id,
            image_path=str(image_path),
            width=int(width),
            height=int(height),
            candidate_id=self.spec.candidate_id,
            model_requested=self.spec.weights_path,
            model_resolved=self.model_resolved,
            sha256=self.sha256,
            inference_ms=inference_ms,
            rss_mb=rss_mb,
            num_detections=len(detections),
            detections=detections,
            status="ok",
            error=None,
        )
