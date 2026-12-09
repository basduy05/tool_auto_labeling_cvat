"""P0 of the ACE plan: record the chosen round and every input hash in runs/ace/inputs.json.

    python -X utf8 tools/ace_inputs.py <bundle> --round R --label final|prototype --out runs/ace/inputs.json
"""
import argparse
import importlib.metadata as md
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from m31_core.ace.common import read_json, read_jsonl, sha256_file, sha256_ids, split_sets, write_json  # noqa: E402


def git(*a) -> str:
    try:
        return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("bundle")
    ap.add_argument("--round", type=int, required=True)
    ap.add_argument("--label", choices=("final", "prototype"), required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    bundle = Path(args.bundle)
    manifest = read_json(bundle / "contract_manifest.json")
    if int(manifest["round_id"]) != args.round:
        print(f"round mismatch: manifest {manifest['round_id']} != {args.round}", file=sys.stderr)
        return 1
    s3 = read_jsonl(bundle / "split_manifest.jsonl")
    sets = split_sets(s3, args.round)
    payload = {
        "schema_version": "m31.ace.inputs.v1",
        "round_id": args.round, "label": args.label,
        "run_id": manifest.get("run_id"), "checkpoint_sha256": manifest.get("weights_sha256"),
        "files": {name: sha256_file(bundle / name) for name in
                  ("contract_manifest.json", "predictions.jsonl", "split_manifest.jsonl")},
        "sets": {k: {"n": len(v), "ids_sha256": sha256_ids(v)} for k, v in sets.items()},
        "versions": {p: md.version(p) for p in ("numpy", "scipy", "jsonschema")},
        "git_head": git("rev-parse", "HEAD"), "git_dirty": bool(git("status", "--porcelain")),
    }
    write_json(args.out, payload)
    print(payload["sets"], payload["checkpoint_sha256"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
