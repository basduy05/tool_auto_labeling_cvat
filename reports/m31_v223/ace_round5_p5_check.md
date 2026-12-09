# Kiểm chứng độc lập P5 cho ACE vòng 5 + fit Correction Estimator V1 (nhận gói `P3_to_P5_Kien_ACE.zip` của Cường, 20:43)

> **Người kiểm (P5):** Đỗ Huy Kiên · **Thời điểm:** `2026-12-09 20:55 (UTC+07:00)` · **Nhánh:** `v223/eval`
> **Gói:** `P3_to_P5_Kien_ACE.zip` (65,1 MB) — 1.798 file, **`sha256sum -c SHA256SUMS.txt`: PASS toàn bộ**.

## 1. Kết luận

**A2 — xác minh độc lập trên Test vòng 5: PASS tuyệt đối.** P5 tính lại **từ GT** bằng đường code riêng (`compute_b_full_t04` — chính hàm đã đối chiếu khớp 100% bảng P4 ở vòng 1) và ghép `expected_fp`/`p_tp` từ S2 vòng 5: **mọi chỉ số trùng ACE đến chữ số thập phân** (bảng dưới). **A3 — `B_full` theo vòng 1→5: khớp cả 5 vòng** (16.224 / 15.795 / 15.668 / 15.392 / 15.638). **B1 — Correction Estimator V1 đã fit thành công phía P5** theo đúng runbook (artifact `e6df70c3…`, `test: not_run`).

## 2. Khóa ACE — hai thế hệ, khớp cả hai bảng hash

| File | Bản mới (`1_khoa_ACE/`) | Bản trước `d960481` (`ban_truoc/`) |
|---|---|---|
| `ace_lock.json` | `240601cb830dc08c…` | `8db21524ddaced99…` (= §6 cũ của `ACE_Ket_Qua.md`) |
| `test_eval.json` | `be061a193decd6e3…` | `c59c69eaea66966c…` (= §6 cũ) |
| `test_gt_access.log` | `ad998083b81a1b0a…` | `904c290c28a0491c…` (= §6 cũ) |

→ Giải mã xong điểm nghi ngờ ở lần kiểm trước: bản trong zip lúc 12:00 là **bản chạy lại sau `d960481`**; README của Cường xác nhận chỉ `lock_sha256` + hash code trong lock đổi, **mọi chỉ số giống hệt**; bảng §6 đã đổi sang bản mới. Nghịch lý hash — **đóng lại**.

## 3. A2 — đối chiếu chỉ số vòng 5 (P5 tự tính vs `test_eval.json` của ACE)

| Chỉ số | P5 tự tính | ACE | Khớp |
|---|---|---|---|
| ρ(`expected_fp`, `B_full`) | 0.769016 (p=3.64e-196, n=1000) | 0.769016 (p=3.64e-196) | ✓ |
| CI 95% bootstrap theo `group_id` (2.000 lần, seed 31) | [0.7389; 0.7960] | [0.7389; 0.7960] | ✓ |
| Định tuyến Full-assisted | n=511 · TB `B_full` 10.29 · trung vị 9 · B_add 6.49 · tỷ lệ 0-box 0.39% | 511 · 10.29 · 9 · 6.49 · 0.39% | ✓ |
| Định tuyến Hybrid-assisted | n=311 · 18.62 · 18 · 10.11 | 311 · 18.62 · 18 · 10.11 | ✓ |
| Định tuyến Manual | n=175 · 26.10 · 25 · 13.22 | 175 · 26.10 · 25 · 13.22 | ✓ |
| Định tuyến no_boxes | n=3 · 7.33 (toàn add) | 3 · 7.33 | ✓ |
| Precision@50 / @100 (ngưỡng `B_full ≥ 24`, nền 18%) | 0.74 / 0.67 | 0.74 / 0.67 | ✓ |
| Brier `p_tp` / conf (12.536 box, nhãn TP IoU≥0.5 cùng lớp greedy theo conf) | 0.149946 / 0.174995 | 0.149946 / 0.174995 | ✓ |
| ECE `p_tp` / conf | 0.0441 / 0.1570 | 0.044 / 0.157 | ✓ |
| `B_add` share | 0.5624 | 0.562412 | ✓ |
| `quality_score` coverage / ρ vs `B_full` | 0.997 / −0.3503 | 0.997 / −0.3503 | ✓ |

Artifact: `ace_round5_p5_verification.json` (cùng thư mục). Không có ảnh `needs_adjudication` trong Test r5 (ACE ghi `n_excluded = 0` — khớp).

## 4. A3 — `B_full` theo vòng 1→5 (S1 Test PAL từ `3_s1/`, GT Test của P4)

| Vòng | Checkpoint (đã xác minh) | P5 tự tính — TB `B_full` | ACE | Tổng | add | B_existing |
|---|---|---|---|---|---|---|
| 1 | `348644f1…` (shared r1) | **16.224** | 16.224 | 16.224 | 10.659 | 5.565 |
| 2 | `c72f1b13…` | **15.795** | 15.795 | 15.795 | 9.851 | 5.944 |
| 3 | `f79c0231…` | **15.668** | 15.668 | 15.668 | 9.546 | 6.122 |
| 4 | `0ffd0ceb…` | **15.392** | 15.392 | 15.392 | 9.416 | 5.976 |
| 5 | `765f50fb…` | **15.638** | 15.638 | 15.638 | 8.795 | 6.843 |

→ **Khớp 5/5 vòng.** Giảm nhẹ r1→r4 rồi nhích lại r5; các CI (ACE) chồng nhau — đúng kết luận của ACE: *chưa thấy cải thiện có ý nghĩa qua các vòng*. Lưu ý: S1 r1 của archive (`ea67a7b6…`) khác byte với S1 r1 Random mà P1 gửi (`5a5a61a3…`) nhưng `B_full` vòng 1 trùng tuyệt đối (16.224) → nội dung box tương đương.

## 5. B1 — Fit Correction Estimator V1 phía P5 (runbook `Correction_Counts.txt`)

```
python -X utf8 tools/correction_estimator.py fit --bundle 2_bundle_round5/bundle \
  --clc 4_ace/clc_params.json --gt-root 2_bundle_round5/data_root --out correction_v1_p5
```

- **PASS**, không đụng Test (`test: not_run`), artifact `e6df70c3…`; fit trên **L1250 + Calib500** (GT do Cường gửi trong gói; Test KHÔNG có trong gói — đúng quy tắc).
- Mẫu kết cục box: TP 12.235 · delete 4.479 · relabel 254 · resize 6.867 · both 209; 1.227 ảnh có add dương.
- **Calib 500 (development only):** MAE theo thành phần — delete 1.092 · edited_boxes 1.313 · relabel 0.413 · resize 1.297 · both 0.193 · **add_boxes 3.860 (RMSE 5.367, bias −0.78)** · visible_edit_units 1.388 · **total_edit_units 4.088 (RMSE 5.655, bias −1.348)**. Baseline median-L thua model ở hầu hết thành phần (delete 1.756; edited 2.496).
- Artifacts: `correction_v1_estimator_p5.json` (15,9 KB — coefficients), `correction_v1_calib_report_p5.json`, `correction_v1_evaluation_protocol_p5.json` (cùng thư mục); `gt_access_log.json` (270 KB) giữ cục bộ.
- Trạng thái: `development_calib_only` — chưa có kiểm chứng Test cho B1; protocol độc lập cần cả nhóm chốt trước khi chấm Test (không tune lặp trên Test).

## 6. Vẫn còn ngoài gói (không thuộc P3)

- **Cache AP `conf=0.001`** cho các vòng PAL 2–5 theo `P5_to_P1_Test_Spec` — việc của **P1 (Duy)**; P5 chỉ có S1 `conf ≥ 0.3` nên **cột `mAP@0.5 Test` / `AP@0.5 ô phạm vi` của dòng `pal` trong Table 1 vẫn chờ mục này**.
- GT Test — P4 (Hùng) đã giao riêng, P5 đã có từ trước.

## 7. Đối chiếu chéo hash chủ chốt (đều PASS)

`predictions.jsonl` (S1 r5) `ae9bab8c…` · `split_manifest.jsonl` (S3 r5) `314e723d…` · `effort_policy.json` `6406fb5d…` · `clc_params.json` `6af5029b…` · `inputs.json` `7bd3c487…` · `class_report_pool.json` `0fdae332…` · S2 vòng 5 `d7d84e34…` — trùng khớp mọi nguồn trước đó (ACE_Ket_Qua §6 bản mới, gói 12:00, gói 16:20 của P2, kế hoạch ACE §2.2).
