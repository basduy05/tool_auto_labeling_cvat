"""Explicit synthetic M31 fixtures. No fixture patches a production release globally."""
from copy import deepcopy
import hashlib
import json
import pickle

import numpy as np
from PIL import Image
import pytest

from m31_core.router_rules import load_rules


class BoxModel:
    def predict_proba(self, values):
        return np.tile([0.05, 0.95], (len(values), 1))


class ImageModel:
    def __init__(self, value):
        self.value = value

    def predict(self, values):
        return np.full(len(values), self.value)


@pytest.fixture
def synthetic_r2_bundle():
    rules = load_rules()
    return {
        'release_manifest': {'detector_id': 'fixture.pt', 'estimator_id': 'fixture-estimator',
                             'calibration_id': 'fixture-cal', 'policy_id': 'fixture-policy',
                             'scope_id': 'bdd10'},
        'selection': {'selected_candidate': 'fixture-estimator', 'model_mode': 'ml_uncalibrated',
                      'detector_id': 'fixture.pt', 'checkpoint_sha256': 'b' * 64},
        'calibration': {'calibration_id': 'fixture-cal', 'estimator_id': 'fixture-estimator',
                        'detector_id': 'fixture.pt', 'checkpoint_sha256': 'b' * 64,
                        'n_cal': 300, 'alpha': 0.1, 'k_order_statistic': 271,
                        'q': 0.25, 'interval_status': 'calibrated'},
        'policy': {'policy_id': 'fixture-policy', 'estimator_id': 'fixture-estimator',
                   'calibration_id': 'fixture-cal', 'qc_always_on': True,
                   'confidence_thresholds': {'keep_min': 0.8, 'drop_max': 0.1,
                                             'full_mean_min': 0.8, 'full_b_upper_alpha': 0.8},
                   'autoqc': rules['autoqc'], 'metadata': rules['metadata']},
        'artifact': {'box_features': ['confidence'], 'image_features': ['n_pred_supported'],
                     'box_classifier': BoxModel(), 'reg_b_full': ImageModel(1.0),
                     'reg_n_gt': ImageModel(10.0)},
        'calibration_sha256': 'c' * 64, 'policy_sha256': 'd' * 64,
    }


@pytest.fixture
def r2_unit_runtime(monkeypatch, tmp_path, synthetic_r2_bundle):
    """Run real API/core/export logic with synthetic detector/model boundaries."""
    import server
    import m31_core.batch_audit as batch
    import m31_core.estimator as estimator
    from detector_adapter import BDD10_VERIFIED_SHA256
    from m31_core.zip_ingest import build_prediction_record

    bundle = deepcopy(synthetic_r2_bundle)
    for section in ('release_manifest', 'selection', 'calibration'):
        bundle[section]['detector_id'] = 'bdd10_best.pt'
    for section in ('selection', 'calibration'):
        bundle[section]['checkpoint_sha256'] = BDD10_VERIFIED_SHA256
    monkeypatch.setattr(batch, 'load_r2_release_bundle', lambda: deepcopy(bundle))
    monkeypatch.setattr(estimator, 'load_r2_release_bundle', lambda: deepcopy(bundle))
    monkeypatch.setattr(server, '_M31_HUB_ROOT', tmp_path / 'hub')
    monkeypatch.setattr(server, '_M31_HUB_BATCHES', {})
    identity = {'model_requested': 'weights/bdd10_best.pt', 'model_resolved': 'bdd10_best.pt',
                'weights_sha256': BDD10_VERIFIED_SHA256, 'class_names_source': 'explicit_mapping_verified'}

    def infer(data, *, image_id=None, filename=None, scope_id='bdd10', **kwargs):
        img = server.decode_image_bytes(data)
        height, width = img.shape[:2]
        image_hash = hashlib.sha256(data).hexdigest()
        pred, _, _ = build_prediction_record(
            image_id=image_id or image_hash[:12], image_hash=image_hash,
            width=width, height=height, scope_id=scope_id,
            raw_boxes=[{'label': 'car', 'xyxy': [20, 20, 120, 130], 'confidence': 0.95}],
            model_requested=identity['model_requested'], model_resolved=identity['model_resolved'],
            weights_sha256=BDD10_VERIFIED_SHA256)
        return img, pred, identity.copy()

    monkeypatch.setattr(server, '_infer_normalized_from_image_bytes', infer)
    monkeypatch.setattr(server, 'load_model_with_identity', lambda *a, **k: (None, identity.copy()))
    return bundle


@pytest.fixture
def sample_jpegs(tmp_path):
    paths = []
    for n, color in enumerate(((40, 80, 120), (120, 80, 40))):
        path = tmp_path / f'synthetic_{n}.jpg'
        Image.new('RGB', (320, 240), color).save(path)
        paths.append(path)
    return paths


@pytest.fixture
def synthetic_release_root(tmp_path, synthetic_r2_bundle):
    """Hash-checked temporary bundle, separate from the production RC gate."""
    files = {
        'reports/m31_t13/selection.json': synthetic_r2_bundle['selection'],
        'reports/m31_t14/calibration.json': synthetic_r2_bundle['calibration'],
        'configs/policy_v1.json': synthetic_r2_bundle['policy'],
    }
    for name, obj in files.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(obj), encoding='utf-8')
    model = tmp_path / 'reports/m31_t13/estimator.pkl'
    model.write_bytes(pickle.dumps(synthetic_r2_bundle['artifact']))
    files[model.relative_to(tmp_path).as_posix()] = None
    manifest = deepcopy(synthetic_r2_bundle['release_manifest'])
    manifest['artifact_sha256'] = {
        name: hashlib.sha256((tmp_path / name).read_bytes()).hexdigest() for name in files}
    (tmp_path / 'reports/m31_t14/release_manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    return tmp_path
