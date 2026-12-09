"""Offline check: does autocvat's live pre_nms_count extractor reproduce S1 (P1) on S1 images?

Run ONCE by a person, with the real PAL checkpoint, before the ACE widget may score new images:

    python tools/prenms_validate.py --profile bdd10_round5 --images runs/ace_demo/images \
        --out runs/ace_live/prenms_validation_round5.json

No GT is read, nothing is fitted, CLC/policy/S1 are only read. Images of split "test" are skipped (the split
manifest of the bundle decides), so the locked Test is never used to choose the extractor variant. The image bytes
must match S1's image_sha256. Both assignment variants are evaluated against the acceptance thresholds fixed in
autocvat/services/live_prelabel.py; the report selects a variant only if it passes. The ACE runtime reads the
report and refuses to score new images when it is missing, stale or failing.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from autocvat.services import ace_review as AR  # noqa: E402
from autocvat.services import live_prelabel as LP  # noqa: E402
from m31_core.pal import scoring as PS  # noqa: E402

MATCH_IOU = 0.9   # a live final box "reproduces" an S1 box: same class, IoU >= 0.9 (CPU/GPU numeric drift)


def match(s1_boxes, live_boxes):
    """Greedy one-to-one, same class, highest IoU first."""
    iou = LP.iou_matrix([b["xyxy"] for b in s1_boxes], [b["xyxy"] for b in live_boxes])
    pairs = sorted(((iou[i, j], i, j) for i in range(len(s1_boxes)) for j in range(len(live_boxes))
                    if s1_boxes[i]["class_name"] == live_boxes[j]["class_name"] and iou[i, j] >= MATCH_IOU), reverse=True)
    used_i, used_j, out = set(), set(), []
    for v, i, j in pairs:
        if i not in used_i and j not in used_j:
            used_i.add(i); used_j.add(j); out.append((i, j, float(v)))
    return out


def p_tp_of(rt, record):
    row = PS.score_record(rt.model, record)
    return {b["box_id"]: b.get("p_tp") for b in row.get("boxes", [])}


def evaluate_variant(rt, per_image, variant, ident):
    n_s1 = n_live = n_match = n_exact = 0
    diffs, ptp_diffs, rows = [], [], []
    for item in per_image:
        rec_s1 = item["s1"]
        ext = LP.with_counts(item["passes"], rt.manifest, variant)
        live = LP.build_record(rt.manifest, rec_s1["image_id"], b"", rec_s1["image_width"], rec_s1["image_height"],
                               ext, ident, "validation")
        live["image_sha256"] = rec_s1["image_sha256"]
        pairs = match(rec_s1["boxes"], live["boxes"])
        p_s1, p_live = p_tp_of(rt, rec_s1), p_tp_of(rt, live)
        exact = 0
        for i, j, _ in pairs:
            a, b = rec_s1["boxes"][i], live["boxes"][j]
            if a["pre_nms_count"] is not None and b["pre_nms_count"] is not None:
                diffs.append(b["pre_nms_count"] - a["pre_nms_count"])
                exact += int(b["pre_nms_count"] == a["pre_nms_count"])
            pa, pb = p_s1.get(a["box_id"]), p_live.get(b["box_id"])
            if pa is not None and pb is not None:
                ptp_diffs.append(abs(pa - pb))
        n_s1 += len(rec_s1["boxes"]); n_live += len(live["boxes"]); n_match += len(pairs); n_exact += exact
        rows.append({"image_id": rec_s1["image_id"], "n_s1": len(rec_s1["boxes"]), "n_live": len(live["boxes"]),
                     "n_matched": len(pairs), "n_count_exact": exact})
    d = np.asarray(diffs, dtype=float)
    metrics = {"n_images": len(per_image), "n_s1_boxes": n_s1, "n_live_boxes": n_live, "n_matched": n_match,
               "box_recall": n_match / n_s1 if n_s1 else 0.0, "box_precision": n_match / n_live if n_live else 0.0,
               "count_exact": n_exact / n_match if n_match else 0.0,
               "count_mae": float(np.abs(d).mean()) if len(d) else None,
               "count_diff_hist": {str(int(k)): int(v) for k, v in zip(*np.unique(np.clip(d, -5, 5), return_counts=True))} if len(d) else {},
               "p_tp_abs_diff_p95": float(np.percentile(ptp_diffs, 95)) if ptp_diffs else None,
               "p_tp_abs_diff_max": float(max(ptp_diffs)) if ptp_diffs else None}
    return {"metrics": metrics, "passes": LP.passes(metrics), "images": rows}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--profile", default="bdd10_round5")
    ap.add_argument("--images", required=True, help="Folder of S1 images (file stem = image_id)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--limit", type=int, default=200)
    ap.add_argument("--device", default="cpu")
    args = ap.parse_args(argv)
    rt = AR.runtime_for(ROOT, args.profile)
    live_cfg = rt.profile.get("live_detector") or {}
    weights = Path(live_cfg.get("weights") or rt.profile.get("proposal_weights") or "")
    weights = weights if weights.is_absolute() else ROOT / weights
    if not weights.is_file():
        raise SystemExit(f"Thiếu weights {weights}: cần đúng checkpoint {rt.manifest['weights_sha256'][:12]}")
    mapping = rt.manifest["extensions"]["p1"]["detector_class_mapping"]
    detector = LP.load_detector(weights, rt.manifest["weights_sha256"], mapping)
    split_file = rt.bundle_dir / (rt.manifest.get("files") or {}).get("split_manifest", "split_manifest.jsonl")
    splits = {}
    if split_file.is_file():
        for line in split_file.open(encoding="utf-8"):
            if line.strip():
                r = json.loads(line)
                splits[r["image_id"]] = r.get("split")
    import cv2
    per_image, skipped = [], {"not_in_s1": 0, "hash_mismatch": 0, "test_split": 0, "unreadable": 0}
    for path in sorted(Path(args.images).iterdir()):
        if len(per_image) >= args.limit or path.suffix.lower() not in (".jpg", ".jpeg", ".png"):
            continue
        rec = rt.record(path.stem)
        if rec is None:
            skipped["not_in_s1"] += 1; continue
        if splits.get(path.stem) == "test":
            skipped["test_split"] += 1; continue
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != rec["image_sha256"]:
            skipped["hash_mismatch"] += 1; continue
        image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            skipped["unreadable"] += 1; continue
        per_image.append({"s1": rec, "passes": LP.run_passes(detector, image, rt.manifest, args.device)})
        print(f"\r{len(per_image)} ảnh", end="", file=sys.stderr)
    print(file=sys.stderr)
    variants = {}
    for v in LP.VARIANTS:
        ident = LP.extractor_identity(rt.manifest, v)
        variants[v] = evaluate_variant(rt, per_image, v, ident)
    passing = [v for v in LP.VARIANTS if variants[v]["passes"]]
    selected = max(passing, key=lambda v: variants[v]["metrics"]["count_exact"]) if passing else None
    import ultralytics
    import torch
    p1 = rt.manifest["extensions"]["p1"]
    report = {"schema_version": LP.VALIDATION_SCHEMA, "extractor_id": LP.EXTRACTOR_ID,
              "extractor_version": LP.EXTRACTOR_VERSION, "weights_sha256": rt.manifest["weights_sha256"],
              "inference_config": rt.manifest["inference_config"], "relaxed_nms_iou": p1.get("relaxed_nms_iou"),
              "class_mapping_id": rt.manifest["class_mapping_id"], "s1_sha256": AR.sha256_file(rt.s1_path),
              "clc_params_sha256": rt.clc_sha, "acceptance": LP.ACCEPTANCE, "match_iou": MATCH_IOU,
              "selected_variant": selected, "variants": variants, "skipped": skipped,
              "device": args.device, "environment": {"python": platform.python_version(),
                                                     "ultralytics": ultralytics.__version__, "torch": torch.__version__},
              "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "note": "Chỉ so prediction với S1 (không GT). Không dùng ảnh split test."}
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for v in LP.VARIANTS:
        m = variants[v]["metrics"]
        print(f"{v}: recall {m['box_recall']:.3f} precision {m['box_precision']:.3f} count_exact {m['count_exact']:.3f} "
              f"p_tp p95 {m['p_tp_abs_diff_p95']} -> {'ĐẠT' if variants[v]['passes'] else 'KHÔNG ĐẠT'}")
    print(f"Biến thể được chọn: {selected or 'KHÔNG CÓ (không chấm ảnh mới)'} · báo cáo: {out}")
    return 0 if selected else 2


if __name__ == "__main__":
    raise SystemExit(main())
