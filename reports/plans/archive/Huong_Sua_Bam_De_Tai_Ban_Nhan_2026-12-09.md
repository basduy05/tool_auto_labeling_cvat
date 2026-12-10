# Hướng sửa để quy trình bám đề tài "Auto-Label Correction Estimator"

Bối cảnh: vòng 5 đang chạy. Hạn bàn giao 10/12, 21:15.

## Nguyên tắc
- Không dừng và không đổi vòng AL: cấu hình PAL giữ nguyên, `per_session_cap = null`.
- Mọi ngưỡng chọn trên **Calib**. **Test** chỉ dùng để báo cáo, chạy một lần với cấu hình đã khóa.
- Chưa bật `effort_level`, cũng chưa cho tự nhận pre-label (bỏ qua review), cho tới khi đạt Q11 (ρ ≥ 0,5 và p < 0,01 trên Test).

## Đổi trọng tâm
Hiện tại: PAL chọn ảnh, train, đo mAP theo vòng.
Cần chuyển thành: **pre-label → `p_tp` → công sửa dự đoán → định tuyến Model / Hybrid / Manual → kiểm chứng với công sửa thật `B_full`**.
PAL giữ vai trò là cách làm pre-label tốt dần, để công sửa giảm theo vòng.

## A. Bắt buộc

### A1. Chốt `effort_proxy` và định tuyến trên Calib (P3, 10/12 sáng)
Hiện `effort_proxy` vẫn là `null` trong code (`m31_core/pal/selector.py`), nên chưa có đầu ra "correction estimator".
1. Tính `B_full` trên Calib500 bằng matcher T-04 (`tools/m31_t04_compare/primary_snapshot.py::edit_targets`, `pair_iou` 0,5, `keep_iou` 0,75).
   Dùng S1 và GT Calib có sẵn trong gói P1 vòng 4.
2. Chọn ngưỡng `low / medium / high` cho `expected_fp` trên Calib, theo phân vị 50% / 85% (giống `priority_level`).
   Ghi vào `effort_policy.json`, gồm: ngưỡng, checkpoint, `estimator_id`, hash S1 và S3 Calib.
3. `/m31/pal/score` và `pal_score.py` đọc policy rồi điền:
   - `effort_proxy`;
   - `route_proxy`: `low` → `full_assisted` (Model), `medium` → `hybrid`, `high` → `manual`;
   - `decision`: vẫn luôn có `review`, không có nhánh bỏ qua review.
4. Ghi kèm số liệu trên Calib (chỉ để mô tả, không phải bằng chứng): ρ giữa `expected_fp` và `B_full`, phân bố `B_full` trong mỗi mức.

### A2. Kiểm chứng trên Test — Bước 6.2–6.3 (P5, 10/12)
Dùng checkpoint vòng cuối đã khóa. S1 Test có sẵn trong gói P1 mỗi vòng.
- **Brier và biểu đồ hiệu chuẩn** của `p_tp`, so với conf thô.
- **ρ Spearman** giữa (`quality_score`, `expected_fp`, `effort_proxy`) và `B_full`. Báo riêng:
  - phần xoá + đổi lớp + chỉnh box;
  - phần **thêm** (vật bị bỏ sót, FN).
- **Precision@k** cho top-k ảnh effort cao. Ảnh không có box báo riêng.
- **Bảng định tuyến**: với mỗi `route_proxy`, `B_full` thật trung bình bao nhiêu.
- Kiểm cổng Q11. Đạt thì đổi tên thành `effort_level` / `route`. Chưa đạt thì giữ chữ "proxy" và nói rõ.

### A3. Nối PAL với đề tài: `B_full` theo vòng (P5 + P1, 10/12)
- Tính `B_full` trung bình trên Test cho S1 vòng 1 → 5, cùng các nhánh Random / Entropy nếu có.
- Biểu đồ "công sửa pre-label giảm theo vòng" thay cho mAP làm hình chính. mAP chuyển xuống phụ lục.

### A4. Sắp lại báo cáo và demo (cả nhóm, 10/12 chiều)
1. Mở đầu: M31 chấm từng pre-label (`p_tp`, `quality_score`, `expected_fp`), dự đoán công sửa và định tuyến.
2. Bằng chứng: Brier, ρ, P@k, bảng định tuyến, tiêm lỗi (Bước 6.4).
3. PAL và vòng AL: công sửa giảm theo vòng.
4. Giới hạn: không thấy vật bị bỏ sót, chỉ là proxy nếu chưa đạt Q11.

Demo: task CVAT → `/m31/pal/score` → widget hiện `quality_score`, `expected_fp`, `effort_proxy`, `route_proxy`, lý do.

## B. Nên làm nếu kịp

### B1. Ước lượng vật bị bỏ sót, `expected_fn` (P3, có thể cần P1)
- **Bản nhanh:** fit mô hình đếm (Poisson) cho số GT không ghép được, trên L (vòng hiện tại).
  Feature: số box theo lớp, Σ(1 − `p_tp`), conf trung bình, số box nhỏ. Kiểm trên Calib.
- **Bản tốt hơn:** P1 xuất thêm số ứng viên conf 0,05–0,3 mỗi ảnh và mỗi lớp (extension S1), từ vòng kế tiếp.
- Sau đó `effort_proxy` dùng `expected_fp + expected_fn`. Phải kiểm lại trên Test như A2.

### B2. Hiệu chỉnh `p_tp` trên Calib (P3 đề xuất, P5 chốt)
- Hiện `p_tp` hơi tự tin quá: trên Calib vòng 4, trung bình 0,822 trong khi tỷ lệ TP thực tế 0,789.
- Fit isotonic hoặc Platt trên Calib, rồi báo Brier trước và sau trên Test.

### B3. Đối chứng ObjectLab (Q17) và tiêm lỗi (Bước 6.4)
ObjectLab là mốc so sánh cho loại lỗi "thiếu box".

## C. Không làm
- Không đổi cấu hình PAL, không thêm giới hạn session giữa các vòng.
- Không chọn ngưỡng trên Test, không nhìn Test trước khi khóa policy.
- Không bật bỏ qua review hoặc `effort_level` trước khi đạt Q11.

## Phân công

| Người | Việc | Cần từ ai |
|---|---|---|
| Cường (P3) | A1, B1 bản nhanh, B2 đề xuất, vẫn trả selection vòng 5 | Gói P1 vòng 5 |
| Kiên (P5) | A2, A3, cổng Q11, Bước 6.4 | `effort_policy.json` từ P3; S1 Test các vòng từ P1 |
| Duy (P1) | Giữ S1 Test mỗi vòng; nếu kịp thì thêm số ứng viên conf thấp | — |
| Nhật Anh (P2) | Tiếp tục vòng AL; xuất checkpoint mỗi vòng có hash | Selection từ P3 |
| Hùng (P4) | Mở GT Test cho P5 đúng một lần, theo test lock | — |
