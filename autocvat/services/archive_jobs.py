"""Persistent history and one-time ZIP delivery for system archive requests."""
import base64
import hashlib
import logging
from threading import Lock
import time
import uuid
from zipfile import BadZipFile

from autocvat.services import system_data


JOBS_KEY = "autocvat_qr:archive_jobs_history"
CHUNK_BYTES = 512 * 1024
REDIS_BATCH = 5
LOGGER = logging.getLogger(__name__)


class ArchiveJobs:
    def __init__(self, root, primary):
        self.root = root
        self.primary = primary
        self.lock = Lock()

    def _payload_store(self):
        primary = self.primary()
        previous = getattr(primary, "previous", None)
        return previous if getattr(previous, "name", "") == "redis" else primary

    def _rows(self):
        return self.primary().get(JOBS_KEY) or []

    def _save(self, rows):
        self.primary().put(JOBS_KEY, rows)

    @staticmethod
    def _find(rows, job_id, owner):
        return next((row for row in rows if row["id"] == job_id and row["owner"] == owner), None)

    @staticmethod
    def _public(row):
        return {key: value for key, value in row.items() if key not in ("owner", "sha256", "chunks")}

    @staticmethod
    def _chunk(job_id, index):
        return f"autocvat_job_blob:{job_id}:{index}"

    def _remove_payload(self, row):
        payload = self._payload_store()
        keys = [self._chunk(row["id"], i) for i in range(row.get("chunks", 0))]
        if keys and payload.name == "redis":
            payload._cmd("DEL", *keys)
        else:
            for key in keys:
                payload.delete(key)
        row["chunks"] = 0

    def _write_payload(self, row, data):
        payload = self._payload_store()
        for first in range(0, row["chunks"], REDIS_BATCH):
            batch = []
            for index in range(first, min(row["chunks"], first + REDIS_BATCH)):
                start = index * CHUNK_BYTES
                batch.append((self._chunk(row["id"], index), base64.b64encode(data[start:start + CHUNK_BYTES]).decode("ascii")))
            if payload.name == "redis":
                payload._cmd("MSET", *(value for pair in batch for value in pair))
            else:
                for key, value in batch:
                    payload.put(key, value)

    def _read_payload(self, row):
        payload = self._payload_store()
        data = bytearray()
        for first in range(0, row["chunks"], REDIS_BATCH):
            keys = [self._chunk(row["id"], i) for i in range(first, min(row["chunks"], first + REDIS_BATCH))]
            parts = payload._cmd("MGET", *keys) if payload.name == "redis" else [payload.get(key) for key in keys]
            for part in parts:
                if not isinstance(part, str):
                    raise ValueError("Tệp ZIP lưu trên máy chủ chưa đầy đủ.")
                data.extend(base64.b64decode(part, validate=True))
        if len(data) != row["size"] or hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise ValueError("Tệp ZIP lưu trên máy chủ không khớp mã kiểm tra.")
        return bytes(data)

    def list(self, owner, page):
        with self.lock:
            rows = [self._public(row) for row in reversed(self._rows()) if row["owner"] == owner]
        pages = max(1, (len(rows) + 14) // 15)
        page = max(1, min(page, pages))
        return {"page": page, "pages": pages, "total": len(rows), "jobs": rows[(page - 1) * 15:page * 15],
                "active": any(row["status"] in ("uploading", "queued", "running") for row in rows)}

    def request(self, owner, kind, *, source="current", data=None):
        row = {"id": uuid.uuid4().hex, "owner": owner, "kind": kind, "source": source,
               "requested_at": time.time(), "status": "uploading" if data is not None else "queued"}
        if data is not None:
            self._describe_payload(row, data)
        with self.lock:
            rows = self._rows()
            if kind == "export":
                previous = next((job for job in reversed(rows) if job["owner"] == owner and job["kind"] == kind
                                 and job["source"] == source and job["status"] in ("queued", "running")), None)
                if previous:
                    return self._public(previous)
            rows.append(row)
            self._save(rows)
        if data is not None:
            try:
                self._write_payload(row, data)
            except Exception:
                self._complete(row, "failed", "Không lưu được tệp ZIP để xử lý.")
                raise
            self._update(row, status="queued")
        return self._public(row)

    @staticmethod
    def _describe_payload(row, data):
        row.update(size=len(data), chunks=(len(data) + CHUNK_BYTES - 1) // CHUNK_BYTES,
                   sha256=hashlib.sha256(data).hexdigest())

    def _update(self, row, **changes):
        with self.lock:
            rows = self._rows()
            existing = self._find(rows, row["id"], row["owner"])
            row.update(changes)
            existing.update(row)
            self._save(rows)

    def _complete(self, row, status, error=None):
        now = time.time()
        if status != "ready":
            try:
                self._remove_payload(row)
            except Exception:
                LOGGER.warning("Could not purge archive job payload %s", row["id"])
        self._update(row, status=status, finished_at=now, error=error,
                     duration_ms=max(0, round((now - row.get("started_at", row["requested_at"])) * 1000)))

    def recover(self, startup_time):
        with self.lock:
            rows = self._rows()
            pending_cleanup = [row for row in rows if (row["status"] in ("uploading", "running") and
                               row.get("started_at", row["requested_at"]) < startup_time)
                               or (row["status"] in ("downloaded", "failed", "succeeded", "unknown") and row.get("chunks"))]
        for row in pending_cleanup:
            if row["status"] == "running" and row["kind"] == "export":
                self._remove_payload(row)
                self._update(row, status="queued")
            elif row["status"] in ("uploading", "running"):
                self._complete(row, "unknown", "Máy chủ khởi động lại trước khi ghi nhận kết quả. Có thể nhập lại ZIP để bổ sung dữ liệu còn thiếu.")
            else:
                self._remove_payload(row)
                self._update(row)

    def run_next(self):
        with self.lock:
            rows = self._rows()
            row = next((item for item in rows if item["status"] == "queued"), None)
            if not row:
                return False
            row.update(status="running", started_at=time.time())
            self._save(rows)
        try:
            if row["kind"] == "import":
                data = self._read_payload(row)
                row["changes"] = system_data.import_archive(self.root, data, detailed=True)
                self._complete(row, "succeeded")
            else:
                data = system_data.read_backup() if row["source"] == "backup" else system_data.export_archive(self.root)
                if data is None:
                    raise ValueError("Chưa có bản sao Upstash.")
                self._describe_payload(row, data)
                self._update(row)
                self._write_payload(row, data)
                self._complete(row, "ready")
        except (ValueError, BadZipFile, KeyError, TypeError) as error:
            message = str(error) if type(error) is ValueError else "Bản ZIP không hợp lệ hoặc thiếu dữ liệu."
            self._complete(row, "failed", message)
        except Exception:
            LOGGER.exception("Archive job %s failed", row["id"])
            status = "unknown" if row["kind"] == "import" else "failed"
            self._complete(row, status, "Máy chủ không ghi nhận được kết quả hoàn chỉnh.")
        return True

    def download(self, owner, job_id):
        with self.lock:
            row = self._find(self._rows(), job_id, owner)
            if not row or row["status"] != "ready":
                return None
        return self._read_payload(row)

    def acknowledge(self, owner, job_id):
        with self.lock:
            rows = self._rows()
            row = self._find(rows, job_id, owner)
            if not row or row["status"] not in ("ready", "downloaded"):
                return False
            if row["status"] == "ready":
                row.update(status="downloaded", downloaded_at=time.time())
                self._save(rows)
            if row.get("chunks"):
                self._remove_payload(row)
                self._save(rows)
            return True
