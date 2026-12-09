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
            _assert_p2_interface(self, out_dir, leakage_path)

    def test_bdd_session_prefix_keeps_clips_in_one_split(self) -> None:
        """Clips sharing the BDD session prefix (first 8 hex) must never be split apart."""
        self.assertEqual(build_split_v223.bdd_session_prefix("b1ceb32e-51852abe"), "b1ceb32e")
        self.assertIsNone(build_split_v223.bdd_session_prefix("tr0001-abcd0001"))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_root = root / "bdd_root"
            dirs = {k: data_root / kind / "100k" / k for k in ("train", "val") for kind in ("images",)}
            lbls = {k: data_root / "labels" / "100k" / k for k in ("train", "val")}
            for d in list(dirs.values()) + list(lbls.values()):
                d.mkdir(parents=True, exist_ok=True)

            def put(split: str, image_id: str, seed: int) -> None:
                cv2.imwrite(str(dirs[split] / f"{image_id}.png"), _make_distinct_image(seed))
                # BDD sets videoName == image name; it must not override the prefix rule.
                _write_bdd2018_label(lbls[split] / f"{image_id}.json", image_id, video_name=image_id)

            for i in range(14):
                put("train", f"{0xa0000000 + i:08x}-{i:08x}", 100 + i * 13)
            for i in range(20):
                put("val", f"{0xc0000000 + i:08x}-{i:08x}", 3000 + i * 31)
            session = "b1ceb32e"  # one drive, three clips in val
            for j, tail in enumerate(("3f481b43", "51852abe", "77aa0011")):
                put("val", f"{session}-{tail}", 6000 + j * 47)
            # same session prefix in train and val -> whole group excluded (cross-source)
            put("train", "d00dfeed-00000001", 8001)
            put("val", "d00dfeed-00000002", 8002)

            out_dir, leakage_path = root / "out", root / "leakage.json"
            rc = build_split_v223.main([
                "--data-root", str(data_root), "--out-dir", str(out_dir),
                "--leakage-report", str(leakage_path), "--pool-size", "12", "--init-labeled", "3",
                "--calib-size", "5", "--test-size", "6", "--seed", "31",
            ])
            self.assertEqual(rc, 0)
            rows = load_rows(out_dir / "split_manifest.jsonl")
            by_prefix: dict = {}
            for r in rows:
                self.assertEqual(r["extensions"]["base_group_source"], "bdd_filename_prefix")
                by_prefix.setdefault(r["image_id"].split("-")[0], set()).add(r["split"])
            self.assertTrue(all(len(v) == 1 for v in by_prefix.values()), by_prefix)
            ids = {r["image_id"] for r in rows}
            self.assertFalse({"d00dfeed-00000001", "d00dfeed-00000002"} & ids)
            sess_rows = [r for r in rows if r["image_id"].startswith(session)]
            self.assertIn(len(sess_rows), (0, 3))
            if sess_rows:
                self.assertEqual(len({r["group_id"] for r in sess_rows}), 1)
            counts = {sp: sum(1 for r in rows if r["split"] == sp) for sp in ("pool", "calib", "test")}
            self.assertEqual(counts, {"pool": 12, "calib": 5, "test": 6})  # exact, no overshoot
            _assert_p2_interface(self, out_dir, leakage_path)


def _assert_p2_interface(tc: unittest.TestCase, out_dir: Path, leakage_path: Path) -> None:
    """Keys P2's import-handoff checks (P4_To_P2_Request.md), computed from the real outputs."""
    import hashlib

    raw = (out_dir / "split_manifest.jsonl").read_bytes()
    manifest_sha = hashlib.sha256(raw).hexdigest()
    rows = load_rows(out_dir / "split_manifest.jsonl")
    test_ids = sorted(r["image_id"] for r in rows if r["split"] == "test")
    lock = load_json(out_dir / "test.lock.json")
    tc.assertEqual(lock["split_manifest_sha256"], manifest_sha)
    tc.assertEqual(lock["test_count"], len(test_ids))
    tc.assertEqual(lock["test_ids_sha256"],
                   hashlib.sha256("".join(i + "\n" for i in test_ids).encode("utf-8")).hexdigest())
    leak = load_json(leakage_path)
    tc.assertTrue(leak["passed"])
    tc.assertEqual(leak["split_manifest_sha256"], manifest_sha)
    tc.assertEqual(leak["n_records_checked"], len(rows))
    tc.assertEqual(leak["group_leakage_count"], 0)
    tc.assertEqual(leak["cross_split_duplicate_count"], 0)
    nd = leak["near_duplicate_check"]
    tc.assertTrue(nd["passed"])
    tc.assertEqual(nd["dhash_images_checked"], len(rows))
    tc.assertEqual(nd["embedding_images_checked"], len(rows))
    tc.assertEqual(nd["dhash_hamming_threshold"], 6)


if __name__ == "__main__":
    unittest.main()
