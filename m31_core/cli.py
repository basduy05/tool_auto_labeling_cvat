"""Shared M31 Batch Audit & Offline Evaluation CLI.

Uses detector_adapter + m31_core independently of server.py.
Supports:
  - audit-cache: read prediction cache JSONL/JSON -> emit M31 audit JSONL (+ optional XML/COCO)
  - infer-and-audit: run fail-closed YOLO inference -> cache + M31 audit (+ optional XML/COCO)
  - eval-offline: evaluate predictions/GT offline with strict same-class matching + COCOeval
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List

from detector_adapter import (
    read_prediction_cache,
    run_yolo_inference,
    write_prediction_cache,
)
from m31_core.estimator import estimate_and_route
from m31_core.evaluator import evaluate_detections
from m31_core.exporter import build_cvat_xml, export_with_existing_coco_converter
from m31_core.guards import reject_ground_truth
from m31_core.metadata import DEVELOPMENT_SPLITS, load_metadata_manifest, join_metadata
from m31_core.router_rules import load_rules


def _collect_image_items(images_arg: str) -> List[Dict[str, str]]:
    p = Path(images_arg)
    if p.is_dir():
        items = []
        for ext in ("*.jpg", "*.jpeg", "*.png", "*.bmp", "*.webp"):
            for img in sorted(p.glob(ext)):
                items.append({"image_id": img.stem, "image_path": str(img)})
        return items
    if p.is_file() and p.suffix.lower() == ".jsonl":
        items = []
        for line in p.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            items.append({"image_id": str(row.get("image_id") or Path(row["image_path"]).stem), "image_path": str(row["image_path"])})
        return items
    if p.is_file():
        return [{"image_id": p.stem, "image_path": str(p)}]
    raise FileNotFoundError(f"Input path not found: {images_arg}")


def _write_jsonl(rows: List[Dict[str, Any]], out_path: str | Path) -> None:
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def cmd_audit_cache(args: argparse.Namespace) -> int:
    preds = read_prediction_cache(args.predictions)
    rules = load_rules(args.rules)
    estimator = None
    if getattr(args, 'estimator', None):
        from m31_core.ml_estimator import load_estimator
        estimator = load_estimator(args.estimator, rules)
    metadata_rows = load_metadata_manifest(args.manifest) if args.manifest else {}
    requested_splits = set(args.splits)
    if (requested_splits - set(DEVELOPMENT_SPLITS)) and not (args.baseline == 'r2' and getattr(args, 'allow_frozen_eval', False)):
        raise ValueError('T-09 development only accepts MetaTrain/Tune; use the later frozen evaluation workflow for holdouts.')
    outputs: List[Dict[str, Any]] = []
    out_by_id: Dict[str, Dict[str, Any]] = {}
    selected_preds = []
    skipped_split = 0
    seen = set()
    for index, pred in enumerate(preds):
        reject_ground_truth(pred)
        image_id = pred.get('image_id') if isinstance(pred, dict) else None
        if not isinstance(image_id, str): image_id = None
        if image_id is not None and image_id in seen:
            raise ValueError('Duplicate image_id in prediction cache')
        if image_id is not None: seen.add(image_id)
        if args.manifest and image_id in metadata_rows and metadata_rows[image_id]['split'] not in requested_splits:
            skipped_split += 1
            continue
        metadata, reasons = join_metadata(pred, metadata_rows) if args.manifest else (None, [])
        eff_baseline = None if estimator else (args.baseline or 'B1')
        res = estimate_and_route(pred, image_metadata=metadata, baseline=eff_baseline,
                                 rules=rules, input_reasons=reasons, image_bgr=None, estimator=estimator)
        if image_id is None: res['image_id'] = 'invalid-input-'+str(index+1)
        outputs.append(res)
        out_by_id[res["image_id"]] = res
        selected_preds.append(pred)

    _write_jsonl(outputs, args.out)
    if args.export_xml:
        xml_text = build_cvat_xml(selected_preds, core_outputs=out_by_id, respect_routes=True)
        xml_p = Path(args.export_xml)
        xml_p.parent.mkdir(parents=True, exist_ok=True)
        xml_p.write_text(xml_text, encoding="utf-8")
    if args.export_coco:
        export_with_existing_coco_converter(selected_preds, out_path=args.export_coco)
    print(json.dumps({"status": "ok", "audited": len(outputs), "skipped_split": skipped_split,
                      "baseline": "selected_estimator" if estimator else (args.baseline or "B1"), "policy_id": rules['policy_id'], "out": args.out}, ensure_ascii=False))
    return 0


def cmd_infer_and_audit(args: argparse.Namespace) -> int:
    items = _collect_image_items(args.images)
    rules = load_rules(args.rules)
    estimator = None
    if getattr(args, 'estimator', None):
        from m31_core.ml_estimator import load_estimator
        estimator = load_estimator(args.estimator, rules)
    metadata_rows = load_metadata_manifest(args.manifest) if args.manifest else {}
    if args.manifest:
        if any(item['image_id'] not in metadata_rows for item in items):
            raise ValueError('Input image missing from metadata manifest')
        items = [item for item in items if metadata_rows[item['image_id']]['split'] in DEVELOPMENT_SPLITS]
    if args.limit and args.limit > 0:
        items = items[: args.limit]
    model_cache: Dict[str, Any] = {}
    preds: List[Dict[str, Any]] = []
    outputs: List[Dict[str, Any]] = []
    out_by_id: Dict[str, Dict[str, Any]] = {}

    for item in items:
        pred, _identity = run_yolo_inference(
            item["image_path"],
            args.model,
            image_id=item["image_id"],
            conf=args.conf,
            iou=args.iou,
            imgsz=args.imgsz,
            device=args.device,
            scope_id=args.scope,
            allow_fallback=False,
            model_cache=model_cache,
        )
        preds.append(pred)
        metadata, reasons = join_metadata(pred, metadata_rows) if args.manifest else (None, [])
        eff_baseline = None if estimator else (args.baseline or 'B1')
        img_bgr = None
        if eff_baseline and str(eff_baseline).lower() in ("r2", "ml"):
            import cv2

            img_bgr = cv2.imread(item["image_path"])
        res = estimate_and_route(pred, image_metadata=metadata, baseline=eff_baseline,
                                 rules=rules, input_reasons=reasons, image_bgr=img_bgr, estimator=estimator)
        outputs.append(res)
        out_by_id[res["image_id"]] = res

    if args.cache:
        write_prediction_cache(preds, args.cache)
    _write_jsonl(outputs, args.out)
    if args.export_xml:
        xml_text = build_cvat_xml(preds, core_outputs=out_by_id, respect_routes=True)
        xml_p = Path(args.export_xml)
        xml_p.parent.mkdir(parents=True, exist_ok=True)
        xml_p.write_text(xml_text, encoding="utf-8")
    if args.export_coco:
        export_with_existing_coco_converter(preds, out_path=args.export_coco)
    print(json.dumps({"status": "ok", "images": len(preds), "model": args.model, "out": args.out}, ensure_ascii=False))
    return 0


def cmd_eval_offline(args: argparse.Namespace) -> int:
    preds = {p["image_id"]: p for p in read_prediction_cache(args.predictions)}
    records: List[Dict[str, Any]] = []
    skipped_unpredicted = 0
    for line in Path(args.gt_manifest).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        img_id = str(row["image_id"])
        if img_id not in preds:
            skipped_unpredicted += 1
            continue
        gt_path = Path(row["gt_json_path"])
        if not gt_path.is_file():
            continue
        gt_data = json.loads(gt_path.read_text(encoding="utf-8"))
        gts = []
        for frame in gt_data.get("frames", []):
            for obj in frame.get("objects", []):
                box2d = obj.get("box2d")
                if box2d:
                    gts.append(
                        {
                            "label": obj.get("category", "object"),
                            "box": [box2d["x1"], box2d["y1"], box2d["x2"], box2d["y2"]],
                        }
                    )
        pred_rec = preds[img_id]
        pred_boxes = [
            {"label": b["class_canonical"], "box": b["xyxy"], "score": b["confidence"]}
            for b in pred_rec.get("boxes", [])
        ]
        records.append(
            {
                "image_id": img_id,
                "width": pred_rec.get("image_width", 1280),
                "height": pred_rec.get("image_height", 720),
                "gts": gts,
                "preds": pred_boxes,
                "latency_ms": pred_rec.get("latency_ms") or 0.0,
            }
        )

    eval_out = evaluate_detections(records, iou_thresh=args.iou_thresh)
    eval_out["metrics"]["skipped_unpredicted_in_manifest"] = skipped_unpredicted
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(eval_out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(eval_out["metrics"], indent=2, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="M31 Core Shared Audit & Offline Evaluation CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_cache = sub.add_parser("audit-cache", help="Audit normalized prediction cache JSONL/JSON")
    p_cache.add_argument("--predictions", required=True, help="Path to normalized prediction cache (.jsonl/.json)")
    p_cache.add_argument("--out", required=True, help="Output M31 audit JSONL path")
    cache_mode = p_cache.add_mutually_exclusive_group()
    cache_mode.add_argument('--baseline', choices=['B0', 'B1', 'r2'], default=None)
    cache_mode.add_argument('--estimator', help='Opt-in trusted local T-13 artifact with pinned schema/hash; replaces default B1')
    p_cache.add_argument('--rules', default=None, help='Versioned rules JSON; defaults to configs/rules_v1.json')
    p_cache.add_argument('--manifest', default=None, help='T-02 manifest: whitelist metadata, join by ID/hash; no GT loading')
    p_cache.add_argument('--splits', nargs='+', default=list(DEVELOPMENT_SPLITS), choices=['MetaTrain', 'Tune', 'Calib', 'Test'])
    p_cache.add_argument('--allow-frozen-eval', action='store_true', help='Only valid with --baseline r2 for frozen Calib/Test audit')
    p_cache.add_argument("--export-xml", default=None, help="Optional CVAT XML 1.1 output path")
    p_cache.add_argument("--export-coco", default=None, help="Optional COCO JSON output path")
    p_cache.set_defaults(func=cmd_audit_cache)

    p_inf = sub.add_parser("infer-and-audit", help="Run fail-closed YOLO inference and M31 audit")
    p_inf.add_argument("--images", required=True, help="Image file, directory, or manifest .jsonl")
    p_inf.add_argument("--model", required=True, help="Weights filename or path (fail-closed if missing)")
    inference_mode = p_inf.add_mutually_exclusive_group()
    inference_mode.add_argument('--baseline', choices=['B0', 'B1', 'r2'], default=None)
    inference_mode.add_argument('--estimator', help='Opt-in trusted local T-13 artifact with pinned schema/hash')
    p_inf.add_argument('--rules', default=None)
    p_inf.add_argument('--manifest', default=None, help='T-02 metadata manifest; no GT loading')
    p_inf.add_argument("--out", required=True, help="Output M31 audit JSONL path")
    p_inf.add_argument("--cache", default=None, help="Optional prediction cache .jsonl output path")
    p_inf.add_argument("--scope", default="coco7_bdd10_fallback", choices=["bdd10", "coco7_bdd10_fallback"])
    p_inf.add_argument("--conf", type=float, default=0.25)
    p_inf.add_argument("--iou", type=float, default=0.65)
    p_inf.add_argument("--imgsz", type=int, default=640)
    p_inf.add_argument("--device", default="cpu")
    p_inf.add_argument("--limit", type=int, default=0)
    p_inf.add_argument("--export-xml", default=None)
    p_inf.add_argument("--export-coco", default=None)
    p_inf.set_defaults(func=cmd_infer_and_audit)

    p_eval = sub.add_parser("eval-offline", help="Evaluate prediction cache against BDD100K GT manifest")
    p_eval.add_argument("--gt-manifest", required=True, help="Manifest JSONL containing gt_json_path")
    p_eval.add_argument("--predictions", required=True, help="Normalized prediction cache .jsonl")
    p_eval.add_argument("--iou-thresh", type=float, default=0.50)
    p_eval.add_argument("--out", default=None, help="Optional JSON evaluation report path")
    p_eval.set_defaults(func=cmd_eval_offline)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
