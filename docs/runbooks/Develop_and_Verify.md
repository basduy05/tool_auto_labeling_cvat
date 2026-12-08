# Chạy, build và nghiệm thu

## Khởi động

```powershell
python server.py --host 127.0.0.1 --port 5000
```

`--profile pal` là mặc định; `--profile compat` chỉ là alias của phạm vi BBox/PAL. `-d`, `--reload`, BAT/VBS cũ còn được nhận. Các flag SAM3 cũ chỉ được nhận để launcher không lỗi, không khởi chạy worker. `/health` trả profile và feature flags thực tế; `/models/evaluate` chỉ khuyến nghị model đã cài, không đo accuracy.

`requirements.txt` dùng chung `requirements-runtime.txt`; không còn MediaPipe. `requirements-pal.txt` thêm jsonschema. Chỉ kiểm S1–S4 thì dùng `requirements-pal-contract.txt` (numpy/jsonschema). Chưa cài lại sạch environment trong đợt này; các pin nghiên cứu vẫn ở requirements T-13 riêng.

## Build

Sửa backend ở `autocvat/`, widget ở `web_client/src/`, asset/popup/bridge ở `extension/`.

```powershell
python tools/propagate_bundle.py
python tools/propagate_bundle.py --check
python tools/release_docs.py --check
node --check web_client/devtools_snippet.js
```

Không sửa generated snippet/bundle hoặc phần thân userscript. Giữ đường cài Chrome `AutoCVAT_Extension/`. Reload extension ở `chrome://extensions`, sau đó tải lại trang CVAT để bỏ code cũ đã nạp trong RAM.

`tools/sync_and_clean.py` gọi cùng builder, không còn tự dọn/xóa. `tools/bump_version.py patch -m "..."` cập nhật source version rồi build; giữ archive cũ. ZIP có timestamp cố định và config portable rỗng; config cục bộ của extension đã cài không bị ghi đè.

## Kiểm tra nhanh

```powershell
python -m pytest tests/contract tests/test_pal_data_contract.py -q -p no:cacheprovider
node tests/contract/bbox_widget.cjs
```

Nhóm contract kiểm API BBox còn giữ, 410 cho chức năng gỡ, model thiếu không fallback, source/build/ZIP/version, 20 fixture và luồng browser mô phỏng: HTTPS proxy → preview → xác nhận PATCH create → đọc lại/bảo toàn → tải lại → undo chỉ xóa ID mới. Hủy xác nhận, trạng thái chưa lưu và thay đổi đồng thời đều chặn ghi. Bảng S2 giữ giá trị null.

Các test BBox/QA/core cũ vẫn ở đường dẫn cũ. Test chỉ phục vụ tính năng đã gỡ được loại cùng chức năng, có ghi nhận riêng; không bỏ các kiểm tra No-GT, matcher, leakage hay đánh giá. `test_v2_features.py` cần live server/weights (`integration`, `model`) và đọc VERSION thay vì cố định 2.0.0. Có thể đặt `AUTOCVAT_TEST_SERVER` để chọn server.

R2/T-13/T-14 và benchmark cần BDD/weights/manifests thật; chạy riêng khi đủ artifact. Không tải model khác thay thế hoặc sửa hash guard. CI mặc định chạy bộ offline của phạm vi hiện tại; không chứng minh chất lượng detector hay kết quả PAL.

## Nghiệm thu CVAT thật còn phải làm

Trên job thử có shapes/attributes, tracks và tags: export snapshot, chạy preview/cancel, xác nhận thêm box, export lại để so dữ liệu, tải lại trang rồi hoàn tác và so lần nữa. Kiểm cả HTTP và HTTPS qua extension bridge, frame khác 0, nhãn có default attributes và trường hợp CVAT đang có thay đổi chưa lưu. Thiếu quyền đọc trạng thái lưu thì tool chỉ cho preview.

Lượt triển khai đã kiểm mock/payload; chưa nghiệm thu live CVAT, chưa inference bằng weights BDD thực tế, chưa chạy AL và chưa kiểm cài sạch. Nhật ký cùng kết quả ở [báo cáo triển khai](../../reports/refactor/IMPLEMENTATION.md).
