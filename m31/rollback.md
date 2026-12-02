# Kế hoạch Rollback Baseline AutoCVAT v2.16.0 (T-01)

- **Ngày chụp snapshot:** `2026-12-01`
- **Người thực hiện:** Nguyễn Bá Duy (`@basduy05`)
- **Review:** Hoàng Nhật Anh (`@hnathpt`)
- **Phiên bản:** `AutoCVAT 2.16.0` (`VERSION` = `2.16.0`)
- **Git HEAD commit:** `e6b1077fe66b56e8f555f1dc60a1a8305f53e093` (`v2.16.0-1-ge6b1077-dirty`, branch `main`)
- **Release tag gốc:** `v2.16.0` (`1afe344`)
- **Bản sao diff working-tree hiện tại:** [baseline_dirty_working_tree.patch](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/m31/baseline_dirty_working_tree.patch)

## 1. Nguyên tắc giữ nguyên bản chạy hiện tại

Tại thời điểm T-01, working tree đang có 7 tệp đã sửa chưa commit (tính năng LiDAR range/reference trên widget và `tools/check_lidar_range.py`):
- `AutoCVAT_Extension.zip`
- `AutoCVAT_Extension/bundle.js`
- `extension/bundle.js`
- `tools/check_lidar_range.py`
- `web_client/README_BROWSER.md`
- `web_client/autocvat_widget.user.js`
- `web_client/devtools_snippet.js`

**Quy tắc:**
1. KHÔNG chạy `git reset --hard` hoặc `git checkout -- .` khi chưa tạo nhánh/backup, để bảo toàn nguyên trạng bản đang chạy trên port `5000`.
2. Mọi phát triển M31 (bắt đầu từ T-05) thực hiện trên nhánh tách riêng từ snapshot này hoặc qua module độc lập `m31_core/`, giữ nguyên đường chạy AutoCVAT baseline.
3. Nguồn widget chuẩn là [devtools_snippet.js](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/web_client/devtools_snippet.js). Lưu ý [propagate_bundle.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/tools/propagate_bundle.py) chỉ đồng bộ sang `extension/bundle.js` và `web_client/autocvat_widget.user.js`, KHÔNG cập nhật `AutoCVAT_Extension/bundle.js` hay `AutoCVAT_Extension.zip`. Muốn đồng bộ đủ cả Extension cố định và file ZIP, dùng [sync_and_clean.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/tools/sync_and_clean.py).

## 2. Quy trình Rollback khi tích hợp M31 gặp sự cố

### Phương án A — Rollback về đúng bản chạy hiện tại (có cả 7 tệp LiDAR đang chạy)
1. Dừng server đang chạy trên port `5000` (nếu đang phục vụ bản mới lỗi).
2. Khôi phục các tệp theo git HEAD `e6b1077fe66b56e8f555f1dc60a1a8305f53e093`:
   ```powershell
   git checkout e6b1077fe66b56e8f555f1dc60a1a8305f53e093 -- server.py AutoCvat.py config.yaml requirements.txt tools/ web_client/ extension/ AutoCVAT_Extension/
   git apply m31/baseline_dirty_working_tree.patch
   python tools/sync_and_clean.py
   ```
3. Kiểm tra lại parity hash của widget và test lõi:
   ```powershell
   node -c web_client/devtools_snippet.js
   node -c extension/bundle.js
   node -c AutoCVAT_Extension/bundle.js
   python -m pytest test_qa_audit.py test_universal_autoqc.py test_golden_dataset.py -v
   ```
4. Khởi động lại server bằng `Start_AutoCVAT_Server.bat` (hoặc `python server.py`) và kiểm tra `GET http://127.0.0.1:5000/health` trả `version: "2.16.0"`.

### Phương án B — Rollback về commit sạch `e6b1077` (không gồm thay đổi LiDAR chưa commit)
```powershell
git checkout e6b1077fe66b56e8f555f1dc60a1a8305f53e093 -- .
```
*(Chỉ dùng khi muốn bỏ hoàn toàn thay đổi working tree chưa commit).*

### Phương án C — Fallback sang Batch CLI khi Server/CVAT Integration lỗi
- Theo kế hoạch R2, nếu tích hợp API/Widget chưa pass hoặc CVAT test bị chặn, `m31_core` và Batch CLI vẫn chạy độc lập trên prediction cache + xuất XML/CSV, ghi rõ trạng thái `integration_pending` / `batch-only` (không tuyên bố `CVAT integrated`).
