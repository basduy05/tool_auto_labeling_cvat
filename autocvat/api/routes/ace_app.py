"""Standalone upload -> score -> route -> draft -> confirm -> CVAT app (/m31/ace/app) and its API (/m31/ace/ds/...).
Logic lives in autocvat.services.{ace_pipeline, ace_dataset, cvat_apply}; this file maps HTTP to it.
The CVAT token travels in the X-CVAT-Token header of each request and is never stored."""
import asyncio
import os
import re
from collections import defaultdict
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zipfile import ZipFile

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
for _font in ('manrope-latin.woff2','manrope-vietnamese.woff2'):
    APP_FILES[_font] = ('web_client/landing/static/fonts/' + _font, 'font/woff2')
NO_CACHE = {"Cache-Control": "no-cache, no-store, must-revalidate", "Pragma": "no-cache", "Expires": "0"}


def _thumbnail(source, *, orient=True):
    from PIL import Image, ImageOps

    with Image.open(source) as image:
        if not orient and image.getexif().get(274, 1) != 1:
            return None
        image.draft("RGB", (480, 300))
        preview = ImageOps.exif_transpose(image) if orient else image
        preview.thumbnail((480, 300))
        output = BytesIO()
        preview.convert("RGB").save(output, format="JPEG", quality=78)
    return output.getvalue()


@lru_cache(maxsize=192)
def _dataset_thumbnail(path, _mtime, _size, orient):
    return _thumbnail(path, orient=orient)


@lru_cache(maxsize=8)
def _sample_preview(path):
    def first_image(archive):
        return next((name for name in sorted(archive.namelist()) if Path(name).suffix.lower() in DS.IMAGE_EXTS), None)

    with ZipFile(path) as archive:
        first = first_image(archive)
        if first:
            return _thumbnail(BytesIO(archive.read(first)))
        with ZipFile(BytesIO(archive.read("images.zip"))) as images:
            return _thumbnail(BytesIO(images.read(first_image(images))))


def bind(_autocvat):
    repo_root = Path(_autocvat.ROOT)
    app = _autocvat.app
    queue = ScoringQueue(repo_root, _autocvat.run_in_threadpool)
    input_locks = defaultdict(asyncio.Lock)
    app.state.scoring_queue = queue

    @app.middleware("http")
    async def require_studio_session(request, call_next):
        paths = ("/m31/ace/vlm", "/m31/ace/ds", "/m31/ace/xml", "/m31/ace/review", "/m31/ace/cvat", "/m31/ace/preflight")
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
        if path.startswith("/m31/ace/ds/"):
            identity = await dataset_identity(request)
            request.state.dataset_identity = identity
            DS.review_actor.set(identity[0] or "local")
        if path.startswith("/m31/ace/ds/demo_"):
            identity = await dataset_identity(request)
            request.state.dataset_identity = identity
            token = DS.demo_actor.set(identity[0] or "local")
            try:
                return await call_next(request)
            finally:
                DS.demo_actor.reset(token)
        # Only intake screens and file previews may resolve an unpublished dataset.
        if re.fullmatch(r"/m31/ace/ds/[^/]+/(inputs(?:/[^/]+)?|image/[^/]+)", path):
            identity = await dataset_identity(request)
            request.state.dataset_identity = identity
            token = DS.intake_owner.set(identity[0] or "local-intake")
            try:
                return await call_next(request)
            finally:
                DS.intake_owner.reset(token)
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

    async def dataset_identity(request):
        if hasattr(request.state, "dataset_identity"):
            return request.state.dataset_identity
        cookie = request.headers.get("cookie") or ""
        if not (LC.USER_COOKIE in request.cookies or LC.ADMIN_COOKIE in request.cookies):
            hosted = os.environ.get("SPACE_ID") or os.environ.get("HF_SPACE_ID")
            return (None if hosted else "local"), False

        def resolve():
            state = LC.STORE.load()
            user = LC.get_user_from_cookie(state, cookie)
            admin = LC.get_admin_from_cookie(state, cookie)
            caller = LC.resolve_admin_caller(state, cookie)
            owner = f"user:{user['id']}" if user else f"admin:{admin['id']}" if admin else None
            return owner, bool(caller and caller["role"] == "owner")

        return await _autocvat.run_in_threadpool(resolve)

    async def submitted_files(form):
        return [(upload.filename, await upload.read()) for upload in form.getlist("files") if hasattr(upload, "read")]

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

    def session_guard(request):
        cookie = request.headers.get("cookie") or ""
        if not (LC.USER_COOKIE in request.cookies or LC.ADMIN_COOKIE in request.cookies):
            return None
        def check():
            if not LC.has_studio_access(cookie):
                raise AR.ReviewError(401,"SESSION_ENDED","Phiên đăng nhập đã kết thúc.")
        return check

    @app.get("/m31/ace/vlm/status")
    async def ace_vlm_status(vlm_profile: str = None):
        from autocvat.services import vlm_client
        return await call(vlm_client.status, repo_root, vlm_profile)

    @app.post("/api/scoring-queue", status_code=202)
    async def submit_scoring_queue(request: _autocvat.Request):
        owner = await queue_identity(request)
        body = await body_of(request)
        ids = body.get("image_ids")
        if ids is not None:
            if not isinstance(ids, list) or any(not isinstance(x, str) for x in ids):
                raise _autocvat.HTTPException(400, "Danh sách ảnh không hợp lệ")
            ids = list(dict.fromkeys(ids))
        dataset_id = str(body.get("dataset_id") or "")
        token = DS.demo_actor.set(f"{owner['kind']}:{owner['id']}")
        reviewer = DS.review_actor.set(DS.demo_actor.get())
        try:
            async with input_locks[dataset_id]:
                return await queue.submit(owner, dataset_id, ids, body, **({"session_guard":session_guard(request)} if body.get("scoring_method")=="vlm" else {}))
        except AR.ReviewError as error:
            fail(error)
        finally:
            DS.demo_actor.reset(token)
            DS.review_actor.reset(reviewer)

    @app.get("/api/scoring-queue")
    @app.get("/api/admin/scoring-queue")
    async def scoring_queue_list(request: _autocvat.Request, page: int = 1, status: str = "", model: str = "", search: str = "", visit: str = "", session: str = ""):
        admin = in_admin(request)
        user = await queue_identity(request, admin)
        history = await _autocvat.run_in_threadpool(queue.history)
        return queue.list(user, admin, page, history, status=status[:40], model=model[:180], search=search[:180],
                          visit=visit[:40] if admin else "", session=session[:40] if admin else "")

    @app.get("/api/scoring-queue/history/{dataset_id}")
    async def ace_dataset_scoring_history(dataset_id: str, request: _autocvat.Request):
        identity = await queue_identity(request)
        return await _autocvat.run_in_threadpool(queue.dataset_history, identity, dataset_id)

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
        files = await submitted_files(form)
        profile, name = str(form.get("profile") or ""), str(form.get("name") or "")
        owner, is_admin = await dataset_identity(request)
        if form.get("validate_input") != "1":
            return await call(DS.create_dataset, repo_root, profile, files, name, owner=owner)
        demo_source = form.get("demo_source")
        pending = form.get("pending_intake") == "1"
        if pending:
            owner = owner or "local-intake"
        token = DS.intake_owner.set(owner if pending else None)
        try:
            created = await call(DS.create_dataset, repo_root, profile, files, name, strict_input=True, owner=owner,
                                 demo_source=demo_source if demo_source in DS.SAMPLES else None, pending_intake=pending)
            created["inputs"] = await call(DS.input_details, repo_root, created["dataset"]["dataset_id"], owner=owner, is_admin=is_admin)
            return created
        finally:
            DS.intake_owner.reset(token)

    @app.post("/m31/ace/ds/{dataset_id}/intake/finish")
    async def ace_ds_finish_intake(dataset_id: str, request: _autocvat.Request):
        owner, _ = await dataset_identity(request)
        async with input_locks[dataset_id]:
            await call(DS.finish_intake, repo_root, dataset_id, owner or "local-intake")
        return {"finished": True}

    @app.delete("/m31/ace/ds/{dataset_id}/intake")
    async def ace_ds_cancel_intake(dataset_id: str, request: _autocvat.Request):
        owner, _ = await dataset_identity(request)
        async with input_locks[dataset_id]:
            await call(DS.cancel_intake, repo_root, dataset_id, owner or "local-intake")
        return {"cancelled": True}

    @app.get("/m31/ace/ds")
    async def ace_ds_list(request: _autocvat.Request):
        owner, _ = await dataset_identity(request)
        return {"datasets": await call(DS.list_datasets, repo_root, owner=owner)}

    @app.get("/m31/ace/ds/samples")
    async def ace_ds_samples():
        return {"samples": [{"key": key, "dataset_id": f"demo_{key}", "name": name, "n_images": count, "created_at": created}
                            for key, (_, name, count, created) in DS.SAMPLES.items()]}

    @app.get("/m31/ace/ds/samples/{sample}/preview")
    async def ace_ds_sample_preview(sample: str):
        info = DS.SAMPLES.get(sample)
        if info is None:
            raise _autocvat.HTTPException(404, "Không tìm thấy bộ dữ liệu mẫu")
        content = await call(_sample_preview, repo_root / DS.SAMPLE_DIR / info[0])
        return _autocvat.Response(content=content, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    @app.get("/m31/ace/ds/samples/{sample}")
    async def ace_ds_sample(sample: str):
        info = DS.SAMPLES.get(sample)
        if info is None:
            raise _autocvat.HTTPException(404, "Không tìm thấy bộ dữ liệu mẫu")
        filename = info[0]
        return _autocvat.FileResponse(repo_root / DS.SAMPLE_DIR / filename,
                                     media_type="application/zip", filename=filename)

    @app.post('/m31/ace/ds/from-cvat')
    async def ace_ds_from_cvat(request: _autocvat.Request):
        from autocvat.services import ace_web_cvat as IMPORT
        body = await body_of(request)
        return await call(lambda: IMPORT.create(repo_root,body,client(request,body)))

    @app.get("/m31/ace/ds/{dataset_id}")
    async def ace_ds_get(dataset_id: str, route: str = None, source: str = None,scoring_method:str=None, prelabel_pipeline: str = None, vlm_profile: str = None, vlm_run: str = None):
        return await call(DS.summary, repo_root, dataset_id, route, source,scoring_method=scoring_method, prelabel_pipeline=prelabel_pipeline, vlm_profile=vlm_profile, vlm_run=vlm_run)

    @app.delete("/m31/ace/ds/{dataset_id}", status_code=204)
    async def ace_ds_delete(dataset_id: str, request: _autocvat.Request):
        owner, _ = await dataset_identity(request)
        async with input_locks[dataset_id]:
            if any(job["dataset_id"] == dataset_id and job["status"] in ACTIVE for job in queue.jobs.values()):
                fail(DS._err(409, "DS_INPUT_BUSY", "Chờ hoặc dừng lượt chấm của bộ dữ liệu trước khi xóa."))
            await call(DS.delete_owned, repo_root, dataset_id, owner)
        return _autocvat.Response(status_code=204)

    @app.get("/m31/ace/ds/{dataset_id}/inputs")
    async def ace_ds_inputs(dataset_id: str, request: _autocvat.Request):
        owner, is_admin = await dataset_identity(request)
        return await call(DS.input_details, repo_root, dataset_id, owner=owner or DS.intake_owner.get(), is_admin=is_admin)

    @app.put("/m31/ace/ds/{dataset_id}/inputs")
    async def ace_ds_update_inputs(dataset_id: str, request: _autocvat.Request):
        form = await request.form()
        owner, is_admin = await dataset_identity(request)
        files = await submitted_files(form)
        keep_images = list(dict.fromkeys(str(value) for value in form.getlist("keep_images")))
        try:
            keep_labels = list(dict.fromkeys(int(value) for value in form.getlist("keep_labels")))
        except (ValueError, TypeError):
            fail(DS._err(400, "DS_INPUT_MISSING", "Danh sách tệp nhãn cần giữ không hợp lệ."))
        async with input_locks[dataset_id]:
            if any(job["dataset_id"] == dataset_id and job["status"] in ACTIVE for job in queue.jobs.values()):
                fail(DS._err(409, "DS_INPUT_BUSY", "Bộ dữ liệu đang có lượt chấm điểm. Chờ lượt chấm kết thúc hoặc hủy trước khi cập nhật."))
            owner = owner or DS.intake_owner.get()
            changes = await call(DS.update_inputs, repo_root, dataset_id, str(form.get("name") or ""), files,
                                 keep_images, keep_labels, str(form.get("revision") or ""), owner=owner, is_admin=is_admin)
            updated = await call(DS.summary, repo_root, dataset_id)
            updated["inputs"] = {**await call(DS.input_details, repo_root, dataset_id, owner=owner, is_admin=is_admin), **changes}
            return updated

    @app.get("/m31/ace/ds/{dataset_id}/inputs/{file_id}")
    async def ace_ds_input_annotation(dataset_id: str, file_id: int, preview: bool = False):
        _, content = await call(DS.input_annotation, repo_root, dataset_id, file_id, limit=8193 if preview else None)
        return _autocvat.Response(content=content, media_type="text/plain; charset=utf-8", headers=NO_CACHE)

    @app.get("/m31/ace/ds/{dataset_id}/image/{image_id}")
    async def ace_ds_image(dataset_id: str, image_id: str, request: _autocvat.Request,
                           thumbnail: bool = False, preview: bool = False):
        path = await call(DS.image_file, repo_root, dataset_id, image_id)
        stat = await call(path.stat)
        variant = "preview" if preview else "thumbnail" if thumbnail else "original"
        etag = f'"{path.name}-{stat.st_mtime_ns:x}-{stat.st_size:x}-{variant}"'
        headers = {"Cache-Control": "private, no-cache", "ETag": etag}
        if any(tag.strip().removeprefix("W/") in (etag, "*")
               for tag in request.headers.get("if-none-match", "").split(",")):
            return _autocvat.Response(status_code=304, headers=headers)
        if thumbnail or preview:
            content = await call(_dataset_thumbnail, path, stat.st_mtime_ns, stat.st_size, not preview)
            if content is None:
                return _autocvat.Response(status_code=204, headers=headers)
            return _autocvat.Response(content=content, media_type="image/jpeg", headers=headers)
        return _autocvat.FileResponse(str(path), stat_result=stat, headers=headers)

    @app.get('/m31/ace/ds/{dataset_id}/export')
    async def ace_ds_export(dataset_id: str, source: str = 'annotation', scoring_method: str = 'annotation', part: str = 'scores', prelabel_pipeline: str = None, vlm_profile: str = None, vlm_run: str = None):
        from autocvat.services import ace_web_export as EXPORT
        name, media, text = await call(EXPORT.export, repo_root, dataset_id, source=source, scoring_method=scoring_method, part=part, prelabel_pipeline=prelabel_pipeline, vlm_profile=vlm_profile, vlm_run=vlm_run)
        return _autocvat.Response(content=text.encode('utf-8'), media_type=media,
                                  headers={**NO_CACHE, 'Content-Disposition': f'attachment; filename="{name}"'})

    @app.get("/m31/ace/ds/{dataset_id}/item/{image_id}")
    async def ace_ds_item(dataset_id: str, image_id: str, scoring_method: str = None, vlm_profile: str = None, vlm_run: str = None):
        return await call(DS.get_item, repo_root, dataset_id, image_id, scoring_method=scoring_method, vlm_profile=vlm_profile, vlm_run=vlm_run)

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

        extra = {}
        if body.get("scoring_method")=="vlm" or body.get("vlm_profile") or body.get("prelabel_pipeline")=="yolo11s_vlm":
            extra = dict(vlm_profile=body.get("vlm_profile"),vlm_run=body.get("vlm_run"),
                         external_consent=body.get("external_consent"),session_guard=session_guard(request))

        def process():
            execution = {'prefer_cpu': body.get('compute_device') == 'cpu', 'fallback': False, 'device': None}
            if topics:
                execution['notify'] = notify
            token = request_device.set(execution)
            try:
                result = DS.process_item(repo_root, dataset_id, image_id, body.get('source'),
                                         scoring_method=body.get('scoring_method', 'clc'), prelabel_pipeline=body.get('prelabel_pipeline'), **extra)
            finally:
                request_device.reset(token)
            return result

        if extra:
            async with queue.slot:
                return await call(process)
        async with input_locks[dataset_id], queue.slot:
            return await call(process)

    @app.put("/m31/ace/ds/{dataset_id}/item/{image_id}/draft")
    async def ace_ds_draft(dataset_id: str, image_id: str, request: _autocvat.Request):
        body = await body_of(request)
        body.pop("_history_origin", None)
        return await call(DS.save_draft, repo_root, dataset_id, image_id, body)

    @app.get("/m31/ace/ds/{dataset_id}/item/{image_id}/draft-history")
    async def ace_ds_draft_history(dataset_id: str, image_id: str, offset: int = 0, scoring_method: str = None, vlm_profile: str = None, vlm_run: str = None):
        return await call(DS.draft_history, repo_root, dataset_id, image_id, offset=max(0, offset), scoring_method=scoring_method, vlm_profile=vlm_profile, vlm_run=vlm_run)

    @app.delete("/m31/ace/ds/{dataset_id}/item/{image_id}/draft")
    async def ace_ds_draft_reset(dataset_id: str, image_id: str, source: str = "",
                                 result_id: str | None = None, expected_draft_digest: str | None = None):
        return await call(DS.reset_draft, repo_root, dataset_id, image_id, source, result_id, expected_draft_digest)

    @app.post("/m31/ace/ds/{dataset_id}/cvat/plan")
    async def ace_ds_cvat_plan(dataset_id: str, request: _autocvat.Request):
        """Read-only: target, frame/label mapping, duplicates, counts. Nothing is written."""
        body = await body_of(request)
        from autocvat.services.ace_web_cvat import transfer
        return await call(lambda: transfer(CA.plan,repo_root,dataset_id,body,client(request,body)))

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

    @app.post('/m31/ace/ds/{dataset_id}/suggestions/reset')
    async def ace_suggestions_reset(dataset_id: str, request: _autocvat.Request):
        from autocvat.services import ace_suggestions as SUG
        return await call(SUG.reset_all, repo_root, dataset_id, await body_of(request))

    @app.post("/m31/ace/ds/{dataset_id}/cvat/apply")
    async def ace_ds_cvat_apply(dataset_id: str, request: _autocvat.Request):
        """{cvat_url, plan_id, confirm: true}: the only call that writes to CVAT."""
        body = await body_of(request)
        from autocvat.services.ace_web_cvat import transfer
        return await call(lambda: transfer(CA.apply,repo_root,dataset_id,body,client(request,body)))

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
