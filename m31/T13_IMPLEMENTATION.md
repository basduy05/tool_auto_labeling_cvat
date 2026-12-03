# T-13 — Estimator CPU và lựa chọn trên Tune

Người thực hiện: Hoàng Nhật Anh. Reviewer theo WBS: Phạm Mạnh Hùng. Trạng thái: **đã triển khai và chạy thử; chờ review T-04/T-13, chưa nghiệm thu hoặc phát hành chính thức**.

## Phạm vi và dữ liệu

T-13 theo WBS R2.1: đặc trưng No-GT ở mức box/ảnh; classifier TP-vs-FP; regressor `B_full` và `N_GT_supported`; học MetaTrain, chọn trên Tune, giữ B1 khi ML không đạt tiêu chí. Không thực hiện conformal T-14 hoặc tích hợp widget/CVAT T-15.

Đầu vào là manifest/split T-02, frozen prelabels/selection T-03, T-04 `m31.t04.normalized.v1` và B0/B1 T-09. Bộ fit có **996 ảnh, 14.201 box được gán nhãn (11.515 TP, 2.686 FP)**. Bốn ảnh MetaTrain có GT sai hình học bị loại với lý do trong `reports/m31_t13/data_checks.json`. Tune giữ đủ **400 ảnh, 5.684 box (4.666 TP, 1.018 FP)**. Calib/Test/Pilot không được fit hoặc dùng để chọn.

Nhãn classifier lấy từ `detection_iou50.prediction_outcomes`, ghép theo vị trí box trong cache đã kiểm tra hash, giữ `box_id` để truy vết. Không dùng operational `counts.TP`: matcher công sửa có ngưỡng giữ 0,75 còn detection TP dùng đúng lớp tại IoU 0,50. Các trường GT/target chỉ ở loader offline; không đưa vào extractor hoặc API inference.

## Đặc trưng và mô hình

- `m31_core/features.py`: 43 đặc trưng box và 48 đặc trưng ảnh từ confidence, xyxy chuẩn hóa, lớp dự đoán, geometry AutoQC, thống kê prediction và weather/scene/timeofday. ID, hash, split, đường dẫn và target không là feature.
- Schema có thứ tự, ý nghĩa, missing policy và hash. Missing categorical dùng bit unknown; tập rỗng có aggregate 0. Không học imputation từ Tune. Scaler trong pipeline chỉ fit trên MetaTrain.
- `configs/t13_v1.json` lưu seed 42, hai candidate CPU giới hạn: LogisticRegression + Ridge và ExtraTreesClassifier + ExtraTreesRegressor. Đây là lựa chọn triển khai, không phải danh sách model bắt buộc của WBS.
- `tools/m31_t13/dataset.py` kiểm tra ID/hash/checkpoint/scope, cách nối nhãn, scene separation, target formula và cờ loại khỏi fit. `eligible_for_fit` chỉ lọc MetaTrain; không dùng cờ này để làm mất 400 ảnh Tune.

## So sánh cùng đơn vị và tiêu chí chọn

Proxy effort của T-09 không phải số thao tác `B_full`. Vì vậy giữ B0/B1 nguyên bản để đo score TP/FP, đồng thời thêm **B0_readout/B1_readout** là baseline dẫn xuất có supervised Ridge readout, fit chỉ trên MetaTrain, để chuyển tín hiệu sang hai target cùng đơn vị.

B0_readout nhận proxy burden và số prediction trong scope. B1_readout nhận thêm cờ metadata hợp lệ/ngữ cảnh khó. Cả hai dùng StandardScaler + Ridge(alpha=1). Chúng không phải phép đo hiệu năng nguyên bản của heuristic, cũng không phải conformal hoặc hiệu chuẩn xác suất box.

`experiment_plan.json` được ghi trước khi fit/đọc kết quả Tune. Candidate phải giảm MAE `B_full` so với cả hai readout, không tăng MAE `N_GT_supported` so với readout tốt hơn, và không tăng Brier so với score B0/B1 tốt hơn. Xếp hạng MAE burden, MAE count, Brier, candidate ID. Đây là tiêu chí kỹ thuật đã ghi trước lần chạy, không phải tiêu chí WBS định sẵn.

| Candidate | MAE B_full | Spearman B_full | MAE N_GT_supported | Spearman N_GT_supported | Brier box |
|---|---:|---:|---:|---:|---:|
| B0_readout | 3,6018 | 0,8097 | 3,5354 | 0,8757 | 0,1908 |
| B1_readout | 3,5679 | 0,8074 | 3,5476 | 0,8746 | 0,1921 |
| linear_cpu | **3,5445** | 0,8025 | **3,3740** | 0,8736 | **0,1152** |
| extra_trees_cpu | 3,6294 | 0,8011 | 3,5398 | 0,8696 | 0,1186 |

Lần chạy chọn `linear_cpu`, `model_mode=ml`. MAE burden chỉ giảm khoảng **0,66% so B1_readout**, chưa có kiểm chứng ý nghĩa thống kê. Spearman thấp hơn baseline, nên không kết luận ML tốt hơn ở mọi mặt. AUROC box của linear là 0,8328 so B0 0,8234. Đây là kết quả Tune trên targets hiện tại, không phải Test, thời gian tiết kiệm hoặc chất lượng sau QC. Lớp `train` không có box dự đoán trong Tune nên metric lớp đó là N/A.

## Runtime và tính toàn vẹn

`artifacts/m31_t13/estimator.pkl` chứa model đã fit, baseline readouts và định danh detector/schema. `feature_schema.json` và `artifact_manifest.json` cho phép kiểm tra hash, dependency/Python versions và source features trước khi nạp artifact cục bộ đáng tin. Hash không biến pickle không đáng tin thành an toàn.

`m31_core/ml_estimator.py` cùng wrapper `estimate_and_route(..., estimator=...)` dùng lại extractor và safety guards B1. Detector/config/rules khác bản fit thì Manual với lý do; zero-box/missing metadata/input lỗi không được đi Full. Score ghi `ml_uncalibrated`, interval null, QC bật; không xóa hoặc submit raw. Ngưỡng router hiện kế thừa draft T-09, chưa tune riêng hoặc khóa policy T-14.

CLI có opt-in `--estimator`; không cho trộn với `--baseline`. Đường HTTP `/m31/audit` hiện vẫn mặc định B0/B1; nối artifact vào backend triển khai/widget là công việc tích hợp sau, chưa được tuyên bố hoàn thành ở T-13. Các regression API T-09 vẫn đạt.

## Chạy lại

Đứng tại repo. Dùng môi trường đã có dependency, hoặc cài `requirements-t13.txt`; cài sạch trên máy khác chưa được chứng nhận. Thay đường dẫn T-04 nếu bạn chuyển thư mục.

```powershell
python -B -m tools.m31_t13.train --predictions reports/m31_t03/prelabels.jsonl --manifest data/manifest.jsonl --targets "C:/Users/Laptop/Documents/Codex/2026-12-02/new-chat/outputs/T04_TiepNhan_20261203_101630/received/data/processed/targets.jsonl" --selection reports/m31_t03/selection.json --regression "C:/Users/Laptop/Documents/Codex/2026-12-02/new-chat/outputs/T04_TiepNhan_20261203_101630/received/reports/evaluator_regression.json"
python -B -m tools.m31_t13.checks
python -B -m m31_core.cli audit-cache --predictions reports/m31_t03/prelabels.jsonl --manifest data/manifest.jsonl --splits Tune --estimator artifacts/m31_t13/estimator.pkl --out reports/m31_t13/selected_tune_audit.jsonl
```

Lệnh train từ chối dùng lại cùng output directory nếu experiment plan hoặc hash dữ liệu thay đổi; dùng version/output directory mới. Giữ artifact cũ khi cần đối chiếu. Không mở thêm candidate sau khi xem Tune rồi âm thầm ghi đè quyết định ban đầu.

## Bằng chứng và phần còn chờ

`reports/m31_t13/test_results.json`: **41/41** tests đạt, gồm 12 T-13, 23 T-09, 6 regression T-05. Một test T-05 cần yolo11n.pt chưa chạy. `runtime_smoke.json`: 400 ảnh, schema/raw/parity checks đạt; Full 4, Hybrid 345, Manual 51. Các số route là hành vi của policy, không phải thành tích chất lượng.

T-04 vẫn chưa có 20 xác nhận review của người. Bốn ca Tune cần phân xử lớp/taxonomy, trong đó ảnh 04 và 15 nghi nhãn GT khác nội dung hình ảnh. Chưa sửa GT hoặc loại các ảnh này khỏi Tune. Khi target/threshold thay đổi, cần version/hash mới và huấn luyện/so sánh lại theo kế hoạch; không tái dùng kết quả hiện tại như đã qua nghiệm thu.

Nguồn kỹ thuật: [scikit-learn 1.5.2, data leakage và preprocessing](https://scikit-learn.org/1.5/common_pitfalls.html), [ExtraTreesRegressor](https://scikit-learn.org/1.5/modules/generated/sklearn.ensemble.ExtraTreesRegressor.html). Các số trong bảng lấy từ `tune_comparison.csv` thực chạy.

## Bổ sung v2 — bản sửa GT cục bộ ngày 03/12/2026

Các số và trạng thái review 0/20 ở phần trên mô tả snapshot v1. Sau đó nhận đủ 20 bản khai rà, trong đó bốn ca yêu cầu sửa lớp. Đã chạy local candidate v2, chờ Hùng xác nhận GT và review T-13; không phải T-04 chính thức.

Mã `tools/m31_t13/review_revision.py` xác minh GT gốc, sửa đúng một category mỗi ảnh, giữ geometry/attributes/order, tái hiện bốn target cũ và sinh bốn target mới. 1.996 dòng khác kế thừa nguyên byte. Tạo manifest dẫn xuất có path/hash GT mới; manifest T-02 gốc không đổi. Báo cáo incremental ghi đúng phạm vi, không tái sử dụng chứng nhận kiểm 2.000 GT như lần chạy mới.

Ảnh 04/08/09/15: B_full máy cũ 6/27/29/31 → mới 5/26/28/30. Số người đếm mới còn null, không tự chuyển kết quả matcher thành xác nhận người. Fit vẫn 996 ảnh; Tune đủ 400, 4.670 TP/1.014 FP. Seed/candidates/hyperparameters/selection gates giữ nguyên; model được chọn và readouts có cùng fitted-parameter hash với v1. Không có Calib/Test/Pilot selection.

V2 chọn `linear_cpu`. MAE B_full 3.539464, MAE N_GT 3.373952, Spearman B_full 0.802276; MAE burden thấp hơn B1_readout 0.78% trên cùng nhãn v2, chưa kiểm chứng ý nghĩa thống kê. Không diễn giải khác biệt metric v1/v2 là cải thiện model vì nhãn Tune đã đổi.

45/45 tests đạt và 400 Tune audit qua schema/hash/raw/parity; routes Full 4/Hybrid 345/Manual 51. Xem `reports/m31_t13_v2/T13_V2_BAO_CAO.html`, `revision_summary.json`, `revision_integrity_checks.json`, `review_reconciliation.json`. Artifact ở `artifacts/m31_t13_v2/`; v1 giữ nguyên. Wrapper ghi rõ bước sửa metadata review của fitter v1, cập nhật artifact hash, xác minh fitted models không đổi.

Khi Hùng trả GT khác bản cục bộ, tạo version/output mới và chạy lại. Chưa T-14, chưa HTTP ML/widget T-15, chưa release/Done hoặc push.

## Bổ sung v3 — nhận T-04 v2 của Hùng

Đã nhận `T04_v2_20261203.zip`; decisions ghi Hùng chấp nhận bốn sửa lớp. Primary hashes và GT đều xác minh; 2.000 rows tương đương local candidate v2 ngoài bốn GT paths. 1.996 rows không liên quan giữ nguyên. Tái tính bốn target, khớp T-05; upstream báo kiểm 2.000 ảnh, phần này được ghi là bằng chứng upstream, không phải lần kiểm GT gốc toàn bộ độc lập.

`tools/m31_t13/upstream_revision.py` tiếp nhận và chuyển schema regression qua adapter có pin hash; không sửa file gói nhận được. Chạy T-13 v3 trên exact upstream targets/manifest, seed/hyperparameters/gates không đổi. Chọn linear_cpu; metrics/predictions/model parameters khớp v2. Model ở `artifacts/m31_t13_v3/`, reports ở `reports/m31_t13_v3/`. 45 tests + hai kiểm tra tiếp nhận sai hash/path traversal đạt; audit 400 Tune đạt. V1/v2 giữ nguyên.

Đã có xác nhận sửa GT trong gói T-04, còn chờ review T-13 của Hùng; chưa Done/T-14/push. Số công sửa mới là máy tính, không tự tạo số người đếm mới. Nguồn phụ upstream source_archive_sha256 chưa có tên archive nguồn để kiểm, nhưng ZIP nhận và toàn bộ hash dữ liệu chính được kiểm riêng. Xem `reports/m31_t13_v3/T13_BAO_CAO_T04_V2.html` và `receipt_validation.json`.

## Bổ sung quyết định matcher/taxonomy 03/12/2026

Hoàng Nhật Anh xác nhận giữ primary 0.50/0.75 và bốn GT Tune của T-04 v2;
đèn tín hiệu người đi bộ thuộc `traffic light` theo quy ước dự án. Xem
`configs/t04_matching_decision_20261203.json` và phần bổ sung trong spec.
Matcher R2 bốn lượt 0.10/0.50 là hàm đối chiếu offline riêng, không thay
targets hoặc kết quả fit/calibration. Artifact hiện tại giữ nguyên bytes/hash.
Bốn số công sau sửa vẫn cần người rà xác nhận; review estimator/policy
không được tự coi là hoàn tất. Chỉ tạo phiên bản targets và chạy lại các bước
bị ảnh hưởng nếu kết quả rà thực sự làm đổi GT/targets/predictor.
