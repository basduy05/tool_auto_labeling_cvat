# Hiệu chỉnh điểm khuôn mặt với dataset_100

Ngày thực hiện: 17/11/2026. Nguồn dữ liệu: `C:\Users\Laptop\Downloads\dataset_100`. Dữ liệu nguồn chỉ được đọc, không sửa hoặc di chuyển.

## Dữ liệu và cách đo

- 100 ảnh PNG, kích thước 512 × 512, mỗi ảnh có file `_ldmks.txt` gồm 70 tọa độ.
- Đối chiếu 46 mốc chung thuộc 7 vùng: hai lông mày, sống mũi, hai mắt, môi ngoài và môi trong. Không dùng đường hàm, đáy mũi và hai điểm đồng tử bổ sung.
- Mỗi mắt trong dữ liệu có 6 mốc chung; kết quả này không xác nhận trực tiếp độ chính xác của cấu trúc mắt 8 điểm trong Job CVAT.
- 20 tên ảnh đầu (`000000`–`000019`) dành cho hiệu chỉnh; 80 ảnh còn lại dành cho kiểm tra. Có 19/20 mặt khớp ở tập hiệu chỉnh. Chưa xác minh các danh tính có độc lập giữa hai tập hay không.
- Ghép dự đoán với mặt chuẩn bằng bounding-box IoU cao nhất, yêu cầu IoU ≥ 0,2. Không đánh giá precision/mAP vì những mặt khác trong ảnh có thể chưa được gán nhãn.
- Sai số pixel là khoảng cách Euclid trung bình trên các mặt ghép được. PCK là tỷ lệ điểm nằm trong khoảng cách cho phép; các mặt bị bỏ sót được tính là toàn bộ điểm sai.
- Chưa đánh giá segmentation: cần bảng ý nghĩa các giá trị trong `_seg.png`.

## Kết quả trên 80 ảnh kiểm tra

| Chỉ số | Nhanh, chưa hiệu chỉnh | Quét kỹ, chưa hiệu chỉnh | Quét kỹ + hiệu chỉnh, chạy thực tế |
|---|---:|---:|---:|
| Mặt phát hiện | 74/80 | 74/80 | 74/80 |
| Sai số trung bình trên mặt phát hiện | 4,98 px | 4,96 px | **4,48 px** |
| Điểm sai lệch ≤ 5 px, tính cả mặt bỏ sót | 56,39% | 56,82% | **62,42%** |
| Điểm sai lệch ≤ 10 px, tính cả mặt bỏ sót | 83,42% | 83,64% | **86,30%** |

Sai số trung bình giảm **9,73%** so với chế độ quét kỹ chưa hiệu chỉnh. Trên toàn bộ 100 ảnh, vẫn có 7 mặt bỏ sót; hiệu chỉnh này cải thiện tọa độ, chưa cải thiện số mặt phát hiện trên bộ dữ liệu này.

![So sánh sai số theo vùng](part_errors.png)

Ảnh so sánh được lưu trên máy tại `reports/dataset_100_final/comparison.jpg`, không đưa ảnh dataset lên GitHub. Ảnh minh họa gồm các mẫu cố định 000020, 000040, 000060, mẫu có sai số sau hiệu chỉnh cao nhất và một mặt bị bỏ sót trong tập kiểm tra. Xanh lá: mốc chuẩn; đỏ: dự đoán. Cùng 46 mốc được dùng trong phép đo.

## Thay đổi được áp dụng

Thêm phép hiệu chỉnh hình học có giới hạn theo từng vùng mặt, sử dụng hệ trục và khoảng cách hai mắt dự đoán. Mỗi vùng có hệ số co giãn từ 0,85 đến 1,15 và độ dịch chuyển tối đa 8% khoảng cách hai mắt. Hệ số chỉ được khớp trên 19 mặt phát hiện của tập hiệu chỉnh, lưu cố định trước khi chấm 80 ảnh kiểm tra. Đây là hiệu chỉnh đầu ra MediaPipe; chưa huấn luyện lại trọng số mạng.

File đang dùng: `weights/face_landmark_calibration.json`. Trong tab **Cấu hình**, bật **Hiệu chỉnh vị trí theo bộ mẫu**. Có thể tắt để đối chiếu đầu ra gốc. Dữ liệu chỉ gồm khuôn mặt, nên kết quả này chưa chứng minh cải thiện các lớp xe/người của YOLO. Bộ mẫu nhỏ có thể khác ảnh cabin trên CVAT; vẫn cần xem trước các mốc trước khi lưu.

## Chạy lại

Từ thư mục dự án, dùng PowerShell:

```powershell
python -X utf8 evaluate_face_dataset.py --dataset 'C:\Users\Laptop\Downloads\dataset_100' --no-calibration --output reports/dataset_100_baseline
python -X utf8 calibrate_face_dataset.py --baseline reports/dataset_100_baseline --output reports/dataset_100_calibrated
Copy-Item reports/dataset_100_calibrated/face_landmark_calibration.json weights/face_landmark_calibration.json
python -X utf8 evaluate_face_dataset.py --dataset 'C:\Users\Laptop\Downloads\dataset_100' --modes thorough --output reports/dataset_100_final
```

Khởi động lại server sau khi thay file hệ số. Khi cập nhật widget, Reload tiện ích AutoCVAT tại `chrome://extensions`, rồi tải lại trang Job.

Số liệu máy đọc được: [summary.json](summary.json), [per_image.csv](per_image.csv). Kết quả gốc: [baseline](../dataset_100_baseline/summary.json). Hệ số và tên ảnh dùng để khớp: [calibration](../dataset_100_calibrated/face_landmark_calibration.json).
