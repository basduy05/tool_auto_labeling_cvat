# Báo cáo đánh giá tự sinh M31 × PAL (v2.23)

> **Tạo tự động lúc:** `2026-12-09T13:39:17.919365+00:00`  
> **Run / Round:** `random_seed31_s1_pal_eval_test_round1` (round `1`) · **Detector:** `yolo11s_bdd10_random_round1` (`weights_sha256=348644f1d17d01d9a8597e541c342d3e3dc45f9345202efb968b17ec69601783`)  
> **Loại dữ liệu:** `DỮ LIỆU THẬT — ghép từ các gói bàn giao P1 · P3 · P4 (bảng Mục 0)`  
> **Phạm vi trọng tâm (Q13):** `pedestrian × night` · **Split đánh giá:** `test` (`N=1000` ảnh)  
> **Pre-registration:** `D:\VinUni\GroupProject\BuildPhaseA005\tool_auto_labeling_cvat\reports\m31_v223\thresholds_prereg.md` (SHA-256: `efa6a0441433e6a169fa8f15689b72b27eab3d42fd210d7df652b2253fab620a`)

---

## 0. Nguồn dữ liệu & tính toàn vẹn

| Đầu vào | Từ | Nguồn / dấu vết (SHA-256, commit) | Trạng thái |
|---|---|---|---|
| S1 — prediction trên `Test` (P1) | P1 | `P1_to_P5_Random_Test.zip` · `s1_pal_eval/random_round1_predictions.jsonl` · SHA-256 `5a5a61a3ccf4` · 1000 ảnh | ĐÃ KIỂM CHỨNG |
| S2 — `p_tp` / `lius` theo `box_id` (P3) | P3 | `P3_to_P2_round1_v2.zip` · `…/assessments.jsonl` · SHA-256 `994e503a61dd` · 1000 ảnh | ĐÃ KIỂM CHỨNG |
| `S1` trên `Calib` (500 ảnh) — Bước 0.7 (P1) | P1 | `s1_calib.jsonl` · SHA-256 `8f3b6edac9cd` | ĐÃ KIỂM CHỨNG |
| `B_full` T-04 primary (`0.50/0.75`) từng ảnh (P4) | P4 | `4fe6a8d@4fe6a8d` · `reports/m31_v223/edit_cost_test_round1.jsonl` · SHA-256 `531e45727e60` · 1000 ảnh | ĐÃ KIỂM CHỨNG |
| `GT Test` — cần cho Brier/ECE, mAP@0.5, Fig. 2 (P4) | P4 | data\v223\pal_v223_gt · 1000 ảnh | CÓ |
| Thuộc tính ảnh `timeofday`/`weather`/`scene` — cần cho ô phạm vi (P4) | P4 | ..\test_slice_metadata.jsonl · 1000 ảnh | CÓ |
| Chính sách `effort_proxy` (khóa trên `Calib`) | P5 | `calib_effort_policy_v1.json` · `calib_efp_q50_q85_r1:8d142ac66964` · khóa trên `calib` | ĐÃ KHÓA TRÊN `CALIB` |
| Phạm vi trọng tâm Q13 (`scope_v2.23.json`) | P4 | `4fe6a8d@4fe6a8d` · `m31/scope_v2.23.json` · SHA-256 `453468d49dfd` | GIỮ MẶC ĐỊNH Q13 |
| Tiêm lỗi bản nhỏ — Bước 6.4 | P4 | `4fe6a8d@4fe6a8d` · `reports/m31_v223/fault_injection_round1.json` · SHA-256 `dd7e4f9ac92f` | ĐÃ KIỂM CHỨNG |

---

## 1. Trạng thái cổng chống lộ dữ liệu & hợp đồng

- **`test.lock.json`:** `checked=True`, `passed=True`
- **`leakage.json`:** `checked=True`, `passed=True`
- **Nhóm ảnh đánh giá:** Tổng `1000` ảnh — có box đã chấm: `989`, có box chưa chấm (`not_run`/`unavailable`/`null`): `0`, không có detection (`quality_score=null`): `11` (1.1%).
- **Tổng công sửa T-04 (`B_full`):** `16224` thao tác trên `1000` ảnh (TB `16.22`/ảnh) = lỗi trên box đang có `B_existing=5565` + vật bỏ sót FN `B_missed (add)=10659`.
- **`B_full` được tính bởi:** `P4` — bảng T-04 primary ngoài, đã đối chiếu `n_pred` từng ảnh với S1 đang đánh giá.

---

## 2. Kiểm chứng `quality_score` / `effort_proxy` vs `B_full` & Cổng Q11 (Bước 6.3)

- **Kết luận cổng Q11 (`Spearman ρ >= 0.50` & `p < 0.01` giữa `effort_proxy` và `B_full`):** **PASSED_ENABLE_EFFORT_LEVEL** (`ρ=0.6492`, `p=9.604889217997313e-121` → trường hiển thị được phép: **`effort_level`**, `effort_level_enabled=True`).
- **Nguồn `effort_proxy`:** `1000` ảnh được P5 gán theo chính sách Calib đã khóa (`calib_efp_q50_q85_r1:8d142ac66964`), `0` ảnh lấy trực tiếp từ S2 của P3.

### 2.1 Tương quan thứ hạng Spearman (tách riêng lỗi box đang có vs FN `add`)

| Tín hiệu đánh giá | vs `B_full` (tổng) | vs `B_existing` (`delete+relabel+resize+2×both`) | vs `B_missed` (`add` — FN) |
|---|---|---|---|
| **`quality_score`** *(càng cao càng ít lỗi box)* | `-0.3444` (p=6.32e-29, n=989) | `-0.3616` (p=6.46e-32, n=989) | `-0.2719` (p=3.23e-18, n=989) |
| **`100 - quality_score`** *(chiều tăng công sửa)* | `0.3444` (p=6.32e-29, n=989) | `0.3616` (p=6.46e-32, n=989) | `0.2719` (p=3.23e-18, n=989) |
| **`expected_fp`** *(ảnh có box)* | `0.7180` (p=1.70e-157, n=989) | `0.8796` (p=0.00e+00, n=989) | `0.4923` (p=1.70e-61, n=989) |
| **`expected_fp`** *(gồm ảnh 0-box `status=ok`)* | `0.7223` (p=5.07e-162, n=1000) | `0.8834` (p=0.00e+00, n=1000) | `0.4916` (p=5.83e-62, n=1000) |
| **`effort_proxy`** *(ordinal `0/1/2`)* | `0.6492` (p=9.60e-121, n=1000) | `0.7878` (p=3.14e-212, n=1000) | `0.4457` (p=5.81e-50, n=1000) |
| **Baseline `B0`** *(`100 × mean(conf)`)* | `-0.3609` (p=8.80e-32, n=989) | `-0.3672` (p=6.26e-33, n=989) | `-0.2848` (p=6.61e-20, n=989) |
| **Baseline `B0 sum(1 - conf)`** | `0.7397` (p=6.60e-174, n=1000) | `0.9170` (p=0.00e+00, n=1000) | `0.4958` (p=3.58e-63, n=1000) |
| **Baseline `B1`** *(`health_score` cap)* | `-0.3610` (p=8.16e-32, n=989) | `-0.3683` (p=3.90e-33, n=989) | `-0.2842` (p=7.84e-20, n=989) |

### 2.2 Precision@k (chỉ số công sửa cao $B_{\text{full}} \ge P_{85}$ và có lỗi $B_{\text{full}} > 0$)

| Phương pháp xếp hạng | $k$ (thực tế) | $B_{\text{full}} \ge P_{85}$ | $B_{\text{full}} > 0$ | TB $B_{\text{full}}$ trong top-k |
|---|---:|---:|---:|---:|
| PAL (`effort_proxy` + `expected_fp`) | 25 | 0.840 | 1.000 | 31.44 |
| PAL (`effort_proxy` + `expected_fp`) | 50 | 0.760 | 1.000 | 29.78 |
| PAL (`effort_proxy` + `expected_fp`) | 100 | 0.670 | 1.000 | 28.45 |
| PAL (`expected_fp`) | 25 | 0.840 | 1.000 | 31.44 |
| PAL (`expected_fp`) | 50 | 0.760 | 1.000 | 29.78 |
| PAL (`expected_fp`) | 100 | 0.670 | 1.000 | 28.45 |
| PAL (`100 - quality_score`) | 25 | 0.040 | 1.000 | 14.12 |
| PAL (`100 - quality_score`) | 50 | 0.060 | 1.000 | 14.92 |
| PAL (`100 - quality_score`) | 100 | 0.180 | 1.000 | 17.27 |
| Baseline `B0` (`100 - mean_conf`) | 25 | 0.040 | 1.000 | 15.32 |
| Baseline `B0` (`100 - mean_conf`) | 50 | 0.080 | 1.000 | 15.34 |
| Baseline `B0` (`100 - mean_conf`) | 100 | 0.120 | 1.000 | 15.99 |
| Baseline `B0` (`sum(1 - conf)`) | 25 | 0.800 | 1.000 | 31.52 |
| Baseline `B0` (`sum(1 - conf)`) | 50 | 0.760 | 1.000 | 30.48 |
| Baseline `B0` (`sum(1 - conf)`) | 100 | 0.610 | 1.000 | 27.67 |
| Baseline `B1` (`100 - health_cap`) | 25 | 0.040 | 1.000 | 15.32 |
| Baseline `B1` (`100 - health_cap`) | 50 | 0.080 | 1.000 | 15.34 |
| Baseline `B1` (`100 - health_cap`) | 100 | 0.120 | 1.000 | 15.99 |

### 2.3 Nhóm ảnh không có detection (`quality_score = null`)

- **Số ảnh không có box dự đoán:** `11` (1.1% tổng tập đánh giá; có `B_full`: `11` ảnh).
- **`B_full` trung bình nhóm 0-box:** `7.36` (trung vị `7.00`, TB vật bỏ sót `add`: `7.36`, tổng thao tác nhóm 0-box: `81`).
- **Kết luận bắt buộc:** Ảnh không có detection luôn giữ `decision=["review"]`; không được suy diễn `expected_fp=0` là không cần sửa vì toàn bộ lỗi là FN (`add`).

---

## 3. Hiệu chuẩn xác suất `p_tp` (Bước 6.2 — `tp_iou50_same_class_v1`)

| Tập kiểm tra | Box đã chấm / Tổng | Brier (`p_tp`) | Brier (`conf` thô) | Cải thiện Brier | ECE (`p_tp`) | ECE (`conf`) | Acc@0.5 (`p_tp` vs `conf`) |
|---|---:|---:|---:|---:|---:|---:|---|
| Toàn bộ `Test` (10 lớp) | 10233 / 10233 | 0.1609 | 0.1769 | 0.0160 | 0.0815 | 0.1390 | 0.7555 vs 0.7200 |
| Riêng lớp `pedestrian` (mọi điều kiện) | 537 / 537 | 0.1695 | 0.1900 | 0.0205 | 0.0973 | 0.1794 | 0.7393 vs 0.7058 |
| Ô phạm vi `pedestrian × night` | 129 / 129 | 0.1867 | 0.1921 | 0.0054 | 0.1417 | 0.1484 | 0.7054 vs 0.7287 |

### 3.1 Bảng hiệu chuẩn 10 nhóm (Toàn bộ tập đánh giá)

| Khoảng `p_tp` | Số box ($n_k$) | TB `p_tp` | Tỷ lệ TP thực tế | Sai lệch tuyệt đối |
|---|---:|---:|---:|---:|
| `[0.0, 0.1)` | 0 | N/A | N/A | N/A |
| `[0.1, 0.2)` | 0 | N/A | N/A | N/A |
| `[0.2, 0.3)` | 25 | 0.2792 | 0.4400 | 0.1608 |
| `[0.3, 0.4)` | 277 | 0.3597 | 0.4043 | 0.0447 |
| `[0.4, 0.5)` | 715 | 0.4633 | 0.4084 | 0.0549 |
| `[0.5, 0.6)` | 972 | 0.5471 | 0.4414 | 0.1058 |
| `[0.6, 0.7)` | 909 | 0.6508 | 0.5633 | 0.0875 |
| `[0.7, 0.8)` | 996 | 0.7511 | 0.6355 | 0.1155 |
| `[0.8, 0.9)` | 1180 | 0.8510 | 0.7144 | 0.1366 |
| `[0.9, 1.0]` | 5159 | 0.9753 | 0.9134 | 0.0619 |

### 3.2 Tham chiếu chẩn đoán trên `Calib` holdout (P3, **không phải `Test`**)

`500` ảnh, `5561` box — Brier `p_tp` = `0.1447`, tỷ lệ TP = `0.7664`; `calibration_status = uncalibrated` (xác suất CLC thô, chưa hiệu chỉnh).

| Lớp | Số box | Brier `p_tp` (Calib) | Tỷ lệ TP (Calib) |
|---|---:|---:|---:|
| `bicycle` | 40 | `0.2151` | `0.4750` |
| `bus` | 46 | `0.3273` | `0.5000` |
| `car` | 3556 | `0.1118` | `0.8304` |
| `motorcycle` | 9 | `0.2152` | `0.6667` |
| `pedestrian` | 346 | `0.1684` | `0.7341` |
| `rider` | 12 | `0.2897` | `0.5000` |
| `traffic light` | 572 | `0.1872` | `0.6783` |
| `traffic sign` | 837 | `0.2113` | `0.6296` |
| `truck` | 143 | `0.2527` | `0.6014` |

---

## 4. Kết quả Active Learning theo vòng (Bước 5 — kiểu Table 1)

| Phương pháp | Vòng | Số ảnh nhãn | Seeds | mAP@0.5 Test (%) | AP@0.5 ô phạm vi (%) | % ảnh lớp hiếm | TG chọn (s) | TG train (phút) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `initial_shared` | 1 | 250 | 1 | 25.85 | 36.78 | 25.60% | N/A | 5.44 |
| `pal` | 2 | 500 | 1 | N/A | N/A | 57.60% | N/A | 9.75 |
| `random` | 2 | 500 | 1 | 29.70 | 39.21 | 25.60% | N/A | 9.75 |
| `pal` | 3 | 750 | 1 | N/A | N/A | 58.00% | N/A | 16.78 |
| `random` | 3 | 750 | 1 | 32.25 | 41.80 | 24.40% | N/A | 14.45 |
| `pal` | 4 | 1000 | 1 | N/A | N/A | 47.60% | N/A | 22.13 |
| `random` | 4 | 1000 | 1 | 33.30 | 42.55 | 29.20% | N/A | 19.10 |
| `pal` | 5 | 1250 | 1 | N/A | N/A | N/A | N/A | N/A |
| `random` | 5 | 1250 | 1 | 34.26 | 39.93 | 18.40% | N/A | 23.55 |

*Dòng có `mAP@0.5 Test` trống (các dòng `pal`) là vòng **đã train xong checkpoint** (P2 bàn giao đủ `last.pt` vòng 2–4, hash xác minh theo `checkpoint_manifest.json`; vòng 5 từ bàn giao P3 round5) nhưng **chưa chấm trên Test** — chờ S1 Test của các vòng PAL. Cột `% ảnh lớp hiếm` đo bằng đếm theo ẢNH có ≥1 lớp hiếm trong GT pool (sửa lỗi đếm trùng per-class của bản cũ); cột `calib mAP@0.5` là số P2 ghi trên Calib (không phải Test) — paper PAL: lớp hiếm được ưu tiên ngân sách `b_c` lớn hơn.*

---

## 5. Kiểm tra bổ sung: Tiêm lỗi bản nhỏ (Bước 6.4)

| Loại lỗi tiêm | Box tiêm | Ảnh bị tiêm | Recall ảnh — M31 gộp (ngưỡng Calib) | Recall ảnh — AutoQC (Δ) | Recall ảnh — PAL (ngưỡng Calib) | Recall box — M31 gộp | Báo nhầm ảnh sạch (M31 gộp) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `shift` | 512 | 367 | 30.8% | 0.0% | 28.1% | 13.5% | 31.6% |
| `scale` | 512 | 361 | 32.1% | 0.0% | 28.8% | 12.3% | 31.1% |
| `duplicate` | 307 | 247 | 92.3% | 80.2% | 39.3% | 85.3% | 29.9% |
| `class_swap` | 512 | 365 | 34.8% | 0.0% | 29.6% | 21.7% | 31.2% |
| `drop` | 512 | 361 | 28.0% | 0.0% | 25.5% | 0.0% | 30.7% |
| `combined_all_5` | 2355 | 712 | 52.8% | 28.6% | 28.9% | 22.9% | 31.9% |

- **Model chấm điểm:** `lius_clc_v1:ee2f7b2c9ab6` · **Tập:** `test` (`1000` ảnh) · ngưỡng bắt lỗi khóa trên `Calib`, không tinh chỉnh trên `Test`.

---

## 6. Giới hạn & tách bạch phương pháp

1. **`quality_score` và `expected_fp` chỉ quan sát các box model đã dự đoán:** Mọi vật thể bị bỏ sót hoàn toàn (FN / `add`) không làm giảm `quality_score` trực tiếp và nằm ngoài phạm vi kiểm tra của điểm box hiện có.
2. **Tách bạch PAL gốc vs biến thể CVAT (Mục 2.9):** Kết quả thí nghiệm Active Learning dùng PAL gốc (`RCSP` trong batch ứng viên `2×b_c`); điểm `novelty` trong CVAT là `1 - max cos` so với toàn bộ ảnh đã gán nhãn.
3. **Ngưỡng khóa trước:** Mọi tham số phân tầng chỉ fit trên `Calib`; báo cáo này không chỉnh sửa bất kỳ ngưỡng nào sau khi quan sát `Test`.
4. **`B_full` do P4 tính (bảng ngoài) và đã được P5 đối chiếu độc lập:** P5 tính lại `B_full` từ `GT Test` bằng cùng matcher T-04 primary (`0.50/0.75`) cho `1000` ảnh — **khớp `100.0%`** (`1000/1000`).
5. **`p_tp` đang ở trạng thái `uncalibrated`:** Brier/ECE đo trên xác suất CLC thô (không qua hiệu chỉnh); chưa có `calibration_id` nào được khóa.
