"""Unit and integration tests for tools/build_split_v223.py (Steps 0.3–0.5)."""
from __future__ import annotations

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
    # Random color gradient + geometric patches
    base_color = rng.integers(20, 235, size=3, dtype=np.uint8)
    img[:, :] = base_color
    for _ in range(8):
        x1 = int(rng.integers(0, width - 20))
        y1 = int(rng.integers(0, height - 20))
        x2 = int(rng.integers(x1 + 10, width))
        y2 = int(rng.integers(y1 + 10, height))
        color = tuple(int(c) for c in rng.integers(0, 255, size=3))
        cv2.rectangle(img, (x1, y1), (x2, y2), color, -1)
    # Add fine random noise so gradients are unique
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
    def test_grouped_split_and_leakage_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_root = root / "bdd_root"
            train_img_dir = data_root / "images" / "100k" / "train"
            train_lbl_dir = data_root / "labels" / "100k" / "train"
            val_img_dir = data_root / "images" / "100k" / "val"
            val_lbl_dir = data_root / "labels" / "100k" / "val"
            for d in (train_img_dir, train_lbl_dir, val_img_dir, val_lbl_dir):
                d.mkdir(parents=True, exist_ok=True)

            # 12 distinct train images + 1 image duplicated into val (cross-source collision)
            for i in range(12):
                img_id = f"tr{i:04d}-abcd{i:04d}"
                img = _make_distinct_image(1000 + i * 17)
                cv2.imwrite(str(train_img_dir / f"{img_id}.png"), img)
                _write_bdd2018_label(train_lbl_dir / f"{img_id}.json", img_id, video_name=f"vid_tr_{i}")

            # Cross-source exact duplicate (must be excluded from final splits)
            dup_img = _make_distinct_image(9999)
            cv2.imwrite(str(train_img_dir / "cross_tr-0001.png"), dup_img)
            _write_bdd2018_label(train_lbl_dir / "cross_tr-0001.json", "cross_tr-0001", video_name="vid_cross_tr")
            cv2.imwrite(str(val_img_dir / "cross_va-0001.png"), dup_img)
            _write_bdd2018_label(val_lbl_dir / "cross_va-0001.json", "cross_va-0001", video_name="vid_cross_va")

            # 10 distinct val images + 1 near-duplicate pair in val (differs by 1 pixel)
            for i in range(10):
                img_id = f"va{i:04d}-efgh{i:04d}"
                img = _make_distinct_image(5000 + i * 29)
                cv2.imwrite(str(val_img_dir / f"{img_id}.png"), img)
                _write_bdd2018_label(val_lbl_dir / f"{img_id}.json", img_id, video_name=f"vid_va_{i}")

            near_a = _make_distinct_image(7777)
            near_b = near_a.copy()
            near_b[0, 0] = (int(near_b[0, 0, 0]) ^ 1, int(near_b[0, 0, 1]), int(near_b[0, 0, 2]))
            cv2.imwrite(str(val_img_dir / "near_a-0001.png"), near_a)
            _write_bdd2018_label(val_lbl_dir / "near_a-0001.json", "near_a-0001", video_name="vid_near_a")
            cv2.imwrite(str(val_img_dir / "near_b-0002.png"), near_b)
            _write_bdd2018_label(val_lbl_dir / "near_b-0002.json", "near_b-0002", video_name="vid_near_b")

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

            leakage = load_json(leakage_path)
            self.assertTrue(leakage["passed"])
            self.assertEqual(leakage["group_leakage_count"], 0)
            self.assertEqual(leakage["cross_split_duplicate_count"], 0)

            groups = load_json(out_dir / "groups.json")
            self.assertEqual(len(groups["excluded_cross_source_groups"]), 1)

            rows = load_rows(out_dir / "split_manifest.jsonl")
            by_id = {r["image_id"]: r for r in rows}
            self.assertNotIn("cross_tr-0001", by_id)
            self.assertNotIn("cross_va-0001", by_id)

            # If near-duplicate pair was selected, both must share the same group_id and split
            if "near_a-0001" in by_id or "near_b-0002" in by_id:
                self.assertIn("near_a-0001", by_id)
                self.assertIn("near_b-0002", by_id)
                self.assertEqual(by_id["near_a-0001"]["group_id"], by_id["near_b-0002"]["group_id"])
                self.assertEqual(by_id["near_a-0001"]["split"], by_id["near_b-0002"]["split"])

            pool_rows = [r for r in rows if r["split"] == "pool"]
            calib_rows = [r for r in rows if r["split"] == "calib"]
            test_rows = [r for r in rows if r["split"] == "test"]
            self.assertGreaterEqual(len(pool_rows), 10)
            self.assertGreaterEqual(len(calib_rows), 4)
            self.assertGreaterEqual(len(test_rows), 6)
            self.assertEqual(sum(1 for r in pool_rows if r["labeled_round"] == 1), 3)
            self.assertTrue(all(r["labeled_round"] is None for r in calib_rows + test_rows))

            # Validate schemas and GT conversion
            for row in rows:
                check_schema(row, "s3_split", row["image_id"])
                gt_file = data_root / row["gt_path"]
                self.assertEqual(digest(gt_file), row["gt_sha256"])
                gt = load_json(gt_file)
                check_schema(gt, "ground_truth", row["image_id"])
                classes = [b["class_name"] for b in gt["boxes"]]
                self.assertEqual(classes, ["pedestrian", "bicycle"])

            lock = load_json(out_dir / "test.lock.json")
            self.assertEqual(lock["n_test_images"], len(test_rows))
            self.assertEqual(len(lock["test_set_sha256"]), 64)


if __name__ == "__main__":
    unittest.main()
