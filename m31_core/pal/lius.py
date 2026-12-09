"""LIUS - Localization-Informed Uncertainty Score (PAL, arXiv 2605.10349 §3.2).

Pipeline (owner: P3)
--------------------
1. ``label_calibration_boxes``  : match S1 predictions of *labeled* images to GT
   (same class, IoU >= 0.5, 1:1 greedy by conf)  ->  y in {1=TP, 0=FP}.
   Definition id: ``tp_iou50_same_class_v1`` (independent from the T-04 B_full matcher).
2. ``fit_clc``                  : per-class logistic regression (CLC) on
   features [log1p(pre_nms_count), conf]  ->  P(TP | box).
   Falls back to a pooled CLC, then to a constant prior, when a class has too few samples.
3. ``score_lius``               : for every pool box, p_tp = CLC(box) and
   lius = H(p_tp) = binary entropy in nats (0 .. ln 2).
4. ``aggregate_image``          : image-level LIUS (default max = S2 difficulty; mean/sum optional).
5. ``CLCModel.export_params``   : JSON-able params for the report (Fig. 2) and for estimator_id.

Hard rules
----------
* No GT is ever read for an image that is not labeled at ``round_id``
  (split == "calib", or split == "pool" with labeled_round <= round_id).  Test images
  never.  Violation -> ``LiusLeakageError``.
* If any box (calib or pool) has ``pre_nms_count`` == null or the bundle reports
  ``pre_nms_method == "unavailable"``, the whole run uses ``conf_only`` features and
  the reason code ``LIUS_CONF_ONLY`` is attached.  Never mix feature modes.
* No sklearn dependency: L2-regularised logistic regression solved by Newton/IRLS,
  same objective as ``sklearn.linear_model.LogisticRegression(C=1.0)``
  (0.5*||w||^2 + C * sum logloss, intercept not penalised).
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import numpy as np

BDD10_CLASSES: Tuple[str, ...] = (
    "pedestrian", "rider", "car", "truck", "bus",
    "train", "motorcycle", "bicycle", "traffic light", "traffic sign",
)
SCORE_DEFINITION_ID = "tp_iou50_same_class_v1"
ESTIMATOR_FAMILY = "lius_clc_v1"
LN2 = math.log(2.0)

FEATURE_MODE_COUNT_CONF = "count_conf"
FEATURE_MODE_CONF_ONLY = "conf_only"

REASON_CONF_ONLY = "LIUS_CONF_ONLY"
REASON_POOLED_FALLBACK = "LIUS_POOLED_FALLBACK"
REASON_PRIOR_FALLBACK = "LIUS_PRIOR_FALLBACK"
REASON_UNKNOWN_CLASS = "LIUS_UNKNOWN_CLASS"

MIN_SAMPLES_PER_CLASS = 20
MIN_PER_LABEL = 5
P_CLIP = 1e-6


class LiusLeakageError(RuntimeError):
    """GT requested for an image that is not labeled at the current round."""


# ---------------------------------------------------------------------------
# 1. Math helpers
# ---------------------------------------------------------------------------
def binary_entropy(p: Any) -> np.ndarray:
    """H(p) = -p ln p - (1-p) ln(1-p), natural log, in [0, ln 2]. Vectorised."""
    arr = np.clip(np.asarray(p, dtype=np.float64), P_CLIP, 1.0 - P_CLIP)
    h = -(arr * np.log(arr) + (1.0 - arr) * np.log1p(-arr))
    return np.clip(h, 0.0, LN2)


def _sigmoid(z: np.ndarray) -> np.ndarray:
    out = np.empty_like(z, dtype=np.float64)
    pos = z >= 0
    out[pos] = 1.0 / (1.0 + np.exp(-z[pos]))
    ez = np.exp(z[~pos])
    out[~pos] = ez / (1.0 + ez)
    return out


def _iou_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """IoU between (N,4) and (M,4) xyxy arrays -> (N,M)."""
    if a.size == 0 or b.size == 0:
        return np.zeros((a.shape[0], b.shape[0]), dtype=np.float64)
    ix1 = np.maximum(a[:, None, 0], b[None, :, 0])
    iy1 = np.maximum(a[:, None, 1], b[None, :, 1])
    ix2 = np.minimum(a[:, None, 2], b[None, :, 2])
    iy2 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.clip(ix2 - ix1, 0, None) * np.clip(iy2 - iy1, 0, None)
    area_a = np.clip(a[:, 2] - a[:, 0], 0, None) * np.clip(a[:, 3] - a[:, 1], 0, None)
    area_b = np.clip(b[:, 2] - b[:, 0], 0, None) * np.clip(b[:, 3] - b[:, 1], 0, None)
    union = area_a[:, None] + area_b[None, :] - inter
    return np.where(union > 0, inter / np.where(union > 0, union, 1.0), 0.0)


def fit_logistic_l2(X: np.ndarray, y: np.ndarray, C: float = 1.0,
                    max_iter: int = 100, tol: float = 1e-8) -> Tuple[np.ndarray, float]:
    """Newton/IRLS for L2 logistic regression (sklearn-compatible objective).

    Returns (coef[d], intercept). Deterministic; no random init.
    """
    n, d = X.shape
    Xb = np.hstack([X, np.ones((n, 1))])
    w = np.zeros(d + 1)
    reg = np.full(d + 1, 1.0 / C)
    reg[-1] = 0.0  # intercept not penalised
    for _ in range(max_iter):
        p = _sigmoid(Xb @ w)
        grad = Xb.T @ (p - y) + reg * w
        s = np.clip(p * (1.0 - p), 1e-12, None)
        H = (Xb * s[:, None]).T @ Xb + np.diag(reg) + 1e-10 * np.eye(d + 1)
        step = np.linalg.solve(H, grad)
        w -= step
        if np.max(np.abs(step)) < tol:
            break
    return w[:-1].copy(), float(w[-1])


# ---------------------------------------------------------------------------
# 2. Feature mode + features
# ---------------------------------------------------------------------------
def choose_feature_mode(*record_groups: Iterable[Mapping[str, Any]]) -> str:
    """conf_only if ANY record (calib or pool) lacks pre-NMS counts. Call once per run."""
    for records in record_groups:
        for rec in records:
            if rec.get("pre_nms_method") in ("unavailable", None):
                return FEATURE_MODE_CONF_ONLY
            for box in rec.get("boxes", []):
                if box.get("pre_nms_count") is None:
                    return FEATURE_MODE_CONF_ONLY
    return FEATURE_MODE_COUNT_CONF


def box_features(box: Mapping[str, Any], mode: str) -> List[float]:
    conf = float(box["conf"])
    if mode == FEATURE_MODE_CONF_ONLY:
        return [conf]
    count = box.get("pre_nms_count")
    if count is None:
        raise ValueError(f"box {box.get('box_id')} has no pre_nms_count in mode {mode}")
    return [math.log1p(max(0, int(count))), conf]


# ---------------------------------------------------------------------------
# 3. GT guard + TP/FP labelling
# ---------------------------------------------------------------------------
def labeled_image_ids(split_rows: Iterable[Mapping[str, Any]], round_id: int) -> set:
    """Images whose GT may be read at ``round_id`` (S3 split_manifest rows)."""
    allowed = set()
    for row in split_rows:
        split = row.get("split")
        if split == "calib":
            allowed.add(row["image_id"])
        elif split == "pool":
            lr = row.get("labeled_round")
            if lr is not None and int(lr) <= int(round_id):
                allowed.add(row["image_id"])
    return allowed


def guard_gt_access(image_ids: Iterable[str], split_rows: Iterable[Mapping[str, Any]],
                    round_id: int) -> None:
    allowed = labeled_image_ids(split_rows, round_id)
    bad = sorted(set(image_ids) - allowed)
    if bad:
        raise LiusLeakageError(
            f"GT requested for {len(bad)} unlabeled/test image(s) at round {round_id}: {bad[:5]}"
        )


def match_tp_fp(pred_boxes: Sequence[Mapping[str, Any]],
                gt_boxes: Sequence[Mapping[str, Any]],
                iou_thr: float = 0.5) -> Dict[str, Optional[int]]:
    """Label each prediction 1 (TP) / 0 (FP) / None (only overlaps an ignored GT).

    Same class only, 1:1, greedy by conf descending; non-ignored GT preferred.
    GT box: {"xyxy": [...], "class_name": str, "ignore": bool?}.
    """
    labels: Dict[str, Optional[int]] = {}
    classes = {b["class_name"] for b in pred_boxes}
    for cls in classes:
        preds = sorted((b for b in pred_boxes if b["class_name"] == cls),
                       key=lambda b: (-float(b["conf"]), str(b["box_id"])))
        gts = [g for g in gt_boxes if g["class_name"] == cls]
        gt_ok = np.array([g["xyxy"] for g in gts if not g.get("ignore")], dtype=np.float64).reshape(-1, 4)
        gt_ign = np.array([g["xyxy"] for g in gts if g.get("ignore")], dtype=np.float64).reshape(-1, 4)
        P = np.array([p["xyxy"] for p in preds], dtype=np.float64).reshape(-1, 4)
        iou_ok = _iou_matrix(P, gt_ok)
        iou_ign = _iou_matrix(P, gt_ign)
        used = np.zeros(gt_ok.shape[0], dtype=bool)
        for i, pred in enumerate(preds):
            if gt_ok.shape[0]:
                cand = np.where(used, -1.0, iou_ok[i])
                j = int(np.argmax(cand))
                if cand[j] >= iou_thr:
                    used[j] = True
                    labels[pred["box_id"]] = 1
                    continue
            if gt_ign.shape[0] and float(iou_ign[i].max()) >= iou_thr:
                labels[pred["box_id"]] = None
            else:
                labels[pred["box_id"]] = 0
    return labels


def label_calibration_boxes(records: Sequence[Mapping[str, Any]],
                            gt_by_image: Mapping[str, Sequence[Mapping[str, Any]]],
                            split_rows: Sequence[Mapping[str, Any]],
                            round_id: int,
                            iou_thr: float = 0.5) -> List[Tuple[Mapping[str, Any], int]]:
    """S1 records of labeled images -> [(box, y)]. Raises on any leakage."""
    guard_gt_access([r["image_id"] for r in records], split_rows, round_id)
    guard_gt_access(gt_by_image.keys(), split_rows, round_id)
    return match_tp(records, gt_by_image, iou_thr)


def match_tp(records: Sequence[Mapping[str, Any]],
             gt_by_image: Mapping[str, Sequence[Mapping[str, Any]]],
             iou_thr: float = 0.5) -> List[Tuple[Mapping[str, Any], int]]:
    """Pure TP/FP labelling (no access guard): S1 records + GT boxes -> [(box, y)].

    Callers are responsible for the GT scope. ``label_calibration_boxes`` adds the PAL guard;
    the ACE test evaluator calls this only after its lock check.
    """
    out: List[Tuple[Mapping[str, Any], int]] = []
    for rec in records:
        boxes = rec.get("boxes", [])
        labels = match_tp_fp(boxes, gt_by_image.get(rec["image_id"], []), iou_thr)
        for box in boxes:
            y = labels.get(box["box_id"])
            if y is not None:
                out.append((box, y))
    return out


# ---------------------------------------------------------------------------
# 4. Calibration model (CLC)
# ---------------------------------------------------------------------------
@dataclass
class ClassCLC:
    kind: str                      # "logistic" | "prior"
    source: str                    # "class" | "pooled"
    coef: List[float] = field(default_factory=list)
    intercept: float = 0.0
    mean: List[float] = field(default_factory=list)
    scale: List[float] = field(default_factory=list)
    prior: float = 0.5
    n_tp: int = 0
    n_fp: int = 0

    def predict(self, X: np.ndarray) -> np.ndarray:
        if self.kind == "prior":
            return np.full(X.shape[0], self.prior)
        Z = (X - np.asarray(self.mean)) / np.asarray(self.scale)
        return _sigmoid(Z @ np.asarray(self.coef) + self.intercept)


def _fit_one(X: np.ndarray, y: np.ndarray, source: str, C: float) -> ClassCLC:
    n_tp, n_fp = int(y.sum()), int(len(y) - y.sum())
    if n_tp == 0 or n_fp == 0:
        prior = (n_tp + 1.0) / (len(y) + 2.0)  # Laplace-smoothed constant
        return ClassCLC(kind="prior", source=source, prior=float(prior), n_tp=n_tp, n_fp=n_fp)
    mean = X.mean(axis=0)
    scale = X.std(axis=0)
    scale = np.where(scale > 1e-12, scale, 1.0)
    coef, b = fit_logistic_l2((X - mean) / scale, y.astype(np.float64), C=C)
    return ClassCLC(kind="logistic", source=source, coef=coef.tolist(), intercept=b,
                    mean=mean.tolist(), scale=scale.tolist(), n_tp=n_tp, n_fp=n_fp)


@dataclass
class CLCModel:
    feature_mode: str
    per_class: Dict[str, ClassCLC]
    pooled: ClassCLC
    round_id: int
    classes: Tuple[str, ...] = BDD10_CLASSES
    C: float = 1.0
    reasons: List[str] = field(default_factory=list)

    def predict_p_tp(self, boxes: Sequence[Mapping[str, Any]]) -> Tuple[np.ndarray, List[List[str]]]:
        p = np.zeros(len(boxes))
        box_reasons: List[List[str]] = [[] for _ in boxes]
        if not boxes:
            return p, box_reasons
        X = np.array([box_features(b, self.feature_mode) for b in boxes], dtype=np.float64)
        names = [b["class_name"] for b in boxes]
        for cls in sorted(set(names)):
            idx = [i for i, n in enumerate(names) if n == cls]
            clc = self.per_class.get(cls)
            if clc is None:
                clc = self.pooled
                for i in idx:
                    box_reasons[i].append(REASON_UNKNOWN_CLASS)
            p[idx] = clc.predict(X[idx])
            tag = REASON_PRIOR_FALLBACK if clc.kind == "prior" else (
                REASON_POOLED_FALLBACK if clc.source == "pooled" else None)
            if tag:
                for i in idx:
                    box_reasons[i].append(tag)
        return np.clip(p, P_CLIP, 1.0 - P_CLIP), box_reasons

    def export_params(self) -> Dict[str, Any]:
        def dump(c: ClassCLC) -> Dict[str, Any]:
            return {"kind": c.kind, "source": c.source, "coef": [round(v, 10) for v in c.coef],
                    "intercept": round(c.intercept, 10), "mean": [round(v, 10) for v in c.mean],
                    "scale": [round(v, 10) for v in c.scale], "prior": round(c.prior, 10),
                    "n_tp": c.n_tp, "n_fp": c.n_fp}
        return {
            "estimator_family": ESTIMATOR_FAMILY,
            "score_definition_id": SCORE_DEFINITION_ID,
            "feature_mode": self.feature_mode,
            "features": (["log1p_pre_nms_count", "conf"] if self.feature_mode == FEATURE_MODE_COUNT_CONF
                         else ["conf"]),
            "round_id": self.round_id,
            "C": self.C,
            "min_samples_per_class": MIN_SAMPLES_PER_CLASS,
            "min_per_label": MIN_PER_LABEL,
            "reasons": sorted(set(self.reasons)),
            "pooled": dump(self.pooled),
            "per_class": {k: dump(self.per_class[k]) for k in self.classes if k in self.per_class},
        }

    @classmethod
    def from_params(cls, params: Mapping[str, Any]) -> "CLCModel":
        """Rebuild a fitted model from ``export_params()`` (clc_params.json); round-trips estimator_id."""
        if params.get("estimator_family") != ESTIMATOR_FAMILY:
            raise ValueError(f"not a {ESTIMATOR_FAMILY} parameter file")
        if params.get("feature_mode") not in (FEATURE_MODE_COUNT_CONF, FEATURE_MODE_CONF_ONLY):
            raise ValueError(f"unknown feature_mode {params.get('feature_mode')!r}")

        def load(d: Mapping[str, Any]) -> ClassCLC:
            return ClassCLC(kind=d["kind"], source=d["source"], coef=list(d["coef"]),
                            intercept=float(d["intercept"]), mean=list(d["mean"]), scale=list(d["scale"]),
                            prior=float(d["prior"]), n_tp=int(d["n_tp"]), n_fp=int(d["n_fp"]))

        per_class = {k: load(v) for k, v in params["per_class"].items()}
        return cls(feature_mode=params["feature_mode"], per_class=per_class, pooled=load(params["pooled"]),
                   round_id=int(params["round_id"]), classes=tuple(per_class), C=float(params["C"]),
                   reasons=list(params.get("reasons", [])))

    @property
    def estimator_id(self) -> str:
        blob = json.dumps(self.export_params(), sort_keys=True, separators=(",", ":"))
        return f"{ESTIMATOR_FAMILY}:{hashlib.sha256(blob.encode()).hexdigest()[:12]}"


def fit_clc(labeled_boxes: Sequence[Tuple[Mapping[str, Any], int]], feature_mode: str,
            round_id: int, classes: Sequence[str] = BDD10_CLASSES, C: float = 1.0) -> CLCModel:
    """Fit per-class CLC with pooled / prior fallback."""
    reasons: List[str] = []
    if feature_mode == FEATURE_MODE_CONF_ONLY:
        reasons.append(REASON_CONF_ONLY)
    d = 1 if feature_mode == FEATURE_MODE_CONF_ONLY else 2
    X_all = np.array([box_features(b, feature_mode) for b, _ in labeled_boxes],
                     dtype=np.float64).reshape(-1, d)
    y_all = np.array([y for _, y in labeled_boxes], dtype=np.float64)
    names = np.array([b["class_name"] for b, _ in labeled_boxes], dtype=object)
    pooled = _fit_one(X_all, y_all, "pooled", C) if len(y_all) else ClassCLC(
        kind="prior", source="pooled", prior=0.5)
    per_class: Dict[str, ClassCLC] = {}
    for cls in classes:
        mask = names == cls
        y = y_all[mask]
        n_tp, n_fp = int(y.sum()), int(len(y) - y.sum())
        if len(y) >= MIN_SAMPLES_PER_CLASS and min(n_tp, n_fp) >= MIN_PER_LABEL:
            per_class[cls] = _fit_one(X_all[mask], y, "class", C)
        else:
            fb = ClassCLC(**{**pooled.__dict__})
            fb.n_tp, fb.n_fp = n_tp, n_fp  # keep the class's own counts for the report
            per_class[cls] = fb
            reasons.append(REASON_PRIOR_FALLBACK if pooled.kind == "prior" else REASON_POOLED_FALLBACK)
    return CLCModel(feature_mode=feature_mode, per_class=per_class, pooled=pooled,
                    round_id=round_id, classes=tuple(classes), C=C, reasons=reasons)


# ---------------------------------------------------------------------------
# 5. Scoring + image aggregation
#    box_id is unique only inside one image (contract §2) -> always key by image_id first.
# ---------------------------------------------------------------------------
def score_lius(pool_records: Sequence[Mapping[str, Any]], model: CLCModel) -> Dict[str, List[Dict[str, Any]]]:
    """{image_id: [{"box_id", "class_name", "p_tp", "lius", "reasons"}, ...]} in S1 box order."""
    conf_only = [REASON_CONF_ONLY] if model.feature_mode == FEATURE_MODE_CONF_ONLY else []
    out: Dict[str, List[Dict[str, Any]]] = {}
    for rec in pool_records:
        boxes = rec.get("boxes", [])
        p, reasons = model.predict_p_tp(boxes)
        h = binary_entropy(p)
        out[rec["image_id"]] = [
            {"box_id": box["box_id"], "class_name": box["class_name"],
             "p_tp": float(pi), "lius": float(hi), "reasons": sorted(set(rs + conf_only))}
            for box, pi, hi, rs in zip(boxes, p, h, reasons)
        ]
    return out


def aggregate_image(box_scores: Mapping[str, Sequence[Mapping[str, Any]]], agg: str = "max"
                    ) -> Dict[str, Dict[str, Any]]:
    """Image-level LIUS. Default ``max`` = S2 ``difficulty`` (contract §4).

    Images with no boxes get ``lius = None`` (caller writes null, never 0).
    """
    fn = {"mean": np.mean, "max": np.max, "sum": np.sum}[agg]
    result: Dict[str, Dict[str, Any]] = {}
    for img, boxes in box_scores.items():
        per_cls: Dict[str, List[float]] = {}
        for b in boxes:
            per_cls.setdefault(b["class_name"], []).append(b["lius"])
        vals = [b["lius"] for b in boxes]
        result[img] = {
            "lius": float(fn(vals)) if vals else None,
            "per_class": {c: float(fn(v)) for c, v in sorted(per_cls.items())},
            "n_boxes": len(vals),
            "agg": agg,
        }
    return result


def quality_fields(boxes: Sequence[Mapping[str, Any]]) -> Dict[str, Optional[float]]:
    """S2 quality_score = 100*mean(p_tp), expected_fp = sum(1-p_tp). Null rules of contract §4."""
    if not boxes:
        return {"quality_score": None, "expected_fp": 0.0}
    if any(b.get("p_tp") is None for b in boxes):
        return {"quality_score": None, "expected_fp": None}
    p = np.array([b["p_tp"] for b in boxes], dtype=np.float64)
    return {"quality_score": float(100.0 * p.mean()), "expected_fp": float((1.0 - p).sum())}


# ---------------------------------------------------------------------------
# 6. Bundle I/O (S1 predictions.jsonl + S3 split_manifest.jsonl + GT files)
# ---------------------------------------------------------------------------
def _read_jsonl(path) -> List[Dict[str, Any]]:
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def load_bundle(bundle_dir, round_id: int, data_root=None) -> Dict[str, Any]:
    """Load S1 + S3, and GT **only** for images labeled at ``round_id`` (guard enforced).

    ``data_root`` is where S3 ``gt_path`` is resolved (default: bundle dir), same as the validator.
    """
    from pathlib import Path

    root = Path(bundle_dir)
    gt_root = Path(data_root) if data_root else root
    s1 = _read_jsonl(root / "predictions.jsonl")
    s3 = _read_jsonl(root / "split_manifest.jsonl")
    allowed = labeled_image_ids(s3, round_id)
    by_id = {r["image_id"]: r for r in s3}
    labeled = [r for r in s1 if r["image_id"] in allowed]
    # GT-readable scope (``labeled``) != fit set. The CLC, its feature scaling and every
    # statistic of L (rarity, novelty reference) use ``train_labeled`` = labeled pool only;
    # Calib GT is held out for calibration diagnostics / thresholds (plan Q12, §6: Calib picks
    # thresholds, it is never learned from).
    train_labeled = [r for r in labeled if by_id.get(r["image_id"], {}).get("split") == "pool"]
    calib = [r for r in labeled if by_id.get(r["image_id"], {}).get("split") == "calib"]
    unlabeled_pool = [r for r in s1 if r["image_id"] not in allowed
                      and by_id.get(r["image_id"], {}).get("split") == "pool"]
    gt: Dict[str, List[Dict[str, Any]]] = {}
    for img in sorted(allowed):
        with open(gt_root / by_id[img]["gt_path"], encoding="utf-8") as fh:
            gt[img] = json.load(fh).get("boxes", [])
    return {"labeled": labeled, "train_labeled": train_labeled, "calib": calib,
            "pool": unlabeled_pool, "gt": gt, "split": s3, "all": s1}


def record_scorable(record: Mapping[str, Any], mode: str) -> bool:
    """False when ``mode`` needs pre-NMS counts that this record does not have."""
    if mode == FEATURE_MODE_CONF_ONLY:
        return True
    return record.get("pre_nms_method") not in ("unavailable", None) and all(
        b.get("pre_nms_count") is not None for b in record.get("boxes", []))


def run_lius(calib_records: Sequence[Mapping[str, Any]],
             gt_by_image: Mapping[str, Sequence[Mapping[str, Any]]],
             split_rows: Sequence[Mapping[str, Any]],
             pool_records: Sequence[Mapping[str, Any]],
             round_id: int, agg: str = "max") -> Dict[str, Any]:
    """End-to-end entry for selector / pal_select: model, per-image box scores, image scores."""
    mode = choose_feature_mode(calib_records, pool_records)
    labeled = label_calibration_boxes(calib_records, gt_by_image, split_rows, round_id)
    model = fit_clc(labeled, mode, round_id)
    boxes = score_lius(pool_records, model)
    return {
        "model": model,
        "estimator_id": model.estimator_id,
        "params": model.export_params(),
        "box_scores": boxes,
        "image_scores": aggregate_image(boxes, agg),
    }
