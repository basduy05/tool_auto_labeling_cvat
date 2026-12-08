"""Local-client guard retained for reports containing local batch data."""
from urllib.parse import urlparse

from fastapi import HTTPException, Request


def require_local_client(request: Request) -> None:
    local_hosts = {"localhost", "127.0.0.1", "::1", "[::1]"}
    if request.client is None or request.client.host not in local_hosts or request.url.hostname not in local_hosts:
        raise HTTPException(403, detail="Báo cáo dữ liệu cục bộ chỉ dành cho client trên máy này.")
    origin = request.headers.get("origin")
    trusted = False
    if origin:
        parsed = urlparse(origin)
        trusted = origin == str(request.base_url).rstrip("/") or origin.startswith("chrome-extension://") or (
            parsed.scheme in ("http", "https") and (parsed.hostname or "").lower() in local_hosts)
        if not trusted:
            raise HTTPException(403, detail="Origin không được phép đọc báo cáo cục bộ.")
    if request.headers.get("sec-fetch-site") == "cross-site" and not trusted:
        raise HTTPException(403, detail="Không cho phép đọc báo cáo cục bộ từ trang khác.")
