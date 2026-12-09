"""ACE P4 step 0: freeze every input, output and code file by sha256 BEFORE any Test GT exists here.

    python -X utf8 tools/ace_lock.py --inputs runs/ace/inputs.json --policy runs/ace/effort_policy.json \\
        --clc-params runs/ace/clc_params.json --s1 <S1> --split-manifest <S3> \\
        --baseline runs/ace/baseline_scores.jsonl --scores runs/ace/scores.jsonl \\
        [--calib-bfull ...] [--pool-report runs/ace/class_report_pool.json] \\
        --test-lock data/v223/test.lock.json --out runs/ace/ace_lock.json

ace_eval.py recomputes all of these hashes and refuses (exit 2) on any difference.
Besides each file's own hash, link_errors() checks that the files belong to ONE scoring run:
scores / baseline metadata name the locked S1, CLC and policy; every S1 record carries the
policy's round and checkpoint; inputs.json, calib B_full and the pool report name the same files;
the P4 Test lock lists exactly the Test ids of the locked S3.
"""
import argparse
import datetime as dt
import hashlib
import importlib.metadata as md
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from m31_core.ace.common import iter_jsonl, read_json, read_jsonl, sha256_file, sha256_ids, write_json  # noqa: E402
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


def sha256_lf(path) -> str:
    """sha256 of a text file with CRLF folded to LF: a git checkout on Windows may add CR."""
    return hashlib.sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def link_errors(p, test_lock=None):
    """Cross-file consistency of one ACE run. `p` maps lock file keys to paths. -> list of problems."""
    errs = []

    def want(ok, msg):
        if not ok:
            errs.append(msg)
    sha = {k: sha256_file(v) for k, v in p.items()}
    policy, clc = read_json(p["policy"]), read_json(p["clc_params"])
    want(policy.get("clc_params_sha256") == sha["clc_params"], "policy names another clc_params")
    want(policy.get("estimator_id") == clc.get("estimator_id"), "policy estimator_id != clc_params")
    want(policy.get("round_id") == clc.get("round_id"), "policy round_id != clc_params round_id")
    for key, meta_key in (("scores", "scores_meta"), ("baseline_scores", "baseline_meta")):
        m = read_json(p[meta_key])
        want(m.get("scores_sha256") == sha[key], f"{meta_key} does not describe the locked {key}")
        want(m.get("s1_sha256") == sha["s1"], f"{key} was scored from another S1")
        want(m.get("clc_params_sha256") == sha["clc_params"], f"{key} was scored with another CLC")
        want(m.get("split_filter") is None, f"{key} is filtered to one split")
    sm = read_json(p["scores_meta"])
    want(sm.get("policy_id") == policy.get("policy_id") and sm.get("policy_sha256") == sha["policy"],
         "scores were produced with another policy")
    want("policy_id" not in read_json(p["baseline_meta"]), "baseline_scores carry an ACE policy")
    rounds, ckpts, n = set(), set(), 0
    for rec in iter_jsonl(p["s1"]):
        rounds.add(rec.get("round_id")); ckpts.add(rec.get("weights_sha256")); n += 1
    want(rounds == {policy.get("round_id")}, f"S1 round_id {sorted(map(str, rounds))} != policy round")
    want(ckpts == {policy.get("checkpoint_sha256")}, "S1 weights_sha256 is not the policy checkpoint")
    inputs = read_json(p["inputs"])
    want(inputs.get("files", {}).get("predictions.jsonl") == sha["s1"], "inputs.json names another S1")
    want(inputs.get("files", {}).get("split_manifest.jsonl") == sha["split_manifest"], "inputs.json names another S3")
    want(inputs.get("checkpoint_sha256") == policy.get("checkpoint_sha256"), "inputs.json names another checkpoint")
    if "calib_bfull" in p:
        cm = read_json(p["calib_bfull_meta"])
        want(cm.get("s1_sha256") == sha["s1"] and cm.get("split_manifest_sha256") == sha["split_manifest"],
             "calib_bfull was built from another S1 / S3")
    if "pool_report" in p:
        pin = read_json(p["pool_report"]).get("inputs", {})
        want(pin.get("scores_sha256") == sha["scores"] and pin.get("policy_id") == policy.get("policy_id")
             and pin.get("split_manifest_sha256") == sha["split_manifest"], "pool_report built from other inputs")
        if "calib_bfull" in p:
            want(pin.get("calib_bfull_sha256") == sha["calib_bfull"], "pool_report built from another calib_bfull")
    test_ids = sorted(r["image_id"] for r in read_jsonl(p["split_manifest"]) if r["split"] == "test")
    if test_lock is not None:
        tl = read_json(test_lock)
        want(tl.get("test_ids_sha256") == sha256_ids(test_ids)
             and sorted(e["image_id"] for e in tl.get("entries", [])) == test_ids,
             "P4 Test lock does not list the Test ids of the locked S3")
    return errs


def build(args):
    policy = read_json(args.policy)
    RH.verify_policy(policy)
    s3 = read_jsonl(args.split_manifest)
    test_ids = sorted(r["image_id"] for r in s3 if r["split"] == "test")
    files = {"inputs": args.inputs, "policy": args.policy, "clc_params": args.clc_params, "s1": args.s1,
             "split_manifest": args.split_manifest, "baseline_scores": args.baseline, "scores": args.scores,
             "scores_meta": str(args.scores) + ".meta.json", "baseline_meta": str(args.baseline) + ".meta.json"}
    for k in ("calib_bfull", "pool_report"):
        if getattr(args, k):
            files[k] = getattr(args, k)
    if args.calib_bfull:
        files["calib_bfull_meta"] = str(args.calib_bfull) + ".meta.json"
    test_lock_sha = sha256_lf(args.test_lock)
    if args.original_test_lock_sha256 and args.original_test_lock_sha256 != test_lock_sha:
        raise ValueError("--original-test-lock-sha256 does not match --test-lock")
    errs = link_errors(files, args.test_lock)
    if errs:
        raise ValueError("inputs are not one consistent run: " + "; ".join(errs))
    return {
        "schema_version": "m31.ace.lock.v2",
        "locked_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "round_id": policy["round_id"], "policy_id": policy["policy_id"], "estimator_id": policy["estimator_id"],
        "files": {k: {"path": Path(v).as_posix(), "sha256": sha256_file(v)} for k, v in files.items()},
        "test_ids": {"n": len(test_ids), "ids_sha256": sha256_ids(test_ids)},
        "original_test_lock_sha256": test_lock_sha,
        "test_lock": {"path": Path(args.test_lock).as_posix(), "sha256_lf": test_lock_sha},
        "code": code_hashes(),
        "versions": {p: md.version(p) for p in ("numpy", "scipy", "jsonschema")},
        "git_head": git("rev-parse", "HEAD"), "git_dirty": bool(git("status", "--porcelain")),
        "note": "No Test GT was read before this lock. Code in `code` must not change afterwards.",
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for a in ("--inputs", "--policy", "--clc-params", "--s1", "--split-manifest", "--baseline", "--scores",
              "--test-lock", "--out"):
        ap.add_argument(a, required=True)
    ap.add_argument("--original-test-lock-sha256", help="optional cross-check of --test-lock (LF-normalised)")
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
