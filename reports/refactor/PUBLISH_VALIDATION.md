# Kiểm tra trước khi push main — 08/12/2026

- Ruff 0.17.6, rule CI `E9,F63,F7,F82`: đạt. Bổ sung import `Optional` còn thiếu trong `tools/benchmark_label_critic.py`.
- Bộ offline theo danh sách CI hiện tại: **119 passed, 31 subtests passed**.
- Widget BBox mô phỏng, build/parity, release docs và staged diff whitespace: đạt.
- Fixture PAL dùng LF và được pin byte qua `.gitattributes`. Generator ghi LF trên Windows/Linux; ảnh, embedding và nội dung nhãn giả lập giữ nguyên. Hash GT trong S3 cập nhật theo byte JSON dùng LF.
- 101 hash dữ liệu/weights/artifacts/releases/core cần giữ không đổi; không stage weights, ảnh BDD thật, khóa hoặc log server.
- Chỉ đưa bản kế hoạch PAL đã chốt và tài liệu refactor liên quan; hai bản draft v2.24/v2.25 giữ ở local.

Kết quả bộ nghiên cứu rộng ở [readiness report](PAL_Readiness_20261208.md) vẫn ghi riêng 11 ca thiếu đầu vào/RC cũ. Các kiểm tra offline đạt không thay thế provenance, leakage, nghiệm thu CVAT thật hoặc kết quả PAL/AL.
