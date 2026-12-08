"""Behavioral regressions found during the post-refactor audit; synthetic models only."""
import base64
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from detector_adapter import BDD10_VERIFIED_SHA256

import server

pytestmark = pytest.mark.contract


class Tensor:
    def __init__(self, value): self.value = np.asarray(value)
    def cpu(self): return self
    def numpy(self): return self.value


@pytest.mark.parametrize('detected,labels', [
    ('car', {'motorcycle': 1}), ('bicycle', {'motorcycle': 2}),
    ('motorcycle', {'bicycle': 3}), ('rider', {'pedestrian': 4}),
    ('person', {'pedestrian': 5}), ('truck', {'van': 6}),
])
def test_label_mapping_does_not_invent_a_different_class(detected, labels):
    assert server.resolve_cvat_label_id(detected, 0, {}, labels) is None


def test_explicit_class_mapping_wins_over_name_guess():
    assert server.resolve_cvat_label_id('car', 0, {0: 99}, {'car': 2}) == 99


@pytest.mark.parametrize('model', ['sample_bbox.pt', 'C:/Users/Sam/models/yolo11n.pt'])
def test_valid_bbox_filename_is_not_rejected_by_substring(model):
    assert server.is_bbox_model_name(model)
    server.require_model_feature(model)


def image_data():
    _, data = cv2.imencode('.png', np.zeros((32, 32, 3), dtype=np.uint8))
    return data.tobytes()


@pytest.mark.parametrize('fields', [{'conf': 'bad'}, {'conf': -1}, {'iou': 2}, {'imgsz': -8},
    {'frame_number': -1}, {'guideline': []}, {'label_mapping': 'not-json'}])
def test_invalid_json_options_never_reach_inference(monkeypatch, fields):
    calls = []
    def infer(**kwargs):
        calls.append(kwargs)
        return {'shapes': [], 'timing': {}}
    monkeypatch.setattr(server, 'execute_model_inference', infer)
    payload = {'model_name': 'fake_bbox.pt', 'image_base64': base64.b64encode(image_data()).decode(), **fields}
    response = TestClient(server.app, raise_server_exceptions=False).post('/predict', json=payload)
    assert response.status_code == 422, response.text
    assert not calls


def test_bad_uploaded_image_returns_client_error():
    response = TestClient(server.app, raise_server_exceptions=False).post('/predict',
        files={'file': ('invalid.png', b'not an image', 'image/png')})
    assert response.status_code == 400


def test_preload_rejects_model_task_without_500_or_poisoning_cache(monkeypatch):
    monkeypatch.setattr(server, 'MODEL_CACHE', {})
    monkeypatch.setattr(server, 'MODEL_IDENTITY_CACHE', {})
    monkeypatch.setattr(server, 'resolve_weights', lambda *a, **k: (Path('generic_bbox.pt'), 'a'*64, False))
    monkeypatch.setattr(server, 'YOLO', lambda *a, **k: SimpleNamespace(task='segment', names={0: 'car'}))
    response = TestClient(server.app, raise_server_exceptions=False).post('/load_model', data={'model_name': 'generic_bbox.pt'})
    assert response.status_code == 410, response.text
    assert not server.MODEL_CACHE


def test_ab_does_not_suppress_an_overlapping_different_class(monkeypatch):
    def infer(**kwargs):
        return {'shapes': [{'type': 'rectangle', 'label_id': 1 if kwargs['model_name']=='a.pt' else 2,
            'points': [0, 0, 30, 30]}], 'timing': {'inference_ms': 1}}
    monkeypatch.setattr(server, 'execute_model_inference', infer)
    response = TestClient(server.app).post('/predict_ab', files={'file': ('image.png', image_data(), 'image/png')},
        data={'model_a': 'a.pt', 'model_b': 'b.pt'})
    assert response.status_code == 200
    assert len(response.json()['ensemble']['shapes']) == 2


@pytest.mark.parametrize('sha,expected_count', [('', 0), (BDD10_VERIFIED_SHA256, 1)])
def test_verified_bdd_alias_is_applied_before_cvat_mapping(monkeypatch, sha, expected_count):
    boxes = SimpleNamespace(xyxy=Tensor([[2, 2, 25, 28]]), conf=Tensor([0.8]), cls=Tensor([0]))
    model = SimpleNamespace(task='detect', names={0: 'person'}, predict=lambda **k: [SimpleNamespace(boxes=boxes)])
    monkeypatch.setattr(server, 'load_model', lambda *a, **k: model)
    monkeypatch.setattr(server, 'MODEL_IDENTITY_CACHE', {'sample.pt': {'weights_sha256': sha}})
    result = server.execute_model_inference(np.zeros((32, 32, 3), dtype=np.uint8), 'sample.pt',
        name_to_cvat_id={'pedestrian': 7})
    assert result['detected_count'] == expected_count
    if expected_count:
        assert result['shapes'][0]['label_id'] == 7
        assert result['shapes'][0]['label_name'] == 'pedestrian'
        assert result['model_identity']['weights_sha256'] == sha


def test_json_ab_tasks_are_validated_before_either_model(monkeypatch):
    monkeypatch.setattr(server, 'execute_model_inference', lambda **k: pytest.fail('model called'))
    response = TestClient(server.app).post('/predict_ab', json={
        'image_base64': base64.b64encode(image_data()).decode(), 'task_b': 'face'})
    assert response.status_code == 410


@pytest.mark.parametrize('route', ['/predict', '/predict_ab'])
def test_multipart_and_json_have_same_range_validation(route, monkeypatch):
    monkeypatch.setattr(server, 'execute_model_inference', lambda **k: pytest.fail('model called'))
    response = TestClient(server.app).post(route, files={'file': ('synthetic.png', image_data(), 'image/png')},
        data={'conf': '-1'})
    assert response.status_code == 422


def test_pal_detector_output_keeps_small_boxes_and_different_classes(monkeypatch):
    boxes = SimpleNamespace(xyxy=Tensor([[5, 5, 28, 28], [5, 5, 28, 28], [1, 1, 2, 2]]),
        conf=Tensor([0.923456, 0.91, 0.82]), cls=Tensor([0, 1, 0]))
    model = SimpleNamespace(task='detect', names={0: 'car', 1: 'truck'}, predict=lambda **k: [SimpleNamespace(boxes=boxes)])
    monkeypatch.setattr(server, 'load_model', lambda *a, **k: model)
    result = server.execute_model_inference(np.zeros((32, 32, 3), dtype=np.uint8), 'sample.pt',
        name_to_cvat_id={'car': 7, 'truck': 8})
    assert result['detected_count'] == 3
    assert result['shapes'][0]['raw_confidence'] == pytest.approx(0.923456)
    assert result['shapes'][0]['class_original'] == 'car'
    assert result['inference_config']['min_box_area'] == 0


def test_missing_frozen_artifact_returns_actionable_api_error(monkeypatch):
    def missing(*a, **k):
        raise FileNotFoundError("Missing frozen artifact 'weights/bdd10_best.pt' declared in release_manifest.json")
    monkeypatch.setattr(server, '_job_frame_report', missing)
    monkeypatch.setattr(server, '_get_hub_batch_or_404', lambda batch_id: {})
    client = TestClient(server.app, base_url='http://127.0.0.1:5000', client=('127.0.0.1', 45000))
    response = client.get('/m31/dataset/test-batch/frames/0', headers={'Origin': 'http://localhost:5000'})
    assert response.status_code == 503
    assert response.json()['detail']['error_code'] == 'ARTIFACT_UNAVAILABLE'
    assert response.headers['access-control-allow-origin'] == 'http://localhost:5000'
