# Báo cáo thay đổi: ACE review trong widget CVAT

- **Bản cũ:** `main` tại `e40ebd5`, gồm PAL core và bộ ước lượng ACE (chỉ chạy bằng CLI).
- **Bản mới:** `main` tại `55d4177`.

Commit thuộc phần việc này:

| Commit | Nội dung |
|--------|----------|
| `d960481` | Siết pipeline ACE: kiểm định danh S1, liên kết lock giữa các file, ghép box theo `(image_id, box_id)` |
| `3aae77c` | Luồng review ACE trong widget CVAT và API `/m31/ace/*` |
| `55d4177` | Sửa xóa/hoàn tác: gửi shape đầy đủ, phát hiện xung đột theo nội dung |

Commit `99585c8` (merge dữ liệu P4 v2.23: `data/v223/*`, `reports/m31_v223/*`, `tools/build_split_v223.py`, `fault_inject.py`, `edit_cost_v223.py`) là việc của nhánh `v223/data`. Báo cáo này chỉ nhắc tới, không mô tả.

Báo cáo này dùng làm tài liệu để dựng giao diện. Mục 5–7 liệt kê đủ API, dữ liệu trả về và các trạng thái.

---

## 1. Tóm tắt

| | Bản cũ (`e40ebd5`) | Bản mới (`55d4177`) |
|---|---|---|
| Chạy ACE | Chỉ CLI (`tools/pal_score.py`, `tools/ace_*.py`) trên file S1 | Thêm **server API** `/m31/ace/*`: đánh giá cả Job hoặc một ảnh từ widget, chạy nền, dừng và tiếp tục được |
| Kiểm tra đầu vào | Có GT guard. Chưa kiểm round, checkpoint hay run lẫn lộn trong S1 | S1 phải khớp round và checkpoint của CLC và policy, không trộn round/checkpoint/run. Server kiểm thêm sha weights, class mapping và feature mode trước khi chấm |
| Widget CVAT | 2 mục: Pre-label BBox; Xem kết quả PAL (S2) | 3 mục: Pre-label BBox; **Đánh giá pre-label & review (ACE)** (mới); Xem kết quả PAL cũ (S2) |
| Kết quả cho người dùng | File JSONL/JSON | Hàng đợi ảnh, điểm từng box /100, mức ưu tiên, gợi ý tiếng Việt kèm bằng chứng, canvas liên kết hai chiều với CVAT, báo cáo nhãn, nhật ký thao tác, xuất CSV/JSONL/MD |
| Ghi vào CVAT | Chỉ “Thêm BBox” và hoàn tác | Thêm **xóa có kiểm soát** các box đã chọn, có **hoàn tác đầy đủ**, nhật ký thao tác và xác minh bằng GET |
| Phát hiện thay đổi đồng thời | So `version` của CVAT | So **nội dung** (digest shapes/tracks/tags). CVAT 2.74.1 luôn trả `version = 0` |
| Lưu trạng thái | Không | Mỗi lần đánh giá là một thư mục trong `runs/ace_review/<eval_id>/`; widget nhớ phiên qua `localStorage`/`sessionStorage` |
| Test | Test ACE CLI | Thêm 24 test service/API, 61 bước harness trình duyệt; cập nhật test hợp đồng widget |

Không thay đổi: thuật toán chấm (CLC, `score_record`, `ace_block`), policy `9630a97df923`, ngưỡng, checkpoint và dữ liệu. Các file trong lock ACE chỉ sửa ở `d960481` (mục 4.1). Commit `3aae77c` và `55d4177` không đụng tới.

---

## 2. Kiến trúc

### 2.1 Bản cũ

```
S1 predictions.jsonl ──► tools/pal_score.py (CLC) ──► scores.jsonl ──► tools/ace_policy / ace_eval / ace_class_report
                                                                              │
                                                               policy, test_eval, class_report (file)
Widget CVAT (bundle):  Pre-label BBox (/predict → PATCH create)  ·  Xem kết quả PAL S2 (đọc file người dùng chọn)
```

### 2.2 Bản mới

```
┌──────────────────────────── Widget CVAT (web_client/src/*.part → bundle) ───────────────────────────┐
│ 1. Pre-label BBox      2. ACE review (ui/ace-review.js.part)          3. Xem PAL S2 (giữ nguyên)    │
│                          │  hàng đợi · chi tiết ảnh · canvas SVG · chọn/xóa/hoàn tác · báo cáo       │
│                          │                                                                          │
│   CVAT REST (cùng origin, cookie + CSRF)            AI server (127.0.0.1:5000, qua transport/proxy) │
│   GET  /api/jobs/{id}, /labels, /data/meta, frame   GET/POST /m31/ace/...                           │
│   GET  /api/jobs/{id}/annotations/                                                                  │
│   PATCH ?action=create|delete (shape đầy đủ)                                                        │
│   Redux store CVAT: frame hiện tại, ACTIVATE_OBJECT (liên kết box ↔ object CVAT)                    │
└─────────────────────────────────────────────────────────────────────────────────────────────────────┘
                                                        │
               autocvat/api/routes/ace_review.py  (chỉ ánh xạ HTTP → service, lỗi → {error_code, message})
                                                        │
               autocvat/services/ace_review.py
                 Runtime(profile): đọc bundle S1 + CLC + policy, check_compatibility (409 nếu lệch)
                 Store: create / run (thread nền) / resume / stop / status / list / import
                 queue · image_detail · set_review · add_event · cvat_sync(map_frame, diff_frame)
                 work_log · label_report · export · score_detector_output
                        │ dùng lại nguyên (không sửa ở 3aae77c/55d4177):
                        └─ m31_core.pal.scoring.score_record, tools.pal_score.check_identity, m31_core.ace.review_hints.ace_block
                                                        │
               configs/ace_profiles.json  →  profile bdd10_round5:
                 bundle runs/pal_v223_archive/round5/p1 · CLC runs/ace/clc_params.json · policy runs/ace_v2/effort_policy.json
                 gt_reports: Calib class_report_calib.json, Test test_eval.json (chỉ đọc báo cáo tổng, không đọc GT ảnh)
                                                        │
               runs/ace_review/<eval_id>/  (dữ liệu từng lần đánh giá, xem mục 6.1)
```

### 2.3 Nguyên tắc thiết kế (bắt buộc giữ khi làm giao diện)

- `effort_score` là điểm **xếp hạng**, không phải dự đoán thời gian sửa. `effort_validated = false`. Mọi tuyến đều có quyết định `review`; **không bao giờ tự bỏ qua ảnh**.
- `p_tp` là xác suất box là TP (IoU ≥ 0,5, cùng lớp). Bộ chấm ở trạng thái `uncalibrated`. Điểm box = `round(p_tp × 100)`. “Chưa có điểm” luôn kèm lý do và **không bao giờ hiện thành 0**.
- Khi chạy, không đọc GT của ảnh chưa gán nhãn hay GT Test. Báo cáo Calib/Test chỉ là file tổng hợp đã có sẵn.
- Khóa box là `(image_id, box_id)`, không dùng chỉ số mảng. Ánh xạ box ↔ shape CVAT là một-một: cùng nhãn, lệch ≤ 1 px. Trường hợp mơ hồ thì chặn ghi.
- Mọi lệnh ghi CVAT phải: do người dùng chọn, qua hộp xác nhận, kiểm tra đã lưu, kiểm tra nội dung, ghi nhật ký **trước** khi ghi, rồi xác minh bằng GET. Không tự gửi lại.

---

## 3. Luồng xử lý

### 3.1 Đánh giá
1. Người dùng chọn profile, rồi bấm **Đánh giá cả Job** hoặc **Đánh giá ảnh hiện tại**.
2. Widget đọc `/api/jobs/{id}/data/meta` để lấy danh sách frame `{frame, name}`, rồi `POST /m31/ace/evaluations` với `{profile, scope, frames, cvat: {job_id, task_id, annotation_version}}`.
3. Server tạo `eval_id` và trả về ngay. Thread nền chấm từng ảnh: `image_id` lấy từ tên file; ảnh nào không có trong S1 thì đánh `missing`.
4. Widget poll `GET /m31/ace/evaluations/{id}` để lấy tiến độ. Xong thì gửi `cvat-sync` phase `baseline` (ảnh chụp annotation CVAT để ánh xạ box ↔ shape).
5. Server tắt giữa chừng: trạng thái thành `interrupted`; `resume` bỏ qua ảnh đã chấm. Nếu file S1, CLC hoặc policy đổi sha thì lỗi `ACE_INPUTS_CHANGED`.

### 3.2 Review
1. Hàng đợi (`queue`) có phân trang, sắp xếp `risk|effort|quality|frame`, lọc theo lớp/gợi ý/tuyến/trạng thái review/trạng thái chấm.
2. Mở một ảnh: widget gọi `GET images/{image_id}` và chuyển CVAT sang đúng frame. Canvas SVG vẽ ảnh frame cùng các box; bấm box trên canvas, trong danh sách hay trên CVAT đều chọn cùng một box.
3. **Bắt đầu review** đặt `in_review` và bắt đầu đếm thời gian thao tác. Khoảng nghỉ trên 120 s chỉ tính 120 s.
4. **Xác nhận đã review** gửi `status: reviewed` kèm `confirmed_by_user: true`, gửi `cvat-sync` phase `after_review` (ghi nhận thao tác thật), rồi gửi sự kiện `review_time`.

### 3.3 Xóa (bản `55d4177`)
1. Bấm “Chọn xóa” trên từng box, có thể trên nhiều frame. Box được chia ba nhóm:
   - `mapped`: annotation CVAT, sẽ xóa;
   - `unmapped`/`label_missing`: prediction cục bộ, chỉ đánh dấu loại;
   - còn lại: chặn.
2. Hộp xác nhận liệt kê frame, box và shape id. Bấm hủy thì không ghi gì.
3. Kiểm tra: đúng Job, CVAT không còn thay đổi chưa lưu, digest nội dung khớp lần đồng bộ ACE gần nhất, từng shape khớp frame/nhãn/tọa độ.
4. Ghi nhật ký thao tác vào `sessionStorage` (`autocvat_ace_op_journal_v1`), kèm bản sao đầy đủ các shape.
5. Gửi một `PATCH /api/jobs/{id}/annotations/?action=delete` với `{version, shapes: [shape đầy đủ…]}`, timeout 30 s.
6. GET xác minh shape đã mất, ghi sự kiện `widget_delete` (`op_id`, `verified: true`), `cvat-sync` phase `after_delete`, rồi tải lại trang CVAT.
7. Lỗi ở bước nào thì pha nhật ký ghi lại bước đó (mục 7.4). Nút “Kiểm tra lại thao tác dang dở” chạy tiếp các bước còn lại mà **không gửi lại PATCH**.

### 3.4 Hoàn tác
- Lấy lần xóa gần nhất trong `autocvat_ace_delete_undo_v1`.
- Chặn nếu Job đã có shape trùng nội dung, nếu digest Job khác lúc xóa xong, hoặc nếu nhật ký còn mở.
- Gửi `PATCH ?action=create` với shape đầy đủ (bỏ `id`).
- Đọc lại và ghép id cũ → mới **theo nội dung**. Mỗi shape phải có đúng 1 bản thì mới xác minh.
- Ghi sự kiện `widget_undo_delete` (`shapes`, `restored`), rồi `cvat-sync` phase `after_undo`.
- Server truy vết chuỗi hoàn tác về id gốc: shape khôi phục không bị tính là “thêm”, box quay lại trạng thái `mapped` và có điểm lại.

---

## 4. Thay đổi theo file

### 4.1 Pipeline ACE (`d960481`)
| File | Thay đổi |
|---|---|
| `tools/pal_score.py` | `check_identity`: từ chối S1 có round/checkpoint khác CLC hoặc policy, và S1 trộn round/checkpoint/run. GT vẫn bị từ chối trước tiên |
| `tools/ace_lock.py` | Lock v2: `link_errors()` kiểm scores/baseline có trỏ đúng S1, CLC, policy đã khóa không; kiểm `inputs.json`, B_full Calib, báo cáo Pool có cùng file không; Test lock băm từ `--test-lock` và liệt kê đúng id Test của S3 |
| `tools/ace_eval.py` | Chạy kiểm tra liên kết trước khi mở bất kỳ GT nào |
| `tools/ace_policy.py`, `tools/ace_class_report.py`, `m31_core/ace/common.py`, `m31_core/ace/review_hints.py` | Ghép op của matcher và gợi ý theo `(image_id, box_id)`. Trùng `box_id` trong một ảnh là lỗi |
| `tests/test_ace_eval.py`, `test_ace_score.py`, `test_ace_policy.py` | Test hồi quy cho từng điểm trên |

Chạy lại toàn chuỗi ACE cho policy, scores và class report giống từng byte. Riêng `test_eval.json` chỉ khác `lock_sha256`.

### 4.2 Server (`3aae77c`, `55d4177`)
| File | Trạng thái | Nội dung |
|---|---|---|
| `autocvat/services/ace_review.py` | **mới** (~1300 dòng) | Toàn bộ logic: Runtime, Store, queue, chi tiết ảnh, review, sự kiện, đồng bộ CVAT, nhật ký, báo cáo, xuất, nhập, chấm prediction mới |
| `autocvat/api/routes/ace_review.py` | **mới** | 16 endpoint HTTP (mục 5) |
| `autocvat/api/app.py` | sửa 2 dòng | Đăng ký route ACE sau route PAL |
| `configs/ace_profiles.json` | **mới** | Profile `bdd10_round5` |

Riêng `55d4177`:
- `_restored_ids` truy vết bắc cầu;
- `add_event` bắt buộc `op_id`, `verified` và shape đầy đủ, chống ghi trùng;
- `set_review` có thêm `ACE_BOX_DELETED` / `ACE_BOX_ON_CVAT`;
- `removed_counts`, trường `n_boxes_removed` trong hàng đợi.

### 4.3 Widget
| File | Trạng thái | Nội dung |
|---|---|---|
| `web_client/src/ui/ace-review.js.part` | **mới** (~1100 dòng) | Toàn bộ UI ACE |
| `web_client/src/ui/layout.js.part` | sửa | Mục 2 ACE (HTML + CSS); mục S2 đổi tên thành “3. Xem kết quả PAL cũ (S2)” |
| `web_client/src/ui/controller.js.part` | sửa | Sau `/predict` gọi `score-detector` để hiện điểm, hoặc lý do “Chưa có điểm”; khởi động gọi `aceInit()` |
| `web_client/src/cvat/context.js.part` | sửa | `cvatJson` có timeout, lỗi HTTP kèm `status` và lỗi từng trường; thêm `annotationDigest`, `shapeContentKey`, `shapeMatchKey`, `shapeRestorePayload` |
| `web_client/src/cvat/annotations.js.part` | sửa | Hoàn tác “Thêm BBox” gửi shape đầy đủ và so nội dung thay vì version; ghép shape vừa tạo theo nội dung |
| `web_client/sources.json` | sửa | Thêm part `ui/ace-review.js.part` trước `ui/controller.js.part` |
| `devtools_snippet.js`, `extension/bundle.js`, `AutoCVAT_Extension/bundle.js`, `autocvat_widget.user.js`, `releases/AutoCVAT_Extension.zip`, `bundle_manifest.json` | build lại | Sinh từ `tools/propagate_bundle.py`. Hash bundle chuẩn: `6555df05…` → `7344d474…` |

### 4.4 Công cụ, tài liệu, test
| File | Nội dung |
|---|---|
| `tools/prepare_review_demo.py` (mới) | Tạo bộ demo CVAT từ ảnh Pool: XML CVAT 1.1, `labels.json`, `demo_manifest.json` → `runs/ace_demo` (40 ảnh, 618 box) |
| `docs/ACE_review_huong_dan_demo.md` (mới) | Hướng dẫn demo và quy tắc |
| `docs/ACE_xoa_hoan_tac_ban_giao.md` (mới) | Nguyên nhân lỗi xóa trên Job 46, request/response minh chứng, checklist nghiệm thu |
| `tests/test_ace_review_service.py` (mới) | 24 test |
| `tests/contract/bbox_widget.cjs` | Mock CVAT theo bản thật: `version = 0`; xóa chỉ gửi `{id}` thì trả 400 |

---

## 5. API `/m31/ace/*`

Lỗi trả về HTTP status kèm `{"detail": {"error_code": "...", "message": "..."}}`; `message` viết bằng tiếng Việt, hiện được ngay cho người dùng.

| Method | Path | Request | Response chính |
|---|---|---|---|
| GET | `/m31/ace/profiles` | – | `{profiles: [{name, label, ready, error, round_id, policy_id, checkpoint_sha256, effort_validated, n_images_s1}]}` |
| POST | `/m31/ace/evaluations` | `{profile, scope: "dataset"\|"image", frames: [{frame, name}]` hoặc `image_ids: [...], cvat?: {job_id, task_id, annotation_version}}` | Trạng thái (như GET bên dưới) |
| POST | `/m31/ace/evaluations/import` | `{scores_jsonl (text), file_name, profile?, frames?, cvat?, meta?}` | Trạng thái, `state: "imported"` |
| GET | `/m31/ace/evaluations` | – | `{evaluations: [{eval_id, scope, profile, cvat, created_at, state, total, processed, counts}]}` |
| GET | `/m31/ace/evaluations/{id}` | – | `{eval_id, scope, profile, cvat, created_at, state, total, processed, counts: {ok, no_detection, unavailable, failed, missing}, started_at, finished_at, error, provenance}` |
| POST | `…/{id}/resume` | – | Trạng thái |
| POST | `…/{id}/stop` | – | Trạng thái (`interrupted`) |
| GET | `…/{id}/queue` | query: `page`, `page_size` (≤ 200, mặc định 25), `sort` = `risk`\|`effort`\|`quality`\|`frame`, lọc `class`, `hint`, `route`, `review`, `status` | Mục 5.1 |
| GET | `…/{id}/images/{image_id}` | – | Mục 5.2 |
| POST | `…/{id}/review` | `{cursor?: {image_id, box_id}, image_id?, status?: unreviewed\|in_review\|reviewed, confirmed_by_user?, box_decisions?: {box_id: keep\|marked_delete\|none}}` | `review.json` |
| POST | `…/{id}/events` | `{type, ...}`, xem mục 5.3 | Sự kiện đã ghi (`duplicate: true` nếu trùng `op_id`) |
| POST | `…/{id}/cvat-sync` | `{job_id, version, phase, frames: [int], labels: [{id, name}], shapes: [shape CVAT]}` | `{eval_id, images: {image_id: {frame, version, mapping: {box_id: cvat_state}, ops: [...]}}}` |
| GET | `…/{id}/work` | – | Mục 5.4 |
| GET | `…/{id}/report` | – | Mục 5.5 |
| GET | `…/{id}/export` | `part` + `format`: `pre`+`jsonl`\|`csv`, `events`+`jsonl`, `post`+`jsonl`, `report`+`md` | File tải về (`Content-Disposition`) |
| POST | `/m31/ace/score-detector` | `{profile?, model_name, image_id?, image_width, image_height, boxes: [...]}` | Luôn `{status: "unavailable", label: "Chưa có điểm", reasons: [{code, message}], live_endpoint}` (cập nhật 09/12: không còn chấm count do client gửi) |

**Mã lỗi:**

| Nhóm | Mã |
|---|---|
| Tham số, body | `ACE_BAD_PARAM`, `ACE_BAD_BODY`, `ACE_BAD_EVAL_ID`, `ACE_CONFIRM_REQUIRED` |
| Không tìm thấy | `ACE_EVAL_NOT_FOUND`, `ACE_IMAGE_NOT_FOUND`, `ACE_PROFILE_NOT_FOUND`, `MODEL_NOT_FOUND` |
| Đầu vào không khớp | `ACE_INCOMPATIBLE_INPUTS` (409), `ACE_INPUTS_CHANGED`, `ACE_INPUT_MISSING`, `ACE_PROFILE_INCOMPLETE`, `ACE_BUNDLE_INVALID`, `ACE_POLICY_INVALID`, `ACE_PROFILES_INVALID` |
| Trạng thái lần đánh giá | `ACE_EVAL_FINISHED`, `ACE_CANCELLED`, `ACE_INTERRUPTED`, `ACE_SCORE_FAILED` |
| CVAT, box | `ACE_JOB_MISMATCH`, `ACE_BOX_DELETED` (409), `ACE_BOX_ON_CVAT` (409), `ACE_OP_CONFLICT` (409) |
| Nhập file | `ACE_IMPORT_INVALID`, `ACE_DUPLICATE_IMAGE` |

### 5.1 Hàng đợi (`queue`)
```jsonc
{
  "eval_id": "...", "state": "done",
  "totals": {"images_requested": 4, "images_processed": 4, "images_pending": 0,
             "by_status": {"ok": 2, "no_detection": 1, "unavailable": 0, "failed": 0, "missing": 1},
             "boxes": 24, "boxes_scored": 24, "review": {"unreviewed": 4, "in_review": 0, "reviewed": 0}},
  "n_filtered": 4, "page": 1, "page_size": 25,
  "rows": [{
    "image_id": "00091078-c1d32eea", "frame": 0, "name": "bdd/00091078-c1d32eea.jpg",
    "status": "ok",                       // ok | no_detection | unavailable | failed | missing
    "error": null,                        // {code, message} khi status lỗi
    "n_boxes": 18, "n_boxes_removed": 1,  // removed = đã xóa trên CVAT + đã đánh dấu loại
    "classes": ["car", "..."],
    "effort_score": 3.81,                 // = expected_fp; null = chưa có điểm
    "expected_fp": 3.81, "quality_score": 78.8, "effort_proxy": ...,
    "route_proxy": "Hybrid-assisted",     // Full-assisted | Hybrid-assisted | Manual | null
    "reasons": [], "region_hints": [], "hint_counts": {"class_conflict": 1},
    "n_review_boxes": 3, "review_status": "unreviewed",
    "stale": false                        // true = có box đã sửa trên CVAT, điểm cũ hết hiệu lực
  }],
  "next_image": {"image_id": "...", "frame": 2},
  "cursor": {"image_id": "...", "box_id": "..."}   // vị trí review gần nhất
}
```

### 5.2 Chi tiết ảnh (`images/{image_id}`)
```jsonc
{
  "image_id": "...", "frame": 0, "status": "ok", "error": null,
  "image_width": 1280, "image_height": 720,
  "effort_score": 3.81, "quality_score": 78.8,
  "route": {"route_proxy": "Hybrid-assisted", "label": "Kiểm tra tập trung",
            "why": "Tổng rủi ro 3.81 so với ngưỡng policy t50 = 2.51, t85 = 4.35.",
            "effort_validated": false, "validation_note": "...", "decision": "review", "note": "..."},
  "region_hints": [{"label": "...", "note": "..."}],
  "boxes": [{
    "box_id": "00091078-c1d32eea:det:0005", "short_id": 6, "class_name": "truck",
    "xyxy": [566.1, 300.2, 640.0, 380.5],     // pixel ảnh gốc
    "conf": 0.664,                            // confidence detector, KHÔNG phải điểm ACE
    "p_tp": 0.900, "score_100": 90,           // null khi chưa có điểm hoặc đã sửa
    "p_tp_before_edit": null,                 // có giá trị khi box đã sửa: chỉ để đối chiếu
    "unscored_reason": null,                  // ví dụ "Đã sửa thủ công/chưa chấm lại"
    "priority": {"level": "has_hint", "label": "Nên xem (có gợi ý)", "source": "policy: p_tp ≥ t_fp = 0.5; có gợi ý quy tắc"},
    "hints": [{"type": "class_conflict", "label": "Nghi xung đột lớp",
               "suggested_check": "Kiểm tra lớp; có thể cần đổi lớp thay vì xóa.",
               "evidence": {"reason_code": "OTHER_CLASS_OVERLAP_REVIEW", "rule_score": 0.918,
                            "partners": [{"box_id": "...", "short_id": 7, "class_name": "car", "iou": 0.92, "conf": 0.663}],
                            "text": "Chồng lấn box lớp car (IoU 0.92); nhãn cạnh tranh: car."},
               "note": "Bằng chứng của quy tắc gợi ý, không phải kết luận box sai."}],
    "hints_before_edit": [],                  // gợi ý cũ khi box đã sửa
    "competing_class": "car", "score_reasons": [],
    "decision": "none",                       // keep | marked_delete | none
    "cvat": {"state": "mapped", "shape_id": 105, "current_shape_id": 105, "version": 0}
  }],
  "added_shapes_unscored": [{"shape_id": 300, "label": "car", "points": [...], "status": "Đã sửa thủ công/chưa chấm lại"}],
  "review_status": "unreviewed",
  "tp_event": "p_tp ước lượng xác suất box là TP: ...",
  "policy": {"policy_id": "9630a97df923", "thresholds": {"t50": 2.5078, "t85": 4.346},
             "hint_params": {"t_fp": 0.5, "t_dup": 0.8, "t_cc": 0.8, "t_ar": 2.5, "edge_p_tp": 0.7}, "...": "..."}
}
```

### 5.3 Sự kiện (`events`)
| `type` | Trường bắt buộc | Ghi chú |
|---|---|---|
| `widget_delete` | `op_id`, `verified: true`, `shapes` (mỗi shape đủ `id`, `type`, `frame`, `label_id`, `points`) | Kèm `job_id`, `boxes`, `others_unchanged` |
| `widget_undo_delete` | như trên, cộng `restored` (id mới, khác nhau, cùng độ dài với `shapes`) | Kèm `undo_of`, `source_changed` |
| `review_time` | `active_seconds` (0..86400) | |
| `widget_prelabel_import`, `note` | – | |

Gửi lại cùng `op_id` thì được bản cũ kèm `duplicate: true`, không đếm thêm. Cùng `op_id` nhưng khác `type` thì 409 `ACE_OP_CONFLICT`.

### 5.4 Nhật ký thao tác (`work`)
```jsonc
{"observed_ops": {"delete": 0, "add": 0, "relabel": 0, "geometry": 0, "attributes": 0},   // so với baseline, quan sát thật
 "per_image": {"<image_id>": {"frame": 0, "version": 0, "ops": {...}, "observed_at": "..."}},
 "widget_actions": {"widget_delete": 2, "widget_undo_delete": 2, "review_time": 0, "widget_prelabel_import": 0, "note": 0},
 "n_images_synced": 4, "n_images_reviewed": 0, "recorded_active_seconds": 0, "notes": ["..."]}
```

### 5.5 Báo cáo nhãn (`report`)
- `kind: "no_gt_hints"`, `title`, `scope {images, policy_id, checkpoint_sha256}`.
- `classes[]`, mỗi phần tử gồm:
  - `class_name, n_images, n_boxes, n_scored, n_flagged`;
  - `hints` (số theo loại gợi ý), `rates`, `flagged_rate`, `denominator`;
  - `low_evidence` (`true` khi n < 30), `risk_kinds {spurious, class_confusion, geometry}`.
- `missed {images_no_detection, note}`: bỏ sót chỉ là cảnh báo toàn ảnh, không suy ra recall.
- `gt_reports[]`: Calib (500 ảnh, dùng để chọn ngưỡng) và Test (kiểm chứng độc lập). Mỗi phần tử gồm `scope, purpose, available, n_images, header`. `classes[lớp][missed|class_confusion|geometry|spurious] = {k, n, rate, status: confirmed_weak|not_flagged|insufficient_evidence, reason}`.

---

## 6. Đầu ra

### 6.1 Thư mục mỗi lần đánh giá: `runs/ace_review/<eval_id>/`
`eval_id` có dạng `YYYYMMDD-HHMMSS-xxxxxx`. Biến môi trường `AUTOCVAT_ACE_STORE` đổi được thư mục gốc.

| File | Nội dung |
|---|---|
| `request.json` | `schema_version: m31.ace.review_eval.v1`, scope, profile, cvat, danh sách ảnh/frame |
| `provenance.json` | Detector (run, round, checkpoint, class mapping, inference config, đường dẫn và sha S1), scorer (estimator, feature_mode, `tp_iou50_same_class_v1`, sha CLC, `uncalibrated`), policy (id, sha, t50/t85, hint_params), `source` |
| `status.json` | `state`, total, processed, counts, thời gian, error |
| `results.jsonl` | Một dòng mỗi ảnh: `status`, `score` (dòng `m31.pal.score.v1` + khối `ace`, với `conf` thêm vào box), `error`. **Không bị sửa sau khi người dùng chỉnh**: đây là bản “trước sửa” |
| `review.json` | `images[image_id] = {status, boxes: {box_id: decision}, updated_at}`, `cursor` |
| `events.jsonl` | Sự kiện widget, `review_state` |
| `cvat.jsonl` | Ảnh chụp CVAT theo frame (baseline, rồi các lần sau): `phase, job_id, version, frame, image_id, shapes, mapping, ops` |

### 6.2 File xuất
| `part`/`format` | Tên file | Nội dung |
|---|---|---|
| `pre`/`jsonl` | `ace_<id>_truoc_sua.jsonl` | Nguyên `results.jsonl` |
| `pre`/`csv` | `ace_<id>_truoc_sua.csv` | Mỗi box một dòng: `eval_id, image_id, frame, image_status, route_proxy, effort_score, quality_score, box_id, class_name, conf, p_tp, score_100, review_hints, competing_class, x1, y1, x2, y2`. Ảnh không có box vẫn có một dòng |
| `events`/`jsonl` | `ace_<id>_thao_tac.jsonl` | Sự kiện widget/review và ảnh chụp CVAT (không có shapes) |
| `post`/`jsonl` | `ace_<id>_sau_sua.jsonl` | Mỗi ảnh: trạng thái CVAT mới nhất, thao tác quan sát được, quyết định review |
| `report`/`md` | `ace_<id>_bao_cao.md` | Báo cáo Markdown |

### 6.3 Lưu ở trình duyệt
| Key | Nơi lưu | Nội dung |
|---|---|---|
| `autocvat_ace_session_v1` | localStorage | Lần đánh giá, Job, ảnh đang mở, trang, bộ lọc. Dùng để mở lại sau khi tải lại trang |
| `autocvat_ace_sync_digest_v1` | sessionStorage | Digest nội dung Job ở lần đồng bộ ACE gần nhất |
| `autocvat_ace_op_journal_v1` | sessionStorage | Nhật ký thao tác xóa/hoàn tác gần nhất (pha, shape đầy đủ, id trước khi ghi) |
| `autocvat_ace_delete_undo_v1` | sessionStorage | Ngăn xếp các lần xóa đã xác minh, dùng cho hoàn tác |

---

## 7. Các trạng thái (dùng để dựng giao diện)

### 7.1 Lần đánh giá
`queued` Đang chờ · `running` Đang xử lý · `done` Hoàn tất · `failed` Thất bại · `interrupted` Bị dừng (có thể tiếp tục) · `imported` Nhập từ file

### 7.2 Ảnh
- Trạng thái chấm: `ok` đã chấm · `no_detection` không có detection (vẫn trong hàng đợi, tuyến thủ công, cảnh báo xem toàn ảnh) · `unavailable` không chấm được · `failed` lỗi · `missing` chưa có prediction.
- Review: `unreviewed` · `in_review` · `reviewed` (bắt buộc người dùng xác nhận).
- Tuyến: `Full-assisted` Kiểm tra nhanh · `Hybrid-assisted` Kiểm tra tập trung · `Manual` / `null` Kiểm tra đầy đủ/thủ công.

### 7.3 Box
**Mức ưu tiên** (`priority.level`):

| Giá trị | Nhãn | Hiển thị trong widget |
|---|---|---|
| `check_first` | Ưu tiên kiểm tra (p_tp < t_fp) | cam `#ea580c`, nét đứt |
| `has_hint` | Nên xem (có gợi ý) | vàng `#ca8a04` |
| `less_flagged` | Ít bị cảnh báo (không có nghĩa là chắc chắn đúng) | xanh `#4d8f6f` |
| `unscored` | Chưa có điểm | xám, chấm |
| `stale` | Đã sửa thủ công/chưa chấm lại | tím `#a855f7` |

**Gợi ý** (`hints[].type`): `suspected_spurious` Nghi box thừa/sai · `suspected_duplicate` Nghi trùng box · `class_conflict` Nghi xung đột lớp · `localization_mismatch` Nghi vị trí/tỷ lệ box cần kiểm tra. Ngoài ra `suspected_missed` là gợi ý vùng: Nghi bỏ sót (cảnh báo toàn ảnh).

**Ánh xạ CVAT** (`cvat.state`):

| Giá trị | Ý nghĩa | Ghi CVAT được? |
|---|---|---|
| `mapped` | Khớp đúng 1 shape (`shape_id` gốc, `current_shape_id` hiện tại) | Có |
| `unmapped` | Không có shape: chỉ là prediction | Chỉ đánh dấu loại cục bộ |
| `ambiguous` | Nhiều shape khớp (`candidates`) | Chặn |
| `label_missing` | Job thiếu nhãn | Chỉ đánh dấu loại cục bộ |
| `deleted` / `relabeled` / `geometry_changed` | Đã sửa trên CVAT, điểm hết hiệu lực | Không |
| `not_synced` | Chưa đồng bộ | Chặn |

**Trạng thái hiển thị của box**: tính ở widget, mỗi box chỉ một trạng thái, theo thứ tự ưu tiên:

| Mã | Nhãn | Điều kiện | Canvas / danh sách |
|---|---|---|---|
| `deleted` | Đã xóa trên CVAT | `cvat.state == deleted` | Không vẽ; nằm ở mục “Đã xóa / đã loại” |
| `local_marked` | Đã đánh dấu loại (prediction cục bộ) | `decision == marked_delete` | Không vẽ; nằm ở mục “Đã xóa / đã loại” |
| `deleting` | Đang xóa… | Đang gửi PATCH | Đỏ, nét đứt |
| `delete_failed` | Xóa thất bại: HTTP xxx | CVAT từ chối | Đỏ, viền đứt |
| `selected` | Đã chọn xóa (chưa ghi) | Có trong danh sách chọn | Đỏ, nét đứt |
| `edited` | Đã đổi lớp / chỉnh tọa độ trên CVAT | `relabeled` / `geometry_changed` | Màu `stale` |
| `kept` | Đã giữ | `decision == keep` | Màu theo mức ưu tiên |
| `present` | – | Còn lại | Màu theo mức ưu tiên |

Nút theo trạng thái: “Giữ”/“Bỏ giữ” và “Chọn xóa”/“Bỏ chọn xóa” chỉ hiện với `present`, `kept`, `selected`, `delete_failed`. Không bao giờ hiện “Giữ” cạnh “Đã xóa”; server cũng chặn bằng `ACE_BOX_DELETED`. Ô **“Trước sửa”** hiện mọi prediction ban đầu, màu xám, chỉ xem.

### 7.4 Pha nhật ký thao tác xóa/hoàn tác
| Pha | Ý nghĩa | Còn “mở”? |
|---|---|---|
| `pending` | Đã lưu bản phục hồi, chưa ghi | có |
| `failed` | CVAT trả lỗi HTTP, hoặc đọc lại thấy chưa ghi | không, làm lại được |
| `unknown` | Mất phản hồi, chưa biết đã ghi hay chưa | có |
| `written` | CVAT trả 2xx, chờ xác minh | có |
| `unverified` | Không đọc lại được CVAT | có |
| `verify_failed` | Đọc lại thấy shape vẫn còn, hoặc khôi phục không đúng 1 bản | có |
| `verified` | GET đã xác nhận | có |
| `log_failed` | Đã xác minh nhưng ghi log ACE lỗi | có |
| `logged` | Đã ghi log | có |
| `sync_failed` | Đã ghi log nhưng đồng bộ ACE lỗi | có |
| `done` | Hoàn tất | không |

Khi nhật ký còn “mở”: chặn xóa và hoàn tác mới, hiện nút “Kiểm tra lại thao tác dang dở”. Chỉ `done` mới được báo là thành công.

---

## 8. Widget: mục 2 “Đánh giá pre-label & review (ACE)”

Id phần tử (tiền tố `autocvat-`):

| Khu vực | Phần tử |
|---|---|
| Chọn nguồn | `ace-profile`, `ace-profile-info`, `ace-eval-job`, `ace-eval-frame`, `ace-evals`, `ace-open`, `ace-resume`, `ace-stop`, `ace-import` (file), `wide` (mở rộng widget) |
| Tiến độ | `ace-progress` (cũng là dòng trạng thái lỗi chung), `ace-provenance`, `ace-totals` |
| Hàng đợi | `ace-queue-box`, `ace-f-class`, `ace-f-hint`, `ace-f-route`, `ace-f-review`, `ace-sort`, `ace-next-image`, `ace-next-box`, `ace-queue`, `ace-prev-page`, `ace-next-page`, `ace-page` |
| Ảnh | `ace-image-box`, `ace-image-title` (có số box hiện có / đã xóa / đã loại), `ace-route`, `ace-show-scores`, `ace-only-review`, `ace-compare` (Trước sửa), `ace-zoom-reset`, `ace-canvas` (SVG `#autocvat-ace-svg`, lớp `#autocvat-ace-layer`, mỗi `rect` có `data-box`, `data-state`), `ace-legend`, `ace-boxes` (thẻ `.ace-box[data-box][data-state][data-active]`), `ace-box-detail` |
| Review | `ace-start-review`, `ace-confirm-review`, `ace-sync`, `ace-observed` |
| Xóa | `ace-delete-box`, `ace-selection`, `ace-delete`, `ace-clear-selection`, `ace-undo-delete`, `ace-op-status` (`data-error`), `ace-op-recheck` |
| Báo cáo | `ace-report`, `ace-work`, `ace-report-box`, `ace-export`, `ace-download` |

Các nút ghi hoặc thay đổi trạng thái (`ace-delete`, `ace-undo-delete`, `ace-op-recheck`, `ace-sync`, `ace-eval-job`, `ace-eval-frame`, `ace-start-review`, `ace-confirm-review`, `ace-clear-selection`) bị khóa khi có thao tác đang chạy.

---

## 9. Gợi ý khi dựng giao diện mới
- Dùng nguyên API ở mục 5. Hàng đợi và chi tiết ảnh đã có sẵn nhãn tiếng Việt (`route.label`, `priority.label`, `hints[].label`, `evidence.text`, `suggested_check`, `note`), nên không cần dịch lại.
- Trạng thái box tính như bảng 7.3. Nguồn dữ liệu: `cvat.state` và `decision` từ server, cộng danh sách chọn và đang xóa ở client.
- Thanh tiến độ: `processed/total` và `counts` từ GET trạng thái. Poll cho tới khi `state` khác `queued`/`running`.
- Màu và chú giải theo bảng 7.3. Luôn hiện nguồn ngưỡng (`policy.hint_params.t_fp`) và dòng `effort_validated = false`.
- Mọi lệnh ghi CVAT nên gọi lại hàm có sẵn (`deleteSelected`, `undoDelete`, `recheckOp` trong `ace-review.js.part`), không viết lại. Phần xác minh và nhật ký nằm trong các hàm này.
- Giao diện mới cũng phải là source `.part` và build bằng `tools/propagate_bundle.py`; không sửa tay bundle.

---

## 10. Kiểm thử (tại `55d4177`)
| Bộ | Kết quả |
|---|---|
| `tests/test_ace_review_service.py` | 24/24 đạt |
| Toàn bộ `tests/` | 235 đạt. 19 lỗi và 7 lỗi thu thập **trùng với bản cũ** (cần server, Node hoặc dữ liệu ngoài). Không có lỗi mới |
| Harness trình duyệt (`runs/ace_widget_harness/single.html`, bundle thật, CVAT giả lập theo 2.74.1) | 61/61 bước (09/12: 69/69 gồm 8 bước chấm ảnh mới) |
| `tests/contract/bbox_widget.cjs` | Đạt qua shim trong trình duyệt. Chưa chạy bằng Node |
| `tools/propagate_bundle.py --check` | PASS |

## 11. Giới hạn, việc còn lại
- **Chưa nghiệm thu trên CVAT thật** luồng xóa/hoàn tác, chuyển frame qua React, chọn object qua Redux và ảnh thumbnail. Checklist ở `docs/ACE_xoa_hoan_tac_ban_giao.md` mục 5. Cần Job demo được phép ghi, không dùng Job 46.
- Prediction mới từ `/predict` luôn “Chưa có điểm”. Cập nhật 09/12: đã thêm luồng chấm ảnh mới `/m31/ace/live/score`, nhưng chỉ bật khi có checkpoint PAL5 và báo cáo đối chiếu đạt; xem `docs/ACE_cham_anh_moi_va_nghiem_thu.md`.
- Box đã sửa tay không được chấm lại. Thao tác chỉ được ghi nhận ở các frame đã đồng bộ.
- Kiểm tra digest là phía client, không phải khóa nguyên tử.
- Nhật ký thao tác nằm trong `sessionStorage`: đóng tab là mất. Bản ghi đã xác minh vẫn còn trong `events.jsonl`.
- API không có xác thực; chỉ chạy server ở `127.0.0.1`.
