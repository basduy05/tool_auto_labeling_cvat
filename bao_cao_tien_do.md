# Báo cáo tiến độ triển khai P5 — Nhánh `v223/eval` (Cập nhật Lượt 3)

- **Người thực hiện:** Đỗ Huy Kiên (P5 — Đánh giá offline, thống kê, trực quan hóa & tự sinh báo cáo)
- **Nhánh Git:** `v223/eval` (lượt 1: `72c9983`, tách từ `main` @ `413512c`)
- **Thời gian hoàn thành lượt 3:** `2026-12-08` *(xem nhật ký ở cuối từng phần)*
- **Review chéo dự kiến:** P4 — Phạm Mạnh Hùng (`origin/v223/data` @ `4fe6a8d`)

---

## Lượt 3 — Tiếp nhận gói P3 vòng 1, gói P1 Random Test và artifact P4 đã publish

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

## Hạng mục còn chờ từ các thành viên khác (tính tới 22:50 ngày 08/12)

1. **Từ P4 (Hùng):** `GT` tập `Test` + bảng `B_full` (`edit_cost_v223.py`) + `m31/scope_v2.23.json` + `test_slice_metadata.jsonl` (`timeofday` cho `pedestrian × night`) + kết quả tiêm lỗi bản nhỏ (`fault_inject.py`).
2. **Từ P1 (Duy):** `S1` (`predictions.jsonl`) trên `Calib` & `Test` (cùng 5 vòng Random theo gói `P5_to_P1_Test_Spec.zip` và các vòng PAL) + dữ liệu Fig. 2/Fig. 3.
3. **Từ P3 (Cường):** `S2` (`assessments.jsonl`) trên `Calib` & `Test` đạt chuẩn `validate_pal_contract.py`.
4. **Từ P2 (Nhật Anh):** Các gói bàn giao còn lại cho **`Entropy`** và **`PAL`** (và/hoặc `map50_all`, `ap50_scope` trên `Test` khi có GT `Test`), cộng thêm `rare_class_selected_pct` (có thể tự tính bằng `--pool-gt-dir` nếu có GT pool).
5. **Hoãn theo kế hoạch (Q16/Q17):** `m31_core/third_party/oc_cost.py` tạm hoãn theo Q16; `m31_core/adapters/cleanlab_adapter.py` (ObjectLab) triển khai ngày 10/12 theo Q17.
