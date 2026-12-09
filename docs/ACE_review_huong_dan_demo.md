# ACE review trên CVAT: hướng dẫn demo và bàn giao

Luồng: **Đánh giá → xem điểm → mở đúng ảnh/box → review/sửa/xóa → hoàn tác → lưu trạng thái → báo cáo nhãn**.
Mọi điểm, gợi ý và tuyến review do backend tính bằng pipeline PAL/ACE đã khóa:
`score_record` (CLC), `check_identity` (round/checkpoint/run) và `ace_block` (gợi ý, tuyến). Widget không tự tạo điểm.

## 1. Thành phần

| Phần | File |
|---|---|
| Service (đánh giá nền, hàng đợi, review, đồng bộ CVAT, nhật ký, báo cáo, xuất/nhập) | `autocvat/services/ace_review.py` |
| API `/m31/ace/...` | `autocvat/api/routes/ace_review.py` (đăng ký trong `autocvat/api/app.py`) |
| Profile đầu vào (S1 bundle + CLC + policy + báo cáo GT đã tính) | `configs/ace_profiles.json` |
| Widget (mục 2 “Đánh giá pre-label & review (ACE)”) | `web_client/src/ui/ace-review.js.part`, `ui/layout.js.part`, `ui/controller.js.part` → build ra `extension/bundle.js` |
| Chuẩn bị dữ liệu demo thật | `tools/prepare_review_demo.py` |
| Test | `tests/test_ace_review_service.py` (21 test), `tests/contract/bbox_widget.cjs` (khởi động widget) |

Kết quả mỗi lần đánh giá nằm ở `runs/ace_review/<eval_id>/`:
- `request.json`, `provenance.json`: detector/checkpoint, bộ chấm, policy, thời điểm, version annotation CVAT;
- `status.json`: chờ / đang xử lý / hoàn tất / thất bại / bị dừng, kèm số ảnh;
- `results.jsonl`: kết quả trước sửa, chỉ ghi thêm, không sửa;
- `review.json`: trạng thái review và vị trí đang xem;
- `cvat.jsonl`: ảnh chụp annotation CVAT và thao tác quan sát được;
- `events.jsonl`: xóa/hoàn tác của widget, thời gian thao tác ghi nhận.

## 2. API

| Method | Đường dẫn | Việc |
|---|---|---|
| GET | `/m31/ace/profiles` | Profile và kết quả kiểm tra tương thích (lỗi nêu rõ: lệch checkpoint/round/CLC/class mapping) |
| POST | `/m31/ace/evaluations` | `{profile, scope: dataset|image, frames:[{frame,name}] hoặc image_ids, cvat}` → chạy nền |
| POST | `/m31/ace/evaluations/import` | Nhập `scores.jsonl` ACE có sẵn (S2 cũ bị từ chối, dùng bảng S2) |
| GET | `/m31/ace/evaluations[/{id}]` | Danh sách / trạng thái + nguồn gốc |
| POST | `/{id}/resume`, `/{id}/stop` | Tiếp tục ảnh còn lại / dừng |
| GET | `/{id}/queue?page&page_size&sort&class&hint&route&review` | Hàng đợi có phân trang, ảnh/box tiếp theo, vị trí đã lưu |
| GET | `/{id}/images/{image_id}` | Box: điểm /100, mức ưu tiên + nguồn ngưỡng, gợi ý tiếng Việt + bằng chứng, ánh xạ CVAT |
| POST | `/{id}/review` | Trạng thái review (đã review cần `confirmed_by_user`), quyết định box, vị trí |
| POST | `/{id}/cvat-sync` | Ảnh chụp annotation → ánh xạ box↔shape, thao tác quan sát được, đánh dấu điểm hết hiệu lực |
| POST | `/{id}/events` | `widget_delete`, `widget_undo_delete`, `review_time` |
| GET | `/{id}/work`, `/{id}/report` | Thao tác đã ghi nhận; báo cáo theo nhãn (không GT) + báo cáo Calib/Test |
| GET | `/{id}/export?part=pre|events|post|report&format=jsonl|csv|md` | Xuất file |
| POST | `/m31/ace/score-detector` | Không chấm prediction của `/predict`: luôn “Chưa có điểm” kèm lý do (count do client gửi không có nguồn gốc) |
| GET | `/m31/ace/live/status?profile=` | Profile có chấm được ảnh mới không (weights đúng sha + báo cáo đối chiếu bộ trích) |
| POST | `/m31/ace/live/score` | Chấm ảnh mới: server chạy checkpoint của profile + bộ trích `pre_nms_count` đã đối chiếu. Xem `docs/ACE_cham_anh_moi_va_nghiem_thu.md` |

## 3. Quy tắc đã cài

- **Điểm box** = `round(p_tp × 100)`. p_tp ước lượng xác suất box là TP: khớp GT cùng lớp với IoU ≥ 0,5 (`tp_iou50_same_class_v1`).
  - Điểm cao không bảo đảm tọa độ đủ chính xác.
  - Bộ chấm ở trạng thái `uncalibrated`; số kiểm chứng trên Test hiện trong Báo cáo.
- **Chưa có điểm** luôn kèm lý do, không hiện thành 0. Ví dụ:
  - thiếu `pre_nms_count`;
  - ảnh không có trong S1;
  - box đã sửa: hiện “Đã sửa thủ công/chưa chấm lại”, p_tp cũ chỉ giữ để đối chiếu.
- **Mức ưu tiên** (ngưỡng lấy từ `t_fp` của policy, ghi rõ nguồn):
  - Ưu tiên kiểm tra (p_tp < t_fp);
  - Nên xem (có gợi ý);
  - Ít bị cảnh báo (không có nghĩa là chắc chắn đúng).
- **Tuyến review:**
  - Kiểm tra nhanh / tập trung / đầy đủ-thủ công, theo ngưỡng t50/t85 của policy;
  - `effort_validated = false` được hiện kèm;
  - mọi tuyến vẫn là `review`, và không phải phân công job CVAT.
- **Ảnh không có detection** vẫn có mặt trong hàng đợi, ở tuyến thủ công, kèm cảnh báo bỏ sót toàn ảnh. Thuật toán không định vị vật bị bỏ sót.
- **Ánh xạ box ↔ shape CVAT:**
  - điều kiện: cùng tên nhãn và mọi tọa độ lệch ≤ 1 px, một-một;
  - nhiều shape khớp → `ambiguous`; không có shape → `unmapped`; Job thiếu nhãn → `label_missing`;
  - mọi trường hợp không phải `mapped` đều bị chặn ghi;
  - không suy đoán theo chỉ số mảng; khóa luôn là `(image_id, box_id)`.
- **Xóa** (chi tiết, nguyên nhân lỗi cũ và bằng chứng: `docs/ACE_xoa_hoan_tac_ban_giao.md`):
  - chỉ xóa box người dùng chọn, sau khi xem lại số box, frame, shape và phạm vi;
  - phân biệt annotation CVAT với prediction cục bộ: prediction cục bộ chỉ “đánh dấu loại”, không ghi CVAT;
  - chặn khi CVAT còn thay đổi chưa lưu, khi box `ambiguous`/chưa đồng bộ, hoặc khi shape không còn khớp (frame, nhãn, tọa độ);
  - phát hiện xung đột bằng **digest nội dung** (shapes, tracks, tags, mọi trường trừ `version`) so với lần đồng bộ gần nhất.
    CVAT 2.74.1 trả `version = 0` nên không dùng version. Đây là kiểm tra phía client, **không phải khóa nguyên tử**:
    một sửa đổi chen vào giữa GET và PATCH chỉ được phát hiện sau đó, khi đọc lại;
  - gửi **đúng một** `PATCH ?action=delete` chứa **shape đầy đủ** đã xác minh (serializer CVAT bắt buộc
    `type`, `frame`, `label_id`, `points`). Không DELETE toàn bộ annotation, không PUT cả Job;
  - lưu nhật ký thao tác (`sessionStorage`) **trước** khi ghi; khóa các nút ghi trong lúc chạy (chống bấm đúp);
  - chỉ báo “đã xóa” sau khi GET xác nhận shape không còn. Mất phản hồi, đọc lại lỗi, ghi log lỗi hoặc đồng bộ lỗi:
    báo “chưa xác minh” kèm nút “Kiểm tra lại thao tác dang dở”, **không tự gửi lại**;
  - lỗi hiện ngay dưới nút: mã HTTP và lỗi từng trường (ví dụ `shapes[0].label_id: …`).
- **Hiển thị box:** box đã xóa không còn vẽ trên canvas hay trong danh sách box hiện tại; nằm ở mục “Đã xóa / đã loại”
  kèm điểm trước sửa (chỉ để đối chiếu). Mỗi box có đúng một trạng thái: đã chọn xóa, đang xóa, đã xóa trên CVAT,
  đã đánh dấu loại (prediction cục bộ), xóa thất bại, đã giữ. Không có “Giữ” cùng “Đã xóa”.
  Ô **“Trước sửa”** hiện mọi prediction ban đầu, chỉ xem.
- **Hoàn tác:** tạo lại shape đầy đủ (nhãn, tọa độ, thuộc tính, occluded, z_order, group, source). Id mới được gán theo
  **nội dung** shape đọc lại, không theo thứ tự phản hồi. Chặn khi Job đã có shape trùng nội dung, khi Job đổi sau lần xóa,
  hoặc khi thao tác trước chưa xác minh (tránh box trùng). Chuỗi xóa → hoàn tác → xóa → hoàn tác quy về annotation gốc,
  không bị đếm là “thêm”. Nhật ký sự kiện có `op_id`, ghi lại nhiều lần vẫn chỉ tính một.
- **Thao tác thực tế:**
  - so ảnh chụp CVAT sau review với ảnh chụp lúc đánh giá: xóa, thêm, đổi lớp, chỉnh box, đổi thuộc tính;
  - tách khỏi edit target do matcher tính;
  - **thời gian thao tác ghi nhận** tính từ “Bắt đầu review” đến “Xác nhận”, khoảng nghỉ > 120 s chỉ tính 120 s. Đây không phải dự đoán thời gian sửa;
  - dữ liệu review không tự thành GT, không dùng để train hay đổi policy.

## 4. Demo với dữ liệu thật (bạn tự chạy)

1. **Tạo bộ demo.** Đã tạo sẵn ở `runs/ace_demo`: 40 ảnh Pool, 618 box, mỗi tuyến 12 ảnh, 4 ảnh không detection. Lệnh tạo lại:
   ```
   venv\Scripts\python.exe -X utf8 tools/prepare_review_demo.py --images-zip D:/bdd100k_images_100k.zip --out runs/ace_demo --n 40
   ```
2. **Trên CVAT:**
   - Tạo task mới, nhãn lấy từ `runs/ace_demo/labels.json` (10 lớp, rectangle).
   - Upload 40 ảnh trong `runs/ace_demo/images` (sắp xếp mặc định theo tên).
   - Vào task, chọn *Upload annotations*, định dạng **CVAT 1.1**, file `runs/ace_demo/prelabels_cvat_images_1.1.xml`.
3. **Chạy server:**
   ```
   venv\Scripts\python.exe -X utf8 server.py --port 5000 --no-sam3-worker
   ```
   Cài lại extension từ thư mục `extension/` (bundle mới) rồi mở Job của task.
4. **Trong widget, mục 2:**
   - Chọn profile `bdd10_round5` (dòng thông tin phải ghi round 5 · checkpoint 765f50fb… · policy 9630a97df923).
   - Bấm **Đánh giá dataset (cả Job)**, xem tiến độ cho tới “Hoàn tất 40/40”.
5. **Hàng đợi:**
   - lọc theo nhãn, gợi ý, mức review, trạng thái;
   - bấm **Ảnh cần kiểm tra tiếp theo**, CVAT chuyển frame, canvas widget vẽ box theo màu và chữ.
6. **Bấm một box** (trong danh sách hoặc trên canvas):
   - thử **Phóng to**, **Chi tiết** (confidence detector tách riêng khỏi điểm box), **Giữ**;
   - bật/tắt **Hiện điểm trên ảnh** và **Chỉ box cần kiểm tra**.
7. **Xóa có kiểm soát:**
   - bấm **Chọn xóa** 1–2 box, rồi **Xem lại & xác nhận xóa**; trang CVAT tải lại;
   - widget mở lại đúng ảnh, box đã xóa hiện “Đã sửa thủ công/chưa chấm lại”;
   - bấm **Hoàn tác lần xóa box gần nhất**: shape trở lại.
8. **Review tay:**
   - bấm **Bắt đầu review ảnh**;
   - đổi lớp hoặc chỉnh một box bằng công cụ CVAT, lưu (Ctrl+S);
   - bấm **Xác nhận đã review ảnh**; dòng “Thao tác quan sát được” liệt kê đổi lớp/chỉnh box.
9. **Kiểm tra chặn ghi:** sửa một box trong CVAT nhưng *chưa lưu*, rồi thử xóa: widget phải chặn.
10. **Báo cáo và xuất:**
    - **Báo cáo theo nhãn**: bấm tên nhãn hoặc tỷ lệ để mở hàng đợi đã lọc; phần GT ghi rõ Calib (chọn ngưỡng) và Test (kiểm chứng độc lập);
    - **Thao tác review đã ghi nhận**;
    - **Tải xuống** CSV/JSONL/Markdown.
11. Đóng rồi mở lại trang Job: widget tự mở lại lần đánh giá và ảnh đang xem.

## 5. Đã kiểm tra

- `tests/test_ace_review_service.py`: 24 test đạt (thêm 3 test: chuỗi xóa/hoàn tác 2 vòng, sự kiện idempotent và
  bắt buộc shape đầy đủ + `verified`, đánh dấu loại chỉ cho prediction không có shape CVAT).
- Harness trình duyệt (bundle thật, DOM thật, CVAT giả lập theo hành vi 2.74.1: `version` luôn 0, serializer bắt buộc
  đủ trường): 61/61 bước đạt. Danh sách trong `docs/ACE_xoa_hoan_tac_ban_giao.md`.
- `tests/contract/bbox_widget.cjs` (giả lập đã sửa: version 0, xóa chỉ `{id}` → 400): đạt khi chạy nguyên văn trong
  trình duyệt qua lớp shim `node:assert/fs/vm`; chưa chạy bằng Node thật.
- Không có thay đổi nào trong `m31_core/ace`, `tools/ace_*.py`, `tools/pal_score.py`, `m31/schema`, nên lock ACE không đổi.

## 6. Chưa xác minh trên CVAT thật / còn thiếu

- Chưa chạy trên CVAT thật. Các điểm dựa vào API nội bộ CVAT cần kiểm khi demo:
  - danh sách frame từ `/api/jobs/{id}/data/meta`;
  - chuyển frame qua React (`onChangeFrame`);
  - chọn object qua redux `ACTIVATE_OBJECT` (`annotation.annotations.states/activatedStateID`);
  - ảnh thumbnail;
  - PATCH `create`/`delete` có `elements`.

  Nếu không tự chuyển được frame, widget báo để bạn chuyển tay.
- **Luồng xóa/hoàn tác chưa nghiệm thu trên CVAT thật.** Cần một Job demo được phép ghi; checklist ở
  `docs/ACE_xoa_hoan_tac_ban_giao.md` mục 5. Không thử trên Job 46 hay job làm thật.
- Máy này không có Node: `bbox_widget.cjs` mới chạy qua shim trong trình duyệt; CI sẽ chạy bằng Node.
- Prediction từ `/predict` luôn “Chưa có điểm”. Ảnh mới chấm qua nút “Chấm ảnh mới” (`/m31/ace/live/score`). Trên máy hiện tại nút này vẫn trả “Chưa có điểm” vì thiếu checkpoint PAL5 và báo cáo đối chiếu bộ trích (`tools/prenms_validate.py`); xem `docs/ACE_cham_anh_moi_va_nghiem_thu.md`.
- Box đã sửa tay không được chấm lại (ghi “Đã sửa thủ công/chưa chấm lại”).
- Thao tác chỉ ghi nhận cho frame đã đồng bộ. Sửa ở frame chưa bấm xác nhận hoặc đồng bộ thì chưa có trong nhật ký.
- API không có xác thực riêng; chỉ nên chạy server ở `127.0.0.1`.
