# Nội dung gửi Hùng — bàn giao dữ liệu P4 cho P2

Sao chép đoạn dưới để gửi Hùng hoặc dùng làm yêu cầu trong chat làm phần P4. Chưa có bộ bàn giao thực tế; không điền passed hay hash thay cho kết quả chưa chạy.

> Hùng chuẩn bị giúp Nhật Anh gói `P4_to_P2.zip` theo kế hoạch PAL đã chốt. Dữ liệu nguồn là `bdd100k_images_100k.zip` và nhãn **BDD 2018** từ `bdd100k_labels.zip` (mỗi ảnh một JSON); không ghi là Detection 2020.
>
> Cần S3 chính thức theo `m31/schema/pal_v1/s3_split.schema.json`, group split, test lock, leakage đã chạy thực tế và provenance. Pool 10k (hoặc 5k nếu đã áp dụng Q7), Test 1k, Calib tách biệt. Pool lấy từ BDD train. Test/Calib không được đánh dấu đã gán nhãn cho AL. Giữ nguyên GT nguồn; không xóa box lỗi để vượt kiểm tra. Chưa xác minh được mục nào thì ghi rõ, không tạo báo cáo passed giả.
>
> Gói gồm `split_manifest.jsonl`, `test.lock.json`, `leakage.json`, `provenance.md` ngay tại gốc ZIP hoặc trong một thư mục gốc duy nhất. Bổ sung GT đúng byte ở `gt_path` khi S3 trỏ tới GT chuẩn hóa khác JSON gốc. P2 không cần nhận GT Test; chỉ bàn giao metadata/hash Test. Nhãn pool chưa chọn vẫn ở kho oracle riêng, không đưa vào S1/S2 hay code tính điểm.
>
> P2 đã có bộ nhận gói bằng `tools/pal_al_loop.py import-handoff`. Quy ước metadata bổ sung bên dưới là giao diện **P4 → P2 vừa được đề xuất để tích hợp**, không thay schema S3/S1–S4. Nếu đầu ra P4 dùng tên khác, bàn giao file thật để viết adapter; không sửa báo cáo kết quả chỉ để khớp tên trường.

## Nội dung máy đọc mà bộ nhận hiện kiểm tra

`split_manifest.jsonl` giữ nguyên S3 đã chốt, mỗi ID duy nhất, `is_fixture=false`, đường dẫn POSIX tương đối và SHA-256 đúng bytes ảnh/GT. `image_path` cần thể hiện source split train/val và tên JPG đúng ID. `labeled_round=null` cho base pool; nếu P4 đã chốt chung tập khởi tạo thì đúng 250 ảnh pool có `labeled_round=1`. Các vòng sau lưu trạng thái riêng của P2, không sửa S3 gốc.

`test.lock.json` có các khóa sau, giá trị lấy từ kết quả thực:

| Khóa | Cách tính |
| --- | --- |
| `split_manifest_sha256` | SHA-256 bytes S3 nguyên file |
| `test_count` | Số dòng `split=test` |
| `test_ids_sha256` | Sắp xếp tăng dần image_id Test, nối bằng LF, thêm LF cuối, SHA-256 UTF-8 |

`leakage.json` giữ báo cáo kiểm tra P4 và bổ sung các trường:

| Khóa | Điều kiện để P2 nhận |
| --- | --- |
| `passed` | true sau kiểm tra thực |
| `split_manifest_sha256` | Cùng hash S3 như test lock |
| `n_records_checked` | Tổng số dòng S3 |
| `group_leakage_count` | 0 |
| `cross_split_duplicate_count` | 0 |
| `near_duplicate_check.passed` | true sau kiểm tra thực |
| `near_duplicate_check.dhash_images_checked` | Tổng số ảnh S3 |
| `near_duplicate_check.embedding_images_checked` | Tổng số ảnh S3 |
| `near_duplicate_check.dhash_hamming_threshold` | 6 theo kế hoạch |

Các trường coverage cần lấy từ dữ liệu/thực thi kiểm tra, không gán len(manifest) nếu chưa thực sự đọc đủ ảnh/embedding. Giữ artifact/tham số/version của phép kiểm gần trùng trong hồ sơ P4. Helper `check_grouped_split_leakage` cũ có thể trả passed dù không được cấp dHash/embedding; kết quả như vậy chưa đủ điều kiện bàn giao.

P2 tự kiểm schema, group, trùng hash và test lock từ metadata; P2 **không chạy lại** provenance/near-duplicate chỉ bằng lệnh import. Báo cáo P4 là bằng chứng do P4 cung cấp, không phải xác nhận độc lập của P2.

`provenance.md` ghi nguồn dữ liệu, nhãn 2018, cách suy group, tập dùng để học/chọn checkpoint cũ và trạng thái số liệu cũ. Không biết nguồn training của bdd10_best.pt thì ghi chưa xác minh; thí nghiệm P2 dùng YOLO11s COCO, không dùng checkpoint đó.

## Nếu GT đã được chuẩn hóa

S3 `gt_sha256` phải khớp đúng file tại `gt_path`. P2 nhận được:

- JSON BDD 2018 gốc có `frames[0].objects[].box2d`; có thể đọc trực tiếp từ ZIP nhãn nếu hash khớp, không cần copy lặp.
- JSON `m31.pal.ground_truth.v1` theo schema hiện có; cần có file đó trong gói ở đúng `gt_path` vì bytes khác JSON BDD gốc.

P2 chỉ mở GT của 250 ảnh pool đã chọn và Calib khi chuẩn bị train/validation; không đọc GT Test hay GT pool chưa chọn. Không ship ảnh 100k vào gói bàn giao này vì P2 đã có ZIP ảnh.
