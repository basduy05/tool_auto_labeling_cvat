# Đưa PAL5 Web lên GitHub Codespaces để chấm demo

Đây là máy cloud độc lập với laptop, không cần tên miền. Không phải hosting 24/7:
link chỉ hoạt động khi Codespace đang chạy và còn quota. GitHub Free cá nhân có
120 core-hour/tháng, tương đương tối đa khoảng 60 giờ máy 2-core nếu chưa dùng
quota cho việc khác, cùng 15 GB-month lưu trữ. Dừng máy vẫn tính lưu trữ.
Nguồn: https://docs.github.com/en/billing/concepts/product-billing/github-codespaces

## 1. Tạo Codespace

1. Đăng nhập GitHub cá nhân, mở https://github.com/codespaces → New codespace.
2. Chọn repo `basduy05/tool_auto_labeling_cvat`, branch `main`, máy 2-core.
   Nếu không có quyền, fork repo sang tài khoản của bạn rồi tạo từ fork.
3. Chỉ chọn dùng quota miễn phí; không thêm thanh toán chỉ để làm demo.
4. Chờ VS Code trên trình duyệt mở. Không cần chạy code của main: gói ZIP chứa
   snapshot code hiện tại và model, gồm các thay đổi chưa push của máy Windows.

## 2. Upload và cài

Trong Explorer của VS Code web, upload `ACE_Web_Codespaces_Python312.zip` vào
thư mục dự án (nhấp phải vùng trống → Upload). Mở Terminal → New Terminal:

```bash
unzip ACE_Web_Codespaces_Python312.zip
cd ace-web
bash deployment/install.sh
```

Cài lần đầu cần mạng để tải Python packages và CPU PyTorch. Hai file weights đã
có trong gói, được kiểm SHA-256; không tải lại model trong lúc chấm. Không có GT,
ảnh huấn luyện, dữ liệu người dùng cũ hay token trong ZIP.

Script dùng Python **3.12** trong `.venv312`, kể cả khi Python mặc định của
Codespaces là 3.14. Nếu máy chưa có 3.12, script tải Python qua uv. Môi trường
`.venv` cũ và mật khẩu đã lưu không bị xóa. Chỉ khởi động khi cài đặt đã báo
`Ready`; lỗi ở một bước sẽ dừng cài, không tiếp tục giả là thành công.
Nếu Linux thiếu thư viện hệ thống của OpenCV, script cài `libgl1` và
`libglib2.0-0` qua apt/sudo trước khi cài Python packages.

## 3. Bật web và đặt mật khẩu

```bash
.venv312/bin/python deployment/start.py
```

Nhập mật khẩu tối thiểu 12 ký tự hai lần; Terminal không hiện ký tự lúc nhập.
Tên đăng nhập mặc định `judge`. Chỉ hash mật khẩu được lưu ở
`data/local/deployment/judge_access.json`; không đưa file này lên Git.
Các giám khảo dùng chung tài khoản và cùng danh sách dataset, chưa có cách ly
dữ liệu theo từng người. Dùng dữ liệu demo phù hợp với nhóm chấm.

## 4. Lấy link gửi ban giám khảo

1. Trong VS Code web mở tab **Ports**. Nếu chưa có, thêm port **8000**.
2. Chọn port 8000 → **Port Visibility → Public**.
3. Copy **Forwarded Address**, dạng `https://TEN-CODESPACE-8000.app.github.dev`.
4. Mở link trong cửa sổ ẩn danh. Nhập `judge` và mật khẩu đã đặt. Trang tự mở
   `/m31/ace/app`. Mật khẩu bảo vệ cả giao diện lẫn API.
5. Upload một ảnh + XML demo; chọn PAL5, chấm thử và tải kết quả. Kiểm tra cả
   `PAL5 tạo pre-label` nếu cần. Lần đầu model khởi động có thể chậm trên CPU.
6. Chỉ gửi link sau khi chính bạn kiểm tra bước 5 thành công. Chưa có link công
   khai nào được tạo trên máy Windows chỉ bằng việc đóng gói ZIP.

Tài liệu port: https://docs.github.com/en/codespaces/developing-in-a-codespace/forwarding-ports-in-your-codespace

## 5. Khi mở lại cho buổi chấm

Mở https://github.com/codespaces → chọn Codespace đã tạo. Trong Terminal:

```bash
cd /workspaces/tool_auto_labeling_cvat/ace-web
.venv312/bin/python deployment/start.py
```

Nếu tạo từ fork có tên khác, dùng Explorer mở thư mục `ace-web` → Open in
Integrated Terminal thay cho đường dẫn trên. Mật khẩu cũ vẫn dùng; đổi bằng
`--reset-password`. Không xóa Codespace khi còn cần dataset/bản nháp đã lưu.
Máy có thể tự dừng khi idle: mở lại và kiểm tra link trước buổi chấm, không coi
đây là web được bảo đảm chạy liên tục. Không dùng script giữ máy chạy để né quota.

## 6. Phần CVAT

Upload → PAL5 → xem/sửa nháp → xuất XML/JSON chạy trực tiếp trên cloud.
`localhost:8080` từ cloud là máy cloud, không phải CVAT trên laptop của bạn hay
giám khảo. Muốn gửi vào CVAT cần một CVAT có địa chỉ mà máy cloud truy cập được,
và token do người dùng nhập. Nếu chưa có, demo bằng xuất XML; không thể gọi là
đã kiểm tra gửi vào CVAT thật. Token không được lưu vào gói triển khai.

Giữ laptop tắt vẫn dùng được khi Codespace chạy. Nếu cần người chấm tự mở bất
kỳ lúc nào nhiều ngày liền, hãy chuyển cùng gói này sang server luôn hoạt động;
Codespaces miễn phí chỉ phù hợp phiên demo có lịch.
