"""Unit tests for tools/fault_inject.py (Step 6.4)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools import fault_inject
from tools.validate_pal_contract import FORBIDDEN, check_boxes, check_schema, load_rows

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DIR = REPO_ROOT / "tests" / "fixtures" / "pal_v223"


def _has_forbidden_key(obj) -> bool:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in FORBIDDEN or _has_forbidden_key(v):
                return True
    elif isinstance(obj, list):
        return any(_has_forbidden_key(v) for v in obj)
    return False


class FaultInjectTests(unittest.TestCase):
    def test_inject_produces_valid_gt_free_s1_and_unique_box_ids(self) -> None:
        clean_rows = load_rows(FIXTURE_DIR / "predictions.jsonl")
        # Fixture has some boxes with pre_nms_count=None; fill for injection test
        for r in clean_rows:
            for b in r["boxes"]:
                if b["pre_nms_count"] is None:
                    b["pre_nms_count"] = 3
            if r["pre_nms_method"] == "unavailable":
                r["pre_nms_method"] = "approximate_relaxed_nms"

        inj_s1, manifest = fault_inject.inject_faults_into_s1(
            clean_rows,
            fault_types=("shift", "scale", "duplicate", "class_swap", "drop"),
            seed=31,
            clean_control_fraction=0.20,
        )
        self.assertEqual(len(inj_s1), len(clean_rows))
        self.assertEqual(len(manifest), len(clean_rows))

        for row in inj_s1:
            check_schema(row, "s1_prediction", row["image_id"])
            check_boxes(row["boxes"], row["image_width"], row["image_height"], "box_id", row["image_id"])
            self.assertFalse(_has_forbidden_key(row))
            for b in row["boxes"]:
                self.assertIsNotNone(b["pre_nms_count"])

        # Clean control images must have zero injected faults
        for m in manifest:
            if m["is_clean_control"]:
                self.assertFalse(m["is_injected"])
                self.assertEqual(m["n_faults"], 0)

        # At least one fault injected across the non-control images
        self.assertGreater(sum(m["n_faults"] for m in manifest), 0)

    def test_cli_inject_mode_on_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "inj_out"
            rc = fault_inject.main(
                [
                    "--split-manifest", str(FIXTURE_DIR / "split_manifest.jsonl"),
                    "--predictions", str(FIXTURE_DIR / "predictions.jsonl"),
                    "--out-dir", str(out_dir),
                    "--split", "test",
                    "--seed", "31",
                ]
            )
            self.assertEqual(rc, 0)
            self.assertTrue((out_dir / "s1_test_injected_combined.jsonl").is_file())
            self.assertTrue((out_dir / "fault_manifest_test_combined.jsonl").is_file())


if __name__ == "__main__":
    unittest.main()
