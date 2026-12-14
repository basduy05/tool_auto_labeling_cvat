"""FastAPI bridge for the merged AutoCVAT QR Landing Page and full Admin Panel.
Preserves 100% of landing_core.Handler logic (QR control, scheduling, site lock,
team editor, admin keys & roles, live online tracking, telemetry, and audit log)."""
import email.message
import io
import asyncio
import logging
import time
from contextlib import asynccontextmanager
from zipfile import BadZipFile
from typing import List, Tuple

from fastapi import Request
from fastapi.responses import Response, StreamingResponse

from autocvat.services import landing_core as LC
from autocvat.services import landing_updates as updates
from autocvat.services import system_data
from autocvat.services import studio_storage
from autocvat.services import vlm_client
from autocvat.services.archive_jobs import ArchiveJobs


class _FastAPIAdapterHandler(LC.Handler):
    """In-memory adapter around BaseHTTPRequestHandler so landing_core runs inside FastAPI."""

    def __init__(self, method: str, path: str, headers_list: List[Tuple[str, str]], body: bytes, client_ip: str):
        self.command = method.upper()
        self.path = path
        self.request_version = "HTTP/1.1"
        self.client_address = (client_ip or "127.0.0.1", 0)
        msg = email.message.Message()
        for k, v in headers_list:
            msg.add_header(k, v)
        if body and "Content-Length" not in msg:
            msg.add_header("Content-Length", str(len(body)))
        self.headers = msg
        self.rfile = io.BytesIO(body)
        self.wfile = io.BytesIO()
        self._resp_status = 200
        self._resp_headers: List[Tuple[str, str]] = []

    def send_response(self, code: int, message=None):
        self._resp_status = int(code)

    def send_header(self, keyword: str, value: str):
        self._resp_headers.append((keyword, str(value)))

    def end_headers(self):
        pass

    def log_message(self, fmt, *args):
        pass


def _dispatch(method: str, path: str, headers_list: List[Tuple[str, str]], body: bytes, client_ip: str, secure: bool = False):
    h = _FastAPIAdapterHandler(method, path, headers_list, body, client_ip)
    h.secure_session_cookie = secure
    if h.command == "POST":
        h.do_POST()
    elif h.command == "HEAD":
        h.do_HEAD()
    else:
        h.do_GET()
    return h._resp_status, h._resp_headers, h.wfile.getvalue()


def bind(_autocvat):
    app = _autocvat.app
    backup_task = None
    archive_jobs = ArchiveJobs(LC.ROOT, lambda: LC.STORE)
    archive_wakeup = None

    async def process_archives(startup_time, wakeup):
        recovered = False
        while True:
            if recovered:
                await wakeup.wait()
            wakeup.clear()
            try:
                if not recovered:
                    await _autocvat.run_in_threadpool(archive_jobs.recover, startup_time)
                    recovered = True
                while await _autocvat.run_in_threadpool(archive_jobs.run_next):
                    pass
            except Exception:
                logging.getLogger(__name__).exception("System archive worker paused")
                await asyncio.sleep(15)
                wakeup.set()

    async def schedule_backup():
        while True:
            delay = 60
            try:
                result = await _autocvat.run_in_threadpool(system_data.backup, LC.ROOT)
                if result.get("time"):
                    delay = max(10, int(system_data.BACKUP_SECONDS - (time.time() - result["time"])))
            except Exception as exc:
                logging.getLogger(__name__).warning("AutoCVAT backup did not complete: %s", type(exc).__name__)
            await asyncio.sleep(delay)

    async def start_backups():
        nonlocal backup_task
        if LC.STORE.name == "turso" and getattr(LC.STORE.previous, "name", "") == "redis":
            backup_task = asyncio.create_task(schedule_backup())

    async def stop_backups():
        if backup_task:
            backup_task.cancel()
            await asyncio.gather(backup_task, return_exceptions=True)

    previous_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(application):
        nonlocal archive_wakeup
        async with previous_lifespan(application) as state:
            await _autocvat.run_in_threadpool(studio_storage.validate)
            await start_backups()
            archive_wakeup = asyncio.Event()
            archive_task = asyncio.create_task(process_archives(time.time(), archive_wakeup))
            try:
                yield state
            finally:
                archive_wakeup = None
                archive_task.cancel()
                await asyncio.gather(archive_task, return_exceptions=True)
                await stop_backups()

    app.router.lifespan_context = lifespan

    async def system_owner(request):
        def owner():
            account = LC.resolve_admin_caller(LC.STORE.load(), request.headers.get("cookie") or "")
            return account if account and account["role"] == "owner" else None

        return await _autocvat.run_in_threadpool(owner)

    @app.get("/api/admin/system/health")
    async def admin_system_health(request: Request):
        try:
            owner = await system_owner(request)
        except Exception:
            return _autocvat.JSONResponse({"error": "Kho xác thực đang gián đoạn. Máy chủ API vẫn phản hồi."}, status_code=503)
        if not owner:
            return _autocvat.JSONResponse({"error": "Cần tài khoản Admin toàn quyền."}, status_code=403)
        try:
            result = await _autocvat.run_in_threadpool(system_data.diagnostics, LC.ROOT)
        except (OSError, ValueError):
            return _autocvat.JSONResponse({"error": "Chưa đọc được tình trạng hệ thống."}, status_code=503)
        queue = getattr(app.state, "scoring_queue", None)
        result["scoring"] = queue.saturation() if queue is not None else None
        return _autocvat.JSONResponse(result, headers={"Cache-Control": "no-store"})

    @app.get("/api/admin/system/qwen-usage")
    async def admin_qwen_usage(request: Request, page: int = 1):
        if not await system_owner(request):
            return _autocvat.JSONResponse({"error": "Cần tài khoản Admin toàn quyền."}, status_code=403)
        queue = getattr(app.state, "scoring_queue", None)
        if queue is None:
            return _autocvat.JSONResponse({"error": "Hàng đợi chấm điểm chưa sẵn sàng."}, status_code=503)
        result = await _autocvat.run_in_threadpool(queue.token_usage, page)
        # Reads the local ledger only. It never contacts the provider.
        budget = await _autocvat.run_in_threadpool(vlm_client.status, queue.root, "openrouter_38_flash_alibaba")
        result["budget"] = {"limit_usd": budget["budget_limit_usd"], "used_usd": budget["budget_used_usd"],
                            "pending": budget.get("pending_charges", 0)}
        return _autocvat.JSONResponse(result, headers={"Cache-Control": "no-store"})

    @app.get("/api/admin/system/archives")
    async def admin_archive_jobs(request: Request, page: int = 1):
        owner = await system_owner(request)
        if not owner:
            return _autocvat.JSONResponse({"error": "Cần tài khoản Admin toàn quyền."}, status_code=403)
        result = await _autocvat.run_in_threadpool(archive_jobs.list, owner["id"], page)
        return _autocvat.JSONResponse(result, headers={"Cache-Control": "no-store"})

    @app.post("/api/admin/system/archives")
    async def admin_request_archive(request: Request, kind: str, source: str = "current"):
        owner = await system_owner(request)
        if not owner:
            return _autocvat.JSONResponse({"error": "Cần tài khoản Admin toàn quyền."}, status_code=403)
        if kind not in ("export", "import") or source not in ("current", "backup"):
            return _autocvat.JSONResponse({"error": "Yêu cầu ZIP không hợp lệ."}, status_code=400)
        worker = archive_wakeup
        if worker is None:
            return _autocvat.JSONResponse({"error": "Hàng đợi ZIP chưa sẵn sàng."}, status_code=503)
        data = None
        if kind == "import":
            data = bytearray()
            async for chunk in request.stream():
                data.extend(chunk)
                if len(data) > system_data.MAX_ZIP_BYTES:
                    return _autocvat.JSONResponse({"error": "Bản ZIP vượt giới hạn 64 MB."}, status_code=413)
            if not data:
                return _autocvat.JSONResponse({"error": "Chưa chọn tệp ZIP."}, status_code=400)
        try:
            result = await _autocvat.run_in_threadpool(archive_jobs.request, owner["id"], kind, source=source, data=data)
        except Exception:
            logging.getLogger(__name__).exception("Could not save system archive request")
            return _autocvat.JSONResponse({"error": "Không lưu được yêu cầu ZIP. Kiểm tra dung lượng của kho dữ liệu."}, status_code=503)
        worker.set()
        return _autocvat.JSONResponse(result, status_code=202)

    @app.get("/api/admin/system/archives/{job_id}/file")
    async def admin_archive_file(request: Request, job_id: str):
        owner = await system_owner(request)
        if not owner:
            return _autocvat.JSONResponse({"error": "Cần tài khoản Admin toàn quyền."}, status_code=403)
        try:
            data = await _autocvat.run_in_threadpool(archive_jobs.download, owner["id"], job_id)
        except Exception:
            return _autocvat.JSONResponse({"error": "Chưa đọc được tệp ZIP. Có thể thử tải lại."}, status_code=503)
        if data is None:
            return _autocvat.JSONResponse({"error": "Tệp ZIP chưa sẵn sàng hoặc đã tải."}, status_code=404)
        return Response(data, media_type="application/zip", headers={"Cache-Control": "no-store",
                        "Content-Disposition": f'attachment; filename="autocvat-system-{job_id[:8]}.zip"'})

    @app.post("/api/admin/system/archives/{job_id}/received")
    async def admin_archive_received(request: Request, job_id: str):
        owner = await system_owner(request)
        if not owner:
            return _autocvat.JSONResponse({"error": "Cần tài khoản Admin toàn quyền."}, status_code=403)
        try:
            removed = await _autocvat.run_in_threadpool(archive_jobs.acknowledge, owner["id"], job_id)
        except Exception:
            return _autocvat.JSONResponse({"error": "Đã nhận tệp nhưng chưa dọn được ZIP trên máy chủ."}, status_code=503)
        return _autocvat.JSONResponse({"ok": removed}, status_code=200 if removed else 404)

    @app.get("/api/admin/system/archive")
    async def admin_system_archive(request: Request, source: str = "current"):
        if not await system_owner(request):
            return _autocvat.JSONResponse({"error": "Cần tài khoản Admin toàn quyền."}, status_code=403)
        try:
            data = await _autocvat.run_in_threadpool(system_data.read_backup) if source == "backup" else (
                await _autocvat.run_in_threadpool(system_data.export_archive, LC.ROOT))
        except ValueError as exc:
            return _autocvat.JSONResponse({"error": str(exc)}, status_code=400)
        except Exception:
            return _autocvat.JSONResponse({"error": "Chưa tải được bản sao dữ liệu."}, status_code=503)
        if data is None:
            return _autocvat.JSONResponse({"error": "Chưa có bản sao Upstash."}, status_code=404)
        return Response(data, media_type="application/zip", headers={
            "Content-Disposition": 'attachment; filename="autocvat-system.zip"', "Cache-Control": "no-store",
        })

    @app.post("/api/admin/system/archive")
    async def admin_system_import(request: Request):
        account = await system_owner(request)
        if not account:
            return _autocvat.JSONResponse({"error": "Cần tài khoản Admin toàn quyền."}, status_code=403)
        data = bytearray()
        async for chunk in request.stream():
            data.extend(chunk)
            if len(data) > system_data.MAX_ZIP_BYTES:
                return _autocvat.JSONResponse({"error": "Bản ZIP vượt giới hạn 64 MB."}, status_code=413)
        try:
            result = await _autocvat.run_in_threadpool(system_data.import_archive, LC.ROOT, data)
        except (BadZipFile, OSError, KeyError, TypeError):
            return _autocvat.JSONResponse({"error": "Không đọc được bản ZIP dữ liệu AutoCVAT."}, status_code=400)
        except ValueError as exc:
            return _autocvat.JSONResponse({"error": str(exc)}, status_code=400)
        await _autocvat.run_in_threadpool(LC.append_audit, account["label"], account["role"], "Nhập bản sao dữ liệu",
                                         f"{result['accounts']} tài khoản · {result['logs']} log · {result['data_groups']} nhóm dữ liệu")
        return _autocvat.JSONResponse(result)

    @app.get('/api/updates/{scope}')
    async def landing_change_stream(scope: str, request: Request):
        if scope in ('landing', 'locked'):
            device = request.cookies.get(LC.COOKIE_NAME) or ''
            identity = ('landing', device) if LC.TRIBUTE_DEVICE.fullmatch(device) else None
            device_name, loc, *_ = LC.parse_device_info(request.headers)
            topics = {'qr', 'cms', 'team'} if scope == 'landing' else {'site'}
            return StreamingResponse(updates.stream(topics, identity, metadata={'dev': device_name, 'loc': loc}),
                                     media_type='text/event-stream', headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})
        if scope not in ('studio', 'admin'):
            return Response(status_code=404)

        def subscriber():
            st = LC.STORE.load()
            cookie = request.headers.get('cookie') or ''
            user = LC.get_user_from_cookie(st, cookie)
            admin = LC.get_admin_from_cookie(st, cookie)
            admin_role = LC.user_admin_role(st, user) if user else None
            if scope == 'admin' and not (admin or admin_role):
                return None
            if user and (scope == 'studio' or not admin):
                return ('user', user['id']), user['username'], admin_role
            if admin:
                identity = ('admin', admin['id']) if admin['id'] != 'env' else None
                return identity, LC._admin_username(admin), admin.get('role', 'editor')
            return None

        account = await _autocvat.run_in_threadpool(subscriber)
        if account is None:
            return Response(status_code=403)
        identity, username, role = account
        aliases = {}
        topics = {'state', 'presence', 'cms'}
        session = request.cookies.get(LC.USER_COOKIE if identity and identity[0] == 'user' else LC.ADMIN_COOKIE)
        if session:
            topic = updates.session_topic(session)
            topics.add(topic)
            aliases[topic] = 'session_revoked'
        if scope == 'studio':
            topics.add('scoring_queue')
            personal = {'userlog:' + username.lower(): 'personal', 'quest:' + username.lower(): 'quest'}
            aliases.update(personal)
            topics.update(personal)
            if session:
                topics.add(updates.compute_topic(session))
        else:
            topics.add('team')
        if scope == 'admin' and role == 'owner':
            topics.update({'roles', 'studio', 'audit', 'account', 'qr', 'qr_log', 'landing', 'landing_presence', 'tribute', 'feedback', 'scoring_queue'})
        return StreamingResponse(updates.stream(topics, identity, aliases), media_type='text/event-stream',
                                 headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})

    async def _handle(request: Request, override_path: str = ""):
        body = await request.body() if request.method == "POST" else b""
        qs = request.url.query
        raw_path = override_path or request.url.path
        full_path = f"{raw_path}?{qs}" if qs else raw_path
        hdrs = [(k, v) for k, v in request.headers.items()]
        cip = request.client.host if request.client else "127.0.0.1"
        status, resp_headers, content = await _autocvat.run_in_threadpool(
            _dispatch, request.method, full_path, hdrs, body, cip,
            request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https",
        )
        resp = _autocvat.Response(content=content, status_code=status)
        for k, v in resp_headers:
            kl = k.lower()
            if kl in ("content-length",):
                continue
            if kl == "content-type":
                resp.headers["content-type"] = v
            else:
                resp.headers.append(k, v)
        return resp

    @app.api_route("/home", methods=["GET", "HEAD"])
    @app.api_route("/home/", methods=["GET", "HEAD"])
    @app.api_route("/landing", methods=["GET", "HEAD"])
    @app.api_route("/landing/", methods=["GET", "HEAD"])
    @app.api_route("/m31/ace/landing", methods=["GET", "HEAD"])
    async def landing_index(request: Request):
        return await _handle(request)

    @app.api_route("/admin", methods=["GET", "HEAD"])
    @app.api_route("/admin/", methods=["GET", "HEAD"])
    async def landing_admin_page(request: Request):
        return await _handle(request, "/admin")

    @app.get("/home/landing")
    @app.get("/home/studio")
    @app.get("/home/admin")
    async def workspace_page():
        return Response(LC.render("workspace.html"), media_type="text/html", headers={"Cache-Control": "no-store"})

    @app.get("/home/workspace-access")
    async def workspace_access(request: Request):
        cookie = request.headers.get("cookie", "")

        def read_access():
            with LC._lock:
                state = LC.STORE.load()
                _, session = LC.authenticated_session(state, cookie)
                return {
                    "session": session,
                    "admin": LC.has_admin_cookie(state, cookie),
                    "site_mode": LC.effective_site_mode(state, time.time()),
                }

        return _autocvat.JSONResponse(await _autocvat.run_in_threadpool(read_access),
                                      headers={"Cache-Control": "no-store"})

    @app.api_route("/qr.svg", methods=["GET", "HEAD"])
    async def landing_qr_svg(request: Request):
        return await _handle(request)

    @app.api_route("/qr-landing.svg", methods=["GET", "HEAD"])
    async def landing_qr_landing_svg(request: Request):
        return await _handle(request)

    @app.api_route("/go", methods=["GET", "HEAD"])
    async def landing_go(request: Request):
        return await _handle(request)

    @app.api_route("/s/{code}", methods=["GET", "HEAD"])
    async def landing_scan(code: str, request: Request):
        return await _handle(request)

    @app.api_route("/api/status", methods=["GET", "HEAD"])
    async def landing_api_status(request: Request):
        return await _handle(request)

    @app.api_route("/api/team", methods=["GET", "HEAD"])
    async def landing_api_team(request: Request):
        return await _handle(request)

    @app.api_route("/team-photo/{mid}", methods=["GET", "HEAD"])
    async def landing_team_photo(mid: str, request: Request):
        return await _handle(request)

    @app.post("/api/visit-meta")
    async def landing_visit_meta(request: Request):
        return await _handle(request)

    @app.api_route("/api/avatars", methods=["GET", "HEAD"])
    async def landing_api_avatars(request: Request):
        return await _handle(request)

    @app.api_route("/avatars/{file_name:path}", methods=["GET", "HEAD"])
    async def landing_avatar_file(file_name: str, request: Request):
        return await _handle(request)

    @app.api_route("/api/presence", methods=["GET", "HEAD"])
    async def landing_api_presence(request: Request):
        return await _handle(request)

    @app.post("/api/me/accept-terms")
    async def landing_api_me_accept_terms(request: Request):
        return await _handle(request)

    @app.post("/api/me/settings")
    async def landing_api_me_settings(request: Request):
        return await _handle(request)

    @app.api_route("/api/me", methods=["GET", "HEAD"])
    async def landing_api_me(request: Request):
        return await _handle(request)

    @app.post("/api/register")
    async def landing_api_register(request: Request):
        return await _handle(request)

    @app.post("/api/login")
    async def landing_api_login(request: Request):
        return await _handle(request)

    @app.post("/api/logout")
    async def landing_api_logout(request: Request):
        return await _handle(request)

    @app.post("/api/studio-visit")
    async def landing_studio_visit(request: Request):
        return await _handle(request)

    @app.post("/api/studio/event")
    async def landing_studio_event(request: Request):
        return await _handle(request)

    @app.post("/api/studio/feedback")
    async def landing_studio_feedback(request: Request):
        return await _handle(request)

    @app.post("/api/quests/track")
    async def landing_quests_track(request: Request):
        return await _handle(request)

    @app.api_route("/api/cms/public", methods=["GET", "HEAD"])
    async def landing_cms_public(request: Request):
        return await _handle(request)

    @app.get("/api/tribute/status")
    async def landing_tribute_status(request: Request):
        return await _handle(request)

    @app.post("/api/tribute/log")
    async def landing_tribute_log(request: Request):
        return await _handle(request)

    @app.post("/api/me/onboarding-done")
    async def landing_onboarding_done(request: Request):
        return await _handle(request)

    @app.api_route("/api/admin/state", methods=["GET", "HEAD", "POST"])
    async def landing_admin_state(request: Request):
        return await _handle(request)

    @app.get("/api/admin/logs/{kind}")
    async def landing_admin_logs(kind: str, request: Request):
        return await _handle(request)

    @app.get("/api/admin/user-profile")
    async def landing_admin_user_profile(request: Request):
        return await _handle(request)

    @app.get("/api/visit/context")
    async def landing_visit_context(request: Request):
        return await _handle(request)

    @app.get('/api/me/studio-log')
    async def landing_personal_studio_log(request: Request):
        return await _handle(request)

    @app.post("/api/admin/{action}")
    async def landing_admin_action(action: str, request: Request):
        return await _handle(request)

    @app.api_route("/favicon.ico", methods=["GET", "HEAD"], include_in_schema=False)
    async def landing_favicon(request: Request):
        return await _handle(request, "/static/favicon.ico")

    @app.api_route("/static/{file_path:path}", methods=["GET", "HEAD"])
    async def landing_static(file_path: str, request: Request):
        return await _handle(request)

    return {}
