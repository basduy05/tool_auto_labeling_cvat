# Nghiệm thu các chức năng extension được đưa sang web

Mở `http://127.0.0.1:5001/m31/ace/app`. Chỉ thử ghi trên Job demo được phép ghi.
Extension và web dùng chung services chấm; không dùng GT để chấm online.

| Chức năng | Cách thử / kết quả mong đợi |
|---|---|
| XML từ model khác | Upload ảnh + XML không confidence, chọn PAL5 đánh giá; thấy box gốc, điểm đối chiếu và công sửa; không tự gọi điểm này là CLC |
| CLC theo kế hoạch | Chọn CLC; XML chỉ được chấm khi ghép đúng đặc trưng PAL5/S1/live; không đủ dữ liệu phải báo chưa chấm, không tự fallback |
| Nguồn CVAT | Đọc ảnh/annotation từ Job; hoặc cùng ảnh Job nhưng XML khác; điểm phải thuộc đúng nhãn đã chọn; bước đọc không PATCH/POST CVAT |
| Tạo nhãn | Thử lần lượt YOLO11s → PAL5 và PAL5 → CLC; vai trò model đúng; đổi luồng không dùng điểm/nháp của luồng trước |
| Công sửa | Thấy tổng, xóa, đổi lớp, vị trí, thêm; mức Thấp/Vừa/Cao giống extension với cùng tổng; thiếu thành phần không được coi là 0 |
| Ưu tiên dataset | Công sửa cao trước; chưa có ước lượng đứng cuối; lọc tên/lớp/gợi ý; Chấm toàn bộ vẫn xử lý toàn bộ dataset |
| Full / Hybrid | Chọn giữ/loại từng box; bỏ một box ở Full chuyển Hybrid; preview và số box gửi khớp lựa chọn |
| Đổi lớp / vị trí | Box đúng vị trí nhưng sai lớp có gợi ý đổi tên; phải duyệt sửa hoặc giữ nguyên có lý do trước khi lưu |
| Manual | Bản nháp không gửi box; không xóa annotation gốc/CVAT; mở nhãn gốc vẫn xem được |
| Preview | Chọn box chỉ hiện box đó, zoom/pan tự do; bỏ chọn/Toàn ảnh khôi phục; vùng nghi thiếu có tọa độ xem được trước khi thêm |
| Nhãn yếu | Bảng lớp dùng điểm/cảnh báo trước lọc, có ví dụ và CSV/JSON; không gắn nhãn Precision/Recall/AP khi không có đo GT |
| Lưu / khôi phục | Duyệt lưu, tải lại vẫn còn; Khôi phục gợi ý gọi API reset thành công, yêu cầu duyệt lại, file nguồn không đổi |
| Xuất | XML gốc, XML nháp đã duyệt, JSONL điểm, JSON báo cáo tải được; nháp chưa duyệt không lọt vào XML |
| Gửi CVAT | Chưa duyệt/chưa xác nhận thì bị chặn; chỉ gửi đúng nháp đã duyệt, đọc lại xác minh; không tự hoàn thành Job |
| Chống lặp / hoàn tác | Không gửi lặp; mất phản hồi phải đối soát; hoàn tác chỉ shape do lần gửi tạo và còn nguyên |

Kiểm thử tự động dùng CVAT giả lập. Chấm ảnh thật bằng PAL5 chỉ chứng minh
pipeline thực thi, không chứng minh điểm chính xác. Snapshot annotation đang có
trên CVAT dùng để đánh giá; bước gửi của web giữ nguyên annotation có sẵn và chặn
box trùng. Sửa/xóa các annotation đang tồn tại vẫn thực hiện trong CVAT; web không
biến việc bỏ chọn khỏi nháp thành xóa annotation trên server.

Phần theo dõi vòng AL, huấn luyện model và tham số nghiên cứu không phải chức năng
review nhãn online. Web vẫn giữ CLC, đối chiếu YOLOv8m và luồng PAL5 cũ như lựa chọn
riêng, không thay đổi checkpoint hoặc policy của nhóm.
