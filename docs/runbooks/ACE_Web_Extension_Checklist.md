# Nghiệm thu các chức năng extension được đưa sang web

Mở `http://127.0.0.1:5001/m31/ace/app`. Chỉ thử ghi trên Job demo được phép ghi.
Extension và web dùng chung services chấm; không dùng GT để chấm online.

| Chức năng | Cách thử / kết quả mong đợi |
|---|---|
| XML từ model khác | Upload ảnh + XML không confidence, chọn PAL5 đánh giá; thấy box gốc, điểm đối chiếu và công sửa; không tự gọi điểm này là CLC |
| CLC theo kế hoạch (hồi quy kỹ thuật) | CLC được giữ trong backend, đang ẩn khỏi giao diện web; kiểm tra qua API/test phù hợp. Chỉ chấm khi ghép đúng đặc trưng; không đủ dữ liệu phải báo chưa chấm, không tự fallback |
| Nguồn CVAT | Đọc ảnh/annotation từ Job; hoặc cùng ảnh Job nhưng XML khác; điểm phải thuộc đúng nhãn đã chọn; bước đọc không PATCH/POST CVAT |
| Tạo nhãn | Thử YOLO11s tạo nhãn → PAL5 đánh giá và PAL5 tạo pre-label (chỉ tạo nhãn); vai trò model đúng, không tự chấm prediction của chính PAL5; đổi luồng không dùng điểm/nháp của luồng trước |
| Công sửa | Thấy tổng, xóa, đổi lớp, vị trí, thêm; mức Thấp/Vừa/Cao giống extension với cùng tổng; thiếu thành phần không được coi là 0 |
| Ưu tiên dataset | Công sửa cao trước; chưa có ước lượng đứng cuối; lọc tên/lớp/gợi ý; Chấm toàn bộ vẫn xử lý toàn bộ dataset |
| Full / Hybrid | Chọn giữ/loại từng box; bỏ một box ở Full chuyển Hybrid; preview và số box gửi khớp lựa chọn |
| Đổi lớp / vị trí | Box đúng vị trí nhưng sai lớp có gợi ý đổi tên; phải duyệt sửa hoặc giữ nguyên có lý do trước khi lưu |
| Manual | Bản nháp không gửi box; không xóa annotation gốc/CVAT; mở nhãn gốc vẫn xem được |
| Preview | Chọn box chỉ hiện box đó, zoom/pan tự do; bỏ chọn/Toàn ảnh khôi phục; vùng nghi thiếu có tọa độ xem được trước khi thêm |
| Nhãn yếu | Bảng lớp dùng điểm/cảnh báo trước lọc, có ví dụ và CSV/JSON; không gắn nhãn Precision/Recall/AP khi không có đo GT |
| Lưu / khôi phục | Duyệt lưu, tải lại vẫn còn; Khôi phục gợi ý gọi API reset thành công, yêu cầu duyệt lại, file nguồn không đổi |
| Thêm vùng rồi lưu | Từ Manual, thêm 1 vùng chỉ gửi 1 vùng, không tự khôi phục box gốc; từ Full giữ nguyên các box đang gửi; Hybrid giữ đúng lựa chọn hiện tại. Thiếu ghi chú/box chưa duyệt phải báo ngay cạnh nút lưu. Hai nút lưu đều hoạt động; lưu lỗi không chuyển ảnh; tải lại còn vùng đã lưu |
| Đồng ý gợi ý PAL5 | Xem số box giữ/sửa/bỏ/thêm, hủy không lưu; xem nháp chỉ đổi preview; đồng ý mới lưu; ảnh gốc không đổi, không tự ghi CVAT |
| Duyệt nhiều ảnh | Chọn phạm vi; ảnh đã duyệt giữ nguyên; chưa chấm/chưa có gợi ý báo riêng; ảnh bị chấm lại sau preview phải bị chặn lưu |
| Preview nháp | Mặc định chỉ hiện box sẽ gửi; bật xem box không dùng hoặc chuyển nhãn gốc; bản nháp đã sửa không được gọi là điểm mới đã chấm |
| Xuất | XML gốc, XML nháp đã duyệt, JSONL điểm, JSON báo cáo tải được; nháp chưa duyệt không lọt vào XML |
| Gửi CVAT | Chưa duyệt/chưa xác nhận thì bị chặn; chỉ gửi đúng nháp đã duyệt, đọc lại xác minh; không tự hoàn thành Job |
| Local / Online | Chọn Local rồi Online; URL đúng, token/Job ID cũ bị xóa. Token đúng máy chủ; thử cả PAT Bearer và token API cũ. Không ghi dữ liệu khi chỉ kiểm tra kết nối |
| Tạo Task mới | Chưa có Job ID vẫn kiểm tra được tài khoản. Token sai/PAT chỉ đọc phải chặn trước tạo Task; kiểm tra cả Local và Online với tài khoản demo có quyền ghi |
| Token / quyền / organization | 401/403 có hướng xử lý ngay trong trang gửi; organization slug được gửi đúng; đổi token/organization làm bản gửi cũ hết hiệu lực. Không lưu token sau refresh; đối soát/hoàn tác giữ đúng máy chủ/organization ban đầu |
| Chống lặp / hoàn tác | Không gửi lặp; mất phản hồi phải đối soát; hoàn tác chỉ shape do lần gửi tạo và còn nguyên |
| Box đã có | Bật bỏ qua box đúng lớp/tọa độ; số box mới/bỏ qua đúng; box bỏ qua không bị hoàn tác; khác lớp hoặc chỉ gần trùng phải báo xung đột |
| Nhiều ảnh có ứng viên thêm | `reference:0` ở hai ảnh phải xác minh thành hai shape riêng; đối soát/hoàn tác không nhầm theo mã candidate |
| Tiến trình CVAT | Đọc nhật ký trong khi gửi, mở đúng Job khi xong; đang chờ hoặc kết quả chưa rõ không gửi lại; sau hoàn tác không cho hoàn tác lặp |

Kiểm thử tự động dùng CVAT giả lập. Chấm ảnh thật bằng PAL5 chỉ chứng minh
pipeline thực thi, không chứng minh điểm chính xác. Snapshot annotation đang có
trên CVAT dùng để đánh giá; bước gửi của web giữ nguyên annotation có sẵn và chặn
box trùng. Sửa/xóa các annotation đang tồn tại vẫn thực hiện trong CVAT; web không
biến việc bỏ chọn khỏi nháp thành xóa annotation trên server.

Phần theo dõi vòng AL, huấn luyện model và tham số nghiên cứu không phải chức năng
review nhãn online. Backend giữ CLC và đối chiếu YOLOv8m để tái lập/hồi quy;
giao diện web hiện chỉ hiển thị PAL5 đánh giá, cùng hai luồng tạo nhãn nêu trên.
