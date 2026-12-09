"""Validated, cached missed-object proposals. Never creates coordinates from counts."""
from __future__ import annotations

import math

from m31_core.guards import reject_ground_truth
from .estimator import CorrectionError, digest

SCHEMA = "m31.correction.proposals.v1"


def low_conf_cache(record, expected_identity, detections, source):
    """Adapt a separate, explicit low-conf pass; unmatched is a proposal, not FN truth."""
    from m31_core.evaluator import box_iou
    reject_ground_truth(record)
    candidates = []
    for b in detections:
        xyxy = valid_xyxy(b["xyxy"], record["image_width"], record["image_height"])
        if any(box_iou(xyxy, p["xyxy"]) >= 0.45 for p in record.get("boxes", [])):
            continue
        candidates.append({"candidate_id": f"lowconf:{len(candidates)}", "xyxy": xyxy,
                           "class_name": b["class_name"], "source_score": b["conf"],
                           "reason": "Ứng viên từ lượt inference conf thấp, chưa khớp box S1 ở IoU 0,45; có thể là false positive."})
    return {"schema_version": SCHEMA, "identity": expected_identity, "source": source,
            "images": [{"image_id": record["image_id"], "image_sha256": record["image_sha256"],
                        "image_width": record["image_width"], "image_height": record["image_height"],
                        "candidates": candidates}]}


def valid_xyxy(xyxy, width, height):
    try:
        values = list(map(float, xyxy))
        x1, y1, x2, y2 = values
        if not all(map(math.isfinite, values)) or not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
            raise ValueError()
        return values
    except (ValueError, TypeError) as exc:
        raise CorrectionError("Tọa độ proposal không hợp lệ hoặc ngoài ảnh") from exc


def validate_cache(cache, expected_identity, records):
    reject_ground_truth(cache)
    if not isinstance(cache, dict):
        raise CorrectionError("Proposal cache phải là JSON object")
    if cache.get("schema_version") != SCHEMA:
        raise CorrectionError("Sai schema proposal cache")
    if cache.get("identity") != expected_identity:
        raise CorrectionError("Proposal cache khác checkpoint/round/class mapping/config/CLC")
    source = cache.get("source", {})
    if not isinstance(source, dict):
        raise CorrectionError("Nguồn proposal không hợp lệ")
    for field in ("name", "version", "kind", "input_sha256"):
        if not isinstance(source.get(field), str) or not source[field] or len(source[field]) > 300:
            raise CorrectionError("Proposal cache thiếu nguồn/phiên bản/hash")
    if len(source["input_sha256"]) != 64 or any(ch not in "0123456789abcdef" for ch in source["input_sha256"]):
        raise CorrectionError("Hash nguồn proposal không phải SHA-256")
    if source["kind"] not in ("label_critic", "low_conf_candidates"):
        raise CorrectionError("Chỉ hỗ trợ proposal từ critic hoặc cache ứng viên inference")
    images = cache.get("images")
    if not isinstance(images, list) or not images or len(images) > 20000:
        raise CorrectionError("Danh sách ảnh proposal không hợp lệ")
    seen, out = set(), []
    for image in images:
        if not isinstance(image, dict):
            raise CorrectionError("Bản ghi ảnh proposal không hợp lệ")
        iid = image.get("image_id")
        if iid in seen or iid not in records:
            raise CorrectionError("Proposal image thiếu/trùng/không thuộc lần đánh giá")
        seen.add(iid)
        record = records[iid]
        if (image.get("image_sha256") != record.get("image_sha256") or
                image.get("image_width") != record.get("image_width") or image.get("image_height") != record.get("image_height")):
            raise CorrectionError("Proposal không khớp hash hoặc kích thước ảnh S1")
        candidates = image.get("candidates")
        if not isinstance(candidates, list) or len(candidates) > 1000:
            raise CorrectionError("Số proposal trên ảnh không hợp lệ")
        ids, clean = set(), []
        for c in candidates:
            if not isinstance(c, dict):
                raise CorrectionError("Bản ghi candidate không hợp lệ")
            cid = c.get("candidate_id")
            if not isinstance(cid, str) or not cid or len(cid) > 200 or cid in ids or '/' in cid or '\\' in cid:
                raise CorrectionError("candidate_id thiếu/trùng")
            ids.add(cid)
            cls = c.get("class_name")
            if cls is not None and cls not in expected_identity["class_names"]:
                raise CorrectionError("Nhãn proposal không thuộc class mapping")
            score = c.get("source_score")
            if score is not None and (isinstance(score, bool) or not isinstance(score, (int, float)) or not math.isfinite(score) or not 0 <= score <= 1):
                raise CorrectionError("Điểm nguồn proposal không hợp lệ")
            evidence = c.get("reason", "Ứng viên từ nguồn bổ sung; cần người dùng xác nhận")
            if not isinstance(evidence, str) or len(evidence) > 2000:
                raise CorrectionError("Lý do proposal không hợp lệ")
            clean.append({"candidate_id": cid, "image_id": iid, "class_name": cls,
                          "xyxy": valid_xyxy(c.get("xyxy"), record["image_width"], record["image_height"]),
                          "source_score": score, "reason": evidence, "state": "pending", "source": source,
                          "note": "Nghi bỏ sót, chưa xác nhận. Điểm nguồn không phải p_tp của CLC."})
        out.append({"image_id": iid, "candidates": clean})
    return {"schema_version": SCHEMA, "cache_id": digest(cache), "identity": expected_identity, "source": source,
            "images": out, "note": "Số proposal không phải số FN; không có tọa độ nào được suy ra từ số đếm."}
