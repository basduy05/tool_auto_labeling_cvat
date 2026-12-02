# TỔNG HỢP NGHIÊN CỨU: CÁCH TIẾP CẬN M31 KHÔNG PHỤ THUỘC THAM SỐ THỜI GIAN & KIẾN TRÚC TỐI ƯU (CÁCH 8)

> **Đề tài gốc:** `M31 — Auto-Label Correction Estimator` (Catalogue mở rộng · AI-assisted Annotation · BDD100K · Mức độ: Nâng cao)  
> **Yêu cầu đầu ra gợi ý:** `Prediction quality score` + `Expected correction effort` · Chỉ số đo (`baseline → pilot`): `MAE correction time`, `time saved`  
> **Bối cảnh cập nhật:** Tiếp thu phản biện thực tế của Mentor (*bản thân con người không đo đếm chính xác và ổn định được thời gian gán từng ảnh, nên không nên lấy biến "giây cá nhân" làm nhãn huấn luyện cốt lõi cho model*), đồng thời xoay đúng trọng tâm vào **tìm ra điểm yếu của model Pre-label** và **quyết định tối ưu `Model` vs `Hybrid` vs `Manual`**.

---

## MỤC LỤC
1. [Điểm Mấu Chốt Thực Sự Của Đề Tài M31 & Giải Mã Nút Thắt "Thời Gian"](#1-điểm-mấu-chốt-thực-sự-của-đề-tài-m31--giải-mã-nút-thắt-thời-gian)
2. [Tổng Hợp 8 Phương Án Giải Quyết Không Phụ Thuộc Thời Gian (Kèm Tham Chiếu Xác Thực)](#2-tổng-hợp-8-phương-án-giải-quyết-không-phụ-thuộc-thời-gian)
3. [Phân Tích Sâu Cách 8 (Đề Xuất Tối Ưu Nhất) & Chứng Minh Ngược Từng Bước](#3-phân-tích-sâu-cách-8--chứng-minh-ngược-từng-bước)
4. [Kết Quả Của Cách 8 Chứng Minh Được Những Gì? (Và Giới Hạn Trung Thực)](#4-kết-quả-của-cách-8-chứng-minh-được-những-gì)
5. [Giá Trị Thực Tiễn: Tool Rút Ngắn Công Đoạn Nào & Lợi Ích Cho Ai?](#5-giá-trị-thực-tiễn-rút-ngắn-công-đoạn-nào--lợi-ích-cụ-thể)
6. [Đối Chiếu Với Các Công Cụ Thị Trường Gần Giống Nhất](#6-đối-chiếu-với-các-công-cụ-thị-trường-gần-giống-nhất)
7. [Danh Mục 25+ Bài Báo & Mã Nguồn Tham Chiếu Đã Xác Thực](#7-danh-mục-tài-liệu--mã-nguồn-tham-chiếu-đã-xác-thực)

---

## 1. ĐIỂM MẤU CHỐT THỰC SỰ CỦA ĐỀ TÀI M31 & GIẢI MÃ NÚT THẮT "THỜI GIAN"

### 1.1. Bản chất của M31 không phải "đồng hồ bấm giờ"
Đọc đúng dòng mô tả bài toán của đề:
> *"Ước lượng **pre-label nào cần sửa nhiều** để **quyết định dùng model hay manual**."*

Mục tiêu cốt lõi của M31 là **bài toán Chọn Lọc Tiền Nhãn (*Selective Pre-Labeling / Pre-Label Triage*)**:
- Không phải lúc nào dùng AI Pre-label cũng nhanh hơn gán tay. Trên dữ liệu đa điều kiện như **BDD100K** (đêm tối, mưa, chói đèn pha, vật nhỏ `<25px`, che khuất), khi model Pre-label chạm đúng **"điểm yếu" của nó**, nó sinh ra hàng loạt khung rác (`FP`), khung lệch viền (`Loc`), bỏ sót nhiều đối tượng (`FN`) và gây hiệu ứng tâm lý **Anchoring Bias / Omission Blindness** (người gán bị "neo" mắt vào box gợi ý tệ của máy).
- Khi tổng công sức xóa rác + chỉnh lệch + soát lỗi **lớn hơn** công vẽ mới hoàn toàn (*Negative Pre-label Gain*), việc giữ pre-label làm chậm và làm bẩn dữ liệu.
- Vì vậy, M31 đóng vai **Trạm Trọng Tài đứng ngay sau khâu sinh pre-label và trước lúc người gán mở công cụ** (lúc **chưa có đáp án thật**) để giải quyết 3 việc:
  1. **Tìm điểm yếu của model Pre-label:** Phát hiện cảnh nào / mẫu nào đang sai và sai theo kiểu gì.
  2. **Định lượng mức độ phải sửa:** Xuất đồng thời *độ sạch tương đối* (`Prediction quality score`) và *gánh nặng chỉnh sửa tuyệt đối* (`Expected correction effort`).
  3. **Ra quyết định định tuyến (`Model` vs `Manual`):** Giữ lại khi lời, bỏ đi gán tay khi nát (hoặc tách giữ phần chắc / xóa phần rác).

### 1.2. Tại sao cần tách `Prediction Quality Score` và `Expected Correction Effort`?
- **Ảnh thưa có `2` xe, AI sai `1` xe:** `Quality Score` tụt xuống `50%` (trông rất tệ), nhưng tổng lượng sửa chỉ là `1` thao tác — sửa cực nhanh, vẫn nên dùng AI.
- **Ảnh tắc đường ban đêm có `40` xe, AI đúng `32` xe:** `Quality Score` khá cao (`80%`), nhưng `8` ca sai/thiếu xen kẽ giữa `40` box đêm tối tạo ra tổng gánh nặng sửa & kiểm tra rất lớn — dễ lỗ công nếu giữ toàn bộ pre-label.

### 1.3. Cách hóa giải phản biện của anh Mentor về "Thời gian"
| Góc nhìn | Cách làm vướng phản biện *(Gắn biến thời gian cá nhân)* | Cách làm chuẩn khoa học & thực tế *(Bỏ giây ở lõi model)* |
| :--- | :--- | :--- |
| **Biến mục tiêu (`Target`) khi huấn luyện** | Bắt người gán tự bấm giờ trên CVAT lấy "số giây" dạy máy. BDD100K vốn không có nhãn thời gian; tốc độ mỗi người lệch 2–3 lần vì thói quen, mệt mỏi, AFK. | Dùng **Thao tác & Sai số Hình học thuần túy** đo trực tiếp 100% từ dữ liệu BDD100K (khớp `Pre-label` vs `GT` bằng Hungarian Matching): `N_FP`, `N_FN`, `N_loc`, `N_cls`, `IoÛ`, `Edit Count`. |
| **Cách hiểu `Expected Correction Effort`** | Dự đoán chính xác mất `bao nhiêu giây`. | Dự đoán **Gánh nặng chỉnh sửa cấu trúc** (*Edit Operations Burden / Structural Cost Index* — số thao tác cần sửa & trọng số phức tạp hình học tương đối, không gắn đơn vị giây đồng hồ). |
| **Cách đo `Baseline → Pilot`** | Ép đánh giá `MAE` theo giây dự đoán cho từng ảnh đơn lẻ. | • **Ở cấp Model (`Offline BDD100K`):** Đo `MAE` trên `Edit Count / IoÛ`, `Decision Regret`, `False Auto-Accept Rate` và tỷ lệ bắt trúng **điểm yếu model**.<br>• **Ở cấp `Pilot` (`A/B Batch`):** Đo **tổng thời gian thực tế hoàn thành cả một lô ảnh** giữa nhánh có AI Cách 8 lọc bỏ ca nát vs nhánh dùng bừa 100% Pre-label hoặc 100% Manual — đo **`Time Saved` ở cấp hệ thống** mà không ép AI đoán giờ tay từng người. |

---

## 2. TỔNG HỢP 8 PHƯƠNG ÁN GIẢI QUYẾT KHÔNG PHỤC THUỘC THỜI GIAN

### Bảng so sánh 8 cách tiếp cận

| STT | Phương án | Cơ chế cốt lõi (Không dùng thời gian) | Khả năng tìm điểm yếu model | Chi phí vận hành | Đánh giá |
| :---: | :--- | :--- | :--- | :--- | :---: |
| **1** | **Tự đối chiếu TTA + AutoQC** | So độ rung khung qua Flip/Scale + phân vị thấp + AutoQC + Canny vùng tối | Trung bình *(dễ mù nếu model sót cả 2 lượt TTA)* | Rất nhẹ (`<10ms`) | ⭐⭐⭐ |
| **2** | **Thẩm định từng Box (`MetaDetect`)** | Meta-Classifier đoán `P(TP\|box)` + Meta-Regressor đoán `IoÛ(box)` từ đặc trưng proposal | Mạnh về FP & lệch biên (`Loc`), mở khóa lọc từng box | Nhẹ (`~10–15ms`) | ⭐⭐⭐⭐ |
| **3** | **Bất đồng Đa Kiến Trúc / Teacher** | Đối chiếu trực tiếp `Student (YOLO)` với `Transformer (RT-DETR)` / `Open-Vocab (Grounding DINO / SAM 2)` | **Rất mạnh** *(chỉ thẳng mặt lỗi bỏ sót `Silent FN`)* | Tốn GPU nếu chạy 100% dữ liệu | ⭐⭐⭐⭐ |
| **4** | **Khám Lát Cắt Yếu & AutoEval (`Domino + ATC`)** | Gom cụm CLIP/DINOv2 phát hiện các lát cắt cảnh sụt mạnh + ước lượng `mAP̂` không nhãn | **Xuất sắc** ở cấp bối cảnh / ngoài phân phối OOD | Trung bình | ⭐⭐⭐⭐ |
| **5** | **Phân rã `TIDE` + Bất Định + `Conformal`** | Tách 6 loại lỗi (`Cls`, `Loc`, `Both`, `Dupe`, `Bkg`, `Miss`) + phương sai bbox + khoảng bảo chứng 90% | Tốt & giải thích minh bạch cơ chế lỗi | Nhẹ–Trung bình | ⭐⭐⭐⭐ |
| **6** | **Học Quyết Định Trực Tiếp (`Learning to Defer`)** | Tối ưu thẳng hàm quyết định `P(Model hơn Manual)` dựa trên lợi ích ròng hình học | Gián tiếp *(tối ưu trực tiếp bài toán chọn luồng)* | Nhẹ khi suy luận | ⭐⭐⭐⭐ |
| **7** | **`ObjectLab` + Active Learning Phi Thời Gian** | Chấm lỗi nhãn + bất ổn định vị (`LT/C`, `MI-AOD`), nạp ca yếu vào Fine-tune + `SAHI` | Tốt cho chu trình tự vá lỗi qua các vòng | Trung bình | ⭐⭐⭐⭐ |
| **8** | **Kiến trúc Hợp Nhất 3 Tầng *(Đề xuất Tối Ưu Nhất)*** | **Tầng 1 (Domino Slice) + Tầng 2 (MetaDetect & Teacher Chọn Lọc + TIDE/Conformal) + Tầng 3 (L2D 3 Lối + AL)** | **Toàn diện nhất** *(cấp Box · cấp Ảnh · cấp Lát cắt)* | Cân bằng nhờ leo thang chọn lọc | **⭐⭐⭐⭐⭐** |

---

## 3. PHÂN TÍCH SÂU CÁCH 8 & CHỨNG MINH NGƯỢC TỪNG BƯỚC

### 3.1. Kiến trúc tổng thể 3 tầng của Cách 8
1. **Tầng 1 — Tiền kiểm Bối cảnh & Lát cắt Điểm Yếu (`Domino / DINOv2 Slice Audit` + `ATC`):**
   - Quét bộ ảnh BDD100K chưa gán bằng embedding (`CLIP`/`DINOv2`) + thuộc tính ánh sáng/thời tiết/độ mờ/tỷ lệ vật nhỏ `<25px`. Tự động vạch mặt các cụm cảnh model hay suy sụp (*Failure Slices*).
2. **Tầng 2 — Chẩn đoán Không Cần GT & Không Dùng Giây (`MetaDetect + Selective Teacher Disagreement + TIDE/Conformal`):**
   - **Tầng 2A (Đường nhẹ 100% ảnh):** Tính đặc trưng `MetaDetect` từng box (`P(TP|box)`, `IoÛ(box)`), tín hiệu TTA/AutoQC, và đầu ra phân rã lỗi chuẩn `TIDE` (`N̂_FP`, `N̂_loc`, `N̂_FN`, `N̂_cls`) + khoảng bất định `Split Conformal Prediction 90%`.
   - **Tầng 2B (Leo thang có chọn lọc ~15–25% ca biên):** Chỉ khi độ bất định `Conformal` phình rộng hoặc ảnh rơi vào lát cắt yếu mới gọi mô hình khác họ (`RT-DETR` / `Grounding DINO`) đối chứng chéo để bắt lỗi bỏ sót `Silent FN`.
3. **Tầng 3 — Bộ Định Tuyến Quyết Định 3 Lối (`Learning-to-Defer` + `Partial Hybrid` + `Active Feedback`):**
   - **Luồng A (`Use Model Full`):** `Quality Score` cao, `Edit Effort` thấp, biên `Conformal` hẹp ➜ Giữ pre-label.
   - **Luồng B (`Partial Hybrid — Dùng Một Nửa`):** Ảnh chứa đồng thời các box Xanh rất chắc (`P(TP|box)` cao) lẫn các box Đỏ rác (`P(FP)` cao) hoặc vùng nghi thiếu ➜ **AI tự động xóa sẵn các box Đỏ trước khi hiển thị**, giữ box Xanh sạch và khoanh vùng cảnh báo nơi nghi sót (theo Teacher/Canny).
   - **Luồng C (`Reject to Manual`):** Lỗi & bất đồng vượt ngưỡng `Learning to Defer` ➜ **Xóa trắng pre-label trả về vẽ tay hoàn toàn** để chặn đứng *Anchoring Bias*, đồng thời đẩy thẳng nhóm ảnh này vào vòng **Active Learning** (`LT/C` / `SAHI` / Fine-tune) để vá chính điểm yếu của model.

### 3.2. Chứng minh ngược (*Backward Goal-to-Mechanism Proof*)
Đi ngược từ từng vấn đề cốt lõi của M31 để chứng minh **không thành phần nào trong Cách 8 bị thừa — cắt bỏ bất kỳ tầng nào cũng tạo lỗ hổng**:

1. **Vấn đề 1:** *Không có GT lẫn đồng hồ bấm giờ, dựa vào đâu tin máy chấm đúng box sai và chất lượng ảnh?*  
   ⬅ Giải bằng **Tầng 2A (`MetaDetect` + `TIDE`)**. Bài báo *MetaDetect* ([arXiv:2010.01695](https://arxiv.org/abs/2010.01695)) chứng minh trên KITTI/VOC/COCO chỉ từ các đặc trưng proposal hậu kiểm đã đạt **AUROC tới `99.93%`** (phân loại `TP vs FP`) và **`R²` tới `91.78%`** (hồi quy `IoÛ` không cần GT). *Nếu bỏ bước này:* Quay về `mean(confidence)` thô dễ bị ảo giác tự tin.
2. **Vấn đề 2:** *Tại sao `MetaDetect` hay `TTA` đứng một mình vẫn sập trước ảnh tối BDD100K?*  
   ⬅ Giải bằng **Tầng 2B (`Cross-Architecture Disagreement`)**. `MetaDetect` chỉ kiểm tra được *các box đã được vẽ ra*. Nếu trên ảnh ban đêm có `10` xe mà model chính chỉ vẽ được `2` xe (cả ảnh gốc lẫn TTA đều sót `8` xe), `MetaDetect` sẽ đánh giá nhầm `100% hoàn hảo`! Phải có đối chiếu với kiến trúc khác họ (`RT-DETR` / `Grounding DINO`) mới lôi ra được điểm mù **`Silent FN`**.
3. **Vấn đề 3:** *Tại sao không chạy `Grounding DINO` lên 100% ảnh BDD100K cho nhanh gọn?*  
   ⬅ Chứng minh bằng bài toán chi phí hệ thống: Trong khi `YOLO` chạy đạt **`50–200+ FPS` (`~5–15ms/ảnh`)** và `RT-DETR` đạt **`70–115+ FPS` (`~9–14ms`)**, thì `Grounding DINO Swin-L` chỉ chạy khoảng **`1–4 FPS` (`250–500+ ms/ảnh`)** (chậm hơn 20–100 lần!). Cơ chế **Selective Escalation** ở Tầng 2 giúp lấy chất lượng bắt lỗi tiệm cận Teacher nặng trong khi **tiết kiệm phần lớn chi phí GPU và thời gian suy luận**.
4. **Vấn đề 4:** *Tại sao cần Tầng 1 (`Slice Audit` + `Conformal`)?*  
   ⬅ Để đạt đúng mục tiêu **tìm ra điểm yếu model ở cấp bối cảnh** (*ban đêm, mưa, `<25px`, OOD*) chứ không chỉ chấm từng tấm rời rạc, và giúp hệ thống tự biết thu mình đẩy về `Manual` khi gặp ảnh ngoài phân phối.
5. **Vấn đề 5:** *Tại sao dùng `Learning to Defer` + `Partial Hybrid` ở Tầng 3 thay vì cắt nhị phân `100% Model vs 100% Manual`?*  
   ⬅ Nghiên cứu *Learning to Defer* ([arXiv:2006.01862](https://arxiv.org/abs/2006.01862)) chứng minh tối ưu thẳng cân bằng năng lực AI–Người giúp vượt biên `Accuracy–Coverage` của các bộ lọc confidence đơn lẻ (`~1.01%–1.94%`). Thêm lối giữa `Partial Hybrid` giải quyết được hàng loạt ảnh giao lộ có xe ô tô dễ bên cạnh xe máy khó — tránh lãng phí phải vẽ lại toàn bộ.

### 3.3. Cách triển khai 2 Nấc tránh quá tải (MVP ➜ Full Nâng Cao)
- **Nấc 1 (Core MVP chạy thông suốt nhanh):** Phân lát cắt theo metadata có sẵn của BDD100K (`weather/timeofday/<25px`) + `LightGBM` trên đặc trưng `MetaDetect` & `TTA` + đối chứng gọn với `RT-DETR-L` (`~8–9ms`) ở ca biên + `Router 3 lối`.
- **Nấc 2 (Mở rộng hoàn thiện mức Nâng cao):** Bổ sung `Domino/DINOv2` tự khám lát cắt ẩn, tách đủ 4 đầu lỗi `TIDE`, bọc `Split Conformal 90%`, `Learning-to-Defer Surrogate Loss` và vòng `Active Learning` Fine-Tune vá model.

---

## 4. KẾT QUẢ CỦA CÁCH 8 CHỨNG MINH ĐƯỢC NHỮNG GÌ?

1. **Chứng minh Bản Đồ Điểm Yếu Định Lượng của Model Pre-Label:** Chỉ rõ model sụt bao nhiêu điểm ở lát cắt nào (*đêm/mưa/vật nhỏ*) và hỏng do cơ chế nào (*đẻ rác `FP`, lệch viền `Loc`, hay bỏ sót `FN`*) ngay cả khi chưa có GT trên lô ảnh mới.
2. **Chứng minh Đánh Giá Đúng Hơn `Confidence` Truyền Thống:** Đạt `MAE Edit Count` và `IoÛ RMSE` thấp hơn, xếp hạng ảnh tệ (`Spearman ρ` / `Precision@K`) cao hơn, hiệu chuẩn tốt hơn (`ECE` thấp), và biên `Conformal` tự nới khi gặp OOD.
3. **Chứng minh Giá Trị Của Chọn Lọc (`Selective Routing`):**
   - So với giữ **100% Pre-label**: Chặn đứng các ca gây *Negative Gain / Anchoring Bias*, giữ tỷ lệ lọt lỗi nguy hiểm ở mức cực thấp trên các lớp an toàn.
   - So với **100% Manual**: Bảo toàn được tỷ lệ lớn các box/ảnh chuẩn xác, tiết kiệm công vẽ lại không cần thiết.
4. **Chứng minh Tiết Kiệm Công Thực Tế Ở Cấp Hệ Thống (`Batch Pilot A/B`):** Chứng minh cả nhóm hoàn thành cùng một lô BDD100K nhanh hơn (`Batch Time Saved`) và giảm tỷ lệ làm lại (`Rework Rate`) nhờ cắt rác trước khi mở tool — không phụ thuộc vào phỏng đoán giây từng cá nhân.
5. **Chứng minh Khả Năng Tự Vá Điểm Yếu (`Closed-Loop Improvement`):** Đưa chính tập ca bị `Reject to Manual` đi gán chuẩn và Fine-tune giúp hiệu năng trên lát cắt yếu tăng nhanh hơn lấy mẫu ngẫu nhiên trên cùng ngân sách gán.
6. **Chứng minh Chi Phí Tính Toán Khả Thi:** Chứng minh cơ chế leo thang chọn lọc đạt năng lực bắt lỗi tiệm cận Teacher nặng với chi phí GPU/điện năng chỉ bằng một phần nhỏ.

> **Ranh giới trung thực (cần nêu rõ trước Mentor):** Cách 8 *không* giả vờ đo được tốc độ gõ phím chính xác tới từng giây của từng cá nhân trên 1 bức ảnh đơn lẻ; và nếu gặp ca cực đoan nơi cả Student, Teacher lẫn cạnh ảnh đều mù hoàn toàn (sương mù trắng xóa, `<10px`), hệ thống dùng cờ `OOD/Conformal` để đẩy an toàn về con người kiểm tra.

---

## 5. GIÁ TRỊ THỰC TIỄN: RÚT NGẮN CÔNG ĐOẠN NÀO & LỢI ÍCH CỤ THỂ

### 5.1. Rút ngắn trực tiếp 5 công đoạn trong dây chuyền gán nhãn
1. **Khâu sàng lọc & chia lô đầu vào:** Rút ngắn thời gian dò lô ảnh hỏng nhờ Tầng 1 phân cụm sẵn cảnh sạch vs cảnh nát trước khi giao việc.
2. **Khâu chạy AI sinh Pre-label:** Tránh phải đốt GPU chạy model `1–4 FPS` trên 100% ảnh mà vẫn bắt được lỗi thiếu bằng cơ chế chỉ leo thang ca biên.
3. **Khâu ngồi sửa trên Canvas (`CVAT`) *(Tiết kiệm mạnh nhất)*:** Triệt tiêu công đoạn ngồi bấm `Delete` hàng loạt box rác `P(FP)` cao ở chế độ *Dùng Một Nửa*; xóa trắng sẵn các ảnh quá nát để người vẽ mới ngay không phải vừa xóa rác vừa dính *Anchoring Bias*.
4. **Khâu kiểm duyệt chất lượng (`QC / Review`):** Reviewer bỏ qua hoặc lướt nhanh nhóm an toàn, dồn `100%` công sức rà soát đúng các ca có độ bất định cao hoặc có cờ lớp an toàn (`người đi bộ, xe máy, biển báo`).
5. **Khâu tìm nguyên nhân vá model:** Không phải chọn mẫu ngẫu nhiên hay đoán mò nguyên nhân model yếu trước khi đưa đi Fine-tune vòng tiếp theo.

### 5.2. Lợi ích theo 4 vai trò thực tế
- **Annotator:** Đỡ ức chế dọn rác pre-label hỏng, không bị phân tâm bởi box gợi ý sai, chỉ vẽ bù đúng điểm mù ở chế độ một nửa.
- **QA / Reviewer:** Soát lỗi trúng đích theo xếp hạng rủi ro, giảm tỷ lệ trả lô hàng làm lại (`Rework`).
- **ML / Data Engineer:** Có công cụ "chụp X-quang model" (`TIDE` + `Domino`) trước khi gán xong dữ liệu + thu thập được bộ mẫu `Manual` tinh túy nhất để nâng cấp model.
- **Team Lead:** Đứng vững trước phản biện học thuật (không dùng biến thời gian cá nhân thiếu căn cứ), chứng minh hiệu quả thật ở cấp lô Pilot và dùng lại được cho nhiều dataset/model về sau.

---

## 6. ĐỐI CHIẾU VỚI CÁC CÔNG CỤ THỊ TRƯỜNG GẦN GIỐNG NHẤT

Thị trường hiện có nhiều công cụ làm được từng phần rời rạc nhưng bị đứt gãy làm 3 mảnh; **Cách 8 đứng đúng vào khe hở nối trước cổng CVAT**:

| Công cụ / Nền tảng | Điểm giống & Điểm mạnh của họ | Điểm yếu / Khoảng trống so với Cách 8 |
| :--- | :--- | :--- |
| **Encord Active** ([GitHub](https://github.com/encord-team/encord-active)) | Rất mạnh về khám dữ liệu, soi mờ/trùng, tìm lát cắt lỗi (`Collections`) & dashboard trực quan. | Chưa có bộ định tuyến tự động 3 lối trước CVAT (đặc biệt là tự xóa box `P(FP)` cao hoặc xóa trắng chống *Anchoring Bias*); dễ lệch metric khi trộn pre-label nếu không cấu hình script SDK riêng. |
| **Cleanlab `ObjectLab`** ([GitHub](https://github.com/cleanlab/cleanlab) · [arXiv:2309.00832](https://arxiv.org/abs/2309.00832)) | Cực gọn nhẹ để kiểm toán bộ dataset **đã có nhãn người gán sẵn** (`find_label_issues`). | Cơ chế gốc cần nhãn sẵn có + cross-validation nên không tối ưu cho bài toán chọn `Model vs Manual` *trước khi người gán*; cảnh che khuất khó dễ lọt lỗi nếu không đối chứng đa kiến trúc Teacher. |
| **Lightly (`LightlyStudio` / `LightlyTrain`)** ([GitHub](https://github.com/lightly-ai/lightly-studio)) | Cực mạnh ở **chọn mẫu trước khi gán** bằng Self-Supervised Learning Embeddings từ dữ liệu khổng lồ chưa nhãn. | Thiên về embedding toàn ảnh nên dễ lọt vật nhỏ `<25px`; nặng hạ tầng trích xuất embedding; không làm `MetaDetect`/`TIDE` từng box để dọn rác giúp người sửa trên CVAT. |
| **Kolena & Voxel51 FiftyOne** ([Kolena](https://github.com/kolenaIO/kolena) · [FiftyOne](https://github.com/voxel51/fiftyone)) | UI khám phá cụm CLIP embedding (`hardness`, `mistakenness`) và test hồi quy mô hình rất trưởng thành. | Đóng vai nền tảng đánh giá hậu kiểm (chủ yếu dùng khi đã có GT test); không đóng vai trạm tiền kiểm định tuyến `Full / Hybrid / Manual` trước lúc gán nhãn. |
| **Labelbox MAL · V7 Darwin (`AI Review`) · CVAT** | Canvas vẽ hàng đầu, quản lý đội ngũ doanh nghiệp; V7 có `AI Review` kiểm tra logic nhãn sau gán bằng ngôn ngữ tự nhiên. | Thụ động khi đổ pre-label (ví dụ Labelbox MAL vẫn bắt người mở từng row lên bấm *Submit*, tự code Webhook mới route được; V7 AI Review chạy ở bước kiểm soát sau/trong lúc gán); SaaS đắt đỏ, còn CVAT OSS lại thiếu trí thông minh lọc pre-label. |

**Điểm khác biệt cốt lõi của Cách 8:** Không đi cạnh tranh làm lại một trình vẽ như CVAT hay hệ thống test như Kolena, mà làm **"Bộ Não Tiền Kiểm & Định Tuyến Nhẹ"** đứng ngay trước CVAT — giải đúng bài toán còn bỏ ngỏ giữa khâu *tạo pre-label thô* và khâu *con người mở công cụ gán*.

---

## 7. DANH MỤC TÀI LIỆU & MÃ NGUỒN THAM CHIẾU ĐÃ XÁC THỰC

### A. Định lượng chất lượng Box, Bất định & Sai số Hình học (Không cần GT & Không thời gian)
1. **MetaDetect:** Schubert, M., Kahl, K., & Rottmann, M. *"MetaDetect: Uncertainty Quantification and Prediction Quality Estimates for Object Detection"*. [arXiv:2010.01695](https://arxiv.org/abs/2010.01695) · [GitHub schubertm/MetaDetect](https://github.com/schubertm/MetaDetect)
2. **TIDE:** Bolya, D., Foley, S., Hays, J., & Hoffman, J. *"TIDE: A General Toolbox for Identifying Object Detection Errors"* (**ECCV 2020**). [arXiv:2008.08115](https://arxiv.org/abs/2008.08115) · [GitHub dbolya/tide](https://github.com/dbolya/tide)
3. **Detector Diagnostics:** Hoiem, D., Chodpathumwan, Y., & Dai, Q. *"Diagnosing Error in Object Detectors"* (**ECCV 2012**). [Springer DOI 10.1007/978-3-642-33712-3_25](https://doi.org/10.1007/978-3-642-33712-3_25) · [UIUC Project Page](http://vision.cs.uiuc.edu/detectors_diagnostics/)
4. **Gaussian YOLOv3:** Choi, J. et al. *"Gaussian YOLOv3: An Accurate and Fast Object Detector Using Localization Uncertainty for Autonomous Driving"* (**ICCV 2019**). [arXiv:1904.04620](https://arxiv.org/abs/1904.04620)
5. **Dropout Sampling:** Miller, D. et al. *"Dropout Sampling for Robust Object Detection in Open-Set Conditions"* (**ICRA 2018**). [arXiv:1710.06677](https://arxiv.org/abs/1710.06677)
6. **BayesOD:** Harakeh, A. et al. *"BayesOD: A Bayesian Approach for Uncertainty Estimation in Deep Object Detectors"* (**ICRA 2020**). [arXiv:1903.03838](https://arxiv.org/abs/1903.03838)
7. **PDQ Metric:** Hall, D. et al. *"Probabilistic Object Detection: Definition and Evaluation"* (**WACV 2020**). [arXiv:1811.10800](https://arxiv.org/abs/1811.10800)
8. **Conformal Object Detection:** Andéol, L., Fel, T., de Grancey, F., & Mossina, L. *"Confident Object Detection via Conformal Prediction and Conformal Risk Control"* (2023). [arXiv:2304.06052](https://arxiv.org/abs/2304.06052)

### B. Khám phá Lát cắt Điểm Yếu, OOD & AutoEval Không Nhãn
9. **Domino:** Eyuboglu, S. et al. *"Domino: Discovering Systematic Errors with Cross-Modal Embeddings"* (**ICLR 2022**). [arXiv:2203.14960](https://arxiv.org/abs/2203.14960) · [GitHub HazyResearch/domino](https://github.com/HazyResearch/domino)
10. **The Spotlight:** d'Eon, G. et al. *"The Spotlight: A General Method for Discovering Systematic Errors in Deep Learning Models"* (**FAccT 2022**). [arXiv:2107.00758](https://arxiv.org/abs/2107.00758)
11. **Agreement-on-the-Line:** Baek, C. et al. *"Agreement-on-the-Line: Predicting the Performance of Neural Networks under Distribution Shift"* (**NeurIPS 2022**). [arXiv:2206.13089](https://arxiv.org/abs/2206.13089)
12. **ATC (Unlabeled OOD):** Garg, S. et al. *"Leveraging Unlabeled Data to Predict Out-of-Distribution Performance"* (**ICLR 2022**). [arXiv:2201.04234](https://arxiv.org/abs/2201.04234)
13. **AutoEval:** Deng, W., & Zheng, L. *"Are Labels Always Necessary for Classifier Accuracy Evaluation?"* (**CVPR 2021**). [arXiv:2007.02915](https://arxiv.org/abs/2007.02915)
14. **VOS (Outlier Synthesis):** Du, X. et al. *"VOS: Learning What You Don't Know by Virtual Outlier Synthesis"* (**ICLR 2022**). [arXiv:2202.01197](https://arxiv.org/abs/2202.01197)
15. **DINOv2 Embeddings:** Oquab, M. et al. *"DINOv2: Learning Robust Visual Features without Supervision"* (2023). [arXiv:2304.07193](https://arxiv.org/abs/2304.07193)

### C. Định Tuyến Quyết Định (`Model vs Manual`), Confident Learning & Active Learning
16. **Learning to Defer (L2D):** Mozannar, H., & Sontag, D. *"Consistent Estimators for Learning to Defer to an Expert"* (**ICML 2020**). [arXiv:2006.01862](https://arxiv.org/abs/2006.01862) · [GitHub clinicalml/human_ai_deferral](https://github.com/clinicalml/human_ai_deferral)
17. **Two-Stage L2D (Multi-Task / Object Detection):** *"A Two-Stage Learning-to-Defer Approach for Multi-Task Learning"* (2024). [arXiv:2410.15729](https://arxiv.org/abs/2410.15729)
18. **Selective Classification:** Geifman, Y., & El-Yaniv, R. *"Selective Classification for Deep Neural Networks"* (**NeurIPS 2017**). [arXiv:1705.08500](https://arxiv.org/abs/1705.08500)
19. **Confident Learning & ObjectLab:** Northcutt, C. et al. (**JAIR 2021**) [arXiv:1911.00068](https://arxiv.org/abs/1911.00068) · Tkachenko, U. et al. (**ICML DMLR 2023**) [arXiv:2309.00832](https://arxiv.org/abs/2309.00832) · [GitHub cleanlab/cleanlab](https://github.com/cleanlab/cleanlab)
20. **Object Detection Active Learning:**
    - **LT/C:** Kao, C.-C. et al. (*ACCV 2018*) — [arXiv:1801.05124](https://arxiv.org/abs/1801.05124)
    - **CDAL:** Agarwal, S. et al. (*ECCV 2020*) — [arXiv:2008.05723](https://arxiv.org/abs/2008.05723)
    - **MI-AOD:** Yuan, T. et al. (*CVPR 2021*) — [arXiv:2104.02324](https://arxiv.org/abs/2104.02324)
    - **Non-Redundant Sampling:** [arXiv:2307.08414](https://arxiv.org/abs/2307.08414)
    - **Portable Active Learning:** [arXiv:2605.10349](https://arxiv.org/abs/2605.10349)

### D. Mô hình Teacher, Hỗ trợ Vật Nhỏ & Dữ liệu Nền
21. **Grounding DINO:** Liu, S. et al. [arXiv:2303.05499](https://arxiv.org/abs/2303.05499)
22. **SAM 2:** Ravi, N. et al. [arXiv:2408.00714](https://arxiv.org/abs/2408.00714) · [GitHub facebookresearch/segment-anything-2](https://github.com/facebookresearch/segment-anything-2)
23. **Weighted Boxes Fusion (WBF):** Solovyev, R. et al. (**IVC 2021**) — [arXiv:1910.13302](https://arxiv.org/abs/1910.13302) · [GitHub ZFTurbo/Weighted-Boxes-Fusion](https://github.com/ZFTurbo/Weighted-Boxes-Fusion)
24. **SAHI (Small Object Slicing):** Akyon, F. C. et al. (**ICIP 2022**) — [arXiv:2202.06934](https://arxiv.org/abs/2202.06934) · [GitHub obss/sahi](https://github.com/obss/sahi)
25. **BDD100K Dataset:** Yu, F. et al. (**CVPR 2020**) — [arXiv:1805.04687](https://arxiv.org/abs/1805.04687) · [bdd-data.berkeley.edu](https://bdd-data.berkeley.edu/)
26. **Công cụ OSS liên quan khác:** [Encord Active](https://github.com/encord-team/encord-active) · [Voxel51 FiftyOne](https://github.com/voxel51/fiftyone) · [Lightly](https://github.com/lightly-ai/lightly) / [LightlyStudio](https://github.com/lightly-ai/lightly-studio) · [Kolena](https://github.com/kolenaIO/kolena) · [Ultralytics](https://github.com/ultralytics/ultralytics)
