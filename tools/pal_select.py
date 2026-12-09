"""PAL selection CLI (P3): S1 + S3 (+ GT of labeled images) + S4  ->  S2 + selection list.

Usage (fixture smoke test):
    python -X utf8 tools/pal_select.py tests/fixtures/pal_v223 --out runs/pal_fixture --budget 3 --validate

Usage (real round k, called by P2's AL loop):
    python -X utf8 tools/pal_select.py <bundle_round_k> --data-root <bdd_root> --out <run>/round_k \
        --budget 250 --validate

Inputs (paths come from <bundle>/contract_manifest.json, contract v1):
    S1 predictions.jsonl, S3 split_manifest.jsonl, S4 embeddings.npy + embedding_ids.json,
    GT files (S3 gt_path, resolved under --data-root) -- read ONLY for images labeled at round_id.
Outputs in --out (never inside the bundle):
    assessments.jsonl   S2, one row per S1 image (validated with --validate)
    selection.json      P2 format m31.p2.selection.v1: selected_ids for round_id = bundle round + 1,
                        labeled_ids = L u selected, S3 / checkpoint / evidence hashes
    pal_report.json     PAL detail: fit scope, Calib holdout check, per-class lists, b_c, r_c
    clc_params.json     CLC coefficients per class (Fig. 2 for P5), estimator_id
CLC, feature scaling and L statistics are fitted on the labeled pool only; Calib is held out.
Exit code 0 = success, 1 = input/contract error, 2 = leakage guard tripped.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from m31_core.pal import lius as L  # noqa: E402
from m31_core.pal import selector as S  # noqa: E402


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path: Path, payload) -> None:
    Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
                          newline="\n")


def calibration_holdout(model, calib_records, data, round_id: int) -> dict:
    """Out-of-sample check of the L-fitted CLC on Calib (not used for fitting or selection)."""
    boxes = L.label_calibration_boxes(calib_records, {r["image_id"]: data["gt"][r["image_id"]]
                                                      for r in calib_records}, data["split"], round_id)
    if not boxes:
        return {"n_images": len(calib_records), "n_boxes": 0, "brier": None, "tp_rate": None,
                "mean_p_tp": None, "per_class": {}}
    p, _ = model.predict_p_tp([b for b, _ in boxes])
    y = np.array([t for _, t in boxes], dtype=np.float64)
    per = {}
    for cls in sorted({b["class_name"] for b, _ in boxes}):
        idx = [i for i, (b, _) in enumerate(boxes) if b["class_name"] == cls]
        per[cls] = {"n": len(idx), "brier": float(np.mean((p[idx] - y[idx]) ** 2)),
                    "tp_rate": float(y[idx].mean()), "mean_p_tp": float(p[idx].mean())}
    return {"n_images": len(calib_records), "n_boxes": len(boxes),
            "brier": float(np.mean((p - y) ** 2)), "tp_rate": float(y.mean()),
            "mean_p_tp": float(p.mean()), "per_class": per,
            "note": "diagnostic only; calibration_status stays 'uncalibrated' until P5 freezes a calibration"}


def load_embeddings(bundle: Path, manifest: dict):
    """S4 -> {image_id: unit vector}, after checking hash, order, dtype and norms."""
    files = manifest["files"]
    meta = json.loads((bundle / files["embedding_ids"]).read_text(encoding="utf-8"))
    raw = (bundle / files["embeddings"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != meta["embedding_sha256"]:
        raise ValueError("S4 embedding hash mismatch")
    vecs = np.load(bundle / files["embeddings"], allow_pickle=False)
    if vecs.dtype != np.float32 or vecs.shape != (len(meta["image_ids"]), meta["dimension"]):
        raise ValueError("S4 must be N x D float32 in image_ids order")
    vecs = vecs.astype(np.float64)
    if not np.allclose(np.linalg.norm(vecs, axis=1), 1.0, atol=1e-4):
        raise ValueError("S4 rows must be L2-normalised")
    return {img: vecs[k] for k, img in enumerate(meta["image_ids"])}, meta


def check_original_split(path, split_rows):
    """P4's original S3 (round 0): same images and splits as the round-state S3 of the bundle;
    only labeled_round may differ, and only from null to a round. Returns its sha256 (or None)."""
    if not path:
        return None
    seen = set()
    with open(path, encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            cur = split_rows.get(row["image_id"])
            if cur is None or cur["split"] != row["split"]:
                raise ValueError(f"original S3 line {n}: {row['image_id']} differs from bundle S3 (id/split)")
            if row.get("labeled_round") not in (None, cur.get("labeled_round")):
                raise ValueError(f"original S3 line {n}: {row['image_id']} labeled_round changed")
            seen.add(row["image_id"])
    if seen != set(split_rows):
        raise ValueError(f"original S3 has {len(seen)} images, bundle S3 has {len(split_rows)}")
    return sha256_file(path)


def run(args) -> dict:
    bundle = Path(args.bundle).resolve()
    out = Path(args.out).resolve()
    if out == bundle:
        raise ValueError("--out must not be the bundle directory (never overwrite S2 of a bundle)")
    manifest = json.loads((bundle / "contract_manifest.json").read_text(encoding="utf-8"))
    round_id = int(args.round_id or manifest["round_id"])
    if round_id != int(manifest["round_id"]):
        raise ValueError(f"--round-id {round_id} differs from bundle round {manifest['round_id']}")
    classes = tuple(manifest.get("class_names") or L.BDD10_CLASSES)

    data = L.load_bundle(bundle, round_id, data_root=args.data_root)
    fit_set, calib, pool, all_records = data["train_labeled"], data["calib"], data["pool"], data["all"]
    if not fit_set:
        raise ValueError("no labeled pool images (labeled_round <= round_id): cannot fit CLC on L")

    # CLC + feature scaling + all statistics of L are fitted on the labeled pool L only.
    # Calib (GT readable) is held out: used here only for an out-of-sample calibration check.
    mode = L.FEATURE_MODE_CONF_ONLY if args.conf_only else L.choose_feature_mode(fit_set, pool)
    fit_boxes = L.label_calibration_boxes(fit_set, data["gt"], data["split"], round_id)
    model = L.fit_clc(fit_boxes, mode, round_id, classes=classes)
    holdout = calibration_holdout(model, calib, data, round_id)

    scorable = [r for r in all_records if L.record_scorable(r, mode)]
    box_scores = L.score_lius(scorable, model)

    vectors, s4_meta = (None, None) if args.no_embeddings else load_embeddings(bundle, manifest)
    cfg = S.PalConfig(budget=args.budget, alpha=args.alpha, beta=args.beta, gamma=args.gamma,
                      candidate_factor=args.candidate_factor, classes=classes)
    seed = {"run_id": manifest["run_id"], "round_id": round_id, "estimator_id": model.estimator_id,
            "embedding_set_id": s4_meta["embedding_set_id"] if s4_meta else None}
    no_sel = bool(getattr(args, "no_selection", False))
    # Final round: S2 + CLC only. No batch is selected, so no S2 row gets pal_score/priority/train.
    sel = S.SelectionResult(selected=[], per_class={}) if no_sel else S.select(pool, fit_set, box_scores,
                                                                               vectors, cfg, seed)
    fit_ids = sorted(r["image_id"] for r in fit_set)
    rows = S.build_s2_rows(all_records, data["split"], box_scores, model, sel, vectors, fit_ids, manifest)

    out.mkdir(parents=True, exist_ok=True)
    with open(out / "assessments.jsonl", "w", encoding="utf-8", newline="\n") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    params = {"estimator_id": model.estimator_id, **model.export_params()}
    write_json(out / "clc_params.json", params)

    files = manifest["files"]
    evidence = {name: sha256_file(bundle / files[key]) for key, name in
                (("s1", "predictions.jsonl"), ("s3", "split_manifest.jsonl"),
                 ("embeddings", "embeddings.npy"), ("embedding_ids", "embedding_ids.json"))}
    evidence["contract_manifest.json"] = sha256_file(bundle / "contract_manifest.json")
    evidence["assessments.jsonl"] = sha256_file(out / "assessments.jsonl")
    evidence["clc_params.json"] = sha256_file(out / "clc_params.json")
    write_json(out / "fit_ids.json", {
        "schema_version": "m31.pal.fit_ids.v1", "round_id": round_id, "estimator_id": model.estimator_id,
        "clc_fit_ids": fit_ids, "calib_holdout_ids": sorted(r["image_id"] for r in calib),
        "split_manifest_sha256": evidence["split_manifest.jsonl"]})
    original_s3 = check_original_split(getattr(args, "original_split_manifest", None),
                                       {r["image_id"]: r for r in data["split"]})
    next_round = None if no_sel else round_id + 1
    # Same keys as P2's m31.p2.selection.v1 (p2_initial_selection.json); PAL detail -> pal_report.json
    selection = {
        "schema_version": "m31.p2.selection.v1",
        "method": "pal",
        "round_id": next_round,
        "seed": args.seed,
        "budget": args.budget,
        "selected_ids": sel.selected,
        "labeled_ids": sorted(set(fit_ids) | set(sel.selected)),
        "initial_source": None,
        "split_manifest_sha256": evidence["split_manifest.jsonl"],
        "original_split_manifest_sha256": original_s3,
        "evidence_sha256": evidence,
        "source_model_sha256": manifest.get("weights_sha256"),
    }
    if not no_sel:
        write_json(out / "selection.json", selection)
    report = {
        "schema_version": "m31.pal.selection_report.v1",
        "is_fixture": bool(manifest["is_fixture"]),
        "run_id": manifest["run_id"],
        "source_round_id": round_id,
        "next_labeled_round": next_round,
        "checkpoint_sha256": manifest.get("weights_sha256"),
        "detector_id": manifest.get("detector_id"),
        "split_manifest_sha256": evidence["split_manifest.jsonl"],
        "original_split_manifest_sha256": original_s3,
        "mode": "final_no_selection" if no_sel else "select",
        "fit_ids_sha256": sha256_file(out / "fit_ids.json"),
        "selection_sha256": None if no_sel else sha256_file(out / "selection.json"),
        "selection_context_id": sel.selection_context_id,
        "estimator_id": model.estimator_id,
        "feature_mode": model.feature_mode,
        "fit_scope": {"clc_and_feature_scaling": "labeled_pool", "class_statistics_L": "labeled_pool",
                      "novelty_reference": "labeled_pool", "calib": "held_out_calibration_check_only",
                      "n_fit_images": len(fit_set), "n_fit_detections": len(fit_boxes),
                      "n_calib_images": len(calib)},
        "calibration_holdout": holdout,
        "config": None if no_sel else cfg.as_dict(),
        "n_selected": len(sel.selected),
        "selected": sel.selected,
        "per_class": sel.per_class,
        "backfilled": sel.backfilled,
        "budget": None if no_sel else sel.budget_report,
        "n_unlabeled_pool": len(pool),
        "embeddings_used": vectors is not None,
    }
    write_json(out / "pal_report.json", report)

    summary = {"out": str(out), "round_id": round_id, "next_labeled_round": next_round,
               "feature_mode": model.feature_mode, "estimator_id": model.estimator_id,
               "n_fit_images": len(fit_set), "n_fit_detections": len(fit_boxes),
               "calibration_holdout": {k: holdout[k] for k in ("n_boxes", "brier")},
               "n_selected": len(sel.selected), "selected": sel.selected[:20], "s2_rows": len(rows)}
    if args.validate:
        summary["validation"] = validate(bundle, manifest, out / "assessments.jsonl", args.data_root,
                                         check_image_hashes=not getattr(args, "skip_image_hash", False))
    return summary


def validate(bundle: Path, manifest: dict, s2_path: Path, data_root, check_image_hashes: bool = True) -> dict:
    """Run tools/validate_pal_contract.py on a temp copy of the bundle with our S2 swapped in.

    GT scope is always "labeled": P3 never opens Test or unlabeled-pool GT, not even to validate.
    """
    spec = importlib.util.spec_from_file_location("validate_pal_contract",
                                                  ROOT / "tools" / "validate_pal_contract.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        shutil.copy2(bundle / "contract_manifest.json", tmp / "contract_manifest.json")
        for key, rel in manifest["files"].items():
            src = s2_path if key == "s2" else bundle / rel
            (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, tmp / rel)
        report = mod.validate_bundle(tmp, Path(data_root) if data_root else bundle,
                                     allow_fixture=bool(manifest["is_fixture"]), gt_scope="labeled",
                                     check_image_hashes=check_image_hashes)
    return {k: report[k] for k in ("status", "assessment_status_counts", "gt_scope", "gt_files_checked",
                                   "image_hashes_checked")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("bundle", help="PAL contract bundle dir (contract_manifest.json, S1, S3, S4)")
    ap.add_argument("--out", required=True, help="output dir for S2 / selection / CLC params")
    ap.add_argument("--data-root", help="root for S3 gt_path/image_path (default: bundle)")
    ap.add_argument("--round-id", type=int, help="must equal manifest round_id (safety check)")
    ap.add_argument("--budget", type=int, default=250, help="images to select this round (default 250)")
    ap.add_argument("--alpha", type=float, default=0.9)
    ap.add_argument("--beta", type=float, default=0.04)
    ap.add_argument("--gamma", type=float, default=0.02)
    ap.add_argument("--seed", type=int, help="AL run seed recorded in selection.json (P2 format)")
    ap.add_argument("--candidate-factor", type=int, default=2, help="candidates per class = factor * b_c")
    ap.add_argument("--conf-only", action="store_true", help="force CLC features [conf] only")
    ap.add_argument("--no-embeddings", action="store_true", help="skip S4: RCSP/novelty null")
    ap.add_argument("--validate", action="store_true",
                    help="run the S1-S4 contract validator on output (GT of labeled images only)")
    ap.add_argument("--no-selection", action="store_true",
                    help="final round: fit CLC and write S2 only; select nothing, no selection.json")
    ap.add_argument("--original-split-manifest",
                    help="P4's original S3; checked against the bundle S3, its sha256 is recorded")
    ap.add_argument("--skip-image-hash", action="store_true",
                    help="with --validate: do not hash image bytes (images not extracted under --data-root)")
    args = ap.parse_args(argv)
    try:
        summary = run(args)
    except L.LiusLeakageError as exc:
        print(f"LEAKAGE GUARD: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # contract / IO errors: one clear line, non-zero exit
        print(f"pal_select failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
