"""Unit and integration tests for tools/build_split_v223.py (Steps 0.3–0.5)."""
from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from tools import build_split_v223
from tools.validate_pal_contract import check_schema, digest, load_json, load_rows


def _make_distinct_image(seed: int, width: int = 160, height: int = 120) -> np.ndarray:
    """Create a visually distinct structured BGR image so dHash and fast descriptors differ."""
    rng = np.random.default_rng(seed)
    img = np.zeros((height, width, 3), dtype=np.uint8)
    base_color = rng.integers(20, 235, size=3, dtype=np.uint8)
    img[:, :] = base_color
    for _ in range(8):
        x1 = int(rng.integers(0, width - 20))
        y1 = int(rng.integers(0, height - 20))
        x2 = int(rng.integers(x1 + 10, width))
        y2 = int(rng.integers(y1 + 10, height))
        color = tuple(int(c) for c in rng.integers(0, 255, size=3))
        cv2.rectangle(img, (x1, y1), (x2, y2), color, -1)
    noise = rng.integers(0, 40, size=(height, width, 3), dtype=np.uint8)
    return cv2.add(img, noise)


def _write_bdd2018_label(path: Path, name: str, video_name: str | None = None) -> None:
    payload = {
        "name": name,
        "frames": [
            {
                "objects": [
                    {
                        "category": "person",
                        "box2d": {"x1": 10.0, "y1": 15.0, "x2": 50.0, "y2": 80.0},
                        "attributes": {"occluded": False, "truncated": False},
                    },
                    {
                        "category": "bike",
                        "box2d": {"x1": 60.0, "y1": 20.0, "x2": 120.0, "y2": 90.0},
                    },
                    {
                        "category": "lane",
                        "box2d": {"x1": 0.0, "y1": 0.0, "x2": 100.0, "y2": 10.0},
                    },
                    {
                        "category": "car",
                        "box2d": {"x1": 100.0, "y1": 50.0, "x2": 100.0, "y2": 80.0},
                    },
                ]
            }
        ],
    }
    if video_name is not None:
        payload["videoName"] = video_name
    path.write_text(json.dumps(payload), encoding="utf-8")


class BuildSplitV223Tests(unittest.TestCase):
    def test_grouped_split_bdd_prefix_and_leakage_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_root = root / "bdd_root"
            train_img_dir = data_root / "images" / "100k" / "train"
            train_lbl_dir = data_root / "labels" / "100k" / "train"
            val_img_dir = data_root / "images" / "100k" / "val"
            val_lbl_dir = data_root / "labels" / "100k" / "val"
            for d in (train_img_dir, train_lbl_dir, val_img_dir, val_lbl_dir):
                d.mkdir(parents=True, exist_ok=True)

            # 12 distinct BDD-named train images
            for i in range(12):
                img_id = f"1000{i:04x}-abcd{i:04x}"
                img = _make_distinct_image(1000 + i * 17)
                cv2.imwrite(str(train_img_dir / f"{img_id}.png"), img)
                _write_bdd2018_label(train_lbl_dir / f"{img_id}.json", img_id)

            # Cross-source BDD session prefix collision (same 8-hex prefix 'deadbeef' in train & val)
            cv2.imwrite(str(train_img_dir / "deadbeef-00000001.png"), _make_distinct_image(9901))
            _write_bdd2018_label(train_lbl_dir / "deadbeef-00000001.json", "deadbeef-00000001")
            cv2.imwrite(str(val_img_dir / "deadbeef-00000002.png"), _make_distinct_image(9902))
            _write_bdd2018_label(val_lbl_dir / "deadbeef-00000002.json", "deadbeef-00000002")

            # 9 distinct BDD-named val images + 3 images sharing BDD prefix 'a1b2c3d4'
            for i in range(9):
                img_id = f"2000{i:04x}-efgh{i:04x}"
                img = _make_distinct_image(5000 + i * 29)
                cv2.imwrite(str(val_img_dir / f"{img_id}.png"), img)
                _write_bdd2018_label(val_lbl_dir / f"{img_id}.json", img_id)

            for k in range(3):
                img_id = f"a1b2c3d4-0000000{k}"
                img = _make_distinct_image(7000 + k * 53)
                cv2.imwrite(str(val_img_dir / f"{img_id}.png"), img)
                _write_bdd2018_label(val_lbl_dir / f"{img_id}.json", img_id)

            out_dir = root / "out_v223"
            leakage_path = root / "leakage.json"

            rc = build_split_v223.main(
                [
                    "--data-root", str(data_root),
                    "--out-dir", str(out_dir),
                    "--leakage-report", str(leakage_path),
                    "--pool-size", "10",
                    "--init-labeled", "3",
                    "--calib-size", "4",
                    "--test-size", "6",
                    "--seed", "31",
                    "--dhash-thresh", "6",
                ]
            )
            self.assertEqual(rc, 0)

            manifest_path = out_dir / "split_manifest.jsonl"
            manifest_sha = digest(manifest_path)

            leakage = load_json(leakage_path)
            self.assertTrue(leakage["passed"])
            self.assertEqual(leakage["group_leakage_count"], 0)
            self.assertEqual(leakage["base_group_leakage_count"], 0)
            self.assertEqual(leakage["cross_split_duplicate_count"], 0)
            self.assertEqual(leakage["split_manifest_sha256"], manifest_sha)
            self.assertEqual(leakage["embedding_backend"], "fast_descriptor")
            ndc = leakage["near_duplicate_check"]
            self.assertTrue(ndc["passed"])
            self.assertEqual(ndc["dhash_images_checked"], 20)
            self.assertEqual(ndc["embedding_images_checked"], 20)
            self.assertEqual(ndc["dhash_hamming_threshold"], 6)

            groups = load_json(out_dir / "groups.json")
            self.assertEqual(len(groups["excluded_cross_source_groups"]), 1)

            rows = load_rows(manifest_path)
            by_id = {r["image_id"]: r for r in rows}
            # Cross-source BDD prefix excluded
            self.assertNotIn("deadbeef-00000001", by_id)
            self.assertNotIn("deadbeef-00000002", by_id)

            # All 3 images with prefix a1b2c3d4 must stay together (all in same split or all absent)
            trio = [f"a1b2c3d4-0000000{k}" for k in range(3)]
            present = [tid for tid in trio if tid in by_id]
            self.assertIn(len(present), (0, 3))
            if len(present) == 3:
                self.assertEqual(len({by_id[tid]["group_id"] for tid in trio}), 1)
                self.assertEqual(len({by_id[tid]["split"] for tid in trio}), 1)
                self.assertTrue(all(by_id[tid]["extensions"]["base_group"] == "a1b2c3d4" for tid in trio))

            pool_rows = [r for r in rows if r["split"] == "pool"]
            calib_rows = [r for r in rows if r["split"] == "calib"]
            test_rows = [r for r in rows if r["split"] == "test"]
            # Exact target counts (never overshoot)
            self.assertEqual(len(pool_rows), 10)
            self.assertEqual(len(calib_rows), 4)
            self.assertEqual(len(test_rows), 6)
            self.assertEqual(sum(1 for r in pool_rows if r["labeled_round"] == 1), 3)
            self.assertTrue(all(r["labeled_round"] is None for r in calib_rows + test_rows))

            # Validate schemas, base_group extension, and GT conversion
            for row in rows:
                check_schema(row, "s3_split", row["image_id"])
                self.assertIn("base_group", row["extensions"])
                self.assertEqual(row["extensions"]["base_group_source"], "bdd_session_prefix")
                gt_file = data_root / row["gt_path"]
                self.assertEqual(digest(gt_file), row["gt_sha256"])
                gt = load_json(gt_file)
                check_schema(gt, "ground_truth", row["image_id"])
                classes = [b["class_name"] for b in gt["boxes"]]
                self.assertEqual(classes, ["pedestrian", "bicycle"])

            lock = load_json(out_dir / "test.lock.json")
            self.assertEqual(lock["test_count"], 6)
            self.assertEqual(lock["n_test_images"], 6)
            self.assertEqual(lock["split_manifest_sha256"], manifest_sha)
            expected_ids_sha = hashlib.sha256(
                ("\n".join(sorted(r["image_id"] for r in test_rows)) + "\n").encode("utf-8")
            ).hexdigest()
            self.assertEqual(lock["test_ids_sha256"], expected_ids_sha)


if __name__ == "__main__":
    unittest.main()
