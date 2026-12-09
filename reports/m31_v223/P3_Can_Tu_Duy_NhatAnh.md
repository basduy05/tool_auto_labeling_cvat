# P3 cần gì từ Duy (P1) và Nhật Anh (P2) để chạy PAL trên dữ liệu thật

- Người lập: Cường (P3), ngày 08/12/2026.
- Đầu vào: S3 và GT bàn giao của Hùng, S3 có SHA `090643b3…0676`.
- Đã chạy thử toàn luồng `pal_select` trên S3 và GT thật, với S1 và S4 giả: 11.500 ảnh chạy hết khoảng 17 giây, validator đạt, chỉ mở GT của 750 ảnh.
- Chỉ còn thiếu S1 và S4 thật, cùng cách nối vào vòng AL.

## Duy (P1): S1, tức `predictions.jsonl`, cho mỗi vòng

1. **Đủ ảnh:** mỗi ảnh trong S3 có đúng một dòng, tổng **11.500 dòng**, gồm cả Test và Calib. Dùng `image_id` đúng như trong S3.
2. **Schema:** `m31/schema/pal_v1/s1_prediction.schema.json`. Mỗi dòng có:
   - `run_id`, `round_id`, `detector_id`.
   - `weights_sha256`: SHA thật của file `.pt` dùng ở vòng đó; với dữ liệu thật không được để `null`.
   - `image_sha256`: bằng `sha256` của ảnh đó trong S3.
   - `image_width`, `image_height`: bằng giá trị trong S3, theo pixel của ảnh gốc.
   - `pre_nms_method`, `boxes`, `extensions`.
3. **Model:** YOLO11s pretrained COCO, fine-tune trên tập đã gán nhãn của chính vòng đó (vòng 1 là 250 ảnh khởi tạo). Không dùng `bdd10_best.pt`.
4. **Mỗi box có:**
   - `box_id`: không trùng trong cùng một ảnh.
   - `class_name`: một trong 10 lớp BDD10, viết đúng như trong `class_names`.
   - `xyxy`: theo pixel ảnh gốc, nằm trong khung ảnh.
   - `conf`: không thấp hơn `conf_threshold` khai trong manifest.
   - `pre_nms_count`.
5. **`pre_nms_count` là đặc trưng chính của LIUS.** Đây là số box ứng viên trước NMS được gán vào box cuối, theo các tham số khai trong `inference_config`: `pre_nms_topk`, `pre_nms_assign_iou`, `pre_nms_same_class`.
   - `pre_nms_method` dùng `exact_iou_assigned`, hoặc `approximate_relaxed_nms` nếu chỉ tính gần đúng.
   - Nếu không lấy được thì đặt `pre_nms_method = "unavailable"` và mọi box có `pre_nms_count = null`. Khi đó LIUS tự chuyển sang chỉ dùng `conf`, kết quả kém hơn.
6. **Không có trường GT nào** trong S1 (`gt`, `gt_boxes`, `targets`, …). Validator sẽ chặn nếu có.
7. **Gửi kèm tham số inference đã dùng:** `imgsz`, `conf_threshold`, `nms_iou`, `pre_nms_topk`, `pre_nms_assign_iou`, `pre_nms_same_class`. Nhật Anh ghi các giá trị này vào `contract_manifest.json`.

## Nhật Anh (P2): S4, manifest, bundle mỗi vòng, và cách nối vòng AL

1. **S4, gồm `embeddings.npy` và `embedding_ids.json`:**
   - Một vector cho mỗi ảnh trong S3 (11.500 vector), `float32`, kích thước N×D, đã chuẩn hóa L2.
   - Thứ tự hàng đúng theo `image_ids`; `image_sha256s` khớp S3.
   - `embedding_sha256` là SHA của file `.npy`.
   - Ghi rõ `encoder_id` và `encoder_revision`.
   - Schema: `s4_embeddings.schema.json`. Nhớ có trường `extensions`.
2. **`contract_manifest.json`** theo schema `bundle_manifest`:
   - `is_fixture: false`.
   - `run_id`, `round_id`, `detector_id`, `weights_sha256`: trùng với S1.
   - `class_names` theo thứ tự BDD10.
   - `inference_config` do Duy cung cấp.
   - `files` trỏ tới S1, S2, S3, S4.
3. **Bundle vòng k:** một thư mục gồm manifest, S1, S3, S4.
   - S2 để một file rỗng làm chỗ trống; P3 ghi S2 ra thư mục khác.
   - S3 trong bundle là S3 gốc của Hùng, cộng thêm `labeled_round` cho các ảnh đã chọn ở các vòng trước, giá trị không lớn hơn k. **Không sửa file S3 gốc**; chỉ sửa bản sao trong bundle.
4. **GT của ảnh mới gán nhãn:** sau mỗi vòng, đặt GT của các ảnh vừa chọn vào đúng `gt_path` dưới `--data-root`, lấy từ kho oracle của Hùng.
   - P3 chỉ đọc GT của Calib và ảnh có `labeled_round ≤ k`.
   - Nếu `gt_path` của ảnh nào cần đọc mà thiếu file thì CLI báo lỗi; nếu GT nằm ngoài phạm vi được phép thì guard chặn với mã thoát 2.
5. **Cách gọi P3 từ `pal_al_loop.py`, cần chốt một trong hai cách:**
   - CLI:
     ```
     python -X utf8 tools/pal_select.py <bundle_k> --data-root <thư_mục_chứa_pal_v223_gt> --out <run>/round_k --budget 250 --validate --skip-image-hash
     ```
   - Hoặc endpoint `POST /m31/pal/select`, body `{"bundle", "data_root", "out", "budget": 250, "validate": true, "skip_image_hash": true}`. Nếu đường dẫn nằm ngoài repo thì đặt biến môi trường `AUTOCVAT_PAL_ROOTS`.
6. **Đọc kết quả:** đọc `<out>/selection.json`. Các ảnh trong `selected` nhận `labeled_round = next_labeled_round` ở bundle vòng sau.
   - `assessments.jsonl` là S2 cho Kiên.
   - `clc_params.json` dùng cho Fig. 2.
7. **Mã thoát:** `0` thành công, `1` lỗi đầu vào hoặc hợp đồng, `2` guard GT bị kích hoạt. Vòng lặp phải dừng khi mã khác 0.
8. **Validator:** P3 đã thêm `--gt-scope labeled` và `--skip-image-hash` vào `tools/validate_pal_contract.py`. Mặc định vẫn là kiểm GT của mọi ảnh như cũ, vì gói thật không có GT Test.
   - Nhật Anh xem lại thay đổi này, vì validator là file chung.
   - `pal_select --validate` luôn dùng chế độ `labeled`.

## Nên gửi sớm một mẫu nhỏ

- Duy và Nhật Anh nên gửi trước một bundle khoảng 50 ảnh lấy từ S3 thật, có đủ S1, S4 và manifest.
- P3 chạy `pal_select --validate` trên bundle đó để bắt lỗi định dạng trước khi chạy cả 11.500 ảnh.
