# UI QA Checklist — Tab M31 trong widget AutoCVAT

Ngày lập: 02/12/2026, đối chiếu kế hoạch M31-R2.1 ngày 03/12/2026 · Widget: AutoCVAT 2.16.0 (chưa tăng version) · Hợp đồng dữ liệu: `m31.t01.v0`

## Phạm vi và giới hạn

- **Có gì:** tab **M31** mới trong widget AutoCVAT hiện có. Không tạo app Streamlit thứ hai.
- **Hợp đồng:** widget gọi `POST /m31/audit` của T-05 và đọc `m31.core_output.v1`. `m31FromAudit` đổi phản hồi đó sang dạng nội bộ `m31.t01.v0`, cũng là dạng của cache và [fixture](../../web_client/m31/fixtures/estimate_frames.fixture.json).
- **Log chưa theo schema chung:** widget ghi từng sự kiện theo `autocvat.m31.telemetry.v1`. Schema T-01 `m31.pilot_telemetry.v1` cần một dòng mỗi ảnh, có cả thời gian import, export, QC và sửa lại, mà widget chưa đo. Cần chốt cách đổi trước Pilot (T-19).
- **Đã kiểm chứng ở đâu:** trên **trang CVAT giả lập** chạy trong headless Chrome, dùng nguyên file `devtools_snippet.js` ([tools/check_m31_panel.py](../../tools/check_m31_panel.py)). Trang này có canvas, ô chọn frame, `window.cvat.job` và REST annotations giả lập.
- **Đã chạy trên CVAT thật (02/12, `localhost:8080`, job 5):** mở tab, nạp fixture, báo lỗi khi thiếu API, đổi chế độ, start/pause/end. Có 38 sự kiện trong 2 file telemetry xuất ra, đều hợp lệ với schema. Job này không có nhãn khớp nên **chưa áp dụng/hoàn tác lần nào**.
- **Đã chạy với server thật (03/12):** `server.py` của `main` dbdbfb6 ở cổng 5000, `yolo11m`, một ảnh demo. Widget gọi trực tiếp và đọc đúng phản hồi, hiện 5 box và route Hybrid. Chưa chạy với `bdd10_best.pt` của T-03 vì máy này không có file weights.
- **Chưa kiểm chứng:** áp dụng/hoàn tác trên CVAT thật. Trạng thái: `integration_pending`.

## Bundle

| Mục | Kết quả |
|---|---|
| Nguồn | `web_client/devtools_snippet.js` |
| Canonical bundle hash (SHA-256, xuống dòng LF) | xem `canonical_sha256_lf` trong [bundle_manifest.json](../../web_client/bundle_manifest.json) |
| Kiểm tra `tools/propagate_bundle.py` cũ | **Lỗi:** chỉ ghi `extension/bundle.js` và userscript, **bỏ sót** `AutoCVAT_Extension/bundle.js` và `AutoCVAT_Extension.zip`. Ngoài ra ghi ở chế độ text nên kiểu xuống dòng phụ thuộc hệ điều hành. |
| Bản sửa | Sao chép từng byte sang 4 đích (2 bundle, userscript giữ header, member trong zip), đọc lại và so SHA-256. Lệch thì thoát mã 1. `--check` chỉ xác minh. |
| Xác minh | `python tools/propagate_bundle.py --check` → 4/4 OK |
| Snapshot gốc để rollback | commit `5cda5eb`, snippet SHA-256 (LF) bắt đầu `62313fb24612e333` |
| Patch widget | [widget_m31.patch](widget_m31.patch), áp lên snapshot gốc rồi chạy `propagate_bundle.py` |

## Checklist

Cột **Mock**: kết quả tự động bằng `python tools/check_m31_panel.py`. Cột **CVAT thật**: điền khi chạy tay.

| # | Ca kiểm thử | Kỳ vọng | Mock | CVAT thật | Ảnh |
|---|---|---|---|---|---|
| 1 | Mở tab M31 | Tab riêng, các tab khác ẩn. Có 3 chế độ Manual / Base / M31. | PASS | ☐ | 06 |
| 2 | M31 API tắt, bấm "Gọi API frame này" | Hộp lỗi đỏ nêu URL `/m31/audit`. Nói rõ **không** tự dùng fixture/cache và **không** ghi gì vào CVAT. Nút Xem trước/Áp dụng bị khóa. | PASS | ☐ | 01 |
| 3 | API trả HTTP 500 | Lỗi ghi rõ "HTTP 500" kèm nội dung lỗi. | PASS | ☐ | — |
| 4 | API trả sai hợp đồng (score > 1, bbox ngược) | Liệt kê từng trường sai. Không nạp dữ liệu. | PASS | ☐ | — |
| 5 | Chưa từng gọi API, bấm Cache | Báo không có cache cho job/frame đó. | PASS | ☐ | — |
| 6 | API hợp lệ, rồi tắt API và bấm Cache | Badge chuyển API → CACHE. Cảnh báo cache có thời điểm lưu. | PASS | ☐ | — |
| 7 | Fixture mẫu | Badge "FIXTURE · không phải model thực" và có cảnh báo fixture. | PASS | ☐ | 02 |
| 8 | Bảng score/effort/route/QC | Hiện model thực (tên · version · estimator · đã hiệu chuẩn/UNCALIBRATED), nguồn + latency, scope, quality score, effort [khoảng] + ΔT so với manual, thao tác dự kiến, route, QC flags, số box thô theo vùng. | PASS | ☐ | 02, 05 |
| 9 | Frame UNCALIBRATED, ngoài scope, có nhãn không có trong job | Hiện 3 cảnh báo: uncalibrated, out_of_scope (đỏ), unmapped_label. | PASS | ☐ | 05 |
| 10 | Frame zero-box, route Manual | Cảnh báo ZERO-BOX ("không có nghĩa là ảnh sạch"). Kế hoạch bị chặn, không xem trước được. | PASS | ☐ | 04 |
| 11 | Chế độ M31 | Box xanh và box vùng xám được chọn sẵn. Box xám được tô cam trên overlay để review. Box đỏ bị bỏ chọn nhưng vẫn hiện, có thể tick lại. | PASS | ☐ | 02 |
| 12 | Raw không đổi | Estimate bị `Object.freeze`. JSON trước và sau khi áp dụng giống hệt nhau. | PASS | ☐ | — |
| 13 | Bấm Áp dụng khi chưa xem trước | Nút khóa. Đổi lựa chọn sau khi xem trước thì nút khóa lại. | PASS | ☐ | — |
| 14 | Xem trước | Overlay vẽ đủ box thô (xanh/cam/đỏ). Ghi số annotation đang có trên frame. | PASS | ☐ | 02 |
| 15 | CVAT còn thay đổi chưa lưu | Chặn Áp dụng và Hoàn tác, không gửi PATCH. | PASS | ☐ | — |
| 16 | Áp dụng | Chỉ `PATCH ?action=create`. Annotation có sẵn giữ nguyên từng byte. Nhật ký ghi "tạo N box". | PASS | ☐ | 03 |
| 17 | Hoàn tác M31 sau khi người dùng đã sửa 1 box | Chỉ xóa (`action=delete`) các box M31 còn nguyên. Giữ box người đã sửa và báo lại. Không đụng annotation khác. | PASS | ☐ | 03 |
| 18 | Base | Chọn mọi box thô, không lọc theo vùng. | PASS | ☐ | — |
| 19 | Manual | Không đưa pre-label vào CVAT. | PASS | ☐ | — |
| 20 | Pilot: Bắt đầu khi chưa nhập person | Báo lỗi, không mở phiên. | PASS | ☐ | — |
| 21 | Pilot: đang chạy | Khóa điều kiện, không đổi được chế độ. Đồng hồ chỉ tính thời gian hoạt động. | PASS | ☐ | 06 |
| 22 | Pilot: đổi frame, Tạm dừng, Tiếp tục, Kết thúc | Ghi `image_end`/`image_start` với frame, ảnh, person, condition và `active_ms`. Ghi `pause`, `resume`, `session_end`. | PASS | ☐ | 06 |
| 23 | Telemetry | 31/31 sự kiện khớp [telemetry_schema.json](telemetry_schema.json). Xuất được file `.jsonl`. | PASS | ☐ | — |
| 24 | Bundle | 4 đích khớp SHA-256 với snippet. | PASS | n/a | — |
| 25 | CVAT thật: overlay trùng box khi zoom/pan | Overlay bám canvas `cvat_canvas_background`. | chưa | ☐ | — |
| 26 | CVAT thật: sau Áp dụng/Hoàn tác, canvas và sidebar cập nhật không cần F5 | `triggerCvatCanvasRefresh` chạy đúng. | chưa | ☐ | — |
| 27 | CVAT HTTPS + server HTTP qua extension proxy | **Chưa dùng được:** `smartFetch` đổi ảnh sang JSON `image_base64`, còn `/m31/audit` chỉ nhận ảnh qua multipart. | chưa | ☐ | — |
| 28 | Tên ảnh CVAT khác `image_name` của dữ liệu M31 (vd. upload sai thứ tự) | Cảnh báo đỏ `image_mismatch` ghi cả 2 tên. Khóa Xem trước và Áp dụng. Khi bấm Áp dụng, widget đọc lại tên ảnh từ CVAT một lần nữa trước khi ghi. Không gửi PATCH. Thiếu một trong hai tên thì cảnh báo vàng `image_unverified`. | PASS | ☐ | — |
| 29 | Đổi frame khi đang có lỗi/thông báo của frame cũ | Hộp lỗi và dòng trạng thái được xóa, không còn "Gọi API thất bại"/"Không có cache… frame N" ở frame mới. | PASS | ☐ | — |
| 30 | Calib thiếu: `interval=null`, `interval_status=uncalibrated` (T-14) | Đọc được, hiện UNCALIBRATED. | PASS | ☐ | — |
| 31 | Confidence thang 0..100 của API cũ (T-01, T-07) | Từ chối, nêu rõ box và trường sai. | PASS | ☐ | — |
| 32 | `model.resolved` khác `model.requested` (T-05) | Cảnh báo đỏ SAI MODEL, khóa xem trước và áp dụng. | PASS | ☐ | — |
| 33 | Điểm heuristic B1 (T-09) | Không hiện như P(TP)/P(FP), không áp ngưỡng xác suất. Box không có `zone` thì vào vùng xám. | PASS một phần (fixture frame 2) | ☐ | 05 |
| 34 | Áp dụng lần hai trên cùng frame | Bị chặn tới khi hoàn tác, không tạo box trùng. | PASS | ☐ | — |
| 35 | Phiên Pilot Manual/Base (T-17) | Ẩn score, effort, route, QC của M31. Manual khóa cả nút nạp dữ liệu. | PASS | ☐ | — |
| 36 | Block Pilot (T-19) | `block_id` có trong log của phiên. | PASS | ☐ | 06 |
| 37 | Phản hồi `m31.core_output.v1` của `/m31/audit` (T-05, T-09) | Ghép quyết định theo `box_id`, đổi score 0..100 sang 0..1, gộp cờ AutoQC. Nhận effort null khi ảnh không có box. Từ chối nếu `image_id` khác ảnh đã gửi. | PASS, và PASS với server thật | ☐ | — |

## Request gửi tới `/m31/audit`

Multipart gồm `file`, `image_id`, `model_name`, `scope_id`, và `image_metadata` khi đã chọn đủ thời tiết, bối cảnh, thời điểm. Thiếu metadata thì luật T-09 luôn trả route Manual.

## Dạng nội bộ `m31.t01.v0` (cache và fixture)

Trường bắt buộc đánh dấu ★ ở cuối.

```json
{
  "schema_version": "m31.t01.v0",
  "frame": 0, "image_name": "…",
  "model": { "requested": "yolo11m", "resolved": "yolo11m", "sha256": "…", "version": "…", "estimator": "…",
             "score_kind": "learned | heuristic", "calibrated": true },
  "scope": { "dataset": "bdd100k", "in_scope": true, "conditions": ["day"], "reason": "…",
             "supported_classes": ["car"], "unsupported_classes": ["train"] },
  "quality_score": 0.81,
  "effort": { "b_full": 3, "n_gt_supported": 5, "interval": [1, 5], "interval_status": "calibrated | uncalibrated",
              "expected_edits": { "delete": 1, "add": 1, "adjust": 1, "relabel": 0 } },
  "route": "FULL_ASSISTED | HYBRID_ASSISTED | MANUAL",
  "qc_flags": ["person"],
  "thresholds": { "keep_p_tp": 0.8, "delete_p_fp": 0.7 },
  "boxes": [{ "box_id": "b1", "label": "car", "bbox": [x1, y1, x2, y2], "conf": 0.9, "p_tp": 0.95, "p_fp": 0.02, "zone": "keep|grey|delete (tùy chọn)" }],
  "cache": { "hit": false, "key": "sha256:…" }, "latency_ms": 11
}
```

★ = `frame`, `model.resolved` (hoặc `model.name`), `quality_score` ∈ [0,1] hoặc null, `effort.b_full` (hoặc `expected_time_sec`), `route`, `boxes` (được phép rỗng). `b_full` và `interval` tính theo edit-units, không phải giây. Nếu chỉ có `expected_time_sec` thì `interval` tính theo giây. Không có `zone` và điểm là xác suất: P(FP) ≥ 0.7 → đỏ, P(TP) ≥ 0.8 → xanh, còn lại → xám. Ba tên route cũ (`FULL_PRELABEL`, `PARTIAL_HYBRID`, `MANUAL_CLEAN_SLATE`) vẫn đọc được.

## Cách chạy lại

```powershell
python tools/propagate_bundle.py --check
```

```powershell
python tools/check_m31_panel.py
```
