# ACE Studio trên localhost

Web và extension dùng chung backend, model và các quy tắc chấm. Bản web chạy cổng
5001 để không phải dừng server extension ở cổng 5000.

## Khởi động

Trong PowerShell tại thư mục dự án:

```powershell
python tools/start_ace_web.py
```

Mở **http://127.0.0.1:5001/m31/ace/app**. Giữ cửa sổ server chạy.
Nếu đã có server cũ và cần nạp code mới:

```powershell
python tools/start_ace_web.py --restart
```

Có thể thêm `--daemon` để chạy nền. Không cần npm để dùng web. Font và script được
phục vụ tại localhost; không cần CDN. Python dùng các dependency của dự án.

## 1. Nhập dữ liệu

- Mục **1. Image**: chọn ảnh hoặc ZIP ảnh. Mục **2. Annotation**: chọn CVAT for
  images XML, COCO JSON, YOLO labels + classes (hoặc ZIP nhãn), hay record m31.
  Có thể để trống annotation để tạo pre-label. Giữ nguyên tên ảnh khớp annotation.
  Chọn/kéo thả thêm tệp vào từng ô; bấm dấu × cạnh tên để bỏ tệp trước khi tải lên.
- Chọn bộ cấu hình, đặt tên dataset rồi bấm **Tải lên & kiểm tra**.
- Ảnh và annotation được lưu trong `runs/ace_datasets/`. Annotation gốc không bị sửa.
- Chưa có annotation: chọn nguồn **Tạo pre-label bằng YOLO11s** ở bước 2.
- Có thể mở lại bộ đã tải lên; không cần upload lại.
- Hoặc mở **Lấy ảnh và nhãn từ CVAT**, nhập URL/token/Job ID. Để trống XML
  để đọc annotation hiện có; chọn XML để lấy ảnh từ CVAT nhưng chấm đúng nhãn XML.
  Bước này chỉ GET CVAT và tạo snapshot trên máy. Track, box xoay và tên ảnh
  không khớp duy nhất bị chặn; tool không tự đoán ánh xạ. Snapshot không tự cập nhật
  theo các thay đổi sau đó trong CVAT; đọc lại Job nếu annotation đã đổi.

## 2. Đánh giá và duyệt

- Web dùng **PAL5** để đánh giá ảnh + nhãn. XML không cần confidence hoặc
  pre_nms_count nguồn. CLC và đối chiếu YOLOv8m được giữ trong code, tạm ẩn khỏi giao diện.
- Nguồn tạo nhãn có hai lựa chọn: **YOLO11s tạo nhãn → PAL5 đánh giá** hoặc
  **PAL5 tạo pre-label** (chỉ tạo nhãn, không tự chấm prediction của chính mình).
  Thiếu cấu hình thì báo lỗi, không tự chuyển sang bộ chấm khác. Trạng thái model
  được kiểm tra khi mở dataset và khi bấm **Kiểm tra model**.
- **Chấm ảnh này** để thử, hoặc **Chấm toàn bộ** cho toàn dataset (kể cả ảnh ẩn bởi bộ lọc). Model
  chạy trên CPU có thể chậm; nút Dừng kết thúc sau ảnh hiện tại.
- Bên trái là ảnh, bên phải là điểm/công sửa và danh sách box. Chọn **Xem box** để
  xem riêng; lăn chuột zoom, kéo để pan; **Toàn ảnh** đặt lại góc nhìn.
- Chọn **Full** dùng toàn bộ box hợp lệ; **Hybrid** chọn/sửa một phần; **Manual**
  không dùng pre-label. Các thao tác chỉ thay bản nháp, chưa ghi CVAT.
- Box cần sửa: dùng gợi ý hoặc sửa lớp/tọa độ. Nếu quyết định giữ nhãn gốc trái
  gợi ý thì xác nhận giữ nguyên và ghi chú. Box đang cần sửa chưa duyệt bị chặn lưu.
- Vùng nghi thiếu: **Xem vùng** rồi chọn **Thêm vào nháp** nếu đồng ý. Chỉ thêm vùng
  có tọa độ từ model; không tạo box từ con số ước lượng.
- Bấm **Đồng ý & lưu bản nháp** cho từng ảnh. Lưu là xác nhận review cục bộ, chưa
  gửi sang CVAT. Thay đổi/chấm lại làm bản nháp cần được duyệt lại.
- Bảng **Lớp pre-label cần kiểm tra** có ví dụ và xuất CSV/JSON; đó là cảnh báo từ
  model, không phải Precision/Recall/AP đã đo bằng GT. Ít mẫu/chưa hỗ trợ được tách riêng.
- Mức công sửa **Thấp / Vừa / Cao** dùng chung policy với extension, tính trên
  tổng xóa + đổi lớp + chỉnh vị trí + thêm của nhãn gốc. Cùng sửa lớp và vị trí
  tính hai thao tác; chưa phải số phút, ngưỡng chưa kiểm chứng bằng công sửa thực tế.
- Danh sách ảnh mặc định **Công sửa cao trước**; giá trị chưa đủ dữ liệu đứng cuối.
  Có thể lọc tên ảnh/lớp/gợi ý, đổi sang điểm thấp trước, tới ảnh chưa duyệt hoặc box
  cần xem tiếp theo. Tổng công sửa dataset báo rõ số ảnh có ước lượng, không suy
  rộng phần chưa chấm và không tự tính công tiết kiệm sau khi lọc.
- **Tải kết quả** xuất XML nhãn gốc/pre-label, XML nháp đã duyệt, JSONL điểm từng
  ảnh/box hoặc JSON báo cáo dataset. XML là bản xuất box 2D theo tên lớp/tọa độ,
  không phải bản sao mọi metadata của file nguồn. XML nháp chỉ có ảnh đã duyệt;
  Manual xuất image rỗng để vẽ tay. File nguồn lưu trong dataset vẫn được giữ nguyên.
- **Khôi phục gợi ý** bỏ bản nháp sau khi bạn xác nhận, không xóa nhãn gốc hoặc
  annotation trên CVAT. Điểm sau khi sửa box chưa được tính lại; UI ghi rõ điểm trước sửa.

## 3. Chỉ gửi khi đồng ý với nhãn

1. Bấm **Đến bước gửi CVAT**. Nhập địa chỉ CVAT và token của bạn.
2. Chọn **Job có sẵn** hoặc **Tạo Task mới**. Với Job có sẵn, ảnh phải khớp tên;
   lưu annotation đang sửa trong CVAT trước khi tiếp tục.
3. Mặc định phạm vi là **Chỉ ảnh đã duyệt**. Nếu chọn toàn bộ mà có ảnh chưa duyệt,
   bản gửi bị chặn. Manual không gửi box; Task mới vẫn có thể chứa ảnh đó để vẽ tay.
4. **Kiểm tra bản gửi** chỉ đọc CVAT và lập kế hoạch, chưa tạo Task hay ghi nhãn.
5. Xem số ảnh/box và đích, tích **Tôi đã kiểm tra nhãn…**, rồi bấm gửi và xác nhận
   hộp thoại. Chỉ bước này mới ghi. Không xóa annotation sẵn có, không tự hoàn thành Job.
6. Sau gửi, tool đọc lại CVAT để xác minh. Nếu mất phản hồi, bấm **Kiểm tra kết quả
   gửi**; không gửi lại mù. Thông tin lần gửi được giữ để đối soát sau khi tải lại web.
7. **Hoàn tác lần gửi này** chỉ xóa shape do lần gửi tạo và còn nguyên; không xóa
   Task, shape khác hoặc shape đã bị người dùng chỉnh sửa.

Token chỉ ở bộ nhớ trang, không ghi localStorage hoặc log phía client. Sau tải lại
trang phải nhập token lại để đối soát/hoàn tác. Địa chỉ CVAT và mã lần gửi có thể
được lưu cục bộ; không có token trong các dữ liệu đó.

## Phạm vi bằng chứng

- Test API dùng CVAT giả kiểm tra bắt buộc duyệt, snapshot thay đổi và confirm.
- Test Chrome headless kiểm tra upload, chấm PAL5 thật một ảnh, preview/zoom,
  sửa/thêm box, lưu review, xuất báo cáo và responsive. Gửi/hoàn tác CVAT được mock.
- Chưa coi đó là nghiệm thu CVAT thật. Người test chỉ thao tác ghi trên Job demo
  được cho phép; không dùng Job đang làm thật để nghiệm thu.

```powershell
python -m pytest -q tests/test_web_review_approval.py tests/test_ace_upload_flow.py
python -m pytest -q tests/test_ace_web_parity.py tests/test_effort_level.py tests/test_effort_sort.py
node tests/contract/ace_app_logic.cjs
# Optional browser test (Chrome installed, web server running at :5001):
npm install --prefix scratch/ace_web_browser --no-audit --no-fund playwright-core@1.58.2
node tests/browser/ace_studio_e2e.cjs
node tests/browser/ace_studio_parity.cjs
```

Browser test cần ảnh BDD local và XML fixture của lần demo. Không chạy thay cho
checklist ghi/GET/canvas/undo trên CVAT thật.
