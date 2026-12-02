# M31 × AutoCVAT — Baseline T-01 & Phân biệt Lệnh Hiện Có / Lệnh Sẽ Xây

> **Trạng thái hiện tại (T-01, 01/12/2026):** Đã chốt baseline AutoCVAT `v2.16.0`, kiểm kê runtime/weights/CPU, chốt schema & `scope_policy.json`, và lập kế hoạch rollback. **Mã nguồn M31 (`m31_core/`, `detector_adapter.py`, M31 CLI, M31 endpoint, bảng M31 trên widget) CHƯA được xây ở bước này** (thuộc T-05, T-06, T-09).

---

## 1. Lệnh HIỆN ĐÃ CÓ & ĐÃ KIỂM CHỨNG (AutoCVAT v2.16.0)

Các lệnh sau tồn tại thực tế trong `VINAI/autotools/AutoCVAT` và đã chạy kiểm chứng trong T-01:

1. **Khởi động AutoCVAT API Server (port `5000`, FastAPI, 26 routes):**
   ```powershell
   Start_AutoCVAT_Server.bat
   # hoặc trực tiếp:
   python server.py
   ```
2. **Kiểm tra server đang chạy & widget JS:**
   ```powershell
   Invoke-RestMethod http://127.0.0.1:5000/health
   Invoke-RestMethod http://127.0.0.1:5000/status
   Invoke-RestMethod http://127.0.0.1:5000/coco_classes
   ```
3. **Chạy Batch CLI truyền thống của AutoCVAT (COCO ZIP export):**
   ```powershell
   python AutoCvat.py --help
   python AutoCvat.py --img_folder="images" --weights="yolo11m.pt" --yaml_pth="config.yaml"
   ```
4. **Chạy bộ test lõi AutoCVAT (đã pass 15/15):**
   ```powershell
   python -m pytest test_qa_audit.py test_universal_autoqc.py test_golden_dataset.py -v
   ```
5. **Đồng bộ widget bundle (từ nguồn chuẩn `web_client/devtools_snippet.js`):**
   ```powershell
   # Chỉ cập nhật extension/bundle.js + web_client/autocvat_widget.user.js:
   python tools/propagate_bundle.py
   # Đồng bộ đầy đủ cả AutoCVAT_Extension/bundle.js + AutoCVAT_Extension.zip + SHA commit:
   python tools/sync_and_clean.py
   # Kiểm tra cú pháp JS:
   node -c web_client/devtools_snippet.js
   node -c extension/bundle.js
   node -c AutoCVAT_Extension/bundle.js
   ```

---

## 2. Lệnh & Thành phần M31 SẼ XÂY (CHƯA TỒN TẠI ở T-01)

Không được xem các lệnh/module dưới đây là đã chạy được cho đến khi hoàn thành T-05 / T-06 / T-09 / T-15:

- `m31_core/` — Lõi ước lượng chất lượng, edit-units (`B_full`), `N_GT_supported`, Conformal interval và 3-way router (`Full-assisted` / `Hybrid-assisted` / `Manual`) + `qc_flag` (dự kiến T-05, T-09, T-13, T-14).
- `detector_adapter.py` — Adapter chuẩn hóa output về tọa độ `xyxy` ảnh gốc, `confidence` trong `[0.0, 1.0]`, trả đủ `model_requested`, `model_resolved`, `weights_sha256`, `class_names_source` và fail-closed khi thiếu weights (dự kiến T-05).
- **M31 Audit Batch CLI** — Lệnh batch dùng chung `detector_adapter` + `m31_core` trên ảnh hoặc prediction cache (dự kiến T-05).
- **Sửa lỗi evaluator & model identity trong `server.py`** — Vá ghép đúng lớp ở `:3845`, thay `map50` giả ở `:3894` bằng COCOeval (cần cài `pycocotools` vào Python 3.14), và bỏ silent fallback ở `:830` cho chế độ benchmark (dự kiến T-05).
- **Endpoint M31 & Bảng M31 trong Widget** — Endpoint M31 trên FastAPI (từ chối GT ở inference) và bảng preview/apply/undo 3 chế độ trên `web_client/devtools_snippet.js` (dự kiến T-05, T-06, T-10).

---

## 3. Danh mục hồ sơ T-01 đã xuất

- [autocvat_baseline_manifest.json](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31/autocvat_baseline_manifest.json) — Snapshot version `2.16.0`, commit `e6b1077`, parity hash widget, 26 routes, 5 lỗi baseline đã ghi nhận.
- [runtime_inventory.json](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31/runtime_inventory.json) — Python `3.14.4`, Ultralytics `8.4.215`, Torch `2.13.0+cpu`, 12 CPU cores, 31.72 GB RAM, thiếu `pycocotools`, SHA-256 & class names thực của mọi weights, chênh lệch `/health` vs ổ đĩa, kết nối CVAT.
- [readiness.json](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31/readiness.json) — Trạng thái sẵn sàng và các blocker/câu hỏi cần chốt (CVAT auth, BDD100K data, `pycocotools`, giờ rảnh 5 thành viên, tiêu chí BTC).
- [scope_policy.json](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31/scope_policy.json) — Quy định scope `bdd10` vs `coco7_bdd10_fallback`, cấm đánh tráo lớp, chuẩn `xyxy` + `confidence 0..1`, từ chối GT ở inference.
- `schema/` — 4 JSON Schema:
  - [prediction_normalized.schema.json](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31/schema/prediction_normalized.schema.json)
  - [m31_inference_request.schema.json](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31/schema/m31_inference_request.schema.json)
  - [m31_core_output.schema.json](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31/schema/m31_core_output.schema.json)
  - [pilot_telemetry.schema.json](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31/schema/pilot_telemetry.schema.json)
- [baseline_smoke_log.json](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31/baseline_smoke_log.json) — Log chạy thật server `/health`, `/status`, `/coco_classes`, `/widget.js`, `AutoCvat.py --help`, `node -c`, `TestClient` `/predict`, tái hiện lỗi `:830` & `:3845`, và `pytest` 15/15 PASS.
- [rollback.md](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31/rollback.md) & [baseline_dirty_working_tree.patch](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31/baseline_dirty_working_tree.patch) — Kế hoạch rollback và patch sao lưu nguyên trạng working tree.
