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

    def test_job33_traffic_contract_and_defects(self):
        engine = DataContractEngine(preset_id="job33_traffic")
        self.assertIn("Job 33", engine.info.get("title", ""))

        # Giả lập đúng 3 lỗi thực tế phát hiện trong Job 33
        job33_shapes = [
            # Frame 14: Degenerate zero-width box car
            {"id": 1401, "frame": 14, "type": "rectangle", "label_name": "car", "points": [471.53, 243.23, 471.53, 285.64]},
            # Frame 1: Degenerate zero-height box person
            {"id": 101, "frame": 1, "type": "rectangle", "label_name": "person", "points": [161.54, 257.25, 256.11, 257.25]},
            # Frame 18: Out-of-bounds person box (x2 = 678.4 > 640)
            {"id": 1801, "frame": 18, "type": "rectangle", "label_name": "person", "points": [417.15, 24.4, 678.4, 407.17]},
            # Box chuẩn
            {"id": 201, "frame": 2, "type": "rectangle", "label_name": "truck", "points": [50.0, 50.0, 150.0, 180.0]}
        ]

        frame_dims = {
            "1": {"width": 640, "height": 480},
            "2": {"width": 640, "height": 480},
            "14": {"width": 427, "height": 640},
            "18": {"width": 640, "height": 436}
        }

        is_compliant, violations, summary = engine.validate_shapes_with_pandera(
            job33_shapes, frame_dimensions=frame_dims
        )
        self.assertFalse(is_compliant)
        self.assertGreaterEqual(summary["errors"], 3)

        rules_triggered = [v["rule"] for v in violations]
        self.assertIn("ODCS_SLA_DEGENERATE_BOX", rules_triggered)
        self.assertIn("ODCS_SLA_OUT_OF_BOUNDS", rules_triggered)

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
        self.assertIn("visual_charts", res)
        self.assertIn("class_distribution", res["visual_charts"])
        self.assertIn("frame_trends", res["visual_charts"])

if __name__ == '__main__':
    unittest.main()
