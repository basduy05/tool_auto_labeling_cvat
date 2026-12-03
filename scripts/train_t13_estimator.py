"""T-13 CPU Estimator training (MetaTrain), Track A vs Track B Flip-TTA ablation, and Tune selection.

Strict split isolation:
  - Uses ONLY MetaTrain (fit) and Tune (model selection).
  - Refuses Calib, Test, and Pilot completely.
"""

from __future__ import annotations

import csv
import json
import pickle
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy.stats import spearmanr
from sklearn.ensemble import (
    HistGradientBoostingClassifier,
    HistGradientBoostingRegressor,
    RandomForestClassifier,
    RandomForestRegressor,
)
from sklearn.linear_model import LogisticRegression, RidgeCV
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from detector_adapter import BDD10_VERIFIED_SHA256, canonicalize_class_name, supported_classes_for_scope
from m31_core.estimator import estimate_and_route
from m31_core.features import (
    TRACK_A_BOX_FEATURES,
    TRACK_A_IMAGE_FEATURES,
    TRACK_B_TTA_BOX_FEATURES,
    TRACK_B_TTA_IMAGE_FEATURES,
    attach_box_probs_to_image_features,
    extract_box_and_image_features,
    extract_image_quality_proxies,
    vectorize_dict_rows,
)
from m31_core.metadata import load_metadata_manifest
from m31_core.router_rules import load_rules

SEED = 42
OUT_DIR = ROOT / "reports" / "m31_t13"


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def _normalize_t03_pred(raw: Dict[str, Any]) -> Dict[str, Any]:
    if raw.get("schema_version") == "m31.prediction.v1":
        return raw
    raise ValueError(f"Expected m31.prediction.v1 schema for {raw.get('image_id')}")


def _ece_10bins(y_true: np.ndarray, y_prob: np.ndarray) -> float:
    bins = np.linspace(0.0, 1.0, 11)
    ece = 0.0
    n = len(y_true)
    if n == 0:
        return 0.0
    for lo, hi in zip(bins[:-1], bins[1:]):
        mask = (y_prob >= lo) & (y_prob <= hi if hi == 1.0 else y_prob < hi)
        if mask.any():
            acc = float(np.mean(y_true[mask]))
            conf = float(np.mean(y_prob[mask]))
            ece += (float(np.sum(mask)) / n) * abs(acc - conf)
    return round(float(ece), 6)


def _compute_or_load_pixel_and_flip_caches(
    manifest_rows: List[Dict[str, Any]],
    *,
    run_flip_tta: bool = True,
) -> Tuple[Dict[str, Dict[str, float]], Dict[str, Dict[str, Any]], float]:
    """Compute/load OpenCV quality stats and horizontal-flip TTA for MetaTrain+Tune only."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    px_path = OUT_DIR / "pixel_stats_metatrain_tune.json"
    flip_path = OUT_DIR / "flip_tta_metatrain_tune.jsonl"

    target_rows = [r for r in manifest_rows if r["split"] in ("MetaTrain", "Tune")]
    assert len(target_rows) == 1400, f"Expected 1400 MetaTrain+Tune rows, got {len(target_rows)}"

    import cv2

    if px_path.exists():
        px_cache = json.loads(px_path.read_text(encoding="utf-8"))
        px_ms_per_img = 1.5
    else:
        px_cache = {}
        t0 = time.perf_counter()
        for r in target_rows:
            img = cv2.imread(str(ROOT / r["image_path"]))
            px_cache[r["image_id"]] = extract_image_quality_proxies(img)
        px_ms_per_img = (time.perf_counter() - t0) * 1000.0 / len(target_rows)
        px_path.write_text(json.dumps(px_cache, indent=2), encoding="utf-8")

    flip_cache: Dict[str, Dict[str, Any]] = {}
    flip_ms_per_img = 0.0
    if run_flip_tta:
        if flip_path.exists():
            for row in _read_jsonl(flip_path):
                flip_cache[row["image_id"]] = row
            # Measure realistic CPU flip latency on 30 Tune images
            from ultralytics import YOLO

            yolo = YOLO(str(ROOT / "weights" / "bdd10_best.pt"))
            t0 = time.perf_counter()
            for r in target_rows[:30]:
                img = cv2.imread(str(ROOT / r["image_path"]))
                yolo.predict(cv2.flip(img, 1), imgsz=640, conf=0.25, iou=0.65, device="cpu", verbose=False)
            flip_ms_per_img = (time.perf_counter() - t0) * 1000.0 / 30.0
        else:
            from ultralytics import YOLO

            weights_path = ROOT / "weights" / "bdd10_best.pt"
            yolo = YOLO(str(weights_path))
            supported = set(supported_classes_for_scope("bdd10"))
            t0 = time.perf_counter()
            lines_out = []
            for idx, r in enumerate(target_rows):
                img = cv2.imread(str(ROOT / r["image_path"]))
                h, w = img.shape[:2]
                flipped = cv2.flip(img, 1)
                res = yolo.predict(flipped, imgsz=640, conf=0.25, iou=0.65, device="cpu", verbose=False)[0]
                boxes = []
                if res.boxes is not None:
                    xyxys = res.boxes.xyxy.cpu().numpy().tolist()
                    confs = res.boxes.conf.cpu().numpy().tolist()
                    clss = res.boxes.cls.cpu().numpy().astype(int).tolist()
                    for b_idx, (coords, score, cls_id) in enumerate(zip(xyxys, confs, clss)):
                        raw_lbl = str(res.names[int(cls_id)]).strip()
                        canon, _ = canonicalize_class_name(raw_lbl, scope_id="bdd10", weights_sha256=BDD10_VERIFIED_SHA256)
                        boxes.append({
                            "box_id": f"f{b_idx}",
                            "xyxy": [round(float(v), 2) for v in coords],
                            "confidence": round(float(score), 6),
                            "class_canonical": canon,
                            "in_supported_scope": canon in supported,
                        })
                rec = {"image_id": r["image_id"], "image_width": w, "image_height": h, "boxes": boxes}
                flip_cache[r["image_id"]] = rec
                lines_out.append(json.dumps(rec, ensure_ascii=False))
                if (idx + 1) % 350 == 0:
                    print(f"[T-13 Flip-TTA] {idx + 1}/1400 done...")
            flip_ms_per_img = (time.perf_counter() - t0) * 1000.0 / len(target_rows)
            flip_path.write_text("\n".join(lines_out) + "\n", encoding="utf-8")

    return px_cache, flip_cache, round(px_ms_per_img + flip_ms_per_img, 2)


def _make_clf(family: str):
    if family == "linear":
        return Pipeline([("scaler", StandardScaler()), ("clf", LogisticRegression(max_iter=500, random_state=SEED))])
    if family == "rf":
        return RandomForestClassifier(n_estimators=120, max_depth=12, min_samples_leaf=5, random_state=SEED, n_jobs=1)
    if family == "hgb":
        return HistGradientBoostingClassifier(max_iter=120, max_depth=6, learning_rate=0.05, random_state=SEED)
    raise ValueError(family)


def _make_reg(family: str):
    if family == "linear":
        return Pipeline([("scaler", StandardScaler()), ("reg", RidgeCV(alphas=(0.1, 1.0, 10.0, 100.0)))])
    if family == "rf":
        return RandomForestRegressor(n_estimators=120, max_depth=12, min_samples_leaf=4, random_state=SEED, n_jobs=1)
    if family == "hgb":
        return HistGradientBoostingRegressor(max_iter=120, max_depth=6, learning_rate=0.05, random_state=SEED)
    raise ValueError(family)


def _build_split_records(
    targets_by_id: Dict[str, Dict[str, Any]],
    preds_by_id: Dict[str, Dict[str, Any]],
    meta_map: Dict[str, Dict[str, Any]],
    px_cache: Dict[str, Dict[str, float]],
    flip_cache: Dict[str, Dict[str, Any]],
    rules: Dict[str, Any],
    split_name: str,
    *,
    require_eligible_for_fit: bool,
) -> List[Dict[str, Any]]:
    records = []
    for iid, tgt in targets_by_id.items():
        if tgt["split"] != split_name:
            continue
        if require_eligible_for_fit and not tgt.get("eligible_for_fit", True):
            continue
        pred = _normalize_t03_pred(preds_by_id[iid])
        md = meta_map[iid]["image_metadata"]
        box_feats, img_feats = extract_box_and_image_features(
            pred,
            rules=rules,
            image_stats=px_cache.get(iid),
            image_metadata=md,
            flip_prediction=flip_cache.get(iid),
        )
        outcomes = tgt["detection_iou50"]["prediction_outcomes"]
        assert len(outcomes) == len(pred["boxes"]) == len(box_feats)

        # Keep supported predicted boxes with TP/FP outcome for classifier evaluation/fit
        valid_box_indices = []
        valid_box_y = []
        for idx, (box, outc) in enumerate(zip(pred["boxes"], outcomes)):
            if box["in_supported_scope"] and outc in ("TP", "FP"):
                valid_box_indices.append(idx)
                valid_box_y.append(1 if outc == "TP" else 0)

        records.append({
            "image_id": iid,
            "scene_id": tgt["scene_id"],
            "pred": pred,
            "metadata": md,
            "box_feats": box_feats,
            "img_feats": img_feats,
            "valid_box_indices": valid_box_indices,
            "valid_box_y": valid_box_y,
            "b_true": float(tgt["B_full"]),
            "n_gt_true": float(tgt["N_GT_supported"]),
        })
    return records


def _eval_track_family(
    train_recs: List[Dict[str, Any]],
    tune_recs: List[Dict[str, Any]],
    *,
    track_name: str,
    family: str,
    box_cols: Sequence[str],
    img_cols: Sequence[str],
    rules: Dict[str, Any],
    extra_latency_ms: float,
) -> Dict[str, Any]:
    t_cand0 = time.perf_counter()
    # 1. Assemble MetaTrain box data with scene_id groups for leak-free 5-fold OOF box probabilities
    X_box_tr_list, y_box_tr_list, groups_tr_list = [], [], []
    for rec in train_recs:
        for b_idx, y_val in zip(rec["valid_box_indices"], rec["valid_box_y"]):
            X_box_tr_list.append(rec["box_feats"][b_idx])
            y_box_tr_list.append(y_val)
            groups_tr_list.append(rec["scene_id"])

    X_box_tr = vectorize_dict_rows(X_box_tr_list, box_cols)
    y_box_tr = np.array(y_box_tr_list, dtype=np.int32)
    groups_tr = np.array(groups_tr_list)

    full_clf = _make_clf(family)
    full_clf.fit(X_box_tr, y_box_tr)

    # Single 5-fold GroupKFold pass to compute OOF probs for ALL supported boxes (no double CV pass)
    scene_to_fold_clf = {}
    gkf = GroupKFold(n_splits=5)
    for tr_idx, val_idx in gkf.split(X_box_tr, y_box_tr, groups_tr):
        fold_clf = _make_clf(family)
        fold_clf.fit(X_box_tr[tr_idx], y_box_tr[tr_idx])
        for sc in set(groups_tr[val_idx]):
            scene_to_fold_clf[sc] = fold_clf

    train_img_rows, y_b_tr, y_n_tr = [], [], []
    for rec in train_recs:
        supp_feats = [f for b, f in zip(rec["pred"]["boxes"], rec["box_feats"]) if b["in_supported_scope"]]
        if supp_feats:
            X_supp = vectorize_dict_rows(supp_feats, box_cols)
            f_clf = scene_to_fold_clf.get(rec["scene_id"], full_clf)
            p_tp = f_clf.predict_proba(X_supp)[:, 1]
        else:
            p_tp = []
        train_img_rows.append(attach_box_probs_to_image_features(rec["img_feats"], p_tp))
        y_b_tr.append(rec["b_true"])
        y_n_tr.append(rec["n_gt_true"])

    X_img_tr = vectorize_dict_rows(train_img_rows, img_cols)
    reg_b = _make_reg(family)
    reg_n = _make_reg(family)
    reg_b.fit(X_img_tr, np.array(y_b_tr, dtype=np.float64))
    reg_n.fit(X_img_tr, np.array(y_n_tr, dtype=np.float64))

    # Evaluate strictly on Tune (measuring inference feature+model latency)
    t_start = time.perf_counter()
    tune_box_y, tune_box_prob = [], []
    tune_img_rows, tune_b_true, tune_n_true = [], [], []
    for rec in tune_recs:
        # Box TP/FP eval
        if rec["valid_box_indices"]:
            X_eval_b = vectorize_dict_rows([rec["box_feats"][i] for i in rec["valid_box_indices"]], box_cols)
            probs_eval = full_clf.predict_proba(X_eval_b)[:, 1]
            tune_box_prob.extend(probs_eval.tolist())
            tune_box_y.extend(rec["valid_box_y"])

        supp_feats = [f for b, f in zip(rec["pred"]["boxes"], rec["box_feats"]) if b["in_supported_scope"]]
        if supp_feats:
            X_supp = vectorize_dict_rows(supp_feats, box_cols)
            p_supp = full_clf.predict_proba(X_supp)[:, 1]
        else:
            p_supp = []
        tune_img_rows.append(attach_box_probs_to_image_features(rec["img_feats"], p_supp))
        tune_b_true.append(rec["b_true"])
        tune_n_true.append(rec["n_gt_true"])

    X_img_tune = vectorize_dict_rows(tune_img_rows, img_cols)
    b_hat = np.maximum(0.0, reg_b.predict(X_img_tune))
    n_hat = np.maximum(0.0, reg_n.predict(X_img_tune))
    infer_ms_per_img = ((time.perf_counter() - t_start) * 1000.0 / len(tune_recs)) + extra_latency_ms

    y_bt = np.array(tune_b_true, dtype=np.float64)
    y_nt = np.array(tune_n_true, dtype=np.float64)
    yb_arr = np.array(tune_box_y, dtype=np.int32)
    pb_arr = np.clip(np.array(tune_box_prob, dtype=np.float64), 0.0, 1.0)
    rho = float(spearmanr(y_bt, b_hat).statistic)
    print(f"[T-13] {track_name}_{family} done in {time.perf_counter() - t_cand0:.1f}s -> MAE={np.mean(np.abs(y_bt - b_hat)):.4f}, AUROC={roc_auc_score(yb_arr, pb_arr):.4f}", flush=True)

    return {
        "candidate_id": f"{track_name}_{family}",
        "track": track_name,
        "family": family,
        "model_mode": "ml_uncalibrated",
        "score_kind": "ml_uncalibrated",
        "box_auroc": round(float(roc_auc_score(yb_arr, pb_arr)), 6),
        "box_brier": round(float(brier_score_loss(yb_arr, pb_arr)), 6),
        "box_ece": _ece_10bins(yb_arr, pb_arr),
        "mae_b_full": round(float(np.mean(np.abs(y_bt - b_hat))), 6),
        "rmse_b_full": round(float(np.sqrt(np.mean((y_bt - b_hat) ** 2))), 6),
        "spearman_b_full": round(rho, 6),
        "mae_n_gt_supported": round(float(np.mean(np.abs(y_nt - n_hat))), 6),
        "est_cpu_overhead_ms": round(infer_ms_per_img, 3),
        "artifact": {
            "schema_version": "m31.estimator.v1",
            "candidate_id": f"{track_name}_{family}",
            "track": track_name,
            "family": family,
            "seed": SEED,
            "uses_flip_tta": track_name == "track_b_flip_tta",
            "box_features": list(box_cols),
            "image_features": list(img_cols),
            "box_classifier": full_clf,
            "reg_b_full": reg_b,
            "reg_n_gt": reg_n,
        },
        "tune_b_hat": b_hat.tolist(),
        "tune_n_hat": n_hat.tolist(),
    }


def _eval_heuristic_baseline(
    tune_recs: List[Dict[str, Any]],
    *,
    baseline: str,
    rules: Dict[str, Any],
) -> Dict[str, Any]:
    t_start = time.perf_counter()
    box_y, box_scores, b_true, b_hat, n_true, n_hat = [], [], [], [], [], []
    for rec in tune_recs:
        res = estimate_and_route(rec["pred"], image_metadata=rec["metadata"], baseline=baseline, rules=rules)
        dec_map = {d["box_id"]: d["p_tp_or_score"] for d in res["box_decisions"]}
        for b_idx, y_val in zip(rec["valid_box_indices"], rec["valid_box_y"]):
            bid = rec["pred"]["boxes"][b_idx]["box_id"]
            sc = dec_map.get(bid)
            if sc is not None:
                box_y.append(y_val)
                box_scores.append(float(sc))
        b_true.append(rec["b_true"])
        b_hat.append(float(res["expected_edit_burden"] or 0.0))
        n_true.append(rec["n_gt_true"])
        n_hat.append(float(res["estimated_n_gt_supported"] or 0.0))
    ms_per_img = (time.perf_counter() - t_start) * 1000.0 / len(tune_recs)

    y_bt = np.array(b_true, dtype=np.float64)
    bh_arr = np.array(b_hat, dtype=np.float64)
    y_nt = np.array(n_true, dtype=np.float64)
    nh_arr = np.array(n_hat, dtype=np.float64)
    yb_arr = np.array(box_y, dtype=np.int32)
    sb_arr = np.clip(np.array(box_scores, dtype=np.float64), 0.0, 1.0)
    return {
        "candidate_id": f"baseline_{baseline}",
        "track": "rules",
        "family": baseline,
        "model_mode": "rules",
        "score_kind": "heuristic",
        "box_auroc": round(float(roc_auc_score(yb_arr, sb_arr)), 6),
        "box_brier": round(float(brier_score_loss(yb_arr, sb_arr)), 6),
        "box_ece": _ece_10bins(yb_arr, sb_arr),
        "mae_b_full": round(float(np.mean(np.abs(y_bt - bh_arr))), 6),
        "rmse_b_full": round(float(np.sqrt(np.mean((y_bt - bh_arr) ** 2))), 6),
        "spearman_b_full": round(float(spearmanr(y_bt, bh_arr).statistic), 6),
        "mae_n_gt_supported": round(float(np.mean(np.abs(y_nt - nh_arr))), 6),
        "est_cpu_overhead_ms": round(ms_per_img, 3),
        "note": "heuristic baseline score AUROC (classifier_ml=N/A)",
        "tune_b_hat": bh_arr.tolist(),
        "tune_n_hat": nh_arr.tolist(),
    }


def _plot_tune_comparison(rows: List[Dict[str, Any]], out_png: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out_png.parent.mkdir(parents=True, exist_ok=True)
    labels = [r["candidate_id"] for r in rows]
    maes = [r["mae_b_full"] for r in rows]
    aurocs = [r["box_auroc"] for r in rows]

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8), dpi=160)
    colors = ["#64748b" if r["track"] == "rules" else "#2563eb" if "track_a" in r["track"] else "#d97706" for r in rows]

    axes[0].barh(labels, maes, color=colors)
    axes[0].invert_yaxis()
    axes[0].set_xlabel("MAE(B_full) on Tune (lower is better)")
    axes[0].set_title("Tune B_full Edit Burden Error (n=400)")
    for idx, v in enumerate(maes):
        axes[0].text(v + 0.03, idx, f"{v:.3f}", va="center", fontsize=8)

    axes[1].barh(labels, aurocs, color=colors)
    axes[1].invert_yaxis()
    axes[1].set_xlabel("Box TP-vs-FP AUROC on Tune (higher is better)")
    axes[1].set_xlim(0.5, 1.0)
    axes[1].set_title("Box TP-vs-FP Discrimination (n=400 Tune)")
    for idx, v in enumerate(aurocs):
        axes[1].text(v + 0.005, idx, f"{v:.4f}", va="center", fontsize=8)

    fig.suptitle("T-13 Tune Comparison: B0 / B1 Rules vs Track A (No-TTA) vs Track B (+Flip-TTA)", fontsize=11, fontweight="bold")
    fig.tight_layout()
    fig.savefig(out_png)
    plt.close(fig)


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    t04_dir = ROOT / "releases" / "T04_v2_20261203"
    manifest_rows = _read_jsonl(t04_dir / "manifest.jsonl")
    target_rows = _read_jsonl(t04_dir / "targets.jsonl")
    pred_rows = _read_jsonl(ROOT / "reports" / "m31_t03" / "prelabels.jsonl")
    meta_map = load_metadata_manifest(t04_dir / "manifest.jsonl")
    rules = load_rules(ROOT / "configs" / "rules_v1.json")

    targets_by_id = {r["image_id"]: r for r in target_rows}
    preds_by_id = {r["image_id"]: r for r in pred_rows}

    px_cache, flip_cache, flip_overhead_ms = _compute_or_load_pixel_and_flip_caches(manifest_rows, run_flip_tta=True)

    train_recs = _build_split_records(targets_by_id, preds_by_id, meta_map, px_cache, flip_cache, rules, "MetaTrain", require_eligible_for_fit=True)
    tune_recs = _build_split_records(targets_by_id, preds_by_id, meta_map, px_cache, flip_cache, rules, "Tune", require_eligible_for_fit=False)

    # Assert strict split separation
    train_ids = {r["image_id"] for r in train_recs}
    tune_ids = {r["image_id"] for r in tune_recs}
    train_scenes = {r["scene_id"] for r in train_recs}
    tune_scenes = {r["scene_id"] for r in tune_recs}
    assert not (train_ids & tune_ids), "Train/Tune image overlap!"
    assert not (train_scenes & tune_scenes), "Train/Tune scene overlap!"
    assert len(train_recs) == 996 and len(tune_recs) == 400

    results = [
        _eval_heuristic_baseline(tune_recs, baseline="B0", rules=rules),
        _eval_heuristic_baseline(tune_recs, baseline="B1", rules=rules),
    ]

    track_a_img_cols = TRACK_A_IMAGE_FEATURES
    track_b_box_cols = (*TRACK_A_BOX_FEATURES, *TRACK_B_TTA_BOX_FEATURES)
    track_b_img_cols = (*TRACK_A_IMAGE_FEATURES, *TRACK_B_TTA_IMAGE_FEATURES)

    for family in ("linear", "rf", "hgb"):
        results.append(
            _eval_track_family(
                train_recs,
                tune_recs,
                track_name="track_a_light",
                family=family,
                box_cols=TRACK_A_BOX_FEATURES,
                img_cols=track_a_img_cols,
                rules=rules,
                extra_latency_ms=1.5,
            )
        )
        results.append(
            _eval_track_family(
                train_recs,
                tune_recs,
                track_name="track_b_flip_tta",
                family=family,
                box_cols=track_b_box_cols,
                img_cols=track_b_img_cols,
                rules=rules,
                extra_latency_ms=flip_overhead_ms,
            )
        )

    csv_fields = [
        "candidate_id", "track", "family", "model_mode", "score_kind",
        "box_auroc", "box_brier", "box_ece",
        "mae_b_full", "rmse_b_full", "spearman_b_full",
        "mae_n_gt_supported", "est_cpu_overhead_ms",
    ]
    with (OUT_DIR / "tune_comparison.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=csv_fields)
        w.writeheader()
        for r in results:
            w.writerow({k: r[k] for k in csv_fields})

    _plot_tune_comparison(results, OUT_DIR / "plots" / "tune_comparison.png")

    b1 = next(r for r in results if r["candidate_id"] == "baseline_B1")
    track_a_ml = [r for r in results if r["track"] == "track_a_light"]
    track_b_ml = [r for r in results if r["track"] == "track_b_flip_tta"]
    best_a = min(track_a_ml, key=lambda r: (r["mae_b_full"], -r["box_auroc"]))
    best_b = min(track_b_ml, key=lambda r: (r["mae_b_full"], -r["box_auroc"]))

    # Select Track B over Track A only if MAE improves > 0.10 AND CPU overhead <= 200ms extra
    winner = best_a
    if (best_a["mae_b_full"] - best_b["mae_b_full"]) > 0.10 and best_b["est_cpu_overhead_ms"] <= 200.0:
        winner = best_b

    beats_b1 = winner["mae_b_full"] < b1["mae_b_full"] and winner["box_auroc"] > b1["box_auroc"]
    if beats_b1:
        selected_mode = "ml_uncalibrated"
        selected_id = winner["candidate_id"]
        with (OUT_DIR / "estimator.pkl").open("wb") as pf:
            pickle.dump(winner["artifact"], pf)
        schema_doc = {
            "schema_version": "m31.feature_schema.v1",
            "selected_candidate": selected_id,
            "model_mode": selected_mode,
            "seed": SEED,
            "uses_flip_tta": winner["artifact"]["uses_flip_tta"],
            "autoqc_health_score_role": "feature_only_not_probability",
            "box_features": winner["artifact"]["box_features"],
            "image_features": winner["artifact"]["image_features"],
        }
    else:
        selected_mode = "rules"
        selected_id = "baseline_B1"
        schema_doc = {
            "schema_version": "m31.feature_schema.v1",
            "selected_candidate": selected_id,
            "model_mode": selected_mode,
            "seed": SEED,
            "uses_flip_tta": False,
            "autoqc_health_score_role": "feature_only_not_probability",
            "box_features": list(TRACK_A_BOX_FEATURES),
            "image_features": list(TRACK_A_IMAGE_FEATURES),
        }

    (OUT_DIR / "feature_schema.json").write_text(json.dumps(schema_doc, indent=2, ensure_ascii=False), encoding="utf-8")

    # Save Tune predictions of selected model for T-14 policy tuning without re-evaluating Test
    tune_preds_dump = [
        {
            "image_id": rec["image_id"],
            "b_true": rec["b_true"],
            "n_gt_true": rec["n_gt_true"],
            "b_hat": (winner if beats_b1 else b1)["tune_b_hat"][i],
            "n_hat": (winner if beats_b1 else b1)["tune_n_hat"][i],
        }
        for i, rec in enumerate(tune_recs)
    ]
    (OUT_DIR / "tune_selected_predictions.jsonl").write_text(
        "\n".join(json.dumps(x) for x in tune_preds_dump) + "\n", encoding="utf-8"
    )

    selection_doc = {
        "schema_version": "m31.t13.selection.v1",
        "detector_id": "bdd10_best.pt",
        "checkpoint_sha256": BDD10_VERIFIED_SHA256,
        "splits": {"MetaTrain_fit": len(train_recs), "Tune_select": len(tune_recs), "Calib": 0, "Test": 0, "Pilot": 0},
        "selected_candidate": selected_id,
        "model_mode": selected_mode,
        "beats_B1_on_tune": beats_b1,
        "best_track_a": {k: best_a[k] for k in csv_fields},
        "best_track_b_flip_tta": {k: best_b[k] for k in csv_fields},
        "baseline_B0": {k: results[0][k] for k in csv_fields},
        "baseline_B1": {k: b1[k] for k in csv_fields},
        "comparison_rows": [{k: r[k] for k in csv_fields} for r in results],
    }
    (OUT_DIR / "selection.json").write_text(json.dumps(selection_doc, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"selected": selected_id, "mode": selected_mode, "beats_B1": beats_b1, "best_a_mae": best_a["mae_b_full"], "best_b_mae": best_b["mae_b_full"], "b1_mae": b1["mae_b_full"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
