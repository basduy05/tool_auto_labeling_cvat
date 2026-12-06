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

### Hỏi Cohere về kết quả audit

1. Tạo khóa trong [Cohere Dashboard](https://dashboard.cohere.com/api-keys). Trong widget, mở **Cấu hình → Cài đặt khóa Cohere**, hoặc mở tab **Cài đặt** của M31 Hub cục bộ. Dán khóa rồi bấm **Lưu khóa**. Để đổi khóa, nhập khóa mới ngay trong **Cấu hình** rồi lưu lại.
2. Audit dataset ZIP hoặc Task/Job CVAT, rồi bấm **Hỏi Cohere** trong kết quả. Chọn toàn bộ kết quả hoặc một mục trong hàng đợi QA.
3. Trong **Toàn Job**, chọn **Xem Frame** ở danh sách frame cần kiểm tra. AutoCVAT nhảy đến đúng frame, đánh dấu khung ảnh và mở popup có chỉ số, dấu hiệu cần rà và giải thích của Cohere nếu đã cấu hình khóa.
4. Trong tab **Hỏi Cohere** ở Hub, hỏi vì sao mục được ưu tiên, nên kiểm tra lỗi nào trước hoặc cần bổ sung dữ liệu gì. Các câu hỏi tiếp theo dùng lại tối đa ba lượt hỏi đáp gần nhất cùng phạm vi.

Server lưu khóa trong tệp cục bộ `m31/cohere_api_key.local` đã được Git bỏ qua. Biến môi trường `COHERE_API_KEY` được ưu tiên khi đã cấu hình. AutoCVAT dùng Cohere Chat V2 với Command A. Nội dung gửi đi gồm chỉ số audit, mục QA đã chọn, câu hỏi và lịch sử gần đây. Ảnh, box, đường dẫn, tên tệp và token CVAT ở máy. Độ chính xác, số lỗi bỏ sót thực và nguyên nhân gốc cần được kiểm chứng bằng rà soát riêng. Cohere không thay đổi annotation hoặc Quality Gate.

## 2. Thành phần M31 đã dựng ở `T-05` và `T-09`

Đã có và đã kiểm chứng ở nhánh `feat/m31-t05`:
- `detector_adapter.py` — Chuẩn hóa `xyxy` ảnh gốc, `confidence` `[0, 1]`, kiểm tra SHA-256 & `model.names`, fail-closed khi thiếu weights, đọc/ghi prediction cache.
- `m31_core/` — `guards.py` (từ chối GT ở inference), `evaluator.py` (ghép cùng lớp + `COCOeval`/`N/A`), `estimator.py` (heuristic B0 scaffold + 3-way router + `qc_flag`), `exporter.py` (tái dùng `COCOConverter` + CVAT XML 1.1 + round-trip check), `cli.py` (`python -m m31_core.cli audit-cache|infer-and-audit|eval-offline`).
- `server.py` — Vá evaluator (`:3845`), `load_model` trả `requested/resolved/hash/class_names` & fail-closed (`strict=True`), `/health` trả `installed_models` + `model_catalog`, thêm `POST /m31/audit`.

T-09 đã triển khai B0/B1, router ba route + QC, `configs/rules_v1.json`, nối metadata API/CLI và fixture. Policy vẫn là draft/uncalibrated, cần Hùng review; xem [T09_IMPLEMENTATION.md](T09_IMPLEMENTATION.md) để biết công thức, nguồn ngưỡng, lệnh chạy và giới hạn. Không tự đánh dấu WBS Done.

Chưa thuộc phần bàn giao T-09: bảng M31 preview/apply/undo trên widget (`T-06`), live CVAT round-trip (`T-10`), learned estimator (`T-13`) và Split Conformal 90% (`T-14`).

T-13 hiện đã có bản CPU thử nghiệm trên nhánh riêng: loader No-GT features, classifier/regressor, so B0/B1/ML trên Tune, artifact có hash và opt-in core/CLI. Kết quả, lệnh tái lập và giới hạn nằm ở [T13_IMPLEMENTATION.md](T13_IMPLEMENTATION.md). T-04/T-13 còn chờ người review; chưa công bố learned release hoặc CVAT integration.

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

T-13 v2 đã chạy trên bản sửa lớp GT cục bộ theo bản rà Nhật Anh, chờ Hùng xác nhận: [báo cáo v2](../reports/m31_t13_v2/T13_V2_BAO_CAO.html). V1 vẫn được giữ để đối chiếu.

Đã nhận T-04 v2 và chạy T-13 v3 theo exact upstream hashes: [báo cáo](../reports/m31_t13_v3/T13_BAO_CAO_T04_V2.html). Chờ reviewer T-13; giữ v1/v2 để đối chiếu.
