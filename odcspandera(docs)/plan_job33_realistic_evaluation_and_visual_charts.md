# Kế hoạch Triển khai: Đánh giá Thực tế Toàn diện Job 33 & Trực quan hoá Biểu đồ Chất lượng (Visual Quality Gate)

## 1. Chẩn đoán Khoa học & Bản chất Gốc rễ Vấn đề tại Job 33
URL mục tiêu: `http://localhost:8080/tasks/35/jobs/33?frame=20` (Task 35: `Day09_AutoQC_Raw_Evaluation`)

### 1.1. Hiện tượng "Ảo giác" & Nhãn 0 (`Nhãn 0`)
* **Nguyên nhân cốt lõi trong CVAT 2.74 REST API**: Task 35 được liên kết với Project 8 (`project_id: 8`). Trong kiến trúc dữ liệu của CVAT, khi một Task thuộc về Project, trường nhãn của Task/Job trả về đối tượng Hyperlink:
  ```json
  "labels": { "url": "http://localhost:8080/api/labels?job_id=33" }
  ```
  Hàm `fetchCvatJobLabels()` trước đó kiểm tra `Array.isArray(data.labels)` dẫn đến giá trị `false`, khiến hệ thống không nạp được danh sách 4 nhãn thật (`car: 112`, `person: 113`, `truck: 114`, `bus: 115`).
* **Hệ quả dây chuyền**: Các hình học (shapes) rơi vào cơ chế fallback mang tên `label_112`, `label_113`,... Khi đưa vào kiểm định đối chiếu với Hợp đồng Dữ liệu (mặc định đang chọn hợp đồng Day 10 DMS gồm `face`, `phone`, `seatbelt`), hệ thống báo vi phạm hoặc không map được class thực tế, gây cảm giác "ảo giác" cho người kiểm thử.

### 1.2. Vấn đề Độ phân giải Đa kích thước (Heterogeneous Image Resolutions)
* Task 35 chứa 25 ảnh nhưng có độ phân giải **hoàn toàn khác nhau theo từng frame**:
  * Frame 0, 4, 6, 8, 13: $640 \times 427$ px
  * Frame 1, 2, 9, 10, 11, 15, 19: $640 \times 480$ px
  * Frame 3: $403 \times 640$ px (Ảnh dọc / Portrait)
  * Frame 18: $640 \times 436$ px
  * Frame 21: $612 \times 612$ px (Ảnh vuông / Square)
* Tool trước đây dùng kích thước mặc định ($1920 \times 1080$ hoặc kích thước của frame đang xem). Điều này dẫn tới:
  * Không phát hiện lỗi tràn viền thật tại Frame 18 ($x_2 = 678.4 > 640$).
  * Đánh giá sai biên giới hạn toạ độ đối với ảnh dọc ($W=403$).

### 1.3. Lỗi Thực tế Hiện hữu trong Dữ liệu Job 33 (Ground Truth Defects)
Qua phân tích sâu 112 bounding boxes tại Job 33 trên CVAT database, hệ thống đã ghi nhận các lỗi thực tế chính xác sau:
1. **Frame 14**: Bounding box xe hơi bị suy biến chiều rộng: `car box=[471.53, 243.23, 471.53, 285.64]` ($w = 0.0$ px, $h = 42.4$ px).
2. **Frame 1**: Bounding box người bị suy biến chiều cao: `person box=[161.54, 257.25, 256.11, 257.25]` ($w = 94.6$ px, $h = 0.0$ px).
3. **Frame 18**: Bounding box tràn ra ngoài mép ảnh: `person box=[417.15, 24.4, 678.4, 407.17]` ($x_2 = 678.4 > W_{\text{frame}} = 640$).
4. **Mất cân bằng lớp nghiêm trọng**: Phân bố nhãn bị lệch mạnh (`car`: 72, `person`: 26, `truck`: 8, `bus`: 6), cần cảnh báo rủi ro về mặt Entropy và phân phối dữ liệu huấn luyện.

---

## 2. Kiến trúc Giải pháp & Thiết kế Kỹ thuật

```mermaid
flowchart TD
    subgraph CVAT_Browser_Client ["CVAT Client (devtools_snippet.js)"]
        A[Nạp Metadata Task/Job 33] --> B[Đồng bộ Nhãn 8-Layer: car, person, truck, bus]
        A --> C[Đọc Meta Kích thước từng Frame /api/tasks/35/data/meta]
        D[Trích xuất 112 Shapes] --> E[Gửi Payload JSON kèm frame_dimensions]
    end

    subgraph Server_Backend ["AutoCVAT Backend (FastAPI :5000)"]
        E --> F[DataContractEngine: preset job33_traffic]
        F --> G[Pandera Schema Validation per-frame]
        G --> H[Universal AutoQC 3-Tier Evaluation]
        H --> I[Tổng hợp Thống kê & Phân tích Hình học Outliers]
    end

    subgraph UI_Visual_Analytics ["Giao diện Trực quan Hoá (Visual Charts)"]
        I --> J[1. Biểu đồ Phân bố Nhãn - Class Distribution Bar Chart]
        I --> K[2. Biểu đồ Xu hướng Lỗi từng Frame - Error Trend Heatmap]
        I --> L[3. Biểu đồ Phân tán Hình học & Tỉ lệ Khung hình - Geometry Scatter]
        I --> M[Danh sách Lỗi có Jump-to-Frame & Highlighting]
    end
```

### 2.1. Hợp đồng Dữ liệu ODCS v3.2 Dành riêng cho Job 33 (`job33_traffic`)
Thiết lập file `configs/contracts/datacontract_job33_traffic.yaml` định nghĩa đầy đủ quy chuẩn cho tập giao thông Day 09:
* **Classes**:
  * `car`: $W_{\min} = 15$ px, $H_{\min} = 12$ px, $\text{Aspect Ratio} \in [0.4, 4.0]$.
  * `person`: $W_{\min} = 8$ px, $H_{\min} = 15$ px, $\text{Aspect Ratio} \in [0.15, 2.5]$.
  * `truck`: $W_{\min} = 20$ px, $H_{\min} = 20$ px, $\text{Aspect Ratio} \in [0.4, 3.5]$.
  * `bus`: $W_{\min} = 25$ px, $H_{\min} = 20$ px, $\text{Aspect Ratio} \in [0.5, 4.0]$.
* **Quality SLA**:
  * $Error_{\max} \le 3.0\%$ (Lỗi hình học suy biến $w=0, h=0$, tràn viền).
  * $Warning_{\max} \le 10.0\%$ (Cảnh báo box quá nhỏ, aspect ratio bất thường).
  * Cấm trùng lặp bounding box ($IoU \ge 0.95$).
  * Cơ chế xử lý vi phạm: **REWORK** (Chặn Release để sửa chữa hoặc tự chữa lành Self-Healing).

### 2.2. Xử lý Độ phân giải Đa chiều Từng Frame (Per-Frame Dimensions)
* Client tự động gọi `/api/tasks/{taskId}/data/meta` khi khởi động để lấy mảng `frames: [{width, height}, ...]`.
* Truyền `frame_dimensions: { "0": { "width": 640, "height": 427 }, "3": { "width": 403, "height": 640 }, ... }` lên API `/qa/job/audit`.
* `DataContractEngine` và hàm `audit_annotations()` sử dụng chính xác kích thước của từng frame tương ứng để kiểm tra tràn viền $x_2 > W_f$ hoặc $y_2 > H_f$.

### 2.3. Hệ thống Biểu đồ Trực quan Hoá (Visual Charts Engine)
Thay thế dạng hiển thị text khô cứng bằng các biểu đồ SVG/Canvas mini sắc nét theo đúng ngôn ngữ thiết kế **Neo-Brutalist** của AutoCVAT:
1. **Biểu đồ Cột Phân bố Nhãn (Class Distribution Bar Chart)**:
   * Thể hiện số lượng box của từng nhãn (`car`, `person`, `truck`, `bus`).
   * Hiển thị tỷ lệ % và cảnh báo mất cân bằng dữ liệu (Imbalance Warning).
2. **Biểu đồ Đường / Cột Xu hướng Lỗi theo Frame (Frame Risk & Error Trend)**:
   * Trục hoành: Frame 0 đến Frame 24.
   * Trục tung: Số lượng lỗi (Errors) và cảnh báo (Warnings).
   * Giúp reviewer nhìn thấy ngay lập tức frame nào có lỗi đỉnh điểm (Frame 1, Frame 14, Frame 18).
3. **Biểu đồ Tỉ lệ Khung hình & Hình học Dị biệt (Aspect Ratio & Box Area Distribution)**:
   * Thể hiện các box có tỷ lệ dị biệt (quá dẹt hoặc suy biến chiều rộng/cao = 0).

### 2.4. Bao phủ Toàn diện 100% Edge Cases trong CVAT
| Edge Case | Mô tả Biểu hiện | Cơ chế Phát hiện & Chặn |
| :--- | :--- | :--- |
| **Degenerate Zero-Area Box** | $w = 0$ hoặc $h = 0$ ($x_1 = x_2$ hoặc $y_1 = y_2$) | Pandera `Check.ge(2.0)` + Tier 1 Zero-Area Detection (ERROR) |
| **Inverted Coordinates** | $x_1 > x_2$ hoặc $y_1 > y_2$ do kéo ngược box | Tự động chuẩn hoá $\min/\max$ và gắn cờ cảnh báo |
| **Dynamic Resolution OOB** | Box vượt quá kích thước thật của ảnh dọc/ảnh vuông | Đối chiếu chính xác theo `frame_dimensions[frame]` |
| **Exact Geometry Duplicates** | 2 box cùng class có toạ độ giống nhau hoặc $IoU > 0.95$ | Bộ lọc IoU ma trận phát hiện trùng lặp |
| **Project-Level Label Disconnect** | Task liên kết Project trả về `{ url: ... }` | Nạp nhãn 8-Layer bổ sung URL resolver & fallback |

---

## 3. Lộ trình Thực thi Từng Bước (Implementation Steps)

1. **Bước 1**: Tạo file Hợp đồng dữ liệu `configs/contracts/datacontract_job33_traffic.yaml` và đăng ký preset `job33_traffic` vào `nodes/DataContractEngine.py`.
2. **Bước 2**: Nâng cấp `fetchCvatJobLabels()` và cơ chế lấy nhãn trong `web_client/devtools_snippet.js` để đọc trực tiếp `/api/labels?job_id=33`, phân giải Hyperlinked URL và nạp đầy đủ danh sách kích thước `frame_dimensions` từ `/api/tasks/35/data/meta`.
3. **Bước 3**: Cập nhật backend `server.py` (`audit_full_job_annotations`) để tiếp nhận `frame_dimensions` theo từng frame và xử lý lỗi suy biến $w=0, h=0$.
4. **Bước 4**: Xây dựng module vẽ biểu đồ trực quan (Visual Charts: Class Bar, Frame Trend, Aspect Ratio) tích hợp mượt mà vào giao diện modal kết quả AutoQC.
5. **Bước 5**: Kiểm thử thực tế trên Job 33 localhost:8080, đo đạc thông số thực nghiệm, đối chiếu kết quả phát hiện lỗi chính xác.
6. **Bước 6**: Đồng bộ code, chạy test suite, bump version lên `v2.13.0`, commit và push lên GitHub.

---
Bạn có đồng ý để tôi tiến hành triển khai toàn bộ các bước theo kế hoạch trên không?
