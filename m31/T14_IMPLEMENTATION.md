# T-14: Conformal cố định và policy

T-14 của Hoàng Nhật Anh, Phạm Mạnh Hùng review. Hợp đồng:
`2_WBS_Chi_Tiet!A18:Q18` trong kế hoạch M31 R2.1. Đầu vào trực tiếp T-13.

## Chức năng đã triển khai

- `m31_core/conformal.py`: residual tuyệt đối, thứ hạng chính xác
  `ceil((n+1)*0.90)`, một q toàn cục, khoảng `[max(0,Bhat-q),Bhat+q]`.
- `m31_core/release.py`: đọc release có checksum và source/version pins,
  gọi predictor T-13 không sửa feature/model, thêm interval và policy guard.
  Đây là consumer opt-in trong core, chưa nối API/CLI/widget sản phẩm.
- `tools/m31_t14/dataset.py`: join offline Calib/Tune, kiểm hash, split, scene,
  target policy, operation formula, detector/config, metadata và class scope.
  Chỉ kiểm identity của Test/Pilot. Không dùng target Test để lựa chọn.
- `tools/m31_t14/run.py`: chạy plan đã ghi trước, tạo ba artifact và evidence.
- `tools/m31_t14/refresh_runtime.py`: tạo revision cho sửa guard đầu vào lỗi,
  giữ nguyên byte calibration/policy/model; replay toàn bộ Tune so với parent.
- `tools/m31_t14/checks.py`, `tests/test_t14.py`: kiểm toán học, leakage,
  malformed/missing/empty/unsupported, GT refusal, mismatch, raw/QC và hồi quy.

## Plan và cách chọn policy

Plan nằm ở `configs/t14_v1_plan.json`, được ghi trước lần chạy Calib/Tune T-14.
Đây không phải nghiên cứu mù mới: Tune đã được dùng chọn estimator tại T-13.
Các tham số sau là lựa chọn triển khai, không phải hằng số WBS quy định:

- Mặc định cần 300 Calib cho candidate có interval. WBS n>=300 là mục tiêu;
  việc trả uncalibrated khi chưa đạt là chính sách release bảo thủ của lần này.
- Giữ nguyên toàn bộ confidence/geometry/metadata thresholds của T-13/T-09
  để không làm thay đổi feature schema. Box thresholds .70/.30/.80 được
  đánh giá nguyên trạng, không refit hay thay threshold theo Calib.
- Thử `Manual toàn bộ` và ba tỷ lệ .50/.75/1.00. Chỉ giữ route assisted cũ
  nếu `Bhat+q <= tỷ_lệ * Nhat`; mọi Manual từ guard T-13 vẫn Manual.
- Chọn trên 400 Tune bằng tổng `N_GT_supported - B_full` ở ảnh assisted,
  Manual=0. Khi hòa chọn ít ảnh assisted hơn, rồi tỷ lệ nhỏ hơn.

Đây là proxy công thao tác cho **prelabels nguyên bản chưa lọc**. Nó chưa đo
QC cost, thao tác áp dụng box decisions, thời gian hoặc hiệu quả người dùng.
Nhat là point estimate, chưa có khoảng hiệu chỉnh cho công vẽ tay. Không gọi
router này là learned Learning-to-Defer. Không suy tiết kiệm thời gian từ proxy.

## Dữ liệu và an toàn

Giữ 35 Calib metadata thiếu/undefined: feature schema hiện có bit unknown.
Không loại theo route Manual hoặc residual. Metadata thiếu vẫn khiến route
runtime là Manual. Calib domain là normalized BDD10 cùng detector/config
đã khóa. Bốn MetaTrain lỗi hình học vẫn ở ngoài fit T-13.

Không fit model nào trong T-14. Online chỉ nhận prelabels/metadata; GT chỉ
được đọc bởi công cụ offline. Raw boxes giữ nguyên, QC luôn true. Input lỗi,
khác detector/scope, q không tương thích hoặc thiếu calibration không được
promote thành assisted. Artifact checksum/source mismatch làm loader từ chối;
caller T-15 phải bắt lỗi và dùng Manual, không âm thầm nạp q cũ.

`interval_status=calibrated` nói về B_full. `score_kind=ml_uncalibrated` của
classifier box không đổi. Nominal 90% là coverage biên dưới giả định dữ liệu
phù hợp/exchangeability, không là bảo đảm từng ảnh, slice hoặc OOD. Đánh giá
coverage/width độc lập thuộc T-16 sau khi T-15 khóa RC.

## Trạng thái và phiên bản

Candidate gốc: `artifacts/m31_t14_v1`. Candidate dùng hiện tại:
`artifacts/m31_t14_v1_r1`. r1 sửa guard xử lý `boxes=None` thành Manual.
Calibration/policy/model giữ nguyên byte; không tính lại q, không chọn lại
policy. Snapshot source gốc và manifest parent được giữ để truy vết.

Ba file chính trong candidate: `calibration.json`, `policy.json`,
`release_manifest.json`. File JSONL/CSV và audit đi kèm là bằng chứng offline.
Nested `thresholds` giữ nguyên config T-09 draft để bảo toàn feature identity;
policy T-14 cấp ngoài là `frozen_candidate`, có policy_id/plan/hash riêng.

`candidate_pending_T13_and_T14_peer_review`: đã chạy kỹ thuật, chưa tự ghi
Hùng đã review estimator/policy. Nếu review đổi predictor/targets/matching
hoặc detector thì tạo experiment/version mới và chạy lại calibration phù hợp.
Không sửa status, q hoặc hash thủ công trong artifact đã xuất.

## Lệnh và bàn giao

Lệnh thực tế nằm trong `reports/m31_t14_v1/RUN_COMMANDS.txt` sau khi kiểm thử.
Các thư mục output mới phải chưa tồn tại. Cần inputs T-04 v2 và T-03 đúng
hash trong T-13 selection, Python 3.13 và dependencies `requirements-t13.txt`.

Ví dụ consumer core đã tồn tại:

```python
from m31_core.release import load_release

release = load_release(
    'artifacts/m31_t14_v1_r1/release_manifest.json',
    'artifacts/m31_t13_v3/estimator.pkl',
)
output = release.audit(prediction, image_metadata=metadata)
```

T-15 (Duy) nối consumer cùng core vào API/CLI/widget và kiểm
CVAT preview/apply/undo/round-trip. Chưa có cờ `--release` trong
`m31_core.cli`; không công bố endpoint/cờ chưa triển khai. T-16 (Hùng) chạy
Test độc lập và chuẩn bị Pilot; T-24 (Anh) tổng hợp regression release.

## Bổ sung quyết định matcher/taxonomy 03/12/2026

Hoàng Nhật Anh xác nhận giữ primary 0.50/0.75 và bốn GT Tune của T-04 v2;
đèn tín hiệu người đi bộ thuộc `traffic light` theo quy ước dự án. Xem
`configs/t04_matching_decision_20261203.json` và phần bổ sung trong spec.
Matcher R2 bốn lượt 0.10/0.50 là hàm đối chiếu offline riêng, không thay
targets hoặc kết quả fit/calibration. Artifact hiện tại giữ nguyên bytes/hash.
Bốn số công sau sửa vẫn cần người rà xác nhận; review estimator/policy
không được tự coi là hoàn tất. Chỉ tạo phiên bản targets và chạy lại các bước
bị ảnh hưởng nếu kết quả rà thực sự làm đổi GT/targets/predictor.
