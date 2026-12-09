"""Explicit user-run L/Calib fit and protocol CLI. Never runs a detector or reads Test GT.

python tools/correction_estimator.py fit --bundle <S1 bundle> --clc <CLC> --gt-root <L/Calib GT> --out <new directory>
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from m31_core.correction.estimator import (SCHEMA, FEATURE_VERSION, MATCHER, OUTCOMES, CorrectionEstimator,
                                          digest, file_sha, features, feature_names, identity)


def prepare_rows(bundle, gt_root, scopes=("L", "calib")):
    """Filter S3 membership BEFORE opening any GT. No Test option exists."""
    from m31_core.ace.gt_io import load_verified_gt
    from m31_core.ace.edit_ops import edit_ops_for_image
    manifest = json.loads((bundle / "contract_manifest.json").read_text(encoding="utf-8"))
    round_id = manifest["round_id"]
    s3_path = (bundle / manifest["files"]["s3"]).resolve()
    s1_path = (bundle / manifest["files"]["s1"]).resolve()
    if not s3_path.is_relative_to(bundle.resolve()) or not s1_path.is_relative_to(bundle.resolve()):
        raise ValueError("Unsafe bundle file path")
    s3 = [json.loads(s) for s in s3_path.read_text(encoding="utf-8").splitlines() if s.strip()]
    by_id = {r["image_id"]: r for r in s3}
    if len(by_id) != len(s3):
        raise ValueError("Duplicate S3 image_id")
    which = {r["image_id"]: ("calib" if r["split"] == "calib" else "L") for r in s3
             if r["split"] == "calib" or (r["split"] == "pool" and r.get("labeled_round") is not None and r["labeled_round"] <= round_id)}
    which = {iid: scope for iid, scope in which.items() if scope in scopes}
    groups = {"L": set(), "calib": set()}
    for iid, scope in which.items():
        group = by_id[iid].get("group_id")
        if not group:
            raise ValueError("Missing group_id for development split")
        groups[scope].add(group)
    if groups["L"] & groups["calib"]:
        raise ValueError("L and Calib overlap in group_id")
    rows, seen, log = {"L": [], "calib": []}, set(), []
    with s1_path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            record = json.loads(line)
            iid = record["image_id"]
            if iid not in which:
                continue
            if iid in seen:
                raise ValueError("Duplicate S1 image_id")
            seen.add(iid)
            if (record.get("round_id") != round_id or record.get("weights_sha256") != manifest["weights_sha256"] or
                    record.get("run_id") != manifest["run_id"]):
                raise ValueError("S1 detector/round/run mismatch")
            s = by_id[iid]
            if any(record.get(k) != s.get(k) for k in ["image_width", "image_height"]):
                raise ValueError("Image size differs from S3")
            if record.get("image_sha256") != s.get("sha256"):
                raise ValueError("Image hash differs from S3")
            gt = load_verified_gt(s, gt_root, which[iid], round_id)
            target = edit_ops_for_image(record, gt, manifest["class_names"])
            rows[which[iid]].append((record, target))
            log.append({"image_id": iid, "scope": which[iid], "gt_sha256": s["gt_sha256"]})
    if seen != set(which) or any(not rows[scope] for scope in scopes):
        raise ValueError("S1 does not cover all permitted development images, or a split is empty")
    return manifest, rows, log, s1_path, s3_path


def fit(args):
    from m31_core.correction.training import fit_models, evaluate
    from m31_core.pal.scoring import load_clc
    # Validate CLC integrity as part of provenance; no CLC fit or scoring here.
    model = load_clc(args.clc)
    bundle, out = Path(args.bundle).resolve(), Path(args.out).resolve()
    if out.exists():
        raise ValueError("Output already exists. Preserve prior artifacts; choose a new --out directory.")
    manifest, rows, log, s1, s3 = prepare_rows(bundle, Path(args.gt_root))
    if model.round_id != manifest["round_id"]:
        raise ValueError("CLC round differs from bundle")
    bx, by, ix, iy, training_targets = [], [], [], [], []
    for record, target in rows["L"]:
        if target["needs_adjudication"]:
            continue
        x, image, ids, excluded = features(record, manifest["class_names"])
        kinds = {b["box_id"]: b["kind"] for b in target["box_ops"]}
        for row, iid in zip(x, ids):
            if kinds[iid] in OUTCOMES:
                bx.append(row); by.append(OUTCOMES.index(kinds[iid]))
        if not excluded:
            ix.append(image); iy.append(target["B_add"]); training_targets.append(target)
    if not ix:
        raise ValueError("No usable L training images")
    bf, imf = feature_names(manifest["class_names"])
    artifact = {"schema_version": SCHEMA, "feature_version": FEATURE_VERSION, "matcher": MATCHER,
                "identity": identity(manifest, file_sha(args.clc)), "box_features": bf, "image_features": imf,
                **fit_models(bx, by, ix, iy, ridge=args.ridge, maxiter=args.maxiter),
                "training": {"scope": "L", "n_images": len(ix), "n_box_targets": len(by),
                             "n_no_detection_images": sum(not r["boxes"] and not t["needs_adjudication"] for r, t in rows["L"]),
                             "s1_sha256": file_sha(s1), "s3_sha256": file_sha(s3),
                             "L_ids_sha256": digest(sorted(r[0]["image_id"] for r in rows["L"])),
                             "gt_access_log_sha256": digest(log), "ridge": args.ridge,
                             "code_sha256": {str(p.relative_to(ROOT)): file_sha(p) for p in
                                             [Path(__file__).resolve(), ROOT / "m31_core/correction/estimator.py",
                                              ROOT / "m31_core/correction/training.py"]}},
                "validation": {"status": "development_calib_only"},
                "created_at": datetime.now(timezone.utc).isoformat(), "interval": None}
    artifact["artifact_id"] = digest(artifact)
    estimator = CorrectionEstimator(artifact, identity(manifest, file_sha(args.clc)))
    report = evaluate(estimator, rows["calib"], training_targets)
    artifact["validation"] = report
    artifact["artifact_id"] = digest({k: v for k, v in artifact.items() if k != "artifact_id"})
    CorrectionEstimator(artifact, identity(manifest, file_sha(args.clc)))
    out.mkdir(parents=True)
    write = lambda name, data: (out / name).write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    write("estimator.json", artifact)
    write("calib_report.json", report)
    write("gt_access_log.json", log)
    write("evaluation_protocol.json", {"status": "development_only", "unit": "t04_edit_unit", "matcher": MATCHER,
                                      "artifact_id": artifact["artifact_id"], "train": "L", "development": "Calib",
                                      "independent_test": "not_run", "interval": "not_supported",
                                      "metrics": ["MAE", "RMSE", "bias", "median_L_baseline", "no_detection", "per_class"],
                                      "restriction": "Existing Test was already viewed; do not optimize repeatedly on it. "
                                                     "A new independent evaluation protocol must be agreed before new claims."})
    print(json.dumps({"out": str(out), "artifact_id": artifact["artifact_id"], "test": "not_run", "fit_notes": artifact["fit_notes"]}))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    subs = ap.add_subparsers(dest="command", required=True)
    f = subs.add_parser("fit", help="Explicit offline fit on verified L; evaluate only Calib")
    for name in ("bundle", "clc", "gt-root", "out"):
        f.add_argument("--" + name, required=True)
    f.add_argument("--ridge", type=float, default=0.01)
    f.add_argument("--maxiter", type=int, default=500)
    p = subs.add_parser("proposals", help="Adapt existing label_critic output; no detector is run")
    for name in ("bundle", "clc", "critic-json", "image", "source-name", "source-version", "out"):
        p.add_argument("--" + name, required=True)
    e = subs.add_parser("evaluate-proposals", help="Offline localization diagnostics on cached Calib images only")
    for name in ("bundle", "clc", "gt-root", "cache", "out"):
        e.add_argument("--" + name, required=True)
    args = ap.parse_args(argv)
    try:
        if args.command == "fit":
            fit(args)
        elif args.command == "evaluate-proposals":
            evaluate_proposals(args)
        else:
            proposal_cache(args)
    except (ValueError, OSError, KeyError) as exc:
        ap.exit(1, f"Correction fit stopped: {exc}\n")


def proposal_cache(args):
    from m31_core.correction.proposals import SCHEMA as CACHE_SCHEMA, validate_cache
    from m31_core.guards import reject_ground_truth
    bundle = Path(args.bundle)
    manifest = json.loads((bundle / "contract_manifest.json").read_text(encoding="utf-8"))
    report = json.loads(Path(args.critic_json).read_text(encoding="utf-8"))
    reject_ground_truth(report)
    if report.get("schema_version") != "m31.v2.label_critic.v1":
        raise ValueError("Expected existing label_critic report, not evaluator/GT")
    iid = report.get("image_id")
    record = None
    with (bundle / manifest["files"]["s1"]).open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if row["image_id"] == iid:
                record = row; break
    if not record or file_sha(args.image) != record.get("image_sha256"):
        raise ValueError("Actual image hash does not match critic image_id in S1")
    if any(report.get(k) != record.get(k) for k in ("image_width", "image_height")):
        raise ValueError("Critic dimensions differ from S1")
    cache = {"schema_version": CACHE_SCHEMA, "identity": identity(manifest, file_sha(args.clc)),
             "source": {"name": args.source_name, "version": args.source_version, "kind": "label_critic",
                        "input_sha256": file_sha(args.critic_json),
                        "note": "Report and supplied image were bound by the operator; hashes do not attest how the critic ran."},
             "images": [{"image_id": iid, "image_sha256": record["image_sha256"],
                         "image_width": record["image_width"], "image_height": record["image_height"],
                         "candidates": [{"candidate_id": str(c.get("box_id", f"miss-{i}")),
                                         "xyxy": c["xyxy"], "class_name": c.get("label"),
                                         "source_score": c.get("confidence"), "reason": c.get("reason", "Critic nghi bỏ sót")}
                                        for i, c in enumerate(report.get("candidates", {}).get("suspected_missed", []))]}]}
    validate_cache(cache, cache["identity"], {iid: record})
    out = Path(args.out)
    if out.exists():
        raise ValueError("Output exists; choose a new --out")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"out": str(out), "n_candidates": len(cache["images"][0]["candidates"])}))


def evaluate_proposals(args):
    from m31_core.correction.proposals import validate_cache
    from m31_core.correction.evaluation import localization_report
    out = Path(args.out)
    if out.exists():
        raise ValueError("Output exists; choose a new --out")
    manifest, rows, log, *_ = prepare_rows(Path(args.bundle).resolve(), Path(args.gt_root), scopes=("calib",))
    records = {r["image_id"]: r for r, _ in rows["calib"]}
    targets = {r["image_id"]: t for r, t in rows["calib"]}
    raw = json.loads(Path(args.cache).read_text(encoding="utf-8"))
    cache = validate_cache(raw, identity(manifest, file_sha(args.clc)), records)
    selected = [i for i in cache["images"] if not targets[i["image_id"]]["needs_adjudication"]]
    report = localization_report([(i["candidates"], targets[i["image_id"]]["missed"]) for i in selected])
    report.update(cache_sha256=file_sha(args.cache), n_calib_images=len(records),
                  n_images_cached=len(cache["images"]), n_excluded_adjudication=len(cache["images"]) - len(selected),
                  gt_access_log=log, identity=cache["identity"], independent_test="not_run")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"out": str(out), "modes": report["modes"]}))


if __name__ == "__main__":
    main()
