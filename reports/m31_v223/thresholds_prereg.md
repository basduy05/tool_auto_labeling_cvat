# Đăng ký trước ngưỡng & giao thức đánh giá v2.23 (PAL × AutoCVAT)

> **Mã văn bản:** `m31.v223.prereg.v1`  
> **Thời điểm khóa:** `2026-12-08 21:15 (UTC+07:00)` — **Chốt trước khi xem mọi dữ liệu/kết quả trên tập `Test`**  
> **Phụ trách (P5):** Đỗ Huy Kiên (`v223/eval`)  
> **Review chéo (P4):** Phạm Mạnh Hùng (`v223/data`)  
> **Tham chiếu gốc:** `Ke_Hoach_Cai_Thien_v2.23_PAL_Chot_Phan_Cong.md` (Q1–Q19), `PAL_Data_Contract_v1.md`, `m31/T04_MATCHER_DECISION.md`

---

## 1. Mục đích & nguyên tắc khóa trước (Pre-registration)

Tài liệu này khóa trước toàn bộ ngưỡng quyết định, công thức đối chiếu và quy tắc diễn giải cho luồng đánh giá offline P5 (`tools/eval_v223.py`, `tools/plot_v223.py`) **trước khi** tiếp nhận hoặc đọc kết quả trên tập `Test` đã khóa SHA-256 (`data/v223/test.lock.json`).

Các nguyên tắc bất biến:
1. **Không điều chỉnh ngưỡng trên `Test`:** Toàn bộ tham số phân tầng (`priority_level`, `effort_proxy`) chỉ được ước lượng trên `Calib` (`split == "calib"`). Tập `Test` (`split == "test"`) chỉ được đọc một lần để báo cáo kết quả cuối.
2. **Tách biệt hai câu hỏi đầu ra (M5 / Bước 4):**
   - *"Ảnh nào đáng chọn để gán nhãn/train?"* → `difficulty`, `novelty`, `relevance`, `pal_score`, `priority_level`.
   - *"Ảnh này tốn bao nhiêu công sửa?"* → `quality_score`, `expected_fp`, `effort_proxy` → chỉ được bật trường `effort_level` nếu đạt cổng kiểm chứng **Q11**.
3. **Không đánh tráo `null` / `not_run` thành `0`:** Ảnh không có detection (`len(boxes) == 0`) hoặc chưa được chấm (`assessment_status in {"not_run", "unavailable"}` hoặc thiếu `p_tp`) giữ nguyên `null`, được thống kê thành nhóm riêng.
4. **Tách biệt PAL gốc và biến thể CVAT (Mục 2.9):** Thí nghiệm Active Learning (random / entropy / PAL) dùng PAL gốc; phần chấm từng ảnh trong CVAT dùng biến thể ứng dụng (`novelty = 1 - max cos` với tập đã gán nhãn) và không dùng kết quả biến thể để tuyên bố tái lập nguyên bản PAL.

---

## 2. Cổng bật `effort_level` (Q11)

- **Giả thuyết kiểm định trên tập `Test` (N = 1.000 ảnh):**
  - Biến dự đoán: `effort_proxy` (ánh xạ thứ tự cố định `low -> 0`, `medium -> 1`, `high -> 2`), kèm đối chứng liên tục với `expected_fp` và `100 - quality_score`.
  - Biến mục tiêu thực tế: công sửa thật `B_full` tính theo matcher T-04 primary (Mục 4).
- **Điều kiện bật `effort_level` (Q11 — cả hai điều kiện phải đồng thời thỏa):**
  1. Hệ số tương quan thứ hạng **Spearman $\rho(\text{effort\_proxy}, B_{\text{full}}) \ge 0.50$**
  2. Giá trị kiểm định hai phía **$p\text{-value} < 0.01$**
- **Hành động theo kết quả cổng:**
  - **Đạt Q11 ($\rho \ge 0.50$ và $p < 0.01$):** Cho phép bật tên `effort_level` trong báo cáo và gắn `effort_validation_id = "v223_test_spearman_q11_passed"` khi tích hợp S2, đồng thời vẫn bắt buộc ghi rõ giới hạn bỏ sót FN (`add`).
  - **Không đạt Q11 ($\rho < 0.50$ hoặc $p \ge 0.01$) hoặc chưa đủ dữ liệu / biến hằng:** `effort_level` **bắt buộc giữ `null`**, tiếp tục hiển thị nhãn **`effort_proxy`** trên JSON, báo cáo và giao diện CVAT; không tự suy diễn thành "công sửa thật".

---

## 3. Quy tắc ngưỡng hiệu chỉnh trên `Calib` (Q12 & `effort_proxy`)

Mọi ngưỡng dưới đây chỉ tính trên các bản ghi có `split == "calib"`:

1. **Ngưỡng `priority_level` (Q12):**
   - Gọi $Q_{50}$ và $Q_{85}$ lần lượt là phân vị 50% và 85% của `pal_score` hợp lệ (không `null`) trên tập `Calib`:
     - `pal_score < Q_50` → `priority_level = "low"`
     - `Q_50 <= pal_score < Q_85` → `priority_level = "medium"`
     - `pal_score >= Q_85` → `priority_level = "high"`
   - Khuyến nghị `decision` chứa `"train"` **chỉ** áp dụng cho ảnh `split == "pool"`, `labeled_round is null` và `priority_level == "high"`. Ảnh `calib`, `test`, ảnh đã gán nhãn và ảnh không có detection luôn giữ `["review"]` (không có nhánh `skip` tự động).
2. **Quy ước `effort_proxy` khóa trên `Calib` (`effort_policy_id`):**
   - Thang phân tầng `low / medium / high` được P3 chốt từ phân phối `(expected_fp, quality_score)` trên `Calib` (ví dụ phân vị 50% / 85% của `expected_fp` trên `Calib`, hoặc tổ hợp ngưỡng khóa bởi `effort_policy_id`).
   - Ảnh không có detection (`len(boxes) == 0`): `quality_score = null`, không suy ra ít công sửa; tách riêng khỏi tập ảnh có box khi tính tương quan của `quality_score`.

---

## 4. Định nghĩa công sửa thật `B_full` & tách thành phần lỗi (Q10 & Bước 6.1/6.3)

1. **Matcher T-04 primary (`tools/m31_t04_compare/primary_snapshot.py`):**
   - Tham số cố định: `pair_iou = 0.50`, `keep_iou = 0.75`, ghép 1–1 tối đa tổng IoU bằng thuật toán Hungarian (không ràng buộc cùng lớp ở bước ghép; các box GT có `ignore=true` hoặc ngoài 10 lớp BDD10 xử lý theo quy tắc chuẩn T-04).
   - Các trạng thái (disposition) cho từng prediction và GT (mỗi phần tử chỉ đếm đúng 1 lần):
     - **`TP` (0 thao tác):** Ghép cặp, cùng lớp và $\text{IoU} \ge 0.75$.
     - **`resize` (1 thao tác):** Ghép cặp, cùng lớp và $0.50 \le \text{IoU} < 0.75$.
     - **`relabel` (1 thao tác):** Ghép cặp, khác lớp và $\text{IoU} \ge 0.75$.
     - **`both` (2 thao tác):** Ghép cặp, khác lớp và $0.50 \le \text{IoU} < 0.75$.
     - **`delete` (1 thao tác):** Prediction không ghép được và không nằm trong vùng `ignore` ($\text{IoA} \ge 0.50$).
     - **`add` (1 thao tác):** GT hợp lệ không ghép được (vật thể bị bỏ sót — FN).
2. **Công thức tổng công sửa & phân rã bắt buộc (Bước 6.3):**
   - Tổng công sửa thật:
     $$B_{\text{full}} = \text{delete} + \text{add} + \text{relabel} + \text{resize} + 2 \times \text{both}$$
   - Phân rã hai nhóm độc lập để chứng minh giới hạn của `quality_score` / `expected_fp`:
     - **Nhóm lỗi trên các box đang có:** $B_{\text{existing}} = \text{delete} + \text{relabel} + \text{resize} + 2 \times \text{both}$
     - **Nhóm vật thể bị bỏ sót (FN):** $B_{\text{missed}} = \text{add}$
3. **Tách biệt nhãn TP/FP của CLC PAL (`score_definition_id = tp_iou50_same_class_v1`):**
   - Khi đánh giá `p_tp` và `Brier` ở Bước 6.2, nhãn thật $y_{\text{tp}} \in \{0, 1\}$ được gán theo chuẩn PAL/CLC: ghép greedy theo `conf` giảm dần, **cùng lớp** và $\text{IoU} \ge 0.50$. Không trộn nhãn TP/FP này với số `TP` giữ nguyên hình học (`keep_iou = 0.75`) của T-04.

---

## 5. Phạm vi thu hẹp & tiêu chí các phép đo đánh giá (Q13, Bước 6.2–6.4)

1. **Ô phạm vi thu hẹp mặc định (Q13):**
   - Mặc định **`pedestrian × night`** (chỉ đổi nếu ma trận điểm yếu Bước 1 trên `Calib` từ P4 cho thấy ô này `< 30` object hoặc recall không nằm nhóm yếu).
   - Mọi bảng hiệu chuẩn `p_tp` và đường cong `AL mAP@0.5` phải tách riêng hai cột/biểu đồ: **Toàn bộ `Test` (10 lớp)** và **Ô phạm vi (`pedestrian × night`)**.
2. **Bước 6.2 — Hiệu chuẩn xác suất `p_tp`:**
   - **Brier score:** $\text{Brier}(p) = \frac{1}{M}\sum_{i=1}^M (p_i - y_{\text{tp}, i})^2$, so sánh trực tiếp giữa `p_tp` (CLC) và `conf` thô của detector trên đúng tập box có `p_tp != null`.
   - **Bảng hiệu chuẩn 10 nhóm:** Chia theo khoảng $[0.0, 0.1), [0.1, 0.2), \dots, [0.9, 1.0]$ (bao gồm $1.0$ ở nhóm cuối); tính số mẫu $n_k$, trung bình dự đoán $\bar{p}_k$, tỷ lệ TP thực tế $\bar{y}_k$ và $\text{ECE} = \sum_k \frac{n_k}{M} |\bar{p}_k - \bar{y}_k|$.
3. **Bước 6.3 — Tương quan công sửa & Precision@k:**
   - Tính Spearman $(\rho, p)$ giữa (`quality_score`, `expected_fp`, `effort_proxy`) với $B_{\text{full}}$, $B_{\text{existing}}$ và $B_{\text{missed}}$.
   - **Định nghĩa Precision@k ($k \in \{25, 50, 100\}$, tự ghi chú khi $N < k$):**
     - Xếp hạng ảnh theo mức dự đoán tốn công sửa giảm dần (ưu tiên `effort_proxy` cao → thấp, hòa xếp theo `expected_fp` giảm dần, tiếp theo `-quality_score` giảm dần).
     - Công bố cả hai ngưỡng thật:
       - **Ngưỡng chính (công sửa cao):** $B_{\text{full}} \ge P_{85}(B_{\text{full}})$ trên tập đánh giá (tương ứng nhóm 15% tốn công sửa nhất).
       - **Ngưỡng phụ (có lỗi cần sửa):** $B_{\text{full}} > 0$.
   - **Nhóm ảnh không có detection (`len(boxes) == 0`):** Báo cáo riêng số lượng $n_0$, tỷ lệ %, trung bình và trung vị $B_{\text{full}}$ (thực chất bằng số lượng `add` bị bỏ sót).
   - **Baseline đối chứng:** So sánh trực tiếp với `B0` ($100 \times \text{mean}(\text{conf})$) và `B1` ($100 \times \text{mean}(\min(\text{conf}, \text{health\_score}/100))$ theo `m31_core/baselines.py`).
4. **Bước 6.4 — Tiêm lỗi bản nhỏ (demo 09/12):**
   - Tiêm lỗi vào pre-label, giữ GT sạch làm chuẩn. Đo recall bắt lỗi theo 5 loại (`shift`, `scale`, `duplicate`, `class_swap`, `missing_box`) và tỷ lệ báo nhầm (false alarm) trên bản sạch; ghi rõ lỗi `missing_box` (FN) nằm ngoài vùng quan sát của `quality_score`. (Đối chứng ObjectLab/`cleanlab` thực hiện ngày 10/12 theo Q17.)
