"""ACE P2: freeze effort_policy.json from Calib only (L supplies class aspect statistics).

    python -X utf8 tools/ace_policy.py --clc-params runs/ace/clc_params.json --s1 <S1> \\
        --split-manifest <S3> --gt-root <data_root> --round R --inputs runs/ace/inputs.json \\
        --calib-bfull runs/ace/calib_bfull.jsonl --l-bfull runs/ace/l_bfull.jsonl \\
        --out runs/ace/effort_policy.json

effort_score = expected_fp (ranking score for the visible part of correction effort; it does not
predict add). Thresholds t50/t85 = percentiles of effort_score over Calib images with boxes.
Hint thresholds: grid search per hint type, best F1 on Calib vs matcher ops, ties -> stricter.
bfull_high_threshold = Calib 85th percentile of B_full. No lock is written here.
GT opened: L only (aspect stats), through gt_io.load_verified_gt. Never Test, never unlabelled Pool.
"""
import argparse
import collections
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from m31_core.ace import gt_io  # noqa: E402
from m31_core.ace import review_hints as RH  # noqa: E402
from m31_core.ace import stats as ST  # noqa: E402
from m31_core.ace.common import iter_jsonl, read_json, read_jsonl, sha256_file, split_sets, write_json  # noqa: E402
from m31_core.pal import scoring as PS  # noqa: E402

GRID = {  # each list ordered strictest first, so ties keep the stricter value
    "t_fp": [0.3, 0.4, 0.5],
    "t_dup": [0.8, 0.7, 0.6],
    "t_cc": [0.8, 0.7, 0.6],
    "t_ar": [3.0, 2.5],
}
PARAM_TYPE = {"t_fp": "suspected_spurious", "t_dup": "suspected_duplicate", "t_cc": "class_conflict",
              "t_ar": "localization_mismatch"}
EDGE_P_TP = 0.7
DEFAULT = {"t_fp": 0.4, "t_dup": 0.7, "t_cc": 0.7, "t_ar": 3.0, "edge_p_tp": EDGE_P_TP}
WEAK_CLASS_RULE = {
    "kinds": {
        "missed": {"labelled_events": ["add"], "denominator": "n_gt", "pool_hint": None},
        "class_confusion": {"labelled_events": ["relabel", "both"], "denominator": "n_pred",
                            "pool_hint": ["class_conflict"]},
        "geometry": {"labelled_events": ["resize", "both"], "denominator": "n_pred",
                     "pool_hint": ["localization_mismatch"]},
        "spurious": {"labelled_events": ["delete"], "denominator": "n_pred",
                     "pool_hint": ["suspected_spurious", "suspected_duplicate"]},
    },
    "n_min_pool": 200, "n_min_labelled": 30,
    "ratio_to_median": 1.5, "min_abs_diff": 0.05,
    "labelled_extra": "Wilson 95% lower bound > pooled rate of the kind",
    "status": {"pool": "suspected_weak", "labelled": "confirmed_weak", "else": "not_flagged",
               "small": "insufficient_evidence", "L": "in_sample (no status)"},
    "note": "both counts in class_confusion AND geometry; not_flagged does not mean good",
}


def percentile(values, q) -> float:
    return float(np.percentile(np.asarray(values, dtype=np.float64), q))


def aspect_stats_from_L(s3_rows, gt_root, round_id, l_ids):
    by_id = {r["image_id"]: r for r in s3_rows}
    vals = collections.defaultdict(list)
    for iid in l_ids:
        gt = gt_io.load_verified_gt(by_id[iid], gt_root, "L", round_id)
        for b in gt.get("boxes", []):
            if b.get("ignore"):
                continue
            a = RH.log_aspect(b["xyxy"])
            if a is not None:
                vals[b["class_name"]].append(a)
    return RH.class_aspect_stats(vals)


def build(args):
    model = PS.load_clc(args.clc_params)
    if int(model.round_id) != args.round:
        raise ValueError(f"CLC round {model.round_id} != --round {args.round}")
    inputs = read_json(args.inputs)
    if int(inputs["round_id"]) != args.round:
        raise ValueError("inputs.json round differs")
    s3 = read_jsonl(args.split_manifest)
    sets = split_sets(s3, args.round)
    calib_ids = set(sets["calib"])
    calib_bf = {r["image_id"]: r for r in iter_jsonl(args.calib_bfull)}
    if set(calib_bf) != calib_ids:
        raise ValueError("calib_bfull does not cover exactly the S3 Calib ids")
    l_meta = read_json(str(args.l_bfull) + ".meta.json")
    if l_meta.get("round_id") != args.round or l_meta.get("n_images") != len(sets["L"]):
        raise ValueError("l_bfull meta does not match round / L size")

    # 1-2. score Calib (no GT in S1)
    s1_calib, rows = {}, {}
    for rec in iter_jsonl(args.s1):
        if rec["image_id"] in calib_ids:
            s1_calib[rec["image_id"]] = rec
            rows[rec["image_id"]] = PS.score_record(model, rec)
    if set(rows) != calib_ids:
        raise ValueError("S1 does not cover Calib")
    ok_boxed = [i for i in sorted(rows) if rows[i]["assessment_status"] == "ok" and s1_calib[i]["boxes"]]
    eff = {i: float(rows[i]["expected_fp"]) for i in ok_boxed}
    # 3. thresholds
    t50, t85 = percentile(list(eff.values()), 50), percentile(list(eff.values()), 85)
    thresholds = {"t50": t50, "t85": t85}

    # 5. hint grid on Calib vs matcher ops
    aspect = aspect_stats_from_L(s3, args.gt_root, args.round, sets["L"])
    box_kind = {b["box_id"]: b["kind"] for r in calib_bf.values() for b in r["box_ops"]}
    geos = [RH.ImageGeometry(s1_calib[i], {b["box_id"]: b["p_tp"] for b in rows[i]["boxes"]})
            for i in sorted(rows) if rows[i]["assessment_status"] == "ok"]
    chosen, grid_log = dict(DEFAULT), {}
    for param, values in GRID.items():
        htype, best = PARAM_TYPE[param], None
        grid_log[param] = []
        for v in values:
            conf = RH.hint_confusion(geos, box_kind, dict(chosen, **{param: v}), aspect, types=[htype])[htype]
            grid_log[param].append({"value": v, **{k: conf[k] for k in ("tp", "fp", "fn", "precision",
                                                                        "recall", "f1")}})
            if best is None or conf["f1"] > best[1]:
                best = (v, conf["f1"])
        chosen[param] = best[0]
    calib_hint_perf = RH.hint_confusion(geos, box_kind, chosen, aspect)

    # 6. B_full high
    bfull = {i: calib_bf[i]["B_full"] for i in sorted(calib_bf)}
    bfull_high = percentile(list(bfull.values()), 85)

    # descriptive on Calib (optimistic: same data as the thresholds)
    ok_all = [i for i in sorted(rows) if rows[i]["assessment_status"] == "ok"]
    rho = ST.spearman([float(rows[i]["expected_fp"]) for i in ok_all], [bfull[i] for i in ok_all])
    rho_visible = ST.spearman([float(rows[i]["expected_fp"]) for i in ok_all],
                              [calib_bf[i]["B_visible"] for i in ok_all])
    by_level = collections.defaultdict(list)
    for i in sorted(rows):
        if rows[i]["assessment_status"] != "ok":
            lvl = "unavailable"
        elif not s1_calib[i]["boxes"]:
            lvl = "no_boxes"
        else:
            lvl = RH.effort_level(eff[i], thresholds)
        by_level[lvl].append(bfull[i])
    level_table = {k: {"n": len(v), "B_full_mean": float(np.mean(v)), "B_full_median": float(np.median(v)),
                       "route_proxy": RH.ROUTE_MAP.get(k, "Manual")} for k, v in sorted(by_level.items())}
    empty = [i for i in sorted(rows) if not s1_calib[i]["boxes"]]
    policy = {
        "schema_version": RH.POLICY_SCHEMA,
        "round_id": args.round,
        "estimator_id": model.estimator_id,
        "feature_mode": model.feature_mode,
        "clc_params_sha256": sha256_file(args.clc_params),
        "checkpoint_sha256": inputs["checkpoint_sha256"],
        "fit_on": {"calib_ids_sha256": inputs["sets"]["calib"]["ids_sha256"], "n_calib": len(calib_ids),
                   "aspect_stats_from": "L", "L_ids_sha256": inputs["sets"]["L"]["ids_sha256"]},
        "effort": {
            "effort_score": "expected_fp",
            "definition": "ranking score for the visible part of correction effort (sum of 1 - p_tp); "
                          "it is not a prediction of B_full and does not predict add (missed objects)",
            "thresholds": thresholds,
            "threshold_basis": f"percentiles 50/85 of effort_score over {len(ok_boxed)} Calib images with boxes",
            "levels": {"low": "< t50", "medium": "[t50, t85)", "high": ">= t85"},
        },
        "effort_validated": False,
        "route_map": {**RH.ROUTE_MAP, "no_boxes": "Manual", "unavailable": "Manual"},
        "route_note": "every route keeps decision 'review'; Full-assisted means quick review, never skip",
        "review_hint_rules": {
            "params": chosen,
            "grid": {k: v for k, v in GRID.items()},
            "selection": "best F1 on Calib per hint type vs matcher kinds; ties -> stricter value",
            "targets": {k: list(v) for k, v in RH.HINT_TARGETS.items()},
            "suspected_missed": "image-level, image without detections (target: image with add >= 1)",
            "aspect_stats": aspect,
            "note": "hints say 'look here', not 'this is wrong'",
        },
        "bfull_high_threshold": bfull_high,
        "bfull_high_basis": "85th percentile of B_full on Calib (T-04 matcher); absolute threshold for Precision@k",
        "weak_class_rule": WEAK_CLASS_RULE,
        "calib_descriptive": {
            "warning": "optimistic: thresholds were chosen on this same Calib set; Test is the objective check",
            "spearman_effort_vs_B_full": rho,
            "spearman_effort_vs_B_visible": rho_visible,
            "B_full_by_level": level_table,
            "B_add_share": (sum(r["B_add"] for r in calib_bf.values()) /
                            max(1, sum(r["B_full"] for r in calib_bf.values()))),
            "empty_images": {"n": len(empty), "with_add": sum(calib_bf[i]["B_add"] > 0 for i in empty)},
            "hint_grid": grid_log,
            "hint_performance": calib_hint_perf,
        },
        "inputs": {"s1_sha256": sha256_file(args.s1), "split_manifest_sha256": sha256_file(args.split_manifest),
                   "calib_bfull_sha256": sha256_file(args.calib_bfull), "l_bfull_sha256": sha256_file(args.l_bfull),
                   "inputs_json_sha256": sha256_file(args.inputs)},
    }
    policy["policy_id"] = RH.policy_id_of(policy)
    RH.verify_policy(policy)
    return policy


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for a in ("--clc-params", "--s1", "--split-manifest", "--gt-root", "--inputs", "--calib-bfull", "--l-bfull",
              "--out"):
        ap.add_argument(a, required=True)
    ap.add_argument("--round", type=int, required=True)
    args = ap.parse_args(argv)
    try:
        policy = build(args)
    except Exception as exc:  # noqa: BLE001
        print(f"ace_policy failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    write_json(args.out, policy)
    d = policy["calib_descriptive"]
    print(json.dumps({"policy_id": policy["policy_id"], "thresholds": policy["effort"]["thresholds"],
                      "params": policy["review_hint_rules"]["params"],
                      "bfull_high_threshold": policy["bfull_high_threshold"],
                      "rho_calib": d["spearman_effort_vs_B_full"], "rho_visible": d["spearman_effort_vs_B_visible"],
                      "by_level": d["B_full_by_level"],
                      "hints": {t: {k: v[k] for k in ("precision", "recall", "f1")}
                                for t, v in d["hint_performance"].items()}}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
