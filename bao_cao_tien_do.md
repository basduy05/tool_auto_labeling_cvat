# Báo cáo tiến độ triển khai P5 — Nhánh `v223/eval` (Cập nhật Lượt 4)

- **Người thực hiện:** Đỗ Huy Kiên (P5 — Đánh giá offline, thống kê, trực quan hóa & tự sinh báo cáo)
- **Nhánh Git:** `v223/eval` (lượt 1: `72c9983`; lượt 2: `e109aba`; lượt 3: `f348e9a`→`afb8a02`; lượt 4: merge `main` ×3 (`2d3e5bc`, `f795a4b`, `28df957`, `48d9a30`) + `2a67544`, `8ab12ed`, `f8c6a39`, `5f7a0eb`, `3a72a7a`)
- **Thời gian hoàn thành lượt 3:** `2026-12-09` *(xem mốc thời gian ở từng phần)*
- **Review chéo dự kiến:** P4 — Phạm Mạnh Hùng (`origin/v223/data` @ `4fe6a8d`)

---

## Lượt 4 — Kế hoạch ACE: kiểm nghiệm gói Leader/Cường + P2, xác minh độc lập A2/A3, fit Correction Estimator V1

**Thời điểm:** `2026-12-09 11:08 → 20:51`. Bối cảnh: Leader đổi trọng tâm sang "Auto-Label Correction Estimator" (`Ke_Hoach_AI_3h_ACE.md` + `Huong_Sua_Bam_De_Tai.md` — P5 nhận A2/A3/Q11/Bước 6.4); Cường đẩy PAL core + ACE lên `main` (`d960481`) rồi widget ACE review (`3aae77c`), sửa delete/undo (`55d4177`); Nhật Anh đẩy Correction Estimator V1 (`49c1e23`). P5 merge toàn bộ vào `v223/eval`.

1. **Kiểm nghiệm gói Cường 12:00** (`ace_v2_policy_round5.zip` + `P3_round5_final_S2_CLC.zip`, commit `2a67544`): 8/9 hash khớp tuyệt đối (policy `9630a97df923` = `6406fb5d…`, `class_report_calib` `d4ba043b…`, S2 vòng 5 `d7d84e34…` 11.500 dòng, CLC vòng 5 `6af5029b…`, checkpoint `765f50fb…`); số `test_eval` khớp 100% `ACE_Ket_Qua.md`; nhất quán chéo policy↔CLC↔checkpoint↔S1 r5↔S3 r5.
2. **Xác minh chéo policy từ 2 nguồn** (commit `8ab12ed`): gói `ACE_Policy_9630a97df923_Shared.zip` của Nhật Anh 16:20 — policy/CLC/calib **giống nguyên byte** bản Cường; snapshot `test_eval` được P2 đánh dấu NOT_FINAL đúng quy tắc.
3. **Nhận checkpoint PAL vòng 2–4 từ P2** (20:16; commit `f8c6a39`): hash + chuỗi `348644f1 → c72f1b → f79c02 → 0ffd0ceb → 765f50fb` khớp toàn bộ (vòng 4 trùng độc lập kế hoạch ACE); **sửa lỗi đếm trùng `% ảnh lớp hiếm`** (49.6% → **57.6%/58.0%/47.6%** cho vòng 2/3/4 — đếm theo ẢNH, bản cũ cộng per-class bị trùng ảnh có ≥2 lớp hiếm); **điền đủ dòng `pal` vòng 2–5 vào Table 1** (`results.md` + `al_round_metrics.csv`, kèm Calib mAP 0.373/0.398/0.419 + phút train của P2); **sửa lỗi băm CRLF của S3** (`_normalize_lf_bytes`) → suite **19/19 PASSED** (+3 test).
4. **Correction-test của P2** (commit `5f7a0eb`): thêm `requirements/correction-test.txt` + ghi chú runbook; `pytest tests/test_correction_counts.py -q` → **22 passed**.
5. **Gói `P3_to_P5_Kien_ACE.zip` của Cường 20:43** (1.798 file, `SHA256SUMS` PASS; commit `3a72a7a`): khóa ACE **đủ 2 thế hệ** (mới `240601cb…`/`be061a19…`/log `ad998083…`; cũ `8db21524…`/`c59c69ea…`/`904c290c…` — đóng điểm nghi ngờ hash), `inputs.json` `7bd3c487…`, `class_report_pool/calib`, `scores.jsonl`, 3 hình, bundle vòng 5 + GT L1250/Calib500, **S1 Test vòng 1–5 nhánh PAL** + `s1_calib_round5` + `archive_MANIFEST.json`.
   - **A2 xác minh độc lập PASS tuyệt đối** (đường code `compute_b_full_t04` của P5 + S2 vòng 5): ρ 0.769016 (CI [0.7389; 0.7960]), định tuyến 511/311/175/3, P@50 0.74/@100 0.67, Brier 0.149946 < 0.174995, ECE 0.0441/0.1570, `B_add` 0.5624 — **trùng ACE từng chữ số** (`ace_round5_p5_check.md` + `ace_round5_p5_verification.json`).
   - **A3 PASS 5/5 vòng:** `B_full` TB 16.224 / 15.795 / 15.668 / 15.392 / 15.638 — khớp ACE; giảm r1→r4, CI chồng nhau.
   - **B1 fit PASS:** `tools/correction_estimator.py fit` với bundle + CLC + GT trong gói → artifact `e6df70c3…`, `test: not_run`; Calib500 MAE total_edit_units **4.088** (RMSE 5.655), add_boxes 3.860, hơn baseline median-L; `development_calib_only` (`correction_v1_estimator_p5.json` + calib_report + protocol đã commit).

---

## Lượt 3e — Điền cột `% ảnh lớp hiếm` (`rare_class_selected_pct`) từ GT Pool

**Thời điểm:** `2026-12-09` (trước code freeze). Đầu vào: GT Pool đã có sẵn trong `data/v223/pal_v223_gt/` (10.000 file), thêm cờ `--pool-gt-dir` vào cùng lệnh đánh giá một phát.

1. **Kết quả điền đủ cho 5 dòng Random** (`verify_and_ingest_p2_handoff` đếm trực tiếp từ GT của đúng các ảnh được chọn): khởi tạo vòng 1 **25.6%**, Random vòng 2–5 = **25.6 / 24.4 / 29.2 / 18.4%**.
2. **Dòng `pal` vòng 2 được đưa vào bảng AL** (`merge_p3_selection_row` — upsert bền vững, không bị ghi đè khi re-ingest P2): **49.6%** ảnh lớp hiếm, các cột Test để trống kèm chú thích trong `results.md` (vòng đã chọn xong ảnh nhưng model chưa huấn luyện — nhánh tạm dừng).
3. **Điểm demo:** PAL chọn **49.6%** ảnh có lớp hiếm — gần **gấp đôi** Random (~18–29%) ở cùng ngân sách 250 ảnh → bằng chứng trực tiếp cho hiệu quả class-budget (`r_c`) của paper PAL, đúng yêu cầu kết quả Bước 5 (*"tỷ lệ phần trăm ảnh lớp hiếm được chọn ở mỗi phương pháp"*).
4. **Kiểm chứng:** 16/16 tests PASSED; `al_map_curve.png` không đổi (dòng `pal` không có mAP nên không vào đường cong).

---

## Lượt 3d — Nhận `test_slice_metadata.jsonl` từ P4: mở khóa ô `pedestrian × night` (điểm chặn cuối cùng)

**Thời điểm:** `2026-12-09` (buổi sáng). Đầu vào: [`../test_slice_metadata.jsonl`](../test_slice_metadata.jsonl) (SHA-256 `b98c9b5606ba…`, 1.500 dòng = 1.000 Test + 500 Calib).

1. **Kiểm chứng đầu vào — PASS toàn bộ:** đúng 1.500 `image_id` của split `test`+`calib` trong S3, không trùng, đủ 3 trường `timeofday/weather/scene` (giá trị gốc BDD100K, gồm cả `dawn/dusk` và `undefined` — giữ nguyên không làm sạch tùy tiện); **kiểm tra chéo: 71 ảnh đêm Calib khớp tuyệt đối** `n_condition_images: 71` trong `calib_slice_matrix_round1.json` của P4 → cùng nguồn nhãn; Test có **382 ảnh đêm**.
2. **Chạy lại một lệnh** (thêm `--metadata ../test_slice_metadata.jsonl`) — toàn bộ pipeline + Bước 0.7 + 5 PNG tái sinh trong ~2 phút.
3. **Kết quả đã mở khóa:**
   - **`ap50_scope` (AP@0.5 của `pedestrian` trên 382 ảnh đêm Test)** điền đủ 5 vòng: **36.78 → 39.21 → 41.80 → 42.55 → 39.93%** — thấy rõ đường học lên đến vòng 4 và giảm ở vòng 5 (quy mô lớp nhỏ nên phương sai cao, đúng như dự báo trong phụ lục đăng ký trước).
   - **Bảng hiệu chuẩn ô `pedestrian × night`** (129 box đêm): Brier `p_tp` = **0.1867** < conf thô 0.1921; ECE 0.1417 vs 0.1484; Acc@0.5 0.7054 vs 0.7287 (conf nhỉnh hơn ở ô nhỏ mẫu — ghi nhận trung thực).
   - **`al_map_curve.png` vẽ đủ 2 panel** (Overall BDD10 + Target Slice `pedestrian × night`).
   - **Bước 0.7 cập nhật lần cuối:** `linear_cpu` giờ dùng đủ features metadata như thiết kế T-13 gốc — Spearman ρ = **0.7543** (trước khi có metadata: 0.7495), Box Brier 0.1528 / AUROC 0.8000 / MAE 4.7951. Đây là số so sánh trực tiếp (apples-to-apples) với T-13 v3 cũ 0.8023.
   - Khối „Đang chặn các phép đo" trong `results.md` **không còn tồn tại** — P5 không còn đầu vào nào bị thiếu.
4. **Kiểm chứng:** 16/16 tests PASSED.

**→ Toàn bộ đầu vào P5 đã đủ 100%. Các phần chưa có (Entropy/PAL vòng 2–5, ObjectLab Q17) là phần nhóm đã thống nhất tạm dừng/dời, không phải thiếu dữ liệu.**

---

## Lượt 3c — Nhận `s1_calib.jsonl` từ P1, hoàn tất Bước 0.7 (bảng Trước/Sau leakage)

**Thời điểm:** `2026-12-09 01:07`. Đầu vào: [`../s1_calib.jsonl`](../s1_calib.jsonl) (SHA-256 `8f3b6edac9cd…`, 500 dòng, 5.561 box).

1. **Kiểm chứng đầu vào — PASS toàn bộ:** đúng 500 `image_id` `calib` của S3 (sha ảnh + kích thước khớp), `weights_sha256 = 348644f1d17d…` trùng checkpoint vòng 1 (cùng model với S1 Test), `conf ≥ 0.30` toàn bộ, `pre_nms_count` đầy đủ, 0 ảnh 0-box; **5.561 box khớp tuyệt đối** với số box Calib mà P3 (`calibration_holdout`) và P4 (`calib_slice_matrix_round1`) khai báo → cùng một lần inference `shared_round1_seed31_p1`. GT Calib: **500/500 hash khớp** `gt_sha256` trong S3.
2. **Nối `--calib-s1` / `--calib-gt-dir` vào luồng đánh giá một lệnh** (`evaluate_round_from_handoffs` → `run_step07_before_after`), có ghi provenance vào Mục 0 của `results.md`.
3. **Kết quả Bước 0.7** — [`reports/m31_v223/before_after.md`](reports/m31_v223/before_after.md) cột **„Sau" đã điền đủ** (fit 100% trên Calib mới 500 ảnh, chấm 1 lần trên Test mới 1.000 ảnh / 10.233 box):

| Chỉ số | Trước (split cũ, leakage) | **Sau (v2.23 sạch)** |
|---|---|---|
| `linear_cpu` — Box Brier / AUROC / Acc@0.5 | `0.1147 / 0.8334 / 0.8297` | **`0.1522 / 0.8021 / 0.7607`** |
| `linear_cpu` — MAE `B_full` / Spearman ρ | `3.5395 / 0.8023` | **`4.7868 / 0.7495`** |
| `B0` — Box Brier / AUROC | `0.1908 / 0.8241` | **`0.1769 / 0.7854`** |
| `B1` — Box Brier / AUROC | `0.1921 / 0.8235` | **`0.1770 / 0.7854`** |
| Tổng `B_full` T-04 | `4.046`/ảnh × 300 (cũ) | **`16.224`/ảnh × 1.000 (mới)** |

   Số „Sau" thấp hơn số cũ là **đúng kỳ vọng**: số cũ bị leakage (đã xác nhận theo `result_status.md` của P4) nên bị thổi phồng; đây chính là bằng chứng „trước/sau" cho demo. **Lưu ý trình bày:** MAE `B_full` cũ (3,54) và mới (4,79) không so trực tiếp được do quy mô Test khác nhau (300 vs 1.000 ảnh) — so ρ và Brier/AUROC là chính.
4. **Kiểm chứng:** 16/16 tests PASSED; `results.md` Mục 0 có thêm dòng provenance `s1_calib.jsonl` (ĐÃ KIỂM CHỨNG).

---

## Lượt 3b — Đánh giá thật trên 1.000 ảnh `Test`: gói P1 (Duy) + `GT Test` (Hùng) + artifact P4 trên nhánh dữ liệu

**Lệnh tái lập một phát** (`tools/eval_v223.py`, ~45 giây):

```powershell
python -X utf8 tools/eval_v223.py `
  --p2-handoff ../P2_Random_All_Rounds_Handoff.zip `
  --p3-handoff ../P3_to_P2_round1_v2.zip `
  --p1-handoff ../P1_to_P5_Random_Test.zip `
  --eval-round 1 --gt-dir data/v223/pal_v223_gt `
  --json-out reports/m31_v223/eval_summary.json `
  --out reports/m31_v223/results.md --plots-dir reports/m31_v223/plots
```

### 1. Tiếp nhận gói `P1_to_P5_Random_Test.zip` — [`reports/m31_v223/p1_handoff_audit.md`](reports/m31_v223/p1_handoff_audit.md)

Hàm mới `verify_and_ingest_p1_handoff` kiểm chứng, **tất cả PASS**:

- **Chuỗi khóa:** `test_inference_config.json` (SHA-256 `8b0cf1cb…` do P2 + P5 chốt) ↔ `locked_config_sha256` ở cả 2 profile; `test.lock.json` (SHA-256 `dfdec5e1…`) **trùng khớp blob `data/v223/test.lock.json` của P4 trên `origin/v223/data`**; đúng 1.000 `image_id` `test`, `image_sha256` từng ảnh khớp S3.
- **Cấu hình không drift:** S1 `conf=0.30`/NMS `0.50`/`max_det=300`, AP `conf=0.001`/NMS `0.70`/`rect` — so khớp cả trong `test_inference.json` từng profile với đặc tả khóa trong `test_inference_config.json`.
- **10 tệp prediction (5 vòng × 2 profile):** khớp SHA-256 tự khai báo, đủ 1.000 ảnh/vòng, mỗi dòng qua `s1_prediction.schema.json` + `no_ground_truth`, thống kê (ảnh/box/0-box/checkpoint) khớp `validation.json` của P1.
- **Chuỗi checkpoint:** `weights_sha256` của cả 2 profile từng vòng khớp nhau và khớp 5 `checkpoint_sha256` P2 bàn giao (`al_round_metrics.csv`).
- **Cache `ap_test_eval`:** ~1,33 triệu box, đúng thứ tự 10 lớp BDD10 (`class_id` ↔ `class_name`), tọa độ pixel gốc.
- **Ghép `box_id` S1(P1) ↔ S2(P3) vòng 1: 1000/1000 ảnh khớp** (trùng cả thứ tự).

### 2. `GT Test` — 1.000 file (`pal_v223_gt.zip`, giải nén tại `data/v223/pal_v223_gt/`, nằm ngoài Git)

- **1000/1000 file, SHA-256 khớp 100% `gt_sha256` trong `test.lock.json`**; schema/id/kích thước đúng toàn bộ; tổng **18.490 box GT** trên Test.

### 3. Artifact P4 lấy từ nhánh `v223/data` (`4fe6a8d`, không cần gói riêng) — `load_p4_published_inputs`

- `m31/scope_v2.23.json` (Q13 giữ mặc định `pedestrian × night`), `reports/m31_v223/edit_cost_test_round1.jsonl` (bảng `B_full` T-04 primary 1.000 ảnh + summary), `fault_injection_round1.json` (Bước 6.4), `leakage.json`, `result_status.md`.
- Kiểm chứng tự động: matcher policy `0.50/0.75`, tổng disposition khớp summary, `weights_sha256` khớp checkpoint vòng 1 của P2, `split_manifest_sha256` khớp S3.
- **Đối chiếu độc lập `B_full`:** P5 tính lại từ `GT Test` bằng matcher T-04 cho cả 1.000 ảnh — **khớp 100% (1000/1000)** với bảng của P4.

### 4. Quy ước mAP khóa trước khi có GT — [`reports/m31_v223/ap_test_prereg_addendum.md`](reports/m31_v223/ap_test_prereg_addendum.md)

P1 gửi cache `conf=0.001` thay vì chạy `model.val()`, nên P5 khóa trước (00:00 ngày 09/12, trước khi có GT) quy ước tái lập `ap_per_class` Ultralytics 8.4: ghép tham lam `conf` giảm dần cùng lớp IoU ≥ 0.50, bao lồi precision, trapz 101 điểm, chỉ lớp có GT vào trung bình. Test so khớp trực tiếp với hàm `match_predictions` + `ap_per_class` của thư viện trên dữ liệu ngẫu nhiên → **sai số 0 ở 6 chữ số thập phân**.

### 5. Kết quả thật trên `Test` — [`reports/m31_v223/results.md`](reports/m31_v223/results.md) + [`eval_summary.json`](reports/m31_v223/eval_summary.json) + 5 PNG tại [`plots/`](reports/m31_v223/plots/)

| Kết quả | Giá trị | Ghi chú |
|---|---|---|
| **Cổng Q11 (Bước 6.3)** | **PASSED** — ρ = **0.6492**, p = 9.6e-121 (n = 1000) | `effort_proxy` (gán theo chính sách Calib đã khóa) vs `B_full` T-04 → **được phép bật `effort_level`** |
| Tín hiệu mạnh nhất | `expected_fp` ρ = 0.7180 (ảnh có box); đối chứng baseline `B0 sum(1-conf)` ρ = 0.7397 | ghi nhận trung bình: baseline đơn giản này cũng mạnh, cần trình bày trong demo |
| **Brier (Bước 6.2)** | `p_tp` = **0.1609** vs `conf` thô = 0.1769 (**cải thiện 0.0160**); ECE 0.0815 vs 0.1390 | 10.233/10.233 box; riêng lớp `pedestrian` (537 box): 0.1695 vs 0.1900 |
| Precision@k (`effort_proxy`+`expected_fp`) | k=25: **0.84** (công sửa cao ≥ P85), k=50: 0.76, k=100: 0.67; `B_full>0`: 1.00 | baseline `100 - quality_score` chỉ 0.04–0.18 |
| Nhóm 0-box | 11 ảnh (1.1%), TB `B_full` = 7.36 (toàn bộ là FN `add`) | đúng quy tắc: không suy diễn `expected_fp=0` là không cần sửa |
| **mAP@0.5 Test (`map50_all`)** | **25.85 → 29.70 → 32.25 → 33.30 → 34.26%** (vòng 1→5, Random seed 31) | điền đầy đủ `al_round_metrics.csv`, `test_evaluated=True` |
| `ap50_scope` | *(trống)* | **thiếu** `test_slice_metadata.jsonl` (`timeofday`) — P4 chưa publish; ô `pedestrian × night` trong results.md để trống, không thay bằng số giả |
| Tiêm lỗi Bước 6.4 | Đã ghép bảng P4 vào results.md (Mục 5) | `duplicate` recall 92.3%; `shift/scale/drop` < 33% — giới hạn đúng như phân tích P4 |

### 6. Đang thiếu (ghi nhận, không suy diễn)

1. **`test_slice_metadata.jsonl`** (`timeofday/weather/scene` cho Test + Calib) — P4 chưa có trên nhánh `v223/data` → chặn `ap50_scope` và ô hiệu chuẩn `pedestrian × night`.
2. **`S1` trên `Calib`** (P1 chỉ gửi Test) + **GT Calib** → Bước 0.7 (`before_after.md`) cột "Sau" chưa chạy lại được.
3. Nhánh **`Entropy`** và **`PAL`** các vòng 2–5 từ P2/P3 (đúng phạm vi bàn giao hiện tại của P2/P1/P3 — không xử lý).

---

## Lượt 3a — Tiếp nhận gói `P3_to_P2_round1_v2.zip` (Vòng 1 `shared_round1_seed31_p1`) — commit `f348e9a`

### Phần A — Gói `P3_to_P2_round1_v2.zip` (Vòng 1 `shared_round1_seed31_p1`)

1. **Kiểm chứng hợp đồng S2 & chống lộ dữ liệu** ([`tools/eval_v223.py`](tools/eval_v223.py), hàm `verify_and_ingest_p3_handoff`):
   - `11.500 / 11.500` dòng `assessments.jsonl` hợp lệ `s2_assessment.schema.json` + `no_ground_truth` (`pool=10.000`, `calib=500`, `test=1.000`), khớp `split_manifest_sha256 = 090643b3b9f3…`.
   - Tập chọn vòng 2: `250` ảnh mới, **0** ảnh `calib`/`test` lọt vào tập chọn; tỷ lệ chọn lớp hiếm `49.6%` (`124/250`).
2. **Khóa ngưỡng `effort_policy_id` trên `Calib` (không chạm `Test`)** — [`reports/m31_v223/calib_effort_policy_v1.json`](reports/m31_v223/calib_effort_policy_v1.json):
   - `calib_efp_q50_q85_r1:8d142ac66964` — `low: expected_fp < 1.685983`, `medium: [1.685983, 3.259670)`, `high: >= 3.259670`.
   - Tệp này từ Lượt 3 được **đưa vào Git** (trước đó bị `*.json` bỏ qua) để việc khóa ngưỡng có dấu vết thời gian *trước khi* đọc bất kỳ kết quả nào trên `Test`.
3. **Khóa các hệ số CLC vòng 1 cho Fig. 2** — [`reports/m31_v223/clc_params_r1.json`](reports/m31_v223/clc_params_r1.json) (`lius_clc_v1:ee2f7b2c9ab6`: 6 lớp có CLC riêng, 4 lớp `bus/motorcycle/rider/train` fallback `pooled`).
4. **Hai sửa đổi về tính đúng đắn & nguyên tắc đăng ký trước (Lượt 3):**
   - **Không tái fit ngưỡng đã khóa:** khi nhận `S2` của các vòng PAL sau (2 → 3/5), hàm ingest **giữ nguyên** `calib_effort_policy_v1.json` của vòng đầu tiên được khóa; phân vị Calib của vòng sau chỉ ghi nhận chẩn đoán (`later_round_diagnostics`). Trước đó hàm sẽ ghi đè ngưỡng bằng phân vị của vòng mới — vi phạm nguyên tắc "không chỉnh ngưỡng sau khi đã có kết quả `Test`".
   - **Báo cáo P3 không còn hard-code số liệu vòng 1:** tên gói, số `TP/FP` từng lớp CLC và danh sách lớp fallback được tính từ `clc_params.json` của chính gói (bản cũ in cố định `189 TP / 51 FP` cho mọi vòng).
5. **Nối `box_id` vòng 2 PAL vào bảng chọn ảnh:** [`reports/m31_v223/al_selected_ids_by_round.json`](reports/m31_v223/al_selected_ids_by_round.json) (nhánh `pal`, vòng 2, `250` ảnh).
6. **Kiểm chứng:** `python -X utf8 -m unittest discover -s tests -p "test_eval_v223.py" -v` → **PASSED (12/12 OK)**; chạy thật `--p2-handoff ../P2_Random_All_Rounds_Handoff.zip --p3-handoff ../P3_to_P2_round1_v2.zip` → `5/5` vòng P2 + `11.500` dòng P3, `effort_policy_id = calib_efp_q50_q85_r1:8d142ac66964`.
7. **Ghi nhận:** [`reports/m31_v223/p3_handoff_audit.md`](reports/m31_v223/p3_handoff_audit.md).

---

## Lượt 2 — Tiếp nhận & kiểm chứng gói `P2_Random_All_Rounds_Handoff.zip` + chuẩn hóa schema AL mới

### 1. Các hạng mục đã hoàn thành ở Lượt 2

1. **Nâng cấp [`tools/eval_v223.py`](tools/eval_v223.py) theo schema bảng AL mới của `Bao_Cao_Tong_Hop_Va_Ke_Hoach_Kien_P5.md`:**
   - Mở rộng `load_al_metrics(...)` hỗ trợ đầy đủ tên cột mới (`map50_all`, `ap50_scope`, `rare_class_selected_pct`, `selection_time_sec`, `train_time_min`, `calib_map50`) bên cạnh các alias cũ, và cập nhật bảng Mục 4 trong `results.md` hiển thị thêm cột `TG train (phút)`.
   - Bổ sung `verify_and_ingest_p2_handoff(...)` cùng các cờ CLI `--p2-handoff` (nhận nhiều gói `.zip` hoặc thư mục), `--p2-out-dir`, `--pool-gt-dir`:
     - Kiểm tra toàn vẹn SHA-256 toàn bộ tệp trong `file_hashes.json`, `checkpoint_sha256`, `run_sha256`, `selection_sha256` (gồm cả 5 checkpoint `last.pt`, **không** commit nhị phân `.pt` lên Git).
     - Kiểm tra `p4/leakage.json` (`passed == true`), `p4/test.lock.json`, và tính hợp lệ chuỗi chọn ảnh (`selected_ids` không trùng, `labeled_ids` tăng lũy tiến, 0 ảnh `calib`/`test` lọt vào tập train).
     - Xuất bộ tệp nhẹ chuẩn hóa: `al_round_metrics.csv`, `al_selected_ids_by_round.json`, và `p2_handoff_audit.md`.
2. **Cập nhật [`tools/plot_v223.py`](tools/plot_v223.py):**
   - Hàm `plot_al_map_curve` tự động từ chối vẽ khi chưa có `map50_all` trên `Test` (không lấy `calib_map50` thay thế cho `Test`), đồng thời tự nối điểm khởi tạo `initial_shared` (vòng 1, 250 ảnh) với các nhánh `random`/`entropy`/`pal` (vòng 2–5).
3. **Kiểm chứng thực tế trên `P2_Random_All_Rounds_Handoff.zip` (36 tệp, 5 vòng `initial_shared` + `random`):**
   - Toàn bộ **35/35** tệp có hash trong `file_hashes.json` khớp SHA-256 100%, chuỗi chọn ảnh `250 → 500 → 750 → 1000 → 1250` hợp lệ, 0 rò rỉ.
   - Đã xuất các tệp ghi nhận nhẹ (không chứa `.pt` hay ảnh BDD):
     - [`reports/m31_v223/p2_handoff_audit.md`](reports/m31_v223/p2_handoff_audit.md)
     - [`reports/m31_v223/al_round_metrics.csv`](reports/m31_v223/al_round_metrics.csv) *(giữ `map50_all` trống vì `test_evaluated=False`; ghi `calib_map50` tham chiếu riêng: `0.31691 → 0.34324 → 0.36173 → 0.38420 → 0.37732`)*
     - [`reports/m31_v223/al_selected_ids_by_round.json`](reports/m31_v223/al_selected_ids_by_round.json)
4. **Mở rộng [`tests/test_eval_v223.py`](tests/test_eval_v223.py) (lên 9 test):**
   - Thêm test schema cột AL mới + chặn vẽ nhầm `Calib` thay `Test`; test kiểm chứng SHA-256 & chặn rò rỉ `Test` ID vào `selected_ids` trên gói zip giả lập; và test chạy thực tế trên `P2_Random_All_Rounds_Handoff.zip` (tự động skip trên CI sạch không có zip 95 MB).

### 2. Kết quả kiểm thử sau chỉnh sửa Lượt 2

| Lệnh kiểm tra | Phạm vi | Kết quả |
|---|---|---|
| `python -X utf8 -m unittest discover -s tests -p "test_eval_v223.py" -v` | 9 test P5 (`eval_v223.py`, `plot_v223.py`, `P2_Random_All_Rounds_Handoff.zip`) | **PASSED (9/9 OK, 17.22s, 0 warning)** |
| `python -X utf8 tools/eval_v223.py --p2-handoff ../P2_Random_All_Rounds_Handoff.zip --p2-out-dir reports/m31_v223` | Kiểm chứng trực tiếp 35 hash + chuỗi chọn 5 vòng | **PASSED (5/5 vòng, 35/35 SHA-256 OK)** |
| `python -X utf8 tools/validate_pal_contract.py tests/fixtures/pal_v223` | Hợp đồng S1–S4 trên bộ mẫu 20 ảnh | **PASSED** |
| `python -X utf8 -m unittest discover -s tests -p "test_t04_r2_comparison.py" -v` | Hồi quy matcher T-04 | **PASSED (9/9 OK)** |
| `python -X utf8 -m unittest discover -s tests -p "test_t09_rules.py" -v` | Hồi quy baseline B0/B1 & guards | **PASSED (19/19 OK)** |
| `node tests/contract/bbox_widget.cjs` & `python -X utf8 tools/propagate_bundle.py --check` | Hợp đồng widget & bundle | **PASSED** |

---

## Lượt 1 — Tóm tắt nền đã hoàn thành (`72c9983`, `2026-12-08 21:35`)

- Khóa trước ngưỡng Q11/Q12/Q13/T-04 tại [`reports/m31_v223/thresholds_prereg.md`](reports/m31_v223/thresholds_prereg.md).
- Hoàn thiện khung [`tools/eval_v223.py`](tools/eval_v223.py) (Brier, 10-bin ECE, Spearman vs `B_full`/`B_existing`/`B_missed`, cổng Q11, Precision@k, 0-box, B0/B1, Bước 0.7) và [`tools/plot_v223.py`](tools/plot_v223.py) (5 biểu đồ PNG gồm Fig. 2 & Fig. 3).
- Lập bảng baseline Bước 0.7 tại [`reports/m31_v223/before_after.md`](reports/m31_v223/before_after.md) kèm xác nhận máy cục bộ chưa có `data/raw/` và `weights/bdd10_best.pt`.

---

## Hạng mục còn chờ từ các thành viên khác (cập nhật sau Lượt 4)

1. **Từ P1 (Duy) — duy nhất còn lại:** cache AP `conf=0.001` cho các vòng PAL (theo `P5_to_P1_Test_Spec.zip`) để chấm cột `mAP@0.5 Test` / `AP@0.5 ô phạm vi` cho dòng `pal` trong Table 1. Đã nhận đủ: S1 Test 5 vòng Random + cache AP (nhánh Random), `s1_calib` vòng 1.
2. **Từ P3 (Cường):** ĐÃ NHẬN ĐỦ (khóa ACE 2 thế hệ, bundle vòng 5, S1 Test PAL vòng 1–5, `s1_calib` vòng 5, class_report_pool/calib, scores, 3 hình, inputs, MANIFEST); chỉ chờ xác nhận runbook `Correction_Counts.txt` đã đủ so với `49c1e23` (fit phía P5 chạy PASS với đúng các file gói cung cấp).
3. **Từ P2 (Nhật Anh):** ĐÃ NHẬN ĐỦ (policy dùng chung + checkpoint PAL vòng 2–4 + correction-test; vòng 5 có từ P3). Nhánh `Entropy` nếu kịp thì bổ sung đường đối chứng Q14.
4. **Từ P4 (Hùng):** không cần thêm file dữ liệu (GT Test, metadata, B_full vòng 1, tiêm lỗi đều đã ingest và khớp); còn phối hợp `M31_PAL_Report_v2.23.md` ngày 10/12.
5. **Việc nội bộ P5 còn lại:** push 3 commit (`f8c6a39`, `5f7a0eb`, `3a72a7a`); **B2** chốt phương án hiệu chỉnh `p_tp` trên Calib vòng 5; **A4** sắp xếp lại `results.md`/demo theo trình tự correction-estimator; **Q17** `m31_core/adapters/cleanlab_adapter.py` (ObjectLab) ngày 10/12; hoàn thiện `reports/M31_PAL_Report_v2.23.md` cùng P4. *(Q16 `oc_cost.py` giữ nguyên tạm hoãn.)*
