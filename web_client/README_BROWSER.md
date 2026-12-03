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

### Vòng bán kính LiDAR và lọc điểm theo khoảng cách

Trong **Bộ lọc → Vòng khoảng cách LiDAR**, bật **Hiện vòng đo trên 3D và Top**. Vòng vàng là bán kính đang chọn; các vòng bên trong theo bước 5/10/20/50 m. Thanh kéo và ô số chỉnh bán kính từ 1 đến 200 m; các nút 10/30/50/100 m chọn nhanh. Khi bán kính lớn, công cụ giảm số vòng phụ để giữ tối đa 20 vòng phụ; vòng vàng luôn giữ đúng giá trị đã chọn.

**Căn cứ đơn vị:** mặc định công cụ giả định 1 đơn vị tọa độ LiDAR = 1 m, chưa phải phép đo xác nhận độc lập. Guideline của bộ VF dùng kích thước theo mét, nhưng chỉ riêng các giá trị XYZ/định dạng PCD không chứng minh được đơn vị vật lý. Đối chiếu tài liệu cảm biến, quy trình xuất dữ liệu hoặc khoảng cách chuẩn đã biết. Ô **Quy đổi: 1 đơn vị tọa độ LiDAR bằng … mét** lưu riêng theo máy chủ/task: dữ liệu theo cm nhập `0.01`, theo mm nhập `0.001`. Vòng và lọc điểm đều dùng bán kính tọa độ = bán kính mét / tỷ lệ quy đổi. Khôi phục bộ lọc giữ lại tỷ lệ riêng của task.

Bật **Ẩn điểm ngoài bán kính** để chỉ hiển thị điểm trong khoảng cách ngang XY tính từ gốc LiDAR `(0,0)`, không giới hạn chiều cao. Bộ lọc áp dụng cho các khung nhìn point cloud, không sửa tọa độ, nhãn hoặc cuboid. Điểm bị ẩn cũng không được dùng để bắt điểm đặt box. Vòng đo bám theo camera khi xoay/zoom; không thay đổi tiêu cự camera. Có thể tắt vòng và lọc điểm độc lập. Cài đặt lưu trên trình duyệt; **Khôi phục** hoặc **Khôi phục tất cả** tắt lọc và đưa bán kính về 50 m. Tắt widget sẽ khôi phục hiển thị điểm.

### Tham chiếu và kiểm tra tỷ lệ khoảng cách

Trong **Bộ lọc → Vòng khoảng cách LiDAR → Tham chiếu đơn vị và kiểm tra khoảng cách**, có hai cách tạo hồ sơ cho task hiện tại:

- Ghi nguồn đơn vị (tên/link tài liệu cảm biến, quy trình xuất dữ liệu) rồi **Ghi nguồn cho tỷ lệ hiện tại**. Đây là thông tin nguồn do người dùng ghi nhận, không tự chứng nhận độ chính xác cảm biến.
- Chọn **A**, **B** trực tiếp trên point cloud hoặc nhập XYZ; chọn đo thẳng **3D** hoặc ngang **XY**; nhập chiều dài thực đã đo, nguồn/cách đo, rồi **Tính và áp dụng tỷ lệ**. Tỷ lệ mét/đơn vị = chiều dài chuẩn / khoảng cách tọa độ. Điểm bắt từ LiDAR dùng đúng vertex XYZ (không dùng điểm gần nhất trên tia nhìn); các mốc và đoạn A–B hiện trên 3D/Top. Chọn lại mốc nếu bị bắt nhầm vào bề mặt khác.

Dùng **cặp mốc khác** với số đo thực độc lập, bấm **Kiểm tra bằng cặp điểm khác**. Báo cáo lưu tọa độ, kiểu đo, chiều dài chuẩn, nguồn, frame/job, thời điểm, số đo suy ra và sai lệch theo mét/phần trăm; so sánh theo ngưỡng người dùng đặt (mặc định 2%). Cặp đã dùng để hiệu chuẩn hoặc kiểm tra không được đếm lại, kể cả đảo A/B. Nên dùng nhiều mốc theo các hướng và khoảng cách khác nhau. Một mốc vượt ngưỡng sẽ hiện cảnh báo rõ; kết quả trong ngưỡng chỉ phản ánh các mốc đã kiểm, không chứng minh sai số tuyệt đối của toàn bộ cảm biến/dữ liệu.

Hồ sơ được lưu riêng theo máy chủ/task, còn các điểm đang chọn được xóa khi đổi frame để tránh vẽ lên sai cảnh. Sửa tỷ lệ bằng tay hủy các xác nhận của tỷ lệ cũ. **Xuất tham chiếu JSON / Nhập cho task này** dùng định dạng `autocvat.lidar-reference.v1`, mang theo nguồn và lịch sử; khi nhập, các kiểm tra cũ chỉ là lịch sử, phải đo mốc trên task mới để có kết quả kiểm tra hiện tại. Không sửa point cloud hoặc annotation của CVAT.

### Chiếu cuboid 3D lên ảnh camera

Box được chiếu trực tiếp trên các ô camera đang mở trong CVAT (cam01, cam03, cam05…), không cần mở cửa sổ riêng. Khi tạo, di chuyển, xoay, đổi kích thước hoặc ẩn cuboid, lớp chiếu cập nhật từ trạng thái CVAT trong bộ nhớ, kể cả trước khi lưu. Trong tab **Bộ lọc**, dùng **Chiếu trực tiếp trên các ô camera** và **Hiện tên nhãn trên camera** để bật/tắt. Frame chưa có cuboid sẽ không có box.

Cuboid, dấu X nét đứt trên mặt trước theo trục +X và chữ nhãn đều dùng đúng màu label của CVAT; nền nhãn màu đen để dễ đọc. Thay đổi màu label trong CVAT được cập nhật trên lớp chiếu. SVG nằm trong chính ô camera; phóng to một ô chỉ giữ lớp chiếu của ô đó. Vòng đo LiDAR và mục chỉnh bán kính được ẩn khi phóng to camera 2D, rồi khôi phục khi trở lại bố cục. Thay đổi kích thước ô vẫn giữ lớp chiếu đúng phần ảnh thật.

Bộ lọc sáng/tương phản/bão hòa màu chỉ áp dụng lên ảnh nền hoặc vật liệu điểm LiDAR. Không lọc toàn canvas 3D chứa cả cuboid, nên màu box/nhãn native CVAT không bị thay đổi. Trong công cụ gán nhãn đường, bộ lọc chỉ dùng lúc vẽ ảnh nền; hình và chữ được vẽ sau với màu gốc. Tắt bộ lọc khôi phục vật liệu điểm ban đầu, không sửa dữ liệu RGB/intensity hay màu label đã lưu.

**Chỉ chiếu cuboid đang trỏ / chọn / chỉnh sửa** mặc định bật: lớp chiếu 2D chỉ hiện box đang được CVAT kích hoạt hoặc box vừa đặt. Khi bỏ chọn, các box hiện lại; tắt công tắc để luôn thấy tất cả. Chức năng không ẩn/xóa nhãn trong point cloud và không sửa dữ liệu CVAT.

**Tự chuyển camera theo box đang chọn / vừa đặt** và **Tự chọn nhiều góc nhìn** mặc định bật. Các ô camera đang mở của frame hiện tại được gán các camera khác nhau có thấy box, xét cả camera chưa mở. Công cụ ưu tiên kích thước box chiếu và vị trí gần tâm ảnh, giữ góc hiện tại nếu chênh lệch nhỏ để tránh nhảy liên tục. Đây là xếp hạng hình học theo calibration, không phải nhận diện che khuất từ ảnh. Nếu số góc phù hợp ít hơn số ô, các ô dư giữ nguyên ảnh. Tắt nhiều góc để chỉ đổi ô đầu tiên; tắt tự chuyển để chọn camera thủ công. Không tự chuyển khi người dùng phóng to camera hoặc mở thư viện chọn ảnh bằng tay. Khi đổi box/frame trong lúc đang chọn camera, chuỗi chuyển cũ được hủy.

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
