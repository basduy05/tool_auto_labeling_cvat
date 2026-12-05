"""T-24 synthetic regressions: no detector, dataset, or production release needed.

These tests establish functional behavior only, never model accuracy or coverage.
"""
from copy import deepcopy
import math

import numpy as np
import pytest

from m31_core.estimator import estimate_and_route
from test_t09_rules import META, prediction


def audit(bundle, pred=None):
    return estimate_and_route(pred if pred is not None else prediction(),
                              image_metadata=META, release_bundle=bundle)


def test_burden_calibration_does_not_calibrate_box_probabilities(synthetic_r2_bundle):
    out = audit(synthetic_r2_bundle)
    assert out['interval_status'] == 'calibrated'
    assert out['interval'] == [0.75, 1.25]
    assert out['score_kind'] == 'ml_uncalibrated'
    assert all(d['score_kind'] == 'ml_uncalibrated' for d in out['box_decisions'])


@pytest.mark.parametrize('field,value', [
    ('model_resolved', 'different.pt'), ('weights_sha256', 'e' * 64),
    ('scope_id', 'coco7_bdd10_fallback'),
])
def test_r2_prediction_identity_mismatch_is_manual(synthetic_r2_bundle, field, value):
    pred = prediction()
    pred[field] = value
    before = deepcopy(pred)
    out = audit(synthetic_r2_bundle, pred)
    assert out['route'] == 'Manual'
    assert out['interval'] is None and out['quality_score'] is None
    assert out['qc_flag'] is True
    assert all(d['action'] == 'review' and d['raw_preserved'] for d in out['box_decisions'])
    assert 'release_detector_or_scope_mismatch' in out['reasons']
    assert pred == before


@pytest.mark.parametrize('section,key', [
    ('calibration', 'estimator_id'), ('policy', 'estimator_id'),
    ('policy', 'calibration_id'), ('release_manifest', 'policy_id'),
    ('calibration', 'checkpoint_sha256'), ('calibration', 'detector_id'),
])
def test_cross_artifact_versions_must_agree(synthetic_r2_bundle, section, key):
    synthetic_r2_bundle[section][key] = 'wrong-version'
    with pytest.raises(ValueError, match='R2 release'):
        audit(synthetic_r2_bundle)


@pytest.mark.parametrize('key,value', [
    ('q', math.nan), ('q', math.inf), ('q', -1), ('q', True),
    ('n_cal', 299), ('k_order_statistic', 270), ('alpha', 0.2),
])
def test_invalid_calibration_cannot_claim_c90(synthetic_r2_bundle, key, value):
    synthetic_r2_bundle['calibration'][key] = value
    with pytest.raises(ValueError, match='R2 release'):
        audit(synthetic_r2_bundle)


@pytest.mark.parametrize('model_name,value', [('reg_b_full', math.nan), ('reg_n_gt', math.inf)])
def test_nonfinite_model_predictions_are_rejected(synthetic_r2_bundle, model_name, value):
    synthetic_r2_bundle['artifact'][model_name].value = value
    with pytest.raises(ValueError, match='Nonfinite'):
        audit(synthetic_r2_bundle)


def test_r2_preserves_raw_and_handles_gray_and_zero_box(synthetic_r2_bundle):
    pred = prediction()
    pred['boxes'][0]['xyxy'] = [20, 20, 30, 80]  # small box => review despite high model score
    before = deepcopy(pred)
    out = audit(synthetic_r2_bundle, pred)
    assert out['box_decisions'][0]['action'] == 'review'
    assert pred == before
    zero = prediction(())
    out = audit(synthetic_r2_bundle, zero)
    assert out['route'] == 'Manual' and out['interval'] is None
    assert out['expected_edit_burden'] is None


def test_missing_calibration_cannot_promote_ml_to_assisted(synthetic_r2_bundle):
    synthetic_r2_bundle['calibration'].update(interval_status='uncalibrated', q=None)
    out = audit(synthetic_r2_bundle)
    assert out['route'] == 'Manual' and out['interval'] is None
    assert 'release_calibration_unavailable' in out['reasons']


@pytest.mark.parametrize('value', [math.nan, math.inf, -0.1, 1.1, 0.9])
def test_invalid_box_probabilities_are_rejected(synthetic_r2_bundle, value):
    classifier = synthetic_r2_bundle['artifact']['box_classifier']
    classifier.predict_proba = lambda rows: np.full((len(rows), 2), value)
    with pytest.raises(ValueError, match='Nonfinite or invalid'):
        audit(synthetic_r2_bundle)


def test_api_r2_contract_uses_synthetic_inference_only(r2_unit_runtime, sample_jpegs):
    import base64
    import server
    from fastapi.testclient import TestClient
    reply = TestClient(server.app).post('/m31/audit', json={
        'image_base64': base64.b64encode(sample_jpegs[0].read_bytes()).decode('ascii'),
        'image_id': 'synthetic-api-contract', 'model_name': 'weights/bdd10_best.pt',
        'scope_id': 'bdd10', 'baseline': 'r2', 'image_metadata': META,
    })
    assert reply.status_code == 200, reply.text
    out = reply.json()['m31_audit']
    assert out['score_kind'] == 'ml_uncalibrated'
    assert out['interval_status'] == 'calibrated' and out['interval'] == [0.75, 1.25]
    assert out['artifact_versions']['estimator_id'] == 'fixture-estimator'

