"""Optional correction estimates + cached proposals for ACE. No GT access or fitting."""
from __future__ import annotations

import json
import threading
from pathlib import Path

from m31_core.correction import CorrectionEstimator, CorrectionError, summarize, unavailable
from m31_core.correction.estimator import identity, file_sha
from m31_core.correction.proposals import validate_cache, valid_xyxy
from m31_core.guards import reject_ground_truth

_PROPOSAL_PASS_LOCK = threading.Lock()


class Support:
    def __init__(self, root, profile, manifest, clc_sha):
        self.estimator = None
        self.identity = identity(manifest, clc_sha)
        path = profile.get("correction_estimator")
        self.info = {"status": "unavailable", "artifact_sha256": None,
                     "reason": "Chưa cấu hình artifact dự đoán số thao tác; expected_fp chỉ là proxy"}
        if path:
            p = Path(path)
            p = p if p.is_absolute() else Path(root) / p
            if not p.is_file():
                self.info["reason"] = f"Chưa có artifact {path}; cần chạy bước fit L/Calib riêng"
            else:
                try:
                    self.estimator = CorrectionEstimator.load(p, self.identity)
                    self.info = {"status": "available", "artifact_sha256": file_sha(p),
                                 **self.estimator.description()}
                except (CorrectionError, ValueError, OSError, KeyError, TypeError) as exc:
                    self.info["reason"] = f"Không dùng correction artifact: {exc}"

    def predict(self, record):
        if self.estimator is None:
            return unavailable(self.info["reason"])
        try:
            return self.estimator.predict(record)
        except (CorrectionError, ValueError, KeyError, TypeError) as exc:
            return unavailable(f"Không ước lượng được số thao tác: {exc}", source=self.estimator.description())


def stale_ids(ar, store, eid):
    stale = {i for i, value in ar.stale_images(store, eid).items() if value}
    stale |= {i for i, value in ar.latest_mapping(store, eid).items() if value.get("_changed")}
    for iid, item in store.review(eid).get("images", {}).items():
        if "marked_delete" in item.get("boxes", {}).values():
            stale.add(iid)
    return stale


def summary(ar, store, eid):
    req = ar._read_json(store.dir(eid) / "request.json")
    results = store.results(eid)
    return summarize([(r["image_id"], r.get("correction") or unavailable("Phiên cũ chưa chấm correction estimator"))
                      for r in results], len(req["items"]), stale_ids=stale_ids(ar, store, eid))


def image_state(ar, store, eid, iid, result):
    value = result.get("correction") or unavailable("Phiên đánh giá cũ chưa có correction estimator; tạo lần đánh giá mới")
    is_stale = iid in stale_ids(ar, store, eid)
    return {"current": unavailable("Pre-label đã thay đổi; cần đánh giá lại bằng đầu vào/đặc trưng hợp lệ", status="stale") if is_stale else value,
            "before_edit": value, "stale": is_stale,
            "reference": {"status": "not_available", "note": "Runtime không đọc GT; target tham chiếu thuộc evaluator riêng"}}


def import_proposals(ar, store, eid, body):
    try:
        reject_ground_truth(body)
        if not isinstance(body, dict) or not isinstance(body.get("images"), list) or any(not isinstance(r, dict) for r in body["images"]):
            raise CorrectionError("Cache phải chứa danh sách bản ghi ảnh")
        req = ar._read_json(store.dir(eid) / "request.json")
        rt = ar.runtime_for(store.repo_root, req["profile"])
        prov = ar._read_json(store.dir(eid) / "provenance.json")
        if ar.sha256_file(rt.s1_path) != prov["detector"]["s1_sha256"]:
            raise CorrectionError("S1 của phiên đã thay đổi")
        ids = {r["image_id"] for r in store.results(eid)}
        records = {r.get("image_id"): rt.record(r.get("image_id")) for r in body.get("images", [])}
        if not records or not set(records).issubset(ids) or any(v is None for v in records.values()):
            raise CorrectionError("Cache không thuộc các ảnh đã đánh giá")
        cache = validate_cache(body, rt.correction.identity, records)
        with store.lock(eid):
            path = store.dir(eid) / "proposals.json"
            state = ar._read_json(path) if path.is_file() else {"schema_version": "m31.correction.proposal_store.v1", "images": {}}
            for image in cache["images"]:
                iid = image["image_id"]
                previous = state["images"].get(iid)
                if previous and previous["cache_id"] != cache["cache_id"]:
                    raise CorrectionError("Đã có cache khác cho ảnh; tạo phiên mới để không mất quyết định review")
            for image in cache["images"]:
                state["images"].setdefault(image["image_id"], {"cache_id": cache["cache_id"], "candidates": image["candidates"]})
            cache_dir = store.dir(eid) / "proposal_cache"
            cache_dir.mkdir(exist_ok=True)
            cache_path = cache_dir / (cache["cache_id"] + ".json")
            if not cache_path.exists():
                ar._write_json(cache_path, body)
            ar._write_json(path, state)
        return {"n_images": len(cache["images"]), "cache_id": cache["cache_id"], "n_candidates": sum(len(i["candidates"]) for i in cache["images"])}
    except (CorrectionError, ValueError, KeyError, TypeError) as exc:
        raise ar.ReviewError(422, "CORRECTION_PROPOSALS_INVALID", str(exc)) from exc


def proposals(ar, store, eid, iid):
    path = store.dir(eid) / "proposals.json"
    state = ar._read_json(path) if path.is_file() else {}
    image = state.get("images", {}).get(iid)
    return {"status": "available" if image else "unavailable", "cache_id": (image or {}).get("cache_id"),
            "candidates": (image or {}).get("candidates", []),
            "note": "Ứng viên nghi bỏ sót, chưa xác nhận; số ứng viên không phải số FN." if image else
                    "Ước lượng có thể thiếu box; chưa xác định được vị trí. Chưa nạp cache critic/ứng viên inference."}


def generate_proposals(ar, store, eid, iid, image_bytes):
    """EXPLICIT UI action only. One CPU pass; no GT or fitting; S1 remains immutable."""
    import hashlib
    from m31_core.correction.proposals import low_conf_cache
    from m31_core.correction.estimator import digest
    req = ar._read_json(store.dir(eid) / "request.json")
    if iid not in {i["image_id"] for i in req["items"]}:
        raise ar.ReviewError(404, "PROPOSAL_IMAGE_NOT_FOUND", "Ảnh không thuộc lần đánh giá")
    rt = ar.runtime_for(store.repo_root, req["profile"])
    record = rt.record(iid)
    prov = ar._read_json(store.dir(eid) / "provenance.json")
    if not record or file_sha(rt.s1_path) != prov["detector"]["s1_sha256"]:
        raise ar.ReviewError(409, "PROPOSAL_S1_CHANGED", "S1 đã thay đổi, tạo phiên mới")
    if hashlib.sha256(image_bytes).hexdigest() != record.get("image_sha256"):
        raise ar.ReviewError(409, "PROPOSAL_IMAGE_HASH_MISMATCH", "Ảnh CVAT khác ảnh S1; dùng ảnh gốc đúng hash")
    existing = proposals(ar, store, eid, iid)
    if existing["status"] == "available":
        return {"cached": True, "n_candidates": len(existing["candidates"])}
    raw = rt.profile.get("proposal_weights")
    weights = Path(raw) if raw else None
    if weights is not None and not weights.is_absolute():
        weights = store.repo_root / weights
    if not weights or not weights.is_file():
        raise ar.ReviewError(404, "PROPOSAL_WEIGHTS_MISSING", "Chưa có proposal_weights của đúng checkpoint; cấu hình hoặc nạp cache đã có")
    if file_sha(weights) != rt.manifest["weights_sha256"]:
        raise ar.ReviewError(409, "PROPOSAL_WEIGHTS_MISMATCH", "Weights không đúng checkpoint S1; không fallback")
    # Imports are intentionally lazy: merely opening the server never loads a detector.
    import cv2
    import numpy as np
    from ultralytics import YOLO
    image = cv2.imdecode(np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None or image.shape[:2] != (record["image_height"], record["image_width"]):
        raise ar.ReviewError(422, "PROPOSAL_IMAGE_INVALID", "Ảnh không hợp lệ hoặc sai kích thước")
    # Serialize explicit passes, avoiding multiple large model instances at once.
    lock = _PROPOSAL_PASS_LOCK
    if not lock.acquire(blocking=False):
        raise ar.ReviewError(409, "PROPOSAL_BUSY", "Đang tạo cache cho ảnh khác, đợi rồi thử lại")
    try:
        detector = YOLO(str(weights))
        mapping = rt.manifest.get("extensions", {}).get("p1", {}).get("detector_class_mapping", {})
        if not mapping or set(mapping.values()) != set(rt.manifest["class_names"]) or len(detector.names) != len(mapping):
            raise ar.ReviewError(409, "PROPOSAL_CLASS_MAPPING", "Không xác minh được class mapping cho detector")
        config = {"imgsz": rt.manifest.get("inference_config", {}).get("imgsz", 640),
                  "conf": 0.05, "iou": 0.5, "max_det": 1000, "device": "cpu", "verbose": False, "save": False}
        result = detector.predict(source=image, **config)[0]
        detected = []
        if result.boxes is not None:
            for xy, cls, conf in zip(result.boxes.xyxy.cpu().tolist(), result.boxes.cls.cpu().tolist(), result.boxes.conf.cpu().tolist()):
                name = mapping.get(str(int(cls)))
                if name is None:
                    raise ar.ReviewError(409, "PROPOSAL_CLASS_MAPPING", "Detector xuất class ID ngoài mapping")
                detected.append({"xyxy": xy, "class_name": name, "conf": conf})
        source = {"name": "same_checkpoint_low_conf", "version": "1", "kind": "low_conf_candidates",
                  "weights_sha256": rt.manifest["weights_sha256"], "config": config,
                  "input_sha256": digest({"image": record["image_sha256"], "config": config, "detections": detected}),
                  "note": "Lượt bổ sung do người dùng bấm; không thay S1/PAL5. Chưa kiểm chứng độ chính xác định vị FN."}
        cache = low_conf_cache(record, rt.correction.identity, detected, source)
        return {"cached": False, **import_proposals(ar, store, eid, cache)}
    finally:
        lock.release()


def proposal_decision(ar, store, eid, iid, cid, body):
    reject_ground_truth(body)
    if not isinstance(body, dict):
        raise ar.ReviewError(422, "PROPOSAL_BAD_BODY", "Quyết định phải là JSON object")
    if body.get("state") not in ("pending", "ignored", "accepted", "undone"):
        raise ar.ReviewError(422, "PROPOSAL_BAD_STATE", "Trạng thái proposal không hợp lệ")
    with store.lock(eid):
        path = store.dir(eid) / "proposals.json"
        state = ar._read_json(path) if path.is_file() else {}
        candidates = state.get("images", {}).get(iid, {}).get("candidates", [])
        c = next((c for c in candidates if c["candidate_id"] == cid), None)
        if c is None:
            raise ar.ReviewError(404, "PROPOSAL_NOT_FOUND", "Không có proposal này")
        new = body["state"]
        op_id = body.get("op_id")
        if op_id is not None and (not isinstance(op_id, str) or not 1 <= len(op_id) <= 100):
            raise ar.ReviewError(422, "PROPOSAL_BAD_OPERATION", "op_id không hợp lệ")
        if op_id and c.get("last_operation_id") == op_id:
            if c["state"] != new or (body.get("shape") or {}).get("id") != (c.get("shape") or {}).get("id"):
                raise ar.ReviewError(409, "PROPOSAL_OPERATION_CONFLICT", "op_id đã dùng cho quyết định khác")
            return c
        if c["state"] == "accepted" and new not in ("accepted", "undone"):
            raise ar.ReviewError(409, "PROPOSAL_ALREADY_ADDED", "Đã thêm trên CVAT; phải hoàn tác, không chỉ bỏ qua")
        if new in ("accepted", "undone"):
            if not op_id or body.get("verified") is not True or body.get("confirmed_by_user") is not True:
                raise ar.ReviewError(422, "PROPOSAL_CONFIRM_REQUIRED", "Cần người dùng xác nhận và đọc lại CVAT để xác minh")
            shape = body.get("shape")
            req = ar._read_json(store.dir(eid) / "request.json")
            if not req.get("cvat") or req["cvat"].get("job_id") != body.get("job_id"):
                raise ar.ReviewError(409, "PROPOSAL_JOB_MISMATCH", "Sai Job của lần đánh giá")
            frame = next((r.get("frame") for r in req["items"] if r["image_id"] == iid), None)
            labels = {int(l["id"]): l["name"] for l in body.get("labels", [])}
            result = next(r for r in store.results(eid) if r["image_id"] == iid)
            if (not isinstance(shape, dict) or not isinstance(shape.get("id"), int) or
                    shape.get("type") != "rectangle" or shape.get("frame") != frame or shape.get("label_id") not in labels):
                raise ar.ReviewError(422, "PROPOSAL_BAD_SHAPE", "Shape khôi phục/thêm không khớp frame/nhãn")
            valid_xyxy(shape.get("points"), result["image_width"], result["image_height"])
            if labels[shape["label_id"]] not in ar._read_json(store.dir(eid) / "provenance.json")["detector"]["class_names"]:
                raise ar.ReviewError(422, "PROPOSAL_BAD_LABEL", "Nhãn không thuộc class mapping")
            if new == "accepted" and c["state"] == "accepted" and c["shape"]["id"] != shape["id"]:
                raise ar.ReviewError(409, "PROPOSAL_ALREADY_ADDED", "Proposal đã gắn với shape khác")
            if new == "undone" and (c["state"] != "accepted" or c["shape"]["id"] != shape["id"]):
                raise ar.ReviewError(409, "PROPOSAL_UNDO_MISMATCH", "Shape không phải lần thêm proposal đã ghi nhận")
            c["shape"] = shape
        c.update(state=new, updated_at=ar._now(), last_operation_id=op_id)
        ar._write_json(path, state)
    ar._append_jsonl(store.dir(eid) / "events.jsonl", {"type": "proposal_decision", "ts": ar._now(),
                      "image_id": iid, "candidate_id": cid, "state": new, "shape_id": (c.get("shape") or {}).get("id")})
    return c
