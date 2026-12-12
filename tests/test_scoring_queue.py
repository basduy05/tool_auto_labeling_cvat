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
