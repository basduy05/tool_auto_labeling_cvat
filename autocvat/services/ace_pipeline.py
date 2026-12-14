"""Shared engine: preflight of a profile, and image -> pre-label -> score -> route with one explicit status per stage.

Used by the CVAT widget (ops_route_service) and by the standalone upload/review app (ace_dataset). Rules:
- a stage that did not run says "not_run" with the reason; it is never shown as "0 detections";
- a prediction made by the profile detector is kept and returned even when scoring is blocked;
- pre_nms_count comes only from the validated extractor (never 1, never the post-NMS count, never conf);
- HTTP success never means "scored": callers read stages["scoring"]["status"].
Never reads GT, never fits anything, never writes to CVAT.
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

from autocvat.services import ace_review as AR
from autocvat.services import live_prelabel as LP
from m31_core.ace import ops_route as OR

STAGE_SCHEMA = "m31.ace.stages.v1"
_SHA_CACHE: Dict[tuple, str] = {}


def _sha_cached(path: Path) -> str:
    st = path.stat()
    key = (str(path), st.st_mtime_ns, st.st_size)
    if key not in _SHA_CACHE:
        _SHA_CACHE[key] = LP._sha_file(path)
    return _SHA_CACHE[key]


def _comp(status: str, message: str, fix: Optional[str] = None, **extra) -> Dict[str, Any]:
    return {"status": status, "message": message, "fix": fix, **extra}


# ---------------------------------------------------------------- preflight
def detector_status(rt: AR.Runtime) -> Dict[str, Any]:
    cfg = rt.profile.get("live_detector") or {}
    raw = cfg.get("weights") or rt.profile.get("proposal_weights")
    expected = rt.manifest.get("weights_sha256")
    path = LP._resolve(rt.root, raw)
    base = {"weights_config": raw, "weights_path": str(path) if path else None, "expected_sha256": expected,
            "detector_id": rt.manifest.get("detector_id"), "round_id": rt.manifest.get("round_id")}
    if not path:
        return _comp("missing", "Profile chưa cấu hình weights cho detector (live_detector.weights).",
                     "Khai báo live_detector.weights trong configs/ace_profiles.json.", **base)
    if not path.is_file():
        return _comp("missing", f"Chưa có file weights của checkpoint {str(expected)[:12]} tại {raw}.",
                     f"Chép đúng checkpoint (SHA-256 {expected}) vào {raw}. Không dùng model khác thay thế.", **base)
    sha = _sha_cached(path)
    if sha != expected:
        return _comp("mismatch", f"File {raw} có SHA-256 {sha[:12]}, không phải checkpoint {str(expected)[:12]} của bundle/CLC.",
                     "Thay bằng đúng checkpoint của bundle; không đổi bundle hay CLC cho khớp.", sha256=sha, **base)
    return _comp("ok", f"Detector của profile: {rt.manifest.get('detector_id')} · checkpoint {sha[:12]}.", sha256=sha, **base)


def preflight(repo_root: Path, profile: str) -> Dict[str, Any]:
    """Each component has its own status and cause. 'capabilities' is derived, never a blanket ready=true."""
    comps: Dict[str, Dict[str, Any]] = {}
    try:
        rt = AR.runtime_for(repo_root, profile)
    except AR.ReviewError as exc:
        msg = f"Không nạp được profile: {exc.message}"
        for k in ("detector", "extractor", "scorer", "correction", "ops_policy", "annotation_review", 'annotation_review_reference','prelabel_generator','annotation_evaluator'):
            comps[k] = _comp("unknown", msg)
        comps["scorer"] = _comp("unavailable", msg, "Kiểm tra bundle/CLC/policy khai báo trong configs/ace_profiles.json.", code=exc.code)
        try:
            from autocvat.services import prelabel_roles
            roles = prelabel_roles.status(AR.input_profile(repo_root,profile))
            comps["prelabel_generator"] = roles["generator"]
        except AR.ReviewError:
            roles = {}
        return {"schema_version": "m31.ace.preflight.v1", "profile": profile, "components": comps, "prelabel_roles":roles,
                "capabilities": {"prelabel": False, "score": False, "route_full_hybrid": False, "score_uploaded_annotation": False,
                                 'score_uploaded_annotation_reference':False,'score_uploaded_annotation_audit':False}}
    comps["detector"] = detector_status(rt)
    from autocvat.services import annotation_review as ANN
    comps["annotation_review_reference"] = ANN.info(rt)
    from autocvat.services import prelabel_roles as ROLES
    roles = ROLES.status(rt)
    comps['prelabel_generator'] = roles['generator']
    comps['annotation_evaluator'] = roles['evaluator']
    comps['annotation_review'] = _comp('ok','CLC theo kế hoạch: chỉ chấm annotation gắn được đúng đặc trưng S1/PAL5; thiếu đặc trưng thì báo chưa chấm, không tự đổi bộ chấm.',
                                     method='clc',requires_feature_binding=True)
    live = AR.live_info(rt)
    report = (rt.profile.get("live_detector") or {}).get("extractor_validation")
    ex_reasons = [r for r in live["reasons"] if r["code"] not in ("LIVE_WEIGHTS_MISSING", "LIVE_WEIGHTS_MISMATCH")]
    if live["status"] == "available":
        v = live["validation"] or {}
        comps["extractor"] = _comp("ok", f"Bộ trích pre_nms_count {LP.EXTRACTOR_ID}@{LP.EXTRACTOR_VERSION} đã đối chiếu với S1 "
                                         f"(biến thể {live['variant']}, {v.get('n_images')} ảnh).",
                                   variant=live["variant"], report=report, report_sha256=live["validation_report_sha256"])
    elif ex_reasons:
        missing = any(r["code"] == "LIVE_EXTRACTOR_NOT_VALIDATED" for r in ex_reasons)
        comps["extractor"] = _comp("missing" if missing else "incompatible", "; ".join(r["message"] for r in ex_reasons),
                                   ("Người có ảnh S1 (không phải Test) chạy: venv\\Scripts\\python.exe -X utf8 tools\\prenms_validate.py "
                                    f"--profile {profile} --images <thư mục ảnh S1> --out {report}. Báo cáo chỉ được dùng nếu đạt ngưỡng."
                                    if missing else "Chạy lại tools/prenms_validate.py với đúng checkpoint/S1/CLC hiện tại."),
                                   report=report, codes=[r["code"] for r in ex_reasons])
    else:  # only the weights blocked the check
        comps["extractor"] = _comp("unknown", "Chưa kiểm tra được vì detector chưa sẵn sàng.", report=report)
    comps["scorer"] = _comp("ok", f"CLC {rt.model.estimator_id} (chưa hiệu chỉnh), policy {rt.policy.get('policy_id')}.",
                            estimator_id=rt.model.estimator_id, clc_params_sha256=rt.clc_sha, feature_mode=rt.model.feature_mode)
    ci = rt.correction.info
    comps["correction"] = _comp("ok" if ci.get("status") == "available" else "unavailable",
                                "Correction estimator sẵn sàng." if ci.get("status") == "available" else str(ci.get("reason")),
                                None if ci.get("status") == "available" else "Khai báo correction_estimator đúng artifact của P2.",
                                artifact_id=ci.get("artifact_id"))
    from autocvat.services import ops_route_service as OPS
    op = OPS.ops_policy(rt)
    if op["status"] == "available":
        comps["ops_policy"] = _comp("ok", f"Policy vận hành {op['policy']['policy_id']} · "
                                          f"{'thử nghiệm / chưa kiểm chứng' if not op['policy'].get('validated') else 'đã kiểm chứng'}.",
                                    policy_id=op["policy"]["policy_id"], validated=bool(op["policy"].get("validated")))
    else:
        comps["ops_policy"] = _comp("missing" if op["status"] == "unavailable" else "incompatible", "; ".join(op["errors"]),
                                    "Người có GT Calib chạy: venv\\Scripts\\python.exe -X utf8 tools\\ace_ops_policy.py --profile "
                                    f"{profile} --gt-root <thư mục GT Calib> --out <thư mục trống>, rồi trỏ ops_policy của profile tới file đó. "
                                    "Không dùng Test.")
    ok = lambda k: comps[k]["status"] == "ok"
    caps = {"prelabel": ok("detector"), "score": ok("detector") and ok("extractor") and ok("scorer"),
            "route_full_hybrid": ok("detector") and ok("extractor") and ok("scorer") and ok("correction") and ok("ops_policy"),
            "score_uploaded_annotation": ok("annotation_review"),
            "score_uploaded_annotation_reference":ok('annotation_review_reference')}
    caps['score_uploaded_annotation_audit'] = roles['evaluator'].get('status') == 'ok'
    if roles['default_pipeline'] == 'yolo11s_pal5':
        caps['prelabel'] = roles['generator'].get('status') == 'ok'
        caps['score'] = caps['route_full_hybrid'] = caps['prelabel'] and caps['score_uploaded_annotation_audit']
    return {"schema_version": "m31.ace.preflight.v1", "profile": profile, "components": comps, "capabilities": caps,
            'prelabel_roles':roles,
            "note": "Model trong catalog /predict khác weights của profile; chỉ detector của profile dùng được cho chấm ACE."}


# ---------------------------------------------------------------- stages
def _stage(status: str, message: str, **extra) -> Dict[str, Any]:
    return {"status": status, "message": message, **extra}


def stages_blank() -> Dict[str, Any]:
    return {"input": _stage("not_run", "Chưa kiểm tra đầu vào."),
            "prelabel": _stage("not_run", "Chưa tạo pre-label."),
            "scoring": _stage("not_run", "Chưa chấm."),
            "routing": _stage("not_run", "Chưa định tuyến.")}


def outcome_of(stages: Mapping[str, Any]) -> str:
    """One code the UI maps to one distinct message (never 'Đã chấm' unless scoring is ok/no_detection)."""
    if stages["input"]["status"] == "error":
        return "INPUT_ERROR"
    p, s = stages["prelabel"]["status"], stages["scoring"]["status"]
    if p == "failed" or s == "failed":
        return "TECHNICAL_ERROR"
    if p == "not_run" and s in ("not_run", "blocked"):
        return "PRELABEL_NOT_RUN"
    if s == "ok":
        return "SCORED"
    if s == "no_detection":
        return "NO_DETECTION"
    if s in ("blocked", "unsupported"):
        return "PREDICTION_UNSCORED" if stages.get("n_boxes", 0) else "EMPTY_UNSCORED"
    return "UNKNOWN"


def _policy(rt: AR.Runtime):
    from autocvat.services import ops_route_service as OPS
    info = OPS.ops_policy(rt)
    pol = info.get("policy") or OPS._manual_only_policy()
    return pol, (info["errors"] if info["status"] != "available" else [])


def _route(rt: AR.Runtime, stages: Dict[str, Any], *, image_id: str, score_status: str, score_row, ace_boxes,
           correction, width, height, block_reasons: List[str]) -> Dict[str, Any]:
    pol, pol_errs = _policy(rt)
    decision = OR.decide(image_id=image_id, score_status=score_status, score_row=score_row, ace={"boxes": ace_boxes},
                         correction=correction, policy=pol, classes=rt.manifest.get("class_names") or [],
                         width=width, height=height, binding_errors=list(block_reasons) + (pol_errs if score_status in ("ok", "no_detection") else []))
    if decision["auto_blocked"]:
        stages["routing"] = _stage("blocked", "Chưa có đề xuất tự động: " +
                                   "; ".join((list(block_reasons) + pol_errs) or ["chưa chấm được"]) +
                                   ". Prediction chưa chấm không được gửi; chỉ chọn được Manual (không gửi box).",
                                   route=None)
    else:
        stages["routing"] = _stage("ok", f"Đề xuất {decision['route']} theo {decision['policy']['label'].lower()}.", route=decision["route"])
    return decision


def prelabel_and_route(rt: AR.Runtime, data: bytes, image, image_id: str, *, loader=None) -> Dict[str, Any]:
    """Profile detector -> (validated) pre_nms_count -> CLC + correction -> ops route. Keeps the prediction when
    scoring is blocked. Raises nothing for business states; technical failures are reported in stages."""
    stages = stages_blank()
    h, w = image.shape[:2]
    stages["input"] = _stage("ok", f"Ảnh {w}×{h}, SHA-256 {LP.sha256_bytes(data)[:12]}.")
    det = detector_status(rt)
    live = AR.live_info(rt)
    model = {"detector_id": rt.manifest.get("detector_id"), "checkpoint_sha256": rt.manifest.get("weights_sha256"),
             "weights_path": det.get("weights_config"), "inference_config": rt.manifest.get("inference_config")}
    out = {"image_id": image_id, "image_sha256": LP.sha256_bytes(data), "image_width": w, "image_height": h,
           "model": model, "extractor": {k: live.get(k) for k in ("status", "variant", "validation_report_sha256")},
           "prediction": [], "record": None, "score": None, "correction": None}
    if det["status"] != "ok":
        stages["prelabel"] = _stage("not_run", "Chưa tạo pre-label: " + det["message"], fix=det.get("fix"))
        stages["scoring"] = _stage("not_run", "Chưa chấm vì chưa có pre-label.")
        out["decision"] = _route(rt, stages, image_id=image_id, score_status="missing", score_row=None, ace_boxes=[],
                                 correction=None, width=w, height=h, block_reasons=["Chưa tạo pre-label"])
        stages["n_boxes"] = 0
        return {**out, "stages": stages, "outcome": outcome_of(stages)}
    mapping = rt.manifest["extensions"]["p1"]["detector_class_mapping"]
    t0 = time.perf_counter()
    try:
        detector = (loader or LP.load_detector)(Path(det["weights_path"]), rt.manifest["weights_sha256"], mapping)
        if not LP._DETECT_LOCK.acquire(timeout=120):
            raise LP.LiveError("LIVE_BUSY", "Detector đang bận với ảnh khác", 409)
        try:
            passes = LP.run_passes(detector, image, rt.manifest)
        finally:
            LP._DETECT_LOCK.release()
    except LP.LiveError as exc:
        stages["prelabel"] = _stage("failed", f"Detector lỗi ({exc.code}): {exc.message}", code=exc.code)
        stages["scoring"] = _stage("not_run", "Chưa chấm vì tạo pre-label lỗi.")
        out["decision"] = _route(rt, stages, image_id=image_id, score_status="failed", score_row=None, ace_boxes=[],
                                 correction=None, width=w, height=h, block_reasons=["Tạo pre-label lỗi"])
        stages["n_boxes"] = 0
        return {**out, "stages": stages, "outcome": outcome_of(stages)}
    except Exception as exc:  # runtime failure: report with detail, never substitute another model
        stages["prelabel"] = _stage("failed", f"Detector lỗi kỹ thuật: {type(exc).__name__}: {exc}", code="LIVE_DETECTOR_FAILED")
        stages["scoring"] = _stage("not_run", "Chưa chấm vì tạo pre-label lỗi.")
        out["decision"] = _route(rt, stages, image_id=image_id, score_status="failed", score_row=None, ace_boxes=[],
                                 correction=None, width=w, height=h, block_reasons=["Tạo pre-label lỗi"])
        stages["n_boxes"] = 0
        return {**out, "stages": stages, "outcome": outcome_of(stages)}
    ms = round((time.perf_counter() - t0) * 1000)
    finals = sorted(passes["finals"], key=lambda b: -b["conf"])
    n = len(finals)
    stages["prelabel"] = _stage("ok" if n else "no_detection",
                                (f"Detector đã chạy ({ms} ms): {n} detection." if n else
                                 f"Detector đã chạy thật ({ms} ms) và không có detection nào."),
                                n_detections=n, elapsed_ms=ms, model=model)
    stages["n_boxes"] = n
    if live["status"] != "available":
        why = [r["message"] for r in live["reasons"]]
        boxes = [{"box_id": f"{image_id}:live:{k:04d}", "class_name": b["class_name"], "xyxy": b["xyxy"], "conf": b["conf"],
                  "pre_nms_count": None, "p_tp": None, "review_hints": []} for k, b in enumerate(finals)]
        out["prediction"] = [{k: b[k] for k in ("box_id", "class_name", "xyxy", "conf", "pre_nms_count")} for b in boxes]
        stages["scoring"] = _stage("blocked", "Có prediction nhưng chưa chấm được: " + "; ".join(why),
                                   reasons=live["reasons"], pre_nms_count="chưa xác minh (không điền thay thế)")
        out["decision"] = _route(rt, stages, image_id=image_id, score_status="unavailable", score_row=None, ace_boxes=boxes,
                                 correction=None, width=w, height=h, block_reasons=why)
        return {**out, "stages": stages, "outcome": outcome_of(stages)}
    extraction = LP.with_counts(passes, rt.manifest, live["variant"])
    ident = LP.extractor_identity(rt.manifest, live["variant"])
    record = LP.build_record(rt.manifest, image_id, data, w, h, extraction, ident, live["validation_report_sha256"])
    out["record"] = record
    out["prediction"] = [{k: b.get(k) for k in ("box_id", "class_name", "xyxy", "conf", "pre_nms_count")} for b in record["boxes"]]
    return score_and_route(rt, record, out, stages)


def score_and_route(rt: AR.Runtime, record: Mapping[str, Any], out: Dict[str, Any], stages: Dict[str, Any]) -> Dict[str, Any]:
    """Score an S1-shaped record with provenance already checked, then route."""
    result = AR._score_record(rt, record, {"round_id": set(), "weights_sha256": set(), "run_id": set()})
    w, h = record.get("image_width"), record.get("image_height")
    stages["n_boxes"] = len(record.get("boxes") or [])
    if result["status"] == "failed":
        e = result.get("error") or {}
        stages["scoring"] = _stage("failed", f"Chấm lỗi ({e.get('code')}): {e.get('message')}", code=e.get("code"))
        boxes = [{"box_id": b["box_id"], "class_name": b["class_name"], "xyxy": b["xyxy"], "conf": b.get("conf"), "p_tp": None,
                  "review_hints": []} for b in record.get("boxes") or []]
        out["decision"] = _route(rt, stages, image_id=record["image_id"], score_status="failed", score_row=None, ace_boxes=boxes,
                                 correction=None, width=w, height=h, block_reasons=[str(e.get("message"))])
        return {**out, "stages": stages, "outcome": outcome_of(stages)}
    score = result["score"]
    out["score"] = {k: score.get(k) for k in ("quality_score", "expected_fp", "assessment_status")}
    out["correction"] = result.get("correction")
    if result["status"] == "unavailable":
        stages["scoring"] = _stage("blocked", f"Scorer trả trạng thái {score.get('assessment_status')}: chưa có điểm hợp lệ.")
    elif result["status"] == "no_detection":
        stages["scoring"] = _stage("no_detection", "Đã chấm: ảnh không có detection (không coi là ảnh sạch).")
    else:
        stages["scoring"] = _stage("ok", f"Đã chấm {len(record['boxes'])} box bằng CLC (chưa hiệu chỉnh) và ước lượng công sửa.")
    out["decision"] = _route(rt, stages, image_id=record["image_id"], score_status=result["status"], score_row=score,
                             ace_boxes=score["ace"]["boxes"], correction=result.get("correction"), width=w, height=h,
                             block_reasons=[])
    # The routing core only receives boxes; carry the scored image's explicit effort proxy to the UI.
    out['decision']['route_proxy'].update(effort_proxy=score['ace'].get('effort_proxy'),
                                         effort_validated=score['ace'].get('effort_validated', False))
    from autocvat.services import effort_level as EL
    out['decision']['effort_label'] = EL.classify(result.get('correction'), available=result['status'] == 'ok')
    return {**out, "stages": stages, "outcome": outcome_of(stages)}
