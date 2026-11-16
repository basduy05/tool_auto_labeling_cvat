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

---

## 🎨 3. Các điểm nổi bật của phiên bản v1.2

- **Giao diện sáng (Light Theme)**: Tone màu trắng - slate tinh tế, độ tương phản cao, hiện đại.
- **Kéo thả tự do khắp màn hình**: Bấm giữ thanh tiêu đề (có icon Grip) để di chuyển bảng điều khiển đến bất cứ đâu.
- **100% SVG Icons**: Toàn bộ icon được vẽ bằng vector SVG sắc nét, không dùng ký tự text emoji.
- **Khử bỏ nhãn rác (`IGNORE_REGION`)**: Tự động nhận diện và tắt các nhãn vùng bỏ qua, chỉ gán đúng nhãn xe cộ và người.
- **Tăng độ phân giải suy luận (1280px)**: Bắt trọn vẹn các đối tượng nhỏ, xe máy và người ở xa trong dòng giao thông đông đúc.
- **Cơ chế tự động làm mới Canvas**: Nhãn hiện ngay sau khi bấm gán nhãn, không còn tình trạng phải bấm F5 thủ công.
