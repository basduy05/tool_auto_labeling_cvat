"""Score an S1 file with a fitted PAL CLC: p_tp / lius per box, quality_score, expected_fp, difficulty.

For step 6.4 (recall of error detection on fault-injected Test): run once on the clean Test S1 and
once on the injected Test S1 with the SAME clc_params.json. Needs no GT, no S3, no S4.

    python -X utf8 tools/pal_score.py <predictions.jsonl> --clc-params <run>/clc_params.json \\
        --out scores_test_clean.jsonl [--split-manifest split_manifest.jsonl --split test]

Output: one m31.pal.score.v1 row per S1 record (input order) + <out>.meta.json (hashes, counts).
Numbers equal the S2 rows tools/pal_select.py writes for the same model.
Boxes without pre_nms_count under a count_conf model make the image "unavailable" (all scores
null) -- an injector must give every box a pre_nms_count, or use a conf-only CLC.
With --policy effort_policy.json (ACE), each row gains ONE extra key `ace` (m31.ace.score.v1:
effort_score, effort_proxy, route_proxy, review hints per box); all other fields stay identical.
Without --policy the output is byte-identical to before.
Exit: 0 ok, 1 input error, 2 GT found in input (refused).
"""
import argparse
import collections
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from m31_core.guards import GroundTruthForbiddenError  # noqa: E402
from m31_core.pal import scoring as PS  # noqa: E402
from m31_core.ace import review_hints as RH  # noqa: E402


def sha256_file(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def check_identity(rec, n, model, policy, ident) -> None:
    """Refuse an S1 record from another round / checkpoint than the CLC (and the ACE policy) it is
    scored with, and an S1 file that mixes rounds, checkpoints or runs. Scoring the wrong
    predictions must fail loudly instead of producing plausible-looking routes."""
    for k in ident:
        ident[k].add(rec.get(k))
        if len(ident[k]) > 1:
            raise ValueError(f"line {n}: S1 mixes several {k} values: {sorted(map(str, ident[k]))}")
    rid = rec.get("round_id")
    if rid is None:
        raise ValueError(f"line {n}: S1 record lacks round_id (identity unknown)")
    if model.round_id is not None and rid != model.round_id:
        raise ValueError(f"line {n}: S1 round_id {rid} != CLC round_id {model.round_id}")
    if policy is not None:
        if rid != policy["round_id"]:
            raise ValueError(f"line {n}: S1 round_id {rid} != policy round_id {policy['round_id']}")
        if rec["weights_sha256"] != policy.get("checkpoint_sha256"):
            raise ValueError(f"line {n}: S1 weights_sha256 is not the policy checkpoint "
                             f"{str(policy.get('checkpoint_sha256'))[:12]}")


def run(args) -> dict:
    s1_path, out = Path(args.s1).resolve(), Path(args.out).resolve()
    if out == s1_path:
        raise ValueError("--out must differ from the input S1 file")
    model = PS.load_clc(args.clc_params)
    policy = None
    if getattr(args, "policy", None):
        policy = json.loads(Path(args.policy).read_text(encoding="utf-8"))
        RH.verify_policy(policy)
        if policy["estimator_id"] != model.estimator_id:
            raise ValueError("policy estimator_id does not match --clc-params")
        if policy["clc_params_sha256"] != sha256_file(args.clc_params):
            raise ValueError("policy clc_params_sha256 does not match --clc-params")
        if policy.get("round_id") != model.round_id:
            raise ValueError(f"policy round_id {policy.get('round_id')} != CLC round_id {model.round_id}")
    keep = None
    if args.split:
        if not args.split_manifest:
            raise ValueError("--split needs --split-manifest")
        keep = set()
        with open(args.split_manifest, encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    row = json.loads(line)
                    if row["split"] == args.split:
                        keep.add(row["image_id"])
    rows, seen = [], set()
    ident = {"round_id": set(), "weights_sha256": set(), "run_id": set()}
    with open(s1_path, encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            if not line.strip():
                continue
            rec = json.loads(line)
            if keep is not None and rec.get("image_id") not in keep:
                continue
            if rec.get("image_id") in seen:
                raise ValueError(f"line {n}: duplicate image_id {rec.get('image_id')}")
            seen.add(rec.get("image_id"))
            try:
                row = PS.score_record(model, rec)          # refuses GT first (exit 2)
                check_identity(rec, n, model, policy, ident)
                if policy is not None:
                    row["ace"] = RH.ace_block(row, rec, policy)
                rows.append(row)
            except PS.ScoringInputError as exc:
                raise ValueError(f"line {n}: {exc.message}") from exc
    if keep is not None and seen != keep:
        raise ValueError(f"S1 covers {len(seen)} of {len(keep)} '{args.split}' images in S3")
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    status = collections.Counter(r["assessment_status"] for r in rows)
    meta = {
        "schema_version": "m31.pal.score_run.v1",
        "estimator_id": model.estimator_id, "feature_mode": model.feature_mode,
        "clc_round_id": model.round_id, "calibration_status": "uncalibrated",
        "clc_params_sha256": sha256_file(args.clc_params), "s1_sha256": sha256_file(s1_path),
        "s1_identity": {k: (next(iter(v)) if len(v) == 1 else None) for k, v in ident.items()},
        "split_filter": args.split, "split_manifest_sha256": (sha256_file(args.split_manifest)
                                                              if args.split_manifest else None),
        "n_images": len(rows), "n_boxes": sum(len(r["boxes"]) for r in rows),
        "assessment_status_counts": dict(status), "scores_sha256": sha256_file(out),
    }
    if policy is not None:
        meta["policy_id"] = policy["policy_id"]
        meta["policy_sha256"] = sha256_file(args.policy)
        meta["route_proxy_counts"] = dict(collections.Counter(r["ace"]["route_proxy"] for r in rows))
        meta["n_review_boxes"] = sum(len(r["ace"]["review_boxes"]) for r in rows)
    Path(str(out) + ".meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    if args.fail_on_unavailable and status.get("unavailable"):
        raise ValueError(f"{status['unavailable']} image(s) unavailable (boxes without pre_nms_count)")
    return meta


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("s1", help="S1 predictions.jsonl (clean or fault-injected)")
    ap.add_argument("--clc-params", required=True, help="clc_params.json from a pal_select run")
    ap.add_argument("--out", required=True, help="output scores .jsonl")
    ap.add_argument("--split-manifest", help="S3, only to filter image ids (no GT is read)")
    ap.add_argument("--split", choices=("pool", "calib", "test"), help="keep only this split")
    ap.add_argument("--policy", help="ACE effort_policy.json: adds the `ace` block to every row")
    ap.add_argument("--fail-on-unavailable", action="store_true",
                    help="exit 1 if any image cannot be scored (missing pre_nms_count)")
    args = ap.parse_args(argv)
    try:
        meta = run(args)
    except GroundTruthForbiddenError as exc:
        print(f"GT REFUSED: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001
        print(f"pal_score failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
