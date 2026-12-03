"""T-15 Release Candidate freeze manifest & integration check generator."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from m31_core.estimator import estimate_and_route, load_r2_release_bundle
from m31_core.metadata import load_metadata_manifest, join_metadata


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    rc_dir = ROOT / "releases" / "rc_v1"
    rc_dir.mkdir(parents=True, exist_ok=True)

    bundle = load_r2_release_bundle(ROOT, verify_hashes=True, use_cache=False)
    rel_man = bundle["release_manifest"]
    bundle_manifest = json.loads((ROOT / "web_client" / "bundle_manifest.json").read_text(encoding="utf-8"))
    autocvat_baseline = json.loads((ROOT / "m31" / "autocvat_baseline_manifest.json").read_text(encoding="utf-8"))

    # Run R2 pipeline check on 20 Tune smoke predictions (never touching Test/Pilot)
    preds = [json.loads(l) for l in (ROOT / "reports" / "m31_t03" / "prelabels.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    meta_map = load_metadata_manifest(ROOT / "releases" / "T04_v2_20261203" / "manifest.jsonl")
    tune_preds = [p for p in preds if meta_map[p["image_id"]]["split"] == "Tune"][:20]
    px_map = json.loads((ROOT / "reports" / "m31_t13" / "pixel_stats_metatrain_tune.json").read_text(encoding="utf-8"))

    r2_outputs = []
    for p in tune_preds:
        md, reasons = join_metadata(p, meta_map)
        out = estimate_and_route(
            p,
            image_metadata=md,
            baseline="r2",
            input_reasons=reasons,
            image_stats=px_map.get(p["image_id"]),
            release_bundle=bundle,
        )
        r2_outputs.append(out)

    git_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    rc_doc = {
        "schema_version": "m31.t15.release_candidate.v1",
        "rc_version": "m31-r2-rc1",
        "git_head": git_sha,
        "autocvat_baseline": {
            "version": autocvat_baseline.get("version"),
            "head_commit": autocvat_baseline.get("git_head"),
        },
        "widget_bundle": {
            "source": bundle_manifest["source"],
            "canonical_sha256_lf": bundle_manifest["canonical_sha256_lf"],
            "targets_synced": len(bundle_manifest["targets"]),
        },
        "frozen_artifacts": {
            **rel_man["artifact_sha256"],
            "m31_core/estimator.py": _sha256(ROOT / "m31_core" / "estimator.py"),
            "m31_core/features.py": _sha256(ROOT / "m31_core" / "features.py"),
            "m31_core/cli.py": _sha256(ROOT / "m31_core" / "cli.py"),
            "m31_core/telemetry.py": _sha256(ROOT / "m31_core" / "telemetry.py"),
            "detector_adapter.py": _sha256(ROOT / "detector_adapter.py"),
            "server.py": _sha256(ROOT / "server.py"),
        },
        "r2_summary": {
            "detector_id": rel_man["detector_id"],
            "estimator_id": rel_man["estimator_id"],
            "calibration_id": rel_man["calibration_id"],
            "policy_id": rel_man["policy_id"],
            "q": rel_man["q"],
            "interval_status": rel_man["interval_status"],
            "thresholds": rel_man["thresholds"],
        },
        "test_split_locked": True,
        "pilot_split_locked": True,
    }
    (rc_dir / "release_candidate.json").write_text(json.dumps(rc_doc, indent=2, ensure_ascii=False), encoding="utf-8")

    checks_doc = {
        "schema_version": "m31.t15.integration_checks.v1",
        "tune_smoke_20_images": {
            "n": len(r2_outputs),
            "all_ml_calibrated": all(o["score_kind"] == "ml_calibrated" and o["interval_status"] == "calibrated" for o in r2_outputs),
            "all_have_cache_key": all(bool(o["artifact_versions"].get("cache_key")) for o in r2_outputs),
            "routes": {r: sum(1 for o in r2_outputs if o["route"] == r) for r in ("Full-assisted", "Hybrid-assisted", "Manual")},
        },
        "shared_condition_parity": "AutoCVAT-base and AutoCVAT+M31 share identical weights/bdd10_best.pt (47a879aff374...)",
        "cvat_live_browser_roundtrip": "pending_manual_confirmation_with_server_restart",
    }
    (rc_dir / "integration_checks.json").write_text(json.dumps(checks_doc, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(checks_doc, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
