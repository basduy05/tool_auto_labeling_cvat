"""Full / Hybrid / Manual inside ACE Review (one decision source for badge, reasons, default kept set, preview,
draft, apply button, export and log).

The decision is m31_core.ace.ops_route.decide on the evaluation's own score row, ACE boxes and correction
estimate, with the profile's versioned ops policy. route_proxy (expected_fp) stays a technical detail.

Scores belong to the boxes that were scored. For an evaluation of a CVAT Job the scored boxes are the profile
detector's prediction for that image (S1 record or validated live record); they are compared with the Job's
rectangles (same label, every coordinate within 1 px). When the Job holds other boxes the scores do not
belong to them, so there is no recommendation (never a Manual verdict).

A draft only records the choice. It never writes to CVAT; removing stored pre-label shapes is the separate,
verified delete operation of ACE Review (preview, confirmation, GET verification, undo).
"""
import hashlib
import json
from typing import Any, Dict, List, Mapping, Optional

from m31_core.ace import ops_route as OR

ROUTES = OR.ROUTES


def _ar():
    from autocvat.services import ace_review as AR
    return AR


def coverage(mapping: Mapping[str, Any], boxes: List[Mapping[str, Any]], *, from_cvat: bool) -> Dict[str, Any]:
    """Do the scored boxes equal the annotation the user is looking at?"""
    n = len(boxes)
    if not from_cvat:
        return {"status": "prediction", "n_scored": n, "text": "Box đã chấm là prediction của detector profile cho ảnh này."}
    if not mapping:
        return {"status": "not_synced", "n_scored": n,
                "text": "Chưa đối chiếu với annotation trên Job: chưa biết điểm có thuộc đúng box trên CVAT không."}
    per = {b["box_id"]: mapping.get(b["box_id"]) or {} for b in boxes}
    mapped_ids = {str(m.get("current_shape_id") or m.get("shape_id")) for m in per.values()
                  if m.get("state") in ("mapped", "relabeled", "geometry_changed") and (m.get("current_shape_id") or m.get("shape_id"))}
    n_mapped = sum(1 for m in per.values() if m.get("state") == "mapped")
    n_missing = sum(1 for m in per.values() if m.get("state") in ("unmapped", "ambiguous", "label_missing"))
    shapes = mapping.get("_shapes") or {}
    foreign = [sid for sid, s in shapes.items() if s.get("type") == "rectangle" and sid not in mapped_ids]
    out = {"n_scored": n, "n_matched": n_mapped, "n_scored_not_on_cvat": n_missing, "n_cvat_without_score": len(foreign)}
    if n_missing == 0 and not foreign:
        return {**out, "status": "match", "text": f"Annotation trên Job trùng khớp {n_mapped}/{n} box đã chấm (cùng lớp, lệch ≤ 1 px)."}
    return {**out, "status": "mismatch",
            "text": f"Annotation trên Job khác box đã chấm: {n_missing} box đã chấm không có trên Job, "
                    f"{len(foreign)} box trên Job chưa có điểm. Điểm không thuộc các box này."}


def _decision_id(dec: Mapping[str, Any]) -> str:
    core = {"route": dec["route"], "boxes": [(b["box_id"], b["decision"], b["p_tp"]) for b in dec["boxes"]],
            "policy": dec["policy"]["policy_id"], "blocked": dec["auto_blocked"]}
    return hashlib.sha256(json.dumps(core, sort_keys=True, default=str).encode()).hexdigest()[:16]


def decision(store, eval_id: str, res: Mapping[str, Any], mapping: Mapping[str, Any], *, image_stale: bool) -> Dict[str, Any]:
    AR = _ar()
    from autocvat.services import ace_pipeline as PIPE
    req = AR._read_json(store.dir(eval_id) / "request.json")
    prov = AR._read_json(store.dir(eval_id) / "provenance.json")
    rt = AR.runtime_for(store.repo_root, req.get("profile"))
    from_cvat = bool(req.get("cvat"))
    score = res.get("score") or {}
    ace = score.get("ace") or {}
    boxes = ace.get("boxes") or []
    cov = coverage(mapping, boxes, from_cvat=from_cvat)
    block: List[str] = []
    if (prov.get("scorer") or {}).get("clc_params_sha256") not in (None, rt.clc_sha):
        block.append("lần đánh giá dùng bộ chấm khác bộ chấm hiện tại của profile")
    if cov["status"] in ("mismatch", "not_synced"):
        block.append(cov["text"])
    if image_stale:
        block.append("annotation đã được sửa trên CVAT sau khi chấm; kết quả cũ hết hiệu lực (box sửa/thêm chưa có điểm)")
    pol, pol_errs = PIPE._policy(rt)
    status = res.get("status") if res.get("status") in ("ok", "no_detection") else (res.get("status") or "missing")
    dec = OR.decide(image_id=res["image_id"], score_status=status, score_row=score or None, ace=ace,
                    correction=res.get("correction"), policy=pol, classes=rt.manifest.get("class_names") or [],
                    width=res.get("image_width"), height=res.get("image_height"),
                    binding_errors=block + (pol_errs if status in ("ok", "no_detection") else []))
    dec["route_proxy"].update(effort_proxy=ace.get("effort_proxy"),
                              effort_validated=bool(ace.get("effort_validated", False)))
    from autocvat.services import effort_level as EL
    dec['effort_label'] = EL.classify(res.get('correction'), available=status == 'ok' and not block)
    if res.get("status") not in ("ok", "no_detection"):
        why = "chưa chấm được ảnh này: " + ((res.get("error") or {}).get("message") or ", ".join(score.get("reasons") or []) or res.get("status", ""))
    elif pol_errs:
        why = "chưa có policy vận hành hợp lệ (" + "; ".join(pol_errs) + ")"
    else:
        why = "; ".join(block)
    if dec["route"] is None:
        dec["recommendation"]["why"] = ("Chưa có đề xuất tự động: " + why + ". Bạn vẫn xem được box; "
                                        "Full/Hybrid không mở được cho tới khi chấm lại hợp lệ, Manual không xóa gì trên CVAT.")
    dec["score_source"] = {**cov, "from_cvat": from_cvat,
                           "kind": "prediction của detector profile (S1/live), không phải annotation khác",
                           "stale": image_stale}
    dec["decision_id"] = _decision_id(dec)
    return dec


def draft_state(rv_image: Mapping[str, Any], dec: Mapping[str, Any], mapping: Mapping[str, Any]) -> Dict[str, Any]:
    saved = (rv_image or {}).get("ops_draft")
    default = {"route": dec["route"], "selected_box_ids": None, "override": False, "override_reason": None, "saved": False}
    if saved and saved.get("decision_id") != dec["decision_id"]:
        dr = {**default, "stale_draft": saved, "note": "Bản nháp cũ thuộc kết quả chấm trước; đã trở về đề xuất hiện tại."}
    elif saved:
        dr = {**saved, "saved": True}
    else:
        dr = default
    return {**dr, **_effect(dec, dr, mapping)}


def _effect(dec: Mapping[str, Any], dr: Mapping[str, Any], mapping: Mapping[str, Any]) -> Dict[str, Any]:
    route = dr.get("route")
    if route is None:
        sent: List[str] = []
    else:
        sent = OR.draft_for(dec, route, dr.get("selected_box_ids") if route == "Hybrid" else None)
    sent_set = set(sent)
    unused = [b["box_id"] for b in dec["boxes"] if b["box_id"] not in sent_set]
    # stored pre-label shapes whose origin is known (mapped one-to-one, unchanged since the baseline)
    deletable = [bid for bid in unused if (mapping.get(bid) or {}).get("state") == "mapped"]
    unknown = [bid for bid in unused if (mapping.get(bid) or {}).get("state") not in ("mapped", "deleted", None, "unmapped")]
    return {"sent_box_ids": sent, "n_sent": len(sent), "n_not_sent": len(unused), "unused_box_ids": unused,
            "cvat_delete_candidates": deletable, "cvat_unknown_origin": unknown,
            "cvat_effect": ("Bản nháp không ghi gì lên CVAT. " +
                            ("Box không dùng vẫn còn trên Job cho tới khi bạn chạy thao tác riêng “Xóa pre-label không dùng” "
                             "(xem trước đúng shape, xác nhận, kiểm tra lại, hoàn tác được). Nhãn người dùng vẽ, tracks, tags "
                             "và shape không rõ nguồn gốc không bao giờ bị xóa." if mapping else
                             "Ảnh chưa đối chiếu với Job nên không có thao tác xóa nào."))}


def save_draft(store, eval_id: str, image_id: str, body: Mapping[str, Any]) -> Dict[str, Any]:
    AR = _ar()
    d = store.dir(eval_id)
    res = next((r for r in store.results(eval_id) if r["image_id"] == image_id), None)
    if res is None:
        raise AR.ReviewError(404, "ACE_IMAGE_NOT_FOUND", f"Ảnh {image_id} chưa có kết quả")
    mapping = AR.latest_mapping(store, eval_id).get(image_id, {})
    stale = AR.stale_images(store, eval_id).get(image_id, False)
    dec = decision(store, eval_id, res, mapping, image_stale=stale)
    if body.get("decision_id") != dec["decision_id"]:
        raise AR.ReviewError(409, "ACE_OPS_STALE", "Kết quả chấm/đối chiếu đã thay đổi; tải lại ảnh rồi chọn lại")
    route = body.get("route")
    sel = body.get("selected_box_ids")
    try:
        sent = OR.draft_for(dec, route, sel if route == "Hybrid" else None)
    except OR.OpsPolicyError as exc:
        raise AR.ReviewError(409, "ACE_OPS_ROUTE_REJECTED", str(exc)) from exc
    suggested = dec["route"]
    override = suggested is not None and (route != suggested or
                                          (route == "Hybrid" and set(sent) != set(dec["draft"]["Hybrid"])))
    reason = str(body.get("override_reason") or "").strip()
    if override and not reason:
        raise AR.ReviewError(400, "ACE_OPS_OVERRIDE_REASON", "Đổi tuyến hoặc chọn lại box là override: cần ghi lý do")
    dr = {"decision_id": dec["decision_id"], "route": route, "selected_box_ids": sent if route == "Hybrid" else None,
          "override": override, "override_reason": reason or None, "suggested_route": suggested,
          "policy_id": dec["policy"]["policy_id"], "updated_at": AR._now()}
    with store.lock(eval_id):
        rv = AR._read_json(d / "review.json")
        rv["images"].setdefault(image_id, {"status": "unreviewed", "boxes": {}})["ops_draft"] = dr
        AR._write_json(d / "review.json", rv)
    eff = _effect(dec, dr, mapping)
    AR._append_jsonl(d / "events.jsonl", {"ts": AR._now(), "type": "ops_draft", "image_id": image_id, "source": "user_action",
                                          "suggested_route": suggested, "chosen_route": route, "override": override,
                                          "override_reason": reason or None, "policy_id": dr["policy_id"],
                                          "sent_box_ids": eff["sent_box_ids"], "unused_box_ids": eff["unused_box_ids"],
                                          "estimates_pre_filter": dec["estimates"]["values"]})
    return {**dr, "saved": True, **eff}


def reset_draft(store, eval_id: str, image_id: str) -> Dict[str, Any]:
    """Back to the recommendation (or to 'no choice' when there is none); the original annotation is untouched."""
    AR = _ar()
    d = store.dir(eval_id)
    with store.lock(eval_id):
        rv = AR._read_json(d / "review.json")
        img = rv["images"].get(image_id) or {}
        had = img.pop("ops_draft", None)
        AR._write_json(d / "review.json", rv)
    AR._append_jsonl(d / "events.jsonl", {"ts": AR._now(), "type": "ops_draft_reset", "image_id": image_id,
                                          "source": "user_action", "previous": had})
    return {"reset": had is not None}


def row_fields(store, eval_id: str, res: Mapping[str, Any], review: Mapping[str, Any], mapping: Mapping[str, Any],
               stale: bool) -> Dict[str, Any]:
    try:
        dec = decision(store, eval_id, res, mapping, image_stale=stale)
    except Exception as exc:   # noqa: BLE001 - one bad row must not hide the queue
        return {"ops_route": None, "ops_status": "error", "ops_error": str(exc)}
    dr = draft_state((review.get("images") or {}).get(res["image_id"]) or {}, dec, mapping)
    return {"ops_route": dec["route"], "ops_status": "suggested" if dec["route"] else "none",
            "ops_chosen_route": dr["route"], "ops_n_sent": dr["n_sent"], "ops_draft_saved": dr["saved"],
            "ops_score_source": dec["score_source"]["status"]}
