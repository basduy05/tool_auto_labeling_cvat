"""Pure T-04 matcher wrapper: one S1 record + one GT record -> B_full and per-box operations.

No file access: callers load GT through ``gt_io.load_verified_gt`` (Calib / L in
tools/ace_bfull.py, Test only in tools/ace_eval.py). Matcher = the frozen primary snapshot
(pair_iou 0.50, keep_iou 0.75, Hungarian, class-agnostic pairing; m31/T04_MATCHER_DECISION.md).

Kinds per prediction: TP, delete, relabel (other class, IoU >= keep), resize (same class,
IoU < keep), both (other class and IoU < keep), ignore (inside a same-class ignore region),
unsupported, invalid_geometry. Per GT: add (missed), ignore, unsupported, invalid_geometry.
B_full = delete + relabel + resize + 2*both + add  (matcher definition).
"""
from collections import Counter
from typing import Any, Dict, Mapping, Sequence

from m31_core.ace.common import BDD10_CLASSES
from tools.m31_t04_compare.primary_snapshot import Box, edit_targets

PAIR_IOU = 0.50
KEEP_IOU = 0.75
VISIBLE_KINDS = ("delete", "relabel", "resize", "both")
MATCHER_ID = "t04_primary_snapshot:pair0.50:keep0.75"


def _boxes(rows: Sequence[Mapping[str, Any]], *, pred: bool):
    out = []
    for b in rows:
        out.append(Box(label=b["class_name"], xyxy=tuple(float(v) for v in b["xyxy"]),
                       confidence=float(b["conf"]) if pred else None,
                       ignored=bool(b.get("ignore", False)) if not pred else False))
    return out


def edit_ops_for_image(s1_record: Mapping[str, Any], gt_record: Mapping[str, Any],
                       classes: Sequence[str] = BDD10_CLASSES) -> Dict[str, Any]:
    if s1_record["image_id"] != gt_record["image_id"]:
        raise ValueError(f"image_id mismatch: S1 {s1_record['image_id']} vs GT {gt_record['image_id']}")
    preds = list(s1_record.get("boxes", []))
    gts = list(gt_record.get("boxes", []))
    res = edit_targets(_boxes(preds, pred=True), _boxes(gts, pred=False), set(classes),
                       pair_iou=PAIR_IOU, keep_iou=KEEP_IOU)
    pred_kind: Dict[int, Dict[str, Any]] = {}
    gt_kind: Dict[int, str] = {}
    for op in res["operations"]:
        if "pred_index" in op:
            pred_kind[op["pred_index"]] = op
        if "gt_index" in op and "pred_index" not in op:
            gt_kind[op["gt_index"]] = op["kind"]
    box_ops = []
    for i, b in enumerate(preds):
        op = pred_kind[i]
        row = {"box_id": b["box_id"], "class_name": b["class_name"], "xyxy": list(b["xyxy"]),
               "conf": b["conf"], "kind": op["kind"]}
        if "gt_index" in op:
            g = gts[op["gt_index"]]
            row["gt_id"] = g["gt_id"]
            row["gt_class"] = g["class_name"]
            row["iou"] = round(float(op["iou"]), 6)
        box_ops.append(row)
    missed = [{"gt_id": g["gt_id"], "class_name": g["class_name"], "xyxy": list(g["xyxy"])}
              for j, g in enumerate(gts) if gt_kind.get(j) == "add"]
    gt_other = Counter(k for k in gt_kind.values() if k != "add")
    counts = Counter({k: 0 for k in ("TP", "delete", "add", "relabel", "resize", "both", "ignore",
                                     "unsupported", "invalid_geometry")})
    counts.update(res["counts"])
    b_visible = counts["delete"] + counts["relabel"] + counts["resize"] + 2 * counts["both"]
    assert b_visible + counts["add"] == res["B_full"]
    return {
        "image_id": s1_record["image_id"],
        "B_full": int(res["B_full"]),
        "B_visible": int(b_visible),
        "B_add": int(counts["add"]),
        "counts": dict(counts),
        "n_pred": len(preds),
        "n_gt": len(gts),
        "n_gt_supported": int(res["N_GT_supported"]),
        "gt_excluded": dict(gt_other),
        "needs_adjudication": bool(res["needs_adjudication"]),
        "review_reasons": list(res["review_reasons"]),
        "box_ops": box_ops,
        "missed": missed,
    }
