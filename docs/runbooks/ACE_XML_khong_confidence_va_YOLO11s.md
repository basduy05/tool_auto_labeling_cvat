# Thử nghiệm v2.23.2: YOLO11s tạo nhãn, PAL5 đánh giá

Đây là phần bổ sung. CLC PAL5, đối chiếu YOLOv8m, Full/Hybrid/Manual, preview,
giữ/loại, ghi có xác nhận và hoàn tác vẫn được giữ. Không tự chuyển bộ chấm khi lỗi.

## Hai vai trò riêng

| Vai trò | Model | Đầu ra |
|---|---|---|
| Tạo pre-label mặc định trong tab Pre-label | YOLO11s BDD100K công khai của `dronefreak`, không phải checkpoint nhóm train | Box và lớp để PAL5 đánh giá |
| Đánh giá ảnh + nhãn (chế độ mới) | Checkpoint PAL vòng 5, giữ cố định | Mức đồng thuận lớp/vị trí, gợi ý sửa và vùng nghi thiếu |
| CLC theo kế hoạch (cũ) | Tham số CLC + correction estimator PAL5 | Chỉ chấm khi có đúng nguồn đặc trưng của box |
| Đối chiếu model (cũ) | YOLOv8m COCO | Giữ nguyên phương pháp cũ, phạm vi lớp hạn chế |

Nguồn YOLO11s: https://huggingface.co/dronefreak/bdd100k-yolo11s
Revision `4d1c0088a4c4911c2b27b79223f14ef575523d3b`, file `best.pt`.
SHA-256: `a4747292648f37f68ab997bea65a36391c41356f35e309a9f3d2eb1d3ea8d8e3`.
Lưu tại `runs/ace_generators/bdd100k_yolo11s.pt`; không commit weights.
Cài trên máy khác: `python tools/install_yolo11s_prelabel.py` (chỉ tải và kiểm hash).
PAL5: `runs/pal_v223_archive/round5/checkpoint/last.pt`, SHA-256
`765f50fb64a1a32eb98d572a7858b83e071af6920253ac344f3fbec225394117`.

## Demo do người dùng thực hiện

1. Khởi động lại backend từ checkout này, Reload extension rồi F5 CVAT.
2. Mở một Job demo. Tab **Pre-label** → **YOLO11s tạo nhãn → PAL5 đánh giá**.
   Hai dòng trạng thái phải hiện đúng tên model và sẵn sàng. Bấm tạo trên một ảnh.
   Lựa chọn **PAL5 tạo pre-label** dùng checkpoint PAL5 để tạo box trực tiếp,
   không gọi CLC và không tự đối chiếu lại chính box vừa tạo. Hiển thị nhãn chưa
   chấm; không có quality/effort giả. Bạn xem, chọn toàn bộ/một phần rồi xác nhận
   áp dụng hoặc xuất XML. Web cần ghi lý do khi lưu bản nháp chưa chấm. Trường
   hợp không có detection/lỗi model không mở gửi Full/Hybrid.
3. Kiểm tra điểm, gợi ý và bản nháp. Nút **Xuất XML ảnh vừa tạo nhãn** xuất toàn bộ
   box ban đầu của ảnh, trước lọc; không chỉ xuất phần đang chọn giữ.
4. Muốn duyệt gợi ý đổi lớp/chỉnh vị trí hoặc thêm vùng nghi thiếu: **ACE Review** →
   **Tải annotation XML lên** → XML vừa xuất (hoặc XML từ model khác) → chọn rõ
   **PAL5**. Danh sách chỉ hiện PAL5; CLC, đối chiếu YOLOv8m và tác vụ cũ được
   ẩn tạm thời trên widget và trang web. Code/artifact cũ vẫn được giữ để có thể bật lại.
   Cũng có thể lấy ảnh + annotation từ CVAT bằng nguồn còn lại, cùng chế độ mới.
5. Chấm một ảnh rồi cả bộ. Đầu vào chỉ cần ảnh, lớp và tọa độ nhãn; không điền
   confidence/pre_nms_count vào XML. Kết quả PAL5, prediction, gợi ý vùng thiếu
   và nháp không trả hai đặc trưng này, kể cả khi mở kết quả cũ. File XML gốc giữ
   nguyên để đối chiếu. Ngưỡng confidence nội bộ của detector vẫn được lưu trong
   cấu hình suy luận, không phải đặc trưng đầu vào của nhãn. CLC nâng cao giữ
   nguyên bộ đặc trưng và artifact đã fit.
6. Xem **Lớp pre-label cần kiểm tra**; mở ví dụ để đến ảnh/vùng liên quan, rồi xuất
   **CSV** hoặc **JSON**. Khi đổi phương pháp hoặc nguồn, báo cáo phiên cũ được ẩn;
   không cộng điểm giữa CLC và đánh giá ảnh + nhãn.
7. Chỉ áp dụng vào Job demo sau khi kiểm tra bản nháp và xác nhận. Chế độ chấm,
   xuất XML, báo cáo lớp đều không tự ghi CVAT. Tab Pre-label mặc định chỉ đưa box
   có thể giữ nguyên vào nháp Hybrid; box cần sửa được duyệt ở workspace XML.

## Báo cáo lớp có ý nghĩa gì?

- Tính trên annotation gốc trước lọc, không thay đổi khi người dùng bỏ box.
- `n_flagged / n_assessed`: tỷ lệ box được model kiểm tra cảnh báo trong phần đã
  có bằng chứng; **không phải tỷ lệ lỗi, Precision, Recall hay AP**.
- Tách nghi đổi lớp, lệch vị trí, thừa, trùng và vùng nghi thiếu. Một box vừa đổi lớp
  vừa chỉnh vị trí chỉ là một box cảnh báo, nhưng có hai loại thao tác.
- Vùng nghi thiếu thuộc lớp model đề xuất; không dùng số box bị thiếu làm mẫu số
  để suy Recall hoặc tạo tọa độ giả. Người dùng phải duyệt vùng trước khi thêm.
- Box chưa đánh giá được không được tính là đúng/sai hay score 0. Model không ra
  detection là thiếu bằng chứng, không phải nhãn đã đúng hoặc công sửa bằng 0.
- Ít hơn 5 mẫu không được xếp hạng là lớp yếu; hiển thị “Ít mẫu — cần xem thêm”.
  Đây là ngưỡng hiển thị kỹ thuật, không phải kiểm định thống kê.
- Các checkpoint/cấu hình kiểm tra khác nhau không được gộp để xếp hạng.
- “Lớp yếu” là nghi vấn về pre-label. Chưa thể kết luận model tạo nhãn yếu thật
  nếu chưa có review/GT đánh giá độc lập. Hai model có thể cùng sai. Với XML ngoài,
  nếu không có nguồn model thì không chứng minh được độc lập với model kiểm tra.

Chế độ mới tái sử dụng bộ đối chiếu ảnh/box đã có, thêm vai trò PAL5 và báo cáo lớp.
Nó **không phải CLC mới được fit**, không phục hồi confidence nguồn, không cho ra
xác suất TP đã hiệu chỉnh hay thời gian sửa đã kiểm chứng. Không đọc GT lúc chấm.
GT chỉ được dùng trong một phép đánh giá riêng, có chia fit/eval và khóa dữ liệu.

## Checklist nghiệm thu

| Ca | Mong đợi |
|---|---|
| XML model ngoài không confidence | Chế độ mới chấm được theo PAL5; không gọi CLC hoặc thay box gốc |
| Sai lớp nhưng đúng vị trí | Gợi ý đổi lớp, tọa độ cũ vẫn dùng được; chưa tự áp dụng |
| Lệch vị trí, trùng, vật thiếu | Tách loại gợi ý, có ví dụ và preview vùng thật |
| Model kiểm tra không phát hiện gì | Box chưa có điểm; không coi toàn bộ XML sai |
| Ít mẫu, thiếu lớp, lỗi ảnh | Hiện phạm vi/thiếu bằng chứng, không kết luận lớp yếu giả |
| Đổi chế độ | Tạo phiên tương ứng, không dùng điểm/nháp/báo cáo của chế độ trước |
| Thiếu/hash sai checkpoint | Báo thiếu/lỗi; không tự dùng model còn lại thay thế |
| Nguồn tạo và đánh giá cùng checkpoint đã biết | Chặn tự xác nhận |
| Xuất CSV/JSON | Có ghi rõ cảnh báo, số mẫu, phạm vi; không thay đổi annotation |
| Luồng cũ | CLC và đối chiếu vẫn chọn được; ghi/hoàn tác cần xác nhận như trước |

Test tự động dùng detector giả không thay thế nghiệm thu Job CVAT thật.

## Mức công sửa trong widget

Trong khung chi tiết ảnh, dòng **Công sửa (proxy): Thấp / Vừa / Cao** nằm trên
các ô số liệu. Mức này tính trên nhãn gốc trước lọc, không đổi theo lựa chọn
Full/Hybrid/Manual hoặc số box giữ lại trong nháp.

Danh sách ảnh mặc định sắp xếp **Công sửa dự kiến (cao → thấp)** theo tổng thao
tác trước lọc. Ví dụ 8 đứng trước 4 dù cả hai cùng mức Thấp; tổng bằng nhau thì
theo frame. Ảnh chưa chấm, thiếu thành phần hoặc chỉ có ước lượng một phần nằm
cuối, không thay bằng 0. Nút Ảnh trước/Ảnh sau đi theo danh sách đang sắp xếp.
Có thể chọn lại **Thứ tự frame**; đổi thứ tự không sửa nhãn, nháp hay ID frame.

- **Cùng công thức cho mọi chế độ:** `total_edit_units = delete_boxes +
  relabel_operations + resize_operations + add_boxes`. Một box vừa đổi lớp vừa
  chỉnh vị trí tính hai thao tác; không cộng `both_boxes` lần nữa.
- **CLC:** lấy tổng từ correction estimator. **Ảnh + nhãn / đối chiếu model:**
  lấy tổng thao tác model gợi ý trên annotation gốc. Hai nguồn ước lượng vẫn
  khác nhau; dùng chung đơn vị và ngưỡng không chứng minh chúng chính xác ngang nhau.
- **Ngưỡng khóa chung:** `configs/effort_levels.json`, policy
  `c7752e6e9326173b219e69a1b74cf71d43f0cdbaabdc964825aae5265f042153`.
  Thấp khi tổng < `13.224787145451277`; Vừa từ đó đến < `21.53261332563401`;
  Cao từ `21.53261332563401` trở lên. UI làm tròn số ngưỡng để đọc.
- Ngưỡng là phân vị 50/85 của **tổng dự đoán** trên 500 ảnh Calib PAL5:
  250 Thấp, 175 Vừa, 75 Cao. Chỉ là thang khối lượng phát triển, chưa được kiểm
  chứng bằng thời gian sửa hay độ đúng của nhãn. Không fit lại estimator, không
  mở file GT và không dùng Test để chọn ngưỡng.
- Ví dụ: tổng 4 và 8 đều Thấp theo thang này; tổng 16 là Vừa, 25 là Cao. Số box
  đối chứng và lựa chọn Full/Hybrid/Manual không làm thay đổi mức của cùng tổng.
- `expected_fp`/`effort_proxy` gốc của ACE giữ nguyên trong dữ liệu và chi tiết kỹ
  thuật. Chúng là proxy rủi ro box, không còn là nhãn công sửa chính.
- Thiếu bất kỳ thành phần nào, tổng không nhất quán, lớp/hình học chưa hỗ trợ,
  chưa chấm hay kết quả hết hiệu lực → chưa xếp mức toàn ảnh; không tự thay bằng 0.
  Nhãn gốc trống nhưng model có box đối chứng vẫn có thao tác thêm. Model kiểm
  tra không có detection thì thiếu bằng chứng, không kết luận công sửa thấp.

Tạo một policy mới có lưu hash nguồn và ID Calib (không ghi đè policy đã khóa):

```powershell
python tools/calibrate_effort_levels.py --bundle runs/pal_v223_archive/round5/p1 --estimator runs/correction_v1/estimator.json --clc runs/ace/clc_params.json --output data/local/effort_levels_candidate.json
```

Sau khi cập nhật: khởi động lại backend, nạp lại bundle extension và tải lại Job.
Mở lại ảnh để lấy kết quả mới; kết quả có đủ thành phần sẽ được xếp lại mức khi
đọc, giữ nguyên kết quả gốc và nháp. Kết quả thiếu/hết hiệu lực cần chấm lại. Các mức chưa
được xác nhận bằng thời gian sửa thực tế, không phải số phút.
