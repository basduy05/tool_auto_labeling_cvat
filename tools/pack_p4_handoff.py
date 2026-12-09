"""Pack and verify P4 -> P2 Step 0 handoff bundle (v2.23).

Subcommands:
  - pack   : Copy S3, lock, leakage, provenance, optional groups, and ONLY allowed GT
             (calib + pool with labeled_round == 1) into a flat root folder, verify it,
             write handoff_verify.json, and optionally zip it.
  - verify : Verify an existing handoff directory with the same checks P2 runs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.build_split_v223 import extract_bdd_session_prefix, write_json_lf  # noqa: E402
from tools.validate_pal_contract import (  # noqa: E402
    ContractError,
    check_boxes,
    check_schema,
    child_path,
    digest,
    load_json,
    load_rows,
)


def _is_allowed_gt_row(row: Dict[str, Any]) -> bool:
    return (row["split"] == "calib") or (row["split"] == "pool" and row.get("labeled_round") == 1)


def verify_handoff_dir(pkg_dir: Path) -> Dict[str, Any]:
    """Run all P2-side handoff checks on a flat handoff directory."""
    pkg = pkg_dir.resolve()
    checks: List[Dict[str, Any]] = []

    def add_check(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "passed": bool(ok), "detail": detail})

    # 1. Required files at root
    req_files = ["split_manifest.jsonl", "test.lock.json", "leakage.json", "provenance.md"]
    missing_req = [f for f in req_files if not (pkg / f).is_file()]
    add_check("required_root_files", len(missing_req) == 0, "ok" if not missing_req else f"missing: {missing_req}")
    if missing_req:
        return {"schema_version": "m31.v223.handoff_verify.v1", "passed": False, "checks": checks}

    manifest_path = pkg / "split_manifest.jsonl"
    lock_path = pkg / "test.lock.json"
    leakage_path = pkg / "leakage.json"

    # 2. S3 schema & basic invariants
    try:
        rows = load_rows(manifest_path)
        seen_ids: set[str] = set()
        for r in rows:
            check_schema(r, "s3_split", f"S3/{r.get('image_id', '?')}")
            if r["image_id"] in seen_ids:
                raise ContractError(f"Duplicate image_id: {r['image_id']}")
            seen_ids.add(r["image_id"])
            if r["is_fixture"]:
                raise ContractError(f"Fixture row not allowed in real handoff: {r['image_id']}")
        add_check("s3_schema_and_unique_ids", True, f"{len(rows)} rows valid")
    except Exception as exc:
        add_check("s3_schema_and_unique_ids", False, str(exc))
        return {"schema_version": "m31.v223.handoff_verify.v1", "passed": False, "checks": checks}

    manifest_sha = digest(manifest_path)

    # 3. Single-split invariants: group_id, sha256, and BDD 8-hex session prefix
    group_splits: Dict[str, set[str]] = defaultdict(set)
    sha_splits: Dict[str, set[str]] = defaultdict(set)
    prefix_splits: Dict[str, set[str]] = defaultdict(set)
    for r in rows:
        sp = r["split"]
        group_splits[r["group_id"]].add(sp)
        sha_splits[r["sha256"]].add(sp)
        pref = extract_bdd_session_prefix(r["image_id"])
        if pref is not None:
            prefix_splits[pref].add(sp)

    bad_groups = sum(1 for s in group_splits.values() if len(s) > 1)
    bad_shas = sum(1 for s in sha_splits.values() if len(s) > 1)
    bad_prefixes = sum(1 for s in prefix_splits.values() if len(s) > 1)
    add_check("group_and_sha_single_split", bad_groups == 0 and bad_shas == 0, f"bad_groups={bad_groups}, bad_shas={bad_shas}")
    add_check("bdd_session_prefix_single_split", bad_prefixes == 0, f"cross_split_prefixes={bad_prefixes}")

    # 4. test.lock.json verification
    try:
        lock = load_json(lock_path)
        test_rows = sorted([r for r in rows if r["split"] == "test"], key=lambda r: r["image_id"])
        expected_ids_sha = hashlib.sha256(
            ("\n".join(r["image_id"] for r in test_rows) + ("\n" if test_rows else "")).encode("utf-8")
        ).hexdigest()
        lock_errors = []
        if lock.get("test_count") != len(test_rows):
            lock_errors.append(f"test_count={lock.get('test_count')} != {len(test_rows)}")
        if lock.get("n_test_images") != len(test_rows):
            lock_errors.append(f"n_test_images={lock.get('n_test_images')} != {len(test_rows)}")
        if lock.get("split_manifest_sha256") != manifest_sha:
            lock_errors.append("split_manifest_sha256 mismatch")
        if lock.get("test_ids_sha256") != expected_ids_sha:
            lock_errors.append("test_ids_sha256 missing or mismatch")
        add_check("test_lock_valid", len(lock_errors) == 0, "ok" if not lock_errors else "; ".join(lock_errors))
    except Exception as exc:
        add_check("test_lock_valid", False, str(exc))

    # 5. leakage.json verification
    try:
        leak = load_json(leakage_path)
        leak_errors = []
        if leak.get("passed") is not True:
            leak_errors.append("passed is not true")
        if leak.get("split_manifest_sha256") != manifest_sha:
            leak_errors.append("split_manifest_sha256 missing or mismatch")
        if leak.get("group_leakage_count") != 0:
            leak_errors.append(f"group_leakage_count={leak.get('group_leakage_count')}")
        if leak.get("base_group_leakage_count") != 0:
            leak_errors.append(f"base_group_leakage_count={leak.get('base_group_leakage_count')}")
        if leak.get("cross_split_duplicate_count") != 0:
            leak_errors.append(f"cross_split_duplicate_count={leak.get('cross_split_duplicate_count')}")
        ndc = leak.get("near_duplicate_check")
        if not isinstance(ndc, dict):
            leak_errors.append("missing near_duplicate_check block")
        else:
            if ndc.get("passed") is not True:
                leak_errors.append("near_duplicate_check.passed is not true")
            if ndc.get("dhash_images_checked") != len(rows):
                leak_errors.append(f"dhash_images_checked={ndc.get('dhash_images_checked')} != {len(rows)}")
            if ndc.get("embedding_images_checked") != len(rows):
                leak_errors.append(f"embedding_images_checked={ndc.get('embedding_images_checked')} != {len(rows)}")
            if ndc.get("dhash_hamming_threshold") is None:
                leak_errors.append("missing near_duplicate_check.dhash_hamming_threshold")
        add_check("leakage_report_valid", len(leak_errors) == 0, "ok" if not leak_errors else "; ".join(leak_errors))
    except Exception as exc:
        add_check("leakage_report_valid", False, str(exc))

    # 6. Allowed GT files present & valid, forbidden GT files strictly absent
    allowed_rows = [r for r in rows if _is_allowed_gt_row(r)]
    forbidden_rows = [r for r in rows if not _is_allowed_gt_row(r)]
    missing_gt = 0
    bad_gt = 0
    leaked_forbidden_gt = 0

    for r in allowed_rows:
        try:
            gt_file = child_path(pkg, r["gt_path"])
            if digest(gt_file) != r["gt_sha256"]:
                bad_gt += 1
                continue
            gt_obj = load_json(gt_file)
            check_schema(gt_obj, "ground_truth", f"GT/{r['image_id']}")
            check_boxes(gt_obj["boxes"], gt_obj["image_width"], gt_obj["image_height"], "gt_id", f"GT/{r['image_id']}")
        except ContractError:
            missing_gt += 1
        except Exception:
            bad_gt += 1

    for r in forbidden_rows:
        cand = (pkg / r["gt_path"]).resolve()
        if cand.is_file():
            leaked_forbidden_gt += 1

    add_check(
        "allowed_gt_valid_and_forbidden_absent",
        missing_gt == 0 and bad_gt == 0 and leaked_forbidden_gt == 0,
        f"allowed={len(allowed_rows)}, missing={missing_gt}, bad={bad_gt}, forbidden_present={leaked_forbidden_gt}",
    )

    all_passed = all(c["passed"] for c in checks)
    return {
        "schema_version": "m31.v223.handoff_verify.v1",
        "passed": all_passed,
        "split_manifest_sha256": manifest_sha,
        "n_rows": len(rows),
        "n_allowed_gt": len(allowed_rows),
        "checks": checks,
    }


def _print_verify_result(report: Dict[str, Any]) -> None:
    for chk in report["checks"]:
        tag = "[OK]" if chk["passed"] else "[FAIL]"
        print(f"{tag} {chk['name']}: {chk['detail']}")


def cmd_pack(args: argparse.Namespace) -> int:
    data_root = args.data_root.resolve()
    out_dir = args.out.resolve()
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Copy flat root metadata files
    shutil.copy2(args.manifest.resolve(), out_dir / "split_manifest.jsonl")
    shutil.copy2(args.lock.resolve(), out_dir / "test.lock.json")
    shutil.copy2(args.leakage.resolve(), out_dir / "leakage.json")
    shutil.copy2(args.provenance.resolve(), out_dir / "provenance.md")
    if args.groups and args.groups.is_file():
        shutil.copy2(args.groups.resolve(), out_dir / "groups.json")

    # Copy ONLY allowed GT files (calib + pool labeled_round == 1)
    rows = load_rows(out_dir / "split_manifest.jsonl")
    copied_gt = 0
    for r in rows:
        if not _is_allowed_gt_row(r):
            continue
        src_gt = child_path(data_root, r["gt_path"])
        dst_gt = out_dir / r["gt_path"]
        dst_gt.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_gt, dst_gt)
        copied_gt += 1

    report = verify_handoff_dir(out_dir)
    write_json_lf(out_dir / "handoff_verify.json", report)
    _print_verify_result(report)

    if args.zip and report["passed"]:
        zip_path = out_dir.with_suffix(".zip")
        if zip_path.exists():
            zip_path.unlink()
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for file_path in sorted(out_dir.rglob("*")):
                if file_path.is_file():
                    arcname = file_path.relative_to(out_dir).as_posix()
                    zf.write(file_path, arcname)
        print(f"[OK] zip_created: {zip_path} ({copied_gt} allowed GT files included)")

    return 0 if report["passed"] else 1


def cmd_verify(args: argparse.Namespace) -> int:
    report = verify_handoff_dir(args.package_dir)
    _print_verify_result(report)
    return 0 if report["passed"] else 1


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Pack and verify P4 -> P2 handoff bundle.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_pack = sub.add_parser("pack", help="Pack flat handoff directory + allowed GT and verify.")
    p_pack.add_argument("--data-root", type=Path, required=True)
    p_pack.add_argument("--manifest", type=Path, required=True)
    p_pack.add_argument("--lock", type=Path, required=True)
    p_pack.add_argument("--leakage", type=Path, required=True)
    p_pack.add_argument("--provenance", type=Path, required=True)
    p_pack.add_argument("--groups", type=Path, default=None)
    p_pack.add_argument("--out", type=Path, required=True)
    p_pack.add_argument("--zip", action="store_true", help="Create <out>.zip if verification passes.")

    p_ver = sub.add_parser("verify", help="Verify an existing handoff directory.")
    p_ver.add_argument("package_dir", type=Path)

    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    if args.command == "pack":
        return cmd_pack(args)
    if args.command == "verify":
        return cmd_verify(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
