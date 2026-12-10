"""Reconstruct the reviewed P4 normalized GT only when bytes match the frozen S3 hash.

This never chooses a new GT policy. Other sources still fail on hash mismatch.
"""
from hashlib import sha256
import json
import math

from tools.p2.handoff import digest, require, safe_child
from tools.validate_pal_contract import check_boxes, check_schema, load_json

REVIEWED_BUILDER_SHA256 = "caa955108018b4a80e3910c4334b7c4279c4dc57c8ebf92dc485f007d34001d2"
POLICY_ID = "p4_step0_v223_2018_clip_round4_hash_verified"


def load_policy(root, manifest_sha256):
    policy = load_json(safe_child(root, "normalization_policy.json"))
    require(policy.get("policy_id") == POLICY_ID and policy.get("label_release") == "BDD100K 2018" and
            policy.get("split_manifest_sha256") == manifest_sha256 and
            policy.get("source_builder_sha256") == REVIEWED_BUILDER_SHA256,
            "Unknown/stale P4 normalization policy; do not change GT automatically")
    builder = safe_child(root, policy.get("source_builder_path"))
    require(digest(builder) == REVIEWED_BUILDER_SHA256, "Reviewed P4 builder bytes changed")
    return policy


def normalized_bytes(document, row, classes, aliases):
    """Reproduce only the observed 2018 P4 writer; return bytes and explicit change events."""
    key, width, height = row["image_id"], row["image_width"], row["image_height"]
    require(document.get("name") in (key, key + ".jpg"), "P4 recovery source image identity mismatch")
    frames = document.get("frames")
    require(isinstance(frames, list) and len(frames) == 1, "Expected BDD 2018 keyframe JSON")
    objects = frames[0].get("objects")
    require(isinstance(objects, list), "Missing BDD objects")
    boxes, events = [], []
    for index, obj in enumerate(objects):
        b = obj.get("box2d")
        label = aliases.get(str(obj.get("category") or "").strip().lower())
        if not isinstance(b, dict) or label not in classes:
            continue
        identity = {"source_index": index, "source_object_id": obj.get("id")}
        try:
            original = [float(b[name]) for name in ("x1", "y1", "x2", "y2")]
        except (ValueError, TypeError, KeyError):
            events.append({**identity, "event": "p4_dropped_invalid_coordinates"})
            continue
        if not all(math.isfinite(v) for v in original):
            events.append({**identity, "event": "p4_dropped_nonfinite_coordinates"})
            continue
        limits = (width, height, width, height)
        clipped = [max(0.0, min(float(limit), v)) for v, limit in zip(original, limits)]
        if clipped != original:
            events.append({**identity, "event": "p4_clipped_to_image", "before": original, "after": clipped})
        if clipped[2] <= clipped[0] or clipped[3] <= clipped[1]:
            events.append({**identity, "event": "p4_dropped_degenerate", "xyxy": clipped})
            continue
        entry = {"gt_id": f"{key}_gt_{len(boxes):04d}", "xyxy": [round(v, 4) for v in clipped],
                 "class_name": label}
        if isinstance(obj.get("attributes"), dict) and obj["attributes"]:
            entry["attributes"] = obj["attributes"]
        if "ignore" in obj and isinstance(obj["ignore"], bool):
            entry["ignore"] = obj["ignore"]
        boxes.append(entry)
    payload = {"schema_version": "m31.pal.ground_truth.v1", "image_id": key, "is_fixture": False,
               "image_width": width, "image_height": height, "boxes": boxes}
    check_schema(payload, "ground_truth", "P4 recovered GT")
    check_boxes(boxes, width, height, "gt_id", key)
    encoded = (json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()
    require(sha256(encoded).hexdigest() == row["gt_sha256"],
            "Recovered P4 GT does not match frozen S3; request the actual gt_path file")
    return encoded, events
