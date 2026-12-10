"""P2 staged AL commands: import/check P4, initialize, prepare, train, select next round."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.baselines.entropy_sampler import sample_entropy
from tools.baselines.random_sampler import sample_random
from tools.bdd_to_yolo import write_json
from tools.p2.handoff import check_handoff, digest, import_handoff, require, safe_child
from tools.p2.package import package_code
from tools.p2.training import prepare_dataset, train_round, validate_selection
from tools.validate_pal_contract import load_json, load_rows, no_ground_truth


def write_selection(output, value):
    output = Path(output).resolve()
    require(not output.exists(), "Selection output already exists; choose a new directory")
    output.mkdir(parents=True)
    write_json(output / "selection.json", value)
    (output / "selected_ids.txt").write_text("\n".join(value["selected_ids"]) + "\n", encoding="utf-8", newline="\n")
    (output / "labeled_ids.txt").write_text("\n".join(value["labeled_ids"]) + "\n", encoding="utf-8", newline="\n")
    return value


def initialize(handoff, output, *, seed=31):
    pool = {k: r for k, r in handoff["rows"].items() if r["split"] == "pool"}
    supplied = {k for k, r in pool.items() if r["labeled_round"] is not None}
    require(all(r["labeled_round"] in (None, 1) for r in pool.values()), "Need the base S3, not a later round")
    # A P4-declared common initial set wins over local sampling, so all methods use the same IDs.
    require(not supplied or len(supplied) == 250, "P4 initial set must contain exactly 250 images")
    selected = sorted(supplied) if supplied else sample_random(pool, 250, seed)
    value = {"schema_version": "m31.p2.selection.v1", "method": "initial_shared", "round_id": 1,
             "seed": seed, "budget": 250, "selected_ids": selected, "labeled_ids": selected,
             "initial_source": "p4_labeled_round_1" if supplied else "uniform_seeded_random",
             "split_manifest_sha256": handoff["split_manifest_sha256"],
             "evidence_sha256": handoff["evidence_sha256"], "source_model_sha256": None}
    validate_selection(value, handoff)
    return write_selection(output, value)


def select_next(handoff, previous_path, model_run_path, output, *, method, predictions=None,
                pal_selection=None, score_threshold=0.25):
    previous = load_json(previous_path)
    labeled = validate_selection(previous, handoff)
    require(previous["round_id"] < 5, "Five model rounds already selected")
    require(previous["method"] in ("initial_shared", method), "Cannot switch acquisition method mid-run")
    model_run = load_json(model_run_path)
    require(model_run.get("status") == "completed" and model_run.get("selection") == previous,
            "Model run is incomplete or belongs to a different selection")
    checkpoint = safe_child(Path(model_run_path).resolve().parent, model_run["checkpoint"])
    require(digest(checkpoint) == model_run["checkpoint_sha256"], "Model checkpoint hash mismatch")
    pool = {k: r for k, r in handoff["rows"].items() if r["split"] == "pool"}
    candidates = sorted(set(pool) - set(labeled))
    source_hash = model_run["checkpoint_sha256"]
    acquisition = {}
    if method == "random":
        selected = sample_random(candidates, 250, previous["seed"] + previous["round_id"])
    elif method == "entropy":
        require(predictions is not None, "Entropy requires real P1 S1 predictions for the current model")
        selected, acquisition = sample_entropy(load_rows(predictions), candidates, 250,
                                              expected_rows=pool, weights_sha256=source_hash,
                                              round_id=previous["round_id"], score_threshold=score_threshold)
        acquisition["predictions_sha256"] = digest(predictions)
    elif method == "pal":
        require(pal_selection is not None, "PAL requires P3's original PAL selection, not CVAT priority sorting")
        proposal = load_json(pal_selection)
        no_ground_truth(proposal, "P3 selection")
        require(proposal.get("selector") == "pal-original" and proposal.get("weights_sha256") == source_hash and
                proposal.get("round_id") == previous["round_id"] and
                proposal.get("split_manifest_sha256") == handoff["split_manifest_sha256"] and
                bool(proposal.get("selection_context_id")), "P3 PAL selection context mismatch")
        selected = proposal.get("selected_ids", [])
        acquisition = {"pal_selection_sha256": digest(pal_selection),
                       "selection_context_id": proposal["selection_context_id"]}
    else:
        raise ValueError("Unknown acquisition method")
    require(len(selected) == 250 and len(set(selected)) == 250 and set(selected) <= set(candidates),
            "Must select exactly 250 distinct unlabeled pool IDs")
    value = {**previous, "method": method, "round_id": previous["round_id"] + 1,
             "selected_ids": selected, "labeled_ids": labeled + selected,
             "previous_selection_sha256": digest(previous_path), "source_model_sha256": source_hash,
             "base_weights_sha256": model_run["weights_sha256"],
             "model_run_sha256": digest(model_run_path), "acquisition": acquisition}
    validate_selection(value, handoff)
    return write_selection(output, value)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    imp = sub.add_parser("import-handoff", help="Copy P4 folder/ZIP into a new isolated local directory")
    imp.add_argument("--source", type=Path, required=True)
    imp.add_argument("--output", type=Path, required=True)
    package = sub.add_parser("package-code", help="Export code/notebook only for a GPU machine")
    package.add_argument("--output", type=Path, required=True)
    for name in ("check", "init", "prepare", "train", "select"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--handoff", type=Path, required=True)
        if name != "check":
            cmd.add_argument("--output", type=Path, required=True)
        if name in ("init",):
            cmd.add_argument("--seed", type=int, default=31)
        if name == "prepare":
            cmd.add_argument("--selection", type=Path, required=True)
            cmd.add_argument("--images-zip", type=Path, required=True)
            cmd.add_argument("--labels-zip", type=Path, required=True)
        if name == "train":
            cmd.add_argument("--prepared", type=Path, required=True)
            cmd.add_argument("--weights", type=Path, required=True)
            cmd.add_argument("--device", default="0")
            cmd.add_argument("--execute", action="store_true", help="Actually train on CUDA; otherwise preflight only")
        if name == "select":
            cmd.add_argument("--previous-selection", type=Path, required=True)
            cmd.add_argument("--model-run", type=Path, required=True)
            cmd.add_argument("--method", choices=("random", "entropy", "pal"), required=True)
            cmd.add_argument("--predictions", type=Path)
            cmd.add_argument("--pal-selection", type=Path)
            cmd.add_argument("--score-threshold", type=float, default=0.25)
    args = parser.parse_args()
    try:
        if args.command == "import-handoff":
            result = import_handoff(args.source, args.output)
        elif args.command == "package-code":
            result = package_code(args.output)
        else:
            handoff = check_handoff(args.handoff)
            if args.command == "check":
                result = handoff
            elif args.command == "init":
                result = initialize(handoff, args.output, seed=args.seed)
            elif args.command == "prepare":
                result = prepare_dataset(handoff, args.selection, args.images_zip, args.labels_zip, args.output)
            elif args.command == "train":
                result = train_round(handoff, args.prepared, args.weights, args.output,
                                     device=args.device, execute=args.execute)
            else:
                result = select_next(handoff, args.previous_selection, args.model_run, args.output,
                                     method=args.method, predictions=args.predictions,
                                     pal_selection=args.pal_selection, score_threshold=args.score_threshold)
        summary = {k: result[k] for k in ("status", "counts", "round_id", "method", "checkpoint") if k in result}
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    except (ValueError, OSError) as exc:
        parser.exit(1, f"P2 stopped: {exc}\n")


if __name__ == "__main__":
    main()
