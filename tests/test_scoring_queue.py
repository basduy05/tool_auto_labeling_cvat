import asyncio

from starlette.concurrency import run_in_threadpool

from autocvat.services import landing_core as LC
from autocvat.services.scoring_queue import ScoringQueue
from test_ace_suggestions import roles, suggested  # noqa: F401


def run_scoring(root, dataset_id, monkeypatch, image_ids=None):
    monkeypatch.setattr(LC, "DATA", root)
    monkeypatch.setattr(LC, "STORE", LC.FileStore())

    async def run():
        queue = ScoringQueue(root, run_in_threadpool)
        job = await queue.submit({"id": "tester", "kind": "user"}, dataset_id, image_ids, {
            "source": "annotation", "scoring_method": "annotation",
        })
        await queue.tasks[job["id"]]
        stored = ScoringQueue(root, run_in_threadpool).history()[job["id"]]
        return queue.public(stored, True)

    return asyncio.run(run())


def test_pal5_box_count_is_not_a_failed_stage(suggested, monkeypatch):
    root, dataset_id, _, _ = suggested
    job = run_scoring(root, dataset_id, monkeypatch)

    assert (job["status"], job["done"], job["failed"]) == ("completed", 2, 0)
    for image in job["images"]:
        assert image["status"] == "ok"
        assert image["diagnostics"]["box_count"] == 4
        assert image["diagnostics"]["stages"]["scoring"]["status"] == "ok"
        assert image["diagnostics"]["annotation_format"]
        assert image["diagnostics"]["evaluator"]


def test_dataset_history_keeps_aggregate_for_the_account_across_sessions(suggested, monkeypatch):
    root, dataset_id, _, _ = suggested
    job = run_scoring(root, dataset_id, monkeypatch)
    queue = ScoringQueue(root, run_in_threadpool)
    owner = {"id": "tester", "kind": "user", "session_id": "another-session"}

    rows = queue.dataset_history(owner, dataset_id)["rows"]
    assert len(rows) == 1
    scores = [image["quality_score"] for image in job["images"]]
    assert rows[0]["quality_score"] == round(sum(scores) / len(scores), 1)
    assert rows[0]["scored"] == rows[0]["total"] == 2
    assert rows[0]["elapsed_ms"] == job["elapsed_ms"]
    assert queue.dataset_history(owner | {"id": "other"}, dataset_id)["rows"] == []
    assert queue.dataset_history(owner, "other-dataset")["rows"] == []


def test_failed_image_journals_stage_exception_and_device(suggested, monkeypatch, caplog):
    root, dataset_id, _, _ = suggested
    process = ScoringQueue._process

    def fail_one(queue, job, image, execution):
        if image["id"] == "one":
            execution.update(stage="read_image", device="cpu")
            raise OSError("Cannot read /app/scratch/private/image.png, token=super-secret https://host.test/?x=sensitive")
        return process(queue, job, image, execution)

    monkeypatch.setattr(ScoringQueue, "_process", fail_one)
    job = run_scoring(root, dataset_id, monkeypatch)

    assert (job["status"], job["done"], job["failed"]) == ("partial", 2, 1)
    row = job["images"][0]
    assert row["stage"] == "read_image"
    assert row["error_code"] == "QUEUE_SCORING_ERROR"
    assert row["device"] == "cpu"
    diagnostics = row["diagnostics"]
    assert diagnostics["exception_type"] == "OSError"
    assert "test_scoring_queue.py:" in diagnostics["origin"]
    assert "[đường dẫn]" in diagnostics["technical_detail"]
    for value in ("super-secret", "/app/scratch", "sensitive"):
        assert value not in diagnostics["technical_detail"]
        assert value not in caplog.text


def test_same_account_jobs_keep_their_source_session_and_finish_once(suggested, monkeypatch):
    root, dataset_id, _, _ = suggested
    monkeypatch.setattr(LC, "DATA", root)
    monkeypatch.setattr(LC, "STORE", LC.FileStore())
    owner = {"id": "member", "kind": "user", "name": "Member", "username": "member", "role": "Member", "tracking": True}
    options = {"source": "annotation", "scoring_method": "annotation", "scope": "current"}

    async def run():
        queue = ScoringQueue(root, run_in_threadpool)
        a, b = await asyncio.gather(
            queue.submit(owner | {"session_id": "session-a"}, dataset_id, ["one"], options),
            queue.submit(owner | {"session_id": "session-b"}, dataset_id, ["one"], options),
        )
        await asyncio.gather(*queue.tasks.values())
        assert not queue.visible(a, owner | {"session_id": "session-b"}, False)
        assert queue.visible(a, owner | {"session_id": "session-a"}, False)
        scoped = queue.list(owner, True, 1, queue.history(), session="session-b")
        assert [row["id"] for row in scoped["rows"]] == [b["id"]]
        assert not queue.slot.locked()

    asyncio.run(run())
    rows = LC._log_rows(LC.STUDIO_EVENTS_KEY)
    assert {row["session_id"] for row in rows} == {"session-a", "session-b"}
    assert len(rows) == 2 and all(row["action"] == "Chấm điểm ảnh" for row in rows)
