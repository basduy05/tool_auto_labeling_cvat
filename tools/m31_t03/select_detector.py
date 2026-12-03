"""Freeze selection.json aligned with both T-05 m31.prediction.v1 identity and T-03 WBS requirements."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Sequence


def create_selection_file(
    manifest_path: Path,
    scope_path: Path,
    candidate_id: str,
    rationale: str,
    output_path: Path,
    reviewers: Sequence[str] = ("Do Huy Kien", "Hoang Nhat Anh"),
) -> Dict[str, Any]:
    """Generate frozen selection.json from verified detector_manifest.json and scope.json."""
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

    scope_id = cand.get("scope_id") or cand_scope.get("scope_id") or (
        "bdd10" if is_bdd10_full else "coco7_bdd10_fallback"
    )
    inf_cfg = cand.get("inference_config") or {
        "imgsz": int(cand.get("imgsz", 640)),
        "conf_threshold": float(cand.get("conf", 0.25)),
        "iou_threshold": float(cand.get("iou", 0.65)),
        "device": str(cand.get("device", "cpu")),
    }
    pred_aliases = dict(scope_data.get("pred_aliases_by_scope", {}).get(scope_id, {}))

    raw_wpath = cand.get("weights_path") or cand.get("model_requested")
    if raw_wpath:
        repo_root = Path(__file__).resolve().parent.parent.parent
        try:
            cand_wpath = Path(raw_wpath).resolve().relative_to(repo_root.resolve()).as_posix()
        except Exception:
            cand_wpath = str(raw_wpath)
    else:
        cand_wpath = cand.get("model_requested")

    selection_payload = {
        "schema_version": "m31.selection.v1",
        "frozen_at_utc": datetime.now(timezone.utc).isoformat(),
        "approved_by": list(reviewers),
        "selection_rationale": rationale,
        "scope_id": scope_id,
        "scope_mode": "bdd10_full" if is_bdd10_full else "coco_fallback_with_gap",
        "has_scope_gap": not is_bdd10_full,
        "supported_classes": supported,
        "unsupported_classes_gap": unsupported,
        "provenance_status": cand.get("usage_status", "exploratory"),
        "train_data_provenance": cand.get("train_data_provenance", "unspecified"),
        "final_qc_requirement": (
            "Final Pilot & QC labels MUST cover all 10 BDD10 classes; "
            "any unsupported classes must be annotated manually across all assisted conditions."
        ),
        "selected_detector": {
            "candidate_id": candidate_id,
            "family": cand.get("family"),
            "weights_path": cand_wpath,
            "model_requested": cand.get("model_requested"),
            "model_resolved": cand.get("model_resolved"),
            "weights_sha256": cand.get("weights_sha256") or cand.get("sha256"),
            "scope_id": scope_id,
            "class_names_source": cand.get("class_names_source", "model_weights_metadata"),
            "pred_aliases": pred_aliases,
            "inference_config": inf_cfg,
            "precision": cand.get("precision", "fp32"),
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
