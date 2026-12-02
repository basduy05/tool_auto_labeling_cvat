"""Helper CLI to freeze selection.json once Kien and Nhat Anh review T-03 benchmark outputs."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence


def create_selection_file(
    manifest_path: Path,
    scope_path: Path,
    candidate_id: str,
    rationale: str,
    output_path: Path,
    reviewers: Sequence[str] = ("Do Huy Kien", "Hoang Nhat Anh"),
) -> Dict[str, Any]:
    """Generate frozen selection.json from verified manifest and scope files."""
    with open(manifest_path, "r", encoding="utf-8") as mfh:
        manifest_data = json.load(mfh)
    with open(scope_path, "r", encoding="utf-8") as sfh:
        scope_data = json.load(sfh)

    candidates = manifest_data.get("candidates", {})
    if candidate_id not in candidates:
        raise KeyError(f"Candidate '{candidate_id}' not found in '{manifest_path}'.")
    cand = candidates[candidate_id]
    if cand.get("status") != "verified":
        raise ValueError(
            f"FAIL-CLOSED: Cannot select candidate '{candidate_id}' with status '{cand.get('status')}'."
        )

    cand_scope = scope_data.get("candidates", {}).get(candidate_id, {})
    unsupported = cand_scope.get("unsupported_classes", cand.get("unsupported_target_classes", []))
    supported = cand_scope.get("supported_classes", cand.get("supported_target_classes", []))
    is_bdd10_full = len(unsupported) == 0

    selection_payload = {
        "schema_version": "m31.selection.v1",
        "frozen_at_utc": datetime.now(timezone.utc).isoformat(),
        "approved_by": list(reviewers),
        "selection_rationale": rationale,
        "scope_mode": "bdd10_full" if is_bdd10_full else "coco_fallback_with_gap",
        "has_scope_gap": not is_bdd10_full,
        "supported_classes": supported,
        "unsupported_classes_gap": unsupported,
        "final_qc_requirement": "Final Pilot & QC labels MUST cover all 10 BDD classes; unsupported classes must be annotated manually across all assisted conditions.",
        "selected_detector": {
            "candidate_id": candidate_id,
            "family": cand.get("family"),
            "weights_path": cand.get("model_requested"),
            "model_resolved": cand.get("model_resolved"),
            "sha256": cand.get("sha256"),
            "imgsz": cand.get("imgsz"),
            "conf": cand.get("conf"),
            "iou": cand.get("iou"),
            "precision": cand.get("precision"),
            "device": cand.get("device"),
            "dependency_versions": cand.get("dependency_versions", {}),
        },
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as ofh:
        json.dump(selection_payload, ofh, indent=2, ensure_ascii=False)
    return selection_payload


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(description="Freeze T-03 selection.json")
    parser.add_argument("--manifest", type=Path, required=True, help="Path to detector_manifest.json")
    parser.add_argument("--scope", type=Path, required=True, help="Path to scope.json")
    parser.add_argument("--candidate-id", type=str, required=True, help="Verified candidate_id to lock")
    parser.add_argument("--rationale", type=str, required=True, help="Quality/effort/CPU justification")
    parser.add_argument("--output", type=Path, default=Path("reports/m31_t03/selection.json"))
    args = parser.parse_args(argv)

    payload = create_selection_file(
        manifest_path=args.manifest,
        scope_path=args.scope,
        candidate_id=args.candidate_id,
        rationale=args.rationale,
        output_path=args.output,
    )
    print(json.dumps(payload, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
