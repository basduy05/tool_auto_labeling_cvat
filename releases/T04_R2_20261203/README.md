# Bàn giao T04 theo R2 ngày 03/12/2026

Dùng targets.jsonl trong thư mục này cho các bước tiếp theo. T04_v2_20261203 là bản đối chiếu trước khi nhóm thống nhất áp dụng R2. Manifest hiện hành tiếp tục tham chiếu bốn file GT đã sửa trong thư mục v2.

## Những gì đã làm

1. Sửa matcher của T04. Chương trình ghép khung AI với khung đáp án theo bốn lượt. Từ IoU 0,5 trở lên, ưu tiên cùng lớp (giữ), rồi khác lớp (đổi nhãn). Từ 0,1 đến dưới 0,5, ưu tiên cùng lớp (sửa khung), rồi khác lớp (sửa khung và đổi nhãn). Mỗi khung chỉ được dùng một lần. Khung dự đoán dư tính xóa, đáp án thiếu tính thêm. Quy tắc loại vùng bỏ qua giữ ngưỡng bao phủ 0,5.
2. Chạy scripts/build_t04_targets.py bằng Python trên 2.000 ảnh với cache dự đoán T03 và manifest đã sửa bốn GT. Kiểm tra từng mã ảnh, mã băm GT, chỉ số từng khung và kết quả đánh giá phát hiện so với v2. Tổng thao tác theo quy tắc mới là 16.569, trước đây là 27.170. Mô hình phát hiện và ảnh đầu vào giống nhau ở cả hai lần.
3. Sửa scripts/check_t02_manifest.py để đọc data/pilot_manifest.jsonl và hỗ trợ thư mục dữ liệu cũ. Chạy lại kiểm tra tách tập và bộ test matcher.
4. Tạo lại 20 ảnh minh họa trong reports/t04_review_images và bảng reports/targets_review.csv. Các cột v1 và v2 là lịch sử. Người rà xem khung GT bên trái và khung AI bên phải, đếm thêm, xóa, đổi nhãn, sửa khung mỗi việc một điểm. Sửa cả khung lẫn nhãn tính hai điểm. Ghi tổng vào human_count_R2 và tên vào reviewer_R2. Nếu khác máy, ghi mã khung và lý do vào notes_R2. Hùng đã duyệt bốn thay đổi nhãn của v2. Riêng ảnh c1504278-565f9d8f, lớp đang dùng là traffic light. Cần người phụ trách GT ghi rõ quy ước đối với đèn người đi bộ.
5. Chạy T13 từ commit 3a89e6447a3bfb30092dda6ca6eeafb8baa4eed6 của Nhật Anh trong một checkout riêng. Áp dụng t13_r2_loader.patch để kiểm tra đúng ngưỡng R2. Giữ nguyên seed, danh sách mô hình, siêu tham số và quy tắc chọn. Dùng 996 ảnh để huấn luyện, 400 ảnh Tune để so sánh mô hình. Bốn ảnh MetaTrain bị loại theo cờ chất lượng. Mô hình được chọn là linear_cpu, sai số tuyệt đối trung bình 3,18 thao tác/ảnh trên Tune.

## Tái lập T13

Trong checkout T13 tại commit trên, áp dụng patch bằng git apply. Trỏ biến PowerShell $r tới đường dẫn tuyệt đối của thư mục bàn giao này. Dùng thư mục đầu ra mới cho mỗi lần chạy.

~~~powershell
python -m tools.m31_t13.train --predictions reports/m31_t03/prelabels.jsonl --selection reports/m31_t03/selection.json --manifest "$r/manifest.jsonl" --targets "$r/targets.jsonl" --config "$r/t13_config.json" --regression "$r/t13_input_receipt.json" --out-dir reports/r2_repeat --artifact-dir artifacts/r2_repeat
python -m tools.m31_t13.checks --reports reports/r2_repeat --artifact artifacts/r2_repeat/estimator.pkl --manifest "$r/manifest.jsonl"
~~~

Bản ghi đầu vào lúc huấn luyện nằm ở t13_input_receipt.json. evaluator_regression.json bổ sung trạng thái sau khi chạy. Phiên bản thư viện và mã băm mô hình có trong t13_model/artifact_manifest.json. Khi nhập nhánh này vào main, dùng Squash and merge để commit ZIP cũ không đi vào lịch sử main.

Kiểm tra hoàn tất: 22 ca kiểm thử T04 đạt. Bộ kiểm tra T13/T09/T05 chạy 45 ca, tất cả đạt. Một ca ngoài bộ này cần yolo11n.pt. Đã kiểm tra mô hình khi nạp lại trên cả 400 ảnh Tune. Patch đi kèm cập nhật hai giá trị IoU trong dữ liệu kiểm thử T13 để phản ánh R2.

## Đối chiếu lại 20 ảnh Tune

Codex đã xem các hình đối chiếu và tính lại từ tọa độ, lớp của khung dự đoán T03 và nhãn GT đã sửa. Phép kiểm tra dùng NetworkX để ghép một-một theo bốn lượt R2, độc lập với matcher.py dùng SciPy. Số lượng từng loại thao tác khớp ở 20/20 ảnh. Tổng cộng 172 thao tác. Cột independent_check_R2 ghi kết quả kiểm tra này. Hai cột human_count_R2 và reviewer_R2 dành cho người thực sự đếm và ký.

Ảnh 15 có biểu tượng người đi bộ phát sáng trong hộp tín hiệu. Kết quả rà ảnh của Codex phù hợp với quyết định đã duyệt của Hùng cho GT 23 là traffic light. Kết luận này áp dụng cho đối tượng trong ảnh 15. Quy ước chung cho các ảnh khác cần người phụ trách GT xác nhận.

## Kết quả rà tay R2 của Phạm Mạnh Hùng

Đã nhận đủ số đếm của 20 ảnh Tune. Người rà ghi 165 thao tác, R2 tính 172. Có 17 ảnh khớp. Ảnh 04, 05 và 07 lệch lần lượt 2, 3 và 2 thao tác. Cột notes_R2 trong reports/targets_review.csv liệt kê các khung chương trình tính ở ba ảnh này. Bảng rà tay ghi tổng theo ảnh nên chưa thể xác định quyết định của người rà cho từng khung.

## Kết quả chốt sau đối chiếu từng khung

Ảnh 04 chốt 2 lần xóa. Hai khung dự đoán đều có IoU bằng 0 với tất cả khung chuẩn. Ảnh 05 chốt 8 thao tác, gồm 2 khung dư và 6 khung thiếu. Ảnh 07 chốt 4 thao tác, gồm 2 lần sửa khung cùng lớp và 2 lần thêm khung thiếu. Chi tiết từng cặp khung và IoU nằm trong R2_adjudication của evaluator_regression.json. Cột final_count_R2 ghi kết quả chốt cho cả 20 ảnh, tổng 172 thao tác. Cả ba chênh lệch ban đầu đã được xử lý.
