# Đánh giá model ứng viên L2250 last (inference 960): so với model đang dùng trong tool

Ngày 09/12/2026. Mục 1–8: đánh giá. Mục 9: đã tích hợp thành lựa chọn thử nghiệm theo kiểu chỉ thêm (add-only); PAL5 và `auto` giữ nguyên.

**Kết luận (cập nhật sau khi đo đủ 4 model, mục 8): NÊN THÊM TÙY CHỌN THỬ NGHIỆM, detector-only, imgsz 960, không làm mặc định.**

- L2250 last có mAP50-95 cao nhất ở cả 3 kích thước. Ở 960: 0,288, so với PAL5 fine-tune 0,278, PAL5 gốc 0,270, L1750 0,283.
- Công sửa nhãn chỉ tốt hơn ~1–2%, gần như ngang bản fine-tune và L1750.
- Tất cả số đo trên Calib500, tập đã dùng để chọn checkpoint. Chưa có Test, 1 seed. Phải chạy Test khóa trước khi cân nhắc làm mặc định.

## 1. Định danh

| | Path | SHA-256 | Ghi chú |
|---|---|---|---|
| Ứng viên | `model/bdd10_l2250_rare_last.pt` (trong ZIP) | `d420109938e2db94a1ea15961df31d71cfb58fa9229bb3c37af6689b04a3802d` | Khớp `file_hashes.json` và manifest; 13/13 file trong gói khớp hash |
| Khởi tạo / đối chứng trong bằng chứng | L1750 best | `28f1040dd823e164…` | **Không có** trên máy này, không có trong git |
| PAL5 gốc (profile ACE `bdd10_round5`) | `runs/pal_v223_archive/round5/checkpoint/last.pt` | `765f50fb64a1…` | Có trong config; **file không có** trên máy này |
| PAL5 fine-tune L1250 (manifest nhắc tới) | ? | `8ac08dfe18f7…` | Không có trên máy này, không có trong git |
| Model BBox mặc định của tool (`/predict`, `auto`) | `bdd10_best.pt` | Registry ghi `47a879aff374…` (detector T-03, không phải PAL5) | **File không có** trên máy này |

`file_hashes.json` nằm chung trong gói nên chỉ chứng minh gói nhất quán, không chứng minh nguồn gốc.

### Trace đường chọn model của tool

1. Widget: dropdown "Model đã cài".
2. `/health`, `/models/evaluate`: chỉ liệt kê file có tên trong `DEFAULT_MODEL_CATALOG` (`detector_adapter.py`).
3. `POST /predict` (`autocvat/api/routes/inference.py`): `auto`/rỗng thành `bdd10_best.pt`.
4. `load_model_with_identity` gọi `resolve_weights(name, allow_fallback=False, expected_sha256=None)`. Hàm này tìm theo thứ tự: `weights/`, thư mục repo, thư mục cha, cwd.

Hai hệ quả:
- **Tool nạp theo tên file, không kiểm hash.** Chép model khác vào `weights/bdd10_best.pt` thì tool vẫn gọi nó là `bdd10_best.pt`. Hash thật chỉ thấy trong `weights_sha256` của phản hồi `/load_model` hoặc `/predict`. Vì thế "model tối ưu từ PAL5" trên máy đang chạy tool **phải xác định bằng hash** (lệnh ở mục 5.1), không suy được từ tên.
- **Tool chạy mọi model BBox ở `imgsz` = 1280** (mặc định server; widget không gửi `imgsz`), với conf 0.20, iou 0.65. Bằng chứng của ứng viên lại đo ở 960, model train ở 640. Chưa có số nào đo ở cấu hình tool thực dùng.

Đường ACE/PAL (`configs/ace_profiles.json`) dùng checkpoint PAL5 gốc `765f50fb…`, imgsz 640, và chỉ dùng cho chấm/đề xuất. Đây là đường riêng, không phải dropdown BBox.

## 2. Kiểm chứng bằng chứng trong gói

| Kiểm tra | Kết quả |
|---|---|
| Hash 13 file | Khớp |
| CSV theo lớp, `calib_comparison_960.json` và manifest | Khớp từng số; `rare_mean` = trung bình AP rider/motorcycle/bicycle (tính lại khớp) |
| Ảnh train (1750 gốc + 500 thêm) so với `split_manifest.jsonl` của bundle PAL5 trong repo | 2250/2250 thuộc `pool`; không ảnh nào cùng group với Calib hay Test. **Kiểm độc lập**, chỉ dùng ID, không đọc GT |
| Checkpoint: quét tĩnh pickle (không nạp, không thực thi) | Chỉ có module chuẩn torch/ultralytics cho YOLO11 (C3k2, C2PSA, Detect) và `set`; không có `os`, `eval`, `getattr`. Tên lớp đúng thứ tự BDD10 canonical. Ultralytics 8.4.208, khởi tạo từ `L1750_best` |
| Chạy lại benchmark | **Không chạy.** Máy này không có checkpoint đối chứng, ảnh/GT Calib, GPU (torch CPU) |

Giới hạn của chính bằng chứng:
- Calib500 đã dùng nhiều lần để tối ưu, kể cả để chọn `last` thay cho `best`.
- Chỉ có 1 seed.
- `research_comparison_eligible: false`; không có Test.
- Gói tự ghi rằng không có lượt chạy GPU độc lập, và không phát lại được thứ tự chọn ảnh (thiếu `prediction_ranks.json`).

## 3. So sánh có trong gói: L2250 last vs L1750, Calib500, imgsz 960

Nguồn: `evidence/calib_comparison_960.json`, `per_class_960.csv`. Tính AP dùng conf 0.001, iou 0.7, max_det 300 (cấu hình đo AP, **không phải** ngưỡng vận hành).

| Chỉ số | L1750 | L2250 last | Δ |
|---|---|---|---|
| Precision | 0,707 | 0,724 | +1,7 điểm % |
| Recall | 0,452 | 0,455 | +0,3 |
| mAP50 | 0,512 | 0,516 | +0,4 |
| mAP50-95 | 0,281 | 0,286 | +0,5 |
| AP50-95 TB rider/moto/bicycle | 0,241 | 0,245 | +0,4 |

### AP50-95 theo lớp, kèm recall chẩn đoán

Recall chẩn đoán đo riêng ở conf 0.3, ghép 1:1 cùng lớp IoU 0.5. Nó không phải recall của validator.

| Lớp | GT | AP L1750 → last | Recall chẩn đoán | Nhận xét |
|---|---|---|---|---|
| truck | 255 | 0,348 → 0,370 (+2,2) | 0,482 → 0,510 | Tăng rõ nhất |
| pedestrian | 766 | 0,297 → 0,310 (+1,3) | 0,508 → 0,539 | Tăng |
| bicycle | 59 | 0,227 → 0,236 (+0,9) | 0,390 → 0,424 | Tăng, nhưng n nhỏ |
| car | 5286 | 0,476 → 0,484 (+0,8) | 0,710 → 0,713 | Tăng nhẹ, FP 1052 → 1020 |
| motorcycle | 38 | 0,237 → 0,245 (+0,8) | 0,395 → 0,447 | n rất nhỏ (+2 TP) |
| traffic light | 1208 | 0,248 → 0,251 (+0,3) | 0,610 → 0,621 | ~ |
| traffic sign | 1767 | 0,299 → 0,295 (−0,4) | 0,546 → 0,547 | ~ / giảm nhẹ |
| bus | 90 | 0,423 → 0,418 (−0,5) | 0,500 → 0,522 | Giảm AP nhẹ |
| rider | 51 | 0,259 → 0,254 (−0,5) | 0,471 → 0,431 | **Giảm** (TP 24 → 22), dù là lớp được nhắm tới |
| train | 2 | 0 → 0 | 0 → 0 | Chỉ 2 GT: không kết luận được, không bỏ lớp |

- Theo kích thước (bin chuẩn 640, conf 0.3), recall nhỏ / vừa / lớn: 0,583 → 0,588 / 0,844 → 0,855 / 0,868 → 0,887.
- Tổng ở conf 0.3: TP 6074 → 6141, FP 2235 → 2184, FN 3448 → 3381, tức khoảng −118 lỗi thêm/xóa trên 500 ảnh (~2%).
- Đây là chỉ số chẩn đoán, **không phải công sửa nhãn**: chưa tính đổi lớp và chỉnh hình học, chưa chọn ngưỡng vận hành.
- Mức tăng nhỏ, các lớp hiếm chỉ chênh vài TP, lại đo trên Calib đã dùng để chọn checkpoint. **Không kết luận chắc chắn được.**

## 4. Ba câu hỏi tách riêng

| Câu hỏi | Trả lời |
|---|---|
| Tương thích kỹ thuật với tool? | **Có, ở mức detector BBox** (YOLO11s, 10 lớp đúng thứ tự BDD10 canonical, tên lớp đã canonical, không cần alias). Còn thiếu: cơ chế `imgsz` theo model (tool cố định 1280); kiểm hash theo ID model; mục trong catalog để hiện trong dropdown |
| Tốt hơn detector đối chứng? | **So với L1750 ở 960 trên Calib: nhỉnh hơn ít, không chắc.** So với model tool đang dùng: **chưa biết**, vì chưa xác định được baseline theo hash và chưa có lượt đo cùng điều kiện |
| Giảm công sửa nhãn thực tế? | **Chưa đo.** Không có số thời gian/thao tác sửa, latency hay RAM/VRAM |

**PAL/ACE:** mọi artifact đều gắn với checkpoint `765f50fb…`, imgsz 640 và cách đếm `pre_nms_count` của P1:
- S1, CLC `lius_clc_v1`, policy `9630a97df923`, correction estimator;
- cache proposal, bộ chấm ảnh mới (`/m31/ace/live/score`).

**Không tái dùng** được cho model mới hay cấu hình 960. Runtime đã tự chặn trường hợp này (`LIVE_WEIGHTS_MISMATCH`, `PROPOSAL_WEIGHTS_MISMATCH`).

Muốn có ACE cho model mới thì phải tạo, theo đúng split và không tune trên Test:
1. S1 mới bằng P1 ở cấu hình cố định;
2. fit CLC trên L;
3. chọn ngưỡng policy trên Calib;
4. đánh giá Test một lần;
5. fit correction estimator trên L/Calib;
6. chạy lại báo cáo đối chiếu `pre_nms_count`.

Trước khi có đủ: **detector-only**, widget ghi "Chưa có điểm ACE cho model này".

## 5. Việc cần làm để trả lời "tốt hơn không" (chưa chạy)

### 5.1 Xác định baseline thật trên máy chạy tool

```powershell
Get-FileHash -Algorithm SHA256 weights\bdd10_best.pt
```

Hoặc gọi `POST /load_model` với model đang chọn, rồi đọc `resolved_path` và `weights_sha256`. Đối chiếu hash với bảng ở mục 1:
- `28f1040d…`: bằng chứng trong gói trả lời trực tiếp;
- hash khác: phải đo lại.

### 5.2 Đo cùng điều kiện (GPU, sau khi có baseline và Calib500)

Cùng ảnh, GT, class mapping, batch, half=False, device. Chạy **từng `imgsz`: 640, 960, 1280** (1280 là cấu hình tool đang dùng).

```powershell
yolo val model=<baseline.pt> data=<calib500.yaml> imgsz=960 batch=16 conf=0.001 iou=0.7 max_det=300 half=False device=0 split=val plots=False
yolo val model=<candidate.pt> data=<calib500.yaml> imgsz=960 batch=16 conf=0.001 iou=0.7 max_det=300 half=False device=0 split=val plots=False
```

Ghi P, R, mAP50, mAP50-95, AP từng lớp, lỗi theo kích thước. Nên có bootstrap theo ảnh cho Δ mAP và AP lớp hiếm, vì chênh vài TP là trong nhiễu.

### 5.3 Công sửa nhãn ở ngưỡng vận hành

- Xuất prediction dạng S1 cho mỗi model ở cấu hình cố định.
- Chọn conf vận hành trên Calib theo `B_full` thấp nhất.
- Chạy `tools/edit_cost_v223.py --split calib` (matcher T-04: pair 0.5, keep 0.75; `B_full` = delete + add + relabel + resize + 2·both).
- So sánh delete, add, relabel, resize theo lớp, và riêng các ảnh có vật nhỏ, cảnh đông, bicycle/motorcycle/rider.

### 5.4 Test khóa

Chỉ sau khi đóng băng model, `imgsz` và conf, chạy một lần theo protocol. Không dùng kết quả để chọn lại.

### 5.5 Đo trên phần cứng đích

Tách 3 phần: thời gian `model.predict` theo ảnh (đã warm-up), tổng độ trễ `/predict` của tool, RAM/VRAM. Đo ở `imgsz` sẽ dùng. 960 tốn hơn 640 khoảng (960/640)² ≈ 2,25 lần pixel.

## 6. Nếu sau đó quyết định thêm: thay đổi tối thiểu, add-only (chưa làm)

- **ID:** `bdd10_l2250_rare_last_960_v1`.
- **File:** `weights/bdd10_l2250_rare_last_960_v1.pt`. Không commit weights; không đổi tên hay ghi đè `bdd10_best.pt` hoặc `last.pt` của PAL5.
- **Registry mới** (ví dụ `configs/detector_models.json`): `{id, file, sha256: d4201099…, class_mapping_id: bdd10_canonical_v1, imgsz: 960, conf mặc định: chọn trên Calib theo công sửa, iou, max_det, status: "experimental", ace_profile: null}`.
- **Sửa code tối thiểu:**
  - `detector_adapter.py`: thêm ID vào catalog, hoặc đọc catalog từ registry;
  - `model_service.load_model_with_identity`: truyền `expected_sha256` từ registry, sai hash thì 409;
  - `routes/inference.py`: lấy `imgsz` mặc định theo model khi request không gửi (model cũ giữ 1280);
  - widget không đổi bố cục: model mới chỉ là một dòng trong dropdown, có hậu tố "(thử nghiệm)".
- **Giữ nguyên:**
  - `auto` vẫn trỏ `bdd10_best.pt`;
  - `DEFAULT_MODEL_NAME`, profile `bdd10_round5`, `configs/ace_profiles.json`;
  - các bảng Random/Entropy/PAL gốc.
- **ACE với model mới:** "Chưa có điểm" kèm lý do (runtime đã chặn sẵn vì sai checkpoint). Không gán điểm PAL5.
- **Test cần có:**
  - loader: sai hash → 409; thiếu file → 404, không fallback sang PAL5 hay `bdd10_best.pt` mà vẫn gắn tên mới;
  - inference ở 960: tên lớp và `label_id` CVAT đúng cho cả 10 lớp; ảnh không detection;
  - export CVAT đúng tọa độ;
  - so sánh trước và sau: hash, nội dung `configs/ace_profiles.json`, `DEFAULT_MODEL_NAME`, giá trị `auto`, kết quả `/predict` với `bdd10_best.pt` (cùng ảnh) không đổi.

## 7. Kết quả đo độc lập trên máy này (09/12/2026, CPU, chỉ L2250 last)

Ảnh: 500 ảnh Calib trích từ `D:\bdd100k_images_100k.zip`, khớp SHA-256 500/500 với `split_manifest.jsonl`. GT: `final_round5/data_root/pal_v223_gt` qua `load_verified_gt` (9522 box). Script: `runs_eval/val_one.py`, `runs_eval/effort_one.py` (không commit). Ultralytics 8.4.228, torch CPU.

Tái lập số của gói ở 960: P 0,7243 / R 0,4551 / mAP50 0,5152 / mAP50-95 0,2877 (gói: 0,7243 / 0,4551 / 0,5158 / 0,2863) → khớp.

| imgsz | mAP50-95 | mAP50 | P | R | B_full tốt nhất (conf chọn trên Calib) | B_full @0.30 | predict trung vị |
|---|---|---|---|---|---|---|---|
| 640 | 0,2576 | 0,4675 | 0,734 | 0,407 | 6780 (conf 0,50) | 7710 | 64 ms |
| 960 | **0,2877** | **0,5152** | 0,724 | 0,455 | **6486** (conf 0,55) | 7516 | 306 ms |
| 1280 (mặc định tool) | 0,2723 | 0,4911 | 0,683 | 0,443 | 6572 (conf 0,55) | 7780 | 253 ms |

B_full = delete + add + relabel + resize + 2·both (matcher T-04 khóa, NMS iou 0,65). Ở ngưỡng tốt nhất, phần lớn công sửa là **add** (thiếu box, ~5100/6486). Ngưỡng chọn trên chính Calib nên số "tốt nhất" lạc quan. Thời gian CPU nhiễu (1280 nhanh hơn 960 là bất thường), chỉ dùng làm cỡ độ lớn.

Còn thiếu: chạy cùng bộ đo cho PAL5 gốc `765f50fb…`, PAL5 fine-tune `8ac08dfe…`, L1750 `28f1040d…` (file chưa có trên máy này).

## 8. So sánh 4 model cùng điều kiện (09/12/2026, CPU, Calib500)

Checkpoint lấy từ `Downloads/PAL5_Finetuned_L1750_Checkpoints.zip`, hash khớp: PAL5 gốc `765f50fb…`, PAL5 fine-tune `8ac08dfe…`, L1750 `28f1040d…`. Quét tĩnh pickle sạch. Cùng script, ảnh, GT, conf 0,001 / iou 0,7 (AP) và NMS 0,65 + matcher T-04 (công sửa). L1750 ở 960 cho 0,2829 (gói báo 0,2814) → khớp.

### Ở imgsz 960 (tốt nhất cho cả 4 model)

| Model | mAP50-95 | mAP50 | P | R | B_full tốt nhất (conf) | B_full @0,30 |
|---|---|---|---|---|---|---|
| PAL5 gốc | 0,2698 | 0,4944 | 0,699 | 0,434 | 6652 (0,55) | 7759 |
| PAL5 fine-tune | 0,2782 | 0,5019 | 0,724 | 0,442 | 6564 (0,50) | **7429** |
| L1750 | 0,2829 | 0,5111 | 0,707 | 0,452 | 6533 (0,50) | 7607 |
| **L2250 last** | **0,2877** | **0,5152** | 0,724 | **0,455** | **6486** (0,55) | 7516 |

### mAP50-95 theo imgsz

| Model | 640 | 960 | 1280 (mặc định tool) |
|---|---|---|---|
| PAL5 gốc | 0,241 | 0,270 | 0,258 |
| PAL5 fine-tune | 0,249 | 0,278 | 0,266 |
| L1750 | 0,258 | 0,283 | 0,264 |
| L2250 last | 0,258 | **0,288** | **0,272** |

### AP50-95 theo lớp ở 960

| Lớp | PAL5 | PAL5 ft | L1750 | L2250 |
|---|---|---|---|---|
| pedestrian | 0,297 | 0,306 | 0,299 | **0,312** |
| rider | 0,224 | 0,245 | **0,262** | 0,256 |
| car | 0,466 | 0,473 | 0,476 | **0,484** |
| truck | 0,324 | 0,346 | 0,350 | **0,371** |
| bus | 0,394 | 0,372 | **0,424** | 0,419 |
| motorcycle | 0,246 | **0,279** | 0,239 | 0,246 |
| bicycle | 0,218 | 0,235 | 0,230 | **0,238** |
| traffic light | 0,238 | 0,239 | 0,249 | **0,253** |
| traffic sign | 0,290 | 0,285 | **0,301** | 0,297 |
| train (2 GT) | 0 | 0 | 0 | 0 |

### Đọc kết quả

- **Detector:** L2250 tốt nhất trên 6/9 lớp có dữ liệu và trên mAP tổng ở mọi imgsz. Hơn PAL5 fine-tune ~1 điểm mAP50-95, hơn PAL5 gốc ~1,8.
- **Lớp hiếm:** motorcycle tốt nhất là PAL5 fine-tune (0,279 so với 0,246), rider tốt nhất là L1750. GT rất ít (38/51/59), nên chênh vài box.
- **Công sửa:** L2250 6486 so với L1750 6533, fine-tune 6564, PAL5 6652 (−1,7% so với PAL5 gốc). Ở conf cố định 0,30 thì fine-tune thấp nhất. Chênh lệch nhỏ, ngưỡng chọn trên Calib.
- **imgsz:** 960 tốt hơn 1280 với cả 4 model. Tool hiện chạy 1280; đổi mặc định là quyết định riêng, không nằm trong lượt này.
- **Tốc độ CPU:** 640 ~65–70 ms/ảnh; 960 và 1280 ~130–310 ms, nhiễu. Cần đo lại trên máy đích.
- **Giới hạn:** Calib đã dùng để chọn checkpoint L1750/L2250 nên kết quả nghiêng về chúng; chưa có Test, 1 seed, chưa bootstrap, chưa có thời gian sửa thật trên CVAT.

## 9. Đã tích hợp (add-only, thử nghiệm)

| Thành phần | Thay đổi |
|---|---|
| `configs/detector_models.json` (mới) | Registry: `bdd10_l2250_rare_last_960_v1`, file `bdd10_l2250_rare_last_960_v1.pt`, SHA-256 `d4201099…`, imgsz 960, 10 lớp BDD10, `status: experimental`, `ace_profile: null` |
| `autocvat/services/detector_registry.py` (mới) | Đọc và kiểm registry (tên file, hash 64 hex, imgsz bội 32, không trùng) |
| `autocvat/services/model_service.py` | Catalog = catalog cũ + file trong registry. Model trong registry: bắt buộc đúng hash (sai → 409), thiếu file → 404, không fallback; kiểm tên lớp sau khi nạp; identity có `registry_id`, `default_imgsz` |
| `autocvat/api/routes/inference.py`, `inference_requests.py` | `imgsz` không gửi → lấy theo model (registry 960, còn lại 1280 như cũ). Gửi `imgsz` thì dùng đúng giá trị gửi |
| `autocvat/api/routes/system.py` | `/health` thêm `model_titles` |
| `web_client/src/ui/controller.js.part` + bundle | Dropdown hiện tiêu đề "… (thử nghiệm)" nếu có; bố cục không đổi |
| `tests/test_detector_registry.py` (mới) | 14 test: nạp đúng hash, sai hash, thiếu file không fallback, sai tên lớp, catalog, imgsz theo model (form + JSON), PAL5/`auto`/profile ACE không đổi |

**Không đổi:** `DEFAULT_MODEL_CATALOG`, `DEFAULT_MODEL_NAME`, `auto` → `bdd10_best.pt`, conf 0,20 / iou 0,65, `configs/ace_profiles.json`, checkpoint PAL5, các bảng Random/Entropy/PAL. Chấm ACE không áp dụng cho model mới (runtime ACE vẫn chỉ nhận checkpoint `765f50fb…`).

### Cài model trên máy chạy tool

Weights không có trong git. Chép file ứng viên vào `weights\` đúng tên rồi kiểm hash:

```powershell
Copy-Item <đường dẫn>\yolo11s_tool_L2250_last.pt weightsdd10_l2250_rare_last_960_v1.pt
Get-FileHash -Algorithm SHA256 weightsdd10_l2250_rare_last_960_v1.pt
```

Hash phải là `d420109938e2db94a1ea15961df31d71cfb58fa9229bb3c37af6689b04a3802d`. Khởi động lại server, bấm Kết nối trong widget: dropdown có "BDD10 L2250 rare last @960 (thử nghiệm)".

### Đã kiểm trên máy này

- `/health`: model có trong `installed_models`, `sha256_matches: true`, `default_imgsz: 960`, `ace_profile: null`.
- `/predict` với một ảnh Calib, không gửi imgsz: chạy ở 960, 12 box, bằng đúng số box khi gọi ultralytics trực tiếp ở 960 (ở 1280 là 15); `label_id` theo đúng mapping CVAT; identity trả hash `d4201099…`.
- `/load_model` với hash PAL5 → 409. `bdd10_best.pt` không cài → 404 như cũ.
- Chưa thử trên CVAT thật.
