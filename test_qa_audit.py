"""Unit tests for AutoCVAT Data QA Audit & Model Benchmarking (v2.10.0)."""
import unittest
import numpy as np

from server import audit_annotations, box_iou


class DataQAAuditTests(unittest.TestCase):
    def test_clean_annotations_yield_perfect_health_score(self):
        clean_shapes = [
            {"id": 1, "type": "rectangle", "points": [100.0, 100.0, 300.0, 400.0], "label_name": "car", "confidence": 95},
            {"id": 2, "type": "rectangle", "points": [500.0, 200.0, 650.0, 350.0], "label_name": "truck", "confidence": 90},
            {"id": 3, "type": "skeleton", "points": [10.0, 10.0, 20.0, 20.0, 30.0, 30.0], "label_name": "songmui", "confidence": 88}
        ]
        res = audit_annotations(clean_shapes, 1920, 1080)
        self.assertEqual(res["status"], "success")
        self.assertEqual(res["health_score"], 100)
        self.assertEqual(res["grade"], "EXCELLENT")
        self.assertEqual(res["error_count"], 0)
        self.assertEqual(res["warning_count"], 0)
        self.assertEqual(len(res["fixed_shapes"]), 3)

    def test_coincident_points_are_detected_and_fixed(self):
        # 2 điểm liền kề cách nhau 0.0px (trùng hoàn toàn)
        bad_skeleton = [
            {"id": 1, "type": "skeleton", "points": [100.0, 100.0, 100.0, 100.0, 110.0, 110.0], "label_name": "songmui"}
        ]
        res = audit_annotations(bad_skeleton, 1920, 1080)
        self.assertLess(res["health_score"], 100)
        self.assertEqual(res["metrics"]["coincident_points"], 1)
        fixed_pts = res["fixed_shapes"][0]["points"]
        # Điểm thứ 2 phải được dịch chuyển ít nhất 0.5px
        dist = ((fixed_pts[2] - fixed_pts[0])**2 + (fixed_pts[3] - fixed_pts[1])**2)**0.5
        self.assertGreaterEqual(dist, 0.7)

    def test_out_of_bounds_points_are_clamped(self):
        oob_shapes = [
            {"id": 1, "type": "rectangle", "points": [-50.0, 10.0, 2000.0, 1150.0], "label_name": "bus"}
        ]
        res = audit_annotations(oob_shapes, 1920, 1080)
        self.assertEqual(res["metrics"]["out_of_bounds"], 1)
        fixed_box = res["fixed_shapes"][0]["points"]
        self.assertEqual(fixed_box, [0.0, 10.0, 1920.0, 1080.0])

    def test_duplicate_shapes_are_detected_and_suppressed(self):
        # 2 box gần như trùng hoàn toàn (IoU > 0.85)
        dup_shapes = [
            {"id": 1, "type": "rectangle", "points": [100.0, 100.0, 200.0, 200.0], "label_name": "car", "confidence": 95},
            {"id": 2, "type": "rectangle", "points": [101.0, 100.0, 200.0, 201.0], "label_name": "car", "confidence": 70}
        ]
        res = audit_annotations(dup_shapes, 1920, 1080)
        self.assertEqual(res["metrics"]["duplicate_shapes"], 1)
        # Chỉ giữ lại 1 shape trong fixed_shapes
        self.assertEqual(len(res["fixed_shapes"]), 1)
        self.assertEqual(res["fixed_shapes"][0]["id"], 1)

    def test_degenerate_micro_shapes_are_flagged(self):
        degen_shapes = [
            {"id": 1, "type": "rectangle", "points": [100.0, 100.0, 101.0, 101.0], "label_name": "pedestrian"}  # area = 1px^2
        ]
        res = audit_annotations(degen_shapes, 1920, 1080)
        self.assertEqual(res["metrics"]["degenerate_shapes"], 1)
        self.assertGreater(res["error_count"], 0)
        # Hộp dị tật bị loại bỏ khỏi fixed_shapes
        self.assertEqual(len(res["fixed_shapes"]), 0)


if __name__ == "__main__":
    unittest.main()
