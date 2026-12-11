import pytest

from autocvat.services import detector_execution as execution


def test_zerogpu_denial_retries_both_passes_on_one_cached_cpu_model():
    devices = []
    gpu_calls = []
    loads = []

    class FakeCPU:
        def predict(self, source, **config):
            devices.append((config['device'], config['half'], config['iou']))
            return [object()]

    def denied(checkpoint, image, passes, include_confidence):
        gpu_calls.append(checkpoint)
        assert all(config['device'] == 'cuda' for config in passes)
        raise execution.GPUUnavailable('GPU allocation failed')

    def load_cpu():
        loads.append(True)
        return FakeCPU()

    model = execution.SpaceDetector('verified-checkpoint', {0: 'car'}, denied, load_cpu)
    passes = [{'device': 'cpu', 'iou': .5}, {'device': 'cpu', 'iou': .99}]
    state = {'prefer_cpu': False, 'fallback': False, 'device': None}
    token = execution.request_device.set(state)
    try:
        for _ in range(20):
            assert execution.predict_rows(model, object(), passes) == ([[], []], 'cpu')
    finally:
        execution.request_device.reset(token)

    assert gpu_calls == ['verified-checkpoint']
    assert loads == [True]
    assert devices == [('cpu', False, .5), ('cpu', False, .99)] * 20
    assert state == {'prefer_cpu': True, 'fallback': True, 'device': 'cpu'}


def test_cuda_failure_uses_cpu_but_invalid_input_is_reported():
    class FakeCPU:
        def predict(self, source, **config):
            return [object()]

    def cuda_failure(*args):
        raise RuntimeError('CUDA error: device unavailable')

    def bad_image(*args):
        raise ValueError('Invalid image shape')

    passes = [{'device': 'cpu'}]
    model = execution.SpaceDetector('checkpoint', {}, cuda_failure, FakeCPU)
    assert execution.predict_rows(model, object(), passes) == ([[]], 'cpu')
    model = execution.SpaceDetector('checkpoint', {}, bad_image, lambda: pytest.fail('unexpected CPU retry'))
    with pytest.raises(ValueError, match='Invalid image shape'):
        execution.predict_rows(model, object(), passes)
