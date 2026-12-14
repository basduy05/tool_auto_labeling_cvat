# Kế hoạch gộp giao diện trên main với bộ chấm Qwen

Ngày lập: 15/12/2026. Nhánh nguồn: `local/backend-vlm-frontend-main`. Nhánh đích: `main` của `basduy05/tool_auto_labeling_cvat`.

## Kết luận

`main` đang ở `4c212f2` (13/12/2026) và toàn bộ commit của nó đã nằm trong nhánh nguồn. Vì vậy lần gộp này không có xung đột và chỉ cần tiến thẳng `main` (fast-forward). Giao diện trên `main` là nền. Phần Qwen được thêm lên trên, không thay bằng giao diện cũ.

## Phạm vi giao diện

| Tệp | Giữ từ main | Thêm hoặc đổi |
|---|---|---|
| `web_client/ace_app/index.html` | Toàn bộ bố cục Studio | Chọn bộ chấm, phiên kết quả, trạng thái Qwen |
| `web_client/ace_app/app.js` | Nhập dữ liệu, duyệt ảnh, nháp, gửi CVAT | Chấm bằng Qwen, duyệt vùng nghi thiếu, xác nhận trước khi gửi ảnh |
| `web_client/ace_app/app.css` | Toàn bộ | 8 dòng cho phần Qwen |
| `web_client/landing/templates/admin.html` | Toàn bộ trang Quản trị | Bảng **Token Qwen theo lượt chấm** trong tab Cấu hình |

Không đổi: trang giới thiệu, đăng nhập, `web_client/landing/static/`, `web_client/src/`, `extension/` và `AutoCVAT_Extension/`.

### Thay đổi người dùng nhìn thấy

- Nút **Cấu hình** cạnh thanh chuyển ảnh đổi thành **Bộ chấm · PAL5** và hiện bộ đang dùng.
- Bộ chấm có hai lựa chọn: **PAL5** (mặc định) và **Qwen3.8-Flash (Alibaba)**. Kết quả của các bộ đã gỡ vẫn mở được ở mục **(chỉ xem)**.
- Nút **Xem gợi ý PAL5** đổi thành **Xem gợi ý** vì dùng chung cho cả hai bộ.
- Nguồn nhãn **XML** đổi thành **Nhãn tải lên**.

## Các bước gộp

1. Lấy `main` mới nhất. Nếu `main` có commit mới, gộp `main` vào nhánh nguồn và giải quyết xung đột ở nhánh nguồn trước.
2. Với xung đột giao diện, lấy bản của `main` làm gốc rồi đặt lại phần Qwen theo bảng trên.
3. Tăng số phiên bản `app.js?v=` và `app.css?v=` trong `index.html` để trình duyệt tải tệp mới.
4. Chạy kiểm tra ở mục dưới. So với kết quả trên `main` để tách lỗi có sẵn và lỗi mới.
5. Tiến thẳng `main` và đẩy lên GitHub. Không dùng force push.
6. Xem kết quả GitHub Actions của commit mới.

## Kiểm tra trước khi đẩy

- `node --check` cho `web_client/ace_app/app.js` và toàn bộ `tests/contract/*.cjs`.
- Danh sách pytest trong `.github/workflows/tests.yml`, thêm `tests/test_scoring_queue.py` và `tests/test_system_data.py`.
- Thử giao diện với API giả: chọn bộ chấm, mở kết quả cũ, chặn chấm bằng bộ đã gỡ, xác nhận gửi ảnh, token cập nhật trong Quản trị.
- Không có khóa API, ảnh hay dữ liệu trong `runs/` được commit.

## Lỗi có sẵn trên main

Các mục này lỗi trước khi gộp và không do phần Qwen. GitHub Actions của `main` cũng đang báo đỏ.

- `tools/propagate_bundle.py --check` báo `Generated widget is stale`. Cần chạy lại `python tools/propagate_bundle.py` và kiểm tra extension trong một thay đổi riêng.
- `tests/contract/test_refactor_api.py::test_health_and_cors_preflight` nhận mã 400 thay vì 200.
- Hai test `test_space_*` trong `tests/test_ace_runtime_install.py` lỗi khi chạy trên máy Windows này, cả ở `main` lẫn nhánh nguồn.

Kết quả ngày 15/12/2026 theo danh sách của GitHub Actions, trừ `tests/test_targets.py` vì máy thiếu `pycocotools`: 734 đạt, 3 lỗi có sẵn ở trên, không có lỗi mới.

## Rủi ro

| Rủi ro | Cách xử lý |
|---|---|
| Qwen gửi ảnh ra ngoài và tốn tiền | PAL5 là mặc định. Mỗi lượt Qwen đều hỏi xác nhận. Máy chủ không có `OPENROUTER_API_KEY` thì không gửi được. Ngân sách mặc định 1 USD trên mỗi máy chủ |
| Alibaba lưu ảnh đã gửi | Hộp xác nhận ghi rõ. Chỉ dùng với ảnh được phép chia sẻ |
| Qwen gợi ý sai ở cảnh đông | Gợi ý không tự vào nháp. Studio lọc khung vẽ theo khuôn và cảnh báo |
| Máy chủ chạy mã Python cũ | Khởi động lại Studio sau khi cập nhật |

Đẩy lên `main` không tự triển khai lên Hugging Face Space. Việc đó chạy riêng bằng `tools/deploy_hf_space.py`.

## Hoàn tác

Nếu cần gỡ, tạo commit hoàn tác rồi đẩy bình thường. Các commit gộp cần tham số `-m 1`, nên cách đơn giản nhất là khôi phục cây tệp của `4c212f2` trong một commit mới:

```powershell
git restore --source=4c212f2 --staged --worktree .
```

Kết quả đã chấm nằm trong `runs/` và không bị ảnh hưởng.
