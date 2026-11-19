# BÁO CÁO NGHIÊN CỨU CHUYÊN SÂU & KẾ HOẠCH NÂNG CẤP HỆ THỐNG
## Phân Tích 6 Công Cụ Hiện Đại (Tooling Map 2026) & Chiến Lược Tích Hợp Vào AutoCVAT

> [!IMPORTANT]
> **TÀI LIỆU NGHIÊN CỨU & ĐỀ XUẤT THIẾT KẾ (DỪNG CHỜ PHÊ DUYỆT)**
> Báo cáo này được thực hiện theo chỉ đạo của bạn: **Nghiên cứu kỹ lưỡng 6 công cụ hiện đại từ Slide Day 10 (VinUniversity / AI20K / Module 04), cung cấp bảng so sánh chi tiết và khung đánh giá khả năng nâng cấp. Tuyệt đối không tự ý sửa đổi mã nguồn sản phẩm khi chưa có lệnh xử lý (process) từ bạn.**

---

## 1. Bối Cảnh & Đặt Vấn Đề (Problem Discovery)

Trong chuỗi cung ứng dữ liệu AI hiện đại (**Data-Centric AI Lifecycle 2026**), dữ liệu gán nhãn không còn đơn thuần là các file ảnh và nhãn rời rạc được lưu trữ trong thư mục. Dữ liệu là **tài sản sản xuất (First-Class Production Asset)** đòi hỏi:
1. Phải có hợp đồng kỹ thuật ràng buộc rõ ràng giữa bên làm dữ liệu (Data Ops/Annotators) và bên huấn luyện (ML Engineers).
2. Phải được kiểm định quy tắc và cấu trúc (Schema & Rules Validation) tự động, không phụ thuộc mắt người.
3. Phải được quản lý phiên bản (Versioning) và truy vết dòng dõi (Lineage Tracking) từ raw image $\rightarrow$ annotation tool $\rightarrow$ quality gate $\rightarrow$ training run $\rightarrow$ model registry.

Slide bài giảng **Tooling Map 2026** đã định hình 6 trụ cột công cụ giải quyết bài toán này:

```mermaid
flowchart LR
    subgraph DataSourcing ["1. Thu Thập & Chuẩn Hóa"]
        D1["CVAT / Datumaro<br><i>Export/Import/Convert</i>"]
    end

    subgraph Governance ["2. Quản Trị & Ràng Buộc"]
        D2["ODCS v3.2<br><i>Data Contract SLA/SLO</i>"]
        D3["Pandera / GX<br><i>Schema & Rule Validation</i>"]
    end

    subgraph VersioningTrace ["3. Lưu Trữ & Truy Vết"]
        D4["DVC<br><i>Large Data Versioning</i>"]
        D5["OpenLineage<br><i>Job/Run/Dataset Graph</i>"]
        D6["MLflow<br><i>Dataset Digest & Model Run</i>"]
    end

    DataSourcing --> Governance
    Governance --> VersioningTrace
    VersioningTrace --> ModelTraining["Huấn Luyện & Triển Khai Model"]
```

---

## 2. Nghiên Cứu Chi Tiết 6 Công Cụ Hiện Đại

### 2.1. CVAT / Datumaro
* **Bản chất kỹ thuật**: Datumaro (Dataset Management Framework do Intel/OpenCV phát triển) là hạt nhân chuyên dụng cho dữ liệu thị giác máy tính (Computer Vision Datasets).
* **Chức năng cốt lõi**:
  * Đọc, ghi và chuyển đổi tương hỗ giữa hơn 30 định dạng dữ liệu (CVAT XML, COCO JSON, YOLO TXT, Pascal VOC, TFRecord, KITTI, MOT, v.v.).
  * Hợp nhất (merge), chia tập (train/val/test split), lọc (filter), và phát hiện trùng lặp hình học (deduplicate).
  * Kiểm định tính toàn vẹn hình học cơ bản (bounding box out of canvas bounds, negative dimensions, invalid polygons).
* **Vấn đề giải quyết trong làm dữ liệu**: Chấm dứt tình trạng "phân mảnh định dạng" (format fragmentation), ngăn chặn lỗi cú pháp và lệch chuẩn tọa độ khi chuyển giao giữa các phần mềm gán nhãn khác nhau.
* **Hạn chế đối với AutoCVAT**: Datumaro là Python library & CLI hướng file offline, xử lý batch lớn; không có khả năng tương tác trực tiếp in-browser thời gian thực với React DOM của CVAT.

### 2.2. ODCS v3.2 / Data Contract (Open Data Contract Standard v3.2)
* **Bản chất kỹ thuật**: Chuẩn mở quốc tế (Open Data Contract Standard) định nghĩa hợp đồng dữ liệu dưới dạng tệp khai báo hình thức (thường là YAML). Bản v3.2 bổ sung các tiêu chuẩn về Quality SLAs, Security, Schema Semantics và Model Expectations.
* **Chức năng cốt lõi**:
  * Định nghĩa rõ ràng: Bên sản xuất (Producer: Đội làm nhãn CVAT) cam kết gì với Bên tiêu thụ (Consumer: Đội Train AI).
  * Quy định danh mục nhãn (Taxonomy), phân phối lớp tối thiểu, kích thước vật thể nhỏ nhất (min bbox size), tỷ lệ che khuất (occlusion tolerance), và ngưỡng chất lượng chấp nhận (mAP@50 $\ge 85\%$, Error rate $\le 5\%$).
* **Vấn đề giải quyết trong làm dữ liệu**: **Xóa bỏ xung đột muôn thuở giữa Data Team và AI Team**. Khi model train bị lỗi do nhãn sai hoặc thiếu class hiếm, Data Contract đóng vai trò như "biên bản nghiệm thu kỹ thuật" để phân xử lỗi thuộc về khâu nào.
* **Điểm mạnh đối với AutoCVAT**: Cho phép biến các quy tắc kiểm thử đang hardcode trong AutoCVAT thành một file cấu hình khai báo (Declarative Contract). Khách hàng hay Tech Lead chỉ cần gửi file `datacontract.yaml`, AutoCVAT sẽ tự động nạp và kiểm định theo đúng hợp đồng đó.

### 2.3. Pandera / GX (Great Expectations)
* **Bản chất kỹ thuật**: Framework kiểm định schema và quy tắc thống kê trên cấu trúc dữ liệu bảng (DataFrames/Dicts). Pandera nổi tiếng nhờ tốc độ cực nhanh, cú pháp biểu cảm cao (type hints) và khả năng tích hợp linh hoạt trong Python backend.
* **Chức năng cốt lõi**:
  * Kiểm tra tính hợp lệ của kiểu dữ liệu (dtype), phạm vi giá trị (ví dụ: $0 \le x_{min} < x_{max} \le W$, $0 \le y_{min} < y_{max} \le H$).
  * Kiểm tra quy tắc quan hệ (ví dụ: nếu class là `car` thì aspect ratio $w/h \in [0.5, 4.0]$; nếu là `face` thì không được che khuất quá $80\%$).
  * Kiểm tra thống kê tổng thể trên toàn tập manifest (tỷ lệ null, độ lệch chuẩn, độ phong phú nhãn).
* **Vấn đề giải quyết trong làm dữ liệu**: Bắt được các lỗi ngầm (Silent Data Corruption) — những lỗi không gây crash code Python khi train nhưng làm sụp đổ độ chính xác của model (như bbox bị âm, tọa độ bị đảo ngược, class name bị typo như `preson` thay vì `person`).
* **Điểm mạnh đối với AutoCVAT**: Nhẹ, cực nhanh, không cần cài đặt thêm server ngoài, hoàn hảo để nhúng thẳng vào endpoint `/qa/job/audit` của AutoCVAT.

### 2.4. DVC (Data Version Control)
* **Bản chất kỹ thuật**: Hệ thống quản lý phiên bản dữ liệu lớn tích hợp song song với Git do Iterative.ai phát triển.
* **Chức năng cốt lõi**:
  * Lưu trữ file con trỏ nhẹ `.dvc` (chứa mã băm SHA256/md5) trong Git, trong khi các tệp ảnh, video và bộ nhãn lớn được lưu ở remote storage (S3, GCS, Local Storage, NAS).
  * Định nghĩa Data Pipeline có khả năng tái lập (`dvc.yaml` + `dvc.lock`), tự động cache kết quả các bước xử lý trung gian.
* **Vấn đề giải quyết trong làm dữ liệu**: Giải quyết bài toán **"Dữ liệu này phiên bản nào? Ứng với model nào?"**. Tránh việc nhân bản hàng trăm thư mục `dataset_v1`, `dataset_v2_final`, `dataset_v2_fixed_really_final` làm tràn ổ cứng và mất dấu vết.
* **Điểm mạnh đối với AutoCVAT**: Mỗi khi một Job CVAT hoàn thành và vượt qua Quality Gate (trạng thái `RELEASE`), AutoCVAT có thể tự động snapshot phiên bản dữ liệu này và sinh mã con trỏ DVC.

### 2.5. OpenLineage
* **Bản chất kỹ thuật**: Chuẩn mở (Open Standard thuộc Linux Foundation AI & Data) nhằm thu thập và chuẩn hóa siêu dữ liệu về dòng dõi dữ liệu (Data Lineage Metadata).
* **Chức năng cốt lõi**:
  * Định nghĩa mô hình thực thể: `Job` (tác vụ), `Run` (phiên thực thi), `Dataset` (tập dữ liệu đầu vào và đầu ra).
  * Phát ra các sự kiện JSON theo chuẩn OpenLineage (`START`, `RUNNING`, `COMPLETE`, `FAIL`) ghi nhận rõ nguồn gốc: Tệp ảnh $A$ được nạp vào Job CVAT $X$, được gán nhãn bởi Model $Y$, được tự sửa bởi Self-heal $Z$, và lưu vào Dataset $K$.
* **Vấn đề giải quyết trong làm dữ liệu**: Phục vụ **kiểm toán dữ liệu (Data Auditability)** và giải trình tuân thủ (Compliance/Governance). Khi phát hiện một tai nạn do xe tự lái không nhận diện được người, OpenLineage giúp truy vết ngược lại chính xác: Frame ảnh đó được gán nhãn ngày nào, ai kiểm định, model AI nào can thiệp.
* **Hạn chế đối với AutoCVAT**: Đòi hỏi phải có hệ thống Lineage Backend (như Marquez hoặc Atlan) để vẽ đồ thị DAG, sẽ làm tăng gánh nặng hạ tầng nếu chỉ chạy máy cục bộ.

### 2.6. MLflow
* **Bản chất kỹ thuật**: Nền tảng MLOps mã nguồn mở tiêu chuẩn công nghiệp do Databricks khởi xướng, quản lý toàn bộ vòng đời học máy.
* **Chức năng cốt lõi**:
  * Quản lý thí nghiệm (Tracking): Lưu log tham số, độ đo, artifacts.
  * **Dataset Digest & Provenance (`mlflow.data`)**: Gắn trực tiếp mã băm đại diện (digest/fingerprint) và schema của dataset vào chính Run huấn luyện của mô hình.
  * Model Registry: Quản lý các trạng thái mô hình (`Staging`, `Production`, `Archived`).
* **Vấn đề giải quyết trong làm dữ liệu**: Đảm bảo **Model-Data Coupling** — Không bao giờ bị nhầm lẫn giữa model đã train với tập dữ liệu tương ứng. Ngăn chặn hiện tượng data drift hoặc vô tình train model trên tập dữ liệu chưa qua kiểm định chất lượng (unvalidated data).
* **Điểm mạnh đối với AutoCVAT**: Khi AutoCVAT hoàn tất benchmark mô hình trên Golden Dataset hoặc hoàn thành gán nhãn, AutoCVAT có thể gửi trực tiếp các chỉ số mAP@50, F1, Latency và dataset digest vào MLflow Run.

---

## 3. Khung Đánh Giá Khả Năng Nâng Cấp (Upgrade Feasibility & Impact Framework)

Để đánh giá một tính năng có nên được triển khai vào AutoCVAT hay không, chúng tôi thiết lập **Khung Đánh Giá 6 Chiều (Thang điểm 1 - 5)**:

1. **Tác động giải quyết bài toán dữ liệu (Data Pain-Point Impact)**: Tính năng có giải quyết được lỗi nhãn, tiết kiệm công sức cho annotator, và ngăn ngừa dữ liệu bẩn lọt vào model không? (1: Ít tác động $\rightarrow$ 5: Thay đổi căn bản).
2. **Độ nhẹ & Tính độc lập về hạ tầng (Zero-Infra Footprint)**: Có thể chạy ngay trên máy cá nhân/laptop phòng lab mà không cần dựng cụm server phức tạp hay tài khoản cloud đắt đỏ không? (1: Rất cồng kềnh $\rightarrow$ 5: Hoàn toàn cục bộ, zero-overhead).
3. **Tính mở rộng & Dễ bảo trì (Extensibility & Maintainability)**: Kiến trúc code có tách rời (decoupled), dễ viết thêm luật mới mà không làm hỏng code cũ không? (1: Nợ kỹ thuật cao $\rightarrow$ 5: Kiến trúc chuẩn, module hóa).
4. **Trải nghiệm người dùng (UX & Operator Friction)**: Annotator và QA reviewer có dễ dùng qua giao diện đồ họa không, hay phải gõ terminal phức tạp? (1: Khó dùng $\rightarrow$ 5: Trực quan 1-click trên widget).
5. **Độ ổn định & Khả năng duy trì (Reliability & Self-Healing)**: Có xung đột với cơ chế chạy của CVAT 2.x và hệ thống Self-healing v2.11.2 không? (1: Dễ gãy $\rightarrow$ 5: Tương thích 100%).
6. **Khả năng kế thừa tài sản sẵn có (Asset Reusability)**: Có tận dụng được ngay tab Kiểm thử, server FastAPI, và cấu trúc JSON hiện có không? (1: Phải đập đi xây lại $\rightarrow$ 5: Kế thừa hoàn hảo).

---

## 4. BẢNG SO SÁNH TOÀN DIỆN 6 CÔNG CỤ HIỆN ĐẠI

| Tiêu chí | 1. CVAT / Datumaro | 2. ODCS v3.2 (Data Contract) | 3. Pandera / GX | 4. DVC (Data Version Control) | 5. OpenLineage | 6. MLflow |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Mục đích cốt lõi** | Quản lý, chuyển đổi, hợp nhất định dạng nhãn CV | Bản đặc tả hợp đồng cam kết chất lượng dữ liệu giữa Producer & Consumer | Kiểm định cấu trúc, kiểu dữ liệu và ràng buộc logic trên manifest/metadata | Quản lý phiên bản dữ liệu lớn và tái lập pipeline qua Git | Chuẩn hóa siêu dữ liệu về đồ thị dòng dõi (lineage) của Job/Run/Dataset | Quản lý vòng đời mô hình, log metrics và gắn mã băm dataset |
| **Vị trí trong chuỗi dữ liệu** | Data Sourcing & Format Conversion | Data Governance & Specification | Data Validation & Quality Guardrails | Data Storage & Versioning | Data Observability & Provenance | Model Training & Data Coupling |
| **Điểm chạm trong AutoCVAT hiện tại** | Backend chuyển đổi format (YOLO, COCO, VOC) trong `server.py` | Tab **Kiểm thử (Quality Gate)**: Thay thế luật hardcode bằng file YAML hợp đồng | Hàm kiểm định Tier 1 (hình học, toạ độ, nhãn) trong `server.py` | Nút **"Tạo Snapshot DVC"** sau khi Job vượt qua Quality Gate (Release) | Bộ phát sự kiện (Event Emitter) khi chạy Batch Run hoặc Self-heal | Nút **"Log to MLflow"** sau khi Benchmark Golden Dataset xong |
| **Vấn đề giải quyết trong làm dữ liệu** | Xóa bỏ lỗi không đồng bộ giữa các định dạng (YOLO vs COCO vs CVAT) | Chấm dứt tranh cãi giữa Data Team và AI Team; minh bạch hóa tiêu chuẩn bàn giao | Phát hiện 100% lỗi tọa độ âm, tràn viền, đảo nghịch, sai nhãn ngầm | Ngăn chặn mất dấu phiên bản nhãn, quản lý dữ liệu lớn không làm phình Git | Truy vết nguồn gốc lỗi: frame này do ai/model nào tạo ra lúc nào | Gắn chặt nhãn đã kiểm định với model; ngăn train nhầm dữ liệu bẩn |
| **Độ phức tạp tích hợp vào AutoCVAT** | **Trung bình** (Gọi Datumaro Python API trong backend) | **Thấp - Trung bình** (Parse YAML hợp đồng và nạp vào Quality Gate) | **Thấp** (Viết Pandera Schema trực tiếp trong `server.py`, rất nhẹ) | **Trung bình** (Gọi DVC Python API / subprocess, cần git repo) | **Cao** (Cần dựng Lineage server Marquez để xem đồ thị) | **Trung bình** (Cần MLflow tracking server URI, local hoặc remote) |
| **Chi phí hạ tầng (Infra Overhead)** | Thấp (Chạy local trong RAM) | **Zero (Chỉ là 1 file cấu hình YAML)** | **Zero (Thư viện Python siêu nhẹ)** | Thấp (Lưu cache ổ đĩa cục bộ) | Cao (Cần Docker/Marquez Backend) | Thấp - Trung bình (Có thể chạy sqlite local hoặc server) |
| **Tác động đến Annotator (UX)** | Ẩn sau backend, export mượt mà 1-click | Cực kỳ trực quan: Thấy rõ tiêu chí đạt/không đạt ngay trên widget | Tự động hoàn toàn, báo lỗi chi tiết từng tọa độ vi phạm | 1-click "Tạo Snapshot", không cần gõ lệnh DVC terminal | Tự động bắn event ngầm trong nền | 1-click "Gửi báo cáo lên MLflow" |
| **Độ khả thi & Ưu tiên nâng cấp** | **ƯU TIÊN 2 (P1)** *(Nên làm ở Phase 2)* | **ƯU TIÊN CAO NHẤT (P0)** 🏆 *(Đột phá kiến trúc ngay lập tức)* | **ƯU TIÊN CAO NHẤT (P0)** 🏆 *(Đồng hành cùng ODCS v3.2)* | **ƯU TIÊN 2 (P1)** *(Nên làm ở Phase 2)* | **ƯU TIÊN 3 (P2)** *(Xem xét ở giai đoạn mở rộng doanh nghiệp)* | **ƯU TIÊN 2 (P1)** *(Nên làm cùng Benchmark)* |

---

## 5. Chiến Lược Nâng Cấp Tối Ưu Cho AutoCVAT: Đề Xuất Cụ Thể

### 5.1. Nâng cấp tính năng nào trước để mang lại giá trị cao nhất?
Chúng tôi đề xuất nâng cấp trực tiếp **Tab Kiểm thử (Universal AutoQC & Quality Gate)** của AutoCVAT thành:
> **"Contract-Driven Quality Gate & Schema Engine"** (Động cơ Cửa chặn Chất lượng Dẫn dắt bởi Hợp đồng Dữ liệu ODCS v3.2 kết hợp Pandera).

#### Tại sao đây là lựa chọn số 1?
1. **Giải quyết đúng "nỗi đau" lớn nhất của lab/dự án**: Khi làm bài lab Day 09 & Day 10, học viên và kỹ sư phải đối mặt với yêu cầu: Làm sao chứng minh dữ liệu này đạt chuẩn để huấn luyện mô hình? Hiện tại các tiêu chí (Hold thresh 10%, box bounds, trùng điểm skeleton) đang bị "cứng" trong mã nguồn. Khi đổi yêu cầu dự án, ta lại phải sửa code backend.
2. **Với ODCS v3.2**: Quy tắc chất lượng được đưa ra ngoài file `data_contract_day10.yaml`. Bất kỳ ai cũng có thể đọc hiểu và tùy chỉnh luật mà không cần biết lập trình.
3. **Với Pandera**: Tốc độ kiểm định toàn bộ hàng chục ngàn nhãn diễn ra trong vài mili-giây với thông báo lỗi chi tiết đến từng số dòng và frame.
4. **Không phát sinh chi phí hạ tầng**: Hoàn toàn chạy được trên laptop sinh viên, tương thích tuyệt đối với kiến trúc FastAPI + Chrome Extension hiện tại của AutoCVAT.

---

### 5.2. Kiến Trúc Tích Hợp Chi Tiết (Architecture Design)

```mermaid
flowchart TD
    subgraph Client ["Client (AutoCVAT Extension / Snippet)"]
        UI_Tab["Tab Kiểm Thử (v2.12.0)"]
        Contract_Selector["Bộ Chọn Data Contract (Preset Day 10 / Upload YAML)"]
        Live_Audit_Btn["Nút Quét Toàn Job CVAT"]
        Gate_Display["Hiển thị Quyết định Cửa Chặn (RELEASE / HOLD / REWORK)"]
    end

    subgraph Server ["AutoCVAT AI Server (Python FastAPI)"]
        Contract_Parser["ODCS v3.2 Contract Parser (YAML Engine)"]
        Pandera_Validator["Pandera Schema & Rules Engine"]
        AutoQC_Gate["Universal Quality Gate Evaluator"]
        DVC_Hook["DVC Snapshot Hook (Optional P1)"]
        MLflow_Hook["MLflow Digest Emitter (Optional P1)"]
    end

    subgraph DataTarget ["Hệ Thống Dữ Liệu"]
        CVAT_API["CVAT REST API (Annotations)"]
        Audit_CSV["fixes_audit.csv"]
        DVC_Repo[".dvc pointer files"]
        MLflow_Server["MLflow Tracking Server"]
    end

    Contract_Selector -->|Gửi YAML Contract| Contract_Parser
    UI_Tab --> Live_Audit_Btn
    Live_Audit_Btn -->|Yêu cầu kiểm định| Pandera_Validator
    CVAT_API -->|Kéo raw annotations| Pandera_Validator
    Contract_Parser -->|Biên dịch SLA/SLO| Pandera_Validator
    Pandera_Validator --> AutoQC_Gate
    AutoQC_Gate -->|Trả về Gate Decision & Errors| Gate_Display
    AutoQC_Gate -->|Nếu RELEASE| DVC_Hook
    AutoQC_Gate -->|Nếu RELEASE| MLflow_Hook
    DVC_Hook -.-> DVC_Repo
    MLflow_Hook -.-> MLflow_Server
```

---

### 5.3. Thiết Kế Hợp Đồng Mẫu: `datacontract_day10.yaml` (Chuẩn ODCS v3.2)
Đây là cấu trúc hợp đồng dữ liệu hình thức sẽ được nạp vào AutoCVAT:

```yaml
version: "3.2.0"
info:
  title: "VinAI Driver Monitoring System (DMS) Annotation Contract"
  version: "1.0.0"
  description: "Ràng buộc kỹ thuật giữa Data Ops và AI Training Team - Day 10 Module 04"
  owner: "Nguyen Ba Duy (Team A-005)"

dataset:
  name: "dms_driver_face_pose_dataset"
  format: "cvat_shapes"
  
schema:
  classes:
    - name: "face"
      type: "rectangle"
      required: true
      constraints:
        min_width: 20
        min_height: 20
        max_aspect_ratio: 3.0
    - name: "phone"
      type: "rectangle"
      required: false
    - name: "seatbelt"
      type: "polygon"
      required: false

quality_sla:
  max_error_rate_pct: 5.0          # Lỗi hình học không vượt quá 5%
  max_warning_rate_pct: 10.0       # Tỷ lệ warning (Hold threshold) tối đa 10%
  allow_out_of_bounds: false       # Cấm tuyệt đối box tràn viền
  allow_duplicate_points: false    # Cấm điểm skeleton trùng nhau (tránh lỗi CVAT 400)
  min_mean_iou: 0.70               # IoU tối thiểu đối với Golden Dataset

quality_gate_policy:
  on_violation: "HOLD"             # Tự động chặn release nếu vi phạm SLA
  auto_heal_eligible: true         # Cho phép AutoCVAT tự chữa lành an toàn
```

---

## 6. Lộ Trình Triển Khai Đề Xuất (Phased Roadmap)

Khi được bạn phê duyệt, chúng tôi sẽ triển khai theo 3 giai đoạn chặt chẽ:

* **Giai đoạn 1 (P0 - Trọng tâm)**:
  * Xây dựng bộ đọc và biên dịch `ODCS v3.2 Data Contract Parser` trong `server.py`.
  * Xây dựng `Pandera Annotation Schema Engine` để kiểm tra toàn bộ bounding boxes, polygons, points theo luật của contract.
  * Cập nhật giao diện Tab Kiểm thử trên AutoCVAT cho phép tải lên file `datacontract.yaml` hoặc chọn Preset có sẵn.
* **Giai đoạn 2 (P1 - Hoàn thiện MLOps)**:
  * Tích hợp Datumaro module để cho phép xuất nhãn đa định dạng (YOLO, COCO, VOC) chỉ với 1 click.
  * Tích hợp tính năng DVC Snapshot: Khi cửa chặn đạt `RELEASE`, tự động sinh mã con trỏ DVC để Git hóa phiên bản nhãn.
  * Tích hợp MLflow Data Digest: Tính SHA256 của toàn bộ annotation và gửi sang MLflow Run.
* **Giai đoạn 3 (P2 - Doanh nghiệp)**:
  * Tích hợp bộ phát sự kiện OpenLineage Event Emitter khi chạy AutoCVAT trong môi trường pipeline tự động lớn.

---

## 7. Các Câu Hỏi Cần Bạn Quyết Định (User Decisions)

1. Bạn có đồng ý với việc chọn **ODCS v3.2 Data Contract** kết hợp **Pandera Schema Engine** làm tính năng trung tâm để nâng cấp cho AutoCVAT không?
2. Bạn có muốn tích hợp luôn tính năng phụ trợ **DVC Snapshot** và **MLflow Digest** trong cùng đợt này hay để dành cho giai đoạn tiếp theo?
3. Bạn muốn file `datacontract.yaml` mặc định sẽ áp dụng cho bộ dữ liệu nào (Bộ dữ liệu Khuôn mặt DMS hay Bài tập Lab Day 10 tổng quát)?
