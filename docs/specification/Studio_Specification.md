# Đặc tả và thiết kế AutoCVAT Studio

**Team A-005 · Crack The Egg** — 13/12/2026

## Phạm vi và vai trò

Sản phẩm xử lý nhãn BBox cho ảnh 2D. Người xem mở trang giới thiệu và QR theo chế độ công khai. Tài khoản được duyệt có thể dùng Studio trên desktop. Tài khoản với quyền quản trị thực hiện các thao tác được cấp, chẳng hạn duyệt tài khoản, điều hành nội dung và xem nhật ký. Tác vụ quản trị toàn quyền như sao lưu/nhập dữ liệu dùng kiểm tra quyền phía máy chủ.

## Yêu cầu chức năng

| Mã | Chức năng | Điều kiện nghiệm thu |
| --- | --- | --- |
| F01 | Chọn dữ liệu | Thư viện phân biệt demo và bộ của người dùng, phân trang tối đa tám thẻ trên desktop. Mở bộ đã có giữ mã bộ. Chỉ thao tác tạo mới tạo bộ mới. Quyền xóa bộ riêng được xác minh phía API. |
| F02 | Nhập và cập nhật dữ liệu | Nhận ảnh, nhãn tùy chọn, hoặc ZIP chứa cả hai. Phân loại và kiểm tra trước khi người dùng đặt tên, xem trước và xác nhận. Thiếu ảnh thì không xác nhận được. Khi cập nhật giữ mã bộ và loại kết quả/bản nháp bị ảnh hưởng để duyệt lại. |
| F03 | Chấm điểm | Chọn ảnh đang mở, các ảnh chưa xử lý hoặc chấm lại. Hàng đợi trả trạng thái, tiến độ theo ảnh, lỗi và thời gian xử lý. Có thể yêu cầu dừng qua nút Dừng; yêu cầu gửi khi ảnh đang xử lý được phản ánh trong trạng thái của hàng đợi. |
| F04 | Xem và duyệt nhãn | Timeline đổi ảnh, khung preview dùng ảnh gốc, bộ chọn cho xem nhãn gốc và bản nháp. Người dùng chọn tuyến Full, Hybrid hoặc Manual, sửa/giữ/loại box và xử lý cảnh báo trước khi lưu. |
| F05 | Báo cáo và lưu nháp | Sáu số liệu tổng hợp xếp ba cột trên khung báo cáo. Báo cáo lớp, công sửa và chi tiết ảnh mở giữa màn hình. Nút lưu nằm cạnh Chấm điểm và Xem gợi ý PAL5 khi có kết quả. Tùy theo vị trí ảnh, có thể lưu tại chỗ hoặc lưu và sang ảnh tiếp. |
| F06 | Gửi sang CVAT | Chọn đích, cung cấp thông tin kết nối, kiểm tra bản nháp và xem trước kế hoạch. Hành động ghi cần xác nhận. Chỉ đưa nhãn đã duyệt, phù hợp với nguồn và kế hoạch vào lần gửi. |
| F07 | Onboarding và phiên | Người dùng hoàn thành thiết lập bắt buộc theo trạng thái tài khoản. Điều khoản, thư tri ân và Screen Tips hiển thị theo điều kiện của từng tài khoản. Khi áp dụng chính sách một thiết bị, đăng nhập trùng hiển thị thông tin phiên và cho người dùng chọn thiết bị. |
| F08 | Phản hồi và quản trị | Tách góp ý khỏi báo lỗi. Lỗi trình bày mã và ngữ cảnh thao tác để người dùng xem trước khi gửi. Quản trị xem nhật ký, hàng đợi và phản hồi theo quyền, với bộ lọc phù hợp. |
| F09 | Sức khỏe và dữ liệu hệ thống | Hiển thị trạng thái dịch vụ và nguồn của số liệu. Chỉ hiển thị hạn mức nhà cung cấp khi có dữ liệu phù hợp. Tác vụ xuất/nhập ZIP lưu trạng thái, thời gian và lịch sử để tra cứu. |

## Quy tắc thiết kế

- **Dữ liệu và chấm điểm.** Gắn kết quả vào mã bộ, mã ảnh và nguồn nhãn. Kết quả thiếu giữ trạng thái chưa tính. Đối chiếu PAL5 đo đồng thuận với model. Công sửa dự kiến đếm thao tác trên nhãn gốc và được trình bày trước lọc.
- **Ba tuyến duyệt.** Full dùng toàn bộ nhãn được chấp nhận. Hybrid chọn và sửa một phần. Manual dùng để xử lý thủ công trên CVAT, đồng thời người duyệt có thể chọn rõ vùng bổ sung đủ điều kiện. Bản nháp được lưu tách khỏi nhãn gốc; thay đổi sau khi lưu cần xác nhận lại theo luồng.
- **Chuyển nhãn.** Phân biệt đích Job có sẵn và Task mới. Kiểm tra mapping, nội dung và đích trước khi ghi. Kế hoạch không còn khớp với bản nháp hoặc đích cần lập lại. Nhật ký ghi trạng thái và hỗ trợ đối soát sau ghi.
- **Thiết kế giao diện.** Menu Studio dẫn đến bốn bước kể cả khi chưa nạp dữ liệu. Bước thiếu dữ liệu hiển thị hướng dẫn và giới hạn các thao tác cần ảnh. Ở desktop đủ rộng, rail báo cáo cuộn độc lập. Ở cửa sổ hẹp, bố cục xuống hàng theo khoảng trống để giữ thao tác đọc được.
- **Phiên và hoạt động.** Sự kiện xác thực mang ngữ cảnh phiên. Lượt khách chỉ liên kết với tài khoản qua dấu hiệu nhận dạng phiên đã xác minh. Vị trí mạng hiển thị ở mức ước lượng từ IP. Thao tác quản trị kiểm tra quyền ngoài phần hiển thị trên giao diện.
- **Lưu trữ và log.** Tách trạng thái ứng dụng khỏi tệp Studio. Không đưa Secrets cấu hình hoặc phiên đăng nhập vào ZIP xuất. Bản sao chứa thông tin người dùng và cần lưu ở kho riêng. Tài liệu [vận hành sao lưu](../runbooks/AutoCVAT_Backup.md) ghi giới hạn, cách nhập và xử lý gián đoạn.

## Mô hình dữ liệu

| Đối tượng | Khóa / thuộc tính chính | Quan hệ |
| --- | --- | --- |
| Bộ dữ liệu | Mã bộ, tên, chủ sở hữu, nguồn, cấu hình | Chứa ảnh, tệp nhãn và metadata kiểm tra |
| Ảnh và nhãn gốc | Mã ảnh, tên ảnh, kích thước, nội dung nhãn chuẩn hóa | Thuộc một bộ; hình học dùng tọa độ ảnh gốc |
| Lượt chấm | Mã lượt, mã bộ, phạm vi, phương thức, trạng thái, thời gian | Có tiến độ và kết quả/lỗi theo từng ảnh |
| Bản nháp | Mã ảnh, nguồn, phiên bản kết quả, tuyến, box và trạng thái lưu | Là đầu vào cho kế hoạch gửi |
| Kế hoạch và nhật ký gửi | Đích CVAT, ảnh/box đã duyệt, trạng thái và thông tin đối soát | Gắn với bản nháp tại thời điểm lập kế hoạch |
| Phiên và phản hồi | Tài khoản, định danh phiên, thời gian và ngữ cảnh | Liên kết sự kiện và phản hồi theo quyền truy cập |

Sơ đồ thành phần và trình tự nằm trong [kiến trúc hệ thống](../architecture/Architecture.md). Ca kiểm thử đối chiếu theo mã chức năng nằm trong [kế hoạch kiểm thử](../testing/Studio_Test_Plan.md).
