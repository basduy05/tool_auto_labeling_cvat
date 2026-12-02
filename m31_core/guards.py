"""Runtime schema and ground-truth rejection guards for online M31 inference."""

from __future__ import annotations

from typing import Any, Dict, Iterable, Tuple

FORBIDDEN_GT_KEYS: Tuple[str, ...] = (
    "ground_truth",
    "gt",
    "gt_boxes",
    "targets",
    "annotations_gt",
)


class GroundTruthForbiddenError(ValueError):
    """Raised when ground truth fields are supplied to online inference."""


def reject_ground_truth(payload: Any) -> None:
    """Fail closed if any ground-truth key is present at top level or nested prediction."""
    if not isinstance(payload, dict):
        return
    for key in FORBIDDEN_GT_KEYS:
        if key in payload and payload[key] is not None:
            raise GroundTruthForbiddenError(
                f"Online M31 inference rejects ground-truth field '{key}'."
            )
    pred = payload.get("prediction")
    if isinstance(pred, dict):
        for key in FORBIDDEN_GT_KEYS:
            if key in pred and pred[key] is not None:
                raise GroundTruthForbiddenError(
                    f"Online M31 inference rejects nested ground-truth field 'prediction.{key}'."
                )


def validate_normalized_prediction(pred: Dict[str, Any]) -> None:
    """Validate normalized prediction coordinates (xyxy original px) and confidence 0..1."""
    if not isinstance(pred, dict):
        raise ValueError("prediction must be a dictionary.")
    reject_ground_truth(pred)

    img_w = int(pred.get("image_width") or 0)
    img_h = int(pred.get("image_height") or 0)
    if img_w <= 0 or img_h <= 0:
        raise ValueError("image_width and image_height must be > 0.")

    for req_key in ("image_id", "model_requested", "model_resolved", "weights_sha256", "scope_id"):
        if not pred.get(req_key):
            raise ValueError(f"Missing required prediction field: '{req_key}'.")

    boxes = pred.get("boxes")
    if not isinstance(boxes, list):
        raise ValueError("prediction.boxes must be a list.")

    for idx, box in enumerate(boxes):
        xyxy = box.get("xyxy")
        if not isinstance(xyxy, (list, tuple)) or len(xyxy) != 4:
            raise ValueError(f"Box {idx} has invalid xyxy coordinates.")
        x1, y1, x2, y2 = [float(v) for v in xyxy]
        if not (0.0 <= x1 < x2 <= float(img_w) and 0.0 <= y1 < y2 <= float(img_h)):
            raise ValueError(
                f"Box {idx} xyxy={xyxy} violates image bounds {img_w}x{img_h}."
            )
        conf = float(box.get("confidence", -1.0))
        if not (0.0 <= conf <= 1.0):
            raise ValueError(f"Box {idx} confidence={conf} outside [0.0, 1.0].")
        if box.get("raw_immutable") is not True:
            raise ValueError(f"Box {idx} must set raw_immutable=True.")


def validate_inference_request(req: Dict[str, Any]) -> None:
    """Validate an online M31 inference request payload and reject GT."""
    if not isinstance(req, dict):
        raise ValueError("Request payload must be a JSON object.")
    reject_ground_truth(req)
    if not req.get("image_id"):
        raise ValueError("Missing required field 'image_id'.")
    pred = req.get("prediction")
    if pred is None:
        raise ValueError("Missing required field 'prediction'.")
    validate_normalized_prediction(pred)
