"""Join normalized cached T-03 predictions to T-02 boxes and write offline targets."""

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

from check_t02_manifest import DEFAULT_ROOT, DEVELOPMENT, read_jsonl

# The project has no installed package. Resolve its core when invoked as a script.
sys.path.insert(0, str(DEFAULT_ROOT))
from m31_audit.detection_eval import detection_counts
from m31_audit.matcher import Box, edit_targets

ALIASES = {"person": "pedestrian", "bike": "bicycle", "motor": "motorcycle"}


def index_rows(rows, description):
    by_image = {}
    for row in rows:
        image_id = row["image_id"]
        if not isinstance(image_id, str) or not image_id or image_id in by_image:
            raise ValueError(f"Invalid or duplicate image_id in {description}: {image_id!r}")
        by_image[image_id] = row
    return by_image


def read_ground_truth(root, row):
    path = root / row["gt_json_path"]
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != row["gt_sha256"]:
        raise ValueError(f"GT hash differs from the T-02 manifest: {path}")
    document = json.loads(raw)
    if Path(document["name"]).stem != row["image_id"]:
        raise ValueError(f"GT name differs from the manifest: {path}")
    boxes = []
    for frame in document["frames"]:
        for label in frame.get("objects", []):
            rect = label.get("box2d")
            if rect is not None:
                raw_label = label["category"]
                boxes.append(Box(
                    ALIASES.get(raw_label, raw_label),
                    tuple(rect[key] for key in ("x1", "y1", "x2", "y2")),
                    ignored=label.get("ignore") is True,
                ))
    return boxes


def build_rows(root, manifest, predictions, classes, *, detector_id, checkpoint_hash, pair_iou, keep_iou):
    if not manifest:
        raise ValueError("No T-02 manifest rows")
    t02 = index_rows(manifest, "T-02 manifest")
    t03 = index_rows(predictions, "T-03 prediction cache")
    missing, extra = t02.keys() - t03.keys(), t03.keys() - t02.keys()
    if missing or extra:
        raise ValueError(
            f"Image coverage mismatch: {len(missing)} missing, {len(extra)} extra. "
            f"Missing examples: {sorted(missing)[:3]}. Extra examples: {sorted(extra)[:3]}."
        )
    for image_id, row in t02.items():
        cache = t03[image_id]
        if row["split"] not in DEVELOPMENT or cache.get("split", row["split"]) != row["split"]:
            raise ValueError(f"Unexpected split at image {image_id}")
        if cache.get("schema_version") == "m31.prediction.v1":
            if cache["image_hash"] != row["image_sha256"]:
                raise ValueError(f"Unexpected T-03 image hash at {image_id}")
            if cache["weights_sha256"].lower() != checkpoint_hash or cache["model_resolved"] != detector_id:
                raise ValueError(f"Unexpected T-03 detector at {image_id}")
            cache = {**cache, "predictions": [
                {"label": item["class_canonical"], "xyxy": item["xyxy"], "confidence": item["confidence"]}
                for item in cache["boxes"]
            ]}
        if cache.get("detector_id", detector_id) != detector_id:
            raise ValueError(f"Unexpected detector at image {image_id}")
        if cache.get("checkpoint_sha256", checkpoint_hash).lower() != checkpoint_hash:
            raise ValueError(f"Unexpected checkpoint hash at image {image_id}")
        if not isinstance(cache["predictions"], list):
            raise ValueError(f"Expected a predictions list for {image_id}")
        boxes = [
            Box(item["label"], tuple(item["xyxy"]), item["confidence"], ignored=item.get("ignore") is True)
            for item in cache["predictions"]
        ]
        gt = read_ground_truth(root, row)
        targets = edit_targets(boxes, gt, classes, pair_iou=pair_iou, keep_iou=keep_iou)
        yield {
            "schema_version": "m31.t04.normalized.v1",
            "image_id": image_id,
            "split": row["split"],
            "scene_id": row["scene_id"],
            "dataset_usage_status": row["usage_status"],
            "detector_id": detector_id,
            "checkpoint_sha256": checkpoint_hash,
            "gt_json_path": row["gt_json_path"],
            "gt_sha256": row["gt_sha256"],
            "matching_policy": {"pair_iou": pair_iou, "keep_iou": keep_iou},
            "supported_classes": sorted(classes),
            **targets,
            "eligible_for_fit": row["split"] == "MetaTrain" and not targets["needs_adjudication"],
            "detection_iou50": detection_counts(boxes, gt, classes),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--predictions", type=Path, required=True, help="Normalized T-03 cache (JSONL)")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--detector-id", required=True)
    parser.add_argument("--checkpoint-sha256", required=True)
    parser.add_argument("--supported-class", action="append", required=True)
    parser.add_argument("--pair-iou", type=float, required=True)
    parser.add_argument("--keep-iou", type=float, required=True)
    args = parser.parse_args()
    checkpoint_hash = args.checkpoint_sha256.lower()
    if len(checkpoint_hash) != 64 or any(character not in "0123456789abcdef" for character in checkpoint_hash):
        parser.error("--checkpoint-sha256 must contain 64 hexadecimal digits")
    if not args.detector_id.strip() or any(not label.strip() for label in args.supported_class):
        parser.error("Detector ID and supported classes must be non-empty")
    manifest_path = (args.manifest or args.root / "data/manifest.jsonl").resolve()
    predictions_path = args.predictions.resolve()
    output = args.output.resolve()
    if output in (manifest_path, predictions_path):
        parser.error("--output must differ from the input files")
    manifest = read_jsonl(manifest_path)
    predictions = read_jsonl(predictions_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    counts = Counter()
    temp_path = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=output.parent, delete=False) as temp:
            temp_path = Path(temp.name)
            for row in build_rows(
                args.root.resolve(), manifest, predictions, set(args.supported_class),
                detector_id=args.detector_id, checkpoint_hash=checkpoint_hash,
                pair_iou=args.pair_iou, keep_iou=args.keep_iou,
            ):
                temp.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
                counts[row["split"]] += 1
        os.replace(temp_path, output)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.exit(1, f"T-04: {exc}\n")
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
    print(f"Wrote {sum(counts.values())} targets to {output}. Split counts: {dict(counts)}")


if __name__ == "__main__":
    main()

