# 🚀 AutoCVAT Assistant v2.8 - Trợ Lý AI Gán Nhãn Tự Động Trực Tiếp Trên CVAT

> **Hệ thống trợ lý AI gán nhãn thông minh (Interactive In-Browser Assistant & Chrome Extension)** tích hợp trực tiếp vào CVAT với mô hình chuyên biệt cho bài toán xe tự hành ADAS, Pose Skeleton (`person_vf17`) và Face Landmarks (Lông mày, mắt, sống mũi, môi) trên cả môi trường Local & Online.

---

## 🌟 Tính Năng Nổi Bật (Key Features v2.8)

### 1. 🌐 Kết Nối Hệ Thống Online Chống Lỗi Mixed Content (HTTPS $\leftrightarrow$ HTTP)
* **Extension Background Fetch Proxy**: Tích hợp Service Worker trong Chrome Extension chạy với quyền Extension Origin, cho phép trang CVAT Online chạy trên HTTPS (`https://app.cvat.ai`, `https://*.vinai.io` hoặc mọi IP online) giao tiếp mượt mà với AI Server cục bộ (`http://127.0.0.1:5000`) mà **không bao giờ bị trình duyệt chặn Mixed Content**.
* **Phạm vi hoạt động toàn diện**: Khai báo `<all_urls>`, tự động nhận diện và kích hoạt trên bất kỳ hệ thống CVAT nào (cục bộ, đám mây, server nội bộ).

### 2. 🦴 Hỗ Trợ Khung Xương Người Chuẩn CVAT (`person_vf17` - 17 Keypoints)
* Tích hợp mô hình `yolo11n-pose.pt` / `yolo11m-pose.pt` phát hiện chính xác 17 khớp xương người.
* **Cấu trúc dữ liệu `elements` chuẩn CVAT**: Tự động ánh xạ 17 khớp (`nose`, `left_eye`, `right_eye`, `left_shoulder`, `right_shoulder`,...) vào các sublabels con của nhãn Skeleton trong CVAT, kèm cờ `outside` khi khớp bị che khuất.
* **Hiển thị Preview SVG xương sống động**: Vẽ đầy đủ 14 đoạn nối xương (bones) và các điểm khớp (circles) nổi bật trực tiếp trên màn hình CVAT.

### 3. 👤 Nhận Diện Chi Tiết 7 Vùng Giải Phẫu Khuôn Mặt (Face Landmarks)
Tích hợp động cơ MediaPipe FaceMesh siêu nhẹ (~15ms trên CPU), tự động trích xuất chính xác 7 vùng bộ phận khuôn mặt:
* **Lông mày trái** (`longmaytrai`) & **Lông mày phải** (`longmayphai`): Đường cong polyline 5 điểm mốc.
* **Sống mũi** (`songmui`): Đoạn polyline thẳng đứng 6 điểm từ trán đến chóp mũi.
* **Mắt trái** (`mattrai`) & **Mắt phải** (`matphai`): Đa giác polygon 16 điểm viền mắt.
* **Môi ngoài** (`moingoai`) & **Môi trong** (`moitrong`): Đa giác polygon 21 điểm viền môi và lòng môi.
* **Khung khuôn mặt** (`face` / `head`): Bounding box bao trọn vùng mặt.

### 4. 🧠 Bộ Phân Giải Ngữ Nghĩa Không Dấu Thông Minh (Smart Semantic Label Resolver)
* Chuẩn hóa tiếng Việt không dấu siêu nhạy: Tự động nhận diện dù nhãn viết liền, viết cách, có dấu, không dấu, viết hoa hay dùng tiếng Anh (ví dụ `longmaytrai`, `long_may_trai`, `Lông Mày Trái`, `left_eyebrow` đều khớp về cùng một bộ phận).
* Bảng quản trị nhãn trực quan với huy hiệu phân loại: `🚗 Detection`, `🦴 Pose (VF17)`, `👤 Face Landmark`, `🏷️ Custom`.

### 5. 🧩 Chrome Extension Độc Lập (Manifest V3) — Vĩnh Viễn Không Mất Khi F5
* **Tự động kích hoạt**: Tự động nhận diện và hiển thị widget ngay khi mở CVAT.
* **Không bao giờ mất thanh công cụ**: F5, reload trang hay chuyển đổi giữa các Job/Task không làm mất widget.
* **Dự phòng Offline**: Tích hợp sẵn `bundle.js` dự phòng trong trường hợp server chưa khởi động.

### 6. ⚡ Hiển Thị Tức Thì Vào RAM (Zero-Reload In-Memory Injection)
* Bounding box, Skeleton và danh sách nhãn Objects Sidebar xuất hiện ngay tức thì trong 0ms, hoàn toàn **không cần F5 hay tải lại trang**.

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
> Server sẽ tự động quét và nạp các mô hình có sẵn trong thư mục weights (ví dụ: `vinai_vehicle_best.pt`, `yolo11m.pt`, `yolo11n-pose.pt`, `face_landmarker.task`).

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
5. **Xong!** Mở CVAT (cả Local `http://localhost:8080` hoặc Online `https://app.cvat.ai`), công cụ AutoCVAT v2.8 sẽ tự động xuất hiện sẵn sàng trên màn hình.

*(Ngoài ra bạn có thể giải nén file `AutoCVAT_Extension_v2.8.zip` để chia sẻ nhanh cho các thành viên trong đội).*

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
├── VERSION                          # Phiên bản hiện tại (Single Source of Truth)
├── CHANGELOG.md                     # Lịch sử chi tiết các bản phát hành
├── VERSIONING_RULES.md              # Quy tắc cập nhật phiên bản chuẩn SemVer
│
├── tools/                           # Công cụ tự động hóa
│   └── bump_version.py              # Script nâng phiên bản tự động 1-Click
│
├── extension/                       # TRỌN BỘ CHROME EXTENSION ĐỘC LẬP (Manifest V3)
│   ├── manifest.json                # Khai báo cấu hình Extension
│   ├── content_bridge.js            # Bridge tiêm tự động và vượt lỗi Mixed-Content
│   ├── bundle.js                    # Bản widget tích hợp sẵn của Extension
│   ├── popup.html & popup.js        # Giao diện kiểm tra trạng thái AI Server
│   └── icons/                       # Bộ icon pixel egg (16x16, 48x48, 128x128)
├── AutoCVAT_Extension_v2.8.zip      # File ZIP nén sẵn để cài đặt vào Chrome
│
├── web_client/                      # Client Scripts
│   ├── devtools_snippet.js          # Mã nguồn widget hoàn chỉnh v2.8 (Console)
│   └── autocvat_widget.user.js      # Bản UserScript cho Tampermonkey
│
└── weights/                         # Thư mục lưu trữ trọng số mô hình YOLO & VinAI
```

---

## 🏷️ Quy Tắc Cập Nhật Phiên Bản (Versioning Workflow)

Dự án tuân thủ nghiêm ngặt quy tắc **Semantic Versioning 2.0.0** (`MAJOR.MINOR.PATCH`). Chi tiết xem tại [VERSIONING_RULES.md](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/VERSIONING_RULES.md).

Khi nâng cấp tính năng hoặc sửa lỗi, sử dụng công cụ tự động hóa để đồng bộ toàn bộ 8 vị trí trong dự án:

```bash
# Nâng bản vá sửa lỗi (Bug Fix / UI tweak: 2.8.0 -> 2.8.1)
python tools/bump_version.py patch -m "Sửa lỗi font chữ và thanh cuộn"

# Nâng phiên bản tính năng mới (New Feature: 2.8.0 -> 2.9.0)
python tools/bump_version.py minor -m "Thêm mô hình nhận diện mới"

# Nâng phiên bản kiến trúc đột phá (Breaking Change: 2.8.0 -> 3.0.0)
python tools/bump_version.py major -m "Tái cấu trúc API Engine v3"
```

Lệnh trên sẽ tự động:
1. Cập nhật `VERSION`, `server.py`, `manifest.json`, `popup.html`, `devtools_snippet.js`, `bundle.js`, `autocvat_widget.user.js`.
2. Ghi chép nhật ký vào `CHANGELOG.md`.
3. Đóng gói lại tệp nén `AutoCVAT_Extension_vX.Y.zip`.
4. Kiểm tra cú pháp JavaScript bảo đảm không có lỗi.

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
