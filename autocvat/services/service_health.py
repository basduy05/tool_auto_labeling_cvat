"""Provider quotas and local availability signals for the Admin dashboard."""
import base64
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
from threading import Lock
import time
from urllib.parse import quote
from urllib.request import Request, urlopen


STARTED = time.time()
POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="health")
LOCK = Lock()
CACHE_SECONDS = 120
CACHE = {}


class StoreMeter:
    def __init__(self):
        self.lock = Lock()
        self.counts = Counter()
        self.recent = deque(maxlen=100)
        self.last_write = None

    def record(self, reads, writes, commands, started, success, *, rows_read=0, rows_written=0):
        with self.lock:
            self.counts.update(reads=reads, writes=writes, commands=commands,
                               rows_read=rows_read, rows_written=rows_written, errors=int(not success))
            self.recent.append((success, round((time.perf_counter() - started) * 1000)))
            if writes:
                self.last_write = {"time": time.time(), "status": "ok" if success else "error"}

    def snapshot(self):
        with self.lock:
            recent = list(self.recent)
            result = dict(self.counts)
            result["last_write"] = self.last_write
        durations = sorted(ms for _, ms in recent)
        result.update(samples=len(recent), successful=sum(ok for ok, _ in recent),
                      p95_ms=durations[math.ceil(len(durations) * 0.95) - 1] if durations else None)
        return result


def _json(url, authorization=None):
    headers = {"Accept": "application/json"}
    if authorization:
        headers["Authorization"] = authorization
    with urlopen(Request(url, headers=headers), timeout=4) as response:
        return json.load(response)


def _metric(label, used, limit=None, unit="count"):
    used = used if isinstance(used, (int, float)) and used >= 0 else None
    limit = limit if isinstance(limit, (int, float)) and limit > 0 else None
    return {"label": label, "used": used, "limit": limit, "unit": unit,
            "remaining": max(0, limit - used) if limit is not None and used is not None else None}


def upstash_usage(store):
    db_id = os.getenv("UPSTASH_DATABASE_ID")
    email = os.getenv("UPSTASH_API_EMAIL")
    key = os.getenv("UPSTASH_API_KEY")
    if db_id and email and key:
        encoded = base64.b64encode(f"{email}:{key}".encode()).decode("ascii")
        auth = f"Basic {encoded}"
        base = "https://api.upstash.com/v2/redis"
        db_id = quote(db_id, safe="")
        info = _json(f"{base}/database/{db_id}", auth)
        stats = _json(f"{base}/stats/{db_id}?period=1h", auth)
        return {"provider": "Upstash Redis", "scope": "Tháng hiện tại · Upstash Developer API",
                "plan": info.get("type"), "metrics": [
                    _metric("Lệnh trong tháng", stats.get("total_monthly_requests"), info.get("db_request_limit")),
                    _metric("Lượt đọc", stats.get("total_monthly_read_requests")),
                    _metric("Lượt ghi", stats.get("total_monthly_write_requests")),
                    _metric("Lượt chạy script", stats.get("total_monthly_script_requests")),
                    _metric("Dung lượng đã dùng", stats.get("current_storage"), info.get("db_disk_threshold"), "bytes"),
                    _metric("Băng thông tháng", stats.get("total_monthly_bandwidth"), unit="bytes"),
                ]}
    try:
        raw = store._cmd("INFO")
    except Exception:
        raw = ""
    fields = dict(line.split(":", 1) for line in str(raw).splitlines() if ":" in line and not line.startswith("#"))

    def number(field):
        value = fields.get(field, "")
        return int(value) if value.isdigit() else None

    return {"provider": "Upstash Redis", "scope": "Redis INFO · gói miễn phí tham chiếu",
            "note": "Cần cấu hình Upstash Developer API để đọc số sử dụng theo tháng của kho.", "metrics": [
                _metric("Lệnh tính hạn mức trong tháng", number("total_monthly_requests"), 500_000),
                _metric("Lượt đọc trong tháng", number("total_monthly_read_requests")),
                _metric("Lượt ghi trong tháng", number("total_monthly_write_requests")),
                _metric("Dung lượng dữ liệu trên Upstash", number("current_storage"), 250_000_000, "bytes"),
                _metric("Lệnh tích luỹ Redis INFO", number("total_commands_processed")),
            ]}


def turso_usage(store):
    token = os.getenv("TURSO_PLATFORM_API_TOKEN")
    org = os.getenv("TURSO_ORGANIZATION")
    if org and token:
        result = _json(f"https://api.turso.tech/v1/organizations/{quote(org, safe='')}/usage", "Bearer " + token)
        usage = result["organization"]["usage"]
        return {"provider": "Turso", "scope": "Kỳ tính phí hiện tại · toàn tổ chức", "plan": "Free (tham chiếu)", "metrics": [
            _metric("Hàng đọc", usage.get("rows_read"), 500_000_000),
            _metric("Hàng ghi", usage.get("rows_written"), 10_000_000),
            _metric("Dung lượng toàn tổ chức", usage.get("storage_bytes"), 5_000_000_000, "bytes"),
            _metric("Dữ liệu đồng bộ", usage.get("bytes_synced"), 3_000_000_000, "bytes"),
        ]}
    try:
        pages, size = store._run([("PRAGMA page_count", ()), ("PRAGMA page_size", ())])
        local_size = int(pages[0][0]) * int(size[0][0])
    except Exception:
        local_size = None
    return {"provider": "Turso", "scope": "Cơ sở dữ liệu ứng dụng · gói miễn phí tham chiếu",
            "note": "Cần cấu hình Turso Platform API để đọc hạn mức sử dụng của toàn tổ chức.", "metrics": [
                _metric("Hàng đọc trong tháng", None, 500_000_000),
                _metric("Hàng ghi trong tháng", None, 10_000_000),
                _metric("Dung lượng toàn tổ chức", None, 5_000_000_000, "bytes"),
                _metric("Dung lượng trang SQLite của kho này", local_size, unit="bytes"),
            ]}


def huggingface_usage():
    space = os.getenv("SPACE_ID") or os.getenv("HF_SPACE_ID")
    token = os.getenv("HF_USAGE_TOKEN")
    data = {"configured": bool(space)}
    if not space:
        return data
    try:
        entry = _json(f"https://huggingface.co/api/spaces/{quote(space, safe='/')}?expand=runtime", "Bearer " + token if token else None)
        runtime = entry["runtime"]
        data.update(stage=runtime.get("stage"), hardware=runtime.get("hardware", {}).get("current"),
                    sleep_seconds=runtime.get("gcTimeout"))
        if token and str(data["hardware"]).startswith("zero-"):
            from huggingface_hub import HfApi

            quota = HfApi(token=token).get_zero_gpu_quota()
            data["gpu_quota"] = {"limit": quota.base, "remaining": quota.remaining,
                                 "resets_at": quota.resets_at.isoformat() if quota.resets_at else None}
    except Exception:
        data["metrics_error"] = True
    return data


def probe(store):
    started = time.perf_counter()
    health = {"provider": store.name, "status": "ok", "checked_at": time.time()}
    try:
        store.ping()
    except Exception:
        health["status"] = "error"
    health["ms"] = round((time.perf_counter() - started) * 1000)
    if hasattr(store, "meter"):
        health["observed"] = store.meter.snapshot()
    return health


def _cached_usage(key, fetch, label):
    with LOCK:
        if key in CACHE and time.monotonic() - CACHE[key][0] < CACHE_SECONDS:
            return CACHE[key][1]
    try:
        data = fetch()
    except Exception:
        data = {"provider": label, "note": "Không đọc được số liệu của nhà cung cấp. Kiểm tra cấu hình API số liệu.", "metrics": []}
    with LOCK:
        CACHE[key] = time.monotonic(), data
    return data


def collect(primary, backup):
    databases = [primary] + ([backup] if backup is not None else [])
    pending = []
    for store in databases:
        if store.name in ("redis", "turso"):
            fetch = upstash_usage if store.name == "redis" else turso_usage
            pending.append(POOL.submit(_cached_usage, store, lambda store=store, fetch=fetch: fetch(store),
                                       "Upstash Redis" if store.name == "redis" else "Turso"))
    hf = POOL.submit(_cached_usage, "huggingface", huggingface_usage, "Hugging Face")
    return [item.result() for item in pending], hf.result()
