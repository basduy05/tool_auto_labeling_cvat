"""Shared entry point for T-09 heuristic rules AND T-15 R2 calibrated estimation + routing."""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import pickle
from typing import Any, Dict, Optional

import numpy as np

from m31_core.autoqc import geometry_features
from m31_core.baselines import metadata_signals
from m31_core.features import (
    attach_box_probs_to_image_features,
    extract_box_and_image_features,
    extract_image_quality_proxies,
    vectorize_dict_rows,
)
from m31_core.guards import GroundTruthForbiddenError, reject_ground_truth
from m31_core.router_rules import _strict_prediction, load_rules, route_prediction

ROOT_DIR = Path(__file__).resolve().parent.parent
_R2_BUNDLE_CACHE: Dict[str, Dict[str, Any]] = {}


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_widget_bundle_sha(root: Path) -> Optional[str]:
    manifest_p = root / "web_client" / "bundle_manifest.json"
    if not manifest_p.is_file():
        return None
    doc = json.loads(manifest_p.read_text(encoding="utf-8"))
    return doc.get("canonical_sha256_lf")


def _validate_r2_versions(bundle: Dict[str, Any]) -> None:
    """Reject incompatible artifacts, including explicit caller-supplied bundles."""
    try:
        rel, sel, cal, pol = (bundle[k] for k in
                              ('release_manifest', 'selection', 'calibration', 'policy'))
        estimator_ids = (rel['estimator_id'], sel['selected_candidate'],
                         cal['estimator_id'], pol['estimator_id'])
        detector_ids = (rel['detector_id'], sel['detector_id'], cal['detector_id'])
        if (not all(estimator_ids) or len(set(estimator_ids)) != 1
                or not all(detector_ids) or len(set(detector_ids)) != 1
                or rel['policy_id'] != pol['policy_id']
                or len({rel['calibration_id'], cal['calibration_id'], pol['calibration_id']}) != 1
                or not rel['scope_id'] or pol.get('qc_always_on') is not True):
            raise ValueError('R2 release artifact versions or QC policy mismatch')
        sha = sel['checkpoint_sha256']
        if (not isinstance(sha, str) or len(sha) != 64
                or any(c not in '0123456789abcdefABCDEF' for c in sha)
                or sha != cal['checkpoint_sha256']):
            raise ValueError('R2 release checkpoint identity mismatch')
        if cal.get('interval_status') == 'calibrated':
            q, n = cal['q'], cal['n_cal']
            if (isinstance(q, bool) or not isinstance(q, (int, float))
                    or not math.isfinite(q) or q < 0
                    or type(n) is not int or n < 300 or cal['alpha'] != 0.1
                    or cal['k_order_statistic'] != (9 * (n + 1) + 9) // 10):
                raise ValueError('R2 release calibration is invalid for declared C90 policy')
    except (KeyError, TypeError) as error:
        raise ValueError('R2 release identity/calibration metadata is incomplete') from error


def load_r2_release_bundle(
    root: Optional[Path] = None,
    *,
    verify_hashes: bool = True,
    use_cache: bool = True,
) -> Dict[str, Any]:
    """Load and checksum-verify frozen T-13/T-14 artifacts (fail-closed on hash mismatch)."""
    base = Path(root) if root is not None else ROOT_DIR
    cache_key = f"{base.resolve()}:{verify_hashes}"
    if use_cache and cache_key in _R2_BUNDLE_CACHE:
        return _R2_BUNDLE_CACHE[cache_key]

    rel_path = base / "reports" / "m31_t14" / "release_manifest.json"
    if not rel_path.is_file():
        raise FileNotFoundError(f"Missing R2 release manifest: {rel_path}")
    rel_manifest = json.loads(rel_path.read_text(encoding="utf-8"))

    if verify_hashes:
        for rel_file, expected_sha in rel_manifest.get("artifact_sha256", {}).items():
            fp = base / rel_file
            if not fp.is_file():
                raise FileNotFoundError(f"Missing frozen artifact '{rel_file}' declared in release_manifest.json")
            actual = _file_sha256(fp)
            if actual.lower() != str(expected_sha).lower():
                raise ValueError(f"Checksum mismatch on frozen artifact '{rel_file}': expected {expected_sha}, got {actual}")

    selection = json.loads((base / "reports" / "m31_t13" / "selection.json").read_text(encoding="utf-8"))
    calibration = json.loads((base / "reports" / "m31_t14" / "calibration.json").read_text(encoding="utf-8"))
    policy = json.loads((base / "configs" / "policy_v1.json").read_text(encoding="utf-8"))

    artifact = None
    if selection.get("model_mode") != "rules":
        with (base / "reports" / "m31_t13" / "estimator.pkl").open("rb") as pf:
            artifact = pickle.load(pf)

    bundle = {
        "release_manifest": rel_manifest,
        "selection": selection,
        "calibration": calibration,
        "policy": policy,
        "artifact": artifact,
        "calibration_sha256": _file_sha256(base / "reports" / "m31_t14" / "calibration.json"),
        "policy_sha256": _file_sha256(base / "configs" / "policy_v1.json"),
        "widget_bundle_sha256": _load_widget_bundle_sha(base),
    }
    _validate_r2_versions(bundle)
    if use_cache:
        _R2_BUNDLE_CACHE[cache_key] = bundle
    return bundle


def compute_r2_cache_key(prediction: Dict[str, Any], bundle: Dict[str, Any], widget_bundle_sha256: Optional[str] = None) -> str:
    """Compute cache invalidation key covering all locked model/artifact/widget/image hashes."""
    rel = bundle["release_manifest"]
    payload = {
        "image_hash": prediction.get("image_hash"),
        "weights_sha256": prediction.get("weights_sha256"),
        "scope_id": prediction.get("scope_id"),
        "inference_config": prediction.get("inference_config"),
        "detector_id": rel.get("detector_id"),
        "estimator_id": rel.get("estimator_id"),
        "calibration_id": rel.get("calibration_id"),
        "policy_id": rel.get("policy_id"),
        "calibration_sha256": bundle.get("calibration_sha256"),
        "policy_sha256": bundle.get("policy_sha256"),
        "widget_bundle_sha256": widget_bundle_sha256 or bundle.get("widget_bundle_sha256"),
        "schema_version": "m31.core_output.v1",
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _route_r2_bundle(
    prediction: Any,
    *,
    bundle: Dict[str, Any],
    image_metadata: Any = None,
    image_stats: Optional[Dict[str, float]] = None,
    image_bgr: Any = None,
    widget_bundle_sha256: Optional[str] = None,
    input_reasons: Optional[list[str]] = None,
) -> Dict[str, Any]:
    reject_ground_truth(prediction)
    reject_ground_truth(image_metadata)
    _validate_r2_versions(bundle)

    sel = bundle["selection"]
    cal = bundle["calibration"]
    pol = bundle["policy"]
    artifact = bundle["artifact"]
    widget_sha = widget_bundle_sha256 if widget_bundle_sha256 is not None else bundle.get("widget_bundle_sha256")
    pred = prediction if isinstance(prediction, dict) else {}
    image_id = pred.get("image_id") if isinstance(pred.get("image_id"), str) and pred["image_id"] else "invalid-input"

    is_ml = sel.get("model_mode") != "rules" and artifact is not None
    is_cal = cal.get("interval_status") == "calibrated" and cal.get("q") is not None
    # Split conformal calibrates B_full intervals, not the box classifier's probabilities.
    base_score_kind = "ml_uncalibrated" if is_ml else "heuristic"

    versions = {
        "detector_id": f"{pred.get('model_resolved', 'unknown')}@{str(pred.get('weights_sha256', ''))[:12]}",
        "estimator_id": sel["selected_candidate"],
        "calibration_id": cal["calibration_id"] if is_cal else "uncalibrated",
        "policy_id": pol["policy_id"],
        "schema_version": "m31.core_output.v1",
        "scope_id": str(pred.get("scope_id", "unknown")),
        "widget_bundle_sha256": widget_sha,
        "calibration_sha256": bundle["calibration_sha256"],
        "policy_sha256": bundle["policy_sha256"],
        "cache_key": compute_r2_cache_key(pred, bundle, widget_sha) if isinstance(pred, dict) else None,
    }
    out: Dict[str, Any] = {
        "schema_version": "m31.core_output.v1",
        "image_id": image_id,
        "quality_score": None,
        "score_kind": base_score_kind,
        "expected_edit_burden": None,
        "estimated_n_gt_supported": None,
        "interval": None,
        "interval_status": "unavailable",
        "route": "Manual",
        "qc_flag": True,
        "reasons": [],
        "box_decisions": [],
        "artifact_versions": versions,
    }
    try:
        _strict_prediction(prediction)
    except GroundTruthForbiddenError:
        raise
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        out["reasons"] = ["invalid_input", "effort_unavailable"]
        return out

    boxes = prediction["boxes"]
    if (prediction['model_resolved'] != sel['detector_id']
            or prediction['weights_sha256'] != sel['checkpoint_sha256']
            or prediction['scope_id'] != bundle['release_manifest']['scope_id']):
        out['reasons'] = ['release_detector_or_scope_mismatch', 'effort_unavailable']
        out['box_decisions'] = [
            {'box_id': box['box_id'], 'action': 'review', 'p_tp_or_score': None,
             'score_kind': base_score_kind, 'raw_preserved': True} for box in boxes]
        return out
    supported = [b for b in boxes if b["in_supported_scope"]]
    if not supported:
        out["reasons"] = ["no_predictions"] if not boxes else ["no_supported_scope_predictions"]
        out["box_decisions"] = [
            {
                "box_id": b["box_id"],
                "action": "review",
                "p_tp_or_score": None,
                "score_kind": base_score_kind,
                "raw_preserved": True,
            }
            for b in boxes
        ]
        return out

    if is_ml and not is_cal:
        out['reasons'] = ['release_calibration_unavailable', 'effort_unavailable']
        out['box_decisions'] = [
            {'box_id': box['box_id'], 'action': 'review', 'p_tp_or_score': None,
             'score_kind': base_score_kind, 'raw_preserved': True} for box in boxes]
        return out

    if not is_ml:
        # Delegate to B1 rules if R2 selection fell back to rules, then annotate versions
        rules_cfg = load_rules()
        rules_cfg["policy_id"] = pol["policy_id"]
        res = route_prediction(
            prediction,
            image_metadata=image_metadata,
            baseline="B1",
            rules=rules_cfg,
            widget_bundle_sha256=widget_sha,
            input_reasons=input_reasons,
        )
        res["artifact_versions"] = versions
        return res

    rules_shim = {
        "autoqc": pol["autoqc"],
        "metadata": pol["metadata"],
    }
    px = image_stats if image_stats is not None else extract_image_quality_proxies(image_bgr)
    box_feats, img_feats = extract_box_and_image_features(
        prediction,
        rules=rules_shim,
        image_stats=px,
        image_metadata=image_metadata,
    )
    qc = geometry_features(prediction, rules_shim)
    meta = metadata_signals(image_metadata, rules_shim)

    X_all = vectorize_dict_rows(box_feats, artifact["box_features"])
    raw_probs = np.asarray(artifact["box_classifier"].predict_proba(X_all), dtype=float)
    if (raw_probs.shape != (len(boxes), 2) or not np.isfinite(raw_probs).all()
            or (raw_probs < 0).any() or (raw_probs > 1).any()
            or not np.allclose(raw_probs.sum(axis=1), 1.0, atol=1e-6)):
        raise ValueError('Nonfinite or invalid R2 box probabilities')
    probs = raw_probs[:, 1].tolist()
    supp_probs = [p for b, p in zip(boxes, probs) if b["in_supported_scope"]]

    full_img = attach_box_probs_to_image_features(img_feats, supp_probs)
    X_img = vectorize_dict_rows([full_img], artifact["image_features"])
    raw_b_hat = float(artifact["reg_b_full"].predict(X_img)[0])
    raw_n_hat = float(artifact["reg_n_gt"].predict(X_img)[0])
    if not math.isfinite(raw_b_hat) or not math.isfinite(raw_n_hat):
        raise ValueError('Nonfinite R2 image prediction')
    b_hat, n_hat = max(0.0, raw_b_hat), max(0.0, raw_n_hat)

    q_val = float(cal["q"]) if is_cal else None
    if is_cal and q_val is not None:
        b_lower = max(0.0, b_hat - q_val)
        b_upper = b_hat + q_val
        out["interval"] = [round(b_lower, 6), round(b_upper, 6)]
        out["interval_status"] = "calibrated"
    else:
        b_upper = None
        out["interval_status"] = "uncalibrated"

    out["quality_score"] = round(100.0 * float(np.mean(supp_probs)), 6)
    out["expected_edit_burden"] = round(b_hat, 6)
    out["estimated_n_gt_supported"] = round(n_hat, 6)

    reasons: list[str] = [f"policy:{pol['policy_id']}", f"estimator:{sel['selected_candidate']}"]
    reasons.extend(input_reasons or [])
    reasons.extend(meta["reasons"])
    reasons.extend(meta["review_reasons"])

    thr = pol["confidence_thresholds"]
    for box, p_tp in zip(boxes, probs):
        bid = box["box_id"]
        flags = qc["boxes"][bid]["flags"]
        if not box["in_supported_scope"]:
            action = "review"
            reasons.append("unsupported_scope_class:" + box["class_canonical"])
        elif flags:
            action = "review"
            reasons.extend("autoqc:" + bid + ":" + flag for flag in flags)
        elif p_tp >= thr["keep_min"]:
            action = "keep"
        elif p_tp <= thr["drop_max"]:
            action = "drop_candidate"
        else:
            action = "review"
        out["box_decisions"].append(
            {
                "box_id": bid,
                "action": action,
                "p_tp_or_score": round(float(p_tp), 6),
                "score_kind": base_score_kind,
                "raw_preserved": True,
            }
        )

    if prediction["scope_id"] == "coco7_bdd10_fallback":
        reasons.append("fallback_scope_manual_3_classes_required")

    if meta["valid"] and not input_reasons:
        actions = [d["action"] for d in out["box_decisions"]]
        adverse = bool(meta["review_reasons"])
        conformal_ok = b_upper is not None and n_hat > 0 and b_upper <= float(thr["full_b_upper_alpha"]) * n_hat
        if (
            all(a == "keep" for a in actions)
            and out["quality_score"] >= 100.0 * float(thr["full_mean_min"])
            and not adverse
            and prediction["scope_id"] == "bdd10"
            and conformal_ok
        ):
            out["route"] = "Full-assisted"
        elif "keep" in actions:
            out["route"] = "Hybrid-assisted"
    else:
        for dec in out["box_decisions"]:
            dec["action"] = "review"

    out["reasons"] = list(dict.fromkeys(reasons))
    return out


def estimate_and_route(
    prediction: Dict[str, Any],
    *,
    image_metadata: Optional[Dict[str, Any]] = None,
    baseline: Optional[str] = None,
    rules: Optional[Dict[str, Any]] = None,
    t_keep: Optional[float] = None,
    t_drop: Optional[float] = None,
    policy_id: Optional[str] = None,
    estimator_id: Optional[str] = None,
    calibration_id: str = "uncalibrated",
    widget_bundle_sha256: Optional[str] = None,
    input_reasons: Optional[list[str]] = None,
    image_stats: Optional[Dict[str, float]] = None,
    image_bgr: Any = None,
    release_bundle: Optional[Dict[str, Any]] = None,
    estimator: Any = None,
) -> Dict[str, Any]:
    if estimator is not None:
        if baseline is not None or estimator_id is not None or release_bundle is not None:
            raise ValueError("Choose a pinned estimator or an explicit heuristic baseline/ID, not both")
        if calibration_id != "uncalibrated":
            raise ValueError("T-09 cannot claim calibrated intervals")
        config = deepcopy(rules) if rules is not None else load_rules()
        if t_keep is not None:
            config["confidence"]["keep_min"] = t_keep
        if t_drop is not None:
            config["confidence"]["drop_max"] = t_drop
        if policy_id is not None:
            config["policy_id"] = policy_id
        return estimator.audit(
            prediction,
            image_metadata=image_metadata,
            rules=config,
            input_reasons=input_reasons,
            widget_bundle_sha256=widget_bundle_sha256,
        )

    if release_bundle is not None or (isinstance(baseline, str) and baseline.lower() in ("r2", "ml")):
        bundle = release_bundle if release_bundle is not None else load_r2_release_bundle()
        return _route_r2_bundle(
            prediction,
            bundle=bundle,
            image_metadata=image_metadata,
            image_stats=image_stats,
            image_bgr=image_bgr,
            widget_bundle_sha256=widget_bundle_sha256,
            input_reasons=input_reasons,
        )

    if calibration_id != "uncalibrated":
        raise ValueError("T-09 cannot claim calibrated intervals")
    config = deepcopy(rules) if rules is not None else load_rules()
    if t_keep is not None:
        config["confidence"]["keep_min"] = t_keep
    if t_drop is not None:
        config["confidence"]["drop_max"] = t_drop
    if policy_id is not None:
        config["policy_id"] = policy_id
    out = route_prediction(
        prediction,
        image_metadata=image_metadata,
        baseline=baseline,
        rules=config,
        widget_bundle_sha256=widget_bundle_sha256,
        input_reasons=input_reasons,
    )
    if estimator_id is not None:
        out["artifact_versions"]["estimator_id"] = estimator_id
    return out
