# Báo cáo truy nguồn Checkpoint `weights/bdd10_best.pt` (Bước 0.1 — v2.23)

- **Ngày lập:** 08/12/2026
- **Người phụ trách:** P4 — Phạm Mạnh Hùng
- **Phạm vi:** Bước 0.1 & 0.2 trong kế hoạch cải thiện M31 × AutoCVAT v2.23 (PAL)
- **Commit khảo sát:** `413512c` (nhánh `main`)

---

## 1. Thông tin định danh checkpoint trong repo

Các tệp đã đối chiếu trong kho mã nguồn:
- `data/split_registry.json` (T-02)
- `m31/T02_review.md` (T-02)
- `configs/m31/t03_candidates_frozen.json` (T-03)
- `reports/m31_t03/detector_manifest.json` (T-03)
- `reports/m31_t03/selection.json` (T-03)
- `reports/m31_t03/inference_log.csv` (T-03)

| Hạng mục | Giá trị ghi nhận trong repo |
|---|---|
| Đường dẫn quy ước | `weights/bdd10_best.pt` |
| Candidate ID (T-03) | `bdd10_yolo26s_detectionbench` |
| Kiến trúc / Family | YOLO26s (`BDD10`, 10 lớp đầy đủ) |
| SHA-256 (ghi nhận ở T-03) | `47a879aff374b22093da1744812f15b8b586e3b15b7a9b52a099f4c7d1e43ac0` |
| Nguồn gốc khai báo ở T-03 | `dronefreak/bdd100k-yolo26s` (Hugging Face / DetectionBench) |
| Tệp `.pt` trên máy cục bộ hiện tại | **Không có trong Git** (bị loại trừ bởi `.gitignore`; chưa có tệp vật lý cục bộ để đọc trực tiếp metadata nội bộ của PyTorch/Ultralytics) |

---

## 2. Kết quả truy nguồn dữ liệu huấn luyện và chọn checkpoint

### 2.1. Tập dữ liệu train & chọn checkpoint (theo tài liệu nguồn DetectionBench)
- Theo hồ sơ T-03 (`reports/m31_t03/selection.json`, `configs/m31/t03_candidates_frozen.json`) và tài liệu công khai của bộ benchmark **DetectionBench** (`dronefreak/bdd100k-yolo26s`, tác giả Saumya Saksena):
  - **Tập train:** ~85% tập **BDD100K official `train`** (~59.384 ảnh).
  - **Tập validation (chọn checkpoint `best.pt` trong quá trình train):** ~15% tách có seed từ **BDD100K official `train`** (~10.479 ảnh holdout).
  - **Tập BDD100K official `val` (10.000 ảnh):** Được DetectionBench quy ước dùng làm **tập test cuối cùng**, không đưa vào bước train/val.

### 2.2. Các điểm giới hạn khi kiểm toán độc lập
1. **Chưa có bằng chứng kiểm toán trực tiếp trên tệp weights và log huấn luyện gốc:**
   - Trong repo không có log train gốc, `data.yaml` gốc, hay script tái lập quá trình train của `dronefreak/bdd100k-yolo26s`.
   - Tệp `weights/bdd10_best.pt` không tồn tại trên checkout hiện tại nên chưa đối chiếu trực tiếp SHA-256 với tệp `best.pt` trên Hugging Face và chưa đọc trực tiếp `train_args` bên trong checkpoint.
   - **Lưu ý nguyên tắc:** Mã băm `SHA-256` trong T-03 chỉ xác nhận tính toàn vẹn của tệp giữa các lần chạy nội bộ, **không tự chứng minh** checkpoint chưa từng thấy dữ liệu đánh giá.
2. **Checkpoint đã tham gia bước chọn model trên `Tune200` (BDD100K `val`) tại T-03:**
   - Trong `reports/m31_t03/selection.json`, `bdd10_best.pt` được đánh giá và chọn làm detector khóa dựa trên 200 ảnh `Tune200` (trích từ BDD100K `val`, đạt AP50 = 54,00%).
3. **Không thể dùng cho thí nghiệm Active Learning trên BDD100K `train`:**
   - Vì `bdd10_best.pt` đã được huấn luyện trên toàn bộ tập **BDD100K official `train`** (85% train + 15% val holdout), nếu dùng checkpoint này làm khởi điểm cho vòng Active Learning trên pool 10.000 ảnh lấy từ BDD100K `train` thì model **đã thấy trước dữ liệu pool**.

---

## 3. Phân loại trạng thái provenance (theo 3 mức quy định ở Bước 0)

| Bối cảnh sử dụng | Trạng thái | Giải thích |
|---|---|---|
| Nguồn gốc checkpoint bên thứ ba đối với BDD100K `val` (các số liệu cũ T-03 → v2.22) | **Chưa xác minh provenance** *(ở mức kiểm toán độc lập)* | Có tuyên bố từ tài liệu DetectionBench rằng official `val` không dùng khi train và có SHA-256 nội bộ trong T-03, nhưng thiếu log train gốc và chưa kiểm chứng trực tiếp tệp `.pt` trên Hugging Face; ngoài ra các phát biểu cũ ghi "rò rỉ = 0" chưa tính tới việc chia theo `keyframe_name` và thiếu kiểm tra near-duplicate. |
| Dùng làm detector cho thí nghiệm Active Learning v2.23 (pool từ BDD100K `train`) | **Đã xác nhận leakage** | Model đã được huấn luyện sẵn trên tập BDD100K official `train`, trùng trực tiếp với nguồn ảnh pool của thí nghiệm PAL v2.23. |

---

## 4. Quyết định cho v2.23 (theo Bước 0.2 và Q5)

1. **KHÔNG dùng `weights/bdd10_best.pt`** làm detector cho toàn bộ thí nghiệm Active Learning (Bước 5) và đánh giá chính v2.23.
2. **Detector thay thế đã chốt (Q5):** Sử dụng **YOLO11s pretrained COCO** (chưa từng học dữ liệu BDD100K), fine-tune sạch từ đầu trên tập khởi tạo và từng vòng `Pool` lấy từ **BDD100K `train`**.
3. **Tập đánh giá cuối (`Test`):** Lấy 1.000 ảnh từ **BDD100K `val`**, chia theo nhóm video thật + lọc near-duplicate (`dHash` Hamming ≤ 6), khóa bằng SHA-256 (`data/v223/test.lock.json`) và chỉ đọc ở bước báo cáo cuối.
4. Các số liệu cũ chạy bằng `bdd10_best.pt` sẽ được liệt kê và gán trạng thái chi tiết ở Bước 0.6 (`reports/m31_v223/result_status.md`).

---

## 5. Nguồn dữ liệu và cách chia (S3 v2.23)

- **Ảnh nguồn:** `bdd100k_images_100k.zip` (SHA-256 file ZIP: `afd149eadb49657ef5ad7bb6e9d77cc8b7927a576ee2b475b720028274e02784`), sử dụng thư mục `100k/train` (cho `pool`) và `100k/val` (cho `calib` và `test`).
- **Nhãn nguồn:** BDD100K 2018 per-image JSON trong `bdd100k_labels.zip` (SHA-256 file ZIP: `7f1f9043c70a6ff0788a323cfb914aeced109a37b7150740d670a347c881394a`), đọc từ `frames[0].objects[].box2d` (không phải bản Detection 2020).
- **GT chuẩn hóa:** Schema `m31.pal.ground_truth.v1`, chỉ giữ 10 lớp BDD10 theo `configs/m31/scope_bdd10.json`. Các box có tọa độ không hợp lệ bị loại khi chuẩn hóa (`dropped_invalid_gt_boxes = 65`); file JSON BDD gốc không bị chỉnh sửa.
- **Cách gom nhóm:** Ưu tiên tiền tố phiên BDD (8 ký tự hex đầu của `image_id`, `base_group_source = bdd_session_prefix`), hợp nhất thêm với trùng mã băm `SHA-256` và ảnh gần trùng `dHash Hamming <= 6`. Nhóm có ảnh nằm cả ở `train` lẫn `val` bị loại hoàn toàn (`excluded_cross_source_groups = 10`).
- **Lấy mẫu:** `seed = 31`, `--max-scan-train 20000`, `--max-scan-val 2500` (đã quét thực tế `22.502` ảnh: `20.001` train + `2.501` val, gom thành `12.680` nhóm; chọn chính xác `10.000 pool` [250 ảnh `labeled_round = 1`] + `500 calib` + `1.000 test` thuộc `7.820` nhóm phiên độc lập).
- **Kiểm tra gần trùng giữa các tập:** `dHash Hamming <= 6` và `cosine >= 0.93` của `fast_descriptor` (đặc trưng màu/gradient thủ công bằng OpenCV, **không phải** embedding của model học sâu), so toàn bộ cặp giữa các tập (`11.500/11.500` ảnh được kiểm tra; loại trước `202` nhóm `calib` và `3.525` nhóm `pool` vượt ngưỡng cosine với tập đã khóa).
- **Mã băm định danh gói S3 & khóa Test:**
  - `split_manifest_sha256`: `090643b3b9f373af40ca0870e1f6895baa7c34c555b6fb13d49e4c7fa85f0676`
  - `test_count`: `1000`
  - `test_ids_sha256`: `51fc6d108f30ed616a3ac58a1b1204ff4986043b5f8ff3bfeccc5012e1c0d5d3`
- **Lệnh tái tạo:**
  ```powershell
  python -X utf8 tools/build_split_v223.py --data-root "F:\Projects\M31-Correction-Estimator\data\raw\bdd100k" --images-zip "F:\Projects\M31-Correction-Estimator\data\downloads\bdd100k_images_100k.zip" --labels-zip "F:\Projects\M31-Correction-Estimator\data\downloads\bdd100k_labels.zip" --pool-size 10000 --init-labeled 250 --calib-size 500 --test-size 1000 --max-scan-train 20000 --max-scan-val 2500 --seed 31 --workers 8
  ```
- **Commit nền:** `413512c` (nhánh làm việc `v223/data`).
