# Kế hoạch kiểm thử và nghiệm thu AutoCVAT Studio

**Team A-005 · Crack The Egg** — 13/12/2026

## Môi trường và dữ liệu

| Lớp kiểm thử | Môi trường | Dữ liệu |
| --- | --- | --- |
| Hợp đồng, dịch vụ và tích hợp nội bộ | Python/pytest, Node. Cấu hình CI ở [GitHub Actions](../../.github/workflows/tests.yml). | Fixture tổng hợp và API CVAT giả lập. Bộ S1–S4 có đầu vào xác định để đối chiếu. |
| Giao diện Studio | FastAPI chạy cục bộ, Chrome. Dùng tài khoản kiểm thử và thư mục dữ liệu riêng. | Bộ hai ảnh PNG và XML cho kiểm tra bố cục/lưu bản nháp. |
| Nghiệm thu trên dịch vụ thật | Hugging Face Space và máy chủ CVAT dành cho thử nghiệm. | Bộ demo hoặc Job kiểm thử chuyên dụng. Lưu mã Job, đích, ảnh màn hình và nhật ký gửi để làm bằng chứng. |

## Ma trận ca nghiệm thu

| Mã | Thao tác | Kết quả mong đợi | Đối chiếu |
| --- | --- | --- | --- |
| T01 | Mở Bước 2 và Bước 3 từ menu Studio khi chưa có dữ liệu. Quay lại Bước 0, chọn demo hai lần. | Vẫn vào được cả hai bước, hành động cần dữ liệu bị giới hạn. Mở lại demo giữ nguyên mã bộ. | F01, F04, F06 |
| T02 | Nhập ZIP trộn ảnh/XML. Xem trước, bỏ một ảnh rồi xác nhận. Thực hiện lại với ZIP chỉ có XML và với bộ chỉ có ảnh. | Hệ thống tách đúng loại tệp, hiển thị số liệu và ảnh mẫu. Thiếu ảnh bị chặn. Bộ chỉ có ảnh có thể nạp và thêm nhãn về sau. | F02 |
| T03 | Mở bộ đã lưu, thay nhãn rồi kiểm tra điểm và bản nháp. Thử sửa bộ riêng từ tài khoản khác. | Giữ mã bộ; kết quả bị ảnh hưởng yêu cầu chấm/duyệt lại. Quyền cập nhật và xóa được API kiểm tra. | F01, F02 |
| T04 | Gửi hai yêu cầu chấm từ hai tài khoản. Dừng một lượt đang đợi hoặc đang chạy. Kiểm tra một ảnh lỗi. | Hiển thị vị trí/trạng thái hàng đợi, tiến độ và lỗi theo ảnh. Lượt dừng có trạng thái tương ứng. Nhật ký liên kết đúng người dùng và lượt chấm. | F03, F08 |
| T05 | Chạy PAL5 với XML có label gốc. Duyệt lần lượt các tuyến Full, Hybrid và Manual; đổi tuyến khi bản nháp có thay đổi. | Nhãn gốc vẫn tra cứu được. Ràng buộc ghi chú và box chưa xử lý áp dụng theo tuyến; lưu xong hiển thị trạng thái đã duyệt. | F04, F05 |
| T06 | Mở Bước 2 ở kích thước tương ứng zoom 100% và 110%. Kiểm tra sáu ô báo cáo, ba nút hành động, popup, preview và chọn ảnh bằng timeline. | Sáu ô thành ba cột hai hàng. Lưu cạnh hai nút trên khi các nút khả dụng. Cả Chỉ lưu và Lưu & sang ảnh tiếp thao tác đúng. Preview thu nhẹ, popup giữa màn hình và giữ cuộn riêng của rail. | F04, F05 |
| T07 | Lập kế hoạch gửi cho Job sẵn có và Task mới. Hủy xác nhận, đổi đích, rồi thử gửi vào Job dành cho kiểm thử. Kiểm tra thao tác gửi lại và hoàn tác. | Hủy không ghi; đổi đích buộc lập lại kế hoạch. Bản nháp chưa duyệt không được đưa vào ghi. Xác nhận tạo nhật ký và đối soát nhãn ở đích. | F06 |
| T08 | Mở tài khoản admin tạo trên trình duyệt mới. Sau onboarding, đăng nhập tài khoản đó từ thiết bị thứ hai với chính sách một thiết bị. | Hiển thị đúng trình tự thiết lập, điều khoản, thư và hướng dẫn theo trạng thái tài khoản. Có cảnh báo phiên đang hoạt động và lựa chọn chuyển phiên. | F07 |
| T09 | Phát sinh lỗi chấm, thử hủy báo lỗi rồi gửi lại với mô tả. Xem chi tiết trong Admin, lọc theo tài khoản hoặc phiên. | Chỉ ghi phản hồi sau khi gửi. Hiển thị mã lỗi, tab, chức năng và ngữ cảnh. Bộ lọc mở đúng log hoặc lượt chấm liên quan. | F08 |
| T10 | Tạo bản ZIP trên môi trường thử, đóng trình duyệt, mở lại và tải tệp. Kiểm CRC và nhập vào kho thử nghiệm. | Có lịch sử yêu cầu, thời gian và trạng thái. Tải trọn tệp, giữ lịch sử sau khi dọn ZIP. Nhập bổ sung và có kết quả xử lý để tra lại. | F09 |
| T11 | Kiểm tra Admin khi chưa cấu hình API hạn mức nhà cung cấp. Sau đó cấu hình môi trường thử và đọc lại. | Tách dung lượng đĩa, dung lượng DB, chỉ số tiến trình và số liệu nhà cung cấp. Chỉ số thiếu được hiển thị đúng trạng thái. | F09 |
| T12 | Xác thực manifest S1–S4 và thử fixture đổi hash, thiếu ảnh hoặc lệch thứ tự embedding. | Validator chỉ rõ vi phạm, giữ ranh giới giữa nhãn chuẩn đánh giá và dữ liệu tính điểm. | [Hợp đồng PAL](../m31/PAL_Data_Contract_v1.md) |

Mã F01–F09 tham chiếu [đặc tả Studio](../specification/Studio_Specification.md).

## Lệnh chạy và kết quả ghi nhận

```powershell
python -m pytest -q tests/contract tests/test_pal_data_contract.py tests/test_ace_upload_flow.py tests/test_ace_web_parity.py tests/test_web_review_approval.py tests/test_scoring_queue.py tests/test_studio_login_sessions.py tests/test_ace_suggestions.py tests/test_cvat_transfer_review.py tests/test_cvat_connection.py
node tests/contract/ace_app_logic.cjs
node tests/contract/preview_viewport_widget.cjs
python tools/release_docs.py --check
```

- **Pytest trên Windows, Python 3.14** — 153 ca đạt, 3 ca chưa đạt, 11 subtest đạt. Chạy lại ba ca riêng trên snapshot sạch của commit `8ce50d5` cho cùng kết quả.
- **JavaScript** — Hai script đạt, bao phủ logic lưu bản nháp, preview ảnh/box, zoom và vùng chọn.
- **Chrome với fixture hai ảnh đã chấm** — Đạt kiểm tra ba cột hai hàng và vị trí nút Lưu ở viewport 1866 px và 1696 px. Đã gửi yêu cầu lưu nháp thật tới API cục bộ, xác nhận Chỉ lưu giữ nguyên ảnh và Lưu & sang ảnh tiếp mở ảnh thứ hai. Không ghi vào CVAT thật trong lượt này.

| Kiểm thử còn lỗi | Hiện tượng |
| --- | --- |
| `test_health_and_cors_preflight` | `/health` đạt, nhưng preflight từ origin thử nghiệm trả 400 thay vì 200. |
| `test_fixture_regeneration_is_deterministic` | SHA-256 của một số tệp fixture PAL tạo lại khác fixture đã lưu trong repo. |
| `test_new_task_uses_request_api_and_reports_processing_state` | Fixture Task mới thiếu `annotations_original.json`, dừng trước phần đối soát API yêu cầu của CVAT. |

## Bằng chứng nghiệm thu

Bản chạy trên CVAT thật cần dùng Job thử và ghi lại commit, phiên bản backend/model, ảnh trước/sau, mã lượt gửi và nhật ký. Báo cáo ghi rõ **Đạt**, **Không đạt** hoặc **Chưa chạy** theo từng dòng. Kết quả mock kiểm tra hợp đồng phần mềm; phép đo chất lượng model cần dữ liệu và giao thức đánh giá riêng. [Kịch bản nghiệm thu trên CVAT](Kich_ban_nghiem_thu_v2.23.0.md) · [Mẫu báo cáo](Mau_bao_cao_v2.23.0.md) · [Hướng dẫn chạy fixture trình duyệt](../../tests/README.md)
