import asyncio
import time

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


def test_token_usage_lists_api_runs_newest_first(tmp_path, monkeypatch):
    monkeypatch.setattr(LC, "DATA", tmp_path)
    monkeypatch.setattr(LC, "STORE", LC.FileStore())
    queue = ScoringQueue(tmp_path, run_in_threadpool)
    now = time.time()

    def add(job_id, created, provider, *usages):
        queue.jobs[job_id] = {
            "id": job_id, "created_at": created, "provider": provider, "status": "completed", "dataset": "Road",
            "model": "Qwen", "total": len(usages), "done": len(usages), "failed": 0,
            "owner": {"id": "1", "kind": "admin", "name": "Owner", "email": "private@example.com"},
            "results": [{"id": str(n), "status": "ok", **({"usage": usage} if usage else {})} for n, usage in enumerate(usages)],
        }

    charged = {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120, "estimated_cost_usd": 0.5, "cost_usd": 0.25}
    estimated = {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12, "estimated_cost_usd": 0.125}
    add("old", now - 3 * 86400, "openrouter", charged)
    add("new", now, "openrouter", charged, estimated, None)  # The last image came from the cache.
    add("timeout", now - 2 * 86400, "openrouter", {"cost_unknown": True})
    add("pal5", now, None, None)
    add("local", now, "ollama", {"total_tokens": 999})
    add("never-ran", now, "openrouter")

    report = queue.token_usage()
    assert [row["id"] for row in report["rows"]] == ["new", "timeout", "old"]
    new, timeout, old = report["rows"]
    assert (new["prompt_tokens"], new["completion_tokens"], new["total_tokens"]) == (110, 22, 132)
    assert new["cost_usd"] == 0.375 and new["estimated"] and not old["estimated"]
    assert timeout["cost_unknown"] and timeout["total_tokens"] == 0
    assert report["totals"]["today"] == {"runs": 1, "images": 3, "total_tokens": 132, "cost_usd": 0.375}
    assert report["totals"]["all"] == {"runs": 3, "images": 5, "total_tokens": 252, "cost_usd": 0.625}
    assert "private@example.com" not in str(report)
    second = queue.token_usage(page=9, size=2)
    assert (second["page"], second["pages"], [row["id"] for row in second["rows"]]) == (2, 2, ["old"])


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

    def fail_one(queue, job, image, execution, session_guard=None):
        if image["id"] == "one":
            execution.update(stage="read_image", device="cpu")
            raise OSError("Cannot read /app/scratch/private/image.png, token=super-secret https://host.test/?x=sensitive")
        return process(queue, job, image, execution, session_guard)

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
