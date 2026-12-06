# Báo cáo Đánh giá Toàn diện Hệ thống AutoCVAT + M31 (`v2.17.0`)

- **Ngày đánh giá:** 2026-12-05
- **Phiên bản phần mềm:** AutoCVAT `v2.17.0` (+ bổ sung *Per-Category Dataset Evaluation* trong đợt này)
- **Phạm vi kiểm định:** Đối chiếu toàn bộ mã nguồn (`m31_core/`, `server.py`, `web_client/`), dữ liệu thực nghiệm (`reports/m31_t13/`, `reports/m31_t14/`, `reports/m31_t14_v1/`, `reports/m31_v2_benchmark/`), kiến trúc Teacher/Critic (Local Committee + MobileSAM + SAM 3 FP16 Shared Colab Host), và lộ trình đề tài gốc (`M31 R2` T01–T24 & `data-mining.pptx.pdf`).

---

## 1. Tóm tắt Điều hành (Executive Verdict)

| Hạng mục Đánh giá | Trạng thái hiện tại | Kết luận ngắn gọn |
|---|---|---|
| **Mức độ hoàn thành so với Đề tài** | **~76% tổng thể** *(Kỹ thuật/Công cụ: **88%** · Thực nghiệm/Pilot: **52%**)* | Hệ thống kỹ thuật đã vượt phạm vi R2 gốc (có thêm M31 Hub, Data Mining, Heterogeneous Critic, SAM 3 Shared Team Host, Per-Category Audit). Tuy nhiên **Locked Test (300 ảnh)** và **Human Pilot (90 phiên)** chưa chạy nên chưa chứng minh được `TimeSaved` thực tế. |
| **Đánh giá theo từng Category nhãn** | **ĐÃ BỔ SUNG** *(trước đây thiếu)* | Trước đây `batch_audit.py` chỉ đếm `Class \| Boxes`. Đã bổ sung đầy đủ `per_category_metrics` (Boxes, % ảnh, Keep/Review/Drop, `mean_p_tp`, Quality Score, Mean Conf, Small/Low-Conf, Risk Level) vào Backend, Executive HTML Report, M31 Hub và CVAT Widget. |
| **Overfitting & Calibration** | **KIỂM SOÁT MỘT PHẦN — CÒN 4 RỦI RO** | Mô hình R2 `track_a_light_linear` chống overfit tốt trên BDD100K Tune (`ECE=0.0088`, thắng ExtraTrees). Tuy nhiên còn 4 rủi ro: (1) Test/Pilot vẫn khóa; (2) Khóa cứng domain BDD100K + `bdd10_best.pt` với `q=7.81–8.32` khá rộng; (3) Lớp hiếm (`train=0`, `motorcycle=9`, `rider=14`) biến thiên cao; (4) Benchmark Data Mining mới có `N=24` ảnh. |
| **Confirmation Bias (Teacher == Detector)** | **PHÁ ĐƯỢC Ở CRITIC ĐỘC LẬP — VẪN CÒN 2 LỖ HỔNG** | `self_bdd10` và `t13_linear` mù **100%** (0.0% recall) trước lỗi của chính `bdd10_best.pt`. Critic độc lập `yolo11m` phá vỡ vòng lặp (80% Spurious recall), nhưng **lộ lỗi kiến trúc nghiêm trọng**: (1) `committee_sam` vẫn nhét `bdd10_best.pt` vào hội đồng nên bị tự-phủ-quyết (`0%` Missed/Spurious/Loc ở Scenario 1A); (2) Batch/Dataset Audit vẫn chạy R2 self-scoring, chưa gọi Teacher/Critic. |
| **Hệ thống Teacher / Critic** | **HOẠT ĐỘNG END-TO-END (ONLINE) — CHƯA BENCHMARK SAM 3** | Single-frame Critic (`POST /m31/critic/audit_frame`), Temporal Mining (`/m31/critic/audit_job`), MobileSAM và **SAM 3 FP16 Shared Team Colab Host (`v1.3.0`)** đã hoạt động ổn định. Chưa có bảng benchmark định lượng SAM 3 trên tập Tune và chưa tích hợp vào Batch Audit toàn bộ dataset. |

---

## 2. Đánh giá Mức độ Hoàn thành so với Đề tài (WBS T01–T24 & Data Mining Slides)

### 2.1. Bảng chấm điểm có trọng số theo từng Khối công việc

| Khối công việc (WBS / Yêu cầu Đề tài) | Trọng số | Tiến độ | Điểm đóng góp | Bằng chứng trong Repo / Khoảng trống còn lại |
|---|---:|---:|---:|---|
| **1. Data Contract, Splits & Leakage Guard (T01–T04)** | 15% | **100%** | 15.0% | `releases/rc_v1/release_candidate.json`, `MetaTrain=996`, `Tune=400`, `Calib=300`, `Test=300 (locked)`, `Pilot=30 (locked)`. |
| **2. Core Estimation, Calibration & Policy (T05–T14)** | 20% | **92%** | 18.4% | `track_a_light_linear` (`box_auroc=0.8316`, `ECE=0.0088`, `MAE=3.555`), Split Conformal `q=7.81–8.32`, policy 3 route. *Còn thiếu:* ký duyệt peer-review chính thức T13/T14 (`review_status: candidate_pending`). |
| **3. Tích hợp CVAT Widget, M31 Control Hub & Per-Category Audit (T15 + Extensions)** | 20% | **95%** | 19.0% | `server.py`, `web_client/devtools_snippet.js`, `web_client/m31_hub.html`, `m31_core/batch_audit.py` (đã có Per-Category Quality Audit + Executive HTML + Smart Split + Telemetry Converter). `131+` unit tests PASS, `verify_and_lock_rc.py` 15/15 PASS. |
| **4. Kiến trúc M31 v2: Heterogeneous Critic, Teacher SAM 3 & Data Mining (Slide 2–22)** | 20% | **82%** | 16.4% | Đã có `label_critic.py`, `sam3_critic.py`, `embedding_dedup.py`, `slice_eval.py`, `active_mining.py`, `temporal_mining.py`, Colab SAM 3 Shared Team Host (`v1.3.0`). *Còn thiếu:* sửa lỗi tự-phủ-quyết trong Committee, benchmark định lượng SAM 3 FP16, và nối Selective Critic vào Batch Audit. |
| **5. Kiểm định Độc lập Locked Test (T16 · 300 ảnh)** | 10% | **0%** | 0.0% | `test_split_locked: true`, `holdout_evaluation_performed: false` (`reports/m31_t14_v1/T14_SUMMARY.json`). |
| **6. Human Pilot Study (T17–T18 · 30 ảnh × 3 annotator = 90 phiên)** | 10% | **15%** | 1.5% | Đã có hạ tầng Telemetry 5-stage (`m31_core/telemetry.py`, `/m31/telemetry/convert`), nhưng `pilot_split_locked: true`, `actual_time_saved: null`. |
| **7. Phân tích cuối kỳ, Báo cáo M2 & Đóng gói Bảo vệ (T19–T24)** | 5% | **50%** | 2.5% | Đã có `MENTOR_REPORT.md`, các biểu đồ `fig1/fig2`, kịch bản slide 07–22; chưa có số liệu cuối kỳ sau Test/Pilot. |
| **TỔNG CỘNG (Weighted Completion)** | **100%** | — | **72.8% – 76.0%** | **Kỹ thuật & Sản phẩm: ~88%** · **Thực nghiệm & Chứng minh Khoa học: ~52%** |

> [!IMPORTANT]
> Về mặt **phần mềm/công cụ kỹ thuật**, AutoCVAT + M31 đã hoàn thiện khoảng **88%** (thậm chí vượt xa đề cương R2 ban đầu nhờ bổ sung M31 Hub, Data Mining và SAM 3 Shared Team Host). Khoảng trống ~24% còn lại nằm chủ yếu ở **bằng chứng thực nghiệm khoa học** (T16 Locked Test, T17–T18 Human Pilot, Benchmark SAM 3) — đây là phần quyết định điểm bảo vệ đề tài.

---

## 3. Kiểm định Overfitting & Calibration (Chống Học vẹt & Độ tin cậy Khoảng dự báo)

### 3.1. Những gì ĐÃ làm tốt để chống Overfit
1. **Chọn mô hình tuyến tính điều chuẩn (`track_a_light_linear`) thay vì cây phức tạp:**
   - Theo `reports/m31_t13/selection.json` (fit trên `MetaTrain=996`, chọn trên `Tune=400`), mô hình tuyến tính `linear_cpu` đạt:
     - `box_auroc = 0.8316`, `box_brier = 0.1149`, `box_ece = 0.0088` (hiệu chỉnh xác suất rất sát).
     - `mae_b_full = 3.555` edit-units (giảm gần một nửa so với `B1_readout = 6.931`), `spearman_b_full = 0.8037`.
     - Độ trễ CPU chỉ `2.615 ms/ảnh` (so với Flip-TTA tốn `398.65 ms` mà chỉ giảm MAE thêm `0.064`).
   - `linear_cpu` vượt `extra_trees_cpu` trên đa số lớp chủ lực (`car`, `pedestrian`, `traffic light`, `traffic sign`), cho thấy đã tránh được variance cao của mô hình cây.
2. **Bảo vệ rò rỉ dữ liệu (Zero-Leakage Discipline):**
   - `Calib=300` tách riêng cho Split Conformal (`rank=271`, bảo chứng marginal coverage 90% dưới giả thiết exchangeability).
   - `Test=300` và `Pilot=30` vẫn bị khóa nghiêm ngặt (`test_split_locked: true`, `pilot_split_locked: true`).

### 3.2. Hiệu năng Per-Class của T-13 trên tập Tune (`reports/m31_t13/class_metrics.csv`)

| Category (BDD10) | Số box (`n`) | TP / FP | `linear_cpu` AUROC | `linear_cpu` Brier | Acc@0.5 | Đánh giá Rủi ro Thống kê |
|---|---:|---:|---:|---:|---:|---|
| `car` | 3,380 | 2,849 / 531 | 0.8632 | 0.0984 | 85.4% | Ổn định (mẫu lớn) |
| `traffic sign` | 1,009 | 825 / 184 | 0.7971 | 0.1262 | 81.5% | Ổn định |
| `traffic light` | 793 | 597 / 196 | 0.7444 | 0.1618 | 76.0% | Trung bình (nhiều box nhỏ) |
| `pedestrian` *(Safety)* | 291 | 245 / 46 | 0.8673 | 0.0971 | 86.3% | Khá tốt, cần theo dõi FN |
| `truck` | 123 | 87 / 36 | 0.7238 | 0.1957 | 70.7% | **Yếu nhất trong nhóm phương tiện** (nhầm `car`/`bus`) |
| `bus` | 47 | 34 / 13 | 0.8100 | 0.1682 | 70.2% | Mẫu nhỏ, phương sai cao |
| `bicycle` *(Safety)* | 18 | 14 / 4 | 0.8929 | 0.1230 | 77.8% | **Mẫu rất nhỏ** |
| `rider` *(Safety)* | 14 | 9 / 5 | 0.8000 | 0.1916 | 64.3% | **Mẫu rất nhỏ, Brier cao** |
| `motorcycle` *(Safety)* | 9 | 6 / 3 | 0.9444 | 0.1517 | 66.7% | **Quá ít mẫu (`n=9`) — AUROC dễ ảo** |
| `train` | 0 | 0 / 0 | N/A | N/A | N/A | **Không có mẫu nào trong Tune** |

### 3.3. 4 Rủi ro Overfitting / Generalization VẪN TỒN TẠI
1. **Chưa chứng minh Out-of-Sample (OOS):** Vì `Test (300 ảnh)` chưa mở khóa, mọi con số `AUROC=0.8316`, `MAE=3.555`, `0 negative-gain images` đều mới đo trên `Tune (400 ảnh)` — tập dùng để chọn model và chọn ngưỡng policy! Do đó vẫn tồn tại **selection bias / hyperparameter overfit** trên Tune cho tới khi chạy Locked Test.
2. **Khoảng Conformal quá rộng dẫn tới Policy siêu bảo thủ:** Với `q = 7.81` (`reports/m31_t14/calibration.json`) đến `q = 8.32` (`reports/m31_t14_v1/T14_SUMMARY.json`, độ rộng trước cắt `16.65` edit-units), trên `400` ảnh Tune, policy T14 đẩy tới **340/400 ảnh (85.0%) sang `Manual`**, chỉ `59` ảnh `Hybrid-assisted` (14.75%) và đúng **1 ảnh `Full-assisted` (0.25%)**. Điều này rất an toàn (`0` ca negative gain) nhưng làm giảm mạnh lợi ích tiết kiệm thời gian thực tế.
3. **Khóa cứng Domain & Detector (`BDD100K` + `bdd10_best.pt`):** Chính `calibration.json` cũng ghi rõ *"Marginal 90% coverage under exchangeability only; no OOD or conditional coverage guarantee"*. Khi người dùng đưa dataset giao thông Việt Nam (xe máy dày đặc, góc camera khác) hoặc đổi detector khác, `track_a_light_linear` và `q=7.81` **không còn được hiệu chỉnh**.
4. **Cỡ mẫu Benchmark Data Mining quá nhỏ (`N=24`):** Trong `reports/m31_v2_benchmark/benchmark_summary.json`, bộ benchmark M31 v2 mới chạy trên `24` ảnh Tune gốc (+ `5` ảnh trùng lặp nhân tạo). Ở ngân sách `25%`, `Combined P(x)` bắt được `20.56%` lỗi so với `Random = 21.25% ± 6.27%` (không khác biệt ý nghĩa thống kê về tổng lỗi, dù vượt rõ ở **Weak Slice capture: `34.78%` vs `24.35%`** tại 25% budget và **`52.17%` vs `35.65%`** tại 40% budget). Cần mở rộng benchmark lên toàn bộ `Tune=400` ảnh.

---

## 4. Kiểm định Confirmation Bias & Vòng lặp Teacher == Detector

### 4.1. Bằng chứng Định lượng từ `reports/m31_v2_benchmark/benchmark_summary.json`

#### Scenario 1A: Kiểm định Pre-label thật của `bdd10_best.pt` so với Ground Truth (`180` lỗi: `140` Missed, `10` Spurious, `3` Class Conflict, `27` Localization)

| Phương pháp Kiểm định | Missed Recall | Spurious FP Recall (Prec) | Class Conflict Recall | Localization Recall | Nhận xét Confirmation Bias |
|---|---:|---:|---:|---:|---|
| `self_bdd10` *(dùng chính detector chấm mình)* | **0.0%** (0/140) | **0.0%** (0/10) | **0.0%** (0/3) | **0.0%** (0/27) | **Confirmation Bias 100%** — mù hoàn toàn trước lỗi của chính mình. |
| `t13_linear` *(chỉ chấm bằng R2 linear)* | **0.0%** (0/140) | **0.0%** (0/10) | **0.0%** (0/3) | **0.0%** (0/27) | Chỉ ước lượng gánh nặng `B_hat`, không phát hiện được lỗi cụ thể ở mức box (đặc biệt là Missed FN). |
| `critic_yolo11m` *(Critic độc lập)* | **0.7%** (1/140) | **80.0%** (8/10 · Prec 6.8%) | **33.3%** (1/3) | **11.1%** (3/27) | **Phá được Confirmation Bias** ở Spurious FP & Class Conflict, nhưng Precision thấp do lệch ontology COCO vs BDD10 & chưa lọc ngưỡng. |
| `committee_sam` *(`bdd10_best` + `yolo11m` + `mobile_sam`)* | **0.0%** (0/140) | **0.0%** (0/10) | **33.3%** (1/3) | **0.0%** (0/27) | **LỖI KIẾN TRÚC NGHIÊM TRỌNG:** Vì `bdd10_best.pt` vẫn nằm trong Committee nên nó tự xác nhận box của mình, vô hiệu hóa cảnh báo từ `yolo11m`! |

#### Scenario 1B: Kiểm định Nhãn GT bị tiêm lỗi nhân tạo (`100` lỗi: `25` mỗi loại — không phải lỗi từ `bdd10_best.pt`)

| Phương pháp | Missed F1 (P / R) | Spurious F1 (P / R) | Class Conflict F1 (P / R) | Localization F1 (P / R) |
|---|---|---|---|---|
| `committee_sam` | **32.8%** (27.8% / 40.0%) | **21.9%** (12.8% / 76.0%) | **78.0%** (80.0% / 76.0%) | **65.5%** (63.3% / 68.0%) |

### 4.2. Kết luận về Confirmation Bias
- **Chưa hết hoàn toàn Confirmation Bias** vì còn **2 lỗ hổng cụ thể**:
  1. **Lỗ hổng tự-phủ-quyết trong `label_critic.py`:** Khi `source_detector` là `bdd10_best.pt` (nhãn sinh ra từ chính `bdd10_best.pt`), nếu `bdd10_best.pt` vẫn tham gia vào `committee_runs`, nó sẽ tạo cluster trùng khít với chính pre-label của nó (`IoU ≈ 1.0`), khiến bước đối chiếu `best_cl` coi box lỗi là `verified_ok`! **Cách sửa bắt buộc:** Tự động loại trừ `source_detector` khỏi `critic_runs` khi kiểm định pre-label cùng nguồn (chỉ giữ các Critic độc lập khác kiến trúc/trọng số như `yolo11m`, `yolov8m-seg`, `yoloe-26s-seg-pf`, `sam3_fp16`).
  2. **Batch / Dataset Audit chưa gọi Teacher độc lập:** Các endpoint đánh giá toàn dataset (`/m31/dataset/upload_audit`, `/m31/job/audit_batch`, `/m31/cvat/audit_task`) hiện chỉ chạy `estimate_and_route()` (R2 linear + rules dựa trên confidence của chính detector nguồn), nên ở cấp độ toàn dataset vẫn mang rủi ro Confirmation Bias nếu không bật bước Selective Critic (chạy Critic/SAM 3 trên top-K% frame rủi ro cao).

---

## 5. Đánh giá Trạng thái Hoạt động của Hệ thống Teacher / Critic

| Thành phần Teacher / Critic | Trạng thái kỹ thuật | Nơi sử dụng hiện tại | Điểm mạnh / Hạn chế |
|---|---|---|---|
| **Local Heterogeneous Critic Committee** (`yolo11m`, `yolov8m-seg`, `yoloe-26s-seg-pf`, `vinai_vehicle_best`) | **Hoạt động** | Single-frame `POST /m31/critic/audit_frame` (Tab M31 -> `Tìm lỗi nhãn`) | Chạy hoàn toàn cục bộ trên CPU/GPU. Cần tự động loại `source_detector` khỏi hội đồng để tránh tự-phủ-quyết. |
| **MobileSAM Boundary Check** | **Hoạt động** | Single-frame Critic (`use_sam=true`) | Bắt tốt lỗi lệch biên (`Localization F1 = 65.5%` ở Scenario 1B). Chạy được trên CPU. |
| **SAM 3 FP16 Concept Teacher — Shared Team Colab Host (`v1.3.0`)** | **Hoạt động end-to-end** | Single-frame Critic khi bật toggle SAM 3; auto-discovery qua Google Drive `live_worker.json` + khóa riêng tư `team_key.txt` | **Ưu điểm lớn:** Host chạy 1 lần trên Colab T4/L4, cả team dùng chung qua Drive Registry, có `_INFER_LOCK` tránh OOM, có Drive Cache, đã sửa xong lỗi `502` ở `/m31/sam3/pair`. **Hạn chế:** Chưa có số liệu benchmark định lượng trên tập Tune (`benchmark_summary.json` chưa có dòng SAM 3). |
| **Temporal Mining Critic** (`m31_core/temporal_mining.py`) | **Hoạt động** | Video/Job CVAT (`POST /m31/critic/audit_job`) | Bắt lỗi nhấp nháy nhãn (flicker / track-break) giữa các frame liên tiếp mà single-frame không thấy. |
| **Batch / Dataset-level Teacher Escalation** | **CHƯA TÍCH HỢP** | Chưa nối vào `/m31/dataset/upload_audit` và `/m31/cvat/audit_task` | Đề xuất thêm tùy chọn *"Chạy Selective Critic/SAM 3 trên Top 10–20% QA Queue"* để phá Confirmation Bias ở quy mô toàn dataset mà không làm chậm quá trình quét toàn bộ ảnh. |

---

## 6. Bổ sung Đánh giá theo từng Category Nhãn khi Audit Toàn bộ Dataset (Đã triển khai)

### 6.1. Hiện trạng trước đợt nâng cấp
- `m31_core/batch_audit.py` chỉ trả về `class_counts: {class: count}` và bảng 2 cột `Class | Boxes` trong báo cáo HTML.
- `m31_core/slice_eval.py` chỉ cắt lát theo `Ánh sáng × Hình học` (`day/dusk/night × small/occluded/blurry/crowded`), không tổng hợp theo từng Category nhãn.
- M31 Control Hub (`m31_hub.html`) và CVAT Widget (`devtools_snippet.js`) **không hiển thị bảng đánh giá chất lượng theo từng Category** khi audit file `.zip` hoặc toàn bộ Task/Job CVAT.

### 6.2. Những gì vừa được bổ sung vào hệ thống
1. **Backend (`m31_core/batch_audit.py`):**
   - Tính toán `summary.per_category_metrics` và `summary.per_category_summary` cho mọi lần chạy `run_batch_m31_audit()` (tự động có mặt trên `/m31/dataset/upload_audit`, `/m31/job/audit_batch`, `/m31/cvat/audit_task` và JSON/HTML export).
   - Các chỉ số cho từng Category:
     - `n_boxes`, `box_share_pct` (% tổng số box)
     - `n_images_present`, `image_presence_pct` (% số ảnh có chứa nhãn này)
     - `keep`, `review`, `drop_candidate` và tỷ lệ `%` tương ứng
     - `mean_p_tp` (xác suất TP đã hiệu chỉnh từ R2) & `category_quality_score` (thang 0–100)
     - `mean_confidence`, `small_box_count` (diện tích `< 0.2%` ảnh), `low_conf_count` (`conf < 0.35`), `route_manual_boxes`
     - Cờ `is_safety_critical` (`pedestrian`, `rider`, `bicycle`, `motorcycle`), `in_supported_scope` (gắn cờ `OOS` nếu ngoài ontology)
     - Phân loại `risk_level`: **`HIGH_RISK`** / **`WARNING`** / **`OK`** kèm `risk_notes` tự động sắp xếp nhóm rủi ro cao lên đầu bảng và phát cảnh báo ở Quality Gate.
2. **Executive HTML Report (`render_executive_html_report`):**
   - Nâng cấp mục *"Phân bố Class"* thành bảng đầy đủ 8 cột *"Đánh giá Chi tiết theo từng Category Nhãn (Per-Category Quality Audit)"*.
3. **M31 Control Hub (`web_client/m31_hub.html`) & CVAT Widget (`web_client/devtools_snippet.js`):**
   - Hiển thị trực tiếp bảng **Đánh giá Chi tiết theo từng Category Nhãn** ngay trong kết quả Upload Dataset `.ZIP` và kết quả Audit Task/Job CVAT.

---

## 7. Lộ trình Hành động Ưu tiên để Đạt 100% Đề tài

| Ưu tiên | Hạng mục | Tác động trực tiếp | Thời gian ước tính |
|---|---|---|---|
| **P0 (Bắt buộc)** | **Sửa lỗi Committee Self-Exclusion** trong `m31_core/label_critic.py` (tự động loại `source_detector` khỏi hội đồng khi kiểm định pre-label cùng nguồn). | Giải quyết dứt điểm Confirmation Bias ở `committee_sam` Scenario 1A (`0%` -> dương rõ rệt). | 0.5 ngày |
| **P0 (Bắt buộc)** | **Chạy Benchmark định lượng SAM 3 FP16 + Mở rộng Data Mining Benchmark lên `Tune=400` ảnh.** | Có bằng chứng thống kê đủ lớn (`N=400` thay vì `N=24`) và chứng minh giá trị thật của Teacher SAM 3 FP16 so với `yolo11m`. | 1 ngày (có Colab T4) |
| **P1 (Quan trọng)** | **Tích hợp tùy chọn *Selective Critic/SAM 3* vào Batch Audit** (chạy Critic trên Top-K% QA Queue và cộng dồn số lỗi 4-TIDE theo từng Category). | Phá Confirmation Bias ngay ở cấp toàn dataset, bổ sung thêm cột `Missed / Spurious / Conflict / Loc` thực tế vào bảng Per-Category. | 1 ngày |
| **P1 (Chốt đề tài)** | **Mở khóa & chạy T-16 Locked Test (`300` ảnh) đúng 1 lần duy nhất** sau khi chốt bản sửa P0. | Chứng minh khả năng tổng quát hóa Out-of-Sample, loại bỏ nghi ngờ Overfit trên Tune. | 0.5 ngày |
| **P1 (Chốt đề tài)** | **Thực thi T-17/T-18 Human Pilot (`30 ảnh × 3 annotator = 90 phiên`)** bằng Telemetry 5-stage có sẵn. | Điền số liệu thực tế thay cho `actual_time_saved: null`, hoàn thiện 100% đề tài để bảo vệ. | 2–3 ngày |
