# Biên bản Review Dữ liệu & Nghiệm thu MVP (T-11)

- **Ngày review:** 03/12/2026
- **Nhánh:** `feat/m31-r2`
- **Detector đã khóa:** `weights/bdd10_best.pt` (`sha256: 47a879aff374b22093da1744812f15b8b586e3b15b7a9b52a099f4c7d1e43ac0`, scope `bdd10` 10 lớp)

## 1. Kiểm tra Toàn vẹn Dữ liệu & Scope

| Tiêu chí T-11 | Kết quả | Bằng chứng |
|---|---|---|
| Kiểm tra leak 4 split dev + Pilot (T-02) | **PASS** (10/10 cặp `scene_id_overlap=0`, `image_sha256_overlap=0`) | `python scripts/check_t02_manifest.py --root .` |
| Chuẩn hóa T-04 đúng v2 Hùng/Nhật Anh (`0.50 / 0.75`, 4 GT Tune) & đối chiếu 2 ngưỡng (`0.10 / 0.50`) | **PASS** (2.000 ảnh dev, `eligible_for_fit=996`, `17/17` pytest pass, `targets_review.csv` đã giải nén) | [evaluator_regression.json](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/releases/T04_v2_20261203/evaluator_regression.json), [dual_threshold_comparison.md](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/reports/m31_t04/dual_threshold_comparison.md), [targets_review.csv](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/reports/targets_review.csv) |
| Chống rò rỉ 30 ảnh Demo (T-08 / T-12) | **PASS** (23 MetaTrain + 7 Tune; 0 Calib/Test/Pilot) | `python tools/build_m31_demo.py --check --split ...` |
| Chặn GT ở inference online | **PASS** (trả HTTP `400` cho cả `prediction` JSON, `image_base64` proxy JSON, multipart) | [test_t10_mvp.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/tests/test_t10_mvp.py), [test_t09_api.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/tests/test_t09_api.py) |
| Zero-box, unsupported classes, raw preservation | **PASS** (zero-box → `quality_score=null`, `route=Manual`; COCO7 giữ nguyên `person` là unsupported; `raw_immutable=True`) | [test_t09_rules.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/tests/test_t09_rules.py), [test_t10_mvp.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/tests/test_t10_mvp.py) |

## 2. Phân loại Chỉ số (Integrity Audit)

| Chỉ số | Giá trị hiện có | Phân loại | Ghi chú |
|---|---|---|---|
| T-04 `B_full` bản v2 (`0.50 / 0.75`, đối chứng `0.10 / 0.50`: `16.569`) | **27.170** trên 2.000 ảnh (`MetaTrain 13.686 / Tune 5.256 / Calib 4.182 / Test 4.046`) | **Measured (offline GT)** | Có báo cáo đối chiếu song song hai ngưỡng; không phải TIDE canonical |
| T-10 smoke 100 ảnh (`bdd10_best.pt`) | 1.445 raw boxes, `82 Hybrid / 18 Manual`, XML round-trip error `0.0 px`, latency CPU p50 `111.22 ms` | **Measured (CPU thật)** | Snapshot chia sẻ giữa Manual / Base / M31 |
| T-12 demo 30 ảnh (`bdd10_best.pt`) | 391 boxes, 10 lớp, median CPU `144 ms`, p95 `211 ms` | **Measured (detector) / Illustrative (score B0)** | Score/effort ở M1 là heuristic, chưa phải ML/Conformal |
| T-13 Estimator ML & T-14 Conformal `q` | Chuyển qua thực hiện ở Phase 2–3 | **Pending R2** | Dùng B1 rules ở MVP (`interval_status=uncalibrated`) |
| Thời gian tiết kiệm người gán nhãn (Pilot) | Chưa chạy | **Unavailable** | Dành cho Pilot 09/12 |

## 3. Khuyến nghị Go / No-Go MVP

- **Quyết định kỹ thuật: GO cho luồng Backend / Core / CLI / Extension API (`bdd10_best.pt` + B1 heuristic + XML round-trip)** với ghi chú **1 điều kiện thực địa trước demo 21:15 ngày 04/12**:
  - Người trình bày chạy thao tác **Preview → Apply → Undo → Export XML** trực tiếp trên **CVAT task test** ở trình duyệt (`python server.py --restart`) để chốt phần `live_cvat_browser_roundtrip` trong [cvat_roundtrip.json](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/reports/m31_t10/cvat_roundtrip.json). Nếu lúc demo mạng/CVAT gặp sự cố, sử dụng ngay bộ 30 ảnh + `overlays/` + XML tại `docs/m31/demo/` và công bố rõ trạng thái `integration_pending`.
