# Báo cáo đối chiếu Trước / Sau khắc phục Leakage (Bước 0.7 — v2.23)

> **Thời điểm cập nhật:** `2026-12-09 01:07 (SE Asia Standard Time)`  
> **Người phụ trách (P5):** Đỗ Huy Kiên (`v223/eval`)  
> **Trạng thái:** Đã chạy lại T-13 (`linear_cpu` + `B0`/`B1`) fit hoàn toàn trên `Calib` mới (500 ảnh) và đánh giá trên `Test` mới (1000 ảnh, 10233 box).

## Bảng đối chiếu Trước (Split cũ có leakage) vs Sau (Split v2.23 sạch)

| Chỉ số | Trước — T-13 v3 trên `Tune` cũ (400 ảnh) | Trạng thái số liệu cũ | Sau — Split mới v2.23 trên `Test` |
|---|---|---|---|
| **Chia tách dữ liệu** | Keyframe BDD `val` (tương đương ngẫu nhiên) | Đã xác nhận leakage | Chia theo nhóm phiên + `dHash <= 6`, `Test` khóa SHA-256 |
| **`B0` (`mean(conf)`) — Box Brier / AUROC** | `0.1908` / `0.8241` | Chưa xác minh provenance | `0.1769` / `0.7854` |
| **`B0_readout` — MAE `B_full` / Spearman ρ** | `3.6018` / `0.8095` | Chưa xác minh provenance | `4.8216` / `0.744537` |
| **`B1` (`health_score` cap) — Box Brier / AUROC** | `0.1921` / `0.8235` | Chưa xác minh provenance | `0.177` / `0.7854` |
| **`B1_readout` — MAE `B_full` / Spearman ρ** | `3.5674` / `0.8073` | Chưa xác minh provenance | `4.8228` / `0.744255` |
| **`linear_cpu` — Box Brier / AUROC / Acc@0.5** | `0.1147` / `0.8334` / `0.8297` | Chưa xác minh provenance | `0.1522` / `0.8021` / `0.7607` |
| **`linear_cpu` — MAE `B_full` / Spearman ρ** | `3.5395` / `0.8023` | Chưa xác minh provenance | `4.7868` / `0.749531` |
| **Tổng `B_full` T-04 primary (`0.50/0.75`)** | `4.046` *(300 Test cũ)* | Dữ liệu cũ `bdd10_best.pt` | `16224` *(1000 Test mới)* |
