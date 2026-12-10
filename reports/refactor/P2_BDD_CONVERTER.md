# P2 — Bộ chuyển BDD 2018 → YOLO

Ngày thực hiện: 08/12/2026. Nhánh: codex/p2-pal-al. Phạm vi: bước chuẩn bị dữ liệu của Hoàng Nhật Anh theo kế hoạch PAL đã chốt. Chưa train detector, chưa tạo vòng AL và không thay đổi giao diện AutoCVAT.

## Đã triển khai

- `tools/bdd_to_yolo.py` đọc trực tiếp hai ZIP, xác minh ID ảnh/GT và kích thước ảnh thực.
- Class ID 0–9 theo `configs/m31/scope_bdd10.json`; alias GT 2018 được khai báo tường minh.
- Giữ ảnh không box, box nhỏ, occluded/truncated; bỏ lane/area có thống kê; dừng khi dữ liệu lỗi, không tự sửa GT.
- Giữ byte ảnh nguồn và hash từng entry ảnh/GT/nhãn YOLO; không giải nén toàn bộ, không sửa ZIP.
- Xuất preview từ nhãn YOLO thực sự đã lưu, contact sheet và trang xem tĩnh. Đây là tài liệu kiểm tra dữ liệu riêng, không phải thay đổi UI tool.
- Từ chối ghi đè đầu ra cũ, ID ngoài source split và danh sách ảnh đã chọn bị cắt ngắn bởi limit.
- Không xuất split AL hoặc data.yaml train/val trước khi có S3/leakage chính thức.
- Test được thêm vào bộ CI offline; dependency tối thiểu riêng ở requirements/p2-data.txt.

## Kết quả chạy trên dữ liệu thật

Nguồn là bdd100k_images_100k.zip và bdd100k_labels.zip trong Downloads do người dùng cung cấp. Nhãn là BDD 2018; không tuyên bố Detection 2020. Lượt này chỉ đọc ảnh/GT source train.

- Trạng thái: passed; 20 ảnh, 290 box, 0 ảnh không box.
- Chọn 20 ID đầu sau sắp xếp để kiểm kỹ thuật, không phải 250 ảnh AL khởi tạo và không có giá trị đại diện thống kê.
- Đối chiếu độc lập nhãn YOLO đã lưu với JSON gốc: tối đa 9.60e-8 pixel sai số do định dạng số thập phân; 20 ảnh xuất giữ nguyên byte entry ZIP.
- Mỗi ảnh/GT/nhãn YOLO có SHA-256 trong source_manifest.jsonl. File này chứa GT và chỉ dùng chuẩn bị dữ liệu/kiểm tra, không được chuyển vào luồng scoring/selection.
- Đã xem contact sheet để kiểm tổng quan box/ảnh; chưa thay thế bước kiểm tra của người dùng.

| Lớp | Box trong 20 ảnh kiểm tra |
| --- | ---: |
| pedestrian | 33 |
| rider | 0 |
| car | 147 |
| truck | 6 |
| bus | 5 |
| train | 0 |
| motorcycle | 0 |
| bicycle | 0 |
| traffic light | 42 |
| traffic sign | 57 |

Đầu ra local: `data/local/p2_bdd2018_preview_train20/`. Toàn bộ ảnh/nhãn/preview/GT trong data/local được Git bỏ qua. Hai ZIP gốc không bị chỉnh sửa.

## Kiểm chứng và bước tiếp theo

13 test bộ chuyển trên ZIP tổng hợp đã đạt; 4 test hợp đồng PAL và 11 subtest đạt; Ruff E9/F63/F7/F82 đạt. Không có thay đổi Git ở web_client/, extension/ hoặc AutoCVAT_Extension/. Hướng dẫn ở [runbook P2](../../docs/runbooks/P2_BDD_to_YOLO.md).

Sau khi người dùng kiểm tra preview: nhận S3 và báo cáo leakage của P4, tạo danh sách khởi tạo 250 ảnh dùng chung, chuẩn bị cấu hình train YOLO11s COCO trên môi trường GPU đã chọn. Chưa commit/push đợt P2 này.

## Bổ sung P2 trong lúc chờ Hùng — 08/12/2026

Theo yêu cầu tiếp tục của người dùng, đã viết code P2 và tài liệu đề nghị Hùng bàn giao bằng thư mục/ZIP; không gửi tin nhắn cho Hùng thay người dùng.

- `tools/pal_al_loop.py`: import/check P4, init 250 ảnh chung, prepare, train/preflight, select vòng tiếp và package-code.
- `tools/p2/handoff.py`: S3 schema, group/hash disjoint, Test lock, hash ràng buộc P4 evidence; import tách biệt, không ghi đè và chặn traversal/symlink ZIP.
- `tools/baselines/random_sampler.py`: chọn uniform có seed, ổn định khi đổi thứ tự đầu vào và loại ảnh đã chọn.
- `tools/baselines/entropy_sampler.py`: tổng entropy nhị phân confidence (log tự nhiên), threshold 0.25 mặc định, trọng số lớp 1; kiểm S1/image/hash/model/round, chặn fixture/GT/mixed cache.
- `tools/p2/training.py`: chỉ chuẩn bị GT ảnh pool đã chọn + Calib, không mở GT Test/pool chưa chọn; kiểm GT raw/canonical và hash S3; recipe 20 epoch, 640, batch 16, SGD, cùng seed/base COCO, last.pt, output mới.
- PAL nhận danh sách 250 ID từ PAL gốc P3, kiểm context/hash/round; không giả lập công thức P3 hoặc thay bằng sort priority CVAT.
- Notebook Colab chưa thực thi; TRAIN_NOW=False mặc định. Requirement GPU pin ultralytics 8.4.208 theo môi trường phát triển hiện có; chưa kiểm cài sạch hoặc GPU.
- Yêu cầu gửi Hùng ở docs/runbooks/P4_To_P2_Request.md; lệnh chi tiết ở docs/runbooks/P2_Train_and_Handoff.md. Metadata P4 lock/leakage và adapter P3 là giao diện tích hợp đề xuất mới, không sửa S3 hay coi đó là đầu ra mà đồng đội đã bàn giao.

Phân biệt bằng chứng: P2 tự tính schema/group/exact-hash/lock từ S3; dHash, embedding và training provenance là bằng chứng P4 cung cấp, không được coi là đã được P2 kiểm lại bằng lệnh import. Coverage phải là kết quả P4 chạy thật, không điền len(manifest) nếu chưa kiểm đủ.

Đã đạt 28 test P2/converter tổng hợp, có model mock cho lời gọi GPU train; không có model thực hay mAP thực nghiệm. Ruff E9/F63/F7/F82 đạt. Cell notebook compile; key recipe tồn tại trong Ultralytics 8.4.208 đang cài. Gói code local data/local/p2_code.zip có 23 file, không ảnh/GT/weights và khớp nguồn tại thời điểm đóng gói. Không có thay đổi giao diện.

Hiện chưa có gói Hùng, checkpoint vòng đầu, S1 pool thật hay selection PAL gốc thật; chưa chạy train GPU, chưa chạy 3 phương pháp trên dữ liệu thực. Toàn bộ thay đổi P2 vẫn ở nhánh codex/p2-pal-al và chưa commit/push.

Kiểm tra cuối: thêm 4 test PAL và 11 subtest đạt (tổng lượt cuối 32 test + 11 subtest); gói code giải nén vào thư mục trống chạy CLI độc lập đạt; builder/release docs/diff check đạt, widget hash không đổi.

## Chuyển môi trường P2 sang Kaggle — 08/12/2026

Người dùng chọn Kaggle. Đã tạo notebook notebooks/P2_PAL_Kaggle.ipynb và gói data/local/p2_code_kaggle.zip (24 file source/schema/notebook/dependency/hướng dẫn, không ảnh/GT/weights). Gói code cũ vẫn giữ nguyên; lần chạy Kaggle dùng gói mới.

- Bootstrap nhận code ZIP hoặc code do Kaggle bung sẵn; không hardcode owner/slug, từ chối nhiều phiên bản trùng.
- Converter/prepare đọc ZIP hoặc thư mục BDD đã bung, giữ hash và kiểm geometry như trước.
- Input chỉ đọc; output ở /kaggle/working/p2_runs/<fingerprint-P4>. Bộ P4 đổi metadata sẽ có output root riêng, không dùng lại split cũ âm thầm.
- Cell môi trường/tìm đầu vào chạy được khi chưa có Hùng; PREPARE_DATA=False và TRAIN_NOW=False mặc định. Không mount Drive. GPU 0 nếu được cấp GPU; chưa chạy job GPU thật.
- Hướng dẫn Kaggle ở mục 8 của docs/runbooks/P2_Train_and_Handoff.md, đối chiếu tài liệu Kaggle chính thức.
- Cell notebook compile; Ruff đạt. Bộ test bổ sung kiểm thư mục đã bung và mô phỏng cell bootstrap/discovery/waiting, không cài pip hoặc gọi Kaggle trong test.

Chưa upload lên tài khoản Kaggle, chưa kiểm phiên live, chưa train và chưa commit/push code P2. Không đổi giao diện AutoCVAT hay ZIP dữ liệu người dùng.

Kết quả cuối sau bổ sung Kaggle: 32 test P2/converter đạt (128.87s); gói Kaggle khớp source, không chứa ảnh/GT/checkpoint.
