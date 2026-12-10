"""Review uploaded boxes against image-conditioned reference detections.

The uploaded coordinates/classes/IDs are never replaced. Scores measure same-class,
one-to-one IoU agreement, NOT P(TP), ground truth or detector confidence. Suggested
edit units are reference-comparison proxies, NOT the CLC correction estimator.
No GT access, fitting, or CVAT writes. Even perfect agreement can repeat model errors.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment

from autocvat.services import ace_pipeline as PIPE
from autocvat.services import live_prelabel as LP
from autocvat.services import annotation_reference as REF
from m31_core.ace import ops_route as OR
from m31_core.guards import reject_ground_truth

METHOD = "annotation_reference_iou_v1"
SCORE_KIND = "reference_agreement"
ASSESSMENT_VERSION = 3
WARNING = ("Điểm đối chiếu là mức khớp với dự đoán của model kiểm tra, không phải xác suất đúng. "
           "Model có thể bỏ sót hoặc sai giống nhãn gốc; đây là đề xuất thử nghiệm, cần người duyệt.")


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def settings(rt):
    cfg = rt.profile.get("annotation_review") or {}
    if cfg.get("enabled") is not True:
        return None
    raw = cfg.get("policy")
    if not isinstance(raw, str) or not raw:
        raise ValueError("Chưa cấu hình policy đối chiếu annotation")
    path = Path(raw)
    path = path if path.is_absolute() else rt.root / path
    policy = json.loads(path.read_text(encoding="utf-8"))
    if (policy.get("schema_version") != "m31.annotation.reference_policy.v1" or
            policy.get("score_kind") != SCORE_KIND or policy.get("validated") is not False or
            policy.get("status") != "experimental_unvalidated"):
        raise ValueError("Policy đối chiếu annotation không hợp lệ; không được tự nhận đã kiểm chứng")
    keys = ("pair_iou", "keep_geometry_iou", "keep_min_score", "drop_max_score", "full_min_keep_fraction", "hybrid_min_reusable_fraction")
    for k in keys:
        v = policy.get(k)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not 0 <= v <= 1:
            raise ValueError("Ngưỡng đối chiếu không hợp lệ: " + k)
    if not 0 < policy["pair_iou"] <= policy["keep_geometry_iou"] <= policy["keep_min_score"] <= 1:
        raise ValueError("Sai thứ tự ngưỡng IoU")
    if not policy["drop_max_score"] < policy["keep_min_score"]:
        raise ValueError("drop phải nhỏ hơn keep")
    for k in ("full_max_add_boxes", "full_max_edit_ratio", "manual_edit_to_redraw_ratio"):
        v = policy.get(k)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0:
            raise ValueError("Ngưỡng công sửa đối chiếu không hợp lệ: " + k)
    if policy["manual_edit_to_redraw_ratio"] <= 0:
        raise ValueError("manual_edit_to_redraw_ratio phải dương")
    return policy


def info(rt):
    try:
        policy = settings(rt)
        if policy is None:
            return {"status": "unavailable", "message": "Chưa bật đánh giá annotation bằng đối chiếu model."}
        reference = REF.status(rt)
        detector = PIPE.detector_status(rt) if reference is None else {'status':'ok'}
        return {"status": "ok" if detector["status"] == "ok" else "unavailable",
                "message": "XML/COCO/YOLO: đánh giá bằng đối chiếu model; không cần confidence/count gốc. " + WARNING,
                "method": METHOD, "score_kind": SCORE_KIND, "validated": False,
                "policy_sha256": _digest(policy), "detector": detector["status"]}
    except (ValueError, OSError, TypeError) as exc:
        return {"status": "unavailable", "message": str(exc)}


def _geometry(box, width, height):
    xy = box.get("xyxy")
    return (OR.valid_geometry(xy, width, height) and 0 <= xy[0] < xy[2] <= width and
            0 <= xy[1] < xy[3] <= height and not box.get("rotation", 0))


def assess(image, annotation, references, classes, config, reference_identity):
    """Pure one-to-one matching. No CLC scores/confidences are transferred to annotation."""
    reject_ground_truth(annotation)
    width, height = image["width"], image["height"]
    original = annotation["boxes"]
    critic_classes = set(reference_identity.get('supported_classes', classes))
    if len(original) > 2000 or len(references) > 1000:
        raise ValueError("Quá nhiều box để ghép đối chiếu (tối đa 2000 annotation / 1000 reference mỗi ảnh)")
    ids = [b.get("box_id") for b in original]
    if any(not isinstance(i, str) or not i for i in ids) or len(ids) != len(set(ids)):
        raise ValueError("Annotation có box_id thiếu hoặc trùng")
    usable = [i for i, b in enumerate(original) if b.get("class_name") in classes and b.get('class_name') in critic_classes and _geometry(b, width, height)]
    refs = [b for b in references if b.get("class_name") in classes and _geometry(b, width, height)]
    if len(refs) != len(references):
        raise ValueError("Detector đối chiếu xuất lớp/toạ độ ngoài phạm vi")
    overlaps = LP.iou_matrix([original[i]["xyxy"] for i in usable], [r["xyxy"] for r in refs])
    assignments = {}
    if overlaps.size:
        valid = overlaps >= config["pair_iou"]
        same = np.array([[original[i]["class_name"] == r["class_name"] for r in refs] for i in usable])
        # Maximize cardinality first, then IoU (small same-class tie preference).
        reward = valid * (min(overlaps.shape) + 2 + overlaps + 0.01 * same)
        aa, rr = linear_sum_assignment(-reward)
        assignments = {usable[a]: (int(r), float(overlaps[a, r])) for a, r in zip(aa, rr) if valid[a, r]}
    matched_refs = {r for r, _ in assignments.values()}
    counts = dict.fromkeys(("keep", "delete", "relabel", "resize", "both"), 0)
    scored, pairs = [], []
    for index, b in enumerate(original):
        hints, reason, score, ref_index, iou = [], [], None, None, None
        if not _geometry(b, width, height):
            reason = ["unsupported_rotation" if b.get("rotation", 0) else "invalid_geometry"]
        elif b.get("class_name") not in classes:
            reason = ["unsupported_class"]
        elif b.get('class_name') not in critic_classes:
            reason = ['critic_class_uncovered']
        elif index in assignments:
            ref_index, iou = assignments[index]
            same_class = b["class_name"] == refs[ref_index]["class_name"]
            score = iou if same_class else 0.0
            needs_resize = iou < config["keep_geometry_iou"]
            kind = ("both" if needs_resize else "relabel") if not same_class else ("resize" if needs_resize else "keep")
            counts[kind] += 1
            if not same_class:
                hints.append({"type": "class_conflict"}); reason.append("reference_class_conflict")
            if needs_resize:
                hints.append({"type": "localization_mismatch"}); reason.append("reference_geometry")
            if not reason:
                reason = ["reference_match"]
            pairs.append({"box_id": b["box_id"], "reference_index": ref_index, "iou": iou, "suggested_edit": kind})
        elif refs:
            # No model match is evidence to review, not a confirmed false object.
            score = 0.0
            counts["delete"] += 1
            row = overlaps[usable.index(index)]
            duplicate = any(row[j] >= config["keep_min_score"] and j in matched_refs and
                            b["class_name"] == refs[j]["class_name"] for j in range(len(refs)))
            reason = ["reference_duplicate" if duplicate else "reference_unconfirmed"]
            if duplicate:
                hints.append({"type": "suspected_duplicate"})
        else:
            reason = ["reference_empty"]
        scored.append({"box_id": b["box_id"], "class_name": b.get("class_name") or b.get("label_raw"),
                       "xyxy": b.get("xyxy"), "conf": b.get("confidence"), "p_tp": None,
                       "box_score": score, "score_kind": SCORE_KIND, "review_hints": hints,
                       "assessment_reasons": reason, "reference_index": ref_index, "reference_iou": iou,
                       "rotation": b.get("rotation", 0), "assessment_supported": index in usable})
    uncovered = [b for b in original if b.get('class_name') in classes and b.get('class_name') not in critic_classes and _geometry(b,width,height)]
    covered_by_unscored = set()
    if uncovered and refs:
        cov=LP.iou_matrix([b['xyxy'] for b in uncovered],[r['xyxy'] for r in refs])
        covered_by_unscored={j for j in range(len(refs)) if (cov[:,j]>=config['pair_iou']).any()}
    missing = [{"candidate_id": f"reference:{j}", "xyxy": list(r["xyxy"]), "class_name": r["class_name"],
                "source_score": r.get("conf"), "state": "unconfirmed", "source": METHOD,
                "note": "Vùng model đề xuất nhưng annotation chưa có; chưa xác nhận, không phải GT."}
               for j, r in enumerate(refs) if j not in matched_refs and j not in covered_by_unscored]
    d, r, s, both, add = (counts["delete"], counts["relabel"], counts["resize"], counts["both"], len(missing))
    values = {"delete_boxes": d, "edited_boxes": r+s+both, "relabel_operations": r+both,
              "resize_operations": s+both, "both_boxes": both, "add_boxes": add,
              "visible_edit_units": d+r+s+2*both, "total_edit_units": d+r+s+2*both+add}
    coverage = len(usable) == len(original)
    component = "available" if coverage else "partial"
    correction = {"schema_version": "m31.annotation.reference_edits.v1", "status": component,
                  "estimation_kind": "reference_edit_proxy", "reason": WARNING,
                  "estimates": values if refs else dict.fromkeys(values),
                  "component_status": {k: component if refs else "unavailable" for k in values},
                  "interval": None, "interval_status": "not_supported", "source": reference_identity}
    policy = {"schema_version": OR.POLICY_SCHEMA, "status": "experimental_unvalidated", "validated": False,
              "score_kind": SCORE_KIND,
              "binds": {"estimator_id": METHOD, "clc_params_sha256": None,
                        "checkpoint_sha256": reference_identity["checkpoint_sha256"],
                        "round_id": reference_identity.get("round_id"), "correction_artifact_id": None},
              "box": {"keep_min_score": config["keep_min_score"], "drop_max_score": config["drop_max_score"],
                      "review_hint_types": list(OR.SERIOUS_HINTS)},
              "full": {"min_keep_fraction": config["full_min_keep_fraction"],
                       "max_add_boxes": config["full_max_add_boxes"],
                       "max_total_edit_units": config["full_max_edit_ratio"] * max(1,len(refs))},
              "manual": {"min_edit_to_redraw_ratio": config["manual_edit_to_redraw_ratio"]},
              "reference_policy_sha256": _digest(config), "provenance": config["provenance"]}
    policy["policy_id"] = OR.policy_id_of(policy)
    OR.verify_policy(policy)
    scores = [b["box_score"] for b in scored if b["box_score"] is not None]
    score_row = {"quality_score": 100*sum(scores)/len(scores) if scores else None, "score_kind": SCORE_KIND}
    status = "ok" if refs else "unavailable"
    decision = OR.decide(image_id=image["image_id"], score_status=status, score_row=score_row if refs else None,
                         ace={"boxes":scored}, correction=correction, policy=policy, classes=classes,
                         width=width, height=height, allow_unscored_send=True,
                         binding_errors=[] if refs else ["Model không có detection đối chiếu; chưa kết luận annotation đúng hay sai."])
    by_id = {b["box_id"]:b for b in scored}
    for b in decision["boxes"]:
        extra = by_id[b["box_id"]]
        b.update({k:extra[k] for k in ("assessment_reasons","reference_index","reference_iou","assessment_supported")})
        b["reference_class_name"] = refs[extra["reference_index"]]["class_name"] if extra["reference_index"] is not None else None
        b["reason_codes"] += extra["assessment_reasons"]
        action = "unknown" if 'critic_class_uncovered' in extra['assessment_reasons'] else "unsupported" if not extra["assessment_supported"] else "unknown"
        suggestion = None
        if extra["reference_index"] is not None:
            target = refs[extra["reference_index"]]
            relabel = "reference_class_conflict" in extra["assessment_reasons"]
            resize = "reference_geometry" in extra["assessment_reasons"]
            action = "relabel_resize" if relabel and resize else "relabel" if relabel else "resize" if resize else "keep"
            suggestion = {"class_name": target["class_name"] if relabel else b["class_name"],
                          "xyxy": list(target["xyxy"] if resize else b["xyxy"])}
            if relabel or resize:
                b["decision"] = "review"  # low class agreement does NOT mean discard useful geometry
        elif "reference_duplicate" in extra["assessment_reasons"]:
            action = "review_duplicate"
        elif "reference_unconfirmed" in extra["assessment_reasons"]:
            action = "review_delete"
        b.update(suggested_action=action, suggested_edit=suggestion,
                 geometry_score=extra["reference_iou"], requires_edit_review=action in ("relabel", "resize", "relabel_resize"))
    # Reference routing uses reusable locations, separately from same-class box score.
    # Edit units are not measured time: 30 relabels must not imply 30 redraws.
    reusable = [b["box_id"] for b in decision["boxes"] if b.get("reference_index") is not None]
    fraction = len(reusable) / max(len(usable), len(refs), 1)
    if refs and original:
        if decision["route"] != "Full" or not reference_identity.get('full_auto_allowed', False):
            hybrid = bool(reusable) and fraction >= config["hybrid_min_reusable_fraction"]
            decision.update(route="Hybrid" if hybrid else "Manual", route_vi=OR.ROUTE_VI["Hybrid" if hybrid else "Manual"])
            decision["reasons"] = [{"code": "REUSABLE_GEOMETRY" if hybrid else "LOW_REUSABLE_GEOMETRY",
                "text": "Giữ tọa độ có đối chứng; duyệt riêng đổi lớp/chỉnh vị trí." if hybrid else
                        "Ít box có vị trí tái sử dụng theo model; cần kiểm tra đầy đủ trước khi vẽ tay.",
                "value": fraction, "limit": config["hybrid_min_reusable_fraction"]}]
            decision["recommendation"] = {"status": "suggested", "text": decision["route_vi"],
                "why": decision["reasons"][0]["text"]}
            if hybrid and len(reusable)==len(original):
                decision['reasons'].append({'code':'QUALITY_UNVALIDATED','text':'Model đồng thuận chưa chứng minh nhãn đúng; cần duyệt trước khi chọn Full.'})
        decision["draft"]["Hybrid"] = reusable
    if original and not usable:
        decision.update(route=None, auto_blocked=True, recommendation={'status':'none','why':'Model kiểm tra chưa bao phủ lớp của các box này.'})
        decision['draft']['Hybrid']=[]
    decision["image"].update(n_review=sum(b["decision"] == "review" for b in decision["boxes"]),
                             n_exclude=sum(b["decision"] == "exclude" for b in decision["boxes"]),
                             n_reusable=len(reusable), reusable_fraction=fraction)
    decision['image']['n_scored']=sum(b.get('box_score') is not None for b in decision['boxes'])
    decision["repair_review_version"] = ASSESSMENT_VERSION
    decision["routing_basis"] = {"rule": "reusable_geometry_v2", "min_fraction": config["hybrid_min_reusable_fraction"],
                                  "note": "Ngưỡng kỹ thuật thử nghiệm, chưa được kiểm chứng bằng thời gian sửa thực tế."}
    decision["assessment_warning"] = WARNING
    decision["estimates"].update(basis="annotation_original_vs_reference", estimation_kind="reference_edit_proxy",
                                  label="Thao tác gợi ý khi đối chiếu model (không phải công sửa đã kiểm chứng)")
    return {"prediction": [{"box_id":b["box_id"], "class_name":b["class_name"], "xyxy":b["xyxy"],
                            "conf":b.get("confidence"), "pre_nms_count":None} for b in original],
            "score":score_row, "correction":correction, "decision":decision,
            "reference_prediction":references, "missing_candidates":missing,
            "assessment": {"method":METHOD, "score_kind":SCORE_KIND, "validated":False,
                           "reference":reference_identity, "policy_id":policy["policy_id"],
                           "n_supported_boxes":len(usable), "n_original_boxes":len(original),
                           "matches":pairs, "note":WARNING}}


def process(rt, image, annotation, data, *, cache_path=None, loader=None):
    """Run/cache the reference pass; never turn reference CLC scores into annotation scores."""
    cfg = settings(rt)
    if cfg is None:
        return None
    original_digest = _digest(annotation)
    reference = REF.status(rt)
    det = PIPE.detector_status(rt) if reference is None else {'status':'ok','sha256':reference['sha256']}
    if det["status"] != "ok":
        raise ValueError(det["message"])
    signature = _digest({"image_sha256":LP.sha256_bytes(data), "checkpoint_sha256":det["sha256"],
                         "reference_detector":reference,
                         "inference_config":rt.manifest.get("inference_config"),
                         "mapping":rt.manifest.get("extensions",{}).get("p1",{}).get("detector_class_mapping"),
                         "extractor_version":LP.EXTRACTOR_VERSION,
                         "pipeline_sha256":LP._sha_file(Path(PIPE.__file__)),
                         "detector_code_sha256":LP._sha_file(Path(LP.__file__))})
    cached = None
    if cache_path and cache_path.is_file():
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        if cached.get("signature") != signature:
            cached = None
    if cached is None:
        import cv2
        decoded = cv2.imdecode(np.frombuffer(data,dtype=np.uint8),cv2.IMREAD_COLOR)
        if decoded is None or decoded.shape[:2] != (image["height"],image["width"]):
            raise ValueError("Ảnh không giải mã được hoặc sai kích thước")
        ref = REF.run(reference, decoded, loader=loader) if reference else PIPE.prelabel_and_route(rt,data,decoded,image["image_id"],loader=loader)
        if not reference and ref["stages"]["prelabel"]["status"] not in ("ok","no_detection"):
            raise ValueError(ref["stages"]["prelabel"]["message"])
        cached = {"signature":signature, "prediction":ref["prediction"], "model":ref["model"]}
        if cache_path:
            cache_path.parent.mkdir(parents=True,exist_ok=True)
            temp = cache_path.with_suffix('.tmp')
            temp.write_text(json.dumps(cached,ensure_ascii=False,allow_nan=False),encoding='utf-8')
            temp.replace(cache_path)
    identity = {"checkpoint_sha256":det["sha256"], "round_id":rt.manifest.get("round_id"),
                "full_auto_allowed":False, "different_profile_checkpoint":bool(reference),
                "supported_classes": reference['supported_classes'] if reference else rt.manifest['class_names'],
                "source_identity_known":False, "independent_accuracy_validated":False,
                "inference_config":rt.manifest.get("inference_config"), "image_sha256":LP.sha256_bytes(data),
                "cache_signature":signature, "reference_is_ground_truth":False}
    result = assess(image,annotation,cached["prediction"],rt.manifest["class_names"],cfg,identity)
    assert _digest(annotation) == original_digest, "Original annotation mutated"
    stages = PIPE.stages_blank()
    stages["input"] = PIPE._stage("ok",f"Đã nhận nguyên {len(annotation['boxes'])} box của người dùng.")
    stages["prelabel"] = PIPE._stage("not_applicable","Giữ annotation gốc; detector chỉ làm đối chứng, không thay box.")
    supported = bool(cached["prediction"])
    stages["scoring"] = PIPE._stage("ok" if supported else "unsupported",
        "Đã tính điểm đối chiếu cho annotation gốc. " + WARNING if supported else
        "Model không có detection để đối chiếu; chưa có điểm hoặc đề xuất tự động.",method=METHOD)
    stages["routing"] = PIPE._stage("ok" if result["decision"]["route"] else "blocked",
        f"Đề xuất {result['decision']['route']} theo đối chiếu thử nghiệm." if result["decision"]["route"] else
        "Chưa có đề xuất tự động; không coi annotation là sai.")
    stages["n_boxes"] = len(annotation["boxes"])
    return {**result,"image_id":image["image_id"],"image_width":image["width"],"image_height":image["height"],
            "stages":stages,"outcome":"ANNOTATION_REVIEWED" if supported else "ANNOTATION_REFERENCE_EMPTY",
            "scorer":{"estimator_id":METHOD,"score_kind":SCORE_KIND,"clc_params_sha256":None,
                      "calibration_status":"not_applicable","validated":False}}
