"""Unit tests for AutoCVAT Universal AutoQC & Self-Healing Framework (v2.11.0).
Dựa trên Kiến trúc Báo cáo Nghiên cứu Kỹ thuật 6 Lớp:
- Quality Gate: RELEASE (0), HOLD (10), REWORK (20)
- Tier 1: Deterministic Geometry & Coincident Points
- Tier 2: Class Distribution & Normalized Entropy
- Risk Scoring & Review Queue prioritization
- Self-Healing & Audit Trail generation
"""
import unittest

from server import (
    evaluate_quality_gate,
    calculate_class_distribution_and_entropy,
    calculate_sample_risk_score,
    audit_full_job_annotations,
    execute_job_self_healing
)


class UniversalAutoQCTests(unittest.TestCase):
    def test_quality_gate_rework_when_errors_present(self):
        # Còn lỗi ERROR > 0 thì bắt buộc trả về REWORK (mã 20)
        res = evaluate_quality_gate(errors_count=2, warnings_count=5, total_samples=100, reviewed_budget=50, hold_threshold=0.10)
        self.assertEqual(res["gate_status"], "REWORK")
        self.assertEqual(res["exit_code"], 20)
        self.assertEqual(res["badge_color"], "#ef4444")
        self.assertIn("Chặn xuất bản", res["explanation"])

    def test_quality_gate_hold_when_residual_warnings_exceed_threshold(self):
        # 0 lỗi, nhưng còn 25 cảnh báo chưa duyệt trên 100 mẫu (25% >= 10%) -> HOLD (mã 10)
        res = evaluate_quality_gate(errors_count=0, warnings_count=25, total_samples=100, reviewed_budget=0, hold_threshold=0.10)
        self.assertEqual(res["gate_status"], "HOLD")
        self.assertEqual(res["exit_code"], 10)
        self.assertEqual(res["badge_color"], "#f59e0b")
        self.assertEqual(res["residual_warn_ratio_pct"], 25.0)
        self.assertIn("Tạm giữ (HOLD)", res["explanation"])

    def test_quality_gate_release_when_clean_and_under_threshold(self):
        # 0 lỗi, cảnh báo 15, người đã duyệt 10 -> còn 5 cảnh báo trên 100 mẫu (5% < 10%) -> RELEASE (mã 0)
        res = evaluate_quality_gate(errors_count=0, warnings_count=15, total_samples=100, reviewed_budget=10, hold_threshold=0.10)
        self.assertEqual(res["gate_status"], "RELEASE")
        self.assertEqual(res["exit_code"], 0)
        self.assertEqual(res["badge_color"], "#16a34a")
        self.assertEqual(res["residual_warn_ratio_pct"], 5.0)
        self.assertIn("Đạt chuẩn xuất xưởng (RELEASE)", res["explanation"])

    def test_class_distribution_and_normalized_entropy(self):
        # Phân phối cân bằng
        balanced_shapes = [
            {"label_name": "car"}, {"label_name": "car"},
            {"label_name": "truck"}, {"label_name": "truck"},
            {"label_name": "bus"}, {"label_name": "bus"}
        ]
        res_b = calculate_class_distribution_and_entropy(balanced_shapes)
        self.assertEqual(res_b["unique_classes"], 3)
        self.assertGreaterEqual(res_b["normalized_entropy"], 0.98)
        self.assertEqual(res_b["imbalance_status"], "BALANCED")

        # Phân phối mất cân bằng nghiêm trọng (100 car, 1 rare_bike)
        imbalanced_shapes = [{"label_name": "car"} for _ in range(100)] + [{"label_name": "rare_bike"}]
        res_i = calculate_class_distribution_and_entropy(imbalanced_shapes)
        self.assertLess(res_i["normalized_entropy"], 0.60)
        self.assertEqual(res_i["imbalance_status"], "SEVERE_IMBALANCE")
        self.assertIn("rare_bike", res_i["rare_classes"])

    def test_risk_scoring_prioritizes_severe_issues(self):
        # Frame có lỗi nghiêm trọng hoặc thiếu nhãn phải có điểm rủi ro cao hơn frame chỉ bị box nhỏ
        issues_high = [{"type": "needs_label", "confidence": 90.0}, {"type": "possible_wrong_class", "confidence": 85.0}]
        score_high = calculate_sample_risk_score(issues_high, has_rare_class=True)

        issues_low = [{"type": "low_confidence", "confidence": 50.0}]
        score_low = calculate_sample_risk_score(issues_low, has_rare_class=False)

        self.assertGreater(score_high, score_low * 5)

    def test_audit_full_job_annotations(self):
        # Giả lập 3 frames trong một Job CVAT
        frames_dict = {
            "0": [
                {"id": 1, "type": "rectangle", "points": [100.0, 100.0, 200.0, 200.0], "label_name": "car"}
            ],
            "1": [
                # Điểm skeleton trùng lặp (< 1.0px)
                {"id": 2, "type": "skeleton", "points": [50.0, 50.0, 50.0, 50.0, 60.0, 60.0], "label_name": "songmui"}
            ],
            "2": [
                # Box tràn viền ngoài ảnh
                {"id": 3, "type": "rectangle", "points": [-20.0, 10.0, 2000.0, 1100.0], "label_name": "truck"}
            ]
        }

        job_audit = audit_full_job_annotations(frames_dict, hold_threshold=0.10, reviewed_budget=10)
        self.assertEqual(job_audit["status"], "success")
        self.assertEqual(job_audit["summary"]["total_frames"], 3)
        self.assertIn("quality_gate", job_audit)
        self.assertIn("review_queue", job_audit)
        self.assertIn("tier2_distribution", job_audit)
        # Frame 1 có coincident points (error) nên quality gate phải là REWORK
        self.assertEqual(job_audit["quality_gate"]["gate_status"], "REWORK")

    def test_execute_job_self_healing_and_audit_trail(self):
        frames_dict = {
            "0": [
                {"id": 1, "type": "skeleton", "points": [50.0, 50.0, 50.0, 50.0, 60.0, 60.0], "label_name": "songmui"}
            ]
        }

        heal_res = execute_job_self_healing(frames_dict, img_w=1920, img_h=1080)
        self.assertEqual(heal_res["status"], "success")
        self.assertGreater(heal_res["total_fixes"], 0)
        self.assertIn("audit_trail_csv", heal_res)
        self.assertIn("timestamp,frame,shape_id", heal_res["audit_trail_csv"])


if __name__ == "__main__":
    unittest.main()
