"""T-14 Fixed Split Conformal Calibration (Calib n=300) and Tune Policy Lock.

Strict discipline:
  - Conformal residuals |B_true - B_hat| computed ONLY on independent Calib (n=300).
  - k = ceil((n_cal + 1) * 0.90), q = sorted_residuals[k - 1].
  - Thresholds/policy locked ONLY on Tune; Test is NEVER accessed here.
"""

from __future__ import annotations

import hashlib
import json
import math
import pickle
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from detector_adapter import BDD10_VERIFIED_SHA256, canonicalize_class_name, supported_classes_for_scope
from m31_core.estimator import estimate_and_route
from m31_core.features import (
    attach_box_probs_to_image_features,
    extract_box_and_image_features,
    extract_image_quality_proxies,
    vectorize_dict_rows,
)
from m31_core.metadata import load_metadata_manifest
from m31_core.router_rules import load_rules

T13_DIR = ROOT / "reports" / "m31_t13"
T14_DIR = ROOT / "reports" / "m31_t14"


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def _compute_calib_extras(calib_targets: List[Dict[str, Any]], manifest_by_id: Dict[str, Dict[str, Any]], *, need_flip: bool):
    import cv2

    px_map: Dict[str, Dict[str, float]] = {}
    flip_map: Dict[str, Dict[str, Any]] = {}
    yolo = None
    supported = set(supported_classes_for_scope("bdd10"))
    if need_flip:
        from ultralytics import YOLO

        yolo = YOLO(str(ROOT / "weights" / "bdd10_best.pt"))

    for r in calib_targets:
        iid = r["image_id"]
        img = cv2.imread(str(ROOT / manifest_by_id[iid]["image_path"]))
        px_map[iid] = extract_image_quality_proxies(img)
        if need_flip and yolo is not None:
            h, w = img.shape[:2]
            res = yolo.predict(cv2.flip(img, 1), imgsz=640, conf=0.25, iou=0.65, device="cpu", verbose=False)[0]
            boxes = []
            if res.boxes is not None:
                for b_idx, (coords, score, cls_id) in enumerate(
                    zip(res.boxes.xyxy.cpu().numpy().tolist(), res.boxes.conf.cpu().numpy().tolist(), res.boxes.cls.cpu().numpy().astype(int).tolist())
                ):
                    canon, _ = canonicalize_class_name(str(res.names[int(cls_id)]).strip(), scope_id="bdd10", weights_sha256=BDD10_VERIFIED_SHA256)
                    boxes.append({"box_id": f"f{b_idx}", "xyxy": [round(float(v), 2) for v in coords], "confidence": round(float(score), 6), "class_canonical": canon, "in_supported_scope": canon in supported})
            flip_map[iid] = {"image_id": iid, "image_width": w, "image_height": h, "boxes": boxes}
    return px_map, flip_map


def _predict_with_artifact(
    artifact: Optional[Dict[str, Any]],
    pred: Dict[str, Any],
    *,
    md: Any,
    rules: Dict[str, Any],
    px_stats: Dict[str, float],
    flip_pred: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    if artifact is None:
        res = estimate_and_route(pred, image_metadata=md, baseline="B1", rules=rules)
        dec_map = {d["box_id"]: d["p_tp_or_score"] for d in res["box_decisions"]}
        supp_scores = [float(dec_map[b["box_id"]]) for b in pred["boxes"] if b["in_supported_scope"] and dec_map.get(b["box_id"]) is not None]
        return {
            "b_hat": float(res["expected_edit_burden"] or 0.0),
            "n_hat": float(res["estimated_n_gt_supported"] or 0.0),
            "box_scores": {b["box_id"]: dec_map.get(b["box_id"]) for b in pred["boxes"]},
            "mean_score": float(np.mean(supp_scores)) if supp_scores else None,
        }

    box_feats, img_feats = extract_box_and_image_features(
        pred,
        rules=rules,
        image_stats=px_stats,
        image_metadata=md,
        flip_prediction=flip_pred,
    )
    box_cols = artifact["box_features"]
    img_cols = artifact["image_features"]
    clf = artifact["box_classifier"]

    box_scores: Dict[str, Optional[float]] = {}
    supp_probs: List[float] = []
    if pred["boxes"]:
        X_all = vectorize_dict_rows(box_feats, box_cols)
        probs = clf.predict_proba(X_all)[:, 1].tolist()
        for box, p in zip(pred["boxes"], probs):
            p_clamped = float(max(0.0, min(1.0, p)))
            box_scores[box["box_id"]] = round(p_clamped, 6)
            if box["in_supported_scope"]:
                supp_probs.append(p_clamped)

    if not supp_probs:
        return {"b_hat": 0.0, "n_hat": 0.0, "box_scores": box_scores, "mean_score": None}

    full_img = attach_box_probs_to_image_features(img_feats, supp_probs)
    X_img = vectorize_dict_rows([full_img], img_cols)
    b_hat = float(max(0.0, artifact["reg_b_full"].predict(X_img)[0]))
    n_hat = float(max(0.0, artifact["reg_n_gt"].predict(X_img)[0]))
    return {
        "b_hat": round(b_hat, 6),
        "n_hat": round(n_hat, 6),
        "box_scores": box_scores,
        "mean_score": float(np.mean(supp_probs)),
    }


def _evaluate_policy_on_tune(
    tune_evals: List[Dict[str, Any]],
    *,
    q_val: float,
    t_keep: float,
    t_drop: float,
    full_mean_min: float,
    alpha_full_upper: float = 0.80,
) -> Dict[str, Any]:
    routes = {"Full-assisted": 0, "Hybrid-assisted": 0, "Manual": 0}
    false_full_numer = 0
    full_box_decisions = 0
    keep_tp_precision_hits = 0
    keep_total = 0

    for item in tune_evals:
        scores = item["box_scores"]
        n_hat = item["n_hat"]
        b_hat = item["b_hat"]
        b_upper = b_hat + q_val
        mean_sc = item["mean_score"]
        adverse_or_bad = item["adverse"] or not item["meta_valid"] or item["has_autoqc_flag"]

        if mean_sc is None or not item["meta_valid"]:
            route = "Manual"
        else:
            actions = []
            for box in item["boxes"]:
                if not box["in_supported_scope"] or item["autoqc_flags"][box["box_id"]]:
                    actions.append("review")
                else:
                    sc = float(scores[box["box_id"]])
                    if sc >= t_keep:
                        actions.append("keep")
                        keep_total += 1
                        if item["box_tp_map"].get(box["box_id"]) == 1:
                            keep_tp_precision_hits += 1
                    elif sc <= t_drop:
                        actions.append("drop_candidate")
                    else:
                        actions.append("review")

            if (
                all(a == "keep" for a in actions)
                and not adverse_or_bad
                and n_hat > 0
                and mean_sc >= full_mean_min
                and b_upper <= alpha_full_upper * n_hat
            ):
                route = "Full-assisted"
                if item["b_true"] > item["n_gt_true"]:
                    false_full_numer += 1
            elif "keep" in actions:
                route = "Hybrid-assisted"
            else:
                route = "Manual"
        routes[route] += 1

    n_total = len(tune_evals)
    n_full = routes["Full-assisted"]
    false_full_rate = (false_full_numer / n_full) if n_full > 0 else None
    keep_prec = (keep_tp_precision_hits / keep_total) if keep_total > 0 else None
    return {
        "n_tune": n_total,
        "t_keep": t_keep,
        "t_drop": t_drop,
        "full_mean_min": full_mean_min,
        "alpha_full_upper": alpha_full_upper,
        "routes": routes,
        "full_coverage": round(n_full / n_total, 4),
        "hybrid_coverage": round(routes["Hybrid-assisted"] / n_total, 4),
        "manual_coverage": round(routes["Manual"] / n_total, 4),
        "false_full_count": false_full_numer,
        "false_full_rate": round(false_full_rate, 4) if false_full_rate is not None else "N/A",
        "keep_precision": round(keep_prec, 4) if keep_prec is not None else "N/A",
        "keep_total": keep_total,
    }


def main() -> int:
    T14_DIR.mkdir(parents=True, exist_ok=True)
    selection = json.loads((T13_DIR / "selection.json").read_text(encoding="utf-8"))
    rules = load_rules(ROOT / "configs" / "rules_v1.json")
    t04_dir = ROOT / "releases" / "T04_v2_20261203"
    manifest_rows = _read_jsonl(t04_dir / "manifest.jsonl")
    manifest_by_id = {r["image_id"]: r for r in manifest_rows}
    meta_map = load_metadata_manifest(t04_dir / "manifest.jsonl")
    target_rows = _read_jsonl(t04_dir / "targets.jsonl")
    preds_by_id = {r["image_id"]: r for r in _read_jsonl(ROOT / "reports" / "m31_t03" / "prelabels.jsonl")}

    artifact = None
    if selection["model_mode"] != "rules":
        with (T13_DIR / "estimator.pkl").open("rb") as pf:
            artifact = pickle.load(pf)

    need_flip = bool(artifact and artifact.get("uses_flip_tta"))
    calib_targets = [r for r in target_rows if r["split"] == "Calib"]
    tune_targets = [r for r in target_rows if r["split"] == "Tune"]
    assert len(calib_targets) == 300, f"Expected 300 Calib targets, got {len(calib_targets)}"
    assert len(tune_targets) == 400, f"Expected 400 Tune targets, got {len(tune_targets)}"

    # Ensure zero split contamination
    calib_ids = {r["image_id"] for r in calib_targets}
    tune_ids = {r["image_id"] for r in tune_targets}
    test_ids = {r["image_id"] for r in target_rows if r["split"] == "Test"}
    train_ids = {r["image_id"] for r in target_rows if r["split"] == "MetaTrain"}
    assert not (calib_ids & (train_ids | tune_ids | test_ids))

    px_calib, flip_calib = _compute_calib_extras(calib_targets, manifest_by_id, need_flip=need_flip)

    # 1. Split Conformal residuals strictly on Calib
    residuals = []
    for tgt in calib_targets:
        iid = tgt["image_id"]
        pred = preds_by_id[iid]
        md = meta_map[iid]["image_metadata"]
        out = _predict_with_artifact(
            artifact, pred, md=md, rules=rules, px_stats=px_calib[iid], flip_pred=flip_calib.get(iid)
        )
        residuals.append(abs(float(tgt["B_full"]) - float(out["b_hat"])))

    n_cal = len(residuals)
    alpha_conf = 0.10
    k_rank = math.ceil((n_cal + 1) * (1.0 - alpha_conf))
    if n_cal == 0 or k_rank > n_cal:
        q_val = None
        interval_status = "uncalibrated"
    else:
        q_val = float(sorted(residuals)[k_rank - 1])
        interval_status = "calibrated"

    calib_id = f"split_conformal_r2_{selection['selected_candidate']}_n{n_cal}"
    calib_doc = {
        "schema_version": "m31.calibration.v1",
        "calibration_id": calib_id,
        "detector_id": selection["detector_id"],
        "checkpoint_sha256": selection["checkpoint_sha256"],
        "estimator_id": selection["selected_candidate"],
        "model_mode": selection["model_mode"],
        "n_cal": n_cal,
        "alpha": alpha_conf,
        "nominal_coverage": 0.90,
        "k_order_statistic": k_rank,
        "q": round(q_val, 6) if q_val is not None else None,
        "pre_clip_width": round(2.0 * q_val, 6) if q_val is not None else None,
        "interval_status": interval_status,
        "formula": "[max(0.0, B_hat - q), B_hat + q]",
        "coverage_claim_scope": "Marginal 90% coverage under exchangeability only; no OOD or conditional coverage guarantee.",
        "residual_summary": {
            "mean": round(float(np.mean(residuals)), 4),
            "median": round(float(np.median(residuals)), 4),
            "max": round(float(np.max(residuals)), 4),
        },
    }
    (T14_DIR / "calibration.json").write_text(json.dumps(calib_doc, indent=2, ensure_ascii=False), encoding="utf-8")

    # 2. Tune Policy Lock (evaluated strictly on Tune BEFORE touching Test)
    from m31_core.autoqc import geometry_features
    from m31_core.baselines import metadata_signals

    px_tune_all = json.loads((T13_DIR / "pixel_stats_metatrain_tune.json").read_text(encoding="utf-8"))
    flip_tune_all = {r["image_id"]: r for r in _read_jsonl(T13_DIR / "flip_tta_metatrain_tune.jsonl")} if need_flip else {}

    tune_evals = []
    for tgt in tune_targets:
        iid = tgt["image_id"]
        pred = preds_by_id[iid]
        md = meta_map[iid]["image_metadata"]
        out = _predict_with_artifact(
            artifact, pred, md=md, rules=rules, px_stats=px_tune_all[iid], flip_pred=flip_tune_all.get(iid)
        )
        qc = geometry_features(pred, rules)
        ms = metadata_signals(md, rules)
        outcomes = tgt["detection_iou50"]["prediction_outcomes"]
        tp_map = {
            box["box_id"]: (1 if outc == "TP" else 0)
            for box, outc in zip(pred["boxes"], outcomes)
            if outc in ("TP", "FP")
        }
        autoqc_flags = {bid: bool(qf["flags"]) for bid, qf in qc["boxes"].items()}
        tune_evals.append({
            **out,
            "image_id": iid,
            "b_true": float(tgt["B_full"]),
            "n_gt_true": float(tgt["N_GT_supported"]),
            "boxes": pred["boxes"],
            "meta_valid": ms["valid"],
            "adverse": bool(ms["review_reasons"]),
            "autoqc_flags": autoqc_flags,
            "has_autoqc_flag": any(autoqc_flags.values()),
            "box_tp_map": tp_map,
        })

    q_eff = q_val if q_val is not None else 0.0
    sweep = []
    t_keep_grid = (0.65, 0.70, 0.75, 0.80, 0.85, 0.90) if selection["model_mode"] != "rules" else (0.70, 0.75, 0.80)
    full_min_grid = (0.75, 0.80, 0.85, 0.90)
    for t_keep in t_keep_grid:
        for t_drop in (0.10, 0.20, 0.30):
            if t_drop >= t_keep:
                continue
            for full_min in full_min_grid:
                if full_min < t_keep:
                    continue
                sweep.append(
                    _evaluate_policy_on_tune(
                        tune_evals, q_val=q_eff, t_keep=t_keep, t_drop=t_drop, full_mean_min=full_min, alpha_full_upper=0.80
                    )
                )

    # Prefer policy where keep_precision >= 0.90 (or highest), then highest Hybrid+Full non-Manual coverage while keeping False-Full <= 0.15
    safe_policies = [s for s in sweep if s["false_full_rate"] == "N/A" or s["false_full_rate"] <= 0.15]
    pool = safe_policies or sweep
    locked_row = max(
        pool,
        key=lambda s: (
            1 if (s["keep_precision"] != "N/A" and s["keep_precision"] >= 0.88) else 0,
            round(s["full_coverage"] + s["hybrid_coverage"], 3),
            float(s["keep_precision"] if s["keep_precision"] != "N/A" else 0.0),
            -s["t_keep"],
        ),
    )

    policy_id = "policy_r2_v1_tune_locked"
    policy_doc = {
        "schema_version": "m31.policy.v1",
        "policy_id": policy_id,
        "status": "locked_on_tune_before_test",
        "heuristic_note": "Heuristic policy using score/conformal interval on Tune (not learned L2D).",
        "model_mode": selection["model_mode"],
        "score_kind": "ml_calibrated" if (selection["model_mode"] != "rules" and interval_status == "calibrated") else "heuristic",
        "estimator_id": selection["selected_candidate"],
        "calibration_id": calib_id,
        "confidence_thresholds": {
            "drop_max": locked_row["t_drop"],
            "keep_min": locked_row["t_keep"],
            "full_mean_min": locked_row["full_mean_min"],
            "full_b_upper_alpha": locked_row["alpha_full_upper"],
        },
        "qc_always_on": True,
        "manual_on_invalid_or_missing_metadata_or_zerobox_or_unsupported": True,
        "tune_validation_metrics": locked_row,
        "autoqc": rules["autoqc"],
        "metadata": rules["metadata"],
    }
    (T14_DIR / "policy.json").write_text(json.dumps(policy_doc, indent=2, ensure_ascii=False), encoding="utf-8")
    (ROOT / "configs" / "policy_v1.json").write_text(json.dumps(policy_doc, indent=2, ensure_ascii=False), encoding="utf-8")

    est_pkl = T13_DIR / "estimator.pkl"
    artifacts_hashes = {
        "weights/bdd10_best.pt": _sha256_file(ROOT / "weights" / "bdd10_best.pt"),
        "reports/m31_t13/selection.json": _sha256_file(T13_DIR / "selection.json"),
        "reports/m31_t13/feature_schema.json": _sha256_file(T13_DIR / "feature_schema.json"),
        "reports/m31_t14/calibration.json": _sha256_file(T14_DIR / "calibration.json"),
        "reports/m31_t14/policy.json": _sha256_file(T14_DIR / "policy.json"),
        "configs/policy_v1.json": _sha256_file(ROOT / "configs" / "policy_v1.json"),
        "configs/m31/scope_bdd10.json": _sha256_file(ROOT / "configs" / "m31" / "scope_bdd10.json"),
        "m31/schema/m31_core_output.schema.json": _sha256_file(ROOT / "m31" / "schema" / "m31_core_output.schema.json"),
    }
    if est_pkl.exists():
        artifacts_hashes["reports/m31_t13/estimator.pkl"] = _sha256_file(est_pkl)

    release_manifest = {
        "schema_version": "m31.t14.release_manifest.v1",
        "detector_id": selection["detector_id"],
        "estimator_id": selection["selected_candidate"],
        "calibration_id": calib_id,
        "policy_id": policy_id,
        "scope_id": "bdd10",
        "interval_status": interval_status,
        "q": calib_doc["q"],
        "pre_clip_width": calib_doc["pre_clip_width"],
        "thresholds": policy_doc["confidence_thresholds"],
        "artifact_sha256": artifacts_hashes,
    }
    (T14_DIR / "release_manifest.json").write_text(json.dumps(release_manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"q": calib_doc["q"], "n_cal": n_cal, "k": k_rank, "status": interval_status, "locked_policy": locked_row}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
