# Báo cáo đối chiếu Trước / Sau khắc phục Leakage (Bước 0.7 — v2.23)

> **Thời điểm cập nhật:** `2026-12-09 00:30 (UTC+07:00)`  
> **Người phụ trách (P5):** Đỗ Huy Kiên (`v223/eval`)  
> **Trạng thái hiện tại:** Cột **Trước (Pre-v2.23)** đã đóng băng và được P4 gán trạng thái chính thức tại [`result_status.md`](result_status.md) (`origin/v223/data` @ `4fe6a8d`, Bước 0.6): T-13 v3 / T-14 = **Đã xác nhận leakage** (134 tiền tố phiên BDD cắt ngang các tập), T-03/T-07 = **Chưa xác minh provenance / đã kiểm tra trong phạm vi xác định**. Cột **Sau (New Split v2.23)** đã có sẵn đường pipeline một lệnh trong `tools/eval_v223.py` (`--calib-s1` + `--calib-gt-dir`) — phần chấm trên `Test` mới (1.000 ảnh, `GT Test` đã xác thực 1000/1000 hash khớp lock) chỉ còn chờ **`S1` trên `Calib`** từ P1 để fit lại `linear_cpu`/`B0`/`B1`; lưu ý các kết quả v2.23 đã có (Brier `p_tp` = 0.1609 trên Test, vòng 1) nằm trong [`results.md`](results.md) nhưng **không** điền vào bảng dưới đây vì Step 0.7 yêu cầu fit trên `Calib` mới trước.

---

## 1. Kết quả kiểm tra khả năng chạy Bước 0.7 trên máy cục bộ

Kiểm tra trực tiếp kho mã nguồn và hệ thống tệp tại thời điểm `2026-12-08 21:15`:

| Thành phần kiểm tra | Trạng thái cục bộ | Hệ quả đối với Bước 0.7 |
|---|---|---|
| Thư mục ảnh/nhãn BDD100K (`data/raw/`) | **Không có trên máy** (`Test-Path data/raw == False`) | Không thể tự chạy inference hoặc rút nhãn BDD gốc tại chỗ |
| Checkpoint `weights/bdd10_best.pt` | **Không có trên máy** (không tồn tại tệp `.pt` nào trong repo) | Phù hợp quyết định Q5/Bước 0.2: không dùng `bdd10_best.pt` cho thí nghiệm mới |
| Nhánh dữ liệu mới `origin/v223/data` (`4af1fc3`) | **Đã có manifest** (`split_manifest.jsonl`, `groups.json`, `test.lock.json`, `leakage.json`, `provenance.md`) | Đã xác minh xong cấu trúc S3 mới (10.000 `pool` / 500 `calib` / 1.000 `test`, 7.820 nhóm phiên, 0 rò rỉ) |
| Gói `P4_to_P2.zip` | **Đã có 750 GT cho `calib` + `pool round 1`** (`handoff_verify.json: passed=true`) | Chủ động không chứa GT `Test` để tránh rò rỉ; P5 cần GT `Test` riêng từ P4 và `S1` từ P1 |

**Kết luận phối hợp:** Đã triển khai sẵn bộ chuyển đổi và hàm đánh giá Bước 0.7 ngay trong `tools/eval_v223.py` (`--before-after-out` kèm `--calib-s1` / `--calib-gt` / `--s1` / `--gt-dir`) để ngay khi nhận được `S1` trên `Calib` & `Test` (từ P1 — Duy) và `GT Test` (từ P4 — Hùng), script sẽ fit lại mô hình `linear_cpu` (LogisticRegression + Ridge) + `B0`/`B1` trên `Calib` mới và điền đầy đủ cột **Sau (v2.23)** của bảng dưới đây mà không chạm vào `Test` khi fit.

---

## 2. Phân loại trạng thái & So sánh Trước / Sau Leakage

### 2.1 Bảng so sánh cấu trúc dữ liệu & nguồn gốc detector

| Hạng mục | Trước (Pre-v2.23 — T-02 → T-14) | Sau (v2.23 — `origin/v223/data` @ `4af1fc3`) |
|---|---|---|
| **Nguồn ảnh gốc** | 2.000 ảnh đều trích từ **BDD100K `val`** (`MetaTrain=1000`, `Tune=400`, `Calib=300`, `Test=300`) | `Pool`: **10.000 ảnh BDD `train`**; `Calib`: **500 ảnh**; `Test`: **1.000 ảnh BDD `val`** |
| **Cách nhóm chống trùng cảnh** | `scene_id = bdd100k_keyframe_name` (mỗi ảnh 1 nhóm riêng → tương đương chia ngẫu nhiên) | **7.820 nhóm** gộp theo tiền tố video BDD (`bdd_session_prefix`) + `dHash` Hamming $\le 6$ + cosine `fast_descriptor` |
| **Cổng kiểm tra rò rỉ (`leakage.json`)** | Không có cổng near-duplicate cho split/SAM3 | `passed = true` (`group_leakage=0`, `base_group_leakage=0`, `sha256_leakage=0`, `cross_split_duplicate=0`) |
| **Khóa tập `Test`** | Không có lockfile riêng trước khi chọn model trên `Tune200` | `data/v223/test.lock.json` khóa SHA-256 cho toàn bộ 1.000 ảnh `Test` |
| **Detector thí nghiệm** | `weights/bdd10_best.pt` (`47a879af...`) — train trên ~85% BDD `train` và chọn trên `Tune200` (`BDD val`) | **YOLO11s pretrained COCO** fine-tune sạch trên tập khởi tạo 250 ảnh (và các vòng AL) của `Pool` |
| **Trạng thái kết quả (theo Bước 0)** | **Chưa xác minh provenance** (với BDD `val` do thiếu log train gốc DetectionBench) / **Đã xác nhận leakage** (nếu dùng với BDD `train` hoặc coi `scene_id` keyframe là chia theo cảnh độc lập) | **Đã kiểm tra trong phạm vi xác định** (khóa `Test`, chia theo nhóm phiên + `dHash`, YOLO11s pretrained COCO không học trước trên BDD) |

### 2.2 Bảng số liệu Baseline T-13 / T-14 trước đây vs Đánh giá trên Split mới

*(Ghi chú: Số liệu cột **Trước** trích trực tiếp từ hồ sơ đóng băng trong repo: `reports/m31_t13_v3/tune_comparison.csv`, `reports/m31_t13_v3/selection.json`, `reports/m31_t14_v1/T14_SUMMARY.json`, `reports/m31_t04/dual_threshold_comparison.json`. Không suy diễn hay chỉnh sửa số liệu gốc.)*

| Chỉ số | Trước — T-13 v3 trên `Tune` cũ (400 ảnh, 5.684 box) | Trạng thái số liệu cũ | Sau — Split mới v2.23 (trên `Test` 1.000 ảnh) |
|---|---|---|---|
| **Detector nền** | `bdd10_best.pt` (`yolo26s` train trên BDD `train`) | **Đã xác nhận leakage** nếu đặt trong bài toán pool BDD `train`; **Chưa xác minh provenance** độc lập trên `val` | YOLO11s fine-tune trên `Pool` (vòng 1..r) |
| **`B0` (`mean(conf)`) — Box Brier** | `0.1908` *(Tune cũ)* | Chưa xác minh provenance + chia keyframe | *(Chờ S1 + GT Test từ P1/P4)* |
| **`B0` — Box AUROC** | `0.8241` *(Tune cũ)* | Chưa xác minh provenance + chia keyframe | *(Chờ S1 + GT Test từ P1/P4)* |
| **`B0_readout` — MAE `B_full` / Spearman $\rho$** | `3.6018` / `0.8095` *(Tune cũ)* | Chưa xác minh provenance + chia keyframe | *(Chờ S1 + GT Test từ P1/P4)* |
| **`B1` (`health_score` cap) — Box Brier** | `0.1921` *(Tune cũ)* | Chưa xác minh provenance + chia keyframe | *(Chờ S1 + GT Test từ P1/P4)* |
| **`B1_readout` — MAE `B_full` / Spearman $\rho$** | `3.5674` / `0.8073` *(Tune cũ)* | Chưa xác minh provenance + chia keyframe | *(Chờ S1 + GT Test từ P1/P4)* |
| **`linear_cpu` (LogReg + Ridge) — Box Brier** | `0.1147` *(Tune cũ)* | Chưa xác minh provenance + chia keyframe | *(Chờ S1 + GT Test từ P1/P4)* |
| **`linear_cpu` — Box AUROC / Acc@0.5** | `0.8334` / `0.8297` *(Tune cũ)* | Chưa xác minh provenance + chia keyframe | *(Chờ S1 + GT Test từ P1/P4)* |
| **`linear_cpu` — MAE `B_full` / Spearman $\rho$** | `3.5395` / `0.8023` *(Tune cũ)* | Chưa xác minh provenance + chia keyframe | *(Chờ S1 + GT Test từ P1/P4)* |
| **T-14 Conformal `q` (`alpha=0.1`, n=300 `Calib` cũ)** | `8.3237` *(r1 on T-13 v3)* | Chia keyframe (`BDD val`), chưa đánh giá `Test` | *(Đánh giá bằng Q11 + Brier + $\rho$ trên Test mới)* |
| **Tổng `B_full` T-04 primary (`0.50/0.75`) trên `Test` cũ (300 ảnh)** | `4.046` *(13,49 edit/ảnh)* | Dữ liệu cũ từ `bdd10_best.pt` trên `BDD val` | *(Chờ `edit_cost_v223.py` / GT Test từ P4)* |

---

## 3. Hành động tiếp theo để hoàn tất cột "Sau" (Step 0.7)

Khi nhận được:
1. `S1` trên `Calib` (500 ảnh) và `Test` (1.000 ảnh) từ **P1 (Duy)**;
2. `GT` của `Test` (và bảng `B_full` từ `edit_cost_v223.py`) từ **P4 (Hùng)**;

chạy lệnh:

```powershell
python -X utf8 tools/eval_v223.py `
  --s1 <path_to_test_s1.jsonl> `
  --s2 <path_to_test_s2.jsonl> `
  --s3 <path_to_split_manifest.jsonl> `
  --gt-dir <path_to_test_gt_dir> `
  --b-full <path_to_test_b_full> `
  --calib-s1 <path_to_calib_s1.jsonl> `
  --calib-gt-dir <path_to_calib_gt_dir> `
  --before-after-out reports/m31_v223/before_after.md `
  --out reports/m31_v223/results.md
```

Script sẽ tự động huấn luyện lại `linear_cpu` (LogisticRegression + Ridge trên đặc trưng T-13 `m31_core/features.py`) hoàn toàn trên `Calib` mới, đánh giá một lần trên `Test` đã khóa và cập nhật trực tiếp bảng Trước / Sau tại tệp này.
