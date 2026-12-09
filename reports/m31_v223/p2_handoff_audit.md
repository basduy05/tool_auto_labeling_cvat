# Báo cáo tiếp nhận & kiểm chứng gói huấn luyện AL từ P2

> **Thời điểm kiểm tra:** `2026-12-09 10:42 (SE Asia Standard Time)`  
> **Người thực hiện (P5):** Đỗ Huy Kiên (`v223/eval`)  
> **Lưu ý nguyên tắc:** Số liệu `calib_map50` dưới đây chỉ là chỉ số tham chiếu trên `Calib` từ `results.csv` của Colab, **KHÔNG** phải kết quả trên tập `Test` khóa (`map50_all = null` cho tới khi chấm 5 checkpoint trên 1.000 ảnh `Test`).

## Gói: `P2_Random_All_Rounds_Handoff.zip`

- **Thí nghiệm:** BDD100K Random baseline, seed 31
- **Trạng thái huấn luyện / Test:** `all_5_model_rounds_completed` · `test_evaluated=False`
- **Kiểm tra toàn vẹn SHA-256:** `35` tệp khớp 100% (bao gồm toàn bộ checkpoint `last.pt` — không commit nhị phân `.pt` lên Git).
- **Kiểm tra chuỗi chọn ảnh & chống lộ dữ liệu:** 0 trùng lặp giữa các vòng, `labeled_ids` tăng lũy tiến `250 → 500 → 750 → 1000 → 1250`, 0 ảnh `calib`/`test` lọt vào tập train.

| Vòng | Method | Seed | Số ảnh train | `map50_all` (Test) | `ap50_scope` | `calib_map50` *(tham chiếu)* | Thời gian train (phút) | Checkpoint SHA-256 (12 ký tự đầu) |
|---:|---|---:|---:|---:|---:|---:|---:|---|
| 1 | `initial_shared` | 31 | 250 | *(chờ Test)* | *(chờ Test)* | 0.31691 | 5.44 | `348644f1d17d` |
| 2 | `random` | 31 | 500 | *(chờ Test)* | *(chờ Test)* | 0.34324 | 9.75 | `25e51344b443` |
| 3 | `random` | 31 | 750 | *(chờ Test)* | *(chờ Test)* | 0.36173 | 14.45 | `ebea40a08ff7` |
| 4 | `random` | 31 | 1000 | *(chờ Test)* | *(chờ Test)* | 0.38420 | 19.10 | `91b21ae2bd3f` |
| 5 | `random` | 31 | 1250 | *(chờ Test)* | *(chờ Test)* | 0.37732 | 23.55 | `538d09d8c875` |
