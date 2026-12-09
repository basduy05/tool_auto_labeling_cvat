"""Unit tests for tools/pack_p4_handoff.py."""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

import cv2

from tests.test_build_split_v223 import _make_distinct_image, _write_bdd2018_label
from tools import build_split_v223, pack_p4_handoff


class PackP4HandoffTests(unittest.TestCase):
    def test_pack_and_verify_roundtrip_and_forbidden_gt_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_root = root / "bdd_root"
            train_img_dir = data_root / "images" / "100k" / "train"
            train_lbl_dir = data_root / "labels" / "100k" / "train"
            val_img_dir = data_root / "images" / "100k" / "val"
            val_lbl_dir = data_root / "labels" / "100k" / "val"
            for d in (train_img_dir, train_lbl_dir, val_img_dir, val_lbl_dir):
                d.mkdir(parents=True, exist_ok=True)

            for i in range(12):
                img_id = f"1000{i:04x}-abcd{i:04x}"
                cv2.imwrite(str(train_img_dir / f"{img_id}.png"), _make_distinct_image(1000 + i * 17))
                _write_bdd2018_label(train_lbl_dir / f"{img_id}.json", img_id)
            for i in range(12):
                img_id = f"2000{i:04x}-efgh{i:04x}"
                cv2.imwrite(str(val_img_dir / f"{img_id}.png"), _make_distinct_image(5000 + i * 29))
                _write_bdd2018_label(val_lbl_dir / f"{img_id}.json", img_id)

            out_v223 = root / "v223"
            leakage_path = root / "leakage.json"
            prov_path = root / "provenance.md"
            prov_path.write_text("# Provenance\n", encoding="utf-8")

            rc = build_split_v223.main(
                [
                    "--data-root", str(data_root),
                    "--out-dir", str(out_v223),
                    "--leakage-report", str(leakage_path),
                    "--pool-size", "10",
                    "--init-labeled", "3",
                    "--calib-size", "4",
                    "--test-size", "6",
                    "--seed", "31",
                ]
            )
            self.assertEqual(rc, 0)

            pkg_dir = root / "dist" / "P4_to_P2"
            rc_pack = pack_p4_handoff.main(
                [
                    "pack",
                    "--data-root", str(data_root),
                    "--manifest", str(out_v223 / "split_manifest.jsonl"),
                    "--lock", str(out_v223 / "test.lock.json"),
                    "--leakage", str(leakage_path),
                    "--provenance", str(prov_path),
                    "--groups", str(out_v223 / "groups.json"),
                    "--out", str(pkg_dir),
                    "--zip",
                ]
            )
            self.assertEqual(rc_pack, 0)
            self.assertTrue(pkg_dir.with_suffix(".zip").is_file())
            self.assertTrue((pkg_dir / "handoff_verify.json").is_file())

            # Only 4 calib + 3 round-1 pool = 7 GT files copied
            gt_files = list((pkg_dir / "pal_v223_gt").glob("*.json"))
            self.assertEqual(len(gt_files), 7)

            # Injecting a forbidden Test GT must cause verify to FAIL
            test_gt = next(p for p in (data_root / "pal_v223_gt").glob("*.json") if p.name not in {g.name for g in gt_files})
            shutil.copy2(test_gt, pkg_dir / "pal_v223_gt" / test_gt.name)
            rc_fail = pack_p4_handoff.main(["verify", str(pkg_dir)])
            self.assertEqual(rc_fail, 1)


if __name__ == "__main__":
    unittest.main()
