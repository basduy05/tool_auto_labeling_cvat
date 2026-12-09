"""Verified GT loading. Every ACE read of a GT file goes through ``load_verified_gt``.

Checks, in order (any failure raises GTVerificationError, never a silent skip):
  1. the S3 row is in the expected split (for L: pool with labeled_round <= R);
  2. gt_path is relative, has no '..', and resolves inside gt_root;
  3. sha256(file) == S3 gt_sha256;
  4. the file validates against m31/schema/pal_v1/ground_truth.schema.json;
  5. image_id, image_width, image_height in the GT equal the S3 row.
"""
import json
from functools import lru_cache
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Mapping, Optional

from m31_core.ace.common import sha256_file

REPO = Path(__file__).resolve().parents[2]
GT_SCHEMA = REPO / "m31" / "schema" / "pal_v1" / "ground_truth.schema.json"
EXPECTED_SPLITS = ("L", "calib", "test")


class GTVerificationError(ValueError):
    pass


@lru_cache(maxsize=1)
def _validator():
    from jsonschema import Draft202012Validator
    return Draft202012Validator(json.loads(GT_SCHEMA.read_text(encoding="utf-8")))


def check_scope(s3_row: Mapping[str, Any], expected_split: str, round_id: Optional[int] = None) -> None:
    image_id = s3_row.get("image_id")
    if expected_split not in EXPECTED_SPLITS:
        raise GTVerificationError(f"expected_split must be one of {EXPECTED_SPLITS}")
    if expected_split == "L":
        lr = s3_row.get("labeled_round")
        if s3_row.get("split") != "pool" or lr is None or round_id is None or int(lr) > int(round_id):
            raise GTVerificationError(f"{image_id}: not in L for round {round_id} "
                                      f"(split={s3_row.get('split')}, labeled_round={lr})")
    elif s3_row.get("split") != expected_split:
        raise GTVerificationError(f"{image_id}: S3 split {s3_row.get('split')!r} != {expected_split!r}")


def resolve_gt_path(s3_row: Mapping[str, Any], gt_root) -> Path:
    rel = s3_row.get("gt_path")
    if not isinstance(rel, str) or not rel:
        raise GTVerificationError(f"{s3_row.get('image_id')}: S3 has no gt_path")
    pure = PurePosixPath(rel.replace("\\", "/"))
    if pure.is_absolute() or ".." in pure.parts or (len(rel) > 1 and rel[1] == ":"):
        raise GTVerificationError(f"{s3_row.get('image_id')}: unsafe gt_path {rel!r}")
    root = Path(gt_root).resolve()
    path = (root / Path(*pure.parts)).resolve()
    if path != root and root not in path.parents:
        raise GTVerificationError(f"{s3_row.get('image_id')}: gt_path escapes gt_root")
    return path


def load_verified_gt(s3_row: Mapping[str, Any], gt_root, expected_split: str,
                     round_id: Optional[int] = None) -> Dict[str, Any]:
    check_scope(s3_row, expected_split, round_id)
    image_id = s3_row["image_id"]
    path = resolve_gt_path(s3_row, gt_root)
    if not path.is_file():
        raise GTVerificationError(f"{image_id}: GT file missing: {path}")
    want = s3_row.get("gt_sha256")
    got = sha256_file(path)
    if not want or got != want:
        raise GTVerificationError(f"{image_id}: GT sha256 mismatch (S3 {want}, file {got})")
    gt = json.loads(path.read_text(encoding="utf-8"))
    errors = sorted(_validator().iter_errors(gt), key=lambda e: list(e.path))
    if errors:
        raise GTVerificationError(f"{image_id}: GT schema: {errors[0].message}")
    for key in ("image_id", "image_width", "image_height"):
        if gt.get(key) != s3_row.get(key):
            raise GTVerificationError(f"{image_id}: GT {key}={gt.get(key)!r} != S3 {s3_row.get(key)!r}")
    return gt
