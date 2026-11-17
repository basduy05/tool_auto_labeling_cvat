# HƯỚNG DẪN HUẤN LUYỆN MÔ HÌNH NHẬN DIỆN & KEYPOINTS KHUÔN MẶT DMS CHO AUTOCVAT

Tài liệu này cung cấp toàn bộ quy trình từ nghiên cứu, chuẩn bị dữ liệu, huấn luyện đến đóng gói mô hình AI nhận diện khuôn mặt tài xế (Driver Monitoring System - DMS) trong môi trường cabin xe hơi.

---

## 1. PHÂN TÍCH NGUYÊN NHÂN LỖI NHẬN DIỆN & VÌ SAO CẦN HUẤN LUYỆN LẠI

### 1.1 Hiện tượng quan sát được trên hệ thống thực tế
1. **Điểm landmark xuất hiện trên gương chiếu hậu**: Điểm lông mày, sống mũi bị vẽ nhầm lên vùng gương chiếu hậu phía trên nóc xe.
2. **Điểm giải phẫu bị lệch ra khỏi khuôn mặt**: Khi tài xế cúi đầu xem điện thoại hoặc quay đầu sang một bên, các đường lông mày, môi bị xê dịch khỏi vị trí giải phẫu thật.
3. **Trùng điểm (Point Collisions)**: Một số điểm liền kề có cùng tọa độ khiến CVAT báo lỗi hoặc hiển thị các cạnh bị sụp đổ (degenerate geometry).

### 1.2 Nguyên nhân kỹ thuật gốc rễ (Root Cause)
* **Dữ liệu phân phối khác biệt (Domain Shift)**: 
  * Mô hình MediaPipe Face Landmarker chuẩn và Haar Cascade được Google & OpenCV huấn luyện trên ảnh chân dung chụp thẳng (Frontal selfie / webcam), ánh sáng studio ban ngày.
  * Trong xe ô tô thực tế: Góc camera đặt chéo (oblique angle), ánh sáng tương phản gắt (kính chắn gió sáng chói, trần xe tối), ban đêm có tia hồng ngoại (IR), tài xế cúi đầu góc nghiêng lớn (>45 độ).
  * Viền gương chiếu hậu có độ tương phản hình chữ nhật rất giống cằm/trán khuôn mặt, khiến Haar Cascade kích hoạt giả (False Positive candidate) và MediaPipe cố gắng fit 468 điểm ảo vào đó.
* **Ma trận căn chỉnh tĩnh (Affine Bias)**: 
  * Bộ căn chỉnh `face_landmark_calibration.json` được tính toán trên 19 ảnh mẫu thẳng mặt (`x_scale: 0.85, x_offset: 0.06`). Khi tài xế nghiêng đầu, phép biến đổi tĩnh này kéo lệch các điểm về phía ngoài.
* **Cơ chế 2-stage chậm và kém bền vững**:
  * Chạy Haar Cascade $\rightarrow$ Crop patch $\rightarrow$ MediaPipe $\rightarrow$ Tiling trượt $\rightarrow$ CLAHE làm chậm tốc độ (1.2s/frame) và tích lũy sai số giữa các bước.

### 1.3 Giải pháp tối ưu: Single-Stage YOLO11-Face Pose
* Huấn luyện mô hình một giai đoạn (Single-stage) dựa trên kiến trúc **YOLO11 Pose** của Ultralytics.
* **Ưu điểm vượt trội**:
  * Dự đoán trực tiếp Bounding Box khuôn mặt VÀ toàn bộ Keypoints giải phẫu trong 1 lần suy luận duy nhất (Single Forward Pass).
  * Tốc độ cực nhanh: **< 15ms/frame** trên GPU (hoặc < 45ms trên CPU), nhanh gấp 25 lần so với pipeline cũ.
  * Tự học được đặc trưng camera góc chéo cabin xe, chống nhiễu gương chiếu hậu và ánh sáng ngược.

---

## 2. QUY TRÌNH CHUẨN BỊ DỮ LIỆU TỪ CVAT

### Bước 2.1: Gán nhãn mẫu trên CVAT
Sử dụng công cụ AutoCVAT để gán nhãn và tinh chỉnh bằng tay các frame trong bài toán DMS của bạn. Đảm bảo có các nhãn:
* Nhãn cấp cha (Parent / Skeleton): `face` (hoặc các nhãn từng bộ phận)
* 7 nhãn thành phần con:
  * `songmui`: 6 điểm
  * `longmaytrai`: 5 điểm
  * `longmayphai`: 5 điểm
  * `mattrai`: 16 điểm
  * `matphai`: 16 điểm
  * `moingoai`: 21 điểm
  * `moitrong`: 21 điểm

### Bước 2.2: Xuất dữ liệu từ CVAT
1. Mở CVAT Web > Vào Task cần huấn luyện.
2. Bấm nút **Menu** góc trên bên trái > Chọn **Export Task Dataset**.
3. Chọn định dạng: **`CVAT for images 1.1`** (xuất ra file `annotations.xml` và thư mục ảnh `images/`).
4. Giải nén vào thư mục làm việc, ví dụ:
   ```
   C:/DMS_DATA/
     ├── annotations.xml
     └── images/
   ```

---

## 3. CHUYỂN ĐỔI BỘ DỮ LIỆU SANG ĐỊNH DẠNG YOLO POSE

Hệ thống đã tích hợp sẵn công cụ tự động `tools/prepare_face_dataset.py`.

### Câu lệnh thực hiện:
```bash
python tools/prepare_face_dataset.py \
    --input C:/DMS_DATA/annotations.xml \
    --images-dir C:/DMS_DATA/images \
    --output ./dataset_face_dms \
    --split-ratio 0.8
```

### Kết quả đầu ra:
```
dataset_face_dms/
  ├── images/
  │   ├── train/  # 80% ảnh tập train
  │   └── val/    # 20% ảnh tập validation
  ├── labels/
  │   ├── train/  # Nhãn YOLO Pose: class x_c y_c w h px1 py1 v1 ...
  │   └── val/
  └── data.yaml   # Tệp cấu hình dataset
```

---

## 4. HUẤN LUYỆN MÔ HÌNH VỚI YOLO11-POSE

### Bước 4.1: Cài đặt môi trường cần thiết
```bash
pip install ultralytics torch torchvision onnx
```

### Bước 4.2: Chạy script huấn luyện `train_face_model.py`
```bash
python tools/train_face_model.py \
    --data ./dataset_face_dms/data.yaml \
    --model yolo11n-pose.pt \
    --epochs 100 \
    --imgsz 640 \
    --batch 16 \
    --export-onnx
```

### Giải thích các siêu tham số (Hyperparameters) quan trọng:
* `pose=12.0`: Tăng trọng số phạt sai số tọa độ keypoint (cao gấp 3 lần mặc định) để đảm bảo các điểm sống mũi, mí mắt bám sát viền giải phẫu.
* `kobj=2.0`: Tăng khả năng phát hiện điểm keypoint ngay cả khi bị che khuất một phần (occluded).
* `box=7.5`: Cân bằng giữa việc tìm khung mặt và tọa độ điểm.
* `imgsz=640`: Cân bằng tối ưu giữa độ chính xác và tốc độ thời gian thực.

---

## 5. TÍCH HỢP MÔ HÌNH VÀO AUTOCVAT

Sau khi huấn luyện hoàn tất, script sẽ tự động tạo file ONNX tại:
`weights/yolo11_face_dms.onnx`

### Cách sử dụng trong AutoCVAT:
1. File mô hình ONNX đã nằm sẵn trong thư mục `weights/`.
2. Khởi động AI Server:
   ```bash
   python server.py
   ```
3. Mở CVAT trên trình duyệt Chrome, mở giao diện AutoCVAT.
4. Trong ô **Mô hình AI**, chọn:
   * **`YOLO11-Face Pose DMS (Tùy chỉnh nội bộ)`**
5. Bấm **Gán nhãn frame này** để tận hưởng tốc độ tức thì (< 15ms) và độ chính xác hoàn hảo!

---

## 6. TIÊU CHUẨN ĐÁNH GIÁ CHẤT LƯỢNG MÔ HÌNH

Khi mô hình đạt chuẩn để đưa vào sản xuất (Production-ready):
1. **mAP50 (Pose)** $\ge 0.92$: Đảm bảo không bỏ sót các điểm quan trọng.
2. **mAP50-95 (Pose)** $\ge 0.75$: Đảm bảo tọa độ các điểm rất khít, sai số dưới 2-3 pixel.
3. **NME (Normalized Mean Error)** $< 3.5\%$: Sai số khoảng cách giữa mắt và môi so với khoảng cách giữa 2 đồng tử (Inter-pupillary distance) dưới 3.5%.
