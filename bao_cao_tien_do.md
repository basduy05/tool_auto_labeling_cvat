# Báo cáo tiến độ triển khai P5 — Nhánh `v223/eval` (Lượt 1)

- **Người thực hiện:** Đỗ Huy Kiên (P5 — Đánh giá offline, thống kê, trực quan hóa & tự sinh báo cáo)
- **Nhánh Git:** `v223/eval` (tách từ `main` tại commit `413512c`)
- **Thời gian hoàn thành lượt 1:** `2026-12-08 21:35 (UTC+07:00)`
- **Review chéo dự kiến:** P4 — Phạm Mạnh Hùng (`origin/v223/data` @ `4af1fc3`)

---

## 1. Các hạng mục đã hoàn thành trong lượt này

### 1.1 Khóa ngưỡng trước khi xem tập `Test` (Pre-registration)
- **[`reports/m31_v223/thresholds_prereg.md`](reports/m31_v223/thresholds_prereg.md)** (`m31.v223.prereg.v1`):
  - **Q11:** Quy định chỉ bật trường `effort_level` khi đồng thời thỏa `Spearman ρ >= 0.50` và `p < 0.01` giữa `effort_proxy` (`low=0, medium=1, high=2`) và `B_full` trên `Test`; ngược lại giữ nguyên `effort_proxy` (`effort_level = null`).
  - **Q12:** Chốt ngưỡng `priority_level` theo phân vị `50% / 85%` của `pal_score` trên `Calib`; ngưỡng `effort_proxy` chỉ khóa trên `Calib` (`effort_policy_id`).
  - **Q10 & Bước 6.1/6.3:** Ghi rõ công thức `B_full = delete + add + relabel + resize + 2 * both` theo matcher T-04 primary (`pair_iou = 0.50`, `keep_iou = 0.75`), bắt buộc tách `B_existing = delete + relabel + resize + 2 * both` với `B_missed = add` (FN), và tách riêng nhóm ảnh 0-box (`quality_score = null`).
  - **Q13:** Khóa phạm vi mặc định `pedestrian × night` và định nghĩa Brier / 10-bin ECE (`tp_iou50_same_class_v1`) / Precision@k (`k in {25, 50, 100}`).

### 1.2 Khung đánh giá offline & tự sinh `results.md`
- **[`tools/eval_v223.py`](tools/eval_v223.py)**:
  - Hỗ trợ cả `--bundle <dir>` (`contract_manifest.json`) lẫn đầu vào tách lẻ từ các luồng (`--s1`, `--s2`, `--s3`, `--gt-dir`, `--b-full`, `--scope`, `--metadata`, `--al-metrics`, `--fault-injection`, `--test-lock`, `--leakage-report`).
  - Join chặt chẽ theo `image_id` và `box_id` (không theo thứ tự dòng), từ chối trường GT trong S1/S2 (`no_ground_truth`), kiểm chứng SHA-256 GT, `test.lock.json` (`entries` + `split_manifest_sha256` khớp định dạng thật `origin/v223/data`), và cổng `leakage.json`.
  - Tính đủ:
    - **Bước 6.2:** Khớp CLC `tp_iou50_same_class_v1`, Brier (`p_tp` vs `conf`), 10-bin calibration reliability table + ECE cho toàn bộ `Test`, riêng lớp mục tiêu và riêng ô phạm vi `pedestrian × night`.
    - **Bước 6.3:** Spearman `(ρ, p)` (xử lý an toàn biến hằng/thiếu mẫu) cho `quality_score`, `100 - quality_score`, `expected_fp`, `effort_proxy`, `B0` (`mean(conf)`), `B1` (`health_score` cap qua `m31_core/baselines.py`) đối chiếu với `B_full`, `B_existing` và `B_missed` (FN).
    - **Cổng Q11** tự động kết luận `PASSED_ENABLE_EFFORT_LEVEL` / `FAILED_KEEP_EFFORT_PROXY` / `NOT_EVALUABLE_MISSING_OR_CONSTANT`.
    - **Precision@k** ($k=25, 50, 100$, ghi chú khi $N < k$) cho cả `B_full >= P85` và `B_full > 0`.
    - **Nhóm ảnh không có detection (`quality_score = null`)**: thống kê số lượng, tỷ lệ %, TB/trung vị `B_full` và `add`.
    - **Tự tính `B_full` theo T-04 primary** (`tools/m31_t04_compare/primary_snapshot.py`) khi có GT mà chưa có file bảng `B_full` rời, hoặc đọc trực tiếp bảng CSV/JSON/JSONL từ `edit_cost_v223.py` của P4.
    - **Hỗ trợ Bước 0.7** (`--calib-s1`, `--calib-gt-dir`, `--before-after-out`): fit lại `linear_cpu` (`LogisticRegression` + `Ridge` trên đặc trưng `m31_core/features.py`) hoàn toàn trên `Calib` mới, đánh giá trên `Test` mới và tự động cập nhật `before_after.md`.

### 1.3 Bộ vẽ biểu đồ phục vụ `results.md` và slide demo
- **[`tools/plot_v223.py`](tools/plot_v223.py)** (chạy headless `Agg`, xuất PNG + `plot_manifest.json`):
  1. `calibration_curve.png`: Reliability diagram 10 nhóm (`p_tp` vs `conf` thô, kèm Brier/ECE, tách 2 panel toàn tập & ô phạm vi).
  2. `al_map_curve.png`: Đường cong `mAP@0.5` theo vòng AL (Random vs Entropy vs PAL, hỗ trợ `mean ± std` nhiều seed và panel phụ `AP@0.5` ô phạm vi).
  3. `fig2_clc_boundary.png`: Tái lập **Fig. 2** paper PAL — scatter TP/FP trên `(conf, pre_nms_count)` kèm đường ranh giới quyết định CLC `p_tp = 0.5` qua các vòng (hỗ trợ cả hệ số CLC đã lưu hoặc tự fit `LogisticRegression` trên `[log1p(pre_nms_count), conf]`).
  4. `fig3_lius_feature_space.png`: Tái lập **Fig. 3** paper PAL — không gian đặc trưng tô màu theo `LIUS` (`0..ln 2`) và viền trắng nổi bật cho top-k box được chọn (hỗ trợ tọa độ 2D, vector đặc trưng D-chiều tự chiếu SVD/PCA 2D, hoặc đọc trực tiếp từ S1+S2).
  5. `effort_vs_bfull.png`: Scatter `expected_fp` vs `B_full` (tách riêng ảnh 0-box) + biểu đồ cột `|Spearman ρ|` giữa `B_full`, `B_existing` và `B_missed` (chứng minh trực quan giới hạn bỏ sót FN).

### 1.4 Bước 0.7 & Bộ kiểm thử hồi quy
- **[`reports/m31_v223/before_after.md`](reports/m31_v223/before_after.md)**:
  - Kiểm tra máy cục bộ xác nhận không có `data/raw/` và không có `weights/bdd10_best.pt` (khớp Q5/Bước 0.2).
  - Tổng hợp đầy đủ số liệu **Trước (Pre-v2.23)** từ `reports/m31_t13_v3/tune_comparison.csv`, `reports/m31_t14_v1/T14_SUMMARY.json` và `reports/m31_t04/dual_threshold_comparison.json` kèm trạng thái provenance theo quy chuẩn Bước 0; đối chiếu cấu trúc **Split mới v2.23** (`10.000 pool / 500 calib / 1.000 test`, 7.820 nhóm, `leakage.json: passed=true`).
- **[`tests/test_eval_v223.py`](tests/test_eval_v223.py)** (6 unit/integration tests):
  - Kiểm tra tính tay `match_clc_tp_fp`, `compute_b_full_t04`, Brier, 10-bin ECE, `null` preservation.
  - Kiểm tra cổng Q11 (đạt, không đạt, hằng số).
  - Chạy thực tế trên `tests/fixtures/pal_v223/` (xác nhận `not_run`/`null` không bị ép thành `0`, `B_full` chạy đúng).
  - Chạy end-to-end trên bundle giả lập 60 ảnh (`calib` + `test`, có `pedestrian × night`, 0-box, AL CSV, Fig. 2, Fig. 3, fault injection), kiểm tra bất biến thứ tự dòng/box, kiểm tra Bước 0.7 và kiểm tra toàn bộ 5 file PNG đầu ra hợp lệ.
  - Kiểm tra từ chối trường GT cấm trong S1/S2 và fallback Fig. 2/Fig. 3 + chiếu PCA 16 chiều.

---

## 2. Kết quả kiểm thử đã chạy sau chỉnh sửa cuối

| Lệnh kiểm tra | Phạm vi | Kết quả |
|---|---|---|
| `python -X utf8 -m unittest discover -s tests -p "test_eval_v223.py" -v` | Toàn bộ 6 test P5 (`eval_v223.py` & `plot_v223.py`) | **PASSED (6/6 OK, 8.80s, 0 warning)** |
| Kiểm tra tương thích trực tiếp với dữ liệu thật `origin/v223/data` | `split_manifest.jsonl` (11.500 dòng) + `test.lock.json` (1.000 `entries` + SHA-256) + `leakage.json` | **PASSED (`S3=11500`, `test_ids==lock_ids: True`, `s3_sha_match: True`, `leakage: True`)** |
| `python -X utf8 tools/validate_pal_contract.py tests/fixtures/pal_v223` | Hợp đồng S1–S4 trên bộ mẫu 20 ảnh | **PASSED (`status: passed`)** |
| `python -X utf8 -m unittest discover -s tests -p "test_t04_r2_comparison.py" -v` | Hồi quy matcher T-04 | **PASSED (9/9 OK)** |
| `python -X utf8 -m unittest discover -s tests -p "test_t09_rules.py" -v` | Hồi quy baseline B0/B1 & guards | **PASSED (19/19 OK)** |
| `node tests/contract/bbox_widget.cjs` & `python -X utf8 tools/propagate_bundle.py --check` | Hợp đồng widget & bundle | **PASSED** |

---

## 3. Hạng mục đang chờ đầu vào từ các thành viên khác (để xuất `results.md` thật)

1. **Từ P4 (Hùng):** `GT` tập `Test` + bảng `B_full` (`edit_cost_v223.py`) + `m31/scope_v2.23.json` + kết quả tiêm lỗi bản nhỏ (`fault_inject.py`) + metadata thuộc tính (`timeofday`, `weather`, `scene`) cho `Test` nếu chưa gắn trong S3 `extensions`.
2. **Từ P1 (Duy):** `S1` (`predictions.jsonl`) trên `Calib` & `Test` (dùng cùng detector YOLO11s theo vòng) + dữ liệu Fig. 2/Fig. 3 (`round_id, class_name, conf, pre_nms_count, is_tp` và `features`/`lius` nếu xuất riêng).
3. **Từ P3 (Cường):** `S2` (`assessments.jsonl`) trên `Calib` & `Test` đạt chuẩn `validate_pal_contract.py`.
4. **Từ P2 (Nhật Anh):** File CSV/JSON tổng hợp `mAP@0.5` và `slice_ap50` qua các vòng AL (các cột gợi ý: `method, round_id, n_labeled, seed, map50, slice_ap50, rare_class_pct, select_seconds`).
5. **Hoãn theo kế hoạch (Q16/Q17):** `m31_core/third_party/oc_cost.py` tạm hoãn theo Q16; `m31_core/adapters/cleanlab_adapter.py` (ObjectLab) thực hiện ngày 10/12 theo Q17.
