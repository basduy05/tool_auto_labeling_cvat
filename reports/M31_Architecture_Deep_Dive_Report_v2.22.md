# Báo Cáo Kiến Trúc Toàn Diện & Giải Nghĩa Chuyên Sâu Hệ Thống AutoCVAT + M31 (`v2.22.0`)

- **Đề tài:** `M31 — Auto-Label Correction Estimator` (*Ước lượng công sửa pre-label để định tuyến tự động Full-assisted / Hybrid-assisted / Manual & kiểm định chất lượng dữ liệu trên CVAT*)
- **Đội thực hiện:** `Team A-005 (Crack The Egg)`
- **Phiên bản phần mềm kiểm toán:** AutoCVAT + M31 **`v2.22.0`** · Ngày cập nhật: `2026-12-06`
- **Tài liệu đi kèm:**
  - Slide trình chiếu tương tác 16:9 (14 slide): [M31_Architecture_Presentation_v2.22.html](../m31/M31_Architecture_Presentation_v2.22.html)
  - Kịch bản thuyết trình chi tiết & Q&A Defense: [M31_Architecture_Presentation_Script_v2.22.md](../m31/M31_Architecture_Presentation_Script_v2.22.md)

---

## 0. Giải Thích Cho Người Chưa Biết Gì Về Đề Tài (Đọc 2 Phút Là Hiểu)

### 0.1. Gán nhãn dữ liệu (Data Annotation) là gì và tại sao nó tốn tiền?
Để dạy xe tự hành (ADAS) nhận ra đâu là ô tô, xe máy, người đi bộ, đèn giao thông, con người phải ngồi vẽ từng khung chữ nhật (*bounding box*) quanh vật thể trên hàng chục nghìn bức ảnh — thường làm trên phần mềm **CVAT**. Trong các dự án Thị giác Máy tính (Computer Vision), riêng khâu vẽ và kiểm tra nhãn này chiếm **50–80% ngân sách và thời gian**.

### 0.2. "Pre-label" là gì và tại sao AI vẽ sẵn đôi khi lại làm CHẬM hơn?
Để tiết kiệm công sức, kỹ sư cho một mô hình AI (*Detector*, ví dụ YOLO) chạy trước để vẽ sẵn khung (*pre-label*), rồi người gán nhãn chỉ việc sửa lại.
- **Ảnh dễ (ban ngày, đường thoáng):** AI vẽ đúng 12/14 xe → người gán chỉ sửa 2 khung → **nhanh hơn nhiều**.
- **Ảnh khó (đêm mưa, chói đèn, giao lộ Việt Nam dày đặc xe máy nhỏ):** AI vẽ sai, vẽ thừa khung rác (*False Positive / Spurious*), vẽ lệch viền (*Localization error*) và bỏ sót xe trong góc tối (*Silent False Negative*). Lúc này người gán phải bấm xóa hàng loạt khung rác rồi vẽ lại từ đầu — **tốn nhiều thao tác hơn cả tự vẽ từ ảnh trắng** (gọi là **Negative Gain**), đồng thời dễ bị ảnh hưởng tâm lý tin nhầm khung sai của AI (**Anchoring Bias**).

### 0.3. Hệ thống M31 + AutoCVAT giải quyết bài toán này như thế nào?
Hãy hình dung M31 giống như **bác sĩ phân loại cấp cứu (Triage)** đứng ngay trước bàn làm việc CVAT của người gán nhãn:
1. **Không cần đáp án chuẩn (Zero Ground Truth):** Trước khi người gán đụng tay vào ảnh, M31 nhìn vào ảnh và các khung AI vẽ sẵn (hoặc nhãn người vừa gán) để ước lượng: *"Bức ảnh này cần sửa bao nhiêu thao tác (`B_hat`)? Độ tin cậy thống kê của dự báo là bao nhiêu (`Conformal C90`)?"*
2. **Định tuyến 3 lối thông minh (`Learning-to-Defer`):**
   - **Full-assisted:** Nhãn AI đã rất tốt → giữ tự động, chỉ duyệt lướt.
   - **Hybrid-assisted:** Chỉ giữ các khung tin cậy cao, lọc bớt khung rác, đánh dấu vùng biên cần rà nhanh.
   - **Manual:** Dự báo sửa quá tốn công (hoặc thiếu thông tin an toàn) → chuyển sang vẽ thủ công từ đầu để tránh *Negative Gain*.
3. **Kiểm định chéo & Giải thích bằng AI:** Với các ca khó, hệ thống gọi **Hội đồng Critic khác họ mô hình** (YOLO khác họ + MobileSAM + **SAM 3 FP16** trên GPU Colab) để phát hiện 4 loại lỗi chuẩn khoa học (TIDE), rồi dùng **Cohere Reasoning AI** giải thích bằng tiếng Việt rõ ràng từng khung, từng danh mục nhãn (*Per-Category*), đi kèm giao diện **Preview / Apply / Undo an toàn 100%** ngay trong trình duyệt CVAT.

---

## 1. Bức Tranh Tổng Thể 5 Tầng Kiến Trúc Thực Tế (`v2.22.0`)

Hệ thống được thiết kế theo nguyên tắc **Tách lõi trí tuệ khỏi giao diện**: nền tảng **AutoCVAT** đóng vai trò cầu nối vận hành (Extension trình duyệt + FastAPI server), còn toàn bộ thuật toán khoa học của **M31** nằm độc lập trong gói `m31_core/` — có thể kiểm thử độc lập (`150+` unit tests) và chạy qua CLI ngay cả khi không bật trình duyệt.

```mermaid
flowchart TB
    subgraph L0["TẦNG 0: GIAO DIỆN NGƯỜI DÙNG & CẦU NỐI CVAT"]
        CVAT["CVAT Web UI<br/>(cvat.ai / cvat.edufun.ai / local)"]
        EXT["AutoCVAT Extension + Widget<br/>devtools_snippet.js · v2.22.0<br/>Preview Toggle · Box Inspector · CoT · Chat"]
        HUB["M31 Control Hub (/hub)<br/>m31_hub.html<br/>ZIP Batch · Data Mining · Telemetry"]
        CVAT <--> EXT
    end

    subgraph L1["TẦNG 1: CỔNG API, BẢO VỆ & CHUẨN HÓA DỮ LIỆU"]
        API["FastAPI Gateway (server.py)<br/>Zero-GT Guard · Fail-Closed Weights · Privacy Guard"]
        ADAPT["Detector Adapter & Ontology<br/>detector_adapter.py · zip_ingest.py<br/>Chuẩn hóa xyxy [0,1] + VN Ontology Aliases"]
        MINING["Data Mining & Slice Discovery<br/>embedding_dedup.py · slice_eval.py · active_mining.py"]
        API --> ADAPT --> MINING
    end

    subgraph L2["TẦNG 2: LÕI ƯỚC LƯỢNG NO-GT, CONFORMAL & ĐỊNH TUYẾN"]
        FEAT["Trích xuất Đặc trưng & Hình học<br/>features.py · autoqc.py"]
        EST["ML Estimator (track_a_light_linear)<br/>estimator.py · CPU 2.615 ms/ảnh"]
        CONF["Split Conformal C90 & CRC<br/>conformal.py · router_rules.py<br/>box_status: ok / unverified / problem"]
        FEAT --> EST --> CONF
    end

    subgraph L3["TẦNG 3: HỘI ĐỒNG CRITIC ĐỘC LẬP, TTA & TEACHER SAM 3"]
        CRITIC["Heterogeneous Critic + Flip-TTA<br/>label_critic.py · 4 lỗi TIDE"]
        TEMP["Temporal Video Mining [t-2..t+2]<br/>temporal_mining.py · Gap/Flicker/Jitter"]
        SAM3["SAM 3 FP16 Shared Colab Host (v1.3.0)<br/>sam3_critic.py · Visual Exemplar · _INFER_LOCK"]
        CRITIC --- SAM3
    end

    subgraph L4["TẦNG 4: BATCH AUDIT, PER-CATEGORY & COHERE REASONING"]
        BATCH["Batch / Job Audit & Per-Category Metrics<br/>batch_audit.py · Smart Split XML/CSV/HTML"]
        COHERE["Cohere Multi-Pass Reasoning<br/>cohere_explain.py<br/>command-a-reasoning-08-2025 · Không gửi file_name"]
        TELE["5-Stage Telemetry & Offline Evaluator<br/>telemetry.py · evaluator.py (Hungarian + COCOeval)"]
        BATCH --> COHERE
    end

    EXT <--> API
    HUB <--> API
    ADAPT --> FEAT
    ADAPT --> CRITIC
    ADAPT --> TEMP
    CONF --> BATCH
    CRITIC --> BATCH
```

---

## 2. Giải Nghĩa Chi Tiết Từng Tầng Kiến Trúc (Kèm Bằng Chứng Mã Nguồn)

### Tầng 0 — Giao diện Tích hợp CVAT, Chống Mixed-Content & An Toàn Thao Tác
- **Thành phần:** [devtools_snippet.js](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/web_client/devtools_snippet.js), [extension/manifest.json](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/extension/manifest.json), [m31_hub.html](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/web_client/m31_hub.html), [propagate_bundle.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/tools/propagate_bundle.py).
- **Cơ chế kỹ thuật quan trọng:**
  1. **Extension Background Proxy:** CVAT chạy trên HTTPS (`cvat.ai` / `cvat.edufun.ai`), còn AI server chạy cục bộ `http://127.0.0.1:5000`. Chrome chặn gọi HTTP từ trang HTTPS (*Mixed Content*). Background service worker của Extension đóng vai trò proxy an toàn, chuyển tiếp yêu cầu giữa tab CVAT và server cục bộ.
  2. **An toàn không phá hủy dữ liệu người gán (Non-Destructive Guarantee):**
     - Bắt buộc **Xem trước Overlay** trước khi mở khóa nút **Áp dụng vào CVAT**.
     - Nút **Áp dụng** chỉ gọi `POST /api/jobs/{id}/annotations/?action=create` — **không bao giờ tự sửa hoặc tự xóa** nhãn đã có sẵn trên CVAT.
     - Nút **Hoàn tác M31 (Undo)** chỉ xóa đúng các shape do M31 tạo ra *và còn nguyên tọa độ gốc*; bất kỳ box nào người gán đã chỉnh tay đều được giữ lại an toàn.
  3. **Trải nghiệm tương tác (`v2.22.0`):**
     - Quản lý trạng thái lớp phủ tập trung (`overlayMode`: `none | preview | critic | problem`) chống xung đột giữa vòng lặp đồng bộ frame và Preview Overlay; gộp gọn thanh thao tác còn 3 nút (`Xem trước / Ẩn overlay`, `Áp dụng vào CVAT`, `Hoàn tác M31`).
     - Cơ chế rê chuột capture-phase (`document` `pointermove`) + DOM hit-test `cvat_canvas_shape_<id>` mở **Box Inspector Tooltip** tức thời cho từng khung.
     - Trình phân tích Markdown GFM an toàn (`renderSafeMarkdown`) hiển thị chuẩn cả bảng biểu (`<table>`), tiêu đề, danh sách và mã lệnh từ Cohere mà không dùng `innerHTML` thô.
  4. **Đóng gói nhất quán:** [propagate_bundle.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/tools/propagate_bundle.py) đồng bộ 1 nguồn `devtools_snippet.js` ra 4 bản phân phối (`extension/bundle.js`, `AutoCVAT_Extension/bundle.js`, `AutoCVAT_Extension.zip`, `autocvat_widget.user.js`) kèm `manifest.json` và xác minh bằng mã băm `SHA-256`.

---

### Tầng 1 — Cổng API, Hàng Rào Liêm Chính & Chuẩn Hóa Dữ Liệu
- **Thành phần:** [server.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/server.py), [m31_core/guards.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/guards.py), [m31_core/detector_adapter.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/detector_adapter.py), [m31_core/zip_ingest.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/zip_ingest.py).
- **4 hàng rào bảo vệ bắt buộc (được vá từ đầu dự án `T-05`):**
  1. **Zero Ground Truth Guard (`reject_ground_truth`):** Từ chối đệ quy mọi trường `ground_truth`, `gt`, `gt_boxes`, `targets`, `annotations_gt` trên mọi API online (trả `HTTP 400`). Đảm bảo tuyệt đối không có rò rỉ đáp án vào luồng dự đoán.
  2. **Fail-Closed Model Identity:** Cấm tự động fallback ngầm sang model khác khi thiếu file weights (lỗi từng tồn tại ở `server.py:830`); bắt buộc ghi nhận `model_requested`, `model_resolved` và `weights_sha256`.
  3. **Detector Adapter & Chuẩn hóa Ontology Việt Nam:** Chuẩn hóa mọi đầu ra detector về tọa độ pixel `xyxy`, confidence thang `[0, 1]`, đồng thời ánh xạ chuẩn các nhãn giao thông Việt Nam (`motorbike`, `three wheeler`, `scooter`, `xe may` → `motorcycle`; `person` → `pedestrian`) trong [zip_ingest.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/zip_ingest.py) để không bị gắn cờ oan Out-of-Scope (`OOS`).
  4. **Cohere Privacy Guard:** Khi gọi Cohere API giải nghĩa kết quả kiểm định, hệ thống **tuyệt đối không gửi `file_name`** hay dữ liệu ảnh thô ra ngoài, chỉ gửi thống kê ẩn danh (`job_id`, `frame`, `object_id`, kích thước, `p_tp`, `route`).

---

### Tầng 2 — Lõi Ước Lượng No-GT, Hiệu Chuẩn Thống Kê & Định Tuyến 3 Lối
- **Thành phần:** [m31_core/features.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/features.py), [m31_core/autoqc.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/autoqc.py), [m31_core/estimator.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/estimator.py), [m31_core/conformal.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/conformal.py), [m31_core/router_rules.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/router_rules.py).
- **Cách hoạt động (từ trực giác đến công thức):**
  1. **Target khách quan thay vì bấm giờ cảm tính:** Thay vì huấn luyện ML theo số giây người gán bấm (nhiễu lớn giữa người nhanh/chậm), M31 định nghĩa **Edit Burden (`B_full`)** bằng số thao tác hình học bất biến rút ra từ Hungarian Matching (1 xóa box thừa + 1 vẽ box sót + 1 chỉnh viền lệch + 1 đổi sai nhãn).
  2. **Mô hình ước lượng `track_a_light_linear`:** Nhận đặc trưng không GT gồm phân vị confidence (`p10`, `min`, `mean`), cảnh báo hình học `AutoQC`, ngữ cảnh (`weather`, `scene`, `timeofday`), mật độ box và kích thước tương đối.
     - Chạy trên CPU chỉ tốn **`2.615 ms/ảnh`** (nhanh hơn **152 lần** so với Track B chạy Flip-TTA `398.65 ms/ảnh`, trong khi MAE gần như tương đương `3.555` vs `3.490`).
     - Hiệu chuẩn xác suất cấp box `p_tp` đạt **`box_auroc = 0.8316`**, **`box_brier = 0.1149`**, **`box_ece = 0.0088`** trên tập BDD100K Tune (`400` ảnh).
  3. **Bảo chứng bất định bằng Split Conformal (`C90`):** Trên tập hiệu chuẩn độc lập `Calib = 300` ảnh (`rank = 271`), hệ thống tính bán kính sai số `q` (hiện `7.81–8.32` edit-units) để đưa ra khoảng tin cậy 90% `[max(0, B_hat - q), B_hat + q]`. Nếu cận trên `B_upper` vượt ngưỡng an toàn (hoặc thiếu metadata, 0 box), bộ định tuyến `L2D` tự động đẩy về `Manual`.
  4. **Xử lý triệt để False Positive trên nhãn thủ công (Nguyên lý Conformal Risk Control — ICLR 2024 & ObjectLab — ICML 2023):**
     - Trước `v2.19`, nhãn người vẽ tay trên CVAT không có `confidence` bị gán mặc định `0.55`, khiến 100% box đúng bị gắn chữ `Problem`.
     - Nay [server.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/server.py) tách rạch ròi **`box_status`**: `ok` (đạt chuẩn), `unverified` (hợp lệ hình học nhưng chưa có confidence/chưa đối chiếu ảnh thật), và `problem` (có lỗi thực sự: trùng lặp cùng lớp `IoU >= 0.85`, hình học dị dạng, siêu nhỏ `< 12px` hoặc `< 0.02%`, hoặc bị Visual Critic xác nhận lỗi).
     - Kết quả đo thực nghiệm trên kịch bản giao thông đông đúc Việt Nam: **FPR giảm từ `100.0%` xuống `0.0%`**, trong khi **Recall bắt lỗi tiêm thật giữ nguyên `100.0%` (`3/3`)**.

---

### Tầng 3 — Hội Đồng Critic Độc Lập, Flip-TTA, Temporal Mining & Teacher SAM 3 FP16
- **Thành phần:** [m31_core/label_critic.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/label_critic.py), [m31_core/temporal_mining.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/temporal_mining.py), [m31_core/sam3_critic.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/sam3_critic.py), [notebooks/AutoCVAT_SAM3_Colab.ipynb](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/notebooks/AutoCVAT_SAM3_Colab.ipynb).
- **4 năng lực cốt lõi:**
  1. **Phân loại 4 nhóm lỗi chuẩn TIDE (`POST /m31/critic/audit_frame`):**
     - `suspected_missed` (Bỏ sót vật thể — *Silent FN*)
     - `suspected_spurious` (Khung rác / dự đoán thừa — *FP*)
     - `class_conflict` (Đúng vị trí nhưng gán nhầm lớp)
     - `localization_mismatch` (Lệch khung viền, kiểm chứng thêm bằng MobileSAM / SAM 3 mask IoU)
  2. **Horizontal-Flip Consistency TTA (CSD NeurIPS'19 / Soft Teacher ICCV'21):** Hàm `flip_boxes_horizontal()` & `merge_flip_tta_detections()` kiểm tra tính bất biến khi lật ngang ảnh (`IoU >= 0.55`), tăng độ ổn định cho vật thể thật và làm suy giảm nhiễu đơn chiều (`6/6` nhiễu bị hạ xuống `< 0.30`).
  3. **Temporal Video Mining (`POST /m31/critic/audit_job`):** Quét cửa sổ thời gian `[t-2 .. t+2]` trên chuỗi frame video CVAT để bắt lỗi nhấp nháy (*flicker*), mất khung giữa chừng (*gap*), và rung tọa độ (*jitter*) mà ảnh đơn không thấy được.
  4. **SAM 3 FP16 Shared Team Colab Host (`v1.3.0`):** Cho phép cả nhóm dùng chung 1 GPU Colab T4/L4 (tự phát hiện URL tunnel qua Google Drive `live_worker.json`, bảo vệ bằng `AUTOCVAT_TEAM_KEY` tách khỏi git, chống OOM bằng `_INFER_LOCK`, hỗ trợ *Visual Exemplar* lấy box CVAT làm mẫu tìm vật thể hiếm bị sót).

---

### Tầng 4 — Batch/Dataset Audit, Đánh Giá Theo Category, Control Hub & Cohere Multi-Pass
- **Thành phần:** [m31_core/batch_audit.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/batch_audit.py), [m31_core/cohere_explain.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/cohere_explain.py), [m31_core/embedding_dedup.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/embedding_dedup.py), [m31_core/slice_eval.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/slice_eval.py), [m31_core/active_mining.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/active_mining.py), [m31_core/telemetry.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/telemetry.py).
- **Chức năng:**
  1. **Batch Audit & Smart Split:** Nhận toàn bộ CVAT Job hoặc file `.ZIP` (CVAT XML / YOLO TXT / COCO JSON / ảnh thô), chấm điểm toàn bộ lô, xuất hàng đợi QA Top-K%, và tự động chia gói XML theo chiến lược `by_route` / `load_balanced_effort` / `fixed_size`.
  2. **Per-Category Quality Metrics (`summary.per_category_metrics`):** Đánh giá chi tiết từng danh mục nhãn (số box, tỷ lệ %, `Keep/Review/Drop`, `mean_p_tp`, `category_quality_score`, `mean_confidence`, `small_box_count`, cờ `SAFETY`/`OOS` và `risk_level`). Đã sửa triệt để lỗi đọc nhầm khóa `p_tp` thay vì `p_tp_or_score` ở `v2.20` (nay phân tách rõ, ví dụ `motorcycle 95.9 OK`, `pedestrian 93.3 OK`, `car 91.8 OK`, `ignore region 56.4 HIGH_RISK`).
  3. **Cohere Multi-Pass Reasoning:** Sử dụng `command-a-reasoning-08-2025` (chế độ *Chi tiết*, đa lượt qua `POST /m31/dataset/{batch_id}/explain_pass`, hiển thị tiến trình CoT thời gian thực) và `command-a-03-2025` (chế độ *Ngắn gọn* / fallback), tích hợp chat đa lượt trực tiếp trong Widget CVAT và hiển thị bảng Markdown sạch đẹp.

---

## 3. Bản Đồ Tệp Nguồn & API Thực Tế Trong Repo

| Tầng | File chính | Endpoint / Giao diện tương ứng |
|---|---|---|
| **Tầng 0** | `web_client/devtools_snippet.js`, `extension/*`, `web_client/m31_hub.html` | Widget CVAT (3 subtab M31), `GET /hub`, `GET /m31/assets/mascots` |
| **Tầng 1** | `server.py`, `m31_core/guards.py`, `m31_core/detector_adapter.py`, `m31_core/zip_ingest.py` | `GET /health`, `POST /predict`, `POST /m31/audit` |
| **Tầng 2** | `m31_core/features.py`, `m31_core/autoqc.py`, `m31_core/estimator.py`, `m31_core/conformal.py`, `m31_core/router_rules.py` | `POST /m31/audit`, `POST /m31/job/audit_batch` |
| **Tầng 3** | `m31_core/label_critic.py`, `m31_core/temporal_mining.py`, `m31_core/sam3_critic.py`, `notebooks/AutoCVAT_SAM3_Colab.ipynb` | `POST /m31/critic/audit_frame`, `POST /m31/critic/audit_job`, `POST /m31/job/verify_frame_visual`, `/m31/sam3/*` |
| **Tầng 4** | `m31_core/batch_audit.py`, `m31_core/cohere_explain.py`, `m31_core/embedding_dedup.py`, `m31_core/slice_eval.py`, `m31_core/active_mining.py`, `m31_core/telemetry.py` | `POST /m31/dataset/upload_audit`, `POST /m31/dataset/{id}/explain_pass`, `POST /m31/dataset/{id}/explain`, `GET /m31/dataset/{id}/export` |

---

## 4. Liêm Chính Khoa Học: Đã Chứng Minh Thật vs. Khoảng Trống Còn Lại

Để đảm bảo tuyệt đối **liêm chính khoa học** trước Mentor và Hội đồng, bảng sau tách rạch ròi giữa những gì **đã chạy & đo thực tế** với những gì **chưa hoàn thành hoặc còn hạn chế**:

| Hạng mục | Trạng thái | Bằng chứng / Con số thực tế | Hạn chế & Việc cần làm tiếp |
|---|---|---|---|
| **Dữ liệu & Chống rò rỉ (`T01–T04`)** | **ĐÃ HOÀN THÀNH (100%)** | `MetaTrain=996`, `Tune=400`, `Calib=300`, `Test=300 (locked)`, `Pilot=30 (locked)`, `0` trùng scene/SHA-256. | Giữ khóa chặt `Test` và `Pilot` cho đến khi chốt xong P0. |
| **Core Estimator & Conformal (`T13–T14`)** | **ĐÃ CHẠY TRÊN TUNE/CALIB** | `track_a_light_linear`: `AUROC=0.8316`, `ECE=0.0088`, `MAE=3.555` (vs `B1=6.931`), `2.615 ms/ảnh`. | Bán kính Conformal `q=7.81–8.32` khá rộng → đẩy **85.0% ảnh Tune (`340/400`)** sang `Manual` (an toàn nhưng giảm tỷ lệ tự động hóa). |
| **Khắc phục False Positive (`v2.19–v2.20`)** | **ĐÃ KIỂM CHỨNG** | Kịch bản giao thông VN không confidence: `FPR: 100.0% → 0.0%`, `Recall: 100.0%`, Flip-TTA triệt tiêu `6/6` nhiễu. Category score hết kẹt `50.0`. | Mới kiểm chứng trên kịch bản mô phỏng & dữ liệu CVAT thực tế đơn lẻ; chưa có benchmark quy mô lớn trên tập VN có GT. |
| **Confirmation Bias ở Critic (`label_critic.py`)** | **PHÁT HIỆN LỖI CẦN VÁ (P0)** | `self_bdd10` bị mù 100% trước lỗi chính mình; `yolo11m` độc lập phá vỡ vòng lặp (`80%` Spurious recall). | **`committee_sam` vẫn đưa `bdd10_best.pt` vào hội đồng** khi chấm pre-label cùng nguồn → tự phủ quyết (`0%` Missed/Spurious/Loc ở Scenario 1A). Cần bật **Committee Self-Exclusion**. |
| **Teacher SAM 3 FP16 & Data Mining** | **ONLINE OK — CHƯA BENCHMARK LỚN** | Shared Team Colab Host `v1.3.0` chạy ổn định; Data Mining vượt trội ở Weak Slice (`34.78%` vs `24.35%` @25%). | Benchmark Data Mining hiện mới `N=24` ảnh (cần mở rộng lên `Tune=400`); chưa có dòng benchmark định lượng SAM 3 trên Tune và chưa nối Selective Critic vào Batch Audit. |
| **Kiểm định Độc lập `Locked Test` (`T-16`)** | **CHƯA CHẠY (`0%`)** | `test_split_locked: true`, `holdout_evaluation_performed: false`. | Chỉ mở khóa chạy **đúng 1 lần duy nhất** sau khi chốt P0. |
| **Human Pilot Study (`T-17/T-18`)** | **CHƯA CHẠY (`15%`)** | Đã có hạ tầng Telemetry 5-stage (`telemetry.py`), nhưng `actual_time_saved: null`. | Cần triển khai `30 ảnh × 3 annotator = 90 phiên` (thiết kế cross-over) để chứng minh `TimeSaved` thực tế. |
| **Kiểm thử phần mềm tự động** | **PASS 100%** | `150+` unit tests `pytest` PASS, `check_m31_panel.py` PASS, RC lock `15/15` PASS, `4/4` bundle SHA-256 khớp. | Duy trì chạy kiểm thử sau mọi bản vá. |

---

## 5. Tài Liệu Tham Khảo Khoa Học Cốt Lõi

1. **Tkachenko, Thyagarajan & Mueller (ICML DMLR Workshop 2023)** — *ObjectLab: Automated Diagnosis of Mislabeled Images in Object Detection Data* ([arXiv:2309.00832](https://arxiv.org/abs/2309.00832))
2. **Angelopoulos, Bates, Fisch, Lei & Schuster (ICLR 2024 Spotlight)** — *Conformal Risk Control* ([arXiv:2208.02814](https://arxiv.org/abs/2208.02814))
3. **Bolya et al. (ECCV 2020)** — *TIDE: A General Toolbox for Identifying Object Detection Errors*
4. **Jeong et al. (NeurIPS 2019)** — *Consistency-based Semi-supervised Learning for Object Detection (CSD)* & **Xu et al. (ICCV 2021)** — *Soft Teacher*
5. **Northcutt, Jiang & Chuang (JAIR 2021)** — *Confident Learning: Estimating Uncertainty in Dataset Labels*
6. **Eyuboglu et al. (ICLR 2022)** — *Domino: Discovering Systematic Errors with Cross-Modal Embeddings* & **Garg et al. (ICLR 2022)** — *Leveraging Unlabeled Data to Predict Out-of-Distribution Performance (ATC)*
7. **Mozannar & Sontag (ICML 2020)** — *Consistent Estimators for Learning to Defer to an Expert*
