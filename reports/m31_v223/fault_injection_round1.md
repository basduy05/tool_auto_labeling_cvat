# Báo cáo tiêm lỗi pre-label & kiểm tra khả năng bắt lỗi M31 (Bước 6.4 — v2.23)

- **Ngày chạy:** 2026-12-08
- **Model chấm điểm:** `lius_clc_v1:ee2f7b2c9ab6` (`count_conf`, round 1, `calibration_status = uncalibrated`)
- **Tập đánh giá:** `test` (`1000` ảnh, giữ nguyên GT sạch; `seed = 31`)
- **Xác minh tái lập điểm sạch của P3:** `matches_p3_clean_scores = True`
- **Ngưỡng khóa trên Calib (`n = 500`, không tinh chỉnh trên Test):**
  - `quality_score` phân vị 15% trên Calib: `<= 74.89`
  - `expected_fp` phân vị 85% trên Calib: `>= 3.260`
  - `p_tp` cấp box phân vị 15% trên Calib: `<= 0.5592`
- **Quy tắc `pre_nms_count` cho box tiêm thêm (`duplicate`):** kế thừa `pre_nms_count` và `conf` từ box nguồn, gắn `box_id` mới `<orig_id>:inj_dup`.

## 1. Bảng Recall bắt lỗi theo từng loại (so với bản sạch)

| Loại lỗi (tỷ lệ tiêm) | Số box tiêm | Ảnh bị tiêm | Box Recall — AutoQC (`duplicate/degenerate`) | Box Recall — PAL `p_tp` giảm (`Δp_tp < 0`) | Img Recall — AutoQC mới (`Δhealth`) | Img Recall — PAL (`Δqs/Δefp`) | Img Recall — M31 gộp (ngưỡng Calib) | Báo nhầm trên ảnh sạch (AutoQC / PAL / Gộp) |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `shift` | 512 | 367 | 0.0% | 0.0% | 0.0% | 0.0% | 30.8% | 4.4% / 28.6% / 31.6% |
| `scale` | 512 | 361 | 0.0% | 0.0% | 0.0% | 0.0% | 32.1% | 4.5% / 28.2% / 31.1% |
| `duplicate` | 307 | 247 | 76.9% | 0.0% | 80.2% | 100.0% | 92.3% | 4.0% / 27.2% / 29.9% |
| `class_swap` | 512 | 365 | 1.4% | 77.0% | 0.0% | 74.8% | 34.8% | 4.1% / 28.5% / 31.2% |
| `drop` | 512 | 361 | 0.0% | 0.0% | 0.0% | 54.0% | 28.0% | 4.5% / 27.4% / 30.7% |
| `combined_all_5` | 2355 | 712 | 10.8% | 16.9% | 28.6% | 59.0% | 52.8% | 3.8% / 30.2% / 31.9% |

## 2. Phân tích giới hạn thiết kế (trung thực theo Bước 6.4)

1. **Box trùng (`duplicate`, 3%):** `AutoQC` (`duplicate_shape`, IoU > 0.85) phát hiện trực tiếp ở mức hình học với độ nhạy rất cao và tỷ lệ báo nhầm rất thấp trên ảnh sạch; đồng thời `expected_fp` của PAL tăng lên do thêm box thừa.
2. **Sai lớp (`class_swap`, 5%):** CLC của PAL là hồi quy logistic **riêng theo từng lớp**, nên việc đổi lớp làm thay đổi `p_tp` ở các lớp có đường cong khác nhau (ví dụ `car ↔ truck`, `pedestrian ↔ rider`), nhưng những cặp dùng chung pooled fallback hoặc có độ tự tin rất cao sẽ ít đổi điểm.
3. **Dịch box (`shift`, 5%) & Sai kích thước (`scale`, 5%):** Vì `pal_score` (CLC) chỉ đọc `(pre_nms_count, conf, class_name)` mà không chạy lại detector trên pixel ảnh, nên **chỉ thay đổi tọa độ không làm đổi `p_tp`**. `AutoQC` chỉ bắt được các ca co quá nhỏ (`degenerate_shape` / `small_box`) hoặc va chạm tạo trùng lặp. Để bắt lỗi lệch vị trí cần Visual Critic độc lập hoặc ObjectLab (dời sang 10/12 theo Q17).
4. **Thiếu box (`drop`, 5%):** `quality_score` chỉ tính trên các box đang có (`100 · mean(p_tp)`), **không được thiết kế để phát hiện vật thể bị bỏ sót (FN)**. Việc xóa box đôi khi còn làm `quality_score` tăng nhẹ nếu box bị xóa có `p_tp` thấp. Phần đối chứng bằng ObjectLab (*overlooked* branch) sẽ chạy ngày 10/12 (Q17).

