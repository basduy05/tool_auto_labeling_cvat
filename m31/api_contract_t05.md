# API Contract Dự Kiến M31 × AutoCVAT (T-05)

## 1. Endpoint mới: `POST /m31/audit`

### Mode A — JSON (`m31.inference_request.v1`)
- **Input:** JSON theo [m31_inference_request.schema.json](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31/schema/m31_inference_request.schema.json) (`prediction` chuẩn hóa `xyxy` ảnh gốc, `confidence` `[0, 1]`).
- **GT Guard:** Từ chối mọi trường `ground_truth`, `gt`, `gt_boxes`, `targets`, `annotations_gt` với **HTTP `400`**.
- **Output:** `{"status": "success", "prediction": ..., "m31_audit": <m31.core_output.v1>}`.

### Mode B — Multipart Upload (Ảnh + Model fail-closed)
- **Form fields:** `file`, `model_name`, `image_id` (opt), `conf` (0.25), `iou` (0.65), `imgsz` (640), `scope_id` (`coco7_bdd10_fallback` | `bdd10`), `export_xml` (`false`).
- **Model identity:** Bắt buộc `strict=True` (trả **HTTP `404`** nếu thiếu weights trên ổ đĩa, không fallback im lặng).
- **Output:** `{"status": "success", "model_identity": {...}, "prediction": <m31.prediction.v1>, "m31_audit": <m31.core_output.v1>, "cvat_xml"?: "..."}`.

---

## 2. Sửa đổi trên các Endpoint AutoCVAT hiện có

- **`GET /health`, `GET /status`:** Bổ sung `installed_models` (chỉ gồm weights tồn tại trên ổ đĩa) và `model_catalog` (`installed: true/false`) để dropdown widget hiển thị rõ `[Installed]` vs `[Not installed]`.
- **`POST /load_model`:** Thêm `strict: bool = Form(False)`, `expected_sha256: Optional[str] = Form(None)`. Trả về `model_requested`, `model_resolved`, `resolved_path`, `weights_sha256`, `class_names`, `fallback_used`. Khi `strict=True` và thiếu weights → **HTTP `404`**; sai SHA-256 → **HTTP `409`**.
- **`POST /qa/golden_dataset/evaluate`:** Mặc định `strict=True` (fail-closed khi thiếu weights), ghép **cùng lớp (`p_lbl == g_lbl`)**, tính `map50_pct` & `ap50_95_pct` bằng `COCOeval` (hoặc `None` + `ap_status="unavailable"` nếu thiếu `pycocotools`), trả kèm `model_requested`, `model_resolved`, `weights_sha256`, `class_names`.

---

## 3. Shared Batch CLI (`python -m m31_core.cli`)

- `python -m m31_core.cli audit-cache --predictions <cache.jsonl> --out <audit.jsonl> [--export-xml <out.xml>] [--export-coco <out.json>]`
- `python -m m31_core.cli infer-and-audit --images <dir|jsonl|img> --model <weights> --out <audit.jsonl> [--cache <cache.jsonl>] [--scope coco7_bdd10_fallback]`
- `python -m m31_core.cli eval-offline --gt-manifest <manifest.jsonl> --predictions <cache.jsonl> [--out <eval.json>]`
