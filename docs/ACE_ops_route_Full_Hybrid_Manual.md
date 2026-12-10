# Định tuyến pre-label Full / Hybrid / Manual: bàn giao (v2.23, thử nghiệm)

Luồng mới: **tạo pre-label → chấm điểm → ước lượng công sửa → đề xuất tuyến → xem trước → người dùng xác nhận → ghi CVAT → nhật ký**.

Trạng thái: **policy thử nghiệm, chưa kiểm chứng** (`status: experimental_unvalidated`, `validated: false`). Tool chỉ gợi ý. Mọi lần ghi đều cần người dùng xác nhận; không có tự chấp nhận hay tự ghi.

## 1. Bốn khái niệm, không trộn lẫn

| Khái niệm | Nguồn | Ý nghĩa | Dùng ở đây |
|---|---|---|---|
| Router R2 cũ (`router_rules.py`, `policy_v1.json`, `rules_v1.json`) | heuristic cũ | quy tắc nháp | không dùng, không sửa |
| ACE `route_proxy` | effort policy đã khóa `9630a97df923` (t50 2,508, t85 4,346 trên `expected_fp`) | mức review theo số FP kỳ vọng | chỉ hiển thị để tham chiếu, có ghi chú "khác tuyến vận hành" |
| correction estimator `correction_v1` | P2 | E[xóa/sửa/đổi lớp/chỉnh vị trí/thêm/tổng] trên pre-label gốc | đầu vào của tuyến |
| **Policy vận hành mới** | `m31.ace.ops_route_policy.v1`, id `358f9b5b5870` | Full / Hybrid / Manual | file mới, namespace và version riêng |

Không sửa PAL5, CLC, matcher, effort policy đã khóa hay estimator.

## 2. Quy tắc cuối cùng

### 2.1 Từng box (thứ tự ưu tiên)

1. Hình học không hợp lệ (x2 ≤ x1, y2 ≤ y1, ngoài ảnh, NaN) → **LOẠI**. Không bao giờ được gửi, kể cả ở tuyến Full.
2. Lớp không thuộc model → **LOẠI**.
3. Chưa có p_tp → **XEM LẠI**.
4. p_tp ≤ **0,45** → **LOẠI** khỏi bản nháp.
5. Có gợi ý nghiêm trọng (`suspected_duplicate`, `class_conflict`, `localization_mismatch`) → **XEM LẠI**.
6. p_tp ≥ **0,80** → **GIỮ**.
7. Còn lại (0,45 < p_tp < 0,80) → **XEM LẠI**.

p_tp là điểm CLC `lius_clc_v1:8957858cf185`, chưa hiệu chỉnh. Nó **không phải** confidence của detector. Trên UI, "tỷ lệ box đạt ngưỡng giữ" luôn có kèm chú thích "không phải tỷ lệ đúng thực tế".

### 2.2 Từng ảnh (thứ tự ưu tiên)

| # | Điều kiện | Tuyến |
|---|---|---|
| 1 | Chưa chấm được: live scorer lỗi, không có pre_nms_count hợp lệ, prediction từ `/predict` của model tùy chọn, sai checkpoint/CLC/estimator/round so với `binds` của policy, hoặc profile không có ops policy | **Manual**, `auto_blocked`. Full và Hybrid không chọn được kể cả khi override. |
| 2 | Không có detection | **Manual**. Không coi đây là ảnh sạch. |
| 3 | Không có box GIỮ | **Manual** (Hybrid rỗng = Manual). |
| 4 | Tổng công sửa ≥ 1,0 × công vẽ lại ước lượng, với công vẽ lại = max(0, n_box_hợp_lệ − E[xóa]) + E[thêm] | **Manual** |
| 5 | Đủ cả 6 điều kiện: (a) estimator có đủ `total` và `add`; (b) không có box LOẠI; (c) tỷ lệ box đạt ngưỡng giữ ≥ 0,80; (d) tổng ≤ 8,793; (e) thêm ≤ 5,369; (f) không có gợi ý nghiêm trọng | **Full** |
| 6 | Còn lại | **Hybrid**, kèm từng lý do Full không đạt |

Ảnh nhiều object **không** tự rơi vào Manual. Bước 4 so sánh tương đối với công vẽ lại của chính ảnh đó. UI hiển thị cả giá trị tuyệt đối lẫn tỷ lệ sửa/vẽ.

### 2.3 Bản nháp gửi CVAT

| Tuyến | Gửi | Không gửi | Nút |
|---|---|---|---|
| Full | mọi box hình học hợp lệ, có lớp hợp lệ (không phải tự chấp nhận) | box hình học lỗi | "Xem trước và đưa toàn bộ pre-label vào CVAT" |
| Hybrid | box GIỮ; người dùng có thể tick thêm box XEM LẠI/LOẠI (có hình học hợp lệ), khi đó là override | phần còn lại | "Xem trước và đưa các box đã chọn vào CVAT" |
| Manual | 0 box; mở frame để vẽ | toàn bộ | "Không dùng pre-label, chuyển sang vẽ thủ công" |

Công sửa luôn được ghi là **"Công sửa ước lượng trên pre-label gốc"**. Tool không tính công sửa sau lọc bằng phép trừ (`after_filter = null`); thay vào đó hiển thị số box gửi và số box không gửi.

## 3. Nguồn của từng ngưỡng

Ngưỡng được rút ra từ **Calib** (500 ảnh, 6.650 box, `match_tp` IoU ≥ 0,5 cùng lớp) bằng `tools/ace_ops_policy.py`. Tool không train hay fit gì và **không dùng Test cũ**. GT Calib chỉ đọc qua `load_verified_gt(..., "calib")`, có ghi `gt_access_log.json`.

| Ngưỡng | Giá trị | Cách lấy |
|---|---|---|
| keep_min_p_tp | 0,80 | ngưỡng nhỏ nhất (lưới 0,05) mà mọi dải p_tp rộng 0,1 từ đó trở lên (n ≥ 30) có tỷ lệ TP ≥ 0,75 |
| drop_max_p_tp | 0,45 | ngưỡng lớn nhất mà mọi dải nằm hẳn dưới có TP ≤ 0,40. Lý do: giữ box tốn E[xóa] = 1 − TP, loại box tốn E[thêm lại] = TP |
| min_keep_fraction | 0,80 | hằng số policy ("phần lớn box"), không học |
| max_total_edit_units | 8,793 | phân vị 25 của tổng dự đoán trên ảnh Calib có detection |
| max_add_boxes | 5,369 | phân vị 25 của số box thêm dự đoán |
| min_edit_to_redraw_ratio | 1,0 | điểm hòa vốn, cùng đơn vị edit-unit T-04 |
| keep 0,8 / drop 0,1 cũ; 0,7 / 0,3 | — | `reference_only`, không dùng |

Hai lần thử trước đã bị loại:
- Ngưỡng tích lũy cho keep = 0,6, trong khi dải 0,6–0,7 chỉ có ~55 % TP.
- Mục tiêu drop ≤ 0,35 không đạt được vì p_tp nhỏ nhất ≈ 0,25 và TP ở dải đó ≈ 0,38.

**Mô tả trên Calib.** Đây là cùng tập dùng để đặt ngưỡng, nên **không phải kiểm chứng**.

| Chỉ số | Giá trị |
|---|---|
| Phân bố tuyến | Full 37 / Hybrid 446 / Manual 17 |
| Tỷ lệ TP của box | GIỮ 0,923 (n 3.980) · XEM LẠI 0,587 (n 1.965) · LOẠI 0,387 (n 705) |
| Tổng edit-unit thật theo matcher | gửi tất cả 7.752 · vẽ lại 9.522 · theo policy 7.010 |
| Hybrid (chỉ gửi box giữ) rẻ hơn gửi tất cả | 70 % ảnh |
| Ảnh Manual mà gửi tất cả lại rẻ hơn vẽ lại | 35 % (quy tắc Manual còn thô) |

## 4. Thay đổi

| File | Nội dung |
|---|---|
| `m31_core/ace/ops_route.py` (mới) | lõi: `verify_policy`, `check_binding`, `box_decision`, `decide`, `draft_for`; mã lý do và câu tiếng Việt |
| `tools/ace_ops_policy.py` (mới) | sinh `runs/ace_ops/{ops_policy.json, calib_report.json, gt_access_log.json}`; từ chối ghi vào thư mục đã có dữ liệu |
| `autocvat/services/ops_route_service.py` (mới) | nạp và kiểm tra policy theo runtime; định tuyến live; định tuyến prediction `/predict` (Manual-only); snapshot; nhật ký; thống kê Job |
| `autocvat/api/routes/ace_review.py` | endpoint `GET /m31/ace/ops/status`, `POST /m31/ace/ops/frame`, `POST /m31/ace/ops/detector`, `GET /m31/ace/ops/snapshot/{job}/{id}`, `POST /m31/ace/ops/log`, `GET /m31/ace/ops/job/{job}` |
| `configs/ace_profiles.json` | `bdd10_round5.ops_policy = runs/ace_ops/ops_policy.json` |
| `web_client/src/ui/ops-route.js.part` (mới), `layout.js.part`, `sources.json` | thẻ A→D trong tab Pre-label, thống kê Job, CSS |
| `web_client/src/ui/controller.js.part` | `/predict` của model tùy chọn → gửi sang `/ops/detector` (Manual-only); **tắt nút ghi thẳng prediction chưa chấm** |
| bundle (`extension/`, `AutoCVAT_Extension/`, zip, userscript, devtools_snippet, manifest) | build lại bằng `tools/propagate_bundle.py`, hash `4807c3bf…0641` |
| `tests/test_ace_ops_route.py`, `tests/contract/ops_route_widget.cjs` (mới) | test |
| `tests/contract/bbox_widget.cjs` | cập nhật: nút ghi cũ giờ phải **từ chối** prediction chưa chấm (trước đây ghi thẳng) |

Không đổi: `extension/project_config.json` và `AutoCVAT_Extension/project_config.json` (thay đổi chưa commit của người khác), PAL5, CLC, matcher, effort policy, estimator.

### Bảo vệ khi ghi CVAT (dùng lại các guard sẵn có)

- **Trước khi ghi:**
  - đúng Job (URL) và frame của snapshot;
  - CVAT không còn thay đổi chưa lưu (`assertSavedContext`);
  - digest annotation không đổi từ lúc chấm (nếu đổi, bản nháp hết hiệu lực);
  - map nhãn theo tên (lớp thiếu trong Job thì không gửi được);
  - tọa độ đi qua `bboxCreatePayload`;
  - kiểm tra trùng IoU ≥ 0,9 với box có sẵn;
  - hộp `confirm` ghi rõ số box gửi và không gửi.
- **Khi ghi:**
  - log `intent` ở server **trước** PATCH;
  - journal trong sessionStorage;
  - mất phản hồi thì chuyển sang `unknown`, **không gửi PATCH lần hai**, chỉ đọc lại để đối soát;
  - CVAT từ chối thì `failed`.
- **Sau khi ghi:** đọc lại, khớp từng shape với bản nháp, log `verified` kèm ID shape đã tạo và cờ `others_unchanged`.
- **Hoàn tác:** chỉ xóa đúng các shape do lần đó tạo, và chỉ khi chúng chưa bị sửa. Log `undo_intent`/`undone`.
- Server kiểm tra lại mọi log theo snapshot:
  - tuyến không được phép → 409;
  - danh sách box gửi khác bản nháp → 409;
  - override không có lý do → 400;
  - sai frame → 409.
- Không bao giờ xóa annotation cũ và không đánh dấu Job hoàn thành.

Nhật ký (`runs/ace_ops_sessions/job_<id>/log.jsonl`) ghi:
- prediction gốc và model (trong snapshot), scorer, policy id/sha;
- điểm chất lượng và ước lượng công sửa;
- tuyến đề xuất, tuyến đã chọn, override và lý do;
- box gửi, box không gửi, box xem lại còn treo;
- ID shape đã tạo, kết quả xác minh, trạng thái hoàn tác.

## 5. Kết quả test (2026-12-10)

| Bộ | Kết quả |
|---|---|
| `tests/test_ace_ops_route.py` | **21/21 đạt** |
| ACE/PAL/correction + build test (`test_ace*`, `test_pal*`, `test_correction*`, `test_extension_build`) | 176 đạt, 1 lỗi có sẵn từ trước (`test_fixture_regeneration_is_deterministic`, không liên quan) |
| `node tests/contract/ops_route_widget.cjs` (Node 26.15, CVAT giả lập) | **PASS** |
| `node tests/contract/correction_widget.cjs` | PASS |
| `node tests/contract/bbox_widget.cjs` | PASS (sau khi cập nhật hành vi mới) |
| `tools/build/extension.py --check` | PASS, mọi bản phân phối khớp nguồn |
| `node --check devtools_snippet.js` | OK |
| Chạy thật `route_live_frame` trên 1 ảnh Calib (chỉ ảnh, không đọc GT) | live `ok` → Hybrid: 11 box, giữ 6 / xem 5 / loại 0; tổng 10,6 > 8,793; thêm 5,79 > 5,369; tỷ lệ sửa/vẽ 0,72 |
| Ảnh fixture không có object | `no_detection` → Manual |

`test_ace_ops_route.py` bao phủ:
- điểm cao nhưng thiếu nhiều box thì không phải Full;
- vài box rất thấp không bị điểm trung bình che đi;
- ngưỡng biên 0,80 / 0,45;
- Hybrid gửi đúng tập đã chọn;
- Manual gửi 0 box;
- hình học lỗi không bao giờ được gửi;
- không có detection;
- thiếu điểm;
- sai binding;
- công sửa không rẻ hơn vẽ lại;
- nhiều object không bị ép thành Manual;
- estimator thiếu thành phần;
- gợi ý nghiêm trọng;
- kiểm tra policy;
- nhật ký kiểm tra lại tuyến, tập chọn và override;
- thống kê Job tách frame và tách Job;
- id độc hại;
- profile không có policy.

`ops_route_widget.cjs` bao phủ:
- Hybrid mặc định, ghi log trước PATCH, giữ annotation cũ, hoàn tác chỉ shape mới;
- Manual: 0 PATCH, mở frame;
- override thiếu hoặc có lý do, và số liệu cập nhật ngay khi tick;
- Full;
- snapshot cũ;
- box trùng;
- hủy ở hộp xác nhận;
- bấm đúp;
- mất phản hồi rồi đối soát, không gửi lại;
- CVAT từ chối;
- tuyến bị chặn;
- không lẫn frame;
- thiếu nhãn trong Job.

## 6. Hướng dẫn demo (chưa ghi CVAT thật)

1. Nếu `runs/ace_ops/ops_policy.json` chưa có (thư mục `runs/` bị gitignore), chạy: `venv\Scripts\python.exe -X utf8 tools\ace_ops_policy.py --profile bdd10_round5 --gt-root <thư mục GT Calib> --out runs\ace_ops`. Lệnh này cần GT Calib trên máy và từ chối ghi vào thư mục đã có dữ liệu.
2. Khởi động backend như thường, rồi kiểm tra `GET /m31/ace/ops/status?profile=bdd10_round5`. Kết quả phải là `available` với nhãn "Policy thử nghiệm / chưa kiểm chứng".
3. Cài lại extension từ `releases/AutoCVAT_Extension.zip` hoặc dán `web_client/devtools_snippet.js`.
4. Mở **Job demo đã được xác nhận**, vào tab **Pre-label**, rồi bấm **A. Tạo pre-label & chấm frame hiện tại**.
5. Xem **B**: badge, lý do tiếng Việt, số liệu. Xem **C**:
   - box gửi: nét liền, nhãn "GỬI";
   - box xem lại: nét gạch, nhãn "XEM LẠI";
   - box loại: chấm chấm, nhãn "LOẠI";
   - tick "Xem prediction gốc" để xem lại toàn bộ.
6. (Tùy chọn) Đổi tuyến hoặc tick box. Khi đó nút có thêm chữ "(override)" và phải nhập lý do.
7. **D**: bấm nút theo tuyến, rồi xác nhận. Manual không gửi gì và chỉ mở frame.
8. "Chấm & định tuyến cả Job" chạy từng frame trên CPU, có nút Dừng. "Thống kê tuyến trong Job" hiện:
   - số frame Full/Hybrid/Manual;
   - số frame chưa chấm được;
   - số frame chưa xử lý;
   - bộ lọc theo tuyến.
   Bấm một dòng để mở lại snapshot của frame đó.
9. Hoàn tác: dùng nút "Hoàn tác lần áp dụng gần nhất" (chỉ áp dụng cho các shape do lần đó tạo).

## 7. Khoảng trống và rủi ro

- **Chưa kiểm chứng.** Ngưỡng được đặt và mô tả trên cùng tập Calib. Cần một tập dev độc lập có GT (không phải Test cũ) để đo:
  - edit-unit thật theo tuyến;
  - tỷ lệ "Hybrid rẻ hơn Full";
  - tỷ lệ Manual đúng.
  Tool không tự đổi `validated` / `effort_validated`.
- **Quy tắc Manual còn thô.** Trên Calib, 35 % ảnh Manual thì gửi tất cả lại rẻ hơn. Ước lượng công vẽ lại dùng E[xóa], E[thêm] của estimator, mà estimator cũng chưa kiểm chứng.
- **Full rất hiếm** (37/500), do cả hai ngưỡng effort đều ở phân vị 25 và yêu cầu không có box LOẠI. Đây là lựa chọn bảo thủ.
- **p_tp chưa hiệu chỉnh.** Các ngưỡng 0,80/0,45 chỉ đúng với CLC `8957858cf185` và checkpoint `765f50fb…`. Khác binding thì chuyển sang Manual-only.
- **Model tùy chọn trong `/predict`** chưa có extractor pre_nms hợp lệ nên chỉ được Manual. Muốn Full/Hybrid phải dùng nút A (detector của profile).
- **Policy file nằm trong `runs/`** (không commit). Máy khác phải tự sinh lại, hoặc nhóm chốt một chỗ lưu artifact có hash.
- **Nút ghi thẳng prediction cũ đã bị tắt.** Đây là thay đổi hành vi với người dùng cũ: muốn đưa pre-label vào thì phải qua luồng A→D.
- **Thống kê Job** chỉ tính các frame đã chấm trong `runs/ace_ops_sessions`. Mỗi frame lấy snapshot mới nhất; thao tác `undone` hiển thị trạng thái "hoàn tác".
- **Chưa thử trên CVAT thật.** Tool mới chỉ được thử với CVAT giả lập (Node) và chạy live scoring cục bộ.
- Chưa commit hay push.
