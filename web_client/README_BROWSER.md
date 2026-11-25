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
