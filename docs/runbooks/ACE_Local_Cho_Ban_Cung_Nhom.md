# Pull code và bật ACE web trên máy bạn cùng nhóm

## Cài lần đầu (Windows / PowerShell)

Cài Python 3.12 hoặc 3.13, Git và đăng nhập GitHub có quyền đọc repo private này.
Nếu chưa clone:

```powershell
git clone https://github.com/basduy05/tool_auto_labeling_cvat.git
cd tool_auto_labeling_cvat
```

Nếu đã có repo, mở PowerShell trong đúng thư mục rồi chạy:

```powershell
git pull --ff-only origin main
powershell -NoProfile -ExecutionPolicy Bypass -File tools/windows/Setup_ACE_Web.ps1
```

Script tạo `.venv-ace`, cài PyTorch CPU và dependency, tải và kiểm SHA-256 gói
runtime từ release `ace-web-v2.23.2`. Không hỏi, ghi log hoặc lưu token GitHub;
nếu Git Credential Manager đã lưu quyền GitHub thì tận dụng thông tin đó để tải
asset private. Không nạp model khi cài; model chỉ chạy khi bạn yêu cầu pre-label/chấm.

Nếu trình cài không tải được asset private, mở [trang release](https://github.com/basduy05/tool_auto_labeling_cvat/releases/tag/ace-web-v2.23.2)
bằng tài khoản có quyền, tải `ACE_Web_Runtime_v2.23.2.zip`, rồi chạy lại với đường dẫn:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File tools/windows/Setup_ACE_Web.ps1 -RuntimeZip "$env:USERPROFILE\Downloads\ACE_Web_Runtime_v2.23.2.zip"
```

Gói chỉ có checkpoint YOLO11s/PAL5 và các artifact tương thích mà runtime cần.
Không có ảnh BDD, GT, dataset đã upload, nhật ký CVAT hoặc thông tin đăng nhập.
YOLO11s ngoài nhóm có nguồn [dronefreak/bdd100k-yolo11s](https://huggingface.co/dronefreak/bdd100k-yolo11s);
giữ các điều kiện sử dụng model/dữ liệu tương ứng khi sử dụng hoặc phân phối lại.

Nếu file model/runtime trên máy khác hash, script dừng và giữ nguyên. Sao lưu
file đó hoặc dùng checkout mới; không xóa công việc đang làm để vượt bước kiểm.

## Mỗi lần bật web

```powershell
.\.venv-ace\Scripts\python.exe tools/start_ace_web.py
```

Mở **http://127.0.0.1:5001/m31/ace/app**. Giữ PowerShell đang chạy, Ctrl+C để tắt.
Sau khi pull bản mới, có thể dùng `--restart` để nạp lại code. Nhấn Ctrl+F5 trên
trình duyệt. Không cần npm hoặc extension; chỉ cần CVAT khi đọc Job/gửi nhãn.

1. Mục **Image**: chọn ảnh hoặc ZIP ảnh.
2. Mục **Annotation**: chọn XML/JSON/YOLO, hoặc để trống để tạo pre-label.
3. Tải lên → chấm → xem điểm/công sửa → duyệt Full/Hybrid/Manual.
4. Chỉ gửi CVAT sau khi đồng ý và lưu bản nháp. Không dùng Job thật để nghiệm thu.

Nếu mở được trang nhưng model báo chưa sẵn sàng, chạy:

```powershell
.\.venv-ace\Scripts\python.exe tools/ace_web_runtime.py
```

Các kết quả lưu riêng tại `runs/ace_datasets/` trên máy đang chạy backend; chúng
không đi theo Git. Mỗi người chạy local có bộ phiên dữ liệu riêng của mình.
