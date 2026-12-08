"""Offline compatibility checks: no model loading, CVAT writes, or remote calls."""
import importlib
import json
from pathlib import Path

import numpy as np
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import server

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.contract


def test_server_facade_and_retained_api_contracts():
    assert server is importlib.import_module("autocvat.api.app")
    before = json.loads((ROOT / "reports/refactor/baseline_openapi.json").read_text(encoding="utf-8"))
    after = server.app.openapi()
    for path in ("/predict", "/m31/audit", "/m31/job/audit_batch", "/m31/mining/check_split_leakage",
                 "/m31/dataset/upload_audit", "/m31/dataset/{batch_id}/export"):
        def contract(operations):
            return {method: {key: value for key, value in operation.items() if key != 'description'}
                    for method, operation in operations.items()}
        assert contract(before["paths"][path]) == contract(after["paths"][path])
    assert "/hub" not in after["paths"]
    assert "/m31/critic/catalog" not in after["paths"]
    assert server.ROOT == ROOT
    assert Path(server.ENTRYPOINT_PATH) == ROOT / "server.py"


def test_health_and_cors_preflight():
    client = TestClient(server.app)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["version"] == (ROOT / "VERSION").read_text().strip()
    response = client.options("/predict", headers={"Origin": "https://cvat.ai",
        "Access-Control-Request-Method": "POST", "Access-Control-Request-Private-Network": "true"})
    assert response.status_code == 200
    assert response.headers["access-control-allow-private-network"] == "true"
    assert response.headers["access-control-allow-origin"] == "https://cvat.ai"


@pytest.mark.parametrize("path,feature", [("/hub", "hub"), ("/m31/cohere/settings", "cohere"),
    ("/m31/critic/catalog", "sam3"), ("/api/update/check", "updates"), ("/road/tags", "road")])
def test_removed_routes_do_not_return_to_the_application(monkeypatch, path, feature):
    monkeypatch.setattr(server, "PROFILE_NAME", "pal")
    response = TestClient(server.app).get(path, headers={"Origin": "https://cvat.ai"})
    # /road/tags is POST-only: use the actual route method so the dependency executes.
    if response.status_code == 405:
        response = TestClient(server.app).post(path, headers={"Origin": "https://cvat.ai"})
    assert response.status_code == 410, response.text
    assert response.json()["detail"] == {"code": "FEATURE_REMOVED", "feature": feature, "profile": "pal"}
    assert response.headers["access-control-allow-origin"] == "https://cvat.ai"
    assert TestClient(server.app).get("/health").json()["features"]["detection"] is True


@pytest.mark.parametrize("task,model,feature", [("segment", "x.pt", "segmentation"),
    ("detect", "mobile_sam.pt", "segmentation"), ("pose", "x.pt", "pose"),
    ("face", "mediapipe-face", "face"), ("road", "road-scene", "road")])
def test_pal_inference_rejects_disabled_features_before_model_loading(monkeypatch, task, model, feature):
    monkeypatch.setattr(server, "PROFILE_NAME", "pal")
    monkeypatch.setattr(server, "load_model", lambda *a, **k: pytest.fail("Disabled feature loaded a model"))
    with pytest.raises(HTTPException) as error:
        # Road uses its separate service; both share the same capability policy.
        server.require_model_feature(model, task)
        server.execute_model_inference(np.zeros((20, 20, 3), dtype=np.uint8), model, task)
    assert error.value.status_code == 410
    assert error.value.detail["feature"] == feature


def test_existing_load_model_monkeypatch_and_missing_weights_status(monkeypatch):
    def missing(*args, **kwargs):
        raise server.ModelWeightsNotFoundError("missing-test-model.pt")
    monkeypatch.setattr(server, "load_model_with_identity", missing)
    response = TestClient(server.app).post("/load_model", data={"model_name": "missing-test-model.pt", "strict": "true"})
    assert response.status_code == 404
    assert "missing-test-model.pt" in response.text


def test_pal_preload_rejects_optional_model_before_loader(monkeypatch):
    monkeypatch.setattr(server, "PROFILE_NAME", "pal")
    monkeypatch.setattr(server, "load_model_with_identity", lambda *a, **k: pytest.fail("loader called"))
    response = TestClient(server.app).post("/load_model", data={"model_name": "mobile_sam.pt"})
    assert response.status_code == 410
    assert response.json()["detail"]["code"] == "FEATURE_REMOVED"


def test_removed_runtime_symbols_and_default_profile():
    assert server.PROFILE_NAME == "pal"
    for name in ("FaceLandmarkDetector", "_ensure_local_sam3_worker_running", "m31_control_hub", "m31_cohere_settings"):
        assert not hasattr(server, name)
    assert server.feature_enabled("sam3") is False
    assert server.feature_enabled("detection") is True


def test_split_leakage_gate_survives_mining_policy_removal():
    response = TestClient(server.app).post("/m31/mining/check_split_leakage", json={"records": [
        {"image_id": "a", "file_name": "clipA_001.jpg", "split": "train"},
        {"image_id": "b", "file_name": "clipA_002.jpg", "split": "test"}]})
    assert response.status_code == 200
    assert response.json()["passed"] is False


def test_model_catalog_does_not_recommend_absent_or_removed_models(monkeypatch):
    monkeypatch.setattr(server, "get_installed_models", lambda: [])
    monkeypatch.setattr(server, "get_model_catalog", lambda: [{"name": "x.pt", "installed": False}])
    response = TestClient(server.app).get('/models/evaluate')
    assert response.status_code == 200
    assert response.json()['recommended_model'] is None
    assert response.json()['models'][0]['is_available'] is False
    assert not server.is_bbox_model_name('mobile_sam.pt')
    assert not server.is_bbox_model_name('yolo11n-seg.pt')
