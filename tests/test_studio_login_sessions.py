from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi.testclient import TestClient

from autocvat.api.app import app
from autocvat.services import landing_core as landing
from autocvat.services import visit_context as visits


@pytest.fixture
def accounts(monkeypatch, tmp_path):
    monkeypatch.setattr(landing, "DATA", tmp_path)
    monkeypatch.setattr(landing, "STORE", landing.FileStore())
    monkeypatch.setenv("ADMIN_KEY", "env-fixture-key")
    monkeypatch.setenv("SPACE_ID", "fixture-space")
    state = landing._default_state()
    state["users"] = [{"id": "studio-id", "username": "reviewer", "name": "Reviewer", "role": "annotator",
                       "status": "approved", "terms_accepted_at": "fixture", "hash": landing.hash_key(state, "fixture-pass")}]
    state["admin_keys"] = [{"id": "fixture-admin", "username": "owner", "label": "Owner", "role": "owner",
                            "hash": landing.hash_key(state, "fixture-admin-key")},
                           {"id": "fixture-editor", "username": "editor", "label": "Editor", "role": "editor",
                            "hash": landing.hash_key(state, "fixture-editor-key")}]
    landing.STORE.save(state)

    def browser(agent):
        return TestClient(app, base_url="https://testserver", headers={"User-Agent": agent})
    return browser


def test_studio_switch_is_confirmed_and_old_session_cannot_act(accounts):
    first = accounts("Mozilla/5.0 Windows Chrome/143.0")
    second = accounts("Mozilla/5.0 Macintosh Firefox/144.0")
    credentials = {"username": "reviewer", "password": "fixture-pass", "remember": True}
    result = first.post("/api/login", json=credentials, headers={
        "X-Forwarded-For": "8.8.4.4", "X-Vercel-IP-City": "Ho%20Chi%20Minh%20City", "X-Vercel-IP-Country": "VN",
    })
    assert result.status_code == 200
    assert "Secure" in result.headers["set-cookie"] and "HttpOnly" in result.headers["set-cookie"]
    token = first.cookies[landing.USER_COOKIE]
    assert first.post("/api/login", json=credentials).status_code == 200
    assert first.cookies[landing.USER_COOKIE] == token
    assert second.post("/api/login", json=credentials | {"password": "wrong"}).status_code == 401

    conflict = second.post("/api/login", json=credentials)
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "SESSION_CONFLICT"
    assert set(conflict.json()["active_session"]) == {"device", "location", "ip", "created"}
    assert "Chrome" in conflict.json()["active_session"]["device"]
    assert conflict.json()["active_session"]["ip"] == "8.8.4.4"
    assert conflict.json()["active_session"]["location"] == "Ho Chi Minh City, VN"
    assert first.get("/api/me").json()["authenticated"]
    assert not second.get("/api/me").json()["authenticated"]
    assert second.post("/api/login", json=credentials | {"switch_session": "invalid"}).status_code == 409
    assert second.post("/api/login", json=credentials | {"switch_session": conflict.json()["switch_session"]}).status_code == 200
    rejected = first.get("/api/me").json()
    assert not rejected["authenticated"]
    assert rejected["switch_notice"]["switched"]
    assert "Firefox" in rejected["switch_notice"]["device"]
    assert first.get("/m31/ace/ds").status_code == 401
    assert first.post("/api/logout").status_code == 200
    assert second.get("/api/me").json()["authenticated"]


def test_shared_account_notices_and_member_log_remain_session_scoped(accounts):
    owner, first, second, stranger = [accounts(agent) for agent in (
        "Chrome/143.0", "Chrome/144.0", "Firefox/145.0", "Firefox/146.0")]
    assert owner.post("/api/admin/login", json={"key": "env-fixture-key"}).is_success
    assert owner.post("/api/admin/multi-device-login", json={"enabled": True}).is_success
    credentials = {"username": "reviewer", "password": "fixture-pass"}
    assert first.post("/api/login", json=credentials).is_success
    a = first.get("/api/me").json()["session_id"]
    assert second.post("/api/login", json=credentials, headers={
        "X-Forwarded-For": "8.8.4.4", "X-Vercel-IP-City": "Da%20Nang", "X-Vercel-IP-Country": "VN",
    }).is_success
    b = second.get("/api/me").json()["session_id"]
    assert a != b
    notice, = first.get("/api/me").json()["login_notices"]
    assert (notice["id"], notice["ip"], notice["location"]) == (b, "8.8.4.4", "Da Nang, VN")
    assert second.get("/api/me").json()["login_notices"] == []
    assert stranger.get("/api/me").json()["switch_notice"] is None
    with ThreadPoolExecutor(max_workers=2) as pool:
        writes = [pool.submit(browser.post, "/api/studio/event", json={
            "session_id": session_id, "action": "Mở dataset", "detail": detail, "duration_ms": 45})
            for browser, session_id, detail in ((first, a, "Phiên A"), (second, b, "Phiên B"))]
        assert all(future.result().is_success for future in writes)
    assert not first.post("/api/studio/event", json={"session_id": b, "detail": "Phiên cũ"}).json()["tracked"]
    assert second.post("/api/logout").is_success
    profile = owner.get("/api/admin/user-profile", params={"id": "studio-id"}).json()
    recorded = {row["session_id"]: row for row in profile["sessions"]}
    assert recorded[a]["active"] and not recorded[b]["active"]
    assert recorded[b]["location"] == "Da Nang, VN"
    assert recorded[b]["duration_seconds"] is not None
    assert recorded[a]["features"] == [["Mở dataset", 1]]
    rows = owner.get("/api/admin/logs/studio", params={"session": b}).json()["rows"]
    assert [row["detail"] for row in rows] == ["Phiên B"]


def test_slow_member_presence_does_not_block_an_admin_save(accounts, monkeypatch):
    owner = accounts("Chrome/143.0")
    assert owner.post("/api/admin/login", json={"key": "env-fixture-key"}).is_success
    visitor = accounts("Firefox/145.0")
    started, resume = Event(), Event()

    def slow_presence(*args, **kwargs):
        started.set()
        assert resume.wait(timeout=10)
        return []

    monkeypatch.setattr(landing, "get_all_presence", slow_presence)
    with ThreadPoolExecutor(max_workers=2) as pool:
        presence = pool.submit(visitor.get, "/api/presence?scope=admin")
        try:
            assert started.wait(timeout=5)
            update = pool.submit(owner.post, "/api/admin/user-update",
                                 json={"id": "studio-id", "name": "Updated name"})
            assert update.result(timeout=5).json()["user"]["name"] == "Updated name"
        finally:
            resume.set()
        assert presence.result().is_success


def test_qr_access_and_studio_events_link_only_after_confirmed_browser_visit(accounts):
    admin, guest, stranger = [accounts("Mozilla/5.0 Windows Chrome/143.0") for _ in range(3)]
    assert admin.post("/api/admin/login", json={"key": "env-fixture-key"}).is_success
    login = {"username": "reviewer", "password": "fixture-pass", "link_guest_visit": True}
    doc = {"X-Forwarded-For": "8.8.4.4, 10.0.0.12", "X-Vercel-IP-Country": "VN", "X-Vercel-IP-City": "Ha%20Noi"}
    code = landing.STORE.load()["code"]
    assert guest.get(f"/s/{code}", headers=doc).is_success
    assert guest.get("/api/visit/context").json()["link_available"]
    assert guest.post("/api/visit-meta", json={"tabs": "architecture", "dwell": 12}, headers=doc).is_success
    qr = admin.get("/api/admin/logs/qr").json()["rows"][0]
    visit_id = qr["visit_id"]
    assert qr["ip"] == "8.8.4.4" and qr["loc"] == "Ha Noi, VN"
    assert "architecture" in qr["ux"]
    assert not qr["account_user"]
    assert stranger.get("/api/admin/logs/access", params={"visit": visit_id}).status_code == 401
    stranger.cookies.set(landing.COOKIE_NAME, guest.cookies[landing.COOKIE_NAME], domain="testserver.local", path="/")
    assert not stranger.get("/api/visit/context").json()["link_available"]
    assert not stranger.post("/api/login", json=login).json()["guest_visit_linked"]
    assert stranger.post("/api/logout").is_success
    assert guest.post("/api/login", json=login | {"password": "wrong"}).status_code == 401
    assert guest.post("/api/login", json=login).json()["guest_visit_linked"]
    assert guest.post("/api/studio-visit").is_success
    assert guest.post("/api/studio/event", json={"action": "Chọn ảnh", "detail": "example.jpg"}).is_success
    assert guest.post("/api/studio/feedback", json={"kind": "error", "id": "a" * 32, "comment": "Báo lỗi mẫu", "context": {}}).is_success
    related = admin.get("/api/admin/logs/access", params={"visit": visit_id}).json()["rows"]
    assert {row["source"] for row in related} == {"qr", "web", "studio"}
    assert all(row["account_user"] == "reviewer" for row in related)
    assert any(row.get("account_linked") for row in related)
    scoped = admin.get("/api/admin/logs/studio", params={"visit": visit_id}).json()["rows"]
    assert scoped[0]["detail"] == "example.jpg"
    scoped = admin.get("/api/admin/logs/feedback", params={"visit": visit_id, "kind": "error"}).json()["rows"]
    assert scoped[0]["comment"] == "Báo lỗi mẫu"


def test_guest_visit_declined_or_reserved_cannot_be_reassigned(accounts):
    guest, other, owner = [accounts("Chrome/143.0") for _ in range(3)]
    assert guest.get("/home").is_success
    raw_guest = guest.cookies[visits.COOKIE]
    assert guest.post("/api/register", json={"name": "Test Guest", "username": "newperson", "password": "fixture-new",
                                            "accepted_terms": True, "link_guest_visit": True}).is_success
    unresolved = landing.STORE.load()["users"][-1]
    assert unresolved["pending_guest_visit"]
    other.cookies.set(visits.COOKIE, raw_guest, domain="testserver.local", path="/")
    assert not other.post("/api/login", json={"username": "reviewer", "password": "fixture-pass", "link_guest_visit": True}).json()["guest_visit_linked"]
    assert owner.post("/api/admin/login", json={"key": "env-fixture-key"}).is_success
    assert owner.post("/api/admin/user-approve", json={"id": unresolved["id"]}).is_success
    fresh = accounts("Firefox/145.0")
    assert fresh.post("/api/login", json={"username": "newperson", "password": "fixture-new"}).json()["guest_visit_linked"]
    rows = owner.get("/api/admin/logs/landing", params={"visit": unresolved["pending_guest_visit"]}).json()["rows"]
    assert rows[0]["account_user"] == "newperson"

    another_guest = accounts("Firefox/146.0")
    assert another_guest.get("/home").is_success
    assert not another_guest.post("/api/login", json={"username": "reviewer", "password": "fixture-pass"}).json().get("guest_visit_linked")
    tampered = accounts("Chrome/144.0")
    tampered.cookies.set(visits.COOKIE, raw_guest[:-1] + ("a" if raw_guest[-1] != "a" else "b"), domain="testserver.local", path="/")
    assert not tampered.get("/api/visit/context").json()["link_available"]


@pytest.mark.parametrize(("login_path", "body"), [
    ("/api/admin/login", {"key": "env-fixture-key"}),
    ("/api/login", {"username": "owner", "password": "fixture-admin-key"}),
])
def test_admin_login_across_entry_points_uses_one_revocable_cookie(accounts, login_path, body):
    first, second, third = [accounts(f"Firefox/{index}.0") for index in range(3)]
    assert first.post(login_path, json=body).status_code == 200
    assert first.get("/api/admin/state?view=compact").status_code == 200
    assert third.get("/api/admin/state", headers={"X-Admin-Key": "env-fixture-key"}).status_code == 401
    direct_key = {"key": body.get("key") or body["password"]}
    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(browser.post, "/api/admin/login", json=direct_key) for browser in (second, third)]
        challenges = [request.result() for request in requests]
    assert [response.status_code for response in challenges] == [409, 409]
    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(browser.post, "/api/admin/login", json=direct_key | {"switch_session": conflict.json()["switch_session"]})
                    for browser, conflict in zip((second, third), challenges)]
        results = [request.result() for request in requests]
    assert sorted(response.status_code for response in results) == [200, 409]
    assert first.get("/api/admin/state").status_code == 401
    winner = (second, third)[next(index for index, response in enumerate(results) if response.status_code == 200)]
    assert winner.get("/api/admin/state?view=compact").status_code == 200
    assert winner.post("/api/logout").status_code == 200
    assert winner.get("/api/admin/state").status_code == 401


def test_legacy_user_tokens_choose_latest_and_logout_does_not_restore_older_token(accounts):
    import time

    now = time.time()
    state = landing.STORE.load()
    state["user_sessions"] = {"older": {"uid": "studio-id", "created": now - 100},
                              "newer": {"uid": "studio-id", "created": now - 50}}
    landing.STORE.save(state)
    first, second = accounts("Chrome/143.0"), accounts("Firefox/143.0")
    first.cookies.set(landing.USER_COOKIE, "older", domain="testserver.local", path="/")
    second.cookies.set(landing.USER_COOKIE, "newer", domain="testserver.local", path="/")
    assert not first.get("/api/me").json()["authenticated"]
    assert second.get("/api/me").json()["authenticated"]
    assert second.post("/api/logout").status_code == 200
    assert not first.get("/api/me").json()["authenticated"]


def test_owner_can_control_linked_user_and_key_device_limits_per_account(accounts):
    owner, first, second, editor = [accounts(f"Chrome/{140 + index}.0") for index in range(4)]
    route = "/api/admin/account-multi-device"
    user_login = {"username": "reviewer", "password": "fixture-pass"}
    assert owner.post("/api/admin/login", json={"key": "env-fixture-key"}).status_code == 200
    assert editor.post("/api/admin/login", json={"key": "fixture-editor-key"}).status_code == 200
    assert editor.post(route, json={"id": "fixture-editor", "mode": "allow"}).status_code == 403
    assert owner.post(route, json={"id": "u_studio-id", "mode": "allow"}).status_code == 404
    assert owner.post("/api/admin/key-add", json={"user_ids": ["studio-id"], "role": "editor"}).is_success
    assert owner.post(route, json={"id": "u_studio-id", "mode": "allow"}).json()["multi_device_login"]
    assert first.post("/api/login", json=user_login).is_success
    assert second.post("/api/login", json=user_login).is_success
    assert first.get("/api/me").json()["user"]["multi_device_managed"]
    assert first.post("/api/me/settings", json={"multi_device_login": False}).status_code == 403
    assert not owner.post(route, json={"id": "u_studio-id", "mode": "single"}).json()["multi_device_login"]
    assert not first.get("/api/me").json()["authenticated"]
    assert second.get("/api/me").json()["authenticated"]
    assert owner.post(route, json={"id": "u_studio-id", "mode": "default"}).json()["multi_device_admin"] is None
    assert owner.post(route, json={"id": "fixture-editor", "mode": "allow"}).is_success
    assert first.post("/api/admin/login", json={"key": "fixture-editor-key"}).is_success
    assert editor.get("/api/admin/state?view=compact").is_success
    assert not owner.post(route, json={"id": "fixture-editor", "mode": "single"}).json()["multi_device_login"]
    assert editor.get("/api/admin/state?view=compact").status_code == 401


def test_owner_can_allow_many_devices_and_turn_off_without_losing_own_session(accounts):
    owner, other_admin, editor, first, second = [accounts(f"Chrome/{140 + index}.0") for index in range(5)]
    route = "/api/admin/multi-device-login"
    env_key = {"key": "env-fixture-key"}
    credentials = {"username": "reviewer", "password": "fixture-pass"}
    assert first.post(route, json={"enabled": True}).status_code == 401
    assert first.post("/api/login", json=credentials).status_code == 200
    assert first.post(route, json={"enabled": True}).status_code == 401
    assert editor.post("/api/admin/login", json={"key": "fixture-editor-key"}).status_code == 200
    assert editor.post(route, json={"enabled": True}).status_code == 403
    assert owner.post("/api/admin/login", json=env_key).status_code == 200
    assert owner.get("/api/admin/state?view=compact").json()["multi_device_login"] is False
    assert owner.post(route, json={"enabled": "true"}).status_code == 400
    assert owner.post(route, json={"enabled": True}).json()["multi_device_login"] is True
    assert other_admin.post("/api/admin/login", json=env_key).status_code == 200
    assert second.post("/api/login", json=credentials).status_code == 200
    assert first.get("/api/me").json()["authenticated"]
    assert second.get("/api/me").json()["authenticated"]
    first_token = first.cookies[landing.USER_COOKIE]
    assert first.post("/api/login", json=credentials).status_code == 200
    assert first.cookies[landing.USER_COOKIE] == first_token
    assert second.post("/api/logout").status_code == 200
    assert first.get("/api/me").json()["authenticated"]
    assert not second.get("/api/me").json()["authenticated"]
    assert second.post("/api/login", json=credentials).status_code == 200
    assert owner.post(route, json={"enabled": False}).json()["multi_device_login"] is False
    assert owner.get("/api/admin/state?view=compact").status_code == 200
    assert other_admin.get("/api/admin/state?view=compact").status_code == 401
    assert not first.get("/api/me").json()["authenticated"]
    assert second.get("/api/me").json()["authenticated"]
    assert first.post("/api/login", json=credentials).json()["code"] == "SESSION_CONFLICT"
    assert owner.post(route, json={"enabled": True}).status_code == 200
    assert not first.get("/api/me").json()["authenticated"]
    assert other_admin.get("/api/admin/state").status_code == 401


def test_admin_created_accounts_can_override_default_after_setup(accounts):
    first, second, owner = [accounts("Chrome/143.0") for _ in range(3)]
    state = landing.STORE.load()
    state["users"][0]["created_by_admin"] = True
    landing.STORE.save(state)
    credentials = {"username": "reviewer", "password": "fixture-pass"}
    assert first.post("/api/login", json=credentials).status_code == 200
    assert first.post("/api/me/settings", json={"multi_device_login": True}).status_code == 403
    assert first.post("/api/me/settings", json={"quote": "A usable quote", "avatar": "/avatars/sample.gif"}).status_code == 200
    assert first.post("/api/me/onboarding-done").status_code == 200
    assert first.get("/api/me").json()["user"]["can_set_multi_device"]
    assert first.post("/api/me/settings", json={"multi_device_login": True}).status_code == 200
    assert second.post("/api/login", json=credentials).status_code == 200
    assert owner.post("/api/admin/login", json={"key": "env-fixture-key"}).status_code == 200
    for enable in (True, False):
        assert owner.post("/api/admin/multi-device-login", json={"enabled": enable}).status_code == 200
        assert first.get("/api/me").json()["authenticated"]
        assert second.get("/api/me").json()["authenticated"]
    assert first.post("/api/me/settings", json={"multi_device_login": False}).status_code == 200
    assert first.get("/api/me").json()["authenticated"]
    assert not second.get("/api/me").json()["authenticated"]
