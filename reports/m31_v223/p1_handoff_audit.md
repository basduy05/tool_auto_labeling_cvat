# Báo cáo tiếp nhận & kiểm chứng gói inference `Test` từ P1 (`P1_to_P5_Random_Test.zip`)

> **Thời điểm kiểm tra:** `2026-12-09 01:07 (SE Asia Standard Time)`  
> **Người thực hiện (P5):** Đỗ Huy Kiên (`v223/eval`)  
> **Nhánh AL:** `random` · seed `31` · **5** checkpoint trên **1.000** ảnh `Test` đã khóa

## 1. Chuỗi khóa & toàn vẹn (khớp 100%)

| Thành phần | SHA-256 (16 ký tự đầu) | Khớp với |
|---|---|---|
| `test.lock.json` | `dfdec5e12a31b97c` | `origin/v223/data:data/v223/test.lock.json` (P4) và S3 |
| `split_manifest.jsonl` | `090643b3b9f373af` | S3 của P4 |
| `test_inference_config.json` (khóa bởi P2 + P5) | `8b0cf1cb887f498d` | `locked_config_sha256` trong cả 2 profile |

- **Cấu hình inference:** không lệch khỏi đặc tả đã khóa (S1: `conf=0.30`, NMS `0.50`, `max_det=300`; AP: `conf=0.001`, NMS `0.70`, `max_det=300`, `rect`) — so sánh cả trong `test_inference.json` của từng profile.
- **Tập ảnh:** đúng 1.000 `image_id` của split `test`; `image_sha256` và kích thước từng ảnh khớp S3 và `test.lock.json` ở cả 2 profile, mọi vòng.

## 2. S1 (`s1_pal_eval`) theo từng vòng

| Vòng | `run_id` | Checkpoint SHA-256 (12) | Ảnh | Box | Ảnh 0-box | `pre_nms_method` | SHA-256 tệp prediction (12) | Khớp checkpoint P2 |
|---:|---|---|---:|---:|---:|---|---|---|
| 1 | `random_seed31_s1_pal_eval_test_round1` | `348644f1d17d` | 1.000 | 10.233 | 11 | `approximate_relaxed_nms` | `5a5a61a3ccf4` | ✅ |
| 2 | `random_seed31_s1_pal_eval_test_round2` | `25e51344b443` | 1.000 | 11.350 | 1 | `approximate_relaxed_nms` | `b06f9e81812e` | ✅ |
| 3 | `random_seed31_s1_pal_eval_test_round3` | `ebea40a08ff7` | 1.000 | 11.814 | 2 | `approximate_relaxed_nms` | `056d2d1ade71` | ✅ |
| 4 | `random_seed31_s1_pal_eval_test_round4` | `91b21ae2bd3f` | 1.000 | 11.975 | 1 | `approximate_relaxed_nms` | `ffa39000d277` | ✅ |
| 5 | `random_seed31_s1_pal_eval_test_round5` | `538d09d8c875` | 1.000 | 12.874 | 0 | `approximate_relaxed_nms` | `c6da0ef5032f` | ✅ |

- Mỗi dòng S1 qua `s1_prediction.schema.json` + `no_ground_truth`, hình học box hợp lệ, `conf >= 0.30`; `run_id`/`round_id`/`detector_id`/`weights_sha256` của dòng trùng với khai báo của vòng.

## 3. Cache `ap_test_eval` (dùng cho mAP@0.5)

| Vòng | Ảnh | Box | Box ngoài biên ảnh (chưa clip) | SHA-256 tệp (12) |
|---:|---:|---:|---:|---|
| 1 | 1.000 | 269.056 | 2.951 | `b1c10855bbaf` |
| 2 | 1.000 | 262.390 | 2.403 | `f696fed24093` |
| 3 | 1.000 | 265.966 | 3.222 | `8508804fb621` |
| 4 | 1.000 | 262.044 | 2.663 | `0d6c54c40924` |
| 5 | 1.000 | 267.615 | 3.699 | `864704ff8dd3` |

- Thống kê từng tệp (ảnh / box / 0-box / checkpoint) khớp `validation.json` do P1 khai báo: **có**.

## 4. Ghép `box_id` với `S2` của P3

- Vòng 1: **1.000 / 1.000** ảnh `Test` có tập `box_id` S1(P1) trùng khớp S2(P3) (trùng cả thứ tự ở 1.000 ảnh) → có thể ghép `p_tp`/`lius` với `xyxy`/`conf` để chấm Brier, LIUS và Fig. 2/3.

## 5. mAP@0.5 trên `Test` & quy ước đã khóa trước

- **Trạng thái:** Đã tính trên `Test`.
- **Quy ước** (khóa tại `reports/m31_v223/ap_test_prereg_addendum.md` *trước khi* có GT Test): quy ước `ap_per_class` của Ultralytics 8.4 — ghép tham lam theo `conf` giảm dần, cùng lớp, IoU ≥ 0.50; bao lồi precision; trapz 101 điểm; precision = 0 sau recall đạt được cuối; lớp không có GT không vào trung bình (`ultralytics_8.4_ap_per_class_replica_iou50`).
- `map50_all` = trung bình AP@0.5 trên 10 lớp BDD10, toàn bộ 1.000 ảnh `Test` (từ cache `conf=0.001`). **Tuyệt đối không** dùng S1 `conf=0.30` để tính mAP.
- `ap50_scope` = AP@0.5 của lớp trọng tâm trên các ảnh thuộc điều kiện trọng tâm (mặc định `pedestrian × night`) — cần `timeofday` của từng ảnh `Test` từ P4.
- Vòng 1: `map50_all=0.258538` (18.490 GT, 269.056 prediction), `ap50_scope`=*(chưa có GT của lớp trọng tâm trong ô hoặc chưa có metadata điều kiện)*.
- Vòng 2: `map50_all=0.297027` (18.490 GT, 262.390 prediction), `ap50_scope`=*(chưa có GT của lớp trọng tâm trong ô hoặc chưa có metadata điều kiện)*.
- Vòng 3: `map50_all=0.32245` (18.490 GT, 265.966 prediction), `ap50_scope`=*(chưa có GT của lớp trọng tâm trong ô hoặc chưa có metadata điều kiện)*.
- Vòng 4: `map50_all=0.332994` (18.490 GT, 262.044 prediction), `ap50_scope`=*(chưa có GT của lớp trọng tâm trong ô hoặc chưa có metadata điều kiện)*.
- Vòng 5: `map50_all=0.342635` (18.490 GT, 267.615 prediction), `ap50_scope`=*(chưa có GT của lớp trọng tâm trong ô hoặc chưa có metadata điều kiện)*.

## 6. Cập nhật `al_round_metrics.csv`

- Cột `test_predictions_verified=True` cho 5 vòng (prediction trên `Test` của đúng checkpoint P2 bàn giao đã qua kiểm chứng); `map50_all` / `ap50_scope` đã điền và `test_evaluated=True`.

