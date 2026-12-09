# ACE: chấm pre-label của ảnh mới và chuẩn bị nghiệm thu trên CVAT thật

Ngày 09/12/2026 · nhánh `per/nguyen_duc_cuong/9_12_2026` · chưa commit.

## 0. Trạng thái

| Hạng mục | Đã cài | Đã test bằng mock | Đã kiểm chứng với model thật | Đã nghiệm thu trên CVAT thật |
|---|---|---|---|---|
| Chấm ảnh mới (`/m31/ace/live/score`) | Có | Có (detector giả, 17 test) | **Chưa**: máy này không có checkpoint PAL5 | Chưa |
| Bộ trích `pre_nms_count` (`approximate_relaxed_nms`) | Có, 2 biến thể | Có | **Chưa**: chưa chạy `tools/prenms_validate.py` | — |
| `score-detector` không tin count do client gửi | Có (sửa lỗi) | Có | — | Chưa |
| Box đã sửa: không hiện conf, route, effort cũ như điểm hiện hành | Có | Có | — | Chưa |
| Ghi JSON an toàn trên Windows (race đọc/ghi) | Có (sửa lỗi) | Có (12/12 lần chạy liên tiếp) | — | — |
| Xóa / hoàn tác / thêm ứng viên trên CVAT | Có (từ trước) | Có (harness 69/69) | — | **Chưa: CHƯA CHẠY, chờ Job demo** |

**Kết luận ngắn:**
- Luồng chấm ảnh mới đã nối xong đầu-cuối. Nhưng trên máy này nó **luôn trả "Chưa có điểm"**, kèm 2 lý do:
  - `LIVE_WEIGHTS_MISSING`;
  - `LIVE_EXTRACTOR_NOT_VALIDATED`.
- Lý do là thiếu checkpoint 765f50fb và chưa có báo cáo đối chiếu. Đây là chặn đúng thiết kế, không phải lỗi.

## 1. Truy vết: ảnh → điểm trên widget

```
Widget "Chấm ảnh mới"                     (web_client/src/ui/live-score.js.part)
  ├─ GET /api/jobs/{job}/data?type=frame&number=N&quality=original   (chỉ ảnh GỐC; không dùng ảnh nén)
  ├─ GET  /m31/ace/live/status?profile=…   → available | unavailable + lý do (không nạp detector)
  └─ POST /m31/ace/live/score {profile, name, image_base64}
        AR.score_live                      (autocvat/services/ace_review.py)
          ├─ reject_ground_truth(body)     (không nhận GT)
          ├─ live_info: weights đúng sha + báo cáo đối chiếu hợp lệ?  ── không → "Chưa có điểm" + lý do
          ├─ LP.load_detector(weights, sha của bundle, class mapping)  (kiểm sha lại trước khi nạp)
          ├─ LP.run_passes: 2 lượt cùng checkpoint, cùng ảnh
          │     final  : imgsz 640, conf 0.3, iou 0.5 (nms_iou), max_det 300   → box pre-label
          │     relaxed: imgsz 640, conf 0.3, iou 0.99 (relaxed_nms_iou), max_det 1000 (pre_nms_topk)
          ├─ LP.assign_counts: count = số ứng viên relaxed cùng lớp, IoU ≥ 0.5 (pre_nms_assign_iou) với box final
          │     box final không có ứng viên nào → count = None (không gán 0/1) → bộ chấm từ chối
          ├─ LP.build_record: bản ghi dạng S1 m31.pal.prediction.v1, run_id "live:…", box_id "<ảnh>:live:NNNN",
          │     extensions.live = extractor id/version/biến thể, weights sha, class mapping, inference config,
          │     relaxed_nms_iou, sha báo cáo đối chiếu, cấu hình 2 lượt
          └─ AR._score_record (dùng chung với ảnh S1)
                PS.score_record (CLC count_conf) → check_identity (round/checkpoint/policy)
                → RH.ace_block (policy) → correction estimator (nếu có artifact)
        → lưu runs/ace_live/<thời điểm>-<sha ảnh>.json (không lưu ảnh); KHÔNG ghi vào S1/bundle PAL5
```

Tất cả các tham số đều đọc từ `contract_manifest.json` của bundle S1, không có số nào chép tay. Nguồn:
- `inference_config`: `imgsz`, `conf_threshold`, `nms_iou`, `pre_nms_topk`, `pre_nms_assign_iou`, `pre_nms_same_class`;
- `extensions.p1`: `pre_nms_method`, `relaxed_nms_iou`, `detector_class_mapping`.

Thiếu một khóa nào thì trả `LIVE_CONFIG_INCOMPLETE`.

### Vì sao chưa chấm được trên máy này

1. Mã trích `pre_nms_count` của P1 không có trong repo (không nhánh nào có).
   - S1 chỉ ghi `pre_nms_method = approximate_relaxed_nms` cùng các tham số.
   - Mã mới cài **theo khai báo đó**, nhưng chưa biết có trùng 100% với P1 không. Có hai điểm chưa rõ, nên cài cả 2 biến thể:
     - một ứng viên được tính cho mọi box final nó chồng lên (`all_overlaps`), hay chỉ cho box khớp nhất (`best_iou`);
     - S1 có `pre_nms_count ≥ 1` ở cả 152.839 box, nên count gồm cả chính box đó.
2. Checkpoint PAL5 (`runs/pal_v223_archive/round5/checkpoint/last.pt`, sha `765f50fb64a1…`) không có trên máy này.
   - Đã kiểm 3 file `.pt` khác trên máy: không file nào trùng sha.
   - Mã không dùng model khác thay thế.

Vì vậy runtime **chỉ chấm** khi có `runs/ace_live/prenms_validation_round5.json` hợp lệ. Báo cáo này do `tools/prenms_validate.py` tạo, và phải khớp toàn bộ các mục sau:
- extractor id và version;
- weights sha;
- `inference_config`;
- `relaxed_nms_iou`;
- class mapping;
- sha của S1;
- sha của CLC;
- bộ ngưỡng chấp nhận.

Ngoài ra phải có một biến thể **đạt ngưỡng cố định trong mã** (`ACCEPTANCE`, đặt trước khi chạy):
- ≥ 30 ảnh;
- box recall ≥ 0,98;
- box precision ≥ 0,98;
- count khớp đúng ≥ 0,95;
- p95 |Δp_tp| ≤ 0,02.

Sửa mã bộ trích thì phải tăng `EXTRACTOR_VERSION`, và báo cáo cũ tự mất hiệu lực.

### Lệnh cần chạy khi có checkpoint (người chạy, không tự động)

```powershell
# 1) chép checkpoint đúng vào runs/pal_v223_archive/round5/checkpoint/last.pt (sha phải là 765f50fb64a1…)
venv\Scripts\python.exe -X utf8 tools\prenms_validate.py --profile bdd10_round5 --images runs\ace_demo\images --out runs\ace_live\prenms_validation_round5.json
```

- `runs/ace_demo/images`: 40 ảnh, hash khớp S1, đều thuộc split `pool`. Công cụ tự bỏ ảnh split `test`, không đọc GT và không fit gì.
- Mã thoát 0: có biến thể đạt.
- Mã thoát 2: không biến thể nào đạt. Khi đó **không** chấm ảnh mới, và phải xin mã P1 hoặc tạo lại artifact (xem mục 5).

### Tương thích với CLC, policy, correction estimator

| Trường hợp | Kết quả |
|---|---|
| Weights khác sha của bundle/policy | `LIVE_WEIGHTS_MISMATCH`, không chạy |
| Đúng checkpoint nhưng báo cáo đối chiếu dùng config, `relaxed_nms_iou`, class mapping, S1 hoặc CLC khác | `LIVE_VALIDATION_MISMATCH` |
| Đúng checkpoint, mã bộ trích đã đổi (version khác) | `LIVE_VALIDATION_MISMATCH` ("chạy lại đối chiếu") |
| Biến thể không đạt ngưỡng, hoặc báo cáo dùng ngưỡng khác mã | `LIVE_VALIDATION_MISMATCH` |
| Detector xuất class id ngoài mapping | 409 `LIVE_CLASS_MAPPING` |
| Box final không có ứng viên relaxed | count `None`, ảnh `unavailable`, lý do `PAL_PRE_NMS_COUNT_MISSING` |
| Không có detection | `no_detection`, expected_fp 0 (theo quy tắc S2) |
| Detector lỗi | 500 `LIVE_DETECTOR_FAILED`, không có số thay thế |
| Ảnh hỏng, rỗng hoặc >25MB; body có GT | 422 `LIVE_IMAGE_*`, 400 `GROUND_TRUTH_FORBIDDEN` |
| Đang chấm ảnh khác | 409 `LIVE_BUSY` (một lượt mỗi lúc) |

Correction estimator nhận bản ghi live như bản ghi S1: cùng checkpoint, cùng round, đặc trưng `s1_geometry_counts_v1`.
- Chỉ hợp lệ khi count tương thích, tức là đã qua bước đối chiếu ở trên.
- Artifact `runs/correction_v1/estimator.json` không có trên máy này, nên phần số thao tác kỳ vọng hiện "chưa có" kèm lý do.

### Ảnh mới so với S1

- Ảnh không cần có trong S1.
- Ảnh trùng tên với ảnh S1 vẫn được **chấm lại** từ lượt detector mới, với box id `:live:` (không trùng `:det:`). Kết quả có `in_s1.same_bytes` và ghi chú; không lấy điểm S1 sang.
- File S1 và bundle PAL5 không bị ghi (có test so byte trước/sau).

## 2. Ý nghĩa các con số (không trộn lẫn)

| Đại lượng | Nguồn | Hiển thị |
|---|---|---|
| Conf detector | detector | Cột "Conf detector"; không phải điểm bộ đánh giá |
| `pre_nms_count` | bộ trích live | Cột riêng; "không có" khi None |
| `p_tp` | CLC `lius_clc_v1`, `uncalibrated` | "p_tp (CLC)"; dùng để xếp hạng, chưa hiệu chỉnh |
| Mức review / effort_score | policy `9630a97df923` | Ghi rõ `effort_validated = false` |
| Xác suất loại sửa, số thao tác kỳ vọng | correction estimator (`development_calib_only`) | "phát triển trên Calib, chưa kiểm chứng độc lập"; số thêm ≠ vị trí box sót |
| Thao tác người dùng quan sát được | `cvat-sync` / `work` | Báo cáo thao tác |
| GT/evaluator tham chiếu | không đọc ở runtime | `reference: not_read_at_runtime` |

Không có auto-accept, không tự sửa hay xóa box theo điểm. Màn "Chấm ảnh mới" chỉ hiển thị, không ghi CVAT.

## 3. Box đã sửa

Server (`image_detail`) đã giữ snapshot trước sửa. Đợt này bổ sung để điểm cũ không còn trông như điểm hiện hành:
- Box đã sửa hoặc xóa:
  - `p_tp = null`, `conf = null`;
  - giữ `p_tp_before_edit`, `conf_before_edit` để đối chiếu.
- Ảnh có box sửa, xóa hoặc thêm:
  - `image_stale = true`;
  - `effort_score`/`quality_score` = null, kèm `*_before_edit`;
  - route đổi nhãn thành "Điểm trước khi sửa (không còn hiện hành)" và nêu lý do.
- Box sửa hoặc thêm **không** được gán `pre_nms_count` hay `p_tp`.
- **Không có nút "Đánh giá lại" cho box đã sửa**, vì không có đầu vào hợp lệ: box do người vẽ hoặc chỉnh không có ứng viên pre-NMS.
  - Chạy lại detector chỉ chấm lại **pre-label gốc** của ảnh (nút "Chấm ảnh mới"), không chấm bộ box đã sửa.
  - Widget ghi rõ giới hạn này.

## 4. Lỗi đã xác nhận và đã sửa trong đợt này

1. **`/m31/ace/score-detector` chấm `pre_nms_count` do client gửi.**
   - Trước đây: nếu đúng checkpoint, mọi count trong body được dùng để chấm, với `pre_nms_method: "server"` (không phải giá trị của hợp đồng). Count không rõ phương pháp vẫn bị chấm bằng CLC cũ.
   - Nay: luôn `unavailable` với lý do `PRE_NMS_COUNT_UNTRUSTED` hoặc `PAL_PRE_NMS_COUNT_MISSING`, và chỉ sang `/m31/ace/live/score`.
   - Test cũ khẳng định hành vi sai đã được sửa theo hành vi đúng (không tắt test).
2. **Race ghi/đọc JSON trên Windows.**
   - `os.replace` hoặc `read_text` ném `PermissionError` khi một request đang đọc `status.json` đúng lúc luồng đánh giá thay file. Luồng đánh giá chết giữa chừng (thấy trong test route, khoảng 2/8 lần).
   - Nay: file tạm tên riêng mỗi lần ghi, thử lại có giới hạn (50 × 20 ms) ở cả ghi và đọc. Đã chạy 12/12 lần liên tiếp xanh.
3. **Box đã sửa còn hiện conf, route và effort cũ như hiện hành** (xem mục 3).
4. **Cache runtime không nhận weights/báo cáo mới.** Fingerprint của profile giờ gồm cả `proposal_weights`, `live_detector.weights` và `extractor_validation`.

## 5. Nếu đối chiếu không đạt: artifact cần xây lại

Không được đổi định nghĩa count rồi vẫn dùng CLC cũ. Có hai hướng:
- **A. Lấy mã P1** tạo `pre_nms_count` (`approximate_relaxed_nms`).
  - Cài đúng mã đó vào `live_prelabel.py` (tăng `EXTRACTOR_VERSION`), rồi chạy lại đối chiếu.
  - Không phải fit lại gì.
- **B. Định nghĩa count mới** (ví dụ `exact_iou_assigned` lấy từ đầu ra thô của head YOLO). Khi đó phải làm lại, theo đúng quy trình split, không tune trên Test:
  1. chạy lại P1 trên Pool + Calib → S1 mới;
  2. fit lại CLC trên L;
  3. chọn lại ngưỡng policy trên Calib;
  4. đánh giá Test một lần;
  5. fit lại correction estimator trên L/Calib.

  Hướng này không làm trong đợt này.

## 6. Kiểm thử

| Kiểm thử | Kết quả |
|---|---|
| `tests/test_ace_live_prelabel.py` (mới, 17 test, detector giả) | 17 passed. Các nhóm: gán count pre/post-NMS (chồng lấn, khác lớp, không detection, box final thiếu ứng viên); dùng config bundle cho 2 lượt; class id ngoài mapping; thiếu weights hoặc báo cáo; 8 kiểu báo cáo sai; weights sai sha; chấm đầy đủ + provenance + S1 không đổi; ảnh trùng tên S1 được chấm lại; lỗi detector; ảnh hỏng; GT; route HTTP |
| `tests/test_ace_review_service.py` | 24 passed (sửa 1 test theo hành vi đúng; thêm kiểm `image_stale`, conf/route/effort trước sửa) |
| Toàn bộ `pytest tests` | 274 passed, 19 failed, 7 errors. **Danh sách lỗi giống hệt HEAD sạch** (chạy trong worktree tạm, 257 passed). Lỗi có từ trước, do môi trường: thiếu `weights/bdd10_best.pt`, server `localhost` không chạy, hash RC… |
| Harness trình duyệt (`runs/ace_widget_harness/single.html`, bundle thật, CVAT giả lập) | **69/69**: 61 bước cũ + 8 bước "Chấm ảnh mới" (unavailable không gửi ảnh; chỉ ảnh gốc; không fallback ảnh nén; hiển thị tách conf/count/p_tp; `effort_validated=false`; không ghi CVAT). Dữ liệu backend là JSON thật từ `AR.score_live` |
| `tests/contract/bbox_widget.cjs`, `correction_widget.cjs` | Cả hai PASS qua shim trong trình duyệt. **Chưa chạy bằng Node thật**: máy này không có Node (môi trường) |
| `tools/propagate_bundle.py --check` | PASS; `project_config.json` trong ZIP giống HEAD |

Ghi chú về harness: pane trình duyệt ẩn làm Chrome bóp `setTimeout` (20 ms thành ~1 phút), harness đứng giữa chừng.
- Harness nay dùng bộ hẹn giờ qua MessageChannel, giữ nguyên độ trễ thật. Đây là lỗi môi trường, không phải lỗi widget.
- Có 1 assertion cũ ("box hiện có") lệch với chữ mới của commit 49c1e23 ("box S1 còn lại"). Đã cập nhật kỳ vọng.

## 7. Nghiệm thu trên CVAT thật: checklist (tất cả **CHƯA CHẠY**)

Chỉ chạy trên **Job demo bạn xác nhận được phép ghi**. Không dùng Job 46 hay job sản xuất. Mock PASS không tính là PASS ở đây. Mỗi mục chỉ PASS khi:
- có phản hồi HTTP;
- có **GET đọc lại** sau khi ghi cho đúng kết quả;
- có bằng chứng lưu ở `runs/ace_acceptance/<YYYYMMDD>_job<ID>/`, gồm:
  - HAR của tab Network;
  - ảnh chụp màn hình;
  - JSON của GET `/api/jobs/<ID>/annotations/` trước và sau;
  - bản sao `events.jsonl` của lần đánh giá.

| # | Mục | Cách kiểm | Kết quả |
|---|---|---|---|
| 1 | Thumbnail và chuyển frame | Mở hàng đợi; bấm từng dòng → CVAT sang đúng frame, thumbnail đúng ảnh | CHƯA CHẠY |
| 2 | Box widget → object CVAT | Bấm box trên widget → CVAT chọn đúng object (Redux `ACTIVATE_OBJECT`) | CHƯA CHẠY |
| 3 | Xóa 1 box | Chọn 1/3 box → xác nhận xóa → PATCH 2xx, body đủ `type/frame/label_id/points` → GET không còn id đó, 2 box kia còn | CHƯA CHẠY |
| 4 | Xóa nhiều frame | 2 box ở 2 frame trong một lần xóa → GET đúng cả hai frame | CHƯA CHẠY |
| 5 | Hoàn tác giữ thuộc tính | Hoàn tác → GET: box hiện lại, cùng `attributes/occluded/z_order/group/label`; `events.jsonl` có `restored` | CHƯA CHẠY |
| 6 | 2 chu kỳ xóa/hoàn tác | Lặp 2 lần → không có box trùng; Báo cáo thao tác `delete = 0`, `add = 0` | CHƯA CHẠY |
| 7 | Dữ liệu khác không đổi | So JSON GET trước/sau: track, tag, shape khác giữ nguyên nội dung | CHƯA CHẠY |
| 8 | Thêm ứng viên → sửa → xác nhận → GET → hoàn tác | Thêm 1 proposal, sửa trong CVAT, xác nhận; GET thấy shape; hoàn tác xóa đúng shape đó | CHƯA CHẠY |
| 9 | Chặn khi chưa lưu / snapshot đổi | Để CVAT có thay đổi chưa lưu → widget từ chối ghi; sửa từ tab khác → widget báo "annotation khác cũng thay đổi" | CHƯA CHẠY |
| 10 | Không gửi lại khi mất phản hồi | Chặn phản hồi PATCH (DevTools → Network → Block request URL sau khi gửi, hoặc ngắt mạng ngay sau khi gửi) → trạng thái `unknown`; "Kiểm tra lại" chỉ GET, không PATCH lần 2 | CHƯA CHẠY |
| 11 | Chấm ảnh mới trên frame thật | Sau khi đối chiếu đạt: frame của ảnh không có trong S1 → "Chấm ảnh mới" → chỉ GET ảnh `quality=original`, không có PATCH | CHƯA CHẠY (cần checkpoint + báo cáo) |

**Thông tin còn thiếu để chạy:**
1. Link hoặc ID **Job demo được phép ghi** (CVAT, Task, Job ID), do bạn xác nhận.
2. File checkpoint PAL5 `last.pt` (sha `765f50fb64a1…`), hoặc đường dẫn tới nó.
3. Nếu có: mã P1 tạo `pre_nms_count`, hoặc xác nhận quy tắc gán (`all_overlaps` hay `best_iou`).
4. Nếu muốn có số thao tác kỳ vọng: artifact `runs/correction_v1/estimator.json` (fit trên L/Calib theo `docs/runbooks/Correction_Counts.txt`).

## 8. Đánh giá thêm (chỉ sửa phần thuộc phạm vi)

- **Job lớn:**
  - đánh giá S1 chạy nền theo ảnh, hàng đợi phân trang 200;
  - "Chấm ảnh mới" chỉ chấm **một frame mỗi lần** (2 lượt detector trên CPU, một lượt mỗi lúc); chưa có chấm hàng loạt cho cả Job ảnh mới;
  - detector được cache theo sha, chỉ nạp ở lần chấm đầu.
- **Nhật ký thao tác trong `sessionStorage`:** đóng tab là mất nhật ký dang dở. Bản ghi đã xác minh vẫn có trong `events.jsonl`. Không đổi.
- **Xung đột ghi:**
  - CVAT không có compare-and-set; digest được kiểm ở phía client.
  - Phía server đã sửa race file JSON (mục 4).
- **API không xác thực:** `/m31/ace/live/score` nhận ảnh đến 25MB và chạy detector. Chỉ chạy server ở `127.0.0.1`.

## 9. Demo (khi đã có checkpoint + báo cáo đạt)

1. Chạy server ở `127.0.0.1`. Kiểm tra `GET /m31/ace/live/status?profile=bdd10_round5` → `available`.
2. Mở Job demo trên CVAT, chuyển tới frame có ảnh không thuộc S1, rồi bấm **"Chấm ảnh mới (chạy detector của profile)"**.
3. Đọc khung kết quả: bảng conf, `pre_nms_count`, p_tp từng box; mức review; `effort_validated = false`; số thao tác kỳ vọng hoặc lý do chưa có.
4. Bản ghi được lưu ở `runs/ace_live/`.

Khi chưa có checkpoint: bấm nút sẽ hiện "Chưa có điểm" với `LIVE_WEIGHTS_MISSING` và `LIVE_EXTRACTOR_NOT_VALIDATED`, và không gửi ảnh đi.

## 10. File thay đổi

- Mới:
  - `autocvat/services/live_prelabel.py`;
  - `tools/prenms_validate.py`;
  - `tests/test_ace_live_prelabel.py`;
  - `web_client/src/ui/live-score.js.part`;
  - tài liệu này.
- Sửa:
  - `autocvat/services/ace_review.py`;
  - `autocvat/api/routes/ace_review.py`;
  - `configs/ace_profiles.json` (thêm `live_detector`);
  - `tests/test_ace_review_service.py`;
  - `web_client/src/ui/{layout,ace-review}.js.part`, `web_client/sources.json`;
  - bundle build lại bằng `tools/propagate_bundle.py`.
- Không sửa:
  - `m31_core/ace`, `m31_core/pal`, `tools/ace_*.py`, `tools/pal_score.py`, `m31/schema/pal_v1`;
  - matcher, CLC, policy, checkpoint, kết quả PAL5, S1.
- `extension/project_config.json`, `AutoCVAT_Extension/project_config.json` và `reports/m31_v223/ACE_Ket_Qua.md` là thay đổi của người khác: giữ nguyên, không commit.
