"""Application composition and shared state for the PAL/BBox runtime."""
import os
import sys
import glob
import logging
import subprocess
import time
import inspect
import json
import base64
import argparse
from collections import Counter
import hashlib
import re
import unicodedata
import uuid
from typing import Optional, List, Dict, Any, Tuple, Sequence
from pathlib import Path
import cv2
import numpy as np
import torch
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Request, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse, HTMLResponse, Response
from starlette.concurrency import run_in_threadpool
import uvicorn
from ultralytics import YOLO
from nodes.DataContractEngine import DataContractEngine, PRESET_CONTRACTS, HAS_PANDERA
from detector_adapter import (
    DEFAULT_MODEL_CATALOG,
    ModelIdentityMismatchError,
    ModelWeightsNotFoundError,
    adapt_autocvat_predict_response,
    compute_file_sha256,
    extract_model_class_names,
    get_installed_model_names,
    inspect_model_catalog,
    resolve_weights,
    canonicalize_class_name,
)
from m31_core import (
    GroundTruthForbiddenError,
    build_cvat_xml,
    estimate_and_route,
    evaluate_detections,
    validate_inference_request,
)
from m31_core.guards import reject_ground_truth
from autocvat.config import *
from autocvat.profiles import features, route_feature, validate_profile
from autocvat.services.inference_requests import parse_prediction_request
from autocvat.services import detector_registry
from autocvat.services.service_health import RequestMetrics

# `import server` historically exposes the root entrypoint path. Preserve that
# attribute (including test overrides); code objects retain their real filenames.
__file__ = ENTRYPOINT_PATH

PROFILE_NAME = validate_profile(os.environ.get("AUTOCVAT_PROFILE", "pal"))
if PROFILE_NAME == "compat":
    PROFILE_NAME = "pal"


def feature_enabled(name):
    return features(PROFILE_NAME).get(name, False)


def require_feature(name):
    if not feature_enabled(name):
        raise HTTPException(status_code=410, detail={"code": "FEATURE_REMOVED", "feature": name, "profile": "pal"})


def require_model_feature(model_name, task="detect"):
    name = Path(str(model_name).replace("\\", "/")).name.lower()
    if task in ("road",) or name == "road-scene":
        require_feature("road")
    if task in ("segment", "mask", "polygon") or _model_name_feature(name) == "segmentation":
        require_feature("segmentation")
    if task in ("pose", "skeleton") or _model_name_feature(name) == "pose":
        require_feature("pose")
    if task in ("face", "landmark", "facelandmark") or _model_name_feature(name) == "face":
        require_feature("face")
    if task not in ("detect", "detection"):
        raise HTTPException(status_code=422, detail="Only BBox detection is supported.")


def is_bbox_model_name(name):
    return _model_name_feature(name) is None


def _model_name_feature(name):
    name = Path(str(name).replace("\\", "/")).name.lower()
    if re.match(r"^(?:mobile[_-]?sam|fast[_-]?sam|sam(?:\d|[_.-]|$))", name) or re.search(r"(?:^|[-_])seg(?:[._-]|$)", name):
        return "segmentation"
    if re.search(r"(?:^|[-_])pose(?:[._-]|$)", name):
        return "pose"
    if re.search(r"(?:^|[-_])face(?:[._-]|$)", name):
        return "face"
    return None


logger = logging.getLogger(__name__)


def check_route_feature(request: Request):
    feature = route_feature(request.url.path)
    if feature:
        require_feature(feature)


app = FastAPI(
    title="AutoCVAT Assistant API Server",
    description="BBox pre-labeling, quality/effort audit, PAL data contracts and dataset evaluation",
    version=get_current_version(),
    dependencies=[Depends(check_route_feature)],
)
# Starlette 1.x refuses a CVAT page's preflight to this local server unless private network access is allowed.
# Older versions lack the option, and the add_pna_header middleware answers it instead.
_PRIVATE_NETWORK = (
    {"allow_private_network": True}
    if "allow_private_network" in inspect.signature(CORSMiddleware.__init__).parameters
    else {}
)
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r".*",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    **_PRIVATE_NETWORK,
)
app.add_middleware(RequestMetrics)


@app.exception_handler(404)
async def removed_feature_or_not_found(request: Request, error):
    feature = route_feature(request.url.path)
    if feature:
        return JSONResponse(status_code=410, content={"detail": {
            "code": "FEATURE_REMOVED", "feature": feature, "profile": "pal"}})
    namespace = request.url.path.split("/", 2)[1]
    accepts_html = any(
        media.partition(";")[0].strip().lower() == "text/html"
        for media in request.headers.get("accept", "").split(",")
    )
    if request.method in ("GET", "HEAD") and accepts_html and namespace not in {"api", "static", "m31"}:
        from autocvat.services.landing_core import render
        return HTMLResponse(render("not-found.html"), status_code=404, headers={"Cache-Control": "no-store"})
    return JSONResponse(status_code=404, content={"detail": getattr(error, "detail", "Not Found")})


@app.exception_handler(FileNotFoundError)
async def missing_runtime_artifact(request: Request, error):
    message = str(error)
    if isinstance(error, ModelWeightsNotFoundError):
        return JSONResponse(status_code=404, content={"detail": {
            "error_code": "MODEL_WEIGHTS_NOT_FOUND", "message": message}})
    if message.startswith(("Missing frozen artifact ", "Missing R2 release manifest:")):
        return JSONResponse(status_code=503, content={"detail": {
            "error_code": "ARTIFACT_UNAVAILABLE", "message": message}})
    logger.error("File lookup failed", exc_info=(type(error), error, error.__traceback__))
    return JSONResponse(status_code=500, content={"detail": "Internal Server Error"})


MODEL_CACHE: Dict[str, YOLO] = {}
DEFAULT_MODEL_NAME = "bdd10_best.pt"
MODEL_IDENTITY_CACHE: Dict[str, Dict[str, Any]] = {}
_NO_CONSOLE_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_BACKGROUND_SERVER_FLAGS = _NO_CONSOLE_WINDOW | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
_M31_HUB_ROOT = ROOT / "scratch" / "m31_hub_runs"
_M31_HUB_BATCHES: Dict[str, Dict[str, Any]] = {}
_SAFETY_CRITICAL_LABELS = {
    "pedestrian", "rider", "person", "bicycle", "motorcycle", "traffic light", "traffic sign",
}
# Bind in original group appearance order. Route handlers retain their original signatures.
_context = sys.modules[__name__]
from autocvat.services.labels import bind as _bind_0
globals().update(_bind_0(_context))
from autocvat.api.routes.system import bind as _bind_2
globals().update(_bind_2(_context))
from autocvat.services.model_service import bind as _bind_3
globals().update(_bind_3(_context))
from autocvat.services.image_processing import bind as _bind_4
globals().update(_bind_4(_context))
from autocvat.api.routes.inference import bind as _bind_6
globals().update(_bind_6(_context))
from autocvat.api.routes.assets import bind as _bind_7
globals().update(_bind_7(_context))
from autocvat.services.inference_service import bind as _bind_8
globals().update(_bind_8(_context))
from autocvat.services.quality_audit import bind as _bind_10
globals().update(_bind_10(_context))
from autocvat.api.routes.qa import bind as _bind_11
globals().update(_bind_11(_context))
from autocvat.services.audit_service import bind as _bind_12
globals().update(_bind_12(_context))
from autocvat.api.routes.audit import bind as _bind_13
globals().update(_bind_13(_context))
from autocvat.services.batch_service import bind as _bind_14
globals().update(_bind_14(_context))
from autocvat.services.frame_reports import bind as _bind_16
globals().update(_bind_16(_context))
from autocvat.api.routes.datasets import bind as _bind_17
globals().update(_bind_17(_context))
from autocvat.api.routes.mining import bind as _bind_21
globals().update(_bind_21(_context))
from autocvat.api.routes.pal import bind as _bind_pal
globals().update(_bind_pal(_context))
from autocvat.api.routes.ace_review import bind as _bind_ace_review
globals().update(_bind_ace_review(_context))
from autocvat.api.routes.ace_app import bind as _bind_ace_app
globals().update(_bind_ace_app(_context))
from autocvat.api.routes.landing import bind as _bind_landing
globals().update(_bind_landing(_context))
from autocvat.services.lifecycle import bind as _bind_22
globals().update(_bind_22(_context))


def main():
    global PROFILE_NAME
    parser = argparse.ArgumentParser(description=f"{app.title} v{app.version} — PAL/BBox")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--profile", choices=("pal", "compat"), default=PROFILE_NAME,
                        help="compat is a deprecated alias; removed features are not restored")
    parser.add_argument("-d", "--daemon", action="store_true")
    parser.add_argument("--reload", action="store_true")
    parser.add_argument("--restart", action="store_true")
    # Accepted only so existing BAT/VBS commands do not break.
    parser.add_argument("--sam3-port", type=int, default=8001, help=argparse.SUPPRESS)
    parser.add_argument("--no-sam3-worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    PROFILE_NAME = "pal"
    os.environ["AUTOCVAT_PROFILE"] = "pal"
    if not check_or_free_port(args.host, args.port, force_restart=args.restart):
        return
    if args.daemon:
        _start_background_server(args)
        return
    print(f"AutoCVAT PAL/BBox v{app.version}: http://{args.host}:{args.port}/health")
    uvicorn.run("server:app", host=args.host, port=args.port, reload=args.reload)
