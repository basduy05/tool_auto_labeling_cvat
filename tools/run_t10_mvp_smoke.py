"""T-10 MVP 100-image real inference + adapter/core/rules + XML round-trip smoke harness."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from detector_adapter import BDD10_VERIFIED_SHA256, run_yolo_inference, write_prediction_cache
from m31_core.estimator import estimate_and_route
from m31_core.exporter import build_cvat_xml, verify_cvat_xml_roundtrip
from m31_core.guards import reject_ground_truth
from m31_core.metadata import join_metadata, load_metadata_manifest
from m31_core.router_rules import load_rules


def main() -> int:
    manifest_rows = [
        json.loads(line)
        for line in (ROOT / "data" / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    # 50 MetaTrain + 50 Tune (zero Calib/Test/Pilot)
    metatrain_50 = [r for r in manifest_rows if r["split"] == "MetaTrain"][:50]
    tune_50 = [r for r in manifest_rows if r["split"] == "Tune"][:50]
    selected = metatrain_50 + tune_50
    assert len(selected) == 100

    meta_map = load_metadata_manifest(ROOT / "data" / "manifest.jsonl")
    rules = load_rules(ROOT / "configs" / "rules_v1.json")

    model_cache = {}
    predictions = []
    audits = []
    out_by_id = {}
    route_counts = Counter()
    total_boxes = 0
    zero_box_count = 0
    latencies = []

    t_start = time.perf_counter()
    for row in selected:
        img_path = ROOT / row["image_path"]
        pred, _ = run_yolo_inference(
            img_path,
            "weights/bdd10_best.pt",
            image_id=row["image_id"],
            conf=0.25,
            iou=0.65,
            imgsz=640,
            device="cpu",
            scope_id="bdd10",
            allow_fallback=False,
            expected_sha256=BDD10_VERIFIED_SHA256,
            model_cache=model_cache,
        )
        reject_ground_truth(pred)
        metadata, input_reasons = join_metadata(pred, meta_map)
        audit = estimate_and_route(
            pred,
            image_metadata=metadata,
            baseline="B1",
            rules=rules,
            input_reasons=input_reasons,
        )
        predictions.append(pred)
        audits.append(audit)
        out_by_id[row["image_id"]] = audit
        route_counts[audit["route"]] += 1
        total_boxes += len(pred["boxes"])
        if not pred["boxes"]:
            zero_box_count += 1
        if pred.get("latency_ms") is not None:
            latencies.append(pred["latency_ms"])
    wall_s = round(time.perf_counter() - t_start, 3)

    out_dir = ROOT / "reports" / "m31_t10"
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_path = out_dir / "mvp_100_predictions.jsonl"
    audit_path = out_dir / "mvp_100_audit.jsonl"
    xml_path = out_dir / "mvp_100_prelabels.xml"

    write_prediction_cache(predictions, cache_path)
    audit_path.write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for a in audits), encoding="utf-8")
    xml_text = build_cvat_xml(predictions, core_outputs=out_by_id, respect_routes=True)
    xml_path.write_text(xml_text, encoding="utf-8")
    filtered_preds = []
    for p in predictions:
        aud = out_by_id[p["image_id"]]
        decs = {d["box_id"]: d for d in aud["box_decisions"]}
        kept = [] if aud["route"] == "Manual" else [
            b for b in p["boxes"] if decs.get(b["box_id"], {}).get("action") != "drop_candidate"
        ]
        filtered_preds.append({**p, "boxes": kept})
    roundtrip = verify_cvat_xml_roundtrip(filtered_preds, xml_text)

    # Compare 3 Pilot condition outputs from same snapshot: Manual (0 boxes), AutoCVAT-base (all raw boxes), AutoCVAT+M31 (filtered preview)
    base_xml = build_cvat_xml(predictions, core_outputs=None, include_drop_candidates=True, respect_routes=False)
    (out_dir / "mvp_100_base_raw.xml").write_text(base_xml, encoding="utf-8")
    base_rt = verify_cvat_xml_roundtrip(predictions, base_xml)

    lat_sorted = sorted(latencies)
    summary = {
        "schema_version": "m31.t10.mvp_smoke.v1",
        "detector": {"model_resolved": "bdd10_best.pt", "weights_sha256": BDD10_VERIFIED_SHA256, "scope_id": "bdd10"},
        "splits_used": {"MetaTrain": 50, "Tune": 50, "Calib": 0, "Test": 0, "Pilot": 0},
        "n_images": len(selected),
        "total_wall_seconds": wall_s,
        "inference_latency_ms": {
            "p50": lat_sorted[len(lat_sorted) // 2] if lat_sorted else None,
            "p95": lat_sorted[int(0.95 * (len(lat_sorted) - 1))] if lat_sorted else None,
        },
        "total_raw_boxes": total_boxes,
        "zero_box_images": zero_box_count,
        "route_counts": dict(route_counts),
        "conditions_shared_snapshot": {
            "Manual": {"prelabel_boxes": 0},
            "AutoCVAT-base": {"raw_boxes_exported": total_boxes, "roundtrip": base_rt},
            "AutoCVAT+M31": {"preview_roundtrip": roundtrip},
        },
        "cvat_live_status": "pending_browser_verification",
        "artifacts": {
            "predictions": "reports/m31_t10/mvp_100_predictions.jsonl",
            "audit": "reports/m31_t10/mvp_100_audit.jsonl",
            "xml_m31": "reports/m31_t10/mvp_100_prelabels.xml",
            "xml_base": "reports/m31_t10/mvp_100_base_raw.xml",
        },
    }
    (out_dir / "mvp_smoke.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    git_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    (out_dir / "commit_mvp.txt").write_text(f"branch=feat/m31-r2\nhead={git_sha}\ndetector=weights/bdd10_best.pt\nweights_sha256={BDD10_VERIFIED_SHA256}\n", encoding="utf-8")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
