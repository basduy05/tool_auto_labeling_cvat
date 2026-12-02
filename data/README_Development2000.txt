M31 R2.1 | 2.000 ảnh development cho Kiên

Dùng gói này để sinh pre-label sau khi chốt một checkpoint và scope cho
T-03. Báo cáo T-02 hiện ở trạng thái exploratory, chờ xác minh nguồn
huấn luyện, validation và chọn checkpoint. Tune200 là gói dùng khi
chạy smoke và so detector.

Giải nén cả ZIP. Đường dẫn ảnh trong data/development2000_inference.jsonl
tính từ thư mục giải nén. Giữ image_id khi xuất prelabels.jsonl bằng
cùng checkpoint đã khóa. Manifest có 1.000 MetaTrain, 400 Tune, 300
Calib và 300 Test. Test dùng cho đánh giá độc lập sau khi khóa.

Gói gồm JPG và manifest inference. Nhãn chuẩn phục vụ chấm offline
được lưu ở dự án M31. Lô Pilot có manifest riêng.
