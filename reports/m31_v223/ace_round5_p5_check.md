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

## 8. B2 — CHỐT hiệu chỉnh `p_tp` (fit CHỈ trên Calib vòng 5, Test chấm một lần)

Quyết định của P5 (B2 — `Huong_Sua_Bam_De_Tai.md`): **chọn Platt scaling**, artifact `b2_p_tp_calibration_p5.json`.

| Trạng thái | Test Brier | Test ECE | mean p vs TP rate |
|---|---:|---:|---|
| Trước (p_tp thô, `uncalibrated`) | 0.149946 | 0.044129 | 0.7869 vs 0.7523 (quá tự tin) |
| **Sau Platt** — `p_tp_platt_calibr5` | **0.147948** | **0.019582** | 0.7549 ≈ 0.7523 ✓ |
| Sau isotonic | 0.148263 | 0.022733 | 0.7547 ≈ 0.7523 ✓ |

- Fit **chỉ trên Calib 500** (6.650 box, TP rate 0.7669); Test 12.536 box chấm một lần, không tune. Calib in-sample Brier 0.136051 — khớp `pal_report` của P3 (0.136) ✓.
- Kết luận: **Platt giảm ECE hơn một nửa (0.0441 → 0.0196)** và hết lệch quá tự tin; Brier cải thiện khiêm tốn (+0.002). `calibration_id = p_tp_platt_calibr5` — **đề xuất P3 tích hợp từ vòng/s2 tiếp theo**; S2 vòng 5 đã phát hành giữ nguyên `uncalibrated` theo hợp đồng (không sửa S2 đã phát hành).

## 9. A3 — `B_full` theo vòng: PAL vs Random (hình chính mới thay mAP)

`fig_bfull_by_round_p5.png` (cùng thư mục `plots/`) + `a3_bfull_by_round_p5.json` — T-04 primary trên cùng 1.000 ảnh Test khóa, CI 95% bootstrap theo `group_id` (1.000 lần, seed 31):

| Vòng (ngân sách) | PAL `B_full` TB [CI] | Random `B_full` TB [CI] | PAL − Random |
|---|---|---|---:|
| 1 (250) | 16.224 [15.54; 16.86] | 16.224 [15.59; 16.90] | 0 (cùng checkpoint) |
| 2 (500) | 15.795 [15.17; 16.37] | 16.057 [15.39; 16.67] | **−0.26** |
| 3 (750) | 15.668 [14.99; 16.31] | 15.840 [15.20; 16.46] | **−0.17** |
| 4 (1000) | 15.392 [14.73; 16.06] | 15.708 [15.11; 16.37] | **−0.32** |
| 5 (1250) | 15.638 [15.04; 16.35] | 16.051 [15.34; 16.71] | **−0.41** |

- **PAL ít công sửa hơn Random ở cả 4 vòng so sánh được** (−0.17 → −0.41 thao tác/ảnh ≈ −1.1% → −2.6% tương đối); Random hầu như không giảm theo vòng (vòng 5 còn tăng trở lại 16.05).
- Kết hợp mAP (PAL cao hơn +1.5 → +3.0 điểm ở mọi vòng): pre-label của PAL **vừa chính xác hơn vừa ít công sửa hơn** — đúng thông điệp đề tài.
- **Trình bày trung thực:** các CI giữa PAL/Random **chồng nhau** (chênh lệch nhỏ so với biến thiên giữa nhóm) → ghi "ít công sửa hơn đều nhưng chưa reject được ở mức 95% theo bootstrap thô"; xu hướng nhất quán 4/4 vòng + mAP là bằng chứng chính.

## 10. Trình tự A4 — sắp xếp lại bằng chứng (đã đủ nguyên liệu, thứ tự trình bày đề xuất)

1. **M31 chấm từng pre-label** (`p_tp`, `quality_score`, `expected_fp`) → **ước lượng công sửa** (`effort_score`, B2: Platt `p_tp_platt_calibr5`) → **định tuyến** (`route_proxy`; Full 10.3 / Hybrid 18.6 / Manual 26.1 — đã xác minh độc lập).
2. **Bằng chứng:** Brier 0.1499 → 0.1479 sau hiệu chỉnh (ECE 0.0441 → 0.0196) · ρ 0.769 (CI nhóm) · P@50 0.74 / @100 0.67 · bảng định tuyến · gợi ý theo box (spurious P 0.53/R 0.37) · tiêm lỗi Bước 6.4 · **A2/A3 xác minh độc lập PASS** (`ace_round5_p5_check.md`).
3. **PAL và vòng AL:** hình chính **`fig_bfull_by_round_p5.png`** (công sửa giảm theo vòng, PAL < Random 4/4) + `% lớp hiếm` 57.6/58.0/47.6% vs ~18–29% + Table 1 mAP (PAL cao hơn 4/4) — mAP chuyển phụ lục.
4. **Giới hạn:** `effort_score` không thấy add (56% `B_full`) · `p_tp` S2 vòng 5 vẫn `uncalibrated` (Platt là đề xuất chờ tích hợp) · một detector/một dataset · precision Calib lạc quan · CI PAL–Random chồng nhau.
