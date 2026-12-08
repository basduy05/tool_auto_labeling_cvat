# Kiểm tra và sửa nền tảng trước khi triển khai kế hoạch PAL

Đối chiếu bản đã chốt: [Ke_Hoach_Cai_Thien_v2.23_PAL_Chot_Phan_Cong.md](../plans/Ke_Hoach_Cai_Thien_v2.23_PAL_Chot_Phan_Cong.md). Ngày kiểm tra: 08/12/2026. Phạm vi là sửa code nền tảng cho P1–P5, chưa triển khai thuật toán PAL hoặc chạy AL.

## Lỗi đã tái hiện và sửa

| Vấn đề | Hành vi sau sửa |
| --- | --- |
| Mapping dùng chuỗi con/đổi sang lớp gần giống; `car` có thể thành `motorcycle`, `rider` thành `pedestrian` | Ưu tiên mapping ID do người dùng cung cấp, sau đó tên chuẩn hóa và alias khớp chính xác. Mapping không rõ/không khớp không tự đổi lớp |
| Ép COCO `person` sang BDD10 bằng alias chung | Chỉ dùng alias BDD10 theo helper và SHA đã xác minh của adapter; giữ class gốc, class ID detector và identity weights trong response |
| Hậu xử lý cũ gộp xe, loại box khác lớp và mặc định bỏ vật nhỏ | Luồng inference mặc định giữ output sau NMS của detector; không gọi heuristic gộp xe. Chỉ lọc diện tích khi cấu hình rõ `min_box_area`; giữ tọa độ và confidence gốc |
| JSON sai tham số bị nuốt lỗi; multipart/JSON xử lý khác nhau; ảnh hỏng trả 500 | Hai dạng request dùng cùng validation; tham số sai trả 422, ảnh hỏng trả 400, chưa gọi model |
| Tên `sample_bbox.pt` hoặc model trong thư mục `Sam` bị nhận nhầm là SAM | Kiểm basename và tag model thay vì tìm chuỗi con trên toàn đường dẫn; task thật vẫn được kiểm sau khi load |
| Task bị gỡ trả 500 khi preload và model sai task còn trong cache | Giữ HTTP 410/422 đúng loại lỗi; chỉ cache detector sau khi kiểm task |
| A/B loại box khác lớp khi chồng nhau; JSON bỏ qua task A/B | Fusion chỉ khử box cùng label ID; task và guideline của cả hai model được kiểm trước inference |
| Thiếu frozen artifact gây exception/HTTP 500 khó chẩn đoán | API trả 503 kèm `ARTIFACT_UNAVAILABLE`; không tự chuyển baseline hoặc bỏ kiểm tra hash |

Đã có 26 ca regression bổ sung trong `tests/contract/test_audit_regressions.py`, gồm các tình huống lỗi và đối chứng hợp lệ. Giữ các kiểm tra cũ về No-GT, matching, leakage và exporter. So sánh API tiếp tục kiểm request/response, bỏ qua mô tả tài liệu khi đối chiếu vì mô tả đã được sửa cho BBox.

Response `/predict` bổ sung `model_identity`, `inference_config`, và trong từng shape có `raw_confidence`, `class_original`, `detector_class_id`. `confidence` dạng phần trăm vẫn giữ để tương thích UI. Response này **chưa phải S1 hoàn chỉnh**: P1 còn phải lấy pre-NMS count và tạo adapter S1 đúng schema/hash/run/round. Không dùng file prediction tải từ widget như S1 nếu chưa chuyển đổi và validate.

## Kết quả kiểm chứng

- Bộ rộng: **184 passed, 11 failed, 1 skipped, 39 subtests passed** — [JUnit sau sửa](audit_all_tests_after.xml). So với [trước sửa](audit_all_tests.xml), tập 11 test lỗi cũ không đổi; không có ca cũ đang đạt chuyển sang lỗi. Toàn bộ 26 ca regression mới đạt.
- Validator S1–S4 đạt trên 20 ảnh giả lập; score vẫn `not_run`/null, không sinh số liệu mô hình.
- Mô phỏng widget BBox đạt preview/cancel, chặn thay đổi chưa lưu/snapshot cũ, PATCH create, bảo toàn annotation/tracks/tags và undo qua reload.
- Build parity, JS hiện tại và `git diff --check` đạt. Thêm dependency trực tiếp `pydantic>=2,<3` cho validation mới; chưa cài sạch environment.
- 101 hash của data/weights/artifacts/releases và core nghiên cứu cần giữ không đổi; không đổi matcher, công thức PAL hoặc hash guard.

## Các lỗi/đầu vào chưa giải quyết

11 test chưa đạt thuộc ba nhóm:

1. Một test upload ZIP không có ảnh BDD đầu vào trong checkout D.
2. Chín test phụ thuộc weights `bdd10_best.pt`/`yolo11n.pt` hoặc bundle R2 chưa đủ artifact tại checkout D.
3. Test RC kiểm snapshot cũ: thiếu weights và có hash source/config/bundle không khớp. Code/bundle đã refactor không thể được xác nhận bằng manifest của bản cũ. Không sửa manifest/hash để che khác biệt; P5 cần tạo RC mới khi đủ kết quả nghiệm thu.

Đã tìm thấy `E:/tool_auto_labeling_cvat/weights/bdd10_best.pt`, SHA256 `47a879aff374b22093da1744812f15b8b586e3b15b7a9b52a099f4c7d1e43ac0`. Đúng hash xác nhận đúng checkpoint cũ; chưa xác minh được dữ liệu train/chọn checkpoint. File chưa được tự đưa vào pipeline thí nghiệm mới.

## Trạng thái để bắt đầu kế hoạch

Nền API BBox, validation, bảo toàn dữ liệu CVAT và hợp đồng/fixture S1–S4 đã qua kiểm tra nêu trên. Chưa nghiệm thu live CVAT hoặc đo accuracy detector thật.

**Bước 0 vẫn chưa qua:** chưa thấy provenance, groups, split manifest mới, test lock hoặc leakage report trong các đường dẫn kế hoạch quy định. P4 cần chốt nhóm/split và leakage; P1 xác minh checkpoint. Theo kế hoạch, đây là cổng trước thí nghiệm, không kết luận checkpoint bị leakage khi chưa có bằng chứng.

Các module `m31_core/pal/{prenms,lius,selector}.py`, CLI `pal_select.py` và `pal_al_loop.py` chưa có. Sau cổng dữ liệu: P1 làm pre-NMS/embedding và S1/S4; P3 làm PAL core/S2; P2 tích hợp vòng AL và baselines; P5 kiểm calibration, quality/effort và B_full theo matcher đã chốt. Không thay đổi phân công, công thức hay lịch trong bản kế hoạch gốc.

Khởi động lại server để nạp code Python mới. Các yêu cầu đủ điều kiện nghiên cứu, kết quả PAL và nghiệm thu live được báo riêng với kiểm tra code.
