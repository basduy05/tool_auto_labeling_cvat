"""tools/pack_p4_handoff.py: pack the real builder output and verify it like P2 would."""
from __future__ import annotations

import importlib.util
import json
import zipfile
from pathlib import Path

import cv2
import pytest

from tools import build_split_v223, pack_p4_handoff

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("_bs_tests", ROOT / "tests" / "test_build_split_v223.py")
_bs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_bs)


@pytest.fixture()
def built(tmp_path):
    data_root = tmp_path / "bdd"
    for split, n, base in (("train", 16, 0xA0000000), ("val", 20, 0xC0000000)):
        img_dir = data_root / "images" / "100k" / split
        lbl_dir = data_root / "labels" / "100k" / split
        img_dir.mkdir(parents=True)
        lbl_dir.mkdir(parents=True)
        for i in range(n):
            image_id = f"{base + i:08x}-{i:08x}"
            cv2.imwrite(str(img_dir / f"{image_id}.jpg"), _bs._make_distinct_image(base % 997 + i * 37))
            _bs._write_bdd2018_label(lbl_dir / f"{image_id}.json", image_id, video_name=image_id)
    out = tmp_path / "out"
    rc = build_split_v223.main([
        "--data-root", str(data_root), "--out-dir", str(out), "--leakage-report", str(out / "leakage.json"),
        "--pool-size", "12", "--init-labeled", "3", "--calib-size", "5", "--test-size", "6",
    ])
    assert rc == 0
    (out / "provenance.md").write_text("# provenance (test)\n", encoding="utf-8")
    return data_root, out


def _pack_argv(data_root, out, dest, *extra):
    return ["pack", "--data-root", str(data_root), "--manifest", str(out / "split_manifest.jsonl"),
            "--lock", str(out / "test.lock.json"), "--leakage", str(out / "leakage.json"),
            "--provenance", str(out / "provenance.md"), "--groups", str(out / "groups.json"),
            "--out", str(dest), "--init-labeled", "3", *extra]


def test_pack_builder_output_passes_and_ships_only_allowed_gt(built, tmp_path):
    data_root, out = built
    dest = tmp_path / "P4_to_P2"
    assert pack_p4_handoff.main(_pack_argv(data_root, out, dest, "--zip")) == 0
    rows = [json.loads(l) for l in (dest / "split_manifest.jsonl").read_text(encoding="utf-8").splitlines()]
    shipped = {r["image_id"] for r in rows if (dest / r["gt_path"]).is_file()}
    allowed = {r["image_id"] for r in rows if r["split"] == "calib" or r["labeled_round"] == 1}
    assert shipped == allowed and len(allowed) == 5 + 3
    assert (dest / "split_manifest.jsonl").read_bytes() == (out / "split_manifest.jsonl").read_bytes()
    with zipfile.ZipFile(tmp_path / "P4_to_P2.zip") as zf:
        tops = {n.split("/")[0] for n in zf.namelist()}
    assert tops == {"P4_to_P2"}  # one root folder


def test_verify_flags_first_handoff_shape(built, tmp_path):
    """Old-format lock/leakage (no P2 keys) and missing GT must fail, not pass."""
    _, out = built
    dest = tmp_path / "old"
    dest.mkdir()
    for f in ("split_manifest.jsonl", "provenance.md"):
        (dest / f).write_bytes((out / f).read_bytes())
    lock = json.loads((out / "test.lock.json").read_text(encoding="utf-8"))
    for k in ("test_count", "test_ids_sha256"):
        lock.pop(k)
    (dest / "test.lock.json").write_text(json.dumps(lock), encoding="utf-8")
    leak = json.loads((out / "leakage.json").read_text(encoding="utf-8"))
    leak.pop("near_duplicate_check")
    leak.pop("split_manifest_sha256")
    (dest / "leakage.json").write_text(json.dumps(leak), encoding="utf-8")
    rep = pack_p4_handoff.verify(dest, init_labeled=3)
    failed = {c["name"] for c in rep["checks"] if not c["ok"]}
    assert not rep["passed"]
    assert {"lock_has_p2_keys", "leakage_has_p2_keys", "near_duplicate_coverage",
            "gt_present_for_calib_and_round1"} <= failed
    assert "bdd_session_prefix_single_split" not in failed


def test_verify_catches_session_prefix_across_splits(built, tmp_path):
    data_root, out = built
    dest = tmp_path / "pk"
    assert pack_p4_handoff.main(_pack_argv(data_root, out, dest)) == 0
    rows = [json.loads(l) for l in (dest / "split_manifest.jsonl").read_text(encoding="utf-8").splitlines()]
    test_row = next(r for r in rows if r["split"] == "test")
    calib_row = next(r for r in rows if r["split"] == "calib")
    calib_row["image_id"] = test_row["image_id"].split("-")[0] + "-ffffffff"
    calib_row["image_path"] = f"images/100k/val/{calib_row['image_id']}.jpg"
    (dest / "split_manifest.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    failed = {c["name"] for c in pack_p4_handoff.verify(dest, init_labeled=3)["checks"] if not c["ok"]}
    assert "bdd_session_prefix_single_split" in failed
