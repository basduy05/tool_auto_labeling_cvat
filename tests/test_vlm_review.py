"""All transports, inference and CVAT writes in these tests are synthetic."""

import asyncio
import io
import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from PIL import Image
from starlette.concurrency import run_in_threadpool
from test_prelabel_roles import roles  # noqa: F401

from autocvat.api.routes import ace_app
from autocvat.services import ace_dataset as ds
from autocvat.services import ace_suggestions, ace_web_cvat, ace_web_export
from autocvat.services import vlm_client as vc
from autocvat.services import vlm_review as review
from autocvat.services import vlm_schema as schema
from autocvat.services.scoring_diagnostics import safe_text
from autocvat.services.scoring_queue import ScoringQueue
from m31_core.guards import reject_ground_truth

ROOT = Path(__file__).resolve().parents[1]
LOCAL = {"scoring_method": "vlm", "vlm_profile": "local_4b"}
TILES = {"scoring_method": "vlm", "vlm_profile": "local_4b_tiles"}
XML = '<annotations><image name="one.png" width="200" height="100"><box label="car" xtl="10" ytl="10" xbr="40" ybr="50"/></image></annotations>'


def raw(keep=(), issues=(), missing=()):
    return {"keep": list(keep), "issues": list(issues), "missing": list(missing)}


def issue(i, v="UNCERTAIN", cls="none", box=None, reason="loose_box", dup=None):
    return {
        "label_id": i,
        "verdict": v,
        "new_class": cls,
        "new_box": box,
        "duplicate_of": dup,
        "reason": reason,
        "evidence": "visible",
    }


def response(answer):
    return httpx.Response(
        200,
        json={
            "message": {"content": json.dumps(answer)},
            "done": True,
            "done_reason": "stop",
            "eval_count": 15,
        },
    )


@pytest.fixture
def setup(roles, monkeypatch):  # noqa: F811 - pytest fixture
    rt, data, _, calls = roles
    root = rt.root
    monkeypatch.delenv("AUTOCVAT_STUDIO_DATA_DIR", raising=False)
    monkeypatch.delenv("AUTOCVAT_VLM_LOCAL_ONLY", raising=False)
    path = root / "configs/vlm_review_v1.json"
    shutil.copytree(ROOT / "configs/vlm_guidelines", path.parent / "vlm_guidelines")
    cfg = json.loads((ROOT / "configs/vlm_review_v1.json").read_text("utf8"))
    cfg["enabled"] = True
    cfg["profiles"]["web_8b"].update(provider_slug="fixture", budget_usd=0.01)
    ds._write(path, cfg)
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-secret-test")
    requests = []

    def post(url, **kwargs):
        requests.append((url, kwargs))
        return response(raw([1]))

    transport = SimpleNamespace(post=post)
    monkeypatch.setattr(vc, "client", lambda provider: transport)
    monkeypatch.setattr(vc, "backoff", lambda *a: None)
    created = ds.create_dataset(root, "fake", [("one.png", data), ("file.xml", XML.encode())])
    return SimpleNamespace(
        root=root,
        did=created["dataset"]["dataset_id"],
        iid="one",
        data=data,
        calls=calls,
        requests=requests,
        cfg=cfg,
        path=path,
        transport=transport,
    )


def score(s, source="annotation", **kw):
    return ds.process_item(s.root, s.did, s.iid, source, **{**LOCAL, **kw})


def test_both_sources_isolated_and_rollback(setup):
    s = setup
    for source, pipeline in [("annotation", None), ("detector", "yolo11s_vlm")]:
        n = len(s.requests)
        pal = ds.process_item(s.root, s.did, s.iid, source, scoring_method="annotation")
        assert len(s.requests) == n

        def save(r, cls, source=source):
            bid = r["decision"]["boxes"][0]["box_id"]
            return ds.save_draft(
                s.root,
                s.did,
                s.iid,
                {
                    "source": source,
                    "result_id": r["result_id"],
                    "route": "Full",
                    "override_reason": "review",
                    "edits": {bid: {"class_name": cls}},
                },
            )

        save(pal, "truck")
        previous = s.calls.copy()
        q = score(s, source, prelabel_pipeline=pipeline)
        assert previous == s.calls and len(s.requests) == n + 1
        assert q["prediction"] == pal["prediction"]
        assert q["decision"]["route"] == "Hybrid" and q["decision"]["effort_label"] is None
        assert q["decision"]["boxes"][0]["box_score"] is None and "p_tp" not in str(q)
        reject_ground_truth(q)
        save(q, "car")
        repeated = score(s, source, prelabel_pipeline=pipeline)
        assert repeated["cache_hit"] and repeated["result_id"] == q["result_id"] and len(s.requests) == n + 1
        s.cfg["enabled"] = False
        ds._write(s.path, s.cfg)
        assert not vc.status(s.root)["ready"]
        for method, cls in [("annotation", "truck"), ("vlm", "car")]:
            view = ds.get_item(s.root, s.did, s.iid, scoring_method=method)["results"][source]
            assert view["draft"]["sent_boxes"][0]["class_name"] == cls
            dr = ds.drafts_for_apply(s.root, s.did, [s.iid], source, scoring_method=method)[0]
            assert dr["status"] == "ok" and dr["boxes"][0]["class_name"] == cls
            _, _, xml = ace_web_export.export(
                s.root, s.did, source=source, scoring_method=method, part="draft"
            )
            assert f'label="{cls}"' in xml
        s.cfg["enabled"] = True
        ds._write(s.path, s.cfg)
    assert s.calls.count("prelabel_detector") == 1
    assert json.loads(s.requests[0][1]["json"]["messages"][1]["content"]) == json.loads(
        s.requests[1][1]["json"]["messages"][1]["content"]
    )
    assert "one.png" not in str(s.requests) and "secret-test" not in str(s.requests)
    assert all(url == vc.URL["ollama"] for url, _ in s.requests)


def test_example_section_8(setup):
    s = setup
    boxes = [{"box_id": str(i), "class_name": "car", "xyxy": [10, 10, 40, 50]} for i in range(10)]
    xy = schema.normalize([16, 10, 46, 50], 200, 100)
    issues = [
        issue(6, "DELETE", reason="duplicate", dup=1),
        issue(7, "RELABEL", "truck", reason="wrong_class"),
        issue(8, "RESIZE", box=xy),
        issue(9, "BOTH", "truck", xy),
        issue(10),
    ]
    missing = [
        {"class_name": "car", "box": schema.normalize([x, 20, x + 10, 40], 200, 100), "certain": x != 140}
        for x in (80, 80, 110, 140)
    ]
    validated = schema.validate(raw(range(1, 6), issues, missing), boxes, s.cfg["classes"], 200, 100)
    r = review.assess({"image_id": "one", "width": 200, "height": 100}, boxes, validated, vc.config(s.root))
    m = r["assessment"]["vlm"]
    assert m["B_proxy"] == 7 and m["B_scenario"] == 9 and m["coverage"] == 0.9 and m["uncertain_missing"] == 1
    assert r["decision"]["image"]["quality_score"] == pytest.approx(500 / 9)
    assert r["decision"]["boxes"][5]["duplicate_of"] == "0"
    with pytest.raises(ds.AR.ReviewError):
        ace_suggestions.proposal(r, {}, s.cfg["classes"])


@pytest.mark.parametrize(
    "answer,expected",
    [
        (raw([1, 1]), "UNCERTAIN"),
        (raw([99]), "UNCERTAIN"),
        (raw([1], [issue(1)]), "UNCERTAIN"),
        (raw(issues=[issue(1, "DELETE", reason="duplicate", dup=1)]), "UNCERTAIN"),
        (raw(issues=[issue(1, "RELABEL", "car")]), "UNCERTAIN"),
        (raw(issues=[issue(1, "RELABEL", "invalid")]), "UNCERTAIN"),
        (raw(issues=[issue(1, "DELETE", reason="no_object")]), "DELETE"),
        (raw(issues=[issue(1, "RESIZE", box=schema.normalize([10, 10, 40, 50], 200, 100))]), "KEEP"),
        (raw(issues=[issue(1, "RESIZE", box=schema.normalize([80, 10, 110, 50], 200, 100))]), "UNCERTAIN"),
        (raw(issues=[issue(1, "BOTH", "truck", schema.normalize([80, 10, 110, 50], 200, 100))]), "RELABEL"),
        (raw(issues=[issue(1, "BOTH", "car", schema.normalize([18, 10, 48, 50], 200, 100))]), "RESIZE"),
    ],
)
def test_verdict_validation(answer, expected):
    src = [{"class_name": "car", "box_id": "a", "xyxy": [10, 10, 40, 50]}]
    result = schema.validate(answer, src, ["car", "truck"], 200, 100)
    assert result["boxes"][0]["verdict"] == expected


def test_coordinates():
    for w, h in [(1280, 720), (720, 1280), (100, 100)]:
        for xy in ([0, 0, w, h], [1, 1, 4, 5], [w / 4, h / 4, w * 0.75, h * 0.75]):
            out = schema.pixels(schema.normalize(xy, w, h), w, h, (2, 5))
            assert all(
                abs(x - y - (2, 5)[i % 2]) <= (w, h)[i % 2] / 2000 + 1e-9
                for i, (x, y) in enumerate(zip(out, xy))
            )
    assert schema.pixels({"x1": 1, "y1": 0, "x2": 1001, "y2": 1}, 100, 100) is None


@pytest.mark.parametrize(
    "kind,attempts",
    [(401, 1), (402, 1), (429, 1), (500, 1), (400, 1), ("timeout", 1), ("empty", 1), ("cut", 1)],
)
def test_fail_closed(setup, kind, attempts):
    s = setup

    def post(*args, **kw):
        s.requests.append(1)
        if kind == "timeout":
            raise httpx.ReadTimeout("timeout")
        if kind == "empty":
            return response(raw())
        if kind == "cut":
            return httpx.Response(200, json={"done": False})
        return httpx.Response(kind, json={"error": "sk-or-secret-test"})

    s.transport.post = post
    q = score(s)
    assert len(s.requests) == attempts
    assert q["decision"]["route"] is None and q["decision"]["image"]["quality_score"] is None
    assert q["assessment"]["vlm"]["B_proxy"] is None and "secret-test" not in str(q)
    assert q["decision"]["boxes"][0]["suggested_action"] == "unknown"


def test_cloud_budget_and_consent(setup):
    s = setup
    with pytest.raises(ds.AR.ReviewError, match="xác nhận"):
        score(s, vlm_profile="web_8b")
    with pytest.raises(ds.AR.ReviewError):
        score(s, "detector", prelabel_pipeline="yolo11s_pal5")
    assert not s.requests and not s.calls

    def post(url, **kw):
        assert kw["json"]["provider"]["allow_fallbacks"] is False
        assert kw["json"]["response_format"]["json_schema"]["strict"]
        assert kw["json"]["messages"][1]["content"][1]["image_url"]["url"].startswith(
            "data:image/jpeg;base64,"
        )
        assert vc.status(s.root, "web_8b")["error_code"] == "VLM_BUDGET_EXHAUSTED"
        return httpx.Response(
            200,
            json={
                "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(raw([1]))}}],
                "usage": {"cost": 0.01, "prompt_tokens": 100, "completion_tokens": 25},
            },
        )

    s.transport.post = post
    q = score(s, vlm_profile="web_8b", external_consent=True)
    assert q["compute"]["cost_usd"] == 0.01
    st = vc.status(s.root, "web_8b")
    assert st["budget_used_usd"] == 0.01 and not st["ready"] and "secret-test" not in str(st)
    assert "secret-test" not in safe_text("Authorization: Bearer sk-or-secret-test", 200)


def test_http_consent_on_both_paths(setup, monkeypatch):
    s = setup
    app = FastAPI()
    ace_app.bind(
        SimpleNamespace(
            ROOT=s.root,
            app=app,
            Request=Request,
            Response=Response,
            JSONResponse=JSONResponse,
            HTTPException=HTTPException,
            run_in_threadpool=run_in_threadpool,
        )
    )
    lc = ace_app.LC
    monkeypatch.setattr(lc.STORE, "load", dict)
    monkeypatch.setattr(lc, "get_user_from_cookie", lambda *a: None)
    monkeypatch.setattr(lc, "get_admin_from_cookie", lambda *a: {"id": "fake", "label": "mock"})
    monkeypatch.setattr(lc, "_admin_username", lambda *a: "fake")
    monkeypatch.setattr(lc, "authenticated_session", lambda *a: ({}, "sid"))
    monkeypatch.setattr(lc, "studio_tracking_enabled", lambda *a: False)
    with TestClient(app) as client:
        for url in (f"/m31/ace/ds/{s.did}/item/one/process", "/api/scoring-queue"):
            r = client.post(
                url,
                json={
                    "dataset_id": s.did,
                    "source": "annotation",
                    "scoring_method": "vlm",
                    "vlm_profile": "web_8b",
                },
            )
            assert r.status_code == 400 and r.json()["detail"]["error_code"] == "VLM_CONSENT_REQUIRED", r.text
    assert not s.requests


def test_input_formats_empty_and_mismatch(setup):
    s = setup
    coco = {
        "images": [{"id": 1, "file_name": "one.png", "width": 200, "height": 100}],
        "categories": [{"id": 1, "name": "car"}],
        "annotations": [{"image_id": 1, "category_id": 1, "bbox": [10, 10, 30, 40]}],
    }
    for files in [
        [("one.json", json.dumps(coco).encode())],
        [("one.txt", b"0 .125 .30 .15 .40"), ("classes.txt", b"car")],
    ]:
        s.did = ds.create_dataset(s.root, "fake", [("one.png", s.data), *files])["dataset"]["dataset_id"]
        assert score(s)["decision"]["boxes"][0]["verdict"] == "KEEP"
    s.did = ds.create_dataset(
        s.root, "fake", [("one.png", s.data), ("one.xml", XML.replace('width="200"', 'width="400"').encode())]
    )["dataset"]["dataset_id"]
    with pytest.raises(ds.AR.ReviewError):
        score(s)
    s.did = ds.create_dataset(
        s.root, "fake", [("one.png", s.data), ("one.txt", b""), ("classes.txt", b"car")]
    )["dataset"]["dataset_id"]
    s.transport.post = lambda *a, **kw: response(
        raw(
            missing=[
                {"class_name": "car", "box": schema.normalize([10, 10, 40, 50], 200, 100), "certain": True}
            ]
        )
    )
    q = score(s)
    assert q["assessment"]["vlm"]["B_proxy"] == 1 and q["decision"]["route"] is None
    draft = ds.save_draft(
        s.root,
        s.did,
        s.iid,
        {
            "result_id": q["result_id"],
            "source": "annotation",
            "route": "Hybrid",
            "selected_box_ids": [],
            "added_candidate_ids": ["vlm:add:1"],
            "override_reason": "checked",
        },
    )
    assert draft["n_added"] == 1


def test_cancel_and_resume_30(setup, monkeypatch):
    s = setup
    images = []
    for i in range(30):
        stream = io.BytesIO()
        Image.new("RGB", (200, 100), (i, 1, 2)).save(stream, "PNG")
        images.append((f"frame{i}.png", stream.getvalue()))
    xml = (
        "<annotations>"
        + "".join(XML[13:-14].replace("one.png", name) for name, _ in images)
        + "</annotations>"
    )
    dataset = ds.create_dataset(s.root, "fake", images + [("file.xml", xml.encode())])
    did = dataset["dataset"]["dataset_id"]

    async def exercise():
        queue = ScoringQueue(s.root, asyncio.to_thread)
        monkeypatch.setattr(queue, "_write", lambda *args: None)

        async def journal(job, kind, data):
            if kind == "image" and job["done"] == 10 and len(queue.jobs) == 1:
                await queue.cancel(job)

        monkeypatch.setattr(queue, "_journal", journal)
        for expected in (10, 30):
            public = await queue.submit(
                {"id": "demo", "kind": "user"}, did, None, dict(source="annotation", **LOCAL)
            )
            await queue.tasks[public["id"]]
            job = queue.jobs[public["id"]]
            assert job["done"] == expected and not job["failed"], job["results"][:1]
            assert len(s.requests) == expected
            assert len({row["result_id"] for row in job["results"]}) == expected
            if expected == 30:
                assert sum(r["cache_hit"] for r in job["results"]) == 10

    asyncio.run(exercise())


def test_cvat_plan_selects_one_saved_session(setup):
    from autocvat.services import cvat_apply as cv

    s = setup
    pal = ds.process_item(s.root, s.did, s.iid, "annotation", scoring_method="annotation")
    q = score(s)
    for result, cls in ((pal, "truck"), (q, "car")):
        ds.save_draft(
            s.root,
            s.did,
            s.iid,
            {
                "source": "annotation",
                "result_id": result["result_id"],
                "route": "Full",
                "override_reason": "review",
                "edits": {result["decision"]["boxes"][0]["box_id"]: {"class_name": cls}},
            },
        )
    body = dict(
        **LOCAL,
        source="annotation",
        vlm_run=q["vlm_run"],
        image_ids=["one"],
        target={"mode": "new_task", "task_name": "demo"},
    )
    client = SimpleNamespace(base="http://fake.invalid")
    plan = ace_web_cvat.transfer(cv.plan, s.root, s.did, body, client)
    assert plan["ready"] and len(plan["items"]) == 1
    assert plan["items"][0]["result_id"] == q["result_id"]
    assert plan["items"][0]["boxes"][0]["class_name"] == "car"
    with pytest.raises(ds.AR.ReviewError):
        ace_web_cvat.transfer(cv.plan, s.root, s.did, dict(body, image_ids=["one", "one"]), client)
    s.cfg["profiles"]["local_4b"]["model"] = "qwen3-vl:8b"
    ds._write(s.path, s.cfg)
    new = score(s)
    assert new["result_id"] != q["result_id"] and not new["draft"]["saved"]
    assert ace_web_cvat.transfer(cv.plan, s.root, s.did, body, client)["ready"]
    with pytest.raises(ds.AR.ReviewError):
        ds.get_item(s.root, s.did, s.iid, **LOCAL)


def test_lost_session_and_changed_inputs(setup):
    s = setup

    def reject():
        raise ds.AR.ReviewError(401, "SESSION_ENDED", "expired")

    with pytest.raises(ds.AR.ReviewError, match="expired"):
        score(s, session_guard=reject)
    assert not s.requests

    def post(*args, **kwargs):
        p = ds.ds_dir(s.root, s.did) / "dataset.json"
        ds._write(p, {**ds._read(p), "item_versions": {"one": "changed"}})
        return response(raw([1]))

    s.transport.post = post
    with pytest.raises(ds.AR.ReviewError) as stale:
        score(s)
    assert stale.value.code == "DS_STALE_INPUT"


def test_only_local_config(setup, monkeypatch):
    s = setup
    s.cfg["enabled"] = False
    ds._write(s.path, s.cfg)
    monkeypatch.setenv("AUTOCVAT_VLM_LOCAL_ONLY", "1")
    monkeypatch.delenv("SPACE_ID", raising=False)
    monkeypatch.delenv("HF_SPACE_ID", raising=False)

    def tags(url, **kw):
        assert url == "http://127.0.0.1:11434/api/tags"
        return httpx.Response(
            200,
            request=httpx.Request("GET", url),
            json={"models": [{"name": "qwen3-vl:4b-instruct", "digest": "test"}]},
        )

    monkeypatch.setattr(httpx, "get", tags)
    assert all(vc.status(s.root, name)["ready"] for name in vc.LOCAL_PROFILES)
    assert not vc.status(s.root, "web_8b")["ready"]
    assert score(s)["assessment"]["vlm"]["revision"] == "test"


@pytest.mark.parametrize("source", ["annotation", "detector"])
def test_qwen_only_missing_and_manual_draft(setup, source):
    s = setup
    if source == "annotation":
        (s.root / "public.pt").unlink()
    assert vc.status(s.root)["missing_source"] == "qwen"

    def answer(url, **kw):
        body = kw["json"]
        s.requests.append(body)
        assert set(body["format"]["required"]) == {"keep", "issues", "missing"}
        assert "maxItems" not in body["format"]["properties"]["missing"]
        labels = json.loads(body["messages"][1]["content"])
        assert set(labels) == {"labels", "possible_duplicates"}
        assert len(labels["labels"]) == 1
        missing = [
            {
                "class_name": "truck",
                "box": schema.normalize([x, 10, x + 20, 50], 200, 100),
                "certain": x == 60,
            }
            for x in (60, 60, 100, 140)
        ]
        return response(raw([1], missing=missing))

    s.transport.post = answer
    options = {"prelabel_pipeline": "yolo11s_vlm"} if source == "detector" else {}
    r = score(s, source, **options)
    assert r["outcome"] == "VLM_OK"
    assert len(r["prediction"]) == 1
    assert [b["certain"] for b in r["missing_candidates"]] == [True, False, False]
    assert {b["source"] for b in r["missing_candidates"]} == {"qwen"}
    assert r["assessment"]["vlm"]["B_proxy"] == 1
    assert r["assessment"]["vlm"]["uncertain_missing"] == 2
    assert "missing_scan" not in r["assessment"]["vlm"]
    assert score(s, source, **options)["cache_hit"] and len(s.requests) == 1
    assert s.calls == (["prelabel_detector"] if source == "detector" else [])
    summary = ds.summary(s.root, s.did, **LOCAL)
    row = summary["items"][0]["sources"][source]
    assert row["n_missing_candidates"] == 3 and row["missing_classes"] == ["truck"]
    assert summary["vlm_sessions"][0]["missing_source"] == "qwen"
    assert not row["draft_saved"]
    with pytest.raises(ds.AR.ReviewError, match="Duyệt riêng"):
        ace_suggestions.proposal(r, {}, ["car", "truck"])
    draft = ds.save_draft(
        s.root,
        s.did,
        s.iid,
        {
            "source": source,
            "route": "Hybrid",
            "result_id": r["result_id"],
            "selected_box_ids": [r["prediction"][0]["box_id"]],
            "added_candidate_ids": ["vlm:add:2"],
        },
    )
    assert draft["n_added"] == 1 and draft["n_sent"] == 2


@pytest.mark.parametrize("failure", [False, True])
def test_no_detector_fallback_or_reuse_of_cached_prelabels(setup, failure):
    s = setup
    score(s, "detector", prelabel_pipeline="yolo11s_vlm")
    assert s.calls == ["prelabel_detector"]
    s.calls.clear()
    if failure:
        s.transport.post = lambda *a, **kw: httpx.Response(200, json={"done": True, "done_reason": "length"})
    result = score(s)
    assert result["outcome"] == ("TECHNICAL_ERROR" if failure else "VLM_OK")
    assert result["missing_candidates"] == []
    assert not s.calls


def test_reject_legacy_scan_config(setup):
    s = setup
    s.cfg["profiles"]["local_4b"].update(scan_missing=True, schema_version="qwen-verdict-scan-v2")
    ds._write(s.path, s.cfg)
    assert not vc.status(s.root)["ready"]
    assert not s.calls


@pytest.mark.parametrize("source", ["annotation", "detector"])
def test_one_call_grouped_verdicts_and_candidates(setup, source):
    s = setup

    def answer(url, **kw):
        body = kw["json"]
        assert url == vc.URL["ollama"]
        s.requests.append(body)
        labels = json.loads(body["messages"][1]["content"])
        assert labels["labels"] == [[1, "car", 50, 100, 200, 500]]
        assert len(body["messages"][1]["images"]) == 1
        assert body["format"]["required"] == ["motorcycle", "car", "rider", "other", "keep", "issues"]
        return response(
            {
                "keep": [1],
                "issues": [],
                "car": [[50, 100, 200, 500], [620, 200, 810, 400]],
                "rider": [[400, 100, 500, 500], [410, 100, 500, 500]],
                "motorcycle": [[400, 100, 500, 500]],
                "other": [{"class_name": "traffic light", "box": [850, 50, 920, 100]}],
            }
        )

    s.transport.post = answer
    options = {"vlm_profile": "local_4b_deep"}
    if source == "detector":
        options["prelabel_pipeline"] = "yolo11s_vlm"
    result = score(s, source, **options)
    assert result["outcome"] == "VLM_OK"
    assert s.calls == (["prelabel_detector"] if source == "detector" else [])
    assert result["compute"]["attempts"] == 1
    assert result["decision"]["boxes"][0]["verdict"] == "KEEP"
    assert result["assessment"]["vlm"]["B_proxy"] == 0
    info = result["assessment"]["vlm"]["single_pass"]
    assert info["matched_or_duplicate"] == 2
    assert [m["class_name"] for m in result["missing_candidates"]] == [
        "motorcycle",
        "car",
        "rider",
        "traffic light",
    ]
    assert all(m["source"] == "qwen" and not m["certain"] for m in result["missing_candidates"])
    assert score(s, source, **options)["cache_hit"] and len(s.requests) == 1
    assert vc.status(s.root, "local_4b")["run"] != result["vlm_run"]
    assert vc.status(s.root, "local_4b_deep")["grouped_review"]


@pytest.mark.parametrize(
    "failure", ["truncated", "transport", "bad_coordinate", "unknown_id", "malformed", 429, 500]
)
def test_grouped_never_resends_on_error(setup, failure):
    s = setup

    def answer(url, **kw):
        s.requests.append(url)
        if failure == "truncated":
            return httpx.Response(200, json={"done": True, "done_reason": "length"})
        if failure == "transport":
            raise httpx.ConnectError("offline")
        if isinstance(failure, int):
            return httpx.Response(failure, json={})
        if failure == "malformed":
            return response({"objects": []})
        return response(
            {
                "keep": [1, 3] if failure == "unknown_id" else [1],
                "issues": [],
                "car": [],
                "motorcycle": [[1, 2, 100, 300]],
                "rider": [[10, 30, 1500, 60]] if failure == "bad_coordinate" else [],
                "other": [],
            }
        )

    s.transport.post = answer
    r = score(s, vlm_profile="local_4b_deep")
    assert len(s.requests) == 1 and not s.calls and not r["decision"]["route"]
    if failure in ("bad_coordinate", "unknown_id"):
        assert r["outcome"] == "VLM_PARTIAL"
        assert len(r["missing_candidates"]) == 1
    else:
        assert r["outcome"] == "TECHNICAL_ERROR" and not r["missing_candidates"]


@pytest.mark.parametrize("count,step,repeated", [(4, 10, 0), (5, 10, 5), (11, 10, 11), (6, 20, 0)])
def test_repeated_grounding_boxes(count, step, repeated):
    from autocvat.services import vlm_grounding

    raw_boxes = [{"label": "rider", "bbox_2d": [x, 100, x + 20, 150]} for x in range(0, count * step, step)]
    raw_boxes.append({"label": "rider", "bbox_2d": [400, 300, 460, 370]})
    validated = vlm_grounding.validate(
        {
            "motorcycle": [],
            "rider": [b["bbox_2d"] for b in raw_boxes],
            "car": [],
            "other": [],
            "keep": [],
            "issues": [],
        },
        [],
        ["car", "motorcycle", "rider", "truck"],
        1000,
        667,
    )
    assert validated["single_pass"]["repeated"] == repeated
    assert len(validated["missing"]) == count + 1 - repeated


@pytest.mark.parametrize("source", ["annotation", "detector"])
def test_local_scan_separate_ids_dedup_and_manual_draft(setup, monkeypatch, source):
    from autocvat.services import annotation_reference as detector

    s = setup
    active = vc.status(s.root, "local_4b_tiles")
    assert active["scan_missing"] and active["missing_source"] == "yolo11s"
    assert active["run"] != vc.status(s.root)["run"]
    calls = []

    def infer(info, pixels, **kw):
        calls.append(info["config"]["conf"])
        boxes = [{"class_name": "car", "xyxy": [10, 10, 40, 50]}]
        if source == "annotation" or calls[-1] < 0.25:
            boxes += [
                {"class_name": "truck", "xyxy": [11, 10, 40, 50]},
                {"class_name": "truck", "xyxy": [70, 10, 100, 50]},
                {"class_name": "truck", "xyxy": [71, 11, 100, 50]},
                {"class_name": "car", "xyxy": [130, 10, 170, 50]},
            ]
        return {"prediction": boxes, "model": {"name": "fixture", "checkpoint_sha256": info["sha256"]}}

    monkeypatch.setattr(detector, "run", infer)

    def answer(url, **kw):
        body = kw["json"]
        s.requests.append(body)
        # The proposed classes stay out of the request, so the model cannot just agree.
        assert json.loads(body["messages"][1]["content"]) == {"tiles": 3}
        fields = body["format"]["properties"]
        assert list(fields) == body["format"]["required"] == ["1", "2", "3"]
        assert fields["1"]["enum"][:2] == ["none", "pedestrian"]
        return response({"1": "car", "2": "truck", "3": "none"})

    s.transport.post = answer
    options = {"prelabel_pipeline": "yolo11s_vlm"} if source == "detector" else {}
    r = score(s, source, **TILES, **options)
    assert r["outcome"] == "VLM_OK"
    assert len(r["prediction"]) == 1 and len(r["missing_candidates"]) == 2
    assert [b["certain"] for b in r["missing_candidates"]] == [True, False]
    assert r["assessment"]["vlm"]["B_proxy"] == 1
    assert r["assessment"]["vlm"]["uncertain_missing"] == 1
    assert r["assessment"]["vlm"]["missing_scan"]["confirmed"] == 1
    assert r["assessment"]["vlm"]["missing_scan"]["sent"] == 2
    assert r["decision"]["boxes"][0]["verdict"] == "KEEP"
    assert score(s, source, **TILES, **options)["cache_hit"] and len(s.requests) == 1
    assert calls == ([0.25] if source == "annotation" else [0.25, 0.15])
    summary = ds.summary(s.root, s.did, **TILES)
    row = summary["items"][0]["sources"][source]
    assert row["n_missing_candidates"] == 2 and row["missing_classes"] == ["car", "truck"]
    assert summary["vlm_sessions"][0]["missing_source"] == "yolo11s"
    assert not row["draft_saved"]
    with pytest.raises(ds.AR.ReviewError, match="Duyệt riêng"):
        ace_suggestions.proposal(r, {}, ["car", "truck"])
    draft = ds.save_draft(
        s.root,
        s.did,
        s.iid,
        {
            "source": source,
            "route": "Hybrid",
            "result_id": r["result_id"],
            "selected_box_ids": [r["prediction"][0]["box_id"]],
            "added_candidate_ids": ["vlm:scan:3"],
        },
    )
    assert draft["n_added"] == 1 and draft["n_sent"] == 2


def test_local_scan_missing_checkpoint_warns(setup):
    s = setup
    (s.root / "public.pt").unlink()
    s.transport.post = lambda url, **kw: response({"1": "car"})
    r = score(s, **TILES)
    assert r["outcome"] == "VLM_PARTIAL"
    assert r["decision"]["route"] is None
    assert r["assessment"]["vlm"]["errors"] == ["missing_scan_unavailable"]
    assert r["decision"]["boxes"][0]["verdict"] == "KEEP"


def test_tile_review_never_trusts_or_edits_a_mismatch():
    boxes = [{"box_id": str(i), "class_name": "car", "xyxy": [i * 10, 0, i * 10 + 9, 20]} for i in range(8)]
    buf = io.BytesIO()
    Image.new("RGB", (200, 100)).save(buf, format="JPEG")
    replies = [["car", "truck", "none", "car", "car", "car"], None]

    def ask(sheet, count):
        names = replies.pop(0)
        if names is None:
            raise ds.AR.ReviewError(503, "VLM_INVALID_RESPONSE", "bad")
        return names

    out = review.review_tiles(buf.getvalue(), boxes, {}, [[1, 4]], ask)
    assert [b["verdict"] for b in out["boxes"]] == ["KEEP", *["UNCERTAIN"] * 3, "KEEP", "KEEP", *["UNCERTAIN"] * 2]
    assert [b["reason"] for b in out["boxes"][1:4]] == ["wrong_class", "blurred", "duplicate"]
    assert "truck" in out["boxes"][1]["evidence"]
    assert not any(b.get("suggested_edit") for b in out["boxes"])
    assert out["errors"] == ["tiles_unanswered"]
    # No usable answer at all is an error, not a reviewed image.
    replies = [None, None]
    with pytest.raises(ds.AR.ReviewError, match="không trả lời"):
        review.review_tiles(buf.getvalue(), boxes, {}, [], ask)


def test_candidate_bounds_untrusted_ids_and_coverage():
    from autocvat.services import vlm_missing as scan

    detections = [{"class_name": "rider", "xyxy": [i * 10, 0, i * 10 + 9, 20]} for i in range(20)]
    detections += [{"class_name": name, "xyxy": [0, 0, 9, 20]} for name in ("motorcycle", "unknown")]
    detections.append({"class_name": "rider", "xyxy": [-1, 0, 1, 1]})
    classes = ["rider", "motorcycle"]
    proposals = scan.propose(detections, [], classes, 200, 100)
    assert len(proposals) == 21
    rows = list(proposals.values())
    assert rows[1]["class_name"] == "motorcycle"
    buf = io.BytesIO()
    Image.new("RGB", (200, 100)).save(buf, format="JPEG")
    counts = []

    def ask(sheet, count):
        counts.append(count)
        with Image.open(io.BytesIO(sheet)) as image:
            assert image.size == (3 * scan.TILE, -(-count // 3) * scan.TILE)
        return ["rider"] * count

    out = review.review_tiles(buf.getvalue(), [], proposals, [], ask)
    assert counts == [6, 6, 4] and out["asked_missing"] == scan.LIMIT
    assert len(out["missing"]) == 21
    # The motorcycle was named differently.
    assert sum(c["certain"] for c in out["missing"]) == scan.LIMIT - 1
    assert sum(c["sent_to_qwen"] for c in out["missing"]) == scan.LIMIT
    for bad in ({}, {"1": "rider", "2": "rider"}, {"1": "unknown"}, ["rider"]):
        with pytest.raises(ValueError):
            schema.validate_tiles(bad, classes, 1)


def test_local_scan_keeps_regions_when_qwen_truncated(setup, monkeypatch):
    from autocvat.services import annotation_reference as detector

    s = setup
    monkeypatch.setattr(
        detector,
        "run",
        lambda *a, **kw: {
            "prediction": [{"class_name": "truck", "xyxy": [80, 10, 120, 50]}],
            "model": {"name": "fixture"},
        },
    )

    def truncated(url, **kw):
        s.requests.append(url)
        return httpx.Response(200, json={"done": True, "done_reason": "length"})

    s.transport.post = truncated
    result = score(s, **TILES)
    # A truncated local answer is not repeated.
    assert len(s.requests) == 1 and result["outcome"] == "TECHNICAL_ERROR"
    assert not result["missing_candidates"][0]["certain"]
    assert result["decision"]["route"] is None
    assert result["assessment"]["vlm"]["B_proxy"] is None
    summary = ds.summary(s.root, s.did, **TILES)
    assert summary["items"][0]["sources"]["annotation"]["missing_classes"] == ["truck"]
