"""PAL v2.23 endpoints (P3): /m31/pal/select (batch selection) and /m31/pal/score (one image).

Both reuse the offline code paths so the API and tools/pal_select.py cannot drift:
  /m31/pal/select -> tools/pal_select.run()  (same S2, selection.json, clc_params.json)
  /m31/pal/score  -> CLCModel.from_params(clc_params.json) + score_lius / aggregate_image

Filesystem paths in requests must resolve inside an allowed root: the repo root, or the
os.pathsep-separated list in AUTOCVAT_PAL_ROOTS. /score never accepts ground truth.
"""
import argparse  # no `from __future__ import annotations`: FastAPI must see the real Request type
import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from m31_core.guards import GroundTruthForbiddenError, reject_ground_truth
from m31_core.pal import lius as L
from m31_core.pal import scoring as PS

RUNS_SUBDIR = Path("scratch") / "pal_runs"
SELECT_DEFAULTS = {"budget": 250, "alpha": 0.9, "beta": 0.04, "gamma": 0.02, "candidate_factor": 2}
_MODEL_CACHE: Dict[Tuple[str, int, int], L.CLCModel] = {}
_SELECT_LOCK = threading.Lock()


class PalRequestError(ValueError):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def allowed_roots(repo_root: Path) -> List[Path]:
    extra = [p for p in os.environ.get("AUTOCVAT_PAL_ROOTS", "").split(os.pathsep) if p.strip()]
    return [Path(repo_root).resolve()] + [Path(p).resolve() for p in extra]


def resolve_path(value: Any, field: str, roots: List[Path], *, must_exist: bool = True) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise PalRequestError(422, "PAL_BAD_PATH", f"'{field}' must be a non-empty path string")
    path = Path(value).expanduser().resolve()
    if not any(path == r or path.is_relative_to(r) for r in roots):
        raise PalRequestError(403, "PAL_PATH_NOT_ALLOWED",
                              f"'{field}' is outside the allowed roots (set AUTOCVAT_PAL_ROOTS)")
    if must_exist and not path.exists():
        raise PalRequestError(404, "PAL_PATH_NOT_FOUND", f"'{field}' does not exist: {path}")
    return path


def _number(body: Dict[str, Any], key: str, kind, lo=None, hi=None):
    raw = body.get(key, SELECT_DEFAULTS.get(key))
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or (kind is int and float(raw) != int(raw)):
        raise PalRequestError(422, "PAL_BAD_PARAM", f"'{key}' must be a {kind.__name__}")
    val = kind(raw)
    if (lo is not None and val < lo) or (hi is not None and val > hi):
        raise PalRequestError(422, "PAL_BAD_PARAM", f"'{key}' out of range [{lo}, {hi}]")
    return val


def _flag(body: Dict[str, Any], key: str) -> bool:
    raw = body.get(key, False)
    if not isinstance(raw, bool):
        raise PalRequestError(422, "PAL_BAD_PARAM", f"'{key}' must be true/false")
    return raw


def build_select_args(body: Dict[str, Any], repo_root: Path) -> argparse.Namespace:
    if not isinstance(body, dict):
        raise PalRequestError(422, "PAL_BAD_BODY", "JSON object expected")
    roots = allowed_roots(repo_root)
    bundle = resolve_path(body.get("bundle"), "bundle", roots)
    if not (bundle / "contract_manifest.json").is_file():
        raise PalRequestError(422, "PAL_NOT_A_BUNDLE", "bundle has no contract_manifest.json")
    manifest = json.loads((bundle / "contract_manifest.json").read_text(encoding="utf-8"))
    data_root = resolve_path(body["data_root"], "data_root", roots) if body.get("data_root") else None
    original_s3 = (resolve_path(body["original_split_manifest"], "original_split_manifest", roots)
                   if body.get("original_split_manifest") else None)
    round_id = body.get("round_id")
    if round_id is not None and (isinstance(round_id, bool) or not isinstance(round_id, int)):
        raise PalRequestError(422, "PAL_BAD_PARAM", "'round_id' must be an integer")
    seed = body.get("seed")
    if seed is not None and (isinstance(seed, bool) or not isinstance(seed, int)):
        raise PalRequestError(422, "PAL_BAD_PARAM", "'seed' must be an integer")

    if body.get("out"):
        out = resolve_path(body["out"], "out", roots, must_exist=False)
    else:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        safe_run = "".join(c if c.isalnum() or c in "-_" else "_" for c in str(manifest.get("run_id", "run")))
        out = Path(repo_root).resolve() / RUNS_SUBDIR / f"{safe_run}_r{manifest.get('round_id')}_{stamp}"
    if out == bundle or out.is_relative_to(bundle):
        raise PalRequestError(422, "PAL_OUT_IN_BUNDLE", "'out' must not be inside the bundle")
    if out.exists() and any(out.iterdir()):
        raise PalRequestError(409, "PAL_OUT_NOT_EMPTY", f"'out' already has files: {out}")

    return argparse.Namespace(
        bundle=str(bundle), out=str(out), data_root=str(data_root) if data_root else None,
        round_id=round_id, seed=seed,
        budget=_number(body, "budget", int, 1, 100000),
        alpha=_number(body, "alpha", float, 0.0, 10.0),
        beta=_number(body, "beta", float, 0.0, 10.0),
        gamma=_number(body, "gamma", float, 0.0, 10.0),
        candidate_factor=_number(body, "candidate_factor", int, 1, 20),
        conf_only=_flag(body, "conf_only"), no_embeddings=_flag(body, "no_embeddings"),
        validate=_flag(body, "validate"), skip_image_hash=_flag(body, "skip_image_hash"),
        original_split_manifest=str(original_s3) if original_s3 else None,
    )


def run_select(args: argparse.Namespace) -> Dict[str, Any]:
    from tools import pal_select  # imported lazily: keeps server start-up light

    with _SELECT_LOCK:  # one selection at a time; each writes a few hundred MB at most
        try:
            summary = pal_select.run(args)
        except L.LiusLeakageError as exc:
            raise PalRequestError(409, "PAL_LEAKAGE_GUARD", str(exc)) from exc
        except FileNotFoundError as exc:
            raise PalRequestError(404, "PAL_INPUT_MISSING", str(exc)) from exc
        except (ValueError, KeyError) as exc:
            raise PalRequestError(422, "PAL_CONTRACT_ERROR", f"{type(exc).__name__}: {exc}") from exc
    out = Path(args.out)
    selection = json.loads((out / "selection.json").read_text(encoding="utf-8"))
    report = json.loads((out / "pal_report.json").read_text(encoding="utf-8"))
    validation = summary.get("validation")
    if validation is not None and validation.get("status") != "passed":
        raise PalRequestError(422, "PAL_S2_INVALID", f"S2 failed contract validation: {validation}")
    return {
        "status": "success",
        "out": str(out),
        "files": {k: str(out / k) for k in ("assessments.jsonl", "selection.json", "pal_report.json",
                                            "clc_params.json")},
        "validation": validation,
        "selection": selection,
        **{k: report[k] for k in ("run_id", "source_round_id", "next_labeled_round", "checkpoint_sha256",
                                  "split_manifest_sha256", "original_split_manifest_sha256",
                                  "selection_context_id", "estimator_id",
                                  "feature_mode", "fit_scope", "calibration_holdout", "n_selected",
                                  "selected", "per_class", "backfilled", "budget", "embeddings_used")},
    }


def load_model(params_path: Path) -> L.CLCModel:
    st = params_path.stat()
    key = (str(params_path), st.st_mtime_ns, st.st_size)
    model = _MODEL_CACHE.get(key)
    if model is None:
        try:
            model = PS.load_clc(params_path)
        except PS.ScoringInputError as exc:
            raise PalRequestError(422, exc.code, exc.message) from exc
        _MODEL_CACHE.clear()
        _MODEL_CACHE[key] = model
    return model


def score_one(body: Dict[str, Any], repo_root: Path) -> Dict[str, Any]:
    if not isinstance(body, dict):
        raise PalRequestError(422, "PAL_BAD_BODY", "JSON object expected")
    try:
        reject_ground_truth(body)
    except GroundTruthForbiddenError as exc:
        raise PalRequestError(400, "GROUND_TRUTH_FORBIDDEN", str(exc)) from exc
    roots = allowed_roots(repo_root)
    if body.get("clc_params"):
        params_path = resolve_path(body["clc_params"], "clc_params", roots)
    else:
        params_path = resolve_path(body.get("run_dir"), "run_dir", roots) / "clc_params.json"
        if not params_path.is_file():
            raise PalRequestError(404, "PAL_PATH_NOT_FOUND", "no clc_params.json in run_dir")
    model = load_model(params_path)
    try:
        return PS.score_record(model, body.get("record"))
    except PS.ScoringInputError as exc:
        raise PalRequestError(422, exc.code, exc.message) from exc


def bind(_autocvat):
    repo_root = Path(_autocvat.ROOT)

    def fail(err: PalRequestError):
        raise _autocvat.HTTPException(status_code=err.status, detail={"error_code": err.code, "message": err.message})

    async def read_json(request):
        try:
            return await request.json()
        except Exception:
            raise _autocvat.HTTPException(status_code=400, detail="Invalid JSON payload.")

    @_autocvat.app.post("/m31/pal/select")
    async def m31_pal_select(request: _autocvat.Request):
        """Run PAL selection on a contract bundle (S1+S3+S4, GT of labeled images) -> S2 + selection."""
        body = await read_json(request)
        try:
            args = build_select_args(body, repo_root)
            return await _autocvat.run_in_threadpool(run_select, args)
        except PalRequestError as err:
            fail(err)

    @_autocvat.app.post("/m31/pal/score")
    async def m31_pal_score(request: _autocvat.Request):
        """Score one S1 image with a fitted CLC (clc_params.json of a /select run). No GT accepted."""
        body = await read_json(request)
        try:
            return score_one(body, repo_root)
        except PalRequestError as err:
            fail(err)

    return {"m31_pal_select": m31_pal_select, "m31_pal_score": m31_pal_score}
