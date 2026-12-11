"""Upload clean AutoCVAT runtime directly to Hugging Face Spaces via HfApi.create_commit.
Uses explicit CommitOperationAdd so repo .gitignore (*.pt, *.json, *.txt, *.png, *.jpg) NEVER strips required files!

Usage:
    python tools/deploy_hf_space.py --token hf_YOUR_WRITE_TOKEN
    python tools/deploy_hf_space.py --dry-run
"""
import argparse
import os
import sys
from pathlib import Path
from huggingface_hub import CommitOperationAdd, CommitOperationDelete, HfApi

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.ace_web_runtime import PATHS as RUNTIME_PATHS

INCLUDE_ROOT_FILES = [
    "README.md",
    "app.py",
    "server.py",
    "detector_adapter.py",
    "requirements.txt",
    "packages.txt",
    "VERSION",
    "LICENSE",
]

INCLUDE_DIRS = [
    "autocvat",
    "configs",
    "elements",
    "gifavt",
    "m31_core",
    "nodes",
    "requirements",
    "tools",
    "web_client",
]

SKIP_DIR_NAMES = {"__pycache__", ".pytest_cache", ".git"}
SKIP_SUFFIXES = {".pyc", ".pyo"}


def collect_files() -> list[tuple[str, Path]]:
    found: dict[str, Path] = {}
    for rel in INCLUDE_ROOT_FILES:
        p = ROOT / rel
        if p.is_file():
            found[rel] = p
    for d in INCLUDE_DIRS:
        base = ROOT / d
        if not base.is_dir():
            continue
        for p in base.rglob("*"):
            if not p.is_file():
                continue
            if any(part in SKIP_DIR_NAMES for part in p.parts):
                continue
            if p.suffix.lower() in SKIP_SUFFIXES:
                continue
            rel = p.relative_to(ROOT).as_posix()
            found[rel] = p
    for rel in RUNTIME_PATHS:
        p = ROOT / rel
        if p.is_file():
            found[rel] = p
        else:
            print(f"[HF Deploy] WARNING: missing runtime file {rel}", flush=True)
    return sorted(found.items())


def main():
    p = argparse.ArgumentParser(description="Deploy AutoCVAT Studio to Hugging Face Spaces")
    p.add_argument("--repo", default="basduy05/autocvat-cracktheegg", help="HF Space repo_id (user/space)")
    p.add_argument("--token", default=os.environ.get("HF_TOKEN", ""), help="HF Write Access Token (hf_...)")
    p.add_argument("--dry-run", action="store_true", help="List files to upload without pushing")
    args = p.parse_args()

    files = collect_files()
    total_mb = sum(fp.stat().st_size for _, fp in files) / (1024 * 1024)
    print(f"[HF Deploy] Prepared {len(files)} files ({total_mb:.1f} MB) including all 9 ACE runtime files.", flush=True)
    if args.dry_run:
        for rel, _ in files:
            if rel.startswith("runs/") or rel in ("requirements.txt", "packages.txt", "app.py", "web_client/landing/static/logo.png"):
                print("  +", rel)
        return

    token = (args.token or "").strip()
    if not token:
        raise SystemExit("Thieu --token hf_... (hoac bien moi truong HF_TOKEN).")

    api = HfApi(token=token)
    ops: list = [
        CommitOperationAdd(path_in_repo=rel, path_or_fileobj=str(fp))
        for rel, fp in files
    ]
    # Remove .gitignore from Space so HF never filters *.pt / *.json / *.txt / *.png
    try:
        remote_files = set(api.list_repo_files(repo_id=args.repo, repo_type="space"))
        if ".gitignore" in remote_files:
            ops.append(CommitOperationDelete(path_in_repo=".gitignore"))
    except Exception:
        pass

    print(f"[HF Deploy] Uploading {len(ops)} operations to https://huggingface.co/spaces/{args.repo} ...", flush=True)
    api.create_commit(
        repo_id=args.repo,
        repo_type="space",
        operations=ops,
        commit_message="Deploy complete AutoCVAT Studio + Landing + Admin + verified AI models",
    )
    print(f"[HF Deploy] DONE! Mo https://huggingface.co/spaces/{args.repo} -> tab Logs de theo doi build.", flush=True)


if __name__ == "__main__":
    main()
