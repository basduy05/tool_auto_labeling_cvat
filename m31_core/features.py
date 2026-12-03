"""No-GT box and image feature extraction for M31-R2 CPU estimator (T-13).

Strictly ground-truth free: computes only confidence, AutoQC geometry features,
optional lightweight OpenCV pixel statistics, whitelisted metadata attributes,
and optional horizontal-flip TTA agreement signals for Track B ablation.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

import hashlib
import json
import math
from statistics import fmean, pstdev
from m31_core.baselines import baseline_signals
from m31_core.router_rules import _strict_prediction, load_rules, rules_digest
import numpy as np

from detector_adapter import BDD10_CLASSES
from m31_core.autoqc import _iou, geometry_features
from m31_core.baselines import metadata_signals
from m31_core.guards import reject_ground_truth

CLASS_ORDER: Tuple[str, ...] = BDD10_CLASSES

TRACK_A_BOX_FEATURES: Tuple[str, ...] = (
    "confidence",
    "conf_margin_05",
    "conf_rank_norm",
    "conf_vs_img_mean",
    "in_supported_scope",
    *(f"cls_{c.replace(' ', '_')}" for c in CLASS_ORDER),
    "width_px",
    "height_px",
    "area_px2",
    "rel_area",
    "aspect_ratio",
    "touches_image_edge",
    "max_overlap_iou",
    "same_class_overlap_iou",
    "flag_degenerate",
    "flag_small_box",
    "flag_overlap",
    "flag_duplicate_shape",
    "autoqc_health_score",
    "n_pred_supported",
    "n_pred_total",
    "img_mean_conf",
    "img_std_conf",
    "img_mean_luma",
    "img_std_luma",
    "img_laplacian_var",
    "pixel_stats_available",
    "metadata_valid",
    "weather_adverse",
    "time_night",
    "time_dawn_dusk",
)

TRACK_B_TTA_BOX_FEATURES: Tuple[str, ...] = (
    "flip_iou_max_same_cls",
    "flip_conf_delta",
    "flip_matched_same_cls",
    "img_flip_agreement_ratio",
    "img_flip_count_ratio",
)

TRACK_A_IMAGE_FEATURES: Tuple[str, ...] = (
    "n_pred_supported",
    "n_pred_total",
    "n_pred_unsupported",
    "sum_1_minus_conf",
    "mean_conf",
    "std_conf",
    "min_conf",
    "p25_conf",
    "p50_conf",
    "p75_conf",
    "count_conf_lt_03",
    "count_conf_03_07",
    "count_conf_ge_07",
    "count_small_box",
    "count_overlap",
    "count_duplicate",
    "count_degenerate",
    "count_edge_touch",
    "autoqc_health_score",
    "mean_box_rel_area",
    "max_box_overlap_iou",
    "img_mean_luma",
    "img_std_luma",
    "img_laplacian_var",
    "pixel_stats_available",
    "metadata_valid",
    "weather_adverse",
    "time_night",
    "time_dawn_dusk",
    "sum_p_tp",
    "sum_1_minus_p_tp",
    "mean_p_tp",
    "std_p_tp",
    "count_p_tp_lt_03",
    "count_p_tp_ge_07",
)

TRACK_B_TTA_IMAGE_FEATURES: Tuple[str, ...] = (
    "img_flip_agreement_ratio",
    "img_flip_count_ratio",
    "img_flip_unmatched_orig",
)


def extract_image_quality_proxies(image_bgr: Optional[np.ndarray]) -> Dict[str, float]:
    """Compute lightweight CPU OpenCV brightness, contrast, and Laplacian sharpness."""
    if image_bgr is None or not isinstance(image_bgr, np.ndarray) or image_bgr.size == 0:
        return {
            "img_mean_luma": 0.0,
            "img_std_luma": 0.0,
            "img_laplacian_var": 0.0,
            "pixel_stats_available": 0.0,
        }
    import cv2

    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY) if image_bgr.ndim == 3 else image_bgr
    mean_val = float(np.mean(gray))
    std_val = float(np.std(gray))
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    return {
        "img_mean_luma": round(mean_val, 4),
        "img_std_luma": round(std_val, 4),
        "img_laplacian_var": round(lap_var, 4),
        "pixel_stats_available": 1.0,
    }


def _meta_flags(image_metadata: Any, rules: Dict[str, Any]) -> Dict[str, float]:
    meta = metadata_signals(image_metadata, rules)
    md = image_metadata if isinstance(image_metadata, dict) else {}
    return {
        "metadata_valid": 1.0 if meta["valid"] else 0.0,
        "weather_adverse": 1.0 if md.get("weather") in rules["metadata"]["review_weather"] else 0.0,
        "time_night": 1.0 if md.get("timeofday") == "night" else 0.0,
        "time_dawn_dusk": 1.0 if md.get("timeofday") == "dawn/dusk" else 0.0,
    }


def _flip_box_x(xyxy: Sequence[float], img_width: float) -> List[float]:
    x1, y1, x2, y2 = [float(v) for v in xyxy]
    return [img_width - x2, y1, img_width - x1, y2]


def _compute_flip_signals(
    prediction: Dict[str, Any],
    flip_prediction: Optional[Dict[str, Any]],
) -> Tuple[Dict[str, Dict[str, float]], Dict[str, float]]:
    boxes = prediction.get("boxes", [])
    img_w = float(prediction.get("image_width") or 1280.0)
    per_box: Dict[str, Dict[str, float]] = {}

    if flip_prediction is None:
        img_agg = {
            "img_flip_agreement_ratio": 0.0,
            "img_flip_count_ratio": 0.0,
            "img_flip_unmatched_orig": 0.0,
        }
        for b in boxes:
            per_box[b["box_id"]] = {
                "flip_iou_max_same_cls": 0.0,
                "flip_conf_delta": 0.0,
                "flip_matched_same_cls": 0.0,
            }
        return per_box, img_agg

    flip_boxes = flip_prediction.get("boxes", [])
    unflipped = [
        {**fb, "unflipped_xyxy": _flip_box_x(fb["xyxy"], img_w)}
        for fb in flip_boxes
    ]
    matched_count = 0
    for b in boxes:
        best_iou = 0.0
        best_conf = 0.0
        for fb in unflipped:
            if fb["class_canonical"] != b["class_canonical"]:
                continue
            ov = _iou(b["xyxy"], fb["unflipped_xyxy"])
            if ov > best_iou:
                best_iou = ov
                best_conf = float(fb["confidence"])
        matched = 1.0 if best_iou >= 0.5 else 0.0
        matched_count += int(matched)
        per_box[b["box_id"]] = {
            "flip_iou_max_same_cls": round(best_iou, 6),
            "flip_conf_delta": round(float(b["confidence"]) - best_conf, 6) if best_iou > 0.0 else float(b["confidence"]),
            "flip_matched_same_cls": matched,
        }

    n_orig = len(boxes)
    n_flip = len(flip_boxes)
    img_agg = {
        "img_flip_agreement_ratio": round(matched_count / n_orig, 6) if n_orig else 1.0,
        "img_flip_count_ratio": round(n_flip / max(1, n_orig), 6),
        "img_flip_unmatched_orig": float(n_orig - matched_count),
    }
    return per_box, img_agg


def extract_box_and_image_features(
    prediction: Dict[str, Any],
    *,
    rules: Dict[str, Any],
    image_stats: Optional[Dict[str, float]] = None,
    image_metadata: Any = None,
    flip_prediction: Optional[Dict[str, Any]] = None,
) -> Tuple[List[Dict[str, float]], Dict[str, float]]:
    """Extract deterministic No-GT box feature rows and base image feature dict."""
    reject_ground_truth(prediction)
    reject_ground_truth(image_metadata)

    qc = geometry_features(prediction, rules)
    meta_f = _meta_flags(image_metadata, rules)
    px = image_stats or extract_image_quality_proxies(None)
    flip_box_map, flip_img = _compute_flip_signals(prediction, flip_prediction)

    boxes = prediction.get("boxes", [])
    supported = [b for b in boxes if b.get("in_supported_scope", True)]
    img_w = float(prediction.get("image_width") or 1280.0)
    img_h = float(prediction.get("image_height") or 720.0)
    img_area = max(1.0, img_w * img_h)

    confs = [float(b["confidence"]) for b in boxes]
    img_mean_conf = float(np.mean(confs)) if confs else 0.0
    img_std_conf = float(np.std(confs)) if confs else 0.0

    # Confidence descending rank (normalized)
    order = sorted(range(len(boxes)), key=lambda idx: -float(boxes[idx]["confidence"]))
    ranks = {idx: rank for rank, idx in enumerate(order)}

    # Same-class overlap IoU per box
    same_cls_overlap: Dict[str, float] = {b["box_id"]: 0.0 for b in boxes}
    for i, first in enumerate(boxes):
        for second in boxes[i + 1 :]:
            if first["class_canonical"] == second["class_canonical"]:
                ov = _iou(first["xyxy"], second["xyxy"])
                same_cls_overlap[first["box_id"]] = max(same_cls_overlap[first["box_id"]], ov)
                same_cls_overlap[second["box_id"]] = max(same_cls_overlap[second["box_id"]], ov)

    box_rows: List[Dict[str, float]] = []
    rel_areas: List[float] = []
    max_overlaps: List[float] = []
    cnt_small = cnt_overlap = cnt_edge = 0

    for idx, box in enumerate(boxes):
        bid = box["box_id"]
        qf = qc["boxes"][bid]
        flags = set(qf["flags"])
        if "small_box" in flags:
            cnt_small += 1
        if "overlap" in flags:
            cnt_overlap += 1
        if "touches_image_edge" in flags:
            cnt_edge += 1
        area_px2 = float(qf["width_px"]) * float(qf["height_px"])
        rel_area = area_px2 / img_area
        rel_areas.append(rel_area)
        max_overlaps.append(float(qf["max_overlap_iou"]))

        conf = float(box["confidence"])
        row: Dict[str, float] = {
            "confidence": conf,
            "conf_margin_05": conf - 0.5,
            "conf_rank_norm": float(ranks[idx]) / max(1, len(boxes) - 1) if len(boxes) > 1 else 0.0,
            "conf_vs_img_mean": conf - img_mean_conf,
            "in_supported_scope": 1.0 if box.get("in_supported_scope", True) else 0.0,
            "width_px": float(qf["width_px"]),
            "height_px": float(qf["height_px"]),
            "area_px2": area_px2,
            "rel_area": rel_area,
            "aspect_ratio": float(qf["aspect_ratio"]),
            "touches_image_edge": 1.0 if "touches_image_edge" in flags else 0.0,
            "max_overlap_iou": float(qf["max_overlap_iou"]),
            "same_class_overlap_iou": float(same_cls_overlap[bid]),
            "flag_degenerate": 1.0 if "degenerate_shape" in flags else 0.0,
            "flag_small_box": 1.0 if "small_box" in flags else 0.0,
            "flag_overlap": 1.0 if "overlap" in flags else 0.0,
            "flag_duplicate_shape": 1.0 if "duplicate_shape" in flags else 0.0,
            "autoqc_health_score": float(qc["health_score"]),
            "n_pred_supported": float(len(supported)),
            "n_pred_total": float(len(boxes)),
            "img_mean_conf": img_mean_conf,
            "img_std_conf": img_std_conf,
            **px,
            **meta_f,
            **flip_box_map[bid],
            **flip_img,
        }
        canon = box["class_canonical"]
        for c in CLASS_ORDER:
            row[f"cls_{c.replace(' ', '_')}"] = 1.0 if canon == c else 0.0
        box_rows.append(row)

    supp_confs = [float(b["confidence"]) for b in supported]
    img_row: Dict[str, float] = {
        "n_pred_supported": float(len(supported)),
        "n_pred_total": float(len(boxes)),
        "n_pred_unsupported": float(len(boxes) - len(supported)),
        "sum_1_minus_conf": float(sum(1.0 - c for c in supp_confs)),
        "mean_conf": float(np.mean(supp_confs)) if supp_confs else 0.0,
        "std_conf": float(np.std(supp_confs)) if supp_confs else 0.0,
        "min_conf": float(np.min(supp_confs)) if supp_confs else 0.0,
        "p25_conf": float(np.percentile(supp_confs, 25)) if supp_confs else 0.0,
        "p50_conf": float(np.percentile(supp_confs, 50)) if supp_confs else 0.0,
        "p75_conf": float(np.percentile(supp_confs, 75)) if supp_confs else 0.0,
        "count_conf_lt_03": float(sum(c < 0.3 for c in supp_confs)),
        "count_conf_03_07": float(sum(0.3 <= c < 0.7 for c in supp_confs)),
        "count_conf_ge_07": float(sum(c >= 0.7 for c in supp_confs)),
        "count_small_box": float(cnt_small),
        "count_overlap": float(cnt_overlap),
        "count_duplicate": float(qc["counts"]["duplicate_shape"]),
        "count_degenerate": float(qc["counts"]["degenerate_shape"]),
        "count_edge_touch": float(cnt_edge),
        "autoqc_health_score": float(qc["health_score"]),
        "mean_box_rel_area": float(np.mean(rel_areas)) if rel_areas else 0.0,
        "max_box_overlap_iou": float(max(max_overlaps)) if max_overlaps else 0.0,
        **px,
        **meta_f,
        **flip_img,
        # Default placeholders before box-level classifier probabilities are added:
        "sum_p_tp": float(sum(supp_confs)),
        "sum_1_minus_p_tp": float(sum(1.0 - c for c in supp_confs)),
        "mean_p_tp": float(np.mean(supp_confs)) if supp_confs else 0.0,
        "std_p_tp": float(np.std(supp_confs)) if supp_confs else 0.0,
        "count_p_tp_lt_03": float(sum(c < 0.3 for c in supp_confs)),
        "count_p_tp_ge_07": float(sum(c >= 0.7 for c in supp_confs)),
    }
    return box_rows, img_row


def attach_box_probs_to_image_features(
    img_features: Dict[str, float],
    supported_box_probs: Sequence[float],
) -> Dict[str, float]:
    """Update image-level aggregated probability features from Stage-1 box TP probs."""
    out = dict(img_features)
    probs = [float(p) for p in supported_box_probs]
    if not probs:
        out.update({
            "sum_p_tp": 0.0,
            "sum_1_minus_p_tp": 0.0,
            "mean_p_tp": 0.0,
            "std_p_tp": 0.0,
            "count_p_tp_lt_03": 0.0,
            "count_p_tp_ge_07": 0.0,
        })
        return out
    out.update({
        "sum_p_tp": float(sum(probs)),
        "sum_1_minus_p_tp": float(sum(1.0 - p for p in probs)),
        "mean_p_tp": float(np.mean(probs)),
        "std_p_tp": float(np.std(probs)),
        "count_p_tp_lt_03": float(sum(p < 0.3 for p in probs)),
        "count_p_tp_ge_07": float(sum(p >= 0.7 for p in probs)),
    })
    return out


def vectorize_dict_rows(rows: Sequence[Dict[str, float]], columns: Sequence[str]) -> np.ndarray:
    """Convert feature dicts to float64 matrix matching explicit ordered columns."""
    if not rows:
        return np.zeros((0, len(columns)), dtype=np.float64)
    return np.array([[float(row[col]) for col in columns] for row in rows], dtype=np.float64)


# --- T-13 origin/main schema & vector features compatibility ---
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
