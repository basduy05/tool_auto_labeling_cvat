# Kiểm tra P4 bản cập nhật 4af1fc3

Ngày: 08/12/2026. Nguồn: P4_to_P2.zip và P4_Changelog_v2.23_Step0.md do người dùng cung cấp. Changelog được xem là lời mô tả thay đổi, không thay thế kết quả kiểm tra trực tiếp ZIP.

## Kết luận hiện tại

Bộ mới qua gate P2 sau khi bổ sung kiểm tra tiền tố phiên BDD và native Test lock đầy đủ. Gói GT/metadata đủ để bắt đầu vòng 1 trên Kaggle khi có Input ảnh. Người dùng xác nhận chưa train, nên chưa có job GPU cũ cần chạy lại.

| Hạng mục | Bản cũ | Bản mới đã kiểm |
| --- | --- | --- |
| S3 SHA-256 | 86d45b44…266ff | 090643b3b9f373af40ca0870e1f6895baa7c34c555b6fb13d49e4c7fa85f0676 |
| Pool / Calib / Test | 10.000 / 500 / 1.000 | 10.000 / 500 / 1.000 |
| Prefix BDD cắt ngang tập | 73 | 0 |
| ID ảnh chung giữa hai bộ | — | 2.245; 9.255 ID mới |
| Test giữ lại / thay | — | 88 / 912 |
| Tập khởi tạo 250 ảnh giữ lại | — | 0; phải dùng 250 ID mới từ P4 |
| GT canonical gửi kèm | 0 | Đúng 750 file được phép, không GT Test/pool chưa chọn |
| Hash/schema/identity/kích thước GT | Cần khôi phục | 750/750 khớp S3 |
| Đối chiếu GT với nhãn BDD 2018 | 750 file bộ cũ | 750 file bộ mới khớp writer và bytes được P4 khóa |
| GT box vòng đầu | Cũ: 4.602 train / 9.830 Calib | Mới: 4.876 train / 9.522 Calib |
| Tọa độ lỗi trong 750 ảnh | Cũ: 2 box suy biến bị P4 loại | Mới: 5 box suy biến bị P4 loại; có kết quả đối chiếu |
| Test lock | Alias P2 bổ sung | Native entries/test_set_sha256 và test_count/test_ids_sha256 đều hợp lệ |
| Leakage metadata | Thiếu binding/coverage | Đủ hash S3, coverage và backend/threshold |

## Sửa thiếu sót của kiểm tra P2 trước

Kiểm tra trước của P2 mới xét group_id, exact image hash, dHash và fast_descriptor, chưa chặn tiền tố BDD 8 hex cắt ngang split. Vì vậy kết quả passed cũ chỉ đúng phạm vi phép kiểm cũ, không đủ để coi bộ cũ đạt quy tắc nhóm hiện hành. P2 hiện tính prefix độc lập từ image_id, đối chiếu base_group nếu khai báo, chặn prefix/base_group cắt ngang tập và kiểm đầy đủ entries/hash của Test lock. Test mới tái hiện lỗi này đã đạt.

Bộ cũ được giữ riêng và có SUPERSEDED.json; không sửa S3/GT/checkpoint cũ thành bộ mới. Output Kaggle tự tách theo hash metadata. Trộn selection/prepared/model-run cũ với S3 mới sẽ bị chặn.

## Phân biệt phần tự kiểm và phần P4 báo cáo

P2 tự kiểm cấu trúc ZIP, S3/schema, các số lượng, prefix/group/hash disjoint, Test lock đầy đủ, đúng GT được phép, GT hash/schema/identity và đối chiếu 750 GT với JSON BDD gốc. Không đọc GT Test hay pool chưa chọn.

Kết quả gần trùng của bản mới là báo cáo P4, có binding S3 và coverage 11.500/11.500; P2 kiểm các metadata đó nhưng chưa tính lại toàn bộ descriptor/dHash trên 9.255 ảnh mới. Phiên CPU audit 11.500 ảnh của bộ cũ không được gán sang bộ mới. fast_descriptor vẫn là đặc trưng ảnh thủ công, không phải ViT S4 hay bằng chứng mọi cảnh vật lý độc lập.

Changelog nói unit test P4 đã pass; P2 không có source/test revision mới trong ZIP để tự chạy lại bộ test P4. Các test P2 liên quan prefix/lock/import đã được chạy riêng và đạt.

## Phần báo cáo còn nên hoàn thiện

- groups/provenance vẫn chỉ thống kê 65 box bị loại, chưa có ledger đầy đủ theo ảnh/box/lý do và trước-sau cho toàn bộ S3. P2 chỉ đối chiếu GT được phép đọc.
- provenance bổ sung nguồn dữ liệu, source ZIP hashes, BDD 2018, cách nhóm, backend/tham số và lệnh tái tạo. Phần kết luận provenance checkpoint cũ còn dựa trên tuyên bố nguồn, thiếu weights/log gốc; không coi là kiểm toán ảnh-level độc lập. P2 tiếp tục dùng COCO YOLO11s.

## Đầu ra dùng trên Kaggle

Gói hiện hành: data/local/p2_ready_4af1fc3/P4_to_P2.zip (copy nguyên byte ZIP Hùng mới gửi) và p2_code_kaggle.zip cùng thư mục. Dùng notebook Kaggle mới nhất. Thay Input P4/code cũ bằng hai gói này, không attach song song nhiều bản. S3 và Test lock mới là chuẩn của cả ba phương pháp.

ZIP ảnh cũ đã bị người dùng xóa, chưa tải lên Kaggle và không tìm thấy trong Recycle Bin hiện tại. Nhãn 2018 còn trên máy, SHA-256 khớp provenance. Không kiểm được SHA toàn ZIP ảnh vì file không còn. Đã thử HTTP Range nguồn ảnh, server trả đúng ZIP 5.669.071.832 byte và các entry train đúng cấu trúc. Có thể dùng Remote Files/URL của Kaggle để nhận ảnh trực tiếp; chưa thực hiện import Kaggle. Prepare trên Kaggle sẽ kiểm SHA từng ảnh được chọn với S3.

Lệnh prepare ảnh trên Windows đã dừng do thiếu ZIP; không tạo dataset ảnh mới thành công, không train. Selection mới 250 ID đã tạo theo labeled_round=1 của P4. Không dùng thư mục prepared có status=failed để train.

Code P2 và báo cáo chưa commit/push; không đổi giao diện tool.
