"""Independent M31 core package shared by AutoCVAT FastAPI and Batch CLI."""

from m31_core.estimator import estimate_and_route
from m31_core.evaluator import box_iou, evaluate_detections
from m31_core.exporter import (
    build_cvat_xml,
    export_with_existing_coco_converter,
    verify_coco_roundtrip,
    verify_cvat_xml_roundtrip,
)
from m31_core.guards import (
    FORBIDDEN_GT_KEYS,
    GroundTruthForbiddenError,
    reject_ground_truth,
    validate_inference_request,
    validate_normalized_prediction,
)

__all__ = [
    "FORBIDDEN_GT_KEYS",
    "GroundTruthForbiddenError",
    "box_iou",
    "build_cvat_xml",
    "estimate_and_route",
    "evaluate_detections",
    "export_with_existing_coco_converter",
    "reject_ground_truth",
    "validate_inference_request",
    "validate_normalized_prediction",
    "verify_coco_roundtrip",
    "verify_cvat_xml_roundtrip",
]
