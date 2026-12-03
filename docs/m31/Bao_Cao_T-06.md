# Báo cáo T-06 · Tích hợp bảng M31 vào widget AutoCVAT

**Người làm:** Nguyễn Đức Cường · **Review:** Nguyễn Bá Duy · **Ngày:** 03/12/2026

## Kết luận

Widget đã có đủ tính năng kế hoạch yêu cầu và qua hết test tự động trên CVAT giả lập. **Chưa áp dụng hay hoàn tác box lần nào trên CVAT thật**, nên trạng thái tích hợp là `integration_pending`.

## Đã làm theo từng yêu cầu

**1. Nguồn widget và `propagate_bundle`**
- Toàn bộ phần M31 nằm trong `web_client/devtools_snippet.js`, dựa trên `main` tại `5cda5eb` (đã có T-03, T-05, T-09).
- Script `propagate_bundle.py` cũ chỉ cập nhật 2 trong 4 nơi chứa bundle. Tôi sửa để cập nhật đủ 4 nơi và so SHA-256 sau khi chép.

**2. Bảng score, effort, route, QC**
- Đọc được từ API `/m31/audit` của T-05, từ cache và từ file fixture.
- Có ô chọn thời tiết, bối cảnh và thời điểm, vì thiếu các mục này thì luật T-09 luôn trả route Manual.
- Hiện model thực đang chạy, phạm vi dữ liệu, và cảnh báo khi số liệu chưa hiệu chuẩn hoặc model trả 0 box.
- Server chạy khác model được yêu cầu thì chặn áp dụng.

**3. Xem trước, áp dụng, hoàn tác**
- Phải xem trước mới áp dụng được. Box vùng xám hiện màu cam để người gán xem lại.
- Widget chỉ tạo box mới, không sửa hay xóa annotation có sẵn.
- Hoàn tác chỉ xóa box M31 còn nguyên. Box người dùng đã sửa được giữ lại.
- Chặn khi sai frame, sai ảnh, CVAT còn thay đổi chưa lưu, hoặc frame đã áp dụng rồi.

**4. Ba chế độ Pilot và log**
- Có Manual, Base và M31, nằm trong widget sẵn có, không tạo Streamlit thứ hai.
- Log ghi điều kiện, ảnh, người gán, block, bắt đầu, tạm dừng và kết thúc.
- Trong phiên Manual và Base, thông tin của M31 bị ẩn để không làm lệch kết quả so sánh.

![Xem trước box trên canvas và bảng score](screenshots/02_m31_preview_overlay.png)

*Ảnh chụp trên CVAT giả lập, số liệu là fixture.*

## Đầu ra

| Yêu cầu | File |
|---|---|
| Widget M31 patch | [widget_m31.patch](widget_m31.patch) |
| Canonical bundle hash | `3d85175cc01f…`, đầy đủ trong [bundle_manifest.json](../../web_client/bundle_manifest.json) |
| UI_QA_Checklist.md | [UI_QA_Checklist.md](UI_QA_Checklist.md) |
| telemetry_schema.json | [telemetry_schema.json](telemetry_schema.json) |
| screenshots/ | [6 ảnh](screenshots/), chụp trên CVAT giả lập |

## Kiểm chứng

| Kiểm tra | Kết quả |
|---|---|
| Checklist 37 ca | 33 đạt, 1 đạt một phần, 3 chưa chạy |
| Test tự động trên CVAT giả lập | Đạt, 31/31 sự kiện log đúng schema |
| Server thật (`server.py`), `yolo11m`, 1 ảnh | Widget đọc đúng: 5 box, route Hybrid |
| 4 bundle so với nguồn | Khớp 4/4 |
| CVAT thật, 02/12, job 5 | Mở tab, nạp fixture, báo lỗi khi thiếu API, đổi chế độ, chạy phiên Pilot. 38 sự kiện log đúng schema |

Chạy lại:

```powershell
python tools/propagate_bundle.py --check
```

```powershell
python tools/check_m31_panel.py
```

## Đối chiếu tiêu chí nghiệm thu

| Tiêu chí | Đánh giá |
|---|---|
| Có 3 chế độ, cảnh báo, preview và undo | Đạt trên CVAT giả lập |
| Thiếu API vẫn báo lỗi rõ | Đạt, đã thấy cả trên CVAT thật |
| Không ghi đè annotation hiện có | Đạt trên CVAT giả lập, chưa thử trên CVAT thật |

## Còn lại

1. Chạy áp dụng và hoàn tác trên một job CVAT thử nghiệm, kiểm tra overlay khi zoom, rồi chụp lại ảnh. Đây là ca 25 và 26.
2. Chạy với detector đã khóa `bdd10_best.pt`. File weights không có trong git, cần lấy từ Kiên (T-03).
3. CVAT chạy HTTPS thì chưa gọi được API, vì `/m31/audit` không nhận ảnh qua proxy của extension.
4. Chốt cách đổi log của widget sang schema `m31.pilot_telemetry.v1` trước Pilot. Schema đó cần thời gian import, export, QC và sửa lại, mà widget chưa đo.
