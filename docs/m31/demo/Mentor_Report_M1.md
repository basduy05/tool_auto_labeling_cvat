# Báo cáo M1 · M31 × AutoCVAT (MVP 04/12/2026)

- **Ngày chốt:** 03–04/12/2026 · **Phạm vi:** MVP (Rules B1 heuristic + Detector BDD10 đã khóa) · **Hạn gửi Mentor:** trước 15:15 ngày 04/12/2026

## Tóm tắt

Nhóm đã hoàn thiện và kết nối trọn vẹn luồng **AutoCVAT v2.16.0 (`server.py` + widget M31 + `m31_core` + `detector_adapter`)** sử dụng **checkpoint BDD10 đã khóa `weights/bdd10_best.pt` (`sha256: 47a879aff374...`)** đủ 10 lớp. Hệ thống đã vá các lỗi evaluator của baseline (`T-05`), vá cổng extension proxy `image_base64` trên CVAT HTTPS (`T-10`), chuẩn hóa T-04 v2 (`0.50/0.75` kèm báo cáo đối chiếu `0.10/0.50`), và chạy kiểm chứng thật trên 100 ảnh MVP cùng 30 ảnh demo (`MetaTrain`/`Tune`, 0 rò rỉ `Calib/Test/Pilot`). Luồng R2 gồm **ML Estimator (`T-13`)**, **Split Conformal (`T-14`)** và **Release Candidate (`T-15`)** triển khai tiếp cho mốc 10/12.

## Trạng thái các hạng mục MVP

| Hạng mục | Trạng thái | Bằng chứng |
|---|---|---|
| Baseline AutoCVAT 2.16.0 & GT Guard (T-01, T-05) | **Done** | Endpoint `/m31/audit`, vá evaluator sai lớp & COCOeval, pass `tests/test_m31_t05.py` |
| Dữ liệu, split & T-04 v2 (T-02, T-04) | **Done** | 2.000 ảnh dev (`0` leak giữa 5 split), `B_full = 27.170` (`0.50/0.75`) kèm đối chứng `16.569` (`0.10/0.50`), `17/17` tests pass |
| Khóa detector `bdd10_best.pt` (T-03, T-07) | **Done** | `reports/m31_t03/selection.json` (Tune200 AP50 `54,00%`), `reports/m31_t07/perf_cpu.csv` |
| Luật B0/B1 & router heuristic (T-09) | **Done (draft uncalibrated)** | `configs/rules_v1.json`, `m31_core/router_rules.py`, pass `tests/test_t09_*.py` |
| Tích hợp MVP, HTTPS proxy & smoke 100 ảnh (T-10) | **Done API/Batch; Chờ thao tác live CVAT trên trình duyệt** | `reports/m31_t10/mvp_smoke.json` (100/100 ảnh, XML round-trip `0.0 px` error), pass `tests/test_t10_mvp.py` |
| Review nghiệm thu & Bộ demo 30 ảnh (T-11, T-12) | **Done** | `reports/m31_t11/MVP_acceptance.md`, `docs/m31/demo/` (30/30 ảnh MetaTrain/Tune chạy bằng `bdd10_best.pt`) |

## Số liệu đã đo và phân loại trung thực

| Chỉ số | Giá trị | Loại số liệu |
|---|---|---|
| Benchmark detector `bdd10_best.pt` trên Tune200 (10 lớp BDD10) | AP50 `54,00%`, CPU mean `270,17 ms` | **Đo thật (T-03)** |
| Profiler CPU `bdd10_best.pt` (batch 1, `imgsz=640`, n=100) | trung vị `89,6 ms`, p95 `122,0 ms` | **Đo thật (T-07)** |
| Smoke MVP 100 ảnh (`bdd10_best.pt` + B1 heuristic) | 1.445 raw boxes, `82 Hybrid / 18 Manual`, XML round-trip `0.0 px`, latency CPU p50 `111,22 ms` | **Đo thật (T-10)** |
| Bộ demo 30 ảnh mới (`bdd10_best.pt`, 23 MetaTrain + 7 Tune) | 391 boxes (10/10 lớp), median CPU `144 ms`, p95 `211 ms` | **Đo thật (detector) / Minh họa (score)** |
| T-04 `B_full` bản v2 (`IoU 0.50 / 0.75`; đối chiếu `0.10 / 0.50`: `16.569`) | **`27.170`** edit-units (`MetaTrain 13.686 / Tune 5.256 / Calib 4.182 / Test 4.046`) | **Đo thật offline** |
| Estimator ML (T-13), Conformal `q` (T-14), TimeSaved Pilot | Chưa dùng trong M1 | **Đang triển khai cho R2 (10/12)** |

## Việc tiếp theo cho R2 (04–10/12)

1. Xác nhận live click **Preview → Apply → Undo → Export XML** trên CVAT task test (`T-10`) và quay video dự phòng (`T-12`).
2. Hoàn tất huấn luyện & ablation Estimator CPU (T-13), hiệu chuẩn Split Conformal trên `Calib` + khóa policy (T-14), và đóng gói Release Candidate (T-15).
3. Chạy Pilot 3 điều kiện (30 ảnh × 3 annotator = 90 sessions) với telemetry `import/annotate/export/qc/rework` và kiểm tra F1 hậu QC $\ge 98\%$.
