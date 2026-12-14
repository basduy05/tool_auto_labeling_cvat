"""Operational pre-label routing service: pre-label -> score -> estimate -> Full/Hybrid/Manual -> preview ->
user confirmation -> CVAT write (done by the widget) -> log.

Server side keeps a snapshot of every routed frame (prediction, model identity, scorer, policy, decision) and an
append-only log of what the user confirmed. It never writes to CVAT itself, never deletes annotations, never
marks a job complete, and never reads GT.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

from autocvat.services import ace_review as AR
from autocvat.services.studio_storage import data_folder
from m31_core.ace import ops_route as OR
from m31_core.guards import GroundTruthForbiddenError, reject_ground_truth

STORE = Path("runs") / "ace_ops_sessions"
LOG_EVENTS = ("intent", "written", "verified", "failed", "unknown", "undo_intent", "undone", "manual")
SNAPSHOT_SCHEMA = "m31.ace.ops_snapshot.v1"
LOG_SCHEMA = "m31.ace.ops_log.v1"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _job_dir(root: Path, job_id: Any) -> Path:
    job = str(job_id)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", job):
        raise AR.ReviewError(400, "OPS_BAD_JOB", "job_id không hợp lệ")
    d = data_folder(root, STORE) / ("job_" + job)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _frame(v: Any) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        raise AR.ReviewError(400, "OPS_BAD_FRAME", "frame phải là số nguyên ≥ 0")
    return v


# ---------------------------------------------------------------- policy
def ops_policy(rt: AR.Runtime) -> Dict[str, Any]:
    """Load + verify the profile's operational policy once per Runtime; report why it is unusable."""
    cached = getattr(rt, "_ops", None)
    if cached is not None:
        return cached
    info: Dict[str, Any] = {"status": "unavailable", "policy": None, "errors": []}
    raw = rt.profile.get("ops_policy")
    if not raw:
        info["errors"].append("Profile chưa khai báo ops_policy; chỉ cho phép Manual.")
    else:
        p = Path(raw)
        p = p if p.is_absolute() else rt.root / p
        if not p.is_file():
            info["errors"].append(f"Thiếu file ops policy {raw}")
        else:
            try:
                pol = json.loads(p.read_text(encoding="utf-8"))
                OR.verify_policy(pol)
                errs = OR.check_binding(pol, estimator_id=rt.model.estimator_id, clc_sha=rt.clc_sha,
                                        checkpoint_sha=rt.manifest.get("weights_sha256"), round_id=rt.model.round_id,
                                        correction_artifact_id=rt.correction.info.get("artifact_id"))
                info.update(policy=pol, policy_sha256=AR.sha256_file(p), path=str(raw), errors=errs,
                            status="available" if not errs else "incompatible")
            except (OR.OpsPolicyError, ValueError, OSError) as exc:
                info["errors"].append(f"Ops policy không hợp lệ: {exc}")
    rt._ops = info
    return info


def status(rt: AR.Runtime) -> Dict[str, Any]:
    from autocvat.services import ace_pipeline as PIPE
    info = ops_policy(rt)
    pol = info.get("policy") or {}
    live = AR.live_info(rt)
    return {"status": info["status"], "errors": info["errors"],
            "policy": {k: pol.get(k) for k in ("policy_id", "status", "validated", "box", "full", "manual", "provenance", "reference_only")} if pol else None,
            "policy_label": ("Policy thử nghiệm / chưa kiểm chứng" if pol and not pol.get("validated") else
                             "Policy đã kiểm chứng" if pol else "Chưa có policy vận hành"),
            "live": {k: live.get(k) for k in ("status", "reasons", "variant", "weights_sha256")},
            "correction": rt.correction.info.get("status"),
            "preflight": PIPE.preflight(rt.root, rt.profile.get("name")),
            "route_proxy_note": "route_proxy của ACE (policy đã khóa) là mức review theo expected_fp; tuyến Full/Hybrid/Manual ở đây là policy vận hành riêng."}


# ---------------------------------------------------------------- decisions
def _decide_scored(rt: AR.Runtime, result: Mapping[str, Any], width, height) -> Dict[str, Any]:
    info = ops_policy(rt)
    pol = info.get("policy")
    if pol is None:
        pol = _manual_only_policy()
    binding = info["errors"] if info["status"] != "available" else []
    score = result.get("score") or {}
    decision = OR.decide(image_id=result.get("image_id"), score_status=result.get("status", "failed"), score_row=score or None,
                     ace=score.get("ace"), correction=result.get("correction"), policy=pol,
                     classes=rt.manifest.get("class_names") or [], width=width, height=height, binding_errors=binding)
    proxy = score.get("ace") or {}
    decision["route_proxy"].update(effort_proxy=proxy.get("effort_proxy"),
                                    effort_validated=bool(proxy.get("effort_validated", False)))
    from autocvat.services import effort_level as EL
    decision['effort_label'] = EL.classify(result.get('correction'), available=result.get('status') == 'ok')
    return decision


def _manual_only_policy() -> Dict[str, Any]:
    """Placeholder thresholds used only to describe boxes when no ops policy exists; the decision is blocked."""
    pol = {"schema_version": OR.POLICY_SCHEMA, "status": "missing", "validated": False,
           "binds": {"estimator_id": None, "clc_params_sha256": None, "checkpoint_sha256": None, "round_id": None,
                     "correction_artifact_id": None},
           "box": {"keep_min_p_tp": 1.0, "drop_max_p_tp": 0.0, "review_hint_types": list(OR.SERIOUS_HINTS)},
           "full": {"min_keep_fraction": 1.0, "max_total_edit_units": 0, "max_add_boxes": 0},
           "manual": {"min_edit_to_redraw_ratio": 1.0}}
    pol["policy_id"] = "none"
    return pol


def _save_snapshot(root: Path, job_id, frame: int, payload: Dict[str, Any]) -> Dict[str, Any]:
    d = _job_dir(root, job_id)
    body = {"schema_version": SNAPSHOT_SCHEMA, "job_id": str(job_id), "frame": frame, "created_at": _now(), **payload}
    sid = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:16]
    body["snapshot_id"] = sid
    AR._write_json(d / f"snap_{sid}.json", body)
    AR._append_jsonl(d / "index.jsonl", {"snapshot_id": sid, "frame": frame, "created_at": body["created_at"],
                                        "route": body["decision"]["route"], "source": body["source"],
                                        "image_name": body.get("image_name")})
    return body


def route_live_frame(rt: AR.Runtime, body: Mapping[str, Any], *, repo_root: Path, loader=None) -> Dict[str, Any]:
    """Create the pre-label with the profile's checkpoint, score it when the extractor is validated, route it,
    snapshot it. Each stage reports its own status; the prediction is kept even when scoring is blocked."""
    from autocvat.services import ace_pipeline as PIPE
    from autocvat.services import live_prelabel as LP
    try:
        reject_ground_truth(body)
    except GroundTruthForbiddenError as exc:
        raise AR.ReviewError(400, "GROUND_TRUTH_FORBIDDEN", str(exc)) from exc
    job_id, frame = body.get("job_id"), _frame(body.get("frame"))
    _job_dir(repo_root, job_id)
    try:
        data, image = LP.decode_image(body.get("image_base64"))
    except LP.LiveError as exc:
        raise AR.ReviewError(exc.status, exc.code, exc.message) from exc
    name = body.get("name")
    image_id = AR.image_id_from_name(name) if isinstance(name, str) and name else "live_" + LP.sha256_bytes(data)[:16]
    if not re.fullmatch(r"[^\\/\x00]{1,200}", image_id):
        raise AR.ReviewError(400, "LIVE_BAD_NAME", "Tên ảnh không hợp lệ")
    from autocvat.services import prelabel_roles as ROLES
    try:
        pipeline = ROLES.mode(rt, body.get('prelabel_pipeline'))
    except ValueError as exc:
        raise AR.ReviewError(400, 'PRELABEL_PIPELINE', str(exc)) from exc
    if pipeline == "yolo11s_vlm" or body.get("scoring_method") == "vlm":
        raise AR.ReviewError(422,"VLM_PROFILE_INVALID","Chọn Qwen3-VL trong Studio để duyệt phiên riêng.")
    res = ROLES.generate(rt, data, image, image_id, pipeline, loader=loader)
    decision = res["decision"]
    snap = _save_snapshot(repo_root, job_id, frame, {
        "source": "profile_detector_live", "prelabel_pipeline":pipeline, 'scoring_method':res.get('scoring_method','clc'),
        "image_name": name, "image_sha256": res["image_sha256"],
        'assessment':res.get('assessment'), 'missing_candidates':res.get('missing_candidates',[]),
        'reference_prediction':res.get('reference_prediction',[]),
        "image_width": res["image_width"], "image_height": res["image_height"],
        "model": {**res["model"], "extractor": res["extractor"]},
        "scorer": res.get('scorer') or {"estimator_id": rt.model.estimator_id, "clc_params_sha256": rt.clc_sha, "calibration_status": "uncalibrated",
                   "effort_policy_id": rt.policy.get("policy_id"), "correction": rt.correction.info.get("artifact_id")},
        "ops_policy": {"policy_id": decision["policy"]["policy_id"], "sha256": ops_policy(rt).get("policy_sha256"),
                       "status": decision["policy"]["status"]},
        "prediction": res["prediction"], "score": res["score"], "stages": res["stages"], "outcome": res["outcome"],
        "decision": decision})
    return {"snapshot_id": snap["snapshot_id"], "frame": frame, "image_name": name,
            'prelabel_pipeline':pipeline, 'scoring_method':res.get('scoring_method','clc'),
            'missing_candidates':res.get('missing_candidates',[]),
            "image_width": res["image_width"], "image_height": res["image_height"],
            "stages": res["stages"], "outcome": res["outcome"], "extractor": res["extractor"], "model": res["model"],
            "decision": decision, "prediction": res["prediction"]}


def route_detector_output(rt: AR.Runtime, body: Mapping[str, Any], model_sha: Optional[str], *, repo_root: Path) -> Dict[str, Any]:
    """Prediction from the generic /predict (any model): not scorable -> Manual only, Full/Hybrid blocked."""
    try:
        reject_ground_truth(body)
    except GroundTruthForbiddenError as exc:
        raise AR.ReviewError(400, "GROUND_TRUTH_FORBIDDEN", str(exc)) from exc
    job_id, frame = body.get("job_id"), _frame(body.get("frame"))
    shapes = body.get("shapes") or []
    why = AR.score_detector_output(rt, {"boxes": [{} for _ in shapes]}, model_sha)["reasons"]
    boxes = []
    for i, s in enumerate(shapes):
        pts = s.get("points") or []
        boxes.append({"box_id": f"pred:{i:04d}", "class_name": s.get("label_name"), "xyxy": list(pts[:4]),
                      "conf": s.get("confidence"), "p_tp": None, "review_hints": []})
    pol = ops_policy(rt).get("policy") or _manual_only_policy()
    decision = OR.decide(image_id=str(body.get("name") or f"frame_{frame}"), score_status="unavailable", score_row=None,
                         ace={"boxes": boxes}, correction=None, policy=pol, classes=rt.manifest.get("class_names") or [],
                         width=body.get("image_width"), height=body.get("image_height"),
                         binding_errors=[r["message"] for r in why] or ["Prediction từ /predict không có đặc trưng hợp lệ cho CLC"])
    snap = _save_snapshot(repo_root, job_id, frame, {
        "source": "generic_predict_unscored", "image_name": body.get("name"), "image_sha256": None,
        "image_width": body.get("image_width"), "image_height": body.get("image_height"),
        "model": {"model_name": body.get("model_name"), "weights_sha256": model_sha},
        "scorer": None, "ops_policy": {"policy_id": decision["policy"]["policy_id"]},
        "prediction": [{"box_id": b["box_id"], "class_name": b["class_name"], "xyxy": b["xyxy"], "conf": b["conf"]} for b in boxes],
        "score": None, "decision": decision})
    return {"snapshot_id": snap["snapshot_id"], "frame": frame, "image_name": body.get("name"),
            "image_width": body.get("image_width"), "image_height": body.get("image_height"),
            "live_status": "unscored", "decision": decision, "prediction": snap["prediction"]}


def load_snapshot(root: Path, job_id, snapshot_id: str) -> Dict[str, Any]:
    if not re.fullmatch(r"[0-9a-f]{16}", str(snapshot_id)):
        raise AR.ReviewError(400, "OPS_BAD_SNAPSHOT", "snapshot_id không hợp lệ")
    p = _job_dir(root, job_id) / f"snap_{snapshot_id}.json"
    if not p.is_file():
        raise AR.ReviewError(404, "OPS_SNAPSHOT_NOT_FOUND", "Không có snapshot định tuyến này cho Job")
    snap = AR._read_json(p)
    snap["decision"] = OR.normalize_decision(snap["decision"])   # old sessions stay readable, shown as no recommendation
    if snap.get('source') == 'uploaded_xml' and snap['decision'].get('repair_review_version',0)<3:
        snap['decision'].update(route=None,auto_blocked=True,allowed_routes={'Full':False,'Hybrid':False,'Manual':True},
            recommendation={'status':'none','why':'Điểm đối chiếu cũ cần chấm lại bằng model kiểm tra khác.'})
        snap['outcome']='ANNOTATION_STALE'
        for b in snap['decision'].get('boxes',[]):
            b.update(box_score=None,p_tp=None,score_stale=True)
    if snap.get('scoring_method') == 'annotation':
        from autocvat.services.annotation_review import image_label_payload
        snap = image_label_payload(snap)
    return snap


# ---------------------------------------------------------------- confirmation log
def log_event(root: Path, body: Mapping[str, Any]) -> Dict[str, Any]:
    """Append one confirmed/attempted action. The route and box selection are re-checked against the snapshot."""
    job_id = body.get("job_id")
    snap = load_snapshot(root, job_id, body.get("snapshot_id"))
    event = body.get("event")
    if snap.get('annotation_source') == 'cvat':
        raise AR.ReviewError(409, 'OPS_EXISTING_ANNOTATIONS', 'Nhãn đã có trên CVAT. Phiên này lưu lựa chọn review, không ghi thêm hoặc xóa nhãn.')
    if event not in LOG_EVENTS:
        raise AR.ReviewError(400, "OPS_BAD_EVENT", f"event phải thuộc {LOG_EVENTS}")
    if body.get("frame") != snap["frame"]:
        raise AR.ReviewError(409, "OPS_FRAME_MISMATCH", "Frame của thao tác khác frame của snapshot")
    d = OR.normalize_decision(snap["decision"])
    route = body.get("route")
    if snap.get("source") == "uploaded_xml" and d.get("auto_blocked") and route != "Manual":
        raise AR.ReviewError(409, "OPS_XML_UNSCORED", "XML chưa được chấm: không gửi Full/Hybrid.")
    selected = body.get("selected_box_ids")
    xml_draft = None
    if snap.get('source') == 'uploaded_xml':
        from autocvat.services import ace_dataset as DS
        xml_draft = DS.get_item(root, snap['dataset_id'], snap['image_id'])['results']['annotation']['draft']
    candidate_only = bool(xml_draft and xml_draft.get('saved') and xml_draft.get('n_added') and
                          xml_draft.get('draft_digest') == body.get('draft_digest'))
    try:
        sent = OR.draft_for(d, route, selected if route == "Hybrid" else None, allow_empty_original=candidate_only)
    except OR.OpsPolicyError as exc:
        raise AR.ReviewError(409, "OPS_ROUTE_REJECTED", str(exc)) from exc
    if event in ("intent", "written", "verified") and route != "Manual" and set(sent) != set(body.get("sent_box_ids") or []):
        raise AR.ReviewError(409, "OPS_DRAFT_MISMATCH", "Danh sách box gửi không khớp bản nháp của tuyến đã chọn")
    if snap.get("source") == "uploaded_xml" and event in ("intent", "manual"):
        if (not xml_draft["saved"] or xml_draft.get("result_id") != snap["result_id"] or
                xml_draft["route"] != route or xml_draft.get("draft_digest") != body.get("draft_digest") or
                (route == "Hybrid" and set(xml_draft["selected_box_ids"]) != set(sent))):
            raise AR.ReviewError(409, "OPS_XML_DRAFT_CHANGED", "Bản nháp XML chưa lưu hoặc đã đổi; lưu lại trước khi xác nhận.")
        if xml_draft.get("pending_edit_box_ids"):
            raise AR.ReviewError(409, "OPS_XML_REPAIR_PENDING", "Còn box cần duyệt đổi lớp/chỉnh vị trí. Chưa được ghi CVAT.")
    # an old snapshot (before m31.ace.ops_route route=None) may say Manual for an unscored frame: auto_blocked tells
    suggested = None if d.get("auto_blocked") else d["route"]
    override = suggested is not None and (route != suggested or (route == "Hybrid" and selected is not None
                                                                 and set(selected) != set(d["draft"]["Hybrid"])))
    if override and event == "intent" and not str(body.get("override_reason") or "").strip():
        raise AR.ReviewError(400, "OPS_OVERRIDE_REASON", "Đổi tuyến hoặc chọn lại box là override: cần ghi lý do")
    sent_set = set(sent)
    row = {"schema_version": LOG_SCHEMA, "at": _now(), "event": event, "op_id": body.get("op_id"),
           "job_id": str(job_id), "frame": snap["frame"], "snapshot_id": snap["snapshot_id"], "image_name": snap.get("image_name"),
           "source": snap.get("source"), "xml_sha256": snap.get("xml_sha256"),
           "draft_digest": body.get("draft_digest"),
           "accepted_edits": (xml_draft or {}).get("edits"),
           "reviewed_original_ids": (xml_draft or {}).get("reviewed_original_ids"),
           "added_candidate_ids": (xml_draft or {}).get("added_candidate_ids"),
           "model": snap.get("model"), "scorer": snap.get("scorer"), "ops_policy": snap.get("ops_policy"),
           "suggested_route": suggested, "chosen_route": route, "override": override,
           "override_reason": body.get("override_reason"),
           "estimates_pre_apply": d["estimates"]["values"], "quality_score": d["image"]["quality_score"],
           "boxes": {"sent": sorted(sent_set),
                     "not_sent": sorted(b["box_id"] for b in d["boxes"] if b["box_id"] not in sent_set),
                     "review_pending": sorted(b["box_id"] for b in d["boxes"] if b["decision"] == "review" and b["box_id"] not in sent_set)},
           "created_shape_ids": body.get("created_shape_ids"), "verification": body.get("verification"),
           "message": body.get("message")}
    AR._append_jsonl(_job_dir(root, job_id) / "log.jsonl", row)
    return {"ok": True, "logged": row}


# ---------------------------------------------------------------- job level
def job_summary(root: Path, job_id, n_frames: Optional[int] = None, route: Optional[str] = None) -> Dict[str, Any]:
    d = _job_dir(root, job_id)
    latest: Dict[int, Dict[str, Any]] = {}
    for r in AR._read_jsonl(d / "index.jsonl"):
        latest[r["frame"]] = r
    applied: Dict[int, Dict[str, Any]] = {}
    for r in AR._read_jsonl(d / "log.jsonl"):
        if r["event"] in ("verified", "manual", "undone"):
            applied[r["frame"]] = r
    items = []
    annotation_results = []
    for frame, r in sorted(latest.items()):
        snap = AR._read_json(d / f"snap_{r['snapshot_id']}.json")
        dec = snap["decision"]
        if snap.get('scoring_method') == 'annotation':
            annotation_results.append({**snap,'image_id':snap.get('image_name')})
        items.append({"frame": frame, "image_name": snap.get("image_name"), "snapshot_id": r["snapshot_id"],
                      "source": snap["source"], "route": None if dec["auto_blocked"] else dec["route"], "scored": not dec["auto_blocked"],
                      "n_keep": dec["image"]["n_keep"], "n_review": dec["image"]["n_review"], "n_exclude": dec["image"]["n_exclude"],
                      "total_edit_units": dec["estimates"]["values"].get("total_edit_units"),
                      "add_boxes": dec["estimates"]["values"].get("add_boxes"),
                      "applied": (applied.get(frame) or {}).get("event"),
                      "applied_route": (applied.get(frame) or {}).get("chosen_route")})
    counts = {k: sum(i["route"] == k for i in items) for k in OR.ROUTES}
    unscored = sum(not i["scored"] for i in items)
    out = {"job_id": str(job_id), "n_frames_in_job": n_frames, "n_frames_routed": len(items),
           "n_frames_not_routed": (n_frames - len(items)) if isinstance(n_frames, int) else None,
           "n_unscored": unscored, "counts_by_route": counts,
           "note": "Chỉ tính các frame của Job này đã được chấm/định tuyến; frame chưa chấm không được cộng vào tuyến nào.",
           "items": [i for i in items if route in (None, "", i["route"])]}
    from autocvat.services.annotation_classes import report
    classes = sorted({c for snap in annotation_results for c in ((snap.get('assessment') or {}).get('reference') or {}).get('supported_classes',[])})
    out['class_report'] = report(annotation_results, classes, n_frames or len(latest), 'annotation' if annotation_results else None)
    return out
