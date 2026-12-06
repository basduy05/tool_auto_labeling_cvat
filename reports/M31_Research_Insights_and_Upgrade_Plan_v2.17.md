# Báo cáo Nghiên cứu Chuyên sâu & Kế hoạch Cải tiến Hệ thống AutoCVAT + M31 (`v2.17.0`)

- **Ngày lập báo cáo:** 2026-12-05
- **Cơ sở đối chiếu:** [M31_System_Evaluation_Report_v2.17.md](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/reports/M31_System_Evaluation_Report_v2.17.md) + kiểm định trực tiếp các thuật toán cốt lõi trong [conformal.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/conformal.py), [label_critic.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/label_critic.py), [router_rules.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/router_rules.py), [mining_queue.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/mining_queue.py), [batch_audit.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/batch_audit.py) và [slice_eval.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/slice_eval.py).
- **Mục tiêu:** Rút trích **5 Insight khoa học có độ đòn bẩy cao nhất** từ 8 công trình nghiên cứu hàng đầu (NeurIPS, ICLR, CVPR, ECCV, JASA, ICML DMLR, CHI) để giải quyết tận gốc 5 điểm nghẽn đang giới hạn hiệu năng thực tế và tính thuyết phục học thuật của AutoCVAT + M31.

---

## 1. Bản đồ Ánh xạ Điểm nghẽn Hệ thống <-> Giải pháp Khoa học

```mermaid
flowchart LR
    B1["Điểm nghẽn 1: Confirmation Bias\ncommittee_sam 0% ở 1A\nyolo11m Prec 6.8%"] --> S1["Insight 1: Strict Self-Exclusion\n+ WBF (Solovyev 2021)\n+ ObjectLab Soft Score (2023)\n+ TIDE dAP (Bolya ECCV 2020)"]
    B2["Điểm nghẽn 2: Fixed q=7.81-8.32\n85% Tune bị đẩy Manual\nchỉ 0.25% Full-assisted"] --> S2["Insight 2: Locally-Weighted\nConformal (Lei JASA 2018)\n+ CQR (Romano NeurIPS 2019)\n+ Conformal Risk Control (ICLR 2024)"]
    B3["Điểm nghẽn 3: Mining P(x)\nbị nghịch lý mẫu số C(x)\nchỉ ngang Random (N=24)"] --> S3["Insight 3: PPAL Difficulty-Calibrated\nUncertainty (CVPR 2023)\n+ Fix C(x) Denominator\n+ Domino Slice Discovery (ICLR 2022)"]
    B4["Điểm nghẽn 4: Batch Audit\nchưa gọi Teacher/SAM 3\nvà rủi ro Anchoring Bias"] --> S4["Insight 4: 2-Stage Selective\nCritic Funnel trong Batch Audit\n+ CHI Anti-Anchoring UX"]
    B5["Điểm nghẽn 5: Chưa có\nLocked Test, Pilot, SAM 3\nBenchmark (N=400)"] --> S5["Insight 5: Benchmark N=400\nBootstrap CI + SAM 3\n+ Within-Subject Crossover Pilot"]
```

---

## 2. Phân tích Chuyên sâu 5 Insight Khoa học & Cách Áp dụng vào AutoCVAT

### Insight 1: Phá vỡ Confirmation Bias triệt để & Nâng Precision của Critic bằng *Strict Self-Exclusion + WBF + ObjectLab + TIDE*

#### Chẩn đoán chính xác trong mã nguồn hiện tại
1. **Lỗi tự-phủ-quyết trong [label_critic.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/label_critic.py#L524-L525):** Hàm `check_critic_independence()` chỉ gắn cờ cảnh báo `self_referential_warning = True`, nhưng dòng ngay sau đó `fuse_critic_committee(critic_runs)` **vẫn đưa `source_detector` (`bdd10_best.pt`) vào tính consensus**. Khi `bdd10_best.pt` tự bỏ phiếu cho box của chính nó ($\mathrm{IoU} \approx 1.0$), mọi cảnh báo từ `yolo11m` bị trung hòa -> **0.0% Missed / Spurious / Loc recall** ở Scenario 1A (`reports/m31_v2_benchmark/benchmark_summary.json`).
2. **Lỗi ngưỡng cứng & lệch ontology:** `critic_yolo11m` bắt được **80.0%** Spurious FP nhưng Precision chỉ **6.84%** (109 FP giả) vì bước phân loại `best_iou < 0.15` dựa vào ngưỡng cắt nhị phân và chưa hiệu chỉnh confidence theo độ đồng thuận hội đồng lẫn độ lệch ontology COCO vs BDD10.
3. **Bỏ qua phân bổ loại lỗi thực tế:** Trên tập benchmark Scenario 1A (`180` lỗi), **Missed (FN) chiếm `140/180` (77.8%)**, trong khi `Spurious` chỉ có `10/180` (5.6%). Hệ thống hiện tại đang dồn quá nhiều sức cho lọc FP mà chưa tối ưu recall cho FN.

#### Cơ sở Khoa học
- **Weighted Boxes Fusion (WBF)** — Solovyev et al., *Image and Vision Computing* (2021): Thay vì lấy trung bình confidence đơn thuần `mean_conf`, WBF hiệu chỉnh độ tin cậy cluster theo tỷ lệ mô hình đồng thuận:
  $$C_{\text{WBF}} = C_{\text{avg}} \times \frac{\min(T, M)}{N_{\text{critics}}}$$
  giúp hạ điểm các box ảo chỉ xuất hiện đơn lẻ ở 1 critic lệch ontology (giảm mạnh FP giả của `yolo11m`) đồng thời khuếch đại các box được nhiều họ kiến trúc (CNN + Transformer + SAM 3) cùng xác nhận.
- **ObjectLab (Confident Learning for Object Detection)** — Tkachenko, Thyagarajan & Mueller, *ICML Workshop on Data-centric ML* (2023): Đề xuất chấm điểm lỗi nhãn liên tục (thay vì ngưỡng nhị phân) trên 3 thành phần trực giao:
  - *Overlooked (Missed FN):* mức tin cậy cao nhất của critic trên vùng không có box CVAT, chuẩn hóa theo phân bố tin cậy riêng của từng lớp.
  - *Swap (Class Conflict):* tỷ số xác suất lớp critic vs lớp CVAT tại vùng chồng lấn $\mathrm{IoU} \ge 0.5$.
  - *Badly Localized (Loc):* kết hợp IoU giữa box CVAT và box đồng thuận WBF / mask chặt của SAM 3.
  Tổng hợp thành **per-box & per-image soft quality score** giúp xếp hạng QA queue chuẩn xác hơn hẳn ngưỡng cứng.
- **TIDE (Toolbox for Identifying Detection Errors)** — Bolya et al., *ECCV* (2020): Chứng minh rằng tác động thực sự của từng loại lỗi lên mAP ($dAP$) rất khác nhau; với dữ liệu có `77.8%` lỗi là `Missed`, phải ưu tiên **high-recall open-vocabulary / concept teacher (SAM 3 FP16 / YOLOE)** kết hợp WBF.

#### Thiết kế cải tiến đề xuất
- **Sửa [label_critic.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/label_critic.py):**
  1. Thêm tham số `exclude_source_detector: bool = True` vào `audit_cvat_labels_with_committee()`: tự động lọc bỏ mọi `critic_run` trùng `weights_sha256` hoặc `model_resolved` với `source_identity` trước khi gọi `fuse_critic_committee()`.
  2. Nâng `fuse_critic_committee()` lên công thức **WBF-calibrated confidence** có trọng số theo `family` (để 2 model cùng họ YOLO không lấn át 1 model khác họ như SAM 3).
  3. Bổ sung **ObjectLab-style soft error score** (`soft_spurious_score`, `soft_missed_score`, `soft_loc_score`) và **class-aware ontology guard** (chỉ gắn `suspected_spurious` khi lớp đó nằm trong `supported_classes` chung của $\ge 2$ critic độc lập hoặc được SAM 3 phủ nhận sự tồn tại của vật thể).

---

### Insight 2: Giải phóng 85% ảnh bị kẹt `Manual` bằng *Locally-Weighted Conformal Prediction + CQR + Conformal Risk Control*

#### Chẩn đoán chính xác trong mã nguồn hiện tại
- Trong [conformal.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/conformal.py#L32-L53), M31 R2 hiện dùng **Constant-Width Split Conformal**:
  $$R_i = |B_{\text{full}}(x_i) - \hat{B}(x_i)|, \qquad C(x) = [\max(0, \hat{B}(x) - q),\ \hat{B}(x) + q]$$
- Vì phân bố $B_{\text{full}}$ có tính **phương sai thay đổi cực mạnh (heteroscedastic)** — ảnh đường vắng (`2` xe) có sai số nhỏ, còn ảnh ngã tư đông đúc có max residual tới `21.74` (`reports/m31_t14/calibration.json`) — nên phân vị thứ 90 toàn cục (`Calib=300`, `rank=271`) bị kéo lên tận **$q = 7.81\text{–}8.32$** (độ rộng trước cắt $15.62\text{–}16.65$ edit-units)!
- Hậu quả trực tiếp trên `Tune=400` (`reports/m31_t14_v1/T14_SUMMARY.json`): **340/400 ảnh (85.0%) bị đẩy về `Manual`**, chỉ `59` ảnh `Hybrid-assisted` (14.75%) và **đúng `1` ảnh `Full-assisted` (0.25%)**. Hệ thống tuy đạt `0` ca negative gain nhưng **đánh mất phần lớn lợi ích tiết kiệm thời gian**.

#### Cơ sở Khoa học
- **Locally-Weighted (Normalized) Split Conformal Prediction** — Lei, G'Sell, Rinaldo, Tibshirani & Wasserman, *JASA* (2018): Chuẩn hóa residual bằng một hàm ước lượng độ phân tán cục bộ $\hat{\sigma}(x) > 0$ (fit hoàn toàn trên `MetaTrain`, không chạm `Calib` hay `Test`):
  $$R_i^{\text{norm}} = \frac{|B_{\text{full}}(x_i) - \hat{B}(x_i)|}{\hat{\sigma}(x_i)}, \qquad C_{\text{LW}}(x) = \left[\max(0, \hat{B}(x) - q_{\text{norm}}\hat{\sigma}(x)),\ \hat{B}(x) + q_{\text{norm}}\hat{\sigma}(x)\right]$$
  **Vẫn giữ nguyên 100% bảo chứng toán học finite-sample 90% marginal coverage** trên `Calib=300` (không cần giả thiết phân phối), nhưng khoảng dự báo **co hẹp 40–60% trên ảnh đơn giản** và chỉ giãn rộng trên ảnh đông/nhiễu.
- **Conformalized Quantile Regression (CQR)** — Romano, Patterson & Candès, *NeurIPS* (2019): Thay vì dự báo điểm $\hat{B}(x)$ rồi cộng trừ đối xứng, ước lượng trực tiếp 2 phân vị biên $[\hat{q}_{0.05}(x), \hat{q}_{0.95}(x)]$ rồi hiệu chỉnh bằng $E_i = \max(\hat{q}_{0.05}(x_i) - y_i,\ y_i - \hat{q}_{0.95}(x_i))$ — rất hợp với biến không âm lệch phải $B_{\text{full}} \ge 0$.
- **Conformal Risk Control (CRC)** — Angelopoulos, Bates, Fisch, Lei & Schuster, *ICLR* (2024): Tổng quát hóa Split Conformal để **kiểm soát trực tiếp kỳ vọng rủi ro đơn điệu** $\mathbb{E}[\ell_{\text{neg\_gain}}(C_\lambda(x), y)] \le \alpha$ trên `Calib=300`. Thay vì ép khoảng 0–1 coverage đối xứng rồi mới suy ra route, CRC hiệu chỉnh trực tiếp ngưỡng định tuyến $\lambda$ nhằm mở khóa thêm `Full-assisted` / `Hybrid-assisted` mà vẫn chặn trên tỷ lệ `negative_gain` ở mức $\alpha \le 0.05$.

#### Thiết kế cải tiến đề xuất
- Giữ nguyên artifact R2 `rc_v1` (`split_conformal_absolute_residual_fixed_q`) làm baseline đối chứng bất biến.
- Mở rộng [conformal.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/conformal.py) thêm chế độ `locally_weighted_split_conformal_v2` với $\hat{\sigma}(x) = \max(1.0, \alpha_0 + \alpha_1 \sqrt{n_{\text{boxes}}} + \alpha_2 \sum p_{\text{tp}}(1-p_{\text{tp}}))$ fit trên `MetaTrain`, kết hợp module mới `m31_core/crc_router.py` (`r2_v2`) để so sánh A/B trực tiếp trên `Tune=400`.

---

### Insight 3: Phá "Nghịch lý mẫu số $C(x)$" & Nâng tầm Data Mining bằng *PPAL (CVPR 2023) + Domino Slice Discovery (ICLR 2022)*

#### Chẩn đoán chính xác trong mã nguồn hiện tại
1. **Nghịch lý mẫu số trong [mining_queue.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/mining_queue.py#L31-L32):**
   - Công thức hiện tại: `C(x) = 0.5 + 0.18 * expected_edit_burden` và `P(x) = [a * U + b * N + c * R] / C(x)` (dòng 89–91).
   - Khi một ảnh chứa rất nhiều lỗi thật (`B_hat` lớn), tử số $U(x)$ bị kẹp trần ở `1.0`, trong khi mẫu số $C(x)$ tăng tuyến tính không giới hạn -> **ảnh càng nhiều lỗi càng bị phạt tụt điểm ưu tiên $P(x)$**! Đây là nguyên nhân gốc rễ khiến `Combined P(x)` ở benchmark `N=24` (`reports/m31_v2_benchmark/benchmark_summary.json`) chỉ bắt được `20.56%` lỗi @25% budget so với `Random = 21.25% ± 6.27%`.
2. **Lớp hiếm bị lớp đông làm loãng:** Trung bình hóa $U(x)$ trên toàn bộ box trong ảnh khiến 10 box `car` rõ nét che khuất hoàn toàn 1 box `rider`, `bicycle` hoặc `motorcycle` có độ bất định cao.
3. **Slice Discovery tĩnh:** [slice_eval.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/slice_eval.py) hiện chỉ cắt lát theo ma trận cố định ánh sáng × hình học, chưa tự phát hiện được các cụm lỗi ẩn ngoài danh sách định nghĩa trước.

#### Cơ sở Khoa học
- **PPAL (Plug and Play Active Learning for Object Detection)** — Yang, Huang & Crowley, *CVPR* (2023):
  1. *Difficulty-Calibrated Uncertainty Sampling:* Nhân độ bất định từng box với hệ số độ khó theo category $d_c$ (ưu tiên các lớp có Brier cao/hiếm mẫu như `truck`, `rider`, `bicycle`, `motorcycle`) và dùng **top-$k$ / max-pooling** thay vì mean-pooling.
  2. *Category-Conditioned Matching Similarity + $k$-Means++:* Lựa chọn tập mẫu vừa giàu thông tin vừa đa dạng theo cụm category thay vì greedy thuần.
- **Domino (Discovering Systematic Errors with Cross-Modal Embeddings)** — Eyuboglu et al., *ICLR* (2022): Dùng mô hình hỗn hợp có nhận thức lỗi (*Error-Aware GMM*) trên không gian embedding ảnh kết hợp với `error_proxy` để tự động tìm ra các lát cắt lỗi hệ thống tiềm ẩn.

#### Thiết kế cải tiến đề xuất
- **Sửa [mining_queue.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/mining_queue.py):**
  1. Chuẩn hóa tử số theo *Expected Errors Captured*: `Value(x) = (a * U_cal(x) + b * N(x) + c * R(x)) * log1p(expected_errors_proxy)` (hoặc đặt mẫu số là chi phí kiểm tra cơ bản `C_inspect`) để chấm dứt nghịch lý phạt ảnh nhiều lỗi.
  2. Tích hợp **PPAL Category-Difficulty Weighting** liên kết trực tiếp với `per_category_metrics` vừa xây dựng trong [batch_audit.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/batch_audit.py).
- **Mở rộng [slice_eval.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31_core/slice_eval.py):** Bổ sung chế độ *Domino-lite Auto-Discovered Failure Slices* (phân cụm nhẹ trên embedding cục bộ + `uncertainty_u`) để tự gắn nhãn cụm lỗi ẩn bên cạnh ma trận ánh sáng × hình học.

---

### Insight 4: 2-Stage Selective Teacher Funnel trong Batch Audit & Chống Anchoring Bias (CHI / CVPR HITL)

#### Chẩn đoán chính xác
- `run_batch_m31_audit()` hiện mới chạy Stage 1 (R2 linear ~2.6 ms/ảnh) trên 100% dataset — rất nhanh, nhưng **chưa phát hiện được lỗi cụ thể 4-TIDE (`Missed / Spurious / Conflict / Loc`) ở quy mô toàn dataset**.
- Các nghiên cứu **CHI / CVPR** về *Cognitive Biases in AI-Assisted Bounding Box Pre-Labeling* chỉ ra 2 rủi ro tâm lý trực tiếp trên annotator:
  1. *Errors of Omission:* Bị neo mắt vào box AI vẽ sẵn nên quên quét vùng trống -> bỏ sót vật thể nhỏ/bị che (đúng bằng `77.8%` lỗi thực tế của `bdd10_best.pt` trong Scenario 1A!).
  2. *Satisficing ("Đủ dùng rồi"):* Ngại kéo lại biên box lệch nhẹ 10–15% vì tốn công hơn là chấp nhận.

#### Thiết kế cải tiến đề xuất
- **Phễu 2 tầng Selective Teacher Funnel cho Batch Audit:**
  - **Stage 1 (100% dataset, ~2.6 ms/ảnh):** R2 Linear + Locally-Weighted Conformal + Per-Category Quality Audit -> xếp hạng `QA Priority Queue` & xác định các category `HIGH_RISK`.
  - **Stage 2 (Tùy chọn, chỉ chạy trên Top 10–20% QA Queue hoặc ảnh chứa Category `HIGH_RISK`):** Gọi **Independent Critic (đã loại `source_detector`) + SAM 3 FP16 Shared Team Host** -> điền thêm 4 cột lỗi TIDE thực tế (`Missed / Spurious / Conflict / Loc`) vào chính bảng *Per-Category Quality Audit* trên M31 Hub với chi phí chỉ bằng 10–20% so với quét toàn bộ.
- **Anti-Anchoring UX trong CVAT Widget ([devtools_snippet.js](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/web_client/devtools_snippet.js)):**
  - Thêm nút / phím tắt **"Ẩn tạm Pre-label (Soi vùng trống tìm FN)"** (Delayed/Toggle Reveal) để annotator rà nhanh vật thể bị sót trước khi duyệt box AI.
  - Mã hóa trực quan viền box theo `p_tp` / bất đồng Critic (viền đứt nét cam/đỏ cho box rủi ro).

---

### Insight 5: Chuẩn hóa Giao thức Thực nghiệm Chốt Đề tài (Từ ~76% lên 100%)

Để bảo vệ đề tài thuyết phục trước hội đồng khoa học, phần thực nghiệm cần nâng cấp đồng bộ 4 bước:
1. **Mở rộng M31 v2 Benchmark lên toàn bộ `Tune = 400` ảnh** (thay vì `N = 24`):
   - So sánh 5 cấu hình: `self_bdd10`, `t13_linear`, `critic_yolo11m`, `committee_self_excluded (WBF + ObjectLab)`, và **`committee_self_excluded + SAM 3 FP16`**.
   - Báo cáo kèm **Bootstrap 95% Confidence Interval (1,000 resamples)** và **kiểm định Wilcoxon/McNemar** cho cả `Error-Capture@Budget` và `Weak-Slice-Capture@Budget`.
2. **So sánh A/B Conformal Calibration trên `Tune = 400`:** Đối chiếu bảng `Fixed-q` (85% Manual) vs `Locally-Weighted + CRC`.
3. **Mở khóa & chạy T-16 Locked Test (`300` ảnh) đúng 1 lần duy nhất** sau khi đóng băng toàn bộ tham số trên Tune/Calib để chứng minh khả năng tổng quát hóa Out-of-Sample.
4. **Thực thi T-17/T-18 Human Pilot (`30 ảnh × 3 annotator = 90 phiên`) theo *Within-Subject Counterbalanced Crossover (Latin Square)*:** Chia 30 ảnh thành 3 khối cân bằng độ khó, xoay vòng thứ tự `Manual` / `Raw Pre-label` / `M31 Assisted` qua Telemetry 5-stage (`/m31/telemetry/convert`) để đo đồng thời `TimeSaved (%)`, `Label Quality (mAP/F1)` và `Omission Error Rate`.

---

## 3. Kế hoạch Triển khai Đề xuất (Theo 3 Giai đoạn Độc lập)

| Giai đoạn | Phạm vi Code / Thực nghiệm | Files chính tác động | Tiêu chí Nghiệm thu (Verification) |
|---|---|---|---|
| **Phase 1 (P0 · Sửa gốc Confirmation Bias & Nghịch lý Mining)** | 1. Strict Self-Exclusion + WBF + ObjectLab soft scoring trong Critic<br>2. Sửa nghịch lý mẫu số $C(x)$ + PPAL Category-Difficulty trong Mining Queue | `m31_core/label_critic.py`<br>`m31_core/mining_queue.py`<br>`tests/test_label_critic.py`<br>`tests/test_mining_queue.py` | - Unit test xác nhận `source_detector` bị loại hoàn toàn khỏi Committee.<br>- Re-run Scenario 1A: `committee_sam` vượt `0%` rõ rệt và tăng Spurious Precision.<br>- Re-run Mining benchmark: `Combined P(x)` vượt `Random` ở cả Total Errors & Weak Slice. |
| **Phase 2 (P1 · Nâng cấp Conformal + 2-Stage Selective Batch Critic + Anti-Anchoring UX)** | 1. Locally-Weighted Conformal (`conformal.py`) + CRC Router (`crc_router.py`)<br>2. Tùy chọn 2-Stage Selective Critic/SAM 3 trong Batch Audit (thêm cột 4-TIDE vào Per-Category)<br>3. Nút Ẩn tạm Pre-label chống Anchoring Bias trên CVAT Widget | `m31_core/conformal.py`<br>`m31_core/crc_router.py` *(NEW)*<br>`m31_core/batch_audit.py`<br>`m31_core/slice_eval.py`<br>`server.py`<br>`web_client/m31_hub.html`<br>`web_client/devtools_snippet.js` | - Empirical Coverage giữ $\ge 90\%$ trên `Calib=300`, tỷ lệ `Manual` giảm mạnh so với 85% mà `negative_gain` được kiểm soát.<br>- `pytest`, `check_m31_panel.py`, `propagate_bundle.py --check`, `verify_and_lock_rc.py --check` toàn bộ PASS. |
| **Phase 3 (P1 · Chốt Thực nghiệm 100% Đề tài)** | 1. Benchmark `N=400` Tune (có SAM 3 FP16 qua Colab Host) + vẽ biểu đồ chuẩn học thuật (Bootstrap CI)<br>2. Chạy T-16 Locked Test (`300` ảnh)<br>3. Chạy T-17/T-18 Human Pilot (`90` phiên) | `tools/run_m31_v2_benchmark.py`<br>`reports/m31_v2_benchmark/`<br>`reports/m31_t16_test/`<br>`reports/m31_pilot/` | - Báo cáo cuối kỳ có đầy đủ số liệu Out-of-Sample (`Test=300`) và `actual_time_saved` (`Pilot=90`), không còn trường `null` hay `locked`. |

---

## 4. Tài liệu Tham khảo Khoa học Chính

1. **Tkachenko, U., Thyagarajan, A., & Mueller, J. (2023).** *ObjectLab: Automated Diagnosis of Mislabeled Images in Object Detection Data.* ICML Workshop on Data-centric Machine Learning Research (Cleanlab).
2. **Solovyev, R., Wang, W., & Gabruseva, T. (2021).** *Weighted Boxes Fusion: Ensembling boxes from different object detection models.* Image and Vision Computing, 107, 104117.
3. **Bolya, D., Foley, S., Hays, J., & Hoffman, J. (2020).** *TIDE: A General Toolbox for Identifying Object Detection Errors.* ECCV 2020.
4. **Lei, J., G'Sell, M., Rinaldo, A., Tibshirani, R. J., & Wasserman, L. (2018).** *Distribution-Free Predictive Inference for Regression (Locally-Weighted Conformal Prediction).* Journal of the American Statistical Association (JASA).
5. **Romano, Y., Patterson, E., & Candès, E. (2019).** *Conformalized Quantile Regression (CQR).* NeurIPS 2019.
6. **Angelopoulos, A. N., Bates, S., Fisch, A., Lei, L., & Schuster, T. (2024).** *Conformal Risk Control.* ICLR 2024.
7. **Yang, C., Huang, L., & Crowley, E. J. (2023).** *Plug and Play Active Learning for Object Detection (PPAL).* CVPR 2023.
8. **Eyuboglu, S., Varma, M., Saab, K., Delbrouck, J. B., Lee-Messer, C., Dunnmon, J., Zou, J., & Ré, C. (2022).** *Domino: Discovering Systematic Errors with Cross-Modal Embeddings.* ICLR 2022.
