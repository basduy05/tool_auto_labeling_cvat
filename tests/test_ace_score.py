"""ACE P3: pal_score --policy adds exactly one `ace` key; without it output is unchanged."""
import importlib.util
import json
import subprocess
from pathlib import Path

import jsonschema
import pytest

from m31_core.ace import review_hints as RH
from m31_core.ace.common import sha256_file
from m31_core.pal import lius as L

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "m31/schema/ace_v1/score.schema.json").read_text(encoding="utf-8"))


def _tool(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CKPT = "ab" * 32
IDENT = {"run_id": "fake_r5", "round_id": 5, "weights_sha256": CKPT}


def box(bid, cls, xyxy, conf=0.9, cnt=3):
    return {"box_id": bid, "class_name": cls, "xyxy": list(map(float, xyxy)), "conf": conf, "pre_nms_count": cnt}


@pytest.fixture()
def setup(tmp_path):
    labelled = []
    for i in range(400):
        conf = (i % 100) / 100
        for cls in ("car", "truck", "person"):
            labelled.append((box(f"{cls}{i}", cls, (0, 0, 10, 10), conf, 1 + i % 7), int(conf > 0.45 or i % 9 == 0)))
    model = L.fit_clc(labelled, L.FEATURE_MODE_COUNT_CONF, 5)
    clc = tmp_path / "clc.json"
    clc.write_text(json.dumps({"estimator_id": model.estimator_id, **model.export_params()}), encoding="utf-8")
    s1 = [
        {**IDENT, "image_id": "empty", "image_width": 1280, "image_height": 720, "pre_nms_method": "ultralytics_pre_nms", "boxes": []},
        {**IDENT, "image_id": "conflict", "image_width": 1280, "image_height": 720, "pre_nms_method": "ultralytics_pre_nms",
         "boxes": [box("c:a", "car", (100, 100, 200, 200), 0.9), box("c:b", "truck", (100, 100, 200, 185), 0.8)]},
        {**IDENT, "image_id": "dup", "image_width": 1280, "image_height": 720, "pre_nms_method": "ultralytics_pre_nms",
         "boxes": [box("d:hi", "person", (500, 100, 540, 200), 0.95),
                   box("d:lo", "person", (500, 100, 540, 190), 0.6),
                   box("d:fp", "car", (800, 300, 860, 340), 0.05)]},
    ]
    s1_path = tmp_path / "s1.jsonl"
    s1_path.write_text("".join(json.dumps(r) + "\n" for r in s1), encoding="utf-8")
    policy = {"schema_version": RH.POLICY_SCHEMA, "round_id": 5, "estimator_id": model.estimator_id,
              "clc_params_sha256": sha256_file(clc), "checkpoint_sha256": CKPT, "effort_validated": False,
              "effort": {"thresholds": {"t50": 0.5, "t85": 1.0}},
              "review_hint_rules": {"params": {"t_fp": 0.4, "t_dup": 0.8, "t_cc": 0.8, "t_ar": 3.0,
                                               "edge_p_tp": 0.7}, "aspect_stats": {}}}
    policy["policy_id"] = RH.policy_id_of(policy)
    pol_path = tmp_path / "policy.json"
    pol_path.write_text(json.dumps(policy), encoding="utf-8")
    return tmp_path, s1_path, clc, pol_path


def _run(s1, clc, out, policy=None):
    argv = [str(s1), "--clc-params", str(clc), "--out", str(out)]
    return _tool("pal_score").main(argv + (["--policy", str(policy)] if policy else []))


def _rows(p):
    return [json.loads(x) for x in Path(p).read_text(encoding="utf-8").splitlines()]


def test_policy_adds_only_ace_and_is_schema_valid(setup):
    tmp, s1, clc, pol = setup
    assert _run(s1, clc, tmp / "base.jsonl") == 0
    assert _run(s1, clc, tmp / "ace.jsonl", pol) == 0
    base, ace = _rows(tmp / "base.jsonl"), _rows(tmp / "ace.jsonl")
    for b, a in zip(base, ace):
        block = a.pop("ace")
        assert a == b
        jsonschema.Draft202012Validator(SCHEMA).validate(block)
    meta = json.loads((tmp / "ace.jsonl.meta.json").read_text(encoding="utf-8"))
    assert meta["policy_id"] == json.loads(pol.read_text())["policy_id"] and sum(meta["route_proxy_counts"].values()) == 3
    assert "policy_id" not in json.loads((tmp / "base.jsonl.meta.json").read_text(encoding="utf-8"))


def test_hint_cases(setup):
    tmp, s1, clc, pol = setup
    assert _run(s1, clc, tmp / "ace.jsonl", pol) == 0
    by = {r["image_id"]: r["ace"] for r in _rows(tmp / "ace.jsonl")}
    assert by["empty"]["route_proxy"] == "Manual" and by["empty"]["region_hints"][0]["type"] == "suspected_missed"
    types = {b["box_id"]: {h["type"] for h in b["review_hints"]} for r in by.values() for b in r["boxes"]}
    assert "class_conflict" in types["c:a"] and "class_conflict" in types["c:b"]
    comp = {b["box_id"]: b.get("competing_class") for b in by["conflict"]["boxes"]}
    assert comp == {"c:a": "truck", "c:b": "car"}
    assert "suspected_duplicate" in types["d:lo"] and "suspected_duplicate" not in types["d:hi"]
    assert "suspected_spurious" in types["d:fp"]
    for r in by.values():
        assert r["decision"] == ["review"] and r["effort_validated"] is False
        scores = [max(h["score"] for b in r["boxes"] if b["box_id"] == bid for h in b["review_hints"])
                  for bid in r["review_boxes"]]
        assert scores == sorted(scores, reverse=True)


def test_tampered_or_mismatched_policy_exit_1(setup):
    tmp, s1, clc, pol = setup
    p = json.loads(pol.read_text())
    p["effort"]["thresholds"]["t50"] = 0.1          # numbers edited, policy_id left as is
    bad = tmp / "bad.json"
    bad.write_text(json.dumps(p), encoding="utf-8")
    assert _run(s1, clc, tmp / "x.jsonl", bad) == 1
    p = json.loads(pol.read_text())
    p["clc_params_sha256"] = "0" * 64
    p["policy_id"] = RH.policy_id_of(p)              # consistent id, but wrong CLC
    bad.write_text(json.dumps(p), encoding="utf-8")
    assert _run(s1, clc, tmp / "y.jsonl", bad) == 1


def test_pal_v1_schema_untouched():
    r = subprocess.run(["git", "diff", "--quiet", "--", "m31/schema/pal_v1"], cwd=ROOT)
    assert r.returncode == 0


def _rewrite_s1(s1, **change):
    rows = _rows(s1)
    for r in rows:
        r.update(change)
    s1.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_s1_from_another_round_or_checkpoint_is_refused(setup):
    """Review P1: policy for round 5, S1 claiming round 99 / another checkpoint must not be scored."""
    tmp, s1, clc, pol = setup
    _rewrite_s1(s1, round_id=99, weights_sha256="cd" * 32)
    assert _run(s1, clc, tmp / "ace.jsonl", pol) == 1
    assert _run(s1, clc, tmp / "base.jsonl") == 1          # round 99 != CLC round 5, even without policy
    assert not (tmp / "ace.jsonl").exists()
    _rewrite_s1(s1, round_id=5, weights_sha256="cd" * 32)  # right round, wrong checkpoint
    assert _run(s1, clc, tmp / "ace.jsonl", pol) == 1


def test_s1_mixing_checkpoints_is_refused(setup):
    tmp, s1, clc, pol = setup
    rows = _rows(s1)
    rows[-1]["weights_sha256"] = "cd" * 32
    s1.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    assert _run(s1, clc, tmp / "base.jsonl") == 1
