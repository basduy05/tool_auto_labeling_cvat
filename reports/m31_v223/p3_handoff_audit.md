# Báo cáo tiếp nhận & kiểm chứng gói PAL từ P3 (`P3_to_P2_round1_v2.zip`)

> **Thời điểm kiểm tra:** `2026-12-09 00:24 (SE Asia Standard Time)`  
> **Người thực hiện (P5):** Đỗ Huy Kiên (`v223/eval`)  
> **Run / Source Round:** `shared_round1_seed31_p1` (vòng `1` → chọn vòng `2`) · Checkpoint SHA-256: `348644f1d17d`

## 1. Kiểm chứng hợp đồng S2 & chống lộ dữ liệu

- **Kiểm tra schema `s2_assessment.schema.json` + `no_ground_truth`:** **11500 / 11500** dòng hợp lệ 100% (`pool=10000`, `calib=500`, `test=1000`).
- **Khớp `split_manifest_sha256`:** `True` (`090643b3b9f3...`).
- **Kiểm tra tập chọn vòng 2:** `250` ảnh mới (`labeled_ids=500`), **0 ảnh `calib`/`test` lọt vào tập chọn**.
- **Tỷ lệ chọn lớp hiếm (`train/bus/motorcycle/bicycle/rider`):** `49.6%` (`124/250` ảnh — motorcycle=31, rider=31, bicycle=31, bus=31, truck=31).
- **Ảnh 0-box (`quality_score=null`):** `test=11`, `pool=46`, `calib=0`.

## 2. Khóa ngưỡng `Calib` (`effort_policy_id`) & CLC vòng 1

- **Trạng thái trong `assessments.jsonl` gốc:** `calibration_status='uncalibrated'`, `effort_proxy=null` (`EFFORT_POLICY_NOT_LOCKED`).
- **Ngưỡng `effort_policy_id` đang khóa (không chạm `Test`):** `calib_efp_q50_q85_r1:8d142ac66964`
  - `low`: `expected_fp < 1.685983` (`p50 Calib`)
  - `medium`: `1.685983 <= expected_fp < 3.259670`
  - `high`: `expected_fp >= 3.259670` (`p85 Calib`)
- **Diagnostic `Calib` holdout từ P3 (`500` ảnh, `5561` box):** Brier tổng = `0.1447` (TP rate `0.7664`); riêng lớp `pedestrian` (`n=346` box) Brier = `0.1684`.
- **Hệ số CLC (`lius_clc_v1:ee2f7b2c9ab6`):** Đã trích xuất và chuẩn hóa cho Fig. 2 tại `clc_params_r1.json` (`pedestrian` dùng CLC riêng: `189 TP / 51 FP`; fallback `pooled`: `2600 TP / 519 FP`).
- **Lớp dùng CLC riêng:** bicycle, car, pedestrian, traffic light, traffic sign, truck · **Lớp fallback `pooled`:** bus, motorcycle, rider, train.

## 3. Ghép nối để chạy `eval_v223.py` trên 1.000 ảnh `Test`

| Đầu vào cần ghép | Dùng để | Trạng thái |
|---|---|---|
| `S1` trên `Test` cùng vòng — P1 (Duy) | lấy `xyxy`, `conf`, `class_name`, `pre_nms_count` qua `box_id` | ĐÃ NHẬN (`P1_to_P5_Random_Test.zip`) — khớp `box_id` **1000/1000** ảnh `Test` của vòng 1; chi tiết `p1_handoff_audit.md` |
| `B_full` / `GT` tập `Test` — P4 (Hùng) | cổng Q11 (`effort_proxy` vs `B_full`), `Precision@k`, Brier trên `Test` | `B_full` Test vòng 1 ĐÃ NHẬN từ `origin/v223/data@4fe6a8d` (1000 ảnh, bảng T-04 primary của P4); `GT Test`: CÓ |

