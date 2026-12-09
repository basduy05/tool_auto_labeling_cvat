"""ACE P4: lock + evaluator on FAKE GT generated here (never the real Test GT)."""
import hashlib
import importlib.util
import json
import random
from pathlib import Path

import pytest

from m31_core.ace import review_hints as RH
from m31_core.ace.common import sha256_file, sha256_ids
from m31_core.pal import lius as L

ROOT = Path(__file__).resolve().parents[1]
CLASSES = ("car", "truck", "pedestrian")
CKPT = "ab" * 32
IDENT = {"run_id": "fake_r5", "round_id": 5, "weights_sha256": CKPT}


def _tool(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write_jsonl(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


@pytest.fixture()
def world(tmp_path):
    rng = random.Random(7)
    gt_root = tmp_path / "gt_root"
    s3, s1 = [], []
    for i in range(60):
        iid = f"t{i:03d}"
        n_obj = rng.randint(0, 8)
        gts, preds = [], []
        for j in range(n_obj):
            x, y = rng.randint(0, 1100), rng.randint(0, 600)
            cls = rng.choice(CLASSES)
            gts.append({"gt_id": f"{iid}:g{j}", "class_name": cls, "xyxy": [x, y, x + 80, y + 60]})
            if rng.random() < 0.7:                                    # detected (maybe shifted / relabelled)
                dx = rng.choice([0, 0, 25])
                c2 = cls if rng.random() < 0.85 else rng.choice(CLASSES)
                preds.append({"box_id": f"{iid}:d{j}", "class_name": c2, "xyxy": [x + dx, y, x + 80 + dx, y + 60],
                              "conf": round(rng.uniform(0.4, 0.99), 3), "pre_nms_count": rng.randint(1, 9)})
        for k in range(rng.randint(0, 3)):                            # spurious
            x, y = rng.randint(0, 1100), rng.randint(0, 600)
            preds.append({"box_id": f"{iid}:f{k}", "class_name": rng.choice(CLASSES),
                          "xyxy": [x, y, x + 40, y + 40], "conf": round(rng.uniform(0.05, 0.5), 3),
                          "pre_nms_count": rng.randint(1, 4)})
        gt = {"schema_version": "m31.pal.ground_truth.v1", "image_id": iid, "is_fixture": True,
              "image_width": 1280, "image_height": 720, "boxes": gts}
        p = gt_root / "gt" / f"{iid}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(gt), encoding="utf-8")
        s3.append({"image_id": iid, "split": "test", "labeled_round": None, "group_id": f"grp{i // 3}",
                   "image_width": 1280, "image_height": 720, "gt_path": f"gt/{iid}.json",
                   "gt_sha256": hashlib.sha256(p.read_bytes()).hexdigest()})
        s1.append({**IDENT, "image_id": iid, "image_width": 1280, "image_height": 720,
                   "pre_nms_method": "ultralytics_pre_nms", "boxes": preds})
    s3.append({"image_id": "pool1", "split": "pool", "labeled_round": None, "group_id": "gp",
               "image_width": 1280, "image_height": 720})
    s1.append({**IDENT, "image_id": "pool1", "image_width": 1280, "image_height": 720,
               "pre_nms_method": "ultralytics_pre_nms", "boxes": []})
    _write_jsonl(tmp_path / "s3.jsonl", s3)
    _write_jsonl(tmp_path / "s1.jsonl", s1)
    labelled = [({"box_id": f"x{i}", "class_name": c, "xyxy": [0, 0, 9, 9], "conf": (i % 100) / 100,
                  "pre_nms_count": 1 + i % 7}, int((i % 100) > 40)) for i in range(300) for c in CLASSES]
    model = L.fit_clc(labelled, L.FEATURE_MODE_COUNT_CONF, 5)
    clc = tmp_path / "clc.json"
    clc.write_text(json.dumps({"estimator_id": model.estimator_id, **model.export_params()}), encoding="utf-8")
    policy = {"schema_version": RH.POLICY_SCHEMA, "round_id": 5, "estimator_id": model.estimator_id,
              "clc_params_sha256": sha256_file(clc), "checkpoint_sha256": CKPT, "effort_validated": False,
              "effort": {"thresholds": {"t50": 0.5, "t85": 1.5}}, "bfull_high_threshold": 6.0,
              "review_hint_rules": {"params": {"t_fp": 0.4, "t_dup": 0.8, "t_cc": 0.8, "t_ar": 3.0,
                                               "edge_p_tp": 0.7}, "aspect_stats": {}},
              "weak_class_rule": {"n_min_pool": 200, "n_min_labelled": 30, "ratio_to_median": 1.5,
                                  "min_abs_diff": 0.05}}
    policy["policy_id"] = RH.policy_id_of(policy)
    (tmp_path / "policy.json").write_text(json.dumps(policy), encoding="utf-8")
    (tmp_path / "inputs.json").write_text(json.dumps({
        "checkpoint_sha256": CKPT, "files": {"predictions.jsonl": sha256_file(tmp_path / "s1.jsonl"),
                                             "split_manifest.jsonl": sha256_file(tmp_path / "s3.jsonl")}}),
        encoding="utf-8")
    test_ids = sorted(r["image_id"] for r in s3 if r["split"] == "test")
    (tmp_path / "test.lock.json").write_text(json.dumps({
        "test_ids_sha256": sha256_ids(test_ids), "entries": [{"image_id": i} for i in test_ids]}), encoding="utf-8")
    ps = _tool("pal_score")
    assert ps.main([str(tmp_path / "s1.jsonl"), "--clc-params", str(clc), "--out", str(tmp_path / "base.jsonl")]) == 0
    assert ps.main([str(tmp_path / "s1.jsonl"), "--clc-params", str(clc), "--policy", str(tmp_path / "policy.json"),
                    "--out", str(tmp_path / "scores.jsonl")]) == 0
    lock = tmp_path / "out" / "ace_lock.json"
    argv = ["--inputs", str(tmp_path / "inputs.json"), "--policy", str(tmp_path / "policy.json"),
            "--clc-params", str(clc), "--s1", str(tmp_path / "s1.jsonl"), "--split-manifest", str(tmp_path / "s3.jsonl"),
            "--baseline", str(tmp_path / "base.jsonl"), "--scores", str(tmp_path / "scores.jsonl"),
            "--test-lock", str(tmp_path / "test.lock.json"), "--out", str(lock)]
    assert _tool("ace_lock").main(argv) == 0
    return tmp_path, gt_root, lock


def test_eval_runs_and_logs_only_test_gt(world):
    tmp, gt_root, lock = world
    out = tmp / "out" / "test_eval.json"
    assert _tool("ace_eval").main(["--lock", str(lock), "--test-gt-root", str(gt_root), "--out", str(out),
                                   "--figures-dir", str(tmp / "out")]) == 0
    res = json.loads(out.read_text(encoding="utf-8"))
    assert res["n_test_images"] == 60 and res["test_status"] == "evaluated"
    q = res["q11"]
    assert set(q) >= {"rho", "p", "n", "rho_ci", "q11_passed", "q11_robust"}
    assert q["q11_robust"] in (True, False) and len(q["rho_ci"]) == 2
    assert res["spearman"]["effort_score"]["B_full"]["ci95_group"] is not None
    assert {"p@50", "p@100", "base_rate", "threshold"} <= set(res["precision_at_k"])
    assert res["precision_at_k"]["threshold"] == 6.0
    assert res["p_tp_calibration"]["brier_p_tp"] is not None
    assert set(res["review_hints_vs_ops"]) == set(RH.BOX_HINT_TYPES) | {"suspected_missed"}
    assert sum(v["n"] for v in res["routing_table"].values()) == 60
    log = (tmp / "out" / "test_gt_access.log").read_text(encoding="utf-8").splitlines()
    ids = [l.split("\t")[0] for l in log if not l.startswith("#")]
    assert len(ids) == 60 and all(i.startswith("t") for i in ids)   # pool1 never opened
    assert (tmp / "out" / "fig_effort_vs_bfull.png").exists()


@pytest.mark.parametrize("victim", ["scores.jsonl", "policy.json", "s3.jsonl", "scores.jsonl.meta.json",
                                    "test.lock.json"])
def test_tampered_lock_inputs_refused_before_gt(world, victim):
    tmp, gt_root, lock = world
    with open(tmp / victim, "a", encoding="utf-8") as fh:
        fh.write("\n")
    out = tmp / "out" / "test_eval.json"
    assert _tool("ace_eval").main(["--lock", str(lock), "--test-gt-root", str(gt_root), "--out", str(out)]) == 2
    assert not (tmp / "out" / "test_gt_access.log").exists() and not out.exists()


def test_bad_gt_file_fails(world):
    tmp, gt_root, lock = world
    p = gt_root / "gt" / "t005.json"
    p.write_text(p.read_text(encoding="utf-8") + " ", encoding="utf-8")
    assert _tool("ace_eval").main(["--lock", str(lock), "--test-gt-root", str(gt_root),
                                   "--out", str(tmp / "out" / "e.json")]) == 1


def test_q11_logic():
    ev = _tool("ace_eval")
    assert ev.q11({"rho": 0.6, "p": 1e-5, "n": 100, "ci95_group": [0.52, 0.7]})["q11_robust"] is True
    r = ev.q11({"rho": 0.6, "p": 1e-5, "n": 100, "ci95_group": [0.4, 0.7]})
    assert r["q11_passed"] and r["q11_robust"] is False and "chưa vững" in r["verdict"]
    r = ev.q11({"rho": 0.6, "p": 1e-5, "n": 100, "ci95_group": None})
    assert r["q11_robust"] == "not_run" and r["rho_ci"] is None
    assert not ev.q11({"rho": 0.45, "p": 1e-5, "n": 100, "ci95_group": None})["q11_passed"]


def _lock_argv(tmp, out, **over):
    a = {"--inputs": tmp / "inputs.json", "--policy": tmp / "policy.json", "--clc-params": tmp / "clc.json",
         "--s1": tmp / "s1.jsonl", "--split-manifest": tmp / "s3.jsonl", "--baseline": tmp / "base.jsonl",
         "--scores": tmp / "scores.jsonl", "--test-lock": tmp / "test.lock.json", "--out": out}
    a.update(over)
    return [str(x) for kv in a.items() for x in kv]


def test_lock_refuses_scores_from_an_older_s1(world):
    """Review P1: S1 confidences changed after scoring; the old scores must not be lockable."""
    tmp, gt_root, lock = world
    rows = [json.loads(l) for l in (tmp / "s1.jsonl").read_text(encoding="utf-8").splitlines()]
    for r in rows:
        for b in r["boxes"]:
            b["conf"] = round(1 - b["conf"], 3)
    _write_jsonl(tmp / "s1.jsonl", rows)
    inputs = json.loads((tmp / "inputs.json").read_text(encoding="utf-8"))
    inputs["files"]["predictions.jsonl"] = sha256_file(tmp / "s1.jsonl")   # even a consistent inputs.json
    (tmp / "inputs.json").write_text(json.dumps(inputs), encoding="utf-8")
    assert _tool("ace_lock").main(_lock_argv(tmp, tmp / "lock2.json")) == 1
    assert not (tmp / "lock2.json").exists()


def test_lock_refuses_a_made_up_or_foreign_test_lock(world):
    tmp, gt_root, lock = world
    assert _tool("ace_lock").main(_lock_argv(tmp, tmp / "l.json") + ["--original-test-lock-sha256", "f" * 64]) == 1
    other = tmp / "other.lock.json"
    other.write_text(json.dumps({"test_ids_sha256": "0" * 64, "entries": [{"image_id": "t000"}]}), encoding="utf-8")
    assert _tool("ace_lock").main(_lock_argv(tmp, tmp / "l.json", **{"--test-lock": other})) == 1


def test_box_ids_repeated_across_images_do_not_collide():
    """Review P2: two images both with box0; each hint must be judged against its own image's op."""
    ev = _tool("ace_eval")
    from m31_core.ace.common import box_kind_map
    bfull = [{"image_id": "a", "box_ops": [{"box_id": "box0", "kind": "delete"}]},
             {"image_id": "b", "box_ops": [{"box_id": "box0", "kind": "TP"}]}]
    hinted = {"boxes": [{"box_id": "box0", "class_name": "car",
                         "review_hints": [{"type": "suspected_spurious", "reason": "x", "score": 0.9}]}],
              "region_hints": []}
    clean = {"boxes": [{"box_id": "box0", "class_name": "car", "review_hints": []}], "region_hints": []}
    res = ev.hint_vs_ops([("a", hinted), ("b", clean)], box_kind_map(bfull), {"a": 0, "b": 0})
    assert res["suspected_spurious"]["precision"] == 1.0 and res["suspected_spurious"]["recall"] == 1.0
    with pytest.raises(ValueError):
        box_kind_map(bfull + [{"image_id": "a", "box_ops": [{"box_id": "box0", "kind": "TP"}]}])
    r1 = {"image_id": "a", "image_width": 1280, "image_height": 720,
          "boxes": [{"box_id": "box0", "class_name": "car", "xyxy": [0, 0, 50, 50], "conf": 0.2}]}
    r2 = dict(r1, image_id="b")
    geos = [RH.ImageGeometry(r1, {"box0": 0.1}), RH.ImageGeometry(r2, {"box0": 0.95})]
    params = {"t_fp": 0.4, "t_dup": 0.8, "t_cc": 0.8, "t_ar": 3.0, "edge_p_tp": 0.7}
    conf = RH.hint_confusion(geos, box_kind_map(bfull), params, {}, types=["suspected_spurious"])
    assert conf["suspected_spurious"]["tp"] == 1 and conf["suspected_spurious"]["fp"] == 0
    with pytest.raises(ValueError):
        RH.ImageGeometry(dict(r1, boxes=r1["boxes"] * 2), {})
