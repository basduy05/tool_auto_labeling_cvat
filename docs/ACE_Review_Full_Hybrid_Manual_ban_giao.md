# Bàn giao: Full / Hybrid / Manual trong ACE Review (2026-12-10)

Tài liệu này nối tiếp [ACE_upload_flow_ban_giao.md](ACE_upload_flow_ban_giao.md). Phần thay đổi trong đợt này **chưa commit**.

## 1. Nguyên nhân đã xác minh

1. **Hai luồng quyết định khác nhau.**
   - Tab ACE Review chỉ hiển thị `route_proxy`, tức mức review được suy ra từ expected_fp theo ngưỡng t50/t85 (policy ACE đã khóa).
   - Full/Hybrid/Manual lại chỉ có ở tab Pre-label (`m31_core.ace.ops_route`).
   - Vì vậy ACE Review không có tập box mặc định giữ, không có bản nháp, không có nút áp dụng theo tuyến.
2. **"Không chấm được" bị biến thành Manual.**
   - Khi thiếu điểm, `ops_route.decide` trả `route = "Manual"` kèm `auto_blocked`. Giao diện hiển thị là "MANUAL", nên đọc như kết luận "ảnh kém, vẽ lại".
   - Bộ đếm theo tuyến cũng cộng những ảnh này vào ô Manual.
3. **Điểm trong ACE Review của Job CVAT thuộc về prediction của detector profile, chưa chắc là annotation trên Job.**
   - Điểm lấy từ record S1 (hoặc record live) theo **tên ảnh**. Sau đó mới đối chiếu với shape trên Job: cùng lớp, lệch tối đa 1 px.
   - Nếu Job chứa box khác (người vẽ, model khác, đã sửa), điểm **không** thuộc các box đó. Code cũ vẫn hiện route/điểm như thể chúng thuộc về annotation trên Job.
   - Đây chính là trường hợp "dùng nhầm điểm S1 cũ".

   Các mục đã kiểm tra và không thấy lỗi:
   - Upload annotation không bị điền confidence mặc định 0,55. Parser giữ `confidence = None` khi file không có.
   - Hệ thống không chấm prediction mới thay cho annotation upload. Nguồn "annotation" không bao giờ chạy detector.
   - Checkpoint, mapping, extractor và policy được kiểm tra ở preflight (xem tài liệu trước).

## 2. Đã sửa

### Backend

**`m31_core/ace/ops_route.py`**
- Ảnh chưa chấm được giờ trả `route = None` kèm `recommendation.status = "none"` ("Chưa có đề xuất tự động… không phải kết luận ảnh kém"), không còn trả Manual.
- Chỉ ảnh đã chấm hợp lệ mới có thể được đề xuất Manual (`recommendation.why` nói rõ điều này).
- Thêm tham số `allow_unscored_send`. Nó chỉ bật cho annotation của chính người dùng: người dùng tự chọn Full/Hybrid, phải ghi lý do, và box lỗi vẫn bị chặn.
- Prediction chưa chấm của detector vẫn **không bao giờ** được gửi.
- Thêm `normalize_decision`. Kết quả hoặc snapshot của phiên cũ (Manual kèm auto_blocked) vẫn đọc được, nhưng hiển thị là "chưa có đề xuất" và có cờ `legacy_schema`.

**`autocvat/services/ace_review_ops.py`** (mới) là **nguồn quyết định chung** cho ACE Review. Nó gọi `ops_route.decide` trên điểm, box và công sửa của chính lần đánh giá, cùng policy vận hành có version.
- `score_source`: `prediction` (không có Job) / `match` (shape trên Job trùng khớp box đã chấm) / `mismatch` / `not_synced`.
  - `mismatch` hoặc `not_synced`: không có đề xuất, kèm câu giải thích.
  - Ảnh đã sửa trên CVAT sau khi chấm: kết quả cũ hết hiệu lực và không có đề xuất.
- Lần đánh giá dùng CLC khác bộ chấm hiện tại: không có đề xuất.
- Bản nháp (`ops_draft` trong `review.json`) gắn với `decision_id`. Khi kết quả hoặc đối chiếu thay đổi, bản nháp cũ hết hiệu lực.
  - Đổi tuyến hoặc chọn lại box là override và cần lý do.
  - Hybrid rỗng bị từ chối, kèm gợi ý chuyển Manual.
- Bản nháp **không ghi CVAT**. Nó chỉ tính `cvat_delete_candidates`: các shape pre-label không dùng, khớp 1-1 và chưa bị sửa.
  - Shape không rõ nguồn gốc nằm riêng trong `cvat_unknown_origin` và không bao giờ được đề nghị xóa.
- Mỗi lần lưu hoặc khôi phục bản nháp đều ghi vào `events.jsonl`.

**`autocvat/services/ace_review.py`**
- `image_detail` trả thêm `ops` và `ops_draft`. Nếu profile không còn, trả `ops_error` mà không làm hỏng trang.
- `queue`: thêm cột và bộ lọc `ops` (Full/Hybrid/Manual/none) cùng `totals.ops`. `route_proxy` vẫn còn trong dữ liệu.
- Thêm phần xuất `ops:jsonl`, dùng cùng quyết định và bản nháp.

**API**
- `POST`/`DELETE /m31/ace/evaluations/{id}/images/{image_id}/ops-draft`.
- `DELETE /m31/ace/ds/{id}/item/{image_id}/draft?source=`: khôi phục bản nháp của dataset upload.

**`ace_dataset.py`, `cvat_apply.py`, `ace_pipeline.py`, `ops_route_service.py`**: đi theo hợp đồng mới.
- Ảnh chưa có tuyến không được cộng vào Manual.
- Kế hoạch CVAT chặn ảnh chưa chọn tuyến và ghi rõ: "chỉ THÊM box; Manual không gửi box và không xóa gì; không gửi DELETE".

### Frontend

**Widget, tab ACE Review** (`web_client/src/ui/ace-ops.js.part` mới, cùng `ace-review.js.part` và `layout.js.part`)
- Mỗi ảnh có badge Full/Hybrid/Manual hoặc "Chưa có đề xuất tự động", kèm một hai câu lý do.
- Một cảnh báo ngắn: "Đây là đề xuất của mô hình, bạn cần kiểm tra trước khi áp dụng."
- Công sửa hiển thị dạng "Dự kiến xóa / sửa / thêm khoảng … box", "Tổng khoảng … đơn vị sửa". Thành phần thiếu ghi "chưa ước lượng được", không ghi 0.
- Hiện số box sẽ dùng và không dùng.
- Mỗi box có nút **Giữ / Chọn loại**, chỉ sửa bản nháp.
  - Loại một box khỏi Full thì bản nháp tự chuyển sang Hybrid và báo cho người dùng.
  - Hybrid hết box thì đề nghị chuyển Manual.
- **Manual**:
  - ẩn danh sách và thao tác từng box;
  - preview không có box;
  - hiện câu "Không dùng pre-label của ảnh này. Bạn sẽ vẽ lại trên CVAT.";
  - nút "Xem nhãn gốc" thu gọn sẵn;
  - "Khôi phục đề xuất" đưa bản nháp về tuyến đề xuất.
- Chọn Manual **không tự xóa gì**. Xóa pre-label đã lưu là thao tác riêng: "Chuẩn bị xóa N pre-label không dùng khỏi CVAT…" đưa đúng các shape có nguồn gốc rõ vào danh sách xóa sẵn có. Danh sách này đã có xem trước, xác nhận, GET xác minh và hoàn tác.
- Box trên ảnh và trong danh sách hiển thị "Điểm đánh giá: …/100", "Nên giữ / Cần kiểm tra / Không dùng" và lý do tiếng Việt. Trạng thái phân biệt bằng chữ và nét vẽ, không chỉ bằng màu. Chữ trên ảnh lớn hơn.
- Hàng đợi có cột "Đề xuất" và "Bản nháp", bộ lọc "Đề xuất" (gồm "Chưa có đề xuất").
- t50/t85/t_fp, policy ID, route_proxy, schema và mã lý do đều chuyển vào "Chi tiết kỹ thuật" thu gọn.
- Nút "Upload ảnh + annotation (không cần Job)" mở ACE Review trên server.

**Màn hình ACE Review trên server** (`web_client/ace_app/`): cùng các quy tắc trên.
- Đổi tên thành "ACE Review".
- Có trạng thái "chưa có đề xuất".
- Full → Hybrid khi loại box; Manual có preview rỗng và nút "Xem nhãn gốc"; có "Khôi phục đề xuất".
- Nhãn trên ảnh chỉ hiện khi chọn hoặc rê chuột, hoặc khi bật "Hiện điểm trên ảnh", để không bị đè nhau.

**Dùng chung** (`shared/ace-status.js.part`): điểm /100, nhận xét, lý do thường ngày, câu giải thích tuyến, công sửa.

## 3. Luồng người dùng cuối

**Không có Job CVAT (luồng chính)**
1. Mở widget, vào tab ACE Review, bấm "Upload ảnh + annotation". Hoặc mở thẳng `http://127.0.0.1:5000/m31/ace/app`.
2. Upload ảnh và annotation, đọc phần kiểm tra lỗi từng file và bản ghi.
3. Chọn nguồn box, bấm "Xử lý". Mỗi ảnh hiện trạng thái chấm, tuyến đề xuất, lý do và công sửa.
4. Duyệt bản nháp: Giữ / Chọn loại; đổi tuyến kèm lý do; Manual; "Xem nhãn gốc"; "Khôi phục đề xuất".
5. Bước 4 "Xác nhận và áp dụng vào CVAT":
   - lập kế hoạch (chỉ đọc): Task/Job đích, số ảnh và box gửi, ảnh Manual, cách xử lý annotation đang có;
   - xác nhận ghi;
   - GET xác minh;
   - hoàn tác chỉ các shape của lần ghi đó.

**Đã có Job CVAT**
1. Trong tab ACE Review, bấm "Đánh giá dataset (cả Job)". Widget tự đối chiếu shape trên Job.
2. Mỗi ảnh có tuyến và bản nháp. Nguồn annotation ghi rõ trong "Chi tiết kỹ thuật": khớp, khác, hoặc chưa đối chiếu.
3. Lưu bản nháp. Nếu muốn bỏ pre-label đã lưu, dùng thao tác riêng "Chuẩn bị xóa…" rồi "Xem lại & xác nhận xóa".

## 4. Kiểm thử

### Mock / đơn vị

| Bộ | Kết quả |
|---|---|
| `tests/test_ace_review_ops.py` (mới, runtime giả) | 9/9 |
| `tests/test_ace_upload_flow.py` | 24/24 |
| `tests/test_ace_ops_route.py` | 22/22 |
| `tests/test_ace_review_service.py`, `test_correction_counts.py` và các test ACE/PAL khác | đạt |
| Node: `ace_review_ops_widget.cjs` (mới), `ace_app_logic.cjs`, `ops_route_widget.cjs`, `bbox_widget.cjs`, `correction_widget.cjs` | PASS cả 5 |
| `tools/build/extension.py --check` (source / bundle / extension / userscript / ZIP) | PASS |

Toàn bộ `tests/`: 345 đạt, 1 bỏ qua, 17 lỗi. Cả 17 lỗi đều đã kiểm tra là do môi trường, không do đợt sửa này:
- thiếu `weights/bdd10_best.pt` (`test_hub_api_and_cvat_bridge`, `test_refactor_api` health, `test_rc_integrity`, `test_t13_t14_t15`, `test_v2_features`, `test_zip_ingest_split`);
- thiếu `pycocotools` (`test_m31_t05`);
- checksum `m31/schema/m31_core_output.schema.json` lệch (file không bị sửa);
- `test_pal_data_contract::test_fixture_regeneration_is_deterministic`.

Ngoài ra 7 module không thu thập được vì thiếu `joblib` / `pycocotools` (riêng `test_t10_mvp` lỗi StopIteration sẵn có).

### API thật, server cục bộ (profile thật `bdd10_round5`, 3 ảnh S1, không CVAT)
- 3/3 ảnh được chấm, đề xuất Hybrid; giữ 8/17, 6/11, 4/6 box.
- Đổi tuyến khi chưa có lý do bị từ chối với `ACE_OPS_OVERRIDE_REASON`.
- Manual dùng 0 box và có dòng "Bản nháp không ghi gì lên CVAT…".
- Khôi phục bản nháp hoạt động.

### Trình duyệt thật (màn hình ACE Review trên server, không CVAT)
- Annotation tự vẽ (không phải GT):
  - hiện "Chưa có đề xuất tự động", chưa chọn tuyến, dùng 0 box;
  - box hiện "CHƯA CÓ ĐIỂM", không hiện số 0.
- Kết quả phiên cũ đọc đúng: hiện "phiên cũ ghi là Manual" và được coi là chưa có đề xuất.
- Detector:
  - Hybrid, 6/11 box;
  - Full rồi loại 1 box thì tự sang Hybrid, dùng 10 box;
  - Manual cho 0 dòng, 0 box trên ảnh; bấm "Xem nhãn gốc" hiện 11 box "GỐC (không dùng)" và không có nút chọn;
  - lưu kèm lý do hoạt động, "Khôi phục đề xuất" về 6/11;
  - bản nháp đã lưu vẫn còn sau khi tải lại trang.

### CVAT thật
**Chưa chạy.** Chưa có Job demo được anh xác nhận, nên không ghi lên Job thật hay Job 46. Phần ghi CVAT mới chỉ thử bằng CVAT giả lập (xem tài liệu trước).

## 5. Cách demo

1. Khởi động lại server (`Start_AutoCVAT_Server.bat`) để nạp code mới.
2. ACE Review trên server: upload, xử lý bằng nguồn annotation (sẽ thấy "Chưa có đề xuất"), rồi bằng nguồn detector (sẽ thấy Full/Hybrid/Manual).
   - Thử Giữ / Chọn loại, Full → Hybrid, Manual, "Xem nhãn gốc", "Khôi phục đề xuất".
   - Lưu bản nháp rồi tải lại trang để kiểm tra bản nháp còn nguyên.
3. Ở bước 4, nhập CVAT và token của **Job demo** rồi lập kế hoạch. Kiểm tra số box gửi và ảnh Manual. Xác nhận, đợi `[verified]`, tải lại Job trên CVAT, rồi thử Hoàn tác.
4. Widget trong Job demo: tab ACE Review, "Đánh giá dataset (cả Job)", mở ảnh, xem khối Full/Hybrid/Manual, lưu bản nháp.
   - Nếu chọn Manual, thử "Chuẩn bị xóa…" rồi "Xem lại & xác nhận xóa", sau đó "Hoàn tác lần xóa".

## 6. Còn thiếu / giới hạn

- **Annotation thường chưa chấm được** bằng CLC hiện tại vì thiếu confidence và pre_nms_count của checkpoint profile. Cần P1/P2 quyết định một trong hai: scorer cho annotation ngoài, hoặc xuất record m31 từ detector profile.
- **Policy vận hành vẫn là thử nghiệm / chưa kiểm chứng.** `effort_validated` không đổi. Ngưỡng không được chép sang model khác.
- Đề xuất trong ACE Review cho Job CVAT chỉ có khi annotation trên Job **trùng** prediction đã chấm. Job chứa nhãn khác thì không có đề xuất cho tới khi có bộ chấm cho annotation đó.
- Widget không tự nhúng màn hình upload (CVAT chạy ở origin khác). Nút trong widget mở ACE Review trên server.
- Chưa thử trên CVAT thật. Artifact trong `runs/` (ops policy, báo cáo extractor) không đi theo git; preflight chỉ ra mục thiếu.
