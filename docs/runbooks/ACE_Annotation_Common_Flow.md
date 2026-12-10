# Chấm nhãn từ CVAT hoặc XML trong extension

Hai nguồn dùng cùng bộ chấm annotation, cùng cách tính điểm và cùng màn hình kết quả.
Không lấy prediction S1 thay cho annotation đang cần đánh giá.

**Cập nhật sau tag v2.23.0:** mặc định **CLC theo kế hoạch**. Có thể chủ động chọn
**Đối chiếu model — thử nghiệm**. Chi tiết điều kiện đầu vào, điểm và công sửa của
hai phương pháp ở [hướng dẫn bộ chấm](ACE_CLC_va_Doi_Chieu.md). Hai nguồn CVAT/XML
dùng cùng phương pháp đang chọn; không tự fallback hoặc cộng chung hai loại điểm.

1. Mở Job CVAT. Với nhãn đang có trên Job, bấm **Save** trước.
2. Trong **ACE Review**, chọn **Nhãn đang có trên CVAT** hoặc **Tải annotation XML lên**.
   Nếu chọn XML, chọn file CVAT for images XML khớp tên và kích thước ảnh của Job.
3. Chọn **Cách chấm** rồi bấm **Chấm cả Job** / **Chấm tất cả ảnh trong XML**, hoặc **Chấm ảnh đang mở**.
   Tool chỉ đọc ảnh và annotation, chưa ghi vào CVAT. Có thể bấm **Dừng chấm**.
4. Xem tổng bộ nhãn ở trên, rồi xem từng ảnh bằng **Ảnh trước / Ảnh sau**.
   Bấm một box/thẻ để xem riêng; lăn chuột để zoom, kéo ảnh để di chuyển.
   Điểm, công sửa ảnh này, gợi ý đổi lớp/chỉnh vị trí và lựa chọn giữ/loại ở cột phải.

**“Công sửa nếu dùng nguyên nhãn”** là tổng thao tác gợi ý trên annotation đầu vào,
trước khi chọn Full/Hybrid/Manual hoặc sửa bản nháp. Đổi lớp và chỉnh vị trí cùng một
box là hai đơn vị sửa. CLC dùng correction estimator tương thích; chế độ đối chiếu
dùng proxy từ model kiểm tra. Đây chưa phải công sửa đã đo, số phút,
hay bằng chứng tool tiết kiệm được bao nhiêu công. Model kiểm tra có thể sai/bỏ sót.

Kết quả tổng chỉ cộng phần đã chấm được. Ảnh chưa xử lý, lớp chưa hỗ trợ hoặc lỗi chấm
được ghi thiếu/partial, không được tính thành 0. XML chỉ có một phần ảnh của Job thì
báo rõ phạm vi đó. Điểm trung bình dùng số box có điểm làm trọng số.

- **Nhãn trên CVAT:** **Lưu lựa chọn review** chỉ lưu bản nháp review. Nhãn đã tồn tại;
  không nhập thêm bản trùng, không tự xóa/sửa. Sửa trên CVAT, Save rồi chấm lại.
- **Nhãn XML:** chọn tuyến, duyệt gợi ý và bản nháp; chỉ khi xác nhận **Áp dụng** mới
  thêm nhãn vào CVAT. Annotation hiện có được giữ, có kiểm tra trùng/xung đột và hoàn tác.
- **Vùng nghi thiếu:** bấm **Xem vùng** để preview riêng vùng đề xuất và zoom/kéo ảnh.
  Chọn **Thêm vào bản nháp** hoặc **Bỏ qua**; xem không làm thay đổi nhãn. Từ Manual,
  nút **Thêm vào nháp Hybrid** chỉ chọn ứng viên đó, không tự giữ lại box gốc. Có thể
  áp dụng bản nháp chỉ gồm vùng thêm đã duyệt. Với nguồn CVAT, vẫn chỉ lưu lựa chọn
  review; vẽ box trên CVAT. Chỉ có số đếm mà chưa có tọa độ thì không tạo box giả.
- **PAL/CLC · tác vụ cũ** là kết quả nghiên cứu/prediction cũ, tách khỏi luồng chấm
  annotation này. Nhánh **Pre-label** vẫn dùng detector profile để tạo nhãn mới.

Hiện hỗ trợ box 2D; Job có track/tag hoặc shape khác báo chưa hỗ trợ. Nhãn và tọa độ
đầu vào được giữ nguyên để chấm; không dùng GT lúc chạy, không fit/train model.

Sau khi cập nhật code: khởi động lại backend, Reload extension rồi F5 trang CVAT.

Kéo cạnh trái/phải để đổi chiều rộng, cạnh trên/dưới để đổi chiều cao, hoặc kéo góc
để đổi cả hai. Kéo thanh tiêu đề để di chuyển. Tool nhớ kích thước/vị trí khi F5,
giới hạn trong cửa sổ để vẫn bấm được nút. Nút mở rộng/thu gọn chọn nhanh hai cỡ.
Phần **Kết quả PAL/CLC đã lưu** chỉ để tra cứu lịch sử nghiên cứu, không tham gia
chấm annotation CVAT/XML mới; có thể đóng phần này khi demo luồng chính.
