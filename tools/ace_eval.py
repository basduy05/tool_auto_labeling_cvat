"""ACE P4: the ONLY tool that reads Test GT. Runs only against an intact ace_lock.json.

    python -X utf8 tools/ace_eval.py --lock runs/ace/ace_lock.json --test-gt-root <dir> \\
        --out runs/ace/test_eval.json [--round-s1 1=<S1> 2=<S1> ...] [--figures-dir runs/ace]

1. Recompute every hash in the lock (files, test ids, code). Any difference -> exit 2, no GT opened.
2. For each S3 Test id: load_verified_gt(..., expected_split="test"); every access goes to
   <out dir>/test_gt_access.log. Then T-04 edit ops (B_full) and TP/FP matching (match_tp).
3. Metrics: Brier/ECE of p_tp vs raw conf; Spearman of effort_score / n_pred / (1 - mean conf)
   with B_full, B_visible, B_add + 95% group-bootstrap CI (S3 group_id, 2000, seed 31);
   quality_score coverage; sensitivity without needs_adjudication; Precision@k (absolute Calib
   threshold); routing table; review hints vs matcher ops; weak classes on Test vs Pool; Q11.
effort_score is a ranking score for visible effort, not a B_full prediction.
"""
import argparse
import collections
import datetime as dt
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from m31_core.ace import edit_ops, gt_io  # noqa: E402
from m31_core.ace import review_hints as RH  # noqa: E402
from m31_core.ace import stats as ST  # noqa: E402
from m31_core.ace.common import box_kind_map, iter_jsonl, read_json, read_jsonl, sha256_file, sha256_ids, write_json  # noqa: E402
from m31_core.pal import lius as L  # noqa: E402

N_BOOT = 2000
Q11_RHO, Q11_P = 0.5, 0.01


class LockError(Exception):
    pass


def _sibling(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _resolve(p):
    p = Path(p)
    return p if p.is_absolute() else (Path.cwd() / p)


def verify_lock(lock, code_root=ROOT):
    bad = []
    for k, f in lock["files"].items():
        path = _resolve(f["path"])
        if not path.is_file() or sha256_file(path) != f["sha256"]:
            bad.append(f"file {k} ({f['path']})")
    now = _sibling("ace_lock").code_hashes(code_root)
    for path, sha in lock["code"].items():
        if now.get(path) != sha:
            bad.append(f"code {path}")
    for path in set(now) - set(lock["code"]):
        bad.append(f"code {path} (new, not in lock)")
    s3 = read_jsonl(_resolve(lock["files"]["split_manifest"]["path"]))
    test_ids = sorted(r["image_id"] for r in s3 if r["split"] == "test")
    if sha256_ids(test_ids) != lock["test_ids"]["ids_sha256"]:
        bad.append("test_ids")
    lock_mod = _sibling("ace_lock")
    tl = lock.get("test_lock")
    tl_path = _resolve(tl["path"]) if tl else None
    if tl is None or not tl_path.is_file() or lock_mod.sha256_lf(tl_path) != tl["sha256_lf"] \
            or tl["sha256_lf"] != lock.get("original_test_lock_sha256"):
        bad.append("P4 test lock")
        tl_path = None
    needed = ("inputs", "policy", "clc_params", "s1", "split_manifest", "baseline_scores", "scores",
              "scores_meta", "baseline_meta")
    if not bad and all(k in lock["files"] for k in needed):
        bad += ["link: " + e for e in lock_mod.link_errors(
            {k: _resolve(f["path"]) for k, f in lock["files"].items()}, tl_path)]
    elif not bad:
        bad.append("lock lacks run metadata (old lock schema)")
    if bad:
        raise LockError("lock mismatch: " + "; ".join(bad))
    return s3, test_ids


# ---------------------------------------------------------------- metric helpers
def corr_block(score, target, groups, boot=True):
    out = ST.spearman(score, target)
    out["ci95_group"] = ST.group_bootstrap_spearman(score, target, groups, n_boot=N_BOOT)["ci95"] if (
        boot and out["rho"] is not None) else None
    return out


def precision_at_k(effort, bfull, ids, thr, ks=(50, 100)):
    order = sorted(range(len(ids)), key=lambda i: (-effort[i], ids[i]))
    base = float(np.mean([b >= thr for b in bfull]))
    out = {"threshold": thr, "base_rate": base}
    for k in ks:
        top = order[:min(k, len(order))]
        out[f"p@{k}"] = float(np.mean([bfull[i] >= thr for i in top])) if top else None
    return out


def routing_table(rows):
    groups = collections.defaultdict(list)
    for r in rows:
        key = "no_boxes" if r["n_pred"] == 0 else ("unavailable" if r["effort"] is None else r["route"])
        groups[key].append(r)
    return {k: {"n": len(v), "B_full_mean": float(np.mean([r["B_full"] for r in v])),
                "B_full_median": float(np.median([r["B_full"] for r in v])),
                "B_add_mean": float(np.mean([r["B_add"] for r in v])),
                "share_B_full_0": float(np.mean([r["B_full"] == 0 for r in v]))}
            for k, v in sorted(groups.items())}


def hint_vs_ops(ace_rows, box_kind, add_by_image):
    acc = {t: {"tp": 0, "fp": 0, "fn": 0, "tp_box_hinted": 0, "n_tp_boxes": 0} for t in RH.BOX_HINT_TYPES}
    examples = {t: {"hit": [], "miss": []} for t in RH.BOX_HINT_TYPES}
    for iid, ace in ace_rows:
        for b in ace["boxes"]:
            kind = box_kind.get((iid, b["box_id"]))
            if kind not in RH.EVAL_KINDS:
                continue
            got = {h["type"] for h in b["review_hints"]}
            for t, targets in RH.HINT_TARGETS.items():
                pos, pred = kind in targets, t in got
                v = acc[t]
                v["tp"] += pos and pred; v["fp"] += pred and not pos; v["fn"] += pos and not pred
                if kind == "TP":
                    v["n_tp_boxes"] += 1; v["tp_box_hinted"] += pred
                if pred:
                    ex = examples[t]["hit" if pos else "miss"]
                    if len(ex) < 3:
                        ex.append({"image_id": iid, "box_id": b["box_id"], "kind": kind})
    for t, v in acc.items():
        v["precision"] = v["tp"] / (v["tp"] + v["fp"]) if v["tp"] + v["fp"] else None
        v["recall"] = v["tp"] / (v["tp"] + v["fn"]) if v["tp"] + v["fn"] else None
        v["tp_box_hint_rate"] = v["tp_box_hinted"] / v["n_tp_boxes"] if v["n_tp_boxes"] else None
        v["examples"] = examples[t]
    flagged = {iid for iid, ace in ace_rows if any(h["type"] == "suspected_missed" for h in ace["region_hints"])}
    with_add = {iid for iid, a in add_by_image.items() if a > 0}
    acc["suspected_missed"] = {
        "level": "image", "n_flagged": len(flagged), "n_images_with_add": len(with_add),
        "precision": (len(flagged & with_add) / len(flagged)) if flagged else None,
        "recall": len(flagged & with_add) / len(with_add) if with_add else None,
        "note": "only images without detections are flagged; recall is structurally tiny"}
    return acc


def weak_vs_pool(test_status, pool_report):
    test_pairs = {(c, k) for k, per in test_status.items() for c, r in per.items() if r["status"] == "confirmed_weak"}
    if pool_report is None:
        return {"test_confirmed": sorted(map(list, test_pairs)), "pool_report": None}
    pool_pairs = {(c, w["kind"]) for c, s in pool_report["classes"].items() for w in s["weak_kinds"]}
    return {"test_confirmed": sorted(map(list, test_pairs)), "pool_suspected": sorted(map(list, pool_pairs)),
            "both": sorted(map(list, test_pairs & pool_pairs)),
            "pool_only": sorted(map(list, pool_pairs - test_pairs)),
            "test_only": sorted(map(list, test_pairs - pool_pairs)),
            "note": "Pool has no `missed` kind in this version"}


def q11(corr):
    rho, p, ci = corr["rho"], corr["p"], corr.get("ci95_group")
    passed = rho is not None and p is not None and rho >= Q11_RHO and p < Q11_P
    robust = "not_run" if ci is None else bool(ci[0] >= Q11_RHO)
    verdict = ("đạt cổng" + ("" if robust is True else " nhưng chưa vững" if robust is False else
                             " (bootstrap chưa chạy)")) if passed else "không đạt cổng"
    return {"definition": f"rho(effort_score, B_full) >= {Q11_RHO} and p < {Q11_P}", "rho": rho, "p": p,
            "n": corr["n"], "rho_ci": ci, "q11_passed": passed, "q11_robust": robust, "verdict": verdict}


def bfull_by_round(round_s1, test_ids, gt_cache, s3_by):
    out = {}
    for rid, path in sorted(round_s1.items()):
        vals, groups = [], []
        for rec in iter_jsonl(path):
            if rec["image_id"] in gt_cache:
                vals.append(edit_ops.edit_ops_for_image(rec, gt_cache[rec["image_id"]])["B_full"])
                groups.append(s3_by[rec["image_id"]].get("group_id"))
        if len(vals) != len(test_ids):
            raise ValueError(f"round {rid} S1 covers {len(vals)} of {len(test_ids)} Test images")
        out[str(rid)] = {"n": len(vals), "B_full_mean": float(np.mean(vals)),
                         "ci95_group": ST.group_bootstrap_mean(vals, groups), "s1_sha256": sha256_file(path)}
    return out


# ---------------------------------------------------------------- main evaluation
def evaluate(lock_path, gt_root, out_path, round_s1=None, figures_dir=None):
    lock = read_json(lock_path)
    s3, test_ids = verify_lock(lock)                        # raises LockError before any GT access
    policy = read_json(_resolve(lock["files"]["policy"]["path"]))
    RH.verify_policy(policy)
    tset = set(test_ids)
    s3_by = {r["image_id"]: r for r in s3}
    scores = {r["image_id"]: r for r in iter_jsonl(_resolve(lock["files"]["scores"]["path"])) if r["image_id"] in tset}
    s1 = {r["image_id"]: r for r in iter_jsonl(_resolve(lock["files"]["s1"]["path"])) if r["image_id"] in tset}
    if set(scores) != tset or set(s1) != tset:
        raise ValueError("scores / S1 do not cover the Test ids")
    log_path = Path(out_path).parent / "test_gt_access.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    rows, boxes_p, boxes_conf, boxes_y, bfull_rows, gt_cache = [], [], [], [], [], {}
    with open(log_path, "a", encoding="utf-8", newline="\n") as log:
        log.write(f"# ace_eval {dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')} "
                  f"lock={sha256_file(lock_path)} gt_root={Path(gt_root).as_posix()}\n")
        for iid in test_ids:
            row3 = s3_by[iid]
            gt = gt_io.load_verified_gt(row3, gt_root, "test")
            log.write(f"{iid}\t{row3['gt_path']}\t{row3['gt_sha256']}\n")
            gt_cache[iid] = gt
            ops = edit_ops.edit_ops_for_image(s1[iid], gt)
            bfull_rows.append({"image_id": iid, **{k: v for k, v in ops.items() if k != "image_id"}})
            sc, ace = scores[iid], scores[iid]["ace"]
            p_tp = {b["box_id"]: b["p_tp"] for b in sc["boxes"]}
            for box, y in L.match_tp([s1[iid]], {iid: gt.get("boxes", [])}):
                if p_tp.get(box["box_id"]) is not None:
                    boxes_p.append(p_tp[box["box_id"]]); boxes_conf.append(float(box["conf"])); boxes_y.append(y)
            confs = [float(b["conf"]) for b in s1[iid]["boxes"]]
            rows.append({"image_id": iid, "group": row3.get("group_id"), "effort": ace["effort_score"],
                         "route": ace["route_proxy"], "level": ace["effort_proxy"], "n_pred": len(confs),
                         "inv_conf": (1 - float(np.mean(confs))) if confs else 0.0,
                         "quality": sc.get("quality_score"), "B_full": ops["B_full"],
                         "B_visible": ops["B_visible"], "B_add": ops["B_add"], "adj": ops["needs_adjudication"]})

    ok = [r for r in rows if r["effort"] is not None]
    g = [r["group"] for r in ok]
    corr = {}
    for name, key in (("effort_score", "effort"), ("n_pred", "n_pred"), ("one_minus_mean_conf", "inv_conf")):
        x = [r[key] for r in ok]
        corr[name] = {t: corr_block(x, [r[t] for r in ok], g, boot=(t == "B_full" or name == "effort_score"))
                      for t in ("B_full", "B_visible", "B_add")}
    qrows = [r for r in rows if r["quality"] is not None]
    quality = {"coverage": len(qrows) / len(rows),
               "spearman_vs_B_full": ST.spearman([r["quality"] for r in qrows], [r["B_full"] for r in qrows])}
    no_adj = [r for r in ok if not r["adj"]]
    sensitivity = {"n_excluded": len(ok) - len(no_adj),
                   "effort_vs_B_full": ST.spearman([r["effort"] for r in no_adj], [r["B_full"] for r in no_adj])}
    p_at_k = precision_at_k([r["effort"] for r in ok], [r["B_full"] for r in ok], [r["image_id"] for r in ok],
                            policy["bfull_high_threshold"])
    box_kind = box_kind_map(bfull_rows)
    hints = hint_vs_ops([(i, scores[i]["ace"]) for i in test_ids], box_kind,
                        {r["image_id"]: r["B_add"] for r in bfull_rows})
    report_mod = _sibling("ace_class_report")
    tc, confusion = report_mod.labelled_counts(bfull_rows)
    test_status = {k: ST.weak_status(v, policy["weak_class_rule"], labelled=True) for k, v in tc.items()}
    pool_report = read_json(_resolve(lock["files"]["pool_report"]["path"])) if "pool_report" in lock["files"] else None
    result = {
        "schema_version": "m31.ace.test_eval.v1", "test_status": "evaluated",
        "round_id": lock["round_id"], "policy_id": lock["policy_id"], "lock_sha256": sha256_file(lock_path),
        "n_test_images": len(rows), "n_scored": len(ok), "n_boxes_labelled": len(boxes_y),
        "effort_score_note": "ranking score for visible effort (expected_fp); not a B_full prediction",
        "p_tp_calibration": {"brier_p_tp": ST.brier(boxes_p, boxes_y), "brier_raw_conf": ST.brier(boxes_conf, boxes_y),
                             "reliability_p_tp": ST.reliability(boxes_p, boxes_y),
                             "reliability_conf": ST.reliability(boxes_conf, boxes_y)},
        "spearman": corr, "quality_score": quality, "sensitivity_without_adjudication": sensitivity,
        "precision_at_k": p_at_k, "routing_table": routing_table(rows),
        "B_add_share": sum(r["B_add"] for r in rows) / max(1, sum(r["B_full"] for r in rows)),
        "review_hints_vs_ops": hints,
        "weak_classes_test": {"status": test_status,
                              "confusion_pred_to_gt": [{"pred": p, "gt": q, "n": n} for (p, q), n in
                                                       confusion.most_common(15)]},
        "weak_test_vs_pool": weak_vs_pool(test_status, pool_report),
        "q11": q11(corr["effort_score"]["B_full"]),
        "bootstrap": {"unit": "S3 group_id", "n_boot": N_BOOT, "seed": ST.SEED},
        "gt_access_log": log_path.name,
    }
    if round_s1:
        result["B_full_by_round"] = bfull_by_round(round_s1, test_ids, gt_cache, s3_by)
    if figures_dir:
        result["figures"] = make_figures(Path(figures_dir), result, ok)
    write_json(out_path, result)
    return result


def make_figures(out_dir, result, ok):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    made = []
    fig, ax = plt.subplots(figsize=(4.5, 4.5))
    for key, label in (("reliability_p_tp", "p_tp (CLC)"), ("reliability_conf", "conf thô")):
        b = result["p_tp_calibration"][key]["bins"]
        ax.plot([x["mean_p"] for x in b], [x["tp_rate"] for x in b], marker="o", label=label)
    ax.plot([0, 1], [0, 1], color="#999", lw=1, ls="--")
    ax.set_xlabel("xác suất dự đoán"); ax.set_ylabel("tỷ lệ TP thật"); ax.legend(); ax.set_title("Hiệu chuẩn trên Test")
    fig.tight_layout(); fig.savefig(out_dir / "fig_reliability.png", dpi=130); plt.close(fig)
    made.append("fig_reliability.png")
    fig, ax = plt.subplots(figsize=(5, 4.2))
    ax.scatter([r["effort"] for r in ok], [r["B_full"] for r in ok], s=8, alpha=0.4)
    c = result["spearman"]["effort_score"]["B_full"]
    ax.set_xlabel("effort_score (expected_fp)"); ax.set_ylabel("B_full (T-04)")
    ax.set_title(f"Test: Spearman ρ = {c['rho']:.3f}" if c["rho"] is not None else "Test")
    fig.tight_layout(); fig.savefig(out_dir / "fig_effort_vs_bfull.png", dpi=130); plt.close(fig)
    made.append("fig_effort_vs_bfull.png")
    if "B_full_by_round" in result:
        rr = result["B_full_by_round"]
        ks = sorted(rr, key=int)
        means = [rr[k]["B_full_mean"] for k in ks]
        err = [[m - rr[k]["ci95_group"][0] for k, m in zip(ks, means)],
               [rr[k]["ci95_group"][1] - m for k, m in zip(ks, means)]]
        fig, ax = plt.subplots(figsize=(5, 3.8))
        ax.errorbar([int(k) for k in ks], means, yerr=err, marker="o", capsize=3)
        ax.set_xlabel("vòng PAL"); ax.set_ylabel("B_full trung bình trên Test")
        fig.tight_layout(); fig.savefig(out_dir / "fig_bfull_by_round.png", dpi=130); plt.close(fig)
        made.append("fig_bfull_by_round.png")
    return made


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lock", required=True)
    ap.add_argument("--test-gt-root", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--round-s1", nargs="*", default=[], help="R=path to S1 of earlier rounds (optional)")
    ap.add_argument("--figures-dir")
    args = ap.parse_args(argv)
    try:
        round_s1 = {int(k): v for k, v in (x.split("=", 1) for x in args.round_s1)}
        res = evaluate(args.lock, args.test_gt_root, args.out, round_s1, args.figures_dir)
    except LockError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001
        print(f"ace_eval failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"q11": res["q11"], "precision_at_k": res["precision_at_k"],
                      "brier": {k: res["p_tp_calibration"][k] for k in ("brier_p_tp", "brier_raw_conf")}},
                     indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
