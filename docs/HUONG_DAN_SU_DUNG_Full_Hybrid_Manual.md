# Hướng dẫn sử dụng: Pre-label có chấm điểm và định tuyến Full / Hybrid / Manual

Áp dụng cho AutoCVAT v2.23, tab **Pre-label** của widget.

Tài liệu kỹ thuật (quy tắc, nguồn ngưỡng, test, khoảng trống) nằm ở [ACE_ops_route_Full_Hybrid_Manual.md](ACE_ops_route_Full_Hybrid_Manual.md).

> **Policy hiện tại là thử nghiệm, chưa kiểm chứng.** Tool chỉ **gợi ý** tuyến. Mọi box chỉ vào CVAT sau khi bạn xem trước và bấm xác nhận. Tool không tự chấp nhận, không xóa annotation đã có và không đánh dấu Job hoàn thành.

---

## 1. Ba tuyến nghĩa là gì

| Tuyến | Khi nào tool gợi ý | Đưa gì vào CVAT | Bạn làm gì sau đó |
|---|---|---|---|
| **FULL** | Pre-label tốt: ≥ 80 % box đạt ngưỡng giữ, không có box bị loại, công sửa ước lượng thấp, ít box phải thêm | **Toàn bộ** box hợp lệ của pre-label | Rà lại rồi sửa nhẹ. Full **không** có nghĩa là đã đúng. |
| **HYBRID** | Có box tốt, nhưng cũng có box đáng ngờ hoặc còn nhiều chỗ thiếu | **Chỉ các box đã chọn**. Mặc định là các box GIỮ. | Xem lại các box không gửi, vẽ thêm phần thiếu |
| **MANUAL** | Không chấm được, không có detection, không có box nào đủ tốt, hoặc sửa còn tốn hơn vẽ lại | **Không gì cả** | Tool mở frame để bạn vẽ tay |

Trạng thái của từng box trong bản nháp:

| Trạng thái | Khi nào | Mặc định |
|---|---|---|
| **GIỮ** | p_tp ≥ 0,80 | được gửi ở Hybrid |
| **XEM LẠI** | p_tp nằm giữa, hoặc có dấu hiệu trùng, sai lớp hay lệch vị trí | không gửi ở Hybrid |
| **LOẠI** | p_tp ≤ 0,45, hình học lỗi, hoặc lớp không hợp lệ | không gửi ở Hybrid. Box hình học lỗi thì không bao giờ được gửi, kể cả ở Full. |

> p_tp là điểm CLC ước lượng khả năng box đúng (chưa hiệu chỉnh), **không phải** confidence của detector. "Tỷ lệ box đạt ngưỡng giữ" **không phải** tỷ lệ đúng thực tế.

---

## 2. Chuẩn bị (làm một lần)

1. **Backend** chạy như thường lệ (mặc định `http://127.0.0.1:5000`).
2. **File policy** `runs/ace_ops/ops_policy.json` phải có trên máy chạy backend. Nếu chưa có, người có GT Calib chạy lệnh sau:

   ```powershell
   venv\Scripts\python.exe -X utf8 tools\ace_ops_policy.py --profile bdd10_round5 --gt-root <thư mục GT Calib> --out runs\ace_ops
   ```

3. **Widget:** cài lại extension từ `releases/AutoCVAT_Extension.zip`, hoặc dán `web_client/devtools_snippet.js` vào DevTools trên trang CVAT.
4. Trên widget, mở tab **Server** và kiểm tra địa chỉ server. Ở tab **ACE Review**, chọn profile `bdd10_round5`; tab Pre-label dùng chung profile này.

Kiểm tra nhanh: mở `http://127.0.0.1:5000/m31/ace/ops/status?profile=bdd10_round5`. Kết quả phải có `"status": "available"` và nhãn "Policy thử nghiệm / chưa kiểm chứng".
- Nếu là `unavailable`: thiếu file policy, nên mọi ảnh chỉ được Manual.
- Nếu là `incompatible`: policy được sinh cho checkpoint hoặc CLC khác.

---

## 3. Làm từng frame (A → B → C → D)

Mở Job trên CVAT, đi tới frame cần gán nhãn, mở widget rồi vào tab **Pre-label**.

### A. Tạo pre-label và chấm điểm

Bấm **"A. Tạo pre-label & chấm frame hiện tại (detector của profile)"**.

Tool lấy **ảnh gốc** của frame từ CVAT, chạy detector của profile (checkpoint đã khóa) và chấm bằng CLC cùng bộ ước lượng công sửa. Bước này chạy trên CPU nên có thể mất vài giây. Chưa có gì được ghi vào CVAT ở bước này.

### B. Đọc tuyến đề xuất

- **Badge:** FULL / HYBRID / MANUAL. Nếu có thêm chữ "(chưa chấm được)" thì ảnh chỉ được Manual.
- **Lý do** bằng tiếng Việt, ví dụ:
  - "Tỷ lệ box đạt ngưỡng giữ thấp";
  - "Ước lượng phải thêm nhiều box", kèm giá trị và mức ngưỡng;
  - "Có box bị loại khỏi bản nháp".
- **Số liệu:**
  - điểm chất lượng ảnh;
  - tỷ lệ box đạt ngưỡng giữ (ví dụ 6/11);
  - **Công sửa ước lượng trên pre-label gốc**: tổng, xóa, đổi lớp, chỉnh vị trí, thêm;
  - công vẽ lại ước lượng và tỷ lệ sửa/vẽ.
- `route_proxy` của ACE chỉ hiện ra để tham khảo. Đó là thang khác, không phải tuyến ở đây.

> Điểm trung bình cao không có nghĩa là không có vật bị bỏ sót. Hãy xem ước lượng "thêm".

### C. Xem trước bản nháp

Trên ảnh, ba loại box được phân biệt bằng **nét vẽ và chữ**, không chỉ bằng màu:

| Ký hiệu | Ý nghĩa |
|---|---|
| ━ nét liền, chữ **GỬI** | sẽ được đưa vào CVAT |
| ┅ nét gạch, chữ **XEM LẠI** | không gửi |
| ┈ chấm chấm, chữ **LOẠI** | không gửi |

- Tick **"Xem prediction gốc (chưa lọc)"** để xem toàn bộ box gốc của detector.
- Danh sách box bên dưới cho biết với từng box: trạng thái, lớp, p_tp, confidence và lý do.
- Dòng tổng ghi "gửi N box · không gửi M box".

**Override** (khi bạn không đồng ý với đề xuất):
- Đổi tuyến trong ô **"Tuyến áp dụng"**. Tuyến bị chặn thì bị mờ, không chọn được.
- Ở Hybrid, tick hoặc bỏ tick từng box. Box hình học lỗi và box có lớp không có trong Job thì không tick được.
- Khi đã override, nút xác nhận có thêm chữ **(override)**, và bạn **phải nhập lý do** vào ô "Lý do override". Lý do được ghi vào nhật ký.

### D. Xác nhận

Nút đổi chữ theo tuyến:

| Tuyến | Nút | Khi bấm |
|---|---|---|
| Full | **Xem trước và đưa toàn bộ pre-label vào CVAT** | Tool kiểm tra rồi hỏi xác nhận lần cuối, sau đó ghi và đọc lại để xác minh |
| Hybrid | **Xem trước và đưa các box đã chọn vào CVAT** | như trên, nhưng chỉ ghi các box đã chọn |
| Manual | **Không dùng pre-label, chuyển sang vẽ thủ công** | không gửi box nào; ghi nhận Manual và mở frame để bạn vẽ |

Trước khi ghi, tool tự kiểm tra:
- đúng Job và đúng frame của bản nháp;
- CVAT **không còn chỉnh sửa chưa lưu** (hãy bấm Save trên CVAT trước);
- annotation của Job **không thay đổi** kể từ lúc chấm. Nếu đã thay đổi, bản nháp hết hiệu lực và bạn phải chấm lại;
- nhãn của từng box có trong Job;
- không trùng với box có sẵn (IoU ≥ 0,9). Nếu trùng, hãy bỏ chọn box đó ở Hybrid. Tool **không** tự xóa box cũ.

Sau khi ghi thành công, dòng trạng thái báo "Đã thêm N shape (ID …), đọc lại khớp bản nháp" và trang CVAT tự tải lại.

---

## 4. Khi có sự cố

| Thông báo | Nghĩa | Bạn làm |
|---|---|---|
| "Hãy lưu chỉnh sửa đang mở trong CVAT trước." | CVAT có thay đổi chưa lưu | Bấm Save trên CVAT rồi bấm lại |
| "Annotation của Job đã thay đổi từ lúc chấm…" | Bản nháp cũ | Bấm lại bước A |
| "… box trùng (IoU ≥ 0,9)…" | Box đã có sẵn trên CVAT | Chọn Hybrid và bỏ tick các box đó (cần nhập lý do override) |
| "… không có nhãn tương ứng trong Job…" | Lớp của model không có trong Job | Chọn Hybrid và bỏ tick, hoặc thêm nhãn vào Job |
| "Đây là override…: ghi lý do…" | Bạn đã đổi đề xuất | Nhập lý do |
| `[apply · unknown]` "Kết quả chưa rõ…" | Mạng mất phản hồi sau khi gửi | **Đừng bấm gửi lại.** Bấm **"Kiểm tra thao tác dang dở"**: tool đọc lại CVAT để đối soát và không bao giờ gửi lần hai. |
| `[apply · failed]` | CVAT từ chối | Không có gì được ghi; xem nội dung lỗi |
| Badge MANUAL "(chưa chấm được)" | Không chấm được ảnh, ví dụ do dùng model tùy chọn ở nút "Chạy detector đã chọn" | Dùng nút A, hoặc vẽ tay |

**Hoàn tác:** bấm **"Hoàn tác lần áp dụng gần nhất"**. Tool chỉ xóa đúng các shape do lần áp dụng đó tạo ra, và từ chối nếu bạn đã sửa các shape ấy. Annotation khác không bị đụng tới. Lịch sử hoàn tác lưu theo tab trình duyệt.

---

## 5. Làm cả Job

1. Bấm **"Chấm & định tuyến cả Job"** rồi xác nhận. Tool chấm lần lượt từng frame và **không ghi gì** vào CVAT. Bấm **Dừng** để ngừng bất cứ lúc nào.
2. Trong thẻ **"Thống kê tuyến trong Job"**, bấm **Làm mới** để xem:
   - số frame đã định tuyến trên tổng số frame;
   - số frame Full, Hybrid, Manual;
   - số frame **chưa chấm được**;
   - số frame **chưa xử lý**. Frame chưa chấm không bị tính vào tuyến nào.
3. Dùng ô **Lọc** để chỉ hiện Full, Hybrid hoặc Manual. Mỗi dòng cho biết số box giữ/xem/loại, công sửa, và trạng thái đã áp dụng, đã chọn Manual hay đã hoàn tác.
4. Bấm một dòng để mở lại snapshot của frame đó, rồi làm tiếp bước C → D như khi làm từng frame.

Gợi ý thứ tự làm việc:
- xử lý các frame **Full** trước (rà nhanh);
- sau đó tới **Hybrid** (xem lại các box không gửi, vẽ phần thiếu);
- cuối cùng là **Manual**.

---

## 6. Nhật ký

Mỗi frame có một snapshot, và mỗi thao tác có một dòng nhật ký, lưu trên máy chạy backend tại `runs/ace_ops_sessions/job_<id>/`:
- `snap_*.json`: prediction gốc, model, scorer, policy, điểm và quyết định;
- `log.jsonl`: tuyến đề xuất và tuyến bạn chọn, override và lý do, box gửi và không gửi, ID shape đã tạo, kết quả xác minh, hoàn tác.

Thư mục `runs/` không được commit. Đừng chia sẻ ra ngoài nhóm.

---

## 7. Giới hạn cần nhớ

- Policy **chưa được kiểm chứng** trên tập độc lập. Coi tuyến là gợi ý, không phải kết luận.
- Full hiếm khi xuất hiện (khoảng 7 % ảnh Calib) vì ngưỡng đặt bảo thủ.
- Chỉ **detector của profile** (nút A) mới cho Full hoặc Hybrid. Prediction từ model tùy chọn chỉ được Manual, và nút ghi thẳng prediction chưa chấm đã bị tắt.
- Nếu đổi checkpoint, CLC hoặc estimator, tool chuyển sang Manual-only cho đến khi có policy mới khớp với chúng.
