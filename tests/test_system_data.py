import io
import hashlib
import json
import sqlite3
from pathlib import Path
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from autocvat.api.app import app
from autocvat.services import landing_core as landing, system_data
from autocvat.services.turso_store import TursoStore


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


def test_owner_zip_import_is_additive_and_retryable(store, tmp_path):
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
    data = io.BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr("manifest.json", meta)
        archive.writestr("database.json", json.dumps(snapshot))
        archive.writestr("runs/ace_datasets/ds_test/dataset.json", json.dumps({
            "dataset_id": "ds_test", "name": "Fixture", "profile": "bdd10_round5", "created_at": "2026-12-12",
            "annotation": {"original_sha256": hashlib.sha256(b"{}").hexdigest(), "format": "cvat_xml"},
            "images": [{"stored": "example.jpg", "sha256": hashlib.sha256(b"fixture").hexdigest()}],
        }))
        archive.writestr("runs/ace_datasets/ds_test/annotations_original.json", "{}")
        archive.writestr("runs/ace_datasets/ds_test/images/example.jpg", b"fixture")
    assert client.post("/api/admin/system/archive", content=data.getvalue()).json() == {
        "accounts": 0, "logs": 2, "data_groups": 1,
    }
    assert (original / "images" / "example.jpg").read_bytes() == b"fixture"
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
