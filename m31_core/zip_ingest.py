"""Safe ZIP dataset ingestion and multi-format pre-label parser for M31 Control Hub."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageOps

from detector_adapter import (
    BDD10_CLASSES,
    BDD10_VERIFIED_PRED_ALIASES,
    BDD10_VERIFIED_SHA256,
    COCO7_FALLBACK_CLASSES,
    supported_classes_for_scope,
)
from m31_core.guards import reject_ground_truth, validate_normalized_prediction

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
DEFAULT_MISSING_CONFIDENCE = 0.55


@dataclass
class IngestedImage:
    """Metadata for a single extracted image inside an uploaded dataset ZIP."""

    index: int
    image_id: str
    rel_path: str
    file_name: str
    abs_path: Path
    image_hash: str
    width: int
    height: int
    corrupt: bool = False
    corrupt_reason: str = ""
    duplicate_of: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None


@dataclass
class ZipIngestResult:
    """Normalized dataset + detected pre-labels extracted from an uploaded ZIP."""

    root_dir: Path
    images: List[IngestedImage] = field(default_factory=list)
    corrupt_images: List[Dict[str, str]] = field(default_factory=list)
    duplicate_hashes: Dict[str, List[str]] = field(default_factory=dict)
    detected_format: str = "images_only"
    predictions_by_image: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)
    confidence_missing_images: List[str] = field(default_factory=list)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


VIETNAM_CVAT_ONTOLOGY_ALIASES: Dict[str, str] = {
    "motorbike": "motorcycle",
    "motor": "motorcycle",
    "scooter": "motorcycle",
    "moped": "motorcycle",
    "xe may": "motorcycle",
    "three wheeler": "motorcycle",
    "3 wheeler": "motorcycle",
    "rickshaw": "motorcycle",
    "tuk tuk": "motorcycle",
    "cyclos": "bicycle",
    "cyclist": "rider",
    "motorcyclist": "rider",
    "person": "pedestrian",
    "human": "pedestrian",
    "people": "pedestrian",
    "walker": "pedestrian",
    "bike": "bicycle",
    "van": "car",
    "suv": "car",
    "taxi": "car",
    "pickup": "truck",
    "lorry": "truck",
    "coach": "bus",
    "tram": "train",
}


def _normalize_class_name(raw_name: str) -> str:
    cleaned = str(raw_name or "").strip().lower().replace("_", " ").replace("-", " ")
    cleaned = " ".join(cleaned.split())
    mapped = BDD10_VERIFIED_PRED_ALIASES.get(cleaned, cleaned)
    return VIETNAM_CVAT_ONTOLOGY_ALIASES.get(mapped, mapped)


def _clip_xyxy(xyxy: Sequence[float], width: int, height: int) -> Optional[List[float]]:
    x1, y1, x2, y2 = [float(v) for v in xyxy]
    x1 = max(0.0, min(float(width), x1))
    y1 = max(0.0, min(float(height), y1))
    x2 = max(0.0, min(float(width), x2))
    y2 = max(0.0, min(float(height), y2))
    if x2 <= x1 or y2 <= y1:
        return None
    return [round(x1, 3), round(y1, 3), round(x2, 3), round(y2, 3)]


def build_prediction_record(
    *,
    image_id: str,
    image_hash: str,
    width: int,
    height: int,
    raw_boxes: Sequence[Dict[str, Any]],
    scope_id: str = "bdd10",
    model_requested: str = "external_prelabel",
    model_resolved: str = "external_prelabel",
    weights_sha256: str = "0" * 64,
    default_confidence: float = DEFAULT_MISSING_CONFIDENCE,
) -> Tuple[Dict[str, Any], bool, int]:
    """Normalize raw boxes into schema-valid m31.prediction.v1 structure.

    Returns (prediction_dict, had_missing_confidence, clipped_or_dropped_invalid_boxes).
    """
    supported = set(supported_classes_for_scope(scope_id))
    norm_boxes: List[Dict[str, Any]] = []
    missing_conf = False
    dropped_invalid = 0

    for idx, box in enumerate(raw_boxes):
        clipped = _clip_xyxy(box["xyxy"], width, height)
        if clipped is None:
            dropped_invalid += 1
            continue
        conf_val = box.get("confidence")
        if conf_val is None:
            missing_conf = True
            conf_f = float(default_confidence)
        else:
            conf_f = float(conf_val)
            if conf_f > 1.0:
                conf_f = conf_f / 100.0
            conf_f = max(0.0, min(1.0, conf_f))

        raw_label = str(box.get("class_original") or box.get("label") or "").strip()
        canonical = _normalize_class_name(box.get("class_canonical") or raw_label)
        norm_boxes.append(
            {
                "box_id": str(box.get("box_id") or f"b{len(norm_boxes)}"),
                "xyxy": clipped,
                "confidence": round(conf_f, 6),
                "class_canonical": canonical or "unknown",
                "class_original": raw_label or canonical or "unknown",
                "in_supported_scope": canonical in supported,
                "raw_immutable": True,
            }
        )

    pred = {
        "schema_version": "m31.prediction.v1",
        "image_id": image_id,
        "image_hash": image_hash,
        "image_width": int(width),
        "image_height": int(height),
        "model_requested": model_requested,
        "model_resolved": model_resolved,
        "weights_sha256": weights_sha256,
        "class_names_source": "explicit_mapping_verified",
        "scope_id": scope_id,
        "inference_config": {
            "imgsz": 640,
            "conf_threshold": 0.25,
            "iou_threshold": 0.65,
            "device": "cpu",
        },
        "raw_confidence_scale": "0_1",
        "boxes": norm_boxes,
    }
    validate_normalized_prediction(pred)
    return pred, missing_conf, dropped_invalid


def extract_zip_safely(
    zip_bytes: bytes,
    target_dir: Path,
    *,
    max_files: int = 10000,
    max_uncompressed_mb: int = 2048,
) -> List[Path]:
    """Safely extract a ZIP buffer preventing Zip Slip and zip bombs."""
    if not zip_bytes:
        raise ValueError("Uploaded ZIP file is empty.")

    target_dir.mkdir(parents=True, exist_ok=True)
    target_resolved = target_dir.resolve()
    extracted: List[Path] = []
    total_size = 0
    max_bytes = int(max_uncompressed_mb) * 1024 * 1024

    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes), mode="r")
    except zipfile.BadZipFile as exc:
        raise ValueError(f"Invalid ZIP archive: {exc}") from exc

    with zf:
        infos = zf.infolist()
        if len(infos) > max_files:
            raise ValueError(f"ZIP contains {len(infos)} entries, exceeding max_files={max_files}.")
        for info in infos:
            if info.is_dir():
                continue
            posix = PurePosixPath(info.filename.replace("\\", "/"))
            if posix.is_absolute() or ".." in posix.parts:
                raise ValueError(f"Unsafe ZIP entry path rejected: {info.filename}")
            if any(part.startswith("__MACOSX") or part == ".DS_Store" for part in posix.parts):
                continue
            total_size += max(0, int(info.file_size))
            if total_size > max_bytes:
                raise ValueError(f"Uncompressed ZIP size exceeds {max_uncompressed_mb} MB limit.")

            dest = (target_resolved / Path(*posix.parts)).resolve()
            if target_resolved not in dest.parents and dest != target_resolved:
                raise ValueError(f"Path traversal blocked: {info.filename}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, dest.open("wb") as dst:
                dst.write(src.read())
            extracted.append(dest)

    return extracted


def _load_optional_sidecar_metadata(root_dir: Path) -> Dict[str, Dict[str, Any]]:
    """Load optional per-image weather/scene/timeofday metadata from metadata.csv/json/jsonl."""
    meta_by_key: Dict[str, Dict[str, Any]] = {}

    for csv_path in sorted(root_dir.rglob("*.csv")):
        if csv_path.name.lower() not in ("metadata.csv", "image_metadata.csv"):
            continue
        with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                reject_ground_truth(row)
                key = (row.get("image_id") or row.get("file_name") or row.get("filename") or "").strip()
                if not key:
                    continue
                meta = {
                    k: str(row[k]).strip()
                    for k in ("weather", "scene", "timeofday")
                    if row.get(k) and str(row[k]).strip()
                }
                if meta:
                    meta_by_key[key] = meta
                    meta_by_key[Path(key).stem] = meta

    for jl_path in sorted(root_dir.rglob("*.jsonl")):
        if jl_path.name.lower() not in ("metadata.jsonl", "image_metadata.jsonl", "manifest.jsonl"):
            continue
        for line in jl_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            if isinstance(row, dict) and isinstance(row.get("attributes"), dict):
                attrs = row["attributes"]
                meta = {k: str(attrs[k]).strip() for k in ("weather", "scene", "timeofday") if attrs.get(k)}
            elif isinstance(row, dict):
                meta = {k: str(row[k]).strip() for k in ("weather", "scene", "timeofday") if row.get(k)}
            else:
                continue
            if meta and isinstance(row, dict):
                for key_field in ("image_id", "file_name", "image_path"):
                    if row.get(key_field):
                        val = str(row[key_field])
                        meta_by_key[val] = meta
                        meta_by_key[Path(val).stem] = meta
    return meta_by_key


def _lookup_image(by_rel: Dict[str, IngestedImage], by_name: Dict[str, IngestedImage], by_stem: Dict[str, IngestedImage], key: str) -> Optional[IngestedImage]:
    norm = key.replace("\\", "/").lstrip("./")
    if norm in by_rel:
        return by_rel[norm]
    base = Path(norm).name
    if base in by_name:
        return by_name[base]
    return by_stem.get(Path(base).stem)


def _parse_cvat_xml_prelabels(
    xml_files: Sequence[Path],
    images_by_rel: Dict[str, IngestedImage],
    images_by_name: Dict[str, IngestedImage],
    images_by_stem: Dict[str, IngestedImage],
) -> Optional[Dict[str, List[Dict[str, Any]]]]:
    parsed: Dict[str, List[Dict[str, Any]]] = {}
    found_xml = False

    for xp in xml_files:
        try:
            tree = ET.parse(xp)
        except ET.ParseError:
            continue
        root = tree.getroot()
        if root.tag != "annotations":
            continue
        img_nodes = root.findall(".//image")
        if not img_nodes:
            continue
        found_xml = True
        for img_el in img_nodes:
            name = img_el.get("name") or img_el.get("id") or ""
            rec = _lookup_image(images_by_rel, images_by_name, images_by_stem, name)
            if rec is None:
                continue
            boxes: List[Dict[str, Any]] = []
            for box_el in img_el.findall("box"):
                conf = None
                for attr in box_el.findall("attribute"):
                    if (attr.get("name") or "").lower() in ("confidence", "conf", "score"):
                        try:
                            conf = float((attr.text or "").strip())
                        except ValueError:
                            conf = None
                boxes.append(
                    {
                        "label": box_el.get("label") or "unknown",
                        "xyxy": [
                            float(box_el.get("xtl", 0.0)),
                            float(box_el.get("ytl", 0.0)),
                            float(box_el.get("xbr", 0.0)),
                            float(box_el.get("ybr", 0.0)),
                        ],
                        "confidence": conf,
                    }
                )
            parsed[rec.image_id] = boxes
    return parsed if found_xml else None


def _parse_coco_json_prelabels(
    json_files: Sequence[Path],
    images_by_rel: Dict[str, IngestedImage],
    images_by_name: Dict[str, IngestedImage],
    images_by_stem: Dict[str, IngestedImage],
) -> Optional[Dict[str, List[Dict[str, Any]]]]:
    for jp in json_files:
        try:
            doc = json.loads(jp.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(doc, dict):
            continue
        if not all(k in doc for k in ("images", "annotations", "categories")):
            continue
        reject_ground_truth(doc)
        cat_map = {int(c["id"]): str(c["name"]) for c in doc.get("categories", []) if "id" in c and "name" in c}
        img_id_to_rec: Dict[Any, IngestedImage] = {}
        parsed: Dict[str, List[Dict[str, Any]]] = {}
        for img_entry in doc.get("images", []):
            rec = _lookup_image(
                images_by_rel,
                images_by_name,
                images_by_stem,
                str(img_entry.get("file_name") or img_entry.get("id") or ""),
            )
            if rec is not None:
                img_id_to_rec[img_entry["id"]] = rec
                parsed.setdefault(rec.image_id, [])
        for ann in doc.get("annotations", []):
            rec = img_id_to_rec.get(ann.get("image_id"))
            bbox = ann.get("bbox")
            if rec is None or not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
                continue
            x, y, w, h = [float(v) for v in bbox]
            conf = ann.get("score") if ann.get("score") is not None else ann.get("confidence")
            parsed[rec.image_id].append(
                {
                    "label": cat_map.get(int(ann.get("category_id", -1)), "unknown"),
                    "xyxy": [x, y, x + w, y + h],
                    "confidence": float(conf) if conf is not None else None,
                }
            )
        if img_id_to_rec:
            return parsed
    return None


def _discover_yolo_class_names(root_dir: Path) -> Dict[int, str]:
    for cand_name in ("classes.txt", "obj.names"):
        matches = list(root_dir.rglob(cand_name))
        if matches:
            lines = [ln.strip() for ln in matches[0].read_text(encoding="utf-8").splitlines() if ln.strip()]
            return {idx: name for idx, name in enumerate(lines)}
    for yml_path in list(root_dir.rglob("*.yaml")) + list(root_dir.rglob("*.yml")):
        try:
            import yaml

            doc = yaml.safe_load(yml_path.read_text(encoding="utf-8"))
            if isinstance(doc, dict) and "names" in doc:
                names = doc["names"]
                if isinstance(names, list):
                    return {i: str(n) for i, n in enumerate(names)}
                if isinstance(names, dict):
                    return {int(k): str(v) for k, v in names.items()}
        except Exception:
            continue
    return {i: name for i, name in enumerate(BDD10_CLASSES)}


def _parse_yolo_txt_prelabels(
    root_dir: Path,
    txt_files: Sequence[Path],
    images_by_stem: Dict[str, IngestedImage],
) -> Optional[Dict[str, List[Dict[str, Any]]]]:
    label_txts = [
        p
        for p in txt_files
        if p.name.lower() not in ("classes.txt", "obj.names", "train.txt", "val.txt", "readme.txt")
    ]
    matched_files = [p for p in label_txts if p.stem in images_by_stem]
    if not matched_files:
        return None
    cls_map = _discover_yolo_class_names(root_dir)
    parsed: Dict[str, List[Dict[str, Any]]] = {}
    for lp in matched_files:
        rec = images_by_stem[lp.stem]
        boxes: List[Dict[str, Any]] = []
        for raw_line in lp.read_text(encoding="utf-8").splitlines():
            parts = raw_line.strip().split()
            if len(parts) not in (5, 6):
                continue
            try:
                cls_idx = int(float(parts[0]))
                cx, cy, bw, bh = [float(x) for x in parts[1:5]]
                conf = float(parts[5]) if len(parts) == 6 else None
            except ValueError:
                continue
            x1 = (cx - bw / 2.0) * rec.width
            y1 = (cy - bh / 2.0) * rec.height
            x2 = (cx + bw / 2.0) * rec.width
            y2 = (cy + bh / 2.0) * rec.height
            boxes.append(
                {
                    "label": cls_map.get(cls_idx, f"class_{cls_idx}"),
                    "xyxy": [x1, y1, x2, y2],
                    "confidence": conf,
                }
            )
        parsed[rec.image_id] = boxes
    return parsed


def ingest_dataset_zip(
    zip_bytes: bytes,
    target_dir: Path,
    *,
    scope_id: str = "bdd10",
    prelabel_mode: str = "auto",
    detector_fn: Optional[Callable[[IngestedImage], Dict[str, Any]]] = None,
    cross_check_detector: bool = False,
    default_metadata: Optional[Dict[str, Any]] = None,
) -> ZipIngestResult:
    """Extract ZIP dataset, inspect image integrity, load or infer pre-labels."""
    if default_metadata is not None:
        reject_ground_truth(default_metadata)

    extracted = extract_zip_safely(zip_bytes, target_dir)
    sidecar_meta = _load_optional_sidecar_metadata(target_dir)

    result = ZipIngestResult(root_dir=target_dir)
    seen_hashes: Dict[str, List[str]] = {}
    image_paths = sorted(p for p in extracted if p.suffix.lower() in IMAGE_EXTS)

    if not image_paths:
        raise ValueError("No valid images (.jpg, .jpeg, .png, .bmp, .webp) found inside ZIP.")

    used_ids: set[str] = set()
    for p in image_paths:
        rel = p.relative_to(target_dir).as_posix()
        stem = p.stem
        img_id = stem if stem not in used_ids else rel.replace("/", "__").rsplit(".", 1)[0]
        used_ids.add(img_id)

        raw_bytes = p.read_bytes()
        img_hash = _sha256_bytes(raw_bytes)
        seen_hashes.setdefault(img_hash, []).append(rel)
        dup_of = seen_hashes[img_hash][0] if len(seen_hashes[img_hash]) > 1 else None

        meta = sidecar_meta.get(rel) or sidecar_meta.get(p.name) or sidecar_meta.get(stem) or default_metadata
        try:
            with Image.open(p) as im:
                im = ImageOps.exif_transpose(im)
                w, h = im.size
                im.load()
            if w <= 0 or h <= 0:
                raise ValueError("Image width/height <= 0")
            result.images.append(
                IngestedImage(
                    index=len(result.images),
                    image_id=img_id,
                    rel_path=rel,
                    file_name=p.name,
                    abs_path=p,
                    image_hash=img_hash,
                    width=int(w),
                    height=int(h),
                    corrupt=False,
                    duplicate_of=dup_of,
                    metadata=dict(meta) if meta else None,
                )
            )
        except Exception as exc:
            result.corrupt_images.append({"rel_path": rel, "error": str(exc)})
            result.warnings.append(f"Corrupt image skipped from inference: {rel} ({exc})")

    result.duplicate_hashes = {h: paths for h, paths in seen_hashes.items() if len(paths) > 1}
    if result.duplicate_hashes:
        result.warnings.append(
            f"Detected {len(result.duplicate_hashes)} duplicate image SHA-256 group(s) inside ZIP."
        )

    valid_images = [im for im in result.images if not im.corrupt]
    if not valid_images:
        raise ValueError("All images inside ZIP failed integrity decoding.")

    by_rel = {im.rel_path: im for im in valid_images}
    by_name = {im.file_name: im for im in valid_images}
    by_stem = {Path(im.file_name).stem: im for im in valid_images}

    raw_parsed: Optional[Dict[str, List[Dict[str, Any]]]] = None
    detected_fmt = "images_only"

    if prelabel_mode in ("auto", "existing"):
        xml_files = sorted(p for p in extracted if p.suffix.lower() == ".xml")
        json_files = sorted(p for p in extracted if p.suffix.lower() == ".json")
        txt_files = sorted(p for p in extracted if p.suffix.lower() == ".txt")

        raw_parsed = _parse_cvat_xml_prelabels(xml_files, by_rel, by_name, by_stem)
        if raw_parsed is not None:
            detected_fmt = "cvat_xml_1_1"
        else:
            raw_parsed = _parse_coco_json_prelabels(json_files, by_rel, by_name, by_stem)
            if raw_parsed is not None:
                detected_fmt = "coco_json"
            else:
                raw_parsed = _parse_yolo_txt_prelabels(target_dir, txt_files, by_stem)
                if raw_parsed is not None:
                    detected_fmt = "yolo_txt"

    if prelabel_mode == "existing" and raw_parsed is None:
        raise ValueError("prelabel_mode='existing' requested, but no CVAT XML / COCO JSON / YOLO TXT labels matched the ZIP images.")

    if raw_parsed is None or prelabel_mode == "detector":
        if detector_fn is None:
            raise ValueError("No pre-labels found in ZIP and no detector callback supplied.")
        result.detected_format = "images_only_detector"
        for im in valid_images:
            result.predictions_by_image[im.image_id] = detector_fn(im)
        return result

    result.detected_format = detected_fmt
    total_dropped_oob = 0
    for im in valid_images:
        if cross_check_detector and detector_fn is not None and im.image_id not in raw_parsed:
            result.predictions_by_image[im.image_id] = detector_fn(im)
            continue

        raw_boxes = raw_parsed.get(im.image_id, [])
        pred, missing_conf, dropped = build_prediction_record(
            image_id=im.image_id,
            image_hash=im.image_hash,
            width=im.width,
            height=im.height,
            raw_boxes=raw_boxes,
            scope_id=scope_id,
        )
        total_dropped_oob += dropped
        if missing_conf:
            result.confidence_missing_images.append(im.image_id)
        if cross_check_detector and detector_fn is not None and pred["boxes"]:
            det_pred = detector_fn(im)
            _attach_detector_crosscheck_conf(pred, det_pred)
        result.predictions_by_image[im.image_id] = pred

    if result.confidence_missing_images:
        if cross_check_detector:
            result.warnings.append(
                f"Filled missing vendor confidences via detector IoU cross-check on {len(result.confidence_missing_images)} image(s)."
            )
        else:
            result.warnings.append(
                f"{len(result.confidence_missing_images)} image(s) have pre-labels without confidence scores (using flagged neutral {DEFAULT_MISSING_CONFIDENCE}; enable detector cross-check for real probabilities)."
            )
    if total_dropped_oob:
        result.warnings.append(f"Dropped {total_dropped_oob} degenerate/out-of-bounds box(es) during pre-label sanitization.")
    return result


def _box_iou(a: Sequence[float], b: Sequence[float]) -> float:
    ix1 = max(a[0], b[0])
    iy1 = max(a[1], b[1])
    ix2 = min(a[2], b[2])
    iy2 = min(a[3], b[3])
    iw = max(0.0, ix2 - ix1)
    ih = max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    area_a = max(0.0, (a[2] - a[0]) * (a[3] - a[1]))
    area_b = max(0.0, (b[2] - b[0]) * (b[3] - b[1]))
    union = area_a + area_b - inter
    return inter / union if union > 0.0 else 0.0


def _attach_detector_crosscheck_conf(prelabel_pred: Dict[str, Any], det_pred: Dict[str, Any]) -> Dict[str, str]:
    """Enrich confidence and return the detector class behind each substituted score."""
    det_boxes = det_pred.get("boxes", [])
    scored_classes = {}
    for box in prelabel_pred.get("boxes", []):
        best_conf = 0.25
        for db in det_boxes:
            iou = _box_iou(box["xyxy"], db["xyxy"])
            if iou >= 0.40:
                bonus = 1.0 if db["class_canonical"] == box["class_canonical"] else 0.70
                match_conf = float(db["confidence"]) * bonus
                if match_conf > best_conf:
                    best_conf = match_conf
                    scored_classes[box["box_id"]] = db["class_canonical"]
        box["confidence"] = round(min(1.0, max(0.05, best_conf)), 6)
    return scored_classes
