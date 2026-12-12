"""FastAPI bridge for the merged AutoCVAT QR Landing Page and full Admin Panel.
Preserves 100% of landing_core.Handler logic (QR control, scheduling, site lock,
team editor, admin keys & roles, live online tracking, telemetry, and audit log)."""
import email.message
import io
from typing import List, Tuple

from fastapi import Request
from fastapi.responses import Response, StreamingResponse

from autocvat.services import landing_core as LC
from autocvat.services import landing_updates as updates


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

    @app.get('/api/me/studio-log')
    async def landing_personal_studio_log(request: Request):
        return await _handle(request)

    @app.post("/api/admin/{action}")
    async def landing_admin_action(action: str, request: Request):
        return await _handle(request)

    @app.api_route("/static/{file_path:path}", methods=["GET", "HEAD"])
    async def landing_static(file_path: str, request: Request):
        return await _handle(request)

    return {}
