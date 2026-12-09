"""Add-only detector registry: hash-locked loading, per-model imgsz, PAL5/default untouched."""
import hashlib
import json
import os
import types
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pytest
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.testclient import TestClient
from starlette.concurrency import run_in_threadpool

import detector_adapter as DA
from autocvat.api.routes import inference as inference_routes
from autocvat.services import detector_registry as DR
from autocvat.services import model_service
from autocvat.services.inference_requests import InferenceOptions, parse_prediction_request

ROOT = Path(__file__).resolve().parents[1]
CANDIDATE_ID = "bdd10_l2250_rare_last_960_v1"
CANDIDATE_SHA = "d420109938e2db94a1ea15961df31d71cfb58fa9229bb3c37af6689b04a3802d"
PAL5_SHA = "765f50fb64a1a32eb98d572a7858b83e071af6920253ac344f3fbec225394117"
BDD10 = list(DA.BDD10_CLASSES)


class FakeYOLO:
    loads: List[str] = []

    def __init__(self, path, names=None):
        FakeYOLO.loads.append(str(path))
        self.task = "detect"
        self.names = {i: n for i, n in enumerate(names or BDD10)}


def _registry(tmp_path, sha, imgsz=960, file_name="exp_model.pt"):
    path = tmp_path / "detector_models.json"
    path.write_text(json.dumps({"schema_version": DR.SCHEMA_VERSION, "models": [{
        "id": "exp_model_v1", "file": file_name, "sha256": sha, "title": "Exp (thử nghiệm)",
        "status": "experimental", "class_names": BDD10, "imgsz": imgsz, "ace_profile": None}]}), encoding="utf-8")
    return path


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    """Bind the real model_service against an isolated weights dir and registry."""
    weights = tmp_path / "weights"
    weights.mkdir()
    payload = b"fake experimental weights"
    (weights / "exp_model.pt").write_bytes(payload)
    monkeypatch.setattr(DA, "BASE_DIR", tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(DR, "REGISTRY_PATH", _registry(tmp_path, hashlib.sha256(payload).hexdigest()))
    FakeYOLO.loads = []
    ns = types.SimpleNamespace(
        List=List, Dict=Dict, Any=Any, Optional=Optional, Path=Path, os=os, __file__=str(tmp_path / "server.py"),
        DEFAULT_MODEL_CATALOG=DA.DEFAULT_MODEL_CATALOG, detector_registry=DR,
        get_installed_model_names=DA.get_installed_model_names, inspect_model_catalog=DA.inspect_model_catalog,
        resolve_weights=DA.resolve_weights, extract_model_class_names=DA.extract_model_class_names,
        ModelIdentityMismatchError=DA.ModelIdentityMismatchError,
        require_model_feature=lambda name, task="detect": None, is_bbox_model_name=lambda name: True,
        MODEL_CACHE={}, MODEL_IDENTITY_CACHE={}, YOLO=FakeYOLO)
    for name, fn in model_service.bind(ns).items():
        setattr(ns, name, fn)
    ns.weights_dir, ns.payload_sha = weights, hashlib.sha256(payload).hexdigest()
    return ns


def test_registry_loads_with_matching_hash_and_reports_identity(runtime):
    _, identity = runtime.load_model_with_identity("exp_model.pt")
    assert identity["weights_sha256"] == runtime.payload_sha
    assert identity["registry_id"] == "exp_model_v1" and identity["default_imgsz"] == 960
    assert identity["fallback_used"] is False
    assert [identity["class_names"][str(i)] for i in range(10)] == BDD10
    _, by_id = runtime.load_model_with_identity("exp_model_v1")
    assert by_id["resolved_path"] == identity["resolved_path"] and by_id["model_requested"] == "exp_model_v1"
    assert runtime.get_cached_model_identity("exp_model_v1")["registry_id"] == "exp_model_v1"


def test_registry_rejects_wrong_file_and_wrong_requested_hash(runtime):
    (runtime.weights_dir / "exp_model.pt").write_bytes(b"some other checkpoint")
    with pytest.raises(DA.ModelIdentityMismatchError):
        runtime.load_model_with_identity("exp_model.pt")
    with pytest.raises(DA.ModelIdentityMismatchError):
        runtime.load_model_with_identity("exp_model.pt", expected_sha256=PAL5_SHA)
    assert FakeYOLO.loads == []


def test_missing_registered_weights_fail_closed_without_fallback(runtime):
    (runtime.weights_dir / "exp_model.pt").unlink()
    (runtime.weights_dir / "bdd10_best.pt").write_bytes(b"other model")
    (runtime.weights_dir / "last.pt").write_bytes(b"pal5")
    with pytest.raises(DA.ModelWeightsNotFoundError):
        runtime.load_model_with_identity("exp_model.pt")
    assert FakeYOLO.loads == [] and runtime.MODEL_CACHE == {}


def test_registry_rejects_unexpected_class_names(runtime, monkeypatch):
    monkeypatch.setattr(runtime, "YOLO", lambda p: FakeYOLO(p, names=["person"] + BDD10[1:]))
    with pytest.raises(DA.ModelIdentityMismatchError):
        runtime.load_model_with_identity("exp_model.pt")


def test_catalog_lists_registry_model_with_title_and_hash_status(runtime):
    assert "exp_model.pt" in runtime.get_installed_models()
    item = next(i for i in runtime.get_model_catalog() if i["name"] == "exp_model.pt")
    assert item["status"] == "experimental" and item["title"] == "Exp (thử nghiệm)"
    assert item["sha256_matches"] is True and item["default_imgsz"] == 960 and item["ace_profile"] is None
    legacy = next(i for i in runtime.get_model_catalog() if i["name"] == "bdd10_best.pt")
    assert "registry_id" not in legacy and legacy["installed"] is False


def test_legacy_models_keep_old_loading_rules(runtime):
    (runtime.weights_dir / "bdd10_best.pt").write_bytes(b"whatever is installed")
    _, identity = runtime.load_model_with_identity("bdd10_best.pt")
    assert identity["registry_id"] is None and identity["default_imgsz"] == 1280


def _inference_app(monkeypatch, tmp_path):
    monkeypatch.setattr(DR, "REGISTRY_PATH", _registry(tmp_path, "a" * 64))
    calls = []
    ns = types.SimpleNamespace(
        app=FastAPI(), Form=Form, File=File, Request=Request, UploadFile=UploadFile, Optional=Optional,
        HTTPException=HTTPException, DEFAULT_MODEL_NAME="bdd10_best.pt", run_in_threadpool=run_in_threadpool,
        time=__import__("time"), torch=types.SimpleNamespace(cuda=types.SimpleNamespace(is_available=lambda: False)),
        require_model_feature=lambda name, task="detect": None, detector_registry=DR,
        parse_prediction_request=parse_prediction_request,
        decode_image_bytes=lambda b: np.zeros((8, 8, 3), np.uint8), decode_base64_image=lambda s: np.zeros((8, 8, 3), np.uint8),
        parse_label_mapping_data=lambda value: ({}, {}),
        get_installed_models=lambda: [], get_model_catalog=lambda: [],
        execute_model_inference=lambda **kw: calls.append(kw) or {"timing": {}, "shapes": []})
    inference_routes.bind(ns)
    return TestClient(ns.app), calls


@pytest.mark.parametrize("model, sent, expected", [
    ("exp_model.pt", None, 960), ("exp_model.pt", 640, 640),
    ("auto", None, 1280), ("bdd10_best.pt", None, 1280), ("bdd10_best.pt", 640, 640)])
def test_predict_imgsz_defaults_per_model(monkeypatch, tmp_path, model, sent, expected):
    client, calls = _inference_app(monkeypatch, tmp_path)
    form = {"model_name": model, **({"imgsz": str(sent)} if sent else {})}
    assert client.post("/predict", data=form, files={"file": ("a.jpg", b"x", "image/jpeg")}).status_code == 200
    body = {"model_name": model, "image_base64": "eA==", **({"imgsz": sent} if sent else {})}
    assert client.post("/predict", json=body).status_code == 200
    assert [c["imgsz"] for c in calls] == [expected, expected]
    assert calls[0]["model_name"] == ("bdd10_best.pt" if model == "auto" else model)


def test_inference_options_reject_bad_imgsz():
    assert InferenceOptions().imgsz is None
    with pytest.raises(Exception):
        InferenceOptions(imgsz=0)


def test_registry_validation(tmp_path):
    bad = tmp_path / "r.json"
    for entry in ({"file": "../x.pt", "sha256": "a" * 64, "imgsz": 960},
                  {"file": "x.pt", "sha256": "abc", "imgsz": 960},
                  {"file": "x.pt", "sha256": "a" * 64, "imgsz": 1000}):
        bad.write_text(json.dumps({"schema_version": DR.SCHEMA_VERSION, "models": [entry]}), encoding="utf-8")
        with pytest.raises(ValueError):
            DR.load_registry(bad)
    assert DR.load_registry(tmp_path / "missing.json") == []


def test_shipped_registry_adds_candidate_and_leaves_pal5_and_default_untouched():
    models = DR.load_registry()
    assert [m["id"] for m in models] == [CANDIDATE_ID]
    entry = models[0]
    assert entry["file"] == CANDIDATE_ID + ".pt" and entry["sha256"] == CANDIDATE_SHA
    assert entry["imgsz"] == 960 and entry["status"] == "experimental" and entry["ace_profile"] is None
    assert entry["class_names"] == BDD10
    assert entry["file"] not in DA.DEFAULT_MODEL_CATALOG and DA.DEFAULT_MODEL_CATALOG[0] == "bdd10_best.pt"
    assert DR.default_imgsz("bdd10_best.pt") == 1280
    profile = json.loads((ROOT / "configs" / "ace_profiles.json").read_text(encoding="utf-8"))
    text = json.dumps(profile)
    assert CANDIDATE_SHA not in text and CANDIDATE_ID not in text
    assert "runs/pal_v223_archive/round5/checkpoint/last.pt" in text
    assert not list(ROOT.glob("**/" + CANDIDATE_ID + ".pt")) or not _tracked(CANDIDATE_ID + ".pt")


def _tracked(name):
    import subprocess
    out = subprocess.run(["git", "ls-files", "*" + name], cwd=ROOT, capture_output=True, text=True).stdout
    return bool(out.strip())
