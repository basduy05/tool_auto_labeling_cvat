"""Validate PAL S1-S4 exchange bundles without importing the AutoCVAT backend."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from functools import lru_cache
from pathlib import Path

import numpy as np
from jsonschema import Draft202012Validator

REPO = Path(__file__).resolve().parents[1]
SCHEMAS = REPO / "m31" / "schema" / "pal_v1"
SCORES = ("difficulty", "novelty", "relevance", "pal_score", "quality_score", "expected_fp")
LEVELS = ("priority_level", "effort_proxy", "effort_level")
FORBIDDEN = {"gt", "gt_boxes", "ground_truth", "targets", "target", "B_full",
             "target_B_full", "gt_path", "gt_sha256"}


class ContractError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise ContractError(message)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def bad_constant(value):
    raise ContractError("Non-finite JSON number: " + value)


def load_json(path):
    raw = Path(path).read_bytes()
    require(not raw.startswith(b"\xef\xbb\xbf"), str(path) + ": UTF-8 BOM is not allowed")
    return json.loads(raw.decode("utf-8"), parse_constant=bad_constant)


def load_rows(path):
    text = Path(path).read_bytes()
    require(not text.startswith(b"\xef\xbb\xbf"), str(path) + ": UTF-8 BOM is not allowed")
    result = []
    for number, line in enumerate(text.decode("utf-8").splitlines(), 1):
        require(bool(line.strip()), f"{path}:{number}: blank JSONL line")
        result.append(json.loads(line, parse_constant=bad_constant))
    require(bool(result), str(path) + ": empty JSONL file")
    return result


def child_path(root, relative, must_exist=True):
    require(isinstance(relative, str) and bool(relative), "Empty relative path")
    require("\\" not in relative and ":" not in relative and not relative.startswith("/"),
            "Use a POSIX relative path: " + relative)
    require(".." not in relative.split("/"), "Parent traversal is not allowed: " + relative)
    result = (root / relative).resolve()
    require(result.is_relative_to(root.resolve()), "Path escapes its root: " + relative)
    require(not must_exist or result.is_file(), "File does not exist: " + str(result))
    return result


@lru_cache(maxsize=None)
def validator_for(name):
    schema = load_json(SCHEMAS / (name + ".schema.json"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def check_schema(value, name, label):
    error = next(validator_for(name).iter_errors(value), None)
    if error is not None:
        where = "/".join(str(x) for x in error.absolute_path)
        raise ContractError(f"{label}/{where}: {error.message}")


def index_rows(rows, schema_name):
    result = {}
    for row in rows:
        check_schema(row, schema_name, schema_name)
        key = row["image_id"]
        require(key not in result, schema_name + ": duplicate image_id " + key)
        result[key] = row
    return result


def no_ground_truth(value, label):
    if isinstance(value, dict):
        for key, item in value.items():
            require(key not in FORBIDDEN, label + ": GT/target field is forbidden: " + key)
            no_ground_truth(item, label)
    elif isinstance(value, list):
        for item in value:
            no_ground_truth(item, label)


def check_boxes(boxes, width, height, id_key, label):
    seen = set()
    for box in boxes:
        key = box[id_key]
        require(key not in seen, label + ": duplicate box ID " + key)
        seen.add(key)
        x1, y1, x2, y2 = box["xyxy"]
        require(all(math.isfinite(v) for v in (x1, y1, x2, y2)),
                label + ": non-finite coordinates")
        require(0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height,
                label + ": invalid original-image xyxy for " + key)
    return seen


def validate_bundle(bundle, data_root=None, allow_fixture=True, gt_scope="all", check_image_hashes=True):
    """Validate S1-S4. gt_scope="labeled" opens GT only for Calib and pool images with
    labeled_round <= round_id (what a PAL round may read); Test / unlabeled-pool GT is not
    opened, so it need not be present. check_image_hashes=False skips hashing image bytes
    (e.g. images still inside the BDD ZIP); both choices are recorded in the report."""
    require(gt_scope in ("all", "labeled"), "gt_scope must be 'all' or 'labeled'")
    bundle = Path(bundle).resolve()
    data_root = Path(data_root).resolve() if data_root else bundle
    manifest = load_json(bundle / "contract_manifest.json")
    check_schema(manifest, "bundle_manifest", "contract_manifest")
    fixture = manifest["is_fixture"]
    require(allow_fixture or not fixture, "Synthetic fixture rejected by --real-only")
    require(fixture or manifest["weights_sha256"] is not None,
            "Real run requires a verified weights_sha256")
    paths = {key: child_path(bundle, value) for key, value in manifest["files"].items()}
    s1 = index_rows(load_rows(paths["s1"]), "s1_prediction")
    s2 = index_rows(load_rows(paths["s2"]), "s2_assessment")
    s3 = index_rows(load_rows(paths["s3"]), "s3_split")
    require(set(s1) == set(s2) == set(s3), "S1/S2/S3 image IDs do not match")
    groups, hashes = {}, {}
    gt_checked = []
    for image_id, record in s3.items():
        label = "S3/" + image_id
        require(record["is_fixture"] == fixture, label + ": mixed fixture/real data")
        for value, registry, kind in (
                (record["group_id"], groups, "group_id"),
                (record["sha256"], hashes, "image hash")):
            require(value not in registry or registry[value] == record["split"],
                    label + ": " + kind + " crosses splits")
            registry[value] = record["split"]
        require(record["labeled_round"] is None or record["labeled_round"] <= manifest["round_id"],
                label + ": labeled_round is ahead of this round")
        image = child_path(data_root, record["image_path"], must_exist=check_image_hashes)
        if check_image_hashes:
            require(digest(image) == record["sha256"], label + ": image SHA256 mismatch")
        labeled = record["split"] == "calib" or record["labeled_round"] is not None
        if gt_scope == "labeled" and not labeled:
            child_path(data_root, record["gt_path"], must_exist=False)  # path syntax only; never opened
            continue
        gt_path = child_path(data_root, record["gt_path"])
        gt_checked.append(image_id)
        require(digest(gt_path) == record["gt_sha256"], label + ": GT SHA256 mismatch")
        gt = load_json(gt_path)
        check_schema(gt, "ground_truth", label + "/GT")
        for key in ("image_id", "is_fixture", "image_width", "image_height"):
            require(gt[key] == record[key], label + ": GT identity/dimensions mismatch")
        check_boxes(gt["boxes"], gt["image_width"], gt["image_height"], "gt_id", label + "/GT")
    for image_id, pred in s1.items():
        label = "S1/" + image_id
        no_ground_truth(pred, label)
        for key in ("run_id", "round_id", "detector_id", "weights_sha256", "is_fixture"):
            require(pred[key] == manifest[key], label + ": run/model identity mismatch")
        require(pred["image_sha256"] == s3[image_id]["sha256"], label + ": image identity mismatch")
        for key in ("image_width", "image_height"):
            require(pred[key] == s3[image_id][key], label + ": dimensions mismatch")
        check_boxes(pred["boxes"], pred["image_width"], pred["image_height"], "box_id", label)
        require(fixture or pred["pre_nms_method"] != "synthetic_fixture",
                label + ": fixture extraction method in real data")
        for box in pred["boxes"]:
            require(box["conf"] >= manifest["inference_config"]["conf_threshold"],
                    label + ": confidence is below the declared cache floor")
            available = box["pre_nms_count"] is not None
            require(available == (pred["pre_nms_method"] != "unavailable"),
                    label + ": count availability/method mismatch")
    for image_id, assessment in s2.items():
        label = "S2/" + image_id
        no_ground_truth(assessment, label)
        for key in ("run_id", "round_id", "detector_id", "is_fixture"):
            require(assessment[key] == manifest[key], label + ": run/model identity mismatch")
        boxes = assessment["boxes"]
        keys = [b["box_id"] for b in boxes]
        require(len(set(keys)) == len(keys), label + ": duplicate box_id")
        require(set(keys) == {b["box_id"] for b in s1[image_id]["boxes"]},
                label + ": box IDs do not match S1")
        if assessment["assessment_status"] in ("not_run", "unavailable"):
            require(all(assessment[k] is None for k in SCORES + LEVELS),
                    label + ": unavailable/not_run scores must be null")
            require(all(b["p_tp"] is None and b["lius"] is None for b in boxes),
                    label + ": unavailable/not_run box scores must be null")
            require(assessment["decision"] == ["review"] and bool(assessment["reasons"]),
                    label + ": unavailable/not_run requires review and reasons")
        for box in boxes:
            p, entropy = box["p_tp"], box["lius"]
            require((p is None) == (entropy is None), label + ": p_tp/lius availability mismatch")
            if p is not None:
                expected = 0.0 if p in (0, 1) else -p * math.log(p) - (1-p) * math.log(1-p)
                require(math.isclose(entropy, expected, abs_tol=1e-6),
                        label + ": LIUS must be natural-log binary entropy")
        complete = all(b["p_tp"] is not None for b in boxes)
        if not boxes:
            require(assessment["quality_score"] is None and assessment["difficulty"] is None,
                    label + ": zero-box quality/difficulty must be null")
        if assessment["assessment_status"] in ("ok", "partial") and complete:
            ps = [b["p_tp"] for b in boxes]
            quality = 100 * sum(ps) / len(ps) if ps else None
            require((quality is None and assessment["quality_score"] is None) or
                    (quality is not None and assessment["quality_score"] is not None and
                     math.isclose(quality, assessment["quality_score"], abs_tol=1e-4)),
                    label + ": quality_score formula mismatch")
            require(assessment["expected_fp"] is not None and
                    math.isclose(sum(1-p for p in ps), assessment["expected_fp"],
                                 abs_tol=1e-6 * max(1, len(ps))),
                    label + ": expected_fp formula mismatch")
            if ps:
                require(assessment["difficulty"] is not None and
                        math.isclose(max(b["lius"] for b in boxes), assessment["difficulty"], abs_tol=1e-6),
                        label + ": difficulty must equal maximum LIUS")
        elif not complete:
            require(all(assessment[k] is None for k in ("quality_score", "expected_fp", "difficulty")),
                    label + ": do not silently average only scored boxes")
        if assessment["assessment_status"] == "ok":
            require(complete, label + ": ok requires every box to be scored")
        if any(assessment[k] is not None for k in ("pal_score", "priority_level", "relevance")):
            require(assessment["selection_context_id"] is not None,
                    label + ": selection scores require a fixed candidate context")
        if assessment["novelty"] is not None:
            require(assessment["reference_set_id"] is not None,
                    label + ": novelty requires a labeled reference set")
        if assessment["priority_level"] is not None:
            require(assessment["pal_score"] is not None and assessment["priority_policy_id"] is not None,
                    label + ": priority requires score and policy ID")
        if assessment["effort_proxy"] is not None:
            require(assessment["effort_policy_id"] is not None,
                    label + ": effort_proxy requires a frozen policy ID")
        if assessment["effort_level"] is not None:
            require(assessment["effort_proxy"] is not None and assessment["effort_validation_id"] is not None,
                    label + ": validated effort requires proxy and evaluation ID")
        if assessment["calibration_status"] == "calibrated":
            require(assessment["calibration_id"] is not None, label + ": calibration artifact ID required")
        if any(b["p_tp"] is not None for b in boxes):
            require(assessment["estimator_id"] is not None and
                    assessment["calibration_status"] != "unavailable",
                    label + ": scored boxes require estimator identity and calibration status")
        if "train" in assessment["decision"]:
            require(s3[image_id]["split"] == "pool" and s3[image_id]["labeled_round"] is None and
                    assessment["priority_level"] == "high",
                    label + ": train recommendation is only for high-priority unlabeled pool images")
    meta = load_json(paths["embedding_ids"])
    check_schema(meta, "s4_embeddings", "S4")
    require(meta["is_fixture"] == fixture, "S4 fixture flag mismatch")
    ids = meta["image_ids"]
    require(set(ids) == set(s3) and len(ids) == len(s3), "S4 image IDs do not match S3")
    require(meta["image_sha256s"] == [s3[key]["sha256"] for key in ids],
            "S4 row order/image hashes do not match image_ids")
    require(digest(paths["embeddings"]) == meta["embedding_sha256"], "S4 embedding hash mismatch")
    vectors = np.load(paths["embeddings"], allow_pickle=False)
    require(vectors.dtype == np.dtype("float32") and vectors.shape == (len(ids), meta["dimension"]),
            "S4 must be an N by D float32 array")
    require(np.isfinite(vectors).all(), "S4 contains non-finite values")
    require(np.allclose(np.linalg.norm(vectors, axis=1), 1.0, atol=1e-4),
            "S4 rows must be L2 normalized and nonzero")
    return {"contract_version": "1.0", "status": "passed", "fixture_only": fixture,
            "run_id": manifest["run_id"], "round_id": manifest["round_id"],
            "images": len(s3), "boxes": sum(len(p["boxes"]) for p in s1.values()),
            "embedding_dimension": meta["dimension"],
            "gt_scope": gt_scope, "gt_files_checked": len(gt_checked),
            "image_hashes_checked": bool(check_image_hashes),
            "assessment_status_counts": {status: sum(a["assessment_status"] == status for a in s2.values())
                                         for status in ("not_run", "ok", "partial", "unavailable")},
            "checks": ["json_schema", "geometry", "identity_and_joins", "no_gt_in_s1_s2",
                       "split_groups_and_exact_hashes", "files_and_gt_hashes",
                       "score_formulas_and_states", "embedding_order_dtype_norm_hash"],
            "limits": ["No model inference or research metric was measured.",
                       "Group/hash checks do not establish checkpoint training provenance or near-duplicate independence."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--data-root", type=Path, help="Root for S3 image_path and gt_path; default: bundle")
    parser.add_argument("--real-only", action="store_true", help="Reject all synthetic fixture bundles")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--gt-scope", choices=("all", "labeled"), default="all",
                        help="labeled: open GT of Calib + labeled pool only (Test GT not needed)")
    parser.add_argument("--skip-image-hash", action="store_true", help="do not hash image bytes")
    args = parser.parse_args()
    try:
        report = validate_bundle(args.bundle, args.data_root, not args.real_only,
                                 gt_scope=args.gt_scope, check_image_hashes=not args.skip_image_hash)
    except (ContractError, ValueError, KeyError, OSError) as exc:
        parser.exit(1, "PAL contract validation failed: " + str(exc) + "\n")
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()
