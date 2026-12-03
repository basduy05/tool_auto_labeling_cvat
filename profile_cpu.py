"""M31 T-07 CLI entrypoint: CPU/GPU phase profiler & real adapter/core smoke suite.

Default configuration loads the T-03 frozen selection (reports/m31_t03/selection.json),
uses GT-free T-02 inference manifest (data/development2000_inference.jsonl, MetaTrain),
profiles Inference (O01), Audit (O02 via m31_core), and Export (CVAT XML 1.1) across
cold_warmup / warm_batch / cache_only, and outputs perf_cpu.csv & smoke_log.txt.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from tools.m31_t03.detector_runner import DetectorSpec, ensure_ultralytics_config_dir

# Must set writable YOLO_CONFIG_DIR before importing ultralytics / server / adapter.
ensure_ultralytics_config_dir()

from tools.m31_t03.benchmark_t03 import load_scope_config, load_split_registry  # noqa: E402
from tools.m31_t03.export_prelabels import load_inference_manifest, load_selection_config  # noqa: E402
from tools.m31_t07.profiler import (  # noqa: E402
    ProfileConfig,
    profile_cache_pipeline,
    profile_live_pipeline,
)
from tools.m31_t07.smoke_adapter import run_edge_case_smoke_suite  # noqa: E402

FORBIDDEN_PROFILE_SPLITS = {"pilot"}


def _resolve_detector_and_scope(args: argparse.Namespace) -> tuple[DetectorSpec, List[str], Dict[str, str]]:
    scope_cfg = load_scope_config(args.scope)
    target_classes = list(scope_cfg["target_classes"])

    if args.selection and args.selection.is_file() and args.weights is None:
        spec = load_selection_config(args.selection)
    else:
        weights_val = str(args.weights) if args.weights is not None else "weights/bdd10_best.pt"
        resolved_scope = args.scope_id or "bdd10"
        spec = DetectorSpec(
            candidate_id=Path(weights_val).stem,
            family="BDD10" if resolved_scope == "bdd10" else "custom",
            weights_path=weights_val,
            expected_sha256=args.expected_sha256,
            scope_id=resolved_scope,
            scope_kind="bdd10_full" if resolved_scope == "bdd10" else "coco_mapped",
        )

    if args.weights is not None:
        spec.weights_path = str(args.weights)
    if args.expected_sha256 is not None:
        spec.expected_sha256 = args.expected_sha256
    if args.scope_id is not None:
        spec.scope_id = args.scope_id
        spec.scope_kind = "bdd10_full" if args.scope_id == "bdd10" else "coco_mapped"
    if args.imgsz is not None:
        spec.imgsz = int(args.imgsz)
    if args.conf is not None:
        spec.conf = float(args.conf)
    if args.iou is not None:
        spec.iou = float(args.iou)
    if args.device is not None:
        spec.device = str(args.device)
    if args.precision is not None:
        spec.precision = str(args.precision)

    eff_scope = spec.scope_id or "bdd10"
    aliases = dict(scope_cfg["pred_aliases_by_scope"].get(eff_scope, {}))
    if spec.pred_aliases:
        aliases.update({str(k).lower(): str(v).lower() for k, v in spec.pred_aliases.items()})
    return spec, target_classes, aliases


def _load_target_image_items(
    *,
    manifest_path: Path,
    split_registry_path: Optional[Path],
    splits: Sequence[str],
    limit: int,
    verify_sha256: bool,
) -> List[Dict[str, Any]]:
    norm_splits = [str(s).strip().lower() for s in splits]
    for s in norm_splits:
        if s in FORBIDDEN_PROFILE_SPLITS:
            raise ValueError("LEAKAGE GUARD: Split 'pilot' is forbidden in T-07 profiling.")

    split_map = load_split_registry(split_registry_path) if (split_registry_path and split_registry_path.is_file()) else {}
    all_records = load_inference_manifest(manifest_path, split_map=split_map, verify_sha256=verify_sha256)
    filtered = [r for r in all_records if r["split"] in norm_splits] if norm_splits else all_records
    if not filtered:
        raise ValueError(f"No images matched splits {norm_splits} in '{manifest_path}'.")
    if limit > 0:
        filtered = filtered[:limit]
    return filtered


def _mirror_deliverables_to_root(output_dir: Path, root_dir: Path, names: Sequence[str]) -> List[str]:
    mirrored: List[str] = []
    for fname in names:
        src = output_dir / fname
        dst = root_dir / fname
        if src.is_file() and src.resolve() != dst.resolve():
            shutil.copy2(src, dst)
            mirrored.append(str(dst))
    return mirrored


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="M31 T-07 CPU/GPU Phase Profiler & Adapter Smoke CLI")
    parser.add_argument("--selection", type=Path, default=Path("reports/m31_t03/selection.json"), help="Locked T-03 selection.json")
    parser.add_argument("--scope", type=Path, default=Path("configs/m31/scope_bdd10.json"), help="Scope configuration JSON")
    parser.add_argument("--weights", type=Path, default=None, help="Optional weights override (otherwise uses selection.json)")
    parser.add_argument("--expected-sha256", type=str, default=None, help="Optional SHA-256 override")
    parser.add_argument("--scope-id", type=str, default=None, choices=["bdd10", "coco7_bdd10_fallback"])
    parser.add_argument("--imgsz", type=int, default=None)
    parser.add_argument("--conf", type=float, default=None)
    parser.add_argument("--iou", type=float, default=None)
    parser.add_argument("--device", type=str, default=None, help="cpu or cuda:0 (default from selection.json: cpu)")
    parser.add_argument("--precision", type=str, default=None, choices=["fp32", "fp16"])

    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path("data/development2000_inference.jsonl"),
        help="GT-free inference manifest JSONL",
    )
    parser.add_argument("--split-registry", type=Path, default=Path("data/split_registry.json"))
    parser.add_argument("--splits", nargs="+", default=["metatrain"], help="Splits to profile (pilot forbidden)")
    parser.add_argument("--limit", type=int, default=100, help="Number of images to profile (default: 100)")
    parser.add_argument("--warmup", type=int, default=5, help="Warmup cold-cache image count (default: 5)")
    parser.add_argument("--batch-size", type=int, default=1, help="Detector batch size (default: 1)")
    parser.add_argument("--max-retries", type=int, default=1, help="Max retries per failed image/chunk")
    parser.add_argument("--image-timeout-sec", type=float, default=0.0, help="Per-image/chunk soft timeout (sec)")
    parser.add_argument("--no-verify-sha256", action="store_true", help="Skip input image SHA-256 checks")

    parser.add_argument("--prelabels", type=Path, default=Path("reports/m31_t03/prelabels.jsonl"), help="Cached predictions JSONL")
    parser.add_argument("--cache-only", action="store_true", help="Profile cache read + audit + export without running detector")

    parser.add_argument("--resume", dest="resume", action="store_true", default=True, help="Resume using resume_state.jsonl (default)")
    parser.add_argument("--no-resume", dest="resume", action="store_false", help="Reset state and run from scratch")
    parser.add_argument("--reset-csv", action="store_true", help="Overwrite existing perf_cpu.csv instead of upserting rows")

    parser.add_argument("--smoke-only", action="store_true", help="Only run the adapter/core smoke suite")
    parser.add_argument("--skip-smoke", action="store_true", help="Skip smoke suite (useful on follow-up cache/batch runs)")
    parser.add_argument("--test-fastapi-client", action="store_true", help="Also run TestClient HTTP checks in smoke suite")

    parser.add_argument("--output-dir", type=Path, default=Path("reports/m31_t07"), help="Artifacts directory")
    parser.add_argument("--no-mirror-root", action="store_true", help="Do not mirror perf_cpu.csv & smoke_log.txt to repo root")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    spec, target_classes, pred_aliases = _resolve_detector_and_scope(args)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    summary: Dict[str, Any] = {
        "selection_candidate": spec.candidate_id,
        "weights_path": spec.weights_path,
        "expected_sha256": spec.expected_sha256,
        "scope_id": spec.scope_id,
        "device": spec.device,
    }

    if not args.skip_smoke:
        smoke_res = run_edge_case_smoke_suite(
            work_dir=args.output_dir / "smoke_tmp",
            weights_path=Path(spec.weights_path),
            log_path=args.output_dir / "smoke_log.txt",
            expected_sha256=spec.expected_sha256,
            scope_id=spec.scope_id or "bdd10",
            pred_aliases=pred_aliases,
            test_fastapi_client=args.test_fastapi_client,
        )
        summary["smoke"] = smoke_res
        if not smoke_res["all_pass"]:
            raise RuntimeError(f"T-07 smoke suite failed: {smoke_res}")

    if args.smoke_only:
        if not args.no_mirror_root:
            summary["mirrored_root_files"] = _mirror_deliverables_to_root(
                args.output_dir, Path.cwd(), ["smoke_log.txt"]
            )
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0

    items = _load_target_image_items(
        manifest_path=args.manifest,
        split_registry_path=args.split_registry,
        splits=args.splits,
        limit=args.limit,
        verify_sha256=not args.no_verify_sha256,
    )
    cfg = ProfileConfig(
        run_tag=f"{spec.candidate_id}_{spec.device}",
        device=spec.device,
        precision=spec.precision,
        imgsz=spec.imgsz,
        batch_size=args.batch_size,
        warmup_images=args.warmup,
        resume=args.resume,
        max_retries=args.max_retries,
        image_timeout_sec=args.image_timeout_sec,
    )

    if args.cache_only:
        prof_res = profile_cache_pipeline(
            items,
            prelabels_path=args.prelabels,
            expected_weights_sha256=spec.expected_sha256,
            expected_scope_id=spec.scope_id,
            output_dir=args.output_dir,
            config=cfg,
            reset_csv=args.reset_csv,
        )
    else:
        prof_res = profile_live_pipeline(
            items,
            detector_spec=spec,
            target_classes=target_classes,
            pred_aliases=pred_aliases,
            output_dir=args.output_dir,
            config=cfg,
            reset_csv=args.reset_csv,
        )

    summary["profile"] = prof_res
    if not args.no_mirror_root:
        to_mirror = ["perf_cpu.csv"]
        if not args.skip_smoke:
            to_mirror.append("smoke_log.txt")
        summary["mirrored_root_files"] = _mirror_deliverables_to_root(args.output_dir, Path.cwd(), to_mirror)

    (args.output_dir / "t07_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
