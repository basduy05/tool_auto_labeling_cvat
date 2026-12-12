"""Standalone upload -> score -> route -> draft -> confirm -> CVAT app (/m31/ace/app) and its API (/m31/ace/ds/...).
Logic lives in autocvat.services.{ace_pipeline, ace_dataset, cvat_apply}; this file maps HTTP to it.
The CVAT token travels in the X-CVAT-Token header of each request and is never stored."""
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from autocvat.services import ace_dataset as DS
from autocvat.services import ace_pipeline as PIPE
from autocvat.services import ace_review as AR
from autocvat.services import cvat_apply as CA
from autocvat.services import ace_xml as XML
from autocvat.services import landing_core as LC
from autocvat.services.scoring_queue import ScoringQueue, ACTIVE

APP_FILES = {"index.html": ("web_client/ace_app/index.html", "text/html; charset=utf-8"),
             "login.html": ("web_client/ace_app/login.html", "text/html; charset=utf-8"),
             "app.js": ("web_client/ace_app/app.js", "application/javascript; charset=utf-8"),
             "ace-auth-bar.js": ("web_client/ace_app/ace-auth-bar.js", "application/javascript; charset=utf-8"),
             "studio-telemetry.js": ("web_client/ace_app/studio-telemetry.js", "application/javascript; charset=utf-8"),
             "studio-feedback.js": ("web_client/ace_app/studio-feedback.js", "application/javascript; charset=utf-8"),
             "app.css": ("web_client/ace_app/app.css", "text/css; charset=utf-8"),
             "logo.png": ("web_client/ace_app/logo.png", "image/png"),
             "ace-status.js": ("web_client/src/shared/ace-status.js.part", "application/javascript; charset=utf-8")}
APP_FILES['annotation-classes.js'] = ('web_client/src/shared/annotation-classes.js.part', 'application/javascript; charset=utf-8')
APP_FILES['preview-viewport.js'] = ('web_client/src/shared/preview-viewport.js.part', 'application/javascript; charset=utf-8')
APP_FILES['box-choice.js'] = ('web_client/src/shared/box-choice.js.part', 'application/javascript; charset=utf-8')
APP_FILES['fflate-0.8.4.js'] = ('web_client/ace_app/vendor/fflate-0.8.4.js', 'application/javascript; charset=utf-8')
SAMPLE_FILES = {
    "a": "A_Ban_ngay_10_anh.zip",
    "b": "B_Chang_vang_10_anh.zip",
    "c": "C_Ban_dem_10_anh.zip",
}
for _font in ('manrope-latin.woff2','manrope-vietnamese.woff2'):
    APP_FILES[_font] = ('web_client/landing/static/fonts/' + _font, 'font/woff2')
NO_CACHE = {"Cache-Control": "no-cache, no-store, must-revalidate", "Pragma": "no-cache", "Expires": "0"}


def bind(_autocvat):
    repo_root = Path(_autocvat.ROOT)
    app = _autocvat.app
    queue = ScoringQueue(repo_root, _autocvat.run_in_threadpool)
    app.state.scoring_queue = queue

    @app.middleware("http")
    async def require_studio_session(request, call_next):
        paths = ("/m31/ace/ds", "/m31/ace/xml", "/m31/ace/review", "/m31/ace/cvat", "/m31/ace/preflight")
        path = request.url.path
        hosted = os.environ.get("SPACE_ID") or os.environ.get("HF_SPACE_ID")
        signed_in_browser = LC.USER_COOKIE in request.cookies or LC.ADMIN_COOKIE in request.cookies
        if request.method != "OPTIONS" and (hosted or signed_in_browser) and any(
            path == prefix or path.startswith(prefix + "/") for prefix in paths
        ):
            cookie = request.headers.get("cookie") or ""
            if not await _autocvat.run_in_threadpool(LC.has_studio_access, cookie):
                return _autocvat.JSONResponse({"detail": {"error_code": "SESSION_ENDED",
                    "message": "Phiên đăng nhập đã kết thúc. Vui lòng đăng nhập lại."}}, status_code=401)
        return await call_next(request)

    def fail(err: AR.ReviewError):
        raise _autocvat.HTTPException(status_code=err.status, detail={"error_code": err.code, "message": err.message})

    async def body_of(request) -> Dict[str, Any]:
        try:
            data = await request.json()
        except Exception:
            raise _autocvat.HTTPException(status_code=400, detail={"error_code": "BAD_JSON", "message": "JSON không hợp lệ"})
        if not isinstance(data, dict):
            raise _autocvat.HTTPException(status_code=400, detail={"error_code": "BAD_JSON", "message": "Cần một object JSON"})
        return data

    async def call(fn, *args, **kw):
        try:
            return await _autocvat.run_in_threadpool(lambda: fn(*args, **kw))
        except AR.ReviewError as err:
            fail(err)

    def client(request, body) -> CA.Client:
        return CA.Client(body.get("cvat_url"), request.headers.get("x-cvat-token"),
                         auth_type=request.headers.get('x-cvat-auth-type') or 'token',
                         organization=body.get('organization'))

    def mobile_redirect(request):
        ua = request.headers.get("user-agent") or ""
        if request.headers.get("sec-ch-ua-mobile") == "?1" or re.search(r"\b(iPhone|iPod|Android|Mobile|Windows Phone)\b", ua, re.I):
            return _autocvat.Response(status_code=307, headers={"Location": "/home?studio=desktop", **NO_CACHE})
        return None

    async def queue_identity(request, owner_only=False):
        def resolve():
            st = LC.STORE.load()
            cookie = request.headers.get("cookie") or ""
            user = LC.get_user_from_cookie(st, cookie)
            admin = LC.get_admin_from_cookie(st, cookie)
            if owner_only:
                caller = LC.resolve_admin_caller(st, cookie)
                return {"id": caller["id"], "kind": "admin"} if caller and caller["role"] == "owner" else None
            record, session_id = LC.authenticated_session(st, cookie)
            account = user or admin
            if not account:
                return None
            common = {"visit_id": record.get("visit_id") or session_id, "session_id": session_id,
                      "tracking": LC.studio_tracking_enabled(st, account)}
            if user:
                return {**common, "id": user["id"], "kind": "user", "name": user["name"], "username": user["username"],
                        "role": LC.role_info(st, user.get("role") or "annotator")["name"]}
            if admin:
                return {**common, "id": admin["id"], "kind": "admin", "name": admin["label"],
                        "username": LC._admin_username(admin), "role": "Quản trị viên"}
            return None
        identity = await _autocvat.run_in_threadpool(resolve)
        if identity is None:
            raise _autocvat.HTTPException(403 if owner_only else 401, "Cần quyền để xem hàng đợi chấm điểm")
        return identity

    async def queue_job(request, job_id, admin):
        identity = await queue_identity(request, admin)
        job = queue.jobs.get(job_id) or (await _autocvat.run_in_threadpool(queue.history)).get(job_id)
        if not job or not queue.visible(job, identity, admin):
            raise _autocvat.HTTPException(404, "Không tìm thấy lượt chấm")
        return job

    def in_admin(request):
        return request.url.path.startswith("/api/admin/")

    @app.post("/api/scoring-queue", status_code=202)
    async def submit_scoring_queue(request: _autocvat.Request):
        owner = await queue_identity(request)
        body = await body_of(request)
        ids = body.get("image_ids")
        if ids is not None:
            if not isinstance(ids, list) or any(not isinstance(x, str) for x in ids):
                raise _autocvat.HTTPException(400, "Danh sách ảnh không hợp lệ")
            ids = list(dict.fromkeys(ids))
        try:
            return await queue.submit(owner, str(body.get("dataset_id") or ""), ids, body)
        except AR.ReviewError as error:
            fail(error)

    @app.get("/api/scoring-queue")
    @app.get("/api/admin/scoring-queue")
    async def scoring_queue_list(request: _autocvat.Request, page: int = 1, status: str = "", model: str = "", search: str = "", visit: str = "", session: str = ""):
        admin = in_admin(request)
        user = await queue_identity(request, admin)
        history = await _autocvat.run_in_threadpool(queue.history)
        return queue.list(user, admin, page, history, status=status[:40], model=model[:180], search=search[:180],
                          visit=visit[:40] if admin else "", session=session[:40] if admin else "")

    @app.get("/api/scoring-queue/{job_id}")
    @app.get("/api/admin/scoring-queue/{job_id}")
    async def scoring_queue_detail(request: _autocvat.Request, job_id: str, summary: bool = False):
        return queue.public(await queue_job(request, job_id, in_admin(request)), not summary)

    @app.post("/api/scoring-queue/{job_id}/cancel")
    @app.post("/api/admin/scoring-queue/{job_id}/cancel")
    async def cancel_scoring_queue(request: _autocvat.Request, job_id: str):
        job = await queue_job(request, job_id, in_admin(request))
        return await queue.cancel(job) if job["status"] in ACTIVE else queue.public(job, False)

    @app.get("/api/scoring-queue/{job_id}/image/{image_id}")
    @app.get("/api/admin/scoring-queue/{job_id}/image/{image_id}")
    async def scoring_queue_image(request: _autocvat.Request, job_id: str, image_id: str):
        job = await queue_job(request, job_id, in_admin(request))
        if not any(image["id"] == image_id for image in job["images"]):
            raise _autocvat.HTTPException(404, "Ảnh không thuộc lượt chấm này")
        path = await call(DS.image_file, repo_root, job["dataset_id"], image_id)
        return _autocvat.FileResponse(str(path), headers=NO_CACHE)

    @app.get("/studio")
    @app.get("/studio/")
    @app.get("/m31/ace/app")
    @app.get("/m31/ace/app/")
    def ace_app_index(request: _autocvat.Request):
        if (redirect := mobile_redirect(request)) is not None:
            return redirect
        ck = request.headers.get("cookie") or ""
        locked_html = LC.render_locked_if_needed(ck)
        if locked_html is not None:
            return _autocvat.Response(content=locked_html, status_code=200, media_type="text/html; charset=utf-8", headers=NO_CACHE)
        if not LC.has_studio_access(ck):
            return _autocvat.Response(status_code=307, headers={"Location": "/login", **NO_CACHE})
        return ace_app_file("index.html")

    @app.get("/login")
    @app.get("/login/")
    @app.get("/m31/ace/login")
    @app.get("/m31/ace/login/")
    def ace_login_page(request: _autocvat.Request):
        if (redirect := mobile_redirect(request)) is not None:
            return redirect
        return ace_app_file("login.html")

    @app.get("/m31/ace/admin")
    @app.get("/m31/ace/admin/")
    def ace_admin_redirect():
        return _autocvat.Response(status_code=307, headers={"Location": "/admin"})

    @app.get("/m31/ace/app/{name}")
    def ace_app_public_file(name: str, request: _autocvat.Request):
        if name == "index.html":
            return ace_app_index(request)
        if name == "login.html":
            return ace_login_page(request)
        return ace_app_file(name)

    def ace_app_file(name: str):
        if name not in APP_FILES:
            raise _autocvat.HTTPException(status_code=404, detail="Không có file này")
        rel, media = APP_FILES[name]
        path = repo_root / rel
        if not path.is_file():
            raise _autocvat.HTTPException(status_code=404, detail=f"Thiếu {rel}")
        return _autocvat.FileResponse(str(path), media_type=media, headers=NO_CACHE)

    @app.get("/m31/ace/preflight")
    async def ace_preflight(profile: str):
        """Detector / extractor / scorer / correction / ops policy: one status and cause each (no blanket ready)."""
        return await _autocvat.run_in_threadpool(PIPE.preflight, repo_root, profile)

    @app.post("/m31/ace/xml")
    async def ace_xml_create(request: _autocvat.Request):
        """XML + Job metadata only; does not import annotations or call CVAT."""
        return await call(XML.create, repo_root, await body_of(request))

    @app.post('/m31/ace/review/cvat')
    async def ace_review_cvat(request: _autocvat.Request):
        """CVAT annotation adapter; uses the same image-conditioned scorer as uploaded XML."""
        return await call(XML.create_cvat, repo_root, await body_of(request))

    @app.get("/m31/ace/xml/{session_id}")
    async def ace_xml_summary(session_id: str, job_id: str):
        return await call(XML.summary, repo_root, session_id, job_id)

    @app.post("/m31/ace/xml/{session_id}/frame")
    async def ace_xml_frame(session_id: str, request: _autocvat.Request):
        return await call(XML.process_frame, repo_root, session_id, await body_of(request))

    @app.put("/m31/ace/xml/{session_id}/draft")
    async def ace_xml_draft(session_id: str, request: _autocvat.Request):
        return await call(XML.save_draft, repo_root, session_id, await body_of(request))

    @app.post("/m31/ace/ds")
    async def ace_ds_create(request: _autocvat.Request):
        """multipart: profile, name, files (images, ZIP, one annotation file). Creates a CVAT-independent dataset."""
        form = await request.form()
        files: List = []
        for f in form.getlist("files"):
            if hasattr(f, "read"):
                files.append((f.filename, await f.read()))
        return await call(DS.create_dataset, repo_root, str(form.get("profile") or ""), files, str(form.get("name") or ""))

    @app.get("/m31/ace/ds")
    async def ace_ds_list():
        return {"datasets": await call(DS.list_datasets, repo_root)}

    @app.get("/m31/ace/ds/samples/{sample}")
    async def ace_ds_sample(sample: str):
        filename = SAMPLE_FILES.get(sample)
        if filename is None:
            raise _autocvat.HTTPException(404, "Không tìm thấy bộ dữ liệu mẫu")
        return _autocvat.FileResponse(repo_root / "web_client" / "ace_app" / "samples" / filename,
                                     media_type="application/zip", filename=filename)

    @app.post('/m31/ace/ds/from-cvat')
    async def ace_ds_from_cvat(request: _autocvat.Request):
        from autocvat.services import ace_web_cvat as IMPORT
        body = await body_of(request)
        return await call(lambda: IMPORT.create(repo_root,body,client(request,body)))

    @app.get("/m31/ace/ds/{dataset_id}")
    async def ace_ds_get(dataset_id: str, route: str = None, source: str = None,scoring_method:str=None, prelabel_pipeline: str = None):
        return await call(DS.summary, repo_root, dataset_id, route, source,scoring_method=scoring_method, prelabel_pipeline=prelabel_pipeline)

    @app.get("/m31/ace/ds/{dataset_id}/image/{image_id}")
    async def ace_ds_image(dataset_id: str, image_id: str):
        path = await call(DS.image_file, repo_root, dataset_id, image_id)
        return _autocvat.FileResponse(str(path), headers=NO_CACHE)

    @app.get('/m31/ace/ds/{dataset_id}/export')
    async def ace_ds_export(dataset_id: str, source: str = 'annotation', scoring_method: str = 'annotation', part: str = 'scores', prelabel_pipeline: str = None):
        from autocvat.services import ace_web_export as EXPORT
        name, media, text = await call(EXPORT.export, repo_root, dataset_id, source=source, scoring_method=scoring_method, part=part, prelabel_pipeline=prelabel_pipeline)
        return _autocvat.Response(content=text.encode('utf-8'), media_type=media,
                                  headers={**NO_CACHE, 'Content-Disposition': f'attachment; filename="{name}"'})

    @app.get("/m31/ace/ds/{dataset_id}/item/{image_id}")
    async def ace_ds_item(dataset_id: str, image_id: str):
        return await call(DS.get_item, repo_root, dataset_id, image_id)

    @app.post("/m31/ace/ds/{dataset_id}/item/{image_id}/process")
    async def ace_ds_process(dataset_id: str, image_id: str, request: _autocvat.Request):
        """{source: 'annotation' | 'detector'}. Returns stages; HTTP 200 does not mean 'scored'."""
        body = await body_of(request)
        from autocvat.services.detector_execution import request_device
        from autocvat.services import landing_updates as updates

        run = body.get('progress_id')
        topics = set()
        if isinstance(run, str) and re.fullmatch(r'[a-zA-Z0-9-]{1,48}', run):
            topics = {updates.compute_topic(session) for name in (LC.USER_COOKIE, LC.ADMIN_COOKIE)
                      if (session := request.cookies.get(name))}

        def notify(device, fallback):
            updates.publish_compute(topics, {'run': run, 'device': device, 'fallback': fallback})

        def process():
            execution = {'prefer_cpu': body.get('compute_device') == 'cpu', 'fallback': False, 'device': None}
            if topics:
                execution['notify'] = notify
            token = request_device.set(execution)
            try:
                result = DS.process_item(repo_root, dataset_id, image_id, body.get('source'),
                                         scoring_method=body.get('scoring_method', 'clc'), prelabel_pipeline=body.get('prelabel_pipeline'))
            finally:
                request_device.reset(token)
            return result

        async with queue.slot:
            return await call(process)

    @app.put("/m31/ace/ds/{dataset_id}/item/{image_id}/draft")
    async def ace_ds_draft(dataset_id: str, image_id: str, request: _autocvat.Request):
        return await call(DS.save_draft, repo_root, dataset_id, image_id, await body_of(request))

    @app.delete("/m31/ace/ds/{dataset_id}/item/{image_id}/draft")
    async def ace_ds_draft_reset(dataset_id: str, image_id: str, source: str = "",
                                 result_id: str | None = None, expected_draft_digest: str | None = None):
        return await call(DS.reset_draft, repo_root, dataset_id, image_id, source, result_id, expected_draft_digest)

    @app.post("/m31/ace/ds/{dataset_id}/cvat/plan")
    async def ace_ds_cvat_plan(dataset_id: str, request: _autocvat.Request):
        """Read-only: target, frame/label mapping, duplicates, counts. Nothing is written."""
        body = await body_of(request)
        return await call(lambda: CA.plan(repo_root, dataset_id, body, client(request, body)))

    @app.post('/m31/ace/cvat/inspect')
    async def ace_cvat_inspect(request: _autocvat.Request):
        body = await body_of(request)
        return await call(lambda: CA.inspect_target(body,client(request,body)))

    @app.post('/m31/ace/cvat/connect')
    async def ace_cvat_connect(request: _autocvat.Request):
        body = await body_of(request)
        return await call(lambda: CA.connect(body,client(request,body)))

    @app.post('/m31/ace/ds/{dataset_id}/suggestions')
    async def ace_suggestions_preview(dataset_id: str, request: _autocvat.Request):
        from autocvat.services import ace_suggestions as SUG
        return await call(SUG.create_plan, repo_root, dataset_id, await body_of(request))

    @app.post('/m31/ace/ds/{dataset_id}/suggestions/approve')
    async def ace_suggestions_approve(dataset_id: str, request: _autocvat.Request):
        from autocvat.services import ace_suggestions as SUG
        return await call(SUG.approve, repo_root, dataset_id, await body_of(request))

    @app.post("/m31/ace/ds/{dataset_id}/cvat/apply")
    async def ace_ds_cvat_apply(dataset_id: str, request: _autocvat.Request):
        """{cvat_url, plan_id, confirm: true}: the only call that writes to CVAT."""
        body = await body_of(request)
        return await call(lambda: CA.apply(repo_root, dataset_id, body, client(request, body)))

    @app.post("/m31/ace/ds/{dataset_id}/cvat/reconcile")
    async def ace_ds_cvat_reconcile(dataset_id: str, request: _autocvat.Request):
        body = await body_of(request)
        return await call(lambda: CA.reconcile(repo_root, dataset_id, str(body.get("plan_id")), client(request, body)))

    @app.post("/m31/ace/ds/{dataset_id}/cvat/undo")
    async def ace_ds_cvat_undo(dataset_id: str, request: _autocvat.Request):
        body = await body_of(request)
        return await call(lambda: CA.undo(repo_root, dataset_id, str(body.get("plan_id")), client(request, body)))

    @app.get("/m31/ace/ds/{dataset_id}/cvat/journal/{plan_id}")
    async def ace_ds_cvat_journal(dataset_id: str, plan_id: str):
        return await call(CA.journal, repo_root, dataset_id, plan_id)

    return {}
