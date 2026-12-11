"""Run ACE detector passes locally or within a Hugging Face ZeroGPU allocation."""
from contextvars import ContextVar
from itertools import repeat
import logging
from pathlib import Path
from threading import Lock


_space_detectors = {}
request_device = ContextVar('ace_request_device', default=None)
logger = logging.getLogger(__name__)


class GPUUnavailable(RuntimeError):
    pass


def _cuda_failure(exc):
    return isinstance(exc, (RuntimeError, ValueError, OSError)) and any(
        name in str(exc).lower() for name in ('cuda', 'cudnn', 'cublas', 'out of memory')
    )


class SpaceDetector:
    def __init__(self, checkpoint, names, predict_on_gpu, load_on_cpu):
        self.checkpoint = checkpoint
        self.names = names
        self.predict_on_gpu = predict_on_gpu
        self.load_on_cpu = load_on_cpu
        self._cpu_model = None
        self._cpu_lock = Lock()

    def predict_on_cpu(self, image, passes, include_confidence):
        with self._cpu_lock:
            if self._cpu_model is None:
                self._cpu_model = self.load_on_cpu()
            return _predict_rows(self._cpu_model, image, passes, include_confidence)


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


def report_device(execution, device, *, running=True):
    if execution is None:
        return
    if running:
        execution['device'] = device
    notify = execution.get('notify')
    if notify:
        notify(device, execution['fallback'])


def predict_rows(detector, image, passes, *, include_confidence=True):
    execution = request_device.get()
    if not isinstance(detector, SpaceDetector):
        device = str(passes[0]['device'])
        report_device(execution, device)
        return _predict_rows(detector, image, passes, include_confidence), device
    if execution is None or not execution['prefer_cpu']:
        try:
            gpu_passes = [{**config, 'device': 'cuda'} for config in passes]
            report_device(execution, 'gpu_wait', running=False)
            rows = detector.predict_on_gpu(detector.checkpoint, image, gpu_passes, include_confidence)
            report_device(execution, 'cuda')
            return rows, 'cuda'
        except Exception as exc:
            if not isinstance(exc, GPUUnavailable) and not _cuda_failure(exc):
                raise
            logger.warning('ACE ZeroGPU unavailable, retrying the same checkpoint on CPU: %s', exc)
            if execution is not None:
                execution.update(prefer_cpu=True, fallback=True)
    cpu_passes = [{**config, 'device': 'cpu', 'half': False} for config in passes]
    report_device(execution, 'cpu')
    return detector.predict_on_cpu(image, cpu_passes, include_confidence), 'cpu'


def configure_zerogpu(app, root, manifest):
    import spaces
    from spaces.zero import ZeroGPUException, ZeroGPUMiddleware
    from ultralytics import YOLO

    models = {}
    checkpoints = {}
    for row in manifest['files']:
        weights = Path(root) / row['path']
        if weights.suffix == '.pt':
            model = YOLO(str(weights))
            checkpoints[row['sha256']] = (weights, model.names)
            try:
                models[row['sha256']] = model.to('cuda')
            except (RuntimeError, ValueError, OSError) as exc:
                if not _cuda_failure(exc):
                    raise
                logger.warning('ACE checkpoint will run on CPU until the Space restarts: %s', exc)

    @spaces.GPU(duration=30)
    def predict_on_gpu(checkpoint, image, passes, include_confidence):
        return _predict_rows(models[checkpoint], image, passes, include_confidence)

    def request_prediction(checkpoint, image, passes, include_confidence):
        if checkpoint not in models:
            raise GPUUnavailable('Checkpoint could not be initialized on CUDA')
        try:
            return predict_on_gpu(checkpoint, image, passes, include_confidence)
        except ZeroGPUException as exc:
            raise GPUUnavailable(f'ZeroGPU: {exc}') from exc

    _space_detectors.update({
        checkpoint: SpaceDetector(checkpoint, names, request_prediction, lambda path=weights: YOLO(str(path)))
        for checkpoint, (weights, names) in checkpoints.items()
    })
    # Propagate the actual HTTP request to the scheduler and report startup readiness.
    app.add_middleware(ZeroGPUMiddleware)
