"""P3 (PAL core) runner for a Kaggle notebook: S1 bundle of P1 -> selection for the next round.

Runs on CPU, internet off. Inputs are attached Kaggle datasets / notebook outputs:
  * the code dataset made by tools/kaggle/pack_p3_code.py (this file lives in it),
  * P1's round package: a folder with bundle/contract_manifest.json and data_root/pal_v223_gt,
  * P4's original S3 (split_manifest.jsonl, sha 090643b3...), found by hash anywhere in the inputs.

    !python /kaggle/input/<code-dataset>/kaggle_p3_run.py --budget 250 --seed 31

Writes /kaggle/working/P3_to_P2_round<N>.zip (selection.json, pal_report.json, assessments.jsonl,
clc_params.json, README) and prints every hash P2 asks for.
"""
import argparse
import hashlib
import importlib.util
import json
import sys
import types
import zipfile
from pathlib import Path

CODE = Path(__file__).resolve().parent
ORIGINAL_S3_SHA256 = "090643b3b9f373af40ca0870e1f6895baa7c34c555b6fb13d49e4c7fa85f0676"
OUTPUTS = ("selection.json", "pal_report.json", "assessments.jsonl", "clc_params.json")


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_tool(name):
    # m31_core/__init__ imports the CVAT exporter (nodes/, elements/); PAL only needs guards + pal.
    if "m31_core" not in sys.modules:
        pkg = types.ModuleType("m31_core")
        pkg.__path__ = [str(CODE / "m31_core")]
        sys.modules["m31_core"] = pkg
    if str(CODE) not in sys.path:
        sys.path.insert(0, str(CODE))
    spec = importlib.util.spec_from_file_location(name, CODE / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def find_one(paths, what):
    paths = sorted(set(paths))
    if len(paths) != 1:
        raise SystemExit(f"need exactly one {what}, found {len(paths)}: {[str(p) for p in paths]}"
                         " -- pass it explicitly")
    return paths[0]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input-root", default="/kaggle/input")
    ap.add_argument("--work-root", default="/kaggle/working")
    ap.add_argument("--bundle", help="dir with contract_manifest.json (default: search input root)")
    ap.add_argument("--data-root", help="dir with pal_v223_gt (default: <bundle>/../data_root)")
    ap.add_argument("--original-split-manifest", help="P4 S3 (default: search inputs by sha256)")
    ap.add_argument("--budget", type=int, default=250)
    ap.add_argument("--seed", type=int, required=True)
    args = ap.parse_args(argv)

    inputs = Path(args.input_root)
    bundle = Path(args.bundle) if args.bundle else find_one(
        [p.parent for p in inputs.rglob("contract_manifest.json") if (p.parent / "predictions.jsonl").is_file()],
        "bundle (contract_manifest.json + predictions.jsonl)")
    data_root = Path(args.data_root) if args.data_root else bundle.parent / "data_root"
    if not (data_root / "pal_v223_gt").is_dir():
        raise SystemExit(f"no pal_v223_gt under {data_root} -- pass --data-root")
    original = Path(args.original_split_manifest) if args.original_split_manifest else find_one(
        [p for p in inputs.rglob("split_manifest*.jsonl") if sha256_file(p) == ORIGINAL_S3_SHA256],
        f"original S3 with sha256 {ORIGINAL_S3_SHA256[:12]}")
    manifest = json.loads((bundle / "contract_manifest.json").read_text(encoding="utf-8"))
    rnd = int(manifest["round_id"])
    out = Path(args.work_root) / f"p3_round{rnd}_out"
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} is not empty")
    print(f"bundle={bundle}\ndata_root={data_root}\noriginal_s3={original}\nround={rnd} out={out}", flush=True)

    rc = load_tool("pal_select").main([str(bundle), "--data-root", str(data_root), "--out", str(out),
                                       "--budget", str(args.budget), "--seed", str(args.seed),
                                       "--validate", "--skip-image-hash",
                                       "--original-split-manifest", str(original)])
    if rc != 0:
        return rc

    sel = json.loads((out / "selection.json").read_text(encoding="utf-8"))
    rep = json.loads((out / "pal_report.json").read_text(encoding="utf-8"))
    hashes = {name: sha256_file(out / name) for name in OUTPUTS}
    code_info = json.loads((CODE / "p3_code_info.json").read_text(encoding="utf-8")) \
        if (CODE / "p3_code_info.json").is_file() else {}
    fit, hold = rep["fit_scope"], rep["calibration_holdout"]
    lines = [
        f"# P3 -> P2: PAL round {rnd} (select {sel['budget']} for round {sel['round_id']})", "",
        f"- run_id: {rep['run_id']}",
        f"- checkpoint_sha256: {rep['checkpoint_sha256']}",
        f"- original S3 (P4): {sel['original_split_manifest_sha256']}",
        f"- round S3 (bundle): {sel['split_manifest_sha256']}",
        f"- estimator: {rep['estimator_id']} ({rep['feature_mode']})",
        f"- fit on L: {fit['n_fit_images']} images / {fit['n_fit_detections']} detections",
        f"- calib holdout: {hold.get('n_images')} images / {hold.get('n_boxes')} boxes, "
        f"Brier {hold.get('brier')}, tp_rate {hold.get('tp_rate')}, mean_p_tp {hold.get('mean_p_tp')}",
        f"- selected {len(sel['selected_ids'])}, labeled_ids {len(sel['labeled_ids'])}, seed {sel['seed']}",
        f"- per class: { {k: len(v) for k, v in rep['per_class'].items()} }",
        f"- P3 code: {code_info.get('git_commit', 'unknown')} (tree sha {code_info.get('files_sha256', '?')[:12]})",
        "", "SHA-256:", *[f"- {k}: {v}" for k, v in hashes.items()],
    ]
    (out / f"README_P3_round{rnd}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    zpath = Path(args.work_root) / f"P3_to_P2_round{rnd}.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(out.iterdir()):
            zf.write(p, p.name)
    print("\n".join(lines))
    print(f"\nzip: {zpath} sha256 {sha256_file(zpath)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
