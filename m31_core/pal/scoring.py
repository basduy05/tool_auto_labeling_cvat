"""Score S1 records with an already-fitted CLC (clc_params.json). No GT, no S3/S4 needed.

Shared by the endpoint /m31/pal/score and tools/pal_score.py, so both give identical numbers to
the S2 rows written by tools/pal_select.py for the same model:
    p_tp per box, lius = binary entropy (nats), difficulty = max lius,
    quality_score = 100 * mean(p_tp), expected_fp = sum(1 - p_tp).
"""
import json
from pathlib import Path
from typing import Any, Dict, Mapping

from m31_core.guards import reject_ground_truth
from m31_core.pal import lius as L

SCORE_SCHEMA = "m31.pal.score.v1"
REASON_COUNT_MISSING = "PAL_PRE_NMS_COUNT_MISSING"
REASON_NO_BOXES = "PAL_NO_BOXES"


class ScoringInputError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def load_clc(params_path) -> L.CLCModel:
    """clc_params.json -> CLCModel; refuses a file whose estimator_id does not match its numbers."""
    try:
        params = json.loads(Path(params_path).read_text(encoding="utf-8"))
        model = L.CLCModel.from_params(params)
    except (ValueError, KeyError, TypeError) as exc:
        raise ScoringInputError("PAL_BAD_CLC_PARAMS", f"{type(exc).__name__}: {exc}") from exc
    if params.get("estimator_id") and params["estimator_id"] != model.estimator_id:
        raise ScoringInputError("PAL_BAD_CLC_PARAMS", "estimator_id does not match the parameters")
    return model


def validate_record(record: Any) -> Dict[str, Any]:
    """Minimal S1 checks needed to score; GT anywhere in the record is refused."""
    if not isinstance(record, dict):
        raise ScoringInputError("PAL_BAD_RECORD", "record must be an S1 image object")
    reject_ground_truth(record)  # raises GroundTruthForbiddenError
    image_id = record.get("image_id")
    if not isinstance(image_id, str) or not image_id:
        raise ScoringInputError("PAL_BAD_RECORD", "record.image_id is required")
    boxes = record.get("boxes")
    if not isinstance(boxes, list):
        raise ScoringInputError("PAL_BAD_RECORD", f"{image_id}: boxes must be a list (may be empty)")
    seen = set()
    for i, b in enumerate(boxes):
        if not isinstance(b, dict):
            raise ScoringInputError("PAL_BAD_RECORD", f"{image_id}: box {i} must be an object")
        bid, cls, conf = b.get("box_id"), b.get("class_name"), b.get("conf")
        if not isinstance(bid, str) or not bid or bid in seen:
            raise ScoringInputError("PAL_BAD_RECORD", f"{image_id}: box {i}: box_id missing or duplicated")
        seen.add(bid)
        if not isinstance(cls, str) or not cls:
            raise ScoringInputError("PAL_BAD_RECORD", f"{image_id}/{bid}: class_name required")
        if isinstance(conf, bool) or not isinstance(conf, (int, float)) or not 0.0 <= conf <= 1.0:
            raise ScoringInputError("PAL_BAD_RECORD", f"{image_id}/{bid}: conf must be in [0, 1]")
        cnt = b.get("pre_nms_count")
        if cnt is not None and (isinstance(cnt, bool) or not isinstance(cnt, int) or cnt < 0):
            raise ScoringInputError("PAL_BAD_RECORD", f"{image_id}/{bid}: pre_nms_count must be int >= 0 or null")
    return record


def score_record(model: L.CLCModel, record: Mapping[str, Any]) -> Dict[str, Any]:
    """One S1 record -> score row (same null rules as S2)."""
    record = validate_record(record)
    base = {"schema_version": SCORE_SCHEMA, "image_id": record["image_id"],
            "estimator_id": model.estimator_id, "feature_mode": model.feature_mode,
            "round_id": model.round_id, "calibration_status": "uncalibrated"}
    # Zero-box images are scored as [] (as in S2): difficulty/quality null, expected_fp 0.
    if record["boxes"] and not L.record_scorable(record, model.feature_mode):
        return {**base, "assessment_status": "unavailable", "difficulty": None, "quality_score": None,
                "expected_fp": None, "per_class": {}, "boxes": [], "reasons": [REASON_COUNT_MISSING]}
    scores = L.score_lius([record], model)[record["image_id"]]
    agg = L.aggregate_image({record["image_id"]: scores})[record["image_id"]]
    reasons = sorted({r for b in scores for r in b["reasons"]} | ({REASON_NO_BOXES} if not scores else set()))
    return {**base, "assessment_status": "ok", "difficulty": agg["lius"], **L.quality_fields(scores),
            "per_class": agg["per_class"], "boxes": scores, "reasons": reasons}
