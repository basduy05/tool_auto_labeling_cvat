"""Versioned T-09 rule router. Suggestions only; QC/raw preservation mandatory."""
from __future__ import annotations
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Any
from detector_adapter import supported_classes_for_scope
from m31_core.baselines import baseline_signals
from m31_core.guards import GroundTruthForbiddenError, reject_ground_truth, validate_normalized_prediction

DEFAULT_RULES = Path(__file__).resolve().parent.parent/'configs'/'rules_v1.json'


def validate_rules(rules: dict[str, Any]) -> None:
    if not isinstance(rules, dict) or rules.get('schema_version') != 'm31.rules.v1':
        raise ValueError('Unsupported rules schema')
    if not isinstance(rules.get('policy_id'), str) or not rules['policy_id']:
        raise ValueError('Missing policy_id')
    if rules.get('status') != 'draft_uncalibrated_pending_tune_and_review':
        raise ValueError('T-09 rules must remain draft/uncalibrated')
    if rules.get('default_baseline') not in ('B0', 'B1'):
        raise ValueError('Invalid default_baseline')
    conf = rules.get('confidence', {})
    for key in ('drop_max', 'keep_min', 'full_mean_min'):
        value = conf.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError('Invalid confidence threshold: '+key)
    if not conf['drop_max'] < conf['keep_min'] <= conf['full_mean_min']:
        raise ValueError('Require drop_max < keep_min <= full_mean_min')
    qc = rules.get('autoqc', {})
    for key in ('degenerate_area_px2', 'degenerate_side_px', 'small_side_px', 'duplicate_iou', 'overlap_iou', 'low_confidence'):
        value = qc.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            raise ValueError('Invalid AutoQC threshold: '+key)
    if not 0 < qc['overlap_iou'] <= qc['duplicate_iou'] < 1 or qc['low_confidence'] > 1:
        raise ValueError('Invalid normalized threshold')
    penalties = qc.get('health_penalties', {})
    for key in ('degenerate_shape', 'duplicate_shape', 'low_confidence'):
        value = penalties.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            raise ValueError('Invalid health penalty')
    meta = rules.get('metadata', {})
    if meta.get('required') != ['weather', 'scene', 'timeofday']:
        raise ValueError('T-09 requires weather, scene and timeofday')
    for field in meta['required']:
        allowed = meta.get('allowed', {}).get(field)
        if not isinstance(allowed, list) or not allowed or any(not isinstance(x, str) or not x or x == 'undefined' for x in allowed):
            raise ValueError('Invalid allowed metadata values')
    for key, field in [('review_weather', 'weather'), ('review_timeofday', 'timeofday')]:
        values = meta.get(key)
        if not isinstance(values, list) or any(v not in meta['allowed'][field] for v in values):
            raise ValueError('Invalid metadata review values')


def load_rules(path: str | Path | None = None) -> dict[str, Any]:
    rules = json.loads(Path(path or DEFAULT_RULES).read_text(encoding='utf-8-sig'))
    validate_rules(rules)
    return rules


def rules_digest(rules: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(rules, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
                                     allow_nan=False).encode('utf-8')).hexdigest()


def _strict_prediction(prediction: Any) -> None:
    validate_normalized_prediction(prediction)
    required = ('schema_version', 'image_hash', 'class_names_source', 'inference_config', 'raw_confidence_scale')
    if any(key not in prediction for key in required) or prediction['schema_version'] != 'm31.prediction.v1':
        raise ValueError('Invalid prediction schema')
    for key in ('image_id', 'model_requested', 'model_resolved'):
        if not isinstance(prediction[key], str) or not prediction[key].strip():
            raise ValueError('Invalid identity string')
    for key in ('image_hash', 'weights_sha256'):
        if not isinstance(prediction[key], str) or not re.fullmatch('[a-f0-9]{64}', prediction[key]):
            raise ValueError('Invalid hash')
    for key in ('image_width', 'image_height'):
        if isinstance(prediction[key], bool) or not isinstance(prediction[key], int):
            raise ValueError('Invalid image dimensions')
    if prediction['class_names_source'] not in ('model_weights_metadata', 'explicit_mapping_verified') or prediction['raw_confidence_scale'] not in ('0_1', '0_100'):
        raise ValueError('Invalid normalization metadata')
    cfg = prediction['inference_config']
    if not isinstance(cfg, dict) or isinstance(cfg.get('imgsz'), bool) or not isinstance(cfg.get('imgsz'), int) or cfg['imgsz'] < 64 or not isinstance(cfg.get('device'), str):
        raise ValueError('Invalid inference config')
    for key in ('conf_threshold', 'iou_threshold'):
        value = cfg.get(key)
        if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError('Invalid inference threshold')
    supported = set(supported_classes_for_scope(prediction['scope_id']))
    ids = set()
    for box in prediction['boxes']:
        if not isinstance(box, dict) or not isinstance(box.get('box_id'), str) or not box['box_id'] or box['box_id'] in ids:
            raise ValueError('Missing/duplicate box_id')
        ids.add(box['box_id'])
        if not isinstance(box.get('class_canonical'), str) or not box['class_canonical'] or not isinstance(box.get('class_original'), str) or not box['class_original']:
            raise ValueError('Missing class')
        if type(box.get('in_supported_scope')) is not bool or box['in_supported_scope'] != (box['class_canonical'] in supported):
            raise ValueError('Invalid scope membership')
        if any(isinstance(v, bool) or not isinstance(v, (float, int)) or not math.isfinite(v) for v in box['xyxy']):
            raise ValueError('Invalid numeric coordinate')
        if isinstance(box['confidence'], bool) or not isinstance(box['confidence'], (float, int)) or not math.isfinite(box['confidence']):
            raise ValueError('Invalid numeric confidence')


def route_prediction(prediction: Any, *, image_metadata: Any = None, baseline: str | None = None,
                     rules: dict[str, Any] | None = None, input_reasons: list[str] | None = None,
                     widget_bundle_sha256: str | None = None,
                     model_box_scores: dict[str, float] | None = None,
                     model_image_targets: list[float] | None = None,
                     model_estimator_id: str | None = None) -> dict[str, Any]:
    rules = deepcopy(rules) if rules is not None else load_rules()
    validate_rules(rules)
    baseline = baseline or rules['default_baseline']
    if baseline not in ('B0', 'B1'):
        raise ValueError('Unknown baseline')
    reject_ground_truth(prediction)
    reject_ground_truth(image_metadata)
    pred = prediction if isinstance(prediction, dict) else {}
    image_id = pred.get('image_id') if isinstance(pred.get('image_id'), str) and pred['image_id'] else 'invalid-input'
    out = {'schema_version': 'm31.core_output.v1', 'image_id': image_id,
           'quality_score': None, 'score_kind': 'heuristic', 'expected_edit_burden': None,
           'estimated_n_gt_supported': None, 'interval': None, 'interval_status': 'uncalibrated',
           'route': 'Manual', 'qc_flag': True, 'reasons': [], 'box_decisions': [],
           'artifact_versions': {'detector_id': str(pred.get('model_resolved', 'unknown'))+'@'+str(pred.get('weights_sha256', ''))[:12],
                                'estimator_id': 'heuristic_'+baseline.lower()+'_t09_v1',
                                'calibration_id': 'uncalibrated', 'policy_id': rules['policy_id'],
                                'schema_version': 'm31.core_output.v1', 'scope_id': str(pred.get('scope_id', 'unknown')),
                                'widget_bundle_sha256': widget_bundle_sha256, 'rules_sha256': rules_digest(rules)}}
    try:
        _strict_prediction(prediction)
    except GroundTruthForbiddenError:
        raise
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        out['reasons'] = ['invalid_input', 'effort_unavailable']
        return out
    boxes = prediction['boxes']
    supported = [b for b in boxes if b['in_supported_scope']]
    if not supported:
        out['reasons'] = ['no_predictions'] if not boxes else ['no_supported_scope_predictions']
        out['box_decisions'] = [{'box_id': b['box_id'], 'action': 'review', 'p_tp_or_score': None,
                                'score_kind': 'heuristic', 'raw_preserved': True} for b in boxes]
        return out
    signals = baseline_signals(prediction, image_metadata, rules, baseline)
    learned = model_box_scores is not None
    if learned:
        if baseline != 'B1' or set(model_box_scores) != {b['box_id'] for b in boxes}:
            raise ValueError('ML routing requires B1 safety guards and exactly aligned box scores')
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not 0 <= v <= 1 for v in model_box_scores.values()):
            raise ValueError('Invalid ML box score')
        if not model_estimator_id or not isinstance(model_image_targets, list) or len(model_image_targets) != 2 or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0 for v in model_image_targets):
            raise ValueError('Invalid ML image estimate')
        signals['box_scores'] = model_box_scores
        signals['quality_score'] = round(100 * sum(model_box_scores[b['box_id']] for b in supported) / len(supported), 6)
        out['score_kind'] = 'ml_uncalibrated'
        out['artifact_versions']['estimator_id'] = model_estimator_id
    out['quality_score'] = signals['quality_score']
    out['expected_edit_burden'] = round(sum(1-signals['box_scores'][b['box_id']] for b in supported), 6)
    out['estimated_n_gt_supported'] = float(len(supported))
    reasons = ['uncalibrated_heuristic_mode', 'draft_policy_pending_tune_review', 'effort_and_object_count_are_proxies']
    if learned:
        out['expected_edit_burden'], out['estimated_n_gt_supported'] = model_image_targets
        reasons = ['uncalibrated_ml_mode', 'exploratory_t04_human_review_pending', 'draft_policy_pending_tune_review']
    reasons.extend(input_reasons or [])
    reasons.extend(signals['metadata']['reasons'])
    if baseline == 'B1': reasons.extend(signals['metadata']['review_reasons'])
    conf = rules['confidence']
    for box in boxes:
        box_id = box['box_id']
        score = signals['box_scores'][box_id]
        flags = signals['autoqc']['boxes'][box_id]['flags'] if baseline == 'B1' else []
        if not box['in_supported_scope']:
            action = 'review'
            reasons.append('unsupported_scope_class:'+box['class_canonical'])
        elif flags:
            action = 'review'
            reasons.extend('autoqc:'+box_id+':'+flag for flag in flags)
        elif score >= conf['keep_min']: action = 'keep'
        elif score <= conf['drop_max']: action = 'drop_candidate'
        else: action = 'review'
        out['box_decisions'].append({'box_id': box_id, 'action': action, 'p_tp_or_score': round(score, 6),
                                     'score_kind': out['score_kind'], 'raw_preserved': True})
    if prediction['scope_id'] == 'coco7_bdd10_fallback':
        reasons.append('fallback_scope_manual_3_classes_required')
    if signals['metadata']['valid'] and not input_reasons:
        actions = [d['action'] for d in out['box_decisions']]
        adverse = baseline == 'B1' and signals['metadata']['review_reasons']
        if all(a == 'keep' for a in actions) and out['quality_score'] >= 100*conf['full_mean_min'] and not adverse and prediction['scope_id'] == 'bdd10':
            out['route'] = 'Full-assisted'
        elif 'keep' in actions: out['route'] = 'Hybrid-assisted'
    else:
        for decision in out['box_decisions']: decision['action'] = 'review'
    out['reasons'] = list(dict.fromkeys(reasons))
    return out
