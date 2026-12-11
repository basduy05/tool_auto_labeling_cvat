# Use case ACE Studio

Phạm vi: web hiện tại ngày 11/12/2026, chấm ảnh và box 2D rồi duyệt trước khi gửi
CVAT. Đây là mô tả nghiệp vụ và điều kiện chấp nhận, không phải báo cáo các ca đã chạy.
Checklist nghiệm thu riêng ở [đây](../ACE_Web_Extension_Checklist.md).

**Vai trò:** người gán nhãn đưa dữ liệu vào; người duyệt quyết định nhãn; người
quản trị chuẩn bị môi trường/model và quyền CVAT. Một người có thể đảm nhiệm nhiều vai trò.

## Danh mục

| Mã | Người dùng muốn | Đầu ra chính |
|---|---|---|
| UC-01 | Chấm bộ ảnh + XML từ model khác | Dataset local, box nguồn và kết quả PAL5 |
| UC-02 | Tạo nhãn khi chỉ có ảnh | Pre-label YOLO11s và đánh giá PAL5 |
| UC-03 | Đọc ảnh/nhãn hoặc XML thay thế từ Job CVAT | Snapshot local để chấm |
| UC-04 | Biết ảnh nào cần xem trước | Danh sách ưu tiên và bộ lọc |
| UC-05 | Giữ, loại hoặc sửa từng box | Nháp theo quyết định người duyệt |
| UC-06 | Dùng toàn bộ box hợp lệ | Nháp Full đã duyệt |
| UC-07 | Dùng một phần pre-label | Nháp Hybrid đã duyệt |
| UC-08 | Không sử dụng pre-label của ảnh | Nháp Manual, 0 box gửi |
| UC-09 | Kiểm tra và thêm vùng nghi thiếu | Vùng có tọa độ được duyệt vào Hybrid |
| UC-10 | Đồng ý các gợi ý PAL5 cho một ảnh | Nháp giữ/sửa/bỏ/thêm đã xác nhận |
| UC-11 | Duyệt nhanh nhiều ảnh | Kết quả lưu và danh sách ảnh giữ nguyên/bị chặn |
| UC-12 | Tìm lớp nhãn có dấu hiệu cần kiểm tra | Báo cáo lớp và ví dụ |
| UC-13 | Lưu và tiếp tục review sau | Nháp đã duyệt được khôi phục |
| UC-14 | Tải nhãn và báo cáo | XML/JSONL/JSON theo lựa chọn |
| UC-15 | Tạo Task trên CVAT Local | Ảnh và nhãn đã duyệt trong Task demo mới |
| UC-16 | Thêm nhãn vào Job Local có sẵn | Chỉ box mới được thêm, nhãn cũ giữ nguyên |
| UC-17 | Gửi sang CVAT Online hoặc máy chủ khác | Luồng gửi tương tự, đúng máy chủ/tài khoản |
| UC-18 | Phát hiện lỗi kết nối và quyền trước khi gửi | Lỗi có hướng xử lý, không tạo Task bằng token sai |
| UC-19 | Kiểm tra lần gửi chưa rõ kết quả | Đối soát mà không gửi lặp |
| UC-20 | Hoàn tác lần gửi demo | Chỉ shape do lần gửi tạo và còn nguyên bị xóa |
| UC-21 | Xử lý dữ liệu/model không hỗ trợ | Lý do chưa chấm, không biến thiếu điểm thành điểm 0 |

## Nhập dữ liệu và chấm

### UC-01 — Chấm ảnh và XML đã có

**Điều kiện:** có ảnh khớp tên/kích thước XML, backend và PAL5 sẵn sàng.

**Luồng:** upload Image + Annotation → Tải lên & kiểm tra → chọn Annotation đã
tải lên / PAL5 → Chấm ảnh này hoặc Chấm toàn bộ → xem điểm/công sửa và gợi ý.

**Chấp nhận:** box hiển thị thuộc đúng XML, nhãn nguồn không bị thay bằng output
model. XML không confidence vẫn được đối chiếu. Upload/chấm không ghi CVAT.
Tên ảnh mơ hồ, lớp không hỗ trợ hoặc thiếu model phải có thông báo riêng.

### UC-02 — Tạo pre-label từ ảnh

**Điều kiện:** có ảnh; model tạo nhãn và model đánh giá sẵn sàng.

**Luồng:** upload ảnh không annotation → chọn nguồn tạo pre-label → YOLO11s tạo
nhãn → PAL5 đánh giá → chấm → xem preview và duyệt như UC-05–UC-09.

**Chấp nhận:** phân biệt model tạo với model kiểm tra. Nếu chọn **PAL5 tạo pre-label**,
đó là luồng chỉ tạo nhãn, không tự gắn điểm chất lượng cho prediction của chính nó.
Thiếu model không được báo hoàn thành với 0 box giả.

### UC-03 — Đọc từ CVAT

**Điều kiện:** token được đọc Job ảnh; Job và XML thay thế (nếu có) phù hợp.

**Luồng:** Lấy ảnh và nhãn từ CVAT → nhập URL/token/kiểu token/Job ID/organization
nếu cần → chọn XML thay thế hoặc để trống → Đọc dữ liệu từ Job → chấm snapshot.

**Chấp nhận:** có XML thay thế thì chấm nhãn XML, ảnh vẫn đọc từ CVAT. Không có
XML thì chấm annotation của Job. Chỉ đọc CVAT; snapshot không tự đổi theo các sửa
đổi về sau trên Job. Track, box xoay hoặc ánh xạ tên mơ hồ phải bị chặn đúng lý do.

### UC-04 — Ưu tiên ảnh cần review

**Điều kiện:** dataset có kết quả chấm cho ít nhất một ảnh.

**Luồng:** xem Công sửa cao trước → lọc lớp/gợi ý hoặc tìm tên → chuyển Điểm thấp
trước khi cần → chọn ảnh hoặc Ảnh chưa duyệt tiếp theo.

**Chấp nhận:** không dùng thiếu dữ liệu như công sửa 0. Bộ lọc hỗ trợ duyệt nhưng
không thu hẹp ngầm phạm vi Chấm toàn bộ. Các ô điểm/tổng công sửa vẫn mô tả đầu vào trước lọc box.

## Duyệt và lưu nháp

### UC-05 — Quyết định từng box

**Điều kiện:** ảnh đã được xử lý, có nháp và danh sách box.

**Luồng:** Xem box → zoom/pan → Giữ, Loại khỏi nháp, Dùng gợi ý sửa, tự sửa
lớp/tọa độ hoặc Giữ nhãn gốc có ghi chú → kiểm tra preview → lưu.

**Chấp nhận:** đúng vị trí nhưng sai lớp có thể đổi lớp, không bắt buộc vẽ lại.
Box chưa duyệt sửa bị chặn lưu nếu còn được chọn gửi. Loại khỏi nháp không xóa
nhãn gốc/CVAT. Box đã sửa không được hiển thị như vừa có điểm mới đã chấm lại.

### UC-06 — Full

**Điều kiện:** Full được phép; người duyệt muốn dùng toàn bộ box hợp lệ.

**Luồng:** xem ảnh/box → xử lý gợi ý sửa → chọn Full → ghi chú nếu trái gợi ý → lưu.

**Chấp nhận:** nháp dùng toàn bộ box hợp lệ theo quyết định. Loại một box khỏi
Full chuyển sang Hybrid. Full không phải xác nhận đúng/đủ 100%, và không đòi hỏi
model phải tự đề xuất Full để người dùng minh họa lựa chọn này.

### UC-07 — Hybrid

**Điều kiện:** Hybrid được phép; có ít nhất một box hoặc vùng đã chọn để sử dụng.

**Luồng:** chọn Hybrid → giữ/loại/sửa một phần → tùy chọn thêm vùng nghi thiếu →
xem đúng phần sẽ gửi → ghi chú khi cần → lưu.

**Chấp nhận:** số box gửi khớp nháp; giữ một box điểm thấp phải phản ánh quyết định
người duyệt. Nháp Hybrid rỗng không được lưu như bộ nhãn hoàn chỉnh; người dùng
chọn thêm box/vùng hoặc chuyển Manual.

### UC-08 — Manual

**Điều kiện:** người duyệt chọn không tận dụng pre-label của ảnh.

**Luồng:** chọn Manual → xem nháp 0 box; có thể Xem nhãn gốc → lưu.

**Chấp nhận:** 0 pre-label được gửi. Task mới vẫn có thể nhận ảnh để vẽ tay;
Job có sẵn không bị xóa annotation. Không hiểu gợi ý Manual là mọi box đều sai.

### UC-09 — Xem và thêm vùng nghi thiếu

**Điều kiện:** model trả ứng viên có tọa độ/lớp hợp lệ thuộc đúng lượt chấm.

**Luồng:** Xem vùng → kiểm tra vật thể → Thêm vào nháp hoặc bỏ qua → xem preview
→ lưu; Bỏ chọn thêm nếu đổi ý.

**Chấp nhận:** chỉ vùng được duyệt mới vào nháp. Từ Manual, thêm một vùng tạo
Hybrid chỉ có vùng đó, không kéo lại box mặc định ẩn. Từ Full giữ các box đang
dùng và chuyển Hybrid. Nếu chỉ có con số nghi thiếu mà không có tọa độ, không
được tạo box minh họa như đó là vị trí thật.

### UC-10 — Đồng ý toàn bộ gợi ý của một ảnh

**Điều kiện:** lượt chấm PAL5 có gợi ý hợp lệ; các thao tác được hỗ trợ.

**Luồng:** Xem & dùng gợi ý PAL5 → xem thống kê giữ/sửa/bỏ/thêm → Xem bản nháp
để kiểm tra, hoặc Đồng ý gợi ý & lưu bản nháp.

**Chấp nhận:** hủy không lưu; xem trước chưa gửi CVAT. Đồng ý áp đúng các gợi ý
được liệt kê, không chỉ giữ box điểm cao. Gợi ý chưa rõ/không hỗ trợ được báo là
bị chặn, không âm thầm bỏ nhãn. Dữ liệu đổi sau preview yêu cầu xem lại.

### UC-11 — Duyệt gợi ý nhiều ảnh

**Điều kiện:** có ảnh chưa duyệt trong phạm vi; mỗi lượt không quá 2.000 ảnh.

**Luồng:** chọn Ảnh đang lọc hoặc Toàn bộ dataset → Xem gợi ý nhiều ảnh → xem
các ảnh sẵn sàng/giữ nguyên/bị chặn → xác nhận phần phù hợp.

**Chấp nhận:** không ghi đè ảnh đã duyệt. Lỗi giữa lượt phải báo số ảnh đã lưu và
phần chưa xong, không gọi cả lượt là thành công. Không có gợi ý không được coi là 0 lỗi.

### UC-12 — Xem lớp có dấu hiệu cần kiểm tra

**Điều kiện:** có kết quả ảnh/box thuộc các lớp được hỗ trợ.

**Luồng:** xem Lớp pre-label cần kiểm tra → so số mẫu và loại cảnh báo → Xem ví dụ
→ tùy chọn xuất CSV/JSON.

**Chấp nhận:** dữ liệu trước lọc box; lớp ít mẫu/chưa hỗ trợ được phân biệt. Báo
cáo giúp chọn nhóm nhãn cần kiểm tra, không tự tuyên bố model yếu theo accuracy,
Precision/Recall/mAP nếu chưa có đo độc lập.

### UC-13 — Lưu, mở lại, khôi phục

**Luồng:** sửa nháp → Đồng ý & lưu bản nháp hoặc Lưu & ảnh tiếp → mở lại dataset.
Nếu muốn bỏ nháp, Khôi phục gợi ý và xác nhận; sau đó cần duyệt lại.

**Chấp nhận:** nháp/vùng thêm đã lưu còn sau refresh; phần đang sửa dở không được
cam kết giữ. Lưu lỗi không chuyển ảnh; thông báo nằm cạnh nút lưu và có cách xử
lý box chưa duyệt. Chấm lại không dùng nháp cũ như xác nhận cho kết quả mới.

### UC-14 — Xuất kết quả

**Luồng:** chọn XML nhãn gốc/pre-label, XML nháp đã duyệt, JSONL điểm hoặc JSON
báo cáo → Tải kết quả. Báo cáo lớp có CSV/JSON riêng.

**Chấp nhận:** phân biệt nhãn gốc và nháp. Nháp chưa duyệt không lọt vào XML nháp;
Manual xuất ảnh không box nếu nằm trong phạm vi bản xuất. Metadata ngoài box 2D
không được cam kết bảo toàn trong file xuất; nguồn local vẫn giữ nguyên.

## Gửi, xác minh và hoàn tác CVAT

### UC-15 — Tạo Task mới trên CVAT Local

**Điều kiện:** nháp đã duyệt; CVAT Local chạy; token hợp lệ và tài khoản có quyền tạo Task.

**Luồng:** Nơi gửi Local → token/Tự nhận diện → Kiểm tra kết nối CVAT → Tạo Task
mới → tên Task/Project nếu có → chọn ảnh → Kiểm tra bản gửi → xem/xác nhận → gửi
→ chờ đọc lại xác minh → mở Job.

**Chấp nhận:** kiểm tra kết nối/bản gửi chưa tạo Task; chỉ sau xác nhận mới tải
ảnh và nhãn. Nhãn gửi khớp nháp. Manual nhận ảnh để vẽ tay, không nhận pre-label.
Lỗi xử lý ảnh sau tạo Task phải giữ và báo Task ID, không tự xóa Task.

### UC-16 — Thêm vào Job Local có sẵn

**Điều kiện:** Job demo đã có đúng ảnh, lớp và quyền; các sửa đổi trong CVAT đã lưu.

**Luồng:** chọn Job có sẵn, nhập Job ID → kiểm tra kết nối/bản gửi → xem ánh xạ,
box mới/bỏ qua/xung đột → xác nhận → đọc lại xác minh.

**Chấp nhận:** chỉ thêm shape mới; annotation/tracks/tags có sẵn giữ nguyên.
Box đúng lớp/tọa độ được bỏ qua nếu bật lựa chọn đó; box chỉ gần trùng/khác lớp,
tên ảnh mơ hồ hoặc kích thước khác bị chặn. Không dùng Job ID để upload thêm ảnh.

### UC-17 — Gửi CVAT Online / máy chủ khác

**Điều kiện:** token của đúng máy chủ; kết nối mạng và quyền tài khoản/organization phù hợp.

**Luồng:** chọn Online hoặc Máy chủ CVAT khác → nhập token riêng → kiểm tra tài
khoản → chọn tạo Task hoặc Job có sẵn → tiếp tục như UC-15 hoặc UC-16.

**Chấp nhận:** PAT dùng Bearer, token API cũ dùng Token; tự nhận diện chỉ qua
yêu cầu GET, không thử lại yêu cầu ghi để dò token. Đổi máy chủ xóa token/ID cũ;
đổi token/organization vô hiệu bản gửi. Liên kết kết quả mở đúng máy chủ/Task/Job.

### UC-18 — Lỗi token, quyền hoặc kết nối

**Luồng thay thế:** token sai/hết hạn/sai máy chủ → 401; thiếu quyền/Read-Only →
báo quyền; máy chủ không chạy hoặc URL sai → thông báo tương ứng → người dùng
sửa cấu hình rồi kiểm tra lại.

**Chấp nhận:** không tạo Task với token đã bị xác định sai; PAT được xác định
chỉ đọc bị chặn trước khi tạo Task. Kết nối được không có nghĩa mọi Job đều ghi
được. Không hiển thị/lưu token trong báo cáo, URL hay localStorage; refresh yêu cầu nhập lại.

### UC-19 — Đối soát khi mất phản hồi

**Điều kiện:** có thông tin lần gửi; người dùng chọn lại đúng máy chủ/organization và token.

**Luồng:** Kiểm tra kết quả gửi → đọc CVAT/nhật ký → xem đã xác minh hay vẫn chưa rõ.

**Chấp nhận:** không POST/PATCH thêm lần nữa chỉ để thử. Nếu chỉ mới tạo Task mà
chưa đủ thông tin annotation để tự đối soát, báo giới hạn và Task ID nếu có;
người dùng kiểm tra CVAT, không tự tuyên bố gửi xong.

### UC-20 — Hoàn tác lần gửi

**Điều kiện:** lần gửi đã xác minh, có shape mới do lần đó tạo và shape chưa bị sửa.

**Luồng:** Hoàn tác lần gửi này → đọc phạm vi, xác nhận → xóa đúng shape được phép
→ đọc lại xác minh. Nếu mất phản hồi, dùng đối soát trước khi thử lại.

**Chấp nhận:** không xóa Task, shape có trước hoặc shape đã bị sửa. Box bỏ qua
vì đã có không thuộc phần hoàn tác. Chọn khác máy chủ/organization phải bị chặn
trước khi đọc/ghi lên đích khác.

### UC-21 — Chưa đủ dữ liệu để chấm

**Tình huống:** model chưa cài, lớp không được bao phủ, hình học không hỗ trợ,
pipeline chỉ tạo nhãn hoặc lỗi xử lý.

**Chấp nhận:** hiển thị lý do và trạng thái chưa chấm phù hợp; không gắn điểm
khớp 100, không biến thiếu điểm thành công sửa 0, không tự coi Manual là kết quả
đánh giá. Lựa chọn gửi nhãn chưa chấm chỉ khi backend cho phép và người dùng chủ
động duyệt/ghi lý do; không tự hạ điều kiện để gửi.

## Mẫu ghi kết quả thực hiện

| Ngày / bản code | Use case | Dữ liệu / ảnh | Local hay Online / Job demo | Kết quả quan sát | Bằng chứng | Trạng thái |
|---|---|---|---|---|---|---|
| Chưa ghi | Chưa chọn | Chưa chọn | Chưa chọn | Chưa thực hiện | Chưa có | Chưa thực hiện |

Chỉ ghi **Đạt** khi đã chạy và đối chiếu kết quả mong đợi. Phân biệt **giả lập**,
**chạy model thật** và **gửi CVAT thật**; một loại không thay thế bằng chứng của loại còn lại.
