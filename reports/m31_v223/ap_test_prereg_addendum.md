# Phụ lục đăng ký trước — quy ước tính `mAP@0.5` trên tập `Test` (v2.23)

> **Mã văn bản:** `m31.v223.prereg_ap_test_addendum.v1`  
> **Thời điểm khóa:** `2026-12-09 00:00 (UTC+07:00)` — **trước khi P5 sở hữu hoặc đọc bất kỳ `GT Test` nào, trước khi tính bất kỳ số mAP nào trên `Test`**  
> **Phụ trách (P5):** Đỗ Huy Kiên (`v223/eval`)  
> **Bổ sung cho:** `reports/m31_v223/thresholds_prereg.md` (`m31.v223.prereg.v1`, khóa `2026-12-08 21:15`) — văn bản đó **không bị sửa đổi**  
> **Bối cảnh:** P1 gửi `P1_to_P5_Random_Test.zip` (`23:24` ngày 08/12) chứa cache prediction `conf=0.001` của 5 checkpoint `Random` trên 1.000 ảnh `Test`, nhưng **không kèm `GT Test`** lẫn điểm mAP. P5 khóa quy ước tính trước để kết quả không phụ thuộc vào lựa chọn thực thi sau khi thấy dữ liệu.

---

## 1. Dữ liệu vào (đã kiểm chứng, không thay đổi)

| Thành phần | Giá trị khóa | Bằng chứng |
|---|---|---|
| Cache prediction để tính mAP | `ap_test_eval/random_round{1..5}_predictions.jsonl` (`conf=0.001`, NMS `IoU=0.70`, `max_det=300`, `rect=True`, `multi_label=True`) | `test_inference_config.json` SHA-256 `8b0cf1cb887f498d…` (P2 + P5 chốt), `locked_config_sha256` trùng ở cả 2 profile |
| Tập ảnh | đúng 1.000 `image_id` của `split == "test"` | `test.lock.json` SHA-256 `dfdec5e12a31b97c…`; `image_sha256` từng ảnh khớp S3 |
| Checkpoint | `last.pt` sau 20 epoch của từng vòng | `weights_sha256` trong cache = `checkpoint_sha256` trong gói P2 |
| GT | `m31.pal.ground_truth.v1` do P4 sinh, `gt_sha256` khớp `test.lock.json` | **Chưa có trên máy P5 tại thời điểm khóa** |

**Cấm:** dùng S1 (`conf=0.30`) để tính mAP; dùng `calib_map50` thay cho `map50_all` của `Test`.

## 2. Quy ước ghép và tính AP (khóa)

Thí nghiệm AL khai báo mAP bằng `model.val()` của Ultralytics (P2 chạy trên Colab, Ultralytics `8.4.208`). P5 **không chạy lại model**, mà tính lại từ cache với quy ước tái lập đúng thư viện đó:

1. **Ngưỡng:** `IoU >= 0.50`, cùng lớp (per-class).
2. **Ghép trong từng ảnh** (nguyên tắc `DetectionValidator.match_predictions`, Ultralytics 8.4): duyệt detection theo `conf` **giảm dần**; mỗi detection chọn GT cùng lớp *chưa được nhận* có IoU cao nhất; nếu `IoU >= 0.50` thì đánh dấu TP và GT đó bị nhận (mỗi GT nhận tối đa 1 detection). Detection còn lại là FP.
3. **GT dùng để tính:** toàn bộ box thuộc 10 lớp BDD10. Box GT có `ignore = true` hoặc lớp ngoài BDD10 bị loại khỏi mẫu số (GT `train` ngoài 10 lớp không tồn tại trong bộ dữ liệu huấn luyện của P2).
4. **Tọa độ:** pixel trên ảnh gốc như trong cache (P1 đã đảo letterbox, **không clip**); IoU tính trên tọa độ đó — không clip prediction, không clip thêm GT.
5. **Đường PR:** gộp toàn bộ detection của một lớp theo `conf` giảm dần trên toàn bộ ảnh đang xét; `recall_k = TP_k / n_GT`, `precision_k = TP_k / k`.
6. **AP@0.5 của một lớp** (nguyên tắc `compute_ap`, Ultralytics 8.4): thêm điểm lề `recall = [0, …, recall_cuối, 1.0]`, `precision = [1, …, 0, 0]`; lấy bao lồi precision (max tích lũy từ phải sang trái); nội suy tuyến tính tại 101 điểm recall `0.00, 0.01, …, 1.00`; AP = diện tích hình thang. Hệ quả: precision = 0 cho mọi mức recall **cao hơn** mức recall đạt được cuối cùng.
7. **`map50_all`** = trung bình số học AP@0.5 trên **các lớp có ít nhất 1 GT** trong tập ảnh đang xét; lớp có GT nhưng không có prediction nào được tính AP = 0; lớp không có GT không vào trung bình (đúng `ap_per_class`).
8. Nếu không lớp nào có GT → `map50_all = null` (không báo 0).

Tham số `eps = 1e-16` ở mẫu số recall và `1e-7` ở mẫu số IoU được giữ như trong thư viện. Quy ước được mã hóa trong `tools/eval_v223.py` (`AP_CONVENTION_ID = ultralytics_8.4_ap_per_class_replica_iou50`) và được kiểm chứng bằng test so khớp với chính hàm `match_predictions` / `ap_per_class` của thư viện khi thư viện có sẵn.

## 3. Hai đại lượng báo cáo (định nghĩa khóa)

| Đại lượng | Định nghĩa | Đơn vị trong `al_round_metrics.csv` |
|---|---|---|
| **`map50_all`** | mAP@0.5 theo Mục 2 trên **toàn bộ 1.000 ảnh `Test`** | số thập phân trong `[0, 1]` (cùng đơn vị với `calib_map50` của P2 và `metrics.box.map50` của Ultralytics); báo cáo hiển thị `%` |
| **`ap50_scope`** | AP@0.5 **chỉ của lớp trọng tâm** (`pedestrian`) tính trên **các ảnh `Test` thuộc điều kiện trọng tâm** (`timeofday = night`) — "ô yếu" của Q13 | số thập phân trong `[0, 1]`; `null` nếu ô không có GT của lớp trọng tâm |

Hệ quả cần lưu ý khi đọc: (a) `ap50_scope` là AP của **một lớp trên tập con**, nên có phương sai lớn hơn `map50_all` (ô `pedestrian × night` có ~59 object trên `Calib`); (b) `map50_all` của P5 có thể lệch số thập phân thứ 3–4 so với con số `model.val()` in trên Colab do khác biệt phiên bản thư viện (`8.4.215` cục bộ so với `8.4.208` của P1) và độ chính xác dấu phẩy động — mức lệch này được ghi nhận, không điều chỉnh.

## 4. Cổng để điền `map50_all` / `ap50_scope`

Chỉ điền khi **đồng thời**:

1. `GT Test` có đủ **1.000 / 1.000** file, mỗi file có SHA-256 khớp `gt_sha256` trong `test.lock.json` (từ chối tập GT thiếu ảnh: không tính trên tập con).
2. Gói P1 đã qua `verify_and_ingest_p1_handoff` (hash 10 tệp prediction, chuỗi khóa, schema, checkpoint trùng P2).
3. Không thay đổi tham số nào ở Mục 2–3 sau khi thấy kết quả. Nếu phát hiện lỗi cài đặt, sửa lỗi và ghi lại công khai trong `p1_handoff_audit.md`; không thêm biến thể nào vào bảng chính.

`ap50_scope` cần thêm: bảng thuộc tính ảnh `Test` (`timeofday`) của P4 (`test_slice_metadata.jsonl`). Khi chưa có, `ap50_scope` để trống và `test_evaluated` vẫn là `True` nếu `map50_all` đã tính.

## 5. Trạng thái tại thời điểm khóa

- Đã có: cache prediction 5 vòng `Random` (đã kiểm chứng hash, schema, chuỗi khóa — xem `p1_handoff_audit.md`).
- **Chưa có:** `GT Test` ⇒ `map50_all` và `ap50_scope` **chưa được tính**. Không có số mAP `Test` nào tồn tại khi văn bản này được khóa.
