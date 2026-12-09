# Kiểm nghiệm gói ACE vòng 5 + S2/CLC vòng 5 (P3/Leader gửi 12:00 ngày 09/12)

> **Người kiểm (P5):** Đỗ Huy Kiên · **Thời điểm:** `2026-12-09 12:15 (UTC+07:00)` · **Nhánh:** `v223/eval`
> **Gói nhận:** `ace_v2_policy_round5.zip` (3 file + README, 14 KB) · `P3_round5_final_S2_CLC.zip` (7 file, 4,4 MB)
> **Giải nén từng gói vào thư mục riêng** (`ingest_20261209/…`, ngoài repo), băm từng file bằng SHA-256, đối chiếu với bảng hash `reports/m31_v223/ACE_Ket_Qua.md` (§6) và `Ke_Hoach_AI_3h_ACE.md` (§2.2). Không chạy pipeline, không đọc thêm dữ liệu nào.

## 1. Kết luận nhanh

| File | SHA-256 nhận được | Đối chiếu | Kết quả |
|---|---|---|---|
| `runs/ace_v2/effort_policy.json` | `6406fb5d53e9f5a4…` | `ACE_Ket_Qua.md` §6 + README gói | **KHỚP** |
| `runs/ace_v2/class_report_calib.json` | `d4ba043b54861f43…` | `ACE_Ket_Qua.md` §6 | **KHỚP** |
| `runs/ace_v2/test_eval.json` | `be061a193decd6e3…` | `ACE_Ket_Qua.md` §6 ghi `c59c69ea…` | **LỆCH BYTE — số liệu khớp 100%** (mục 4) |
| `assessments.jsonl` (S2 vòng 5) | `d7d84e342eade110…` | Kế hoạch ACE §2.2 (`runs\pal_v223_archive\round5\p3`) | **KHỚP** |
| `clc_params.json` (vòng 5) | `6af5029b877d44f0…` | `ACE_Ket_Qua.md` §6 + README policy | **KHỚP** |
| `pal_report.json` | `55c17c56951e830e…` | README_P3_round5_final.md | **KHỚP** |
| `fit_ids.json` | `b77c77a4794b7b73…` | README_P3_round5_final.md | **KHỚP** |
| `review_policy_draft.json` | `48f2350296e96443…` | README_P3_round5_final.md | **KHỚP** |
| `run_config.json` | `4e2530668fdcb5c0…` | README_P3_round5_final.md | **KHỚP** |

**Tóm tắt:** 8/9 file khớp hash tuyệt đối. Riêng `test_eval.json` khác byte so với bảng hash trong báo cáo ACE nhưng **mọi thống kê trùng khít** (mục 3) — bản trong gói là bản chạy lại sau commit sửa code `d960481` (10:37), kèm lock mới `240601cb…`; bảng §6 của `ACE_Ket_Qua.md` ghi bản cũ (`c59c69ea…` / lock `8db21524…`). Không phải dấu hiệu can thiệp số liệu — đã ghi vào mục 5 để Cường xác nhận.

## 2. Nhất quán chéo policy ↔ CLC ↔ checkpoint ↔ S1 ↔ S3 (vòng 5)

| Ràng buộc | Giá trị trong policy `9630a97df923` | Nguồn độc lập | Khớp? |
|---|---|---|---|
| `estimator_id` | `lius_clc_v1:8957858cf185` | `clc_params.json` r5, S2 r5, `fit_ids.json` | ✓ |
| `clc_params_sha256` | `6af5029b877d44f038299865d563c69052210539899bb5258f5ebaa5df4cf51e` | SHA-256 thật của `clc_params.json` nhận được | ✓ (trùng từng byte) |
| `checkpoint_sha256` | `765f50fb64a1a32e…` | `run_config.json`, `pal_report.json`, README_P3, kế hoạch ACE §2.2 | ✓ |
| `inputs.s1_sha256` (S1 vòng 5) | `ae9bab8cb432a5c3…` | README_P3_round5_final.md, kế hoạch ACE §2.2 | ✓ |
| `inputs.split_manifest_sha256` (S3 vòng 5) | `314e723d8548b67e…` | README_P3, `run_config.json`, `fit_ids.json` | ✓ |
| `inputs.original…` (S3 gốc P4) | `090643b3…` (run_config) | Khóa Test đang giữ (`dfdec5e1…` băm trên S3 gốc `090643b3…`) | ✓ |
| `inputs.inputs_json_sha256` | `7bd3c487e5f0b866…` | `ACE_Ket_Qua.md` §6 (inputs.json) | ✓ |
| Ngưỡng effort t50/t85 | `2.5078466760071585` / `4.346017183438415` | `review_policy_draft.json` (bản nháp cùng phân vị trên Calib 500) | ✓ nhất quán |
| CLC fit trên L1250 | `n_tp 19179 + n_fp 4865 = 24.044` box | README_P3 ("L1250 tổng 24.044 detection") | ✓ |
| CLC mode | `final_no_selection` — không chọn lô vòng 6, **không có `selection.json`** | `run_config.json` (`--no-selection`), `pal_report.json` (`next_labeled_round: null`) | ✓ |

## 3. Số liệu `test_eval.json` (khớp `ACE_Ket_Qua.md` từng con số)

- **Q11:** ρ(`effort_score`, `B_full`) = `0.7690162598740444`, p = `3.642e-196`, n = 1000, CI 95% bootstrap theo `group_id` (2000 lần, seed 31) = `[0.73887, 0.79603]`, `q11_passed = true`, `q11_robust = true`.
- **Hiệu chuẩn `p_tp`** (12.536 box): Brier `0.149946` < conf thô `0.174995`; bảng reliability 10 bin đầy đủ.
- **Precision@k:** ngưỡng tuyệt đối từ Calib `B_full ≥ 24.0` (P85 Calib), tỷ lệ nền `0.18`: **p@50 = 0.74, p@100 = 0.67**.
- **Bảng định tuyến:** Full-assisted 511 ảnh (TB `B_full` 10.29, trung vị 9) · Hybrid 311 (18.62/18) · Manual 175 (26.10/25) · no_boxes 3 (7.33); `B_add_share = 0.5624`.
- **Gợi ý theo box:** `suspected_spurious` P 0.5318 / R 0.3654 (kèm ví dụ hit/miss); các loại còn lại đầy đủ.
- **Lớp yếu Test xác nhận:** `bicycle·spurious`, `bus·class_confusion`, `traffic light·geometry`, `truck·class_confusion`; đối chiếu pool_suspected có trong `weak_test_vs_pool`.
- **`B_full` theo vòng 1→5:** 16.224 → 15.795 → 15.668 → … (kèm CI theo nhóm và `s1_sha256` từng vòng). **Vòng 1 = 16.224 khớp đúng tổng `B_full` P5 đã tự tính lại từ GT (16.224/1000 ảnh)** — hai pipeline độc lập cùng kết luận.
- `quality_score` coverage 0.997, ρ vs `B_full` = −0.3503; độ nhạy bỏ ảnh adjudication: n_excluded = 0.

## 4. S2 vòng 5 (`assessments.jsonl`) — cấu trúc hợp lệ

- **11.500 dòng**, `round_id = 5`, `run_id = pal_round5_seed31_p1`, `estimator_id = lius_clc_v1:8957858cf185`, `score_definition_id = tp_iou50_same_class_v1`.
- Mức box: `p_tp` + `lius` theo `box_id` đầy đủ; **28 ảnh không box** (khớp 28 `quality_score = null`).
- Mọi dòng `decision = ["review"]`; `priority_level / pal_score = null` (mode final); **`effort_proxy = null` trên cả 11.500 dòng** → A2 trên vòng 5 sẽ gán theo policy ACE `9630a97df923` (t50/t85 = 2.5078/4.3460), **không** dùng policy vòng 1 của P5 và **không** dùng `review_policy_draft` (đã đánh dấu `draft_unvalidated`).

## 5. Cần xác nhận lại với Cường (không chặn, nhưng phải rõ ràng)

1. **`test_eval.json` lệch hash:** bản nhận `be061a19…` vs `c59c69ea…` trong `ACE_Ket_Qua.md` §6; `lock_sha256` bên trong file là `240601cb…` vs `8db21524…` trong báo cáo. Số liệu khớp 100% → khả năng cao là bản chạy lại sau commit `d960481` (sửa kiểm tra identity/lock, không đụng tính toán) và bảng §6 chưa cập nhật. Đề nghị Cường xác nhận + cập nhật bảng hash (hoặc gửi kèm `ace_lock.json` có `8db21524…`/`240601cb…` tương ứng).
2. **Chưa nhận được** (chỉ có hash tham chiếu): `ace_lock.json`, `inputs.json`, `class_report_pool.json`, `scores.jsonl`, 3 hình (`fig_reliability.png`, `fig_effort_vs_bfull.png`, `fig_bfull_by_round.png`).
3. **Còn thiếu để P5 tự chạy A2/A3 độc lập:** S1 Test vòng 2–5 (file `predictions.jsonl`, chỉ mới có hash vòng 5 `ae9bab8c…` và hash S1 từng vòng trong `B_full_by_round`), cache AP `conf=0.001` (theo `P5_to_P1_Test_Spec`), `s1_calib` vòng 5, hash checkpoint vòng 2–3 (đã có: vòng 4 `0ffd0ceb…` theo kế hoạch, vòng 5 `765f50fb…`).

## 6. Ý nghĩa cho P5

- **A2 có thể bắt đầu phần đối chiếu chéo:** mọi số Test của ACE giờ có hồ sơ hash + policy đầy đủ ở phía P5; phần tự tính lại độc lập chỉ còn chờ S1 vòng 5 (và 2–4 cho A3).
- **B2 (hiệu chỉnh `p_tp`):** README_P3 ghi rõ "Chưa hiệu chỉnh; P5 chốt" — viễn cảnh chốt isotonic/Platt trên Calib r5 (Calib r5: Brier 0.136, TP rate 0.767, mean p_tp 0.799) là việc chính thức của P5.
- **Slide:** policy `9630a97df923` dùng nguyên trạng thái; `review_policy_draft.json` chỉ là nháp, tuyệt đối không trích số nháp (t50/t85 của nháp trùng policy chính thức nên không có xung đột).
- **Lưu ý bảng AL metrics:** vòng 5 PAL **không có `selection.json`** (final) → không có dòng selection mới cho `al_round_metrics.csv`; các dòng hiện có giữ nguyên.

## 7. Gói dùng chung từ Nhật Anh (16:20) — xác minh nguồn thứ hai cho policy `9630a97df923`

Nhận `ACE_Policy_9630a97df923_Shared.zip` (18,8 KB, 16:20) từ Nhật Anh (P2) — giải nén riêng, băm từng file, **so từng byte** với bản đã kiểm ở Mục 1:

| File trong gói | SHA-256 | So với bản của Cường (12:00) |
|---|---|---|
| `runs/ace_v2/effort_policy.json` | `6406fb5d53e9f5a4…` | **GIỐNG NGUYÊN BYTE** |
| `runs/ace/clc_params.json` | `6af5029b877d44f0…` | **GIỮ NGUYÊN BYTE** (= `clc_params` vòng 5 của P3) |
| `runs/ace_v2/class_report_calib.json` | `d4ba043b54861f43…` | **GIỮ NGUYÊN BYTE** |
| `audit/available_test_eval_NOT_FINAL.json` | `be061a193decd6e3…` | Giống bản `test_eval.json` nhận lúc 12:00 — P2 đánh dấu rõ **NOT_FINAL** |
| `configs/ace_profiles.reference.json` | `f6c22d109f0d989c…` | Khớp (chuẩn hóa JSON) với `configs/ace_profiles.json` đã commit trên `main` |
| `verification.json` · `file_hashes.json` · `README.txt` | `ca520b42…` · `20f8c80e…` · `60ff114f…` | Hash khai trong `file_hashes.json` = hash thật của mọi file ✓ |

- `verification.json` của P2: `status = policy_CLC_verified_report_provenance_incomplete` — đã kiểm `policy_id`/SHA policy/SHA CLC/`estimator_id`/`round_id = 5`/checkpoint `765f50fb…`; `runtime_profile_constructor: passed`; kiểm identity dòng S1 đầu tiên trên máy P2: `passed`; chưa kiểm toàn bộ S1/widget thật; **không có GT/weights/S1, không sửa file nguồn**.
- **Kết quả chính:** policy `9630a97df923` giờ được xác minh từ **hai nguồn độc lập** (máy chạy ACE — Cường gửi 12:00; máy P2 — 16:20) **cùng nội dung byte** → xác thực chéo hoàn tất, đủ điều kiện dùng cho A2 và profile runtime `configs/ace_profiles.json`.
- `test_report_warning` của P2 khớp đúng phát hiện ở Mục 5: snapshot `be061a19…` / lock `240601cb…` vs báo cáo `c59c69ea…` / lock `8db21524…`; snapshot chỉ được giữ ở `audit/`, **không** đặt vào `runs/ace_v2/test_eval.json` và **không** coi là bản Test đã khóa — đúng quy tắc.
- **Còn chờ từ người chạy ACE (đúng đề nghị của P2):** `ace_lock.json`, `test_eval.json` (bản khớp hash báo cáo `c59c69ea…`) và `test_gt_access.log` **đúng bản đã khóa** để hoàn tất bằng chứng A2; kèm S1 bundle vòng 5 tại `runs/pal_v223_archive/round5/p1` để profile runtime sẵn sàng (profile hiện chỉ qua bước "constructor", chưa có S1 thật trên máy P2/P5).

## 8. Gói checkpoint PAL vòng 2–4 từ Nhật Anh (20:16) — hoàn thiện cột PAL của Table 1

Nhận `P2_PAL_Rounds2_4_For_P5.zip` (53,4 MB, `30920ddb…`): 3 checkpoint `last.pt` + `selection.json`/`prepared.json`/`run.json`/`results.csv` từng vòng + `checkpoint_manifest.json` + bản cập nhật runbook + `requirements/correction-test.txt`.

- **Hash & chuỗi chọn khớp toàn bộ:** checkpoint vòng 2 `c72f1b13…` / vòng 3 `f79c0231…` / vòng 4 `0ffd0ceb…` khớp manifest, file thật và tin nhắn P2; **vòng 4 `0ffd0ceb…` trùng độc lập với checkpoint vòng 4 trong kế hoạch ACE** (`runs\pal_v223_archive\round4\p1`); chuỗi train `348644f1 (shared r1) → c72f1b → f79c02 → 0ffd0ceb → 765f50fb (vòng 5)` kiểm tra từng mắt xích ĐÚNG; `test_gt_read = False` mọi vòng, gói không chứa điểm Test/GT/weights vòng 5.
- **Selection vòng 2 của P2 trùng 250/250 với selection.json của P3** (`gt_recovery_events = 0`) — không có ảnh bị thay trong quá trình chuẩn bị.
- **SỬA LỖI ĐẾM `% ảnh lớp hiếm`:** bản cũ (49.6% cho vòng 2) cộng số ảnh theo **từng lớp** từ `pal_report.per_class`, nên ảnh có ≥2 lớp hiếm bị đếm trùng. Đếm đúng theo ẢNH từ GT pool: **vòng 2 = 57.6% (144/250), vòng 3 = 58.0% (145/250), vòng 4 = 47.6% (119/250)**. Các dòng Random vốn đã đếm theo ảnh nên không đổi.
- **Code P5 (commit này):** `merge_pal_checkpoint_rows` + dữ liệu durable `reports/m31_v223/pal_round_checkpoints.json` (vòng 2–5: checkpoint đã train, n_labeled, rare %, Calib mAP P2 ghi, phút train từ `run.json`); `_pool_rare_pct` (đếm per-image); `_load_s3_rows_with_fallback` băm chuẩn hóa LF — hết lỗi CRLF khi repo có file S3 cục bộ; +3 unit test → **suite 19/19 PASSED**.
- **Correction-test của Nhật Anh:** thêm `requirements/correction-test.txt` (pytest/fastapi/httpx) + ghi chú test vào runbook (bản chưa commit của P2, đưa vào Git tại đây); đã cài và chạy `python -m pytest tests/test_correction_counts.py -q` → **22 passed** (khớp báo cáo của P2).
- **Đã regenerate** `results.md` / `al_round_metrics.csv` / `eval_summary.json` / 5 PNG: Table 1 giờ có đủ dòng `pal` vòng 2–5 xen kẽ `random` (checkpoint đã train + rare % + Calib mAP; cột Test để trống chờ S1 Test PAL).
- **Vẫn chờ:** S1 Test vòng 2–5 (+ cache AP), `ace_lock.json`/`test_eval.json` bản khóa/`test_gt_access.log`, bundle vòng 5 cho `correction_estimator fit`, `s1_calib` vòng 5, checkpoint vòng 2–3 của nhánh Random không cần (đã có), `class_report_pool.json`/`inputs.json`/`scores.jsonl`/3 hình.

## 9. Gói `P3_to_P5_Kien_ACE.zip` từ Cường (20:43) — A2/A3 xác minh độc lập PASS + fit Correction Estimator V1

- **Toàn vẹn:** 1.798 file, `sha256sum -c SHA256SUMS.txt` PASS toàn bộ. Khóa ACE đủ **hai thế hệ**: bản mới (`ace_lock` `240601cb…`, `test_eval` `be061a19…`, log `ad998083…`) và bản trước `d960481` (`8db21524…` / `c59c69ea…` / `904c290c…` — đúng bảng §6 cũ) → đóng lại điểm nghi ngờ hash ở Mục 5 (chỉ lock + hash code đổi, chỉ số giống hệt; Cường đã đổi §6 sang bản mới).
- **A2 PASS tuyệt đối:** P5 tự tính lại từ GT bằng `compute_b_full_t04` (đường code đã khớp 100% bảng P4 vòng 1) + S2 vòng 5 — ρ 0.769016 (CI [0.7389; 0.7960]), định tuyến 511/311/175/3, P@50 0.74 / @100 0.67, Brier 0.149946 < 0.174995, ECE 0.0441/0.1570, B_add 0.5624, quality_score 0.997/−0.3503 — **trùng ACE đến từng chữ số** → `ace_round5_p5_check.md` + `ace_round5_p5_verification.json`.
- **A3 PASS 5/5 vòng:** `B_full` TB theo vòng (S1 Test PAL `3_s1/s1_test_round1..5.jsonl` + GT Test): 16.224 / 15.795 / 15.668 / 15.392 / 15.638 — khớp ACE; tổng 16.224/15.795/15.668/15.392/15.638; giảm r1→r4 rồi nhích r5, CI chồng nhau (kết luận ACE giữ nguyên).
- **B1 fit PASS:** `tools/correction_estimator.py fit` với bundle vòng 5 + CLC `6af5029b…` + GT L1250/Calib500 trong gói → artifact `e6df70c3…`, `test: not_run`; Calib500: MAE total_edit_units **4.088** (RMSE 5.655), add_boxes 3.860, hơn baseline median-L; trạng thái `development_calib_only` — kiểm chứng Test chờ protocol chung. Artifacts: `correction_v1_estimator_p5.json` / `correction_v1_calib_report_p5.json` / `correction_v1_evaluation_protocol_p5.json`.
- **Hash chéo PASS:** S1 r5 `ae9bab8c…`, S3 r5 `314e723d…`, policy `6406fb5d…`, CLC `6af5029b…`, inputs `7bd3c487…`, class_report_pool `0fdae332…`, S2 r5 `d7d84e34…`.
- **Còn ngoài gói:** cache AP `conf=0.001` các vòng PAL (P1/Duy) — cột Test của dòng `pal` trong Table 1 vẫn chờ; GT Test đã có từ P4.

## 10. Cache AP Test PAL vòng 1–5 từ Duy (21:29) — Table 1 HOÀN CHỈNH

Nhận `P1_to_P5_PAL_Test_AP.zip`: `ap_test_eval/pal_round{1..5}_predictions.jsonl` + `test_inference.json` + `test.lock.json` + `test_inference_config.json` + README.

- **Xác minh PASS:** `test.lock.json` `dfdec5e1…` và `test_inference_config.json` `8b0cf1cb…` trùng byte với gói Random đã duyệt; S3 gốc `090643b3…`; `weights_sha256` từng dòng trùng checkpoint PAL đã xác minh (r1 `348644f1` shared → r5 `765f50fb`); `class_id ↔ class_name` khớp `class_names_order` (0 lỗi); 1.000 ảnh/vòng; config đúng spec (conf 0.001 / NMS 0.7 / max_det 300 / per-class / rect, Ultralytics 8.4.208).
- **mAP@0.5 Test (quy ước đã khóa `ap_test_prereg_addendum.md`, `compute_map50` bản sao 8.4):**

| Vòng | PAL | Random cùng ngân sách | Δ | Đêm PAL | Đêm Random | Δ |
|---|---:|---:|---:|---:|---:|---:|
| 2 (500) | **31.83%** | 29.70% | +2.13 | **41.73%** | 39.21% | +2.52 |
| 3 (750) | **33.77%** | 32.25% | +1.52 | **46.14%** | 41.80% | +4.34 |
| 4 (1000) | **36.34%** | 33.30% | +3.04 | **43.51%** | 42.55% | +0.96 |
| 5 (1250) | **36.12%** | 34.26% | +1.86 | **45.27%** | 39.93% | +5.34 |

- **Kiểm chứng chéo:** cache vòng 1 (checkpoint shared `348644f1`) cho mAP 25.8538% / đêm 36.7794% — **trùng tuyệt đối** dòng `initial_shared` (hai lần inference độc lập, cùng số liệu).
- **Đã điền durable** qua `pal_round_checkpoints.json` (`map50_all`, `ap50_scope`, `test_evaluated=True`, `test_predictions_verified=True`, hash cache từng vòng) + regenerate `results.md`/CSV/`eval_summary.json`/5 PNG — **Table 1 giờ đầy đủ cả 3 cột cho 10 dòng**; footnote mới ghi rõ nguồn cache AP.
- Kết luận demo: **PAL thắng Random ở cả 4 vòng so sánh được, cả toàn lớp lẫn ô `pedestrian × night`** (cộng thêm bằng chứng class-budget 57.6/58.0/47.6% vs ~18–29%).

## 11. Đối chiếu review runbook của Cường (21:5x) — khớp; đã refit `runs/correction_v1`

- **Cường đối chiếu thẳng code `49c1e23` → HEAD:** runbook + `correction_estimator.py` + `m31_core/correction` + `requirements/correction.txt` không đổi; fit chỉ cần `--bundle/--clc/--gt-root/--out`; PASS của P5 với đúng các file gói là **khớp code** — P5 xác nhận lại bằng `git diff 49c1e23..HEAD` (trên nhánh P5 chỉ thêm 5 dòng ghi chú test-deps từ gói P2, commit `5f7a0eb`; trên `main` không đổi).
- **Đã refit theo đúng đường dẫn mặc định của profile** (`configs/ace_profiles.json` → `runs/correction_v1/estimator.json`) để demo đọc trực tiếp: PASS, cùng số mẫu kết cục (TP 12.235 / delete 4.479 / relabel 254 / resize 6.867 / both 209; 1.227 ảnh add dương); `artifact_id` khác lần fit đầu (`ae21f63e…` vs `e6df70c3…`) do provenance (đường dẫn + thời điểm) — nội dung model giống nhau. `runs/` bị gitignore, artifact ở máy cục bộ.
- **`calib_report` chỉ là số phát triển** (fit trên L, `development_calib_only`) — mọi tài liệu P5 (`ace_round5_p5_check.md`, audit) đã ghi đúng nhãn này, không gọi là kết quả kiểm chứng.
- **Còn pending (theo Cường chỉ ra):** mục 2 demo cần `data/local/ace_round5_setup/ui_demo` + `TRANG_THAI_VA_DEMO.txt` (**Nhật Anh**); mục 3 tìm box thiếu cần `last.pt` vòng 5 sha `765f50fb…` (**Nhật Anh/Leader**); mục 5 `evaluate-proposals` chưa ai chạy trên dữ liệu thật (tùy chọn, cần checkpoint + ảnh).

## 12. Gói demo widget + checkpoint vòng 5 từ Nhật Anh (22:16) — demo đã sẵn sàng phía máy P5

- **`P2_PAL5_Weights_Optional_For_Kien.zip`:** `last.pt` vòng 5 — **SHA-256 trùng từng byte `765f50fb64a1a32eb98d572a7858b83e071af6920253ac344f3fbec225394117`** (checkpoint đã khóa, trùng manifest/ACE plan/S2-S1 r5). Đã đặt đúng `runs/pal_v223_archive/round5/checkpoint/last.pt` theo profile → mục 3 "tìm vùng nghi thiếu" đủ điều kiện (tùy chọn).
- **`P2_ACE_R5_UI_Demo_For_Kien.zip`:** 14 file, `file_hashes.json` PASS. 5 ảnh Pool `00091078-*` (chưa gán nhãn) — byte **khớp `image_sha256` trong bundle S1 vòng 5**; **67 box XML trùng chính xác lớp+tọa độ S1** (làm tròn 2dp, 5/5 ảnh; 13+16+10+18+10); `labels_cvat_raw.json` = 10 định nghĩa nhãn CVAT; S2 tham khảo 5 dòng **khớp S2 gốc `d7d84e34…`** (p_tp theo box_id: 0 lệch).
- **Đã stage đúng đường dẫn runbook/profile:** `data/local/ace_round5_setup/` + checkpoint (cả hai gitignored — ảnh và weights thật không vào Git; `git status` sạch sau khi stage).
- **Giới hạn do Nhật Anh khai báo (đúng, đã ghi nhận):** demo chỉ kiểm tĩnh, **chưa nghiệm thu widget trên CVAT thật**; 5 ảnh cùng tiền tố BDD — chỉ demo luồng thao tác, không đại diện chất lượng; `TRANG_THAI_VA_DEMO.txt` là snapshot setup cũ (commit `3aae77c` trên máy P2), không phản ánh trạng thái máy P5.
- **Các bước còn lại là thủ công của P5** (tự chạy, không nhờ agent): khởi động `server.py`, tạo task CVAT `M31_ACE_R5_DEMO_5` với 10 nhãn, upload `images_round5_5.zip`, import CVAT 1.1 `prelabels_round5.zip`, mở Job → Đánh giá dataset (profile `bdd10_round5`) → review/xóa/hoàn tác trên task demo.
