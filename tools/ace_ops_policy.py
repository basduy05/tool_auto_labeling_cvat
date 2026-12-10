"""Choose the operational Full/Hybrid/Manual policy (m31.ace.ops_route_policy.v1) on Calib.

User-run, offline. Reads GT of the Calib split ONLY (S3 membership checked before any GT file is opened;
every opened file is logged with its sha). Never reads Test or unlabeled Pool GT, never fits or trains a
model: the CLC, effort policy, correction estimator and matcher stay as they are (locked artifacts).

Every threshold records the rule that produced it. The policy is written with
status=experimental_unvalidated and validated=false: Calib is development data and also the data the
thresholds were read from, so the Calib table in the report is a description, not a validation.

python -X utf8 tools/ace_ops_policy.py --profile bdd10_round5 --gt-root <data_root with Calib GT> --out runs/ace_ops
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from autocvat.services import ace_review as AR  # noqa: E402
from m31_core.ace import ops_route as OR  # noqa: E402
from m31_core.ace.edit_ops import edit_ops_for_image  # noqa: E402
from m31_core.ace.gt_io import load_verified_gt  # noqa: E402
from m31_core.pal import lius as L  # noqa: E402

GRID = [round(x, 2) for x in np.arange(0.05, 0.96, 0.05)]
BAND = 0.10             # local TP rate is read on [t, t+BAND) bands, so a few very confident boxes cannot hide a weak band
MIN_BAND_N = 30         # bands with fewer labelled boxes are reported but not used
KEEP_TARGET = 0.75      # every 0.10-wide p_tp band at/above keep_min: Calib TP rate >= 75% (a kept box is itself likely right)
DROP_TARGET = 0.40      # every 0.10-wide band at/below drop_max: Calib TP rate <= 40%. Edit-unit cost: keeping a box costs E[delete]=1-TP, dropping it costs E[add]=TP; dropping pays off when TP < 0.5, 0.40 leaves a margin
FULL_QUANTILE = 25      # Full: predicted total and add at or below the Calib 25th percentile
MIN_KEEP_FRACTION = 0.8  # "phần lớn hoặc toàn bộ box đạt điều kiện"
MANUAL_RATIO = 1.0      # same unit: expected edit units >= expected redraw units -> Manual
REFERENCE_OLD = {"router_r2_policy_v1": {"keep_min": 0.8, "drop_max": 0.1, "source": "configs/policy_v1.json"},
                 "rules_t09_v1_draft": {"keep_min": 0.7, "drop_max": 0.3, "source": "configs/rules_v1.json"},
                 "note": "Chỉ để tham khảo: ngưỡng của model/estimator cũ, không áp dụng và không được chứng minh cho CLC hiện tại."}


def tp_rate(p, y, mask):
    return float(y[mask].mean()) if mask.any() else None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--profile", required=True)
    ap.add_argument("--gt-root", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    out = Path(args.out)
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} đã có dữ liệu; chọn thư mục mới (không ghi đè)")
    rt = AR.runtime_for(ROOT, args.profile)
    if rt.correction.estimator is None:
        raise SystemExit("Profile chưa có correction estimator hợp lệ: " + str(rt.correction.info.get("reason")))
    s3_path = (rt.bundle_dir / rt.manifest["files"]["s3"]).resolve()
    s3 = [json.loads(s) for s in s3_path.read_text(encoding="utf-8").splitlines() if s.strip()]
    calib = sorted((r for r in s3 if r.get("split") == "calib"), key=lambda r: r["image_id"])
    classes = rt.manifest["class_names"]
    ident = {"round_id": set(), "weights_sha256": set(), "run_id": set()}

    rows, access = [], []
    for r3 in calib:
        rec = rt.record(r3["image_id"])
        if rec is None:
            raise SystemExit(f"Calib {r3['image_id']} thiếu trong S1")
        res = AR._score_record(rt, rec, ident)
        gt = load_verified_gt(r3, Path(args.gt_root), "calib")
        access.append({"image_id": r3["image_id"], "split": "calib", "gt_sha256": r3["gt_sha256"]})
        y = {b["box_id"]: v for b, v in L.match_tp([rec], {rec["image_id"]: gt.get("boxes", [])})}
        ops = edit_ops_for_image(rec, gt, classes)
        rows.append({"rec": rec, "res": res, "gt": gt, "y": y, "B_full": ops["B_full"],
                     "n_gt": ops.get("n_gt_supported", len(gt.get("boxes", [])))})

    p = np.array([b["p_tp"] for r in rows for b in r["res"]["score"]["boxes"] if b["p_tp"] is not None and r["y"].get(b["box_id"]) is not None])
    yv = np.array([r["y"][b["box_id"]] for r in rows for b in r["res"]["score"]["boxes"] if b["p_tp"] is not None and r["y"].get(b["box_id"]) is not None])
    curve = [{"t": t, "band": [t, round(t + BAND, 2)], "n_band": int(((p >= t) & (p < t + BAND)).sum()),
              "tp_rate_band": tp_rate(p, yv, (p >= t) & (p < t + BAND)),
              "n_ge": int((p >= t).sum()), "tp_rate_ge": tp_rate(p, yv, p >= t),
              "n_le": int((p <= t).sum()), "tp_rate_le": tp_rate(p, yv, p <= t)} for t in GRID]
    used = [c for c in curve if c["n_band"] >= MIN_BAND_N]
    keep = min((c["t"] for c in used if all(u["tp_rate_band"] >= KEEP_TARGET for u in used if u["t"] >= c["t"])), default=None)
    # drop_max = t: every used band lying entirely at/below t ([s, s+BAND) with s+BAND <= t) has TP rate <= target
    drop = max((t for t in GRID if t < (keep or 1) and any(u["t"] + BAND <= t + 1e-9 for u in used)
                and all(u["tp_rate_band"] <= DROP_TARGET for u in used if u["t"] + BAND <= t + 1e-9)), default=None)
    if keep is None or drop is None:
        raise SystemExit("Không tìm được ngưỡng thỏa mục tiêu trên Calib; không ghi policy")
    tot = np.array([r["res"]["correction"]["estimates"]["total_edit_units"] for r in rows
                    if r["rec"]["boxes"] and r["res"]["correction"].get("estimates", {}).get("total_edit_units") is not None])
    add = np.array([r["res"]["correction"]["estimates"]["add_boxes"] for r in rows
                    if r["rec"]["boxes"] and r["res"]["correction"].get("estimates", {}).get("add_boxes") is not None])
    corr_id = rt.correction.info.get("artifact_id")
    policy = {
        "schema_version": OR.POLICY_SCHEMA, "status": "experimental_unvalidated", "validated": False,
        "binds": {"estimator_id": rt.model.estimator_id, "clc_params_sha256": rt.clc_sha,
                  "checkpoint_sha256": rt.manifest["weights_sha256"], "round_id": rt.model.round_id,
                  "class_mapping_id": rt.manifest.get("class_mapping_id"), "correction_artifact_id": corr_id,
                  "effort_policy_id": rt.policy["policy_id"]},
        "box": {"keep_min_p_tp": keep, "drop_max_p_tp": drop, "review_hint_types": list(OR.SERIOUS_HINTS)},
        "full": {"min_keep_fraction": MIN_KEEP_FRACTION,
                 "max_total_edit_units": round(float(np.percentile(tot, FULL_QUANTILE)), 3),
                 "max_add_boxes": round(float(np.percentile(add, FULL_QUANTILE)), 3),
                 "allow_excluded_boxes": False, "allow_serious_hints": False, "require_estimator_components": ["total_edit_units", "add_boxes"]},
        "manual": {"min_edit_to_redraw_ratio": MANUAL_RATIO,
                   "redraw_estimate": "max(0, n_valid_boxes - E[delete]) + E[add]  (edit-unit T-04: mỗi box vẽ mới = 1)",
                   "no_detection": "Manual (không coi là ảnh sạch)", "no_keep_box": "Manual",
                   "scorer_unavailable": "Manual; Full/Hybrid bị chặn tự động"},
        "provenance": {
            "data": {"split": "calib", "n_images": len(rows), "n_boxes_labelled": int(len(p)),
                     "s3_sha256": AR.sha256_file(s3_path), "tp_event": "match_tp: cùng lớp, IoU ≥ 0,5 (định nghĩa của CLC)"},
            "keep_min_p_tp": f"ngưỡng nhỏ nhất trên lưới 0,05 mà mọi dải p_tp rộng {BAND} từ đó trở lên (n ≥ {MIN_BAND_N}) có tỷ lệ TP trên Calib ≥ {KEEP_TARGET}",
            "drop_max_p_tp": f"ngưỡng lớn nhất trên lưới 0,05 mà mọi dải p_tp rộng {BAND} nằm hẳn dưới nó (n ≥ {MIN_BAND_N}) có tỷ lệ TP trên Calib ≤ {DROP_TARGET}; lý do chi phí: giữ box tốn E[xóa] = 1 − TP, loại box tốn E[thêm lại] = TP",
            "min_keep_fraction": f"hằng số policy {MIN_KEEP_FRACTION} ('phần lớn box đạt điều kiện'), không học từ dữ liệu",
            "max_total_edit_units": f"phân vị {FULL_QUANTILE} của tổng thao tác dự đoán (correction estimator) trên ảnh Calib có detection",
            "max_add_boxes": f"phân vị {FULL_QUANTILE} của số box thêm dự đoán trên ảnh Calib có detection",
            "min_edit_to_redraw_ratio": "hằng số 1,0: điểm hòa vốn khi hai đại lượng cùng đơn vị edit-unit",
            "not_learned": "Không fit/train mô hình; CLC, effort policy, correction estimator và matcher giữ nguyên"},
        "reference_only": REFERENCE_OLD,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    policy["policy_id"] = OR.policy_id_of(policy)
    OR.verify_policy(policy)

    # --- description on Calib (the same data the thresholds came from: NOT a validation)
    per_route = {k: [] for k in OR.ROUTES}
    kept_y, review_y, excl_y = [], [], []
    for r in rows:
        res = r["res"]
        d = OR.decide(image_id=r["rec"]["image_id"], score_status=res["status"], score_row=res.get("score"),
                      ace=(res.get("score") or {}).get("ace"), correction=res.get("correction"), policy=policy,
                      classes=classes, width=r["rec"].get("image_width"), height=r["rec"].get("image_height"))
        for b in d["boxes"]:
            y = r["y"].get(b["box_id"])
            if y is not None:
                {"keep": kept_y, "review": review_y, "exclude": excl_y}[b["decision"]].append(y)
        sent = set(d["draft"]["Hybrid"])
        sub = {**r["rec"], "boxes": [b for b in r["rec"]["boxes"] if b["box_id"] in sent]}
        b_kept = edit_ops_for_image(sub, r["gt"], classes)["B_full"]
        per_route[d["route"]].append({"B_full_all": r["B_full"], "B_full_kept_only": b_kept, "redraw": r["n_gt"],
                                      "pred_total": (res["correction"].get("estimates") or {}).get("total_edit_units")})

    def stats(items):
        if not items:
            return {"n": 0}
        a = {k: np.array([i[k] for i in items], dtype=float) for k in ("B_full_all", "B_full_kept_only", "redraw")}
        return {"n": len(items), "mean_B_full_send_all": float(a["B_full_all"].mean()),
                "mean_B_full_send_kept_only": float(a["B_full_kept_only"].mean()),
                "mean_redraw": float(a["redraw"].mean()),
                "share_send_all_cheaper_than_redraw": float((a["B_full_all"] < a["redraw"]).mean()),
                "share_kept_only_cheaper_than_send_all": float((a["B_full_kept_only"] < a["B_full_all"]).mean())}
    totals = {"send_all_everywhere": sum(i["B_full_all"] for v in per_route.values() for i in v),
              "redraw_everywhere": sum(i["redraw"] for v in per_route.values() for i in v),
              "ops_policy": sum(i["B_full_all"] for i in per_route["Full"]) + sum(i["B_full_kept_only"] for i in per_route["Hybrid"])
              + sum(i["redraw"] for i in per_route["Manual"])}
    report = {"schema_version": "m31.ace.ops_route_calib_report.v1", "policy_id": policy["policy_id"],
              "status": "development_description_not_validation",
              "note": "Ngưỡng đọc từ chính Calib này; số dưới đây chỉ mô tả, không phải kiểm chứng độc lập. Không dùng Test cũ.",
              "threshold_curve": curve,
              "box_decisions": {k: {"n": len(v), "tp_rate": float(np.mean(v)) if v else None}
                                for k, v in (("keep", kept_y), ("review", review_y), ("exclude", excl_y))},
              "routes": {k: stats(v) for k, v in per_route.items()}, "totals_edit_units": totals}
    out.mkdir(parents=True, exist_ok=True)
    for name, data in (("ops_policy.json", policy), ("calib_report.json", report), ("gt_access_log.json", access)):
        (out / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"out": str(out), "policy_id": policy["policy_id"], "box": policy["box"], "full": policy["full"],
                      "routes": {k: v.get("n") for k, v in report["routes"].items()}, "totals": totals}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
