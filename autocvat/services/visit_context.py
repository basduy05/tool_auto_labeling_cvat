"""Server-issued visit references for related QR, Landing and Studio activity."""
import hashlib
import hmac
from http.cookies import SimpleCookie
import re
import secrets
from urllib.parse import urlsplit


COOKIE = "acv_guest_visit"
CLAIMS_KEY = "autocvat_qr:visit_claims"
GUEST_SECONDS = 30 * 60
VISIT_ID = re.compile(r"[a-f0-9]{32}")


def new_id():
    return secrets.token_hex(16)


def issue(salt, now):
    visit_id = new_id()
    payload = f"{visit_id}.{int(now)}"
    return visit_id, payload + "." + _sign(salt, payload)


def _sign(salt, payload):
    return hmac.new(salt.encode(), ("guest-visit:" + payload).encode(), hashlib.sha256).hexdigest()


def guest_id(salt, cookies, now):
    cookie = SimpleCookie(cookies).get(COOKIE)
    if not cookie or len(cookie.value) > 112:
        return ""
    parts = cookie.value.split(".")
    if len(parts) != 3:
        return ""
    visit_id, started, signature = parts
    if not VISIT_ID.fullmatch(visit_id) or not re.fullmatch(r"[0-9]{1,12}", started):
        return ""
    if not 0 <= now - int(started) < GUEST_SECONDS:
        return ""
    return visit_id if re.fullmatch(r"[a-f0-9]{64}", signature) and hmac.compare_digest(
        _sign(salt, f"{visit_id}.{started}"), signature) else ""


def legacy_session_id(salt, token):
    return hmac.new(salt.encode(), ("studio-visit:" + token).encode(), hashlib.sha256).hexdigest()[:32]


def referrer_host(value):
    try:
        url = urlsplit(value[:2048])
        return (url.hostname or "")[:160] if url.scheme in ("http", "https") else ""
    except ValueError:
        return ""
