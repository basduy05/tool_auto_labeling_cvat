> **Đã được thay thế bởi revision 4af1fc3.** Bộ cũ có 73 prefix BDD cắt ngang tập mà phép kiểm P2 trước đó còn thiếu. Không dùng để train hiện hành; xem [kiểm tra bản mới](P4_HANDOFF_REVIEW_4af1fc3.md).

# Tiếp nhận P4 Step 0 v2.23 — kết quả kiểm tra

Ngày: 08/12/2026. Nguồn: thư mục P4_handoff_step0_v223 người dùng cung cấp. Đã xử lý trên nhánh codex/p2-pal-al; chưa commit/push. Không thay giao diện AutoCVAT.

## Nội dung Hùng bàn giao

7 file, 10.721.852 byte: builder/test P4, groups, S3, test lock, leakage và provenance. Chỉ đọc/đối chiếu source P4, không chạy script bàn giao. Giữ nguyên toàn bộ bytes trong bản gốc và snapshot upstream/.

| Hạng mục | Kết quả |
| --- | --- |
| S3 schema | 11.500 dòng hợp lệ, không fixture |
| Pool / Calib / Test | 10.000 / 500 / 1.000 |
| Tập khởi tạo P4 đánh dấu | 250 ảnh pool, labeled_round=1; dùng nguyên, không chọn lại |
| Hash S3 | 86d45b4419489140f04a79f8cf1fc1d8774267718c84147167cc9c7e250266ff |
| Khóa Test | Entries, hash canonical test_set và hash S3 đều khớp |
| ID / group / exact image hash chéo tập | Không phát hiện giao nhau |
| Ảnh thật P2 tự kiểm | 11.500/11.500 khớp SHA-256, kích thước và dHash S3 |
| Kiểm gần trùng P2 | 0 cặp chéo tập ở dHash Hamming ≤6 hoặc fast_descriptor cosine ≥0.93 |
| GT chuẩn hóa có trong gói gốc | 0/11.500 file S3 tham chiếu |
| GT cần cho vòng đầu đã khôi phục | 750/750 đúng SHA-256 P4 khóa trong S3 |

## Bản nhận P2 và GT

S3 giữ nguyên byte. Test lock gốc mạnh hơn format P2 đề xuất nên giữ nguyên entries/test_set_sha256, chỉ bổ sung alias test_count/test_ids_sha256 ở bản nhận mới. Nguồn Hùng không bị sửa.

Báo cáo leakage gốc không gắn hash S3 và không ghi coverage dHash/embedding riêng. Không tự điền passed/coverage vào báo cáo Hùng để vượt gate. P2 đã đọc ảnh gốc và tính lại toàn bộ; báo cáo mới do P2 sinh ràng buộc đúng S3 và hash các artifact. Báo cáo Hùng gốc vẫn giữ trong upstream/.

GT Hùng tham chiếu là GT đã chuẩn hóa, khác JSON BDD 2018 gốc. P2 chỉ tái tạo bytes bằng writer P4 đã đọc/đối chiếu và chấp nhận khi SHA-256 bằng S3. Mỗi nguồn và event được lưu; không sửa ZIP nhãn nguồn. Trong 250 ảnh khởi tạo + 500 Calib: 2 box suy biến được P4 loại, 0 box clip. Source P4 báo 65 box lỗi bị bỏ trong toàn S3; P2 không xác nhận độc lập toàn bộ con số này vì không mở GT pool chưa chọn/Test.

Adapter chỉ nhận đúng policy/builder SHA đã review, kiểm mọi GT hash; nếu output khác hash S3 thì dừng. GT thiếu ở vòng sau chỉ được tái tạo sau khi ID đã được chọn, không tính trước đặc trưng/score từ GT pool. Generic converter vẫn dừng khi GT lỗi, không tự clip/xóa theo policy mới.

## Dữ liệu vòng đầu đã chuẩn bị trên máy

- 250 ảnh train: 4.602 box YOLO.
- 500 ảnh Calib: 9.830 box YOLO.
- Không đọc GT Test, không xuất ảnh/nhãn Test vào dataset train.
- Đối chiếu độc lập tất cả 14.432 dòng YOLO với GT canonical: class ID đúng; sai số round-trip lớn nhất khoảng 9,60e-8 pixel.
- Trạng thái prepared; chưa train detector, chưa sinh checkpoint hay mAP.

Đầu ra local: data/local/p2_hung/prepared_round1/. Bản nhận tương thích: data/local/p4_received_step0_v223/. Các dữ liệu thật đều được Git bỏ qua.

## Giới hạn và bàn giao Kaggle

Near-duplicate audit dùng fast_descriptor 192 chiều và dHash, không phải ViT S4/PAL và không chứng minh độc lập mọi cảnh vật lý. Chỉ đọc ảnh Test để kiểm Step 0, không đọc Test GT hay đánh giá model. Provenance của checkpoint BDD bên thứ ba vẫn chưa có log/weights gốc để kiểm toán độc lập; P2 tuân thủ Q5 dùng YOLO11s COCO thay thế.

Gói cần dùng trên Kaggle: data/local/p2_ready/P4_to_P2.zip và data/local/p2_ready/p2_code_kaggle.zip, cùng notebook Kaggle mới nhất. Giữ hai ZIP ảnh/nhãn BDD đã có. Mặc định prepare/train False; chạy prepare/preflight trước rồi mới train GPU thật.

Bảy artifact Hùng gốc và hai ZIP dữ liệu người dùng không bị chỉnh sửa. Không đổi giao diện hoặc matcher/No-GT guards/schema S1–S4. pytest.ini chỉ thêm --ignore=data/local để archive source/test của người bàn giao không bị thu thập tự động làm test dự án.
