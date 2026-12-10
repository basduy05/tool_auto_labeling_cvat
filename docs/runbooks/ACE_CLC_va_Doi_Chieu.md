# Hai cách chấm annotation — mặc định theo kế hoạch CLC

Luồng CVAT và XML chỉ khác nguồn annotation. Cả hai đều có lựa chọn **Cách chấm**:

| Lựa chọn | Điểm box/ảnh | Công sửa | Điều kiện |
|---|---|---|---|
| **CLC theo kế hoạch — mặc định** | `p_tp` từ CLC của PAL5; `quality_score=100*mean(p_tp)`, `expected_fp=sum(1-p_tp)` | Correction estimator tương thích checkpoint/CLC; thiếu artifact hoặc đặc trưng thì không bịa số | Đúng đặc trưng confidence + pre_nms_count của các box đầu vào |
| **Đối chiếu model — thử nghiệm** | Mức khớp annotation với YOLOv8m COCO; không phải p_tp/CLC | Số thao tác proxy khi đối chiếu, không phải estimator đã fit của kế hoạch | Người dùng chủ động chọn; model kiểm tra có thể sai và không bao phủ mọi lớp |

## Dùng trên extension

1. Chọn nguồn nhãn CVAT hoặc XML và profile/vòng model tương ứng.
2. Giữ **CLC theo kế hoạch** để dùng luồng chính. Nếu muốn đối chiếu annotation bất kỳ,
   chủ động chọn **Đối chiếu model — thử nghiệm** trước khi chấm.
3. Chấm ảnh/cả bộ, xem tên bộ chấm trên kết quả. Không gộp so trực tiếp hai loại điểm.
4. Đổi cách chấm tạo phiên mới; nếu có bản nháp chưa lưu phải xử lý trước. Đổi lựa chọn
   không tự chạy bộ chấm còn lại và không ghi nhãn lên CVAT.

Khởi động lại backend sau cập nhật, Reload extension và F5. Tag v2.23.0 đã phát hành
vẫn giữ nguyên để truy vết; các ca test của tag đó mô tả bản đối chiếu trước thay đổi này.

## Annotation nào CLC chấm được?

CLC không có cách suy ra confidence/pre_nms_count tùy ý cho một box người dùng vẽ.
Adapter chỉ cho dùng lại đặc trưng khi xác minh **toàn bộ tập box khớp 1–1 duy nhất**:

- Đúng SHA-256 byte ảnh, kích thước, checkpoint, round và bộ CLC.
- Đúng lớp và tọa độ; chỉ chấp nhận sai số số học nhỏ hoặc tọa độ nguồn được xuất
  chính xác theo quy ước làm tròn hai chữ số của CVAT. Không dùng IoU gần đúng để
  gán điểm của box model sang box upload.
- Giữ nguyên ID/tọa độ của annotation đầu vào, không thay nó bằng prediction S1.
- Nguồn đặc trưng là S1 được truy theo hash ảnh (hỗ trợ đổi tên file), hoặc lượt
  detector PAL5 có bộ trích live đã được xác minh. Có cache gắn với image/checkpoint/
  validation report; không dùng confidence khai trong XML thay cho đặc trưng nguồn.
- Thêm/bớt/trùng box, đổi lớp hoặc chỉnh vị trí ngoài quy ước xuất XML làm mất điều
  kiện dùng lại đặc trưng. Khi đó trả **chưa chấm được**, điểm/công sửa chưa hỗ trợ là
  null và Full/Hybrid bị chặn; người dùng có thể chọn bộ đối chiếu thử nghiệm riêng.

Đây là giới hạn đầu vào, không phải kết luận annotation sai. Không áp dụng CLC cho
box khác rồi gọi đó là xác suất đúng của annotation người dùng. Ảnh không có detection
không được coi là ảnh sạch hay công sửa bằng 0.

CLC và correction estimator vẫn chưa có nghĩa đã kiểm chứng Test độc lập chỉ vì
chạy được. Không fit lại model, chỉnh CLC hoặc dùng GT trong quá trình chấm runtime.
`expected_fp` không được đổi tên thành tổng công sửa và không thấy FN.

## Kiểm tra chức năng trước khi nghiệm thu

- Mặc định client/API là `scoring_method=clc`; `reference` chỉ khi được chọn rõ ràng.
- Cùng ảnh/annotation/phương pháp: nguồn CVAT và XML dùng chung bộ chấm.
- Thiếu đặc trưng, đổi lớp/vị trí, sai checkpoint, count thiếu: không gọi bộ đối chiếu
  làm fallback, không gán điểm cao/thấp thay cho trạng thái chưa hỗ trợ.
- S1 hoặc record có đặc trưng hợp lệ: điểm phải bằng CLC gốc, công sửa phải đến từ
  correction estimator gốc. Giữ/loại box trong nháp không làm giảm số công sửa trước lọc.
- Đổi phương pháp: không hiển thị nhầm điểm cũ, không dùng snapshot/bản nháp của phương
  pháp trước để ghi. Phiên cũ chưa lưu tên phương pháp yêu cầu chọn và tạo phiên mới.
- Nhánh thử nghiệm vẫn có preview nghi thiếu, duyệt thêm/bỏ qua và xác nhận trước ghi.
  Nhánh CLC chỉ có số add dự đoán nhưng chưa có tọa độ thì báo rõ, không tạo box giả.

```powershell
python -X utf8 -m pytest -q tests/test_annotation_clc.py tests/test_ace_xml.py tests/test_ace_upload_flow.py
node tests/contract/xml_review_widget.cjs
python tools/propagate_bundle.py --check
```

Đây là kiểm tra offline với detector/GT giả lập; nghiệm thu CVAT thật vẫn phải dùng
Job demo được phép ghi và ghi kết quả thực tế, không suy PASS từ các test trên.
