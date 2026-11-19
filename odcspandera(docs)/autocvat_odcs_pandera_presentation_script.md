# KỊCH BẢN THUYẾT TRÌNH BẢO VỆ ĐỀ TÀI & HỆ THỐNG AUTOCVAT v2.12.0
## "Quản Trị Chất Lượng Dữ Liệu Thị Giác Máy Tính Tự Động Hóa Dẫn Dắt Bởi Hợp Đồng ODCS v3.2 & Động Cơ Pandera"

* **Tác giả & Người trình bày:** Nguyễn Bá Duy (Lead - Team A-005 Crack The Egg)
* **Đơn vị đào tạo & Nghiên cứu:** VinAI Research & Education / VinUniversity (AI20K - Module 04)
* **Thời lượng đề xuất:** 15 – 20 phút (Bao gồm 14 slides và 5 phút Q&A)
* **Slide trình chiếu:** [autocvat_odcs_pandera_presentation.html](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/odcspandera(docs)/autocvat_odcs_pandera_presentation.html)

---

## MỤC LỤC & MA TRẬN THỜI GIAN THUYẾT TRÌNH (TIMELINE)

| Slide | Nội Dung Slide | Thời Gian Chuẩn (18 Phút) | Thời Gian Nhanh (10 Phút) |
| :---: | :--- | :---: | :---: |
| **01** | Bìa & Định Danh Hệ Thống AutoCVAT v2.12.0 | `00:00 - 01:15` (1m15s) | `00:00 - 00:45` (45s) |
| **02** | Cuộc Khủng Hoảng Trong Chuỗi Cung Ứng Data-Centric AI 2026 | `01:15 - 02:45` (1m30s) | `00:45 - 01:30` (45s) |
| **03** | Toàn Cảnh Tooling Map 2026: 6 Trụ Cột Công Cụ Hiện Đại | `02:45 - 04:15` (1m30s) | `01:30 - 02:30` (1m00s) |
| **04** | Ma Trận So Sánh Toàn Diện 6 Công Cụ Hiện Đại | `04:15 - 05:45` (1m30s) | `02:30 - 03:30` (1m00s) |
| **05** | Đột Phá Kiến Trúc AutoCVAT v2.12.0: Động Cơ Khép Kín 3-Tier | `05:45 - 07:15` (1m30s) | `03:30 - 04:30` (1m00s) |
| **06** | Thiết Kế Chuẩn Hóa Hợp Đồng Dữ Liệu ODCS v3.2 | `07:15 - 08:45` (1m30s) | `04:30 - 05:30` (1m00s) |
| **07** | Chẩn Đoán Sâu & Chế Ngự Toàn Diện Edge Cases Tại Job 33 | `08:45 - 10:15` (1m30s) | `05:30 - 06:30` (1m00s) |
| **08** | Benchmark Ca 1: Tốc Độ Gán Nhãn & Thông Lượng AI | `10:15 - 11:30` (1m15s) | `06:30 - 07:15` (45s) |
| **09** | Benchmark Ca 2: Thẩm Định Lỗi Ngầm Bằng Pandera | `11:30 - 12:45` (1m15s) | `07:15 - 08:00` (45s) |
| **10** | Benchmark Ca 3: Năng Lực Tự Chữa Lành An Toàn (Self-Healing) | `12:45 - 14:00` (1m15s) | `08:00 - 08:45` (45s) |
| **11** | Benchmark Ca 4: Đánh Giá Đa Diện Qua Biểu Đồ Radar Học Thuật | `14:00 - 15:15` (1m15s) | `08:45 - 09:15` (30s) |
| **12** | Visual Quality Dashboard: Trực Quan Hóa In-Browser | `15:15 - 16:15` (1m00s) | `09:15 - 09:45` (30s) |
| **13** | Lộ Trình Hoàn Thiện MLOps: Tầm Nhìn 2026 - 2027 | `16:15 - 17:15` (1m00s) | `09:45 - 10:15` (30s) |
| **14** | Tuyên Ngôn "Data As Code", Kết Luận & Phiên Hỏi Đáp (Q&A) | `17:15 - 18:00` (45s) | `10:15 - 10:30` (15s) |

---

# CHI TIẾT KỊCH BẢN TỪNG SLIDE (SPEAKER NOTES VERBATIM)

---

### SLIDE 01: Bìa & Định Danh Hệ Thống AutoCVAT v2.12.0
* **Mục tiêu slide:** Gây ấn tượng mạnh mẽ ngay từ giây đầu tiên về sự chuyển dịch vị thế của hệ thống: Không còn là tool phụ trợ vẽ box, mà là một Nền tảng Quản trị Chất lượng Dữ liệu Chuẩn Doanh nghiệp.
* **Thời gian:** `00:00 - 01:15` (1 phút 15 giây)

#### Lời Thoại Diễn Thuyết (Verbatim Script):
> "Kính thưa quý Thầy Cô trong Hội đồng phản biện, các chuyên gia VinAI và toàn thể các bạn đồng nghiệp!
>
> Tôi là **Nguyễn Bá Duy**, đại diện Team A-005 Crack The Egg. Hôm nay, tôi vô cùng tự hào được trình bày trước Hội đồng một công trình nâng cấp mang tính bước ngoặt của chúng tôi trong chuỗi cung ứng dữ liệu học máy: **Hệ Thống AutoCVAT Phiên Bản v2.12.0 — Tích Hợp Chuẩn Open Data Contract Standard (ODCS v3.2) Và Động Cơ Kiểm Định Pandera Schema**.
>
> Trong thế giới AI hiện đại năm 2026, câu nói kinh điển *'Garbage in, Garbage out'* không còn là một lời cảnh báo mang tính lý thuyết nữa — nó đã trở thành một bài toán kinh tế và kỹ thuật sống còn. Với AutoCVAT v2.12.0, chúng tôi không đơn thuần phát triển một công cụ vẽ bounding box nhanh hơn, mà chúng tôi kiến tạo nên một **Nền tảng Quản trị Dữ liệu Dẫn dắt bởi Hợp đồng Kỹ thuật (Contract-Driven Data Quality & Governance Platform)**, mang triết lý **'Data as Code'** vào trực tiếp môi trường gắn nhãn CVAT.
>
> Ngay sau đây, tôi xin phép được đưa quý vị đi qua 4 chương nội dung cốt lõi: từ bài toán khủng hoảng dữ liệu, nghiên cứu 6 công cụ hiện đại, giải mã các edge cases thực tế, cho đến các con số đo kiểm benchmark 100% khách quan trên localhost!"

* **Chỉ dẫn hành động (Action Cues):**
  - Mở slide ở chế độ toàn màn hình (nhấn phím `F`).
  - Giữ giọng nói đĩnh đạc, tự tin, nhấn mạnh cụm từ **"v2.12.0"** và **"ODCS v3.2 & Pandera"**.
  - Nhấn phím `➔` hoặc `Space` để chuyển sang Slide 02.

---

### SLIDE 02: Cuộc Khủng Hoảng Trong Chuỗi Cung Ứng Data-Centric AI 2026
* **Mục tiêu slide:** Đánh trúng 3 nỗi đau (Pain Points) nhức nhối nhất của các dự án AI thực tế: Xung đột nhóm, Lỗi ngầm hình học, và Lãng phí tài nguyên GPU.
* **Thời gian:** `01:15 - 02:45` (1 phút 30 giây)

#### Lời Thoại Diễn Thuyết (Verbatim Script):
> "Thưa quý vị, để hiểu tại sao AutoCVAT v2.12.0 ra đời, chúng ta hãy nhìn vào thực tế nghiệt ngã của quy trình Data-Centric AI hiện nay. Đội ngũ kỹ sư dữ liệu đang phải đối mặt với **3 cuộc khủng hoảng lớn**:
>
> **Thứ nhất là Xung Đột Đội Ngũ (Team Disconnect):** Giữa bên làm dữ liệu (Data Ops / Annotators) và bên huấn luyện (AI Engineers) luôn tồn tại một bức tường vô hình. Khi một mô hình nhận diện khuôn mặt tài xế (DMS) huấn luyện thất bại, mAP sụt giảm, hai bên lập tức tranh cãi: AI Team đổ lỗi nhãn gán cẩu thả, còn Data Team phản bác rằng họ đã làm đúng theo mô tả bằng miệng! Nguyên nhân gốc rễ là **thiếu một bản Hợp Đồng Kỹ Thuật Hình Thức (Formal Contract)** có giá trị pháp lý giữa hai bên.
>
> **Thứ hai là Hiện Tượng Lỗi Ngầm (Silent Data Corruption):** Mắt người reviewer có thể nhìn thấy một chiếc ô tô bị vẽ lệch to, nhưng mắt người **hoàn toàn bất lực** trước những lỗi hình học ở mức điểm ảnh: một bounding box có toạ độ vượt canvas 2 pixel ($x_2 > W$), hai điểm skeleton trùng khít toạ độ $0.0\text{px}$ dẫn đến lỗi **CVAT 400 Bad Request** khi submit, hay một bounding box bị suy biến chiều rộng $w=0\text{px}$. Những lỗi này không làm hỏng file ảnh, nhưng khi đưa vào huấn luyện, chúng làm sụp đổ hàm loss IoU và gây tràn bộ nhớ tensor.
>
> **Và hậu quả cuối cùng là Lãng Phí GPU (Defect Escape):** Một tập dữ liệu bẩn lọt qua khâu kiểm duyệt sẽ tiêu tốn hàng chục giờ chạy trên các cụm GPU đắt đỏ như A100 hay H100. Chi phí hàng triệu đồng bị đốt cháy vô ích, và nguy hiểm hơn, nó đe dọa trực tiếp đến tiêu chuẩn an toàn ASIL-B của các hệ thống xe tự lái.
>
> Đó chính là lý do chúng ta bắt buộc phải có một giải pháp tự động hóa triệt để!"

* **Chỉ dẫn hành động (Action Cues):**
  - Chỉ tay lần lượt vào 3 thẻ đỏ/vàng trên slide.
  - Nhấn giọng mạnh ở cụm từ **"Lỗi ngầm Silent Data Corruption"** và **"Defect Escape"**.
  - Nhấn phím `➔` sang Slide 03.

---

### SLIDE 03: Toàn Cảnh Tooling Map 2026: 6 Trụ Cột Công Cụ Hiện Đại
* **Mục tiêu slide:** Thể hiện tầm nhìn bao quát và chiều sâu nghiên cứu học thuật về 6 công cụ hiện đại từ bài giảng VinUniversity / Module 04.
* **Thời gian:** `02:45 - 04:15` (1 phút 30 giây)

#### Lời Thoại Diễn Thuyết (Verbatim Script):
> "Để giải quyết bài toán trên, chúng tôi đã tiến hành nghiên cứu kỹ lưỡng bản đồ công nghệ **Tooling Map 2026** và phân rã thành **3 Nhóm Trụ Cột Kỹ Thuật**:
>
> **Nhóm 1 — Thu Thập & Chuẩn Hóa Dữ Liệu (Data Sourcing):** Đại diện là **CVAT và Datumaro**. Datumaro đóng vai trò hạt nhân chuyển đổi, merge, split và chuẩn hóa hơn 30 định dạng từ COCO, YOLO sang Pascal VOC. Điểm chạm của chúng tôi là nhúng trực tiếp giao diện AutoCVAT vào React DOM của CVAT để can thiệp thời gian thực.
>
> **Nhóm 2 — Quản Trị & Ràng Buộc Kỹ Thuật (Data Governance):** Đây là trái tim của hệ thống, bao gồm **ODCS v3.2 (Open Data Contract Standard)** và **Pandera Schema Validation**. ODCS định nghĩa bản cam kết kỹ thuật hình thức (Taxonomy, Min Size, Error SLA), còn Pandera là động cơ kiểm tra kiểu dữ liệu, miền giá trị và logic hình học trên DataFrame với tốc độ mili-giây.
>
> **Nhóm 3 — Lưu Trữ, Phiên Bản & Truy Vết (Versioning & Lineage):** Gồm **DVC** để quản lý phiên bản dữ liệu lớn qua Git pointer; **OpenLineage** phát ra siêu dữ liệu đồ thị DAG nhằm kiểm toán truy vết; và **MLflow** gắn mã băm dataset digest trực tiếp vào phiên chạy của mô hình.
>
> Quy trình 4 bước khép kín hiển thị bên dưới slide chính là chuỗi giá trị hoàn hảo mà chúng tôi hướng tới!"

* **Chỉ dẫn hành động (Action Cues):**
  - Đi theo sơ đồ mũi tên ở đáy slide: *Gán nhãn ➔ Thẩm định Quality Gate ➔ DVC Snapshot ➔ MLflow Registry*.
  - Nhấn phím `➔` sang Slide 04.

---

### SLIDE 04: Ma Trận Đối Chiếu Chi Tiết 6 Công Cụ Hiện Đại
* **Mục tiêu slide:** Trình bày bảng so sánh định lượng 6 chiều khoa học, bảo vệ luận điểm tại sao chọn ODCS v3.2 và Pandera làm ưu tiên cao nhất (P0).
* **Thời gian:** `04:15 - 05:45` (1 phút 30 giây)

#### Lời Thoại Diễn Thuyết (Verbatim Script):
> "Bảng ma trận trên slide thể hiện phép đối chiếu 6 chiều giữa 6 công cụ: từ vị trí trong pipeline, vấn đề giải quyết, chi phí hạ tầng, độ phức tạp cho đến độ ưu tiên nâng cấp.
>
> Một câu hỏi lớn được đặt ra: **Tại sao AutoCVAT lại chọn ODCS v3.2 và Pandera làm Ưu Tiên Cao Nhất (P0) để nâng cấp ngay lập tức?**
>
> Câu trả lời nằm ở hai yếu tố sống còn:
> 1. **Zero-Infrastructure Footprint (Chi phí hạ tầng bằng 0):** Cả ODCS v3.2 và Pandera đều không đòi hỏi phải dựng cụm server Docker nặng nề hay trả phí cloud đắt đỏ như OpenLineage hay các nền tảng thương mại. ODCS chỉ là một tệp khai báo YAML, còn Pandera là thư viện Python siêu nhẹ chạy trực tiếp trong RAM. Điều này cho phép hệ thống hoạt động mượt mà ngay trên laptop cá nhân của học viên và sinh viên lab.
> 2. **Giải quyết trực tiếp 'nỗi đau' tại Tab Kiểm Thử:** Thay vì hardcode các luật kiểm tra cố định trong code Python, ODCS v3.2 cho phép người dùng tùy biến toàn bộ luật kiểm thử từ bên ngoài.
>
> Trong khi đó, Datumaro, DVC và MLflow được chúng tôi xếp vào **P1 (Ưu tiên 2)** cho giai đoạn mở rộng tiếp theo, còn OpenLineage là **P2 (Ưu tiên 3)** dành cho quy mô doanh nghiệp lớn."

* **Chỉ dẫn hành động (Action Cues):**
  - Chỉ vào hàng số 2 và 3 được highlight màu vàng nổi bật.
  - Nhấn mạnh cụm từ **"Zero-Infra Footprint"** và **"P0 Đột Phá"**.
  - Nhấn phím `➔` sang Slide 05.

---

### SLIDE 05: Đột Phá Kiến Trúc AutoCVAT v2.12.0: Động Cơ Khép Kín 3-Tier
* **Mục tiêu slide:** Giải thích tường minh cấu trúc kỹ thuật nội bộ của AutoCVAT v2.12.0, chứng minh tính module hóa và tách rời (Decoupled Architecture).
* **Thời gian:** `05:45 - 07:15` (1 phút 30 giây)

#### Lời Thoại Diễn Thuyết (Verbatim Script):
> "Xin kính mời quý Thầy Cô cùng quan sát sơ đồ kiến trúc 3-Tier đột phá của AutoCVAT v2.12.0:
>
> **Tier 1 — Động Cơ Nạp Hợp Đồng (ODCS v3.2 Parser):** Nằm tại module mới `nodes/DataContractEngine.py`. Động cơ này tiếp nhận tệp hợp đồng YAML, phân tích cú pháp và bóc tách các điều khoản: danh mục nhãn bắt buộc, giới hạn kích thước hộp, tỷ lệ khung hình cho phép, và các ngưỡng SLA dung sai lỗi.
>
> **Tier 2 — Động Cơ Thẩm Định Pandera (Schema & Rule Engine):** Khi có yêu cầu kiểm định toàn bộ Job CVAT, dữ liệu hình học của hàng trăm frame được vector hóa thành một Pandas DataFrame trong bộ nhớ. Pandera áp dụng một loạt các `DataFrameSchema` và `Column Checks` song song: kiểm tra toạ độ nằm trong khoảng $[0, W]$ và $[0, H]$, kiểm tra tính hợp lý $x_2 > x_1$, $y_2 > y_1$, và quét sạch các điểm trùng lặp.
>
> **Tier 3 — Bộ Đánh Giá Cửa Chặn Chất Lượng (Universal AutoQC Gate):** Dựa trên kết quả từ Pandera, hệ thống đối chiếu với SLA của hợp đồng và phát ra phán quyết kỹ thuật rõ ràng:
> - **RELEASE (Mã 0):** Chất lượng hoàn hảo, nhãn đạt chuẩn, bật đèn xanh cho xuất dữ liệu.
> - **HOLD (Mã 10):** Tỷ lệ warning vượt ngưỡng, yêu cầu reviewer rà soát hoặc bấm nút Tự Chữa Lành.
> - **REWORK (Mã 20):** Lỗi hình học nghiêm trọng vượt ngưỡng cam kết, hệ thống lập tức khóa pipeline, bắt buộc làm lại!
>
> Toàn bộ kiến trúc này đã vượt qua bộ test tự động **32/32 tests PASS (100%)**!"

* **Chỉ dẫn hành động (Action Cues):**
  - Trỏ vào từng Tier từ trái qua phải.
  - Nhấn mạnh 3 trạng thái phán quyết: `RELEASE`, `HOLD`, `REWORK`.
  - Nhấn phím `➔` sang Slide 06.

---

### SLIDE 06: Thiết Kế Chuẩn Hóa Hợp Đồng Dữ Liệu ODCS v3.2
* **Mục tiêu slide:** Đi sâu vào cấu trúc tệp YAML chuẩn ODCS v3.2 và giới thiệu 3 bản hợp đồng Preset chuẩn bị sẵn cho VinAI.
* **Thời gian:** `07:15 - 08:45` (1 phút 30 giây)

#### Lời Thoại Diễn Thuyết (Verbatim Script):
> "Trên màn hình là cấu trúc thực tế của tệp `datacontract_day10.yaml` tuân thủ 100% đặc tả quốc tế Open Data Contract Standard v3.2.
>
> Quý vị có thể thấy, hợp đồng được chia làm 4 khối rõ ràng:
> 1. **Info Block:** Khai báo phiên bản, tên dự án và chủ sở hữu (`Nguyen Ba Duy - Team A-005`).
> 2. **Schema Constraints:** Ràng buộc chặt chẽ từng lớp đối tượng. Ví dụ, nhãn `face` bắt buộc phải có chiều rộng tối thiểu $20\text{px}$, chiều cao tối thiểu $20\text{px}$ và tỷ lệ aspect ratio không được vượt quá $2.8$.
> 3. **Quality SLA:** Cam kết tỷ lệ lỗi hình học tối đa không quá $3.0\%$, tỷ lệ cảnh báo dưới $10.0\%$, Mean IoU tối thiểu đạt $80\%$, nghiêm cấm tràn viền và cấm trùng điểm skeleton.
> 4. **Gate Policy:** Tự động trả về phán quyết `REWORK` nếu vi phạm và cho phép kích hoạt chế độ tự chữa lành `auto_heal_eligible: true`.
>
> Để phục vụ đa dạng nhu cầu thực tế, chúng tôi đã tích hợp sẵn **3 Bộ Hợp Đồng Mẫu (Presets)**:
> - `day10_standard`: Cho các bài kiểm tra lab tiêu chuẩn.
> - `dms_face_pose`: Thiết kế riêng cho hệ thống an toàn giám sát người lái của VinAI theo chuẩn ASIL-B.
> - `strict_production`: Dành cho các đợt phát hành mô hình thương mại khắt khe với tỷ lệ lỗi dưới $1\%$."

* **Chỉ dẫn hành động (Action Cues):**
  - Lướt nhanh qua các dòng code màu sắc bên trái.
  - Giới thiệu 3 preset ở cột bên phải.
  - Nhấn phím `➔` sang Slide 07.

---

### SLIDE 07: Chẩn Đoán Sâu & Chế Ngự Toàn Diện Edge Cases Tại Job 33
* **Mục tiêu slide:** Chứng minh năng lực chẩn đoán và khắc phục các lỗi thực tế (ground truth edge cases) trên Job 33 (CVAT Task 35), xóa bỏ hoàn toàn hiện tượng "ảo giác".
* **Thời gian:** `08:45 - 10:15` (1 phút 30 giây)

#### Lời Thoại Diễn Thuyết (Verbatim Script):
> "Thưa Hội đồng, một hệ thống dù lý thuyết hay đến đâu nhưng nếu gặp môi trường thực tế bị lỗi thì cũng vô nghĩa. Khi kiểm thử trên **Job 33 thực tế của CVAT**, chúng tôi đã phát hiện và xử lý triệt để **2 Edge Cases cực kỳ hiểm hóc**:
>
> **Edge Case 1 — Hiện Tượng Nhãn 0 Do Lỗi Hyperlink API:** Task 35 được gắn vào Project 8 của CVAT. Khi đó, REST API của CVAT không trả về danh sách nhãn dạng mảng mà trả về một đường link: `labels: {"url": "..."}`. Các phiên bản tool trước đây bị crash logic, rơi vào fallback sinh ra nhãn rác `label_112, label_113`, gây ra hiện tượng 'ảo giác' cho người dùng. Chúng tôi đã nâng cấp cơ chế lấy nhãn 8-Layer, tự động phân giải URL và map chuẩn xác 100% 4 nhãn thật của bài toán: `car, person, truck, bus`.
>
> **Edge Case 2 — Đa Độ Phân Giải Từng Frame Ảnh:** Job 33 chứa 25 ảnh nhưng kích thước biến thiên liên tục: từ ảnh ngang $640\times 480$, ảnh dọc $403\times 640$, đến ảnh vuông $612\times 612$. Nếu dùng kích thước cố định, hệ thống sẽ báo lỗi sai. AutoCVAT v2.12.0 tự động kéo metadata `frame_dimensions` từng frame để thẩm định toạ độ riêng biệt.
>
> Nhờ đó, hệ thống đã bắt trọn các lỗi suy biến $w=0, h=0$ thực tế đang tồn tại trong Job 33: như tại Frame 14, box xe hơi có chiều rộng đúng bằng $0.0\text{px}$, và tại Frame 1, box người có chiều cao bằng $0.0\text{px}$!"

* **Chỉ dẫn hành động (Action Cues):**
  - Nhấn mạnh vào 2 con số toạ độ suy biến tại Frame 14 và Frame 1 ở khung xanh dưới đáy slide.
  - Nhấn phím `➔` sang Slide 08.

---

### SLIDE 08: Benchmark Ca 1: Tốc Độ Gán Nhãn & Thông Lượng AI
* **Mục tiêu slide:** Trình bày kết quả đo kiểm định lượng đầu tiên: Hệ số tăng tốc 34.7x và thông lượng tăng 35.8x trên tập dữ liệu thật.
* **Thời gian:** `10:15 - 11:30` (1 phút 15 giây)

#### Lời Thoại Diễn Thuyết (Verbatim Script):
> "Bây giờ, tôi xin bước vào phần thuyết phục nhất của buổi báo cáo: **Kết Quả Đo Kiểm Thực Nghiệm 100% Dữ Liệu Thật Trên Localhost**.
>
> Tại **Ca Thử Nghiệm Số 1**, chúng tôi đo đạc tốc độ gán nhãn và thông lượng suy luận AI trên bộ dữ liệu `Day09_Raw_Test_YOLO11.zip` gồm 19 ảnh và 112 bounding boxes Ground Truth:
> - **Với phương pháp thủ công:** Theo tiêu chuẩn công nghiệp Data Ops, annotator mất trung bình $15.0\text{ giây}$ cho một ảnh có khuôn mặt. Để hoàn thành 19 ảnh, người làm nhãn mất $285\text{ giây}$ (gần 5 phút), thông lượng chỉ đạt $0.067\text{ FPS}$ (4 ảnh/phút).
> - **Với AutoCVAT v2.12.0:** Hệ thống xử lý toàn bộ 19 ảnh chỉ trong **8.21 giây**, đạt tốc độ trung bình **423 mili-giây / ảnh**, tương đương thông lượng **2.40 FPS** (144 ảnh/phút).
>
> Như biểu đồ Hình 1 bên trái thể hiện, AutoCVAT mang lại **hệ số tăng tốc 34.7 lần** và thông lượng **tăng gấp 35.8 lần**! Chỉ số Mean IoU đạt **89.2%**, ôm sát giải phẫu khuôn mặt.
>
> Với một tập dữ liệu 10,000 ảnh, gán nhãn tay mất gần **42 giờ làm việc liên tục**, trong khi AutoCVAT hoàn thành chỉ trong **1.17 giờ**, giúp doanh nghiệp tiết kiệm **hơn 97% chi phí nhân sự**!"

* **Chỉ dẫn hành động (Action Cues):**
  - Chỉ tay vào 3 con số lớn trên stat banner: `34.7x`, `423 ms`, `2.40 FPS`.
  - Nhấn phím `➔` sang Slide 09.

---

### SLIDE 09: Benchmark Ca 2: Thẩm Định Lỗi Ngầm Bằng Pandera
* **Mục tiêu slide:** Chứng minh khả năng bắt lỗi ngầm vượt trội của động cơ Pandera: Bắt sạch 100% lỗi chỉ trong 359ms, đánh bại hoàn toàn mắt người.
* **Thời gian:** `11:30 - 12:45` (1 phút 15 giây)

#### Lời Thoại Diễn Thuyết (Verbatim Script):
> "Chuyển sang **Ca Thử Nghiệm Số 2: Khả Năng Thẩm Định Lỗi Ngầm & Vi Phạm Schema**.
>
> Chúng tôi tạo ra một tập thử thách gồm 100 đối tượng chứa đúng 75 vi phạm hình học phức tạp: 25 box tràn mép canvas, 25 skeleton có toạ độ trùng lặp $0.0\text{px}$, và 25 micro-box rác kích thước dưới $15\text{px}$.
>
> Kết quả thực nghiệm cho thấy sự chênh lệch một trời một vực:
> - **Reviewer dùng mắt thường kiểm tra:** Mất ước tính $500\text{ giây}$. Mắt người có thể thấy box quá nhỏ, nhưng thường xuyên bỏ qua các box tràn mép vài pixel, và **hoàn toàn mù trước lỗi trùng toạ độ số thực (0.0px duplicates)**. Tỷ lệ phát hiện của người chỉ đạt **41.3%**, tức là bỏ lọt tới 44 lỗi ngầm vào tập dữ liệu!
> - **Động cơ Pandera của AutoCVAT:** Quét sạch toàn bộ 100 đối tượng và phát hiện chính xác **75/75 vi phạm, đạt tỷ lệ bắt lỗi tuyệt đối 100.0%** chỉ trong **359.36 mili-giây**!
>
> Tốc độ kiểm định của Pandera nhanh hơn mắt người **1,391 lần**, loại bỏ hoàn toàn yếu tố mệt mỏi và cảm tính của con người."

* **Chỉ dẫn hành động (Action Cues):**
  - Nhấn mạnh sự đối lập giữa hai cột trên Hình 2: `100% vs 41.3%` và `359 ms vs 500,000 ms`.
  - Nhấn phím `➔` sang Slide 10.

---

### SLIDE 10: Benchmark Ca 3: Năng Lực Tự Chữa Lành An Toàn (Self-Healing)
* **Mục tiêu slide:** Làm nổi bật tính năng "Safe Self-Healing" — tự động sửa lỗi toạ độ và xuất nhật ký kiểm toán trong thời gian dưới 1 mili-giây.
* **Thời gian:** `12:45 - 14:00` (1 phút 15 giây)

#### Lời Thoại Diễn Thuyết (Verbatim Script):
> "Sau khi phát hiện lỗi, điều gì sẽ xảy ra? Nếu phải sửa tay từng toạ độ, annotator sẽ mất bao lâu? Đó là nội dung của **Ca Thử Nghiệm Số 3: Năng Lực Tự Chữa Lành An Toàn (Safe Self-Healing)**.
>
> Đối mặt với 50 lỗi hình học nghiêm trọng (tràn viền và trùng điểm skeleton):
> - Nếu sửa bằng tay trên giao diện CVAT, người thao tác phải zoom từng ảnh, kéo chuột nắn từng cạnh, tiêu tốn khoảng **1,000 giây (~16.7 phút)**.
> - AutoCVAT thực thi thuật toán tự chữa lành an toàn: tự động cắt toạ độ tràn viền về biên hợp lệ $[0, W]$, và tịnh tiến các điểm trùng nhau $+0.5\text{px}$ để tránh lỗi CVAT 400 Bad Request. Toàn bộ 50 lỗi được sửa xong chỉ trong **0.83 mili-giây (< 0.001 giây)**!
>
> Quan trọng hơn, cơ chế này đảm bảo **Tính An Toàn Tuyệt Đối (Safe Guarantee)**:
> 1. Khi chạy thẩm định lại bằng Pandera ngay sau đó, hệ thống ghi nhận **0 lỗi nghiêm trọng còn lại**, tỷ lệ an toàn đạt **100%**.
> 2. Hệ thống tự động xuất khẩu 50 dòng log chi tiết vào tệp `fixes_audit.csv`, ghi rõ toạ độ trước và sau khi sửa, đảm bảo tính minh bạch và truy vết pháp lý."

* **Chỉ dẫn hành động (Action Cues):**
  - Nhấn mạnh con số **0.83 mili-giây** và tỷ lệ **0 lỗi còn lại**.
  - Nhấn phím `➔` sang Slide 11.

---

### SLIDE 11: Benchmark Ca 4: Đánh Giá Đa Diện Qua Biểu Đồ Radar Học Thuật
* **Mục tiêu slide:** Tổng hợp toàn bộ hiệu quả của hệ thống qua Biểu đồ Radar 6 chiều và chứng minh cơ chế cửa chặn SLA Gate bảo vệ GPU training.
* **Thời gian:** `14:00 - 15:15` (1 phút 15 giây)

#### Lời Thoại Diễn Thuyết (Verbatim Script):
> "Tại **Ca Thử Nghiệm Số 4**, chúng tôi kiểm tra cơ chế phán quyết cửa chặn SLA. Khi đưa dữ liệu qua hai bản hợp đồng:
> - Hợp đồng `day10_standard` phát hiện một số vi phạm nhẹ ➔ Cửa chặn ra phán quyết **HOLD (Mã 10)**, yêu cầu người kiểm tra rà soát.
> - Hợp đồng `strict_production` đòi hỏi tỷ lệ lỗi dưới 1% ➔ Cửa chặn lập tức ra phán quyết **REWORK (Mã 20)**, kiên quyết từ chối release để bảo vệ đường ống huấn luyện mô hình!
>
> Biểu đồ Radar Hình 3 bên trái chuẩn hóa toàn bộ các tiêu chí đo đạc lên thang điểm 100:
> - Vùng màu xanh dương đại diện cho AutoCVAT v2.12.0 bao phủ trọn vẹn điểm số tối đa ở cả 6 trục: **Tốc độ gán nhãn, Tỷ lệ bắt lỗi ngầm, Tốc độ thẩm định, Năng lực tự chữa lành, và Cơ chế quản trị SLA**.
> - Trong khi đó, phương pháp thủ công truyền thống chỉ là một chấm nhỏ co cụm ở giữa tâm biểu đồ.
>
> Đây là minh chứng rõ ràng nhất cho thấy AutoCVAT đã nâng tầm chất lượng dữ liệu lên một đẳng cấp hoàn toàn mới!"

* **Chỉ dẫn hành động (Action Cues):**
  - Chỉ vào diện tích phủ rộng lớn của vùng xanh trên Biểu đồ Radar.
  - Nhấn phím `➔` sang Slide 12.

---

### SLIDE 12: Visual Quality Dashboard: Trực Quan Hóa In-Browser
* **Mục tiêu slide:** Giới thiệu trải nghiệm người dùng hiện đại với 3 biểu đồ mini SVG/Canvas nhúng trực tiếp in-browser mà không làm nặng hệ thống.
* **Thời gian:** `15:15 - 16:15` (1 phút)

#### Lời Thoại Diễn Thuyết (Verbatim Script):
> "Để reviewer không phải nhìn vào những dòng JSON thô cứng, chúng tôi đã phát triển **Visual Quality Dashboard** tích hợp ngay trong widget AutoCVAT theo phong cách thiết kế **Neo-Brutalist**:
>
> 1. **Biểu Đồ Cột Phân Bố Nhãn:** Hiển thị trực quan cơ cấu số lượng box giữa các class. Tại Job 33, biểu đồ chỉ rõ `car` chiếm 72 box trong khi `bus` chỉ có 6 box, lập tức kích hoạt **Cảnh Báo Mất Cân Bằng (Class Imbalance Warning)** để kỹ sư bổ sung dữ liệu lớp hiếm.
> 2. **Biểu Đồ Xu Hướng Rủi Ro Theo Frame:** Biểu diễn số lượng lỗi và cảnh báo từ Frame 0 đến Frame 24 dưới dạng cột chồng. Reviewer nhìn thấy ngay các đỉnh nhọn bất thường tại Frame 1, 14 và 18, đồng thời có thể click chuột để **Jump-to-Frame** tức thì trên giao diện CVAT.
> 3. **Biểu Đồ Tỷ Lệ Khung Hình Dị Biệt (Aspect Ratio Scatter):** Quét toàn bộ tỷ lệ $w/h$ để phát hiện các box dị dạng hoặc suy biến diện tích về 0.
>
> Toàn bộ dashboard được vẽ bằng SVG và Canvas thuần, siêu nhẹ, không phụ thuộc thư viện ngoài!"

* **Chỉ dẫn hành động (Action Cues):**
  - Đi qua 3 thẻ tính năng trên slide.
  - Nhấn phím `➔` sang Slide 13.

---

### SLIDE 13: Lộ Trình Hoàn Thiện MLOps: Tầm Nhìn 2026 - 2027
* **Mục tiêu slide:** Khẳng định tầm nhìn dài hạn và các giai đoạn phát triển tiếp theo của hệ thống trong bức tranh MLOps tổng thể.
* **Thời gian:** `16:15 - 17:15` (1 phút)

#### Lời Thoại Diễn Thuyết (Verbatim Script):
> "Về lộ trình phát triển trong tương lai, chúng tôi xây dựng kế hoạch 3 giai đoạn rõ ràng:
>
> - **Giai Đoạn 1 (P0) — Đã Hoàn Tất:** Nâng cấp thành công phiên bản v2.12.0 với ODCS v3.2 Parser, Pandera Schema Engine, giải quyết 100% edge cases và Safe Self-Healing.
> - **Giai Đoạn 2 (P1) — MLOps Integration (Sprint Tiếp Theo):**
>   - Tích hợp **DVC Snapshot Hook**: Khi cửa chặn đạt `RELEASE`, hệ thống tự động sinh mã con trỏ `.dvc` để Git hóa phiên bản nhãn.
>   - Tích hợp **Datumaro Export Module**: 1-click xuất nhãn đa định dạng COCO, YOLO, VOC.
>   - Tích hợp **MLflow Data Digest**: Tự động tính mã băm SHA256 của toàn bộ annotation và gửi sang MLflow Run để khóa chặt Model-Data Coupling.
> - **Giai Đoạn 3 (P2) — Enterprise Governance:** Tích hợp bộ phát sự kiện OpenLineage Event Emitter để vẽ đồ thị DAG dòng dõi dữ liệu trên các cụm tính toán quy mô lớn của VinAI."

* **Chỉ dẫn hành động (Action Cues):**
  - Nhấn mạnh vào thẻ xanh Phase 1 đã hoàn tất 100%.
  - Nhấn phím `➔` sang Slide 14.

---

### SLIDE 14: Tuyên Ngôn "Data As Code", Kết Luận & Phiên Hỏi Đáp (Q&A)
* **Mục tiêu slide:** Đúc kết thông điệp cốt lõi, gửi lời cảm ơn và sẵn sàng cho phần hỏi đáp bảo vệ đề tài.
* **Thời gian:** `17:15 - 18:00` (45 giây)

#### Lời Thoại Diễn Thuyết (Verbatim Script):
> "Kính thưa Hội đồng, để kết lại bài thuyết trình hôm nay, Team A-005 xin gửi gắm một thông điệp mạnh mẽ:
>
> **'DATA AS CODE — AN TOÀN ĐỂ SẢN XUẤT, SẢN XUẤT PHẢI TUÂN THỦ HỢP ĐỒNG!'**
>
> AutoCVAT v2.12.0 không chỉ giúp tăng năng suất làm nhãn lên **34.7 lần**, tiết kiệm hơn **97% thời gian nhân công**, mà quan trọng hơn cả, nó thiết lập nên một **kỷ cương chất lượng dữ liệu tuyệt đối**. Bằng việc bắt sạch 100% lỗi ngầm và tự chữa lành trong chưa đầy 1 mili-giây, hệ thống đã bảo vệ an toàn cho các cụm GPU đắt giá và đặt nền móng vững chắc cho các mô hình AI tin cậy của VinAI trong tương lai.
>
> Hệ thống hiện đã được đóng gói hoàn chỉnh, vượt qua 32/32 automated tests, đồng bộ 8 mục tiêu phân phối và sẵn sàng triển khai thực tế.
>
> Tôi xin chân thành cảm ơn sự chú ý lắng nghe của quý Thầy Cô và Hội đồng! Sau đây, tôi rất mong nhận được những câu hỏi và ý kiến đóng góp quý báu!"

* **Chỉ dẫn hành động (Action Cues):**
  - Cúi đầu chào trân trọng.
  - Chuyển sang màn hình hỏi đáp, giữ tâm thế tự tin, sẵn sàng mở tài liệu đối chiếu khi có câu hỏi.

---

# BỘ CÂU HỎI HỘI ĐỒNG THƯỜNG GẶP & KỊCH BẢN PHẢN BIỆN (DEFENSE FAQS)

---

### Câu Hỏi 1: Tại sao nhóm lại chọn Pandera thay vì Great Expectations (GX) hay Pydantic?
* **Kịch bản trả lời kỹ thuật:**
  > "Dạ thưa Thầy/Cô, đây là một quyết định kiến trúc then chốt mà nhóm đã cân nhắc rất kỹ dựa trên 3 tiêu chí:
  > 1. **Hiệu năng Vector Hóa trên Dữ Liệu Lớn:** Pandera được xây dựng tối ưu hóa trực tiếp trên nền tảng Pandas DataFrame. Khi kiểm tra một Job CVAT có hàng nghìn bounding boxes, Pandera thực thi các phép kiểm toán vector hóa song song trên C-backend của NumPy/Pandas, đạt tốc độ **359 mili-giây cho 100 mẫu**. Trong khi đó, Pydantic kiểm tra từng đối tượng Python tuần tự qua vòng lặp `for`, overhead khởi tạo class sẽ làm tăng độ trễ lên gấp nhiều lần.
  > 2. **Độ Nhẹ (Zero-Infra Footprint):** So với Great Expectations (GX) vốn là một framework rất cồng kềnh, yêu cầu cấu hình context phức tạp và lưu trữ Data Docs nặng nề, Pandera chỉ là một thư viện Python độc lập siêu nhẹ, không tạo ra bất kỳ gánh nặng hạ tầng nào cho server FastAPI.
  > 3. **Tính Biểu Cảm Của Schema:** Cú pháp của Pandera cho phép định nghĩa các `Check` liên cột (cross-column) cực kỳ tự nhiên, ví dụ kiểm tra quan hệ hình học: `Check(lambda df: df['x2'] > df['x1'])` hay kiểm tra kích thước tối thiểu theo từng nhãn cụ thể."

---

### Câu Hỏi 2: Cơ chế Safe Self-Healing nắn toạ độ +0.5px có làm thay đổi bản chất Ground Truth không?
* **Kịch bản trả lời kỹ thuật:**
  > "Dạ thưa Thầy/Cô, thuật toán Safe Self-Healing của nhóm được thiết kế theo nguyên lý **Bảo Toàn Ý Nghĩa Hình Học (Geometry Invariance)**:
  > 1. Với lỗi tràn viền (Out of Bounds), thuật toán chỉ cắt gọn các toạ độ vượt quá mép canvas về đúng biên an toàn $[0, W]$ và $[0, H]$. Đây là thao tác chuẩn hóa bắt buộc vì về mặt vật lý, một vật thể trong ảnh không thể tồn tại toạ độ pixel lớn hơn độ phân giải của cảm biến máy ảnh.
  > 2. Với lỗi trùng toạ độ $0.0\text{px}$ của skeleton, nguyên nhân gốc rễ là do annotator click đúp chuột tại cùng một điểm, khiến CVAT coi đây là hình học suy biến và ném lỗi HTTP 400 Bad Request khi lưu. Độ dịch chuyển $+0.5\text{px}$ là một giá trị vi mô (sub-pixel), mắt người hoàn toàn không phân biệt được và không làm sai lệch đặc trưng học của mạng neural, nhưng lại giải quyết triệt để lỗi xung đột toạ độ của REST API.
  > 3. Mọi thao tác tự sửa đều được ghi nhận minh bạch vào tệp `fixes_audit.csv` để kỹ sư có thể hoàn tác (rollback) bất cứ lúc nào nếu cần."

---

### Câu Hỏi 3: Nếu khách hàng đổi bài toán từ Face DMS sang Nhận diện Vật Thể Giao Thông thì hệ thống có phải sửa code không?
* **Kịch bản trả lời kỹ thuật:**
  > "Dạ thưa Thầy/Cô, **hoàn toàn KHÔNG cần sửa một dòng mã nguồn nào!**
  > Đó chính là sức mạnh tối thượng của chuẩn **ODCS v3.2 Declarative Contract**. Mọi quy tắc về danh mục lớp (`car, truck, person`), kích thước tối thiểu, tỷ lệ khung hình và ngưỡng dung sai lỗi đều được tách rời độc lập trong tệp YAML.
  > Khi chuyển giao dự án, Tech Lead hoặc khách hàng chỉ cần cung cấp tệp `datacontract_traffic.yaml`. Người dùng chỉ việc chọn tệp này trên dropdown giao diện AutoCVAT, hệ thống sẽ tự động biên dịch và kiểm định theo đúng cam kết mới trong tích tắc."

---

### Câu Hỏi 4: Về mặt số liệu mAP@50 đạt 10.0% tại Ca 1, tại sao lại có con số này và nó có phải là nhược điểm không?
* **Kịch bản trả lời kỹ thuật:**
  > "Dạ thưa Thầy/Cô, con số mAP@50 đạt 10.0% trong báo cáo là một minh chứng cho **Tính Khách Quan và Trung Thực Tuyệt Đối (100% Empirical Data)** của nhóm:
  > 1. Bộ dữ liệu thử nghiệm `Day09_Raw_Test_YOLO11.zip` là tập dữ liệu tổng hợp bài lab của đề bài Day 09, trong đó có chứa nhiều lớp đối tượng đa dạng, trong khi mô hình chạy kiểm thử là `weights/yolo11_face_dms.pt` vốn chỉ được huấn luyện chuyên sâu cho lớp khuôn mặt (Face). Do đó, sự lệch pha giữa các nhãn lớp của đề bài dẫn đến chỉ số mAP@50 tổng hợp là 10.0%.
  > 2. Tuy nhiên, khi nhìn vào chỉ số chất lượng hình học thực tế, chỉ số **Mean IoU đo được trên 112 Ground Truth đạt tới 89.2%**, và F1-score đạt **67.6%**. Điều này chứng minh rằng ở những vị trí có đối tượng khuôn mặt thật, mô hình nhận diện và vẽ bounding box cực kỳ chuẩn xác và ôm sát giải phẫu."

---

### BẢNG TRA CỨU NHANH CÁC MÃ TRẠNG THÁI & THÔNG SỐ HỆ THỐNG
* **Mã phán quyết Quality Gate:**
  - `RELEASE = 0`: Đạt chuẩn 100%, sẵn sàng bàn giao / xuất dữ liệu.
  - `HOLD = 10`: Cảnh báo vượt ngưỡng, yêu cầu reviewer kiểm tra hoặc bấm Tự Chữa Lành.
  - `REWORK = 20`: Lỗi hình học nghiêm trọng vượt SLA, chặn đứng xuất dữ liệu.
* **Thời gian xử lý AutoCVAT:**
  - Tốc độ gán nhãn: `423.0 ms / ảnh` (~`2.40 FPS`).
  - Tốc độ thẩm định Pandera: `359.36 ms / 100 mẫu`.
  - Tốc độ tự chữa lành Safe Self-Healing: `0.83 ms / 50 lỗi`.
* **Kết quả kiểm thử tự động:** `32 / 32 tests passed (100%)`.
