# Review T-02 — Thu thập dữ liệu & khóa split theo scene

- **Task:** `T-02` (Phụ trách: Phạm Mạnh Hùng · Review: Nguyễn Bá Duy)
- **Ngày review:** `2026-12-02`
- **Nguồn bàn giao:** Gói `outputT02` (đã kiểm tra, gộp phần chuẩn vào `data/` & `reports/`, giải nén ảnh/nhãn cục bộ vào `data/raw/` được `.gitignore` loại trừ, và xóa bỏ các tệp/zip trùng lặp).
- **Trạng thái dữ liệu:** `exploratory` (chờ xác minh provenance checkpoint ở `T-03` trước khi khóa chính thức).

## 1. Kết quả kiểm tra đã xác thực

| Hạng mục kiểm tra | Kết quả đo thực tế | Trạng thái |
|---|---|---|
| Quy mô tập Development | `2.000` ảnh (`MetaTrain=1.000`, `Tune=400`, `Calib=300`, `Test=300`) | Đạt |
| Quy mô tập Pilot | `30` ảnh trong [pilot_manifest.jsonl](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/data/pilot_manifest.jsonl) | Đạt |
| Tập Tune200 & Smoke20 | `200` ảnh `benchmark_tune=true` (100% nằm trong `Tune`), `20` ảnh `benchmark_smoke=true` (tập con của `Tune200`) | Đạt |
| Kiểm tra rò rỉ (10 cặp split) | `0` trùng `scene_id`, `0` trùng `image_sha256`, `0` trùng `image_id` giữa tất cả 5 tập (`MetaTrain`, `Tune`, `Calib`, `Test`, `Pilot`) | Đạt |
| Loại trừ dữ liệu bàn giao cũ | Đã quét `10.000` cặp nguồn BDD100K `val`, loại `277` ảnh trùng hash bàn giao trước + `2` ca trùng scene/hash | Đạt |
| Toàn vẹn tệp & SHA-256 | `2.000/2.000` ảnh JPG trong [manifest.jsonl](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/data/manifest.jsonl) tồn tại đúng đường dẫn cục bộ; kiểm tra mẫu 10/10 cặp ảnh+GT trong `Tune200` khớp SHA-256 `0` sai lệch | Đạt |
| Giữ nguyên GT gốc | Không tự xóa box nhỏ/che khuất (`gt_boxes_nonpositive_extent_preserved`: 4 ở `MetaTrain`, 3 ở `Test`) | Đạt |

## 2. Lưu ý & Giới hạn cần giữ trung thực

1. **Nguồn dữ liệu từ `BDD100K val`:** Toàn bộ `2.000` ảnh dev và `30` ảnh Pilot đều có `source_split = "val"`. Vì `detector_provenance` chưa xác minh (`status: "unverified"`), nếu chọn một checkpoint BDD10 đã từng dùng `val` để train/select model thì tập này **không độc lập** cho checkpoint đó. Do đó giữ nhãn `exploratory` cho tới `T-03`.
2. **Lớp hiếm `train`:** Có `2` box ở `MetaTrain`, và **`0` box** ở `Tune`, `Calib`, `Test`, `Pilot`. Khi báo cáo kết quả theo lớp phải ghi `N/A (n=0)`, không ghi `100%` hay `0%` giả.
3. **Mức độ `scene_id`:** Khóa theo `bdd100k_keyframe_name` (mức clip đơn lẻ), chưa có ánh xạ cảnh vật lý liên-clip và chưa kiểm tra near-duplicate bằng perceptual hash.
4. **Phần GT chưa có trong gói bàn giao cục bộ:**
   - Gói `Development2000` chỉ chứa ảnh JPG + manifest inference; hiện mới có **200 GT JSON của `Tune200`** ở `data/raw/bdd100k/labels/100k/val/`.
   - **1.800 GT JSON còn lại** (`MetaTrain`, `200` ảnh `Tune` còn lại, `Calib`, `Test`) và **30 ảnh + GT ẩn của `Pilot`** chưa có trong gói tải về này — cần Hùng bàn giao bổ sung cho các bước `T-04`, `T-13`, `T-14`, `T-16` và giao riêng cho Nhật Anh QC ở `T-20`.

## 3. Cấu trúc đã gộp vào repo

- [data/manifest.jsonl](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/data/manifest.jsonl) — Manifest 2.000 ảnh dev
- [data/split_registry.json](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/data/split_registry.json) — Registry khóa split, exclusions và provenance placeholder
- [data/pilot_manifest.jsonl](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/data/pilot_manifest.jsonl) — Manifest metadata 30 ảnh Pilot (không lộ GT)
- [data/tune200_manifest.jsonl](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/data/tune200_manifest.jsonl) & [data/development2000_inference.jsonl](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/data/development2000_inference.jsonl) — Manifest phục vụ `T-03`
- [data/BDD100K_DATA_LICENSE.rst](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/data/BDD100K_DATA_LICENSE.rst) — Giấy phép dữ liệu BDD100K
- [reports/data_validation.json](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/reports/data_validation.json) — Báo cáo kiểm tra phân bố & overlap
- `data/raw/` — Ảnh & GT giải nén cục bộ (được `.gitignore` loại trừ khỏi Git)
