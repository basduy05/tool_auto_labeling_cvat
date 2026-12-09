"""Pack and verify the P4 -> P2 data handoff (PAL v2.23, P4_To_P2_Request.md).

verify: check a handoff dir the way P2's import-handoff does, plus the BDD session-prefix rule.
    python -X utf8 tools/pack_p4_handoff.py verify <handoff_dir>

pack: gather the builder outputs into ONE root folder (optionally zipped), copy only the GT P2 may
open (Calib + pool images with labeled_round == 1, at their exact gt_path), then run verify.
    python -X utf8 tools/pack_p4_handoff.py pack --data-root <bdd_root> \\
        --manifest data/v223/split_manifest.jsonl --lock data/v223/test.lock.json \\
        --leakage reports/m31_v223/leakage.json --provenance reports/m31_v223/provenance.md \\
        --groups data/v223/groups.json --out dist/P4_to_P2 --zip

Nothing here computes or rewrites a check result: leakage / near-duplicate fields are read from
the P4 report and only compared with the S3 bytes. Exit 0 = all checks passed, 1 = failed.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

REQUIRED_FILES = ("split_manifest.jsonl", "test.lock.json", "leakage.json", "provenance.md")
BDD_ID = re.compile(r"^([0-9a-f]{8})-[0-9a-f]{8}$")
LOCK_KEYS = ("split_manifest_sha256", "test_count", "test_ids_sha256")
LEAK_KEYS = ("passed", "split_manifest_sha256", "n_records_checked", "group_leakage_count",
             "cross_split_duplicate_count", "near_duplicate_check")
ND_KEYS = ("passed", "dhash_images_checked", "embedding_images_checked", "dhash_hamming_threshold")


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def test_ids_sha256(test_ids) -> str:
    return sha256_bytes("".join(f"{i}\n" for i in sorted(test_ids)).encode("utf-8"))


def _popcount64(x: int) -> int:
    return bin(x).count("1")


def verify(handoff: Path, *, dhash_threshold: int = 6, schema: bool = True, init_labeled: int = 250) -> Dict[str, Any]:
    """Return {"passed": bool, "checks": [{"name", "ok", "detail"}], "summary": {...}}."""
    checks: List[Dict[str, Any]] = []

    def check(name: str, ok: bool, detail: Any = "") -> None:
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    missing = [f for f in REQUIRED_FILES if not (handoff / f).is_file()]
    check("files_at_single_root", not missing, {"missing": missing})
    if missing:
        return {"passed": False, "checks": checks, "summary": {}}

    raw = (handoff / "split_manifest.jsonl").read_bytes()
    manifest_sha = sha256_bytes(raw)
    check("s3_utf8_lf", b"\r\n" not in raw and not raw.startswith(b"\xef\xbb\xbf"))
    rows = [json.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]
    ids = [r["image_id"] for r in rows]
    check("s3_unique_ids", len(ids) == len(set(ids)), {"n": len(ids), "unique": len(set(ids))})
    check("s3_not_fixture", not any(r.get("is_fixture") for r in rows))

    if schema:
        try:
            from tools.validate_pal_contract import check_schema
            errors = []
            for r in rows:
                try:
                    check_schema(r, "s3_split", r["image_id"])
                except Exception as exc:  # noqa: BLE001 - report, keep going
                    errors.append(str(exc)[:200])
            check("s3_schema", not errors, {"n_errors": len(errors), "first": errors[:3]})
        except ImportError as exc:
            check("s3_schema", False, f"validator unavailable: {exc}")

    bad_paths = []
    for r in rows:
        for key in ("image_path", "gt_path"):
            p = str(r.get(key) or "")
            pp = PurePosixPath(p)
            if not p or "\\" in p or pp.is_absolute() or ".." in pp.parts:
                bad_paths.append((r["image_id"], key, p))
        src = (r.get("extensions") or {}).get("source_split")
        if r.get("image_path") != f"images/100k/{src}/{r['image_id']}.jpg":
            bad_paths.append((r["image_id"], "image_path", r.get("image_path")))
    check("s3_paths_posix_relative_and_named_by_id", not bad_paths, {"bad": bad_paths[:5]})

    split_count = collections.Counter(r["split"] for r in rows)
    src_ok = all((r.get("extensions") or {}).get("source_split") == ("train" if r["split"] == "pool" else "val")
                 for r in rows)
    check("pool_from_train_test_calib_from_val", src_ok)
    lab = collections.Counter((r["split"], r["labeled_round"]) for r in rows)
    non_pool_labeled = sum(v for (sp, lr), v in lab.items() if sp != "pool" and lr is not None)
    init = lab.get(("pool", 1), 0)
    other_rounds = sum(v for (sp, lr), v in lab.items() if sp == "pool" and lr not in (None, 1))
    check("labeled_round_rules", non_pool_labeled == 0 and other_rounds == 0 and init in (0, init_labeled),
          {"pool_round1": init, "test_calib_labeled": non_pool_labeled, "pool_other_rounds": other_rounds})

    by_group = collections.defaultdict(set)
    by_sha = collections.defaultdict(set)
    by_prefix = collections.defaultdict(set)
    for r in rows:
        by_group[r["group_id"]].add(r["split"])
        by_sha[r["sha256"]].add(r["split"])
        m = BDD_ID.match(r["image_id"])
        if m:
            by_prefix[m.group(1)].add(r["split"])
    g_leak = [g for g, s in by_group.items() if len(s) > 1]
    h_leak = [h for h, s in by_sha.items() if len(s) > 1]
    p_leak = sorted(p for p, s in by_prefix.items() if len(s) > 1)
    check("group_id_single_split", not g_leak, {"n": len(g_leak)})
    check("image_sha_single_split", not h_leak, {"n": len(h_leak)})
    check("bdd_session_prefix_single_split", not p_leak,
          {"n": len(p_leak), "pairs": dict(collections.Counter(
              "+".join(sorted(by_prefix[p])) for p in p_leak)), "examples": p_leak[:5]})

    # dHash recheck from S3 extensions (only if every row carries it; otherwise say so).
    dh = [(int(r["extensions"]["dhash64"], 16), r["split"]) for r in rows
          if (r.get("extensions") or {}).get("dhash64")]
    if len(dh) == len(rows):
        hits = 0
        buckets = collections.defaultdict(list)
        for idx, (v, _) in enumerate(dh):
            for band in range(8):
                buckets[(band, (v >> (8 * band)) & 0xFF)].append(idx)
        seen = set()
        for members in buckets.values():
            for i in range(len(members)):
                for j in range(i + 1, len(members)):
                    a, b = members[i], members[j]
                    if (a, b) in seen or dh[a][1] == dh[b][1]:
                        continue
                    seen.add((a, b))
                    if _popcount64(dh[a][0] ^ dh[b][0]) <= dhash_threshold:
                        hits += 1
        check("dhash_cross_split_recheck_from_s3", hits == 0, {"pairs_le_threshold": hits})
    else:
        check("dhash_cross_split_recheck_from_s3", False, "dhash64 missing in some S3 rows")

    lock = json.loads((handoff / "test.lock.json").read_text(encoding="utf-8"))
    test_ids = [r["image_id"] for r in rows if r["split"] == "test"]
    miss = [k for k in LOCK_KEYS if k not in lock]
    check("lock_has_p2_keys", not miss, {"missing": miss})
    check("lock_manifest_sha", lock.get("split_manifest_sha256") == manifest_sha)
    check("lock_test_count", lock.get("test_count") == len(test_ids),
          {"lock": lock.get("test_count"), "s3": len(test_ids)})
    check("lock_test_ids_sha256", lock.get("test_ids_sha256") == test_ids_sha256(test_ids),
          {"expected_from_s3": test_ids_sha256(test_ids)})

    leak = json.loads((handoff / "leakage.json").read_text(encoding="utf-8"))
    miss = [k for k in LEAK_KEYS if k not in leak]
    nd = leak.get("near_duplicate_check") or {}
    miss += [f"near_duplicate_check.{k}" for k in ND_KEYS if k not in nd]
    check("leakage_has_p2_keys", not miss, {"missing": miss})
    check("leakage_passed", leak.get("passed") is True)
    check("leakage_manifest_sha", leak.get("split_manifest_sha256") == manifest_sha)
    check("leakage_records_checked", leak.get("n_records_checked") == len(rows),
          {"report": leak.get("n_records_checked"), "s3": len(rows)})
    check("leakage_zero_counts", leak.get("group_leakage_count") == 0
          and leak.get("cross_split_duplicate_count") == 0)
    check("near_duplicate_passed", nd.get("passed") is True)
    check("near_duplicate_coverage", nd.get("dhash_images_checked") == len(rows)
          and nd.get("embedding_images_checked") == len(rows),
          {"dhash": nd.get("dhash_images_checked"), "embedding": nd.get("embedding_images_checked"),
           "s3": len(rows)})
    check("near_duplicate_threshold_6", nd.get("dhash_hamming_threshold") == dhash_threshold)

    # GT: P2 may open Calib + round-1 pool only; Test / unlabeled pool GT must NOT be shipped.
    need = [r for r in rows if r["split"] == "calib" or (r["split"] == "pool" and r["labeled_round"] == 1)]
    forbidden = [r for r in rows if r["split"] == "test" or (r["split"] == "pool" and r["labeled_round"] is None)]
    absent, bad_hash = [], []
    for r in need:
        p = handoff / r["gt_path"]
        if not p.is_file():
            absent.append(r["image_id"])
        elif sha256_bytes(p.read_bytes()) != r["gt_sha256"]:
            bad_hash.append(r["image_id"])
    check("gt_present_for_calib_and_round1", not absent, {"n_missing": len(absent), "of": len(need)})
    check("gt_bytes_match_s3", not bad_hash, {"n_bad": len(bad_hash)})
    leaked_gt = [r["image_id"] for r in forbidden if (handoff / r["gt_path"]).is_file()]
    check("no_gt_for_test_or_unselected_pool", not leaked_gt, {"n": len(leaked_gt)})

    summary = {"split_manifest_sha256": manifest_sha, "n_rows": len(rows), "splits": dict(split_count),
               "pool_round1": init, "test_ids_sha256": test_ids_sha256(test_ids)}
    return {"passed": all(c["ok"] for c in checks), "checks": checks, "summary": summary}


def pack(args) -> Dict[str, Any]:
    out = Path(args.out).resolve()
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"{out} is not empty; choose a new --out")
    out.mkdir(parents=True, exist_ok=True)
    data_root = Path(args.data_root).resolve()
    for src, name in ((args.manifest, "split_manifest.jsonl"), (args.lock, "test.lock.json"),
                      (args.leakage, "leakage.json"), (args.provenance, "provenance.md")):
        shutil.copyfile(src, out / name)  # byte copy: hashes must not change
    if args.groups:
        shutil.copyfile(args.groups, out / "groups.json")
    rows = [json.loads(line) for line in (out / "split_manifest.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()]
    n_gt = 0
    for r in rows:
        if r["split"] == "calib" or (r["split"] == "pool" and r["labeled_round"] == 1):
            src = (data_root / r["gt_path"]).resolve()
            if not src.is_relative_to(data_root):
                raise ValueError(f"gt_path escapes data root: {r['gt_path']}")
            dst = out / r["gt_path"]
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            n_gt += 1
    report = verify(out, init_labeled=args.init_labeled)
    (out / "handoff_verify.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                             encoding="utf-8", newline="\n")
    zip_path = None
    if args.zip:
        zip_path = out.with_suffix(".zip")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in sorted(p for p in out.rglob("*") if p.is_file()):
                zf.write(f, (PurePosixPath(out.name) / f.relative_to(out).as_posix()).as_posix())
    return {"out": str(out), "zip": str(zip_path) if zip_path else None, "gt_files": n_gt, **report}


def _print(report: Dict[str, Any]) -> None:
    for c in report["checks"]:
        print(f"[{'OK ' if c['ok'] else 'FAIL'}] {c['name']}" + (f"  {json.dumps(c['detail'], ensure_ascii=False)}"
                                                              if c["detail"] not in ("", None) else ""))
    print(json.dumps({k: v for k, v in report.items() if k not in ("checks",)}, ensure_ascii=False, indent=2))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("verify", help="check an unpacked handoff dir")
    v.add_argument("handoff")
    v.add_argument("--init-labeled", type=int, default=250, help="expected round-1 pool size (0 also accepted)")
    p = sub.add_parser("pack", help="assemble one-root handoff dir (+zip) and verify it")
    p.add_argument("--data-root", required=True, help="root that S3 gt_path is relative to")
    p.add_argument("--manifest", required=True)
    p.add_argument("--lock", required=True)
    p.add_argument("--leakage", required=True)
    p.add_argument("--provenance", required=True)
    p.add_argument("--groups")
    p.add_argument("--out", required=True)
    p.add_argument("--zip", action="store_true")
    p.add_argument("--init-labeled", type=int, default=250)
    args = ap.parse_args(argv)
    try:
        report = verify(Path(args.handoff), init_labeled=args.init_labeled) if args.cmd == "verify" else pack(args)
    except Exception as exc:  # noqa: BLE001
        print(f"pack_p4_handoff failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    _print(report)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
