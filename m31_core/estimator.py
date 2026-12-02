"""M31 heuristic baseline estimator & 3-way router (B0/B1 scaffold for T-05/T-09).

Emits outputs strictly conforming to m31/schema/m31_core_output.schema.json.
Never claims calibrated probabilities or Conformal 90% coverage before T-14.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from m31_core.guards import validate_normalized_prediction


def estimate_and_route(
    prediction: Dict[str, Any],
    *,
    t_keep: float = 0.70,
    t_drop: float = 0.30,
    policy_id: str = "heuristic_t05_v0",
    estimator_id: str = "heuristic_b0_t05",
    calibration_id: str = "uncalibrated",
    widget_bundle_sha256: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute heuristic quality score, edit-burden proxy, route, and QC flag."""
    validate_normalized_prediction(prediction)

    boxes = prediction["boxes"]
    supported_boxes = [b for b in boxes if b.get("in_supported_scope")]
    unsupported_boxes = [b for b in boxes if not b.get("in_supported_scope")]

    artifact_versions = {
        "detector_id": f"{prediction['model_resolved']}@{prediction['weights_sha256'][:12]}",
        "estimator_id": estimator_id,
        "calibration_id": calibration_id,
        "policy_id": policy_id,
        "schema_version": "m31.core_output.v1",
        "scope_id": prediction["scope_id"],
        "widget_bundle_sha256": widget_bundle_sha256,
    }

    if not supported_boxes:
        reasons = ["no_predictions"] if not boxes else ["no_supported_scope_predictions"]
        box_decisions = [
            {
                "box_id": b["box_id"],
                "action": "review",
                "p_tp_or_score": round(float(b["confidence"]), 6),
                "score_kind": "heuristic",
                "raw_preserved": True,
            }
            for b in boxes
        ]
        return {
            "schema_version": "m31.core_output.v1",
            "image_id": prediction["image_id"],
            "quality_score": None,
            "score_kind": "heuristic",
            "expected_edit_burden": 0.0,
            "estimated_n_gt_supported": 0.0,
            "interval": None,
            "interval_status": "uncalibrated",
            "route": "Manual",
            "qc_flag": True,
            "reasons": reasons,
            "box_decisions": box_decisions,
            "artifact_versions": artifact_versions,
        }

    confs = [float(b["confidence"]) for b in supported_boxes]
    mean_conf = sum(confs) / len(confs)
    quality_score = round(100.0 * mean_conf, 2)
    bhat = round(sum(1.0 - c for c in confs), 3)
    nhat = float(len(supported_boxes))

    box_decisions: List[Dict[str, Any]] = []
    keep_count = 0
    drop_count = 0
    review_count = 0
    for b in boxes:
        c = float(b["confidence"])
        if not b.get("in_supported_scope"):
            action = "review"
            review_count += 1
        elif c >= t_keep:
            action = "keep"
            keep_count += 1
        elif c <= t_drop:
            action = "drop_candidate"
            drop_count += 1
        else:
            action = "review"
            review_count += 1

        box_decisions.append(
            {
                "box_id": b["box_id"],
                "action": action,
                "p_tp_or_score": round(c, 6),
                "score_kind": "heuristic",
                "raw_preserved": True,
            }
        )

    reasons: List[str] = ["uncalibrated_heuristic_mode"]
    if unsupported_boxes:
        reasons.append("contains_unsupported_scope_classes")
    if prediction["scope_id"] == "coco7_bdd10_fallback":
        reasons.append("fallback_scope_manual_3_classes_required")

    if keep_count == len(supported_boxes) and review_count == 0 and drop_count == 0 and mean_conf >= 0.80:
        route = "Full-assisted"
    elif keep_count > 0:
        route = "Hybrid-assisted"
    else:
        route = "Manual"

    # Always flag QC when uncalibrated or unsupported classes / manual review exist.
    qc_flag = True

    return {
        "schema_version": "m31.core_output.v1",
        "image_id": prediction["image_id"],
        "quality_score": quality_score,
        "score_kind": "heuristic",
        "expected_edit_burden": bhat,
        "estimated_n_gt_supported": nhat,
        "interval": None,
        "interval_status": "uncalibrated",
        "route": route,
        "qc_flag": qc_flag,
        "reasons": reasons,
        "box_decisions": box_decisions,
        "artifact_versions": artifact_versions,
    }
