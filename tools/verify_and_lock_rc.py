"""Verify and lock M31 T-15 Release Candidate artifact checksums."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
RC_PATH = ROOT / "releases" / "rc_v1" / "release_candidate.json"
BASELINE_MANIFEST = ROOT / "m31" / "autocvat_baseline_manifest.json"
BUNDLE_MANIFEST = ROOT / "web_client" / "bundle_manifest.json"


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git_head() -> str:
    try:
        out = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        return out
    except Exception:
        return "unknown"


def verify_rc(root: Path = ROOT) -> Dict[str, Any]:
    rc_path = root / "releases" / "rc_v1" / "release_candidate.json"
    if not rc_path.is_file():
        raise FileNotFoundError(f"Missing release candidate manifest: {rc_path}")
    rc = json.loads(rc_path.read_text(encoding="utf-8"))
    errors: List[str] = []

    for rel_path, expected in rc.get("frozen_artifacts", {}).items():
        fp = root / rel_path
        if not fp.is_file():
            errors.append(f"MISSING: {rel_path}")
            continue
        actual = _sha256_file(fp)
        if actual.lower() != str(expected).lower():
            errors.append(f"MISMATCH: {rel_path} (expected {expected}, got {actual})")

    baseline = rc.get("autocvat_baseline", {})
    if not baseline.get("version") or not baseline.get("head_commit"):
        errors.append("MISSING_BASELINE: autocvat_baseline.version or head_commit is null")

    bundle_manifest = root / "web_client" / "bundle_manifest.json"
    if bundle_manifest.is_file():
        bm = json.loads(bundle_manifest.read_text(encoding="utf-8"))
        rc_sha = rc.get("widget_bundle", {}).get("canonical_sha256_lf")
        if rc_sha != bm.get("canonical_sha256_lf"):
            errors.append(
                f"MISMATCH_BUNDLE: rc={rc_sha} vs bundle_manifest={bm.get('canonical_sha256_lf')}"
            )

    return {"passed": len(errors) == 0, "errors": errors, "checked_count": len(rc.get("frozen_artifacts", {}))}


def lock_rc(root: Path = ROOT) -> Dict[str, Any]:
    rc_path = root / "releases" / "rc_v1" / "release_candidate.json"
    rc = json.loads(rc_path.read_text(encoding="utf-8"))

    baseline_path = root / "m31" / "autocvat_baseline_manifest.json"
    if baseline_path.is_file():
        base_doc = json.loads(baseline_path.read_text(encoding="utf-8"))
        rc["autocvat_baseline"] = {
            "version": base_doc.get("autocvat_version", "2.16.0"),
            "head_commit": base_doc.get("git", {}).get("head_commit"),
        }

    bundle_path = root / "web_client" / "bundle_manifest.json"
    if bundle_path.is_file():
        bm = json.loads(bundle_path.read_text(encoding="utf-8"))
        rc["widget_bundle"] = {
            "source": "web_client/devtools_snippet.js",
            "canonical_sha256_lf": bm.get("canonical_sha256_lf"),
            "targets_synced": len(bm.get("targets", [])) or 4,
        }

    frozen = rc.get("frozen_artifacts", {})
    for rel_path in list(frozen.keys()):
        fp = root / rel_path
        if not fp.is_file():
            raise FileNotFoundError(f"Cannot lock missing RC artifact: {fp}")
        frozen[rel_path] = _sha256_file(fp)

    rc["git_head"] = _git_head()
    rc_path.write_text(json.dumps(rc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return rc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Verify all RC artifact checksums")
    mode.add_argument("--lock", action="store_true", help="Re-compute and lock RC artifact checksums")
    args = parser.parse_args()

    if args.lock:
        lock_rc()
    res = verify_rc()
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
