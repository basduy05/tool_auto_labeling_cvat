"""Read-only AutoCVAT rectangle health features and master deck slide 09 flags."""
from __future__ import annotations
from typing import Any


def _iou(a: list[float], b: list[float]) -> float:
    intersection = max(0.0, min(a[2], b[2])-max(a[0], b[0])) * max(0.0, min(a[3], b[3])-max(a[1], b[1]))
    union = (a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-intersection
    return intersection/union if union > 0 else 0.0


def geometry_features(prediction: dict[str, Any], rules: dict[str, Any]) -> dict[str, Any]:
    """Legacy health counts; extra review flags do not mutate or remove any box.

    Legacy duplicate counting uses surviving, nondegenerate boxes in input order.
    Separate symmetric flags protect both boxes in an ambiguous overlap pair.
    """
    cfg = rules['autoqc']
    boxes = prediction['boxes']
    features = {}
    counts = {'degenerate_shape': 0, 'duplicate_shape': 0, 'low_confidence': 0}
    surviving = []
    for box in boxes:
        x1, y1, x2, y2 = box['xyxy']
        width, height = x2-x1, y2-y1
        flags = []
        degenerate = width*height < cfg['degenerate_area_px2'] or min(width, height) < cfg['degenerate_side_px']
        if degenerate:
            counts['degenerate_shape'] += 1
            flags.append('degenerate_shape')
        if box['confidence'] < cfg['low_confidence']:
            counts['low_confidence'] += 1
        if min(width, height) < cfg['small_side_px']:
            flags.append('small_box')
        if x1 == 0 or y1 == 0 or x2 == prediction['image_width'] or y2 == prediction['image_height']:
            flags.append('touches_image_edge')
        if not degenerate:
            if any(_iou(box['xyxy'], prior['xyxy']) > cfg['duplicate_iou'] for prior in surviving):
                counts['duplicate_shape'] += 1
            else:
                surviving.append(box)
        features[box['box_id']] = {'flags': flags, 'width_px': width, 'height_px': height,
                                  'aspect_ratio': width/height, 'max_overlap_iou': 0.0}
    for i, first in enumerate(boxes):
        for second in boxes[i+1:]:
            overlap = _iou(first['xyxy'], second['xyxy'])
            for box in (first, second):
                feature = features[box['box_id']]
                feature['max_overlap_iou'] = max(feature['max_overlap_iou'], overlap)
                for name, threshold in [('overlap', cfg['overlap_iou']), ('duplicate_shape', cfg['duplicate_iou'])]:
                    if overlap > threshold and name not in feature['flags']:
                        feature['flags'].append(name)
    penalty = sum(counts[k]*cfg['health_penalties'][k] for k in counts)
    return {'health_score': max(0.0, 100.0-penalty), 'counts': counts, 'boxes': features,
            'score_kind': 'geometry_feature_not_probability'}
