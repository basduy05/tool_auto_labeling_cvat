# AutoCVAT - In-Browser Smart Annotation Assistant (Zero-Download Pipeline)

Hệ thống hỗ trợ gán nhãn tự động trực tiếp trên giao diện web của CVAT (**CVAT Localhost** lẫn **CVAT Online `app.cvat.ai`**) mà **không cần tải bất kỳ ảnh nào về máy**.

---

## 🚀 1. Khởi chạy Backend Server

```bash
cd AutoCVAT
python server.py --host 127.0.0.1 --port 5000
```

> **Ghi chú**: Server tự động kích hoạt CORS và phục vụ script giao diện tại `http://127.0.0.1:5000/widget.js`.

---

## 🖥️ 2. Kích hoạt Widget trong CVAT

1. Đăng nhập vào CVAT và mở bất kỳ **Job** nào bạn muốn gán nhãn.
2. Nhấn **F12** (tab **Console**), dán dòng lệnh sau và nhấn **Enter**:

```javascript
fetch('http://127.0.0.1:5000/widget.js').then(r=>r.text()).then(eval);
```

### Gán nhãn cảnh đường bộ

Trong job có các nhãn `lane`, `road_curb`, `crosswalk` hoặc `drivable` đúng loại hình, mở công cụ gán nhãn và chạy AI theo nhóm. AutoCVAT tách vùng `drivable` theo vạch phân làn đủ rõ, gợi ý `direct` cho làn xe hiện tại khi xác định được từ góc camera trước, và cho phép chọn loại vùng khi góc nhìn chưa đủ rõ.

Cửa sổ xem trước hiển thị tag `camera`, `timeofday`, `weather`, `source` đã lưu. Tên frame có thông tin rõ ràng như `fisheye_left/dusk_rain_real_0042.jpg` giúp điền tag còn thiếu. Bạn có thể sửa tag đã lưu hoặc chọn giá trị cho tag chưa xác định. Khi gán theo chuỗi, AutoCVAT chỉ thêm tag có gợi ý từ tên frame và chỉ lưu vùng `drivable` đã xác định được loại.

Với bộ Road v1.0 Ngày 11, danh sách [28 ảnh trong lab](../configs/road_day11_tags.csv) cung cấp đủ bốn tag theo tên file gốc hoặc tên có tiền tố slot. Cửa sổ xem trước cho biết nếu giá trị đã lưu khác bảng lab.

- **Mở công cụ gán nhãn** mở một cửa sổ dùng chung cho ảnh, các hình đã lưu, công cụ vẽ, AI và tag của frame hiện tại. Dùng **Dò vùng xe chạy** để đề xuất các polygon theo từng làn, hoặc chọn hai ranh giới kề nhau rồi bấm **Dò giữa hai ranh giới**. Khi vẽ vạch, đặt mốc từ gần xe ra xa, bấm **Dò vạch**, rồi **Giữ hình**.
- **Gán nhanh** chạy AI trên frame hiện tại ngay từ widget. Tuỳ thiết lập xem trước, kết quả mở trong bảng duyệt nhanh hoặc được lưu theo luồng gán tự động.
- Dùng **BBox** để kéo khung mới hoặc bấm vào khung hiện có. Chọn hình trên ảnh hoặc trong danh sách để sửa thuộc tính. Bốn tag ảnh nằm ngay bên cạnh. Bấm **Lưu mục đã duyệt** để ghi các mục bạn đã chấp nhận.
- Dùng **BBox AI** trên thanh công cụ để kéo vùng dò. AutoCVAT chạy các nhóm hình học đang bật trên ảnh cắt, rồi đặt đề xuất trở lại đúng vị trí trên frame gốc. Khung chọn vùng chỉ dùng để chạy AI. Bấm hình trên ảnh hoặc dòng tương ứng ở cột **Đối tượng** để sửa thuộc tính và duyệt.
- Khi dò đèn và biển, AutoCVAT quét thêm các vùng chồng nhau để phát hiện vật nhỏ. Trong bảng xem trước, lọc **Đèn giao thông**, **Biển báo** hoặc **Thiếu thuộc tính**. Các mục chưa đủ thuộc tính vẫn hiển thị để bạn kiểm tra và điền trước khi chọn lưu.
- Menu **AI theo nhóm** cho phép bật từng nhóm, đổi model tương thích hoặc bấm **Chạy riêng**. AutoCVAT gom các nhãn dùng cùng model và giữ riêng kiểu đầu ra CVAT của từng nhãn. Có thể chạy chung polyline của nhãn đường, polygon, mask và BBox khi job có model phù hợp. Chỉ các mục đã duyệt mới được đưa vào lần lưu.
- Chọn công cụ trên thanh biểu tượng bên trái. Dùng **N** để bắt đầu hoặc hoàn tất hình, **Esc** để hủy thao tác vẽ, **Ctrl+Z** để hoàn tác mốc và **Ctrl+Y** hoặc **Ctrl+Shift+Z** để làm lại. Cuộn tại điểm muốn zoom, giữ chuột giữa để kéo ảnh và nhấp đúp trong chế độ chọn để vừa khung. **Ctrl+S** lưu các mục đã duyệt.
- **Tag ảnh** nằm bên phải ảnh. Nếu CVAT trả tên chung, AutoCVAT đối chiếu nội dung ảnh với 28 ảnh lab. Có thể bấm trực tiếp một hình trên ảnh hoặc chọn trong danh sách để sửa thuộc tính, duyệt, bỏ qua hoặc vẽ lại hình. **Duyệt kết quả** lọc các đề xuất của frame trong cùng cửa sổ. Mục còn lại vẫn có thể chỉnh sau khi lưu.

Lane đi theo tâm từng vệt sơn từ gần xe ra xa. Các vệt cạnh nhau giữ polyline riêng, kể cả hai nét của vạch đôi. Đoạn thẳng dùng ít điểm, đoạn cong giữ đủ điểm để bám hình. Vùng `drivable` vẫn được tách thành các polygon theo ranh giới làn xác định được.

### Review bằng tay và báo cáo plain text

Trong **Kiểm thử → Review bằng tay**, điền tên Reviewer, bấm **Bắt đầu**, **Tạm dừng** hoặc **Kết thúc**. Đồng hồ và nội dung lưu riêng theo máy chủ/job trên trình duyệt; tải lại trang vẫn tiếp tục phiên đang chạy. Time là thời điểm báo cáo (cập nhật khi kết thúc), Duration là thời gian đã chạy, trừ các khoảng tạm dừng. Có thể chỉnh cả hai trước khi xuất.

**Thu thập / cập nhật tất cả issues của job** đọc mọi trang issues, cả đang mở và đã xử lý, cùng toàn bộ bình luận của mọi người mà tài khoản hiện tại có quyền đọc. Lỗi có cùng nội dung đầu tiên được gom thành một nhóm với danh sách tên ảnh. Mặc định báo cáo kèm mã issue, người tạo, trạng thái và các bình luận; có thể tắt phần chi tiết. Đồng bộ lại giữ các sửa đổi nội dung/ảnh và lựa chọn đưa vào báo cáo. Nếu đọc API không đầy đủ, giữ nguyên bản nháp cũ và báo lỗi.

Thêm ghi chú bằng tay với một tên ảnh hoặc URL mỗi dòng; **Thêm ảnh đang xem** lấy tên frame hiện tại. Link CVAT có `?frame=N` thuộc cùng job được đổi thành tên ảnh khi đọc được metadata; link ảnh trực tiếp hoặc link job khác được giữ nguyên. Bấm **Thêm nhóm lỗi**, nhập kết luận, rồi **Copy plain text**. Báo cáo theo cấu trúc `Reviewer`, `Time`, `Duration`, `Job id`, `Job link`, `Các issues`, danh sách ảnh đánh số và kết luận `->`. Đây là bản review cục bộ, không tạo/sửa issues hay bình luận trên CVAT.

### Chiếu cuboid 3D lên ảnh camera

Box được chiếu trực tiếp trên các ô camera đang mở trong CVAT (cam01, cam03, cam05…), không cần mở cửa sổ riêng. Khi tạo, di chuyển, xoay, đổi kích thước hoặc ẩn cuboid, lớp chiếu cập nhật từ trạng thái CVAT trong bộ nhớ, kể cả trước khi lưu. Trong tab **Bộ lọc**, dùng **Chiếu trực tiếp trên các ô camera** và **Hiện tên nhãn trên camera** để bật/tắt. Frame chưa có cuboid sẽ không có box.

**Tự chuyển camera theo box đang chọn / vừa đặt** mặc định bật. Khi chọn, đặt hoặc sửa một cuboid, ô camera đầu tiên của frame hiện tại tự đổi sang góc thấy box rõ hơn, xét cả camera chưa mở trong các ô. Công cụ ưu tiên kích thước box và vị trí gần tâm ảnh, giữ góc hiện tại nếu chênh lệch nhỏ để tránh nhảy liên tục. Các ô camera khác giữ nguyên. Box ngoài tầm nhìn hoặc camera thiếu hiệu chuẩn sẽ không gây chuyển góc. Tắt công tắc này để chọn camera thủ công; thư viện chọn camera đang mở bằng tay cũng được giữ nguyên.

Ưu tiên calibration JSON đã nhập, sau đó metadata camera của CVAT. Với bộ VF có tên frame `s01f18.pcd` (sequence 01–05), công cụ có sẵn calibration của từng sequence/camera. Hỗ trợ `cam_intrinsic`, đảo `cam_to_velo` sang LiDAR → camera và tính méo ống kính Brown–Conrady trên ảnh gốc. Kích thước lớp chiếu bám theo phần ảnh thật, kể cả khi ô camera có khoảng trống hai bên hoặc trên/dưới.

Với bộ dữ liệu khác, mở **Hiệu chuẩn camera** trong Bộ lọc và nhập JSON cho camera đang chọn, hoặc cả file VF `calib.json`. JSON tổng quát nhận `intrinsic_matrix` 3×3 và `extrinsic_matrix` 3×4 hoặc 4×4 theo chiều LiDAR → camera; `image_width`, `image_height` là kích thước ảnh dùng để hiệu chuẩn. Có thể thêm `distortion: [k1,k2,p1,p2,k3]`; ảnh đã khử méo dùng hệ số 0. Calibration được nhớ theo task/camera. Camera thiếu hiệu chuẩn sẽ báo rõ trong trạng thái; không tự dùng ma trận của camera khác.

Hộp đèn và biển dùng đề xuất kết hợp YOLOE và YOLO11, lọc chiều cao hộp từ 8 px và gợi ý `edge_zone` cho fisheye. AutoCVAT gợi ý màu đèn từ bóng đang sáng và hướng đèn từ bóng hoặc hình dạng vỏ. Hướng khó xác định, màu không rõ và các thuộc tính biển còn thiếu được hiển thị để duyệt.

Đặt hai checkpoint chính thức vào thư mục `weights/` của AI Server. YOLOE-26 cần Ultralytics 8.4.0 trở lên.

- [yolopv2.pt](https://github.com/CAIC-AD/YOLOPv2/releases/download/V0.0.1/yolopv2.pt) cho vạch làn và vùng xe chạy.
- [yoloe-26s-seg-pf.pt](https://github.com/ultralytics/assets/releases/download/v8.4.0/yoloe-26s-seg-pf.pt) cho lề đường, vạch qua đường, đèn và biển báo.

---

## 🎨 3. Các điểm nổi bật của phiên bản v1.2

- **Giao diện sáng (Light Theme)**: Tone màu trắng - slate tinh tế, độ tương phản cao, hiện đại.
- **Kéo thả tự do khắp màn hình**: Bấm giữ thanh tiêu đề (có icon Grip) để di chuyển bảng điều khiển đến bất cứ đâu.
- **100% SVG Icons**: Toàn bộ icon được vẽ bằng vector SVG sắc nét, không dùng ký tự text emoji.
- **Khử bỏ nhãn rác (`IGNORE_REGION`)**: Tự động nhận diện và tắt các nhãn vùng bỏ qua, chỉ gán đúng nhãn xe cộ và người.
- **Tăng độ phân giải suy luận (1280px)**: Bắt trọn vẹn các đối tượng nhỏ, xe máy và người ở xa trong dòng giao thông đông đúc.
- **Cơ chế tự động làm mới Canvas**: Nhãn hiện ngay sau khi bấm gán nhãn, không còn tình trạng phải bấm F5 thủ công.
