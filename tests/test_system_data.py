import io
import hashlib
import json
import sqlite3
from pathlib import Path
import time
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from autocvat.api.app import app
from autocvat.services import landing_core as landing, service_health, system_data
from autocvat.services import studio_storage
from autocvat.services.archive_jobs import ArchiveJobs, JOBS_KEY
from autocvat.services.turso_store import TursoStore


def test_space_bucket_uses_file_sizes_instead_of_virtual_disk_quota(tmp_path, monkeypatch):
    monkeypatch.setenv("SPACE_ID", "fixture/space")
    monkeypatch.setenv("AUTOCVAT_STUDIO_DATA_DIR", str(tmp_path))
    datasets = tmp_path / "ace_datasets"
    datasets.mkdir()
    (datasets / "metadata.json").write_bytes(b"{}")
    (datasets / "incomplete.tmp").write_bytes(b"ignore")
    health = system_data._storage_health(tmp_path, None, 120)
    assert health == {"mounted": True, "bucket": True, "used_bytes": 2, "files": 1,
                      "complete": True, "free_bytes": None, "total_bytes": None}


def test_redis_admin_metadata_reads_uncached_keys_in_one_command(monkeypatch):
    redis = landing.RedisStore("https://fixture.example", "fixture")
    commands = []
    redis._cset("cached", '{"count": 1}')

    def command(*parts):
        commands.append(parts)
        return ['{"count": 2}', None]

    monkeypatch.setattr(redis, "_cmd", command)
    expected = {"cached": {"count": 1}, "uncached": {"count": 2}, "absent": None}
    assert redis.get_many(expected) == expected
    assert redis.get_many(expected) == expected
    assert commands == [("MGET", "uncached", "absent")]


def test_turso_card_shows_without_turso_database(store, monkeypatch):
    monkeypatch.delenv("TURSO_PLATFORM_API_TOKEN", raising=False)
    monkeypatch.delenv("TURSO_ORGANIZATION", raising=False)
    data, _ = service_health.collect(landing.STORE, None)
    turso = next(item for item in data if item["provider"] == "Turso")
    assert turso["metrics"] == []
    assert "TURSO_PLATFORM_API_TOKEN" in turso["note"]


class SQLiteTurso(TursoStore):
    def __init__(self, previous):
        super().__init__("libsql://fixture.example", "test", previous, landing._merge)
        self.database = sqlite3.connect(":memory:")

    def _run(self, statements):
        with self.database:
            return [self.database.execute(sql, args).fetchall() for sql, args in statements]


@pytest.fixture
def store(monkeypatch, tmp_path):
    monkeypatch.setattr(landing, "DATA", tmp_path)
    monkeypatch.setattr(landing, "ROOT", tmp_path)
    store = landing.FileStore()
    monkeypatch.setattr(landing, "STORE", store)
    monkeypatch.setenv("ADMIN_KEY", "fixture-owner-key")
    return store


def test_turso_bootstraps_state_and_journal_once(store):
    state = store.load()
    state["limit"] = 18
    store.save(state)
    store.put(landing.CMS_KEY, {"tribute": {"enabled": False}})
    store.append_log(landing.AUDIT_KEY, {"event": "fixture"})
    turso = SQLiteTurso(store)
    assert turso.load()["limit"] == 18
    assert turso.get(landing.CMS_KEY)["tribute"]["enabled"] is False
    assert turso.read_log(landing.AUDIT_KEY) == [{"event": "fixture"}]
    turso.append_log(landing.AUDIT_KEY, {"event": "new"})
    turso.ready = False
    assert turso.read_log(landing.AUDIT_KEY) == [{"event": "fixture"}, {"event": "new"}]


@pytest.mark.parametrize("updated_dataset", [False, True])
def test_owner_zip_import_is_additive_and_retryable(store, tmp_path, updated_dataset):
    client = TestClient(app, base_url="https://testserver")
    assert client.get("/api/admin/system/archive").status_code == 403
    assert client.post("/api/admin/login", json={"key": "fixture-owner-key"}).status_code == 200
    store.append_log(landing.FEEDBACK_LOG_KEY, {"id": "one", "kind": "feedback"})
    export = client.get("/api/admin/system/archive")
    assert export.status_code == 200
    with ZipFile(io.BytesIO(export.content)) as archive:
        snapshot = json.loads(archive.read("database.json"))
        assert snapshot["state"]["admin_sessions"] == {}
        meta = archive.read("manifest.json")
    snapshot["logs"][landing.FEEDBACK_LOG_KEY].append({"id": "two", "kind": "error"})
    snapshot["state"]["landing_log"].append({"device": "import-fixture"})
    original = tmp_path / "runs" / "ace_datasets" / "ds_test"
    revision = "1" * 32
    annotation_path = f"annotations_{revision}.json" if updated_dataset else "annotations_original.json"
    manifest = {
        "dataset_id": "ds_test", "name": "Fixture", "profile": "bdd10_round5", "created_at": "2026-12-12",
        "annotation": {"original_sha256": hashlib.sha256(b"{}").hexdigest(), "format": "cvat_xml"},
        "images": [{"stored": "example.jpg", "sha256": hashlib.sha256(b"fixture").hexdigest()}],
    }
    if updated_dataset:
        manifest.update(annotations_file=annotation_path, input_annotation_dir=f"input_annotations_{revision}",
                        item_versions={"example": revision})
    data = io.BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr("manifest.json", meta)
        archive.writestr("database.json", json.dumps(snapshot))
        archive.writestr("runs/ace_datasets/ds_test/dataset.json", json.dumps(manifest))
        archive.writestr(f"runs/ace_datasets/ds_test/{annotation_path}", "{}")
        archive.writestr("runs/ace_datasets/ds_test/images/example.jpg", b"fixture")
    assert client.post("/api/admin/system/archive", content=data.getvalue()).json() == {
        "accounts": 0, "logs": 2, "data_groups": 1,
    }
    assert (original / "images" / "example.jpg").read_bytes() == b"fixture"
    assert (original / annotation_path).read_bytes() == b"{}"
    assert client.post("/api/admin/system/archive", content=data.getvalue()).json() == {
        "accounts": 0, "logs": 0, "data_groups": 0,
    }
    assert store.read_log(landing.FEEDBACK_LOG_KEY) == [{"id": "one", "kind": "feedback"}, {"id": "two", "kind": "error"}]
    assert store.read_log(landing.LANDING_LOG_ARCHIVE) == [{"device": "import-fixture"}]
    malicious = io.BytesIO()
    with ZipFile(malicious, "w") as archive:
        archive.writestr("manifest.json", meta)
        archive.writestr("database.json", json.dumps(snapshot))
        archive.writestr("runs/ace_datasets/ds_test/../../outside.json", "bad")
    assert client.post("/api/admin/system/archive", content=malicious.getvalue()).status_code == 400
    assert not Path(tmp_path, "runs", "outside.json").exists()
    assert client.get("/api/admin/system/health").json()["database"]["provider"] == "file"
    usage = client.get("/api/admin/system/qwen-usage").json()
    assert usage["rows"] == [] and usage["totals"]["all"]["total_tokens"] == 0 and usage["budget"]["limit_usd"] == 1
    assert TestClient(app).get("/api/admin/system/qwen-usage").status_code == 403


def test_upstash_retains_previous_snapshot_until_the_new_one_is_ready(monkeypatch, store, tmp_path):
    class MemoryRedis:
        name = "redis"

        def __init__(self):
            self.data = {}
            self.fail = False

        def get(self, key):
            raw = self.data.get(key)
            return json.loads(raw) if raw else None

        def _cset(self, key, value):
            assert self.data[key] == value

        def _cmd(self, name, *args):
            if name == "SET":
                if self.fail:
                    raise OSError("simulated interruption")
                self.data[args[0]] = args[1]
            elif name == "GET":
                return self.data.get(args[0])
            elif name == "EVAL":
                self.data[args[2]] = args[-1]
                return 1
            elif name == "DEL":
                for key in args:
                    self.data.pop(key, None)

    class Primary(SQLiteTurso):
        def __init__(self):
            super().__init__(store)
            self.load()
            self.previous = MemoryRedis()

    primary = Primary()
    monkeypatch.setattr(landing, "STORE", primary)
    assert system_data.backup(tmp_path)["status"] == "saved"
    previous = system_data.read_backup()
    assert system_data.backup(tmp_path)["status"] == "current"
    primary.previous.fail = True
    with pytest.raises(OSError):
        system_data.backup(tmp_path, force=True)
    assert system_data.read_backup() == previous


def test_zip_export_is_available_after_reopening_and_removed_on_receipt(store, tmp_path):
    with TestClient(app, base_url="https://testserver") as owner:
        assert owner.get("/api/admin/system/archives").status_code == 403
        assert owner.post("/api/admin/login", json={"key": "fixture-owner-key"}).status_code == 200
        response = owner.post("/api/admin/system/archives?kind=export")
        assert response.status_code == 202
        job_id = response.json()["id"]
        cookies = dict(owner.cookies)

        reopened = TestClient(app, base_url="https://testserver", cookies=cookies)
        jobs = "/api/admin/system/archives"
        for _ in range(60):
            entry = reopened.get(jobs).json()["jobs"][0]
            if entry["status"] == "ready":
                break
            time.sleep(0.05)
        assert entry["status"] == "ready"
        assert entry["finished_at"] >= entry["requested_at"]
        assert entry["duration_ms"] >= 0
        download = reopened.get(f"{jobs}/{job_id}/file")
        assert download.status_code == 200
        assert ZipFile(io.BytesIO(download.content)).testzip() is None
        assert reopened.get(f"{jobs}/{job_id}/file").status_code == 200
        assert reopened.post(f"{jobs}/{job_id}/received").status_code == 200
        assert reopened.post(f"{jobs}/{job_id}/received").status_code == 200
        assert reopened.get(f"{jobs}/{job_id}/file").status_code == 404
        assert reopened.get(jobs).json()["jobs"][0]["downloaded_at"] >= entry["finished_at"]
        assert store.get(ArchiveJobs._chunk(job_id, 0)) is None


def test_queued_import_survives_restart_and_records_added_rows(store, tmp_path):
    job = ArchiveJobs(tmp_path, lambda: store)
    store.put(landing.CMS_KEY, {"fixture": "archived"})
    data = system_data.export_archive(tmp_path)
    store.delete(landing.CMS_KEY)
    entry = job.request("owner", "import", data=data)
    worker = ArchiveJobs(tmp_path, lambda: store)
    worker.recover(time.time())
    assert worker.run_next()
    assert worker.list("different-owner", 1)["jobs"] == []
    finished = worker.list("owner", 1)["jobs"][0]
    assert finished["status"] == "succeeded"
    assert finished["changes"]["total_changes"] == finished["changes"]["data_keys"] == 1
    assert store.get(landing.CMS_KEY) == {"fixture": "archived"}
    assert store.get(ArchiveJobs._chunk(entry["id"], 0)) is None
    worker.request("owner", "import", data=b"broken ZIP")
    assert worker.run_next()
    assert worker.list("owner", 1)["jobs"][0]["status"] == "failed"


def test_interrupted_import_has_unknown_status(store, tmp_path):
    worker = ArchiveJobs(tmp_path, lambda: store)
    job = worker.request("owner", "import", data=b"incoming")
    rows = store.get(JOBS_KEY)
    rows[0].update(status="running", started_at=time.time() - 1)
    store.put(JOBS_KEY, rows)
    worker.recover(time.time())
    assert worker.list("owner", 1)["jobs"][0]["status"] == "unknown"
    assert store.get(ArchiveJobs._chunk(job["id"], 0)) is None


def test_upstash_usage_distinguishes_provider_limits_from_unavailable_counters(monkeypatch):
    monkeypatch.setenv("UPSTASH_DATABASE_ID", "fixture-db")
    monkeypatch.setenv("UPSTASH_API_EMAIL", "admin@example.com")
    monkeypatch.setenv("UPSTASH_API_KEY", "fixture")

    def provider(url, headers):
        assert headers.startswith("Basic ")
        if "/stats/" in url:
            return {"current_storage": 150, "total_monthly_requests": 97, "total_monthly_read_requests": 73}
        return {"type": "free", "db_disk_threshold": 200, "db_request_limit": 100}

    monkeypatch.setattr(service_health, "_json", provider)
    data = {item["label"]: item for item in service_health.upstash_usage(None)["metrics"]}
    assert data["Lệnh trong tháng"]["remaining"] == 3
    assert data["Lượt đọc"]["used"] == 73
    assert data["Lượt ghi"]["used"] is None
    assert data["Dung lượng đã dùng"]["remaining"] == 50


def test_zip_copies_studio_data_to_configured_volume_without_touching_source(monkeypatch, store, tmp_path):
    source = tmp_path / "old" / "runs" / "ace_xml_sessions" / "session-1"
    source.mkdir(parents=True)
    (source / "draft.json").write_text('{"draft": true}', encoding="utf-8")
    archive = system_data.export_archive(tmp_path / "old")
    mount = tmp_path / "studio-mount"
    monkeypatch.setenv("AUTOCVAT_STUDIO_DATA_DIR", str(mount))
    studio_storage.validate()
    result = system_data.import_archive(tmp_path / "new", archive)
    assert result["data_groups"] == 1
    destination = mount / "ace_xml_sessions" / "session-1" / "draft.json"
    assert destination.read_bytes() == (source / "draft.json").read_bytes()
    exported = system_data.export_archive(tmp_path / "new")
    with ZipFile(io.BytesIO(exported)) as duplicate:
        assert duplicate.read("runs/ace_xml_sessions/session-1/draft.json") == destination.read_bytes()
    monkeypatch.setenv("SPACE_ID", "fixture-space")
    with pytest.raises(RuntimeError, match="mounted volume"):
        studio_storage.validate()
