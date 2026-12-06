"""Heterogeneous Cross-Model Label Critic & 4-Class TIDE Label QA Engine (M31 v2).

Breaks Teacher == Detector circularity (Confirmation Bias / Shared Blind Spots) by:
  1) Checking SHA-256 & architecture family independence between source pre-labeler and critics.
  2) Running a heterogeneous committee (different architectures / training sets) + optional MobileSAM
     box-vs-mask localization verification.
  3) Classifying CVAT annotation issues into 4 TIDE-style review candidates (non-destructive):
       - suspected_missed (FN candidate)
       - suspected_spurious (Background FP / Hard Negative candidate)
       - class_conflict (Classification disagreement)
       - localization_mismatch (IoU drift or MobileSAM tight-mask mismatch)
  4) Supporting arbitrary CVAT label ontologies (domain-agnostic, never hardcoded to BDD10 only).
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

import numpy as np

from m31_core.evaluator import box_iou

# Cross-dataset ontology alias table (CVAT / COCO80 / BDD10 / VinAI -> canonical key)
ONTOLOGY_ALIASES: Dict[str, str] = {
    "person": "pedestrian",
    "pedestrian": "pedestrian",
    "human": "pedestrian",
    "walker": "pedestrian",
    "rider": "rider",
    "cyclist": "rider",
    "motorcyclist": "rider",
    "car": "car",
    "sedan": "car",
    "suv": "car",
    "van": "car",
    "taxi": "car",
    "truck": "truck",
    "pickup": "truck",
    "lorry": "truck",
    "bus": "bus",
    "coach": "bus",
    "train": "train",
    "tram": "train",
    "motorcycle": "motorcycle",
    "motorbike": "motorcycle",
    "motor": "motorcycle",
    "scooter": "motorcycle",
    "moped": "motorcycle",
    "xe may": "motorcycle",
    "three wheeler": "motorcycle",
    "3 wheeler": "motorcycle",
    "rickshaw": "motorcycle",
    "tuk tuk": "motorcycle",
    "bicycle": "bicycle",
    "bike": "bicycle",
    "traffic light": "traffic light",
    "traffic_light": "traffic light",
    "trafficlight": "traffic light",
    "traffic sign": "traffic sign",
    "traffic_sign": "traffic sign",
    "trafficsign": "traffic sign",
    "stop sign": "traffic sign",
    "stop_sign": "traffic sign",
}

BDD10_CANONICAL_SET: Set[str] = {
    "pedestrian",
    "rider",
    "car",
    "truck",
    "bus",
    "train",
    "motorcycle",
    "bicycle",
    "traffic light",
    "traffic sign",
}

COCO_COMMON_TRAFFIC_SET: Set[str] = {
    "pedestrian",
    "car",
    "truck",
    "bus",
    "train",
    "motorcycle",
    "bicycle",
    "traffic light",
    "traffic sign",
}

# Known local weight families for anti-circularity checks and catalog display
MODEL_FAMILY_CATALOG: Dict[str, Dict[str, Any]] = {
    "bdd10_best.pt": {
        "family": "yolo26s_bdd10",
        "domain": "bdd10",
        "paradigm": "detector",
        "cpu_speed": "fast (~270ms)",
        "recommended_role": "BDD10 10-class traffic specialist",
        "default_supported": sorted(BDD10_CANONICAL_SET),
    },
    "yolo11n.pt": {
        "family": "yolo11_coco",
        "domain": "coco80",
        "paradigm": "detector",
        "cpu_speed": "very_fast (~120ms)",
        "recommended_role": "Fast independent COCO80 critic (different architecture & dataset)",
        "default_supported": None,  # 80 COCO classes dynamically normalized
    },
    "yolo11m.pt": {
        "family": "yolo11_coco",
        "domain": "coco80",
        "paradigm": "detector",
        "cpu_speed": "medium (~450ms)",
        "recommended_role": "Strong independent COCO80 critic",
        "default_supported": None,
    },
    "yolov8m-seg.pt": {
        "family": "yolov8_seg_coco",
        "domain": "coco80",
        "paradigm": "instance_seg",
        "cpu_speed": "medium (~520ms)",
        "recommended_role": "Different-generation YOLOv8 instance-seg critic",
        "default_supported": None,
    },
    "yoloe-26s-seg-pf.pt": {
        "family": "yoloe_open_vocab",
        "domain": "open_vocab",
        "paradigm": "open_vocab_seg",
        "cpu_speed": "medium (~550ms)",
        "recommended_role": "Open-vocabulary prompt-free critic (general domain)",
        "default_supported": None,
    },
    "vinai_vehicle_best.pt": {
        "family": "vinai_vehicle_custom",
        "domain": "vehicle",
        "paradigm": "detector",
        "cpu_speed": "very_fast (~140ms)",
        "recommended_role": "VinAI vehicle specialist critic",
        "default_supported": ["car", "truck", "bus", "motorcycle", "bicycle"],
    },
    "mobile_sam.pt": {
        "family": "mobile_sam",
        "domain": "class_agnostic",
        "paradigm": "promptable_sam",
        "cpu_speed": "medium (~300ms)",
        "recommended_role": "Class-agnostic boundary/localization mask verifier",
        "default_supported": None,
    },
    "sam3.pt": {
        "family": "sam3_pcs_foundation",
        "domain": "open_vocab_pcs",
        "paradigm": "concept_seg",
        "cpu_speed": "gpu_fp16_recommended (VRAM >= 8GB)",
        "recommended_role": "Meta SAM 3 FP16 Concept & Exemplar Teacher (independent paradigm)",
        "default_supported": None,
    },
}

DEFAULT_QA_GOVERNANCE: Dict[str, Any] = {
    "ontology_version": "cvat_domain_agnostic_v1",
    "box_policy": "visible",  # "visible" | "amodal"
    "ignore_region_policy": "preserve_and_flag",
    "min_visibility_px": 12,
    "oof_mode": "cross_model_committee",
    "label_version": "unversioned_working",
}

_SHA_CACHE: Dict[str, str] = {}


def normalize_ontology_label(label: Any) -> str:
    """Normalize arbitrary CVAT/COCO/BDD class names to a clean canonical string."""
    raw = " ".join(str(label or "").strip().lower().replace("_", " ").replace("-", " ").split())
    if not raw:
        return "unknown"
    return ONTOLOGY_ALIASES.get(raw, raw)


def _file_sha256_cached(path: Path) -> str:
    key = str(path.resolve())
    if key in _SHA_CACHE:
        return _SHA_CACHE[key]
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    digest = h.hexdigest()
    _SHA_CACHE[key] = digest
    return digest


def infer_model_family(model_name: str) -> str:
    base = Path(str(model_name or "")).name.lower()
    if base in MODEL_FAMILY_CATALOG:
        return str(MODEL_FAMILY_CATALOG[base]["family"])
    if "bdd10" in base:
        return "yolo26s_bdd10"
    if "yoloe" in base:
        return "yoloe_open_vocab"
    if "yolov8" in base:
        return "yolov8_coco"
    if "yolo11" in base:
        return "yolo11_coco"
    if "sam3" in base:
        return "sam3_pcs_foundation"
    if "sam" in base:
        return "mobile_sam"
    return f"custom_{Path(base).stem or 'unknown'}"


def discover_available_critics(root: Path) -> Dict[str, Any]:
    """Scan repo root & weights/ for available heterogeneous critic models."""
    candidates: Dict[str, Path] = {}
    for folder in (root / "weights", root):
        if not folder.is_dir():
            continue
        for pt in sorted(folder.glob("*.pt")):
            base = pt.name
            if base not in candidates:
                candidates[base] = pt

    critics: List[Dict[str, Any]] = []
    sam_available = False
    for base, pt in sorted(candidates.items()):
        meta = MODEL_FAMILY_CATALOG.get(
            base,
            {
                "family": infer_model_family(base),
                "domain": "custom",
                "paradigm": "detector",
                "cpu_speed": "unknown",
                "recommended_role": "Custom local detector",
            },
        )
        rel = str(pt.relative_to(root)).replace("\\", "/")
        sha = _file_sha256_cached(pt)
        if meta["paradigm"] == "promptable_sam":
            sam_available = True
        critics.append(
            {
                "model_name": rel,
                "basename": base,
                "family": meta["family"],
                "domain": meta["domain"],
                "paradigm": meta["paradigm"],
                "cpu_speed": meta["cpu_speed"],
                "recommended_role": meta["recommended_role"],
                "weights_sha256": sha,
                "size_mb": round(pt.stat().st_size / (1024 * 1024), 1),
            }
        )

    # Recommend an independent default pair (different architecture families & training sets)
    det_critics = [c for c in critics if c["paradigm"] != "promptable_sam" and "pose" not in c["basename"] and "face" not in c["basename"]]
    default_pair: List[str] = []
    seen_families: Set[str] = set()
    preferred_order = ("bdd10_best.pt", "yolo11n.pt", "yolo11m.pt", "yolov8m-seg.pt", "yoloe-26s-seg-pf.pt")
    ordered = sorted(
        det_critics,
        key=lambda c: (preferred_order.index(c["basename"]) if c["basename"] in preferred_order else 99, c["size_mb"]),
    )
    for c in ordered:
        if c["family"] not in seen_families:
            default_pair.append(c["model_name"])
            seen_families.add(c["family"])
        if len(default_pair) >= 2:
            break

    return {
        "critics": critics,
        "recommended_committee": default_pair,
        "mobilesam_available": sam_available,
    }


def check_critic_independence(
    critic_identities: Sequence[Dict[str, Any]],
    source_identity: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Detect Teacher == Detector circularity (Confirmation Bias) via SHA-256 and family checks."""
    warnings: List[str] = []
    self_ref_models: List[str] = []
    critic_shas = [str(c.get("weights_sha256") or "").lower() for c in critic_identities if c.get("weights_sha256")]
    critic_families = [str(c.get("family") or infer_model_family(str(c.get("model_resolved") or c.get("model_name") or ""))) for c in critic_identities]
    unique_families = sorted(set(f for f in critic_families if f))

    source_sha = str((source_identity or {}).get("weights_sha256") or "").lower()
    source_name = str((source_identity or {}).get("model_resolved") or (source_identity or {}).get("model_name") or "")
    source_family = str((source_identity or {}).get("family") or (infer_model_family(source_name) if source_name else ""))

    if source_sha and len(source_sha) >= 16 and source_sha != "0" * len(source_sha):
        for c in critic_identities:
            c_sha = str(c.get("weights_sha256") or "").lower()
            c_name = str(c.get("model_resolved") or c.get("model_name") or "critic")
            if c_sha and c_sha == source_sha:
                self_ref_models.append(c_name)

    if not critic_identities:
        warnings.append("Chưa chọn Critic model nào — không thể kiểm định độc lập.")
    elif self_ref_models and len(set(critic_shas)) <= 1:
        warnings.append(
            f"CẢNH BÁO SELF-REFERENTIAL (Confirmation Bias): Critic '{self_ref_models[0]}' trùng chính xác weights SHA-256 "
            f"với model nguồn '{source_name}'. Cùng 1 model sẽ trùng điểm mù (mù FN & tự xác nhận FP) — hãy chọn thêm/đổi sang Critic khác họ!"
        )
    elif self_ref_models:
        warnings.append(
            f"Lưu ý: Hội đồng Critic chứa model '{self_ref_models[0]}' trùng weights với model nguồn; "
            f"đã bổ sung {len(unique_families) - 1} họ kiến trúc khác để giảm Confirmation Bias."
        )
    elif source_family and len(unique_families) == 1 and unique_families[0] == source_family:
        warnings.append(
            f"Cảnh báo cùng họ kiến trúc ({source_family}) với model nguồn — nên ghép thêm Critic từ tập train/kiến trúc khác."
        )

    if len(critic_identities) == 1 and not self_ref_models:
        warnings.append("Đang chạy 1 Critic đơn lẻ — nên ghép tối thiểu 2 Critic khác họ để đo bất đồng Uncertainty U(x) chính xác hơn.")

    is_strict_self_ref = bool(self_ref_models) and len(unique_families) <= 1
    return {
        "independent": not is_strict_self_ref and len(critic_identities) >= 1,
        "self_referential_warning": is_strict_self_ref,
        "partial_overlap_warning": bool(self_ref_models) and not is_strict_self_ref,
        "unique_families": unique_families,
        "committee_size": len(critic_identities),
        "warnings": warnings,
    }


def _family_weight(family: str) -> float:
    """Architecture-diversity prior weight for WBF (Solovyev et al., 2021)."""
    fam = str(family or "").lower()
    if "sam3" in fam:
        return 1.35
    if "yoloe" in fam or "detr" in fam:
        return 1.15
    if "seg" in fam:
        return 1.05
    return 1.0


def _weighted_average_xyxy(boxes: Sequence[Tuple[Sequence[float], float]]) -> List[float]:
    total_w = sum(max(1e-4, float(w)) for _, w in boxes)
    coords = [0.0, 0.0, 0.0, 0.0]
    for xyxy, w in boxes:
        wt = max(1e-4, float(w))
        for k in range(4):
            coords[k] += float(xyxy[k]) * wt
    return [round(c / total_w, 2) for c in coords]


def fuse_critic_committee(
    critic_runs: Sequence[Dict[str, Any]],
    *,
    cluster_iou: float = 0.50,
) -> Tuple[List[Dict[str, Any]], float]:
    """Cluster predictions from heterogeneous critics using Weighted Boxes Fusion (Solovyev et al., 2021)."""
    n_critics = len(critic_runs)
    if n_critics == 0:
        return [], 0.0

    # Flatten detections tagged with critic index and architecture family weight
    flat: List[Dict[str, Any]] = []
    for c_idx, run in enumerate(critic_runs):
        cname = str(run.get("model_resolved") or run.get("model_name") or f"critic_{c_idx}")
        cfamily = str(run.get("family") or infer_model_family(cname))
        fweight = _family_weight(cfamily)
        for b_idx, box in enumerate(run.get("boxes") or []):
            xyxy = box.get("xyxy") or box.get("bbox")
            if not isinstance(xyxy, (list, tuple)) or len(xyxy) != 4:
                continue
            conf = max(0.0, min(1.0, float(box.get("confidence", 0.5))))
            flat.append(
                {
                    "critic_idx": c_idx,
                    "critic_name": cname,
                    "family": cfamily,
                    "family_weight": fweight,
                    "weighted_conf": conf * fweight,
                    "box_id": str(box.get("box_id") or f"c{c_idx}_b{b_idx}"),
                    "xyxy": [float(v) for v in xyxy],
                    "confidence": conf,
                    "label": normalize_ontology_label(box.get("class_canonical") or box.get("label")),
                    "raw_label": str(box.get("class_original") or box.get("label") or box.get("class_canonical") or "unknown"),
                }
            )

    flat.sort(key=lambda item: item["confidence"], reverse=True)
    clusters: List[Dict[str, Any]] = []
    for det in flat:
        best_cluster = None
        best_iou = 0.0
        for cl in clusters:
            # Prefer clustering boxes from DIFFERENT critics that overlap strongly
            if det["critic_idx"] in cl["critic_indices"]:
                continue
            ov = box_iou(det["xyxy"], cl["xyxy"])
            if ov >= cluster_iou and ov > best_iou:
                best_iou = ov
                best_cluster = cl
        if best_cluster is None:
            clusters.append(
                {
                    "members": [det],
                    "critic_indices": {det["critic_idx"]},
                    "xyxy": det["xyxy"],
                }
            )
        else:
            best_cluster["members"].append(det)
            best_cluster["critic_indices"].add(det["critic_idx"])
            best_cluster["xyxy"] = _weighted_average_xyxy(
                [(m["xyxy"], m["weighted_conf"]) for m in best_cluster["members"]]
            )

    consensus: List[Dict[str, Any]] = []
    disagreement_terms: List[float] = []
    for idx, cl in enumerate(clusters):
        members = cl["members"]
        label_weights: Dict[str, float] = {}
        for m in members:
            label_weights[m["label"]] = label_weights.get(m["label"], 0.0) + m["weighted_conf"]
        top_label = max(label_weights.items(), key=lambda kv: kv[1])[0]
        total_weight = sum(label_weights.values()) or 1.0
        label_purity = label_weights[top_label] / total_weight

        support_count = len(cl["critic_indices"])
        support_ratio = support_count / float(n_critics)
        mean_conf = float(np.mean([m["confidence"] for m in members]))
        max_conf = float(max(m["confidence"] for m in members))
        wbf_conf = round(mean_conf * support_ratio, 4)

        # Box-level committee disagreement: spatial/presence disagreement + class conflict + conf entropy
        if n_critics > 1:
            presence_disagreement = 1.0 - support_ratio
            class_disagreement = 1.0 - label_purity
            box_disagreement = min(1.0, 0.55 * presence_disagreement + 0.30 * class_disagreement + 0.15 * (1.0 - mean_conf))
        else:
            box_disagreement = min(1.0, 1.0 - abs(2.0 * mean_conf - 1.0))
        disagreement_terms.append(box_disagreement)

        consensus.append(
            {
                "cluster_id": f"cc_{idx}",
                "xyxy": cl["xyxy"],
                "consensus_label": top_label,
                "label_votes": {k: round(v, 4) for k, v in sorted(label_weights.items(), key=lambda kv: -kv[1])},
                "support_count": support_count,
                "committee_size": n_critics,
                "support_ratio": round(support_ratio, 4),
                "mean_confidence": round(mean_conf, 4),
                "max_confidence": round(max_conf, 4),
                "wbf_confidence": wbf_conf,
                "label_purity": round(label_purity, 4),
                "disagreement": round(box_disagreement, 4),
                "supporting_critics": [m["critic_name"] for m in members],
            }
        )

    committee_uncertainty = round(float(np.mean(disagreement_terms)), 4) if disagreement_terms else 0.0
    return consensus, committee_uncertainty


def evaluate_sam_box_boundaries(
    img_bgr: np.ndarray,
    cvat_boxes: Sequence[Dict[str, Any]],
    sam_model: Any,
    *,
    max_boxes: int = 35,
) -> Dict[str, Dict[str, Any]]:
    """Run MobileSAM box-prompted segmentation to verify CVAT box boundary tightness independently."""
    if sam_model is None or not cvat_boxes:
        return {}
    valid: List[Tuple[str, List[float]]] = []
    for idx, b in enumerate(cvat_boxes[:max_boxes]):
        xyxy = b.get("xyxy") or b.get("bbox")
        if isinstance(xyxy, (list, tuple)) and len(xyxy) == 4 and float(xyxy[2]) > float(xyxy[0]) and float(xyxy[3]) > float(xyxy[1]):
            valid.append((str(b.get("box_id") or f"cvat_{idx}"), [float(v) for v in xyxy]))
    if not valid:
        return {}

    bboxes_arg = [xy for _, xy in valid]
    results = sam_model.predict(source=img_bgr, bboxes=bboxes_arg, verbose=False)
    out: Dict[str, Dict[str, Any]] = {}
    if not results or getattr(results[0], "masks", None) is None or results[0].masks is None:
        return out

    masks_obj = results[0].masks
    masks_data = masks_obj.data.cpu().numpy() if hasattr(masks_obj, "data") and masks_obj.data is not None else None
    if masks_data is None:
        return out

    h, w = img_bgr.shape[:2]
    for i, (bid, orig_xyxy) in enumerate(valid):
        if i >= len(masks_data):
            break
        mask = masks_data[i]
        ys, xs = np.where(mask > 0.5)
        if len(xs) < 4 or len(ys) < 4:
            continue
        # Handle mask resolution scaling if SAM returned resized mask
        mh, mw = mask.shape[:2]
        sx = float(w) / float(mw) if mw > 0 else 1.0
        sy = float(h) / float(mh) if mh > 0 else 1.0
        tight_xyxy = [
            round(float(xs.min()) * sx, 2),
            round(float(ys.min()) * sy, 2),
            round(float(xs.max() + 1) * sx, 2),
            round(float(ys.max() + 1) * sy, 2),
        ]
        iou_val = round(float(box_iou(orig_xyxy, tight_xyxy)), 4)
        out[bid] = {
            "sam_tight_xyxy": tight_xyxy,
            "box_mask_iou": iou_val,
            "mask_area_px": int(len(xs)),
        }
    return out


def audit_cvat_labels_with_committee(
    *,
    image_id: str,
    cvat_boxes: Sequence[Dict[str, Any]],
    critic_runs: Sequence[Dict[str, Any]],
    image_width: int = 1280,
    image_height: int = 720,
    source_identity: Optional[Dict[str, Any]] = None,
    sam_boundaries: Optional[Dict[str, Dict[str, Any]]] = None,
    qa_policy: Optional[Dict[str, Any]] = None,
    miss_conf_thresh: float = 0.50,
    spurious_iou_thresh: float = 0.30,
    loc_low_iou: float = 0.15,
    loc_high_iou: float = 0.55,
    sam_iou_thresh: float = 0.55,
    exclude_source_detector: bool = True,
) -> Dict[str, Any]:
    """Audit existing CVAT annotations using heterogeneous critics -> 4 TIDE candidate error groups.

    Strictly follows Slide 14 principle: outputs are review candidates only, never ground truth.
    """
    policy = {**DEFAULT_QA_GOVERNANCE, **(qa_policy or {})}
    critic_identities = [
        {
            "model_name": r.get("model_name"),
            "model_resolved": r.get("model_resolved") or r.get("model_name"),
            "weights_sha256": r.get("weights_sha256"),
            "family": r.get("family") or infer_model_family(str(r.get("model_resolved") or r.get("model_name") or "")),
        }
        for r in critic_runs
    ]
    independence = check_critic_independence(critic_identities, source_identity)

    excluded_names: List[str] = []
    effective_runs: List[Dict[str, Any]] = list(critic_runs)
    if exclude_source_detector and source_identity:
        source_sha = str(source_identity.get("weights_sha256") or "").lower()
        source_raw = str(source_identity.get("model_resolved") or source_identity.get("model_name") or "")
        source_base = Path(source_raw).name.lower() if source_raw else ""
        has_valid_sha = bool(source_sha and len(source_sha) >= 16 and source_sha != "0" * len(source_sha))
        independent_runs: List[Dict[str, Any]] = []
        for r in critic_runs:
            r_sha = str(r.get("weights_sha256") or "").lower()
            r_raw = str(r.get("model_resolved") or r.get("model_name") or "")
            r_base = Path(r_raw).name.lower() if r_raw else ""
            matches_sha = bool(has_valid_sha and r_sha and r_sha == source_sha)
            matches_name = bool(source_base and r_base and r_base == source_base)
            if matches_sha or matches_name:
                excluded_names.append(Path(r_raw).name if r_raw else "source_detector")
            else:
                independent_runs.append(r)
        if independent_runs:
            effective_runs = independent_runs
            if excluded_names:
                independence["self_referential_warning"] = False
                independence["independent"] = True
                independence["warnings"].append(
                    f"Auto-excluded source_detector ({', '.join(excluded_names)}) khỏi hội đồng Critic để chặn Confirmation Bias."
                )

    independence["excluded_source_critics"] = excluded_names
    independence["effective_committee_size"] = len(effective_runs)

    consensus, committee_u = fuse_critic_committee(effective_runs, cluster_iou=0.50)

    # Determine which canonical classes are covered by at least one critic in the committee
    critic_supported_union: Optional[Set[str]] = set()
    has_open_or_general_critic = False
    for r in effective_runs:
        supp = r.get("supported_classes")
        if supp is None:
            has_open_or_general_critic = True
        else:
            critic_supported_union.update(normalize_ontology_label(c) for c in supp)

    def _is_class_covered(canon_label: str) -> bool:
        if has_open_or_general_critic:
            return True
        return canon_label in (critic_supported_union or set())

    # Normalize CVAT boxes
    norm_cvat: List[Dict[str, Any]] = []
    for idx, b in enumerate(cvat_boxes):
        xyxy = b.get("xyxy") or b.get("bbox") or b.get("points")
        if not isinstance(xyxy, (list, tuple)) or len(xyxy) != 4:
            continue
        x1, y1, x2, y2 = [float(v) for v in xyxy]
        if x2 <= x1 or y2 <= y1:
            continue
        norm_cvat.append(
            {
                "box_id": str(b.get("box_id") or f"cvat_{b.get('cvat_shape_id', idx)}"),
                "cvat_shape_id": b.get("cvat_shape_id"),
                "label": normalize_ontology_label(b.get("label") or b.get("class_canonical")),
                "raw_label": str(b.get("label") or b.get("class_original") or b.get("class_canonical") or "unknown"),
                "xyxy": [round(x1, 2), round(y1, 2), round(x2, 2), round(y2, 2)],
                "confidence": b.get("confidence"),
            }
        )

    matched_cluster_ids: Set[str] = set()
    suspected_spurious: List[Dict[str, Any]] = []
    class_conflicts: List[Dict[str, Any]] = []
    localization_mismatches: List[Dict[str, Any]] = []
    verified_ok: List[Dict[str, Any]] = []
    unsupported_boxes: List[Dict[str, Any]] = []

    sam_map = sam_boundaries or {}

    for cb in norm_cvat:
        best_cl = None
        best_iou = 0.0
        for cl in consensus:
            ov = box_iou(cb["xyxy"], cl["xyxy"])
            if ov > best_iou:
                best_iou = ov
                best_cl = cl

        sam_info = sam_map.get(cb["box_id"])
        sam_mismatch = bool(sam_info and float(sam_info.get("box_mask_iou", 1.0)) < sam_iou_thresh)

        if best_cl is not None and best_iou >= 0.45:
            matched_cluster_ids.add(best_cl["cluster_id"])

        if not _is_class_covered(cb["label"]):
            if sam_mismatch:
                sam_src = str(sam_info.get("source") or "mobile_sam")
                localization_mismatches.append(
                    {
                        "error_type": "localization_mismatch",
                        "box_id": cb["box_id"],
                        "cvat_shape_id": cb["cvat_shape_id"],
                        "cvat_label": cb["raw_label"],
                        "xyxy": cb["xyxy"],
                        "suggested_xyxy": sam_info["sam_tight_xyxy"],
                        "iou": sam_info["box_mask_iou"],
                        "source": sam_src,
                        "severity": round(1.0 - float(sam_info["box_mask_iou"]), 3),
                        "reason": f"Biên CVAT lệch mask {sam_src} (IoU={sam_info['box_mask_iou']:.2f} < {sam_iou_thresh})",
                    }
                )
            else:
                unsupported_boxes.append(
                    {
                        "box_id": cb["box_id"],
                        "cvat_label": cb["raw_label"],
                        "xyxy": cb["xyxy"],
                        "reason": "Nhãn ngoài ontology của hội đồng Critic hiện tại — giữ nguyên để QA thủ công.",
                    }
                )
            continue

        # 1) Suspected Spurious (Background FP / Hard Negative candidate)
        if best_cl is None or best_iou < loc_low_iou:
            cvat_conf = float(cb["confidence"]) if cb.get("confidence") is not None else 0.5
            obj_score = round(0.65 * (1.0 - best_iou) + 0.35 * (1.0 - max(0.0, min(1.0, cvat_conf))), 4)
            sev = max(round(0.75 + 0.25 * (1.0 - best_iou), 3), round(obj_score, 3))
            suspected_spurious.append(
                {
                    "error_type": "suspected_spurious",
                    "box_id": cb["box_id"],
                    "cvat_shape_id": cb["cvat_shape_id"],
                    "cvat_label": cb["raw_label"],
                    "xyxy": cb["xyxy"],
                    "best_critic_iou": round(best_iou, 3),
                    "objectlab_score": obj_score,
                    "severity": sev,
                    "reason": f"Không có Critic nào trong hội đồng ({len(effective_runs)} model) xác nhận box này (max IoU={best_iou:.2f}).",
                }
            )
            continue

        # 2) Class Conflict (spatial match >= 0.50, label disagrees, suppress weak 1-of-N hallucinated conflicts)
        wbf_conf = float(best_cl.get("wbf_confidence", best_cl["mean_confidence"]))
        if (
            best_iou >= 0.50
            and best_cl["consensus_label"] != cb["label"]
            and (wbf_conf >= 0.25 or best_cl["mean_confidence"] >= 0.45)
        ):
            obj_score = round(0.50 * wbf_conf + 0.30 * float(best_cl["label_purity"]) + 0.20 * float(best_iou), 4)
            class_conflicts.append(
                {
                    "error_type": "class_conflict",
                    "box_id": cb["box_id"],
                    "cvat_shape_id": cb["cvat_shape_id"],
                    "cvat_label": cb["raw_label"],
                    "critic_label": best_cl["consensus_label"],
                    "xyxy": cb["xyxy"],
                    "critic_xyxy": best_cl["xyxy"],
                    "iou": round(best_iou, 3),
                    "critic_confidence": best_cl["mean_confidence"],
                    "wbf_confidence": wbf_conf,
                    "support_ratio": best_cl["support_ratio"],
                    "objectlab_score": obj_score,
                    "severity": round(0.5 * best_cl["mean_confidence"] + 0.5 * best_cl["support_ratio"], 3),
                    "reason": f"Bất đồng nhãn: CVAT='{cb['raw_label']}' vs Critic='{best_cl['consensus_label']}' (conf {best_cl['mean_confidence']:.2f}, {best_cl['support_count']}/{best_cl['committee_size']} model).",
                }
            )
            continue

        # 3) Localization Mismatch (partial IoU OR MobileSAM/SAM3 tight mask mismatch)
        if (loc_low_iou <= best_iou < loc_high_iou) or sam_mismatch:
            if sam_mismatch and best_iou >= loc_high_iou:
                src = str(sam_info.get("source") or "mobile_sam")
                sug_xy = sam_info["sam_tight_xyxy"]
                eff_iou = float(sam_info["box_mask_iou"])
                msg = f"Biên CVAT lệch mask {src} (IoU={eff_iou:.2f}) — kiểm tra visible vs amodal."
            else:
                src = "critic_committee"
                sug_xy = best_cl["xyxy"]
                eff_iou = best_iou
                msg = f"Box CVAT lệch biên so với Critic (IoU={best_iou:.2f}, đồng thuận {best_cl['support_count']}/{best_cl['committee_size']})."
            if best_iou < spurious_iou_thresh and best_cl["consensus_label"] != cb["label"]:
                cvat_conf = float(cb["confidence"]) if cb.get("confidence") is not None else 0.5
                obj_score = round(0.65 * (1.0 - best_iou) + 0.35 * (1.0 - max(0.0, min(1.0, cvat_conf))), 4)
                suspected_spurious.append(
                    {
                        "error_type": "suspected_spurious",
                        "box_id": cb["box_id"],
                        "cvat_shape_id": cb["cvat_shape_id"],
                        "cvat_label": cb["raw_label"],
                        "xyxy": cb["xyxy"],
                        "best_critic_iou": round(best_iou, 3),
                        "objectlab_score": obj_score,
                        "severity": max(0.72, round(obj_score, 3)),
                        "reason": f"Chồng lấn rất thấp với Critic khác lớp (IoU={best_iou:.2f}) — nghi FP nền.",
                    }
                )
            else:
                localization_mismatches.append(
                    {
                        "error_type": "localization_mismatch",
                        "box_id": cb["box_id"],
                        "cvat_shape_id": cb["cvat_shape_id"],
                        "cvat_label": cb["raw_label"],
                        "xyxy": cb["xyxy"],
                        "suggested_xyxy": sug_xy,
                        "iou": round(eff_iou, 3),
                        "source": src,
                        "objectlab_score": round(max(0.0, 1.0 - eff_iou), 4),
                        "severity": round(1.0 - eff_iou, 3),
                        "reason": msg,
                    }
                )
            continue

        # Confirmed consistent box
        verified_ok.append(
            {
                "box_id": cb["box_id"],
                "cvat_label": cb["raw_label"],
                "xyxy": cb["xyxy"],
                "iou": round(best_iou, 3),
                "critic_confidence": best_cl["mean_confidence"],
                "support_ratio": best_cl["support_ratio"],
                "sam_box_mask_iou": sam_info["box_mask_iou"] if sam_info else None,
            }
        )

    # 4) Suspected Missed (FN candidates: high-confidence critic clusters unmatched by CVAT)
    suspected_missed: List[Dict[str, Any]] = []
    for cl in consensus:
        if cl["cluster_id"] in matched_cluster_ids:
            continue
        best_cvat_iou = max((box_iou(cl["xyxy"], cb["xyxy"]) for cb in norm_cvat), default=0.0)
        if best_cvat_iou >= 0.45:
            continue
        # Require either multi-critic agreement or strong single-critic confidence
        n_c = cl["committee_size"]
        passes = (
            (n_c >= 2 and cl["support_count"] >= 2 and cl["mean_confidence"] >= miss_conf_thresh * 0.85)
            or (cl["max_confidence"] >= max(miss_conf_thresh, 0.62 if n_c >= 2 else miss_conf_thresh))
        )
        if not passes:
            continue
        wbf_c = float(cl.get("wbf_confidence", cl["mean_confidence"]))
        obj_missed = round(0.60 * wbf_c + 0.40 * float(cl["max_confidence"]), 4)
        suspected_missed.append(
            {
                "error_type": "suspected_missed",
                "box_id": f"miss_{len(suspected_missed)}",
                "label": cl["consensus_label"],
                "xyxy": cl["xyxy"],
                "confidence": cl["mean_confidence"],
                "max_confidence": cl["max_confidence"],
                "wbf_confidence": wbf_c,
                "support_count": cl["support_count"],
                "committee_size": cl["committee_size"],
                "support_ratio": cl["support_ratio"],
                "supporting_critics": cl["supporting_critics"],
                "objectlab_score": obj_missed,
                "severity": round(0.55 * cl["max_confidence"] + 0.45 * cl["support_ratio"], 3),
                "reason": f"Nghi sót nhãn '{cl['consensus_label']}' (conf {cl['mean_confidence']:.2f}, {cl['support_count']}/{cl['committee_size']} Critic phát hiện).",
            }
        )

    suspected_missed.sort(key=lambda x: x["severity"], reverse=True)
    suspected_spurious.sort(key=lambda x: x["severity"], reverse=True)
    class_conflicts.sort(key=lambda x: x["severity"], reverse=True)
    localization_mismatches.sort(key=lambda x: x["severity"], reverse=True)

    n_total_issues = len(suspected_missed) + len(suspected_spurious) + len(class_conflicts) + len(localization_mismatches)
    denom = max(1, len(norm_cvat) + len(suspected_missed))
    issue_rate = min(1.0, n_total_issues / float(denom))

    # Combined Uncertainty U(x) for Active Mining Queue (Slide 13)
    uncertainty_u = round(min(1.0, 0.55 * issue_rate + 0.45 * committee_u), 4)
    # Interpretable Label Quality Score [0..100] and continuous ObjectLab image quality [0..100]
    if len(norm_cvat) == 0 and len(suspected_missed) == 0:
        label_quality_score = None
        objectlab_image_quality = None
        qa_verdict = "EMPTY_CLEAN_OR_MANUAL"
    elif len(norm_cvat) == 0 and len(suspected_missed) > 0:
        label_quality_score = 0.0
        soft_sum = sum(float(x.get("objectlab_score", 0.5)) for x in suspected_missed)
        objectlab_image_quality = round(max(0.0, 100.0 * (1.0 - min(1.0, soft_sum / float(denom)))), 1)
        qa_verdict = "UNLABELED_MISSING_OBJECTS"
    else:
        penalty = (
            1.00 * len(suspected_missed)
            + 0.90 * len(suspected_spurious)
            + 0.85 * len(class_conflicts)
            + 0.50 * len(localization_mismatches)
        )
        soft_penalty = (
            1.00 * sum(float(x.get("objectlab_score", 0.5)) for x in suspected_missed)
            + 0.90 * sum(float(x.get("objectlab_score", 0.5)) for x in suspected_spurious)
            + 0.85 * sum(float(x.get("objectlab_score", 0.5)) for x in class_conflicts)
            + 0.50 * sum(float(x.get("objectlab_score", 0.5)) for x in localization_mismatches)
        )
        label_quality_score = round(max(0.0, 100.0 * (1.0 - penalty / float(denom))), 1)
        objectlab_image_quality = round(max(0.0, 100.0 * (1.0 - soft_penalty / float(denom))), 1)
        if n_total_issues == 0:
            qa_verdict = "PASS_CONSISTENT"
        elif label_quality_score >= 75.0:
            qa_verdict = "MINOR_REVIEW"
        else:
            qa_verdict = "PRIORITY_QA_REVIEW"

    return {
        "schema_version": "m31.v2.label_critic.v1",
        "image_id": image_id,
        "image_width": int(image_width),
        "image_height": int(image_height),
        "n_cvat_boxes": len(norm_cvat),
        "n_critic_consensus": len(consensus),
        "qa_verdict": qa_verdict,
        "label_quality_score": label_quality_score,
        "objectlab_image_quality": objectlab_image_quality,
        "uncertainty_u": uncertainty_u,
        "committee_disagreement": committee_u,
        "independence": independence,
        "qa_governance": policy,
        "tide_counts": {
            "suspected_missed": len(suspected_missed),
            "suspected_spurious": len(suspected_spurious),
            "class_conflict": len(class_conflicts),
            "localization_mismatch": len(localization_mismatches),
            "verified_ok": len(verified_ok),
            "unsupported_by_critic": len(unsupported_boxes),
        },
        "candidates": {
            "suspected_missed": suspected_missed,
            "suspected_spurious": suspected_spurious,
            "class_conflict": class_conflicts,
            "localization_mismatch": localization_mismatches,
        },
        "verified_ok": verified_ok,
        "unsupported_boxes": unsupported_boxes,
        "note": "Slide 14 QA Principle: All flagged items are review candidates only; human annotator/QA decides final ground truth on CVAT.",
    }


def flip_boxes_horizontal(boxes: Sequence[Dict[str, Any]], img_width: int) -> List[Dict[str, Any]]:
    """Mirror bounding boxes horizontally back into original image coordinates (W - x2, y1, W - x1, y2)."""
    w = float(max(1, int(img_width)))
    out: List[Dict[str, Any]] = []
    for b in boxes or []:
        xyxy = b.get("xyxy") or [0.0, 0.0, 0.0, 0.0]
        x1, y1, x2, y2 = float(xyxy[0]), float(xyxy[1]), float(xyxy[2]), float(xyxy[3])
        nx1 = round(max(0.0, min(w, w - x2)), 2)
        nx2 = round(max(0.0, min(w, w - x1)), 2)
        if nx2 <= nx1 or y2 <= y1:
            continue
        out.append({**b, "xyxy": [nx1, round(y1, 2), nx2, round(y2, 2)]})
    return out


def merge_flip_tta_detections(
    orig_boxes: Sequence[Dict[str, Any]],
    flipped_back_boxes: Sequence[Dict[str, Any]],
    *,
    iou_thr: float = 0.55,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Merge original & Horizontal-Flip TTA detections (CSD NeurIPS 2019 / Soft Teacher ICCV 2021 consistency).

    Boxes agreed across both orientations receive a stability boost and weighted geometry average;
    weak single-view detections are attenuated to suppress critic false positives.
    """
    orig = list(orig_boxes or [])
    flipped = list(flipped_back_boxes or [])
    used_flip: Set[int] = set()
    merged: List[Dict[str, Any]] = []
    consistent_count = 0

    for ob in orig:
        best_j = -1
        best_iou = 0.0
        for j, fb in enumerate(flipped):
            if j in used_flip:
                continue
            if ob.get("class_canonical") != fb.get("class_canonical"):
                continue
            ov = box_iou(ob["xyxy"], fb["xyxy"])
            if ov >= iou_thr and ov > best_iou:
                best_iou = ov
                best_j = j
        c1 = float(ob.get("confidence", 0.5))
        if best_j >= 0:
            used_flip.add(best_j)
            fb = flipped[best_j]
            c2 = float(fb.get("confidence", 0.5))
            w1 = max(1e-4, c1)
            w2 = max(1e-4, c2)
            ax = [
                round((ob["xyxy"][k] * w1 + fb["xyxy"][k] * w2) / (w1 + w2), 2)
                for k in range(4)
            ]
            consistent_count += 1
            merged.append({
                **ob,
                "xyxy": ax,
                "confidence": round(min(1.0, 0.5 * (c1 + c2) + 0.04 * best_iou), 4),
                "flip_consistent": True,
                "tta_iou": round(best_iou, 3),
            })
        else:
            # Single-view detection: dampen low confidence so noise does not become a spurious critic complaint
            adj_c = c1 * (0.65 if c1 < 0.50 else 0.85)
            merged.append({
                **ob,
                "confidence": round(adj_c, 4),
                "flip_consistent": False,
                "tta_iou": 0.0,
            })

    stats = {
        "orig_count": len(orig),
        "flipped_count": len(flipped),
        "flip_consistent_count": consistent_count,
        "merged_count": len(merged),
        "tta_consistency_rate": round(consistent_count / max(1, len(orig)), 3),
    }
    return merged, stats
