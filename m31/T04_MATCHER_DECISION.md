# Quyết định giữ matcher T-04 và đối chiếu R2

Ngày 03/12/2026, Hoàng Nhật Anh xác nhận:

1. Giữ primary `pair_iou=0.50`, `keep_iou=0.75`, giữ bốn GT Tune đã sửa
   của Hùng trong `T04_v2_20261203`.
2. Tín hiệu người đi bộ được tính vào `traffic light` theo quy ước dự án.
3. Thêm matcher R2 bốn lượt `0.10/0.50` để đối chiếu riêng, không đổi primary.

Hồ sơ có cấu trúc và hashes: `configs/t04_matching_decision_20261203.json`.
Đoạn matcher trong `m31/Phương án dự kiến.md` đã được đồng bộ với quyết định.

## Hai cách chấm

Primary là snapshot nguyên byte từ matcher Hùng gửi, lưu tại
`tools/m31_t04_compare/primary_snapshot.py`. Nó tối đa tổng IoU trong một
lượt Hungarian, lớp không ràng buộc bước ghép. IoU>=.50 mới là cặp; .75
quyết định có cần resize không. Bản snapshot chỉ phục vụ tái lập/đối chiếu,
không thay file T-04 gốc hoặc targets đã nhận.

`edit_targets_r2_four_pass()` trong `tools/m31_t04_compare/r2.py` thực hiện:

1. Cùng lớp, IoU>=.50: TP.
2. Khác lớp, IoU>=.50: relabel.
3. Cùng lớp, .10<=IoU<.50: resize.
4. Khác lớp, .10<=IoU<.50: both.

Mỗi lượt mask lớp/dải IoU trước tối ưu, ghép 1:1 và có dummy unmatched.
Một pred/GT chỉ có một disposition. Còn lại là delete/add, giữ phân loại
ignore/unsupported/invalid. Ignore dùng IoA=.50 như primary để đối chiếu
riêng phần ghép; đoạn R2 cũ chưa chỉ định cách xử lý ignore.

Không thể thay R2 bốn lượt bằng cách gọi matcher một lượt với hai ngưỡng
.10/.50: thứ tự ưu tiên cùng lớp có thể cho cặp khác dù cùng dải IoU.

## Cách dùng

```python
from tools.m31_t04_compare import Box, compare_edit_targets

result = compare_edit_targets(
    [Box('car', (0, 0, 5, 10))],
    [Box('car', (0, 0, 10, 10))],
    {'car'},
)
assert result['primary']['B_full'] == 1
assert result['r2_reference']['B_full'] == 0
```

Chạy tests:

```powershell
python -B -X utf8 -m unittest discover -s tests -p test_t04_r2_comparison.py -v
```

CLI `python -m tools.m31_t04_compare.run --help` đối chiếu 20 ảnh Tune từ
phiếu parent, lấy bốn GT mới từ T-04 v2 và 16 GT còn lại từ gói Tune200 T-02.
Mọi GT/cache/target được kiểm hash. CLI từ chối ảnh ngoài Tune, không so
Calib/Test/Pilot, không fit model hay chọn policy. Output directory phải mới.
CLI chạy trên checkout có T-13 v3 và T-14 r1 để kiểm hashes trước/sau.

## Kết quả và việc còn lại

Trên đúng 20 ảnh Tune của phiếu parent, primary tái lập đúng 20/20 targets
T-04 v2. Tổng B_full primary=261, R2=172, chênh R2-primary=-89; 18 ảnh có
B_full khác nhau. Đây là so sánh định nghĩa công bằng máy, không phải số
người đã đếm lại, không phải kết quả Test và không là căn cứ đổi sang cách
chấm cho số đẹp hơn. Quyết định giữ primary đã được đưa ra trước đối chiếu.

Chỉ còn **bốn ảnh đổi GT** cần người rà đếm lại theo primary giữ nguyên.
Các trường `human_count_v2_after_change` và người rà vẫn để trống trong
`reports/m31_t04_policy_decision_20261203/four_GT_post_change_review.csv`.
Quyết định taxonomy không tự thay thế bước review sau sửa hay peer review
estimator/policy. Không tự chép số máy vào cột đếm tay.

GT, targets, estimator T-13 và calibration/policy/release T-14 giữ nguyên
bytes/hash. Không cần chạy lại fit/calibration chỉ vì bổ sung quy ước và hàm
đối chiếu. Nếu kết quả rà bốn ảnh làm thay đổi GT/targets thì tạo version mới
và chạy lại các bước T-13/T-14 bị ảnh hưởng. Bốn MetaTrain lỗi hình học vẫn
ngoài fit theo selection T-13; không loại ảnh khó khỏi Tune.
