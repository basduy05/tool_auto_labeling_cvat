"""AutoCVAT KV and journal storage backed by libSQL's HTTPS pipeline."""
import hashlib
import json
import threading
import time
import urllib.request
import uuid

from autocvat.services.service_health import StoreMeter


class TursoStore:
    name = "turso"
    state_key = "autocvat_qr:state"

    def __init__(self, url, token, previous, merge):
        self.url = url.replace("libsql://", "https://", 1).rstrip("/") + "/v2/pipeline"
        if not self.url.startswith("https://"):
            raise ValueError("TURSO_DATABASE_URL must use HTTPS or libsql")
        self.token = token
        self.previous = previous
        self.merge = merge
        self.ready = False
        self.lock = threading.Lock()
        self.cache = {}
        self.meter = StoreMeter()

    def _run(self, statements):
        requests = [{"type": "execute", "stmt": {"sql": sql, "args": [
            {"type": "text", "value": str(arg)} for arg in args
        ]}} for sql, args in statements]
        requests.append({"type": "close"})
        request = urllib.request.Request(self.url, data=json.dumps({"requests": requests}).encode(), method="POST",
                                         headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
        started = time.perf_counter()
        success = False
        reads = sum(sql.startswith(("SELECT", "PRAGMA")) for sql, _ in statements)
        rows_read = rows_written = 0
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                results = json.load(response)["results"]
            if len(results) != len(requests) or any(item["type"] != "ok" for item in results):
                raise RuntimeError("Turso rejected a database operation")
            payloads = [item["response"]["result"] for item in results[:-1]]
            rows_read = sum(int(result.get("rows_read") or 0) for result in payloads)
            rows_written = sum(int(result.get("rows_written") or result.get("affected_row_count") or 0) for result in payloads)
            success = True
            return [[[value.get("value") for value in row] for row in result["rows"]] for result in payloads]
        finally:
            self.meter.record(reads, len(statements) - reads, len(statements), started, success,
                              rows_read=rows_read, rows_written=rows_written)

    def _sql(self, sql, *args):
        return self._run([(sql, args)])[0]

    def _prepare(self):
        if self.ready:
            return
        with self.lock:
            if self.ready:
                return
            self._run([
                ("CREATE TABLE IF NOT EXISTS acv_kv (k TEXT PRIMARY KEY, value TEXT NOT NULL)", ()),
                ("CREATE TABLE IF NOT EXISTS acv_log (seq INTEGER PRIMARY KEY, event_id TEXT UNIQUE, kind TEXT, row TEXT)", ()),
                ("CREATE INDEX IF NOT EXISTS acv_log_kind ON acv_log(kind, seq)", ()),
            ])
            if not self._sql("SELECT 1 FROM acv_kv WHERE k=?", self.state_key):
                from autocvat.services.system_data import database_snapshot

                snapshot = database_snapshot(self.previous, strip_sessions=False)
                for key, value in snapshot["kv"].items():
                    self._put_raw(key, value)
                for kind, rows in snapshot["logs"].items():
                    for offset in range(0, len(rows), 80):
                        statements = []
                        for index, row in enumerate(rows[offset:offset + 80], offset):
                            raw = json.dumps(row, ensure_ascii=False)
                            event_id = hashlib.sha256(f"{kind}:{index}:{raw}".encode()).hexdigest()
                            statements.append(("INSERT OR IGNORE INTO acv_log(event_id,kind,row) VALUES (?,?,?)",
                                               (event_id, kind, raw)))
                        self._run(statements)
                self._put_raw(self.state_key, snapshot["state"])
            self.ready = True

    def _put_raw(self, key, value):
        self._sql("INSERT INTO acv_kv(k,value) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET value=excluded.value",
                  key, json.dumps(value, ensure_ascii=False))

    def _cached(self, key, fetch):
        hit = self.cache.get(key)
        if hit and time.monotonic() - hit[0] < 5:
            return json.loads(hit[1])
        value = fetch()
        self.cache[key] = (time.monotonic(), json.dumps(value, ensure_ascii=False))
        return value

    def ping(self):
        self._sql("SELECT 1")

    def get(self, key):
        self._prepare()

        def fetch():
            rows = self._sql("SELECT value FROM acv_kv WHERE k=?", key)
            return json.loads(rows[0][0]) if rows else None

        return self._cached(("kv", key), fetch)

    def put(self, key, value):
        self._prepare()
        self._put_raw(key, value)
        self.cache.pop(("kv", key), None)

    def delete(self, key):
        self._prepare()
        self._sql("DELETE FROM acv_kv WHERE k=?", key)
        self.cache.pop(("kv", key), None)

    def load(self):
        return self.merge(self.get(self.state_key))

    def save(self, state):
        self.put(self.state_key, state)

    def append_log(self, key, row):
        self._prepare()
        self._sql("INSERT INTO acv_log(event_id,kind,row) VALUES(?,?,?)", uuid.uuid4().hex, key,
                  json.dumps(row, ensure_ascii=False))
        self.cache.pop(("log", key), None)

    def read_log(self, key):
        self._prepare()
        return self._cached(("log", key), lambda: [
            json.loads(row[0]) for row in self._sql("SELECT row FROM acv_log WHERE kind=? ORDER BY seq", key)
        ])

    def keys(self):
        self._prepare()
        return [row[0] for row in self._sql("SELECT k FROM acv_kv")]

    def log_keys(self):
        self._prepare()
        return [row[0] for row in self._sql("SELECT DISTINCT kind FROM acv_log")]
