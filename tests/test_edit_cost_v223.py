"""Unit tests for tools/edit_cost_v223.py (Step 6.1)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools import edit_cost_v223
from tools.validate_pal_contract import load_json, load_rows

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DIR = REPO_ROOT / "tests" / "fixtures" / "pal_v223"


class EditCostV223Tests(unittest.TestCase):
    def test_hand_crafted_dispositions_and_both_weight_two(self) -> None:
        supported = {"car", "pedestrian", "rider"}
        pred = {
            "image_id": "img_001",
            "run_id": "r1",
            "round_id": 1,
            "detector_id": "det",
            "weights_sha256": None,
            "boxes": [
                # 1) exact TP (car, IoU=1.0)
                {"box_id": "b0", "xyxy": [0, 0, 100, 100], "class_name": "car", "conf": 0.9},
                # 2) relabel (wrong class, IoU=1.0 >= 0.75)
                {"box_id": "b1", "xyxy": [200, 0, 300, 100], "class_name": "rider", "conf": 0.8},
                # 3) resize (same class, 0.50 <= IoU < 0.75): [400,0,500,100] vs [400,0,520,120] -> IoU=10000/14400=0.694
                {"box_id": "b2", "xyxy": [400, 0, 500, 100], "class_name": "car", "conf": 0.7},
                # 4) both (wrong class AND 0.50 <= IoU < 0.75) -> costs 2!
                {"box_id": "b3", "xyxy": [600, 0, 700, 100], "class_name": "rider", "conf": 0.6},
                # 5) delete (unmatched FP)
                {"box_id": "b4", "xyxy": [800, 0, 850, 50], "class_name": "car", "conf": 0.5},
            ],
        }
        gt = {
            "image_id": "img_001",
            "boxes": [
                {"gt_id": "g0", "xyxy": [0, 0, 100, 100], "class_name": "car"},
                {"gt_id": "g1", "xyxy": [200, 0, 300, 100], "class_name": "pedestrian"},
                {"gt_id": "g2", "xyxy": [400, 0, 520, 120], "class_name": "car"},
                {"gt_id": "g3", "xyxy": [600, 0, 720, 120], "class_name": "pedestrian"},
                # 6) add (missed GT)
                {"gt_id": "g4", "xyxy": [0, 300, 100, 400], "class_name": "pedestrian"},
            ],
        }
        res = edit_cost_v223.compute_image_edit_cost(pred, gt, supported, split="test")
        self.assertEqual(res["counts"]["TP"], 1)
        self.assertEqual(res["counts"]["relabel"], 1)
        self.assertEqual(res["counts"]["resize"], 1)
        self.assertEqual(res["counts"]["both"], 1)
        self.assertEqual(res["counts"]["delete"], 1)
        self.assertEqual(res["counts"]["add"], 1)
        # B_full = 1 delete + 1 add + 1 relabel + 1 resize + 2*1 both = 6
        self.assertEqual(res["B_full"], 6)
        self.assertEqual(res["B_visible"], 5)
        self.assertEqual(res["B_add"], 1)

    def test_runs_end_to_end_on_pal_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_jsonl = Path(tmp) / "edit_cost_fixture.jsonl"
            summary_json = Path(tmp) / "edit_cost_fixture_summary.json"
            rc = edit_cost_v223.main(
                [
                    "--split-manifest", str(FIXTURE_DIR / "split_manifest.jsonl"),
                    "--predictions", str(FIXTURE_DIR / "predictions.jsonl"),
                    "--data-root", str(FIXTURE_DIR),
                    "--split", "all",
                    "--out", str(out_jsonl),
                    "--summary-out", str(summary_json),
                ]
            )
            self.assertEqual(rc, 0)
            rows = load_rows(out_jsonl)
            self.assertEqual(len(rows), 20)
            summary = load_json(summary_json)
            self.assertEqual(summary["n_images"], 20)
            self.assertGreaterEqual(summary["zero_detection_group"]["n_images"], 1)


if __name__ == "__main__":
    unittest.main()
