"""M31 T-07 CLI entrypoint: CPU profiler (cold/warm, inference/audit/export) & adapter smoke tests."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from tools.m31_t07.profiler import ProfileConfig, profile_pipeline_phases
from tools.m31_t07.smoke_adapter import run_edge_case_smoke_suite, strict_load_weights


def _load_image_list_from_manifest(manifest_path: Path, limit: int = 100) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    with open(manifest_path, "r", encoding="utf-8") as fh:
        for line in fh:
            text = line.strip()
            if not text:
                continue
            row = json.loads(text)
            items.append({
                "image_id": str(row["image_id"]),
                "image_path": str(row.get("image_path") or row.get("file_path") or row.get("path")),
            })
            if limit > 0 and len(items) >= limit:
                break
    return items


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(description="M31 T-07 CPU Profiler & Adapter Smoke CLI")
    parser.add_argument("--weights", type=Path, required=True, help="Frozen/selected weights path")
    parser.add_argument("--expected-sha256", type=str, default=None, help="Optional expected SHA-256")
    parser.add_argument("--manifest", type=Path, default=None, help="Manifest JSONL (>=100 images)")
    parser.add_argument("--output-dir", type=Path, default=Path("reports/m31_t07"), help="Output directory")
    parser.add_argument("--limit", type=int, default=100, help="Number of images to profile (default: 100)")
    parser.add_argument("--warmup", type=int, default=5, help="Warmup cold-cache image count")
    parser.add_argument("--batch-size", type=int, default=1, help="Batch size label for metadata")
    parser.add_argument("--imgsz", type=int, default=640, help="Detector imgsz")
    parser.add_argument("--conf", type=float, default=0.25, help="Detector confidence threshold")
    parser.add_argument("--no-resume", action="store_true", help="Disable resume state")
    parser.add_argument("--smoke-only", action="store_true", help="Only run the 5 edge-case smoke tests")
    args = parser.parse_args(argv)

    identity = strict_load_weights(args.weights, expected_sha256=args.expected_sha256)
    smoke_res = run_edge_case_smoke_suite(
        work_dir=args.output_dir / "smoke_tmp",
        weights_path=args.weights,
        log_path=args.output_dir / "smoke_log.txt",
    )

    if args.smoke_only:
        print(json.dumps({"identity": identity, "smoke": smoke_res}, indent=2, ensure_ascii=False))
        return

    if args.manifest is None:
        raise ValueError("--manifest is required unless --smoke-only is specified.")

    os.environ.setdefault("YOLO_CONFIG_DIR", str((Path.cwd() / "scratch" / "yolo_cfg").resolve()))
    from ultralytics import YOLO

    model = YOLO(identity["model_resolved"], task="detect")

    def _yolo_infer(img: Any, _item: Dict[str, Any]) -> List[Dict[str, Any]]:
        res = model.predict(source=img, imgsz=args.imgsz, conf=args.conf, device="cpu", verbose=False)[0]
        boxes = getattr(res, "boxes", None)
        if boxes is None or len(boxes) == 0:
            return []
        out = []
        for xyxy, c, cls_id in zip(boxes.xyxy.cpu().tolist(), boxes.conf.cpu().tolist(), boxes.cls.cpu().int().tolist()):
            out.append({
                "label": str(model.names.get(int(cls_id), f"class_{cls_id}")),
                "bbox_xyxy": xyxy,
                "confidence": float(c),
            })
        return out

    items = _load_image_list_from_manifest(args.manifest, limit=args.limit)
    prof_res = profile_pipeline_phases(
        image_items=items,
        infer_fn=_yolo_infer,
        output_dir=args.output_dir,
        config=ProfileConfig(
            run_tag=Path(identity["model_resolved"]).name,
            device="cpu",
            batch_size=args.batch_size,
            warmup_images=args.warmup,
            resume=not args.no_resume,
        ),
    )
    print(json.dumps({"identity": identity, "smoke": smoke_res, "profile": prof_res}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
