# 🚀 AutoCVAT Assistant - Trợ Lý AI Gán Nhãn Tự Động Trực Tiếp Trên CVAT

<!-- autocvat-release:start -->
**Phiên bản hiện tại** `v2.18.0` · **Gói tải từ Actions** `AutoCVAT_Extension_v2.18.0.zip`
<!-- autocvat-release:end -->

> **Hệ thống trợ lý AI gán nhãn thông minh (Interactive In-Browser Assistant & Chrome Extension)** tích hợp trực tiếp vào CVAT với mô hình chuyên biệt cho bài toán xe tự hành ADAS, Pose Skeleton (`person_vf17`) và Face Landmarks (Lông mày, mắt, sống mũi, môi) trên cả môi trường Local & Online.

---

## 🌟 Tính Năng Nổi Bật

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

## 🛠️ Hướng Dẫn Cài Đặt & Chạy Trên Máy Mới (Từ A Đến Z Chỉ Với 3 Bước)

Dự án đã được tự động hóa hoàn toàn để bất kỳ ai khi tải hoặc clone về máy tính mới đều có thể chạy được ngay trong vòng 3 phút mà không cần gõ lệnh phức tạp.

---

### Bước 1: Chuẩn Bị Python (Nếu máy mới chưa có)
1. Tải bộ cài Python 3.10+ chính thức tại: [https://www.python.org/downloads/](https://www.python.org/downloads/)
2. ⚠️ **CỰC KỲ QUAN TRỌNG:** Ở màn hình cài đặt đầu tiên, bạn **BẮT BUỘC TÍCH CHỌN** vào ô:
   ```text
   [X] Add python.exe to PATH
   ```
3. Bấm **Install Now** để hoàn tất.

---

### Bước 2: Cài Đặt 1-Click Tự Động (Chỉ 1 Nhấp Chuột)
Trong thư mục dự án AutoCVAT vừa tải về:
1. Nhấp đúp chuột vào file: **`Install_AutoCVAT.bat`** (hoặc nhấp đúp file **`Start_AutoCVAT_Server.bat`**).
2. Hệ thống sẽ **tự động làm toàn bộ mọi việc**:
   * Tự động nhận diện Python trên máy.
   * Tự động tạo môi trường ảo độc lập `venv\`.
   * Tự động cài đặt đầy đủ tất cả các gói AI (`fastapi`, `uvicorn`, `torch`, `ultralytics`, `mediapipe`, `opencv-python`).
   * Tự động đăng ký giao thức 1-Click `autocvat://` vào Windows Registry.
3. Khi hoàn tất, nhấp đúp **`Start_AutoCVAT_Server.bat`** để chạy Server AI trong nền tại `http://127.0.0.1:5000`. Trong terminal, dùng `python server.py -d` (hoặc `--daemon`). Nhật ký được ghi vào `scratch/autocvat_server.log`. Dùng `python server.py` để xem log trực tiếp trong terminal.

---

### Bước 3: Nạp Tiện Ích (Extension) Vào Trình Duyệt Chrome (Chỉ Làm 1 Lần)
1. Mở Google Chrome (hoặc Edge / Cốc Cốc / Brave), truy cập địa chỉ:
   ```text
   chrome://extensions
   ```
2. Gạt công tắc **"Chế độ dành cho nhà phát triển" (Developer mode)** ở góc trên bên phải sang **BẬT (ON)**.
3. Bấm nút **"Tải tiện ích đã giải nén" (Load unpacked)** ở góc trên bên trái.
4. Nhấn **Ctrl + V** (hoặc chọn thư mục cố định **`AutoCVAT_Extension`** trong thư mục dự án AutoCVAT).
5. **Hoàn tất!** Đường dẫn này là **CỐ ĐỊNH VĨNH VIỄN**. Khi có bản cập nhật mới, hệ thống sẽ tự động giải nén và ghi đè trực tiếp tại chỗ, bạn không bao giờ phải chọn lại đường dẫn nữa! Mở bất kỳ trang Job CVAT nào (cả `https://cvat.edufun.ai`, `https://app.cvat.ai` hay `http://localhost:8080`), widget **AutoCVAT Team A-005 Crack The Egg** sẽ tự động hiển thị ngay trên màn hình gán nhãn!

---

### ❓ Khắc Phục Sự Cố Thường Gặp Khi Chạy Trên Máy Khác (Troubleshooting)

* **Hỏi: Nhấp đúp file `.bat` thì cửa sổ nháy lên rồi tắt phụt ngay, hoặc báo `'python' is not recognized`?**
  * *Trả lời:* Máy tính của bạn chưa có Python, hoặc khi cài Python bạn quên chưa tích chọn *"Add python.exe to PATH"*. Hãy gỡ Python ra hoặc tải lại Python từ python.org, chạy lại bộ cài và nhớ tích chọn `[X] Add python.exe to PATH`.
* **Hỏi: Báo lỗi `ModuleNotFoundError: No module named 'fastapi'` hoặc `'ultralytics'`?**
  * *Trả lời:* Môi trường chưa được cài đặt thư viện. Chỉ cần nhấp đúp chuột vào file **`Install_AutoCVAT.bat`** để máy tự cài đặt mọi thứ từ A-Z.
* **Hỏi: Bấm nút "Tự động Khởi động Server AI" trên trình duyệt thì không thấy mở server?**
  * *Trả lời:* Trình duyệt chưa nhận diện giao thức Windows. Hãy nhấp đúp file **`tools\register_protocol.bat`** (hoặc chạy `Install_AutoCVAT.bat`) để đăng ký 1-click. Ngoài ra bạn luôn có thể nhấp đúp trực tiếp file **`Start_AutoCVAT_Server.bat`** trên máy tính.
* **Hỏi: Mở CVAT nhưng không thấy thanh công cụ AutoCVAT xuất hiện?**
  * *Trả lời:* Hãy kiểm tra lại Bước 3: đảm bảo bạn đã bật Developer Mode và nạp thư mục `extension` vào `chrome://extensions/`. Nếu đã nạp, hãy ấn F5 tải lại trang CVAT.

---

### 💡 (Dự Phòng) Sử Dụng Nhanh Qua Console F12 (Không Cần Cài Extension)
Nếu đang dùng máy lạ mượn tạm và chưa tiện cài Extension:
1. Mở trang CVAT đang làm việc, bấm **F12** $\rightarrow$ chọn tab **Console**.
2. Dán dòng mã sau và ấn **Enter**:
   ```javascript
   (function(){const s=document.createElement('script');s.src='http://127.0.0.1:5000/widget.js?t='+Date.now();document.body.appendChild(s);})();
   ```

---

## 📂 Kiến Trúc Thư Mục Dự Án (Project Structure)

```text
AutoCVAT/
├── Install_AutoCVAT.bat             # Trình cài đặt tự động 1-Click (tạo venv, cài packages, đăng ký protocol)
├── Start_AutoCVAT_Server.bat        # Trình khởi động Server AI 1-Click thông minh
├── server.py                        # FastAPI Backend Model Server (Port 5000)
├── AutoCvat.py                      # CLI gán nhãn offline hàng loạt (truyền thống)
├── config.yaml                      # Cấu hình ngưỡng conf, iou, mapping lớp CLI
├── requirements.txt                 # Danh sách thư viện Python cần thiết
├── VERSION                          # Phiên bản hiện tại (Single Source of Truth)
├── CHANGELOG.md                     # Lịch sử chi tiết các bản phát hành
├── VERSIONING_RULES.md              # Quy tắc cập nhật phiên bản chuẩn SemVer
│
├── tools/                           # Công cụ tự động hóa
│   ├── bump_version.py              # Script nâng phiên bản tự động 1-Click
│   ├── register_protocol.bat        # Đăng ký giao thức autocvat:// cho Windows
│   └── register_protocol.py         # Script ghi Windows Registry
│
├── AutoCVAT_Extension/             # THƯ MỤC EXTENSION CỐ ĐỊNH DUY NHẤT (Nạp vào Chrome 1 lần)
│   ├── manifest.json                # Khai báo cấu hình Extension
│   ├── content_bridge.js            # Bridge tiêm tự động và vượt lỗi Mixed-Content
│   ├── bundle.js                    # Bản widget tích hợp sẵn của Extension
│   ├── popup.html & popup.js        # Giao diện kiểm tra trạng thái AI Server
│   └── icons/                       # Bộ icon pixel egg (16x16, 48x48, 128x128)
├── AutoCVAT_Extension.zip           # File ZIP nén sẵn cố định tự động giải nén và ghi đè tại chỗ
│
├── web_client/                      # Client Scripts
│   ├── devtools_snippet.js          # Mã nguồn widget chạy từ Console
│   └── autocvat_widget.user.js      # Bản UserScript cho Tampermonkey
│
└── weights/                         # Thư mục lưu trữ trọng số mô hình YOLO & Face Landmarks
```

---

## 🏷️ Quy Tắc Cập Nhật Phiên Bản (Versioning Workflow)

Dự án dùng **Semantic Versioning 2.0.0** (`MAJOR.MINOR.PATCH`). Chi tiết xem tại [VERSIONING_RULES.md](VERSIONING_RULES.md).

Khi nâng cấp tính năng hoặc sửa lỗi, dùng công cụ tự động hóa để đồng bộ phiên bản trong dự án:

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
2. Ghi chép nhật ký vào `CHANGELOG.md` và cập nhật khối phiên bản trong README.
3. Đóng gói tệp `AutoCVAT_Extension_vX.Y.Z.zip`.
4. Kiểm tra cú pháp JavaScript bảo đảm không có lỗi.

### Kiểm tra và đóng gói trên GitHub

[Workflow GitHub Actions](.github/workflows/tests.yml) chạy khi mở hoặc cập nhật pull request, khi push vào bất kỳ nhánh nào có tệp workflow, hoặc khi chọn **Run workflow**.

- Xem cảnh báo Python theo dòng trong **Checks** của pull request. Workflow cũng kiểm tra cú pháp JavaScript, tính đồng nhất của bundle và phiên bản trong README.
- Mục **Summary** hiển thị số bài pytest đạt, thất bại hoặc bị bỏ qua, kèm tên và thông báo lỗi của các bài cần xem.
- Sau khi các kiểm tra đạt trên `main` hoặc trong lượt chạy thủ công, mục **Artifacts** có gói `AutoCVAT_Extension_vX.Y.Z.zip` và README. Tên gói lấy từ `VERSION`. Bản cài đặt cục bộ vẫn dùng đường dẫn `AutoCVAT_Extension/`.

Nếu đã sửa `VERSION` trực tiếp, chạy `python tools/release_docs.py` để cập nhật khối phiên bản trong README. Với bản phát hành mới, dùng `tools/bump_version.py` để đồng bộ cả manifest và các tệp liên quan.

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

---

## 🧩 M31 Baseline & Ranh giới Lệnh Hiện Có vs Sẽ Xây (T-01)

Chi tiết hồ sơ baseline, kiểm kê runtime, schema và kế hoạch rollback xem tại [m31/README.md](m31/README.md).

- **Lệnh hiện đã có (AutoCVAT `v2.16.0`, đã kiểm chứng runtime):**
  - `Start_AutoCVAT_Server.bat` hoặc `python server.py` (FastAPI server cổng `5000`, 26 routes).
  - `python AutoCvat.py --img_folder=... --weights=... --yaml_pth=config.yaml` (CLI batch xuất COCO ZIP).
  - `python -m pytest test_qa_audit.py test_universal_autoqc.py test_golden_dataset.py -v` (15/15 PASS).
  - `python tools/propagate_bundle.py` và `python tools/sync_and_clean.py` (đồng bộ widget từ `web_client/devtools_snippet.js`).
- **Thành phần M31 sẽ xây (CHƯA tồn tại ở T-01 — dự kiến T-05 / T-06 / T-09):**
  - `m31_core/`, `detector_adapter.py`, M31 audit batch CLI, endpoint M31 trên `server.py` (từ chối GT ở inference), bảng M31 trên widget, và bản vá evaluator/model identity trong `server.py`.
