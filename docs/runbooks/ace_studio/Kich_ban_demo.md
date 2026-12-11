# Kịch bản demo ACE Studio

Mục tiêu: cho người xem thấy một luồng hoàn chỉnh **nhãn đầu vào → đánh giá →
duyệt nháp → xác nhận gửi sang CVAT**. Thời lượng trình bày gợi ý **12–15 phút**,
không phải số đo thời gian inference; luyện trước theo tốc độ máy.

## 1. Chuẩn bị trước buổi demo

Người thuyết trình cầm tài liệu này; người thao tác đọc
[hướng dẫn người mới](Huong_dan_nguoi_moi.md). Một người có thể làm cả hai.

- Mở ACE Studio, đăng nhập bằng tài khoản đã được duyệt, kiểm tra model sẵn sàng.
  Nếu vừa đổi code, restart backend và Ctrl+F5. Tài khoản Studio khác token CVAT.
- Chuẩn bị `data/local/ace_studio_demo_20261211/images.zip` và `annotations.xml`.
  Đây là 5 ảnh/58 box từ nguồn có sẵn; nhãn có thể chưa tốt, không phải GT.
- Chấm thử bộ dữ liệu với tên riêng `Luyen demo`, ghi tên ảnh sẽ trình diễn.
  Không chỉnh model, policy hoặc nhãn nguồn để ép ra kết quả đẹp.
- Chuẩn bị CVAT Local hoặc Online, token Read/Write và một đích demo được cho phép.
  Không đưa token lên màn chiếu, slide, video hoặc tin nhắn.
- Nên dùng **Tạo Task mới** tên `ACE-DEMO-20261211-01` khi trình diễn lần đầu.
  Nếu dùng Job có sẵn, chuẩn bị Job demo với đúng 5 ảnh, đúng tên/kích thước.
- Lưu trạng thái đang sửa trong CVAT trước khi kiểm tra bản gửi.
- Quyết định trước sẽ trình diễn ghi thật trên **một** máy chủ hay chỉ dừng ở bản gửi.
  Chỉ chuyển Local/Online để giới thiệu cấu hình nếu chưa có quyền ghi ở máy chủ còn lại.

Khi bắt đầu lại buổi demo, upload thành dataset mới tên `Demo ACE - buoi trinh bay`.
Không bấm **Chấm toàn bộ** trên một dataset đã duyệt cần giữ nguyên. Nếu CPU chậm,
có thể mở dataset đã chấm trước, nói rõ đó là kết quả chạy trước trên cùng dữ liệu;
chấm một ảnh mới để minh họa thao tác. Không mô tả kết quả lưu sẵn là đang chạy trực tiếp.

## 2. Chọn ảnh cho từng tình huống

Các gợi ý dưới đây dựa trên kết quả đã có trên máy ngày 11/12/2026. Khi đổi model,
policy hoặc cách chấm, phải kiểm tra lại; không coi bảng là kết quả được bảo đảm.

| Ảnh | Box nguồn | Dùng để trình diễn | Đã quan sát ở lượt chấm có sẵn |
|---|---:|---|---|
| `162813cf-490517d3.jpg` | 7 | Đọc điểm, sửa tên lớp, Hybrid | 1 gợi ý đổi lớp, 3 vùng nghi thiếu |
| `19cdf432-562dbd6c.jpg` | 10 | Sửa vị trí hoặc xem gợi ý nhiều ảnh | Có gợi ý đổi lớp, chỉnh vị trí và kết hợp hai loại sửa |
| `64b61d94-ba8d05ce.jpg` | 25 | Vì sao cần review, Manual và box chồng khít | Gợi ý Manual; 25 box có 9 tổ hợp lớp/tọa độ khác nhau, 16 bản trùng chính xác |
| `6d971d30-a7b342ee.jpg` | 12 | Xem vùng nghi thiếu, thêm vào nháp | Gợi ý Manual, 13 vùng nghi thiếu; không đồng nghĩa cả 12 box đều sai |
| `6ef732ea-6345211b.jpg` | 4 | Người dùng chọn Full sau khi xem/sửa | 1 gợi ý đổi lớp, không có vùng nghi thiếu ở lượt đó |

Một số bản trùng có thể được model phân loại là “nghi thừa”, số khác là “nghi
trùng”; không đồng nhất con số cảnh báo “nghi trùng” với toàn bộ 16 bản trùng XML.
Các box trùng chồng khít nên khó thấy nếu chỉ nhìn ảnh; đây là lý do nên xem cả danh sách nhãn.

## 3. Trình diễn chính

### Cảnh 1 — Nêu vấn đề (khoảng 45 giây)

**Lời dẫn:** “Tôi có ảnh và nhãn từ một model khác. Tôi muốn kiểm tra chất lượng
trước khi đưa vào CVAT, biết ảnh nào cần xem trước và box nào nên giữ, sửa hoặc loại.”

Chỉ ba bước trên thanh bên. Nói rõ: “Model đưa ra gợi ý; quyết định cuối cùng là
của người duyệt. Ở phần này chưa có nhãn nào được gửi sang CVAT.”

### Cảnh 2 — Upload riêng ảnh và annotation (khoảng 1 phút)

1. Chọn **Nhập dữ liệu**.
2. Ô Image chọn `images.zip`; ô Annotation chọn `annotations.xml`.
3. Đặt tên buổi demo, giữ bộ cấu hình BDD của nhóm.
4. **Tải lên & kiểm tra →**. Xác nhận có **5 ảnh, 58 box nguồn**.

**Lời dẫn:** “Ảnh và annotation là hai đầu vào riêng. Tên ảnh phải khớp XML.
Nhãn gốc được giữ nguyên; tool tạo bản nháp để tôi duyệt.”

### Cảnh 3 — Chấm và giải thích đúng chỉ số (khoảng 1–2 phút, chưa tính thời gian chờ)

1. Nguồn **Annotation đã tải lên**, cách chấm **PAL5**.
2. Bấm **Chấm toàn bộ**, chờ trạng thái hoàn thành. Nếu không chấm được, đọc đúng
   nguyên nhân; không nói “ảnh lỗi” hoặc “Manual” chỉ vì chưa có điểm.
3. Chỉ tổng công sửa dataset, thứ tự công sửa cao trước và sáu ô chỉ số của một ảnh.

**Lời dẫn:** “Điểm này thể hiện mức khớp với PAL5, chưa phải xác suất nhãn đúng.
Công sửa là số thao tác ước lượng trên nhãn ban đầu, không phải số phút.
Một box vừa đổi lớp vừa chỉnh vị trí có thể tính hai thao tác.”

### Cảnh 4 — Hybrid và đổi lớp thay vì vẽ lại (khoảng 2 phút)

1. Tìm `162813cf-490517d3` trong ô tìm ảnh.
2. Chuyển **Nhãn gốc**, bật **Hiện điểm**, chọn box có gợi ý đổi lớp bằng **Xem box**.
3. Lăn chuột zoom, kéo ảnh, rồi bấm **Toàn ảnh**. Chuyển lại **Bản nháp**.
4. Chọn **Hybrid**. Với box đó, xem gợi ý; nếu phù hợp thì **Dùng gợi ý sửa**.
   Nếu model sai, dùng **Giữ nhãn gốc** và ghi rõ lý do đã xem.
5. Minh họa **Giữ** và **Loại khỏi nháp** trên một box; chỉ loại nếu quyết định phù hợp.
6. Ghi chú nếu cần, bấm **Đồng ý & lưu bản nháp ✓**.

**Kết quả cần thấy:** nháp phản ánh đúng lựa chọn và có trạng thái đã duyệt.
Nhãn nguồn không đổi, CVAT chưa đổi.

**Lời dẫn:** “Vị trí dùng được nhưng tên lớp cần đổi thì tôi tận dụng khung có sẵn.
Loại khỏi nháp là không sử dụng box, không phải xóa annotation đang có trên CVAT.”

### Cảnh 5 — Manual, vùng nghi thiếu và quyền quyết định của người dùng (khoảng 2 phút)

1. Mở `64b61d94-ba8d05ce`. Xem cảnh báo box trùng và gợi ý ban đầu.
2. Chọn **Manual**, xem nháp 0 box; bấm **Xem nhãn gốc** nếu cần đối chiếu.
3. Nếu chọn không dùng pre-label, lưu Manual. Không nói ảnh này “100% sai”.
4. Mở `6d971d30-a7b342ee`. Giữ Manual ban đầu, chọn một vùng nghi thiếu:
   **Xem vùng → Thêm vào nháp**.
5. Kiểm tra nháp chuyển Hybrid và chỉ có vùng mới được chọn; không tự khôi phục
   12 box cũ. Nếu bạn chủ động chọn Hybrid trước đó thì nháp có thể gồm các box mặc định của Hybrid.
6. Nhập ghi chú đã xem vùng, rồi **Lưu & ảnh tiếp →**.

**Lời dẫn:** “Manual là quyết định không dùng bộ pre-label hiện tại. Tôi vẫn có
thể tận dụng một vùng được kiểm tra riêng. Vùng nghi thiếu chỉ được thêm khi có
tọa độ thực và tôi đã xem, không tạo box từ một con số ước lượng.”

### Cảnh 6 — Full là lựa chọn có duyệt (khoảng 1 phút)

1. Mở `6ef732ea-6345211b`. Kiểm tra đủ bốn box và gợi ý đổi lớp nếu còn.
2. Chỉ khi đồng ý sau khi xem, duyệt sửa hoặc xác nhận giữ nguyên có lý do.
3. Chọn **Full**, kiểm tra nháp dùng toàn bộ box hợp lệ, nhập ghi chú chọn khác gợi ý,
   rồi lưu.

**Lời dẫn:** “Tôi đã kiểm tra và quyết định dùng toàn bộ. Full không phải chứng
nhận đúng 100%. Ở cấu hình đối chiếu hiện tại, Full có thể là quyết định chủ động
của người dùng chứ không phải tuyến model tự đề xuất.”

Nếu mắt người chưa đồng ý với nhãn, giữ Hybrid/Manual và giải thích lý do; không
ép chọn Full chỉ để đủ ba tuyến trong video.

### Cảnh 7 — Dùng gợi ý nhanh, báo cáo lớp và xuất (khoảng 1 phút)

1. Với ảnh `19cdf432-562dbd6c` chưa duyệt, **Xem & dùng gợi ý PAL5**.
2. Chỉ số giữ/sửa/bỏ/thêm; **Xem bản nháp** để kiểm tra rồi lưu nếu đồng ý.
   Có thể thay bằng **Xem gợi ý nhiều ảnh** để minh họa ảnh đã duyệt được giữ nguyên.
3. Cuộn tới **Lớp pre-label cần kiểm tra**, mở một ví dụ; nếu ít mẫu, nói rõ ít mẫu.
4. Chọn **XML bản nháp đã duyệt → Tải kết quả**.

**Lời dẫn:** “Bảng lớp giúp tìm nhóm nhãn cần xem thêm. Nó chưa chứng minh model
yếu theo Precision hay Recall. File XML nháp chỉ chứa các quyết định đã lưu.”

### Cảnh 8 — Gửi sang CVAT và đối chiếu thật (khoảng 2–3 phút, chưa tính chờ upload)

1. **Đến bước gửi CVAT →**. Chọn Local hoặc Online đúng nơi được phép demo.
2. Dán token riêng của máy chủ; giữ **Tự nhận diện**. Nếu cần, điền organization slug.
3. **Kiểm tra kết nối CVAT**: chỉ đúng địa chỉ và tài khoản; chưa tạo Task.
4. Chọn **Tạo Task mới**, nhập tên demo; hoặc Job demo đã chuẩn bị.
5. Giữ **Chỉ ảnh đã duyệt**, kiểm tra từng ảnh sẽ gửi. **Kiểm tra bản gửi →**.
6. Chỉ số ảnh, box mới, box đã có được bỏ qua và ảnh Manual. Mục bị chặn phải xử lý trước.
7. Tích xác nhận, **Xác nhận gửi sang CVAT ↗**, đồng ý hộp thoại.
8. Chờ **Đã gửi và đọc lại xác minh**, mở Job từ liên kết.
9. Trong CVAT, đối chiếu ảnh, lớp, vị trí và số box mới so với bản gửi.
   Ảnh Manual trong Task mới phải sẵn ảnh để vẽ tay nhưng không nhận pre-label.

**Lời dẫn:** “Bản nháp được lưu trước; đến lúc tôi xác nhận thì tool mới gửi.
CVAT Local và Online dùng cùng luồng, khác máy chủ và token. Gửi vào Job có sẵn
chỉ thêm nhãn, không xóa annotation trước đó.”

Nếu chưa có token/đích demo được cho phép, dừng ở bản kiểm tra hoặc dùng XML đã
xuất. Nói rõ phần gửi thật chưa trình diễn; không gọi ảnh chụp/mock là gửi thật thành công.

## 4. Các nhánh trình diễn thêm

| Nhánh | Thao tác | Điều cần nói |
|---|---|---|
| Tạo pre-label | Dataset khác chỉ upload một ảnh; YOLO11s tạo nhãn → PAL5 đánh giá | YOLO11s tạo, PAL5 kiểm tra; thời gian CPU cần luyện trước |
| Nguồn CVAT | Đọc một Job demo, chọn XML thay thế nếu muốn | Đọc snapshot; chưa sửa Job |
| Local và Online | Đổi Nơi gửi, xem URL/token cũ bị xóa, kiểm tra máy chủ thứ hai khi có token | Token không dùng chung; không cần gửi lặp cùng bộ nhãn chỉ để giới thiệu lựa chọn |
| Lưu bị chặn | Thử lưu khi còn box chưa duyệt; dùng nút Duyệt box cần sửa | Có thông báo cạnh nút, không âm thầm bỏ box |
| Hoàn tác | Trên lần gửi demo đã xác minh và chưa sửa shape, bấm Hoàn tác, xác nhận rồi kiểm tra CVAT | Chỉ shape lần gửi tạo bị xóa; Task và nhãn khác vẫn còn |

## 5. Khi có trục trặc trong buổi demo

| Vấn đề | Cách xử lý ngay |
|---|---|
| Chấm chậm | Chờ ảnh đang chạy hoặc Dừng; mở dataset luyện đã chấm và công bố rõ |
| Điểm/gợi ý khác bảng chuẩn bị | Trình bày kết quả đang thấy; ghi nhận cấu hình khác, không tự sửa số liệu |
| Token 401 | Kiểm tra đúng máy chủ, dùng token mới; nếu chưa xử lý được thì dừng phần gửi thật |
| Quyền 403 | Kiểm tra Read/Write, Job/Project và organization; không thử Job thật khác để vượt lỗi |
| Gửi chưa rõ kết quả | Kiểm tra kết quả gửi; đối chiếu CVAT trước, không bấm gửi lặp |
| Model nhận xét khác mắt người | Mở ảnh/box, ghi quyết định người duyệt; dùng đây để giải thích giới hạn model |

## 6. Câu hỏi thường gặp khi trình bày

**“Điểm 90 là đúng 90%?”** Không. Trong luồng hiện tại, đó là điểm đối chiếu với
model kiểm tra. Độ đúng cần có đánh giá độc lập.

**“Manual có xóa hết nhãn của tôi?”** Nháp không sử dụng pre-label của ảnh; XML
nguồn được giữ. Gửi vào Job có sẵn không xóa annotation đã có.

**“PAL5 là gì?”** Checkpoint detector của nhóm sau vòng active learning thứ 5,
được dùng làm model kiểm tra trong cấu hình hiện tại. PAL là quy trình chọn dữ
liệu khi huấn luyện; không phải một nhãn GT mà tool tra cứu để chấm ảnh online.

**“Có chứng minh không overfit chưa?”** Buổi demo này chỉ minh họa chức năng.
Muốn kết luận cần dữ liệu độc lập, provenance checkpoint và kết quả đo phù hợp.

**“Công sửa giảm bao nhiêu?”** Màn hình đang báo ước lượng trên nhãn gốc. Không
suy ra số phút/công tiết kiệm từ việc vừa loại box; cần đo review thực tế để kết luận.

## 7. Ghi nhận sau demo

Ghi ngày, bản code thực tế, tên dataset, ảnh đã dùng, đích Local/Online, Task/Job
demo và kết quả quan sát. Lưu bản XML nháp đã duyệt và ảnh chụp bản gửi/CVAT.
Các mục chưa chạy ghi **Chưa thực hiện**, không điền trước thành công. Không ghi token.
