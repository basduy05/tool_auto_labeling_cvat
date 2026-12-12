"""Owner-managed snapshots of the app database and Studio data."""
import base64
from collections import Counter
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tempfile
import threading
import time
import uuid
from zipfile import ZIP_DEFLATED, ZipFile

from autocvat.services.studio_storage import configured_root, data_root

FORMAT = "autocvat.system.v1"
MAX_ZIP_BYTES = 64 * 1024 * 1024
MAX_EXPANDED_BYTES = 256 * 1024 * 1024
BACKUP_SECONDS = 2 * 60 * 60
BACKUP_POINTER = "autocvat:backup:current"
DATA_FOLDERS = ("ace_datasets", "ace_xml_sessions", "ace_ops_sessions", "ace_demo_work", "ace_dataset_trash")
VALID_KEY = re.compile(r"autocvat_qr:[a-zA-Z0-9_:-]{1,160}")
backing_up = threading.Lock()


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def database_snapshot(store, *, strip_sessions=True):
    from autocvat.services import landing_core as LC

    state = store.load()
    if strip_sessions:
        state = state | {"user_sessions": {}, "admin_sessions": {}}
        state.pop("session_switch_notices", None)
    skipped = {LC.REDIS_KEY, LC.ONLINE_KEY, LC.USER_ONLINE_KEY, LC.ADMIN_ONLINE_KEY}
    kv = {key: store.get(key) for key in sorted(store.keys()) if key not in skipped and VALID_KEY.fullmatch(key)}
    if strip_sessions and "autocvat_qr:archive_jobs_history" in kv:
        history = kv["autocvat_qr:archive_jobs_history"] or []
        kv["autocvat_qr:archive_jobs_history"] = [
            {key: value for key, value in job.items() if key not in ("chunks", "sha256")}
            for job in history if job["status"] in ("downloaded", "succeeded", "failed", "unknown")
        ]
    logs = {key: store.read_log(key) for key in sorted(store.log_keys()) if VALID_KEY.fullmatch(key)}
    return {"state": state, "kv": kv, "logs": logs}


def export_archive(root):
    from autocvat.services import landing_core as LC

    with LC._lock:
        database = _json(database_snapshot(LC.STORE)).encode()
    metadata = _json({"format": FORMAT, "created_at": datetime.now(timezone.utc).isoformat()})
    total = len(database)
    if total > MAX_EXPANDED_BYTES:
        raise ValueError("Dữ liệu vượt giới hạn kích thước của một bản sao lưu.")
    storage = data_root(root)
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED, compresslevel=4) as archive:
        archive.writestr("manifest.json", metadata)
        archive.writestr("database.json", database)
        for directory in DATA_FOLDERS:
            folder = storage / directory
            for entry in sorted(folder.rglob("*")):
                if (not entry.is_file() or entry.is_symlink() or entry.suffix == ".tmp"
                        or any(part.startswith(".input-update-") for part in entry.relative_to(folder).parts)):
                    continue
                if not entry.resolve().is_relative_to(folder.resolve()):
                    continue
                total += entry.stat().st_size
                if total > MAX_EXPANDED_BYTES:
                    raise ValueError("Dữ liệu vượt giới hạn kích thước của một bản sao lưu.")
                archive.write(entry, (Path("runs") / entry.relative_to(storage)).as_posix())
                if buffer.tell() > MAX_ZIP_BYTES:
                    raise ValueError("Bản ZIP vượt giới hạn 64 MB.")
    if buffer.tell() > MAX_ZIP_BYTES:
        raise ValueError("Bản ZIP vượt giới hạn 64 MB.")
    return buffer.getvalue()


def _state_additions(current, incoming):
    current_accounts = list(current["users"]) + list(current["admin_keys"])
    new_accounts = list(incoming.get("users") or []) + list(incoming.get("admin_keys") or [])
    if new_accounts and current_accounts and incoming.get("admin_salt") != current.get("admin_salt"):
        raise ValueError("Bản sao dùng kho tài khoản khác. Có thể nạp tài khoản vào một kho tài khoản trống.")
    if new_accounts and not current_accounts:
        if not isinstance(incoming.get("admin_salt"), str):
            raise ValueError("Bản sao thiếu thông tin xác thực tài khoản.")
        current["admin_salt"] = incoming["admin_salt"]
    ids = {account["id"] for account in current_accounts}
    usernames = {account.get("username") for account in current_accounts if account.get("username")}
    for field in ("users", "admin_keys", "custom_roles"):
        for row in incoming.get(field) or []:
            if row["id"] in ids or (row.get("username") and row["username"] in usernames):
                continue
            if any(item["id"] == row["id"] for item in current[field]):
                continue
            current[field].append(row)
            ids.add(row["id"])
            if row.get("username"):
                usernames.add(row["username"])


def _append_missing_log_rows(store, key, existing_rows, incoming_rows):
    existing = Counter(_json(row) for row in existing_rows)
    added = 0
    for row in incoming_rows:
        digest = _json(row)
        if existing[digest]:
            existing[digest] -= 1
        else:
            store.append_log(key, row)
            added += 1
    return added


def _checked_database(archive):
    meta = json.loads(archive.read("manifest.json"))
    if not isinstance(meta, dict) or meta.get("format") != FORMAT:
        raise ValueError("Tệp ZIP không phải bản sao AutoCVAT được hỗ trợ.")
    snapshot = json.loads(archive.read("database.json"))
    if not isinstance(snapshot, dict):
        raise ValueError("Bản sao thiếu dữ liệu hệ thống.")
    for group in ("state", "kv", "logs"):
        if not isinstance(snapshot.get(group), dict):
            raise ValueError("Bản sao thiếu dữ liệu hệ thống.")
    for field in ("users", "admin_keys", "custom_roles"):
        rows = snapshot["state"].get(field, [])
        if not isinstance(rows, list) or any(not isinstance(row, dict) or not isinstance(row.get("id"), str) for row in rows):
            raise ValueError("Thông tin tài khoản trong bản sao không hợp lệ.")
    for field in ("log", "landing_log"):
        rows = snapshot["state"].get(field, [])
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ValueError("Nhật ký QR trong bản sao không hợp lệ.")
    for key, rows in snapshot["logs"].items():
        if not VALID_KEY.fullmatch(key) or not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ValueError("Nhật ký trong bản sao không hợp lệ.")
    if not all(VALID_KEY.fullmatch(key) for key in snapshot["kv"]):
        raise ValueError("Khoá dữ liệu trong bản sao không hợp lệ.")
    return snapshot


def import_archive(root, content, *, detailed=False):
    from autocvat.services import landing_core as LC

    if len(content) > MAX_ZIP_BYTES:
        raise ValueError("Bản ZIP vượt giới hạn 64 MB.")
    storage = data_root(root)
    storage.mkdir(parents=True, exist_ok=True)
    with ZipFile(io.BytesIO(content)) as archive, tempfile.TemporaryDirectory(dir=storage) as staging:
        files = archive.infolist()
        if len(files) > 20000 or sum(entry.file_size for entry in files) > MAX_EXPANDED_BYTES:
            raise ValueError("Bản sao vượt giới hạn dữ liệu sau giải nén.")
        seen = set()
        groups = set()
        for entry in files:
            name = entry.filename
            parts = PurePosixPath(name).parts
            if (name in seen or "\\" in name or name.startswith("/") or ":" in name or
                    any(part in (".", "..") for part in name.split("/")) or stat.S_ISLNK(entry.external_attr >> 16)):
                raise ValueError("Bản sao chứa đường dẫn không hợp lệ.")
            seen.add(name)
            if name in ("manifest.json", "database.json"):
                continue
            if len(parts) < 4 or parts[0] != "runs" or parts[1] not in DATA_FOLDERS or entry.is_dir():
                raise ValueError("Bản sao chứa tệp ngoài vùng dữ liệu Studio.")
            path = Path(staging, *parts)
            path.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(entry) as reader, path.open("xb") as writer:
                shutil.copyfileobj(reader, writer)
            groups.add(parts[:3])
        snapshot = _checked_database(archive)
        for group in groups:
            if group[1] not in ("ace_datasets", "ace_dataset_trash"):
                continue
            folder = Path(staging, *group)
            manifest = json.loads((folder / "dataset.json").read_text(encoding="utf-8"))
            if (manifest["dataset_id"] != group[2] or not re.fullmatch(r"ds_[A-Za-z0-9_-]+", group[2]) or
                    not all(isinstance(manifest.get(key), str) for key in ("profile", "name", "created_at"))):
                raise ValueError("Thông tin dataset trong bản sao không hợp lệ.")
            annotation_name = manifest.get("annotations_file", "annotations_original.json")
            raw_directory = manifest.get("input_annotation_dir", "input_annotations")
            if (not isinstance(annotation_name, str)
                    or not re.fullmatch(r"annotations_(?:original|[0-9a-f]{32})\.json", annotation_name)
                    or not isinstance(raw_directory, str)
                    or not re.fullmatch(r"input_annotations(?:_[0-9a-f]{32})?", raw_directory)):
                raise ValueError("Đường dẫn nhãn trong bản sao không hợp lệ.")
            item_versions = manifest.get("item_versions", {})
            if not isinstance(item_versions, dict) or any(
                not isinstance(version, str) or not re.fullmatch(r"[0-9a-f]{32}", version)
                for version in item_versions.values()
            ):
                raise ValueError("Phiên bản ảnh trong bản sao không hợp lệ.")
            annotation = (folder / annotation_name).read_bytes()
            if hashlib.sha256(annotation).hexdigest() != manifest["annotation"]["original_sha256"]:
                raise ValueError("Annotation trong bản sao không khớp mã kiểm tra.")
            for image in manifest["images"]:
                stored = image["stored"]
                if not isinstance(stored, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", stored):
                    raise ValueError("Dataset trong bản sao thiếu ảnh hoặc chứa đường dẫn ảnh sai.")
                image_path = folder / "images" / stored
                if not image_path.is_file() or hashlib.sha256(image_path.read_bytes()).hexdigest() != image.get("sha256"):
                    raise ValueError("Ảnh trong bản sao không khớp mã kiểm tra.")
        copied = added_logs = added_keys = 0
        for group in groups:
            if not (storage / group[1]).resolve().is_relative_to(storage.resolve()):
                raise ValueError("Thư mục dữ liệu nằm ngoài vùng lưu trữ.")
        with LC._lock:
            store = LC.STORE
            current = store.load()
            before = len(current["users"]) + len(current["admin_keys"])
            before_roles = len(current["custom_roles"])
            _state_additions(current, snapshot["state"])
            store.save(current)
            for key, value in snapshot["kv"].items():
                if key != LC.REDIS_KEY and store.get(key) is None:
                    store.put(key, value)
                    added_keys += 1
            recent_log_fields = {LC.QR_LOG_ARCHIVE: "log", LC.LANDING_LOG_ARCHIVE: "landing_log"}
            for key, field in recent_log_fields.items():
                incoming = snapshot["logs"].get(key, []) + snapshot["state"].get(field, [])
                added_logs += _append_missing_log_rows(store, key, store.read_log(key) + current[field], incoming)
            for key, rows in snapshot["logs"].items():
                if key not in recent_log_fields:
                    added_logs += _append_missing_log_rows(store, key, store.read_log(key), rows)
            for group in sorted(groups):
                destination = storage.joinpath(*group[1:])
                if destination.exists() or destination.is_symlink():
                    continue
                destination.parent.mkdir(parents=True, exist_ok=True)
                Path(staging, *group).rename(destination)
                copied += 1
    LC.updates.publish("state", "team", "cms", "studio", "audit", "feedback", "scoring_queue")
    result = {"accounts": len(current["users"]) + len(current["admin_keys"]) - before,
              "logs": added_logs, "data_groups": copied}
    if detailed:
        result["data_keys"] = added_keys
        result["roles"] = len(current["custom_roles"]) - before_roles
        result["total_changes"] = sum(result.values())
    return result


def backup(root, *, force=False):
    from autocvat.services import landing_core as LC

    if LC.STORE.name != "turso" or getattr(LC.STORE.previous, "name", "") != "redis":
        return {"status": "unconfigured"}
    redis = LC.STORE.previous
    with backing_up:
        previous = redis.get(BACKUP_POINTER) or {}
        if not force and time.time() - previous.get("time", 0) < BACKUP_SECONDS:
            return previous | {"status": "current"}
        data = export_archive(root)
        run = uuid.uuid4().hex
        chunk_size = 512 * 1024
        keys = []
        for start in range(0, len(data), chunk_size):
            key = f"autocvat:backup:{run}:{len(keys)}"
            fragment = base64.b64encode(data[start:start + chunk_size]).decode()
            redis._cmd("SET", key, fragment, "EX", BACKUP_SECONDS * 4)
            keys.append(key)
        metadata = {"time": time.time(), "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "keys": keys}
        commit = """
        for i = 2, #KEYS do
            if redis.call('EXISTS', KEYS[i]) == 0 then return 0 end
        end
        for i = 2, #KEYS do redis.call('PERSIST', KEYS[i]) end
        redis.call('SET', KEYS[1], ARGV[1])
        return 1
        """
        if redis._cmd("EVAL", commit, len(keys) + 1, BACKUP_POINTER, *keys, _json(metadata)) != 1:
            raise RuntimeError("Bản sao Upstash chưa đầy đủ.")
        redis._cset(BACKUP_POINTER, _json(metadata))
        if previous.get("keys"):
            redis._cmd("DEL", *previous["keys"])
        return metadata | {"status": "saved"}


def read_backup():
    from autocvat.services import landing_core as LC

    redis = getattr(LC.STORE, "previous", None)
    if getattr(redis, "name", "") != "redis":
        return None
    with backing_up:
        metadata = redis.get(BACKUP_POINTER) or {}
        if not metadata.get("keys"):
            return None
        data = b"".join(base64.b64decode(redis._cmd("GET", key), validate=True) for key in metadata["keys"])
        if hashlib.sha256(data).hexdigest() != metadata["sha256"]:
            raise ValueError("Bản sao Upstash không khớp mã kiểm tra.")
        return data


@lru_cache(maxsize=4)
def _studio_volume_usage(root, cache_slot):
    total = count = 0
    complete = True
    deadline = time.monotonic() + 2

    def on_error(_):
        nonlocal complete
        complete = False

    for group in DATA_FOLDERS:
        folder = root / group
        if not folder.is_dir():
            continue
        for directory, _, files in os.walk(folder, onerror=on_error):
            if time.monotonic() >= deadline:
                return total, count, False
            for name in files:
                if time.monotonic() >= deadline:
                    return total, count, False
                if name.endswith(".tmp"):
                    continue
                try:
                    info = (Path(directory) / name).lstat()
                except OSError:
                    complete = False
                    continue
                if stat.S_ISREG(info.st_mode):
                    total += info.st_size
                    count += 1
    return total, count, complete


def _storage_health(root, host_disk, now):
    studio = data_root(root)
    mounted = configured_root() is not None
    hosted = bool(os.environ.get("SPACE_ID") or os.environ.get("HF_SPACE_ID"))
    if hosted and mounted:
        # The HF bucket filesystem reports a virtual capacity in statvfs.
        used, files, complete = _studio_volume_usage(studio, int(now // 120))
        return {"mounted": True, "bucket": True, "used_bytes": used, "files": files,
                "complete": complete, "free_bytes": None, "total_bytes": None}
    studio_disk = shutil.disk_usage(studio) if studio.exists() else host_disk
    return {"mounted": mounted, "bucket": False, "free_bytes": studio_disk.free, "total_bytes": studio_disk.total}


def diagnostics(root):
    from autocvat.services import landing_core as LC
    from autocvat.services import service_health

    started = time.perf_counter()
    primary = service_health.probe(LC.STORE)
    redis = getattr(LC.STORE, "previous", None) if LC.STORE.name == "turso" else None
    backup_state = {"status": "unconfigured"}
    if getattr(redis, "name", "") == "redis":
        backup_state = service_health.probe(redis)
        if backup_state["status"] == "ok":
            try:
                last = redis.get(BACKUP_POINTER) or {}
            except Exception:
                last = {}
                backup_state["status"] = "error"
            backup_state |= {"last_at": last.get("time"), "size": last.get("size")}
    volumes = shutil.disk_usage(root)
    usage, hosting = service_health.collect(LC.STORE, redis if getattr(redis, "name", "") == "redis" else None)
    return {"database": primary, "backup": backup_state, "backup_interval_seconds": BACKUP_SECONDS,
            "server": {"cpu_count": os.cpu_count(), "free_bytes": volumes.free, "used_bytes": volumes.used,
                       "total_bytes": volumes.total, "uptime_seconds": max(0, round(time.time() - service_health.STARTED))},
            "diagnostic_ms": round((time.perf_counter() - started) * 1000),
            "http": service_health.http_snapshot(), "process": service_health.process_snapshot(),
            "usage": usage, "hosting": hosting, "studio_storage": _storage_health(root, volumes, time.monotonic()),
            "turso_configured": bool(os.environ.get("TURSO_DATABASE_URL") and os.environ.get("TURSO_AUTH_TOKEN")),
            "turso_usage_configured": bool(os.environ.get("TURSO_ORGANIZATION") and os.environ.get("TURSO_PLATFORM_API_TOKEN"))}
