"""Prepare BDD 2018 detection labels from ZIPs; this is not an AL split or training run."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
from html import escape
from io import BytesIO
import json
import math
from pathlib import Path, PurePosixPath
import re
from zipfile import ZipFile, ZipInfo

from PIL import Image, ImageDraw, ImageOps

ROOT = Path(__file__).resolve().parents[1]
ALIASES = {"person": "pedestrian", "bike": "bicycle", "motor": "motorcycle"}
PALETTE = ("#ff5050", "#ffb000", "#00dd88", "#00cfff", "#ee66ff",
           "#eeee00", "#bb99ff", "#ff9999", "#99eeff", "#ffffff")


class DirectorySource:
    """Read Kaggle-expanded BDD files with the same entry/read interface as ZIP."""
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.entries = []
        seen = set()
        prefixes = ("", "100k", "images/100k", "labels/100k",
                    "bdd100k/images/100k", "bdd100k/labels/100k")
        for prefix in prefixes:
            for split in ("train", "val"):
                folder = self.root / prefix / split
                if not folder.is_dir():
                    continue
                for path in folder.iterdir():
                    if path.suffix.lower() not in (".jpg", ".json") or not path.is_file():
                        continue
                    if not path.resolve().is_relative_to(self.root):
                        raise ValueError("BDD directory entry escapes source root")
                    name = path.relative_to(self.root).as_posix()
                    if name not in seen:
                        self.entries.append(ZipInfo(name))
                        seen.add(name)

    def infolist(self):
        return self.entries

    def read(self, entry):
        name = entry.filename if hasattr(entry, "filename") else entry
        path = (self.root / name).resolve()
        if not path.is_relative_to(self.root) or not path.is_file():
            raise ValueError("Invalid BDD source entry")
        return path.read_bytes()


@contextmanager
def open_source(path):
    path = Path(path)
    if path.is_dir():
        yield DirectorySource(path)
    else:
        with ZipFile(path) as archive:
            yield archive


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                    encoding="utf-8", newline="\n")


def load_classes(scope):
    classes = json.loads(Path(scope).read_text(encoding="utf-8"))["target_classes"]
    if (not isinstance(classes, list) or len(classes) != 10 or
            not all(isinstance(s, str) and s for s in classes) or len(set(classes)) != 10):
        raise ValueError("Scope must define exactly 10 distinct target_classes")
    return classes


def archive_index(archive, split, suffix):
    result = {}
    for entry in archive.infolist():
        path = PurePosixPath(entry.filename)
        if entry.is_dir() or path.suffix.lower() != suffix or len(path.parts) < 2:
            continue
        if path.parts[-2] != split:
            continue
        if path.is_absolute() or ".." in path.parts or "\\" in entry.filename:
            raise ValueError(f"Unsafe archive entry: {entry.filename}")
        image_id = path.stem
        if not re.fullmatch(r"[A-Za-z0-9_-]+", image_id):
            raise ValueError(f"Unsafe image ID: {image_id}")
        if image_id in result:
            raise ValueError(f"Duplicate image ID in ZIP: {split}/{image_id}")
        result[image_id] = entry
    if not result:
        raise ValueError(f"No {suffix} entries in source split {split}")
    return result


def convert_document(document, image_id, width, height, classes):
    """Convert XYXY pixels to normalized YOLO coordinates, without clipping/filtering boxes."""
    if document.get("name") not in (image_id, image_id + ".jpg"):
        raise ValueError(f"GT/image identity mismatch: {image_id}")
    frames = document.get("frames")
    if not isinstance(frames, list) or len(frames) != 1:
        raise ValueError(f"Expected one keyframe: {image_id}")
    objects = frames[0].get("objects")
    if not isinstance(objects, list):
        raise ValueError(f"Missing objects list: {image_id}")
    converted, ignored = [], Counter()
    for index, obj in enumerate(objects):
        category = obj.get("category")
        if not isinstance(category, str):
            raise ValueError(f"Missing category: {image_id}/{index}")
        if category.startswith(("lane/", "area/")):
            ignored[category] += 1
            continue
        canonical = ALIASES.get(category, category)
        if canonical not in classes:
            raise ValueError(f"Unknown detection category: {image_id}/{index}: {category}")
        box = obj.get("box2d")
        if not isinstance(box, dict):
            raise ValueError(f"Detection missing box2d: {image_id}/{index}")
        values = [box.get(key) for key in ("x1", "y1", "x2", "y2")]
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or
               not math.isfinite(v) for v in values):
            raise ValueError(f"Invalid box coordinates: {image_id}/{index}: {values}")
        x1, y1, x2, y2 = values
        if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
            raise ValueError(f"Out-of-bounds/degenerate box: {image_id}/{index}: {values}")
        attrs = obj.get("attributes", {})
        if not isinstance(attrs, dict):
            raise ValueError(f"Invalid attributes: {image_id}/{index}")
        if any(obj.get(k) or attrs.get(k) for k in ("ignore", "crowd", "iscrowd")):
            raise ValueError(f"Ignore/crowd object needs an explicit policy: {image_id}/{index}")
        converted.append({"source_id": obj.get("id", index), "source_category": category,
                          "class_name": canonical, "class_id": classes.index(canonical),
                          "xyxy": values, "attributes": attrs,
                          "yolo": [(x1+x2)/(2*width), (y1+y2)/(2*height),
                                   (x2-x1)/width, (y2-y1)/height]})
    return converted, ignored


def yolo_text(boxes):
    return "".join(str(b["class_id"]) + " " + " ".join(f"{v:.10f}" for v in b["yolo"]) + "\n"
                   for b in boxes)


def draw_review(image, boxes, label_path, image_id, destination, classes):
    """Draw boxes reconstructed from the actual saved YOLO label file."""
    canvas = image.convert("RGB")
    draw = ImageDraw.Draw(canvas)
    width, height = canvas.size
    for line in label_path.read_text(encoding="utf-8").splitlines():
        cls, cx, cy, bw, bh = line.split()
        cls = int(cls)
        cx, cy, bw, bh = map(float, (cx, cy, bw, bh))
        rect = ((cx-bw/2)*width, (cy-bh/2)*height, (cx+bw/2)*width, (cy+bh/2)*height)
        color = PALETTE[cls]
        draw.rectangle(rect, outline=color, width=3)
        draw.text((rect[0]+2, max(16, rect[1])-14), f"{cls}:{classes[cls]}", fill=color,
                  stroke_width=1, stroke_fill="black")
    draw.rectangle((0, 0, width, 16), fill="black")
    draw.text((4, 2), f"GT review | {image_id} | {len(boxes)} boxes | BDD 2018", fill="white")
    canvas.save(destination, quality=90)


def create_contact_sheet(paths, destination):
    tiles = []
    for path in paths:
        with Image.open(path) as image:
            tiles.append(ImageOps.pad(image.convert("RGB"), (400, 225), color="#202020"))
    columns = min(4, len(tiles))
    sheet = Image.new("RGB", (columns*400, math.ceil(len(tiles)/columns)*225), "#202020")
    for n, tile in enumerate(tiles):
        sheet.paste(tile, ((n % columns)*400, (n // columns)*225))
    sheet.save(destination, quality=90)


def convert(images_zip, labels_zip, output, *, split="train", limit=20, ids_file=None,
            preview_count=20, scope=ROOT / "configs/m31/scope_bdd10.json"):
    if split not in ("train", "val") or limit < 0 or preview_count < 0:
        raise ValueError("Only train/val source splits and nonnegative limits are supported")
    output = Path(output).resolve()
    if output.exists():
        raise ValueError("Output must be a new directory; existing data are never overwritten")
    classes = load_classes(scope)
    image_path, label_path = Path(images_zip).resolve(), Path(labels_zip).resolve()
    with open_source(image_path) as images, open_source(label_path) as labels:
        image_index = archive_index(images, split, ".jpg")
        label_index = archive_index(labels, split, ".json")
        selected = sorted(label_index)
        if ids_file:
            selected = [s.strip() for s in Path(ids_file).read_text(encoding="utf-8-sig").splitlines()
                        if s.strip()]
            if len(selected) != len(set(selected)):
                raise ValueError("Duplicate image IDs in selection file")
            if any(n not in label_index for n in selected):
                raise ValueError("Selection contains IDs outside the requested source split")
            if limit and len(selected) > limit:
                raise ValueError("Explicit selection exceeds --limit; use --limit 0 to keep all selected IDs")
        if limit:
            selected = selected[:limit]
        if not selected or any(n not in image_index for n in selected):
            raise ValueError("Selection empty or missing matching images")
        report = {"format": "m31.p2.bdd_to_yolo.v1", "status": "running",
                  "label_release": "BDD100K 2018", "purpose": "data_preparation_only",
                  "official_al_split": False, "training_run": False,
                  "selection": "explicit_ids" if ids_file else "sorted_source_ids",
                  "source_split": split, "selected_images": len(selected), "converted_images": 0,
                  "boxes": 0, "empty_images": 0, "classes": classes, "aliases": ALIASES,
                  "class_mapping_sha256": sha256(json.dumps(classes).encode()).hexdigest(),
                  "sources": [{"path": str(p), "kind": "directory" if p.is_dir() else "zip",
                               "bytes": None if p.is_dir() else p.stat().st_size}
                              for p in (image_path, label_path)],
                  "geometry_policy": "fail_on_invalid_no_clipping", "errors": []}
        output.mkdir(parents=True)
        for folder in (f"images/{split}", f"labels/{split}", "preview"):
            (output / folder).mkdir(parents=True)
        write_json(output / "classes.json", {"nc": 10, "names": classes})
        counts, ignored, review_paths = Counter(), Counter(), []
        try:
            with (output / "source_manifest.jsonl").open("w", encoding="utf-8", newline="\n") as manifest:
                for image_id in selected:
                    raw_image, raw_gt = images.read(image_index[image_id]), labels.read(label_index[image_id])
                    document = json.loads(raw_gt)
                    with Image.open(BytesIO(raw_image)) as image:
                        image.load()
                        width, height = image.size
                        boxes, skipped = convert_document(document, image_id, width, height, classes)
                        ignored.update(skipped)
                        counts.update(b["class_name"] for b in boxes)
                        image_dest = output / f"images/{split}/{image_id}.jpg"
                        label_dest = output / f"labels/{split}/{image_id}.txt"
                        image_dest.write_bytes(raw_image)
                        label_dest.write_text(yolo_text(boxes), encoding="utf-8", newline="\n")
                        if len(review_paths) < preview_count:
                            preview = output / "preview" / (image_id + ".jpg")
                            draw_review(image, boxes, label_dest, image_id, preview, classes)
                            review_paths.append(preview)
                    row = {"image_id": image_id, "source_split": split,
                           "label_release": "BDD100K 2018", "image_entry": image_index[image_id].filename,
                           "gt_entry": label_index[image_id].filename,
                           "image_sha256": sha256(raw_image).hexdigest(),
                           "source_gt_sha256": sha256(raw_gt).hexdigest(),
                           "yolo_sha256": sha256(label_dest.read_bytes()).hexdigest(),
                           "image_width": width, "image_height": height,
                           "attributes": document.get("attributes", {}),
                           "boxes": boxes, "ignored_categories": dict(skipped)}
                    manifest.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
                    report["converted_images"] += 1
                    report["boxes"] += len(boxes)
                    report["empty_images"] += not boxes
            if review_paths:
                create_contact_sheet(review_paths, output / "contact_sheet.jpg")
                items = "".join(f'<p>{escape(p.stem)}</p><a href="preview/{p.name}">'
                                f'<img loading="lazy" src="preview/{p.name}" width="960"></a>'
                                for p in review_paths)
                (output / "review.html").write_text(
                    '<!doctype html><meta charset="utf-8"><title>BDD YOLO label review</title>'
                    '<h1>BDD 2018: saved YOLO labels</h1><p>Data preparation preview; no model training.</p>'
                    + items, encoding="utf-8", newline="\n")
            report["status"] = "passed"
        except Exception as exc:
            report["status"] = "failed"
            report["errors"].append(str(exc))
            raise
        finally:
            report["box_counts_by_class"] = {name: counts[name] for name in classes}
            report["ignored_categories"] = dict(ignored)
            write_json(output / "conversion_report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--images-zip", required=True, type=Path, help="ZIP or expanded BDD directory")
    parser.add_argument("--labels-zip", required=True, type=Path, help="ZIP or expanded BDD directory")
    parser.add_argument("--output", required=True, type=Path, help="New local directory, never overwritten")
    parser.add_argument("--source-split", choices=("train", "val"), default="train")
    parser.add_argument("--limit", type=int, default=20, help="First N sorted IDs, 0 for all; not an AL sample")
    parser.add_argument("--image-ids", type=Path, help="One image_id per line; use --limit 0 for the whole list")
    parser.add_argument("--preview-count", type=int, default=20)
    args = parser.parse_args()
    try:
        report = convert(args.images_zip, args.labels_zip, args.output,
                         split=args.source_split, limit=args.limit, ids_file=args.image_ids,
                         preview_count=args.preview_count)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Conversion failed: {exc}\n")
    print(json.dumps({k: report[k] for k in
                      ("status", "label_release", "converted_images", "boxes", "empty_images")}, indent=2))
    print("Review:", args.output.resolve() / "review.html")


if __name__ == "__main__":
    main()
