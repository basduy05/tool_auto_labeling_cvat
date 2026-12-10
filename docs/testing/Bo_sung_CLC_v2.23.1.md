# Bổ sung nghiệm thu v2.23.1: CLC mặc định, đối chiếu là tùy chọn

Áp dụng cho bản **v2.23.1**. Không sửa hoặc suy kết quả cho tag v2.23.0 đã phát hành.
Đọc [quy tắc hai bộ chấm](../runbooks/ACE_CLC_va_Doi_Chieu.md) trước khi test.

Dùng lại ảnh/XML của `QA_v2.23.0_20261210.zip`, **không cài extension 2.23.0 trong
gói đó**. Cài `extension/` hoặc ZIP portable từ code v2.23.1, khởi động lại backend,
Reload extension và F5. Vẫn chỉ dùng Job demo được phép ghi.

## Các ca P0 bổ sung

| ID | Thao tác | Kết quả mong đợi | Trạng thái live |
|---|---|---|---|
| CLC-01 | Mở ACE Review, chưa chọn cách chấm; kiểm phiên tạo mới và request API | Mặc định `clc`. Không chạy bộ đối chiếu khi chỉ mở tab hoặc khi CLC thiếu dữ liệu. | NOT_RUN |
| CLC-02 | Nguồn XML: chấm `01_original.jpg` với đúng artifact PAL5; lặp bằng nguồn CVAT có cùng annotation | Cùng điểm `p_tp`, quality/expected_fp như CLC gốc và cùng công sửa từ correction estimator. Giữ ID/tọa độ upload; hỗ trợ tên ảnh đổi nhờ hash byte ảnh. | NOT_RUN |
| CLC-03 | Giữ CLC, chấm các ảnh 02–08 đã tiêm đổi lớp/vị trí/thêm/bớt/trùng box | Báo thiếu nguồn đặc trưng phù hợp, không mượn score của box có IoU gần. Không gán 0/100 hoặc lấy số thao tác đối chiếu thay cho estimator. Annotation gốc giữ nguyên, Full/Hybrid bị chặn. Đây không phải kết luận annotation sai. | NOT_RUN |
| CLC-04 | Chủ động chọn Đối chiếu model — thử nghiệm rồi chấm lại 8 ca | Có điểm đối chiếu và proxy sửa của nhánh thử nghiệm; nhãn phương pháp xuất hiện trên ảnh/tổng. Không gọi điểm đó là CLC hoặc xác suất đúng. Preview nghi thiếu và duyệt thêm/bỏ qua vẫn hoạt động. | NOT_RUN |
| CLC-05 | Có kết quả/nháp từ một phương pháp; đổi cách chấm rồi thử mở/apply lại kết quả cũ | Không hiển thị điểm cũ dưới tên phương pháp mới; nhắc nháp chưa lưu và tạo phiên mới. API/snapshot không cho đổi phương pháp giữa phiên. Không tự chạy phương pháp thay thế, không tự ghi CVAT. | NOT_RUN |
| CLC-06 | Chấm cùng một dataset từ cả hai cách ở trang standalone hoặc qua API; xem tổng và lập kế hoạch áp dụng | Lọc kết quả/bản nháp theo phương pháp đang chọn. Không cộng trung bình/công sửa giữa hai loại score. Kế hoạch áp dụng sai phương pháp bị chặn. | NOT_RUN |
| CLC-07 | Chọn CLC, chỉnh giữ/loại/tuyến trên annotation đã chấm; thử ảnh không detection/không đủ nguồn đặc trưng | Công sửa trước lọc giữ nguyên, không đổi expected_fp thành tổng công sửa hoặc số phút. Phần chưa hỗ trợ là null; không kết luận ảnh trống là sạch. | NOT_RUN |
| CLC-08 | Mở lại phiên XML cũ chưa lưu tên phương pháp và phiên đã lưu rõ `clc`/`reference` | Phiên thiếu phương pháp yêu cầu tạo mới, không tự nhận điểm cũ là CLC. Phiên có phương pháp chỉ mở với đúng lựa chọn; file/bằng chứng cũ không bị xóa. | NOT_RUN |

Sau đó chạy các ca ghi/xung đột/hoàn tác/zoom/resize phù hợp trong [kịch bản
v2.23.0](Kich_ban_nghiem_thu_v2.23.0.md). Các ca tiêm lỗi muốn có kết quả đối chiếu
phải **chọn reference rõ ràng**; không dùng mong đợi đối chiếu để chấm FAIL cho trạng
thái chưa hỗ trợ của CLC. Đối chiếu hai nguồn CVAT/XML luôn giữ cùng phương pháp.

## Ghi nhận trước bàn giao

- Test tự động dùng detector giả và tham số CLC tổng hợp; không suy nghiệm thu live.
- Đã kiểm offline trên 30 box của một ảnh S1/PAL5 có sẵn: quality/expected_fp bằng
  bộ chấm CLC gốc và công sửa bằng estimator gốc. Không chạy YOLO, đọc GT hay ghi CVAT.
- Trong bộ 8 ca: nhãn gốc xác minh được nguồn đặc trưng; 7 ca bị tiêm lỗi mất điều
  kiện dùng CLC và phải báo chưa hỗ trợ. Đây là kiểm contract, không đo accuracy.
- Người test ghi trạng thái, môi trường, Job/frame, thực tế và bằng chứng cho từng ca;
  P0 chưa chạy/thiếu đầu vào không được đánh PASS.
