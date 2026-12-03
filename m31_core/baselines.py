"""B0 mean confidence; B1 confidence/AutoQC cap with metadata route eligibility.

B1 combination is a documented untuned implementation choice, not a learned
probability or an official plan formula. No numerical weather severity weights.
"""
from __future__ import annotations
from typing import Any
from m31_core.autoqc import geometry_features


def metadata_signals(metadata: Any, rules: dict[str, Any]) -> dict[str, Any]:
    cfg = rules['metadata']
    if not isinstance(metadata, dict):
        return {'valid': False, 'reasons': ['missing_metadata'], 'review_reasons': []}
    invalid = []
    for field in cfg['required']:
        value = metadata.get(field)
        if not isinstance(value, str) or value not in cfg['allowed'][field]:
            invalid.append('missing_or_unknown_metadata:'+field)
    review = []
    if metadata.get('weather') in cfg['review_weather']:
        review.append('metadata_weather:'+metadata['weather'])
    if metadata.get('timeofday') in cfg['review_timeofday']:
        review.append('metadata_timeofday:'+metadata['timeofday'])
    return {'valid': not invalid, 'reasons': invalid, 'review_reasons': review}


def baseline_signals(prediction: dict[str, Any], metadata: Any, rules: dict[str, Any], baseline: str) -> dict[str, Any]:
    if baseline not in ('B0', 'B1'):
        raise ValueError('baseline must be B0 or B1')
    qc = geometry_features(prediction, rules)
    meta = metadata_signals(metadata, rules)
    scores = {box['box_id']: float(box['confidence']) for box in prediction['boxes']}
    if baseline == 'B1':
        scores = {box_id: min(score, qc['health_score']/100.0) for box_id, score in scores.items()}
    supported = [scores[box['box_id']] for box in prediction['boxes'] if box['in_supported_scope']]
    return {'baseline': baseline, 'box_scores': scores,
            'quality_score': round(100*sum(supported)/len(supported), 6) if supported else None,
            'autoqc': qc, 'metadata': meta, 'score_kind': 'heuristic'}
