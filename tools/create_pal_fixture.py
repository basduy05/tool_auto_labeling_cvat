"""Create deterministic synthetic PAL contract fixtures; never generates research results."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import zlib

import numpy as np

REPO = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def write_jsonl(path, rows):
    Path(path).write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8", newline="\n")


def png_chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)


def write_image(path, width, height, number, boxes):
    # Colored rectangles are test patterns, not depictions of BDD objects.
    pixels = bytearray([(number * 11) % 256, 30, 60]) * (width * height)
    for k, box in enumerate(boxes):
        x1, y1, x2, y2 = [int(v) for v in box["xyxy"]]
        color = bytes((80 + (k * 50) % 150, 140, 180))
        for y in range(y1, y2):
            for x in range(x1, x2):
                start = (y * width + x) * 3
                pixels[start:start+3] = color
    raw = b"".join(b"\x00" + pixels[y*width*3:(y+1)*width*3] for y in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", header) +
                          png_chunk(b"IDAT", zlib.compress(raw)) + png_chunk(b"IEND", b""))


def create_fixture(output):
    output = Path(output).resolve()
    if output.exists() and any(output.iterdir()):
        raise ValueError("Output must be new or empty; existing fixtures are never overwritten")
    (output / "images").mkdir(parents=True, exist_ok=True)
    (output / "gt").mkdir()
    classes = json.loads((REPO / "configs/m31/scope_bdd10.json").read_text(encoding="utf-8"))["target_classes"]
    s1, s2, s3, cases = [], [], [], []
    run = "fixture-pal-contract-v1"
    for i in range(20):
        image_id = f"fixture_{i+1:03d}"
        width, height = (640, 360) if i == 19 else (320, 180)
        gt = [{"gt_id": "g000", "xyxy": [30, 20, 110, 100], "class_name": classes[i % 10]}]
        boxes = [{"box_id": "b000", "xyxy": [30, 20, 110, 100],
                  "class_name": classes[i % 10], "conf": 0.8, "pre_nms_count": 5}]
        case = "ordinary"
        if i == 0:
            boxes, case = [], "zero_prediction_with_gt"
        elif i == 1:
            boxes, gt, case = [], [], "empty_prediction_and_gt"
        elif i == 2:
            boxes.append({**boxes[0], "box_id": "b001", "conf": 0.7})
            case = "duplicate_prediction"
        elif i == 3:
            boxes[0]["class_name"], case = "car", "wrong_class"
        elif i == 4:
            boxes[0]["xyxy"], case = [45, 30, 125, 110], "shifted_geometry"
        elif i == 5:
            gt[0]["class_name"] = boxes[0]["class_name"] = "train"
            case = "rare_class"
        elif i == 6:
            gt[0]["xyxy"] = boxes[0]["xyxy"] = [0, 0, width, height]
            case = "boundary_box"
        elif i == 7:
            gt, case = [], "prediction_without_gt"
        elif i == 8:
            boxes[0]["conf"], case = 0.3, "confidence_floor"
        elif i == 9:
            boxes[0]["conf"], case = 1.0, "confidence_one"
        elif i == 10:
            boxes[0]["pre_nms_count"], case = 0, "zero_support"
        elif i == 11:
            boxes[0]["class_name"] = "car"
            boxes[0]["xyxy"] = [50, 20, 130, 100]
            case = "wrong_class_and_geometry"
        elif i == 18:
            boxes[0]["pre_nms_count"], case = None, "prenms_unavailable"
        elif i == 19:
            case = "different_original_image_dimensions"
        image_path, gt_path = "images/" + image_id + ".png", "gt/" + image_id + ".json"
        write_image(output / image_path, width, height, i+1, gt)
        write_json(output / gt_path, {"schema_version": "m31.pal.ground_truth.v1",
                   "image_id": image_id, "is_fixture": True,
                   "image_width": width, "image_height": height, "boxes": gt})
        split = "pool" if i < 12 else "calib" if i < 16 else "test"
        s3.append({"schema_version": "m31.pal.split.v1", "image_id": image_id, "is_fixture": True,
                   "group_id": f"fixture_group_{i//2+1:02d}", "split": split,
                   "image_path": image_path, "gt_path": gt_path, "sha256": sha(output / image_path),
                   "gt_sha256": sha(output / gt_path), "image_width": width, "image_height": height,
                   "labeled_round": 1 if split == "pool" and i < 6 else None, "extensions": {}})
        s1.append({"schema_version": "m31.pal.prediction.v1", "image_id": image_id, "is_fixture": True,
                   "run_id": run, "round_id": 1, "detector_id": "synthetic-fixture-not-a-model",
                   "weights_sha256": None, "image_sha256": sha(output / image_path),
                   "image_width": width, "image_height": height,
                   "pre_nms_method": "unavailable" if i == 18 else "synthetic_fixture",
                   "boxes": boxes, "extensions": {}})
        assessment = {"schema_version": "m31.pal.assessment.v1", "image_id": image_id,
                      "is_fixture": True, "run_id": run, "round_id": 1,
                      "detector_id": "synthetic-fixture-not-a-model", "estimator_id": None,
                      "score_definition_id": "tp_iou50_same_class_v1", "assessment_status": "not_run",
                      "calibration_status": "unavailable", "calibration_id": None,
                      "selection_context_id": None, "reference_set_id": None, "priority_policy_id": None,
                      "effort_policy_id": None, "effort_validation_id": None,
                      "decision": ["review"], "reasons": ["SYNTHETIC_FIXTURE", "SCORER_NOT_RUN"],
                      "boxes": [{"box_id": b["box_id"], "p_tp": None, "lius": None} for b in boxes],
                      "extensions": {}}
        for key in ("difficulty", "novelty", "relevance", "pal_score", "priority_level",
                    "quality_score", "expected_fp", "effort_proxy", "effort_level"):
            assessment[key] = None
        s2.append(assessment)
        cases.append({"image_id": image_id, "case": case})
    vectors = np.arange(1, 321, dtype=np.float32).reshape(20, 16)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    np.save(output / "embeddings.npy", vectors, allow_pickle=False)
    write_json(output / "embedding_ids.json", {"schema_version": "m31.pal.embeddings.v1",
               "is_fixture": True, "embedding_set_id": "fixture-embeddings-v1",
               "encoder_id": "synthetic-test-vectors-not-vit", "encoder_revision": "fixture-generator-v1",
               "dimension": 16, "dtype": "float32", "normalized": True,
               "embedding_sha256": sha(output / "embeddings.npy"),
               "image_ids": [r["image_id"] for r in s3], "image_sha256s": [r["sha256"] for r in s3],
               "extensions": {}})
    write_jsonl(output / "predictions.jsonl", s1)
    write_jsonl(output / "assessments.jsonl", s2)
    write_jsonl(output / "split_manifest.jsonl", s3)
    write_json(output / "contract_manifest.json", {"schema_version": "m31.pal.bundle.v1",
               "contract_version": "1.0", "is_fixture": True, "run_id": run, "round_id": 1,
               "detector_id": "synthetic-fixture-not-a-model", "weights_sha256": None,
               "class_mapping_id": "bdd10_canonical_v1", "class_names": classes,
               "inference_config": {"imgsz": 640, "conf_threshold": 0.3, "nms_iou": 0.5,
                                    "pre_nms_topk": 1000, "pre_nms_assign_iou": 0.5,
                                    "pre_nms_same_class": True},
               "files": {"s1": "predictions.jsonl", "s2": "assessments.jsonl",
                         "s3": "split_manifest.jsonl", "embeddings": "embeddings.npy",
                         "embedding_ids": "embedding_ids.json"}, "extensions": {}})
    write_json(output / "fixture_cases.json", {"is_fixture": True, "cases": cases})
    (output / "README.md").write_text(
        "# PAL synthetic fixture\n\n"
        "20 artificial PNG test patterns and synthetic annotations. No BDD images, detector weights, "
        "model inference or research results are included. The 16-dimensional vectors are synthetic, "
        "not ViT outputs. All PAL scores are null with assessment_status=not_run.\n\n"
        "See docs/m31/PAL_Data_Contract_v1.md and fixture_cases.json. "
        "Run: python tools/validate_pal_contract.py tests/fixtures/pal_v223\n",
        encoding="utf-8", newline="\n")
    return {"output": str(output), "images": 20, "fixture_only": True, "scorer_status": "not_run"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(create_fixture(args.output), indent=2))


if __name__ == "__main__":
    main()
