# Kịch Bản Thuyết Trình Nhóm 5 Người — M31: Auto-Label Correction Estimator

> **Đề tài:** `M31 — Auto-Label Correction Estimator` (*Ước lượng pre-label cần sửa nhiều để quyết định dùng Model hay Manual* · Catalogue mở rộng · AI-assisted Annotation · BDD100K)
> **Nhóm thực hiện:** `A-005 (Crack The Egg)` — **Nguyễn Bá Duy** (`@basduy05` · 34h · Main Lead) · **Hoàng Nhật Anh** (`@hnathpt` · 34h) · **Phạm Mạnh Hùng** (`@hungdzbodoi` · 33h) · **Đỗ Huy Kiên** (`@dohuykienkansy` · 20h) · **Nguyễn Đức Cường** (`@cuongsher` · 18h)
> **Kiến trúc & Kế hoạch (`R2.1`):** Tái sử dụng **AutoCVAT v2.16.0** (`server.py` + Extension/Widget CVAT + Batch CLI), tách lõi **`m31_core`** độc lập · Theo dõi **20 nhóm chỉ số Telemetry R2 (`M01–M12`, `O01–O08`)** · Tổng **139h / 25 tasks** · Mốc Demo MVP `04/12/2026` · Chốt cuối `10/12/2026`.
> **Slide trình chiếu:** [M31_Unified_Master_Deck.html](M31_Unified_Master_Deck.html) (Nhấn `F` để toàn màn hình, `←/→` hoặc `Space` để chuyển slide, `S` để mở khung lời thoại ngay trên slide). Nếu thời lượng BTC **~10 phút**, trình bày **12 slide `★ Pitch chính`** (`01, 02, 03, 05, 06, 08, 12, 14, 16, 18, 19, 22`) và giữ 10 slide còn lại làm `Phụ lục Q&A`.

---

## Bảng Phân Bổ Thời Gian & Nội Dung 22 Slide

| Slide | Vai trò | Nội dung | Thời lượng | Mốc tích lũy (Full 22) | Ý chính |
| :---: | :---: | :--- | :---: | :---: | :--- |
| **01** | `★ Pitch chính` | M31: Auto-Label Correction Estimator | ~35 giây | `00:00 – 00:35` | M31 ước lượng mức sửa pre-label, tích hợp trực tiếp trên nền AutoCVAT 2.16 + lõi M31 độc lập. Kế hoạch 25 việc, 139h, họp 21h15. |
> ⏱ **Tổng thời lượng ước tính:** Luồng **12 slide `★ Pitch chính` ≈ 9 phút 50 giây** · Trình bày đầy đủ cả 22 slide ≈ **17 phút 30 giây**.

| **02** | `★ Pitch chính` | 22h đêm tại Job CVAT #402: vì sao AI pre-label lại làm chậm người gán? | ~55 giây | `00:35 – 01:30` | Câu chuyện ca gán 22h tại Job CVAT: ngành CV tốn 50-80% ngân sách cho gán nhãn; đổ bừa pre-label lên ảnh đêm mưa gây Negative Gain & Anchoring Bias. |
| **03** | `★ Pitch chính` | Khi nào nên dùng pre-label, khi nào nên vẽ lại? | ~50 giây | `01:30 – 02:20` | Ba ca BDD100K minh họa: 2 thao tác khi giữ pre-label, 6 khi dùng Hybrid, 26 khi sửa toàn bộ so với 12 khi vẽ lại. |
| **04** | `Phụ lục Q&A` | 8 hướng tiếp cận và lý do chọn Cách 8 | ~45 giây | `02:20 – 03:05` | Cách 8 kết hợp các hướng tiếp cận ở cấp box, ảnh và lát cắt, dùng Teacher có chọn lọc để giảm chi phí. |
| **05** | `★ Pitch chính` | M31 trong quy trình gán nhãn: so sánh 5 nhóm công cụ | ~45 giây | `03:05 – 03:50` | Đối chiếu 5 nhóm công cụ để xác định phạm vi tiền kiểm trước CVAT và ranh giới không làm. |
| **06** | `★ Pitch chính` | Giá trị cho doanh nghiệp, 4 vai trò người dùng và mô hình triển khai | ~55 giây | `03:50 – 04:45` | Lợi ích kép cho Doanh nghiệp (giảm chi phí gán 50-80% budget, bảo mật tự host qua AutoCVAT, tiết kiệm GPU) và 4 vai trò người dùng. |
| **07** | `Phụ lục Q&A` | Kiến trúc 3 tầng: đầu vào, xử lý và đầu ra | ~55 giây | `04:45 – 05:40` | Ảnh và pre-label đi qua Detector Adapter và 3 tầng xử lý để tạo audit, route trên AutoCVAT Widget và Batch CLI. |
| **08** | `★ Pitch chính` | Kiến trúc tích hợp AutoCVAT + M31 và 4 điểm cần sửa trước khi đo | ~1 phút | `05:40 – 06:40` | Cập nhật kiến trúc tái sử dụng AutoCVAT v2.16.0, tách m31_core độc lập, và 4 lỗ hổng kiểm chứng trong server.py cần vá trước khi đo. |
| **09** | `Phụ lục Q&A` | Tìm lát cắt yếu bằng Domino/ATC và phát hiện Silent FN | ~45 giây | `06:40 – 07:25` | Domino/ATC tìm lát cắt yếu; 4 tín hiệu No-GT chọn khoảng 15-25% ca biên để Teacher kiểm tra Silent FN. |
| **10** | `Phụ lục Q&A` | MetaDetect và TIDE: ước lượng Edit Burden (< 2ms) | ~50 giây | `07:25 – 08:15` | Phân tách R2 (scikit-learn CPU, B0/B1, edit-unit = 1) với nhánh Cách 8 mở rộng (MetaDetect LightGBM + TreeSHAP). |
| **11** | `Phụ lục Q&A` | Quality, Edit Burden và định tuyến Learning-to-Defer | ~45 giây | `08:15 – 09:00` | Quality Score và Edit Burden đo hai khía cạnh khác nhau. Conformal 90% hỗ trợ định tuyến 3 lối và gắn cờ QC. |
| **12** | `★ Pitch chính` | Chế độ Hybrid: giữ box đúng, xóa box sai, đánh dấu vùng sót | ~40 giây | `09:00 – 09:40` | Hybrid giữ box xanh P(TP)>=0.8, xóa sẵn box đỏ P(FP)>=0.7 và đánh dấu vùng nghi bỏ sót bằng heatmap cam. |
| **13** | `Phụ lục Q&A` | 6 kết quả cần kiểm chứng và 5 công đoạn cần cải thiện | ~45 giây | `09:40 – 10:25` | 6 kết quả cần kiểm chứng, 5 công đoạn tăng tốc và lợi ích cụ thể trên dây chuyền gán nhãn. |
| **14** | `★ Pitch chính` | Chứng minh hiệu quả: từ kiểm chứng nền tảng đến Pilot 3 điều kiện | ~1 phút | `10:25 – 11:25` | Chứng minh hiệu quả đa tầng: 15/15 test AutoCVAT pass, tiền lệ giảm 9.73% lỗi trên 80 ảnh, tái hiện bug F1 100%, và Pilot 3 điều kiện cô lập M31. |
| **15** | `Phụ lục Q&A` | 20 nhóm chỉ số R2: 12 chỉ số đánh giá (M01–M12) và 8 vận hành (O01–O08) | ~45 giây | `11:25 – 12:10` | 20 nhóm chỉ số R2 khớp Excel Sheet 5: 12 chỉ số đánh giá (M01–M12) và 8 chỉ số vận hành (O01–O08). |
| **16** | `★ Pitch chính` | Không bó buộc ở YOLO11: phân biệt kiến trúc vs weights & 6 tiêu chí chọn | ~55 giây | `12:10 – 13:05` | Không bó buộc ở YOLO11: phân biệt kiến trúc vs weights BDD10, dùng 6 tiêu chí chọn model phục vụ gán nhãn. |
| **17** | `Phụ lục Q&A` | Fine-tune dữ liệu Việt Nam: Replay 70/30 có điều kiện và Top-250 | ~45 giây | `13:05 – 13:50` | Thích ứng giao thông Việt Nam với Replay 70/30 có điều kiện và Active Learning Top-250 giữ BDD gốc tụt <1pt. |
| **18** | `★ Pitch chính` | Đóng gói lõi m31-core trên AutoCVAT, Batch CLI và mở rộng FAISS | ~45 giây | `13:50 – 14:35` | Tích hợp lõi m31_core độc lập ngoài server.py vào AutoCVAT Extension/Widget + Batch CLI, không làm web Streamlit thứ hai. |
| **19** | `★ Pitch chính` | Kế hoạch 30/11 đến 10/12: 6 bước ưu tiên và cổng bàn giao R2 | ~50 giây | `14:35 – 15:25` | Kế hoạch 6 bước ưu tiên mới trên AutoCVAT từ 30/11 đến 10/12 với các cổng freeze 02/12, Demo 04/12, RC 07/12 và Handover 10/12. |
| **20** | `Phụ lục Q&A` | Phân công 139 giờ cho 5 thành viên, họp lúc 21h15 | ~45 giây | `15:25 – 16:10` | Phân bổ R2 139h (96h thực hiện, 10h review, 17.5h họp 21h15, 15.5h dự phòng) cho 5 thành viên; chuyển 3h của Duy sang Kiên benchmark. |
| **21** | `Phụ lục Q&A` | 4 yêu cầu về dữ liệu, provenance model và kiểm chứng thực nghiệm | ~40 giây | `16:10 – 16:50` | 4 hàng rào liêm chính: chống rò rỉ scene & provenance checkpoint, Zero GT online, Pilot 3 nhánh F1>=98% và không ngụy tạo trạng thái. |
| **22** | `★ Pitch chính` | Tích hợp AutoCVAT + M31, kế hoạch 139h và 25+ tài liệu tham khảo | ~40 giây | `16:50 – 17:30` | Tổng kết 22 slide: câu chuyện & ROI doanh nghiệp, kiến trúc AutoCVAT + M31 Core, bằng chứng đa tầng và 25+ tài liệu tham khảo. |

---

## Tóm Tắt Nâng Cấp R2 Tích Hợp AutoCVAT + M31

| Trụ cột / Thành phần | Cơ sở & Thực trạng đã kiểm tra | Giá trị bổ sung của M31 & Phạm vi kiểm chứng |
| :--- | :--- | :--- |
| **Câu chuyện & Lợi ích** *(Slide 02, 06)* | Ngành CV tốn **50–80%** ngân sách cho gán nhãn; pre-label đúng tiết kiệm **40–60%** giờ vẽ; ảnh xấu gây *Anchoring Bias* & *Negative Gain* | Truy ngược pain point về L2D 3-Way, Auto-Strip `P(FP)`, Teacher biên; self-host qua AutoCVAT (0 phí SaaS, giữ chủ quyền dữ liệu) |
| **Kiến trúc AutoCVAT + M31** *(Slide 07–08)* | AutoCVAT v2.16.0 có sẵn 26 API endpoints, Extension/Widget, AutoQC & RoadScene (`15/15` unit test pass) | Tách `m31_core` độc lập ngoài `server.py` qua `Detector Adapter`; vá 4 lỗi evaluator/identity (`server.py:3845/3894/830`); không làm Web Streamlit thứ 2 |
| **Chiến lược Detector & Telemetry R2** *(Slide 15–16)* | Phân biệt kiến trúc vs weights BDD10: YOLO11 baseline, YOLO26n/s, Checkpoint BDD10, RF-DETR N/S, YOLOE26 cục bộ | Chọn theo 6 tiêu chí phục vụ gán nhãn (`Silent FN`, edit-units, CPU/GPU latency, thời gian người gán) & **20 nhóm chỉ số R2 (`M01–M12`, `O01–O08`)** |
| **Chứng minh hiệu quả & Pilot** *(Slide 14, 19–21)* | Tiền lệ AutoCVAT giảm **9,73%** lỗi trên 80 ảnh face (`dataset_100`); tái hiện lỗi F1=100% sai lớp ở `server.py:3845` | Cô lập M31 qua Pilot A/B **3 điều kiện** (`Manual` vs `AutoCVAT-base` vs `AutoCVAT+M31`, 30 ảnh × 3 người = 90 sessions, hậu QC `F1 ≥ 98%`) |

---

## Lời Thoại Chi Tiết Từng Slide (Verbatim Script)

### SLIDE 01: M31: Auto-Label Correction Estimator (~35 giây · ★ Pitch chính)
> "Chào Mentor và các bạn đội A-005. Nhóm xin trình bày đề tài *M31: Auto-Label Correction Estimator* — công cụ ước lượng mức độ cần sửa của pre-label để chọn đúng luồng Model, Hybrid hay Manual.
>
> Trong phiên bản cập nhật 22 slide, nhóm tích hợp câu chuyện vận hành thực tế, lợi ích doanh nghiệp & 4 vai trò người dùng, kiến trúc mới tái sử dụng nền tảng **AutoCVAT v2.16.0** sẵn có kèm 4 lỗ hổng evaluator cần vá, chiến lược chọn nhiều họ detector ngoài YOLO11 và bằng chứng kiểm chứng đa tầng. Kế hoạch R2 giữ 25 công việc, 139 giờ, họp 21h15 hằng ngày, demo 04/12 và bàn giao 10/12."
- *Ý chính:* M31 ước lượng mức sửa pre-label, tích hợp trực tiếp trên nền AutoCVAT 2.16 + lõi M31 độc lập. Kế hoạch 25 việc, 139h, họp 21h15.
- *Ghi chú trả lời (Q&A):* Nền tảng AutoCVAT v2.16 đã có sẵn server FastAPI & extension CVAT; M31 tách thành lõi độc lập gắn trực tiếp vào luồng đó.
- *Action Cue:* Mở toàn màn hình (`F`), bấm `S` nếu cần xem lời thoại nhanh; chuyển sang Slide 02.

### SLIDE 02: 22h đêm tại Job CVAT #402: vì sao AI pre-label lại làm chậm người gán? (~55 giây · ★ Pitch chính)
> "Hãy bắt đầu từ một tình huống rất quen thuộc trong vận hành dữ liệu xe tự hành ADAS lúc 22h đêm ở Job CVAT #402.
>
> Theo thống kê ngành thị giác máy tính, gán nhãn thường chiếm **50% đến 80% ngân sách dự án**; nếu pre-label đúng luồng có thể giảm 40–60% thời gian gán box. Kỹ sư chạy model detector rồi đổ toàn bộ kết quả lên CVAT.
>
> Ở những frame ban ngày, AI giúp cực nhanh. Nhưng ngay frame tiếp theo trời tối mưa, chói đèn pha và xe máy nhỏ dưới 25px, detector đẻ hàng loạt box rác, lệch viền và bỏ sót đối tượng thầm lặng (Silent FN). Người gán phải bấm xóa rác rồi rà lại cả bức ảnh — tốn nhiều thao tác hơn vẽ mới (*Negative Gain*) và dính hiệu ứng *Anchoring Bias*.
>
> Bảng bên phải truy ngược từng nỗi đau đó sang các tính năng cốt lõi của M31."
- *Ý chính:* Câu chuyện ca gán 22h tại Job CVAT: ngành CV tốn 50-80% ngân sách cho gán nhãn; đổ bừa pre-label lên ảnh đêm mưa gây Negative Gain & Anchoring Bias.
- *Ghi chú trả lời (Q&A):* Mỗi tính năng của M31 đều giải quyết trực tiếp 1 nút thắt: xóa rác chống Anchoring Bias, Hybrid giữ phần tốt, bắt Silent FN và vá evaluator.
- *Action Cue:* Chỉ vào trình tự 1→4 bên trái và bảng Pain Point ➜ Tính năng bên phải.

### SLIDE 03: Khi nào nên dùng pre-label, khi nào nên vẽ lại? (~50 giây · ★ Pitch chính)
> "Ba ca BDD100K minh họa cụ thể cách chọn luồng xử lý:
> • Ảnh rõ ban ngày chỉ cần 2 thao tác chỉnh box, so với 14 thao tác vẽ mới. Trường hợp này giữ toàn bộ pre-label.
> • Ở giao lộ chiều tối, AI nhận đúng xe lớn nhưng bỏ sót xe máy trong vùng tối. Dùng Hybrid còn 6 thao tác.
> • Ở cảnh đêm mưa chói đèn, sửa 14 box sai và vẽ thêm 12 xe cần 26 thao tác, so với 12 thao tác khi vẽ lại.
>
> Theo góp ý của Mentor, nhóm không lấy biến bấm giờ cá nhân làm nhãn ML mà dùng sai số và thao tác hình học bất biến từ Hungarian Matching làm Target. Thời gian thật chỉ đo ở cấp lô trong Pilot A/B."
- *Ý chính:* Ba ca BDD100K minh họa: 2 thao tác khi giữ pre-label, 6 khi dùng Hybrid, 26 khi sửa toàn bộ so với 12 khi vẽ lại.
- *Ghi chú trả lời (Q&A):* Mô hình học từ sai số hình học; thời gian hoàn thành thật chỉ đo ở cấp lô trong Pilot A/B.
- *Action Cue:* So sánh trực quan 3 khung ảnh trên (2 ops vs 6 ops vs 26 ops vẽ lại 12 ops) rồi chốt bảng dưới.

### SLIDE 04: 8 hướng tiếp cận và lý do chọn Cách 8 (~45 giây · Phụ lục Q&A)
> "Nhóm khảo sát 8 hướng tiếp cận quốc tế: từ TTA + AutoQC, MetaDetect thẩm định từng box, đối chiếu Teacher khác họ phát hiện Silent FN, Domino + ATC tìm lát cắt yếu, tới TIDE + Conformal, Learning-to-Defer và Active Learning.
>
> Cách 8 hợp nhất thành kiến trúc 3 tầng ở cả cấp Box, Ảnh và Lát cắt, chỉ gọi Teacher trên ca biên để tránh đốt GPU trên 100% ảnh."
- *Ý chính:* Cách 8 kết hợp các hướng tiếp cận ở cấp box, ảnh và lát cắt, dùng Teacher có chọn lọc để giảm chi phí.
- *Ghi chú trả lời (Q&A):* Các thành phần đều dựa trên công trình công bố tại ICLR, ICML, ECCV và CVPR.
- *Action Cue:* Đi lướt bảng 8 phương án từ trên xuống dưới, dừng ở hàng Cách 8 (⭐⭐⭐⭐⭐).

### SLIDE 05: M31 trong quy trình gán nhãn: so sánh 5 nhóm công cụ (~45 giây · ★ Pitch chính)
> "Đối chiếu thị trường cho thấy: Encord Active và Lightly mạnh khám ảnh trước gán nhưng không tự lọc box P(FP) trên CVAT; Cleanlab ObjectLab cần nhãn sẵn để hậu kiểm; Kolena/FiftyOne thiên về đánh giá sau khi có GT; còn Labelbox hay CVAT gốc đổ pre-label thụ động.
>
> M31 đứng đúng vào khe hở tiền kiểm trước khi người gán mở CVAT, đồng thời giới hạn phạm vi rõ ràng: không đoán giây bấm giờ cá nhân, chưa làm FAISS trước 10/12 và ca mù sương/vật <10px đẩy an toàn về người."
- *Ý chính:* Đối chiếu 5 nhóm công cụ để xác định phạm vi tiền kiểm trước CVAT và ranh giới không làm.
- *Ghi chú trả lời (Q&A):* M31 không viết lại công cụ vẽ CVAT mà bổ sung bộ não tiền kiểm và định tuyến trước CVAT.
- *Action Cue:* Chỉ rõ khoảng trống trước cổng CVAT giữa 5 nhóm công cụ và 3 ranh giới trung thực.

### SLIDE 06: Giá trị cho doanh nghiệp, 4 vai trò người dùng và mô hình triển khai (~55 giây · ★ Pitch chính)
> "Về giá trị thực tế, hệ thống mang lại lợi ích rõ cho cả doanh nghiệp lẫn từng vai trò sử dụng.
>
> Với doanh nghiệp: giải quyết đúng khâu ngốn 50–80% chi phí là gán nhãn & làm lại QA; tiết kiệm ~80% chi phí GPU Teacher nặng nhờ leo thang chọn lọc ~20% ca biên; và triển khai theo mô hình self-hosted ngay trên AutoCVAT + CVAT OSS sẵn có, không tốn phí SaaS theo nhãn và giữ 100% ảnh nội bộ an toàn.
>
> Với 4 vai trò: Annotator không phải xóa thủ công box rác hay dính Anchoring Bias; QA tập trung duyệt các ca rủi ro lớp người/xe máy/biển báo; ML/DE có bộ chẩn đoán 20 chỉ số không GT kèm khóa provenance weights; và Team Lead cô lập được ROI thật giữa Manual, Tool cũ và M31."
- *Ý chính:* Lợi ích kép cho Doanh nghiệp (giảm chi phí gán 50-80% budget, bảo mật tự host qua AutoCVAT, tiết kiệm GPU) và 4 vai trò người dùng.
- *Ghi chú trả lời (Q&A):* Mô hình triển khai phù hợp cho đội dữ liệu nội bộ (ADAS/CV) hoặc đối tác gia công muốn gắn thêm lớp QC tự động lên CVAT sẵn có.
- *Action Cue:* Nhấn mạnh 2 thẻ trên (Doanh nghiệp ROI & Self-host AutoCVAT) rồi quét 4 thẻ vai trò phía dưới.

### SLIDE 07: Kiến trúc 3 tầng: đầu vào, xử lý và đầu ra (~55 giây · Phụ lục Q&A)
> "Luồng I/O tổng thể xử lý theo 3 tầng: Đầu vào là ảnh thô + metadata (Zero GT lúc suy đoán) và pre-label chuẩn hóa từ Detector Adapter (hỗ trợ YOLO11 baseline, YOLO26 hoặc checkpoint BDD10), tách rời nhánh Val GT offline.
>
> Tầng 1 (Domino + ATC + Pre-Auditor) chỉ điểm cụm yếu; Tầng 2 (2A nhẹ 100% + 2B Teacher ~20% biên) xuất Quality Score và Edit Burden [B̂-q, B̂+q] kèm lý do; Tầng 3 định tuyến 3 lối trả trực tiếp về AutoCVAT Extension/Widget với Circuit Breaker <300ms, Batch CLI và bộ 20 chỉ số R2."
- *Ý chính:* Ảnh và pre-label đi qua Detector Adapter và 3 tầng xử lý để tạo audit, route trên AutoCVAT Widget và Batch CLI.
- *Ghi chú trả lời (Q&A):* Không dùng Web Streamlit làm sản phẩm chính nữa; giao diện thao tác chính là AutoCVAT Widget ngay trong CVAT.
- *Action Cue:* Đọc sơ đồ Input ➜ Tầng 1 ➜ Tầng 2 ➜ Tầng 3 từ trái sang phải.

### SLIDE 08: Kiến trúc tích hợp AutoCVAT + M31 và 4 điểm cần sửa trước khi đo (~1 phút · ★ Pitch chính)
> "Đây là cập nhật kiến trúc quan trọng nhất sau khi nhóm kiểm tra kỹ mã nguồn AutoCVAT v2.16.0.
>
> Thay vì tốn công dựng một app Streamlit mới tách rời CVAT, nhóm tận dụng ngay hạ tầng sẵn có gồm CVAT + Extension/Widget, Server FastAPI 26 endpoints và Batch CLI — nhưng **tách `m31_core` thành module độc lập** ngoài `server.py` qua `Detector Adapter` chuẩn hóa. `Offline Evaluator` nhận GT bằng lệnh riêng, không lẫn với API suy đoán.
>
> Quan trọng hơn, qua kiểm tra mã nguồn `server.py`, nhóm phát hiện 4 lỗi nền tảng buộc phải sửa trước khi đo: hàm đánh giá golden dataset dòng 3845 ghép IoU thiếu kiểm tra cùng lớp — nhóm đã tái hiện GT pedestrian khớp Pred car vẫn báo F1 100%; chỉ số `map50_pct` dòng 3894 mới chỉ tính trung bình precision tại 1 ngưỡng chứ chưa phải PR-AUC; dòng 830 tự fallback ngầm về `yolo11m.pt` khi thiếu weights; và `health_score` hiện tại chưa thấy được lỗi bỏ sót Silent FN còn `/predict_ab` chỉ là đọ 2 model."
- *Ý chính:* Cập nhật kiến trúc tái sử dụng AutoCVAT v2.16.0, tách m31_core độc lập, và 4 lỗ hổng kiểm chứng trong server.py cần vá trước khi đo.
- *Ghi chú trả lời (Q&A):* Việc vá 4 lỗ hổng này ở AutoCVAT bảo đảm benchmark chọn detector và Pilot A/B phản ánh đúng sự thật.
- *Action Cue:* Trỏ từng khối trên sơ đồ `CVAT+Extension → AutoCVAT API → Adapter → M31_Core` và 4 lỗi `server.py`.

### SLIDE 09: Tìm lát cắt yếu bằng Domino/ATC và phát hiện Silent FN (~45 giây · Phụ lục Q&A)
> "Tầng 1 tìm nhóm ảnh yếu qua OpenCV, pHash, Domino CLIP/DINOv2 và ATC OOD; dữ liệu tham chiếu cho thấy cùng model có thể sụt hơn 40 điểm từ ban ngày sang đêm mưa vật nhỏ.
>
> Tầng 2A chạy trên 100% ảnh bằng phân vị p10, AutoQC, TTA lật ảnh và cạnh Canny vùng tối để đẩy khoảng 15–25% ca biên sang Teacher đối chiếu, giúp phát hiện các vật thể bị model gốc bỏ sót hoàn toàn (Silent FN)."
- *Ý chính:* Domino/ATC tìm lát cắt yếu; 4 tín hiệu No-GT chọn khoảng 15-25% ca biên để Teacher kiểm tra Silent FN.
- *Ghi chú trả lời (Q&A):* Chỉ leo thang ~15-25% ca biên sang Teacher để tránh nghẽn GPU 1-4 FPS trên toàn lô ảnh.
- *Action Cue:* Chỉ biểu đồ sụt 43 điểm theo điều kiện cảnh và luồng nhánh 2B Teacher ~20% ca biên.

### SLIDE 10: MetaDetect và TIDE: ước lượng Edit Burden (< 2ms) (~50 giây · Phụ lục Q&A)
> "Ở nhánh nhẹ Tầng 2A, để kịp mốc 10/12 trên CPU, bản R2 giữ GT nguyên bản không tự lọc <15px/70%, khớp matcher 5 nhóm và tính công thức `B_full = N_del + N_relab + N_res + 2·N_both + N_add` bằng `B0/B1` và `scikit-learn`. Ở nhánh mở rộng Cách 8 sau R2 mới nâng cấp trọng số TIDE `1.5×/2×/3×` và `LightGBM + TreeSHAP` tham chiếu từ MetaDetect (arXiv:2010.01695)."
- *Ý chính:* Phân tách R2 (scikit-learn CPU, B0/B1, edit-unit = 1) với nhánh Cách 8 mở rộng (MetaDetect LightGBM + TreeSHAP).
- *Ghi chú trả lời (Q&A):* Bản R2 dùng mỗi thao tác sửa = 1 edit-unit và đo p50/p95 CPU thực tế ở T-07/T-23, không cam kết cứng con số 4.7ms của hãng.
- *Action Cue:* Phân tách phần R2 CPU (B0/B1/scikit-learn, edit-unit=1) với nhánh Cách 8 mở rộng (TIDE/LightGBM).

### SLIDE 11: Quality, Edit Burden và định tuyến Learning-to-Defer (~45 giây · Phụ lục Q&A)
> "Tách bạch Quality Score và Edit Burden giúp tránh bẫy đánh giá sai: ảnh thưa 2 xe sai 1 chỉ đạt Quality 50 nhưng sửa cực nhanh (2 ops); ảnh đêm 40 xe đúng 34 đạt Quality 85 nhưng tốn 15 ops và dễ sót lỗi. Khoảng Split Conformal 90% kết hợp bộ định tuyến tách rõ Full Pre-Label, Partial Hybrid và Reject Clean-Slate, gắn cờ Targeted QC cho lớp người đi bộ, xe máy và biển báo."
- *Ý chính:* Quality Score và Edit Burden đo hai khía cạnh khác nhau. Conformal 90% hỗ trợ định tuyến 3 lối và gắn cờ QC.
- *Ghi chú trả lời (Q&A):* Nếu chưa có đủ tập Calib độc lập, hệ thống báo trạng thái chưa hiệu chuẩn chứ không cấp khoảng 90% giả.
- *Action Cue:* So sánh ví dụ 2 xe (Quality 50 / 2 ops) vs 40 xe (Quality 85 / 15 ops) và sơ đồ Conformal + L2D.

### SLIDE 12: Chế độ Hybrid: giữ box đúng, xóa box sai, đánh dấu vùng sót (~40 giây · ★ Pitch chính)
> "Trải nghiệm trực quan ở chế độ Dùng Một Nửa trên CVAT: AI giữ lại các box Xanh chắc chắn đúng, tự động xóa sẵn box Đỏ có xác suất rác cao để người gán không phải bấm Delete, và phủ Heatmap Vàng Cam vào góc tối nghi bỏ sót vật thể kèm dòng giải thích TreeSHAP."
- *Ý chính:* Hybrid giữ box xanh P(TP)>=0.8, xóa sẵn box đỏ P(FP)>=0.7 và đánh dấu vùng nghi bỏ sót bằng heatmap cam.
- *Ghi chú trả lời (Q&A):* Box bị lọc bỏ vẫn có thể lưu raw để phục hồi/đối chiếu khi cần.
- *Action Cue:* Chỉ 3 lớp Xanh / Đỏ / Heatmap Vàng Cam trên mô phỏng AutoCVAT Widget.

### SLIDE 13: 6 kết quả cần kiểm chứng và 5 công đoạn cần cải thiện (~45 giây · Phụ lục Q&A)
> "Tổng hợp 6 mục tiêu kiểm chứng của Cách 8 và 5 công đoạn rút ngắn trực tiếp trên dây chuyền AutoCVAT — từ sàng lọc đầu vào, tiết kiệm bước gọi VLM nặng, dọn rác/ngăn Anchoring Bias ngay trước khi mở CVAT, QC tập trung vào ca bất định đến đóng vòng chọn Top-250 mẫu vá đúng lát cắt yếu."
- *Ý chính:* 6 kết quả cần kiểm chứng, 5 công đoạn tăng tốc và lợi ích cụ thể trên dây chuyền gán nhãn.
- *Ghi chú trả lời (Q&A):* Mỗi cải thiện trên dây chuyền đều gắn với log thao tác và chỉ số kiểm chứng cụ thể.
- *Action Cue:* Đi nhanh 6 mục tiêu kiểm chứng bên trái và 5 công đoạn rút ngắn bên phải.

### SLIDE 14: Chứng minh hiệu quả: từ kiểm chứng nền tảng đến Pilot 3 điều kiện (~1 phút · ★ Pitch chính)
> "Để chứng minh hiệu quả một cách trung thực và có cơ sở, nhóm tách rõ hai tầng.
>
> Thứ nhất, những gì đã kiểm chứng được ngay trên máy: Nền tảng AutoCVAT v2.16 đã có 26 endpoint hoạt động; nhóm vừa chạy lại bộ test core QA Audit, AutoQC và Golden Dataset đều pass **15/15**; báo cáo hiệu chỉnh hình học sẵn có trên 80 ảnh kiểm tra giảm được **9.73% sai số** — chứng minh luồng audit/calibration vận hành thật (dù thuộc bài toán khuôn mặt, chưa phải xe BDD100K). Đồng thời nhóm đã tái hiện tận tay lỗi ghép sai lớp ở dòng 3845 vẫn ra F1 100%.
>
> Thứ hai, để đo chính xác giá trị tăng thêm của M31, nhóm thiết kế **Pilot 3 điều kiện** theo Latin Square trên 30 ảnh độc lập × 3 người (90 sessions): so sánh trực tiếp Manual, AutoCVAT-base tắt M31, và AutoCVAT bật M31 dùng chung một detector, tính trọn thời gian import, gán, export, QC và làm lại với chuẩn hậu QC F1 ≥ 98%."
- *Ý chính:* Chứng minh hiệu quả đa tầng: 15/15 test AutoCVAT pass, tiền lệ giảm 9.73% lỗi trên 80 ảnh, tái hiện bug F1 100%, và Pilot 3 điều kiện cô lập M31.
- *Ghi chú trả lời (Q&A):* Không gộp việc đổi detector với việc bật M31 để tránh lẫn công trạng; mọi kết quả Pilot đều báo trung thực từ CSV log sau khi chạy.
- *Action Cue:* Phân tách rõ cột trái (Bằng chứng đã kiểm chứng) với cột phải (Pilot 3 điều kiện cô lập M31).

### SLIDE 15: 20 nhóm chỉ số R2: 12 chỉ số đánh giá (M01–M12) và 8 vận hành (O01–O08) (~45 giây · Phụ lục Q&A)
> "Bộ Telemetry R2 khớp với Sheet 5 Excel gồm 20 nhóm chỉ số: M01–M06 đánh giá offline có GT (AUROC, MAE B_full, Spearman, Conformal coverage, False-Full); M07–M12 đánh giá Pilot & slice (phân bố route, F1 hậu QC 10 lớp ≥98%, TimeSaved, Rework); và O01–O08 giám sát runtime CPU/RAM, CVAT round-trip, chống leakage và lỗi fallback <300ms — luôn báo số đo thực tế, ghi GPU/VRAM là N/A khi chạy CPU."
- *Ý chính:* 20 nhóm chỉ số R2 khớp Excel Sheet 5: 12 chỉ số đánh giá (M01–M12) và 8 chỉ số vận hành (O01–O08).
- *Ghi chú trả lời (Q&A):* Mỗi chỉ số ghi rõ 3 trạng thái: đo có GT, online chưa nhãn, hoặc unavailable/chưa chạy.
- *Action Cue:* Quét nhanh 20 nhóm chỉ số R2 (`M01–M12` & `O01–O08`) khớp Sheet 5 Excel.

### SLIDE 16: Không bó buộc ở YOLO11: phân biệt kiến trúc vs weights & 6 tiêu chí chọn (~55 giây · ★ Pitch chính)
> "Theo cập nhật mới, M31 không tự giới hạn ở YOLO11 hay 7 lớp cố định. Ta cần phân biệt rạch ròi giữa kiến trúc mới và weights đã học đúng bộ nhãn BDD100K 10 lớp.
>
> Nhóm giữ YOLO11 làm baseline, ưu tiên benchmark **YOLO26n/s** và kiểm tra **checkpoint đã học BDD10 10 lớp**; chỉ mở rộng sang RF-DETR khi cần đối chứng khác kiến trúc và kiểm chứng thêm YOLOE26 đang có sẵn trong tool. COCO7 chỉ là fallback dự phòng nếu checkpoint 10 lớp chưa đạt.
>
> Quan trọng nhất: không chọn model mù quáng theo một con số mAP mà đánh giá theo 6 tiêu chí phục vụ trực tiếp người gán: AP/Recall từng lớp, số vật thể bỏ sót, lượng hộp thừa/lệch gây công sửa, độ trễ CPU/GPU thật, thời gian con người hoàn thiện nhãn và khả năng bàn giao môi trường — chạy qua `COCOeval` chuẩn."
- *Ý chính:* Không bó buộc ở YOLO11: phân biệt kiến trúc vs weights BDD10, dùng 6 tiêu chí chọn model phục vụ gán nhãn.
- *Ghi chú trả lời (Q&A):* Nếu sử dụng checkpoint đã học trên BDD100K train, tuyệt đối không lấy ảnh từ tập đó làm test độc lập.
- *Action Cue:* Chỉ bảng 5 ứng viên detector bên trái và 6 tiêu chí chọn phục vụ gán nhãn bên phải.

### SLIDE 17: Fine-tune dữ liệu Việt Nam: Replay 70/30 có điều kiện và Top-250 (~45 giây · Phụ lục Q&A)
> "Để model thích ứng với giao thông Việt Nam dày đặc xe máy và biển báo đặc thù, nhánh VN Adaptation trộn Replay 70% BDD100K + 30% dữ liệu VN (VinaDeveS22, ZAC2020, RoadBuddy, tách riêng Drone sang OOD Test), kết hợp Active Learning Top-250.
>
> Theo phương án R2, đây là nhánh có điều kiện: chỉ chạy sau thử ngắn xác minh đủ quota Colab/GPU, không để việc train mới chặn tiến độ tích hợp công cụ cốt lõi trong 96h thực hiện."
- *Ý chính:* Thích ứng giao thông Việt Nam với Replay 70/30 có điều kiện và Active Learning Top-250 giữ BDD gốc tụt <1pt.
- *Ghi chú trả lời (Q&A):* Mọi bộ weights VN đều qua Retain Gate giữ BDD gốc không tụt quá 1 điểm và lưu đủ metadata provenance.
- *Action Cue:* Chỉ vòng lặp 4 bước Active Learning và quy tắc Replay 70/30 giữ BDD gốc tụt <1pt.

### SLIDE 18: Đóng gói lõi m31-core trên AutoCVAT, Batch CLI và mở rộng FAISS (~45 giây · ★ Pitch chính)
> "Về kiến trúc phần mềm, nhóm không xây thêm một giao diện Streamlit độc lập làm sản phẩm chính để tránh tách rời khỏi quy trình gán nhãn thật.
>
> Toàn bộ lõi `m31_core` được đóng gói theo Ports & Adapters tách riêng khỏi `server.py` để dùng chung cho 2 cửa ngõ: thứ nhất là **AutoCVAT Extension / Widget** ngay trên màn hình CVAT (hiện cảnh báo, tuyến xử lý, preview/apply/undo và log thao tác), thứ hai là **Batch CLI & Offline Eval** xử lý hàng loạt trên CPU hoặc chạy batch Colab đưa về máy. Hook FAISS Visual Mining được giữ mở cho giai đoạn sau 10/12."
- *Ý chính:* Tích hợp lõi m31_core độc lập ngoài server.py vào AutoCVAT Extension/Widget + Batch CLI, không làm web Streamlit thứ hai.
- *Ghi chú trả lời (Q&A):* Kiến trúc này giúp vừa tận dụng hạ tầng AutoCVAT 2.16 vừa test được lõi M31 độc lập bằng pytest.
- *Action Cue:* Trỏ sơ đồ Hexagonal Ports & Adapters tách `m31_core` khỏi `server.py` và cổng Widget/CLI.

### SLIDE 19: Kế hoạch 30/11 đến 10/12: 6 bước ưu tiên và cổng bàn giao R2 (~50 giây · ★ Pitch chính)
> "Với mốc bàn giao 10/12, nhóm điều chỉnh thứ tự ưu tiên gồm 6 bước thực tế:
> Bước 1: Chốt bản AutoCVAT chạy thông luồng ảnh → CVAT → export; Bước 2: Vá lỗi model identity và evaluator trước khi đo; Bước 3: Benchmark shortlist chọn detector và khóa cấu hình tối 02/12; Bước 4: Tích hợp `m31_core` tối thiểu vào Widget kịp Demo MVP 04/12 và khóa RC 07/12; Bước 5: Thu dữ liệu hiệu chuẩn & chạy Pilot 3 điều kiện ngày 09/12; và Bước 6: Tổng hợp 20 chỉ số R2 và đóng gói chạy lại sạch trên máy mới vào 10/12."
- *Ý chính:* Kế hoạch 6 bước ưu tiên mới trên AutoCVAT từ 30/11 đến 10/12 với các cổng freeze 02/12, Demo 04/12, RC 07/12 và Handover 10/12.
- *Ghi chú trả lời (Q&A):* Công xây UI thứ hai được chuyển trực tiếp sang vá lỗi nền tảng, tích hợp Widget và đo thực nghiệm Pilot.
- *Action Cue:* Đi theo 3 chặng trên dòng thời gian `04/12 → 07/12 → 10/12` và bảng I/O 6 bước ưu tiên.

### SLIDE 20: Phân công 139 giờ cho 5 thành viên, họp lúc 21h15 (~45 giây · Phụ lục Q&A)
> "Phân công R2 giữ tổng 139 giờ (gồm 96h làm việc, 10h review chéo, 17.5h họp hằng ngày 21h15 và 15.5h dự phòng). Để tăng lực cho benchmark đa detector, 3 giờ đóng gói từ Duy (còn 34h) được chuyển sang Kiên (20h), Nhật Anh 34h phụ trách lõi M31 & QC độc lập, Hùng 33h phụ trách dữ liệu & vá evaluator, Cường 18h gắn Widget AutoCVAT & tổng hợp 20 chỉ số Telemetry."
- *Ý chính:* Phân bổ R2 139h (96h thực hiện, 10h review, 17.5h họp 21h15, 15.5h dự phòng) cho 5 thành viên; chuyển 3h của Duy sang Kiên benchmark.
- *Ghi chú trả lời (Q&A):* Họp ngắn 15 phút mỗi tối 21h15 (riêng 04/12 và 10/12 họp 45 phút); thành phẩm chỉ tính Done khi qua review và có log chạy thật.
- *Action Cue:* Nêu giờ họp cố định `21h15` hằng ngày và phân bổ 139h cho 5 thành viên.

### SLIDE 21: 4 yêu cầu về dữ liệu, provenance model và kiểm chứng thực nghiệm (~40 giây · Phụ lục Q&A)
> "Nhóm khóa 4 hàng rào liêm chính khoa học trong suốt R2: chặn rò rỉ theo scene và kiểm tra nguồn gốc checkpoint trước khi test; tách tuyệt đối GT khỏi API online; chạy Pilot 3 nhánh công bằng trên cùng detector (công bố thẳng nếu số âm); và phân biệt 3 trạng thái đo có GT, ước lượng chưa nhãn và unavailable/chưa hiệu chuẩn."
- *Ý chính:* 4 hàng rào liêm chính: chống rò rỉ scene & provenance checkpoint, Zero GT online, Pilot 3 nhánh F1>=98% và không ngụy tạo trạng thái.
- *Ghi chú trả lời (Q&A):* Nếu bước nào chưa chạy qua vòng lặp CVAT thật hoặc chưa đủ Calib sẽ ghi rõ integration_pending hoặc uncalibrated.
- *Action Cue:* Khẳng định 4 hàng rào chống rò rỉ dữ liệu, provenance checkpoint và 3 trạng thái báo cáo.

### SLIDE 22: Tích hợp AutoCVAT + M31, kế hoạch 139h và 25+ tài liệu tham khảo (~40 giây · ★ Pitch chính)
> "Tổng kết lại, sản phẩm *M31 × AutoCVAT v2.16* giải quyết đúng nỗi đau thực tế tại bàn gán nhãn: dùng câu chuyện & ROI vận hành làm kim chỉ nam, tái sử dụng tối đa AutoCVAT v2.16 thay vì làm UI thừa, vá 4 lỗi evaluator trước khi đo, mở rộng lựa chọn detector theo công sửa, và chứng minh đóng góp ròng qua Pilot 3 điều kiện cùng 20 chỉ số Telemetry R2.
>
> Xin cảm ơn Mentor và hội đồng đã lắng nghe."
- *Ý chính:* Tổng kết 22 slide: câu chuyện & ROI doanh nghiệp, kiến trúc AutoCVAT + M31 Core, bằng chứng đa tầng và 25+ tài liệu tham khảo.
- *Ghi chú trả lời (Q&A):* Nhóm triển khai theo phương án R2, tận dụng AutoCVAT v2.16.0, tách m31_core và đối chiếu qua Pilot 3 điều kiện.
- *Action Cue:* Tổng kết thông điệp chính, cảm ơn Mentor & hội đồng và chuyển sang phần hỏi đáp / Demo.

---

## Bộ Câu Hỏi Phản Biện Dự Phòng (Q&A)

1. **Hỏi: Mentor hỏi — *"Con người còn không đo chuẩn được thời gian label của chính mình, lấy gì dạy máy đoán thời gian sửa?"***
   - *Đáp (Nguyễn Bá Duy / Hoàng Nhật Anh):* Nhóm bỏ việc lấy giây bấm giờ từng ảnh làm ground truth; thay bằng sai số và thao tác hình học bất biến (`B_full = N_delete + N_relabel + N_resize + 2*N_both + N_add`) khớp qua Hungarian Matching. Thời gian thực tế (`T_human = import + annotate + export + QC + rework`) chỉ đo tổng hợp ở cấp lô trong Pilot 3 điều kiện để tính `TimeSaved_human` và `IncrementalSaved`.
2. **Hỏi: Tại sao không xây giao diện Streamlit mới làm sản phẩm chính mà tích hợp vào AutoCVAT?**
   - *Đáp (Nguyễn Bá Duy / Nguyễn Đức Cường):* Trong `VINAI/autotools/AutoCVAT` đã có sẵn v2.16.0 với FastAPI server (26 routes), Chrome Extension và Widget chạy trực tiếp trên CVAT. Dựng app Streamlit thứ hai sẽ tách khỏi quy trình làm việc thật và nhân đôi công bảo trì. Tuy nhiên, nhóm vẫn tách `m31_core` thành module độc lập ngoài `server.py` để dùng chung cho API, Widget và Batch CLI.
3. **Hỏi: Đã kiểm chứng gì thực tế trên AutoCVAT hiện có và phát hiện vấn đề nào?**
   - *Đáp (Nguyễn Bá Duy / Phạm Mạnh Hùng):* Nhóm đã chạy `pytest test_qa_audit.py test_universal_autoqc.py test_golden_dataset.py` đạt **15/15 PASS**, kiểm tra báo cáo `dataset_100_final` (giảm **9,73%** sai số sau calibration trên bài toán face). Đồng thời qua kiểm tra mã nguồn `server.py`, nhóm phát hiện và tái hiện được 4 lỗi phải vá trước khi benchmark: ghép GT thiếu check cùng lớp (`:3845`, `GT pedestrian / Pred car` vẫn ra F1 100%), `map50_pct` chưa phải PR-AUC (`:3894`), `load_model` fallback ngầm về `yolo11m.pt` (`:830`), và `health_score` chưa bắt được `Silent FN`.
4. **Hỏi: Có bị bó buộc vào YOLO11 hay giới hạn 7 lớp COCO không?**
   - *Đáp (Đỗ Huy Kiên / Hoàng Nhật Anh):* Không. Cần phân biệt kiến trúc model và weights học đúng bộ nhãn BDD100K. Nhóm giữ YOLO11 làm baseline, ưu tiên thử `YOLO26n/s` và checkpoint học đúng 10 lớp BDD100K (kiểm tra rõ provenance/holdout), đối chứng `RF-DETR` khi cần. Chỉ dùng `COCO7` làm fallback nếu checkpoint 10 lớp không khả dụng, và khi đó người gán vẫn bổ sung đủ 3 lớp thiếu ở cả 3 nhánh Pilot.
5. **Hỏi: Làm sao tách bạch lợi ích của AutoCVAT sẵn có với đóng góp mới của M31?**
   - *Đáp (Hoàng Nhật Anh / Phạm Mạnh Hùng):* Dùng Pilot 3 điều kiện theo thiết kế Latin Square (`30 ảnh độc lập × 3 người = 90 sessions`): (1) `Manual`, (2) `AutoCVAT-base` (bật pre-label thô, tắt M31), (3) `AutoCVAT + M31` (giữ nguyên cùng detector/config, bật Score/Edit Burden/Route). Phần cải thiện ròng đo bằng `IncrementalSaved = 1 - T_M31 / T_base`, giữ hậu QC `F1 ≥ 98%`, và công bố thẳng kể cả khi kết quả âm.
6. **Hỏi: Tại sao chỉ gọi Teacher (`RT-DETR` / `Grounding DINO`) trên ~20% ca biên?**
   - *Đáp (Đỗ Huy Kiên / Nguyễn Bá Duy):* `Grounding DINO Swin-L` chạy 250–500+ ms/ảnh (1–4 FPS), chậm hơn YOLO trên 50 lần. Chạy detector nhẹ cho 100% ảnh rồi chỉ leo thang ~15–25% ca có cảnh báo `Domino / p10 / Canny` sang Teacher giúp phát hiện `Silent FN` mà tiết kiệm ~80% tải GPU (phục vụ nhánh mở rộng sau R2).
7. **Hỏi: Phân công 139h / 25 công việc trong R2 phân bổ ra sao?**
   - *Đáp (Nguyễn Bá Duy):* Tổng 139h gồm 96h thực hiện + 10h review + 17.5h họp + 15.5h dự phòng: Duy 34h (Lead, chuyển 3h gói sang Kiên), Nhật Anh 34h (`m31_core` + QC độc lập), Hùng 33h (Data/Evaluator/Domino), Kiên 20h (Benchmark 3 detector/Profiler/Pilot) và Cường 18h (Widget AutoCVAT/20 chỉ số Telemetry/Pilot). Họp hằng ngày lúc `21h15` và bàn giao `10/12`.
