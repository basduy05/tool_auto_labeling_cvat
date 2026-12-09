"""ACE P3b: per-class weakness reports. Opens NO GT file (labelled numbers come from *_bfull.jsonl).

    python -X utf8 tools/ace_class_report.py --scores runs/ace/scores.jsonl --split-manifest <S3> --round R \\
        --calib-bfull runs/ace/calib_bfull.jsonl --l-bfull runs/ace/l_bfull.jsonl \\
        --policy runs/ace/effort_policy.json --out-dir runs/ace/

Four weakness kinds, each with its own rate and denominator (never merged):
  missed           labelled: add            / n GT of the class         Pool: none in this version
  class_confusion  labelled: relabel + both / n predictions             Pool: class_conflict hints
  geometry         labelled: resize + both  / n predictions             Pool: localization_mismatch hints
  spurious         labelled: delete         / n predictions             Pool: suspected_spurious + duplicate
`both` counts in class_confusion AND geometry.
Pool -> suspected_weak (no GT). Calib -> confirmed_weak. L -> in_sample appendix, no status.
Writes class_report_pool.json/.md and class_report_calib.json/.md.
"""
import argparse
import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from m31_core.ace import review_hints as RH  # noqa: E402
from m31_core.ace import stats as ST  # noqa: E402
from m31_core.ace.common import box_kind_map, iter_jsonl, read_json, read_jsonl, sha256_file, split_sets, write_json  # noqa: E402

KINDS = ("missed", "class_confusion", "geometry", "spurious")
LABELLED_EVENTS = {"class_confusion": ("relabel", "both"), "geometry": ("resize", "both"), "spurious": ("delete",)}
POOL_HINTS = {"class_confusion": ("class_conflict",), "geometry": ("localization_mismatch",),
              "spurious": ("suspected_spurious", "suspected_duplicate")}
GT_MATCHED = ("TP", "relabel", "resize", "both")


# ---------------------------------------------------------------- counting (pure, unit-tested)
def pool_counts(ace_rows):
    """ace_rows: iterable of (image_id, ace block). -> per-kind {cls: {k, n}}, per-class extras."""
    counts = {k: collections.defaultdict(lambda: {"k": 0, "n": 0}) for k in POOL_HINTS}
    extra = collections.defaultdict(lambda: {"n_boxes": 0, "images": set(), "p_tp_sum": 0.0, "p_tp_n": 0,
                                             "pairs": collections.Counter(), "examples": []})
    for iid, ace in ace_rows:
        for b in ace["boxes"]:
            c = b["class_name"]
            types = {h["type"] for h in b["review_hints"]}
            e = extra[c]
            e["n_boxes"] += 1
            e["images"].add(iid)
            if b["p_tp"] is not None:
                e["p_tp_sum"] += b["p_tp"]; e["p_tp_n"] += 1
            if b.get("competing_class"):
                e["pairs"][f"{c} -> {b['competing_class']}"] += 1
            for kind, hint_types in POOL_HINTS.items():
                counts[kind][c]["n"] += 1
                if types & set(hint_types):
                    counts[kind][c]["k"] += 1
            if types and len(e["examples"]) < 5:
                e["examples"].append({"image_id": iid, "box_id": b["box_id"], "hints": sorted(types)})
    return {k: dict(v) for k, v in counts.items()}, extra


def labelled_counts(bfull_rows):
    counts = {k: collections.defaultdict(lambda: {"k": 0, "n": 0}) for k in KINDS}
    confusion = collections.Counter()
    for r in bfull_rows:
        for b in r["box_ops"]:
            if b["kind"] not in RH.EVAL_KINDS:
                continue
            c = b["class_name"]
            for kind, ev in LABELLED_EVENTS.items():
                counts[kind][c]["n"] += 1
                counts[kind][c]["k"] += b["kind"] in ev
            if b["kind"] in GT_MATCHED:
                counts["missed"][b["gt_class"]]["n"] += 1
            if b["kind"] in ("relabel", "both"):
                confusion[(c, b["gt_class"])] += 1
        for m in r["missed"]:
            counts["missed"][m["class_name"]]["n"] += 1
            counts["missed"][m["class_name"]]["k"] += 1
    return {k: dict(v) for k, v in counts.items()}, confusion


def class_summary(status_by_kind):
    out = collections.defaultdict(lambda: {"weak_kinds": [], "kinds": {}})
    for kind, per_class in status_by_kind.items():
        for c, row in per_class.items():
            out[c]["kinds"][kind] = row
            if row.get("status") in ("suspected_weak", "confirmed_weak"):
                out[c]["weak_kinds"].append({"kind": kind, "rate": row["rate"], "n": row["n"],
                                             "median_rate": row["median_rate"], "reason": row["reason"]})
    return dict(sorted(out.items()))


def hint_perf_by_class(calib_ace, box_kind):
    """Calib per-class precision/recall of each hint type (optimistic)."""
    acc = collections.defaultdict(lambda: {t: {"tp": 0, "fp": 0, "fn": 0} for t in RH.BOX_HINT_TYPES})
    for iid, ace in calib_ace:
        for b in ace["boxes"]:
            kind = box_kind.get((iid, b["box_id"]))
            if kind not in RH.EVAL_KINDS:
                continue
            got = {h["type"] for h in b["review_hints"]}
            for t, targets in RH.HINT_TARGETS.items():
                pos, pred = kind in targets, t in got
                v = acc[b["class_name"]][t]
                v["tp"] += pos and pred; v["fp"] += pred and not pos; v["fn"] += pos and not pred
    for per in acc.values():
        for v in per.values():
            v["precision"] = v["tp"] / (v["tp"] + v["fp"]) if v["tp"] + v["fp"] else None
            v["recall"] = v["tp"] / (v["tp"] + v["fn"]) if v["tp"] + v["fn"] else None
    return dict(sorted(acc.items()))


# ---------------------------------------------------------------- markdown
def _pct(x):
    return "—" if x is None else f"{100 * x:.1f}%"


def md_table(summary, kinds):
    lines = ["| Lớp | " + " | ".join(kinds) + " | Dạng yếu |", "|---" * (len(kinds) + 2) + "|"]
    for c, s in summary.items():
        cells = []
        for k in kinds:
            r = s["kinds"].get(k)
            cells.append("—" if r is None else f"{_pct(r['rate'])} ({r['k']}/{r['n']}) {r.get('status', '')}".strip())
        weak = ", ".join(w["kind"] for w in s["weak_kinds"]) or "—"
        lines.append(f"| {c} | " + " | ".join(cells) + f" | {weak} |")
    return "\n".join(lines)


def build(args):
    policy = read_json(args.policy)
    RH.verify_policy(policy)
    rule = policy["weak_class_rule"]
    s_meta = read_json(str(args.scores) + ".meta.json")
    if s_meta.get("policy_id") != policy["policy_id"]:
        raise ValueError("scores were not produced with this policy")
    s3 = read_jsonl(args.split_manifest)
    sets = split_sets(s3, args.round)
    pool_ids, calib_ids = set(sets["pool_unlabeled"]), set(sets["calib"])
    pool_ace, calib_ace = [], []
    for row in iter_jsonl(args.scores):
        if row["image_id"] in pool_ids:
            pool_ace.append((row["image_id"], row["ace"]))
        elif row["image_id"] in calib_ids:
            calib_ace.append((row["image_id"], row["ace"]))
    if len(pool_ace) != len(pool_ids) or len(calib_ace) != len(calib_ids):
        raise ValueError("scores do not cover Pool-unlabelled / Calib")
    for name, path, n in (("calib", args.calib_bfull, len(calib_ids)), ("L", args.l_bfull, len(sets["L"]))):
        m = read_json(str(path) + ".meta.json")
        if m.get("round_id") != args.round or m.get("set") != name or m.get("n_images") != n:
            raise ValueError(f"{path} meta does not match round {args.round} / set {name}")
    inputs = {"scores_sha256": sha256_file(args.scores), "policy_id": policy["policy_id"],
              "split_manifest_sha256": sha256_file(args.split_manifest),
              "calib_bfull_sha256": sha256_file(args.calib_bfull), "l_bfull_sha256": sha256_file(args.l_bfull)}

    # Pool: hints only
    pc, extra = pool_counts(pool_ace)
    pool_status = {k: ST.weak_status(v, rule, labelled=False) for k, v in pc.items()}
    pool_summary = class_summary(pool_status)
    for c, s in pool_summary.items():
        e = extra[c]
        s.update(n_boxes=e["n_boxes"], n_images=len(e["images"]),
                 mean_p_tp=(e["p_tp_sum"] / e["p_tp_n"]) if e["p_tp_n"] else None,
                 top_confusion_pairs=e["pairs"].most_common(3), examples=e["examples"])
    pool = {"schema_version": "m31.ace.class_report.v1", "set": "pool_unlabeled", "round_id": args.round,
            "header": "Không có GT — lớp nghi yếu (suspected_weak, từ gợi ý review)",
            "n_images": len(pool_ace), "kinds": list(POOL_HINTS),
            "kind_note": "missed không có ở Pool trong bản này (không có GT)", "classes": pool_summary,
            "rule": rule, "inputs": inputs}

    # Calib: matcher ops (confirmed); L appendix in_sample
    calib_rows = list(iter_jsonl(args.calib_bfull))
    cc, confusion = labelled_counts(calib_rows)
    calib_status = {k: ST.weak_status(v, rule, labelled=True) for k, v in cc.items()}
    calib_summary = class_summary(calib_status)
    box_kind = box_kind_map(calib_rows)
    perf = hint_perf_by_class(calib_ace, box_kind)
    for c, s in calib_summary.items():
        worst = sorted((r for r in calib_rows if any(b["class_name"] == c and b["kind"] not in ("TP",)
                                                     and b["kind"] in RH.EVAL_KINDS for b in r["box_ops"])),
                       key=lambda r: -r["B_full"])[:5]
        s.update(hint_performance_optimistic=perf.get(c, {}),
                 examples=[{"image_id": r["image_id"], "B_full": r["B_full"]} for r in worst])
    lc, _ = labelled_counts(iter_jsonl(args.l_bfull))
    l_appendix = {k: {c: {"k": v["k"], "n": v["n"], "rate": v["k"] / v["n"] if v["n"] else None,
                          "label": "in_sample"} for c, v in sorted(per.items())} for k, per in lc.items()}
    calib = {"schema_version": "m31.ace.class_report.v1", "set": "calib", "round_id": args.round,
             "header": "Có nhãn đã duyệt (Calib) — điểm yếu đã xác nhận (confirmed_weak)",
             "n_images": len(calib_rows), "kinds": list(KINDS),
             "kind_note": "both được tính trong cả class_confusion lẫn geometry",
             "classes": calib_summary,
             "confusion_matrix_pred_to_gt": [{"pred": p, "gt": g, "n": n} for (p, g), n in confusion.most_common()],
             "hint_performance_note": "lạc quan: ngưỡng gợi ý chọn trên chính Calib",
             "appendix_L_in_sample": l_appendix, "rule": rule, "inputs": inputs}
    return pool, calib


def write_md(path, rep):
    lines = [f"# {rep['header']}", "", f"Round {rep['round_id']}, {rep['n_images']} ảnh, tập `{rep['set']}`. "
             f"{rep['kind_note']}. `not_flagged` không có nghĩa là lớp tốt.", "",
             md_table(rep["classes"], rep["kinds"]), ""]
    if rep["set"] == "pool_unlabeled":
        lines += ["## Cặp nghi nhầm lớp (class_name → competing_class)", ""]
        for c, s in rep["classes"].items():
            if s["top_confusion_pairs"]:
                lines.append(f"- {c}: " + ", ".join(f"{p} ({n})" for p, n in s["top_confusion_pairs"]))
    else:
        lines += ["## Ma trận nhầm lớp (relabel + both), dự đoán → GT", "",
                  "| Dự đoán | GT | n |", "|---|---|---|"]
        lines += [f"| {r['pred']} | {r['gt']} | {r['n']} |" for r in rep["confusion_matrix_pred_to_gt"][:15]]
        lines += ["", "## Phụ lục L (in_sample, không gắn status)", ""]
        for k, per in rep["appendix_L_in_sample"].items():
            lines.append(f"- {k}: " + ", ".join(f"{c} {_pct(v['rate'])} ({v['k']}/{v['n']})" for c, v in per.items()))
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for a in ("--scores", "--split-manifest", "--calib-bfull", "--l-bfull", "--policy", "--out-dir"):
        ap.add_argument(a, required=True)
    ap.add_argument("--round", type=int, required=True)
    args = ap.parse_args(argv)
    try:
        pool, calib = build(args)
    except Exception as exc:  # noqa: BLE001
        print(f"ace_class_report failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for name, rep in (("pool", pool), ("calib", calib)):
        write_json(out / f"class_report_{name}.json", rep)
        write_md(out / f"class_report_{name}.md", rep)
        weak = {c: [w["kind"] for w in s["weak_kinds"]] for c, s in rep["classes"].items() if s["weak_kinds"]}
        print(name, json.dumps(weak, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
