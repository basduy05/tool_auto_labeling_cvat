# Hướng dẫn ACE Studio cho người mới

Bạn có ảnh và một bộ nhãn vẽ sẵn. ACE Studio giúp xem ảnh nào cần kiểm tra trước,
box nào có thể giữ/sửa/loại, vùng nào có thể bị thiếu; sau đó gửi phần nhãn bạn
đã đồng ý sang CVAT để tiếp tục làm việc.

Hướng dẫn theo giao diện web ngày 11/12/2026. Bắt đầu bằng bộ 5 ảnh trong
[trang giới thiệu](README.md); chưa cần đưa dataset lớn vào lần đầu.

## 1. Mở tool

Nếu máy đã cài đủ môi trường, mở PowerShell trong thư mục dự án:

```powershell
cd D:\tool_auto_labeling_cvat
python tools/start_ace_web.py
```

Nếu đã cài theo bộ cài `.venv-ace`, dùng:

```powershell
.\.venv-ace\Scripts\python.exe tools/start_ace_web.py
```

Nếu repo nằm ở thư mục khác, thay đường dẫn `cd` bằng thư mục thực tế trên máy bạn.

Chọn một lệnh đúng môi trường của máy, không cần chạy cả hai. Giữ cửa sổ
PowerShell đang mở rồi vào **http://127.0.0.1:5001/m31/ace/app** bằng Chrome/Edge.
Máy chưa cài: làm theo [hướng dẫn cài lần đầu](../ACE_Local_Cho_Ban_Cung_Nhom.md).

Giao diện main mới có đăng nhập Studio: dùng tài khoản đã được quản trị viên duyệt.
Tài khoản Studio khác token CVAT. Nếu được chuyển tới trang đăng nhập, đăng nhập
trước rồi vào Studio; không tắt kiểm tra đăng nhập để tiếp tục.

Web có ba bước trên thanh bên: **Nhập dữ liệu → Đánh giá & duyệt → Gửi sang CVAT**.
Chưa cần tài khoản CVAT nếu chỉ upload, chấm và tải kết quả trên web.

## 2. Chuẩn bị ảnh và nhãn

| Bạn đang có | Cách bắt đầu |
|---|---|
| Ảnh và annotation XML | Upload ảnh vào Image, XML vào Annotation |
| Chỉ có ảnh | Upload ảnh, để trống Annotation; dùng YOLO11s tạo nhãn ở bước 2 |
| Ảnh và nhãn đã nằm trên CVAT | Mở **Lấy ảnh và nhãn từ CVAT**; nhập máy chủ, token và Job ID |
| XML riêng nhưng ảnh nằm trên CVAT | Cũng đọc Job, đồng thời chọn **XML thay thế** |

Lần đầu nên dùng CVAT for images XML. Tool còn hỗ trợ COCO JSON, YOLO TXT/ZIP
kèm `classes.txt` hoặc `obj.names`, và JSONL theo hợp đồng của tool. Không trộn
nhiều định dạng annotation trong cùng một lần upload. Phạm vi demo là box 2D
không xoay; track/video/polygon chưa thuộc hướng dẫn này.

Ví dụ XML ghi `name="street_01.jpg"` thì phải chọn đúng ảnh `street_01.jpg`,
đúng kích thước. Đừng đổi tên ảnh, resize ảnh hoặc dùng hai ảnh trùng tên trong
cùng bộ upload. XML của model khác không cần confidence khi dùng PAL5 đối chiếu.

## 3. Upload

1. Ở **1. Image**, bấm **Chọn ảnh hoặc ZIP ảnh**, chọn ảnh hoặc `images.zip`.
2. Ở **2. Annotation**, bấm **Chọn annotation**, chọn `annotations.xml`.
3. Đặt **Tên bộ dữ liệu**, ví dụ `Demo ACE - lan 1`.
4. Giữ bộ cấu hình BDD của nhóm. Tên round là phiên bản model/cấu hình, không phải tên dữ liệu bạn vừa upload.
5. Bấm **Tải lên & kiểm tra →**. Xem thông báo ảnh/nhãn không khớp tại **Kiểm tra dữ liệu đầu vào** nếu có.

Upload chưa có nghĩa là đã chấm điểm. Ảnh và nhãn nguồn được lưu trên máy backend;
những lần sau có thể mở ở **Tiếp tục bộ dữ liệu đã có**.

## 4. Chấm điểm

**Đã có XML:** chọn **Nhãn cần đánh giá: Annotation đã tải lên**, **Cách chấm: PAL5**.
Bấm **Chấm ảnh này** để thử trước, sau đó **Chấm toàn bộ** nếu ảnh thử hoạt động.

**Chỉ có ảnh:** chọn **Tạo pre-label bằng YOLO11s**, giữ luồng
**YOLO11s tạo nhãn → PAL5 đánh giá**, rồi chấm ảnh hoặc toàn bộ.
Lựa chọn **PAL5 tạo pre-label** chỉ tạo nhãn; không tự chấm prediction của chính PAL5.

Trên CPU có thể phải chờ. **Dừng** kết thúc sau ảnh đang xử lý. **Chấm toàn bộ**
xử lý cả dataset, không chỉ các ảnh đang hiện trong bộ lọc.

## 5. Hiểu kết quả

| Thông tin trên màn hình | Cách hiểu |
|---|---|
| Điểm box / điểm box trung bình | Mức khớp lớp/vị trí với model kiểm tra; không phải xác suất đúng hoặc accuracy |
| Công sửa dự kiến | Tổng thao tác ước lượng trên nhãn ban đầu: xóa + đổi lớp + chỉnh vị trí + thêm |
| Thấp / Vừa / Cao | Mức ưu tiên review theo policy; chưa phải cam kết thời gian sửa |
| Xóa / nghi thừa | Box model chưa đối chứng được hoặc nghi trùng; bạn kiểm tra trước khi loại |
| Đổi lớp | Có thể tận dụng vùng đã khoanh, cần xem lại tên lớp |
| Chỉnh vị trí | Cần xem lại khung bao vật thể |
| Thêm / nghi thiếu | Model gợi ý còn vật thể chưa được gán nhãn; chỉ thêm khi bạn đã xem vùng |
| Dấu “—” hoặc chưa chấm được | Chưa có ước lượng hợp lệ; không hiểu là 0 lỗi |

Ví dụ **xóa ≈ 1,3 box** là lượng thao tác kỳ vọng, không phải yêu cầu xóa một phần
của box. Một box cần đổi lớp và chỉnh vị trí có thể tính hai thao tác. Điểm/công
sửa phía trên thuộc **nhãn gốc trước khi lọc**; chúng không tự trở thành điểm mới
của bản nháp bạn vừa sửa. Công sửa của dataset chỉ tổng hợp các ảnh có ước lượng,
không tự suy ra số phút hoặc số công đã tiết kiệm.

## 6. Xem ảnh và duyệt từng box

1. Chọn ảnh trong danh sách. Mặc định ảnh có công sửa cao đứng trước.
2. Chọn **Nhãn gốc** để xem đầu vào; **Bản nháp** để xem phần đang chọn sử dụng.
3. Bật **Hiện điểm** nếu cần. Bấm **Xem box** ở thẻ box bên phải để xem riêng.
4. Lăn chuột để zoom, kéo ảnh để di chuyển. **Toàn ảnh** đặt lại zoom;
   **Bỏ chọn box** bỏ lựa chọn, **Chỉ box đang chọn** bật/tắt việc xem riêng.
5. Dùng **Hiện box chưa chọn gửi** khi muốn đối chiếu các box đã loại khỏi nháp.

Bộ lọc **Chưa chọn gửi** lọc theo lựa chọn của bản nháp. **Có cảnh báo** lọc theo
nhận xét của model, kể cả box đang giữ. Một box có thể nằm trong cả hai nhóm.

| Nút / hành động | Kết quả |
|---|---|
| **Giữ** | Chọn box vào phần nháp sử dụng |
| **Loại khỏi nháp** | Không gửi box đó; không xóa nhãn nguồn hoặc annotation đã có trên CVAT |
| **Dùng gợi ý sửa** | Áp lớp/tọa độ model đề xuất vào nháp; kiểm tra preview trước khi lưu |
| **Giữ nhãn gốc** | Xác nhận đã xem box bị cảnh báo nhưng muốn giữ nguyên; cần ghi chú |
| **Sửa lớp / tọa độ** | Tự chọn lớp hoặc nhập tọa độ; **Lưu tọa độ** cập nhật nháp, chưa duyệt cả ảnh |
| **Xem vùng → Thêm vào nháp** | Thêm vùng nghi thiếu đã xem; **Bỏ chọn thêm** nếu đổi ý |

Box đúng vị trí nhưng sai tên không nhất thiết phải bỏ: có thể giữ vùng và đổi lớp.
Từ Manual, thêm một vùng chỉ chuyển sang Hybrid với vùng bạn chọn, không kéo lại
toàn bộ box gốc. Từ Full, thêm vùng chuyển sang Hybrid và giữ các box đang sử dụng.

## 7. Chọn Full, Hybrid hoặc Manual

| Tuyến | Khi nào dùng | Nháp sẽ sử dụng |
|---|---|---|
| **Full** | Bạn đã xem và muốn sử dụng toàn bộ box hợp lệ | Toàn bộ box hợp lệ, gồm sửa đã duyệt nếu có |
| **Hybrid** | Bạn muốn giữ/sửa một phần và có thể thêm vùng đã duyệt | Đúng các box/vùng bạn chọn |
| **Manual** | Bạn quyết định không sử dụng bộ pre-label của ảnh | 0 box; sẽ vẽ tay trong CVAT |

Gợi ý ban đầu và tuyến bạn chọn là hai thông tin khác nhau. Model gợi ý Manual
không chứng minh mọi box đều sai. Full cũng không chứng minh nhãn đủ/đúng 100%.
Luồng đối chiếu hiện không đảm bảo tự gợi ý Full; bạn có thể chủ động chọn Full
sau khi kiểm tra, nếu tuyến được phép, rồi ghi lý do chọn khác gợi ý.

Muốn dùng toàn bộ gợi ý PAL5 cho một ảnh: bấm **Xem & dùng gợi ý PAL5**, xem số
box giữ/sửa/bỏ/thêm. **Xem bản nháp** chỉ mở bản xem trước; **Đồng ý gợi ý & lưu
bản nháp** mới lưu. Bạn vẫn cần kiểm tra vì gợi ý model có thể sai.

Muốn làm nhiều ảnh: chọn phạm vi rồi **Xem gợi ý nhiều ảnh**. Các ảnh đã duyệt
được giữ nguyên; ảnh bị chặn được báo riêng, không coi toàn bộ lượt là thành công.

## 8. Lưu quyết định

Bấm **Đồng ý & lưu bản nháp ✓**, hoặc **Lưu & ảnh tiếp →** để lưu rồi chuyển ảnh.
Nếu có yêu cầu, nhập **Ghi chú quyết định** ngay cạnh nút lưu, ví dụ:
“Đã xem vùng gợi ý; giữ khung xe và đổi lớp theo đối tượng trong ảnh.”

Nếu báo còn box chưa duyệt, bấm **Duyệt box cần sửa**. Với từng box, dùng gợi ý
sửa, tự sửa, giữ nguyên có ghi chú hoặc loại khỏi nháp. Lưu lỗi thì không chuyển
ảnh; lựa chọn đang sửa vẫn còn trên trang để bạn xử lý rồi thử lại.

Chỉ khi có **Đã duyệt và lưu** mới coi review đã lưu. Tải lại trang chỉ giữ phần
đã lưu; không đảm bảo giữ các thao tác đang sửa dở. **Khôi phục gợi ý** bỏ nháp
của ảnh sau xác nhận; không xóa nhãn nguồn/CVAT. Chấm lại ảnh làm nháp cũ cần duyệt lại.

## 9. Xem lớp cần kiểm tra và tải kết quả

Kéo tới **Lớp pre-label cần kiểm tra**. Xem lớp có nhiều cảnh báo đổi lớp, vị trí,
thừa/trùng hoặc thiếu; mở **Xem ví dụ** trước khi kết luận. Lớp ít mẫu được báo
riêng. Bộ 5 ảnh demo có thể chưa đủ mẫu cho một số lớp; không ép xuất bảng xếp hạng.

Đây là dấu hiệu cần kiểm tra nhãn/model, chưa chứng minh model yếu ở lớp đó.
Cần đánh giá độc lập nếu muốn kết luận bằng Precision/Recall/mAP.

Ở **Tải kết quả**, chọn XML nhãn gốc, XML nháp đã duyệt, điểm JSONL hoặc báo cáo
dataset JSON. XML nháp chỉ gồm ảnh đã duyệt; ảnh Manual có thể là image rỗng.
Bản xuất box 2D không đảm bảo giữ mọi metadata của XML ban đầu.

## 10. Gửi sang CVAT Local hoặc Online

1. Bấm **Đến bước gửi CVAT →**.
2. Chọn **Nơi gửi**: Local `http://localhost:8080`, Online `https://app.cvat.ai`,
   hoặc địa chỉ máy chủ khác. Không dán link Task/Job vào ô địa chỉ máy chủ.
3. Trên đúng CVAT đó, vào **Profile → Security**, tạo Personal Access Token
   có quyền **Read/Write** rồi dán vào **Token CVAT**. Giữ **Tự nhận diện**.
   Token API cũ cũng được hỗ trợ. Local/Online dùng token riêng.
   [Hướng dẫn token chính thức](https://docs.cvat.ai/docs/api_sdk/access_tokens/).
4. Nếu làm trong organization, mở **Lấy token / cấu hình organization** và nhập
   slug; không nhập tên hiển thị. Không dùng organization thì để trống.
5. Bấm **Kiểm tra kết nối CVAT**. Kiểm tra đúng địa chỉ và tài khoản hiển thị.
6. Chọn đích theo bảng dưới, giữ **Chỉ ảnh đã duyệt**, bỏ chọn ảnh không muốn gửi.
7. Bấm **Kiểm tra bản gửi →**. Xem số box mới, box đã có sẽ bỏ qua, ảnh Manual và mục bị chặn.
8. Nếu đúng, tích xác nhận, bấm **Xác nhận gửi sang CVAT ↗**, đọc và đồng ý hộp thoại.
9. Chờ thông báo **Đã gửi và đọc lại xác minh**. Mở liên kết Job, đối chiếu tên
   ảnh, lớp, vị trí và số box. Thông báo tạo Task đơn thuần chưa phải gửi nhãn xong.

| Đích | Bạn cần nhập | Hành vi |
|---|---|---|
| **Tạo Task mới** | Tên Task; Project ID nếu muốn dùng project có sẵn | Upload ảnh đã chọn và thêm nhãn đã duyệt; ảnh Manual vẫn có thể có mặt để vẽ tay |
| **Job có sẵn** | Job ID của một Job ảnh đã có | Chỉ thêm box của nháp; không upload ảnh mới vào Job, không xóa nhãn đang có |

Ví dụ link `/tasks/100/jobs/200` thì Job ID là **200**. Với Job có sẵn, tên và
kích thước ảnh phải khớp; lưu các sửa đổi đang làm trong CVAT trước khi kiểm tra.
Box đã có đúng lớp/tọa độ có thể được bỏ qua; box chỉ gần trùng hoặc khác lớp
có thể chặn gửi để bạn xử lý. Đổi token/đích/nháp phải kiểm tra bản gửi lại.

Khi luyện/demo, tạo Task demo riêng hoặc dùng Job demo được cho phép. Không dùng
Job đang làm thật. Sau refresh, nhập lại token để đối soát/hoàn tác.

## 11. Khi gặp lỗi

| Hiện tượng | Việc cần làm |
|---|---|
| Không mở được web | Giữ server chạy; kiểm tra đúng cổng 5001 và môi trường Python |
| Model chưa sẵn sàng | Mở **Cấu hình model**, kiểm tra lại; nhờ người cài bổ sung runtime, không chỉ upload lại XML |
| XML không khớp ảnh | Kiểm tra tên, kích thước ảnh, định dạng và ảnh trùng tên |
| Chưa chấm được / không có điểm | Đọc nguyên nhân; kiểm tra lớp được hỗ trợ và model, không coi đây là Manual tự động |
| Nút lưu tưởng như không chạy | Xem lỗi cạnh nút: thiếu ghi chú, Hybrid rỗng hoặc còn box chưa duyệt sửa |
| 401 / Invalid token | Dùng token của đúng máy chủ; kiểm tra hết hạn/thu hồi; thử Tự nhận diện hoặc tạo token mới |
| 403 | Kiểm tra Read/Write, quyền tài khoản trên Job/Project và organization |
| Gửi chưa rõ kết quả | Bấm **Kiểm tra kết quả gửi**, không bấm gửi lặp để thử |
| Muốn bỏ lần gửi | **Hoàn tác lần gửi này** chỉ xóa shape lần gửi đã tạo và chưa bị sửa; Task và nhãn khác giữ nguyên |

Nếu phải gửi lỗi cho đội dev: ghi bước, tên ảnh, nguồn annotation, thông báo đầy đủ
và ảnh chụp màn hình; không gửi token. Khi cần quay lại, dùng **Tiếp tục bộ dữ liệu
đã có**, không nhất thiết phải upload/chấm lại từ đầu.
