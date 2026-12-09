# ACE: sửa luồng chọn box → xóa → đồng bộ → hoàn tác (bàn giao)

Trạng thái: **đã sửa và kiểm thử bằng mock. Chưa nghiệm thu trên CVAT thật.**
Chưa có Job demo được phép ghi, nên chưa chạy thử trên CVAT thật. Không thử trên Job 46.
Không dùng kết quả mock để kết luận lỗi trên CVAT đã hết; phải chạy checklist ở mục 5.

## 1. Nguyên nhân

Bằng chứng từ người dùng (main `3aae77c`, CVAT 2.74.1, Job 46 frame 3):
- Xóa shape 4055, 4056, 4065 thì box vẫn còn.
- Log CVAT ghi `PATCH /api/jobs/46/annotations/?action=delete → HTTP 400`.
- Session `20261209-121146-87b56b` không có `widget_delete` nào thành công.

| # | Lỗi | Vị trí cũ |
|---|-----|-----------|
| 1 | Body xóa chỉ có `{id}`. Serializer shape của CVAT bắt buộc `type`, `frame`, `label_id`, `points` hợp lệ, nên trả 400 và không xóa gì. | `ace-review.js.part` `deleteSelected`; cùng lỗi ở `annotations.js.part` `undoLastBBoxApply` |
| 2 | Kiểm tra xung đột bằng `version`. CVAT `dataset_manager/task.py` trả version 0, nên phép so luôn bằng và không phát hiện được gì. | `syncedVersions()` vs `current.version`; `undoLastBBoxApply` |
| 3 | Lỗi 400 chỉ hiện chung chung. Không có trạng thái thao tác, không chống bấm đúp, và `reload()` ngay sau khi ghi. | `guarded`, `deleteSelected` |
| 4 | Hoàn tác ghép id mới theo **thứ tự** phản hồi. | `undoDelete` |
| 5 | `_restored_ids` chỉ map id mới → id liền trước. Chuỗi xóa→hoàn tác→xóa→hoàn tác vì thế bị đếm là “xóa + thêm”. | `autocvat/services/ace_review.py` |
| 6 | Box đã xóa (trạng thái stale) vẫn được vẽ như box hiện có. Có thể hiện “Giữ” cạnh “Đã xóa”. | `visibleBoxes`, `renderCanvasBoxes`, `renderBoxes` |

## 2. Thay đổi

Chỉ sửa source rồi build bằng `tools/propagate_bundle.py`; bundle không sửa tay.

### 2.1 `web_client/src/cvat/context.js.part`
- `cvatJson`:
  - nhận `timeoutMs` (dùng AbortController);
  - lỗi HTTP mang `status`, `body` và thông điệp lỗi từng trường (`shapes[0].label_id: …`);
  - mất phản hồi khi ghi thì đánh dấu `outcomeUnknown`.
- Hàm mới:
  - `annotationDigest`: digest nội dung, gồm mọi trường trừ `version`; mảng có `id`/`spec_id` được sắp xếp;
  - `shapeContentKey`, `shapeMatchKey`: khóa nội dung, bỏ `id` (và bỏ `source` khi ghép shape khôi phục);
  - `shapeRestorePayload`.

### 2.2 `web_client/src/cvat/annotations.js.part`
- `undoLastBBoxApply` gửi shape đầy đủ đã xác minh.
- Không so `version` nữa: so nội dung từng shape đã tạo. Đọc lại để xác nhận đã xóa.
- `validateCreatedShapes` ghép theo nội dung, không theo thứ tự.

### 2.3 `web_client/src/ui/ace-review.js.part`

**Xóa.** Thứ tự kiểm tra trước khi ghi:
1. xác nhận;
2. Job/URL;
3. không còn thay đổi chưa lưu;
4. GET annotations;
5. digest khớp lần đồng bộ ACE gần nhất;
6. từng shape khớp frame, nhãn và tọa độ ±1 px, không trùng.

Tiếp theo:
1. Ghi nhật ký thao tác (`autocvat_ace_op_journal_v1`) trước khi ghi.
2. Gửi một `PATCH ?action=delete` với shape đầy đủ, timeout 30 s.
3. GET xác minh.
4. Ghi log ACE (`op_id`, `verified: true`).
5. Đồng bộ ACE.
6. Tải lại trang.

**Các pha của nhật ký thao tác:**

| Pha | Ý nghĩa |
|-----|---------|
| `pending` | Đã lưu bản phục hồi, chưa ghi |
| `failed` | CVAT trả HTTP lỗi, hoặc đọc lại thấy chưa ghi |
| `unknown` | Mất phản hồi |
| `written` | Ghi thành công, chờ xác minh |
| `unverified` | Không đọc lại được |
| `verify_failed` | Đọc lại thấy shape vẫn còn hoặc khôi phục không khớp |
| `verified` | GET đã xác nhận |
| `log_failed` | Đã xác minh nhưng ghi log ACE lỗi |
| `logged` | Đã ghi log |
| `sync_failed` | Đã ghi log nhưng đồng bộ ACE lỗi |
| `done` | Hoàn tất |

Nút “Kiểm tra lại thao tác dang dở” chỉ đọc lại, ghi log hoặc đồng bộ tiếp. **Không bao giờ gửi lại PATCH.**
Khi nhật ký còn mở, mọi lần xóa hay hoàn tác mới đều bị chặn.

**Hoàn tác:**
- Chặn trong các trường hợp:
  - Job đã có shape trùng nội dung (đã khôi phục rồi);
  - digest Job khác lúc xóa xong;
  - nhật ký trước còn mở.
- Gửi `PATCH ?action=create` với shape đầy đủ (bỏ `id`).
- Ghép cũ→mới bằng nội dung, trong số shape mới xuất hiện. Đúng 1 bản cho mỗi shape thì mới tính là xác minh.

**Giao diện:**
- `exclusive()` khóa các nút ghi và bỏ qua lần bấm thứ hai.
- Trạng thái nằm ngay dưới nút hoàn tác (`#autocvat-ace-op-status`).
- Năm trạng thái box, cộng “Đã giữ”. Box đã xóa hay đã loại không còn vẽ là box hiện có.
- Ô “Trước sửa” để đối chiếu.
- Tiêu đề ảnh và hàng đợi hiện số box hiện có và số đã xóa/loại.

### 2.4 `web_client/src/ui/layout.js.part`
- Ô `ace-compare` (“Trước sửa”).
- `ace-op-status`, `ace-op-recheck`.
- CSS cho các trạng thái.

### 2.5 `autocvat/services/ace_review.py`
- `_restored_ids` truy vết bắc cầu về id gốc. Ví dụ A→B, B→C cho `{B: A, C: A}`.
- `add_event`:
  - `widget_delete` / `widget_undo_delete` bắt buộc `op_id` và `verified: true`;
  - `shapes` phải đủ `id`, `type`, `frame`, `label_id`, `points`;
  - `restored` phải là các id nguyên khác nhau;
  - trùng `op_id` thì trả bản cũ (`duplicate: true`), kiểm và ghi dưới khóa của lần đánh giá;
  - trùng `op_id` nhưng khác loại sự kiện thì trả 409.
- `set_review`:
  - box đã xóa trên CVAT không nhận “keep” (409 `ACE_BOX_DELETED`);
  - `marked_delete` chỉ cho box `unmapped`/`label_missing` (409 `ACE_BOX_ON_CVAT`).
- `removed_counts`; hàng đợi có thêm `n_boxes_removed`.

## 3. Request/response minh chứng

Các request/response dưới đây lấy từ mock CVAT, **không phải** CVAT thật. Mock tái hiện hành vi người dùng báo trên Job 46.

**Payload cũ, bị từ chối giống Job 46:**
```
PATCH /api/jobs/2/annotations/?action=delete
{"version": 0, "shapes": [{"id": 115}]}
→ 400 {"shapes": [{"type": ["This field is required."], "frame": [...], "label_id": [...], "points": [...]}]}
```

**Payload mới.** Shape đầy đủ, đúng như GET trả về; một request cho 2 frame:
```
PATCH /api/jobs/2/annotations/?action=delete
{"version": 0, "shapes": [
  {"id": 115, "type": "rectangle", "frame": 0, "label_id": 9, "points": [384.1, 305.81, 395.82, 342.59], "rotation": 0,
   "occluded": false, "outside": false, "z_order": 0, "attributes": [{"spec_id": 77, "value": "orig-115"}], "group": 1,
   "source": "auto", "elements": []},
  {"id": 200, "type": "rectangle", "frame": 3, "label_id": 3, "points": [729.11, 307.83, 825.21, 392.8], "rotation": 0,
   "occluded": true, "outside": false, "z_order": 0, "attributes": [{"spec_id": 77, "value": "orig-200"}], "group": 0,
   "source": "auto", "elements": []}]}
→ 200, sau đó GET /api/jobs/2/annotations/ không còn hai id này; các shape khác, tracks và tags giữ nguyên
```

**Lỗi hiện dưới nút** (ví dụ 400):
`[Xóa · failed] Xóa thất bại, CVAT từ chối (HTTP 400); không có shape nào bị xóa. CVAT HTTP 400 cho PATCH /api/jobs/2/annotations/?action=delete: shapes[0].label_id: Invalid pk "999" - object does not exist.`

## 4. Kiểm thử đã chạy

| Bộ test | Kết quả |
|---------|---------|
| `tests/test_ace_review_service.py` | 24/24 đạt (thêm 3 test, xem dưới) |
| Toàn bộ `tests/` | 235 đạt, 19 lỗi + 7 lỗi thu thập. **Đúng y bộ lỗi khi chạy trên `HEAD` sạch** (cần server, Node, dữ liệu ngoài). Không có lỗi mới. |
| Harness trình duyệt `runs/ace_widget_harness/single.html` | 61/61 bước đạt |
| `tests/contract/bbox_widget.cjs` | Đạt, chạy nguyên văn trong trình duyệt qua shim `node:*` (`runs/ace_widget_harness/contract.html`); chưa chạy bằng Node |
| `tools/propagate_bundle.py --check` | PASS |

3 test pytest mới:
- chuỗi xóa/hoàn tác 2 vòng, version 0, quy về annotation gốc;
- sự kiện idempotent; chặn `{id}`-only và `verified=false`;
- “đánh dấu loại” chỉ áp dụng cho prediction không có shape CVAT.

Các bước harness (CVAT giả lập: `version` luôn 0, serializer bắt buộc đủ trường, phản hồi create đảo thứ tự):
- mock từ chối payload `{id}` cũ bằng 400;
- hủy hộp xác nhận thì không ghi; còn thay đổi chưa lưu thì chặn;
- sửa chỗ khác trong Job (version vẫn 0) thì digest chặn;
- box `ambiguous` chặn cả lần xóa;
- HTTP 400 và 403 hiện mã và lỗi từng trường, box ở trạng thái “xóa thất bại”;
- timeout trước khi ghi: báo “chưa biết”, chặn xóa mới, kiểm tra lại thấy chưa xóa, không gửi lại;
- xóa 2 box ở frame 0 và 3 trong một PATCH; bấm đúp chỉ gửi 1 PATCH; nút bị khóa trong lúc chạy;
- timeout sau khi đã ghi: báo “chưa biết”, không hiện là đã xóa. Kiểm tra lại lần lượt qua lỗi ghi log, rồi lỗi đồng bộ, rồi `done`. Vẫn 1 PATCH; log gửi 2 lần nhưng chỉ ghi 1 nhờ `op_id`;
- shape khác, tracks, tags không đổi;
- sau tải lại:
  - box đã xóa không vẽ, nằm trong mục “Đã xóa / đã loại” với điểm trước sửa;
  - số đếm trên tiêu đề và hàng đợi cập nhật;
  - không có “Giữ” cùng “Đã xóa”;
  - chế độ “Trước sửa” chỉ xem;
- prediction cục bộ: không PATCH, hiện “đã đánh dấu loại”;
- hoàn tác vòng 1:
  - tạo lại đủ 2 shape (đủ trường);
  - ghép id theo nội dung dù phản hồi đảo thứ tự;
  - không trùng box; hoàn tác lần nữa không còn gì để khôi phục;
- vòng 2:
  - xóa shape đã khôi phục;
  - hoàn tác bị chặn khi Job đổi sau lần xóa;
  - hoàn tác timeout sau khi CVAT đã tạo shape, bấm lại bị chặn, kiểm tra lại ghép đúng 1 bản;
  - chuỗi quy về annotation gốc và không bị đếm là “thêm”. Server thật cho ra cùng kết quả với các trạng thái này (`gen.py` → `real_after`);
- sau 2 vòng, mọi shape (theo nội dung), track và tag như ban đầu;
- review, báo cáo vẫn chạy.

**Giới hạn:** backend trong harness chỉ dùng output thật của server cho đánh giá và baseline. Các trạng thái sau đó do JS suy ra. Kết quả JS được đối chiếu với server thật tại các điểm chính, còn logic server do pytest phủ.

## 5. Nghiệm thu trên CVAT thật (chưa làm, cần Job demo được phép ghi)

Checklist đầy đủ, có cột kết quả và chỗ lưu bằng chứng: `docs/ACE_cham_anh_moi_va_nghiem_thu.md` mục 7 (tất cả CHƯA CHẠY).

1. Tạo Job demo (ví dụ từ `runs/ace_demo`) và chạy “Đánh giá cả Job”. Không dùng Job 46 hay job làm thật.
2. Mở DevTools > Network. Chọn 1 trong 3 box của một frame, rồi “Xem lại & xác nhận xóa”.
   - PATCH `?action=delete` phải trả 2xx.
   - Body có đủ `type`, `frame`, `label_id`, `points`.
   - Trạng thái dưới nút: `done`. GET sau đó không còn id đó; 2 box kia còn.
3. Lặp lại với box ở 2 frame khác nhau trong một lần xóa.
4. Hoàn tác:
   - box hiện lại, đủ thuộc tính;
   - `events.jsonl` của lần đánh giá có `widget_undo_delete` với `restored`;
   - “Đồng bộ lại” không báo `add`.
5. Xóa → hoàn tác thêm một vòng. Kiểm tra không có box trùng, và Báo cáo thao tác cho `delete = 0`, `add = 0`.
6. Ghi lại những gì CVAT thật làm khác mock:
   - phản hồi delete trả gì;
   - create có tự đặt `source` không (widget cho phép lệch `source` và ghi chú lại);
   - có đổi thứ tự `attributes` không.
7. Nếu có lỗi, chép nguyên dòng trạng thái dưới nút (có mã HTTP và lỗi từng trường) và request/response trong Network.

## 6. Chưa làm / lưu ý
- Kiểm tra digest là phía client, không phải khóa nguyên tử. CVAT không có compare-and-set cho PATCH này: sửa đổi chen giữa GET và PATCH chỉ được phát hiện ở bước đọc lại. Khi đó widget báo “annotation khác cũng thay đổi”.
- Nhật ký thao tác nằm trong `sessionStorage` của tab: đóng tab là mất. Bản ghi đầy đủ shape vẫn có trong `events.jsonl` sau khi đã xác minh.
- Không commit, không push. Thay đổi đang ở working tree của nhánh `per/nguyen_duc_cuong/9_12_2026`.
