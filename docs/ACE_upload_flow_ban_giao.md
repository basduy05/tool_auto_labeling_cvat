# Bàn giao: luồng upload → chấm → định tuyến → xác nhận → CVAT (2026-12-10)

Đây là phần tiếp theo của [ACE_ops_route_Full_Hybrid_Manual.md](ACE_ops_route_Full_Hybrid_Manual.md). Hướng dẫn cho người dùng nằm ở [HUONG_DAN_SU_DUNG_Full_Hybrid_Manual.md](HUONG_DAN_SU_DUNG_Full_Hybrid_Manual.md).

## 1. Nguyên nhân lỗi trong ảnh chụp

Ảnh chụp cho thấy:
- "0 model BBox đã cài";
- thiếu `runs/ace_ops/ops_policy.json`;
- thiếu báo cáo xác minh pre_nms_count;
- MANUAL (chưa chấm được), 0/0, nhưng vẫn báo "Đã chấm".

Có ba nguyên nhân chồng lên nhau.

1. **Artifact không đi theo code.** `runs/ace_ops/ops_policy.json` và `runs/ace_live/prenms_validation_round5.json` nằm trong `runs/`, thư mục bị `.gitignore` (dòng 53). Chúng chỉ có trên máy đã sinh ra chúng. Máy kéo `main` về thì không có, nên server báo thiếu đúng hai file này. Trên máy phát triển, cả hai file đều có và preflight báo đủ 5/5 thành phần.
2. **Code cũ bỏ qua detector khi bộ trích chưa được xác minh.** `AR.score_live` trả `unavailable` *trước khi* chạy detector, nên không có prediction nào. Lớp định tuyến nhận 0 box và giao diện hiện 0/0.
3. **Thông báo thành công giả.** Widget luôn ghi "Đã chấm…" sau khi HTTP 200, không đọc trạng thái nghiệp vụ trong response.

Ngoài ra còn hai điểm gây hiểu nhầm:
- "0 model BBox đã cài" là số model trong **catalog `/predict`** (thư mục model chung), không phải detector của profile ACE. Nút A dùng `live_detector.weights` của profile.
- Có một lỗi cache phụ: runtime của profile không theo dõi file `ops_policy`. Nếu sinh policy sau khi server đã chạy, server cũ vẫn báo thiếu cho tới khi khởi động lại. Lỗi này đã sửa: `ops_policy` giờ nằm trong fingerprint của `runtime_for`.

## 2. Hành vi sau khi sửa

### 2.1 Preflight từng thành phần

Gọi `GET /m31/ace/preflight?profile=`. Endpoint này cũng được nhúng trong `GET /m31/ace/ops/status`.

| Thành phần | Kiểm tra | Trạng thái |
|---|---|---|
| detector | `live_detector.weights` có tồn tại, SHA-256 có đúng checkpoint của bundle | ok / missing / mismatch |
| extractor | báo cáo `prenms_validate` có tồn tại, có khớp S1/CLC/checkpoint/config | ok / missing / incompatible / unknown |
| scorer | CLC và effort policy đã nạp | ok / unavailable |
| correction | artifact correction estimator | ok / unavailable |
| ops_policy | policy vận hành và binding | ok / missing / incompatible |

Mỗi mục có `message` (nguyên nhân) và `fix` (lệnh hoặc hành động khắc phục chính xác). Không có cờ `ready=true` chung; `capabilities` (prelabel / score / route_full_hybrid) được suy ra từ các mục trên.

### 2.2 Trạng thái từng bước

Mỗi lượt xử lý trả về `stages`: input, prelabel, scoring, routing. Mỗi bước có `status` và `message` riêng, kèm `outcome`:

| outcome | Nghĩa | Hiển thị |
|---|---|---|
| SCORED | detector chạy, đã chấm | "Đã chấm…" |
| NO_DETECTION | detector chạy thật, 0 detection, đã chấm | "Đã chấm: … không coi là ảnh sạch" |
| PREDICTION_UNSCORED | có prediction, scorer bị chặn | **giữ và vẽ** prediction với nhãn "CHƯA CHẤM", gửi 0 box, chỉ Manual |
| EMPTY_UNSCORED | detector chạy, 0 detection, chưa chấm | thông báo riêng |
| PRELABEL_NOT_RUN | detector không chạy (do guard) | "Chưa tạo pre-label: …" kèm cách khắc phục; **không** hiện như 0 detection |
| ANNOTATION_UNSCORED | annotation upload không có đầu vào hợp lệ cho CLC | box hiển thị, lý do công khai |
| TECHNICAL_ERROR / INPUT_ERROR | lỗi kỹ thuật / đầu vào | chi tiết lỗi (mã, thông điệp) |

Frontend chỉ coi là "đã chấm" khi `stages.scoring.status` là `ok` hoặc `no_detection`. Khi chưa đánh giá, giao diện ghi "Chưa đánh giá", **không** hiện 0/0 hay số công sửa.

Khi bộ trích chưa được xác minh, detector vẫn chạy (nếu có weights đúng hash) và prediction được trả về với `pre_nms_count = null` ("chưa xác minh"). Tool **không** điền count = 1, không dùng số box sau NMS, và không dùng confidence thay thế.

### 2.3 Màn hình độc lập `/m31/ace/app`

Đây là luồng sản phẩm chính và **không cần CVAT** cho tới bước xác nhận.

1. **Upload** ảnh, ZIP và một file annotation. Định dạng nhận được:
   - COCO JSON;
   - CVAT XML for images;
   - YOLO txt + classes.txt;
   - record `m31.pal.prediction.v1` (.jsonl).
2. **Kiểm tra:**
   - ảnh hỏng;
   - ảnh trùng tên (lỗi) hoặc trùng nội dung (cảnh báo);
   - EXIF orientation;
   - mục annotation không khớp ảnh nào;
   - ảnh không có annotation, hoặc annotation rỗng;
   - lớp ngoài model;
   - box lỗi hình học (âm, ngược, ra ngoài ảnh);
   - box thiếu confidence.

   Có `dataset_id` và `image_id` riêng, không phụ thuộc Job CVAT. `annotations_original.json` chỉ ghi một lần và được khóa bằng SHA-256; nếu bị sửa ngoài tool thì tool từ chối dùng tiếp. Toàn bộ lưu ở `runs/ace_datasets/<id>/`, nên refresh trang không mất dữ liệu (trang nhớ dataset gần nhất).
3. **Xem trước:** hai chế độ, "Annotation/prediction gốc" và "Bản nháp sẽ áp dụng". Mỗi box có chữ (GỬI / XEM LẠI / KHÔNG GỬI / GỐC / CHƯA CHẤM / LỖI) và kiểu viền riêng, không chỉ phân biệt bằng màu. Tọa độ tính theo % kích thước ảnh gốc, nên vẫn đúng khi co giãn hoặc thu phóng. Box trên ảnh và dòng trong danh sách liên kết hai chiều.
4. **Xử lý từng ảnh hoặc cả dataset**, theo một trong hai nguồn:
   - **Annotation đã upload:** chỉ chấm khi đó là record có nguồn gốc chứng minh được, tức là (a) record S1 đúng nguyên văn của bundle và đúng byte ảnh, hoặc (b) record live do bộ trích đã xác minh tạo ra, đúng checkpoint và đúng ảnh. Với annotation thường, tool báo "chưa chấm được" kèm lý do. Tool không dùng 0,55, không suy đặc trưng từ hình học, và không chạy detector rồi gán điểm của nó cho annotation.
   - **Pre-label từ detector của profile:** dùng cùng engine với widget.
5. **Bản nháp:**
   - chọn tuyến (tuyến bị chặn thì không chọn được);
   - tick box ở Hybrid;
   - sửa lớp hoặc tọa độ box sẽ gửi;
   - override bắt buộc có lý do.

   Box đã sửa giữ "điểm trước sửa" nhưng được đánh dấu điểm không còn hợp lệ. Công sửa vẫn là ước lượng trên bộ box gốc, không trừ đi box bị loại. Nếu ảnh được xử lý lại, bản nháp cũ bị đánh dấu hết hiệu lực.
6. **Áp dụng CVAT** (chỉ ở bước này):
   - **Lập kế hoạch** chỉ đọc: Job có sẵn, hoặc Task mới (có thể kèm Project). Tool map ảnh sang frame theo tên file, map nhãn theo tên, kiểm tra trùng IoU ≥ 0,9 với shape có sẵn, ghi digest annotation, rồi hiện đích, số box gửi, số ảnh Manual và các mục bị chặn.
   - **Xác nhận ghi:**
     - hộp `confirm` kèm `confirm=true` gửi lên server;
     - ghi journal trước;
     - với Job có sẵn, digest phải còn khớp, nếu không thì từ chối;
     - PATCH một lần;
     - mất phản hồi thì chuyển `unknown` và không gửi lại;
     - GET đọc lại, rồi lưu mapping box → shape ID;
     - chỉ khi đó mới báo `verified`.
   - **Đối soát:** chỉ GET. **Hoàn tác:** chỉ xóa shape của lần đó nếu chưa bị sửa. Task mới không bao giờ bị tự xóa.
   - Một kế hoạch chỉ ghi được một lần. Kế hoạch bị từ chối nếu bản nháp đổi sau khi lập kế hoạch.

Token CVAT nằm trong header `X-CVAT-Token` của từng request, không ghi xuống đĩa và không ghi log.

### 2.4 Widget trong CVAT

Widget vẫn giữ và dùng cùng engine:
- preflight hiện từng dòng;
- các bước hiện riêng;
- prediction chưa chấm vẫn hiện trên preview nhưng không gửi được;
- dòng trạng thái nêu rõ "chưa có gì được ghi vào CVAT".

Dòng "catalog /predict: N model" giờ ghi rõ đó không phải detector ACE.

### 2.5 Legacy

`m31_core/cvat_bridge._filtered_boxes_for_item`: trước đây Hybrid gửi mọi box trừ `drop_candidate` (kể cả box `review`). Giờ Hybrid chỉ gửi box `keep`, Full gửi tất cả, Manual gửi 0.

## 3. File thay đổi

| File | Nội dung |
|---|---|
| `autocvat/services/ace_pipeline.py` (mới) | preflight; `prelabel_and_route`, `score_and_route`; stages/outcome |
| `autocvat/services/ace_dataset.py` (mới) | upload, kiểm tra, parser COCO/CVAT XML/YOLO/m31, xử lý ảnh, bản nháp, thống kê |
| `autocvat/services/cvat_apply.py` (mới) | client CVAT; plan / apply / reconcile / undo |
| `autocvat/api/routes/ace_app.py` (mới) + `app.py` | `/m31/ace/app`, `/m31/ace/preflight`, `/m31/ace/ds/...` |
| `web_client/ace_app/{index.html, app.js, app.css}` (mới) | màn hình độc lập |
| `web_client/src/shared/ace-status.js.part` (mới) | văn bản trạng thái dùng chung cho widget và app |
| `autocvat/services/ops_route_service.py` | dùng pipeline; snapshot lưu stages/outcome; status kèm preflight |
| `autocvat/services/ace_review.py` | fingerprint runtime gồm `ops_policy` |
| `web_client/src/ui/{ops-route, layout, controller}.js.part`, `sources.json`, các bundle | hiển thị preflight/stages; prediction chưa chấm; liên kết box↔dòng; build lại |
| `m31_core/cvat_bridge.py` | Hybrid chỉ gửi `keep` |
| `tests/test_ace_upload_flow.py`, `tests/contract/ace_app_logic.cjs` (mới); `tests/contract/ops_route_widget.cjs` | test |

## 4. Trạng thái trên máy phát triển

Preflight của `bdd10_round5`: detector ok (`765f50fb64a1`), extractor ok, scorer ok (CLC `lius_clc_v1:8957858cf185`, chưa hiệu chỉnh), correction ok, ops_policy ok (`358f9b5b5870`, thử nghiệm / chưa kiểm chứng).

Catalog `/predict` có 1 model (L2250, thử nghiệm). Model này **không** được gán CLC/policy PAL5.

## 5. Kiểm thử và bằng chứng

| Bộ | Kết quả |
|---|---|
| `tests/test_ace_upload_flow.py` | 21/21 đạt |
| `tests/test_ace_ops_route.py` | 21/21 đạt |
| ACE/PAL/correction + build + zip_ingest (201 test) | 199 đạt; 2 lỗi có từ trước, không liên quan: `test_fixture_regeneration_is_deterministic`, và `test_zip_ingest_split` (thiếu `weights/bdd10_best.pt`, lỗi cả ở HEAD) |
| Node 26.15: `ace_app_logic`, `ops_route_widget`, `bbox_widget`, `correction_widget` | PASS cả bốn |
| `tools/build/extension.py --check` | PASS (bundle `dd783181…432b`) |

Chạy thật trên server cục bộ (không ghi CVAT):
- **Upload COCO tự tạo** (3 ảnh Calib, box viết tay, **không phải GT**): báo 2 box lỗi hình học, 1 lớp ngoài model, 1 mục trỏ tới ảnh không tồn tại, 5 box thiếu confidence. Nguồn "annotation" ra ANNOTATION_UNSCORED và hiện box gốc trên ảnh.
- **Nguồn detector trên trình duyệt:** 11 detection, 3,8 s, SCORED, Hybrid (6 gửi / 5 xem lại). Tick thêm 1 box: giao diện cập nhật ngay "gửi 7 box · ĐÂY LÀ OVERRIDE". Lưu khi chưa có lý do bị từ chối; có lý do thì lưu được. Overlay khớp vị trí xe.
- **Endpoint của nút A** (`POST /m31/ace/ops/frame`): SCORED, 17 detection, Hybrid.
- **Ghi CVAT:** chỉ được kiểm thử với CVAT giả lập. Các ca đã chạy:
  - plan không ghi;
  - thiếu confirm thì bị từ chối;
  - ghi xong được verified kèm mapping box → shape;
  - annotation cũ được giữ;
  - áp dụng lần hai bị từ chối;
  - hoàn tác chỉ xóa shape của lần đó;
  - snapshot cũ bị từ chối;
  - box trùng, thiếu nhãn, thiếu frame đều bị chặn;
  - mất phản hồi chuyển `unknown`, đối soát không gửi lại;
  - HTTP 400 chuyển `failed`;
  - Task mới.

  **Chưa ghi lên CVAT thật hay Job 46** vì chưa có Job demo được xác nhận.

## 6. Checklist demo

1. Chạy `Start_AutoCVAT_Server.bat`. Nếu server đang chạy từ trước khi kéo code mới, **khởi động lại**.
2. Mở `http://127.0.0.1:5000/m31/ace/app`, chọn profile, bấm **Kiểm tra cấu hình**. Mục nào ✗ thì làm theo dòng "→" của mục đó:
   - thiếu ops policy: chạy `tools\ace_ops_policy.py` (cần GT Calib);
   - thiếu báo cáo extractor: chạy `tools\prenms_validate.py` với ảnh S1 (không dùng Test);
   - thiếu hoặc sai weights: chép đúng checkpoint `765f50fb…`.
3. Upload ảnh (và annotation nếu có), rồi đọc phần kiểm tra.
4. Chọn nguồn, bấm **Xử lý tất cả** (có nút **Dừng**). Lọc theo tuyến; đọc số đã chấm / chưa chấm được / chưa xử lý.
5. Mở từng ảnh, xem hai chế độ, sửa bản nháp, rồi **Lưu bản nháp**.
6. Ở bước 4, nhập địa chỉ CVAT và token của **Job demo đã xác nhận**, rồi bấm **Lập kế hoạch**. Kiểm tra đích, số box gửi và các mục bị chặn.
7. Bấm **Xác nhận và ghi vào CVAT**, chờ tới khi thấy `[verified]`. Mở Job trên CVAT rồi **tải lại trang** để thấy box.
8. Thử **Hoàn tác**: chỉ các shape vừa tạo bị xóa.

Widget trong CVAT: tab Pre-label → nút A. Phần đầu thẻ hiện preflight và các bước; khi chưa chấm được, prediction vẫn hiện với nhãn "CHƯA CHẤM" và chỉ cho Manual.

## 7. Giới hạn còn lại

- **Annotation thường** (COCO/XML/YOLO từ người hoặc model khác) **chưa chấm được** bằng bộ hiện tại. CLC cần confidence và pre_nms_count của chính checkpoint profile. Muốn chấm được cần một trong hai hướng, do P1/P2 quyết:
  - một scorer cho annotation ngoài (đặc trưng chỉ từ ảnh + box, phải fit và kiểm chứng riêng);
  - xuất record m31 từ detector của profile, đã được hỗ trợ.

  Hiện các ảnh này chỉ đi Manual. Tool chưa cho "nhập nguyên annotation chưa chấm vào CVAT"; nếu cần, đó là quyết định sản phẩm.
- **Chưa thử trên CVAT thật.** Endpoint `/api/jobs/{id}/data/meta`, `/api/tasks/{id}/status` và cách CVAT sắp frame của Task mới (`sorting_method: natural`, map theo tên) cần được xác nhận trên phiên bản CVAT của nhóm.
- **Server không biết** Job đang mở trên trình duyệt có chỉnh sửa chưa lưu hay không. Tool dùng digest để phát hiện mọi thay đổi *đã lưu* giữa lúc lập kế hoạch và lúc ghi; người dùng vẫn phải lưu và đóng chỉnh sửa trên CVAT trước khi ghi. Widget trong CVAT kiểm tra được điều này, còn app độc lập thì không.
- **Canvas CVAT đang mở không tự cập nhật**; phải tải lại trang Job.
- **Không có ứng viên "thêm box" có tọa độ thật.** Số box cần thêm chỉ là ước lượng.
- **Policy vận hành vẫn là thử nghiệm / chưa kiểm chứng.** `effort_validated` không bị đổi.
- **Artifact trong `runs/` vẫn không đi theo git.** Mỗi máy phải tự có, và preflight sẽ chỉ ra mục còn thiếu. Nhóm nên chốt một kho artifact có hash.
- **Xử lý cả dataset chạy tuần tự trên CPU**, khoảng 0,2–4 s mỗi ảnh.
