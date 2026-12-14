# Bản đồ code AutoCVAT PAL/BBox

Ngày triển khai: 08/12/2026; xuất phát từ commit `402bb3f`. Sau yêu cầu gỡ phần ngoài kế hoạch, ứng dụng chỉ còn hướng BBox/PAL.

```mermaid
flowchart LR
    A[server.py / launcher cũ] --> B[autocvat/api/app.py]
    B --> C[api/routes]
    C --> D[services]
    D --> E[detector_adapter.py]
    D --> F[m31_core]
    H[web_client/src] --> I[tools/build/extension.py]
    I --> J[widget / extension / userscript / ZIP]
    J --> C
    J --> K[CVAT PATCH create / undo delete]
```

| Công việc | Nguồn cần sửa |
| --- | --- |
| API, state/cache, CLI server | `autocvat/api/app.py` |
| Đường dẫn và alias BBox | `autocvat/config.py` |
| Phạm vi đã loại và mã lỗi | `autocvat/profiles.py` |
| Model catalog, load/cache/identity | `autocvat/services/model_service.py`, adapter gốc |
| BBox inference và mapping | `autocvat/services/inference_service.py` |
| Validation chung multipart/JSON | `autocvat/services/inference_requests.py` |
| Predict/load-model/evaluate API | `autocvat/api/routes/inference.py` |
| QA, audit, batch/dataset, export | Các module cùng tên trong `api/routes/` và `services/` |
| Chống leakage | `api/routes/mining.py` gọi helper `m31_core/embedding_mining.py` |
| CVAT context, ảnh frame, bảo toàn annotation | `web_client/src/cvat/` |
| Extension proxy HTTP/HTTPS | `web_client/src/api/transport.js.part`, `extension/content_bridge.js` |
| Đọc S2 PAL | `web_client/src/api/pal-results.js.part` |
| Giao diện và thao tác | `web_client/src/ui/` |
| Build/version/ZIP | `tools/build/extension.py`, `tools/bump_version.py`, `tools/release_docs.py` |

`server.py` là facade tương thích. Khi import, nó trả về cùng runtime module với `autocvat.api.app`; monkeypatch như `server.load_model` tiếp tục được service sử dụng. Các module có `bind(runtime)` để chuyển code mà vẫn giữ hợp đồng gọi cũ. State/cache còn tập trung ở app; chưa chuyển sang kiến trúc hoàn toàn không có state chung.

Frontend dùng 7 mảnh `.js.part` trong cùng IIFE, chưa phải ES modules độc lập. Chỉ builder được ghép theo `web_client/sources.json`; không import riêng từng mảnh. Bản tách đầu giống byte nguồn cũ; sau yêu cầu thu gọn, widget đã được thay bằng giao diện BBox/S2, nên không còn tuyên bố parity giao diện cũ.

Face/pose/segmentation, SAM3/critic API, Cohere, Hub/mascot, Road, camera/LiDAR, update/autostart và mining policy legacy đã được gỡ khỏi runtime/UI. `compat` chỉ giữ spelling CLI, không khôi phục chức năng. API thuộc phạm vi gỡ trả 410; các API BBox, QA, dataset, export, telemetry và chống leakage cần cho đề tài vẫn được giữ.

Giữ adapter, No-GT guards, matcher T-04, baseline T-13/T-14, exporter, các source đóng băng và lệnh nghiên cứu đang bị pin. `m31_core/sam3_critic.py` và notebook SAM3 còn ở hồ sơ nghiên cứu vì benchmark cũ vẫn tham chiếu; ứng dụng không import chúng. CLI cũ chuyển từ `AutoCvat.py` sang `tools/cli/auto_cvat.py`; tiếp tục giữ `nodes/Inference.py`, `nodes/AnnotMaker.py`, `elements/Element.py` vì đường BBox/export vẫn còn caller.

Thuật toán PAL mới theo phân công P1–P5 chưa được thêm trong refactor. Xem [runbook](../runbooks/Develop_and_Verify.md) và [báo cáo kiểm tra](../../reports/refactor/IMPLEMENTATION.md).

## Qwen3-VL trong Studio

- `tools/start_qwen_local.py` khởi động Ollama và Studio cục bộ.
- `autocvat/services/vlm_client.py` kiểm tra cấu hình, quyền gửi, giới hạn và phản hồi HTTP.
- `autocvat/services/vlm_grounding.py` kiểm tra kết quả theo lớp và lọc vùng trùng ngay trong một lượt đánh giá Qwen.
- `autocvat/services/vlm_missing.py` cắt, ghép ô và chọn vùng YOLO11s cho chế độ cắt từng box.
- `autocvat/services/vlm_schema.py` kiểm tra ID, lớp và hình học. `vlm_review.py` dựng đầu vào và tính công sửa.
- `ace_dataset.py` phân phiên, `scoring_queue.py` cố định cấu hình, `ace_web_cvat.py` chọn nháp khi kiểm tra bản gửi.
- `tests/test_vlm_review.py` dùng client giả, không cần tải model.
