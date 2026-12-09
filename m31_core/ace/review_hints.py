"""Per-box review hints and the `ace` block of a PAL score row (m31.ace.score.v1).

Hints are heuristics that say "look at this box", never "this box is wrong". Only matcher
operations on labelled data confirm an error. Every rule uses S1 + CLC output only (no GT).

  type                   rule (parameters frozen in effort_policy.json)              matcher kinds it targets
  suspected_spurious     p_tp < t_fp                                                 delete
  suspected_duplicate    same class, IoU >= t_dup with a higher-conf box             delete
  class_conflict         other class, IoU >= t_cc (competing_class recorded)         relabel | both
  localization_mismatch  |log(w/h) - mu_c| / sd_c > t_ar (class stats from L GT)     resize | both
                         or box touches the image border and p_tp < edge_p_tp
  suspected_missed       image-level only: image has no detection                    image has add >= 1

effort_score = expected_fp (a ranking score for the visible part of the correction effort;
it is not a prediction of B_full and does not see missed objects).
"""
import math
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np

ACE_SCHEMA = "m31.ace.score.v1"
HINT_TARGETS = {
    "suspected_spurious": ("delete",),
    "suspected_duplicate": ("delete",),
    "class_conflict": ("relabel", "both"),
    "localization_mismatch": ("resize", "both"),
}
BOX_HINT_TYPES = tuple(HINT_TARGETS)
ROUTE_MAP = {"low": "Full-assisted", "medium": "Hybrid-assisted", "high": "Manual"}
EDGE_TOL_PX = 1.0


def iou_matrix(xyxy: np.ndarray) -> np.ndarray:
    a = np.asarray(xyxy, dtype=np.float64).reshape(-1, 4)
    if not len(a):
        return np.zeros((0, 0))
    x1 = np.maximum(a[:, None, 0], a[None, :, 0]); y1 = np.maximum(a[:, None, 1], a[None, :, 1])
    x2 = np.minimum(a[:, None, 2], a[None, :, 2]); y2 = np.minimum(a[:, None, 3], a[None, :, 3])
    inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
    area = np.clip(a[:, 2] - a[:, 0], 0, None) * np.clip(a[:, 3] - a[:, 1], 0, None)
    union = area[:, None] + area[None, :] - inter
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(union > 0, inter / union, 0.0)
    np.fill_diagonal(out, 0.0)
    return out


def log_aspect(xyxy: Sequence[float]) -> Optional[float]:
    w, h = float(xyxy[2]) - float(xyxy[0]), float(xyxy[3]) - float(xyxy[1])
    if w <= 0 or h <= 0:
        return None
    return math.log(w / h)


def class_aspect_stats(gt_boxes_by_class: Mapping[str, List[float]], min_n: int = 20) -> Dict[str, Dict[str, float]]:
    """mean / sd of log(w/h) per class from L GT boxes (non-ignored). Classes with < min_n boxes omitted."""
    out = {}
    for cls, vals in sorted(gt_boxes_by_class.items()):
        v = np.asarray(vals, dtype=np.float64)
        if len(v) >= min_n and float(v.std()) > 0:
            out[cls] = {"mean": float(v.mean()), "sd": float(v.std()), "n": int(len(v))}
    return out


class ImageGeometry:
    """Pre-computed per-image quantities so threshold grids do not recompute IoUs."""

    def __init__(self, s1_record: Mapping[str, Any], p_tp: Mapping[str, float]):
        self.image_id = s1_record["image_id"]
        self.width = float(s1_record.get("image_width") or 0)
        self.height = float(s1_record.get("image_height") or 0)
        self.boxes = list(s1_record.get("boxes", []))
        self.ids = [b["box_id"] for b in self.boxes]
        if len(set(self.ids)) != len(self.ids):
            raise ValueError(f"{self.image_id}: duplicate box_id inside one image")
        self.cls = [b["class_name"] for b in self.boxes]
        self.conf = [float(b["conf"]) for b in self.boxes]
        self.p_tp = [p_tp.get(b["box_id"]) for b in self.boxes]
        self.iou = iou_matrix([b["xyxy"] for b in self.boxes])
        self.aspect = [log_aspect(b["xyxy"]) for b in self.boxes]
        self.edge = [self._touches_edge(b["xyxy"]) for b in self.boxes]

    def _touches_edge(self, xyxy) -> bool:
        if not self.width or not self.height:
            return False
        x1, y1, x2, y2 = map(float, xyxy)
        return x1 <= EDGE_TOL_PX or y1 <= EDGE_TOL_PX or x2 >= self.width - EDGE_TOL_PX or \
            y2 >= self.height - EDGE_TOL_PX


def box_hints(geo: ImageGeometry, params: Mapping[str, float],
              aspect_stats: Mapping[str, Mapping[str, float]]) -> Tuple[Dict[str, List[Dict[str, Any]]], Dict[str, str]]:
    """-> ({box_id: [hint, ...]}, {box_id: competing_class})."""
    hints: Dict[str, List[Dict[str, Any]]] = {i: [] for i in geo.ids}
    competing: Dict[str, str] = {}
    n = len(geo.ids)
    for i in range(n):
        bid = geo.ids[i]
        p = geo.p_tp[i]
        if p is not None and p < params["t_fp"]:
            hints[bid].append({"type": "suspected_spurious", "reason": "LOW_P_TP_REVIEW", "score": round(1.0 - p, 6)})
        same = [j for j in range(n) if j != i and geo.cls[j] == geo.cls[i] and geo.iou[i, j] >= params["t_dup"]
                and (geo.conf[j], geo.ids[j]) > (geo.conf[i], geo.ids[i])]
        if same:
            hints[bid].append({"type": "suspected_duplicate", "reason": "SAME_CLASS_OVERLAP_REVIEW",
                               "score": round(float(max(geo.iou[i, j] for j in same)), 6)})
        other = [j for j in range(n) if j != i and geo.cls[j] != geo.cls[i] and geo.iou[i, j] >= params["t_cc"]]
        if other:
            j = max(other, key=lambda k: (geo.iou[i, k], geo.conf[k]))
            competing[bid] = geo.cls[j]
            hints[bid].append({"type": "class_conflict", "reason": "OTHER_CLASS_OVERLAP_REVIEW",
                               "score": round(float(geo.iou[i, j]), 6)})
        st = aspect_stats.get(geo.cls[i])
        a = geo.aspect[i]
        if st is not None and a is not None:
            z = abs(a - st["mean"]) / st["sd"]
            if z > params["t_ar"]:
                hints[bid].append({"type": "localization_mismatch", "reason": "ASPECT_OUTLIER_REVIEW",
                                   "score": round(float(z), 6)})
                continue
        if geo.edge[i] and p is not None and p < params["edge_p_tp"]:
            hints[bid].append({"type": "localization_mismatch", "reason": "EDGE_TRUNCATED_REVIEW",
                               "score": round(1.0 - p, 6)})
    return hints, competing


def effort_level(effort_score: Optional[float], thresholds: Mapping[str, float]) -> Optional[str]:
    if effort_score is None:
        return None
    if effort_score < thresholds["t50"]:
        return "low"
    return "medium" if effort_score < thresholds["t85"] else "high"


def ace_block(score_row: Mapping[str, Any], s1_record: Mapping[str, Any], policy: Mapping[str, Any]) -> Dict[str, Any]:
    """The `ace` object added to one m31.pal.score.v1 row. Old fields of the row are never touched."""
    if score_row["image_id"] != s1_record["image_id"]:
        raise ValueError("score row and S1 record differ")
    status = score_row["assessment_status"]
    p_tp = {b["box_id"]: b["p_tp"] for b in score_row.get("boxes", [])}
    n_boxes = len(s1_record.get("boxes", []))
    region_hints: List[Dict[str, Any]] = []
    if status != "ok":
        effort, level, route = None, None, "Manual"
        reasons = ["UNAVAILABLE_SCORE_REVIEW"]
    elif n_boxes == 0:
        effort, level, route = 0.0, None, "Manual"
        reasons = ["NO_BOXES_REVIEW"]
        region_hints.append({"type": "suspected_missed", "reason": "NO_BOXES_REVIEW", "class_name": None})
    else:
        effort = float(score_row["expected_fp"])
        level = effort_level(effort, policy["effort"]["thresholds"])
        route = ROUTE_MAP[level]
        reasons = []
    geo = ImageGeometry(s1_record, p_tp)
    rules = policy["review_hint_rules"]
    hints, competing = box_hints(geo, rules["params"], rules["aspect_stats"]) if status == "ok" else (
        {i: [] for i in geo.ids}, {})
    boxes = []
    for b in s1_record.get("boxes", []):
        row = {"box_id": b["box_id"], "class_name": b["class_name"], "xyxy": list(b["xyxy"]),
               "p_tp": p_tp.get(b["box_id"]), "review_hints": hints[b["box_id"]]}
        if b["box_id"] in competing:
            row["competing_class"] = competing[b["box_id"]]
        boxes.append(row)
    review = sorted((b for b in boxes if b["review_hints"]),
                    key=lambda b: (-max(h["score"] for h in b["review_hints"]), b["box_id"]))
    return {
        "ace_schema_version": ACE_SCHEMA,
        "policy_id": policy["policy_id"],
        "effort_score": effort,
        "effort_proxy": level,
        "route_proxy": route,
        "decision": ["review"],
        "effort_validated": bool(policy.get("effort_validated", False)),
        "reasons": reasons,
        "region_hints": region_hints,
        "boxes": boxes,
        "review_boxes": [b["box_id"] for b in review],
    }


# ---------------------------------------------------------------- policy identity + hint scoring
POLICY_SCHEMA = "m31.ace.effort_policy.v1"
EVAL_KINDS = ("TP", "delete", "relabel", "resize", "both")  # boxes the matcher judged (ignore etc. excluded)


def policy_id_of(policy: Mapping[str, Any]) -> str:
    """sha256[:12] of the canonical JSON of the policy without its policy_id."""
    import hashlib
    import json
    body = {k: v for k, v in policy.items() if k != "policy_id"}
    text = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def verify_policy(policy: Mapping[str, Any]) -> None:
    if policy.get("schema_version") != POLICY_SCHEMA:
        raise ValueError(f"policy schema_version must be {POLICY_SCHEMA}")
    if policy.get("policy_id") != policy_id_of(policy):
        raise ValueError("policy_id does not match the policy content (edited?)")


def hint_confusion(geos: Sequence[ImageGeometry], box_kind: Mapping[tuple, str], params: Mapping[str, float],
                   aspect_stats: Mapping[str, Mapping[str, float]], types: Sequence[str] = BOX_HINT_TYPES
                   ) -> Dict[str, Dict[str, Any]]:
    """Per hint type: tp/fp/fn/precision/recall/f1 against matcher kinds, plus hinted-TP rate.

    A box is positive for a type when its matcher kind is in HINT_TARGETS[type]; `both` counts
    for class_conflict AND localization_mismatch. Boxes with kinds outside EVAL_KINDS are skipped.
    """
    c = {t: {"tp": 0, "fp": 0, "fn": 0, "tp_box_hinted": 0, "n_tp_boxes": 0} for t in types}
    for geo in geos:
        hints, _ = box_hints(geo, params, aspect_stats)
        for bid in geo.ids:
            kind = box_kind.get((geo.image_id, bid))
            if kind not in EVAL_KINDS:
                continue
            got = {h["type"] for h in hints[bid]}
            for t in types:
                pos, pred = kind in HINT_TARGETS[t], t in got
                c[t]["tp"] += pos and pred
                c[t]["fp"] += (not pos) and pred
                c[t]["fn"] += pos and not pred
                if kind == "TP":
                    c[t]["n_tp_boxes"] += 1
                    c[t]["tp_box_hinted"] += pred
    for t, v in c.items():
        p = v["tp"] / (v["tp"] + v["fp"]) if v["tp"] + v["fp"] else None
        r = v["tp"] / (v["tp"] + v["fn"]) if v["tp"] + v["fn"] else None
        v.update(precision=p, recall=r, f1=(2 * p * r / (p + r)) if p and r else 0.0,
                 tp_box_hint_rate=(v["tp_box_hinted"] / v["n_tp_boxes"]) if v["n_tp_boxes"] else None)
    return c
