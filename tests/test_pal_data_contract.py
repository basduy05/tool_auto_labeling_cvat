"""Cross-file PAL contract checks using only synthetic data."""
from pathlib import Path
import hashlib
import json
import math
import shutil
import sys
import unittest
import uuid

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))
import create_pal_fixture as generator
import validate_pal_contract as contract


class PalDataContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = REPO / "tests/fixtures/pal_v223"
        # Ordinary mkdir inherits workspace ACLs; tempfile mode 0700 fails in this Windows sandbox.
        cls.scratch = REPO / "reports/plans" / ("pal_contract_checks_" + uuid.uuid4().hex)
        cls.scratch.mkdir()
        assert cls.scratch.resolve().is_relative_to((REPO / "reports/plans").resolve())

    @classmethod
    def tearDownClass(cls):
        target = cls.scratch.resolve()
        assert target.is_relative_to((REPO / "reports/plans").resolve())
        shutil.rmtree(target)

    def copy(self, name):
        dest = self.scratch / name
        shutil.copytree(self.fixture, dest)
        return dest

    @staticmethod
    def change_rows(root, filename, edit):
        path = root / filename
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        edit(rows)
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

    def scored(self, root):
        def edit(rows):
            row = rows[2]
            ps = [0.2, 0.8]
            entropy = -0.2 * math.log(0.2) - 0.8 * math.log(0.8)
            row.update(assessment_status="ok", estimator_id="fixture-test-not-a-model",
                       calibration_status="uncalibrated", quality_score=50.0,
                       expected_fp=1.0, difficulty=entropy)
            for box, p in zip(row["boxes"], ps):
                box.update(p_tp=p, lius=-p * math.log(p) - (1-p) * math.log(1-p))
        self.change_rows(root, "assessments.jsonl", edit)

    def test_fixture_regeneration_is_deterministic(self):
        fresh = self.scratch / "regenerated"
        generator.create_fixture(fresh)
        def hashes(root):
            return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in root.rglob("*") if p.is_file()}
        self.assertEqual(hashes(self.fixture), hashes(fresh))
        for path in fresh.rglob('*'):
            if path.is_file() and path.suffix in ('.json', '.jsonl', '.md'):
                self.assertNotIn(b'\r', path.read_bytes(), str(path))
        report = contract.validate_bundle(fresh)
        self.assertEqual(report["images"], 20)
        self.assertTrue(report["fixture_only"])

    def test_scored_uncalibrated_box_contract(self):
        root = self.copy("scored")
        self.scored(root)
        report = contract.validate_bundle(root)
        self.assertEqual(report["assessment_status_counts"]["ok"], 1)

    def test_real_only_rejects_synthetic_data(self):
        with self.assertRaisesRegex(contract.ContractError, "Synthetic fixture rejected"):
            contract.validate_bundle(self.fixture, allow_fixture=False)

    def test_cross_file_corruption_is_rejected(self):
        def rows(filename, edit):
            return lambda root: self.change_rows(root, filename, edit)
        def swap_ids(root):
            path = root / "embedding_ids.json"
            meta = json.loads(path.read_text(encoding="utf-8"))
            meta["image_ids"][0], meta["image_ids"][1] = meta["image_ids"][1], meta["image_ids"][0]
            path.write_text(json.dumps(meta), encoding="utf-8")
        cases = [
            ("geometry", rows("predictions.jsonl", lambda r: r[2]["boxes"][0].update(xyxy=[110,20,30,100])),
             "invalid original-image"),
            ("group_leakage", rows("split_manifest.jsonl", lambda r: r[12].update(group_id=r[0]["group_id"])),
             "crosses splits"),
            ("gt_in_features", rows("predictions.jsonl", lambda r: r[2]["extensions"].update(B_full=3)),
             "GT/target field"),
            ("round_identity", rows("predictions.jsonl", lambda r: r[2].update(round_id=2)),
             "run/model identity mismatch"),
            ("embedding_order", swap_ids, "row order/image hashes"),
            ("not_run_fabrication", rows("assessments.jsonl", lambda r: r[2].update(quality_score=100)),
             "not_run scores must be null"),
            ("partial_aggregate", rows("assessments.jsonl", lambda r: r[2].update(
                assessment_status="partial", quality_score=100)), "do not silently average"),
            ("missing_join", rows("assessments.jsonl", lambda r: r.pop()), "S1/S2/S3 image IDs"),
            ("image_hash", lambda root: (root/"images/fixture_001.png").write_bytes(
                (root/"images/fixture_001.png").read_bytes()+b"changed"), "image SHA256 mismatch"),
            ("entropy", lambda root: (self.scored(root), self.change_rows(root, "assessments.jsonl",
                lambda r: r[2]["boxes"][0].update(lius=0))), "LIUS must be"),
            ("selection_context", lambda root: (self.scored(root), self.change_rows(root, "assessments.jsonl",
                lambda r: r[2].update(pal_score=0.5))), "selection scores require"),
        ]
        for name, edit, message in cases:
            with self.subTest(case=name):
                root = self.copy(name)
                edit(root)
                with self.assertRaisesRegex(contract.ContractError, message):
                    contract.validate_bundle(root)


if __name__ == "__main__":
    unittest.main()
