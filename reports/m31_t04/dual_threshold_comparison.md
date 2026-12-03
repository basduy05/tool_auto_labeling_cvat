# Báo cáo Đối chiếu Hai Ngưỡng T-04 (`0.50 / 0.75` v2 vs `0.10 / 0.50` R2 gốc)

- **Phạm vi dữ liệu:** Đủ 2.000 ảnh phát triển (`MetaTrain=1.000, Tune=400, Calib=300, Test=300`) trên cùng GT `releases/T04_v2_20261203/manifest.jsonl` (đã giữ 4 ca sửa nhãn lớp trên `Tune`) và cùng prediction cache `reports/m31_t03/prelabels.jsonl` (`weights/bdd10_best.pt`, `sha256: 47a879aff374...`).
- **Mã thực thi song song:** [matcher.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_audit/matcher.py) (`edit_targets` = v2 1-lượt `0.50/0.75`; `edit_targets_r2_four_stage` = R2 gốc 4-lượt `0.10/0.50`).

## 1. Bảng Đối chiếu Định lượng trên 2.000 ảnh

| Chỉ số | Spec R2 gốc (`0.10 / 0.50`, 4 lượt `TP→relabel→resize→both`) | Bản v2 Hùng & Nhật Anh (`0.50 / 0.75`, ghép 1 lượt) | Chênh lệch (v2 − R2 gốc) |
|---|---:|---:|---:|
| **`TP` (0 edit)** | 23.176 | 14.823 | −8.353 (−36,0%) |
| **`relabel` (1 edit)** | 407 | 303 | −104 |
| **`resize` (1 edit)** | 2.094 | 8.303 | +6.209 (+296,5%) |
| **`both` (2 edit)** | 120 | 154 | +34 |
| **`delete` (1 edit)** | 2.738 | 4.952 | +2.214 (+80,9%) |
| **`add` (1 edit)** | 11.090 | 13.304 | +2.214 (+20,0%) |
| **`invalid_geometry`** | 7 | 7 | 0 |
| **`B_full` — MetaTrain (1.000)** | 8.338 | 13.686 | +5.348 |
| **`B_full` — Tune (400)** | 3.180 | 5.256 | +2.076 |
| **`B_full` — Calib (300)** | 2.555 | 4.182 | +1.627 |
| **`B_full` — Test (300)** | 2.496 | 4.046 | +1.550 |
| **Tổng `B_full` (2.000 ảnh)** | **16.569** | **27.170** | **+10.601 (+64,0%)** |

Có **1.901 / 2.000 ảnh (95,05%)** thay đổi giá trị `B_full` (sai khác tối đa `23` edit-units/ảnh).

![Biểu đồ đối chiếu T-04 giữa hai ngưỡng](dual_threshold_comparison.png)

## 2. Lý do Kỹ thuật & Vận hành Nhóm Chọn Giữ Bản v2 (`0.50 / 0.75`, ghép 1 lượt)

1. **Thực tế chất lượng box gán nhãn (IoU `[0.50, 0.75)` không phải zero-edit):** Với bài toán bounding box giao thông (BDD100K), nhiều khung AI đạt `IoU` từ `0.50` đến `0.74` vẫn ôm lỏng lề xe/biển báo; người gán nhãn chuẩn vẫn phải kéo lại mép khung (`resize`). Việc nâng `keep_iou` từ `0.50` lên **`0.75`** tránh đánh giá lạc quan quá mức số `TP` miễn phí công sửa (`23.176 → 14.823`).
2. **Thao tác thực tế với box lệch nặng (`IoU < 0.50`):** Khi AI dự đoán khung chỉ trùng `0.10–0.49` (đặc biệt trên xe nhỏ, cụm đông), người gán nhãn trong CVAT thường xóa box lệch rồi kéo box mới nhanh hơn căn 4 cạnh từ vị trí lệch xa; nên nâng `pair_iou` lên **`0.50`** phản ánh đúng cặp `delete + add` (`+2.214` cặp) thay vì coi tất cả `0.10–0.49` là `resize`.
3. **Nhất quán với phiếu rà tay 20 ảnh:** Bản v2 đã được Hoàng Nhật Anh rà 20 ảnh theo `pair_iou=0.50, keep_iou=0.75` (`02_human_review_completed.json`) và Phạm Mạnh Hùng khóa cùng 4 ca sửa GT trên `Tune`. Ghi nhận rõ sự khác biệt với R2 gốc (`16.569` vs `27.170`) để không diễn giải nhầm khi so sánh chéo.
