"""Upload clean AutoCVAT runtime directly to Hugging Face Spaces via HfApi (Xet-compatible, no Git binary rejection).

Usage:
    python tools/deploy_hf_space.py --token hf_YOUR_WRITE_TOKEN
    python tools/deploy_hf_space.py --repo basduy05/autocvat-cracktheegg --token hf_YOUR_WRITE_TOKEN
"""
import argparse
import os
import sys
from pathlib import Path
from huggingface_hub import HfApi

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

IGNORE_PATTERNS = [
    ".git",
    ".git/**",
    ".github/**",
    "**/__pycache__/**",
    "**/*.pyc",
    "**/*.pyo",
    ".pytest_cache/**",
    "scratch/**",
    "example/**",
    "runs/**",
    "releases/**",
    "docs/**",
    "documentation/**",
    "odcspandera(docs)/**",
    "reports/**",
    "tests/**",
    "notebooks/**",
    "artifacts/**",
    "data/**",
    "AutoCVAT_Extension/**",
    "extension/**",
    "m31/**",
    "m31_audit/**",
    "scripts/**",
    "deployment/**",
    "elements/**",
    "logo/**",
    "*.zip",
    "*.bat",
    "CHANGELOG.md",
    "pytest.ini",
]


def main():
    p = argparse.ArgumentParser(description="Deploy AutoCVAT Studio to Hugging Face Spaces")
    p.add_argument("--repo", default="basduy05/autocvat-cracktheegg", help="HF Space repo_id (user/space)")
    p.add_argument("--token", default=os.environ.get("HF_TOKEN", ""), help="HF Write Access Token (hf_...)")
    args = p.parse_args()
    token = (args.token or "").strip()
    if not token:
        raise SystemExit("Thieu --token hf_... (hoac bien moi truong HF_TOKEN).")

    api = HfApi(token=token)
    print(f"[HF Deploy] Uploading clean AutoCVAT runtime to https://huggingface.co/spaces/{args.repo} ...", flush=True)
    api.upload_folder(
        folder_path=str(ROOT),
        repo_id=args.repo,
        repo_type="space",
        ignore_patterns=IGNORE_PATTERNS,
        commit_message="Deploy AutoCVAT Studio + Landing + Admin",
    )
    # Also upload the 9 exact verified ACE runtime files (models + policies) via HF Xet
    # so the Space boots immediately without needing GitHub Private Repo access!
    from tools.ace_web_runtime import PATHS as RUNTIME_PATHS
    missing = [rel for rel in RUNTIME_PATHS if not (ROOT / rel).is_file()]
    if missing:
        print(f"[HF Deploy] Warning: missing local runtime files: {missing}", flush=True)
    else:
        import shutil, tempfile
        with tempfile.TemporaryDirectory() as td:
            for rel in RUNTIME_PATHS:
                dst = Path(td) / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / rel, dst)
            print("[HF Deploy] Uploading 9 verified runtime model/policy files via HF Xet...", flush=True)
            api.upload_folder(
                folder_path=td,
                repo_id=args.repo,
                repo_type="space",
                commit_message="Upload verified ACE Web Runtime models & policies",
            )
    print(f"[HF Deploy] DONE! Mo https://huggingface.co/spaces/{args.repo} -> tab Logs de theo doi build.", flush=True)


if __name__ == "__main__":
    main()
