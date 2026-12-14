"""XML review in the CVAT extension. Reads original Job images supplied by the
browser, scores uploaded boxes through ace_dataset, and publishes ops snapshots.
Never imports annotations into CVAT, reads GT, or changes the uploaded XML.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
import threading
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath

from autocvat.services import ace_dataset as DS
from autocvat.services import ace_review as AR
from autocvat.services import live_prelabel as LP
from autocvat.services import ops_route_service as OPS
from autocvat.services.annotation_baseline import before_tool, summarize
from autocvat.services.annotation_clc import method as scoring_method
from autocvat.services.studio_storage import data_folder

STORE = Path("runs") / "ace_xml_sessions"
MAX_XML_BYTES = 20 * 1024 * 1024
_LOCKS: dict[str, threading.Lock] = {}


def _error(code, message, status=400):
    return AR.ReviewError(status, code, message)


def _name(value):
    return str(value or "").replace("\\", "/").removeprefix("./")


def _parse(text):
    if not isinstance(text, str) or not text.strip() or len(text.encode("utf-8")) > MAX_XML_BYTES:
        raise _error("XML_SIZE", "Chọn XML có nội dung, tối đa 20 MB.")
    if re.search(r"<!\s*(DOCTYPE|ENTITY)", text, re.I):
        raise _error("XML_ENTITY", "Không nhận XML có DTD/entity.")
    try:
        tree = ET.fromstring(text)
    except ET.ParseError as exc:
        raise _error("XML_INVALID", f"XML không hợp lệ: {exc}") from exc
    if tree.tag != "annotations" or tree.find("track") is not None:
        raise _error("XML_FORMAT", "Cần CVAT for images XML, box 2D; chưa hỗ trợ track/video.")
    images = tree.findall("image")
    if not images or len(images) > 20000:
        raise _error("XML_IMAGES", "XML cần có từ 1 đến 20.000 mục image.")
    names = set()
    for im in images:
        name = _name(im.get("name"))
        if not name or name in names:
            raise _error("XML_DUPLICATE", f"Tên ảnh XML rỗng hoặc trùng: {name!r}")
        names.add(name)
        try:
            w, h = int(im.get("width", "")), int(im.get("height", ""))
            if w <= 0 or h <= 0:
                raise ValueError()
        except ValueError as exc:
            raise _error("XML_DIMENSIONS", f"Kích thước XML không hợp lệ: {name}") from exc
        if any(c.tag != "box" for c in im):
            raise _error("XML_SHAPE", f"{name}: chỉ hỗ trợ box 2D, chưa nhập polygon/mask/tag.")
    return images


def create(root: Path, body: dict):
    selected_method = scoring_method(body.get('scoring_method','clc'))
    if selected_method == "vlm":
        raise _error("VLM_PROFILE_INVALID","Dùng Studio để chấm XML bằng Qwen3-VL.",422)
    text = body.get("xml_text")
    images = _parse(text)
    profile = body.get("profile")
    AR.runtime_for(root, profile)
    job = str(body.get("job_id") or "")
    if not re.fullmatch(r"[1-9][0-9]{0,14}", job):
        raise _error("XML_JOB", "Mở một Job CVAT hợp lệ trước khi chọn XML.")
    frames = body.get("frames")
    if not isinstance(frames, list) or not frames or len(frames) > 20000:
        raise _error("XML_FRAMES", "Thiếu danh sách frame của Job.")
    seen_frames = set()
    for f in frames:
        if not isinstance(f, dict) or type(f.get("frame")) is not int or f["frame"] < 0 or not _name(f.get("name")):
            raise _error("XML_FRAME", "Frame/tên ảnh Job không hợp lệ.")
        if f["frame"] in seen_frames:
            raise _error("XML_FRAME", "Danh sách frame bị trùng.")
        seen_frames.add(f["frame"])
    mapped, used = [], set()
    # Exact path first, basename only if unique. XML image id/order is never a frame mapping.
    for im in images:
        name = _name(im.get("name"))
        matches = [f for f in frames if _name(f["name"]) == name]
        if not matches:
            matches = [f for f in frames if PurePosixPath(_name(f["name"])).name == PurePosixPath(name).name]
        if len(matches) != 1 or matches[0]["frame"] in used:
            raise _error("XML_MAPPING", f"Ảnh {name!r} không khớp duy nhất trong Job này. Không dùng thứ tự/id XML để đoán frame.")
        f = matches[0]
        w, h = int(im.get("width")), int(im.get("height"))
        if (f.get("width") is not None and f["width"] != w) or (f.get("height") is not None and f["height"] != h):
            raise _error("XML_DIMENSIONS", f"XML và ảnh Job khác kích thước: {name}")
        used.add(f["frame"])
        mapped.append({"frame": f["frame"], "name": f["name"], "xml_name": im.get("name"),
                       "width": w, "height": h, "n_boxes": len(im.findall("box"))})
    sid = "xml_" + uuid.uuid4().hex
    d = data_folder(root, STORE) / sid
    d.mkdir(parents=True)
    data = text.encode("utf-8")
    (d / "original.xml").write_bytes(data)
    meta = {"session_id": sid, "job_id": job, "profile": profile, "filename": str(body.get("filename") or "annotations.xml"),
            "xml_sha256": hashlib.sha256(data).hexdigest(), "created_at": AR._now(), "frames": mapped, "items": {},
            'annotation_source':'xml', 'n_job_frames':len(frames),
            'scoring_method':selected_method,
            "note": "Chỉ nhập tên lớp và tọa độ box. Thuộc tính/occluded/z-order XML chưa được áp dụng. "
                    + ("CLC chỉ chấm khi xác minh được đặc trưng của đúng box; điểm chưa hiệu chỉnh. " if selected_method == 'clc' else
                       "Điểm đối chiếu là mức khớp với model, không phải xác suất đúng. ")
                    + "Chưa ghi annotation lên CVAT."}
    AR._write_json(d / "session.json", meta)
    return summary(root, sid, job)


def _load(root, sid, job):
    if not re.fullmatch(r"xml_[0-9a-f]{32}", str(sid)):
        raise _error("XML_SESSION", "Mã phiên XML không hợp lệ.")
    d = data_folder(root, STORE) / sid
    if not (d / "session.json").is_file():
        raise _error("XML_SESSION", "Không tìm thấy phiên XML.", 404)
    meta = AR._read_json(d / "session.json")
    if meta["job_id"] != str(job):
        raise _error("XML_WRONG_JOB", "Phiên XML thuộc Job khác. Mở đúng Job hoặc chọn lại XML.", 409)
    if hashlib.sha256((d / "original.xml").read_bytes()).hexdigest() != meta["xml_sha256"]:
        raise _error("XML_CHANGED", "XML gốc đã bị thay đổi; chọn lại file để tạo phiên mới.", 409)
    return d, meta


def summary(root, sid, job):
    _, meta = _load(root, sid, job)
    rows, results = [], []
    for f in meta["frames"]:
        item = meta["items"].get(str(f["frame"]))
        row = {**f, "processed": False}
        if item and meta.get('scoring_method') in ('clc','reference','annotation'):
            r = DS.get_item(root, item["dataset_id"], item["image_id"])["results"].get("annotation")
            if r and r.get('scoring_method') == meta.get('scoring_method'):
                baseline = before_tool(r)
                row.update(processed=True, route=r["decision"]["route"], outcome=r["outcome"], draft=r["draft"], before_tool=baseline)
                results.append({**r, 'frame': f['frame'], 'image_name': f['name']})
        rows.append(row)
    from autocvat.services.annotation_classes import report
    classes = AR.runtime_for(root, meta['profile']).manifest.get('class_names', [])
    return {**{k: v for k, v in meta.items() if k not in ("frames", "items")}, "frames": rows,
            'class_report': report(results, classes, len(rows), meta.get('scoring_method')),
            'before_tool': summarize(results, len(rows)), 'requires_method_selection':meta.get('scoring_method') not in ('clc','reference','annotation')}


def create_cvat(root, body):
    """Source adapter only: preserve Job rectangles, then reuse the XML annotation scorer."""
    annotations, labels, frames = body.get('annotations'), body.get('labels'), body.get('frames')
    if not isinstance(annotations, dict) or not isinstance(annotations.get('shapes'), list):
        raise _error('CVAT_ANNOTATIONS', 'Thiếu annotation snapshot của Job.')
    if annotations.get('tracks') or annotations.get('tags'):
        raise _error('CVAT_SHAPES', 'Luồng này chỉ chấm box 2D; Job có track/tag, chưa được hỗ trợ.')
    if not isinstance(labels, list) or not labels or not isinstance(frames, list) or not frames:
        raise _error('CVAT_METADATA', 'Thiếu nhãn hoặc danh sách ảnh của Job.')
    mapping = {}
    for label in labels:
        if not isinstance(label, dict) or type(label.get('id')) is not int or not isinstance(label.get('name'), str) or not label['name'].strip() or label['id'] in mapping:
            raise _error('CVAT_LABEL', 'Danh sách nhãn Job không hợp lệ.')
        mapping[label['id']] = label['name']
    grouped = {}
    for shape in annotations['shapes']:
        if not isinstance(shape,dict) or type(shape.get('frame')) is not int:
            raise _error('CVAT_SHAPE', 'Shape thiếu frame hợp lệ.')
        grouped.setdefault(shape['frame'], []).append(shape)
    tree = ET.Element('annotations')
    frame_set = set()
    for f in frames:
        if not isinstance(f, dict) or type(f.get('frame')) is not int or f['frame'] < 0 or f['frame'] in frame_set:
            raise _error('CVAT_FRAME', 'Frame bị thiếu hoặc trùng.')
        if any(type(f.get(k)) is not int or f[k] <= 0 for k in ('width','height')) or not isinstance(f.get('name'), str):
            raise _error('CVAT_DIMENSIONS', 'Thiếu tên hoặc kích thước ảnh Job.')
        frame_set.add(f['frame'])
        image = ET.SubElement(tree, 'image', id=str(f['frame']), name=f['name'], width=str(f['width']), height=str(f['height']))
        for shape in grouped.get(f['frame'], []):
            points = shape.get('points')
            if shape.get('type') != 'rectangle' or type(shape.get('label_id')) is not int or shape.get('label_id') not in mapping or not isinstance(points, list) or len(points) != 4:
                raise _error('CVAT_SHAPE', 'Chỉ hỗ trợ box 2D có lớp trong Job; không bỏ qua shape khác.')
            if any(isinstance(v,bool) or not isinstance(v,(float,int)) or not math.isfinite(v) for v in points + [shape.get('rotation',0)]):
                raise _error('CVAT_GEOMETRY', 'Tọa độ hoặc góc xoay không hợp lệ.')
            ET.SubElement(image, 'box', label=mapping[shape['label_id']], rotation=str(shape.get('rotation',0)),
                          **dict(zip(('xtl','ytl','xbr','ybr'), map(str, points))))
    digest = body.get('annotation_digest')
    if not isinstance(digest,str) or not re.fullmatch(r'[a-f0-9]{16}:\d+',digest):
        raise _error('CVAT_DIGEST', 'Thiếu dấu kiểm tra annotation snapshot.')
    s = create(root, {**body, 'xml_text': ET.tostring(tree, encoding='unicode'), 'filename':'Nhãn trên CVAT'})
    d, meta = _load(root, s['session_id'], body.get('job_id'))
    meta.update(annotation_source='cvat', annotation_digest=digest)
    AR._write_json(d / 'original_annotations.json', annotations)
    AR._write_json(d / 'session.json', meta)
    return summary(root, s['session_id'], body.get('job_id'))


def process_frame(root, sid, body, *, loader=None):
    """Original pixels are mandatory, including on reopen, to check mapping and changed images.
    A processed item reuses its stored decision; reopening does not silently rescore/reset the draft.
    """
    with _LOCKS.setdefault(sid, threading.Lock()):
        d, meta = _load(root, sid, body.get("job_id"))
        if meta.get('scoring_method') not in ('clc','reference','annotation'):
            raise _error('SCORING_METHOD_REQUIRED','Phiên cũ chưa ghi bộ chấm. Chọn CLC hoặc Đối chiếu thử nghiệm và tạo phiên mới.',409)
        if body.get('scoring_method',meta['scoring_method']) != meta['scoring_method']:
            raise _error('SCORING_METHOD_CHANGED','Bộ chấm đã đổi; tạo phiên mới để không trộn điểm.',409)
        if meta.get('annotation_source') == 'cvat' and body.get('annotation_digest') != meta['annotation_digest']:
            raise _error('CVAT_CHANGED', 'Annotation trên Job đã đổi. Chấm lại để tránh dùng điểm cũ.', 409)
        frame = OPS._frame(body.get("frame"))
        f = next((v for v in meta["frames"] if v["frame"] == frame), None)
        if f is None:
            raise _error("XML_FRAME", "Frame không có trong XML đã chọn.")
        if _name(body.get("name")) != _name(f["name"]):
            raise _error("XML_MAPPING", "Tên ảnh hiện tại khác ánh xạ XML đã kiểm tra.", 409)
        try:
            data, image = LP.decode_image(body.get("image_base64"))
        except LP.LiveError as exc:
            raise _error(exc.code, exc.message, exc.status) from exc
        h, w = image.shape[:2]
        if (w, h) != (f["width"], f["height"]):
            raise _error("XML_DIMENSIONS", "Ảnh gốc và XML khác kích thước; không co giãn box tự động.", 409)
        sha = hashlib.sha256(data).hexdigest()
        item = meta["items"].get(str(frame))
        if item and item["image_sha256"] != sha:
            raise _error("XML_PIXELS_CHANGED", "Ảnh Job đã đổi nội dung; tạo phiên XML mới.", 409)
        if not item:
            im = next(v for v in _parse((d / "original.xml").read_text(encoding="utf-8")) if v.get("name") == f["xml_name"])
            one = ET.Element("annotations")
            one_im = copy.deepcopy(im)
            base = PurePosixPath(_name(f["name"])).name
            one_im.set("name", base)
            one.append(one_im)
            ds = DS.create_dataset(root, meta["profile"], [(base, data), ("annotations.xml", ET.tostring(one, encoding="utf-8"))],
                                   f"XML {sid} · Job {meta['job_id']} frame {frame}")
            row = ds["items"][0]
            item = {"dataset_id": ds["dataset"]["dataset_id"], "image_id": row["image_id"], "image_sha256": sha}
            meta["items"][str(frame)] = item
            AR._write_json(d / "session.json", meta)
        res = DS.get_item(root, item["dataset_id"], item["image_id"])["results"].get("annotation")
        from autocvat.services.annotation_review import ASSESSMENT_VERSION
        old_clc_transport = (res is not None and res.get('scoring_method') == 'clc' and
                             res.get('stages', {}).get('scoring', {}).get('status') == 'ok' and
                             'effort_proxy' not in res['decision'].get('route_proxy', {}))
        if res is None or old_clc_transport or res.get('scoring_method') != meta['scoring_method'] or (res.get("scorer", {}).get("score_kind") == "reference_agreement" and
                           res["decision"].get("repair_review_version", 0) < ASSESSMENT_VERSION):
            res = DS.process_item(root, item["dataset_id"], item["image_id"], "annotation", loader=loader,scoring_method=meta['scoring_method'])
        snap = OPS._save_snapshot(root, meta["job_id"], frame, {
            "source": "uploaded_xml", "xml_session_id": sid, "xml_sha256": meta["xml_sha256"],
            'annotation_source': meta.get('annotation_source','xml'), 'before_tool': before_tool(res),
            'scoring_method':meta['scoring_method'], 'feature_binding':res.get('feature_binding'),
            "dataset_id": item["dataset_id"], "image_id": item["image_id"], "result_id": res["result_id"],
            "image_name": f["name"], "image_width": w, "image_height": h, "image_sha256": sha,
            "model": res.get("model"), "scorer": res["decision"].get("scorer"),
            "ops_policy": res["decision"].get("policy"), "decision": res["decision"],
            "missing_candidates": res.get("missing_candidates", []),
            "score": res.get("score"), "stages": res["stages"], "outcome": res["outcome"]})
        return {**snap, "draft": res["draft"], "profile": meta["profile"]}


def save_draft(root, sid, body):
    with _LOCKS.setdefault(sid, threading.Lock()):
        _, meta = _load(root, sid, body.get("job_id"))
        if meta.get('scoring_method') not in ('clc','reference','annotation'):
            raise _error('SCORING_METHOD_REQUIRED','Phiên cũ chưa chọn bộ chấm; tạo phiên mới.',409)
        snap = OPS.load_snapshot(root, meta["job_id"], body.get("snapshot_id"))
        if snap.get('scoring_method') != meta['scoring_method']:
            raise _error('SCORING_METHOD_CHANGED','Snapshot không thuộc bộ chấm của phiên này.',409)
        if snap.get("xml_session_id") != sid:
            raise _error("XML_SNAPSHOT", "Kết quả chấm thuộc phiên XML khác.", 409)
        if snap["decision"]["auto_blocked"] and body.get("route") != "Manual":
            raise _error("XML_UNSCORED", "XML chưa chấm được: chưa cho gửi Full/Hybrid. Kiểm tra bộ chấm trước.", 409)
        return DS.save_draft(root, snap["dataset_id"], snap["image_id"], {
            "source": "annotation", "result_id": snap["result_id"], "route": body.get("route"),
            "selected_box_ids": body.get("selected_box_ids"), "override_reason": body.get("override_reason"),
            "edits": body.get("edits"), "reviewed_original_ids": body.get("reviewed_original_ids"),
            "added_candidate_ids": body.get("added_candidate_ids")})
