"""tools/pal_score.py: S1 + clc_params.json -> scores identical to pal_select's S2 rows."""
import copy
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "pal_v223"


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _rows(path):
    return [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]


@pytest.fixture()
def run_dir(tmp_path):
    out = tmp_path / "sel"
    assert _load("pal_select").main([str(FIXTURE), "--out", str(out), "--budget", "3", "--no-embeddings"]) == 0
    return out


def test_scores_equal_s2_rows(run_dir, tmp_path):
    out = tmp_path / "scores.jsonl"
    assert _load("pal_score").main([str(FIXTURE / "predictions.jsonl"), "--clc-params",
                                    str(run_dir / "clc_params.json"), "--out", str(out)]) == 0
    s2 = {r["image_id"]: r for r in _rows(run_dir / "assessments.jsonl")}
    scores = _rows(out)
    assert [r["image_id"] for r in scores] == [r["image_id"] for r in _rows(FIXTURE / "predictions.jsonl")]
    for r in scores:
        row = s2[r["image_id"]]
        assert r["assessment_status"] == row["assessment_status"]
        for k in ("difficulty", "quality_score", "expected_fp"):
            assert (r[k] is None and row[k] is None) or r[k] == pytest.approx(row[k])
        if row["assessment_status"] == "ok":
            assert [b["p_tp"] for b in r["boxes"]] == pytest.approx([b["p_tp"] for b in row["boxes"]])
            assert [b["box_id"] for b in r["boxes"]] == [b["box_id"] for b in row["boxes"]]
    meta = json.loads(Path(str(out) + ".meta.json").read_text(encoding="utf-8"))
    assert meta["n_images"] == len(scores)
    assert meta["estimator_id"] == json.loads((run_dir / "clc_params.json").read_text())["estimator_id"]


def test_split_filter_and_injected_boxes(run_dir, tmp_path):
    split = _rows(FIXTURE / "split_manifest.jsonl")
    test_ids = {r["image_id"] for r in split if r["split"] == "test"}
    s1 = [r for r in _rows(FIXTURE / "predictions.jsonl")]
    injected = copy.deepcopy(s1)
    target = next(r for r in injected if r["image_id"] in test_ids and r["boxes"]
                  and all(b["pre_nms_count"] is not None for b in r["boxes"]))
    fake = dict(target["boxes"][0], box_id="inj_fp_0", conf=0.31, pre_nms_count=1)
    target["boxes"].append(fake)
    src = tmp_path / "injected.jsonl"
    src.write_text("".join(json.dumps(r) + "\n" for r in injected), encoding="utf-8")
    out = tmp_path / "inj_scores.jsonl"
    argv = [str(src), "--clc-params", str(run_dir / "clc_params.json"), "--out", str(out),
            "--split-manifest", str(FIXTURE / "split_manifest.jsonl"), "--split", "test"]
    assert _load("pal_score").main(argv) == 0
    rows = {r["image_id"]: r for r in _rows(out)}
    assert set(rows) == test_ids
    assert "inj_fp_0" in [b["box_id"] for b in rows[target["image_id"]]["boxes"]]
    # a box without pre_nms_count under a count_conf model -> whole image unavailable
    fake["pre_nms_count"] = None
    src.write_text("".join(json.dumps(r) + "\n" for r in injected), encoding="utf-8")
    assert _load("pal_score").main(argv) == 0
    row = {r["image_id"]: r for r in _rows(out)}[target["image_id"]]
    params = json.loads((run_dir / "clc_params.json").read_text())
    if params["feature_mode"] == "count_conf":
        assert row["assessment_status"] == "unavailable" and row["quality_score"] is None
        assert _load("pal_score").main(argv + ["--fail-on-unavailable"]) == 1


def test_refuses_gt_and_tampered_model(run_dir, tmp_path, capsys):
    rec = copy.deepcopy(_rows(FIXTURE / "predictions.jsonl")[3])
    rec["gt_boxes"] = []
    src = tmp_path / "bad.jsonl"
    src.write_text(json.dumps(rec) + "\n", encoding="utf-8")
    assert _load("pal_score").main([str(src), "--clc-params", str(run_dir / "clc_params.json"),
                                    "--out", str(tmp_path / "o.jsonl")]) == 2
    params = json.loads((run_dir / "clc_params.json").read_text())
    params["pooled"]["intercept"] += 1
    (tmp_path / "t.json").write_text(json.dumps(params), encoding="utf-8")
    assert _load("pal_score").main([str(FIXTURE / "predictions.jsonl"), "--clc-params",
                                    str(tmp_path / "t.json"), "--out", str(tmp_path / "o2.jsonl")]) == 1
    assert "estimator_id" in capsys.readouterr().err
