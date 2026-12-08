# AutoCVAT trong trình duyệt — PAL/BBox

Hướng dẫn hiện tại ở [runbook](../docs/runbooks/Develop_and_Verify.md); bản đồ nguồn ở [Code Map](../docs/architecture/Code_Map.md).

Chạy `python server.py`, Reload extension trong `chrome://extensions`, rồi tải lại trang CVAT. Widget hỗ trợ pre-label BBox, preview/xác nhận ghi và đọc kết quả PAL S2. Chọn model đã cài; thiếu weights sẽ báo lỗi.

Nguồn widget nằm trong `web_client/src/`, thứ tự ghép ở `sources.json`. Sau khi sửa nguồn, chạy `python tools/propagate_bundle.py` từ gốc repo. Không sửa tay bundle hoặc phần thân userscript.
