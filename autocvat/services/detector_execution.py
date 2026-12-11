"""Run ACE detector passes locally or within a Hugging Face ZeroGPU allocation."""
from itertools import repeat
from pathlib import Path


_space_detectors = {}


class SpaceDetector:
    def __init__(self, checkpoint, names, predict_on_gpu):
        self.checkpoint = checkpoint
        self.names = names
        self.predict_on_gpu = predict_on_gpu


def space_detector(checkpoint):
    return _space_detectors.get(checkpoint)


def _predict_rows(detector, image, passes, include_confidence):
    detections = []
    for config in passes:
        boxes = getattr(detector.predict(source=image, **config)[0], 'boxes', None)
        if boxes is None:
            detections.append([])
            continue
        confidences = boxes.conf.cpu().tolist() if include_confidence else repeat(None)
        detections.append(list(zip(boxes.xyxy.cpu().tolist(), boxes.cls.cpu().tolist(), confidences)))
    return detections


def predict_rows(detector, image, passes, *, include_confidence=True):
    if isinstance(detector, SpaceDetector):
        gpu_passes = [{**config, 'device': 'cuda'} for config in passes]
        return detector.predict_on_gpu(detector.checkpoint, image, gpu_passes, include_confidence)
    return _predict_rows(detector, image, passes, include_confidence)


def configure_zerogpu(app, root, manifest):
    import spaces
    from spaces.zero import ZeroGPUException, ZeroGPUMiddleware
    from ultralytics import YOLO

    models = {}
    for row in manifest['files']:
        weights = Path(root) / row['path']
        if weights.suffix == '.pt':
            model = YOLO(str(weights))
            models[row['sha256']] = model.to('cuda')

    @spaces.GPU(duration=30)
    def predict_on_gpu(checkpoint, image, passes, include_confidence):
        return _predict_rows(models[checkpoint], image, passes, include_confidence)

    def request_prediction(checkpoint, image, passes, include_confidence):
        try:
            return predict_on_gpu(checkpoint, image, passes, include_confidence)
        except ZeroGPUException as exc:
            raise RuntimeError(f'ZeroGPU: {exc}') from exc

    _space_detectors.update({
        checkpoint: SpaceDetector(checkpoint, model.names, request_prediction)
        for checkpoint, model in models.items()
    })
    # Propagate the actual HTTP request to the scheduler and report startup readiness.
    app.add_middleware(ZeroGPUMiddleware)
