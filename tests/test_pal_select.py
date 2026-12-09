"""Tests for m31_core.pal.{budget,guide,selector} and tools/pal_select.py (P3)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import numpy as np
import pytest

from m31_core.pal import budget as B
from m31_core.pal import guide as G

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "pal_v223"


def _cli():
    spec = importlib.util.spec_from_file_location("pal_select", ROOT / "tools" / "pal_select.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------- budget ----------------
def test_rarity_hand_example():
    n_l = {"car": 700, "pedestrian": 250, "rider": 50}
    n_u = {"car": 15000, "pedestrian": 4500, "rider": 500}
    r = B.class_rarity(n_l, n_u)
    assert r["car"] == pytest.approx(0.275)
    assert r["pedestrian"] == pytest.approx(0.7625)
    assert r["rider"] == pytest.approx(0.9625)
    b = B.allocate_budget(r, 250, {"car": 10**6, "pedestrian": 10**6, "rider": 10**6})
    assert sum(b.values()) == 250 and b == {"car": 35, "pedestrian": 95, "rider": 120}  # largest remainder: .375 > .3125


def test_budget_cap_redistributes_leftover():
    r = {"car": 0.275, "pedestrian": 0.7625, "rider": 0.9625}
    b = B.allocate_budget(r, 250, {"car": 10**6, "pedestrian": 10**6, "rider": 40})
    assert b["rider"] == 40 and sum(b.values()) == 250
    assert b["pedestrian"] > b["car"]


def test_budget_never_exceeds_supply_and_zero_classes():
    r = {"car": 0.3, "train": 1.0}
    b = B.allocate_budget(r, 250, {"car": 5, "train": 0})
    assert b == {"car": 5, "train": 0}
    assert B.allocate_budget(r, 0, {"car": 5, "train": 3}) == {"car": 0, "train": 0}


def test_rarity_empty_labeled_side():
    r = B.class_rarity({"car": 0, "bus": 0}, {"car": 3, "bus": 1})
    assert r["car"] == pytest.approx(1 - 0.5 * 0.75) and r["bus"] == pytest.approx(1 - 0.5 * 0.25)


# ---------------- guide ----------------
def test_rcsp_duplicate_embedding_penalised():
    e = np.eye(3)
    vec = {"a": e[0], "b": e[0], "c": e[1]}
    sp = G.rcsp(["a", "b", "c"], vec)
    assert sp == {"a": 1.0, "b": 0.0, "c": 1.0}
    assert G.rcsp(["a", "x"], vec)["x"] is None


def test_cwie_rcdi_minmax():
    rarity = {"car": 0.2, "bus": 0.9}
    rec = {"boxes": [{"class_name": "car", "conf": 0.5}, {"class_name": "bus", "conf": 0.5}]}
    assert G.cwie(rec, rarity) == pytest.approx(1.1 * np.log(2))
    assert G.rcdi(rec, rarity) == pytest.approx(1.1)
    assert G.cwie({"boxes": []}, rarity) == 0.0
    mm = G.minmax_zero({"a": 2.0, "b": 1.0, "c": 0.0})
    assert mm == {"a": 1.0, "b": 0.5, "c": 0.0}
    assert G.minmax_zero({"a": 0.0}) == {"a": 0.0}


def test_novelty_range():
    ref = np.eye(2)
    assert G.novelty(np.array([1.0, 0.0]), ref) == pytest.approx(0.0)
    assert G.novelty(np.array([-1.0, 0.0]), ref) == pytest.approx(1.0)
    assert G.novelty(None, ref) is None and G.novelty(np.array([1.0, 0.0]), None) is None


# ---------------- CLI end-to-end on the contract fixture ----------------
@pytest.mark.parametrize("extra", [[], ["--no-embeddings"], ["--conf-only"], ["--budget", "50"]])
def test_cli_fixture_passes_contract_validator(tmp_path, extra):
    pytest.importorskip("jsonschema")
    argv = [str(FIXTURE), "--out", str(tmp_path / "out"), "--budget", "3", "--validate"] + extra
    mod = _cli()
    assert mod.main(argv) == 0
    sel = json.loads((tmp_path / "out" / "pal_report.json").read_text(encoding="utf-8"))
    p2 = json.loads((tmp_path / "out" / "selection.json").read_text(encoding="utf-8"))
    rows = [json.loads(l) for l in (tmp_path / "out" / "assessments.jsonl").read_text(encoding="utf-8").splitlines()]
    split = {json.loads(l)["image_id"]: json.loads(l) for l in (FIXTURE / "split_manifest.jsonl").read_text(encoding="utf-8").splitlines()}
    assert len(rows) == 20
    budget = 50 if "--budget" in extra else 3
    unlabeled = [i for i, r in split.items() if r["split"] == "pool" and r["labeled_round"] is None]
    assert sel["n_selected"] == min(budget, len(unlabeled))
    assert set(sel["selected"]) <= set(unlabeled)  # never select labeled / calib / test
    trains = {r["image_id"] for r in rows if "train" in r["decision"]}
    assert trains == set(sel["selected"])
    for r in rows:
        assert "gt" not in json.dumps(r).lower().replace("length", "")  # no GT keys leak into S2
    # P2 selection format + hashes; CLC / L statistics fitted on the labeled pool only
    L_ids = {i for i, r in split.items() if r["split"] == "pool" and r["labeled_round"] is not None}
    assert p2["schema_version"] == "m31.p2.selection.v1" and p2["method"] == "pal"
    assert p2["round_id"] == sel["source_round_id"] + 1 == sel["next_labeled_round"]
    assert p2["selected_ids"] == sel["selected"]
    assert set(p2["labeled_ids"]) == L_ids | set(p2["selected_ids"])
    raw = (FIXTURE / "split_manifest.jsonl").read_bytes()
    import hashlib
    assert p2["split_manifest_sha256"] == hashlib.sha256(raw).hexdigest() == sel["split_manifest_sha256"]
    manifest = json.loads((FIXTURE / "contract_manifest.json").read_text(encoding="utf-8"))
    assert p2["source_model_sha256"] == manifest["weights_sha256"] == sel["checkpoint_sha256"]
    assert sel["fit_scope"]["n_fit_images"] == len(L_ids)
    assert sel["fit_scope"]["calib"] == "held_out_calibration_check_only"


def test_cli_refuses_to_write_into_bundle(capsys):
    assert _cli().main([str(FIXTURE), "--out", str(FIXTURE)]) == 1
    assert "must not be the bundle" in capsys.readouterr().err


def test_cli_deterministic(tmp_path):
    mod = _cli()
    for k in ("a", "b"):
        assert mod.main([str(FIXTURE), "--out", str(tmp_path / k), "--budget", "3"]) == 0
    a = (tmp_path / "a" / "assessments.jsonl").read_bytes()
    assert a == (tmp_path / "b" / "assessments.jsonl").read_bytes()


def test_cli_validate_never_needs_test_or_unlabeled_gt(tmp_path):
    """Real handoffs ship GT for Calib + labeled pool only: --validate must pass without the rest."""
    pytest.importorskip("jsonschema")
    import shutil

    bundle = tmp_path / "bundle"
    shutil.copytree(FIXTURE, bundle)
    rows = [json.loads(l) for l in (bundle / "split_manifest.jsonl").read_text(encoding="utf-8").splitlines()]
    removed = 0
    for r in rows:
        if not (r["split"] == "calib" or r["labeled_round"] is not None):
            (bundle / r["gt_path"]).unlink()
            removed += 1
    assert removed > 0
    out = tmp_path / "out"
    assert _cli().main([str(bundle), "--out", str(out), "--budget", "3", "--validate"]) == 0
    with pytest.raises(Exception):  # the full-scope validator would need the deleted GT
        import importlib.util as iu
        spec = iu.spec_from_file_location("vpc", ROOT / "tools" / "validate_pal_contract.py")
        vpc = iu.module_from_spec(spec)
        spec.loader.exec_module(vpc)
        vpc.validate_bundle(bundle, gt_scope="all")


def test_calib_gt_never_changes_the_fit(tmp_path):
    """CLC is fitted on L only: editing Calib GT keeps estimator_id; editing L GT changes it."""
    import shutil

    def estimator(bundle):
        out = tmp_path / ("o_" + bundle.name)
        assert _cli().main([str(bundle), "--out", str(out), "--budget", "3", "--no-embeddings"]) == 0
        return json.loads((out / "clc_params.json").read_text(encoding="utf-8"))["estimator_id"]

    rows = [json.loads(l) for l in (FIXTURE / "split_manifest.jsonl").read_text(encoding="utf-8").splitlines()]

    def blank_gt(name, pick):
        b = tmp_path / name
        shutil.copytree(FIXTURE, b)
        for r in rows:
            if pick(r):
                gt = json.loads((b / r["gt_path"]).read_text(encoding="utf-8"))
                gt["boxes"] = []
                (b / r["gt_path"]).write_text(json.dumps(gt), encoding="utf-8")
        return b

    base = estimator(FIXTURE)
    assert estimator(blank_gt("calib_blank", lambda r: r["split"] == "calib")) == base
    assert estimator(blank_gt("L_blank", lambda r: r["split"] == "pool" and r["labeled_round"])) != base


def test_original_split_manifest_hash_recorded_and_checked(tmp_path):
    rows = [json.loads(l) for l in (FIXTURE / "split_manifest.jsonl").read_text(encoding="utf-8").splitlines()
            if l.strip()]
    original = [dict(r, labeled_round=None) if r["split"] == "pool" and r["labeled_round"] else r for r in rows]
    orig_path = tmp_path / "s3_original.jsonl"
    orig_path.write_text("".join(json.dumps(r) + "\n" for r in original), encoding="utf-8")
    out = tmp_path / "o"
    assert _cli().main([str(FIXTURE), "--out", str(out), "--budget", "3", "--no-embeddings",
                        "--original-split-manifest", str(orig_path)]) == 0
    import hashlib
    want = hashlib.sha256(orig_path.read_bytes()).hexdigest()
    sel = json.loads((out / "selection.json").read_text(encoding="utf-8"))
    rep = json.loads((out / "pal_report.json").read_text(encoding="utf-8"))
    assert sel["original_split_manifest_sha256"] == rep["original_split_manifest_sha256"] == want
    assert sel["split_manifest_sha256"] != want
    # a different split for one image -> refused
    bad = [dict(r) for r in rows]
    bad[0]["split"] = "test" if bad[0]["split"] != "test" else "pool"
    orig_path.write_text("".join(json.dumps(r) + "\n" for r in bad), encoding="utf-8")
    assert _cli().main([str(FIXTURE), "--out", str(tmp_path / "o2"), "--budget", "3", "--no-embeddings",
                        "--original-split-manifest", str(orig_path)]) == 1


def test_no_selection_final_round(tmp_path):
    out = tmp_path / "final"
    assert _cli().main([str(FIXTURE), "--out", str(out), "--no-embeddings", "--no-selection", "--validate"]) == 0
    assert not (out / "selection.json").exists()
    rows = [json.loads(l) for l in (out / "assessments.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    assert rows and all(r["decision"] == ["review"] and r["priority_level"] is None and r["pal_score"] is None
                        for r in rows)
    rep = json.loads((out / "pal_report.json").read_text(encoding="utf-8"))
    fit = json.loads((out / "fit_ids.json").read_text(encoding="utf-8"))
    assert rep["mode"] == "final_no_selection" and rep["n_selected"] == 0 and rep["next_labeled_round"] is None
    assert len(fit["clc_fit_ids"]) == rep["fit_scope"]["n_fit_images"]
    assert not set(fit["clc_fit_ids"]) & set(fit["calib_holdout_ids"])
