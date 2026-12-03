"""Versioned deterministic No-GT features shared by offline fit and runtime."""
from __future__ import annotations
import hashlib
import json
import math
from statistics import fmean, pstdev
from detector_adapter import BDD10_CLASSES
from m31_core.baselines import baseline_signals
from m31_core.guards import reject_ground_truth
from m31_core.router_rules import _strict_prediction, load_rules, rules_digest

BOX_NUMERIC = ['confidence', 'relative_width', 'relative_height', 'relative_area', 'log_aspect',
               'center_x', 'center_y', 'edge_distance', 'max_overlap_iou', 'small_box',
               'touches_edge', 'degenerate', 'duplicate', 'image_health', 'image_n_supported']
IMAGE_NUMERIC = ['n_supported', 'n_unsupported', 'confidence_mean', 'confidence_std',
                 'confidence_min', 'confidence_max', 'confidence_q25', 'confidence_q50', 'confidence_q75',
                 'confidence_sum', 'proxy_burden', 'relative_area_mean', 'relative_area_std',
                 'relative_area_max', 'max_overlap_mean', 'small_fraction', 'edge_fraction',
                 'duplicate_fraction', 'low_confidence_count', 'geometry_health']


def canonical_digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def feature_schema(rules=None):
    rules = rules or load_rules()
    metadata = []
    for field in rules['metadata']['required']:
        metadata += [field+'='+v for v in rules['metadata']['allowed'][field]] + [field+'=missing_or_unknown']
    schema = {'schema_version': 'm31.features.v1', 'classes': list(BDD10_CLASSES),
              'box_features': BOX_NUMERIC + ['class='+c for c in BDD10_CLASSES] + metadata,
              'image_features': IMAGE_NUMERIC + ['count='+c for c in BDD10_CLASSES] + metadata,
              'rules_sha256': rules_digest(rules),
              'missing_policy': 'Fixed numeric empty aggregates=0; unknown categorical one-hot bit. No target-derived imputation.',
              'geometry_health_kind': 'geometry feature, not P(TP) or completeness',
              'sources': 'Normalized prediction confidence/class/xyxy plus whitelist weather/scene/timeofday only.',
              'definitions': {'quantiles': 'Linear interpolation at (n-1)*q; empty=0', 'relative_geometry': 'Normalize x/width by image_width, y/height by image_height; area by image area.',
                              'box_flags': 'Read-only T-09 geometry_features; exact source is pinned by artifact manifest.',
                              'class_counts': 'Supported prediction counts, never true object counts.',
                              'online_forbidden': 'GT, target values, operational matching, image/scene identity, split and file paths are not model features.'}}
    return schema


def _quantile(values, q):
    if not values: return 0.0
    values = sorted(values)
    pos = (len(values)-1)*q
    low = int(pos); high = min(len(values)-1, low+1)
    return values[low] + (values[high]-values[low])*(pos-low)


def extract_features(prediction, image_metadata=None, rules=None):
    reject_ground_truth(prediction); reject_ground_truth(image_metadata)
    _strict_prediction(prediction)
    rules = rules or load_rules()
    signals = baseline_signals(prediction, image_metadata, rules, 'B1')
    qc = signals['autoqc']
    supported = [b for b in prediction['boxes'] if b['in_supported_scope']]
    metadata = image_metadata if isinstance(image_metadata, dict) else {}
    meta_vector = []
    for field in rules['metadata']['required']:
        values = rules['metadata']['allowed'][field]
        value = metadata.get(field)
        meta_vector += [float(value == v) for v in values] + [float(value not in values)]
    w, h = prediction['image_width'], prediction['image_height']
    box_vectors = []
    for b in prediction['boxes']:
        x1,y1,x2,y2 = b['xyxy']; bw,bh=x2-x1,y2-y1
        f = qc['boxes'][b['box_id']]; flags=f['flags']
        numeric = [b['confidence'], bw/w, bh/h, bw*bh/(w*h), math.log(bw/bh),
                   (x1+x2)/(2*w), (y1+y2)/(2*h), min(x1/w,y1/h,1-x2/w,1-y2/h),
                   f['max_overlap_iou'], float('small_box' in flags), float('touches_image_edge' in flags),
                   float('degenerate_shape' in flags), float('duplicate_shape' in flags),
                   qc['health_score']/100, len(supported)]
        box_vectors.append(numeric+[float(b['class_canonical']==c) for c in BDD10_CLASSES]+meta_vector)
    confidence=[b['confidence'] for b in supported]
    areas=[(b['xyxy'][2]-b['xyxy'][0])*(b['xyxy'][3]-b['xyxy'][1])/(w*h) for b in supported]
    def mean(values):return fmean(values) if values else 0.0
    flags=[qc['boxes'][b['box_id']] for b in supported]
    image_vector=[len(supported),len(prediction['boxes'])-len(supported),mean(confidence),
                  pstdev(confidence) if confidence else 0.0,min(confidence,default=0.0),max(confidence,default=0.0),
                  *[_quantile(confidence,q) for q in (.25,.5,.75)],sum(confidence),sum(1-v for v in confidence),
                  mean(areas),pstdev(areas) if areas else 0.0,max(areas,default=0.0),
                  mean([f['max_overlap_iou'] for f in flags]),
                  *[mean([float(name in f['flags']) for f in flags]) for name in ('small_box','touches_image_edge','duplicate_shape')],
                  qc['counts']['low_confidence'],qc['health_score']/100]
    image_vector += [sum(b['class_canonical']==c for b in supported) for c in BDD10_CLASSES]+meta_vector
    schema=feature_schema(rules)
    if len(image_vector)!=len(schema['image_features']) or any(len(v)!=len(schema['box_features']) for v in box_vectors):
        raise ValueError('Feature order/dimension mismatch')
    if not all(math.isfinite(v) for v in image_vector) or any(not all(math.isfinite(v) for v in b) for b in box_vectors):
        raise ValueError('Non-finite feature')
    return {'box_ids':[b['box_id'] for b in prediction['boxes']], 'boxes':box_vectors,
            'image':image_vector, 'schema_sha256':canonical_digest(schema)}


def baseline_readout_features(prediction, image_metadata, rules, baseline):
    """Supervised readout inputs, distinct from original heuristic output."""
    signals=baseline_signals(prediction,image_metadata,rules,baseline)
    supported=[b for b in prediction['boxes'] if b['in_supported_scope']]
    values=[sum(1-signals['box_scores'][b['box_id']] for b in supported),len(supported)]
    if baseline=='B1':
        values += [float(signals['metadata']['valid']),float(bool(signals['metadata']['review_reasons']))]
    return values
