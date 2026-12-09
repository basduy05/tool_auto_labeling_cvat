"""True correction effort B_full (T-04 matcher) on Calib or L. There is NO Test option.

    python -X utf8 tools/ace_bfull.py <S1> --gt-root <dir> --split-manifest <S3> --round R --set calib|L --out <jsonl>

Ids come from S3 first; GT is then opened only through gt_io.load_verified_gt (split, path,
sha256, schema, size). Test GT is read only by tools/ace_eval.py after the ACE lock.
Each row: image_id, group_id, B_full, B_visible, B_add, counts, n_pred, n_gt, needs_adjudication,
review_reasons, box_ops[], missed[]. Writes <out>.meta.json with hashes and totals.
"""
import argparse
import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from m31_core.ace import edit_ops, gt_io  # noqa: E402
from m31_core.ace.common import (BDD10_CLASSES, iter_jsonl, read_jsonl, sha256_file, sha256_text,  # noqa: E402
                                 split_sets, write_json, write_jsonl)

ALLOWED_SETS = ("calib", "L")


def compute(s1_path, gt_root, s3_path, round_id: int, which: str, classes=BDD10_CLASSES):
    if which not in ALLOWED_SETS:
        raise ValueError(f"--set must be one of {ALLOWED_SETS}; Test is evaluated only by ace_eval.py")
    s3 = read_jsonl(s3_path)
    by_id = {r["image_id"]: r for r in s3}
    wanted = set(split_sets(s3, round_id)[which])
    rows, gt_files = [], []
    for rec in iter_jsonl(s1_path):
        if rec["image_id"] not in wanted:
            continue  # filter by S3 id before touching any GT file
        s3_row = by_id[rec["image_id"]]
        gt = gt_io.load_verified_gt(s3_row, gt_root, which, round_id)
        gt_files.append(f"{s3_row['gt_path']}:{s3_row['gt_sha256']}")
        ops = edit_ops.edit_ops_for_image(rec, gt, classes)
        rows.append({"image_id": rec["image_id"], "group_id": s3_row.get("group_id"), "split": which,
                     **{k: v for k, v in ops.items() if k != "image_id"}})
    if {r["image_id"] for r in rows} != wanted:
        raise ValueError(f"S1 covers {len(rows)} of {len(wanted)} '{which}' images")
    rows.sort(key=lambda r: r["image_id"])
    totals = collections.Counter()
    for r in rows:
        totals.update(r["counts"])
    meta = {
        "schema_version": "m31.ace.bfull_run.v1", "set": which, "round_id": round_id,
        "matcher": edit_ops.MATCHER_ID,
        "s1_sha256": sha256_file(s1_path), "split_manifest_sha256": sha256_file(s3_path),
        "gt_files_sha256": sha256_text("".join(f"{x}\n" for x in sorted(gt_files))),
        "n_images": len(rows), "n_needs_adjudication": sum(r["needs_adjudication"] for r in rows),
        "B_full_total": sum(r["B_full"] for r in rows), "B_add_total": sum(r["B_add"] for r in rows),
        "B_full_mean": (sum(r["B_full"] for r in rows) / len(rows)) if rows else None,
        "counts_total": dict(totals),
    }
    meta["B_add_share"] = (meta["B_add_total"] / meta["B_full_total"]) if meta["B_full_total"] else None
    return rows, meta


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("s1")
    ap.add_argument("--gt-root", required=True)
    ap.add_argument("--split-manifest", required=True)
    ap.add_argument("--round", type=int, required=True)
    ap.add_argument("--set", required=True, help="calib or L (Test is not allowed here)")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    if args.set not in ALLOWED_SETS:
        print(f"refused: --set {args.set!r}; only {ALLOWED_SETS} (Test GT is read only by ace_eval.py)",
              file=sys.stderr)
        return 2
    try:
        rows, meta = compute(args.s1, args.gt_root, args.split_manifest, args.round, args.set)
    except Exception as exc:  # noqa: BLE001
        print(f"ace_bfull failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    write_jsonl(args.out, rows)
    meta["bfull_sha256"] = sha256_file(args.out)
    write_json(str(args.out) + ".meta.json", meta)
    print(json.dumps({k: v for k, v in meta.items() if k != "counts_total"}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
