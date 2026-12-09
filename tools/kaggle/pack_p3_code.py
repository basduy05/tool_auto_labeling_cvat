"""Build the folder uploaded as the Kaggle code dataset for P3 (PAL core).

    python -X utf8 tools/kaggle/pack_p3_code.py dist/kaggle_p3_code

Copies only what PAL selection needs (no GT, no data, no weights) and writes p3_code_info.json
(git commit, dirty flag, sha256 of every file) so each Kaggle run can be traced to its code.
Then, the first time:  kaggle datasets init -p dist/kaggle_p3_code   (edit id/title)
                       kaggle datasets create -p dist/kaggle_p3_code --dir-mode zip
and on code changes:   kaggle datasets version -p dist/kaggle_p3_code -m "<what changed>" --dir-mode zip
"""
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILES = ["m31_core/guards.py", "m31_core/pal/__init__.py", "m31_core/pal/budget.py",
         "m31_core/pal/guide.py", "m31_core/pal/lius.py", "m31_core/pal/scoring.py",
         "m31_core/pal/selector.py", "tools/pal_select.py", "tools/pal_score.py",
         "tools/validate_pal_contract.py"]
SCHEMA_DIR = "m31/schema/pal_v1"


def git(*args) -> str:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 1
    dest = Path(argv[0]).resolve()
    meta = dest / "dataset-metadata.json"
    keep = meta.read_bytes() if meta.is_file() else None  # keep the Kaggle id between versions
    if dest.exists():
        shutil.rmtree(dest)
    rels = FILES + sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / SCHEMA_DIR).glob("*.json"))
    rels.append("tools/kaggle/kaggle_p3_run.py")
    digests = {}
    for rel in rels:
        target = dest / ("kaggle_p3_run.py" if rel.endswith("kaggle_p3_run.py") else rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, target)
        digests[target.relative_to(dest).as_posix()] = hashlib.sha256(target.read_bytes()).hexdigest()
    tree = hashlib.sha256("".join(f"{k}:{v}\n" for k, v in sorted(digests.items())).encode()).hexdigest()
    status = git("status", "--porcelain", "--", *rels)
    info = {"git_commit": git("rev-parse", "--short", "HEAD") or "unknown", "dirty": bool(status),
            "files_sha256": tree, "files": digests}
    (dest / "p3_code_info.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    if keep:
        meta.write_bytes(keep)
    print(f"{dest}: {len(digests)} files, tree {tree[:12]}, commit {info['git_commit']}"
          f"{' (uncommitted changes)' if info['dirty'] else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
