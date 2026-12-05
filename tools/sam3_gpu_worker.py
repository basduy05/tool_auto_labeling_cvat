"""Remote GPU / Google Colab SAM 3 FP16 Concept Critic Worker & Offline JSONL Exporter.

Run as an HTTP FastAPI worker on any CUDA GPU >= 8 GB VRAM (e.g. Colab T4 16GB / L4 24GB / RTX 3060 12GB+):
    python tools/sam3_gpu_worker.py --weights weights/sam3.pt --port 8001

Or run offline batch export over a manifest (e.g. data/tune200_manifest.jsonl) to generate
an m31.sam3_pred.v1 JSONL cache file that AutoCVAT local & benchmark_label_critic.py load at ~1 ms/img:
    python tools/sam3_gpu_worker.py --weights weights/sam3.pt --batch-manifest data/tune200_manifest.jsonl --out reports/sam3_tune_fp16.jsonl

Note: facebook/sam3 is a gated HuggingFace repo (Meta SAM License). Accept terms at
https://huggingface.co/facebook/sam3 and authenticate via HF_TOKEN or place sam3.pt locally.
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

import cv2
import numpy as np
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from m31_core.sam3_critic import (
    DEFAULT_SAM3_IMGSZ,
    Sam3HardwareError,
    assess_sam3_hardware_capability,
    run_sam3_local_concept_critic,
    save_sam3_offline_jsonl,
)


def create_sam3_worker_app(
    *,
    weights_path: str = "weights/sam3.pt",
    allow_cpu_fp32: bool = False,
    runner_override: Optional[Callable[..., Any]] = None,
) -> FastAPI:
    """Create FastAPI app exposing /health and /sam3/predict_concepts for AutoCVAT local server."""
    app = FastAPI(title="AutoCVAT SAM 3 FP16 Concept Critic Worker", version="1.0.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health")
    def health():
        hw = assess_sam3_hardware_capability(root=ROOT)
        return {
            "status": "ok",
            "service": "sam3_fp16_worker",
            "weights_path": weights_path,
            "weights_exists": Path(weights_path).is_file(),
            "fp16_active": bool(hw["can_run_local_fp16"]),
            "needs_colab": not bool(hw["can_run_local_fp16"]),
            "hardware": hw,
        }

    @app.post("/sam3/predict_concepts")
    async def predict_concepts(request: Request):
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(status_code=400, detail="Expected JSON payload with 'image_base64'.")

        raw_b64 = str(body.get("image_base64") or "")
        if "," in raw_b64 and raw_b64.strip().lower().startswith("data:"):
            raw_b64 = raw_b64.split(",", 1)[1]
        if not raw_b64:
            raise HTTPException(status_code=400, detail="Missing 'image_base64'.")
        try:
            img_bytes = base64.b64decode(raw_b64, validate=True)
            img_bgr = cv2.imdecode(np.frombuffer(img_bytes, np.uint8), cv2.IMREAD_COLOR)
            if img_bgr is None:
                raise ValueError("Decoded image is empty.")
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Invalid image_base64: {e}")

        text_prompts = body.get("text_prompts") or []
        if isinstance(text_prompts, str):
            text_prompts = [x.strip() for x in text_prompts.split(",") if x.strip()]
        existing_boxes = body.get("existing_boxes") or []
        exemplar_boxes = body.get("exemplar_boxes") or []
        conf = float(body.get("conf", 0.25))
        imgsz = int(body.get("imgsz", DEFAULT_SAM3_IMGSZ))

        runner = runner_override or run_sam3_local_concept_critic
        try:
            critic_run, sam_bounds, meta = runner(
                img_bgr,
                text_prompts=text_prompts,
                existing_boxes=existing_boxes,
                exemplar_boxes=exemplar_boxes,
                weights_path=weights_path,
                conf=conf,
                imgsz=imgsz,
                allow_cpu_fp32=allow_cpu_fp32,
            )
        except Sam3HardwareError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except FileNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e))
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"SAM 3 worker inference failed: {e}")

        return {
            "status": "success",
            "image_id": body.get("image_id"),
            "critic_run": critic_run,
            "sam_boundaries": sam_bounds,
            "meta": meta,
        }

    return app


def run_batch_export(
    *,
    manifest_path: Path,
    out_path: Path,
    weights_path: str,
    prompts: Sequence[str],
    conf: float = 0.25,
    imgsz: int = DEFAULT_SAM3_IMGSZ,
    max_images: Optional[int] = None,
    allow_cpu_fp32: bool = False,
) -> Dict[str, Any]:
    """Run SAM 3 FP16 offline over a JSONL manifest and export m31.sam3_pred.v1 JSONL cache."""
    rows = [json.loads(line) for line in manifest_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if max_images is not None:
        rows = rows[:max_images]

    records: List[Dict[str, Any]] = []
    for row in rows:
        img_p = ROOT / row["image_path"] if not Path(row["image_path"]).is_absolute() else Path(row["image_path"])
        img_bgr = cv2.imread(str(img_p))
        if img_bgr is None:
            continue
        critic_run, _, meta = run_sam3_local_concept_critic(
            img_bgr,
            text_prompts=prompts,
            weights_path=weights_path,
            conf=conf,
            imgsz=imgsz,
            allow_cpu_fp32=allow_cpu_fp32,
        )
        records.append(
            {
                "image_id": str(row.get("image_id") or img_p.stem),
                "precision": meta.get("precision", "fp16"),
                "model_resolved": critic_run.get("model_resolved", "sam3_fp16"),
                "weights_sha256": critic_run.get("weights_sha256", "sam3_fp16"),
                "text_prompts": meta.get("text_prompts", list(prompts)),
                "boxes": critic_run.get("boxes", []),
            }
        )
    save_sam3_offline_jsonl(out_path, records)
    return {"status": "ok", "n_exported": len(records), "out_path": str(out_path)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weights", type=str, default="weights/sam3.pt")
    parser.add_argument("--host", type=str, default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--allow-cpu-fp32", action="store_true", help="Opt-in slow FP32 CPU mode (never FP16 on CPU)")
    parser.add_argument("--batch-manifest", type=str, default=None, help="Run offline batch JSONL export instead of HTTP server")
    parser.add_argument("--out", type=str, default="reports/sam3_offline_fp16.jsonl")
    parser.add_argument("--prompts", type=str, default="pedestrian,rider,car,truck,bus,train,motorcycle,bicycle,traffic light,traffic sign")
    parser.add_argument("--conf", type=float, default=0.25)
    parser.add_argument("--imgsz", type=int, default=DEFAULT_SAM3_IMGSZ)
    parser.add_argument("--max-images", type=int, default=None)
    args = parser.parse_args()

    if args.batch_manifest:
        prompt_list = [x.strip() for x in args.prompts.split(",") if x.strip()]
        res = run_batch_export(
            manifest_path=Path(args.batch_manifest),
            out_path=Path(args.out),
            weights_path=args.weights,
            prompts=prompt_list,
            conf=args.conf,
            imgsz=args.imgsz,
            max_images=args.max_images,
            allow_cpu_fp32=args.allow_cpu_fp32,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0

    import uvicorn

    app = create_sam3_worker_app(weights_path=args.weights, allow_cpu_fp32=args.allow_cpu_fp32)
    uvicorn.run(app, host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
