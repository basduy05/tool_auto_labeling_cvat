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
import re
import time
import uuid
from urllib.parse import quote, urlsplit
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
        self.code = f"CVAT_HTTP_{status}"


class CvatUnknown(Exception):
    """Request may or may not have been applied (timeout, connection lost, 5xx after send)."""

    def __init__(self, message: str, code: str = "CVAT_WRITE_RESPONSE_LOST"):
        super().__init__(message)
        self.code = code


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _err(status: int, code: str, msg: str) -> AR.ReviewError:
    return AR.ReviewError(status, code, msg)


class Client:
    """Thin CVAT REST client. `http` defaults to requests.Session; tests inject a fake."""

    def __init__(self, base_url: str, token: str, http=None, timeout: float = 45.0, *, auth_type='token', organization=None):
        base = str(base_url or "").strip().rstrip("/")
        try:
            parsed = urlsplit(base)
            valid = parsed.scheme in ('http','https') and parsed.hostname and parsed.port != 0
        except ValueError:
            valid = False
        if not valid or parsed.username or parsed.password or parsed.query or parsed.fragment or any(c.isspace() for c in base):
            raise _err(400, "CVAT_BAD_URL", "Nhập địa chỉ gốc CVAT, ví dụ http://localhost:8080 hoặc https://app.cvat.ai; không kèm tài khoản, query hay link Job.")
        if re.search(r'/(api|tasks|jobs)(/|$)',parsed.path):
            raise _err(400,'CVAT_BAD_URL','Nhập địa chỉ máy chủ CVAT, không nhập đường dẫn /api, Task hoặc Job.')
        if not str(token or "").strip():
            raise _err(400, "CVAT_NO_TOKEN", "Chưa nhập token CVAT")
        tok = str(token).strip()
        auth_type = str(auth_type or 'auto').lower()
        if auth_type not in ('auto','token','bearer'):
            raise _err(400,'CVAT_BAD_AUTH_TYPE','Kiểu token phải là auto, bearer hoặc token.')
        match = re.fullmatch(r'(Token|Bearer)\s+(\S+)',tok,re.IGNORECASE)
        if match:
            scheme,tok = match.group(1).title(),match.group(2)
            candidates = [scheme]
        elif any(c.isspace() for c in tok):
            raise _err(400,'CVAT_BAD_TOKEN','Token có khoảng trắng hoặc xuống dòng. Dán lại giá trị token từ đúng máy chủ CVAT.')
        elif auth_type == 'auto':
            candidates = ['Bearer','Token'] if parsed.hostname == 'app.cvat.ai' else ['Token','Bearer']
        else:
            candidates = [auth_type.title()]
        org = str(organization or '').strip()
        if org and not re.fullmatch(r'[\w-]{1,64}',org,flags=re.ASCII):
            raise _err(400,'CVAT_BAD_ORG','Nhập mã organization (slug), không nhập tên hiển thị hoặc URL.')
        self.base = base
        self.organization = org
        self.auth_type = auth_type
        self._token,self._schemes,self._auth_verified = tok,candidates,False
        self.headers = {"Authorization": f"{candidates[0]} {tok}"}
        if org:
            self.headers['X-Organization'] = org
        if http is None:
            import requests
            http = requests.Session()
        self.http = http
        self.timeout = timeout

    def req(self, method: str, path: str, *, write: bool = False, raw: bool = False, **kw) -> Any:
        # Auto-detection only retries a GET. A POST/PATCH/DELETE is NEVER replayed for another auth scheme.
        if write and self.auth_type == 'auto' and not self._auth_verified:
            self.get('/api/users/self')
        url = self.base + path
        timeout = kw.pop('timeout',self.timeout)
        schemes = self._schemes if method == 'GET' and not write and not self._auth_verified else [self.auth_scheme]
        for scheme in schemes:
            self.headers['Authorization'] = f'{scheme} {self._token}'
            try:
                r = self.http.request(method, url, headers=self.headers, timeout=timeout, **kw)
            except Exception as exc:  # timeout / connection reset
                if write:
                    raise CvatUnknown(f"Mất phản hồi khi {method} {path}: {type(exc).__name__}") from exc
                raise _err(502, "CVAT_UNREACHABLE", f"Không kết nối được {self.base}. Kiểm tra địa chỉ, mạng/VPN và CVAT đang chạy ({type(exc).__name__}).") from exc
            if r.status_code != 401:
                break
        if r.status_code < 400:
            self._auth_verified = True
        if r.status_code >= 400:
            if r.status_code in (401,403):
                text = self.auth_error(r.status_code)
            else:
                text = r.text.replace(self._token,'[token hidden]')[:200]
            if r.status_code in REJECT_STATUSES:
                if write:
                    raise CvatRejected(r.status_code, text)
                raise _err(502 if r.status_code >= 500 else r.status_code, "CVAT_HTTP_" + str(r.status_code),
                           text if r.status_code in (401,403) else f"CVAT trả HTTP {r.status_code} cho {method} {path}: {text}")
            if write:
                raise CvatUnknown(f"CVAT trả HTTP {r.status_code} sau khi gửi {method} {path}; có thể đã ghi", f"CVAT_HTTP_{r.status_code}")
            raise _err(502, "CVAT_HTTP_" + str(r.status_code), f"CVAT trả HTTP {r.status_code} cho {method} {path}")
        if raw:
            if len(r.content) > 25 * 1024 * 1024:
                raise _err(413, 'CVAT_FRAME_SIZE', 'Ảnh CVAT vượt 25 MB.')
            return r.content
        txt = r.text or ""
        try:
            return r.json() if txt.strip() else {}
        except ValueError as exc:
            if write:
                raise CvatUnknown('CVAT trả dữ liệu không phải JSON sau khi gửi; cần đối soát trước khi gửi lại.') from exc
            raise _err(502,'CVAT_BAD_RESPONSE','Địa chỉ trả về trang web thay vì API JSON. Kiểm tra địa chỉ gốc CVAT và proxy đăng nhập.') from exc

    @property
    def auth_scheme(self):
        return self.headers['Authorization'].split(' ',1)[0]

    def auth_error(self, status):
        if status == 401:
            return (f'CVAT tại {self.base} không chấp nhận token (401). Dùng token tạo trên đúng máy chủ này; '
                    'Personal Access Token dùng Bearer, token API cũ dùng Token. Token local và online không dùng chung; '
                    'kiểm tra hạn dùng/thu hồi hoặc tạo token mới trong Profile → Security.')
        return (f'CVAT tại {self.base} từ chối quyền truy cập (403). Kiểm tra quyền tài khoản với Job/Project/organization '
                'và quyền Read/Write của token; kết nối được không đồng nghĩa có quyền ghi.')

    def connection(self, *, require_write=False):
        user = self.get('/api/users/self')
        if not isinstance(user,dict) or not user.get('id') or not user.get('username'):
            raise _err(502,'CVAT_BAD_RESPONSE','Không xác minh được tài khoản CVAT. Kiểm tra URL và proxy đăng nhập.')
        read_only = None
        if self.auth_scheme == 'Bearer':
            try:
                meta = self.get('/api/auth/access_tokens/self')
                if isinstance(meta,dict) and isinstance(meta.get('read_only'),bool):
                    read_only = meta['read_only']
            except AR.ReviewError as exc:
                if exc.status not in (403,404,405):
                    raise
        if require_write and read_only is True:
            raise _err(403,'CVAT_READ_ONLY_TOKEN','Token hiện chỉ có quyền đọc. Tạo token Read/Write trên đúng CVAT rồi kiểm tra bản gửi lại; chưa tạo Task hay gửi nhãn.')
        return {'cvat_url':self.base,'username':user['username'],'user_id':user['id'],
                'auth_scheme':self.auth_scheme,'organization':self.organization or None,'read_only':read_only,
                'message':'Đã xác minh tài khoản; chưa tạo Task hoặc ghi nhãn. Quyền ghi còn phụ thuộc Job/Project.'}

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


def job_frames(job, meta):
    """Use explicit task frame numbers when available; never pick one duplicate basename."""
    records = meta.get('frames') or []
    included = meta.get('included_frames')
    if included is not None and (len(included) != len(records) or len(set(included)) != len(included) or
                                 any(type(i) is not int or i < 0 for i in included)):
        raise _err(409,'CVAT_FRAME_MAPPING','CVAT trả danh sách số frame không khớp metadata; chưa thể ghép ảnh an toàn.')
    frames, ambiguous = {}, set()
    start = int(job.get('start_frame',0))
    for k, record in enumerate(records):
        name = str(record.get('name','')).replace('\\','/').rsplit('/',1)[-1]
        if not name or name in frames:
            ambiguous.add(name)
        frames[name] = {**record,'frame':included[k] if included is not None else start+k}
    return frames, ambiguous


def inspect_target(body, client):
    """A connection/target check is read-only and never stores the CVAT token."""
    target = body.get('target') or {}
    try:
        job_id = int(target.get('job_id') or 0)
    except (TypeError,ValueError):
        job_id = 0
    if job_id <= 0:
        raise _err(400,'CVAT_BAD_JOB','Nhập Job ID hợp lệ để kiểm tra kết nối.')
    job = client.get(f'/api/jobs/{job_id}')
    meta = client.get(f'/api/jobs/{job_id}/data/meta')
    frames, ambiguous = job_frames(job,meta)
    labels = client.all_pages('/api/labels',{'job_id':job_id})
    return {'job_id':job_id,'task_id':job.get('task_id'),'stage':job.get('stage'),'state':job.get('state'),
            'n_frames':len(meta.get('frames') or []),'ambiguous_names':sorted(ambiguous),
            'labels':[l['name'] for l in labels],'cvat_url':client.base,
            'message':'Đã đọc Job và danh sách nhãn; chưa ghi annotation.',
            'job_url':client.base+f'/tasks/{job.get("task_id")}/jobs/{job_id}'}


def connect(body, client):
    """Read-only account check for both new Task and existing Job, local or online."""
    out = client.connection()
    target = body.get('target') or {}
    if target.get('mode') == 'existing_job':
        out['job'] = inspect_target(body,client)
    elif target.get('mode') == 'new_task' and target.get('project_id'):
        try:
            project_id = int(target['project_id'])
            if project_id <= 0:raise ValueError()
        except (TypeError,ValueError):
            raise _err(400,'CVAT_BAD_PROJECT','Nhập Project ID hợp lệ.')
        p = client.get(f'/api/projects/{project_id}')
        out['project'] = {'id':p['id'],'name':p['name']}
    return out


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
    # The new-Task branch used to do no authenticated read, so an invalid token survived the plan.
    connection = client.connection(require_write=True) if isinstance(client,Client) else None
    if mode == "existing_job":
        job_id = int(target.get("job_id") or 0)
        if job_id <= 0:
            raise _err(400, "CVAT_BAD_JOB", "Nhập Job ID hợp lệ")
        job = client.get(f"/api/jobs/{job_id}")
        meta = client.get(f"/api/jobs/{job_id}/data/meta")
        frame_records, ambiguous_names = job_frames(job,meta)
        frames = {name:record['frame'] for name,record in frame_records.items()}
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
    n_send = n_manual = n_skip = 0
    skip_existing = body.get('skip_existing') is True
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
            if dr['file_name'] in ambiguous_names:
                it['status']='blocked';it['problems'].append('Tên ảnh khớp nhiều frame trong Job; không tự chọn một frame.')
            elif fr is None or fr in deleted:
                it["status"] = "blocked"; it["problems"].append("Không tìm thấy ảnh cùng tên trong Job (hoặc frame đã bị xóa)")
            elif (frame_records[dr['file_name']].get('width') not in (None,dr.get('width')) or
                  frame_records[dr['file_name']].get('height') not in (None,dr.get('height'))):
                it['status']='blocked';it['problems'].append('Ảnh cùng tên nhưng kích thước khác Job; không gửi box.')
            it["frame"] = fr
        seen_draft = set()
        for b in dr["boxes"]:
            lab = by_label.get(_norm(b["class_name"]))
            prob, operation, existing_id = None, 'add', None
            key = (b['class_name'],tuple(b['xyxy']))
            if key in seen_draft:
                prob = 'Box trùng lớp và tọa độ ngay trong bản nháp; bỏ bản dư trước khi gửi.'
            seen_draft.add(key)
            if lab is None:
                prob = f"Lớp {b['class_name']} không có trong {'Job' if mode == 'existing_job' else 'project'}"
            elif prob is None and frames is not None and it.get("frame") is not None:
                dup = [s for s in existing if s.get("frame") == it["frame"] and s.get("type") == "rectangle"
                       and len(s.get("points") or []) == 4 and iou(s["points"], b["xyxy"]) >= DUP_IOU]
                exact = [s for s in dup if _matches(s,_shape(it['frame'],lab,b['xyxy'])) and
                         not s.get('rotation',0) and not s.get('outside',False)]
                if skip_existing and exact:
                    operation, existing_id = 'skip_existing', exact[0]['id']
                elif dup:
                    prob = f"Trùng (IoU ≥ {DUP_IOU}) với shape #{dup[0].get('id')} đã có; bỏ chọn box này"
            it["boxes"].append({**b, "label_name": lab["name"] if lab else None, "problem": prob,
                                'operation':'blocked' if prob else operation,'existing_shape_id':existing_id})
            if prob:
                it["status"] = "blocked"; it["problems"].append(f"{b['box_id']}: {prob}")
        if dr["route"] == "Manual":
            n_manual += 1
        if it["status"] == "ok":
            n_send += sum(b['operation']=='add' for b in it['boxes'])
            n_skip += sum(b['operation']=='skip_existing' for b in it['boxes'])
        else:
            blocked.append(it)
        items.append(it)
    plan_id = uuid.uuid4().hex[:12]
    out = {"schema_version": "m31.ace.cvat_plan.v1", "plan_id": plan_id, "dataset_id": dataset_id, "source": source,
           "created_at": _now(), "cvat_url": client.base, "target": target_desc, "base_digest": base_digest,
           'organization':getattr(client,'organization','') or None,
           'connection':connection,
           'scoring_method':body.get('scoring_method','clc') if source=='annotation' else body.get('scoring_method'),
           'prelabel_pipeline':body.get('prelabel_pipeline') if source=='detector' else None,
           'skip_existing':skip_existing,
           "base_version": base_version, "items": items,
           "counts": {"images": len(items), "images_blocked": len(blocked), "images_manual": n_manual, "boxes_to_send": n_send,
                      'boxes_already_present':n_skip,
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
    if (pl.get('organization') or '') != (getattr(client,'organization','') or ''):
        raise _err(409,'CVAT_ORG_CHANGED','Organization khác lúc kiểm tra bản gửi. Kiểm tra lại trước khi gửi.')
    if not pl["ready"]:
        raise _err(409, "CVAT_PLAN_BLOCKED", "Kế hoạch còn ảnh/box bị chặn; sửa bản nháp rồi lập kế hoạch lại")
    if isinstance(client,Client):
        current_user = client.connection(require_write=True)
        if pl.get('connection') and pl['connection']['user_id'] != current_user['user_id']:
            raise _err(409,'CVAT_ACCOUNT_CHANGED','Tài khoản CVAT khác lúc kiểm tra bản gửi. Kiểm tra bản gửi lại trước khi ghi.')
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
             'cvat_url':client.base,'organization':getattr(client,'organization','') or None,
             "target": pl["target"], "started_at": _now(), "events": [{"at": _now(), "phase": "intent"}]}
        DS._write(jp, j)
    try:
        if pl["target"]["mode"] == "existing_job":
            return _apply_existing(root, pl, j, jp, client)
        return _apply_new_task(root, pl, j, jp, client, sleep)
    except AR.ReviewError as exc:  # read failures before any write
        if j["phase"] in ("intent",):
            _phase(jp, j, "failed", exc.message, error_code=exc.code, error_stage="apply")
        raise


def _phase(jp: Path, j: Dict[str, Any], phase: str, message: str, **extra) -> None:
    j.pop("error_code", None)
    j.pop("error_stage", None)
    j.update(phase=phase, message=message, **extra)
    event = {"at": _now(), "phase": phase, "message": message}
    event.update({key: extra[key] for key in ("error_code", "error_stage") if key in extra})
    j["events"].append(event)
    DS._write(jp, j)


def _labels(client: Client, **params) -> Dict[str, dict]:
    return {_norm(l["name"]): l for l in client.all_pages("/api/labels", params)}


def _requested(pl: Mapping[str, Any], labels: Mapping[str, dict], frame_of: Callable[[Mapping[str, Any]], int]) -> List[Dict[str, Any]]:
    req = []
    for it in pl["items"]:
        for b in it["boxes"]:
            if b.get('operation') == 'skip_existing':
                continue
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
            _phase(jp, j, "failed", str(exc), error_code=exc.code, error_stage="write_annotations"); return j
        except CvatUnknown as exc:
            _phase(jp, j, "unknown", f"{exc}. Không gửi lại; bấm Đối soát để đọc lại CVAT.",
                   error_code=exc.code, error_stage="write_annotations"); return j
    return reconcile_journal(jp, j, client)


def reconcile_journal(jp: Path, j: Dict[str, Any], client: Client) -> Dict[str, Any]:
    try:
        after = client.get(j["ann_path"])
    except AR.ReviewError as exc:
        _phase(jp, j, "unknown" if j["phase"] != "verified" else j["phase"], f"Chưa đọc lại được CVAT: {exc.message}",
               error_code=exc.code, error_stage="verify_annotations"); return j
    old = set(j["before_ids"])
    fresh = [s for s in after.get("shapes") or [] if s.get("id") not in old]
    mapping, left = {}, list(fresh)
    for r in j["requested"]:
        k = next((i for i, s in enumerate(left) if _matches(s, r["shape"])), None)
        if k is not None:
            # Candidate ids such as reference:0 repeat on different images.
            mapping[json.dumps([r.get('image_id'),r['box_id']],ensure_ascii=False)] = left.pop(k)
    if len(mapping) == len(j["requested"]):
        others = digest(after, {s["id"] for s in mapping.values()}) == j["before_digest"]
        _phase(jp, j, "verified", f"Đã thêm và đọc lại khớp {len(mapping)} shape." +
               ("" if others else " Có thay đổi khác trên CVAT trong lúc ghi; hãy kiểm tra."),
               box_to_shape={k: v["id"] for k, v in mapping.items()}, created=list(mapping.values()), others_unchanged=others)
        j['counts']={'requested':len(j['requested']),'verified_new':len(mapping),'already_present':j.get('already_present',0)}
        DS._write(jp,j)
    elif not mapping:
        _phase(jp, j, "unknown" if j["phase"] in ("pending", "unknown") else "failed",
               "Đọc lại không thấy shape nào của lần ghi. Nếu CVAT đã từ chối thì không có gì được ghi; không gửi lại tự động.",
               error_code="CVAT_SHAPES_NOT_FOUND", error_stage="verify_annotations")
    else:
        _phase(jp, j, "unknown", f"Đọc lại chỉ thấy {len(mapping)}/{len(j['requested'])} shape khớp; kiểm tra CVAT, không gửi lại.",
               box_to_shape={k: v["id"] for k, v in mapping.items()}, error_code="CVAT_SHAPES_PARTIAL", error_stage="verify_annotations")
    return j


def _apply_existing(root, pl, j, jp, client: Client) -> Dict[str, Any]:
    job_id = pl["target"]["job_id"]
    ann_path = f"/api/jobs/{job_id}/annotations/"
    before = client.get(ann_path)
    if digest(before) != pl["base_digest"]:
        _phase(jp, j, "failed", "Annotation của Job đã thay đổi kể từ lúc lập kế hoạch; không ghi. Lập kế hoạch lại.",
               error_code="CVAT_ANNOTATIONS_CHANGED", error_stage="check_job")
        return j
    labels = _labels(client, job_id=job_id)
    req = _requested(pl, labels, lambda it: it["frame"])
    j['already_present'] = pl['counts'].get('boxes_already_present',0)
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
        _phase(jp, j, "failed", f"Không tạo được Task: {exc}", error_code=exc.code, error_stage="create_task"); return j
    except CvatUnknown as exc:
        _phase(jp, j, "unknown", f"{exc}. Có thể Task đã được tạo; kiểm tra CVAT, không tạo lại tự động.",
               error_code=exc.code, error_stage="create_task"); return j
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
        upload = client.req("POST", f"/api/tasks/{task_id}/data", write=True, files=files,
                   data={"image_quality": 95, "sorting_method": "natural"}, timeout=600)
    except (CvatRejected, CvatUnknown) as exc:
        _phase(jp, j, "unknown" if isinstance(exc, CvatUnknown) else "failed",
               f"Tải ảnh vào Task #{task_id} lỗi: {exc}. Task không bị xóa tự động.", task_id=task_id,
               error_code=exc.code, error_stage="upload_images"); return j
    rq_id = upload.get('rq_id') if isinstance(upload,dict) else None
    _phase(jp,j,'processing_images','CVAT đang xử lý ảnh; chưa gửi box.',request_id=rq_id)
    previous_state = None
    for _ in range(240):
        st = client.get('/api/requests/'+quote(str(rq_id),safe='')) if rq_id else client.get(f"/api/tasks/{task_id}/status")
        state = str(st.get('status') if rq_id else st.get('state')).lower()
        if state == 'failed':
            _phase(jp, j, "failed", f"CVAT không nhập được ảnh: {st.get('message')}", task_id=task_id,
                   error_code="CVAT_IMAGE_IMPORT_FAILED", error_stage="processing_images"); return j
        if state == 'finished':
            break
        if state != previous_state:
            _phase(jp,j,'processing_images','CVAT đang '+('xếp hàng xử lý ảnh' if state=='queued' else 'xử lý ảnh')+'; chưa gửi box.',request_state=state)
            previous_state = state
        sleep(0.5)
    else:
        _phase(jp, j, "unknown", "CVAT chưa xử lý xong ảnh; đối soát sau.", task_id=task_id,
               error_code="CVAT_IMAGE_IMPORT_TIMEOUT", error_stage="processing_images"); return j
    meta = client.get(f"/api/tasks/{task_id}/data/meta")
    records, ambiguous = job_frames({'start_frame':0},meta)
    frames = {name:r['frame'] for name,r in records.items()}
    missing = [it["file_name"] for it in pl["items"] if it["file_name"] not in frames]
    if missing or ambiguous:
        _phase(jp, j, "failed", f"Frame thiếu {missing[:5]} hoặc tên trùng {sorted(ambiguous)[:5]} trong Task #{task_id}; không ghi box.", task_id=task_id,
               error_code="CVAT_FRAME_MAPPING_FAILED", error_stage="map_frames"); return j
    jobs = client.all_pages("/api/jobs", {"task_id": task_id})
    labels = _labels(client, task_id=task_id)
    ann_path = f"/api/tasks/{task_id}/annotations"
    before = client.get(ann_path)
    req = _requested(pl, labels, lambda it: frames[it["file_name"]])
    j["frames"] = {it["image_id"]: frames[it["file_name"]] for it in pl["items"]}
    j["job_ids"] = sorted(int(x["id"]) for x in jobs)
    return _write_and_verify(jp, j, client, ann_path, before, req)


def _same_destination(j,client):
    if j.get('cvat_url') and j['cvat_url'] != client.base:
        raise _err(409,'CVAT_URL_CHANGED','Địa chỉ CVAT khác lần gửi. Chọn lại đúng máy chủ trước khi đối soát/hoàn tác.')
    if (j.get('organization') or '') != (getattr(client,'organization','') or ''):
        raise _err(409,'CVAT_ORG_CHANGED','Organization khác lần gửi. Chọn lại đúng organization trước khi đối soát/hoàn tác.')


def reconcile(root: Path, dataset_id: str, plan_id: str, client: Client) -> Dict[str, Any]:
    jp = _journal_path(root, dataset_id, plan_id)
    if not jp.is_file():
        raise _err(404, "CVAT_NO_JOURNAL", "Chưa có lần áp dụng nào cho kế hoạch này")
    j = DS._read(jp)
    _same_destination(j,client)
    if j['phase'] == 'undone':
        return j
    if j['phase'] in ('undo_pending','undo_unknown'):
        after = client.get(j['ann_path'])
        by_id = {s['id']:s for s in after.get('shapes') or []}
        remaining = [s for s in j.get('created') or [] if s['id'] in by_id]
        if not remaining:
            _phase(jp,j,'undone','Đối soát: các shape của lần gửi đã được xóa; không gửi lại yêu cầu xóa.')
        elif len(remaining) == len(j.get('created') or []) and all(_content_key(by_id[s['id']]) == _content_key(s) for s in remaining):
            _phase(jp,j,'verified','Đối soát: hoàn tác chưa có hiệu lực, các shape còn nguyên; có thể yêu cầu hoàn tác lại.')
        else:
            _phase(jp,j,'undo_unknown','Hoàn tác chỉ xong một phần hoặc shape đã đổi; kiểm tra CVAT, không tự xóa tiếp.')
        return j
    if "ann_path" not in j:
        raise _err(409, "CVAT_NOTHING_TO_RECONCILE", f"Lần áp dụng dừng ở bước {j['phase']}: {j.get('message')}")
    return reconcile_journal(jp, j, client)


def undo(root: Path, dataset_id: str, plan_id: str, client: Client) -> Dict[str, Any]:
    jp = _journal_path(root, dataset_id, plan_id)
    if not jp.is_file():
        raise _err(404, "CVAT_NO_JOURNAL", "Chưa có lần áp dụng nào cho kế hoạch này")
    j = DS._read(jp)
    _same_destination(j,client)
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
        _phase(jp, j, "verified", f"CVAT từ chối hoàn tác: {exc}", error_code=exc.code, error_stage="undo"); return j
    except CvatUnknown as exc:
        _phase(jp, j, "undo_unknown", f"{exc}. Đọc lại CVAT trước khi thử lại.", error_code=exc.code, error_stage="undo"); return j
    after = client.get(j["ann_path"])
    left = {s["id"] for s in after.get("shapes") or []} & {c["id"] for c in j["created"]}
    if left:
        _phase(jp, j, "undo_unknown", f"CVAT báo xong nhưng còn shape {sorted(left)}; kiểm tra.",
               error_code="CVAT_UNDO_SHAPES_REMAIN", error_stage="verify_undo")
    else:
        _phase(jp, j, "undone", f"Đã xóa đúng {len(targets)} shape của lần áp dụng; annotation khác giữ nguyên." +
               (f" Task #{j['task_id']} vẫn giữ nguyên (không tự xóa)." if j.get("task_id") else ""))
    return j


def journal(root: Path, dataset_id: str, plan_id: str) -> Dict[str, Any]:
    jp = _journal_path(root, dataset_id, plan_id)
    if not jp.is_file():
        raise _err(404, "CVAT_NO_JOURNAL", "Chưa có lần áp dụng nào cho kế hoạch này")
    return DS._read(jp)
