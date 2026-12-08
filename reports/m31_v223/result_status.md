# Bảng gán trạng thái các số liệu và kết quả cũ (Bước 0.6 — v2.23)

- **Ngày kiểm toán:** 08/12/2026
- **Người phụ trách:** P4 — Phạm Mạnh Hùng
- **Phạm vi:** Rà soát toàn bộ số liệu trước v2.23 trong repo (`data/manifest.jsonl`, T-02 → T-15, v2.17 → v2.22) theo 3 trạng thái quy định tại Bước 0 của kế hoạch v2.23:
  1. **Đã xác nhận leakage** — có bằng chứng định lượng ảnh đánh giá (hoặc ảnh cùng phiên video / gần trùng) đã xuất hiện ở tập train / tune / calib; **không dùng số đó** để báo cáo.
  2. **Chưa xác minh provenance** — thiếu bằng chứng kiểm toán độc lập về nguồn gốc checkpoint hoặc tính độc lập của tập kiểm thử; chỉ được trình bày như kết quả thăm dò, **không dùng để khẳng định khả năng tổng quát**.
  3. **Đã kiểm tra trong phạm vi xác định** — đã xác minh trong giới hạn kỹ thuật rõ ràng (hiệu năng CPU, hình học thuần túy, toàn vẹn định dạng).

---

## 1. Bằng chứng kiểm toán rò rỉ trên split cũ (`data/manifest.jsonl`, 2.000 ảnh BDD `val`)

Kiểm tra trực tiếp `data/manifest.jsonl` (`MetaTrain = 1.000`, `Tune = 400`, `Calib = 300`, `Test = 300`) theo tiền tố phiên ghi hình BDD100K (8 ký tự hex đầu của `image_id`):
- Tổng số tiền tố phiên duy nhất: **`1.747`**.
- Số tiền tố phiên **nằm cắt ngang nhiều tập**: **`134` tiền tố**, phân bố cụ thể:
  - `MetaTrain ↔ Tune`: **48** tiền tố chung (`43` cặp riêng + `2` bộ ba `MetaTrain/Tune/Test` + `2` bộ ba `Calib/MetaTrain/Tune` + `1` tiền tố nằm ở cả 4 tập).
  - `MetaTrain ↔ Calib`: **30** tiền tố chung (`23` cặp riêng + `2` + `4` + `1`).
  - `MetaTrain ↔ Test`: **36** tiền tố chung (`29` cặp riêng + `2` + `4` + `1`).
  - `Calib ↔ Test`: **14** tiền tố chung; `Tune ↔ Test`: **16** tiền tố chung; `Calib ↔ Tune`: **11** tiền tố chung.
- **Nguyên nhân gốc:** Ở T-02 (`data/split_registry.json`), `scene_id` bị đặt bằng `bdd100k_keyframe_name` (mỗi ảnh thành một nhóm riêng) và chưa có bước lọc near-duplicate bằng `dHash`/embedding, dẫn tới chia ngẫu nhiên theo ảnh bất chấp cùng phiên video.

---

## 2. Bảng trạng thái từng số liệu / kết quả cũ

| Hạng mục / Nguồn | Số liệu đã báo cáo trước v2.23 | Trạng thái | Căn cứ cụ thể & cách xử lý trong báo cáo v2.23 |
|---|---|---|---|
| **T-13 v3 — ML Estimator (`track_a_light_linear`)**<br>`reports/m31_t13_v3/selection.json`, `M31_Architecture_Deep_Dive_Report_v2.22.md` | Trên `Tune` (400 ảnh): `MAE_B_full = 3.555`, `box_auroc = 0.8316`, `box_brier = 0.1149`, `box_ece = 0.0088` | **Đã xác nhận leakage** | Fit trên `MetaTrain` (996 ảnh) và chấm trên `Tune` (400 ảnh) có **48 tiền tố phiên BDD100K trùng nhau** giữa `MetaTrain` và `Tune`, chưa kiểm tra near-duplicate, đồng thời dùng pre-label từ `bdd10_best.pt` chưa xác minh provenance độc lập. **Không dùng số liệu này**; P5 chạy lại T-13 trên split sạch v2.23 ở Bước 0.7 (`before_after.md`). |
| **T-14 — Split Conformal `C90`**<br>`reports/m31_t14/calibration.json`, `policy.json` | Trên `Calib` (300 ảnh): `q = 7.8101`, `mean residual = 3.7785`, `median = 3.0902` | **Đã xác nhận leakage** | Tính phần dư trên `Calib` (300 ảnh) bằng estimator fit trên `MetaTrain`, trong khi `MetaTrain` và `Calib` có **30 tiền tố phiên BDD100K chung** (vi phạm giả thiết trao đổi được / độc lập với tập train). **Không dùng ngưỡng `q = 7.81`** cho v2.23. |
| **T-03 — Benchmark detector `bdd10_best.pt`**<br>`reports/m31_t03/selection.json`, `detector_benchmark.csv` | Trên `Tune200`: `AP50 = 54,00%`, `common_scope AP50 = 55,39%`, `edit_units = 1.807` | **Chưa xác minh provenance** | Không có rò rỉ chéo nội bộ vì chỉ inference trên `Tune200`, nhưng nguồn gốc checkpoint `dronefreak/bdd100k-yolo26s` mới dẫn từ README bên thứ ba, thiếu log train gốc và tệp `.pt` cục bộ (chi tiết ở `reports/m31_v223/provenance.md`). Đồng thời `bdd10_best.pt` đã học trên toàn bộ BDD `train` nên **đã xác nhận leakage** nếu dùng cho Active Learning v2.23 → đã loại khỏi v2.23 (Q5). |
| **T-07 — Profiler hiệu năng CPU & T-10 Smoke kỹ thuật**<br>`reports/m31_t07/perf_cpu.csv`, `docs/m31/demo/Mentor_Report_M1.md` | CPU p50 `89,6 ms` / p95 `122,0 ms` (`bdd10_best.pt`); Smoke 100 ảnh XML round-trip `0.0 px`, latency p50 `111,22 ms` | **Đã kiểm tra trong phạm vi xác định** | Chỉ đo thời gian suy luận phần cứng và độ toàn vẹn xuất/nhập XML, không khẳng định chất lượng tổng quát hóa của model. Giới hạn: đo trên CPU máy T-07 với checkpoint cũ `bdd10_best.pt`. |
| **T-04 — Matcher công sửa `0.50/0.75` & đối chiếu R2**<br>`tools/m31_t04_compare/`, `reports/m31_t04_policy_decision_20261203/` | Primary `pair_iou = 0.50`, `keep_iou = 0.75`, `B_full = delete + add + relabel + resize + 2*both`; đối chiếu 20 ảnh Tune | **Đã kiểm tra trong phạm vi xác định** | Định nghĩa hình học thuần túy (ghép 1:1 Hungarian), không huấn luyện model nên không phát sinh leakage. Giữ nguyên làm hợp đồng đo công sửa thật `B_full` trong v2.23 (Q10). |
| **v2.19–v2.22 — Xử lý FP nhãn thủ công & Flip-TTA / SAM 3 Critic**<br>`reports/M31_FalsePositive_Fix_and_TTA_Scientific_Report.md`, `M31_Architecture_Deep_Dive_Report_v2.22.md` | Kịch bản giao thông VN: FPR `100% → 0%`, Recall tiêm lỗi `3/3`; Flip-TTA hạ `6/6` nhiễu đơn chiều `< 0.30`; luồng SAM 3 critic | **Chưa xác minh provenance** | Bộ kiểm tra VN nhỏ chưa qua chia nhóm video và luồng SAM 3 critic chưa đi qua cổng `check_grouped_split_leakage`. Chỉ trình bày như kiểm thử thăm dò/chức năng; không thay thế phép kiểm chứng tiêm lỗi có kiểm soát trên tập Test v2.23 (Bước 6.4). |
| **Đánh giá landmark khuôn mặt (`dataset_100`)**<br>`reports/dataset_100_final/summary.json` | `detection_rate = 93,0%`, `pck_10px = 86,65%` (`20` calib / `80` val) | **Chưa xác minh provenance** | `summary.json` ghi rõ *"Subject independence is not established"* (chưa chứng minh độc lập người chụp giữa 20 calib và 80 val). Nằm ngoài phạm vi PAL BBox v2.23, không đưa vào kết quả chính. |

---

## 3. Tóm tắt quy tắc sử dụng trong báo cáo và slide v2.23

1. **Loại bỏ hoàn toàn khỏi khẳng định kết quả chính:** mọi số liệu `MAE`, `AUROC`, `Brier`, `ECE`, `q` của T-13/T-14 trên split cũ 2.000 ảnh (`Đã xác nhận leakage`).
2. **Thay thế bằng kết quả v2.23 sạch:** chạy trên split mới `data/v223/split_manifest.jsonl` (`10.000 pool / 500 calib / 1.000 test`, `0` rò rỉ tiền tố phiên BDD, `0` near-duplicate `dHash ≤ 6` / `cosine ≥ 0.93`, khóa Test SHA-256) với detector **YOLO11s pretrained COCO** fine-tune từ đầu (Q5).
3. **Các số liệu cũ `Chưa xác minh provenance`** (như T-03 `AP50 = 54%` hay smoke VN) chỉ được nhắc kèm nhãn thăm dò / bối cảnh lịch sử nếu cần, tuyệt đối không dùng để chứng minh hiệu quả của v2.23.
