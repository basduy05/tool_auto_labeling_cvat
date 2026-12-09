"""ACE P4 step 0: freeze every input, output and code file by sha256 BEFORE any Test GT exists here.

    python -X utf8 tools/ace_lock.py --inputs runs/ace/inputs.json --policy runs/ace/effort_policy.json \\
        --clc-params runs/ace/clc_params.json --s1 <S1> --split-manifest <S3> \\
        --baseline runs/ace/baseline_scores.jsonl --scores runs/ace/scores.jsonl \\
        [--calib-bfull ...] [--pool-report runs/ace/class_report_pool.json] \\
        --original-test-lock-sha256 <sha> --out runs/ace/ace_lock.json

ace_eval.py recomputes all of these hashes and refuses (exit 2) on any difference.
"""
import argparse
import datetime as dt
import importlib.metadata as md
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from m31_core.ace.common import read_json, read_jsonl, sha256_file, sha256_ids, write_json  # noqa: E402
from m31_core.ace import review_hints as RH  # noqa: E402

CODE_GLOBS = ("m31_core/ace/*.py", "m31_core/pal/scoring.py", "m31_core/pal/lius.py",
              "tools/m31_t04_compare/primary_snapshot.py", "tools/ace_*.py", "tools/pal_score.py",
              "m31/schema/ace_v1/*.json")


def code_hashes(root: Path = ROOT):
    files = sorted({p for g in CODE_GLOBS for p in root.glob(g) if p.is_file()})
    return {p.relative_to(root).as_posix(): sha256_file(p) for p in files}


def git(*a) -> str:
    try:
        return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def build(args):
    policy = read_json(args.policy)
    RH.verify_policy(policy)
    s_meta = read_json(str(args.scores) + ".meta.json")
    if s_meta.get("policy_id") != policy["policy_id"]:
        raise ValueError("scores.jsonl was not produced with this policy")
    if s_meta.get("clc_params_sha256") != sha256_file(args.clc_params):
        raise ValueError("scores.jsonl was not produced with this CLC")
    s3 = read_jsonl(args.split_manifest)
    test_ids = sorted(r["image_id"] for r in s3 if r["split"] == "test")
    files = {"inputs": args.inputs, "policy": args.policy, "clc_params": args.clc_params, "s1": args.s1,
             "split_manifest": args.split_manifest, "baseline_scores": args.baseline, "scores": args.scores}
    for k in ("calib_bfull", "pool_report"):
        if getattr(args, k):
            files[k] = getattr(args, k)
    return {
        "schema_version": "m31.ace.lock.v1",
        "locked_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "round_id": policy["round_id"], "policy_id": policy["policy_id"], "estimator_id": policy["estimator_id"],
        "files": {k: {"path": Path(v).as_posix(), "sha256": sha256_file(v)} for k, v in files.items()},
        "test_ids": {"n": len(test_ids), "ids_sha256": sha256_ids(test_ids)},
        "original_test_lock_sha256": args.original_test_lock_sha256,
        "code": code_hashes(),
        "versions": {p: md.version(p) for p in ("numpy", "scipy", "jsonschema")},
        "git_head": git("rev-parse", "HEAD"), "git_dirty": bool(git("status", "--porcelain")),
        "note": "No Test GT was read before this lock. Code in `code` must not change afterwards.",
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for a in ("--inputs", "--policy", "--clc-params", "--s1", "--split-manifest", "--baseline", "--scores",
              "--original-test-lock-sha256", "--out"):
        ap.add_argument(a, required=True)
    ap.add_argument("--calib-bfull")
    ap.add_argument("--pool-report")
    args = ap.parse_args(argv)
    try:
        lock = build(args)
    except Exception as exc:  # noqa: BLE001
        print(f"ace_lock failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    write_json(args.out, lock)
    print(json.dumps({"ace_lock_sha256": sha256_file(args.out), "policy_id": lock["policy_id"],
                      "n_test": lock["test_ids"]["n"], "n_code_files": len(lock["code"])}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
