"""Compatibility entry point for T-09 B0/B1 and the shared rule router."""
from __future__ import annotations
from copy import deepcopy
from typing import Any, Dict, Optional
from m31_core.router_rules import load_rules, route_prediction


def estimate_and_route(
    prediction: Dict[str, Any], *, image_metadata: Optional[Dict[str, Any]] = None,
    baseline: Optional[str] = None, rules: Optional[Dict[str, Any]] = None,
    t_keep: Optional[float] = None, t_drop: Optional[float] = None,
    policy_id: Optional[str] = None, estimator_id: Optional[str] = None,
    calibration_id: str = 'uncalibrated', widget_bundle_sha256: Optional[str] = None,
    input_reasons: Optional[list[str]] = None,
    estimator: Any = None,
) -> Dict[str, Any]:
    if calibration_id != 'uncalibrated':
        raise ValueError('T-09 cannot claim calibrated intervals')
    config = deepcopy(rules) if rules is not None else load_rules()
    if t_keep is not None: config['confidence']['keep_min'] = t_keep
    if t_drop is not None: config['confidence']['drop_max'] = t_drop
    if policy_id is not None: config['policy_id'] = policy_id
    if estimator is not None:
        if baseline is not None or estimator_id is not None:
            raise ValueError('Choose a pinned estimator or an explicit heuristic baseline/ID, not both')
        return estimator.audit(prediction, image_metadata=image_metadata, rules=config,
                               input_reasons=input_reasons, widget_bundle_sha256=widget_bundle_sha256)
    out = route_prediction(prediction, image_metadata=image_metadata, baseline=baseline,
                           rules=config, widget_bundle_sha256=widget_bundle_sha256,
                           input_reasons=input_reasons)
    if estimator_id is not None: out['artifact_versions']['estimator_id'] = estimator_id
    return out
