# Kịch Bản Thuyết Trình Chuyên Sâu: Slide 07 → Slide 22 (M31 × AutoCVAT)

> **Tài liệu gốc & Deck trình chiếu:** [M31_Unified_Master_Deck.html](M31_Unified_Master_Deck.html) · Xem phần mở đầu Slide 01–06 tại [M31_Script_Thuyet_Trinh.md](M31_Script_Thuyet_Trinh.md)
> **Đề tài:** `M31 — Auto-Label Correction Estimator` · **Đội:** `A-005 (Crack The Egg)` (Nguyễn Bá Duy, Hoàng Nhật Anh, Phạm Mạnh Hùng, Đỗ Huy Kiên, Nguyễn Đức Cường)
> **Mục đích tài liệu:** Cung cấp **lời thoại chi tiết từng slide (Slide 07–22)** kèm **phân tích kỹ thuật chuyên sâu, đối chiếu công trình khoa học, bằng chứng thực nghiệm đã chạy trong repo tính đến `03/12/2026`** và **phương án trả lời phản biện (Q&A Defense)** cho cả luồng **Demo MVP (`04/12`)** lẫn **Bảo vệ R2 (`10/12`)**.

---

## Nguyên Tắc Nói Trung Thực Giữa Slide Thiết Kế & Tiến Độ Repo (`03/12/2026`)

| Lớp trạng thái | Đang gồm những gì (đối chiếu thực tế trong repo) | Cách nói chuẩn trước Mentor / Hội đồng |
| :--- | :--- | :--- |
| **1. Nền tảng AutoCVAT & Vá lỗi (T-01, T-05)** | `AutoCVAT v2.16.0` (26 routes, Extension/Widget), `15/15` unit test core PASS (`9.88s–10.62s`), tái hiện lỗi `:3845` (ghép sai lớp vẫn F1 100%) / `:830` / `:3894`, tiền lệ face calibration `-9.73%` sai số trên 80 ảnh; bản vá `T-05` + `POST /m31/audit` đã chạy test. | *"Đã kiểm chứng & vá trên nhánh phát triển trước khi benchmark."* |
| **2. Dữ liệu, Detector & Benchmark (T-02, T-03, T-04, T-07)** | `2.000` ảnh Dev tách `10/10` cặp `scene_overlap=0`, `sha256_overlap=0`; `T-03` đã khóa `bdd10_yolo26s_detectionbench` (`weights/bdd10_best.pt`, `AP50 54.00%` 10 lớp, `1.807` edit-units trên Tune200); `T-07` CPU audit `p50 = 0.038 ms`. | *"Đã chạy thật và khóa `bdd10_best.pt` vào tối 02/12 theo đúng cổng G1."* |
| **3. Tích hợp CVAT & Demo MVP (T-09, T-10, T-11, T-12)** | `T-09` B0/B1 & router (`test_t09` PASS); `T-10` smoke 100 ảnh (`82 Hybrid / 18 Manual`, rút `1.445 → 1.137` box, XML round-trip `0.0 px`) + REST round-trip CVAT local `52/52` box `0.0 px` (`browser` click tay đang chốt trước demo 04/12); `T-12` tập 30 ảnh Demo (`391` box, median `144 ms`). | *"Đã chạy qua CLI/REST CVAT thật với sai số 0.0 px; giao diện trình duyệt hoàn thiện nút Preview/Apply/Undo trước giờ Demo."* |
| **4. ML Estimator & Conformal (T-13, T-14)** | `T-13` `track_a_light_linear` (`MAE B_full = 3.555` vs `B1 = 6.931`, `ECE = 0.0088`, `2.615 ms` vs Track B Flip-TTA `398.65 ms`); `T-14` Split Conformal (`n_cal=300`, `q=7.81`, khóa policy Tune `349 Hybrid / 51 Manual`, `keep_precision = 95.15%`). *Lưu ý: T-15 mới bắt đầu nối artifact T-13/T-14 lên HTTP/Widget; đang chờ peer review của Hùng.* | *"Đã chạy xong offline trên MetaTrain/Tune/Calib với artifact checksum; ở MVP `04/12` backend dùng B1 rules và đang nối release ML+Conformal cho RC `07/12`."* |
| **5. Pilot 3 nhánh, Test độc lập & Mở rộng (T-16..T-20, VN/Teacher/FAISS)** | Thiết kế Pilot Latin Square `30 ảnh × 3 người = 90 sessions` + Test 300 ảnh + nhánh `Domino/GDINO/Replay VN/FAISS` (nhánh có điều kiện sau lõi R2). | *"Chưa chạy Test và Pilot (lịch `08–09/12`); tuyệt đối không điền trước TimeSaved hoặc F1 Pilot."* |

---

## Bản Đồ Thời Lượng Phần II–IV (Slide 07 → Slide 22)

- **Nếu thuyết trình theo luồng 12 slide `★ Pitch chính` (~10 phút):** Bạn chỉ trình bày sâu **7 slide cốt lõi** trong phần này là **`08, 12, 14, 16, 18, 19, 22`** (tổng ~`5 phút 45 giây` cho phần 07–22), giữ **`07, 09, 10, 11, 13, 15, 17, 20, 21`** làm pháo đài **Phụ lục Q&A** để bật ngay khi Mentor/Hội đồng hỏi xoáy vào toán học, chỉ số hay kế hoạch.
- **Nếu trình bày đầy đủ cả 16 slide (`07 → 22`):** Tổng thời lượng khoảng **`12 – 14 phút`**, đi trọn vẹn từ Kiến trúc 3 tầng ➜ Thực trạng AutoCVAT ➜ Lõi toán học & Bằng chứng thực nghiệm ➜ Lộ trình & Kỷ luật khoa học.

---

## Lời Thoại Chi Tiết & Phân Tích Chuyên Sâu Từng Slide (07 → 22)

---

### SLIDE 07: Kiến trúc 3 tầng: đầu vào, xử lý và đầu ra (`~65 giây` · `Phụ lục Q&A · Cách 8 đầy đủ`)

> **Lời thoại chi tiết:**
> "Chuyển sang Chương II về thiết kế kỹ thuật, Slide 07 cho thấy **hợp đồng dữ liệu tổng thể (`System I/O Contract`)** từ lúc nhận ảnh thô tới lúc trả kết quả cho người gán và nhóm kỹ sư.
>
> Nhìn từ cột **System Inputs** ngoài cùng bên trái: hệ thống nhận 3 luồng tách biệt. Thứ nhất là **ảnh thô và metadata ngữ cảnh** (`weather`, `scene`, `timeofday`), với nguyên tắc thép là **Zero Ground Truth ở luồng suy đoán**. Thứ hai là **Detector Adapter** chuẩn hóa đầu ra của nhiều họ model khác nhau (`YOLO11`, `YOLO26`, checkpoint `BDD10`) về chung một schema gồm tọa độ `xyxy` theo pixel ảnh gốc, nhãn chuẩn, confidence thang `[0, 1]` và chữ ký `SHA-256` của file weights. Thứ ba, nằm ở khung nét đứt bên dưới là **nhánh Val GT Offline** chạy bằng Hungarian Matching và `COCOeval` để sinh `targets.jsonl` — nhánh này bị cách ly vật lý khỏi đường online.
>
> Dữ liệu đi qua **3 tầng xử lý**:
> - **Tầng 1 (Slice & OOD)** kết hợp thông số OpenCV (độ sáng, độ nét Laplacian), pHash, mật độ box nhỏ `<15px`, cùng hướng mở rộng `Domino (CLIP/DINOv2)` và `ATC Unlabeled OOD` để xuất `dataset_audit.json`, khoanh sẵn các lát cắt yếu trước khi tốn công vẽ.
> - **Tầng 2 (Chẩn đoán No-GT)** chia hai lớp: **2A nhẹ chạy trên 100% ảnh** (gồm phân vị thấp `p10`, `AutoQC` hình học, `Flip-TTA`, `Canny`, mô hình ước lượng rủi ro box/ảnh và `Split Conformal C90`) để xuất `Quality Score` kèm `score_kind` và khoảng công sửa `[B̂-q, B̂+q]`; còn **2B Teacher (`RT-DETR` / `Grounding DINO`)** là tầng mở rộng chỉ leo thang trên **~20% ca biên** nhằm bắt lỗi bỏ sót `Silent FN` mà không đốt GPU toàn lô.
> - **Tầng 3 (System Outputs)** đẩy đồng thời ra 4 đầu ra: `L2D Router` phân tuyến 3 lối (`Full / Hybrid / Manual + cờ QC`); giao diện **AutoCVAT Extension/Widget** có chốt an toàn `Fallback <300ms` kết hợp `Batch CLI`; file báo cáo **20 chỉ số Telemetry R2**; và tập `Top-250` đưa vào **Active Learning Pool** cho nhánh mở rộng VN.
>
> Thanh vàng phía dưới chốt rõ **lộ trình 2 nấc**: Nấc 1 kịp **Demo `04/12`** tập trung vá Evaluator, Profile CPU và gắn lõi `m31_core` lên AutoCVAT Widget; Nấc 2 (`07–10/12`) hoàn thiện Estimator ML, Conformal 90%, Pilot 3 điều kiện và các nhánh có điều kiện."

- **Ý chính:** Chuẩn hóa ranh giới I/O giữa dữ liệu không GT (online) và GT (offline), chia 3 tầng xử lý từ lát cắt ➜ chẩn đoán box/ảnh ➜ định tuyến trên AutoCVAT Widget & Batch CLI.
- **Phân tích chuyên sâu & Bằng chứng Repo:**
  - *Contract Schema đã hiện thực hóa:* Thư mục `m31/schema/` định nghĩa sẵn `prediction_normalized.schema.json`, `m31_inference_request.schema.json`, `m31_core_output.schema.json`, `pilot_telemetry.schema.json`.
  - *GT Guard nghiêm ngặt:* Hàm `reject_ground_truth()` trong `m31_core/guards.py` từ chối đệ quy mọi trường `ground_truth`, `gt`, `gt_boxes`, `targets`, `annotations_gt` kể cả khi nằm trong `image_metadata` hoặc mang giá trị `null` (trả `HTTP 400` trên API).
  - *Tại sao phải có `Detector Adapter` (`detector_adapter.py`):* Trong AutoCVAT cũ, endpoint `/predict` trả confidence thang `0..100` kiểu số nguyên và nhãn tên tự do (ví dụ `person` của COCO thay vì `pedestrian`/`rider` của BDD10). Adapter chia `100.0`, kiểm tra `0 <= x1 < x2 <= width` và `scope_policy.json` cấm đánh tráo nhãn `person → pedestrian` khi chạy model COCO.
- **Ghi chú trả lời Q&A (Hỏi xoáy):**
  - *Hỏi: Tầng 1 Domino/DINOv2 và Tầng 2B Teacher GDINO nặng thế thì máy CPU 12-core làm sao kịp?* ➜ **Đáp:** Thiết kế 3 tầng là kiến trúc tổng của **Cách 8**; trong R2 đến `10/12`, nhánh cơ sở chạy 100% trên CPU (`B0/B1`, `AutoQC`, `track_a_light_linear` chỉ tốn **0.038 ms audit / 2.615 ms estimator**), còn Domino CLIP/DINOv2 & GDINO thuộc tầng mở rộng chạy offline theo lô/Colab khi đủ quota để chứng minh ablation, không chạy inline trên request CVAT.
- **Action Cue:** Quét tay theo dòng chảy ngang từ cột xám **System Inputs** ➜ xanh dương **Tầng 1** ➜ vàng **Tầng 2** ➜ xanh lá **Tầng 3**, kết bằng thanh cam lộ trình 2 nấc ở đáy.

---

### SLIDE 08: Kiến trúc tích hợp AutoCVAT + M31 và 4 điểm cần sửa trước khi đo (`~70 giây` · `★ Pitch chính 6/12`)

> **Lời thoại chi tiết:**
> "Nếu Slide 07 là thiết kế tổng quát, thì **Slide 08 là bước ngoặt thực thi quan trọng nhất** sau khi nhóm kiểm toán toàn bộ mã nguồn **AutoCVAT v2.16.0** hiện có trong repo.
>
> Khi rà soát công cụ sẵn có, nhóm thấy AutoCVAT đã có sẵn FastAPI server với 26 endpoints, Chrome Extension nhúng thẳng Widget vào giao diện CVAT, các hàm AutoQC hình học và script smoke. Do đó, thay vì dựng một ứng dụng Streamlit thứ hai tách rời khỏi bàn làm việc của người gán, nhóm chọn giữ nguyên **CVAT + AutoCVAT Extension/Widget** làm giao diện chính, nhưng **tách toàn bộ trí tuệ của M31 thành một gói module độc lập `m31_core` bên ngoài `server.py` (`4.069` dòng cũ)**.
>
> Nhìn lên sơ đồ luồng ở nửa trên: ảnh từ CVAT đi qua `AutoCVAT API` (có chốt timeout `<300ms`), sang `Detector Adapter` chuẩn hóa thành prediction kèm `model_requested`, `model_resolved` và mã băm `SHA-256`, rồi mới vào **`M31 CORE`** để chấm rủi ro, ước lượng `B̂` edit-units kèm `Conformal C90` và đề xuất tuyến `Full / Hybrid / Manual` trả ngược lại Widget CVAT. Cùng một `Detector Adapter` và `m31_core` này được **`Batch CLI`** dùng lại khi chạy hàng loạt, còn **`Offline Evaluator`** đọc Ground Truth chạy qua lệnh riêng hoàn toàn.
>
> Lý do thứ hai khiến quyết định vá nền tảng trước khi làm model trở nên sống còn nằm ở bảng đỏ bên phải — **4 lỗ hổng thực tế nhóm đã tái hiện ngay trong `server.py`**:
> 1. **Ở dòng `3845` (Golden Evaluator):** Hàm khớp dự đoán với GT chỉ kiểm tra `IoU`, **bỏ quên điều kiện cùng lớp**! Nhóm đã test tái hiện: ảnh có GT là `pedestrian` nhưng model đoán nhầm thành `car` trùng hộp vẫn được chấm **Precision = 100%, Recall = 100%, F1 = 100%**. Nếu giữ nguyên lỗi này để benchmark chọn model là sai từ gốc!
> 2. **Ở dòng `3894` (`map50_pct`):** Biến đặt tên là mAP50 nhưng thực chất chỉ lấy trung bình precision tại 1 ngưỡng confidence cố định, không phải diện tích dưới đường cong PR-AUC ➜ nhóm thay bằng `COCOeval` chuẩn (`pycocotools`).
> 3. **Ở dòng `830` (`load_model`):** Khi thiếu file weights trên đĩa, hệ thống tự **fallback ngầm về `yolo11m.pt`** mà API vẫn báo thành công ➜ dễ gây ngộ nhận benchmark detector mới nhưng thực chất đang chạy model cũ! Nhóm vá theo hướng `fail-closed` (`strict=True` trả `HTTP 404/409`) và bắt buộc log `requested / resolved / weights_sha256`.
> 4. **`health_score` & `/predict_ab`:** Điểm `health_score` hiện tại chỉ kiểm tra hình học box đã vẽ nên **mù hoàn toàn với lỗi bỏ sót `Silent FN`**; còn endpoint `/predict_ab` là để đọ 2 model chứ không phải công cụ đo Pilot người gán."

- **Ý chính:** Tận dụng tối đa AutoCVAT v2.16.0 (không làm Streamlit thứ 2), tách `m31_core` độc lập qua `Detector Adapter`, và vá dứt điểm 4 lỗi `server.py` (`:3845`, `:3894`, `:830`, `health_score`/`/predict_ab`) trước mọi phép đo.
- **Phân tích chuyên sâu & Bằng chứng Repo:**
  - *Bằng chứng trong repo:* File `m31/api_contract_t05.md` và `m31/readiness.json` xác nhận bản vá `T-05` đã được triển khai trên `server.py`, `detector_adapter.py`, `m31_core/`, `web_client/devtools_snippet.js`, bổ sung `POST /m31/audit` và sửa `GET /health` liệt kê rõ `[Installed]` vs `[Not installed]` (vì `/health` cũ từng liệt kê 5 model như `yolo26m.pt`, `sam2.1_b.pt` không hề tồn tại trên ổ đĩa!).
  - *Rủi ro bảo mật / tính toàn vẹn nếu không sửa `:830` & `:3845`:* Hai lỗi này làm vô hiệu hóa mọi so sánh model (`T-03`) và calibration (`T-14`). Việc tái hiện lỗi ở mức unit/TestClient chính là bằng chứng kỹ thuật mạnh nhất bảo vệ quyết định "AutoCVAT + tách `m31_core`".
- **Ghi chú trả lời Q&A (Hỏi xoáy):**
  - *Hỏi: Tái sử dụng AutoCVAT thế này thì đâu là code mới của nhóm M31, liệu có bị coi là "chỉ sửa tool cũ" không?* ➜ **Đáp:** Ranh giới rất rõ ở hai tầng: AutoCVAT chỉ làm **cổng vận chuyển CVAT** (HTTP/Extension/Export XML), còn toàn bộ **trí tuệ M31** (`detector_adapter.py`, 15 module trong `m31_core/` gồm `features.py`, `estimator.py`, `conformal.py`, `router_rules.py`, `evaluator.py`, `telemetry.py`, `guards.py`) được tách hoàn toàn khỏi `server.py` (`4.069` dòng), có thể chạy độc lập bằng `CLI` và `pytest` ngay cả khi tắt server AutoCVAT.
- **Action Cue:** Trỏ tuần tự 5 hộp ngang trên sơ đồ SVG, nhấn mạnh đường mũi tên xanh trả về CVAT và khối đỏ đứt nét `Offline Evaluator`, sau đó chỉ thẳng vào 4 dòng lỗi trong bảng đỏ bên phải.

---

### SLIDE 09: Tìm lát cắt yếu bằng Domino/ATC và phát hiện Silent FN (`~55 giây` · `Phụ lục Q&A · Mở rộng`)

> **Lời thoại chi tiết:**
> "Slide 09 giải thích cơ chế giải quyết hai điểm mù chí mạng của confidence truyền thống: **chọn sai cụm cảnh khó (`Weak Slice`)** và **bỏ sót đối tượng thầm lặng (`Silent FN`)**.
>
> Biểu đồ bên trái minh họa lý do cùng một detector không hề đồng nhất về chất lượng theo phân phối ảnh (`Category Gap`): từ khung đường cao tốc ban ngày ổn định ở mức tham chiếu ~`84%`, sang đô thị đông xe, chiều tà, nhóm vật thể nhỏ `<25px`, cho tới cảnh mưa đêm lóa đèn pha có thể **tụt tới 43 điểm**. Nếu gộp chung một ngưỡng confidence hay `mean(conf)` toàn bộ lô ảnh, ta sẽ đổ pre-label sai hàng loạt lên nhóm ảnh đêm mưa. Nhờ `Domino (ICLR 2022)` kết hợp embedding `CLIP/DINOv2`, chỉ số `ATC (ICLR 2022)` và các thống kê OpenCV (`HSV`, độ sắc nét `Laplacian`, `pHash`), Tầng 1 gom nhóm những lát cắt hay hỏng thành `dataset_audit.json` mà không cần GT.
>
> Chuyển sang khung tím bên phải — câu hỏi khó hơn là: **làm sao biết AI bỏ sót chiếc xe máy trong góc tối khi chính nó không hề vẽ ra box nào (`Silent FN`)?** Tầng 2A chạy trên 100% ảnh bằng 4 tín hiệu không GT:
> 1. **Phân vị thấp `p10` & vùng xám:** Thay vì lấy trung bình để 10 box đẹp che mất 2 box nát.
> 2. **AutoQC hình học:** Bắt box siêu nhỏ `<20px`, đè nhau `IoU > 0.65`, cắt mép ảnh hoặc dị dạng (`<16 px²`).
> 3. **Flip-TTA (lật ảnh ngang):** Đo xem box có bị rung tọa độ hay nhảy lớp khi lật gương hay không.
> 4. **Quét cạnh `Canny` chưa có box + Selective Teacher (~15–25% ca biên):** Khi thấy vùng tối có mật độ cạnh cao mà trống box, hoặc ảnh lọt vào lát cắt yếu, nhánh mở rộng Tầng 2B mới gọi model khác họ kiến trúc (`RT-DETR` hoặc `Grounding DINO`) để đối chiếu tìm vật thể bị sót — tiết kiệm khoảng **80% chi phí GPU** so với chạy VLM trên 100% ảnh."

- **Ý chính:** Khoanh vùng lát cắt suy giảm bằng Domino/ATC/OpenCV và phát hiện vật thể bị detector bỏ sót (`Silent FN`) bằng 4 tín hiệu No-GT + Teacher có chọn lọc (~20% biên).
- **Phân tích chuyên sâu & Bằng chứng Repo:**
  - *Bằng chứng thực nghiệm thật về Flip-TTA (T-13 Ablation trong `reports/m31_t13/tune_comparison.csv`):* Nhóm đã chạy thực nghiệm đối chứng **Track A nhẹ (không TTA)** vs **Track B Flip-TTA** trên `996` ảnh MetaTrain / `400` ảnh Tune với `bdd10_best.pt` trên CPU! Kết quả rất đáng nói với Hội đồng:
    - `track_a_light_linear` (chỉ confidence + AutoQC hình học + stats OpenCV + metadata): `AUROC = 0.8316`, `MAE B_full = 3.555`, tốn **`2.615 ms/ảnh`**.
    - `track_b_flip_tta_linear` (chạy thêm lật ngang Flip-TTA): `AUROC = 0.8338`, `MAE B_full = 3.490` (chỉ giảm thêm `0.064` edit-units!), nhưng **độ trễ CPU vọt lên `398.65 ms/ảnh`** (chậm hơn **152 lần**)!
    - ➜ Con số này **chứng minh bằng dữ liệu thật** thiết kế của Slide 09: các phép kiểm tra đắt như TTA hoặc Teacher tuyệt đối **không được chạy trên 100% ảnh**, mà chỉ kích hoạt có điều kiện ở khoảng biên!
  - *Sụt giảm ngày/đêm đã thấy trên Tune200:* Với `bdd10_best.pt`, `selection.json` ghi nhận recall toàn tập đạt `63.60%` và `night recall = 64.39%` nhờ weights đã học trên BDD100K (khác hẳn baseline `yolo11n` COCO7 bị mù hoàn toàn 3 lớp `pedestrian, rider, traffic sign`).
- **Ghi chú trả lời Q&A (Hỏi xoáy):**
  - *Hỏi: Biểu đồ 84% -> 41% trên Slide 09 là số chạy của nhóm trên BDD100K hay số minh họa?* ➜ **Đáp thẳng trung thực:** Đây là biểu đồ minh họa kịch bản `Category Gap` từ khảo sát Domino/OOD để giải thích cơ chế; còn số đo thật của nhóm trên `200` ảnh `Tune` hiện nằm trong `T-03` (`AP50 = 54.00%`, `pedestrian F1 = 63.18%`, `night recall = 64.39%`), và phân tích đầy đủ theo từng lát cắt trên tập Test (`M12`) sẽ xuất sau khi mở khóa Test ở `T-16`.
- **Action Cue:** Chỉ thanh đỏ `41% (-43pt)` ở đáy biểu đồ trái ➜ chuyển sang 4 tín hiệu bên phải ➜ nhấn mạnh khung công thức tiết kiệm ~80% tải GPU.

---

### SLIDE 10: MetaDetect và TIDE: ước lượng Edit Burden (`< 2ms`) (`~60 giây` · `Phụ lục Q&A · R2 vs Cách 8`)

> **Lời thoại chi tiết:**
> "Slide 10 đi vào **trái tim định lượng của Tầng 2A** và phân tách sòng phẳng giữa **phiên bản lõi CPU R2 (`10/12`)** với **nhánh mở rộng Cách 8 đầy đủ**.
>
> Nhìn vào cột vàng bên trái: trước hết, ở bước tạo nhãn huấn luyện cho bộ ước lượng (`T-04`), nhóm **giữ nguyên 100% Ground Truth của BDD100K**, tuyệt đối không tự ý xóa box `<15px` hay cắt ngưỡng để làm đẹp số đo. Bộ `matcher` đối chiếu Hungarian 1-1 tách 5 nhóm thao tác: `TP` (đúng cả hộp lẫn lớp), `relabel` (đúng vị trí nhưng sai lớp), `resize` (đúng lớp nhưng lệch hộp), `both` (lệch cả hộp lẫn lớp — tốn 2 bước sửa) và `delete / add` (xóa box thừa / vẽ box thiếu). Từ đó sinh công thức bất biến thời gian:
> **`B_full = N_delete + N_relabel + N_resize + 2·N_both + N_add`**.
>
> Trên lõi CPU R2, thay vì kéo theo các mạng nặng, nhóm cài đặt trước các baseline quy tắc `B0/B1` và bộ mô hình nhẹ **`scikit-learn` (`43` đặc trưng box & `48` đặc trưng ảnh không GT)** chạy trực tiếp trên CPU. Và một điểm rất đáng tự hào từ kết quả thực nghiệm `T-13` mới nhất của nhóm: mô hình **`track_a_light_linear` trên CPU chỉ tốn `2.615 ms`**, nhưng đã **cắt gần một nửa sai số ước lượng công sửa (`MAE B_full` giảm từ `6.931` ở B1 và `6.971` ở B0 xuống còn `3.555` edit-units)**, đồng thời kéo sai số hiệu chuẩn xác suất box `ECE` từ `0.2646` xuống còn `0.0088`! Còn phần nâng cấp lên `LightGBM + TreeSHAP` và trọng số phạt không đồng nhất kiểu `TIDE` (`1.5× / 2× / 3×`) được giữ ở nhánh mở rộng Cách 8 sau R2 để tránh phình phạm vi trước `10/12`.
>
> Bảng bên phải là **kiểm chứng ngược cho 5 mảnh ghép của Cách 8**: mỗi thành phần tồn tại vì một vấn đề cụ thể — `MetaDetect + TIDE` thay cho `mean(conf)` ảo, `Teacher` lo phần ảnh tối không có box (vì GDINO chạy tới `250–500+ ms` tức `1–4 FPS`), `Domino + Conformal` lo cụm OOD, và `L2D + Hybrid` xử lý vùng chuyển tiếp."

- **Ý chính:** Định nghĩa target hình học `B_full`, tách rạch ròi R2 CPU (`scikit-learn`, edit-unit = 1) với nhánh mở rộng (`LightGBM + TreeSHAP` & TIDE trọng số), và chứng minh vai trò không trùng lặp của từng khối.
- **Phân tích chuyên sâu & Bằng chứng Repo:**
  - *Chi tiết `43` đặc trưng box & `48` đặc trưng ảnh (`m31_core/features.py`):* Hoàn toàn không chạm GT gồm: (1) phân bố confidence (`confidence`, `conf_margin_05`, `conf_rank_norm`, `conf_vs_img_mean`); (2) one-hot 10 lớp BDD + `in_supported_scope`; (3) hình học (`width_px`, `height_px`, `area_px2`, `rel_area`, `aspect_ratio`, `touches_image_edge`, `max_overlap_iou`, `same_class_overlap_iou`, 4 cờ AutoQC, `autoqc_health_score`); (4) thống kê OpenCV (`img_mean_luma`, `img_std_luma`, `img_laplacian_var`); (5) whitelist `weather/scene/timeofday`.
  - *Giải thích thêm về `Dual-Threshold` (`reports/m31_t04/dual_threshold_comparison.md`):* Nhóm thậm chí đã kiểm tra độ nhạy của công thức `B_full` dưới hai ngưỡng ghép khác nhau (`0.50 / 0.75` chuẩn vs `0.10 / 0.50` đối chứng, cho ra tổng `27.170` vs `16.569` edit-units trên 2.000 ảnh) để khẳng định kết luận không phụ thuộc ngẫu nhiên vào 1 ngưỡng matcher!
  - *Cập nhật trung thực về tốc độ:* Slide ghi `< 2ms` (cảm hứng từ MetaDetect/nhánh nhẹ), thực tế T-07 đo **audit rule mất `0.038 ms` p50** (`0.067 ms` p95) và T-13 đo **ML linear mất `2.615 ms`** trên CPU 12 nhân — giải thích cực thuyết phục vì sao nói *"không cam kết cứng 4.7ms của hãng mà báo p50/p95 CPU thật"*.
- **Ghi chú trả lời Q&A (Hỏi xoáy):**
  - *Hỏi: Tại sao `MAE` của `linear` (`3.555`) lại gần gấp đôi tốt hơn `B1` (`6.931`), hay chỉ vì B1 chưa fit? Có so công bằng chưa?* ➜ **Đáp rất hay & trung thực (lấy từ `T13_IMPLEMENTATION.md`):** Rất sắc sảo ạ! Vì B0/B1 gốc chỉ xuất proxy `sum(1-conf)` chứ chưa quy đổi sang đơn vị `B_full`, nhóm còn tạo thêm **Baseline dẫn xuất `B1_readout`** (lấy đúng 2 tín hiệu của B1 rồi fit `Ridge` trên MetaTrain để cùng đơn vị). Trên cùng bản test v3/v2 trong `T13_IMPLEMENTATION.md`, `linear_cpu` (`3.539–3.545`) vẫn vượt `B1_readout` (`3.568`) lẫn `ExtraTrees` (`3.629`) ở cả `MAE B_full`, `MAE N_GT` và `Brier box` (`0.115` vs `0.192`), dù mức giảm so với `B1_readout` là khiêm tốn (`0.66%–0.78%`) — nhóm luôn báo cáo cả `B1` gốc lẫn `B1_readout` cho công bằng!
- **Action Cue:** Chỉ công thức `B_full` ở giữa cột trái ➜ đối chiếu bảng 5 hàng bên phải để cho thấy không khối nào bị thừa.

---

### SLIDE 11: Quality, Edit Burden và định tuyến Learning-to-Defer (`~55 giây` · `Phụ lục Q&A`)

> **Lời thoại chi tiết:**
> "Slide 11 trả lời câu hỏi: **Tại sao phải xuất đồng thời cả Quality Score, Edit Burden và Khoảng Conformal thay vì chỉ dùng một con số điểm chất lượng?**
>
> Nhìn ví dụ ngay đầu cột trái: Ảnh 1 chỉ có 2 xe, AI đoán sai 1 ➜ `Quality Score` chỉ đạt **50/100**, nhưng người gán chỉ mất **2 thao tác** sửa, nên giữ pre-label vẫn rất lời. Ngược lại, Ảnh 2 có tới 40 xe ban đêm, AI đoán đúng 34 ➜ `Quality Score` rất cao **85/100**, nhưng sửa 6 ca lệch xen kẽ trong đám đông có khi tốn **15 thao tác** và rất dễ sót lỗi! Rõ ràng **Quality đo tỷ lệ đúng của box hiện có, còn Edit Burden mới đo tổng công người gán phải bỏ ra**.
>
> Nhưng ước lượng điểm `B̂` vẫn có thể sai ở ảnh lạ; vì thế nhóm bọc thêm lớp **Split Conformal Prediction (`nominal 90%`)** ngay trên tập `Calib` độc lập (`m31_core/conformal.py`):
> - **Ca 1 (`8 [4–11 ops]`):** Cả cận trên lẫn điểm ước lượng đều nằm dưới **giới hạn hòa vốn** (`B_upper ≤ α · N̂_GT`) ➜ tự tin **Auto-Accept (`Full-assisted`)**.
> - **Ca 2 (`10 [3–38 ops]`):** Điểm trung bình nhỏ nhưng **dải bất định vọt qua vạch đỏ** ➜ cảnh báo bất định cao, đẩy sang **Hybrid** hoặc bật cờ **Targeted QC**.
> - **Ca 3 (`42 [32–58 ops]`):** Nằm hẳn bên phải vạch hòa vốn ➜ **Xóa trắng Clean-Slate (`Manual`)** để chống Anchoring Bias và đưa vào Active Learning Pool.
>
> Thực nghiệm hiệu chuẩn `T-14` mới nhất của nhóm trên **`n_cal = 300` ảnh Calib độc lập** (với thứ hạng thống kê thứ tự chính xác `k = ceil((300+1)×0.90) = 271`) đã cho ra biên **`q = 7.810` edit-units** (`[max(0, B̂ - 7.81), B̂ + 7.81]`). Khi áp dụng chính sách khóa trên `400` ảnh `Tune`, bộ định tuyến bảo thủ cho thấy điểm cực kỳ thực tế: có tới **`349` ảnh đi nhánh `Hybrid` (`87.25%`)**, **`51` ảnh đi `Manual` (`12.75%`)**, và **`0` ảnh đi `Full`** (`false_full = 0`) với độ chính xác box được giữ đạt **`95.15%`** trên `2.579` box! Điều đó chứng minh nhánh `Hybrid` mới là vũ khí chủ lực ngoài thực tế khi model mới chỉ đạt AP50 ~54%, chứ không liều đẩy bừa sang Full."

- **Ý chính:** Tách biệt Quality Score vs Edit Burden; dùng Split Conformal 90% chặn ca bất định (`B_upper`) trước khi định tuyến 3 lối (`Full / Hybrid / Manual`) + cờ `Targeted QC`.
- **Phân tích chuyên sâu & Bằng chứng Repo:**
  - *Toán học chính xác trong `m31_core/conformal.py`:* Dùng phép tính nguyên `(9 * (n + 1) + 9) // 10` để tránh sai số dấu phẩy động của `ceil((n+1)*0.90)`. Khi `n_cal < 300` hoặc `not independent`, code ép `status = "uncalibrated"`, `q = None`, `coverage_level = None` — không bao giờ gắn nhãn bảo đảm 90% giả.
  - *Lưu ý học thuật (Exchangeability & Scope):* Trong `calibration.json` & `T14_IMPLEMENTATION.md`, nhóm ghi cực kỳ chuẩn mực: `q = 7.810147` (`mean residual = 3.7785`, `median = 3.0902`) chỉ đảm bảo **marginal 90% coverage** cho `B_full` dưới giả định dữ liệu trao đổi được (`exchangeability`), **không** phải xác suất cho từng ảnh OOD hay bảo đảm thời gian tuyệt đối; đồng thời bản policy khóa R2 là *heuristic thresholded policy sử dụng interval Conformal trên Tune*, chưa phải mạng L2D huấn luyện tham số trực tiếp.
- **Ghi chú trả lời Q&A (Hỏi xoáy):**
  - *Hỏi: Tại sao policy khóa trên 400 ảnh Tune lại ra `0` ảnh `Full-assisted`? Bộ tiêu chí có quá khắt khe làm mất tác dụng của nhánh Full không?* ➜ **Đáp cực kỳ thuyết phục:** Chính vì `q = 7.81` nên cận trên `B̂ + 7.81` khó nhỏ hơn `0.8 × N̂_GT` ở các ảnh ít xe hoặc ảnh có lẫn rủi ro thời tiết/lớp yếu — và điều đó **hoàn toàn lành mạnh về mặt an toàn**! Bởi `bdd10_best.pt` trên Tune có `AP50 = 54%` (còn bỏ sót hoặc thừa box ở nhiều ca), nên đẩy `87.25%` sang **Hybrid** (`giữ box chắc 95.15%, xóa box rác, cảnh báo QC`) và `12.75%` ca nát sang **Manual** giúp **0 ca bị False-Full (`false_full_count = 0`)**! Khi nào có detector tốt hơn (`AP50 > 75%`), `q` thu hẹp lại thì tỷ lệ `Full-assisted` sẽ tự động tăng lên mà không cần sửa logic an toàn.
- **Action Cue:** Đối chiếu hai ví dụ 2 xe vs 40 xe ➜ trỏ 3 thanh khoảng tin cậy xanh/cam/đỏ qua vạch `Giới hạn hòa vốn` ➜ quét 4 ô của bản đồ L2D bên phải.

---

### SLIDE 12: Chế độ Hybrid: giữ box đúng, xóa box sai, đánh dấu vùng sót (`~50 giây` · `★ Pitch chính 7/12`)

> **Lời thoại chi tiết:**
> "Và đây chính là **trải nghiệm trực quan của chế độ `Hybrid` ngay trên màn hình AutoCVAT Widget** — thứ giải quyết trực tiếp cho `87%` lượng ảnh giao lộ nửa tốt nửa xấu mà Slide 11 vừa chỉ ra.
>
> Nhìn vào hình mô phỏng bên phải và bảng biến đổi bên trái: giả sử đầu vào thô của detector cho ra **8 box** lẫn lộn. Trước khi người gán đặt tay vào chuột trên CVAT, `m31_core` biến đổi thành 3 lớp trực quan rõ ràng:
> - **Lớp 1 — Giữ Xanh (`P(TP) ≥ 0.8`):** Các box ô tô, xe buýt rõ nét và ổn định qua kiểm tra hình học được giữ nguyên vẹn (`car 0.96`, `bus 0.94`). Người gán **không phải vẽ lại từ đầu**.
> - **Lớp 2 — Tự dọn sẵn Đỏ (`P(FP) ≥ 0.7` hoặc ngưỡng drop trong policy):** Các box rác confidence thấp như nhận nhầm biển hiệu bị **lọc sẵn khỏi lớp preview** trước khi đổ lên CVAT — triệt tiêu thao tác bấm `Delete` lặp đi lặp lại. Đặc biệt, theo `scope_policy.json`, toàn bộ **box gốc (`raw predictions`) luôn được giữ bất biến trong cache** và widget có nút **`Undo M31`** để khôi phục 100% chỉ với 1 click nếu người gán muốn xem lại.
> - **Lớp 3 — Đánh dấu vùng tối / Heatmap Cam + Lý do giải thích:** Góc đường tối nghi còn xe máy bị sót được nhấp nháy cảnh báo kèm lý do cụ thể ngay dưới khung điều khiển để mắt người tập trung đúng chỗ.
>
> Bằng chứng chạy thật ở **smoke `T-10` trên 100 ảnh** với `bdd10_best.pt` đã minh họa rất rõ: từ **`1.445` box thô**, bộ lọc Hybrid tự động giữ gọn còn **`1.137` box preview sạch** (giảm **`308` box rác/nghi vấn ~ `21.3%`**) trên `82` ảnh Hybrid và `18` ảnh Manual, với sai số tọa độ import/export CVAT XML bằng **`0.0 pixel`**!"

- **Ý chính:** Biến đổi pre-label thành 3 hành động cụ thể trước CVAT (Giữ Xanh · Lọc sẵn Đỏ có Undo bất biến · Heatmap vùng nghi sót), vừa giảm thao tác xóa vừa tránh bỏ sót xe góc tối.
- **Phân tích chuyên sâu & Bằng chứng Repo:**
  - *Cơ chế 3 giỏ box trong `m31_core/router_rules.py` & `T09_IMPLEMENTATION.md`:* Mỗi box được phân loại thành `keep` (giữ), `review` (vùng xám hoặc dính cờ AutoQC — giữ lại trên canvas nhưng gắn cảnh báo cho người xem), và `drop_candidate` (confidence quá thấp — bỏ khỏi bản preview XML nhưng khôi phục được qua `build_cvat_xml(..., include_drop_candidates=True)`).
  - *Bằng chứng thực tế không làm mất dữ liệu (`reports/m31_t10/mvp_smoke.json` & `cvat_roundtrip.json`):* Đã test thực địa cả luồng **REST + XML round-trip ngay trên CVAT local (`localhost:8080`, Task 51, Job 49)** với `52/52` box khớp 100%, `0` lệch nhãn, `0.0 px` sai số, và test **`Undo M31` trả về `0` box dư**.
  - *Trung thực về Heatmap Cam & SHAP:* Trong R2 MVP (`T-09/T-10/T-15`), widget hiển thị giải thích theo **rule/feature reasons** (vùng nhỏ, overlap, gray-zone, weather/night) và cấu trúc `raw/review/drop`; phần `Heatmap Canny/Teacher` + `TreeSHAP` thuộc nhánh nâng cao Cách 8 hoàn thiện cùng câu chuyện sản phẩm.
- **Ghi chú trả lời Q&A (Hỏi xoáy):**
  - *Hỏi: Nếu AI "lỡ tay" xóa nhầm một box thật khi lọc `drop_candidate` thì sao? Người dùng có mất luôn box đó không?* ➜ **Đáp:** Tuyệt đối không ạ! Có 2 hàng rào bảo vệ: thứ nhất, chỉ box nằm dưới ngưỡng drop rất thấp (trong `policy_v1` khóa Tune còn siết an toàn xuống `drop_max = 0.1` và `keep_precision = 95.15%`, còn mọi box vùng xám & lỗi hình học đều được giữ ở `review`); thứ hai, **cache `raw` là bất biến (`raw_immutable=True`)**, người dùng bấm **`Preview / Undo`** trên AutoCVAT Widget là trả nguyên toàn bộ box gốc tức thì.
- **Action Cue:** Trỏ 3 vùng màu trực tiếp trên SVG mô phỏng màn hình CVAT: khung xanh lá `GIỮ: car / bus` ➜ khung đỏ gạch chéo `AI xóa box sai` ➜ vùng vàng cam nhấp nháy `VẼ BỔ SUNG XE BỊ SÓT`.

---

### SLIDE 13: 6 kết quả cần kiểm chứng và 5 công đoạn cần cải thiện (`~50 giây` · `Phụ lục Q&A`)

> **Lời thoại chi tiết:**
> "Slide 13 tổng hợp **6 mục tiêu kiểm chứng khoa học** ở cột trái và **5 công đoạn được tăng tốc trực tiếp trên dây chuyền AutoCVAT** ở cột phải.
>
> Sáu mục tiêu cần chứng minh gồm: (1) chẩn đoán bản đồ điểm yếu theo lát cắt `FP / Loc / FN` không cần GT; (2) ước lượng chính xác hơn confidence thô (`giảm MAE Edit Count`, `tăng Spearman ρ`, `khóa ECE`); (3) chứng minh `Selective L2D` chặn được *Negative Gain* so với đổ 100% AI và giữ được phần đúng so với làm tay 100%; (4) rút ngắn **Batch Time Saved** và giảm **Rework Rate** trong Pilot A/B; (5) vòng Active Learning vá lát cắt yếu nhanh hơn lấy mẫu ngẫu nhiên; và (6) tiết kiệm ~80% tài nguyên tính toán khi chỉ gọi Teacher cho ~20% ảnh biên.
>
> Tương ứng với đó là **5 công đoạn rút ngắn**: Sàng lọc lô bằng phân cụm sớm ➜ Giảm tải GPU lúc sinh pre-label ➜ Tự dọn rác/xóa trắng ngay trước khi mở AutoCVAT Widget ➜ Đẩy QA/Reviewer tập trung vào ca bất định & lớp an toàn ➜ Đóng vòng lấy Top-250 mẫu vá đúng điểm yếu model — phục vụ trọn vẹn cho cả 4 vai trò từ Annotator, QA, ML/DE tới Team Lead."

- **Ý chính:** Liên kết chặt giữa 6 thước đo kiểm chứng định lượng với 5 nút thắt thời gian thực trên dây chuyền gán nhãn.
- **Phân tích chuyên sâu & Bằng chứng Repo:**
  - Tại ngày `03/12`, tiến độ trên 6 mục tiêu này đã phân tầng rõ:
    - **Mục tiêu (2) — Vượt confidence thô:** **Đạt trên Tune (`T-13`)**: `MAE B_full` giảm từ `6.971` (confidence B0) xuống **`3.555`**, và sai số hiệu chuẩn xác suất **`ECE` giảm từ `0.2618` xuống `0.0088`** (~30 lần!).
    - **Mục tiêu (6) — Tiết kiệm tài nguyên tính toán:** **Đạt qua đo thực tế (`T-07`, `T-13`)**: `m31_core` audit chỉ tốn `0.038 ms`, estimator Track A tốn `2.615 ms`, tránh trả giá `398.65 ms` (Track B Flip-TTA) hoặc `250–500+ ms` (Teacher) trên 100% lô ảnh.
    - **Mục tiêu (1), (3), (4), (5):** Kiểm chứng lần lượt qua `T-16` (Test độc lập `08/12`), `T-17..20` (Pilot 3 điều kiện `09/12`) và nhánh Replay VN.
- **Ghi chú trả lời Q&A (Hỏi xoáy):**
  - *Hỏi: Nếu mục tiêu (4) Batch Time Saved khi chạy Pilot chưa đạt con số kỳ vọng như tài liệu tham khảo thì sao?* ➜ **Đáp:** Đây chính là lý do nhóm tách rạch ròi giữa *Mục tiêu kiểm chứng* và *Kết quả đo thật*, và thiết kế Pilot 3 nhánh để biết **rút ngắn ở đâu hay nghẽn ở công đoạn nào** (import, sửa box, vẽ bù 3 lớp, hay QC/rework) nhằm báo cáo thẳng cả mặt được lẫn giới hạn.
- **Action Cue:** Lướt 6 gạch đầu dòng xanh dương bên trái rồi đối ứng nhanh với 5 công đoạn xanh lá bên phải.

---

### SLIDE 14: Chứng minh hiệu quả: từ kiểm chứng nền tảng đến Pilot 3 điều kiện (`~75 giây` · `★ Pitch chính 8/12`)

> **Lời thoại chi tiết:**
> "Đây là slide trọng tâm trả lời câu hỏi: **Nhóm chứng minh hiệu quả của AutoCVAT + M31 bằng chứng cứ gì, mà không đánh đồng công trạng hay vẽ số liệu?** Nhóm tách rạch ròi giữa **những gì đã kiểm chứng chạy thật trên máy** ở cột trái và **thực nghiệm cô lập giá trị M31** ở cột phải.
>
> Ở cột trái — **các bằng chứng đã chạy thật tính đến hôm nay (`03/12`)**:
> - Thứ nhất, về hạ tầng: AutoCVAT v2.16.0 chạy thật 26 endpoint; bộ test lõi (`QA Audit + AutoQC + Golden Dataset`) đạt **`15/15 PASS`**. Báo cáo hiệu chỉnh hình học sẵn có (`dataset_100_final`) trên 80 ảnh kiểm tra giảm **`9,73%` sai số điểm (`4.96 → 4.48 px`)** và tăng `PCK@5px` từ `56.82% → 62.42%` — chúng tôi ghi chú minh bạch đây là bài toán *face landmarks*, dùng để chứng minh pipeline calibration của tool có chạy thật chứ chưa phải BDD100K.
> - Thứ hai, về kiểm toán lỗi: Nhóm đã tái hiện tận tay lỗi `server.py:3845` (`GT pedestrian` ghép `Pred car` trùng hộp vẫn ra `F1 = 100%`) và vá xong bộ evaluator + adapter.
> - Thứ ba, trên **2.000 ảnh BDD100K thật vừa chạy trong chặng `T-03 / T-07 / T-10 / T-13 / T-14`**: việc chọn đúng checkpoint `bdd10_best.pt` giúp giảm ngay **`40%` số edit-units thô trên Tune200** (`3.012 → 1.807`), riêng lõi `m31_core` chỉ tốn **`0.038 ms`** CPU (`T-07`), bộ ước lượng `track_a_light_linear` giảm **`49%` MAE công sửa** (`6.93 → 3.55`) và giảm **`ECE` xuống `0.0088`** (`T-13`), còn Conformal `n_cal=300` ra **`q = 7.81`** giữ **`95.15%` precision** ở nhánh Hybrid (`T-14`). Luồng REST/XML trên CVAT local (`localhost:8080`) cũng vừa pass **`52/52` box với sai số `0.0 px`**.
>
> Sang cột phải — để **không bao giờ bị hỏi 'tiết kiệm là do detector hay do M31?'**, nhóm thiết kế **Pilot A/B 3 điều kiện theo Latin Square trên `30 ảnh độc lập × 3 người = 90 phiên`**:
> 1. **`Manual`:** Tắt pre-label, vẽ tay đủ 10 lớp để lấy mốc gốc `T_Manual`.
> 2. **`AutoCVAT-base`:** Bật đúng pre-label của `bdd10_best.pt` trên AutoCVAT, **tắt toàn bộ M31**.
> 3. **`AutoCVAT + M31`:** Giữ **nguyên cùng một detector & cấu hình**, chỉ **bật Score / Edit Burden / Hybrid & định tuyến M31**.
>
> Tổng thời gian `T_human` tính đủ cả `import + vẽ/sửa + export + QC + rework`, kiểm soát hậu QC đạt **`F1 ≥ 98%` đủ 10 lớp**, đo phần lợi ích ròng bằng **`IncrementalSaved = 1 - T_M31 / T_base`** và cam kết công bố trung thực ngay cả khi số âm!"

- **Ý chính:** Phân tách minh bạch 3 tầng chứng cứ: (1) AutoCVAT core `15/15`, `-9.73%` face calib & tái hiện lỗi `:3845`; (2) Các số đo thực tế mới nhất trên BDD100K/CPU (`T-03/07/10/13/14`); (3) Giao thức Pilot 3 nhánh `Latin Square` 90 sessions ngày `09/12` cô lập đúng phần đóng góp của M31.
- **Phân tích chuyên sâu & Bằng chứng Repo:**
  - *Vì sao Latin Square 3×3 (Kiên / Cường / Hùng xoay vòng 3 block × 10 ảnh × 3 điều kiện) lại quan trọng?* Mỗi người gán sẽ đi qua đủ cả 3 điều kiện trên 3 lô ảnh khác nhau để khử sai số do tay nghề từng người, độ khó từng ảnh và hiệu ứng quen tay (*learning effect*).
  - *Vai trò độc lập của Nhật Anh (`QC Lead`):* 3 người gán (Kiên, Cường, Hùng) hoàn toàn **không thấy Ground Truth** lúc gán (`GT ẩn`), còn Nhật Anh đứng ngoài chấm hậu QC đối chiếu để mọi nhánh đều đạt `F1 ≥ 98%` trên đủ 10 lớp (chặn việc gán ẩu để chạy đua tốc độ).
- **Ghi chú trả lời Q&A (Hỏi xoáy):**
  - *Hỏi: Nếu `IncrementalSaved` so với `AutoCVAT-base` ra gần 0 hoặc âm ở những ảnh vốn dĩ detector đã rất tốt thì giải thích thế nào?* ➜ **Đáp:** Đó chính là giá trị khoa học thật của Pilot 3 nhánh! Nếu detector gốc trên 30 ảnh Pilot đã quá sạch thì M31 có thể chỉ giúp tiết kiệm mạnh ở lát cắt khó/đêm mưa, hoặc giúp giảm tỷ lệ `Rework` sau QC chứ chưa chắc giảm mạnh thời gian ở ảnh dễ. Nhóm sẽ bóc tách theo cả `time_saved`, `rework_rate` và từng lát cắt khó/dễ thay vì giấu số âm.
- **Action Cue:** Trỏ 4 mục đã kiểm chứng ở cột xanh lá bên trái ➜ chuyển sang bảng 3 nhánh điều kiện bên phải và nhấn mạnh công thức `IncrementalSaved = 1 - T_M31 / T_base`.

---

### SLIDE 15: 20 nhóm chỉ số R2: 12 chỉ số đánh giá (`M01–M12`) và 8 vận hành (`O01–O08`) (`~50 giây` · `Phụ lục Q&A · Khớp Excel Sheet 5`)

> **Lời thoại chi tiết:**
> "Để mọi lời khẳng định đều có phép đo hậu thuẫn và khớp 100% với **Sheet 5 trong file Excel kế hoạch R2**, Slide 15 hệ thống hóa toàn bộ **20 nhóm chỉ số Telemetry**:
> - **Nhóm `M01–M06` (Đo Offline có GT trên Tune/Test):** Theo dõi `AUROC box` (`M01` — đã đạt `0.8316` trên Tune), `MAE B_full` & `MAE N_GT_supported` (`M02/M04` — đạt `3.555` và `3.387` trên Tune), xếp hạng `Spearman ρ` (`M03` — đạt `0.8037`), độ phủ & độ rộng khoảng `Conformal` (`M05`) và tỷ lệ `False-Full` (`M06` — đạt `0` trên Tune).
> - **Nhóm `M07–M12` (Pilot & Slice):** Phân bố route & cờ QC (`M07`), `F1 hậu QC 10 lớp ≥ 98%` (`M08`), `TimeSaved human workflow` so cả Manual lẫn Base (`M09`), `TimeSaved cold-start` gộp cả thời gian chuẩn bị máy (`M10`), tỷ lệ `Rework Rate` (`M11`) và phân rã lỗi theo lát cắt metadata (`M12`).
> - **Nhóm `O01–O04` (Hiệu năng Runtime CPU thực tế):** Độ trễ `Detector p50/p95` (`O01`), độ trễ riêng **`Audit M31` (`O02`)**, tổng `Wall time` cả lô (`O03`) và `RAM RSS peak` (`O04`). Tại **`T-07`** trên CPU 12 nhân (`batch=1`, 100 ảnh), `bdd10_best.pt` đạt inference `p50 = 89.57 ms` (`p95 = 122.0 ms`), riêng `M31 audit` chỉ **`0.038 ms`**, `RSS peak = 504.25 MB`.
> - **Nhóm `O05–O08` (Toàn vẹn Công cụ):** `GPU/VRAM` (`O05` ghi đúng `N/A` khi chạy CPU chứ không ghi `0 MB`), kiểm chứng `CVAT XML round-trip` (`O06` đạt `0.0 px` trên `52/52` box), kiểm tra `0% leakage` & hash (`O07` đạt `0 overlap`), và đếm lỗi + cơ chế `Fallback <300ms` (`O08` đạt `0` lỗi).
>
> Mỗi chỉ số bắt buộc phân tách 3 trạng thái: *đo có GT*, *ước lượng online không GT*, hoặc *Unavailable / Chưa chạy* — tuyệt đối không điền bừa con số của hãng."

- **Ý chính:** 20 nhóm chỉ số đo đa chiều (hiệu năng mô hình + hiệu quả người gán + hiệu năng phần cứng + kỷ luật kỹ thuật) đồng bộ hoàn toàn với `5_Bo_Thong_So_Telemetry` trong Excel.
- **Phân tích chuyên sâu & Bằng chứng Repo:**
  - *Chống ngộ nhận tốc độ (`O01` vs `O02` vs `O03`):* Rất nhiều đồ án AI hay khoe `"tốc độ 4.7ms"` nhưng đó là GPU batch lớn trên COCO của hãng, hoặc lấy cache hit trả về `0ms`. `O01–O04` ép tách `warm-up` vs `cold-start`, đo riêng detector (`~90 ms` warm CPU / `111–265 ms` tùy kịch bản) với riêng audit M31 (`0.038 ms` rules / `2.615 ms` ML), và đo cả `export_batch_xml_ms` (`133.57 ms` cho 100 ảnh).
  - *Schema telemetry:* Định nghĩa sẵn trong `m31/schema/pilot_telemetry.schema.json` và `m31_core/telemetry.py`.
- **Ghi chú trả lời Q&A (Hỏi xoáy):**
  - *Hỏi: Tại sao `M10 (Cold-start Time Saved)` phải tách riêng khỏi `M09 (Human workflow)`?* ➜ **Đáp:** Bởi vì doanh nghiệp cần biết: nếu chỉ có 10 ảnh mới tinh, thời gian nạp model (`warm-up ~485–523 ms` hoặc hàng giây), chạy inference và xuất XML (`Prep_M31`) chia cho mỗi ảnh có lấn át phần thời gian người tiết kiệm được không! Tính cả `T_M31 + Prep_M31` mới là con số ROI trung thực.
- **Action Cue:** Lướt 4 cột thẻ `M01–M06`, `M07–M12`, `O01–O04`, `O05–O08`, dừng ở thẻ đen bên dưới nhấn mạnh nguyên tắc không dùng số ảo (`N/A` cho GPU khi chạy CPU).

---

### SLIDE 16: Không bó buộc ở YOLO11: phân biệt kiến trúc vs weights & 6 tiêu chí chọn (`~65 giây` · `★ Pitch chính 9/12`)

> **Lời thoại chi tiết:**
> "Một câu hỏi rất hay khi làm bài toán ADAS BDD100K là: **Có bị bó buộc dùng YOLO11 hay 7 lớp COCO cố định không?** Câu trả lời trên Slide 16 là **KHÔNG** — nhưng điều quan trọng hơn là phải phân biệt rạch ròi giữa **tên kiến trúc mới** với **bộ weights có học đúng 10 lớp của BDD100K hay không**.
>
> Nhìn vào kết quả thực tế từ benchmark **`T-03`** của nhóm trên **200 ảnh `Tune`** (`COCOeval` chuẩn sau khi đã vá evaluator):
> - **`YOLO11n` cục bộ (COCO80 ánh xạ 7 lớp):** chỉ đạt **`AP50 = 14.79%`** trên đủ 10 lớp (`22.19%` trên 7 lớp chung) và gây ra **`3.012` edit-units** cần sửa (`15.06 ops/ảnh`).
> - **`YOLO26s` COCO pretrained:** kiến trúc mới hơn giúp tăng lên **`23.87%` AP50** (10 lớp), giảm nhẹ xuống **`2.846` edit-units** — nhưng vẫn mù hoàn toàn 3 lớp an toàn quan trọng nhất trên đường là **`pedestrian`, `rider` và `traffic sign`**!
> - Còn khi chọn **`Checkpoint BDD10` (`bdd10_yolo26s_detectionbench` — tức kiến trúc `YOLO26s` đã được train chuẩn trên 85% `BDD100K official train` + 15% train holdout, giữ nguyên official `val` sạch để đánh giá)**: **`AP50` nhảy vọt lên `54.00%` đủ 10 lớp (`55.39%` trên 7 lớp chung)**, `F1 = 71.61%`, đẩy lượng công sửa giảm mạnh xuống còn **`1.807` edit-units (`9.035 ops/ảnh`, giảm ~40% vs YOLO11n)**, đạt **`0` ảnh zero-box**, giữ được `pedestrian F1 = 63.18%`, `traffic sign F1 = 69.12%` và `night recall = 64.39%` với độ trễ CPU `p50 = 265.5 ms`! Nhóm đã khóa chính thức checkpoint này vào tối `02/12` kèm mã SHA-256 cố định. Còn `RF-DETR` và `YOLOE26` giữ làm nhánh đối chứng/kiểm tra phụ, trong khi `COCO7` chỉ là fallback dự phòng.
>
> Điểm nhấn bên phải chính là **6 tiêu chí chọn model phục vụ gán nhãn** — không bao giờ chọn mù quáng theo một con số mAP tổng:
> (1) AP & Recall **từng lớp** qua `COCOeval`; (2) Số vật thể bỏ sót **`Silent FN`**; (3) Số hộp thừa/lệch gây công **`delete/relabel/resize`**; (4) Độ trễ **`p50/p95` CPU/GPU thật**; (5) Thời gian hoàn thiện nhãn con người & tiềm năng ghép `SAHI/WBF` cho vật `<25px`; và (6) RAM tiêu thụ cùng khả năng đóng gói chạy lại."

- **Ý chính:** Phân biệt kiến trúc vs weights BDD10; chứng minh bằng kết quả T-03 thật rằng chọn đúng `bdd10_yolo26s_detectionbench` vượt xa YOLO11n/YOLO26s COCO (từ `14.79%` lên `54.00%` AP50, giảm ~40% công sửa); đánh giá theo 6 tiêu chí phục vụ gán nhãn.
- **Phân tích chuyên sâu & Bằng chứng Repo:**
  - *Bằng chứng nguồn gốc sạch (`reports/m31_t03/selection.json`):* Weights `bdd10_best.pt` (`sha256: 47a879af...`) lấy từ `dronefreak/bdd100k-yolo26s` (DetectionBench), chỉ train trên `85% train + 15% train holdout` của BDD100K official train — hoàn toàn không chạm tập official `val` mà nhóm đang dùng tách `MetaTrain/Tune/Calib/Test`! Nhờ kiểm chứng provenance này, mức rò rỉ train/eval = `0`.
  - *Học thuật về `SAHI` & `COCO person ≠ BDD pedestrian`:* Theo `scope_policy.json`, việc lấy nhầm nhãn `person` của COCO gán thành `pedestrian` hay `stop sign` thành `traffic sign` là hành vi bị cấm vì làm hỏng taxonomy BDD10. Với vật nhỏ `<25px`, `SAHI` (Akyon et al., ICIP 2022) báo cải thiện `+14.5%` AP nhờ cắt lát chồng lấn — giữ làm kỹ thuật hỗ trợ nhánh mở rộng vì nhân lên độ trễ CPU.
- **Ghi chú trả lời Q&A (Hỏi xoáy):**
  - *Hỏi: Nếu chỉ nâng cấp từ `YOLO11` lên `bdd10_yolo26s` thôi mà `edit-units` đã giảm ~40% rồi, vậy cần gì M31 nữa?* ➜ **Đáp rất chuẩn xác:** Kể cả với `bdd10_best.pt` tốt nhất (`AP50 = 54%`), trên `200` ảnh Tune nó vẫn còn tới **`1.338` lỗi bỏ sót (`FN`), `516` box rác (`FP`) và `1.807` thao tác phải sửa** — và chính ở **T-14** khi chạy trên `400` ảnh Tune, vẫn có **`51` ảnh (`12.75%`) nát tới mức phải chuyển thẳng sang `Manual`** và **`349` ảnh (`87.25%`) phải qua lọc `Hybrid`**! M31 là lớp trọng tài quyết định dùng AI như thế nào trên chính `bdd10_best.pt` đó, và Pilot 3 nhánh cô lập đúng phần đóng góp tăng thêm (`AutoCVAT+M31` vs `AutoCVAT-base` dùng chung `bdd10_best.pt`).
- **Action Cue:** Trỏ 3 dòng đầu bảng ứng viên bên trái (đối chiếu nhanh `YOLO11n 14.79%` → `YOLO26s COCO 23.87%` → `BDD10 YOLO26s 54.00%`), rồi quét 6 tiêu chí chọn model bên phải.

---

### SLIDE 17: Fine-tune dữ liệu Việt Nam: Replay 70/30 có điều kiện và Top-250 (`~50 giây` · `Phụ lục Q&A · Có điều kiện`)

> **Lời thoại chi tiết:**
> "Slide 17 giải quyết bài toán thực tế khi đưa hệ thống từ tập chuẩn quốc tế BDD100K về **giao thông Việt Nam đặc thù** với mật độ xe máy ken đặc và hệ thống biển báo khác biệt.
>
> Nhìn bảng bên trái, nhóm tổng hợp sẵn 4 nguồn dữ liệu Việt Nam công khai với vai trò tách bạch: **`UIT-VinaDeveS22`** (`1.364` ảnh CCTV đô thị, đêm mưa nhiều xe máy); **`ZAC2020 + star092304`** (~`5k + 10k+` ảnh với 82 lớp biển báo VN, dùng `Class-Masked / Pseudo Loss` để không làm loạn các lớp khác); **`Highway VN / RoadBuddy`** (`8.200+` ảnh cao tốc & dashcam kiểm chứng OOD Drift); và đặc biệt tách riêng **`UIT-CVID21 / ADrone`** (`10k` ảnh góc nhìn Drone) chỉ dùng làm **OOD Test** chứ không trộn vào tập Train để khỏi làm nhiễu camera gắn xe.
>
> Để chống hiện tượng **quên thảm họa (`Catastrophic Forgetting`)** khi fine-tune sang Việt Nam, công thức đề xuất là **Experience Replay 70% BDD100K + 30% dữ liệu VN**, đóng băng 10 tầng đầu (`Freeze=10`, `lr0=1e-3`), đi kèm cổng **`Retain Gate`**: BDD100K gốc không được tụt quá **1 điểm**. Tuy nhiên, theo đúng kỷ luật của phương án R2, đây là **nhánh có điều kiện** — chỉ chạy sau một thử nghiệm ngắn xác minh đủ quota Colab GPU, tuyệt đối không để việc train mới làm trễ hạn tích hợp 96 giờ cơ sở.
>
> Phía bên phải là **vòng lặp Active Learning 4 bước khép kín**: Nhãn `Manual` đã qua QC (`F1 ≥ 98%`) ➜ Thuật toán đa dạng & bất định (`LT/C`, `MI-AOD`, `DINOv2`) chọn ra **Top-250** mẫu không trùng lặp vá đúng Domino Slice yếu ➜ Fine-tune Replay ra `V2` ➜ **Bắt buộc tái hiệu chuẩn toàn bộ `m31_core` và `Conformal q`**, đồng thời lưu SHA-256 mới chứ không bao giờ lấy ngưỡng của model đời cũ áp cho model mới."

- **Ý chính:** Chiến lược thích ứng giao thông VN (`Replay 70/30` + `Retain Gate < 1pt`), tách `ADrone` làm OOD Test, vòng `Active Learning Top-250`, và quy tắc bắt buộc tái hiệu chuẩn M31 mỗi khi đổi checkpoint.
- **Phân tích chuyên sâu & Bằng chứng Repo:**
  - *Vì sao phải khóa tính toàn vẹn khi cập nhật model:* Theo cơ chế của `m31_core/release.py` (`T-14`) và `release_manifest.json`, mỗi `estimator.pkl` và `calibration.json` đều ghim cứng `checkpoint_sha256` (`47a879af...` cho `bdd10_best.pt`). Nếu thay sang `detector_bdd_vn.pt` có SHA-256 khác mà chưa chạy lại `T-13`/`T-14`, hàm `load_release()` từ chối áp dụng và hạ an toàn về `Manual` + cờ `uncalibrated` thay vì cấp khoảng tin cậy 90% sai lệch!
  - *Chuẩn hóa nhãn khi trộn VN (Adapter):* Trong `configs/m31/` đã chuẩn bị cấu trúc mapping taxonomy để xử lý các lớp Việt Nam chưa khớp trực tiếp 10 lớp BDD (chuyển vào `Class-Masked` hoặc quy tắc rõ ràng).
- **Ghi chú trả lời Q&A (Hỏi xoáy):**
  - *Hỏi: Tại sao chỉ chọn Top-250 mẫu mỗi vòng mà không fine-tune toàn bộ 8.000+ ảnh VN ngay?* ➜ **Đáp:** Thứ nhất, chi phí gán nhãn QC `F1 ≥ 98%` cho hàng nghìn ảnh vượt xa ngân sách 96h của R2; thứ hai, chọn **Top-250** dựa trên các ca `Clean-Slate / bất định` + lọc trùng bằng embedding `DINOv2` giúp vá trúng lát cắt yếu (`Domino Slice`) nhanh gấp nhiều lần so với gán ngẫu nhiên.
- **Action Cue:** Chỉ bảng 4 nguồn dữ liệu VN bên trái và quy tắc `Replay 70/30 (<1pt)`, sau đó đi theo vòng tròn 4 bước từ `1. Nhãn Manual` ➜ `4. Tái Hiệu Chuẩn M31` bên phải.

---

### SLIDE 18: Đóng gói lõi `m31-core` trên AutoCVAT, Batch CLI và mở rộng FAISS (`~55 giây` · `★ Pitch chính 10/12`)

> **Lời thoại chi tiết:**
> "Slide 18 đi vào kiến trúc kỹ thuật phần mềm để trả lời câu hỏi: **Hệ thống được đóng gói ra sao để vừa gắn mượt vào AutoCVAT v2.16, vừa dễ kiểm thử độc lập và mở rộng sau này?**
>
> Nhóm áp dụng kiến trúc **Hexagonal Ports & Adapters** như sơ đồ bên trái, đặt toàn bộ trí tuệ M31 vào gói **`m31_core/` tách riêng khỏi `server.py`**:
> - **Phía đầu vào (3 Adapter bên trái):** `DatasetAdapter` chuẩn hóa hệ lớp BDD/VN; `DetectorAdapter` chuẩn hóa mọi detector (`YOLO11`, `YOLO26`, `BDD10`, `RF-DETR`) về chung tọa độ `xyxy` và mã băm weights; cùng khối trích đặc trưng `AutoQC & Audit` tái sử dụng trực tiếp các hàm hình học của AutoCVAT.
> - **Lõi trung tâm (`M31-CORE` màu vàng):** Bao gồm **`15` module Python thuần** đã triển khai trong `AutoCVAT/m31_core/` (`features`, `baselines`, `estimator`, `conformal`, `router_rules`, `evaluator`, `guards`, `telemetry`, `exporter`...), hoàn toàn không phụ thuộc web server hay UI, kiểm tra schema bằng Pydantic, chặn GT online, và luôn trả trạng thái `uncalibrated / unsupported` rõ ràng nếu thiếu điều kiện.
> - **Phía đầu ra (3 cổng bên phải):** Cổng 1 là **AutoCVAT Extension / Widget** tích hợp trực tiếp trên màn hình CVAT với nút `Preview / Apply / Undo`, cơ chế `Fallback <300ms` bảo vệ người gán không bị treo UI, và đồng bộ `4/4` target bundle (`propagate_bundle.py --check PASS`). Cổng 2 là **Batch CLI & Offline Eval (`python -m m31_core.cli`)** dùng lại y hệt `DetectorAdapter` và `m31_core` để xử lý hàng loạt trên CPU hoặc ghép kết quả từ Colab, tính 20 chỉ số và `COCOeval`. Cổng 3 là **FAISS Visual Mining Hook** để mở rộng tìm kiếm mẫu khó tương đồng sau mốc `10/12`.
>
> Một lần nữa khẳng định: nhóm không xây app Streamlit thứ hai làm sản phẩm chính, tránh tách rời khỏi bàn gán nhãn CVAT thật và nhân đôi công bảo trì."

- **Ý chính:** Đóng gói sạch theo Ports & Adapters: tách `m31_core` (`15` module thực tế) + `DetectorAdapter` ra khỏi `server.py`, phục vụ chung cả AutoCVAT Widget lẫn Batch CLI, kèm chốt an toàn `<300ms` và cache khóa theo hash.
- **Phân tích chuyên sâu & Bằng chứng Repo:**
  - *Danh sách module thực tế đã có trong `AutoCVAT/m31_core/`:* `__init__.py`, `autoqc.py`, `baselines.py`, `batch_audit.py`, `cli.py` (3 lệnh `audit-cache`, `infer-and-audit`, `eval-offline`), `conformal.py`, `cvat_bridge.py`, `estimator.py`, `evaluator.py`, `exporter.py`, `features.py`, `guards.py`, `metadata.py`, `router_rules.py`, `telemetry.py`, `zip_ingest.py`.
  - *Cơ chế Fail-Safe & Cache Key:* Cache khóa theo `(image_sha256, weights_sha256, scope_id, policy_hash)` để khi đổi model hoặc đổi threshold tuyệt đối không trả nhầm kết quả cache cũ; khi gọi `POST /m31/audit` lỗi hoặc vượt timeout, AutoCVAT Widget trả về pre-label thô hoặc canvas CVAT bình thường trong `<300ms`.
- **Ghi chú trả lời Q&A (Hỏi xoáy):**
  - *Hỏi: Hiện tại ML Estimator (`T-13`) và Conformal (`T-14`) đã gắn hoàn chỉnh lên Widget CVAT chưa?* ➜ **Đáp thẳng trung thực:** Tại mốc `03/12`, toàn bộ `m31_core` + `POST /m31/audit` + Extension Widget chạy `B0/B1` và `Hybrid/Manual XML` đã thông qua Batch CLI và REST CVAT local (`52/52` box, sai số `0.0 px`); còn phần nối consumer `m31_core/release.py` (nạp `estimator.pkl` T-13 + `calibration.json` T-14) vào endpoint HTTP/Widget và hoàn thiện 5 mốc log thời gian Pilot là đầu việc **`T-15`** ở chặng RC `07/12`.
- **Action Cue:** Trỏ 3 Adapter bên trái ➜ khối vàng `M31-CORE` ở giữa ➜ 3 cổng bên phải (nhấn mạnh ô đứt nét đỏ `FAISS` là phần mở sau 10/12), rồi đọc nhanh cây thư mục bên phải.

---

### SLIDE 19: Kế hoạch 30/11 đến 10/12: 6 bước ưu tiên và cổng bàn giao R2 (`~55 giây` · `★ Pitch chính 11/12`)

> **Lời thoại chi tiết:**
> "Slide 19 trình bày **lộ trình 6 bước ưu tiên mới trong kế hoạch R2** từ `30/11` tới `10/12`, khi toàn bộ công xây dựng UI thừa được chuyển thẳng sang vá lỗi nền tảng, tích hợp Widget AutoCVAT và đo kiểm nghiệm thực nghiệm:
> - **Chặng 1 (`30/11 ➜ 04/12` — Bước 1 đến 4, Demo MVP ⭐):** Khóa baseline AutoCVAT 2.16 (`T-01`), vá 4 lỗi evaluator/model identity (`T-05`), benchmark & **freeze detector `bdd10_best.pt` vào `02/12`** (`T-03`), và gắn `m31_core` + router 3 lối lên AutoCVAT Widget kịp **Live Demo `04/12`**.
> - **Chặng 2A (`04/12 ➜ 07/12` — Bước 4–5, Khóa RC):** Lựa chọn ML Estimator CPU trên `Tune` (`T-13`), tính `q` Conformal `n_cal=300` và khóa policy (`T-14`), bổ sung log 5 chặng thời gian Pilot và **khóa Release Candidate (`RC`) lúc `14:00 07/12`** (`T-15`). (Về mặt kỹ thuật đến tối `03/12`, nhóm đã đẩy trước được hầu hết `T-13` và `T-14` lên sớm hơn dự kiến để dành dư địa ghép nối `T-15` và peer review!).
> - **Chặng 2B (`08/12 ➜ 10/12` — Bước 5–6, Pilot 3 nhánh & Chốt R2 🏁):** Ngày `08/12` mở khóa tập **Test 300 ảnh độc lập** (`T-16`), ngày `09/12` chạy **Pilot 3 điều kiện (90 phiên)** và nghiệm thu QC (`T-17..20`), và ngày **`10/12 21:15`** tổng hợp đủ 20 chỉ số R2, đóng gói môi trường sạch chạy lại được trên máy mới để bàn giao cuối cùng.
>
> Bảng I/O bên dưới định nghĩa rõ *Definition of Done* cho từng cổng: không có bằng chứng artifact thật là không được gắn trạng thái hoàn thành."

- **Ý chính:** Lộ trình 3 chặng (`04/12 Demo MVP` ➜ `07/12 RC` ➜ `10/12 Handover`), 6 bước ưu tiên đầu vào/đầu ra rõ ràng với cổng freeze `02/12` giữ nghiêm kỷ luật không đổi model lúc sát Pilot.
- **Phân tích chuyên sâu & Bằng chứng Repo:**
  - *Nhịp độ thực tế tính đến tối `03/12`:* Cổng `G1 (02/12)` đã qua đúng hạn (`selection.json` freeze `2026-12-02T15:49Z`); tập Demo `30` ảnh (`23 MetaTrain + 7 Tune`) và biên bản `MVP_acceptance.md` (`GO`) đã sẵn sàng cho Demo `04/12`; hai gói nặng `T-13` & `T-14` đã có artifact/report chạy trước chờ Hùng review để rút ngắn rủi ro trước RC `07/12`.
- **Ghi chú trả lời Q&A (Hỏi xoáy):**
  - *Hỏi: Nếu kết nối live giữa trình duyệt CVAT và server hôm Demo `04/12` gặp trục trặc mạng hay auth thì phương án dự phòng là gì?* ➜ **Đáp (theo đúng `MVP_acceptance.md` & `T-12`):** Nhóm chuẩn bị sẵn đường dự phòng **Batch CLI + Overlays + XML (`docs/m31/demo/` trên 30 ảnh 391 box đủ 10 lớp)** đã pass round-trip local (`0.0 px`), cùng checklist quay video dự phòng trước `17:00` nếu cần phát song song — và sẽ công bố minh bạch trạng thái nếu phải dùng bản dự phòng.
- **Action Cue:** Lướt 3 hộp timeline ngang `Chặng 1 ➜ Chặng 2A ➜ Chặng 2B` theo thứ tự ngày `04/12 -> 07/12 -> 10/12`, rồi chỉ nhanh 5 dòng I/O trong bảng DoD phía dưới.

---

### SLIDE 20: Phân công 139 giờ cho 5 thành viên, họp lúc 21h15 (`~45 giây` · `Phụ lục Q&A`)

> **Lời thoại chi tiết:**
> "Slide 20 thể hiện ma trận quản trị và **phân bổ ngân sách `139 giờ` cho 5 thành viên qua `25 công việc`**, khớp đồng bộ với Excel WBS và Gantt:
> - Cơ cấu `139h` chia làm **`96h` thực hiện trực tiếp**, **`10h` review chéo**, **`17,5h` họp đồng bộ lúc `21h15` hằng ngày** (15 phút ngày thường, riêng `04/12` Demo và `10/12` Bàn giao họp 45 phút) và **`15,5h` dự phòng** chỉ dùng xử lý lỗi/access chứ không mở scope.
> - Để dồn lực cho benchmark đa detector đúng cổng `02/12`, bản R2 chuyển `3h` đóng gói của **Nguyễn Bá Duy** (`34h` tổng — Main Lead, chốt AutoCVAT, API/Plugin `T-15`, Fallback `<300ms` và điều phối) sang **Đỗ Huy Kiên** (`20h` tổng — Benchmark detector `T-03`, Profiler CPU `T-07`, tham gia Pilot).
> - **Hoàng Nhật Anh** (`34h` tổng — ML & QC Lead) phụ trách `m31_core` (`T-09/13/14`), Hybrid Xanh/Đỏ/Cam và làm **QC độc lập** cho cả 90 phiên Pilot.
> - **Phạm Mạnh Hùng** (`33h` tổng — Data & Eval Lead) chốt dữ liệu/chống leak (`T-02`), sửa Evaluator & `targets` (`T-04`), mở khóa `Test` (`T-16`) và Domino/Teacher.
> - **Nguyễn Đức Cường** (`18h` tổng — Widget & Report) gắn M31 lên Widget AutoCVAT (`T-06`), dựng 30 mẫu Demo (`T-08`), tổng hợp 20 chỉ số Telemetry và tham gia gán Pilot cùng Kiên và Hùng.
>
> Nguyên tắc kỷ luật là **Zero Self-Merge** (PR của Duy do Nhật Anh hoặc Hùng review) và chỉ tính **Done** khi đủ 4 thứ: output thật + commit + review chéo + log chạy từ môi trường sạch."

- **Ý chính:** Minh bạch ngân sách 139h (96h làm + 10h review + 17.5h họp 21h15 + 15.5h buffer), phân vai rõ 5 thành viên, không chồng chéo và có QC độc lập.
- **Phân tích chuyên sâu & Bằng chứng Repo:**
  - Tổng giờ thực hiện `23 + 23.25 + 24.25 + 13.75 + 11.75 = 96.0h` + `10h review` + `17.5h sync` + `15.5h buffer` = `139.0h` — đã được kiểm tra khớp `=SUM(...)` 0 lỗi trong `M31_Ke_Hoach_Phan_Cong_5_Thanh_Vien.xlsx` (`1_TongQuan_&_KPI`, `2_WBS_Chi_Tiet`, `3_Gantt_Demo04_Chot10`).
  - Việc tách **Nhật Anh** ra làm **QC độc lập** khỏi 3 người gán Pilot (`Kiên, Cường, Hùng`) giúp đảm bảo `M08 (F1 ≥ 98%)` và `M11 (Rework rate)` không bị chủ quan tự chấm.
- **Ghi chú trả lời Q&A (Hỏi xoáy):**
  - *Hỏi: Nếu một thành viên bận đột xuất hoặc bị nghẽn task thì quỹ `15,5h` dự phòng có đủ không?* ➜ **Đáp:** Quy tắc của nhóm là mỗi tối `21h15` kiểm log done/blocked; nếu thành viên kẹt hoặc báo Zalo trước `≥6h`, quỹ dự phòng `15.5h` được dùng xử lý blocker (như access CVAT, pycocotools hoặc gán bù Pilot), tuyệt đối không dùng quỹ dự phòng để mở thêm tính năng ngoài scope R2.
- **Action Cue:** Trỏ lịch họp `21h15` bên trái (nhấn mạnh `04/12` và `10/12`), rồi đọc lướt ma trận 5 người và dòng `34 + 34 + 33 + 20 + 18 = 139h`.

---

### SLIDE 21: 4 yêu cầu về dữ liệu, provenance model và kiểm chứng thực nghiệm (`~45 giây` · `Phụ lục Q&A`)

> **Lời thoại chi tiết:**
> "Slide 21 chốt lại **4 hàng rào liêm chính khoa học** bảo vệ toàn bộ kết quả thí nghiệm của nhóm khỏi lỗi rò rỉ dữ liệu hoặc báo cáo ảo:
> 1. **Chặn rò rỉ theo `scene_id` và khóa Provenance Detector:** Toàn bộ 2.000 ảnh phát triển tách rạch ròi 4 tập `MetaTrain / Tune / Calib / Test` + `30` ảnh Pilot theo `scene_id` và `image_sha256` (đã kiểm `T-02/T-11` cho **`0/10` cặp trùng lặp**). Detector `bdd10_best.pt` được xác minh huấn luyện trên 85/15 tập *official train*, hoàn toàn không đụng tập *official val*, và mọi log đều lưu rõ `model_requested vs resolved + SHA-256`.
> 2. **Zero GT lúc suy đoán & Chống quên BDD:** API online từ chối thẳng với `HTTP 400` nếu payload có bất kỳ trường GT nào; bộ tạo targets giữ nguyên 100% GT gốc (không xóa box `<15px`); dữ liệu góc nhìn Drone tách riêng làm OOD Test, còn nhánh Replay giữ BDD gốc tụt `<1 điểm`.
> 3. **Pilot 3 điều kiện công bằng:** `Manual`, `AutoCVAT-base` và `AutoCVAT+M31` dùng chung một detector và bộ 10 lớp cuối; tính trọn thời gian cả `import + gán + export + QC + rework`, hậu QC đạt **`F1 ≥ 98%`** và công bố cả kết quả âm nếu có.
> 4. **100% Log thật & Không đánh tráo trạng thái:** Phân tách rõ giữa *đo có GT*, *ước lượng không GT*, và *unavailable / chưa hiệu chuẩn*; thiếu `Calib` hợp lệ thì không cấp khoảng `90%` giả, và hỏng API thì bật `Fallback <300ms` để người dùng vẫn làm việc trên CVAT bình thường."

- **Ý chính:** 4 hàng rào khóa chặt mọi lỗ hổng phương pháp phổ biến trong đồ án AI (data leakage, nhầm checkpoint, rò GT, đo thiếu công đoạn và báo cáo trạng thái giả).
- **Phân tích chuyên sâu & Bằng chứng Repo:**
  - *Kiểm chứng thực tế đã đạt ở T-11 (`MVP_acceptance.md`):* `check_t02_manifest.py` xác nhận `10/10` cặp split overlap = `0`; `test_t10_mvp.py` & `test_t09_api.py` xác nhận `HTTP 400` GT guard trên cả JSON lẫn proxy base64 & multipart; `tools/build_m31_demo.py --check` xác nhận 30 ảnh Demo chỉ trích từ `23 MetaTrain + 7 Tune` (`0` ảnh chạm `Calib/Test/Pilot`).
- **Ghi chú trả lời Q&A (Hỏi xoáy):**
  - *Hỏi: Nếu `bdd10_best.pt` có 4 ảnh MetaTrain bị lỗi hình học GT thì nhóm xử lý thế nào?* ➜ **Đáp (theo `T13_IMPLEMENTATION.md`):** Khi rà T-04/T-13, nhóm phát hiện đúng 4 ảnh MetaTrain có hộp GT lỗi hình học và 4 ca Tune cần rà lớp; nhóm đã tách riêng vào `eligible_for_fit = False` với biên bản `data_checks.json` (lọc trên `MetaTrain` còn `996` ảnh để không đầu độc mô hình, nhưng giữ nguyên đủ `400` ảnh `Tune` và đồng bộ bản vá `T-04 v2` với Hùng) — minh bạch tới từng image ID!
- **Action Cue:** Gõ nhịp đều qua 4 thẻ Đỏ ➜ Vàng ➜ Xanh dương ➜ Xanh lá, dừng ngắn ở thanh callout cuối nhấn mạnh kỷ luật báo cáo trung thực `04/12` và `10/12`.

---

### SLIDE 22: Tích hợp AutoCVAT + M31, kế hoạch 139h và 25+ tài liệu tham khảo (`~45 giây` · `★ Pitch chính 12/12`)

> **Lời thoại chi tiết:**
> "Tổng kết toàn bộ bài trình bày trong 3 điểm cốt lõi:
> 1. **Xuất phát từ bài toán doanh nghiệp & người dùng thật:** Khâu gán nhãn chiếm 50–80% chi phí CV; M31 dùng câu chuyện thực chiến làm kim chỉ nam để chặn *Negative Gain* & *Anchoring Bias*, giải phóng Annotator khỏi box rác, dồn lực QA đúng chỗ và giảm ~80% tải GPU Teacher nhờ leo thang chọn lọc, triển khai self-hosted ngay trên hạ tầng AutoCVAT + CVAT miễn phí SaaS.
> 2. **Kiến trúc thực dụng nhưng chuẩn chỉnh:** Tái sử dụng `AutoCVAT v2.16.0`, tách `m31_core` (`15` module Python) và `DetectorAdapter` độc lập khỏi `server.py`, vá dứt điểm 4 lỗ hổng định danh/evaluator trước khi đo, và mở rộng shortlist chọn **`bdd10_best.pt`** tăng AP50 từ `14.8%` lên `54.0%` đủ 10 lớp.
> 3. **Chứng minh đa tầng & kế hoạch `139h` kỷ luật:** Từ `15/15` test AutoCVAT nền tảng, `0.038 ms` CPU audit, `49%` giảm MAE công sửa trên `Tune` với Conformal `q = 7.81`, `0.0 px` sai số XML round-trip CVAT, tới **Pilot 3 điều kiện 90 phiên** cùng **20 chỉ số Telemetry R2** vào mốc **`10/12`** — tất cả đứng trên nền tảng hơn **25 công trình khoa học xác thực** (`ICLR, ICML, ECCV, CVPR, WACV, ICIP`).
>
> Nhóm A-005 — *Crack The Egg* đã sẵn sàng cho phần Live Demo MVP `04/12` và trân trọng lắng nghe câu hỏi phản biện từ Anh Mentor và Hội đồng!"

- **Ý chính:** Khép vòng tròn trọn vẹn Story ➜ Business/User Value ➜ Architecture & Bugfixes ➜ Real Evidence & Honest Pilot ➜ References.
- **Action Cue:** Nhìn bao quát Mentor & Hội đồng khi đọc 3 trụ cột bên trái, trỏ nhanh khối tím **25+ công trình khoa học** bên phải và kết thúc dứt khoát để bước vào demo / Q&A.

---

## Phụ Lục Q&A Bổ Sung (Các Câu Hỏi Chuyên Sâu Hay Gặp Cho Phần 07–22)

1. **Hỏi: Tại sao trên Tune (`T-13`) mô hình tuyến tính `linear` lại thắng cả `ExtraTrees` lẫn `HistGradientBoosting` ở `MAE B_full` (`3.555` vs `3.711`/`3.741`)?**
   - *Đáp (Hoàng Nhật Anh):* Vì `43` đặc trưng box và `48` đặc trưng ảnh đã được thiết kế giàu tín hiệu hình học/xác suất (`confidence`, `AutoQC`, tổng `1 - conf`, `n_pred_supported` có tương quan gần như tuyến tính với số thao tác sửa `B_full`). Ở cỡ mẫu `996` ảnh fit trên CPU, mô hình tuyến tính có `StandardScaler + Ridge` khái quát hóa ổn định hơn cây quyết định dễ overfit nhiễu cục bộ, lại chạy nhanh hơn `7–17` lần (`2.615 ms` vs `19.56–45.68 ms`).
2. **Hỏi: Khi triển khai bản `T-14` lên sản phẩm thực tế, `policy_r2_v1_tune_locked` đang dùng `t_drop = 0.1` trong khi Slide 12 ghi `P(FP) ≥ 0.7` (tương đương conf thấp < 0.3). Vì sao có sự chênh lệch con số này?**
   - *Đáp (Nguyễn Bá Duy / Hoàng Nhật Anh):* Điểm này rất tinh ạ! Con số `P(FP) ≥ 0.7` trên Slide 12 là ngưỡng minh họa khái niệm cho xác suất dự đoán rác ở mô hình `MetaDetect P(TP/FP)`, còn trong `configs/policy_v1.json` của `T-14`, `drop_max = 0.1` là ngưỡng **khóa bảo thủ trên Tune** áp lên điểm box chưa hiệu chuẩn (`score_kind = ml_uncalibrated`) để bảo vệ tối đa `keep_precision = 95.15%` và tránh xóa nhầm box thật trước khi có đủ hiệu chuẩn xác suất box. Toàn bộ ngưỡng đều nằm trong config versioned kèm SHA-256 nên chỉnh được mà không sửa code lõi.
3. **Hỏi: Nếu `Fallback <300ms` kích hoạt do server bận thì người dùng CVAT có mất công đang vẽ dở không?**
   - *Đáp (Nguyễn Bá Duy):* Không bao giờ mất ạ. Cơ chế `timeout/fallback <300ms` chỉ bọc quanh lời gọi chấm điểm/lọc `m31_core`; nếu vượt ngưỡng hoặc backend lỗi, AutoCVAT trả về nguyên pre-label thô hoặc để nguyên canvas CVAT hiện tại với thông báo lỗi nhẹ trên Widget. Người gán vẫn tiếp tục vẽ và lưu XML trên CVAT bình thường.
4. **Hỏi: Trong `T-07`, tại sao báo cáo ghi `audit_p50 = 0.038 ms` nhưng ở `T-13` lại ghi `est_cpu_overhead_ms = 2.615 ms`?**
   - *Đáp (Đỗ Huy Kiên / Hoàng Nhật Anh):* Đây là hai tầng tính toán khác nhau đo trên cùng CPU 12 nhân: `0.038 ms` ở `T-07` là chi phí thực thi bộ **rules B0/B1 (`m31_core` baseline)** cho mỗi ảnh trên tập 100 ảnh; còn `2.615 ms` ở `T-13` là chi phí trích xuất đầy đủ **`43` đặc trưng box + `48` đặc trưng ảnh + suy đoán mô hình ML `track_a_light_linear`**! Cả hai đều cực nhẹ, chỉ chiếm dưới `3%` so với thời gian suy đoán detector (`~90–265 ms`) trên CPU.
