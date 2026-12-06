# Kịch Bản Thuyết Trình Chi Tiết Kiến Trúc AutoCVAT + M31 (`v2.22.0`)

- **Slide đi kèm:** [M31_Architecture_Presentation_v2.22.html](M31_Architecture_Presentation_v2.22.html) *(Phím tắt: `←/→` hoặc `Space` chuyển slide, `F` toàn màn hình, `S` bật lời thoại ngay trên slide)*
- **Báo cáo kiến trúc đầy đủ:** [M31_Architecture_Deep_Dive_Report_v2.22.md](../reports/M31_Architecture_Deep_Dive_Report_v2.22.md)
- **Tổng thời lượng trình bày (14 slide):** **~11 – 13 phút** (mỗi slide ~45–60 giây)
- **Nguyên tắc trình bày:** Dễ hiểu cho người chưa từng biết về đề tài, đi thẳng vào kiến trúc thực tế đang chạy trong repo `v2.22.0`, và tuyệt đối **liêm chính khoa học** (chỉ nói số liệu đo thật, nói thẳng phần nào chưa chạy hoặc còn lỗi).

---

## Phân Bổ Thời Lượng 14 Slide

| Slide | Chủ đề | Thời lượng | Mục tiêu truyền đạt |
| :---: | :--- | :---: | :--- |
| **01** | Bìa & Tóm tắt 1 câu cho người mới | ~35s | Định vị M31 như "bác sĩ phân loại cấp cứu" trước bàn gán nhãn CVAT |
| **02** | Vì sao AI pre-label đôi khi làm chậm người gán? | ~55s | Giải thích trực quan *Negative Gain* & *Anchoring Bias* qua 3 ca thực tế |
| **03** | Bức tranh tổng thể 5 Tầng Kiến trúc (`v2.22.0`) | ~55s | Nguyên tắc tách lõi `m31_core` độc lập khỏi `server.py` và giao diện |
| **04** | Tầng 0 & Tầng 1: Cầu nối CVAT & 4 Hàng rào Bảo vệ | ~55s | Extension Proxy, Apply/Undo không phá hủy, Zero-GT, Fail-Closed, Privacy |
| **05** | Tầng 1 (tiếp): Detector Adapter, Ontology VN & Data Mining | ~50s | Chuẩn hóa `xyxy`/`[0,1]`, ánh xạ nhãn VN, lọc trùng & phát hiện lát cắt yếu |
| **06** | Tầng 2: Mô hình `track_a_light_linear` & Edit Burden | ~60s | Target hình học bất biến, đo đối chứng `2.615 ms` vs Track B `398.65 ms` |
| **07** | Tầng 2 (tiếp): Split Conformal C90 & Định tuyến 3 lối | ~50s | Khoảng tin cậy 90% `[B_lo, B_hi]` và cơ chế `Full / Hybrid / Manual` |
| **08** | Cải tiến gốc `v2.19`: Xử lý False Positive trên nhãn thủ công | ~60s | 4 cơ sở khoa học (CRC, ObjectLab, Flip-TTA, CL) & kết quả `FPR 100% → 0%` |
| **09** | Tầng 3: Heterogeneous Critic (4 lỗi TIDE), Video & SAM 3 | ~55s | Phá điểm mù tự chấm, Temporal `[t-2..t+2]` và SAM 3 FP16 Shared Colab |
| **10** | Tầng 4: Per-Category Quality Audit & Cohere Multi-Pass | ~55s | Điểm thực tế theo từng lớp nhãn, Smart Split XML & Cohere Reasoning trong Widget |
| **11** | Trải nghiệm thực tế: Luồng 5 bước khép kín trên CVAT | ~45s | Quét → Hover Box Inspector → 1 nút Toggle Preview → Apply/Undo → Báo cáo |
| **12** | Bằng chứng định lượng đã đo thật & Kiểm thử tự động | ~45s | Tổng hợp số liệu tái lập được + `150+ pytest`, `check_m31_panel`, RC `15/15` |
| **13** | **Liêm chính khoa học:** 4 hạn chế & khoảng trống hiện tại | ~60s | Thẳng thắn về Committee Self-Exclusion, `q` rộng, Test 300 & Pilot 90 chưa chạy |
| **14** | Lộ trình chốt 100% đề tài & Tài liệu tham khảo | ~40s | 4 bước P0/P1 rõ ràng và 7 công trình khoa học gốc |

---

## Lời Thoại Chi Tiết Từng Slide (Verbatim)

### SLIDE 01 — Mở đầu & Định vị cho người mới (~35 giây)
> "Chào Mentor và các bạn. Hôm nay nhóm A-005 trình bày kiến trúc đầy đủ và hiện trạng kiểm chứng thực tế của hệ thống **AutoCVAT + M31 bản `v2.22.0`**.
>
> Nếu có ai trong phòng chưa từng làm bài toán gán nhãn dữ liệu Thị giác Máy tính, các bạn chỉ cần hình dung M31 giống như **bác sĩ phân loại cấp cứu (Triage)** đứng ngay trước bàn làm việc của người gán nhãn trên CVAT: không cần biết trước đáp án chuẩn, M31 nhìn qua bức ảnh để đoán xem nhãn AI vẽ sẵn cần sửa ít hay nhiều, từ đó quyết định giữ tự động, lọc bớt rác hay chuyển sang vẽ tay — đồng thời kiểm định chéo bằng Critic và giải thích rõ bằng AI."

### SLIDE 02 — Bài toán thực tế: Negative Gain & Anchoring Bias (~55 giây)
> "Trong dự án xe tự hành, riêng việc con người ngồi vẽ khung chữ nhật quanh xe cộ và người đi bộ trên CVAT chiếm **50 đến 80% ngân sách**.
>
> Nhiều người nghĩ cứ cho AI vẽ sẵn (*pre-label*) rồi người sửa lại chắc chắn sẽ nhanh hơn. Nhưng thực tế có 3 tình huống rất khác nhau:
> - **Ca 1 (ban ngày rõ ràng):** AI vẽ đúng 12/14 xe, người chỉ sửa 2 khung thay vì vẽ 14 khung — rất lời, nên đi tuyến **Full-assisted**.
> - **Ca 2 (chiều tối):** AI đúng xe lớn nhưng có vài khung rác và sót xe máy góc tối — nên lọc bớt rác, đi tuyến **Hybrid-assisted**.
> - **Ca 3 (đêm mưa chói đèn):** AI sinh ra 14 khung rác/lệch viền và bỏ sót 12 xe. Người gán phải bấm xóa từng khung rác rồi vẽ bù tổng cộng 26 thao tác, **chậm hơn cả tự vẽ mới trên ảnh trắng (12 thao tác)** — hiện tượng này gọi là **Negative Gain**, kèm rủi ro tâm lý tin nhầm khung sai của AI (**Anchoring Bias**).
>
> Nhiệm vụ của M31 là dự báo chính xác tình huống nào thuộc Ca 1, Ca 2 hay Ca 3 **trước khi** người gán đụng tay vào."

### SLIDE 03 — Bức tranh 5 Tầng Kiến trúc (`v2.22.0`) (~55 giây)
> "Để giải quyết bài toán đó một cách sạch sẽ và kiểm chứng được, hệ thống hiện tại được tổ chức thành **5 tầng kiến trúc thực tế**:
> - **Tầng 0** là giao diện Extension & Widget nhúng thẳng vào CVAT cùng trang Control Hub `/hub`.
> - **Tầng 1** là cổng FastAPI kèm 4 hàng rào bảo vệ, bộ chuẩn hóa Detector Adapter, ánh xạ Ontology Việt Nam và Data Mining.
> - **Tầng 2** là lõi ước lượng không GT chạy siêu nhẹ trên CPU, bọc bởi bảo chứng thống kê Split Conformal C90 và bộ định tuyến 3 lối.
> - **Tầng 3** là hội đồng Critic khác họ mô hình, kiểm tra lật ảnh Flip-TTA, quét chuỗi video Temporal Mining và Teacher **SAM 3 FP16** chạy trên GPU Colab dùng chung.
> - **Tầng 4** là Audit toàn lô/toàn Job, đánh giá theo từng Category nhãn, tách gói XML và giải nghĩa đa lượt bằng Cohere AI.
>
> Điểm cốt lõi là toàn bộ trí tuệ M31 nằm độc lập trong gói `m31_core/`, tách khỏi giao diện và `server.py`, giúp chạy độc lập hơn 150 bài kiểm thử tự động."

### SLIDE 04 — Tầng 0 & Tầng 1: Cầu nối CVAT & 4 Hàng rào Bảo vệ (~55 giây)
> "Đi vào Tầng 0 và Tầng 1: thay vì bắt người gán mở một web ngoài rồi xuất/nhập file thủ công, Extension dùng Background Proxy kết nối an toàn giữa CVAT HTTPS và AI Server cục bộ.
>
> Ở phía thao tác người dùng, hệ thống khóa chặt nguyên tắc **không phá hủy**: bắt buộc bấm *Xem trước Overlay* trước khi mở khóa nút *Áp dụng*, chỉ tạo box mới (`action=create`) chứ không bao giờ tự xóa nhãn cũ, và nút *Hoàn tác M31* luôn giữ lại các box mà người gán đã chỉnh tay.
>
> Ở phía backend, nhóm đã vá và khóa cứng **4 hàng rào liêm chính**: chặn đệ quy mọi trường `ground_truth` trên API online (`HTTP 400`), cấm fallback model ngầm khi thiếu weights (`fail-closed`), sửa lỗi chấm sai lớp vẫn F1 100% ở evaluator cũ (`server.py:3845`), và chặn tuyệt đối việc gửi `file_name` lên Cohere."

### SLIDE 05 — Detector Adapter, Ontology Việt Nam & Data Mining (~50 giây)
> "Tại sao phải có lớp Detector Adapter ở Tầng 1? Bởi mỗi họ mô hình trả về một kiểu: confidence thang 0–100 hay 0–1, tên nhãn COCO khác với BDD10, còn dữ liệu đường phố Việt Nam lại dùng `motorbike`, `three wheeler`, `xe may`. Adapter chuẩn hóa toàn bộ về tọa độ pixel `xyxy`, thang `[0, 1]` và ánh xạ đồng nghĩa sang tập nhãn chuẩn để không báo oan Out-of-Scope.
>
> Song song đó, nhánh Data Mining giúp lọc ảnh trùng lặp liên tiếp từ camera hành trình (`embedding_dedup.py`) và khoanh vùng các lát cắt cảnh yếu (`slice_eval.py`) trước khi đổ công gán."

### SLIDE 06 — Tầng 2: Mô hình `track_a_light_linear` & Edit Burden (~60 giây)
> "Ở Tầng 2, thay vì huấn luyện ML theo số giây người gán bấm chuột — vốn rất nhiễu giữa người nhanh và người chậm — nhóm dùng mục tiêu hình học bất biến **Edit Burden (`B_full`)** từ Hungarian Matching: mỗi box thừa cần xóa, box sót cần vẽ, box lệch cần chỉnh hay sai lớp cần đổi đều tính 1 đơn vị thao tác.
>
> Khi chạy đối chứng trên CPU trên 400 ảnh Tune giữa **Track A nhẹ** (`track_a_light_linear`) và **Track B chạy Flip-TTA**: Track A đạt **Box AUROC 0.8316**, sai số hiệu chuẩn **ECE chỉ 0.0088**, **MAE 3.555** (giảm gần một nửa so với rule B1 là 6.931) và chỉ tốn **2.615 mili-giây mỗi ảnh** — nhanh hơn **152 lần** so với Track B (`398.65 ms`), trong khi độ chính xác gần như tương đương. Đây là bằng chứng thực nghiệm khẳng định thiết kế: dùng Track A trên 100% ảnh và chỉ gọi TTA/Critic chọn lọc ở ca biên."

### SLIDE 07 — Split Conformal C90 & Định tuyến 3 lối (~50 giây)
> "Một con số dự báo đơn lẻ `B_hat` chưa đủ an toàn khi gặp ảnh lạ. Vì vậy nhóm dùng **Split Conformal C90** trên tập hiệu chuẩn độc lập 300 ảnh (`Calib`) để sinh khoảng tin cậy 90% `[max(0, B_hat - q), B_hat + q]`.
>
> Bộ định tuyến 3 lối dựa trên cận trên `B_upper` và các cờ an toàn: ảnh có cận trên thấp đi **Full-assisted**; ảnh có xen lẫn box tốt và box biên đi **Hybrid-assisted** (giữ box xanh, rà nhanh box cam, lọc box đỏ); ảnh có cận trên vượt ngưỡng, 0 box hoặc thiếu metadata tự động đẩy sang **Manual** để bảo vệ người gán khỏi Negative Gain."

### SLIDE 08 — Cải tiến gốc `v2.19`: Xử lý False Positive trên nhãn thủ công (~60 giây)
> "Khi đưa hệ thống vào ảnh giao lộ Việt Nam có sẵn nhãn người vẽ tay trên CVAT, nhóm gặp một lỗi cốt lõi: nhãn người vẽ không có `confidence`, phiên bản cũ gán mặc định `0.55` rồi báo `Problem` lên **100% các box đúng**.
>
> Nhóm đã áp dụng 4 nguyên lý khoa học đã công bố — **Conformal Risk Control (ICLR 2024)**, **ObjectLab (ICML 2023)**, **Horizontal-Flip TTA (NeurIPS 2019 / ICCV 2021)** và **Confident Learning (JAIR 2021)** — để tách `box_status` thành 3 mức rạch ròi: `ok`, `unverified` (hợp lệ hình học) và `problem` (có lỗi thực sự), đồng thời chỉ bắt trùng lặp cùng lớp (`IoU >= 0.85`).
>
> Kết quả kiểm chứng trên kịch bản giao thông Việt Nam: tỷ lệ báo giả **FPR giảm từ 100.0% xuống 0.0%**, trong khi **Recall bắt box lỗi thật giữ nguyên 100% (3/3)** và Flip-TTA triệt tiêu **6/6** nhiễu đơn chiều."

### SLIDE 09 — Tầng 3: Heterogeneous Critic, Temporal Mining & SAM 3 FP16 (~55 giây)
> "Một detector không thể tự phát hiện vật thể mà chính nó bỏ sót. Vì vậy Tầng 3 sử dụng **Hội đồng Critic khác họ mô hình** kết hợp MobileSAM và **SAM 3 FP16** để phân loại 4 lỗi chuẩn TIDE: bỏ sót (*Missed*), khung rác (*Spurious*), sai lớp (*Class Conflict*) và lệch viền (*Localization*).
>
> Với dữ liệu video, **Temporal Mining** quét cửa sổ 5 frame `[t-2..t+2]` để bắt lỗi nhấp nháy, mất box giữa chừng hoặc rung tọa độ. Đặc biệt, nhóm đã đóng gói **SAM 3 FP16 Shared Team Colab Host (`v1.3.0`)**: cả nhóm dùng chung 1 GPU Colab T4/L4 tự nhận link qua Google Drive, có khóa bảo mật riêng tách khỏi git, khóa đồng bộ `_INFER_LOCK` chống OOM và hỗ trợ *Visual Exemplar* tìm vật thể hiếm bị sót."

### SLIDE 10 — Tầng 4: Per-Category Audit & Cohere Multi-Pass Reasoning (~55 giây)
> "Ở Tầng 4, hệ thống không chỉ chấm điểm từng ảnh lẻ mà còn audit toàn bộ Job CVAT hoặc file `.ZIP` và xuất bảng **Đánh giá theo từng Category nhãn** — đã sửa xong lỗi đọc nhầm khóa khiến điểm bị kẹt `50.0`, nay phản ánh đúng chất lượng từng lớp như `motorcycle 95.9 OK` hay `ignore region 56.4 HIGH_RISK`.
>
> Để QA và người gán không phải đọc JSON thô, nhóm tích hợp **Cohere Multi-Pass Reasoning** (`command-a-reasoning-08-2025` cho chế độ Chi tiết đa lượt và `command-a-03-2025` cho chế độ Ngắn gọn) chạy trực tiếp trong Widget CVAT, có tiến trình Chain-of-Thought thời gian thực và bộ render bảng Markdown GFM an toàn ở bản `v2.22.0`."

### SLIDE 11 — Trải nghiệm 5 bước khép kín trên CVAT (~45 giây)
> "Nhìn vào luồng thao tác 5 bước trên CVAT: Bước 1 bấm quét và theo dõi tiến trình CoT thời gian thực; Bước 2 rê chuột trực tiếp lên bất kỳ khung nào để mở **Box Inspector** xem ID, kích thước, điểm `p_tp` và khuyến nghị; Bước 3 bật/tắt **Xem trước Overlay** bằng 1 nút gộp gọn duy nhất trong thanh 3 nút có đủ SVG icon; Bước 4 bấm **Áp dụng** không phá hủy hoặc **Hoàn tác** tức thì; Bước 5 mở **Báo cáo tổng hợp** bất kỳ lúc nào từ Banner cố định hoặc Mascot GIF góc dưới trái và tải gói XML/CSV/HTML."

### SLIDE 12 — Bằng chứng định lượng & Kiểm thử tự động (~45 giây)
> "Mọi tuyên bố kỹ thuật của nhóm đều có bằng chứng tái lập được ngay trong repo: tách 5 tập dữ liệu không rò rỉ (`0` trùng scene/SHA-256), `track_a_light_linear` đạt `AUROC 0.8316 / ECE 0.0088 / MAE 3.555`, sửa gốc False Positive đưa `FPR` về `0.0%`, Critic trên kịch bản tiêm lỗi đạt `Class Conflict F1 78.0%` và `Localization F1 65.5%`. Về kỹ thuật phần mềm, toàn bộ **150+ unit tests pytest**, kiểm thử giao diện tự động `check_m31_panel.py`, đồng bộ `4/4` bundle và khóa RC `15/15` đều PASS 100%."

### SLIDE 13 — Liêm chính khoa học: 4 hạn chế & khoảng trống (~60 giây)
> "Tuy nhiên, để giữ đúng **liêm chính khoa học**, nhóm báo cáo thẳng 4 hạn chế và phần việc chưa hoàn thành:
> 1. **Confirmation Bias ở Committee (P0):** Ở Scenario 1A, `committee_sam` vẫn chứa `bdd10_best.pt` khi chấm pre-label cùng nguồn nên tự phủ quyết lỗi của mình — cần bật *Committee Self-Exclusion* trong `label_critic.py`.
> 2. **Bán kính Conformal `q = 7.81–8.32` còn rộng:** Làm policy T14 đẩy **85.0% ảnh Tune** sang `Manual` — an toàn tuyệt đối nhưng giảm tỷ lệ tự động hóa.
> 3. **Cỡ mẫu lớp hiếm & benchmark mở rộng:** Một số lớp trong BDD100K Tune rất ít mẫu (`motorcycle=9`, `rider=14`, `train=0`), Data Mining mới đo `N=24` ảnh và chưa có bảng benchmark định lượng SAM 3 trên toàn bộ Tune.
> 4. **Locked Test (`300` ảnh) và Human Pilot (`90` phiên) chưa chạy:** Nhóm tuyệt đối giữ khóa theo đúng kỷ luật và không điền trước bất kỳ con số `TimeSaved` nào. Tổng thể đề tài hiện đạt khoảng **76%** (riêng kỹ thuật/công cụ **~88%**, thực nghiệm chốt **~52%**)."

### SLIDE 14 — Lộ trình chốt 100% & Tài liệu tham khảo (~40 giây)
> "Để hoàn thiện nốt 24% thực nghiệm còn lại, lộ trình 4 bước rất rõ ràng: (1) Vá Committee Self-Exclusion và chạy lại Scenario 1A; (2) Chạy benchmark định lượng SAM 3 FP16 cùng Data Mining trên toàn bộ `Tune=400`; (3) Nối Selective Critic vào Batch Audit trên Top 10–20% QA Queue; và (4) Mở khóa chạy đúng 1 lần duy nhất `Locked Test 300 ảnh` kết hợp `Human Pilot 90 phiên` thiết kế cross-over để đo `TimeSaved` thực tế.
>
> Cảm ơn Mentor và các bạn đã lắng nghe — nhóm sẵn sàng trả lời mọi câu hỏi phản biện."

---

## Phụ Lục: Hỏi Xoáy – Đáp Gọn (Q&A Defense)

1. **Hỏi: Tại sao không dùng luôn SAM 3 hay VLM chạy cho 100% ảnh để vừa chính xác vừa khỏi cần `track_a_light_linear`?**
   - **Đáp:** Tốc độ và chi phí là rào cản thực tế. Đo ngay trên CPU, ngay cả Flip-TTA đã chậm **152 lần** (`398.65 ms` vs `2.615 ms`), còn SAM 3 cần GPU Colab và khóa tuần tự `_INFER_LOCK` tránh OOM. Kiến trúc 2 tầng dùng `track_a_light_linear` lọc 100% ảnh trong vài mili-giây rồi mới leo thang Critic/SAM 3 trên ~15–25% ca biên giúp tiết kiệm ~80% chi phí GPU.
2. **Hỏi: Nếu `committee_sam` bị lỗi tự-phủ-quyết ở Scenario 1A thì kết quả hiện tại có đáng tin không?**
   - **Đáp:** Chính nhờ chạy Scenario 1A độc lập mà nhóm phát hiện ra lỗ hổng kiến trúc này trước khi mở khóa `Locked Test`. Bằng chứng từ `critic_yolo11m` độc lập (đạt `80%` Spurious recall trên chính Scenario 1A) cho thấy hướng sửa *Committee Self-Exclusion* (loại `source_detector` khỏi hội đồng) là chính xác và sẽ được chạy kiểm chứng lại ngay ở P0.
3. **Hỏi: 85% ảnh Tune bị đẩy sang `Manual` thì công cụ còn tiết kiệm được bao nhiêu thời gian?**
   - **Đáp:** Đó là đánh đổi bảo thủ của Split Conformal toàn cục (`q=7.81–8.32`) để đảm bảo `0` Negative Gain. Hướng cải thiện ở bước tiếp theo là thử *Mondrian Conformal* (tách `q` theo mật độ box/độ khó cảnh) hoặc *Conformal Risk Control (CRC)* theo mức rủi ro chấp nhận được, giúp thu hẹp khoảng dự báo cho ảnh đơn giản và tăng tỷ lệ `Hybrid/Full-assisted` mà vẫn giữ bảo chứng thống kê.
4. **Hỏi: Đưa Cohere AI vào có vi phạm bảo mật dữ liệu ảnh của doanh nghiệp không?**
   - **Đáp:** Không. Trong `cohere_explain.py` và bộ test tự động (`test_hub_api_and_cvat_bridge.py`), hệ thống chặn cứng không gửi ảnh thô và không gửi `file_name` ra khỏi máy; chỉ gửi số liệu thống kê ẩn danh (`job_id`, `frame`, `object_id`, kích thước, `p_tp`, `route`).
