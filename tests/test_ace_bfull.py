"""ACE P1: verified GT loading, pure T-04 edit ops, ace_bfull CLI (no Test branch)."""
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

from m31_core.ace import edit_ops, gt_io

ROOT = Path(__file__).resolve().parents[1]


def _cli(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def pred(box_id, cls, xyxy, conf=0.9, cnt=3):
    return {"box_id": box_id, "class_name": cls, "xyxy": list(map(float, xyxy)), "conf": conf,
            "pre_nms_count": cnt}


def gtb(gt_id, cls, xyxy, ignore=None):
    b = {"gt_id": gt_id, "class_name": cls, "xyxy": list(map(float, xyxy))}
    if ignore is not None:
        b["ignore"] = ignore
    return b


def gt_record(image_id, boxes, w=1280, h=720):
    return {"schema_version": "m31.pal.ground_truth.v1", "image_id": image_id, "is_fixture": True,
            "image_width": w, "image_height": h, "boxes": boxes}


def s1(image_id, boxes):
    return {"image_id": image_id, "boxes": boxes}


def write_gt(root: Path, rec) -> dict:
    rel = f"gt/{rec['image_id']}.json"
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rec), encoding="utf-8")
    return {"gt_path": rel, "gt_sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def s3_row(image_id, split, labeled_round=None, **extra):
    return {"image_id": image_id, "split": split, "labeled_round": labeled_round, "group_id": "g_" + image_id,
            "image_width": 1280, "image_height": 720, **extra}


# ---------------------------------------------------------------- edit ops
def test_all_operation_kinds_and_bfull():
    gt = gt_record("a", [gtb("g_tp", "car", (0, 0, 100, 100)), gtb("g_add", "car", (500, 0, 600, 100)),
                         gtb("g_rel", "truck", (0, 200, 100, 300)), gtb("g_res", "bus", (200, 200, 300, 300)),
                         gtb("g_both", "rider", (400, 200, 500, 300))])
    p = s1("a", [pred("p_tp", "car", (0, 0, 100, 100)), pred("p_del", "car", (1000, 400, 1050, 450)),
                 pred("p_rel", "car", (0, 200, 100, 280)),          # IoU 0.8, other class -> relabel
                 pred("p_res", "bus", (200, 200, 300, 260)),        # IoU 0.6, same class  -> resize
                 pred("p_both", "pedestrian", (400, 200, 500, 260))])  # IoU 0.6, other class -> both
    out = edit_ops.edit_ops_for_image(p, gt)
    kinds = {b["box_id"]: b["kind"] for b in out["box_ops"]}
    assert kinds == {"p_tp": "TP", "p_del": "delete", "p_rel": "relabel", "p_res": "resize", "p_both": "both"}
    assert out["B_full"] == 1 + 1 + 1 + 1 + 2 == 6
    assert out["B_add"] == 1 and out["B_visible"] == 5
    assert [m["gt_id"] for m in out["missed"]] == ["g_add"]
    rel = next(b for b in out["box_ops"] if b["box_id"] == "p_both")
    assert rel["gt_class"] == "rider" and rel["xyxy"] == [400.0, 200.0, 500.0, 260.0]


def test_image_without_detections_is_all_add():
    gt = gt_record("e", [gtb(f"g{i}", "car", (i * 100, 0, i * 100 + 50, 50)) for i in range(3)])
    out = edit_ops.edit_ops_for_image(s1("e", []), gt)
    assert out["B_full"] == 3 and out["B_add"] == 3 and out["n_pred"] == 0 and out["box_ops"] == []


def test_ignore_region_is_not_counted():
    gt = gt_record("i", [gtb("g_ign", "car", (0, 0, 200, 200), ignore=True)])
    out = edit_ops.edit_ops_for_image(s1("i", [pred("p", "car", (10, 10, 60, 60))]), gt)
    assert out["box_ops"][0]["kind"] == "ignore" and out["B_full"] == 0


def test_invalid_geometry_needs_adjudication():
    gt = gt_record("v", [gtb("g", "car", (0, 0, 100, 100))])
    out = edit_ops.edit_ops_for_image(s1("v", [pred("p_bad", "car", (50, 50, 50, 90)),
                                                pred("p_ok", "car", (0, 0, 100, 100))]), gt)
    assert out["needs_adjudication"] is True
    assert {b["box_id"]: b["kind"] for b in out["box_ops"]} == {"p_bad": "invalid_geometry", "p_ok": "TP"}


def test_image_id_mismatch_raises():
    with pytest.raises(ValueError):
        edit_ops.edit_ops_for_image(s1("x", []), gt_record("y", []))


# ---------------------------------------------------------------- verified GT
@pytest.fixture()
def gt_root(tmp_path):
    return tmp_path


def test_load_verified_gt_ok_and_all_failures(gt_root):
    rec = gt_record("c1", [gtb("g", "car", (0, 0, 10, 10))])
    row = s3_row("c1", "calib", **write_gt(gt_root, rec))
    assert gt_io.load_verified_gt(row, gt_root, "calib")["image_id"] == "c1"
    bad = [
        dict(row, gt_sha256="0" * 64),                    # sha mismatch
        dict(row, image_width=640),                       # size mismatch
        dict(row, gt_path="../c1.json"),                  # path traversal
        dict(row, gt_path="C:/abs/c1.json"),              # absolute path
        dict(row, split="test"),                          # split mismatch (expected calib)
    ]
    for r in bad:
        with pytest.raises(gt_io.GTVerificationError):
            gt_io.load_verified_gt(r, gt_root, "calib")
    other = gt_record("zz", [])
    row2 = s3_row("c2", "calib", **write_gt(gt_root, other))  # file says image_id zz
    with pytest.raises(gt_io.GTVerificationError):
        gt_io.load_verified_gt(row2, gt_root, "calib")
    broken = dict(gt_record("c3", []), boxes=[{"gt_id": "g", "xyxy": [0, 0, 1], "class_name": "car"}])
    row3 = s3_row("c3", "calib", **write_gt(gt_root, broken))
    with pytest.raises(gt_io.GTVerificationError):
        gt_io.load_verified_gt(row3, gt_root, "calib")   # schema


def test_L_scope_respects_round(gt_root):
    rec = gt_record("p1", [])
    row = s3_row("p1", "pool", labeled_round=3, **write_gt(gt_root, rec))
    assert gt_io.load_verified_gt(row, gt_root, "L", round_id=3)
    for r, rid in ((row, 2), (dict(row, labeled_round=None), 5)):
        with pytest.raises(gt_io.GTVerificationError):
            gt_io.load_verified_gt(r, gt_root, "L", round_id=rid)


# ---------------------------------------------------------------- CLI
def _mini(tmp_path):
    root = tmp_path / "data"
    s3 = [s3_row("cal1", "calib", **write_gt(root, gt_record("cal1", [gtb("g", "car", (0, 0, 100, 100))]))),
          s3_row("lab1", "pool", labeled_round=1, **write_gt(root, gt_record("lab1", []))),
          s3_row("unl1", "pool"), s3_row("tst1", "test")]  # no GT files for pool-unlabeled / test
    (tmp_path / "s3.jsonl").write_text("".join(json.dumps(r) + "\n" for r in s3), encoding="utf-8")
    recs = [s1("cal1", [pred("b1", "car", (0, 0, 100, 100))]), s1("lab1", [pred("b2", "car", (5, 5, 50, 50))]),
            s1("unl1", []), s1("tst1", [])]
    (tmp_path / "s1.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")
    return root


def test_cli_calib_and_L_never_touch_other_gt(tmp_path):
    root = _mini(tmp_path)
    cli = _cli("ace_bfull")
    for which, expect in (("calib", 0), ("L", 1)):
        out = tmp_path / f"{which}.jsonl"
        assert cli.main([str(tmp_path / "s1.jsonl"), "--gt-root", str(root), "--split-manifest",
                         str(tmp_path / "s3.jsonl"), "--round", "1", "--set", which, "--out", str(out)]) == 0
        rows = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines()]
        assert len(rows) == 1 and rows[0]["B_full"] == expect
        assert json.loads(Path(str(out) + ".meta.json").read_text(encoding="utf-8"))["n_images"] == 1


@pytest.mark.parametrize("which", ["test", "pool", "all", "Test"])
def test_cli_refuses_test_and_other_sets(tmp_path, which):
    root = _mini(tmp_path)
    assert _cli("ace_bfull").main([str(tmp_path / "s1.jsonl"), "--gt-root", str(root), "--split-manifest",
                                   str(tmp_path / "s3.jsonl"), "--round", "1", "--set", which,
                                   "--out", str(tmp_path / "o.jsonl")]) == 2
    assert not (tmp_path / "o.jsonl").exists()
