# P2 — Chuẩn bị BDD 2018 cho YOLO

Phụ trách: Hoàng Nhật Anh. Công cụ: `tools/bdd_to_yolo.py`. Bước này chuyển dữ liệu và kiểm tra nhãn; chưa phải split chính thức, vòng AL hay kết quả train. Không thay giao diện AutoCVAT.

## Đầu vào và phạm vi

- `bdd100k_images_100k.zip`: ảnh JPG trong `100k/train` và `100k/val`.
- `bdd100k_labels.zip`: nhãn **BDD 2018**, mỗi ảnh một JSON, box trong `frames[0].objects[].box2d`.
- Thứ tự class ID 0–9 lấy trực tiếp từ `configs/m31/scope_bdd10.json`: pedestrian, rider, car, truck, bus, train, motorcycle, bicycle, traffic light, traffic sign.
- Alias chỉ áp dụng cho GT 2018: person → pedestrian, bike → bicycle, motor → motorcycle. Không dùng quy tắc này để tự đổi prediction COCO.

Cài dependency tối thiểu nếu máy chưa có Pillow:

```powershell
python -m pip install -r requirements/p2-data.txt
```

## Chạy thử 20 ảnh thật

Chạy từ thư mục dự án. Đổi `--output` nếu thư mục đã tồn tại; công cụ không ghi đè kết quả cũ.

```powershell
python -X utf8 tools/bdd_to_yolo.py --images-zip "C:/Users/Laptop/Downloads/bdd100k_images_100k.zip" --labels-zip "C:/Users/Laptop/Downloads/bdd100k_labels.zip" --output data/local/p2_bdd2018_preview_train20 --source-split train --limit 20 --preview-count 20
```

Mở `data/local/p2_bdd2018_preview_train20/review.html` để xem từng ảnh, hoặc `contact_sheet.jpg` để xem tổng quan. Box vẽ lại được đọc từ **file YOLO đã ghi**, giúp kiểm tra phép chuyển tọa độ. Đây là GT, không phải prediction.

20 ảnh được lấy theo thứ tự ID để kiểm kỹ thuật; không phải tập 250 ảnh khởi tạo ngẫu nhiên của thí nghiệm. Converter đọc ZIP trực tiếp, chỉ chép ảnh đã chọn ra đầu ra; không giải nén toàn bộ và không đổi ZIP nguồn.

## Kết quả

```text
data/local/p2_bdd2018_preview_train20/
  images/train/*.jpg       ảnh giữ nguyên byte
  labels/train/*.txt       class_id cx cy w h, chuẩn hóa theo kích thước ảnh thật
  classes.json            mapping lớp
  source_manifest.jsonl   hash ảnh/GT/YOLO, entry ZIP, box và thuộc tính nguồn
  conversion_report.json số ảnh/box/lớp và trạng thái passed/failed
  preview/*.jpg           box dựng lại từ nhãn YOLO đã lưu
  contact_sheet.jpg
  review.html
```

`source_manifest.jsonl` là hồ sơ chuyển đổi chứa GT, **không phải S1, S2 hay S3**. Không đưa tệp này vào luồng tính đặc trưng/chấm điểm/chọn ảnh. Giữ nhãn pool chưa chọn trong kho oracle riêng; vòng AL chỉ nhận GT của ảnh đã được chọn. Nội dung trong `data/local/` được Git bỏ qua; không commit ảnh, nhãn hoặc preview thật.

## Quy tắc xử lý

- Giữ box nhỏ, occluded và truncated; không lọc confidence vì đây là GT.
- Chỉ bỏ các nhãn `lane/*`, `area/*`, có đếm trong report.
- Ảnh không box detection vẫn được lưu, file nhãn rỗng.
- Lớp lạ, nhiều frame, tên ảnh không khớp, box thiếu/toạ độ không hữu hạn/ra ngoài ảnh/diện tích bằng 0 và ignore/crowd chưa có policy đều làm chương trình dừng. Không tự clip hay âm thầm xóa box.
- Đầu ra lỗi có `conversion_report.json` với `status=failed`; không dùng phần đã ghi để train. Điều tra nhãn nguồn, chốt policy rồi chạy sang thư mục mới.
- Chỉ nhận source split train/val. Chưa tạo `data.yaml` train/val vì split thí nghiệm và danh sách đã gán nhãn do P4/P2 quản lý riêng.

## Bước sau khi review đạt

P4 bàn giao S3 chính thức, khóa Test và báo cáo leakage. P2 tạo danh sách 250 `image_id` khởi tạo dùng chung Random/Entropy/PAL; chỉ xuất nhãn phục vụ train cho đúng các ID đã chọn. Công cụ hỗ trợ danh sách mỗi dòng một ID, không đuôi `.jpg`:

```powershell
python -X utf8 tools/bdd_to_yolo.py --images-zip "C:/Users/Laptop/Downloads/bdd100k_images_100k.zip" --labels-zip "C:/Users/Laptop/Downloads/bdd100k_labels.zip" --output data/local/p2_round1_selected --source-split train --image-ids PATH_TO_APPROVED_IDS --limit 0
```

`--limit 0` dùng hết danh sách; giới hạn mặc định là 20 nên phải chỉ rõ khi chuyển danh sách vòng train. Nếu danh sách dài hơn limit, chương trình dừng thay vì âm thầm cắt bớt ảnh đã chọn. Converter không tự xác nhận leakage hay tính hợp lệ của split thí nghiệm. Chỉ tiếp tục tạo cấu hình train sau khi nhận đủ dữ liệu và kiểm tra của P4. Dùng YOLO11s pretrained COCO như kế hoạch; không dùng bdd10_best.pt cho thí nghiệm mới.

## Kiểm tra code

```powershell
python -m pytest tests/test_bdd_to_yolo.py -q -p no:cacheprovider
```

Các kiểm tra dùng ZIP tổng hợp nhỏ, bao gồm round-trip tọa độ, alias/class ID, ảnh không box, box lỗi, không ghi đè, giữ byte ZIP nguồn và chặn ID ngoài source split.
