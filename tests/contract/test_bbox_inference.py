from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

import server

pytestmark = pytest.mark.contract


class Tensor:
    def __init__(self, value): self.value = np.asarray(value)
    def cpu(self): return self
    def numpy(self): return self.value


def test_bbox_inference_preserves_mapping_geometry_attributes_and_frame(monkeypatch):
    boxes = SimpleNamespace(xyxy=Tensor([[10, 12, 45, 52], [12, 14, 14, 16]]),
                            conf=Tensor([0.9, 0.7]), cls=Tensor([0, 0]))
    calls = []
    def predict(**kwargs):
        calls.append(kwargs)
        return [SimpleNamespace(boxes=boxes)]
    model = SimpleNamespace(task="detect", names={0: "car"}, predict=predict)
    monkeypatch.setattr(server, "load_model", lambda *args, **kwargs: model)
    result = server.execute_model_inference(np.zeros((100, 120, 3), dtype=np.uint8), "fake_bbox.pt",
        frame_number=7, name_to_cvat_id={"car": 21}, guideline_rules={'min_box_area': 150})
    assert result["frame_number"] == 7
    assert result["image_width"] == 120 and result["image_height"] == 100
    assert len(result["shapes"]) == 1
    shape = result["shapes"][0]
    assert shape["points"] == [10, 12, 45, 52]
    assert shape["label_id"] == 21 and shape["frame"] == 7
    assert shape["confidence"] == 90 and shape["type"] == "rectangle"
    assert "truncated" in shape and "occluded_level" in shape
    assert len(calls) == 1 and calls[0]["conf"] == 0.20


def test_predict_missing_weights_is_structured_and_never_substituted(monkeypatch):
    requested = []
    def missing(name, **kwargs):
        requested.append((name, kwargs))
        raise server.ModelWeightsNotFoundError("test-only missing weights")
    monkeypatch.setattr(server, "load_model", missing)
    monkeypatch.setattr(server, "get_installed_models", lambda: [])
    _, encoded = cv2.imencode('.png', np.zeros((20, 20, 3), dtype=np.uint8))
    response = TestClient(server.app).post('/predict', files={'file': ('synthetic.png', encoded.tobytes(), 'image/png')},
        data={'model_name': 'missing_bbox.pt', 'task': 'detect'})
    assert response.status_code == 404
    assert response.json()['detail']['error_code'] == 'MODEL_WEIGHTS_NOT_FOUND'
    assert requested == [('missing_bbox.pt', {'strict': True})]
