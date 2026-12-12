# Nhật ký tuần · Team A-005

Tổng hợp ngày 13/12/2026 theo lịch sử nhánh `main`, tài liệu bàn giao và kế hoạch phân công. Ngày dưới đây lấy theo ngày ghi trên commit. Mỗi tuần dẫn các commit tiêu biểu để tra cứu thay đổi. Nhật ký không suy diễn thời lượng hay phân công cá nhân ngoài hồ sơ đã ghi.

## Nền tảng kế thừa · 2024 đến 03/2025

Lịch sử Git đã có các công cụ AutoCVAT nhập, xử lý và xuất annotation trước khi phát triển Studio. Các mốc cuối của nền tảng gồm sửa cấu hình, thử FastSAM, thêm tùy chọn khi xuất ZIP nhãn và cập nhật tài liệu.

**Đối chiếu** — `8843c0f`, `b7f4458`, `c0a9139`, `d387bce`. Các mốc này cung cấp bối cảnh kỹ thuật cho nền tảng mà nhóm tiếp tục phát triển.

## 16–22/11/2026 · Extension, máy chủ và kiểm định dữ liệu

- **17/11** — Hình thành AutoCVAT Assistant trong CVAT, Chrome Extension và backend FastAPI. Chỉnh bố cục, biểu tượng, bộ chọn lớp/model và luồng kết nối CVAT từ xa. Bổ sung bộ cài Windows, cổng kiểm tra tình trạng và quy ước phiên bản. [Extension ban đầu](https://github.com/basduy05/tool_auto_labeling_cvat/commit/2071381)
- **18/11** — Mở rộng kiểm định ảnh/nhãn với Data QA, benchmark model, golden dataset và auto-QC. Đồng bộ màn hình QA với hệ thống thiết kế. [Data QA](https://github.com/basduy05/tool_auto_labeling_cvat/commit/cc8f718)
- **19–20/11** — Thêm data contract ODCS và kiểm tra schema, báo cáo benchmark, xử lý ảnh khác kích thước. Rà soát lỗi CSP và quy trình polygon/mask của bản thử nghiệm. [ODCS](https://github.com/basduy05/tool_auto_labeling_cvat/commit/a0b4ec5)

**Kết quả tuần** — Có đường chạy trợ lý CVAT và các công cụ kiểm định dữ liệu làm nền cho hướng BBox/PAL.

## 23–29/11/2026 · Thử nghiệm dữ liệu đường và không gian 3D

- **25/11** — Thêm workspace nhãn đường và bộ lọc hiển thị.
- **26/11** — Thử chiếu cuboid 3D qua camera, chuyển camera và bộ lọc, bổ sung ghi nhận khi duyệt thủ công. [Bản thử v2.16](https://github.com/basduy05/tool_auto_labeling_cvat/commit/1afe344)

**Kết quả tuần** — Lưu các mốc thử nghiệm để đối chiếu. Bản Studio giao hiện tại tập trung vào BBox 2D.

## 30/11–06/12/2026 · Chuẩn hóa M31 và kiểm tra bàn giao

- **02/12** — Khóa baseline, bổ sung schema và mốc phân tập BDD100K. Chuẩn hóa nhận dạng model, adapter, CLI/API audit và khung benchmark/đo thời gian các pha chạy CPU. [Baseline và phân tập](https://github.com/basduy05/tool_auto_labeling_cvat/commit/ffd4834)
- **03/12** — Hoàn thành các mảnh T-04/T-06/T-08/T-13/T-14, thống nhất matcher, tích hợp bộ ước lượng CPU, policy hiệu chỉnh và kịch bản demo. Thêm CI kiểm mã, test và đóng gói extension. [Mốc bàn giao R2](https://github.com/basduy05/tool_auto_labeling_cvat/commit/9df5d16)
- **04–06/12** — Tách tra cứu ảnh BDD khỏi phần thu thập kiểm thử. Thử SAM3/Colab, flip-TTA và giao diện hỗ trợ trên các phiên bản nghiên cứu. [Bản thử v2.22](https://github.com/basduy05/tool_auto_labeling_cvat/commit/0cf2313)

**Kết quả tuần** — Có baseline, hợp đồng, pipeline kiểm thử và báo cáo để chuyển sang PAL/BBox. [Hồ sơ R2](../../releases/T04_R2_20261203/README.md)

## 07–13/12/2026 · Tập trung PAL/BBox và hoàn thiện AutoCVAT Studio

| Ngày | Công việc và kết quả | Mốc đối chiếu |
| --- | --- | --- |
| 08/12 | Thu gọn mã chạy sang PAL/BBox. Chuẩn hóa S1–S4, phân nhóm phiên cảnh, provenance, khóa Test và kiểm tra rò rỉ dữ liệu. | `b66d421`, `af7d6e7`, `4af1fc3` |
| 09/12 | Tích hợp PAL core và ước lượng công sửa. Bổ sung ACE Review cho widget, kiểm tra nhận dạng dữ liệu, xem vùng nghi thiếu và chỉnh luồng đồng bộ/hoàn tác CVAT. | `7eb1532`, `d960481`, `49c1e23`, `55d4177` |
| 10/12 | Ra bản v2.23.0, nối luồng web upload → chấm → phân tuyến → duyệt → xác nhận gửi. Chốt kịch bản nghiệm thu thật, lưu kết quả kiểm tra ACE và cập nhật tài liệu demo. | `96e94a5`, `0c516b8`, `0231f13` |
| 11/12 | Gộp Studio, trang giới thiệu, Auth và Admin. Bàn giao môi trường local, đóng gói Space, tối ưu Redis và kết nối luồng review/CVAT của thành viên. Đồng bộ thư tri ân, hướng dẫn trực tiếp và nhiệm vụ. | `72d9c63`, `8e8585d`, `0b0c75d`, `82f2e19` |
| 12/12 | Thêm hàng đợi và chẩn đoán theo ảnh, báo lỗi/góp ý, đổi chính sách phiên và hiển thị vị trí. Hoàn thiện nhật ký theo phiên, cấu hình sức khỏe, sao lưu, kho bền vững và giảm tải nền Admin. Thêm thư viện demo, bộ riêng và luồng sửa dữ liệu. | `86cae58`, `65eb146`, `1eaf5f4`, `34c6a4f`, `72f8e2f`, `71aa7f0` |
| 13/12 | Dùng lại đúng bộ dữ liệu, phân trang preview, cập nhật phản hồi tiến độ. Hoàn thiện Estimator, timeline, rail báo cáo cuộn riêng, popup báo cáo và menu Studio. Cập nhật bố cục lưu nháp, bảng thống kê và hồ sơ nộp. | `c1f577c`, `8cef206`, `f1f7978`, `976116d`, `0aaa7a6`, `8ce50d5` |

**Kết quả tuần** — Có sản phẩm desktop đi từ bộ dữ liệu đến bản nháp và xác nhận gửi CVAT. Tình trạng kiểm thử, ba kết quả cần xử lý và ca nghiệm thu tiếp theo được ghi ở [tài liệu kiểm thử](../testing/Studio_Test_Plan.md).

## Tra cứu lịch sử và phân công

```powershell
git log main --no-merges --since=2026-11-16 --until=2026-12-13T23:59:59+07:00 --date=short --format="%h %ad %s"
git show --stat 71aa7f0
```

[Kế hoạch PAL và phân công P1–P5](../../reports/plans/Ke_Hoach_Cai_Thien_v2.23_PAL_Chot_Phan_Cong.md) · [Hợp đồng S1–S4](../m31/PAL_Data_Contract_v1.md) · [Changelog phát hành](../../CHANGELOG.md)
