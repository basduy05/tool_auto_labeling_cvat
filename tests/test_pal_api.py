"""/m31/pal/select and /m31/pal/score via FastAPI TestClient on the PAL contract fixture."""
from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import server
from m31_core.pal import lius as L

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "pal_v223"


def _rows(path: Path):
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("AUTOCVAT_PAL_ROOTS", str(tmp_path))
    return TestClient(server.app)


@pytest.fixture()
def selected(client, tmp_path):
    pytest.importorskip("jsonschema")
    reply = client.post("/m31/pal/select", json={"bundle": str(FIXTURE), "out": str(tmp_path / "run"),
                                                 "budget": 3, "validate": True})
    assert reply.status_code == 200, reply.text
    return reply.json()


def test_select_matches_cli_and_contract(selected, tmp_path):
    assert selected["validation"]["status"] == "passed"
    split = {r["image_id"]: r for r in _rows(FIXTURE / "split_manifest.jsonl")}
    unlabeled = {i for i, r in split.items() if r["split"] == "pool" and r["labeled_round"] is None}
    assert selected["n_selected"] == 3 and set(selected["selected"]) <= unlabeled
    assert selected["next_labeled_round"] == selected["source_round_id"] + 1
    assert selected["selection"]["selected_ids"] == selected["selected"]
    assert selected["fit_scope"]["clc_and_feature_scaling"] == "labeled_pool"
    spec = importlib.util.spec_from_file_location("pal_select_cli", ROOT / "tools" / "pal_select.py")
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    assert cli.main([str(FIXTURE), "--out", str(tmp_path / "cli"), "--budget", "3"]) == 0
    for name in ("assessments.jsonl", "selection.json", "pal_report.json", "clc_params.json"):
        assert (tmp_path / "run" / name).read_bytes() == (tmp_path / "cli" / name).read_bytes(), name


@pytest.mark.parametrize("body, status, code", [
    ({"bundle": "C:/Windows"}, 403, "PAL_PATH_NOT_ALLOWED"),
    ({"bundle": str(FIXTURE), "budget": 0}, 422, "PAL_BAD_PARAM"),
    ({"bundle": str(FIXTURE), "budget": "3"}, 422, "PAL_BAD_PARAM"),
    ({"bundle": str(FIXTURE), "out": str(FIXTURE / "x")}, 422, "PAL_OUT_IN_BUNDLE"),
    ({"bundle": str(FIXTURE), "round_id": 2}, 422, "PAL_CONTRACT_ERROR"),
    ({"bundle": str(ROOT / "tests")}, 422, "PAL_NOT_A_BUNDLE"),
])
def test_select_rejects_bad_requests(client, tmp_path, body, status, code):
    body = dict(body)
    body.setdefault("out", str(tmp_path / "o"))
    reply = client.post("/m31/pal/select", json=body)
    assert reply.status_code == status, reply.text
    assert reply.json()["detail"]["error_code"] == code


def test_select_refuses_non_empty_out(client, tmp_path):
    (tmp_path / "busy").mkdir()
    (tmp_path / "busy" / "keep.txt").write_text("x", encoding="utf-8")
    reply = client.post("/m31/pal/select", json={"bundle": str(FIXTURE), "out": str(tmp_path / "busy")})
    assert reply.status_code == 409 and (tmp_path / "busy" / "keep.txt").exists()


def test_score_equals_s2_row(client, selected):
    s2 = {r["image_id"]: r for r in _rows(Path(selected["files"]["assessments.jsonl"]))}
    s1 = _rows(FIXTURE / "predictions.jsonl")
    checked = 0
    for rec in s1:
        row = s2[rec["image_id"]]
        reply = client.post("/m31/pal/score", json={"run_dir": selected["out"], "record": rec})
        assert reply.status_code == 200, reply.text
        got = reply.json()
        assert got["assessment_status"] == row["assessment_status"]
        assert got["estimator_id"] == selected["estimator_id"]
        if row["assessment_status"] != "ok":
            assert got["difficulty"] is None and got["quality_score"] is None
            continue
        for key in ("difficulty", "quality_score", "expected_fp"):
            assert got[key] == pytest.approx(row[key]) if row[key] is not None else got[key] is None
        assert [b["p_tp"] for b in got["boxes"]] == pytest.approx([b["p_tp"] for b in row["boxes"]])
        checked += 1
    assert checked >= 10


def test_score_rejects_gt_and_bad_boxes(client, selected):
    rec = next(r for r in _rows(FIXTURE / "predictions.jsonl") if r["boxes"])
    url = "/m31/pal/score"
    bad = copy.deepcopy(rec)
    bad["gt_boxes"] = []
    assert client.post(url, json={"run_dir": selected["out"], "record": bad}).status_code == 400
    bad = copy.deepcopy(rec)
    bad["boxes"][0]["conf"] = 1.5
    reply = client.post(url, json={"run_dir": selected["out"], "record": bad})
    assert reply.status_code == 422 and reply.json()["detail"]["error_code"] == "PAL_BAD_RECORD"
    bad = copy.deepcopy(rec)
    bad["boxes"].append(copy.deepcopy(bad["boxes"][0]))
    assert client.post(url, json={"run_dir": selected["out"], "record": bad}).status_code == 422
    assert client.post(url, json={"run_dir": "C:/Windows", "record": rec}).status_code == 403


def test_score_missing_pre_nms_count_is_unavailable(client, selected):
    if selected["feature_mode"] != L.FEATURE_MODE_COUNT_CONF:
        pytest.skip("fixture model is conf-only")
    rec = copy.deepcopy(next(r for r in _rows(FIXTURE / "predictions.jsonl") if r["boxes"]))
    rec["boxes"][0]["pre_nms_count"] = None
    got = client.post("/m31/pal/score", json={"run_dir": selected["out"], "record": rec}).json()
    assert got["assessment_status"] == "unavailable" and got["difficulty"] is None and got["boxes"] == []


def test_score_empty_image_and_tampered_params(client, selected, tmp_path):
    reply = client.post("/m31/pal/score", json={"run_dir": selected["out"],
                                                "record": {"image_id": "empty", "boxes": []}})
    got = reply.json()
    assert got["difficulty"] is None and got["quality_score"] is None and got["expected_fp"] == 0.0
    params = json.loads(Path(selected["files"]["clc_params.json"]).read_text(encoding="utf-8"))
    assert L.CLCModel.from_params(params).estimator_id == params["estimator_id"]
    params["pooled"]["intercept"] += 1.0
    (tmp_path / "tampered.json").write_text(json.dumps(params), encoding="utf-8")
    reply = client.post("/m31/pal/score", json={"clc_params": str(tmp_path / "tampered.json"),
                                                "record": {"image_id": "x", "boxes": []}})
    assert reply.status_code == 422 and reply.json()["detail"]["error_code"] == "PAL_BAD_CLC_PARAMS"
