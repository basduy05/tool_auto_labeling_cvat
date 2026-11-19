# -*- coding: utf-8 -*-
import unittest
from nodes.DataContractEngine import DataContractEngine, PRESET_CONTRACTS

class TestDataContractEngine(unittest.TestCase):
    def test_preset_loading(self):
        engine = DataContractEngine(preset_id="day10_standard")
        self.assertIn("VinAI AI20K Day 10", engine.info.get("title", ""))
        self.assertEqual(engine.quality_sla.get("max_error_rate_pct"), 5.0)

    def test_pandera_validation_compliant(self):
        engine = DataContractEngine(preset_id="day10_standard")
        # Shapes hoàn toàn hợp lệ
        valid_shapes = [
            {"id": 1, "frame": 0, "type": "rectangle", "label_name": "face", "points": [100, 100, 200, 200]},
            {"id": 2, "frame": 0, "type": "rectangle", "label_name": "person", "points": [300, 200, 400, 500]}
        ]
        is_compliant, violations, summary = engine.validate_shapes_with_pandera(valid_shapes, 1920, 1080)
        self.assertTrue(is_compliant)
        self.assertEqual(len(violations), 0)
        self.assertEqual(summary["errors"], 0)

    def test_pandera_validation_violations(self):
        engine = DataContractEngine(preset_id="day10_standard")
        # Shapes chứa lỗi tràn viền và lỗi vi phạm min_width
        invalid_shapes = [
            # Tràn viền x2 > 1920
            {"id": 1, "frame": 0, "type": "rectangle", "label_name": "face", "points": [1900, 100, 1950, 200]},
            # Kích thước quá nhỏ (width = 5px < 15px)
            {"id": 2, "frame": 1, "type": "rectangle", "label_name": "face", "points": [100, 100, 105, 150]}
        ]
        is_compliant, violations, summary = engine.validate_shapes_with_pandera(invalid_shapes, 1920, 1080)
        self.assertGreater(len(violations), 0)
        self.assertGreater(summary["total_violations"], 0)

    def test_quality_gate_decision(self):
        engine = DataContractEngine(preset_id="day10_standard")
        # Case 1: Đạt SLA
        good_summary = {"error_rate_pct": 2.0, "warning_rate_pct": 4.0}
        gate_res = engine.evaluate_quality_gate(good_summary)
        self.assertEqual(gate_res["gate_status"], "RELEASE")
        self.assertEqual(gate_res["exit_code"], 0)

        # Case 2: Vi phạm nghiêm trọng
        bad_summary = {"error_rate_pct": 12.0, "warning_rate_pct": 25.0}
        bad_gate = engine.evaluate_quality_gate(bad_summary)
        self.assertEqual(bad_gate["gate_status"], "REWORK")
        self.assertEqual(bad_gate["exit_code"], 20)

    def test_audit_full_job_with_contract(self):
        from server import audit_full_job_annotations
        frames = {
            "0": [
                {"id": 1, "frame": 0, "type": "rectangle", "label_name": "face", "points": [100, 100, 200, 200]},
                {"id": 2, "frame": 0, "type": "rectangle", "label_name": "person", "points": [300, 200, 400, 500]}
            ]
        }
        res = audit_full_job_annotations(frames, contract_preset="day10_standard")
        self.assertIn("data_contract", res)
        self.assertEqual(res["data_contract"]["is_compliant"], True)
        self.assertEqual(res["quality_gate"]["gate_status"], "RELEASE")

if __name__ == '__main__':
    unittest.main()
