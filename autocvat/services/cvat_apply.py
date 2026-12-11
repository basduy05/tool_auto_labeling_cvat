"""Apply a confirmed standalone draft to CVAT (only after the user confirms in the app).

plan   : read-only. Resolves the target (existing Job, or a new Task to be created), maps images to frames by
         file name, maps labels by name, checks geometry and duplicates (IoU >= 0.9 with existing shapes), records
         the annotation digest. Nothing is written.
apply  : journal BEFORE any write; existing Job -> digest must still match the plan (stale -> refuse);
         PATCH ?action=create once; a lost/ambiguous response -> phase 'unknown', never re-sent; read back (GET)
         and match every requested shape -> box_id -> shape id mapping; only then 'verified'.
reconcile: GET only. undo: deletes only the shapes this apply created and only if unchanged; a created Task is
         never deleted. Never deletes pre-existing annotations, never completes a Job.
The CVAT token is passed per request and never written to disk or logs.
"""
from __future__ import annotations

import hashlib
import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

from autocvat.services import ace_dataset as DS
from autocvat.services import ace_review as AR

REJECT_STATUSES = {400, 401, 403, 404, 405, 409, 410, 415, 422}
DUP_IOU = 0.9


class CvatRejected(Exception):
    def __init__(self, status: int, text: str):
        super().__init__(f"CVAT từ chối (HTTP {status}): {text[:300]}")
        self.status = status


class CvatUnknown(Exception):
    """Request may or may not have been applied (timeout, connection lost, 5xx after send)."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _err(status: int, code: str, msg: str) -> AR.ReviewError:
    return AR.ReviewError(status, code, msg)


class Client:
    """Thin CVAT REST client. `http` defaults to requests.Session; tests inject a fake."""

    def __init__(self, base_url: str, token: str, http=None, timeout: float = 45.0):
        base = str(base_url or "").strip().rstrip("/")
        if not base.startswith(("http://", "https://")):
            raise _err(400, "CVAT_BAD_URL", "Địa chỉ CVAT phải bắt đầu bằng http:// hoặc https://")
        if not str(token or "").strip():
            raise _err(400, "CVAT_NO_TOKEN", "Chưa nhập token CVAT")
        tok = str(token).strip()
        self.base = base
        self.headers = {"Authorization": tok if tok.lower().startswith("token ") else f"Token {tok}"}
        if http is None:
            import requests
            http = requests.Session()
        self.http = http
        self.timeout = timeout

    def req(self, method: str, path: str, *, write: bool = False, raw: bool = False, **kw) -> Any:
        url = self.base + path
        try:
            r = self.http.request(method, url, headers=self.headers, timeout=kw.pop("timeout", self.timeout), **kw)
        except Exception as exc:  # timeout / connection reset
            if write:
                raise CvatUnknown(f"Mất phản hồi khi {method} {path}: {type(exc).__name__}") from exc
            raise _err(502, "CVAT_UNREACHABLE", f"Không kết nối được CVAT ({type(exc).__name__}): {exc}") from exc
        if r.status_code >= 400:
            if r.status_code in REJECT_STATUSES:
                if write:
                    raise CvatRejected(r.status_code, r.text)
                raise _err(502 if r.status_code >= 500 else r.status_code, "CVAT_HTTP_" + str(r.status_code),
                           f"CVAT trả HTTP {r.status_code} cho {method} {path}: {r.text[:200]}")
            if write:
                raise CvatUnknown(f"CVAT trả HTTP {r.status_code} sau khi gửi {method} {path}; có thể đã ghi")
            raise _err(502, "CVAT_HTTP_" + str(r.status_code), f"CVAT trả HTTP {r.status_code} cho {method} {path}")
        if raw:
            if len(r.content) > 25 * 1024 * 1024:
                raise _err(413, 'CVAT_FRAME_SIZE', 'Ảnh CVAT vượt 25 MB.')
            return r.content
        txt = r.text or ""
        return r.json() if txt.strip() else {}

    def get(self, path: str, **kw):
        return self.req("GET", path, **kw)

    def all_pages(self, path: str, params: Mapping[str, Any]) -> List[dict]:
        out, page = [], 1
        while True:
            data = self.get(path, params={**params, "page": page, "page_size": 200})
            out += data.get("results") or []
            if not data.get("next"):
                return out
            page += 1


# ---------------------------------------------------------------- helpers
def canonical(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: canonical(v[k]) for k in sorted(v)}
    if isinstance(v, list):
        items = [canonical(x) for x in v]
        if items and all(isinstance(x, dict) and "id" in x for x in items):
            items.sort(key=lambda x: x["id"])
        return items
    return v


def digest(ann: Mapping[str, Any], exclude_ids: Optional[set] = None) -> str:
    rest = {k: v for k, v in ann.items() if k != "version"}
    if exclude_ids:
        rest["shapes"] = [s for s in rest.get("shapes") or [] if s.get("id") not in exclude_ids]
    return hashlib.sha256(json.dumps(canonical(rest), sort_keys=True).encode()).hexdigest()


def iou(a: Sequence[float], b: Sequence[float]) -> float:
    i = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i
    return i / u if u > 0 else 0.0


def _norm(s: Any) -> str:
    return " ".join(str(s or "").lower().replace("_", " ").replace("-", " ").split())


def _shape(frame: int, label: Mapping[str, Any], xyxy: Sequence[float]) -> Dict[str, Any]:
    attrs = [{"spec_id": int(a["id"]), "value": str(a.get("default_value") if a.get("default_value") is not None else (a.get("values") or [""])[0])}
             for a in label.get("attributes") or []]
    return {"type": "rectangle", "frame": int(frame), "label_id": int(label["id"]), "points": [float(v) for v in xyxy],
            "occluded": False, "outside": False, "z_order": 0, "rotation": 0, "attributes": attrs, "source": "auto", "group": 0}


def _matches(got: Mapping[str, Any], want: Mapping[str, Any]) -> bool:
    return (got.get("type") == "rectangle" and got.get("frame") == want["frame"] and got.get("label_id") == want["label_id"]
            and len(got.get("points") or []) == 4 and all(abs(float(a) - float(b)) <= 0.01 for a, b in zip(got["points"], want["points"])))


def _content_key(s: Mapping[str, Any]) -> str:
    return json.dumps(canonical({k: v for k, v in s.items() if k not in ("id", "source")}), sort_keys=True)


def _dir(root: Path, dataset_id: str) -> Path:
    d = DS.ds_dir(root, dataset_id) / "cvat"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _save(path: Path, obj: Any) -> None:
    DS._write(path, obj)


# ---------------------------------------------------------------- plan (read-only)
def plan(root: Path, dataset_id: str, body: Mapping[str, Any], client: Client) -> Dict[str, Any]:
    source = body.get("source") or "detector"
    _, ds, _ = DS._dataset(root, dataset_id)
    image_ids = body.get("image_ids") or [i["image_id"] for i in ds["images"]]
    if 'image_ids' in body and (not isinstance(body['image_ids'], list) or not body['image_ids'] or
                               any(not isinstance(i,str) for i in body['image_ids']) or len(set(body['image_ids'])) != len(body['image_ids'])):
        raise _err(400,'CVAT_EMPTY_SCOPE','Chọn ít nhất một ảnh, không trùng ID, để kiểm tra bản gửi.')
    drafts = DS.drafts_for_apply(root, dataset_id, image_ids, source,
        scoring_method=body.get('scoring_method', 'clc') if source == 'annotation' else body.get('scoring_method'),
        prelabel_pipeline=body.get('prelabel_pipeline') if source == 'detector' else None)
    target = body.get("target") or {}
    mode = target.get("mode")
    blocked, items = [], []
    if mode == "existing_job":
        job_id = int(target.get("job_id") or 0)
        if job_id <= 0:
            raise _err(400, "CVAT_BAD_JOB", "Nhập Job ID hợp lệ")
        job = client.get(f"/api/jobs/{job_id}")
        meta = client.get(f"/api/jobs/{job_id}/data/meta")
        start = int(job.get("start_frame", 0))
        frames = {}
        for k, f in enumerate(meta.get("frames") or []):
            frames.setdefault(str(f.get("name", "")).replace("\\", "/").rsplit("/", 1)[-1], start + k)
        deleted = set(int(x) for x in meta.get("deleted_frames") or [])
        labels = client.all_pages("/api/labels", {"job_id": job_id})
        ann = client.get(f"/api/jobs/{job_id}/annotations/")
        target_desc = {"mode": mode, "job_id": job_id, "task_id": job.get("task_id"), "stage": job.get("stage"),
                       "state": job.get("state"), "n_frames": len(frames)}
        base_digest, base_version = digest(ann), ann.get("version")
        existing = ann.get("shapes") or []
    elif mode == "new_task":
        name = str(target.get("task_name") or ds["name"]).strip()[:200]
        project_id = target.get("project_id")
        if project_id:
            labels = client.all_pages("/api/labels", {"project_id": int(project_id)})
        else:
            rt = AR.runtime_for(root, ds["profile"])
            labels = [{"id": None, "name": c, "attributes": []} for c in rt.manifest.get("class_names") or []]
        frames = None
        deleted, existing = set(), []
        target_desc = {"mode": mode, "task_name": name, "project_id": int(project_id) if project_id else None,
                       "labels_source": "project" if project_id else "lớp của model (tạo cùng Task)"}
        base_digest, base_version = None, None
    else:
        raise _err(400, "CVAT_BAD_MODE", "target.mode phải là existing_job hoặc new_task")
    by_label = {_norm(l["name"]): l for l in labels if l.get("type") in (None, "any", "rectangle")}
    n_send = n_manual = 0
    for dr in drafts:
        it = {"image_id": dr["image_id"], "file_name": dr["file_name"], "route": dr["route"], "status": "ok", "problems": [],
              "boxes": [], 'result_id':dr.get('result_id'),'draft_digest':dr.get('draft_digest'),
              'scoring_method':dr.get('scoring_method')}
        if dr["status"] != "ok":
            it.update(status="blocked", problems=["Còn box cần duyệt đổi lớp/chỉnh vị trí" if dr["status"] == "pending_repairs" else "Ảnh chưa được xử lý/định tuyến"])
        elif dr["route"] is None:
            it.update(status="blocked", problems=["Chưa có đề xuất tự động và bạn chưa chọn tuyến (chọn Manual nếu không muốn gửi box)"])
        elif not dr.get('draft_saved'):
            it.update(status='blocked', problems=['Ảnh chưa được người dùng duyệt. Đồng ý và lưu bản nháp trước khi gửi.'])
        if frames is not None:
            fr = frames.get(dr["file_name"])
            if fr is None or fr in deleted:
                it["status"] = "blocked"; it["problems"].append("Không tìm thấy ảnh cùng tên trong Job (hoặc frame đã bị xóa)")
            it["frame"] = fr
        for b in dr["boxes"]:
            lab = by_label.get(_norm(b["class_name"]))
            prob = None
            if lab is None:
                prob = f"Lớp {b['class_name']} không có trong {'Job' if mode == 'existing_job' else 'project'}"
            elif frames is not None and it.get("frame") is not None:
                dup = [s for s in existing if s.get("frame") == it["frame"] and s.get("type") == "rectangle"
                       and len(s.get("points") or []) == 4 and iou(s["points"], b["xyxy"]) >= DUP_IOU]
                if dup:
                    prob = f"Trùng (IoU ≥ {DUP_IOU}) với shape #{dup[0].get('id')} đã có; bỏ chọn box này"
            it["boxes"].append({**b, "label_name": lab["name"] if lab else None, "problem": prob})
            if prob:
                it["status"] = "blocked"; it["problems"].append(f"{b['box_id']}: {prob}")
        if dr["route"] == "Manual":
            n_manual += 1
        if it["status"] == "ok":
            n_send += len(it["boxes"])
        else:
            blocked.append(it)
        items.append(it)
    plan_id = uuid.uuid4().hex[:12]
    out = {"schema_version": "m31.ace.cvat_plan.v1", "plan_id": plan_id, "dataset_id": dataset_id, "source": source,
           "created_at": _now(), "cvat_url": client.base, "target": target_desc, "base_digest": base_digest,
           'scoring_method':body.get('scoring_method','clc') if source=='annotation' else body.get('scoring_method'),
           'prelabel_pipeline':body.get('prelabel_pipeline') if source=='detector' else None,
           "base_version": base_version, "items": items,
           "counts": {"images": len(items), "images_blocked": len(blocked), "images_manual": n_manual, "boxes_to_send": n_send,
                      "images_new_task_upload": len(items) if mode == "new_task" else 0},
           "ready": not blocked, "writes": "Chưa ghi gì. Bấm xác nhận để ghi.",
           "manual_images": [i["file_name"] for i in items if i["route"] == "Manual"],
           "existing_annotations": ("Annotation đang có trên Job được giữ nguyên: chỉ THÊM box của bản nháp. Ảnh Manual không gửi box "
                                    "và không xóa gì; tool không gửi DELETE trong bước này."
                                    if mode == "existing_job" else "Task mới chưa có annotation; chỉ thêm box của bản nháp."),
           "warning": ("Job đích không được còn chỉnh sửa chưa lưu trong CVAT; nếu annotation thay đổi sau bước này, lần ghi sẽ bị từ chối."
                       if mode == "existing_job" else "Một Task mới sẽ được tạo với các ảnh trên; Task không bao giờ tự bị xóa.")}
    _save(_dir(root, dataset_id) / f"plan_{plan_id}.json", out)
    return out


# ---------------------------------------------------------------- apply
def _journal_path(root: Path, dataset_id: str, plan_id: str) -> Path:
    if not str(plan_id).isalnum():
        raise _err(400, "CVAT_BAD_PLAN", "plan_id không hợp lệ")
    return _dir(root, dataset_id) / f"apply_{plan_id}.json"


def apply(root: Path, dataset_id: str, body: Mapping[str, Any], client: Client, *, sleep: Callable[[float], None] = time.sleep) -> Dict[str, Any]:
    if body.get("confirm") is not True:
        raise _err(400, "CVAT_NOT_CONFIRMED", "Cần xác nhận rõ ràng (confirm=true) trước khi ghi CVAT")
    plan_id = str(body.get("plan_id") or "")
    jp = _journal_path(root, dataset_id, plan_id)
    pp = _dir(root, dataset_id) / f"plan_{plan_id}.json"
    if not pp.is_file():
        raise _err(404, "CVAT_PLAN_NOT_FOUND", "Không có kế hoạch này; lập kế hoạch lại")
    pl = DS._read(pp)
    if pl["cvat_url"] != client.base:
        raise _err(409, "CVAT_URL_CHANGED", "Địa chỉ CVAT khác lúc lập kế hoạch")
    if not pl["ready"]:
        raise _err(409, "CVAT_PLAN_BLOCKED", "Kế hoạch còn ảnh/box bị chặn; sửa bản nháp rồi lập kế hoạch lại")
    with DS._lock(dataset_id):
        if jp.is_file():
            j = DS._read(jp)
            raise _err(409, "CVAT_ALREADY_APPLIED", f"Kế hoạch này đã được áp dụng (trạng thái {j['phase']}); không gửi lại. "
                       "Dùng Đối soát hoặc lập kế hoạch mới.")
        # drafts must not have changed since the plan
        now = {d["image_id"]: d for d in DS.drafts_for_apply(root, dataset_id, [i["image_id"] for i in pl["items"]], pl["source"],scoring_method=pl.get('scoring_method'),prelabel_pipeline=pl.get('prelabel_pipeline'))}
        for it in pl["items"]:
            current = now[it['image_id']]
            if (current.get('status') != 'ok' or not current.get('draft_saved') or
                    current.get('result_id') != it.get('result_id') or current.get('draft_digest') != it.get('draft_digest')):
                raise _err(409,'CVAT_DRAFT_CHANGED','Kết quả hoặc xác nhận review đã đổi. Duyệt và lập bản gửi lại trước khi ghi CVAT.')
            if [(b["box_id"], b["class_name"], b["xyxy"]) for b in it["boxes"]] != \
               [(b["box_id"], b["class_name"], b["xyxy"]) for b in now[it["image_id"]]["boxes"]] or it["route"] != now[it["image_id"]]["route"]:
                raise _err(409, "CVAT_DRAFT_CHANGED", f"Bản nháp ảnh {it['image_id']} đã đổi sau khi lập kế hoạch; lập kế hoạch lại")
        j = {"schema_version": "m31.ace.cvat_apply.v1", "plan_id": plan_id, "dataset_id": dataset_id, "phase": "intent",
             "target": pl["target"], "started_at": _now(), "events": [{"at": _now(), "phase": "intent"}]}
        DS._write(jp, j)
    try:
        if pl["target"]["mode"] == "existing_job":
            return _apply_existing(root, pl, j, jp, client)
        return _apply_new_task(root, pl, j, jp, client, sleep)
    except AR.ReviewError as exc:  # read failures before any write
        if j["phase"] in ("intent",):
            _phase(jp, j, "failed", f"{exc.code}: {exc.message}")
        raise


def _phase(jp: Path, j: Dict[str, Any], phase: str, message: str, **extra) -> None:
    j.update(phase=phase, message=message, **extra)
    j["events"].append({"at": _now(), "phase": phase, "message": message})
    DS._write(jp, j)


def _labels(client: Client, **params) -> Dict[str, dict]:
    return {_norm(l["name"]): l for l in client.all_pages("/api/labels", params)}


def _requested(pl: Mapping[str, Any], labels: Mapping[str, dict], frame_of: Callable[[Mapping[str, Any]], int]) -> List[Dict[str, Any]]:
    req = []
    for it in pl["items"]:
        for b in it["boxes"]:
            lab = labels.get(_norm(b["class_name"]))
            if lab is None:
                raise _err(409, "CVAT_LABEL_MISSING", f"Lớp {b['class_name']} không còn trong CVAT")
            req.append({"image_id": it["image_id"], "box_id": b["box_id"], "shape": _shape(frame_of(it), lab, b["xyxy"])})
    return req


def _write_and_verify(jp, j, client: Client, ann_path: str, before: Mapping[str, Any], req: List[Dict[str, Any]]) -> Dict[str, Any]:
    j["requested"] = req
    j["before_ids"] = [s["id"] for s in before.get("shapes") or []]
    j["before_digest"] = digest(before)
    _phase(jp, j, "pending", f"Đang gửi {len(req)} box (một lần, không tự gửi lại).", ann_path=ann_path)
    if req:
        try:
            client.req("PATCH", f"{ann_path}?action=create", write=True,
                       json={"version": before.get("version"), "shapes": [r["shape"] for r in req], "tracks": [], "tags": []})
        except CvatRejected as exc:
            _phase(jp, j, "failed", str(exc)); return j
        except CvatUnknown as exc:
            _phase(jp, j, "unknown", f"{exc}. Không gửi lại; bấm Đối soát để đọc lại CVAT."); return j
    return reconcile_journal(jp, j, client)


def reconcile_journal(jp: Path, j: Dict[str, Any], client: Client) -> Dict[str, Any]:
    try:
        after = client.get(j["ann_path"])
    except AR.ReviewError as exc:
        _phase(jp, j, "unknown" if j["phase"] != "verified" else j["phase"], f"Chưa đọc lại được CVAT: {exc.message}"); return j
    old = set(j["before_ids"])
    fresh = [s for s in after.get("shapes") or [] if s.get("id") not in old]
    mapping, left = {}, list(fresh)
    for r in j["requested"]:
        k = next((i for i, s in enumerate(left) if _matches(s, r["shape"])), None)
        if k is not None:
            mapping[r["box_id"]] = left.pop(k)
    if len(mapping) == len(j["requested"]):
        others = digest(after, {s["id"] for s in mapping.values()}) == j["before_digest"]
        _phase(jp, j, "verified", f"Đã thêm và đọc lại khớp {len(mapping)} shape." +
               ("" if others else " Có thay đổi khác trên CVAT trong lúc ghi; hãy kiểm tra."),
               box_to_shape={k: v["id"] for k, v in mapping.items()}, created=list(mapping.values()), others_unchanged=others)
    elif not mapping:
        _phase(jp, j, "unknown" if j["phase"] in ("pending", "unknown") else "failed",
               "Đọc lại không thấy shape nào của lần ghi. Nếu CVAT đã từ chối thì không có gì được ghi; không gửi lại tự động.")
    else:
        _phase(jp, j, "unknown", f"Đọc lại chỉ thấy {len(mapping)}/{len(j['requested'])} shape khớp; kiểm tra CVAT, không gửi lại.",
               box_to_shape={k: v["id"] for k, v in mapping.items()})
    return j


def _apply_existing(root, pl, j, jp, client: Client) -> Dict[str, Any]:
    job_id = pl["target"]["job_id"]
    ann_path = f"/api/jobs/{job_id}/annotations/"
    before = client.get(ann_path)
    if digest(before) != pl["base_digest"]:
        _phase(jp, j, "failed", "Annotation của Job đã thay đổi kể từ lúc lập kế hoạch; không ghi. Lập kế hoạch lại.")
        return j
    labels = _labels(client, job_id=job_id)
    req = _requested(pl, labels, lambda it: it["frame"])
    return _write_and_verify(jp, j, client, ann_path, before, req)


def _apply_new_task(root, pl, j, jp, client: Client, sleep) -> Dict[str, Any]:
    t = pl["target"]
    body: Dict[str, Any] = {"name": t["task_name"]}
    if t.get("project_id"):
        body["project_id"] = t["project_id"]
    else:
        rt = AR.runtime_for(root, DS._read(DS.ds_dir(root, pl["dataset_id"]) / "dataset.json")["profile"])
        body["labels"] = [{"name": c, "type": "rectangle"} for c in rt.manifest.get("class_names") or []]
    try:
        task = client.req("POST", "/api/tasks", write=True, json=body)
    except CvatRejected as exc:
        _phase(jp, j, "failed", f"Không tạo được Task: {exc}"); return j
    except CvatUnknown as exc:
        _phase(jp, j, "unknown", f"{exc}. Có thể Task đã được tạo; kiểm tra CVAT, không tạo lại tự động."); return j
    task_id = int(task["id"])
    _phase(jp, j, "task_created", f"Đã tạo Task #{task_id}; đang tải ảnh lên.", task_id=task_id)
    d = DS.ds_dir(root, pl["dataset_id"])
    ds = DS._read(d / "dataset.json")
    by_id = {i["image_id"]: i for i in ds["images"]}
    files = []
    for k, it in enumerate(pl["items"]):
        im = by_id[it["image_id"]]
        files.append((f"client_files[{k}]", (im["file_name"], (d / "images" / im["stored"]).read_bytes())))
    try:
        client.req("POST", f"/api/tasks/{task_id}/data", write=True, files=files,
                   data={"image_quality": 95, "sorting_method": "natural"}, timeout=600)
    except (CvatRejected, CvatUnknown) as exc:
        _phase(jp, j, "unknown" if isinstance(exc, CvatUnknown) else "failed",
               f"Tải ảnh vào Task #{task_id} lỗi: {exc}. Task không bị xóa tự động.", task_id=task_id); return j
    for _ in range(240):
        st = client.get(f"/api/tasks/{task_id}/status")
        if str(st.get("state")) == "Failed":
            _phase(jp, j, "failed", f"CVAT không nhập được ảnh: {st.get('message')}", task_id=task_id); return j
        if str(st.get("state")) == "Finished":
            break
        sleep(0.5)
    else:
        _phase(jp, j, "unknown", "CVAT chưa xử lý xong ảnh; đối soát sau.", task_id=task_id); return j
    meta = client.get(f"/api/tasks/{task_id}/data/meta")
    frames = {str(f.get("name", "")).replace("\\", "/").rsplit("/", 1)[-1]: k for k, f in enumerate(meta.get("frames") or [])}
    missing = [it["file_name"] for it in pl["items"] if it["file_name"] not in frames]
    if missing:
        _phase(jp, j, "failed", f"Không tìm thấy frame cho {missing[:5]} trong Task #{task_id}; không ghi box.", task_id=task_id); return j
    jobs = client.all_pages("/api/jobs", {"task_id": task_id})
    labels = _labels(client, task_id=task_id)
    ann_path = f"/api/tasks/{task_id}/annotations"
    before = client.get(ann_path)
    req = _requested(pl, labels, lambda it: frames[it["file_name"]])
    j["frames"] = {it["image_id"]: frames[it["file_name"]] for it in pl["items"]}
    j["job_ids"] = sorted(int(x["id"]) for x in jobs)
    return _write_and_verify(jp, j, client, ann_path, before, req)


def reconcile(root: Path, dataset_id: str, plan_id: str, client: Client) -> Dict[str, Any]:
    jp = _journal_path(root, dataset_id, plan_id)
    if not jp.is_file():
        raise _err(404, "CVAT_NO_JOURNAL", "Chưa có lần áp dụng nào cho kế hoạch này")
    j = DS._read(jp)
    if "ann_path" not in j:
        raise _err(409, "CVAT_NOTHING_TO_RECONCILE", f"Lần áp dụng dừng ở bước {j['phase']}: {j.get('message')}")
    return reconcile_journal(jp, j, client)


def undo(root: Path, dataset_id: str, plan_id: str, client: Client) -> Dict[str, Any]:
    jp = _journal_path(root, dataset_id, plan_id)
    if not jp.is_file():
        raise _err(404, "CVAT_NO_JOURNAL", "Chưa có lần áp dụng nào cho kế hoạch này")
    j = DS._read(jp)
    if j["phase"] != "verified" or not j.get("created"):
        raise _err(409, "CVAT_UNDO_NOT_ALLOWED", f"Chỉ hoàn tác được lần áp dụng đã xác minh (hiện: {j['phase']})")
    cur = client.get(j["ann_path"])
    by_id = {s["id"]: s for s in cur.get("shapes") or []}
    targets = []
    for c in j["created"]:
        s = by_id.get(c["id"])
        if s is None or _content_key(s) != _content_key(c):
            raise _err(409, "CVAT_UNDO_CHANGED", f"Shape #{c['id']} đã bị sửa hoặc xóa; không hoàn tác tự động")
        targets.append(s)
    _phase(jp, j, "undo_pending", f"Đang xóa {len(targets)} shape do lần áp dụng này tạo.")
    try:
        client.req("PATCH", f"{j['ann_path']}?action=delete", write=True,
                   json={"version": cur.get("version"), "shapes": targets, "tracks": [], "tags": []})
    except CvatRejected as exc:
        _phase(jp, j, "verified", f"CVAT từ chối hoàn tác: {exc}"); return j
    except CvatUnknown as exc:
        _phase(jp, j, "undo_unknown", f"{exc}. Đọc lại CVAT trước khi thử lại."); return j
    after = client.get(j["ann_path"])
    left = {s["id"] for s in after.get("shapes") or []} & {c["id"] for c in j["created"]}
    if left:
        _phase(jp, j, "undo_unknown", f"CVAT báo xong nhưng còn shape {sorted(left)}; kiểm tra.")
    else:
        _phase(jp, j, "undone", f"Đã xóa đúng {len(targets)} shape của lần áp dụng; annotation khác giữ nguyên." +
               (f" Task #{j['task_id']} vẫn giữ nguyên (không tự xóa)." if j.get("task_id") else ""))
    return j


def journal(root: Path, dataset_id: str, plan_id: str) -> Dict[str, Any]:
    jp = _journal_path(root, dataset_id, plan_id)
    if not jp.is_file():
        raise _err(404, "CVAT_NO_JOURNAL", "Chưa có lần áp dụng nào cho kế hoạch này")
    return DS._read(jp)
