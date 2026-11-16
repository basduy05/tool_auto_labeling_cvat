# 🚀 AutoCVAT Assistant v2.7 - Trợ Lý AI Gán Nhãn Tự Động Trực Tiếp Trên CVAT

> **Hệ thống trợ lý AI gán nhãn thông minh (Interactive In-Browser Assistant & Chrome Extension)** tích hợp trực tiếp vào CVAT với mô hình chuyên biệt cho bài toán xe tự hành ADAS và giao thông Việt Nam.

---

## 🌟 Tính Năng Nổi Bật (Key Features v2.7)

### 1. 🧩 Chrome Extension Độc Lập (Manifest V3) — Vĩnh Viễn Không Mất Khi F5
* **Tự động kích hoạt**: Tự động nhận diện và hiển thị widget ngay khi mở CVAT (`http://localhost:8080`, `http://127.0.0.1:8080` hoặc `https://*.cvat.ai`).
* **Không bao giờ mất thanh công cụ**: F5, reload trang hay chuyển đổi giữa các Job/Task không làm mất widget.
* **Cơ chế Dynamic Loader**: Extension tự động kéo mã nguồn mới nhất từ server backend `http://127.0.0.1:5000/widget.js`. Khi backend cập nhật tính năng, tiện ích **tự động cập nhật tức thì mà không cần cài lại Extension**.
* **Dự phòng Offline**: Tích hợp sẵn `bundle.js` dự phòng trong trường hợp server chưa khởi động.

### 2. ⚡ Hiển Thị Tức Thì Vào RAM (Zero-Reload In-Memory Injection)
* Tích hợp sâu vào CVAT Core Collections (`annotations.clear({ reload: true })`) và Redux Store (`FETCH_ANNOTATIONS_SUCCESS`).
* Gọi trực tiếp `canvasInstance.setup(...)` của Canvas Model trong CVAT: **Bounding box và danh sách nhãn Objects Sidebar xuất hiện ngay tức thì trong 0ms**, hoàn toàn **không cần F5 hay tải lại trang**.

### 3. 🎯 Khung Xem Trước Bám Dính 100% Tuyệt Đối (Pixel-Perfect Preview)
* Lớp phủ Preview SVG liên kết trực tiếp với tọa độ thực tế của `cvat_canvas_background`.
* Khung nét đứt và nhãn chữ nổi bật bám dính chính xác 100% theo từng chiếc xe và người đi bộ, tự động co giãn theo thao tác phóng to/thu nhỏ (`zoom/pan/wheel`).

### 4. ⏩ Gán Nhãn Hàng Loạt Liên Tục (Batch Annotation Mode)
* Cho phép chọn số lượng frame muốn xử lý liên tiếp (ví dụ: 5, 10, 20 frame).
* **Màn hình tự động chuyển frame trực quan** theo thời gian thực nhờ hàm điều hướng nội bộ `changeFrameFn`.
* Thanh tiến trình thời gian thực `%`, hỗ trợ nút **"Dừng lại"** bất kỳ lúc nào mà không làm mất các frame đã gán trước đó.

### 5. 🇻🇳 Nhận Diện Đầy Đủ 9 Nhãn Giao Thông Đặc Thù Việt Nam
* **Xe máy** (`motorcycle`), **Ô tô con** (`car`), **Xe tải** (`truck`), **Xe buýt** (`bus`), **Xe bán tải / Van** (`van`).
* **Xích lô** (`cyclo`) & **Xe lam / Ba gác** (`tut_kuk`): Tích hợp bộ phân loại hình học thông minh theo tỷ lệ khung hình và diện tích.
* **Xe đạp** (`bicycle`) & **Người đi bộ** (`person`).
* **Khử sạch Fake Van/Car**: Loại bỏ triệt để hiện tượng mô hình VinAI gán nhầm người đi bộ dạng que đứng thành xe van.

### 6. 🏷️ Tự Động Trích Xuất & Điền Thuộc Tính (Attributes) Chuẩn Xác
* `occluded_level`: Tự động tính toán phối cảnh chiều sâu và mức độ che khuất (`"0"`, `"1"`, `"2"`).
* `truncated`: Tự động nhận diện xe bị cắt cụt ngoài viền ảnh (`"no"`, `"yes"`).
* `can_review`: Tự động gắn cờ đối với các ca khó, bị che khuất nặng để reviewer kiểm tra lại.

---

## 🛠️ Hướng Dẫn Cài Đặt & Sử Dụng (Quick Start)

### Bước 1: Khởi Động AI Backend Server
Yêu cầu Python 3.8+ và cài đặt thư viện:
```bash
pip install -r requirements.txt
```
Khởi chạy server API (chạy tại port `5000`):
```bash
python server.py --host 127.0.0.1 --port 5000
```
> Server sẽ tự động quét và nạp các mô hình có sẵn trong thư mục weights (ví dụ: `vinai_vehicle_best.pt`, `yolo11m.pt`, `yolov8m-seg.pt`).

---

### Bước 2: Cài Đặt Chrome Extension (Khuyên Dùng - 30 Giây)
Thư mục Extension đã được đóng gói sẵn tại:
```
autotools/AutoCVAT/extension
```
1. Mở Chrome (hoặc Edge / Cốc Cốc / Brave), truy cập:
   ```
   chrome://extensions
   ```
2. Gạt công tắc **"Chế độ dành cho nhà phát triển" (Developer mode)** ở góc trên bên phải sang **BẬT (ON)**.
3. Bấm nút **"Tải tiện ích đã giải nén" (Load unpacked)** ở góc trên bên trái.
4. Chọn thư mục `extension` trong thư mục dự án AutoCVAT.
5. **Xong!** Mở CVAT tại `http://localhost:8080`, công cụ AutoCVAT v2.7 sẽ tự động xuất hiện sẵn sàng trên màn hình.

*(Ngoài ra bạn có thể giải nén file `AutoCVAT_Extension_v2.7.zip` để chia sẻ nhanh cho các thành viên trong đội).*

---

### Bước 3 (Dự Phòng): Sử Dụng Qua Console F12 (Không Cần Cài Extension)
Nếu chưa tiện cài Extension, bạn có thể nạp nhanh bằng 1 dòng lệnh:
1. Mở trang CVAT đang làm việc (`http://localhost:8080`), bấm **F12** -> chọn tab **Console**.
2. Dán dòng lệnh sau và ấn **Enter**:
   ```javascript
   (function(){const s=document.createElement('script');s.src='http://127.0.0.1:5000/widget.js?t='+Date.now();document.body.appendChild(s);})();
   ```

---

## 📂 Kiến Trúc Thư Mục Dự Án (Project Structure)

```text
AutoCVAT/
├── server.py                        # FastAPI / Flask Backend Model Server (Port 5000)
├── AutoCvat.py                      # CLI gán nhãn offline hàng loạt (truyền thống)
├── config.yaml                      # Cấu hình ngưỡng conf, iou, mapping lớp CLI
├── requirements.txt                 # Danh sách thư viện Python cần thiết
│
├── extension/                       # TRỌN BỘ CHROME EXTENSION ĐỘC LẬP (Manifest V3)
│   ├── manifest.json                # Khai báo cấu hình Extension (world: "MAIN")
│   ├── content_loader.js            # Dynamic Loader kéo widget mới nhất từ backend
│   ├── bundle.js                    # Bản widget dự phòng offline
│   ├── popup.html & popup.js        # Giao diện kiểm tra trạng thái AI Server
│   └── icons/                       # Bộ icon nhận diện (16x16, 48x48, 128x128)
├── AutoCVAT_Extension_v2.7.zip      # File ZIP nén sẵn để chia sẻ cài đặt 1-Click
│
├── web_client/                      # Client Scripts
│   ├── devtools_snippet.js          # Mã nguồn widget hoàn chỉnh v2.7
│   └── autocvat_widget.user.js      # Bản UserScript cho Tampermonkey
│
└── weights/                         # Thư mục lưu trữ trọng số mô hình YOLO & VinAI
```

---

## 🕹️ Chế Độ Gán Nhãn CLI Truyền Thống (Offline Batch)

Nếu bạn cần tạo file `.zip` chứa toàn bộ annotations để import hàng loạt vào CVAT qua menu `Actions -> Upload annotations`:

```bash
python AutoCvat.py --img_folder="images" --weights="yolo11m-seg.pt" --yaml_pth="config.yaml"
```

Các tham số CLI nâng cao:
```bash
python AutoCvat.py --img_folder=images --weights=yolo11m-seg.pt --annotations_zip=cars_annotations --yaml_pth=config.yaml --all_conf=0.2 --cvat_json=True --save_images_to_annotations_zip=True --zero_shot_segmentation=False
```

| Tham số | Ý nghĩa | Mặc định |
|---|---|---|
| `--img_folder` | Đường dẫn thư mục chứa ảnh cần gán nhãn | - |
| `--weights` | Đường dẫn file trọng số YOLO/VinAI (`.pt`) | - |
| `--yaml_pth` | File cấu hình mapping nhãn và ngưỡng conf | `config.yaml` |
| `--annotations_zip` | Tên file `.zip` kết quả định dạng COCO 1.0 | `annotations` |
| `--all_conf` | Ghi đè ngưỡng confidence cho toàn bộ các lớp | `None` |
| `--zero_shot_segmentation` | Kích hoạt SAM để chuyển bounding box thành polygon | `False` |

---

## 👥 Bản Quyền & Phát Triển
* **Đội ngũ phát triển**: Đội A-005 & Cộng đồng Nghiên cứu AI Gán nhãn.
* **Tương thích CVAT**: Hoạt động hoàn hảo với mọi phiên bản CVAT 2.x (bao gồm bản build nội bộ và `cvat.ai`).
