"""Fit-only CLC for ACE: the exact CLC tools/pal_select.py fits, without selecting images.

    python -X utf8 tools/ace_fit_clc.py <bundle> --data-root <dir> --round R --out runs/ace/clc_params.json

Same calls as pal_select: L.load_bundle -> choose_feature_mode(train_labeled, unlabeled pool)
-> label_calibration_boxes(train_labeled) -> fit_clc. Fit set = L (pool, labeled_round <= R);
Calib is held out. Before fitting, every GT file the bundle loader will read (L + Calib) is
verified against S3 (split, path, sha256, schema, size) by m31_core.ace.gt_io.
Writes clc_params.json (byte format of pal_select) + clc_params.meta.json. Never writes a selection.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from m31_core.ace import gt_io  # noqa: E402
from m31_core.ace.common import read_json, read_jsonl, sha256_file, sha256_ids, split_sets, write_json  # noqa: E402
from m31_core.pal import lius as L  # noqa: E402


def run(args) -> dict:
    bundle = Path(args.bundle).resolve()
    out = Path(args.out).resolve()
    if out.parent == bundle:
        raise ValueError("--out must not be inside the bundle")
    manifest = read_json(bundle / "contract_manifest.json")
    R = int(args.round)
    if R != int(manifest["round_id"]):
        raise ValueError(f"--round {R} != bundle round_id {manifest['round_id']}")
    s3 = read_jsonl(bundle / "split_manifest.jsonl")
    sets = split_sets(s3, R)
    by_id = {r["image_id"]: r for r in s3}
    for name, expected in (("L", "L"), ("calib", "calib")):
        for image_id in sets[name]:
            gt_io.load_verified_gt(by_id[image_id], args.data_root, expected, R)
    classes = tuple(manifest.get("class_names") or L.BDD10_CLASSES)
    data = L.load_bundle(bundle, R, data_root=args.data_root)
    fit_set = data["train_labeled"]
    if sorted(r["image_id"] for r in fit_set) != sets["L"]:
        raise ValueError("bundle loader fit set differs from S3 L ids")
    mode = L.FEATURE_MODE_CONF_ONLY if args.conf_only else L.choose_feature_mode(fit_set, data["pool"])
    fit_boxes = L.label_calibration_boxes(fit_set, data["gt"], data["split"], R)
    model = L.fit_clc(fit_boxes, mode, R, classes=classes)
    params = {"estimator_id": model.estimator_id, **model.export_params()}
    write_json(out, params)
    meta = {
        "schema_version": "m31.ace.clc_fit.v1",
        "round_id": R, "estimator_id": model.estimator_id, "feature_mode": model.feature_mode,
        "checkpoint_sha256": manifest.get("weights_sha256"),
        "predictions_sha256": sha256_file(bundle / "predictions.jsonl"),
        "split_manifest_sha256": sha256_file(bundle / "split_manifest.jsonl"),
        "fit_scope": "L (pool, labeled_round <= R); calib held out",
        "n_fit_images": len(fit_set), "n_fit_detections": len(fit_boxes),
        "fit_ids_sha256": sha256_ids(sets["L"]),
        "gt_files_verified": len(sets["L"]) + len(sets["calib"]),
        "clc_params_sha256": sha256_file(out),
    }
    write_json(Path(str(out)[:-5] + ".meta.json" if str(out).endswith(".json") else str(out) + ".meta.json"), meta)
    return meta


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("bundle")
    ap.add_argument("--data-root", required=True, help="root of S3 gt_path (GT of L + Calib only)")
    ap.add_argument("--round", required=True, type=int)
    ap.add_argument("--out", required=True)
    ap.add_argument("--conf-only", action="store_true")
    args = ap.parse_args(argv)
    try:
        meta = run(args)
    except Exception as exc:  # noqa: BLE001
        print(f"ace_fit_clc failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    import json
    print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
