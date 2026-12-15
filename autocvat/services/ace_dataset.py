"""Standalone review flow, independent of CVAT until the user confirms:

upload images (+ annotation) -> validate & map -> preview -> per-image processing (score the uploaded annotation
when it carries valid detector features, or create a pre-label with the profile detector) -> route
Full/Hybrid/Manual -> draft edited by the user -> confirm -> CVAT (autocvat.services.cvat_apply).

Storage: runs/ace_datasets/<dataset_id>/ (survives page refresh). The original annotation is written once and
never modified; drafts and results live next to it. No GT is read; nothing is fitted; nothing is sent to CVAT here.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import threading
import time
import uuid
import xml.etree.ElementTree as ET
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple
from zipfile import ZipFile

from autocvat.services import ace_pipeline as PIPE
from autocvat.services import ace_review as AR
from autocvat.services import live_prelabel as LP
from autocvat.services.annotation_draft import pending as pending_repairs
from autocvat.services.detector_execution import report_device, request_device
from autocvat.services.scoring_diagnostics import exception_diagnostics, safe_text
from autocvat.services.studio_storage import data_folder
from m31_core.ace import ops_route as OR
from m31_core.guards import GroundTruthForbiddenError, reject_ground_truth
from m31_core.zip_ingest import _normalize_class_name, extract_zip_safely

STORE = Path("runs") / "ace_datasets"
TRASH = Path("runs") / "ace_dataset_trash"
DEMO_WORK = Path("runs") / "ace_demo_work"
SAMPLE_DIR = Path("web_client/ace_app/samples")
# Sample times come from the packaged annotations, recorded in Vietnam time.
SAMPLES = {
    "bdd10": ("autocvat-bdd10-demo.zip", "AutoCVAT BDD10 · 20 ảnh", 20, "2026-12-11T16:09:08+07:00"),
    "a": ("A_Ban_ngay_10_anh.zip", "A · Ban ngày", 10, "2026-12-12T19:19:26+07:00"),
    "b": ("B_Chang_vang_10_anh.zip", "B · Chạng vạng", 10, "2026-12-12T19:19:26+07:00"),
    "c": ("C_Ban_dem_10_anh.zip", "C · Ban đêm", 10, "2026-12-12T19:19:26+07:00"),
}
demo_actor = ContextVar("ace_demo_actor", default="local")
INTAKE_STORE = Path("runs") / "ace_dataset_intake"
intake_owner = ContextVar("ace_dataset_intake_owner", default=None)
SCHEMA = "m31.ace.dataset.v1"
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
ANN_EXTS = {".json", ".xml", ".txt", ".jsonl"}
SOURCES = ("annotation", "detector")
MAX_UPLOAD_BYTES = 1024 * 1024 * 1024
MAX_DATASET_IMAGES = 30
_LOCKS: Dict[str, Any] = {}
_DEMO_INPUT_CACHE = TemporaryDirectory(prefix="autocvat-demo-inputs-")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _err(status: int, code: str, msg: str) -> AR.ReviewError:
    return AR.ReviewError(status, code, msg)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    tmp.replace(path)


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _check_dataset_id(dataset_id):
    if not re.fullmatch(r"ds_[0-9]{8}-[0-9]{6}_[0-9a-f]{6}", str(dataset_id or "")):
        raise _err(400, "DS_BAD_ID", "dataset_id không hợp lệ")


def ds_dir(root: Path, dataset_id: str) -> Path:
    if is_demo(dataset_id):
        actor = _sha(demo_actor.get().encode())[:32]
        return data_folder(root, DEMO_WORK) / actor / dataset_id
    _check_dataset_id(dataset_id)
    directory = data_folder(root, STORE) / dataset_id
    if (directory / "dataset.json").is_file():
        return directory
    pending = data_folder(root, INTAKE_STORE) / dataset_id
    actor = intake_owner.get()
    if actor and (pending / "dataset.json").is_file() and _read(pending / "dataset.json").get("owner") == actor:
        return pending
    raise _err(404, "DS_NOT_FOUND", "Không có dataset này (có thể đã bị xóa khỏi máy chạy backend)")


def finish_intake(root: Path, dataset_id: str, owner: str):
    _check_dataset_id(dataset_id)
    with _lock(dataset_id):
        pending = data_folder(root, INTAKE_STORE) / dataset_id
        target = data_folder(root, STORE) / dataset_id
        if (target / "dataset.json").is_file() and _read(target / "dataset.json").get("owner") == owner:
            return
        if not (pending / "dataset.json").is_file() or _read(pending / "dataset.json").get("owner") != owner:
            raise _err(404, "DS_NOT_FOUND", "Không tìm thấy bộ dữ liệu đang nạp.")
        members = _intake_members(root, pending, owner)
        target.parent.mkdir(parents=True, exist_ok=True)
        moved = []
        try:
            for member in members:
                destination = target.parent / member.name
                member.rename(destination)
                moved.append((destination, member))
        except OSError:
            for destination, member in reversed(moved):
                destination.rename(member)
            raise


def cancel_intake(root: Path, dataset_id: str, owner: str):
    _check_dataset_id(dataset_id)
    with _lock(dataset_id):
        pending = data_folder(root, INTAKE_STORE) / dataset_id
        if not (pending / "dataset.json").is_file() or _read(pending / "dataset.json").get("owner") != owner:
            raise _err(404, "DS_NOT_FOUND", "Không tìm thấy bộ dữ liệu đang nạp.")
        members = _intake_members(root, pending, owner)
        with TemporaryDirectory(prefix=".cancelled-", dir=pending.parent) as temp:
            moved = []
            try:
                for member in members:
                    destination = Path(temp) / member.name
                    member.rename(destination)
                    moved.append((destination, member))
            except OSError:
                for destination, member in reversed(moved):
                    destination.rename(member)
                raise


def _intake_members(root, primary, owner):
    members = []
    for dataset_id in _read(primary / "dataset.json").get("intake_parts", []):
        _check_dataset_id(dataset_id)
        part = data_folder(root, INTAKE_STORE) / dataset_id
        if not (part / "dataset.json").is_file() or _read(part / "dataset.json").get("owner") != owner:
            raise _err(409, "DS_INTAKE_INCOMPLETE", "Không tìm thấy đầy đủ các phần của bộ dữ liệu đang nạp.")
        members.append(part)
    return [*members, primary]


def _lock(dataset_id: str):
    # Bulk approvals call save_draft inside the same dataset transaction.
    return _LOCKS.setdefault(dataset_id, threading.RLock())


def is_demo(dataset_id: str) -> bool:
    return isinstance(dataset_id, str) and dataset_id.startswith("demo_") and dataset_id[5:] in SAMPLES


def _input_dir(root: Path, dataset_id: str, work: Path) -> Path:
    if not is_demo(dataset_id):
        return work
    source, name, _, created = SAMPLES[dataset_id[5:]]
    base = Path(_DEMO_INPUT_CACHE.name) / _sha(str(root.resolve()).encode())[:20]
    directory = base / dataset_id
    if (directory / "dataset.json").is_file():
        return directory
    with _lock("sample:" + dataset_id):
        if (directory / "dataset.json").is_file():
            return directory
        base.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".sample-", dir=base) as tmp:
            stage = Path(tmp) / "inputs"
            with ZipFile(root / SAMPLE_DIR / source) as archive:
                files = [(item.filename, archive.read(item)) for item in archive.infolist() if not item.is_dir()
                         and Path(item.filename).suffix.lower() in IMAGE_EXTS | {".xml", ".zip"}]
            dataset, _ = create_dataset(root, "bdd10_round5", files, name, strict_input=True, staging=stage)
            dataset.update(dataset_id=dataset_id, created_at=created, demo_source=dataset_id[5:])
            _write(stage / "dataset.json", dataset)
            try:
                stage.rename(directory)
            except OSError:
                if not (directory / "dataset.json").is_file():
                    raise
    return directory


def _image_path(root: Path, dataset_id: str, image: dict, work: Path) -> Path:
    return _input_dir(root, dataset_id, work) / "images" / image["stored"]


def _safe_name(name: str) -> str:
    parts = [p for p in PurePosixPath(str(name).replace("\\", "/")).parts if p not in ("", ".", "..", "/")]
    if not parts:
        raise _err(400, "DS_BAD_FILENAME", f"Tên file không hợp lệ: {name!r}")
    return "/".join(re.sub(r"[\x00-\x1f]", "_", p) for p in parts)


# ---------------------------------------------------------------- annotation parsers (raw, nothing defaulted)
def _num(v) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _parse_coco(doc: Mapping[str, Any]) -> Tuple[Dict[str, List[dict]], List[str]]:
    cats = {c.get("id"): str(c.get("name")) for c in doc.get("categories") or []}
    imgs = {im.get("id"): str(im.get("file_name") or "") for im in doc.get("images") or []}
    out: Dict[str, List[dict]] = {name: [] for name in imgs.values() if name}
    issues = []
    for a in doc.get("annotations") or []:
        name = imgs.get(a.get("image_id"))
        if not name:
            issues.append(f"annotation id {a.get('id')} trỏ tới image_id {a.get('image_id')} không có trong mục images")
            continue
        bb = a.get("bbox") or []
        x, y, w, h = (list(map(_num, bb)) + [None] * 4)[:4]
        xyxy = None if None in (x, y, w, h) else [x, y, x + w, y + h]
        out[name].append({"label": cats.get(a.get("category_id"), f"category_{a.get('category_id')}"), "xyxy": xyxy,
                          "confidence": _num(a.get("score")) if a.get("score") is not None else None})
    return out, issues


def _parse_cvat_xml(text: str) -> Tuple[Dict[str, List[dict]], List[str], List[str]]:
    root = ET.fromstring(text)
    if root.tag != "annotations":
        raise ValueError("XML không phải CVAT for images (thẻ gốc phải là <annotations>)")
    out: Dict[str, List[dict]] = {}
    issues = []
    for im in root.iter("image"):
        name = im.get("name") or ""
        boxes = []
        for b in im.findall("box"):
            conf = None
            for attr in b.findall("attribute"):
                if (attr.get("name") or "").lower() in ("confidence", "conf", "score"):
                    conf = _num((attr.text or "").strip())
            xyxy = [_num(b.get(k)) for k in ("xtl", "ytl", "xbr", "ybr")]
            rotation = _num(b.get("rotation", "0"))
            if rotation is None:
                raise ValueError("Rotation box không hợp lệ")
            boxes.append({"label": b.get("label") or "", "xyxy": None if None in xyxy else xyxy,
                          "confidence": conf, "rotation": rotation})
        n_other = sum(1 for c in im if c.tag in ("polygon", "polyline", "points", "mask", "ellipse", "cuboid"))
        if n_other:
            issues.append(f"{name}: bỏ qua {n_other} shape không phải box")
        out[name] = boxes
    names = [name.text for name in root.findall(".//labels/label/name") if name.text]
    return out, issues, names


def _yolo_classes(files: Mapping[str, bytes]) -> Optional[List[str]]:
    for key, data in files.items():
        base = key.rsplit("/", 1)[-1].lower()
        if base in ("classes.txt", "obj.names"):
            return [ln.strip() for ln in data.decode("utf-8", "replace").splitlines() if ln.strip()]
    return None


def _parse_yolo(txts: Mapping[str, bytes], images: Mapping[str, dict], classes: Optional[List[str]]) -> Tuple[Dict[str, List[dict]], List[str]]:
    by_stem = {Path(v["file_name"]).stem: k for k, v in images.items()}
    out: Dict[str, List[dict]] = {}
    issues = []
    if classes is None:
        issues.append("Thiếu classes.txt/obj.names: không biết tên lớp YOLO, các box được giữ nhưng lớp ghi là class_<id> (không hợp lệ cho model)")
    for key, data in txts.items():
        stem = Path(key).stem
        if stem not in by_stem:
            continue
        im = images[by_stem[stem]]
        boxes = []
        for ln_no, ln in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
            parts = ln.split()
            if not parts:
                continue
            if len(parts) not in (5, 6):
                issues.append(f"{key}:{ln_no} có {len(parts)} cột (cần 5 hoặc 6)")
                continue
            vals = [_num(p) for p in parts]
            if None in vals[:5]:
                issues.append(f"{key}:{ln_no} không phải số")
                continue
            idx = int(vals[0])
            cx, cy, bw, bh = vals[1:5]
            W, H = im["width"], im["height"]
            name = classes[idx] if classes and 0 <= idx < len(classes) else f"class_{idx}"
            boxes.append({"label": name, "xyxy": [(cx - bw / 2) * W, (cy - bh / 2) * H, (cx + bw / 2) * W, (cy + bh / 2) * H],
                          "confidence": vals[5] if len(vals) == 6 else None})
        out[im["file_name"]] = boxes
    return out, issues


def _parse_m31_records(text: str) -> Tuple[Dict[str, dict], List[str]]:
    out, issues = {}, []
    for k, ln in enumerate(text.splitlines(), 1):
        if not ln.strip():
            continue
        try:
            rec = json.loads(ln)
        except json.JSONDecodeError as exc:
            issues.append(f"dòng {k}: JSON lỗi ({exc.msg})")
            continue
        if rec.get("schema_version") != "m31.pal.prediction.v1":
            issues.append(f"dòng {k}: schema {rec.get('schema_version')!r} không phải m31.pal.prediction.v1")
            continue
        out[str(rec.get("image_id"))] = rec
    return out, issues


# ---------------------------------------------------------------- create
def _split_annotation_files(flat, ann_files, fmt, images, subset):
    names = {row["file_name"]: iid for iid, row in images.items()}
    stems = {Path(name).stem: iid for name, iid in names.items()}

    def belongs(value):
        name = str(value or "").replace("\\", "/").rsplit("/", 1)[-1]
        return (names.get(name) or stems.get(Path(name).stem)) in subset

    output = []
    for key, content in flat.items():
        if Path(key).name.lower() in ("classes.txt", "obj.names") or key.lower().endswith(".names"):
            output.append((key, content))
        elif key in ann_files:
            if fmt == "cvat_xml":
                doc = ET.fromstring(content.decode("utf-8", "replace"))
                for parent in doc.iter():
                    for child in parent.findall("image"):
                        if not belongs(child.get("name")):
                            parent.remove(child)
                if doc.find(".//image") is not None:
                    output.append((key, ET.tostring(doc, encoding="utf-8")))
            elif fmt == "coco_json":
                doc = json.loads(content.decode("utf-8", "replace"))
                doc["images"] = [row for row in doc["images"] if belongs(row.get("file_name"))]
                ids = {row.get("id") for row in doc["images"]}
                if ids:
                    doc["annotations"] = [row for row in doc["annotations"] if row.get("image_id") in ids]
                    output.append((key, json.dumps(doc, ensure_ascii=False).encode()))
            elif fmt == "m31_prediction_jsonl":
                records, _ = _parse_m31_records(content.decode("utf-8", "replace"))
                rows = [json.dumps(record, ensure_ascii=False) for key_, record in records.items()
                        if (stems.get(key_) or key_) in subset]
                if rows:
                    output.append((key, ("\n".join(rows) + "\n").encode()))
            elif fmt == "yolo_txt" and stems.get(Path(key).stem) in subset:
                output.append((key, content))
    return output


def create_dataset(root: Path, profile: str, files: Sequence[Tuple[str, bytes]], name: str = "", *,
                   strict_input=False, owner=None, demo_source=None, staging=None, retained_labels=None,
                   preferred_images=None, retained_images=None, pending_intake=False, split_upload=True) -> Dict[str, Any]:
    """files: (filename, bytes) — images, ZIPs, one annotation file (COCO json / CVAT XML / YOLO txt + classes.txt /
    m31 prediction jsonl). Annotation is optional (then the detector path is used)."""
    rt = AR.input_profile(root, profile)
    classes = list(rt.manifest.get("class_names") or [])
    retained_images = retained_images or {}
    if not files and not retained_images:
        raise _err(400, "DS_EMPTY", "Chưa chọn file nào")
    total = sum(len(b) for _, b in files)
    if total > MAX_UPLOAD_BYTES:
        raise _err(413, "DS_TOO_LARGE", "Tổng dung lượng upload quá lớn")
    ds_id = f"ds_{datetime.now().strftime('%Y%m%d-%H%M%S')}_{uuid.uuid4().hex[:6]}"
    d = staging if staging is not None else data_folder(root, INTAKE_STORE if pending_intake else STORE) / ds_id
    stage = d / "_upload"
    flat: Dict[str, bytes] = {}
    try:
        for fname, data in files:
            safe = _safe_name(fname)
            if safe.lower().endswith(".zip"):
                zd = stage / f"zip{len(flat)}"
                for p in extract_zip_safely(data, zd):
                    flat[p.relative_to(zd).as_posix()] = p.read_bytes()
            else:
                flat[safe] = data
    except ValueError as exc:
        shutil.rmtree(d, ignore_errors=True)
        raise _err(400, "DS_BAD_ZIP", str(exc)) from exc
    shutil.rmtree(stage, ignore_errors=True)

    from PIL import Image  # local: keep module import light
    import io
    report: Dict[str, Any] = {"errors": [], "warnings": [], "unmatched_annotation_entries": [], "images_without_annotation": [],
                              "duplicate_images": [], "bad_images": []}
    images: Dict[str, dict] = {}
    seen_sha: Dict[str, str] = {}
    by_base: Dict[str, str] = {}
    preferred_images = preferred_images or {}
    reserved_ids = set(preferred_images.values())
    image_paths = set(retained_images) | {k for k in flat if Path(k).suffix.lower() in IMAGE_EXTS}
    for key in sorted(image_paths):
        if key in retained_images and key not in flat:
            image = retained_images[key]
            base = image["file_name"]
            if base in by_base:
                report["errors"].append(f"Hai ảnh trùng tên {base}; đổi tên rồi tải lại để ghép nhãn chính xác.")
                continue
            by_base[base] = key
            images[image["image_id"]] = dict(image)
            continue
        data = flat[key]
        base = key.rsplit("/", 1)[-1]
        try:
            with Image.open(io.BytesIO(data)) as im:
                im.verify()
            with Image.open(io.BytesIO(data)) as im:
                w, h = im.size
                orient = (im.getexif() or {}).get(0x0112, 1)
        except Exception as exc:
            report["bad_images"].append({"file": key, "error": f"{type(exc).__name__}: {exc}"})
            continue
        if base in by_base:
            report["errors"].append(f"Hai ảnh trùng tên {base} ({by_base[base]} và {key}); đổi tên rồi upload lại để mapping không nhầm")
            continue
        sha = _sha(data)
        if sha in seen_sha:
            report["duplicate_images"].append({"file": key, "same_bytes_as": seen_sha[sha]})
        seen_sha.setdefault(sha, key)
        stem = Path(base).stem
        image_id = stem if re.fullmatch(r"[A-Za-z0-9._-]{1,120}", stem) else "img_" + sha[:16]
        if base in preferred_images:
            image_id = preferred_images[base]
        elif image_id in images or image_id in reserved_ids:
            image_id = "img_" + _sha(base.encode())[:24]
        if orient not in (1, None):
            report["warnings"].append(f"{base}: có EXIF orientation={orient}; toạ độ được hiểu theo pixel gốc (CVAT cũng dùng pixel gốc)")
        dest = d / "images" / (image_id + Path(base).suffix.lower())
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        by_base[base] = key
        images[image_id] = {"image_id": image_id, "file_name": base, "path_in_upload": key, "stored": dest.name,
                            "sha256": sha, "width": int(w), "height": int(h), "size": len(data)}
    if not images:
        shutil.rmtree(d, ignore_errors=True)
        raise _err(400, "DS_NO_IMAGES", "Không có ảnh hợp lệ (.jpg/.jpeg/.png/.bmp/.webp) trong upload"
                   + (f"; ảnh lỗi: {[b['file'] for b in report['bad_images']]}" if report["bad_images"] else ""))

    # ---- annotation
    ann_files = {k: v for k, v in flat.items() if Path(k).suffix.lower() in ANN_EXTS
                 and k.rsplit("/", 1)[-1].lower() not in ("classes.txt", "obj.names", "readme.txt")}
    fmt, raw_by_name, records, ann_meta = None, {}, {}, []
    xmls = {k: v for k, v in ann_files.items() if k.lower().endswith(".xml")}
    jsons = {k: v for k, v in ann_files.items() if k.lower().endswith(".json")}
    jsonls = {k: v for k, v in ann_files.items() if k.lower().endswith(".jsonl")}
    txts = {k: v for k, v in ann_files.items() if k.lower().endswith(".txt")}
    present = [f for f, group in (("cvat_xml", xmls), ("coco_json", jsons), ("m31_prediction_jsonl", jsonls), ("yolo_txt", txts)) if group]
    label_errors = []
    if len(present) > 1:
        label_errors.append(f"Có nhiều định dạng annotation cùng lúc {present}; chỉ upload một định dạng để tránh mapping nhầm")
        present = []
    issues: List[str] = []
    declared_sizes = {}
    input_classes = set()
    try:
        if present == ["cvat_xml"]:
            fmt = "cvat_xml"
            for k, v in xmls.items():
                part, iss, declared = _parse_cvat_xml(v.decode("utf-8", "replace"))
                for im in ET.fromstring(v.decode("utf8", "replace")).iter("image"):
                    declared_sizes[im.get("name")] = (im.get("width"), im.get("height"))
                raw_by_name.update(part); issues += iss
                input_classes.update(declared)
                ann_meta.append({"file": k, "sha256": _sha(v)})
        elif present == ["coco_json"]:
            fmt = "coco_json"
            for k, v in jsons.items():
                doc = json.loads(v.decode("utf-8", "replace"))
                if not isinstance(doc, dict) or not all(isinstance(doc.get(key), list) for key in ("annotations", "images")):
                    raise ValueError(f"{k} không phải COCO (cần images, annotations, categories)")
                reject_ground_truth({k2: v2 for k2, v2 in doc.items() if k2 not in ("images", "annotations", "categories")})
                input_classes.update(str(c["name"]) for c in doc.get("categories", []) if c.get("name"))
                declared_sizes.update({im.get("file_name"): (im.get("width"), im.get("height")) for im in doc["images"]})
                part, iss = _parse_coco(doc); raw_by_name.update(part); issues += iss
                ann_meta.append({"file": k, "sha256": _sha(v)})
        elif present == ["yolo_txt"]:
            fmt = "yolo_txt"
            declared = _yolo_classes(flat)
            part, iss = _parse_yolo(txts, images, declared); raw_by_name.update(part); issues += iss
            input_classes.update(declared or [])
            ann_meta = [{"file": k, "sha256": _sha(v)} for k, v in txts.items()]
            stems = {Path(v["file_name"]).stem for v in images.values()}
            report["unmatched_annotation_entries"] += [k for k in txts if Path(k).stem not in stems]
        elif present == ["m31_prediction_jsonl"]:
            fmt = "m31_prediction_jsonl"
            for k, v in jsonls.items():
                part, iss = _parse_m31_records(v.decode("utf-8", "replace")); records.update(part); issues += iss
                ann_meta.append({"file": k, "sha256": _sha(v)})
    except GroundTruthForbiddenError as exc:
        shutil.rmtree(d, ignore_errors=True)
        raise _err(400, "GROUND_TRUTH_FORBIDDEN", str(exc)) from exc
    except (ValueError, ET.ParseError, TypeError, AttributeError) as exc:
        label_errors.append(f"Không đọc được tệp nhãn: {exc}")
        fmt, raw_by_name, records = None, {}, {}
    report["warnings"] += issues

    by_file = {v["file_name"]: k for k, v in images.items()}
    by_stem_id = {Path(v["file_name"]).stem: k for k, v in images.items()}
    annotations: Dict[str, Any] = {}
    if fmt == "m31_prediction_jsonl":
        for rid, rec in records.items():
            iid = by_stem_id.get(rid) or (rid if rid in images else None)
            if iid is None:
                report["unmatched_annotation_entries"].append(rid)
                continue
            boxes = [{"box_id": b.get("box_id"), "label_raw": b.get("class_name"), "class_name": b.get("class_name"),
                      "xyxy": b.get("xyxy"), "confidence": b.get("conf"), "pre_nms_count": b.get("pre_nms_count")} for b in rec.get("boxes") or []]
            annotations[iid] = {"boxes": boxes, "record": rec}
    elif fmt:
        for name_, raw in raw_by_name.items():
            base = str(name_).replace("\\", "/").rsplit("/", 1)[-1]
            iid = by_file.get(base) or by_stem_id.get(Path(base).stem)
            if iid is None:
                report["unmatched_annotation_entries"].append(name_)
                continue
            annotations[iid] = {"boxes": [{"box_id": f"{iid}:ann:{k:04d}", "label_raw": b["label"], "xyxy": b["xyxy"],
                                           "confidence": b["confidence"], "pre_nms_count": None,
                                           "rotation": b.get("rotation", 0)} for k, b in enumerate(raw)]}
            size = declared_sizes.get(name_)
            if size and any(v is not None and _num(v) != images[iid][k] for v,k in zip(size, ("width","height"))):
                annotations[iid]["size_mismatch"] = True
    if retained_labels is not None:
        fmt, ann_meta, old_labels_by_name = retained_labels
        annotations.update({by_file[key]: value for key, value in old_labels_by_name.items() if key in by_file})
    n_boxes = n_invalid = n_unknown = n_no_conf = 0
    for iid, ann in annotations.items():
        W, H = images[iid]["width"], images[iid]["height"]
        for b in ann["boxes"]:
            b["issues"] = []
            if b.get("rotation", 0):
                b["issues"].append("unsupported_rotation")
            canon = _normalize_class_name(b.get("label_raw") or "")
            if b.get("label_raw"):
                input_classes.add(b["label_raw"])
            b["class_name"] = canon if canon in classes else None
            if b["class_name"] is None:
                b["issues"].append("unsupported_class"); n_unknown += 1
            xy = b.get("xyxy")
            if not (isinstance(xy, list) and len(xy) == 4 and all(isinstance(v, (int, float)) and math.isfinite(v) for v in xy)
                    and xy[0] < xy[2] and xy[1] < xy[3] and xy[0] >= -1 and xy[1] >= -1 and xy[2] <= W + 1 and xy[3] <= H + 1):
                b["issues"].append("invalid_geometry"); n_invalid += 1
            if b.get("confidence") is None:
                n_no_conf += 1
            n_boxes += 1
    report["images_without_annotation"] = sorted(set(images) - set(annotations)) if fmt else []
    if ann_files and not annotations and not label_errors:
        label_errors.append("Nhãn đã tải lên không khớp với ảnh trong bộ dữ liệu.")
    image_errors = report["errors"] + [f'Ảnh không đọc được: {row["file"]}' for row in report["bad_images"]]
    report["errors"].extend(label_errors)
    report["label_errors"] = label_errors
    report.update(format=fmt, n_images=len(images), n_annotated=len(annotations),
                  n_empty_annotation=sum(1 for a in annotations.values() if not a["boxes"]),
                  n_boxes=n_boxes, n_invalid_geometry=n_invalid, n_unsupported_class=n_unknown, n_missing_confidence=n_no_conf,
                  model_classes=classes)
    if strict_input and (image_errors or label_errors):
        shutil.rmtree(d, ignore_errors=True)
        raise _err(400, "DS_INVALID_INPUT" if image_errors else "DS_INVALID_LABEL", " · ".join(image_errors + label_errors))
    if staging is None and split_upload and len(images) > MAX_DATASET_IMAGES:
        shutil.rmtree(d)
        ids = list(images)
        batches = [ids[i:i + MAX_DATASET_IMAGES] for i in range(0, len(ids), MAX_DATASET_IMAGES)]
        created = []
        directory = data_folder(root, INTAKE_STORE if pending_intake else STORE)
        try:
            for index, batch in enumerate(batches, 1):
                paths = [images[iid]["path_in_upload"] for iid in batch]
                labels = _split_annotation_files(flat, ann_files, fmt, images, set(batch)) if fmt else []
                part = create_dataset(root, profile, [(key, flat[key]) for key in paths] + labels,
                                      f"{name or ds_id} · Phần {index}/{len(batches)}",
                                      strict_input=strict_input, owner=owner, demo_source=demo_source,
                                      pending_intake=pending_intake, split_upload=False,
                                      preferred_images={images[iid]["file_name"]: iid for iid in batch})
                created.append(part)
            first = created[0]
            parts = [{key: part["dataset"][key] for key in ("dataset_id", "name")} |
                     {"n_images": part["n_images"]} for part in created]
            if pending_intake:
                manifest = directory / parts[0]["dataset_id"] / "dataset.json"
                _write(manifest, {**_read(manifest), "intake_parts": [part["dataset_id"] for part in parts[1:]]})
            return {**first, "parts": parts, "total_images": len(images)}
        except Exception:
            for part in created:
                shutil.rmtree(directory / part["dataset"]["dataset_id"], ignore_errors=True)
            raise
    input_files = []
    for key, content in flat.items():
        if key in ann_files or Path(key).name.lower() in ("classes.txt", "obj.names") or key.lower().endswith(".names"):
            file_id = len(input_files)
            folder = d / "input_annotations"
            folder.mkdir(exist_ok=True)
            (folder / str(file_id)).write_bytes(content)
            input_files.append({"id": file_id, "name": key, "size": len(content)})
    ds = {"schema_version": SCHEMA, "dataset_id": ds_id, "name": name or ds_id, "profile": profile, "created_at": _now(),
          "annotation": {"format": fmt, "files": ann_meta}, "images": list(images.values()), "validation": report,
          "input_files": input_files, "input_classes": sorted(input_classes),
          "note": "Dataset độc lập với CVAT; chưa có gì được gửi lên CVAT."}
    if owner:
        ds["owner"] = owner
    if demo_source:
        ds["demo_source"] = demo_source
    if retained_labels is not None:
        ds.pop("input_files")
    _write(d / "annotations_original.json", annotations)
    ds["annotation"]["original_sha256"] = _sha((d / "annotations_original.json").read_bytes())
    if staging is not None:
        return ds, annotations
    _write(d / "dataset.json", ds)
    return summary(root, ds_id)


def list_datasets(root: Path, *, owner=None) -> List[Dict[str, Any]]:
    base = data_folder(root, STORE)
    out = []
    for p in sorted(base.glob("ds_*/dataset.json"), reverse=True):
        try:
            ds = _read(p)
        except (OSError, ValueError):
            continue
        owned = ds.get("owner")
        out.append({"dataset_id": ds["dataset_id"], "name": ds["name"], "created_at": ds["created_at"], "profile": ds["profile"],
                    "n_images": len(ds["images"]), "annotation_format": ds["annotation"]["format"],
                    "cover_image_id": next((image["image_id"] for image in ds["images"]), None),
                    "revision": ds.get("inputs_revision", "original"),
                    "can_delete": bool(owned and owned == owner),
                    "scope": "mine" if owned and owned == owner else "existing", "demo_source": ds.get("demo_source")})
    return out


def delete_owned(root: Path, dataset_id: str, owner: Optional[str]) -> None:
    with _lock(dataset_id):
        if is_demo(dataset_id):
            raise _err(403, "DS_DELETE_FORBIDDEN", "Chỉ được xóa bộ dữ liệu do chính bạn tạo.")
        trash = data_folder(root, TRASH)
        try:
            directory = ds_dir(root, dataset_id)
        except AR.ReviewError as error:
            if error.code == "DS_NOT_FOUND":
                archived = trash / dataset_id / "dataset.json"
                if archived.is_file() and owner and _read(archived).get("owner") == owner:
                    return
            raise
        stored_owner = _read(directory / "dataset.json").get("owner")
        if not owner or stored_owner != owner:
            raise _err(403, "DS_DELETE_FORBIDDEN", "Chỉ được xóa bộ dữ liệu do chính bạn tạo.")
        trash.mkdir(parents=True, exist_ok=True)
        directory.rename(trash / dataset_id)


def _dataset(root: Path, dataset_id: str) -> Tuple[Path, Dict[str, Any], Dict[str, Any]]:
    d = ds_dir(root, dataset_id)
    inputs = _input_dir(root, dataset_id, d)
    ds = _read(inputs / "dataset.json")
    ann_path = inputs / ds.get("annotations_file", "annotations_original.json")
    annotations = ann_path.read_bytes()
    if _sha(annotations) != ds["annotation"]["original_sha256"]:
        raise _err(409, "DS_ORIGINAL_CHANGED", "annotations_original.json đã bị thay đổi ngoài tool; không dùng tiếp")
    return d, ds, json.loads(annotations)


def image_file(root: Path, dataset_id: str, image_id: str) -> Path:
    d = ds_dir(root, dataset_id)
    inputs = _input_dir(root, dataset_id, d)
    ds = _read(inputs / "dataset.json")
    im = next((i for i in ds["images"] if i["image_id"] == image_id), None)
    if im is None:
        raise _err(404, "DS_IMAGE_NOT_FOUND", "Không có ảnh này trong dataset")
    return inputs / "images" / im["stored"]


def _can_edit(dataset, owner, is_admin):
    return not is_demo(dataset["dataset_id"]) and (is_admin or not dataset.get("owner") or dataset["owner"] == owner)


def input_details(root: Path, dataset_id: str, *, owner=None, is_admin=False) -> dict:
    directory, dataset, annotations = _dataset(root, dataset_id)
    classes = dataset.get("input_classes")
    if classes is None:
        classes = sorted({box.get("label_raw") or box.get("class_name") for row in annotations.values()
                          for box in row["boxes"] if box.get("label_raw") or box.get("class_name")})
    files = dataset.get("input_files")
    if files is None:
        files = [{"id": 0, "name": "annotations.xml", "reconstructed": True}] if annotations else []
    images = [{**row, "has_annotation": row["image_id"] in annotations,
               "size": row["size"] if "size" in row else _image_path(root, dataset_id, row, directory).stat().st_size}
              for row in dataset["images"]]
    return {"dataset_id": dataset_id, "name": dataset["name"], "images": images,
            "annotation_files": files, "input_classes": classes, "validation": dataset["validation"],
            "demo_source": dataset.get("demo_source"), "revision": dataset.get("inputs_revision", "original"),
            "can_edit": _can_edit(dataset, owner, is_admin)}


def input_annotation(root: Path, dataset_id: str, file_id: int, *, limit: Optional[int] = None):
    directory, dataset, _ = _dataset(root, dataset_id)
    files = dataset.get("input_files")
    if files is None and file_id == 0 and dataset["annotation"]["format"]:
        from autocvat.services import ace_web_export

        name, _, content = ace_web_export.export(root, dataset_id, part="original")
        return name, content.encode("utf-8")[:limit]
    selected = next((item for item in files or [] if item["id"] == file_id), None)
    if selected is None:
        raise _err(404, "DS_INPUT_MISSING", "Không tìm thấy tệp nhãn")
    raw_directory = dataset.get("input_annotation_dir", "input_annotations")
    with (_input_dir(root, dataset_id, directory) / raw_directory / str(file_id)).open("rb") as stream:
        return selected["name"], stream.read() if limit is None else stream.read(limit)


def update_inputs(root, dataset_id, name, files, keep_images, keep_labels, revision, *, owner, is_admin):
    with _lock(dataset_id):
        d, current, annotations = _dataset(root, dataset_id)
        if not _can_edit(current, owner, is_admin):
            raise _err(403, "DS_EDIT_FORBIDDEN", "Chỉ người tạo bộ dữ liệu hoặc quản trị viên được cập nhật.")
        if revision != current.get("inputs_revision", "original"):
            raise _err(409, "DS_STALE_INPUT", "Bộ dữ liệu đã được cập nhật. Mở lại bộ để lấy phiên bản mới nhất.")
        old_images = {row["image_id"]: row for row in current["images"]}
        old_files = current.get("input_files")
        next_revision = uuid.uuid4().hex
        name = name.strip()[:120]
        if not name:
            raise _err(400, "DS_NAME_REQUIRED", "Nhập tên bộ dữ liệu trước khi lưu.")
        if not set(keep_images) <= old_images.keys():
            raise _err(400, "DS_IMAGE_NOT_FOUND", "Ảnh cần giữ không còn trong bộ dữ liệu.")
        all_label_ids = {row["id"] for row in old_files or []}
        if old_files is None and annotations:
            all_label_ids = {0}
        if not set(keep_labels) <= all_label_ids:
            raise _err(400, "DS_INPUT_MISSING", "Tệp nhãn cần giữ không còn trong bộ dữ liệu.")
        updated = {**current, "name": name, "inputs_revision": next_revision}
        if not files and set(keep_images) == old_images.keys() and set(keep_labels) == all_label_ids:
            _write(d / "dataset.json", updated)
            return {"changed_images": 0, "removed_images": 0}

        retained_images = {old_images[iid]["path_in_upload"]: old_images[iid] for iid in keep_images}
        retained = []
        retained_labels = None
        if old_files is None and keep_labels:
            if any(Path(filename).suffix.lower() in ANN_EXTS | {".names", ".zip"} for filename, _ in files):
                raise _err(400, "DS_REPLACE_LABELS", "Bỏ tệp nhãn cũ trước khi chọn định dạng nhãn mới.")
            retained_labels = (current["annotation"]["format"], current["annotation"]["files"],
                               {old_images[iid]["file_name"]: row for iid, row in annotations.items()})
        else:
            retained.extend(input_annotation(root, dataset_id, file_id) for file_id in keep_labels)
        with TemporaryDirectory(prefix=".input-update-", dir=d) as temp:
            stage = Path(temp)
            staged, new_labels = create_dataset(root, current["profile"], [*retained, *files], name,
                                                strict_input=True, staging=stage, retained_labels=retained_labels,
                                                preferred_images={row["file_name"]: iid for iid, row in old_images.items()},
                                                retained_images=retained_images)
            if len(staged["images"]) > max(MAX_DATASET_IMAGES, len(old_images)):
                raise _err(400, "DS_IMAGE_LIMIT", "Mỗi bộ chứa tối đa 30 ảnh. Dùng Tạo dữ liệu để chia số ảnh bổ sung thành các bộ mới.")
            versions = {}
            changed = 0
            for image in staged["images"]:
                iid = image["image_id"]
                old = old_images.get(iid)
                same_pixels = old and old["sha256"] == image["sha256"] and old["file_name"] == image["file_name"]
                if same_pixels:
                    image["stored"] = old["stored"]
                else:
                    new_name = next_revision + "_" + image["stored"]
                    (stage / "images" / image["stored"]).replace(d / "images" / new_name)
                    image["stored"] = new_name
                if not same_pixels or annotations.get(iid) != new_labels.get(iid):
                    versions[iid] = next_revision
                    changed += 1
                elif iid in current.get("item_versions", {}):
                    versions[iid] = current["item_versions"][iid]

            annotation_path = "annotations_" + next_revision + ".json"
            (stage / "annotations_original.json").replace(d / annotation_path)
            raw_directory = "input_annotations_" + next_revision
            if (stage / "input_annotations").is_dir():
                (stage / "input_annotations").replace(d / raw_directory)
            updated.update(images=staged["images"], annotation=staged["annotation"], validation=staged["validation"],
                           annotations_file=annotation_path, input_annotation_dir=raw_directory, item_versions=versions,
                           input_classes=staged["input_classes"])
            updated.pop("input_files", None)
            if "input_files" in staged:
                updated["input_files"] = staged["input_files"]
            _write(d / "dataset.json", updated)
        return {"changed_images": changed, "removed_images": len(old_images.keys() - {row["image_id"] for row in staged["images"]})}


# ---------------------------------------------------------------- per-image processing
def _item_key(d, image_id, dataset=None):
    if dataset is None:
        if is_demo(d.name):
            return image_id
        dataset = _read(d / "dataset.json")
    version = dataset.get("item_versions", {}).get(image_id)
    return f"{image_id}__{version}" if version else image_id


# Legacy files keep their paths. Qwen sessions are isolated by reviewer and configuration.
review_actor = ContextVar("ace_review_actor", default="local")
review_run = ContextVar("ace_review_run", default=None)


def _session_root(d):
    return d / "vlm" / _sha(review_actor.get().encode())[:16]


def _sessions(d):
    return [_read(path) for path in _session_root(d).glob("*/session.json")]


def _session_dir(d, run):
    if not isinstance(run, str) or not re.fullmatch("[0-9a-f]{16}", run):
        raise _err(422,"VLM_PROFILE_INVALID","Mã phiên Qwen không hợp lệ.")
    return _session_root(d) / run


def _view_dir(d, method, profile=None, run=None):
    if method != "vlm":
        return d
    run = run or review_run.get()
    if run:
        directory = _session_dir(d, run)
        if profile and (directory/"session.json").exists() and _read(directory/"session.json")["profile"] != profile:
            raise _err(422,"VLM_PROFILE_INVALID","Phiên không thuộc cấu hình đã chọn.")
    else:
        matches = [v for v in _sessions(d) if not profile or v["profile"] == profile]
        if len(matches) > 1:
            raise _err(409,"VLM_SELECT_SESSION","Chọn đúng một phiên Qwen.")
        directory = _session_dir(d,matches[0]["run"]) if matches else _session_root(d) / "empty"
    return directory


def _result_dir(d, result_id):
    if isinstance(result_id,str) and re.fullmatch("v[0-9a-f]{32}",result_id):
        return _session_dir(d,result_id[1:17])
    return d


def _result_path(d: Path, image_id: str, source: str, dataset=None) -> Path:
    if source not in SOURCES:
        raise _err(400, "DS_BAD_SOURCE", f"source phải là {SOURCES}")
    return d / "items" / f"{_item_key(d, image_id, dataset)}__{source}.json"


def _annotation_scorable(rt: AR.Runtime, rec: Mapping[str, Any], image: Mapping[str, Any]) -> List[str]:
    """An uploaded record is scored only when its features provably come from the profile's checkpoint + validated
    extractor, for exactly these image bytes. Returns the reasons it is NOT scorable."""
    why = []
    if rec.get("weights_sha256") != rt.manifest.get("weights_sha256"):
        why.append(f"record do checkpoint {str(rec.get('weights_sha256'))[:12]} tạo, không phải {str(rt.manifest.get('weights_sha256'))[:12]} của CLC")
    if rec.get("image_sha256") != image["sha256"]:
        why.append("image_sha256 trong record khác ảnh đã upload")
    live_ext = (rec.get("extensions") or {}).get("live")
    if str(rec.get("run_id", "")).startswith(LP.LIVE_RECORD_RUN_PREFIX):
        live = AR.live_info(rt)
        if live["status"] != "available":
            why.append("bộ trích pre_nms_count chưa được xác minh trên máy này")
        elif not live_ext or live_ext.get("validation_report_sha256") != live["validation_report_sha256"] or live_ext.get("variant") != live["variant"]:
            why.append("record live không gắn đúng báo cáo xác minh/biến thể bộ trích hiện tại")
    else:
        s1 = rt.record(rec.get("image_id"))
        if s1 is None or json.dumps(s1.get("boxes"), sort_keys=True) != json.dumps(rec.get("boxes"), sort_keys=True):
            why.append("không phải record S1 của bundle (hoặc box đã bị sửa) và không phải record live có nguồn gốc")
    if any(b.get("pre_nms_count") is None for b in rec.get("boxes") or []):
        why.append("có box thiếu pre_nms_count")
    return why


def _annotation_unscored(rt: AR.Runtime, image: Mapping[str, Any], ann: Optional[Mapping[str, Any]], why: List[str]) -> Dict[str, Any]:
    stages = PIPE.stages_blank()
    boxes = (ann or {}).get("boxes") or []
    if ann is None:
        stages["input"] = PIPE._stage("error", "Ảnh này không có annotation trong file đã upload. Dùng 'Tạo pre-label bằng detector' hoặc vẽ tay.")
    else:
        n_bad = sum(1 for b in boxes if b.get("issues"))
        stages["input"] = PIPE._stage("ok", f"{len(boxes)} box từ annotation đã upload; {n_bad} box có vấn đề (lớp/hình học).")
    stages["prelabel"] = PIPE._stage("not_applicable", "Annotation do người dùng cung cấp; không chạy detector thay thế để chấm.")
    stages["scoring"] = PIPE._stage("unsupported", "Chưa chấm được annotation này: " + "; ".join(why) +
                                    ". Không dùng confidence mặc định, không suy đặc trưng từ hình học.", reasons=why)
    stages["n_boxes"] = len(boxes)
    pol, _ = PIPE._policy(rt)
    ace_boxes = [{"box_id": b["box_id"], "class_name": b.get("class_name") or b.get("label_raw"), "xyxy": b.get("xyxy"),
                  "conf": b.get("confidence"), "p_tp": None, "review_hints": []} for b in boxes]
    decision = OR.decide(image_id=image["image_id"], score_status="unavailable", score_row=None, ace={"boxes": ace_boxes},
                         correction=None, policy=pol, classes=rt.manifest.get("class_names") or [],
                         width=image["width"], height=image["height"], binding_errors=why or ["chưa chấm"],
                         allow_unscored_send=False)
    stages["routing"] = PIPE._stage("blocked", "Chưa có đề xuất tự động vì chưa chấm được. Annotation gốc vẫn xem được; "
                                    "chỉ cho Manual; không gửi box thiếu điểm theo Full/Hybrid.", route=None)
    return {"image_id": image["image_id"], "image_width": image["width"], "image_height": image["height"],
            "prediction": [], "stages": stages, "outcome": "ANNOTATION_UNSCORED" if ann is not None else "INPUT_ERROR",
            "decision": decision, "score": None, "correction": None,
            "unsupported_components": {"p_tp": "cần confidence + pre_nms_count của checkpoint profile",
                                       "correction_estimate": "cần đặc trưng của scorer",
                                       "route_full_hybrid": "cần điểm hợp lệ"}}


def _read_result(p: Path) -> Dict[str, Any]:
    r = _read(p)
    if r.get("scoring_method") == "vlm":
        return r
    r["decision"] = OR.normalize_decision(r["decision"])
    ace = (r.get('score') or {}).get('ace') or {}
    if ace:
        r['decision'].setdefault('route_proxy', {}).update(effort_proxy=ace.get('effort_proxy'),
                                                        effort_validated=ace.get('effort_validated', False))
    from autocvat.services.annotation_review import ASSESSMENT_VERSION
    if (r.get('scorer', {}).get('score_kind') == 'reference_agreement' and
            r.get('stages', {}).get('scoring', {}).get('status') == 'ok' and
            r['decision'].get('repair_review_version', 0) < ASSESSMENT_VERSION):
        r['outcome']='ANNOTATION_STALE'
        r['result_id']='stale:'+r['result_id']
        r['stages']['scoring']={'status':'stale','message':'Kết quả đối chiếu cũ chưa có quy tắc đánh giá hiện hành. Bấm chấm lại để cập nhật điểm và mức công sửa.'}
        # Old proposal coordinates remain on disk as evidence, but must not be
        # offered for adding after the matching policy has changed.
        r['missing_candidates']=[]
        r['decision'].update(route=None,auto_blocked=True, allowed_routes={'Full':False,'Hybrid':False,'Manual':True},
            recommendation={'status':'none','why':'Cần chấm lại với model kiểm tra và quy tắc mới.'})
        for b in r['decision'].get('boxes',[]):
            b.update(box_score=None,p_tp=None,score_stale=True)
    from autocvat.services import effort_level as EL
    r['decision']['effort_label'] = EL.classify(r.get('correction'), available=r.get('stages', {}).get('scoring', {}).get('status') == 'ok')
    if r.get('scoring_method') == 'annotation':
        from autocvat.services.annotation_review import image_label_payload
        r = image_label_payload(r)
    return r


def process_item(root: Path, dataset_id: str, image_id: str, source: str, *, loader=None, scoring_method='clc', prelabel_pipeline=None,
                 vlm_profile=None, external_consent=False, vlm_run=None, session_guard=None, cancelled=None) -> Dict[str, Any]:
    from autocvat.services import annotation_clc as CLC
    started = time.perf_counter()
    execution = request_device.get()

    def mark_stage(stage, **details):
        if execution is not None:
            execution.update(stage=stage, **details)

    mark_stage("load_dataset")
    selected_method = CLC.method(scoring_method)
    if source not in SOURCES:
        raise _err(400, 'DS_BAD_SOURCE', 'Nguồn nhãn phải là annotation hoặc detector.')
    d, ds, anns = _dataset(root, dataset_id)
    image = next((i for i in ds["images"] if i["image_id"] == image_id), None)
    if image is None:
        raise _err(404, "DS_IMAGE_NOT_FOUND", "Không có ảnh này trong dataset")
    mark_stage("load_profile", annotation_format=(ds.get("annotation") or {}).get("format"))
    vlm = selected_method == "vlm"
    if vlm or vlm_profile or prelabel_pipeline == "yolo11s_vlm":
        from autocvat.services import vlm_client as VC, vlm_review as VR
        VC.check_choice(source, selected_method, prelabel_pipeline, vlm_profile)
        cfg = VC.authorize(root, vlm_profile, external_consent, vlm_run)
        if ds.get("owner") and ds["owner"] != review_actor.get():
            raise _err(403,"VLM_OWNER","Chỉ chủ bộ dữ liệu được chấm bằng Qwen.")
    rt = (AR.input_profile if vlm else AR.runtime_for)(root, ds["profile"])
    from autocvat.services import prelabel_roles as ROLES
    try:
        pipeline = ROLES.mode(rt, prelabel_pipeline) if source == 'detector' else None
    except ValueError as exc:
        raise _err(400, 'DS_BAD_PIPELINE', str(exc)) from exc
    if pipeline == "yolo11s_vlm" and not vlm:
        raise _err(422,"VLM_PROFILE_INVALID","Chỉ chạy Qwen khi chọn rõ bộ chấm.")
    directory = _session_dir(d,cfg["run"]) if vlm else d
    path = _result_path(directory, image_id, source, ds)
    item_key = _item_key(d, image_id, ds)

    def generator_store(generator, generate):
        signature = _sha(json.dumps([image["sha256"],generator["sha256"],generator["config"],
                                    generator["class_mapping"]], sort_keys=True).encode())
        dest = d / "prelabels" / f"{item_key}__{signature[:16]}.json"
        with _lock(dataset_id):
            if dest.is_file():
                return _read(dest)
            generated = generate()
            _write(dest, generated)
            return generated

    def valid_input():
        if session_guard:
            session_guard()
        latest = ds if is_demo(dataset_id) else _dataset(root,dataset_id)[1]
        if (item_key != _item_key(d,image_id,latest) or image not in latest["images"]
                or latest.get("owner") != ds.get("owner")):
            raise _err(409,"DS_STALE_INPUT","Ảnh hoặc nhãn đã thay đổi trong lúc chấm.")

    def guard():
        if cancelled and cancelled():
            raise _err(409,"VLM_CANCELLED","Đã dừng lượt chấm.")
        valid_input()
        VC.authorize(root,vlm_profile,external_consent,cfg["run"])

    def cache(key, verdict):
        dest = _session_root(d) / "cache" / (key + ".json")
        with _lock(dataset_id):
            valid_input()
            if verdict is not None:
                reject_ground_truth(verdict)
                _write(dest,verdict)
            elif dest.is_file():
                cached = _read(dest)
                reject_ground_truth(cached)
                return cached

    if vlm:
        guard()
        mark_stage("score_vlm")
        data = _image_path(root,dataset_id,image,d).read_bytes()
        # Only the crop-by-crop profile uses detector regions.
        def scan_missing():
            import cv2
            import numpy as np
            frame = pixels if source == "detector" else cv2.imdecode(
                np.frombuffer(data,dtype=np.uint8),cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
            if frame is None:
                raise ValueError("Không giải mã được ảnh.")
            return ROLES.original_boxes(rt,frame,image_id,loader=loader,store=generator_store,
                                        sensitivity_scan=source == "detector")

        def presend():
            # Refuse before the model runs. A cloud request would cost money for a result that cannot be saved.
            if path.is_file() and _draft_state(d,image_id,source,_read_result(path),ds)["saved"]:
                raise _err(409,"VLM_DRAFT_EXISTS","Phiên này có nháp đã duyệt. Giữ nguyên nháp và kết quả cũ.")

        options = dict(cfg=cfg,guard=guard,cache=cache,presend=presend,scan=scan_missing if cfg.get("scan_missing") else None)
        if source == "annotation":
            res = VR.process(root,image=image,annotation=anns.get(image_id),data=data,**options)
        else:
            import cv2
            import numpy as np
            pixels = cv2.imdecode(np.frombuffer(data,dtype=np.uint8),cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
            if pixels is None:
                raise _err(400,"DS_IMAGE_UNREADABLE","Không giải mã được ảnh.")
            try:
                res = ROLES.generate_and_vlm(rt,data,pixels,image,loader=loader,store=generator_store,**options)
            except AR.ReviewError:
                raise
            except (ValueError,RuntimeError,OSError) as exc:
                raise _err(503,"VLM_UNAVAILABLE","Không tạo được nhãn YOLO11s. Kiểm tra checkpoint.") from exc
            res["prelabel_pipeline"] = pipeline
    elif source == "annotation":
        report_device(execution, 'cpu')
        ann = anns.get(image_id)
        rec = (ann or {}).get("record")
        mark_stage("score_annotation", annotation_boxes=len(ann.get("boxes") or []) if ann else None)
        why=[]
        if selected_method == 'clc' and rec is not None and not (why := _annotation_scorable(rt, rec, image)):
            stages = PIPE.stages_blank()
            stages["input"] = PIPE._stage("ok", f"Record m31 có nguồn gốc hợp lệ ({len(rec.get('boxes') or [])} box).")
            stages["prelabel"] = PIPE._stage("not_applicable", "Dùng đúng box trong record đã upload, không chạy detector lại.")
            out = {"image_id": image_id, "image_width": image["width"], "image_height": image["height"],
                   "prediction": [{k: b.get(k) for k in ("box_id", "class_name", "xyxy", "conf", "pre_nms_count")} for b in rec.get("boxes") or []],
                   "record": rec, "model": {"checkpoint_sha256": rec.get("weights_sha256")}}
            res = PIPE.score_and_route(rt, rec, out, stages)
        else:
            if ann is None:
                why = ["ảnh không có annotation"]
            elif selected_method in ('reference', 'annotation'):
                why = ['Đã chọn đối chiếu thử nghiệm nhưng bộ đối chiếu chưa trả kết quả hợp lệ.']
            elif rec is None:
                missing_conf = sum(1 for b in ann["boxes"] if b.get("confidence") is None)
                why = [f"annotation định dạng {ds['annotation']['format']} không mang pre_nms_count và confidence của checkpoint "
                       f"{str(rt.manifest.get('weights_sha256'))[:12]} mà CLC cần"]
                if missing_conf:
                    why.append(f"{missing_conf}/{len(ann['boxes'])} box thiếu confidence")
            res = None
            if ann is not None and (selected_method in ('reference', 'annotation') or rec is None):
                try:
                    mark_stage("read_image")
                    pixels = _image_path(root, dataset_id, image, d).read_bytes()
                    mark_stage("score_annotation")
                    if selected_method in ('reference', 'annotation'):
                        from autocvat.services import annotation_review as ANN
                        evaluate = ANN.audit if selected_method == 'annotation' else ANN.process
                        res = evaluate(rt, image, ann, pixels,
                                          cache_path=d / "reference_cache" / (item_key + ".json"), loader=loader)
                    else:
                        res = CLC.process(rt, image, ann, pixels,
                                          cache_path=d / 'clc_features' / (item_key + '.json'), loader=loader)
                except (ValueError, OSError, RuntimeError, LP.LiveError) as exc:
                    if execution is not None:
                        execution["failure"] = exception_diagnostics(exc)
                    why = why + [f"Bộ chấm {selected_method}: " + safe_text(str(exc), 800)]
            if res is None:
                res = _annotation_unscored(rt, image, ann, why)
                if selected_method in ('reference', 'annotation'):
                    res['scorer']={'estimator_id':'annotation_reference_iou_v1','score_kind':'reference_agreement',
                                   'clc_params_sha256':None,'calibration_status':'not_applicable','validated':False}
                    res['decision']['scorer']=dict(res['scorer'])
    else:
        mark_stage("decode_image")
        import cv2
        import numpy as np
        data = _image_path(root, dataset_id, image, d).read_bytes()
        img = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR | (cv2.IMREAD_IGNORE_ORIENTATION if pipeline == "yolo11s_pal5" else 0))
        if img is None:
            raise _err(400, "DS_IMAGE_UNREADABLE", "Không giải mã được ảnh")
        mark_stage("generate_prelabel")
        res = ROLES.generate(rt, data, img, image_id, pipeline, loader=loader, **({"store":generator_store} if pipeline=="yolo11s_pal5" else {}))
        res['prelabel_pipeline'] = pipeline
        res.pop("record", None)
    mark_stage("build_result")
    body = {"schema_version": "m31.ace.dataset_item.v1", "dataset_id": dataset_id, "image_id": image_id, "source": source,
            'scoring_method': selected_method if source == 'annotation' else res.get('scoring_method','clc'),
            "created_at": _now(), "profile": ds["profile"],
            "scorer": res.get("scorer") or {"estimator_id": rt.model.estimator_id, "clc_params_sha256": rt.clc_sha, "calibration_status": "uncalibrated"},
            **{k: v for k, v in res.items() if k != "record"}}
    if source == 'annotation':
        body['scorer'].setdefault('score_kind','p_tp_clc' if selected_method == 'clc' else 'reference_agreement')
        from autocvat.services.annotation_baseline import before_tool
        body['before_tool'] = before_tool(body)
    if body.get('scoring_method') == 'annotation':
        from autocvat.services.annotation_review import image_label_payload
        body = image_label_payload(body)
    body["result_id"] = _sha(json.dumps(body, sort_keys=True, default=str).encode())[:16]
    if execution is not None:
        body["compute"] = {**body.get("compute", {}), "device": execution["device"], "fallback": execution["fallback"],
                           "elapsed_ms": round((time.perf_counter() - started) * 1000)}
    mark_stage("save_result")
    with _lock(dataset_id):
        latest = ds if is_demo(dataset_id) else _read(d / "dataset.json")
        if item_key != _item_key(d, image_id, latest) or not any(i["image_id"] == image_id for i in latest["images"]):
            raise _err(409, "DS_STALE_INPUT", "Ảnh hoặc nhãn đã thay đổi trong lúc chấm. Hãy chấm lại ảnh.")
        if vlm:
            valid_input()
            meta = body["assessment"]["vlm"]
            body["result_id"] = "v" + cfg["run"] + _sha((item_key+source+meta["cache_key"]+review_actor.get()).encode())[:16]
            _write(directory/"session.json",{**{k:cfg[k] for k in ("profile","run","model","provider","policy_version")},
                                             "missing_source":meta["missing_source"]})
            if path.is_file():
                prior = _read_result(path)
                if prior["result_id"] == body["result_id"] and body["compute"].get("cache_hit"):
                    return {**prior, "cache_hit":True, "draft":_draft_state(d,image_id,source,prior,ds)}
                if _draft_state(d,image_id,source,prior,ds)["saved"]:
                    raise _err(409,"VLM_DRAFT_EXISTS","Phiên này có nháp đã duyệt. Giữ nguyên nháp và kết quả cũ.")
                if body["outcome"] == "TECHNICAL_ERROR" and prior.get("outcome") != "TECHNICAL_ERROR":
                    scoring = body["stages"]["scoring"]
                    failed = _err(503,scoring.get("code") or "VLM_UNAVAILABLE",scoring["message"]+" Kết quả trước vẫn được giữ.")
                    failed.compute = body["compute"]
                    raise failed
            if meta["partial"]:
                body["result_id"] = "v"+cfg["run"]+_sha((body["result_id"]+str(time.time_ns())).encode())[:16]
        _write(path, body)
        mark_stage("load_draft")
        return {**_read_result(path), "draft": _draft_state(d, image_id, source, body, ds)}


def get_item(root: Path, dataset_id: str, image_id: str, *, scoring_method=None, vlm_profile=None, vlm_run=None) -> Dict[str, Any]:
    d, ds, anns = _dataset(root, dataset_id)
    image = next((i for i in ds["images"] if i["image_id"] == image_id), None)
    if image is None:
        raise _err(404, "DS_IMAGE_NOT_FOUND", "Không có ảnh này trong dataset")
    out = {"image": image, "annotation_original": anns.get(image_id), "results": {}}
    # Display metadata only. PAL5 assessment and draft payloads remain confidence-free.
    annotation_boxes = (out["annotation_original"] or {}).get("boxes", [])
    preview_confidence = {"annotation": _preview_confidence(annotation_boxes, "box_id", "confidence"),
                          "detector": {}}
    for src in SOURCES:
        p = _result_path(_view_dir(d,scoring_method,vlm_profile,vlm_run), image_id, src, ds)
        if p.is_file():
            r = _read_result(p)
            if src == "detector":
                preview_confidence[src].update(_preview_confidence(r.get("prediction") or [], "box_id", "conf"))
            preview_confidence[src].update(_preview_confidence(r.get("missing_candidates") or [], "candidate_id", "source_score"))
            view = {**r, "draft": _draft_state(d, image_id, src, r, ds)}
            if r.get('scoring_method') == 'annotation':
                from autocvat.services.annotation_review import image_label_payload
                view = image_label_payload(view)
            out["results"][src] = view
    if out['results'].get('annotation', {}).get('scoring_method') == 'annotation':
        from autocvat.services.annotation_review import image_label_payload
        out = image_label_payload(out)
    if any(preview_confidence.values()):
        out["preview_confidence"] = preview_confidence
    return out


def _preview_confidence(boxes, id_field, score_field):
    values = {}
    for box in boxes:
        key, score = box.get(id_field), box.get(score_field)
        if isinstance(key, str) and type(score) in (int, float) and 0 <= score <= 1:
            values[key] = score
    return values


# ---------------------------------------------------------------- drafts
def _draft_path(d: Path, image_id: str, source: str, dataset=None) -> Path:
    return d / "drafts" / f"{_item_key(d, image_id, dataset)}__{source}.json"


def _draft_state(d: Path, image_id: str, source: str, result: Mapping[str, Any], dataset=None) -> Dict[str, Any]:
    p = _draft_path(_result_dir(d,result["result_id"]), image_id, source, dataset)
    dec = result["decision"]
    default = {"route": dec["route"], "selected_box_ids": None, "override": False, "override_reason": None, "edits": {},
               "saved": False}
    if not p.is_file():
        return {**default, **_draft_boxes(dec, default)}
    dr = _read(p)
    dr.pop("_history", None)
    if dr.get("result_id") != result.get("result_id"):
        return {**default, **_draft_boxes(dec, default), "stale_draft": dr,
                "note": "Bản nháp cũ thuộc lượt chấm trước; đã trở về đề xuất mới."}
    return {**dr, "saved": True, **_draft_boxes(dec, dr)}


def _draft_boxes(dec: Mapping[str, Any], dr: Mapping[str, Any]) -> Dict[str, Any]:
    if dr["route"] is None:   # no recommendation and the user has not chosen yet: nothing is sent
        return {"sent_boxes": [], "n_sent": 0, "n_not_sent": len(dec["boxes"])}
    sel = dr.get("selected_box_ids") if dr["route"] == "Hybrid" else None
    sent = OR.draft_for(dec, dr["route"], sel, allow_empty_original=bool(dr.get('added_boxes')))
    edits = dr.get("edits") or {}
    by_id = {b["box_id"]: b for b in dec["boxes"]}
    boxes = []
    for bid in sent:
        b = by_id[bid]
        e = edits.get(bid) or {}
        value = b.get("box_score") if b.get("score_kind") in ("reference_agreement", "vlm_box_quality_v1") else b.get("p_tp")
        boxes.append({"box_id": bid, "class_name": e.get("class_name", b["class_name"]), "xyxy": e.get("xyxy", b["xyxy"]),
                      "edited": bool(e), "score_before_edit": value, "score_kind": b.get("score_kind", "p_tp_clc"),
                      "score_valid": not e and value is not None})
    original_count = len(boxes)
    boxes += dr.get("added_boxes", []) if dr["route"] != "Manual" else []
    waiting = pending_repairs(dec, sent, edits, dr.get("reviewed_original_ids", []))
    return {"sent_boxes": boxes, "n_sent": len(boxes), "n_not_sent": len(dec["boxes"]) - original_count,
            "pending_edit_box_ids": waiting, "n_added": len(boxes) - original_count}


def _draft_history_dir(directory, image_id, source):
    return directory / "draft_history" / _sha(image_id.encode())[:24] / source


def _draft_change(decision, previous, draft, kind):
    same_result = bool(previous and previous.get("result_id") == draft["result_id"])
    baseline = previous if same_result else {"route": decision["route"]}

    def boxes(state):
        return {box["box_id"]: {"class_name": box["class_name"], "xyxy": box["xyxy"]}
                for box in _draft_boxes(decision, state)["sent_boxes"]}

    before, after = boxes(baseline), boxes(draft)
    changes = []
    for key in dict.fromkeys([*before, *after]):
        if before.get(key) != after.get(key):
            changes.append({"box_id": key, "before": before.get(key), "after": after.get(key)})
    return {
        "kind": kind, "compared_to": "saved" if same_result else "suggestion",
        "route_before": baseline["route"], "sent_before": len(before), "sent_after": len(after),
        "reviewed_original": len(draft["reviewed_original_ids"]), "changes": changes,
    }


def draft_history(root, dataset_id, image_id, *, offset=0, limit=15, scoring_method=None, vlm_profile=None, vlm_run=None):
    with _lock(dataset_id):
        directory = ds_dir(root, dataset_id)
        dataset = _read(_input_dir(root, dataset_id, directory) / "dataset.json")
        image = next((item for item in dataset["images"] if item["image_id"] == image_id), None)
        if image is None:
            raise _err(404, "DS_IMAGE_NOT_FOUND", "Không có ảnh này trong dataset")
        directory = _view_dir(directory,scoring_method,vlm_profile,vlm_run)
        entries = []
        for source in SOURCES:
            archived = _draft_history_dir(directory, image_id, source)
            versions = directory / "drafts"
            previous = [path for path in versions.glob(f"{image_id}__*__{source}.json")
                        if re.fullmatch(rf"{re.escape(image_id)}__[a-f0-9]{{32}}__{source}\.json", path.name)]
            active = _draft_path(directory, image_id, source, dataset)
            paths = [*archived.glob("*.json"), *previous, versions / f"{image_id}__{source}.json", active]
            seen = set()
            for path in dict.fromkeys(paths):
                if not path.is_file():
                    continue
                draft = _read(path)
                digest = draft.get("draft_digest")
                reset = re.fullmatch(r"reset_([0-9]+)\.json", path.name)
                history = draft.get("_history") or {}
                if not digest or digest not in seen:
                    seen.add(digest)
                    entries.append({
                        **history, "kind": history.get("kind", "legacy"), "source": source,
                        "time": draft.get("updated_at"), "route": draft["route"],
                        "reason": draft.get("override_reason"),
                    })
                if reset:
                    at = datetime.fromtimestamp(int(reset[1]) / 1_000_000_000, timezone.utc)
                    entries.append({"kind": "reset", "source": source, "time": at.isoformat(timespec="microseconds"),
                                    "route_before": draft["route"], "sent_before": history.get("sent_after")})
        entries.sort(key=lambda row: row.get("time") or "", reverse=True)
        return {"image_id": image_id, "file_name": image["file_name"], "total": len(entries),
                "entries": entries[offset:offset + limit], "limit": limit}


def save_draft(root: Path, dataset_id: str, image_id: str, body: Mapping[str, Any]) -> Dict[str, Any]:
    with _lock(dataset_id):
        return _save_draft(root,dataset_id,image_id,body)


def _check_draft_revision(path, result_id, expected):
    draft = _read(path) if path.is_file() else {}
    actual = draft.get("draft_digest") if draft.get("result_id") == result_id else None
    if (expected or None) != actual:
        raise _err(409, "DS_DRAFT_CONFLICT", "Bản nháp đã thay đổi trong một phiên khác. Mở lại ảnh để xem bản mới nhất.")


def _save_draft(root: Path, dataset_id: str, image_id: str, body: Mapping[str, Any]) -> Dict[str, Any]:
    d, ds, _ = _dataset(root, dataset_id)
    if not any(image["image_id"] == image_id for image in ds["images"]):
        raise _err(404, "DS_IMAGE_NOT_FOUND", "Không có ảnh này trong dataset")
    source = body.get("source")
    d = _result_dir(d,body.get("result_id"))
    path = _result_path(d, image_id, source, ds)
    if not path.is_file():
        raise _err(409, "DS_NOT_PROCESSED", "Ảnh chưa được xử lý từ nguồn này")
    res = _read_result(path)
    if body.get("result_id") != res["result_id"]:
        raise _err(409, "DS_STALE_RESULT", "Kết quả đã được chấm lại; tải lại ảnh rồi sửa bản nháp")
    draft_path = _draft_path(d, image_id, source, ds)
    if "expected_draft_digest" in body:
        _check_draft_revision(draft_path, res["result_id"], body["expected_draft_digest"])
    previous = _read(draft_path) if draft_path.is_file() else None
    dec = res["decision"]
    route = body.get("route")
    sel = body.get("selected_box_ids")
    try:
        sent = OR.draft_for(dec, route, sel if route == "Hybrid" else None,
                            allow_empty_original=bool(body.get('added_candidate_ids')))
    except OR.OpsPolicyError as exc:
        raise _err(409, "DS_ROUTE_REJECTED", str(exc)) from exc
    classes = set(ds["validation"]["model_classes"])
    image = next(i for i in ds["images"] if i["image_id"] == image_id)
    edits = {}
    for bid, e in (body.get("edits") or {}).items():
        if bid not in sent:
            raise _err(400, "DS_EDIT_NOT_SENT", f"Chỉ sửa được box nằm trong bản nháp gửi ({bid})")
        clean = {}
        if "class_name" in e:
            if e["class_name"] not in classes:
                raise _err(400, "DS_BAD_CLASS", f"Lớp {e['class_name']!r} không thuộc model")
            clean["class_name"] = e["class_name"]
        if "xyxy" in e:
            xy = e["xyxy"]
            if not OR.valid_geometry(xy, image["width"], image["height"]):
                raise _err(400, "DS_BAD_GEOMETRY", f"Toạ độ sửa của {bid} không hợp lệ")
            clean["xyxy"] = [float(v) for v in xy]
        if clean:
            edits[bid] = clean
    if dec["route"] is None:
        # no automatic recommendation: the choice is the user's; sending boxes without a score needs a reason
        override = False
        need_reason = route != "Manual"
    else:
        override = route != dec["route"] or (route == "Hybrid" and sel is not None and set(sel) != set(dec["draft"]["Hybrid"]))
        need_reason = override
    reason = str(body.get("override_reason") or "").strip()
    reviewed = body.get("reviewed_original_ids") or []
    if not isinstance(reviewed, list) or any(bid not in sent for bid in reviewed):
        raise _err(400, "DS_REVIEW_NOT_SENT", "Chỉ xác nhận giữ nguyên box nằm trong bản nháp.")
    if reviewed and not reason:
        raise _err(400, "DS_REVIEW_REASON", "Giữ nguyên box trái gợi ý cần ghi lý do đã kiểm tra.")
    choices = body.get("reviewed_box_choices", {})
    if not isinstance(choices, dict) or any(
        bid not in dec["draft"]["Full"] or choice not in ("keep", "remove") or
        route == "Manual" or (choice == "keep") != (bid in sent)
        for bid, choice in choices.items()
    ):
        raise _err(400, "DS_REVIEW_CHOICE", "Quyết định từng box không khớp với bản nháp đang lưu.")
    if res.get("scoring_method") == "vlm" and route != "Manual":
        if any(b.get("verdict") == "UNCERTAIN" and b["box_id"] not in choices for b in dec["boxes"]):
            raise _err(409,"VLM_PENDING_REVIEW","Xác nhận giữ hoặc loại từng box chưa chắc trước khi lưu.")
        if pending_repairs(dec,sent,edits,reviewed):
            raise _err(409,"VLM_PENDING_REVIEW","Cần duyệt từng thay đổi lớp và vị trí.")
    added_ids = body.get("added_candidate_ids") or []
    candidates = {b["candidate_id"]: b for b in res.get("missing_candidates", [])}
    if not isinstance(added_ids, list) or len(set(added_ids)) != len(added_ids) or any(bid not in candidates for bid in added_ids):
        raise _err(400, "DS_BAD_CANDIDATE", "Ứng viên thêm không thuộc lượt chấm này.")
    if route == "Manual" and added_ids:
        raise _err(400, "DS_MANUAL_ADD", "Manual gửi 0 box; không nhận ứng viên thêm.")
    added_boxes = []
    for bid in added_ids:
        b = candidates[bid]
        if b["class_name"] not in classes or not OR.valid_geometry(b["xyxy"], image["width"], image["height"]):
            raise _err(400, "DS_BAD_CANDIDATE", "Ứng viên thêm có lớp/hình học không hợp lệ.")
        added_boxes.append({"box_id": bid, "class_name": b["class_name"], "xyxy": b["xyxy"], "added": True,
                            "score_valid": False, "score_before_edit": None, "source": "user_approved_reference_candidate"})
    if need_reason and not reason:
        raise _err(400, "DS_OVERRIDE_REASON", "Đổi tuyến/chọn lại box (hoặc gửi box chưa có điểm) cần ghi lý do")
    dr = {"result_id": res["result_id"], "route": route, "selected_box_ids": sent if route == "Hybrid" else None,
          "override": override, "override_reason": reason or None, "edits": edits,
          "updated_at": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
          "reviewed_original_ids": list(dict.fromkeys(reviewed)), "added_candidate_ids": added_ids, "added_boxes": added_boxes,
          "user_choice_without_recommendation": dec["route"] is None,
          "suggested_route": dec["route"]}
    if res.get("scoring_method") == "vlm":
        dr.update(scoring_method="vlm",vlm_profile=res["vlm_profile"],vlm_run=res["vlm_run"])
    if choices:
        dr["reviewed_box_choices"] = choices
    dr["draft_digest"] = _sha(json.dumps(dr, sort_keys=True, ensure_ascii=False).encode())
    history = _draft_change(dec, previous, dr, "pal5" if body.get("_history_origin") == "pal5" else "saved")
    if previous:
        archived = _draft_history_dir(d, image_id, source)
        key = _sha(json.dumps(previous, sort_keys=True, ensure_ascii=False).encode())[:24]
        _write(archived / ("save_" + key + ".json"), previous)
    _write(draft_path, {**dr, "_history": history})
    return {**dr, "saved": True, **_draft_boxes(dec, dr)}


def reset_draft(root: Path, dataset_id: str, image_id: str, source: str, result_id=None, expected_draft_digest=None) -> Dict[str, Any]:
    """Back to the recommendation (or to 'no choice'); the original annotation and the result are untouched."""
    if source not in SOURCES:
        raise _err(400, "DS_BAD_SOURCE", f"source phải thuộc {SOURCES}")
    with _lock(dataset_id):
        d, ds, _ = _dataset(root, dataset_id)
        if not any(image["image_id"] == image_id for image in ds["images"]):
            raise _err(404, "DS_IMAGE_NOT_FOUND", "Không có ảnh này trong dataset")
        d = _result_dir(d,result_id)
        p = _draft_path(d, image_id, source, ds)
        if result_id is not None:
            result_path = _result_path(d, image_id, source, ds)
            if not result_path.is_file() or _read_result(result_path)["result_id"] != result_id:
                raise _err(409, "DS_STALE_RESULT", "Kết quả đã được chấm lại; mở lại ảnh để xem bản mới nhất.")
            _check_draft_revision(p, result_id, expected_draft_digest)
        existed = p.is_file()
        if existed:
            archived = _draft_history_dir(d, image_id, source)
            archived.mkdir(parents=True, exist_ok=True)
            p.replace(archived / f"reset_{time.time_ns()}.json")
    return {"reset": existed}


# ---------------------------------------------------------------- dataset level
def summary(root: Path, dataset_id: str, route: Optional[str] = None, source: Optional[str] = None, scoring_method=None, prelabel_pipeline=None, vlm_profile=None, vlm_run=None) -> Dict[str, Any]:
    if scoring_method is not None:
        from autocvat.services.annotation_clc import method
        method(scoring_method)
    d, ds, anns = _dataset(root, dataset_id)
    if prelabel_pipeline is not None:
        from autocvat.services.prelabel_roles import MODES
        if prelabel_pipeline not in MODES:
            raise _err(400, 'DS_BAD_PIPELINE', 'Luồng tạo nhãn không hợp lệ.')
    directory = _view_dir(d,scoring_method,vlm_profile,vlm_run)
    items = []
    annotation_results = []
    detector_results = []
    all_detector_results = []
    for im in ds["images"]:
        row = {"image_id": im["image_id"], "file_name": im["file_name"], "width": im["width"], "height": im["height"],
               "n_annotation_boxes": len((anns.get(im["image_id"]) or {}).get("boxes") or []) if im["image_id"] in anns else None,
               "sources": {}}
        for src in SOURCES:
            p = _result_path(directory, im["image_id"], src, ds)
            if p.is_file():
                r = _read_result(p)
                wrong_method = src == 'annotation' and scoring_method is not None and r.get('scoring_method') != scoring_method
                wrong_pipeline = src == 'detector' and prelabel_pipeline is not None and r.get('prelabel_pipeline') != prelabel_pipeline
                if wrong_method or wrong_pipeline:
                    if _draft_state(d, im["image_id"], src, r, ds)["saved"]:
                        row.setdefault("other_approved_sources", []).append(src)
                    continue
                if src == 'annotation':
                    annotation_results.append({**r, 'image_name': im['file_name']})
                elif r.get('scoring_method') in ('annotation','vlm'):
                    detector_results.append({**r, 'image_name':im['file_name']})
                if src == 'detector':
                    all_detector_results.append(r)
                dr = _draft_state(d, im["image_id"], src, r, ds)
                from autocvat.services.annotation_baseline import before_tool
                baseline = before_tool(r)
                row["sources"][src] = {"outcome": r["outcome"], "suggested_route": r["decision"]["route"],
                                       'scoring_method':r.get('scoring_method'),
                                       'prelabel_pipeline':r.get('prelabel_pipeline'),
                                       'result_id':r['result_id'], 'vlm_run':r.get('vlm_run'), 'before_tool':baseline, 'effort_label':r['decision'].get('effort_label'),
                                       'n_missing_candidates':len(r.get("missing_candidates") or []),
                                       'missing_classes':sorted({b["class_name"] for b in r.get("missing_candidates") or []}),
                                       'classes':sorted({b.get('class_name') for b in r['decision'].get('boxes', []) if b.get('class_name')}),
                                       'hints':sorted({b.get('suggested_action') or b.get('decision') for b in r['decision'].get('boxes', []) if b.get('suggested_action') or b.get('decision')}),
                                       "scored": PIPE_scored(r), "chosen_route": dr["route"], "n_sent": dr["n_sent"],
                                       "draft_saved": dr["saved"], "override": dr.get("override", False)}
        items.append(row)
    srcs = [source] if source in SOURCES else list(SOURCES)
    counts = {s: {"processed": 0, "scored": 0, "unscored": 0, "no_recommendation": 0, **{r: 0 for r in OR.ROUTES}} for s in SOURCES}
    for it in items:
        for s, v in it["sources"].items():
            c = counts[s]; c["processed"] += 1; c["scored" if v["scored"] else "unscored"] += 1
            c[v["suggested_route"] or "no_recommendation"] += 1
    if route == "none":
        items = [i for i in items if any(s in i["sources"] and i["sources"][s]["suggested_route"] is None for s in srcs)]
    elif route:
        items = [i for i in items if any(i["sources"].get(s, {}).get("suggested_route") == route for s in srcs)]
    from autocvat.services.annotation_classes import report
    from autocvat.services.annotation_baseline import summarize
    class_report = report(annotation_results, ds['validation'].get('model_classes', []), len(ds['images']), scoring_method)
    return {"dataset": {k: ds[k] for k in ("dataset_id", "name", "profile", "created_at", "annotation", "validation", "note")},
            'vlm_sessions': _sessions(d), 'class_report': class_report,
            'before_tool':summarize(annotation_results, len(ds['images'])),
            'prelabel_before_tool':summarize(all_detector_results, len(ds['images'])),
            'prelabel_class_report': report(detector_results, ds['validation'].get('model_classes', []), len(ds['images']), 'vlm' if scoring_method=='vlm' else 'annotation'),
            "n_images": len(ds["images"]), "counts": counts,
            "coverage_note": "Số theo tuyến chỉ tính ảnh đã xử lý từ nguồn đó; ảnh chưa xử lý không được cộng vào tuyến nào.",
            "items": items}


def PIPE_scored(r: Mapping[str, Any]) -> bool:
    return (r.get("stages") or {}).get("scoring", {}).get("status") in ("ok", "no_detection")


def drafts_for_apply(root: Path, dataset_id: str, image_ids: Iterable[str], source: str, scoring_method=None, prelabel_pipeline=None, vlm_profile=None, vlm_run=None) -> List[Dict[str, Any]]:
    """Per image: the confirmed route and the exact boxes to send (after the user's edits)."""
    d, ds, _ = _dataset(root, dataset_id)
    by_id = {i["image_id"]: i for i in ds["images"]}
    out = []
    for iid in image_ids:
        if iid not in by_id:
            raise _err(404, "DS_IMAGE_NOT_FOUND", f"Không có ảnh {iid}")
        p = _result_path(_view_dir(d,scoring_method,vlm_profile,vlm_run), iid, source, ds)
        if not p.is_file():
            out.append({"image_id": iid, "file_name": by_id[iid]["file_name"], "status": "not_processed", "route": None, "boxes": []})
            continue
        r = _read_result(p)
        if (scoring_method is not None and r.get('scoring_method')!=scoring_method or
                prelabel_pipeline is not None and r.get('prelabel_pipeline') != prelabel_pipeline):
            out.append({'image_id':iid,'file_name':by_id[iid]['file_name'],'status':'wrong_scoring_method','route':None,'boxes':[]})
            continue
        dr = _draft_state(d, iid, source, r, ds)
        if dr.get("pending_edit_box_ids"):
            out.append({"image_id": iid, "file_name": by_id[iid]["file_name"], "status": "pending_repairs",
                        "route": dr["route"], "boxes": [], "pending_edit_box_ids": dr["pending_edit_box_ids"]})
            continue
        out.append({"image_id": iid, "file_name": by_id[iid]["file_name"], "status": "ok", "route": dr["route"],
                    "suggested_route": r["decision"]["route"], "override": dr.get("override", False),
                    "override_reason": dr.get("override_reason"), "draft_saved": dr["saved"], "result_id": r["result_id"],
                    'draft_digest': dr.get('draft_digest'), 'scoring_method':r.get('scoring_method'),
                    "boxes": dr["sent_boxes"], "n_not_sent": dr["n_not_sent"], "width": by_id[iid]["width"],
                    "height": by_id[iid]["height"]})
    return out
