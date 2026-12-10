"""Operational routing of one pre-label: Full / Hybrid / Manual (m31.ace.ops_route.v1).

This is NOT the locked ACE `route_proxy` (effort_policy 9630a97df923). route_proxy says how hard to
review an image, from expected_fp only. The operational route says how much of the pre-label to
reuse in CVAT:

  Full    send every valid box of the pre-label (user still reviews; not auto-accept)
  Hybrid  send only the boxes the policy keeps; mid boxes wait in "Cần xem lại" (not sent by default)
  Manual  send no prediction; the user draws on the frame

Inputs, all produced without GT: the PAL score row (CLC p_tp, uncalibrated), the ACE block (review
hints), and the correction estimator result (expected T-04 edit units on the ORIGINAL pre-label).
Box conf from the detector is never used as p_tp. expected_fp is never shown as total effort.

Rules and thresholds live in an ops policy JSON (m31.ace.ops_route_policy.v1, status
experimental_unvalidated). tools/ace_ops_policy.py chooses them on Calib (development data).
"""
import hashlib
import json
import math
from typing import Any, Dict, List, Mapping, Optional, Sequence

POLICY_SCHEMA = "m31.ace.ops_route_policy.v1"
OUTPUT_SCHEMA = "m31.ace.ops_route.v1"
ROUTES = ("Full", "Hybrid", "Manual")
ROUTE_VI = {"Full": "Full: dùng toàn bộ pre-label", "Hybrid": "Hybrid: chỉ dùng box đáng giữ",
            "Manual": "Manual: không dùng pre-label"}
DECISIONS = ("keep", "review", "exclude")
DECISION_VI = {"keep": "Giữ (gửi)", "review": "Cần xem lại (mặc định không gửi)", "exclude": "Không đưa vào bản nháp"}
SERIOUS_HINTS = ("suspected_duplicate", "class_conflict", "localization_mismatch")
EST_KEYS = ("delete_boxes", "edited_boxes", "relabel_operations", "resize_operations", "both_boxes",
            "add_boxes", "visible_edit_units", "total_edit_units")

REASON_VI = {
    "SCORER_UNAVAILABLE": "Chưa chấm được (thiếu đầu vào hợp lệ cho bộ chấm), nên chưa có đề xuất tự động. Đây không phải kết luận ảnh kém.",
    "NO_DETECTION": "Ảnh không có detection. Không coi là ảnh sạch: có thể có vật bị bỏ sót, cần vẽ tay.",
    "NO_KEEP_BOX": "Không còn box nào đạt ngưỡng giữ.",
    "EDIT_NOT_CHEAPER": "Công sửa ước lượng không thấp hơn công vẽ lại ước lượng (cùng đơn vị edit-unit).",
    "ESTIMATOR_INCOMPLETE": "Bộ ước lượng công sửa thiếu thành phần (tổng hoặc phần thêm); không đủ căn cứ cho Full.",
    "HAS_EXCLUDED_BOX": "Có box bị loại khỏi bản nháp (điểm thấp, hình học không hợp lệ hoặc lớp ngoài phạm vi).",
    "KEEP_FRACTION_LOW": "Tỷ lệ box đạt ngưỡng giữ thấp hơn mức của Full.",
    "TOTAL_EFFORT_HIGH": "Tổng công sửa ước lượng cao hơn mức của Full.",
    "ADD_HIGH": "Số box cần thêm (bỏ sót) ước lượng cao hơn mức của Full.",
    "SERIOUS_HINT": "Có box nghi trùng, xung đột lớp hoặc lệch vị trí chưa giải quyết.",
    "FULL_OK": "Đạt mọi điều kiện của Full theo policy.",
    "FULL_WITH_REVIEW_BOXES": "Vẫn Full vì tỷ lệ giữ đạt mức và không có box bị loại; các box 'cần xem lại' vẫn được gửi, hãy kiểm tra chúng trong CVAT.",
    "HYBRID_OK": "Có tập box đủ tốt để giữ; chỉ gửi tập này.",
    "POLICY_EXPERIMENTAL": "Policy thử nghiệm, chưa kiểm chứng độc lập: chỉ là đề xuất, luôn cần người dùng xác nhận.",
}
BOX_REASON_VI = {
    "invalid_geometry": "Hình học không hợp lệ (không gửi vào CVAT)",
    "unsupported_class": "Lớp ngoài phạm vi detector/CLC",
    "no_score": "Chưa có p_tp",
    "low_p_tp": "p_tp ≤ ngưỡng đề nghị loại",
    "mid_p_tp": "p_tp ở vùng cần xem lại",
    "high_p_tp": "p_tp ≥ ngưỡng giữ",
}


class OpsPolicyError(ValueError):
    pass


def policy_id_of(policy: Mapping[str, Any]) -> str:
    body = {k: v for k, v in policy.items() if k != "policy_id"}
    text = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _num(v: Any) -> bool:
    return not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v)


def verify_policy(policy: Mapping[str, Any]) -> None:
    if not isinstance(policy, Mapping) or policy.get("schema_version") != POLICY_SCHEMA:
        raise OpsPolicyError("Sai schema ops policy")
    if policy.get("policy_id") != policy_id_of(policy):
        raise OpsPolicyError("policy_id không khớp nội dung")
    if policy.get("validated") is not False and policy.get("status") != "validated_independent":
        raise OpsPolicyError("Policy chưa kiểm chứng phải khai báo validated=false")
    box, full, manual = policy.get("box", {}), policy.get("full", {}), policy.get("manual", {})
    kind = policy.get("score_kind", "p_tp_clc")
    if kind not in ("p_tp_clc", "reference_agreement"):
        raise OpsPolicyError("Loại điểm policy không hỗ trợ")
    k, d = ((box.get("keep_min_score"), box.get("drop_max_score")) if kind == "reference_agreement" else
            (box.get("keep_min_p_tp"), box.get("drop_max_p_tp")))
    if not (_num(k) and _num(d) and 0 <= d < k <= 1):
        raise OpsPolicyError("Cần 0 ≤ drop_max_p_tp < keep_min_p_tp ≤ 1")
    if not set(box.get("review_hint_types", [])) <= set(SERIOUS_HINTS):
        raise OpsPolicyError("review_hint_types lạ")
    for key in ("min_keep_fraction", "max_total_edit_units", "max_add_boxes"):
        if not _num(full.get(key)) or full[key] < 0:
            raise OpsPolicyError("Thiếu/không hợp lệ full." + key)
    if full["min_keep_fraction"] > 1:
        raise OpsPolicyError("full.min_keep_fraction > 1")
    if not _num(manual.get("min_edit_to_redraw_ratio")) or manual["min_edit_to_redraw_ratio"] <= 0:
        raise OpsPolicyError("Thiếu manual.min_edit_to_redraw_ratio")
    for key in ("estimator_id", "clc_params_sha256", "checkpoint_sha256", "round_id", "correction_artifact_id"):
        if key not in policy.get("binds", {}):
            raise OpsPolicyError("Thiếu binds." + key)


def check_binding(policy: Mapping[str, Any], *, estimator_id: str, clc_sha: str, checkpoint_sha: str,
                  round_id: Any, correction_artifact_id: Optional[str]) -> List[str]:
    b = policy["binds"]
    errs = []
    if b["estimator_id"] != estimator_id: errs.append("estimator_id của CLC khác policy vận hành")
    if b["clc_params_sha256"] != clc_sha: errs.append("CLC khác policy vận hành")
    if b["checkpoint_sha256"] != checkpoint_sha: errs.append("checkpoint khác policy vận hành")
    if b["round_id"] != round_id: errs.append("round khác policy vận hành")
    if b["correction_artifact_id"] != correction_artifact_id:
        errs.append("correction estimator khác artifact mà policy vận hành đã dùng để chọn ngưỡng")
    return errs


def valid_geometry(xyxy: Any, width: Optional[int], height: Optional[int]) -> bool:
    if not isinstance(xyxy, (list, tuple)) or len(xyxy) != 4 or not all(_num(v) for v in xyxy):
        return False
    x1, y1, x2, y2 = map(float, xyxy)
    if x1 >= x2 or y1 >= y2:
        return False
    if _num(width) and _num(height):
        cx1, cy1, cx2, cy2 = max(0.0, x1), max(0.0, y1), min(float(width), x2), min(float(height), y2)
        if cx1 >= cx2 or cy1 >= cy2:
            return False
    return True


def box_decision(box: Mapping[str, Any], policy: Mapping[str, Any], *, supported: bool,
                 width: Optional[int], height: Optional[int]) -> Dict[str, Any]:
    bp = policy["box"]
    kind = policy.get("score_kind", "p_tp_clc")
    p = box.get("box_score") if kind == "reference_agreement" else box.get("p_tp")
    keep = bp["keep_min_score"] if kind == "reference_agreement" else bp["keep_min_p_tp"]
    drop = bp["drop_max_score"] if kind == "reference_agreement" else bp["drop_max_p_tp"]
    hints = [h["type"] for h in box.get("review_hints") or [] if isinstance(h, Mapping) and "type" in h]
    serious = [h for h in hints if h in bp.get("review_hint_types", SERIOUS_HINTS)]
    reasons: List[str] = []
    if not valid_geometry(box.get("xyxy"), width, height) or "invalid_geometry" in box.get("assessment_reasons", []):
        decision, reasons = "exclude", ["invalid_geometry"]
    elif box.get("rotation", 0):
        decision, reasons = "exclude", ["unsupported_rotation"]
    elif not supported:
        decision, reasons = "exclude", ["unsupported_class"]
    elif not _num(p) or not 0 <= p <= 1:
        decision, reasons = "review", ["no_score"]
    elif p <= drop:
        decision, reasons = "exclude", ["low_p_tp"]
    elif serious:
        decision, reasons = "review", ["hint:" + h for h in serious]
    elif p >= keep:
        decision, reasons = "keep", ["high_p_tp"]
    else:
        decision, reasons = "review", ["mid_p_tp"]
    if kind == "reference_agreement":
        reasons = [{"high_p_tp": "high_reference_score", "mid_p_tp": "mid_reference_score",
                    "low_p_tp": "low_reference_score"}.get(r, r) for r in reasons]
    return {"box_id": box.get("box_id"), "class_name": box.get("class_name"), "xyxy": list(box.get("xyxy") or []),
            "conf": box.get("conf"), "p_tp": p if kind == "p_tp_clc" and _num(p) else None,
            "box_score": p if _num(p) and 0 <= p <= 1 else None, "score_kind": kind,
            "calibration_status": "uncalibrated" if kind == "p_tp_clc" else "not_applicable",
            "hints": hints, "decision": decision, "reason_codes": reasons,
            "reason_vi": "; ".join(BOX_REASON_VI.get(r, r.replace("hint:", "Gợi ý: ")) for r in reasons)}


def _reason(code: str, **extra) -> Dict[str, Any]:
    return {"code": code, "text": REASON_VI[code], **extra}


def decide(*, image_id: str, score_status: str, score_row: Optional[Mapping[str, Any]], ace: Optional[Mapping[str, Any]],
           correction: Optional[Mapping[str, Any]], policy: Mapping[str, Any], classes: Sequence[str],
           width: Optional[int] = None, height: Optional[int] = None,
           binding_errors: Sequence[str] = (), allow_unscored_send: bool = False) -> Dict[str, Any]:
    """One image -> suggested operational route, per-box decisions and the draft each route would send.
    score_status: 'ok' | 'no_detection' | 'unavailable' | 'failed' | 'missing' (from the scorer).

    When the image could not be scored there is NO recommendation: route is None (never 'Manual', which
    would read as a quality verdict). The user may still choose Manual (sends nothing) and, only when
    allow_unscored_send (the user's own uploaded annotation), choose Full/Hybrid by hand with a reason.
    Unscored detector predictions are never sendable."""
    supported = set(classes)
    boxes_in = list((ace or {}).get("boxes") or [])
    boxes = [box_decision(b, policy, supported=b.get("class_name") in supported, width=width, height=height)
             for b in boxes_in]
    n = len(boxes)
    count = {d: sum(b["decision"] == d for b in boxes) for d in DECISIONS}
    n_valid = sum("invalid_geometry" not in b["reason_codes"] for b in boxes)
    keep_fraction = count["keep"] / n if n else None
    corr = correction or {}
    est = {k: (corr.get("estimates") or {}).get(k) for k in EST_KEYS}
    comp = corr.get("component_status") or {}
    total, add, delete = est["total_edit_units"], est["add_boxes"], est["delete_boxes"]
    total_ok = total is not None and comp.get("total_edit_units") == "available"
    add_ok = add is not None and comp.get("add_boxes") == "available"
    redraw = None
    if add_ok and delete is not None and comp.get("delete_boxes") == "available":
        redraw = max(0.0, n_valid - delete) + add   # expected GT objects ~ boxes that survive + missed ones
    ratio = total / redraw if (total_ok and redraw and redraw > 0) else None
    full_p, man_p = policy["full"], policy["manual"]
    reasons: List[Dict[str, Any]] = []
    score_kind = policy.get("score_kind", "p_tp_clc")
    scored = (score_status in ("ok", "no_detection") and score_row is not None and not binding_errors and
              score_row.get("score_kind", "p_tp_clc") == score_kind)
    blocked = False
    if not scored:
        route, blocked = None, True
        reasons.append(_reason("SCORER_UNAVAILABLE", detail=list(binding_errors) or [score_status]))
    elif score_status == "no_detection" or n == 0:
        route = "Manual"; reasons.append(_reason("NO_DETECTION"))
    elif count["keep"] == 0:
        route = "Manual"; reasons.append(_reason("NO_KEEP_BOX"))
    elif ratio is not None and ratio >= man_p["min_edit_to_redraw_ratio"]:
        route = "Manual"; reasons.append(_reason("EDIT_NOT_CHEAPER", ratio=ratio))
    else:
        fails = []
        if not (total_ok and add_ok): fails.append(_reason("ESTIMATOR_INCOMPLETE"))
        if count["exclude"]: fails.append(_reason("HAS_EXCLUDED_BOX", n=count["exclude"]))
        if keep_fraction is not None and keep_fraction < full_p["min_keep_fraction"]:
            fails.append(_reason("KEEP_FRACTION_LOW", value=keep_fraction, limit=full_p["min_keep_fraction"]))
        if total_ok and total > full_p["max_total_edit_units"]:
            fails.append(_reason("TOTAL_EFFORT_HIGH", value=total, limit=full_p["max_total_edit_units"]))
        if add_ok and add > full_p["max_add_boxes"]:
            fails.append(_reason("ADD_HIGH", value=add, limit=full_p["max_add_boxes"]))
        if any(any(r.startswith("hint:") for r in b["reason_codes"]) for b in boxes):
            fails.append(_reason("SERIOUS_HINT"))
        if fails:
            route = "Hybrid"; reasons += [_reason("HYBRID_OK")] + fails
        else:
            route = "Full"
            reasons.append(_reason("FULL_WITH_REVIEW_BOXES", n=count["review"]) if count["review"] else _reason("FULL_OK"))
    if not policy.get("validated", False) and not blocked:
        reasons.append(_reason("POLICY_EXPERIMENTAL"))
    sendable = [b["box_id"] for b in boxes if "invalid_geometry" not in b["reason_codes"] and "unsupported_rotation" not in b["reason_codes"]
                and "unsupported_class" not in b["reason_codes"]]
    draft = {"Full": sendable, "Hybrid": [b["box_id"] for b in boxes if b["decision"] == "keep"], "Manual": []}
    send_ok = bool(sendable) and (not blocked or allow_unscored_send)
    allowed = {"Full": send_ok, "Hybrid": send_ok, "Manual": True}
    return {
        "schema_version": OUTPUT_SCHEMA, "image_id": image_id,
        "policy": {"policy_id": policy["policy_id"], "status": policy.get("status"), "validated": bool(policy.get("validated", False)),
                   "label": "Policy thử nghiệm / chưa kiểm chứng" if not policy.get("validated", False) else "Policy đã kiểm chứng"},
        "scorer": {"status": score_status, "score_kind": score_kind,
                   "calibration_status": "uncalibrated" if score_kind == "p_tp_clc" else "not_applicable",
                   "note": ("p_tp từ CLC (chưa hiệu chỉnh), không phải confidence detector" if score_kind == "p_tp_clc" else
                            "Điểm đối chiếu: IoU cùng lớp, ghép 1-1 với model kiểm tra; không phải p_tp hay xác suất đúng")},
        "image": {"quality_score": (score_row or {}).get("quality_score"),
                  "keep_fraction": keep_fraction,
                  "keep_fraction_label": "Tỷ lệ box đạt ngưỡng giữ (không phải tỷ lệ đúng thực tế)",
                  "n_boxes": n, "n_keep": count["keep"], "n_review": count["review"], "n_exclude": count["exclude"],
                  "n_invalid_geometry": n - n_valid},
        "estimates": {"basis": "pre_label_original", "label": "Công sửa ước lượng trên pre-label gốc (đơn vị edit-unit T-04)",
                      "status": corr.get("status", "unavailable"), "reason": corr.get("reason"),
                      "component_status": comp, "values": est,
                      "redraw_estimate": redraw, "edit_to_redraw_ratio": ratio,
                      "after_filter": None,
                      "after_filter_note": "Chưa có phương pháp chấm hợp lệ sau lọc: không trừ số box bị loại (loại box đúng có thể làm tăng số cần thêm)."},
        "route": route, "route_vi": ROUTE_VI[route] if route else "Chưa có đề xuất tự động",
        "recommendation": ({"status": "none", "text": "Chưa có đề xuất tự động",
                            "why": "Chưa chấm được nên không đề xuất Full/Hybrid/Manual. Bạn vẫn xem được box và tự chọn tuyến."}
                           if blocked else
                           {"status": "suggested", "text": ROUTE_VI[route],
                            "why": "Manual được đề xuất từ kết quả chấm hợp lệ." if route == "Manual" else None}),
        "reasons": reasons, "auto_blocked": blocked, "unscored_send_allowed": bool(blocked and allow_unscored_send),
        "allowed_routes": allowed, "draft": draft, "boxes": boxes,
        "route_proxy": {"value": (ace or {}).get("route_proxy"),
                        "note": "route_proxy (policy ACE đã khóa) chỉ là mức độ cần review theo expected_fp; khác tuyến vận hành ở đây."},
    }


def normalize_decision(decision: Dict[str, Any]) -> Dict[str, Any]:
    """Read a decision stored before route=None existed (old session): an unscored image was saved as
    route 'Manual' + auto_blocked. It is shown as 'no recommendation', and marked as legacy."""
    if decision.get("auto_blocked") and decision.get("route") == "Manual" and "recommendation" not in decision:
        decision = {**decision, "route": None, "route_vi": "Chưa có đề xuất tự động", "legacy_schema": True,
                    "recommendation": {"status": "none", "text": "Chưa có đề xuất tự động",
                                       "why": "Kết quả phiên cũ: ảnh chưa chấm được nên không có đề xuất (phiên cũ ghi là Manual)."}}
    return decision


def draft_for(decision: Mapping[str, Any], route: str, selected: Optional[Sequence[str]] = None, *, allow_empty_original: bool = False) -> List[str]:
    """Box ids that a confirmed route sends. Hybrid may take a user selection, limited to sendable boxes."""
    # Candidate-aware callers may keep zero ORIGINAL boxes, but must separately validate
    # a nonempty, explicitly approved candidate draft. Ordinary routes remain strict.
    if route not in ROUTES:
        raise OpsPolicyError("Tuyến không hợp lệ")
    if not decision["allowed_routes"].get(route):
        raise OpsPolicyError(f"Tuyến {route} không được phép cho ảnh này")
    if route == "Manual":
        return []
    sendable = set(decision["draft"]["Full"])
    if route == "Full":
        return list(decision["draft"]["Full"])
    chosen = list(decision["draft"]["Hybrid"] if selected is None else selected)
    bad = [i for i in chosen if i not in sendable]
    if bad:
        raise OpsPolicyError(f"Box không được phép gửi: {bad[:3]}")
    if not chosen and not allow_empty_original:
        raise OpsPolicyError("Tập box giữ rỗng: chuyển sang Manual")
    return list(dict.fromkeys(chosen))
