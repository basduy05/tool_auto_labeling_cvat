# T-04 v2 — Bàn giao cho Hoàng Nhật Anh

Ngày 03/12/2026, Phạm Mạnh Hùng duyệt bốn đề nghị đổi lớp trong tập Tune. Mỗi tệp GT mới khác bản gốc đúng một trường category. Tọa độ, thứ tự khung, cache dự đoán và danh sách chia tập được giữ theo bản trước.

| Ảnh | GT index | Lớp cũ → mới | Thao tác cũ → mới | B_full cũ → mới | Dự đoán tương ứng |
|---|---:|---|---|---:|---|
| b4e3816e-6cd8a1fe | 6 | car → traffic light | both → resize | 6 → 5 | FP → TP |
| b8a835db-a66cff4d | 0 | car → truck | relabel → TP | 27 → 26 | FP → TP |
| ba4bcdc5-06e22f87 | 30 | truck → car | relabel → TP | 29 → 28 | FP → TP |
| c1504278-565f9d8f | 23 | traffic sign → traffic light | both → resize | 31 → 30 | FP → TP |

Tổng B_full của Tune đổi từ 5260 thành 5256. Tổng bốn tập đổi từ 27174 thành 27170. Đã đối chiếu lại TP/FP/FN với bộ chấm T-05 trên đủ 2.000 ảnh dùng cùng khung GT hợp lệ. 996 ảnh MetaTrain đủ điều kiện fit, toàn bộ 400 ảnh Tune được giữ để chọn cấu hình.

Giải nén ZIP từ thư mục gốc M31 có dữ liệu T-02. Manifest mới dùng đường dẫn tương đối từ gốc đó. Đầu vào của T-13 lần chạy mới là releases/T04_v2_20261203/targets.jsonl và manifest.jsonl cùng thư mục. decisions_and_diff.json ghi hash GT cũ/mới, tọa độ và kết quả từng ca. evaluator_regression.json ghi các hash và kết quả kiểm chứng lần chạy này.

Nhật Anh đã nộp phiếu rà 20 ảnh trên phiên bản trước. Các số B_full mới là kết quả tính lại. Kết quả T-13 hiện có thuộc lần chạy trên target cũ.
