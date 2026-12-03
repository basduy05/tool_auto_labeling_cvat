# T-09 — Baseline B0/B1 và router heuristic

Người thực hiện: Hoàng Nhật Anh. Người review theo WBS: Phạm Mạnh Hùng.

Phạm vi: T-09 trong kế hoạch R2.1, sheet `2_WBS_Chi_Tiet`, dòng 13. Mã đã được triển khai và kiểm tra chức năng; chưa tự đánh dấu Done hoặc coi review của Hùng đã hoàn tất.

## Hành vi theo kế hoạch

- `m31_core/baselines.py`: B0 lấy trung bình confidence của các box trong scope. B1 kết hợp confidence, AutoQC và metadata.
- `m31_core/router_rules.py`: chỉ ba route `Full-assisted`, `Hybrid-assisted`, `Manual`. QC là cờ riêng và luôn bật ở T-09.
- Zero-box, không có box trong scope, metadata thiếu/undefined/ngoài taxonomy hoặc input prediction không hợp lệ chuyển Manual. Box có input đáng ngờ không được đề xuất xóa tự động.
- Box vùng xám và box bị cảnh báo hình học giữ ở `review`. Box confidence thấp chỉ là `drop_candidate`. Raw cache không bị sửa; XML là bản preview, không có thao tác import/submit/đánh dấu CVAT hoàn tất.
- `configs/rules_v1.json` có version, nguồn quy tắc và SHA-256 cấu hình trong từng output. `score_kind=heuristic`, `interval=null`, `interval_status=uncalibrated`.
- GT bị từ chối cả ở trường lồng nhau/metadata, kể cả giá trị null. Manifest T-02 được đọc bằng whitelist ID, hash, split và ba attribute; không mở đường dẫn GT.

## Điều kế hoạch chưa quy định và lựa chọn triển khai

WBS không có công thức số hoặc trọng số cụ thể cho B1, cũng chưa chốt ngưỡng router. Vì vậy cấu hình có trạng thái `draft_uncalibrated_pending_tune_and_review`; không tuyên bố đã được tối ưu hoặc phê duyệt.

- Ngưỡng `keep=0.70`, `drop=0.30`, mean cho Full `0.80` kế thừa scaffold T-05. Chúng là ngưỡng vận hành thử, không phải xác suất TP/FP. Không dùng ngưỡng 0.90 để gọi heuristic là xác suất.
- B1 dùng `min(confidence, geometry_health/100)` làm điểm từng box, sau đó lấy mean trong scope. Đây là phép kết hợp heuristic được chọn khi triển khai, không phải công thức chính thức trong slide/WBS. Không fit trọng số, không gắn P(TP).
- Health geometry dùng các luật/penalty rectangle của `server.py::audit_annotations`. Health chỉ là một feature; không chứng minh nhãn đúng hoặc ảnh không bỏ sót.
- Box nhỏ `<20px`, overlap `IoU>0.65` lấy từ slide 09; box chạm biên được gắn cờ theo tọa độ biên chính xác. Không đặt thêm ngưỡng tỷ lệ hình dạng vì kế hoạch chưa cho giá trị.
- B1 không cho Full trong ngữ cảnh night/dawn-dusk/rainy/foggy/snowy. Đây là context gate bảo thủ cần review trên Tune, không phải OOD detector đã được chứng minh. B0 chỉ dùng confidence để giữ vai trò đối chứng; quy tắc thiếu metadata vẫn áp dụng cho cả B0/B1.
- `expected_edit_burden=sum(1-score)` và `estimated_n_gt_supported=số box trong scope` vẫn chỉ là proxy khởi đầu từ scaffold T-05, không phải target hình học T-04, số vật thể thật, thời gian hay lợi ích đã đo. Chúng không được dùng để tuyên bố Edit Gain, MAE hoặc lựa chọn kinh tế tối ưu. Giá trị không tính được trả null thay vì tự điền 0.

## Dùng chung API và CLI

API JSON `POST /m31/audit` nhận `image_metadata` và tùy chọn `baseline=B0|B1`; metadata được chuyển thật vào cùng core. ID/kích thước request phải khớp prediction. GT trả HTTP 400; envelope sai trả HTTP 422. Với multipart, `image_metadata` là JSON string; không có metadata thì Manual. Không cần tải weights khi audit cache.

```powershell
cd D:\tool_auto_labeling_cvat
py -3.13 -B -m m31_core.cli audit-cache --predictions reports/m31_t03/prelabels.jsonl --manifest data/manifest.jsonl --baseline B1 --out reports/m31_t09/b1_audit.jsonl
py -3.13 -B -m tools.m31_t09.smoke_t09 --predictions reports/m31_t03/prelabels.jsonl --manifest data/manifest.jsonl --selection reports/m31_t03/selection.json --out-dir reports/m31_t09
py -3.13 -B -m unittest discover -s tests -p "test_t09_*.py" -v
```

Khi cung cấp manifest, lệnh phát triển T-09 chỉ nhận MetaTrain/Tune (mặc định cả hai). Calib/Test/Pilot được giữ ngoài smoke và không dùng để chỉnh policy. Metadata/hash không khớp thì Manual, không đoán metadata.

`--export-xml` tạo preview: Manual có canvas rỗng, Hybrid giữ keep/review và bỏ drop_candidate khỏi bản preview. Có thể dựng lại toàn bộ box từ raw cache với `build_cvat_xml(..., include_drop_candidates=True)`. `--export-coco` vẫn là export raw như đường cũ, không phải áp dụng route. Chưa có undo tương tác trên UI; đó là việc T-06/T-10.

Schema output cho phép null ở hai trường effort/count khi chưa có ước lượng hợp lệ. Consumer cần hiển thị “chưa có ước lượng”, không diễn giải null thành 0. Output đã có thêm hash rules trong artifact_versions.

## Bằng chứng và giới hạn

`tests/test_t09_rules.py`: fixture tổng hợp cho đủ route/QC, gray box, raw preservation, GT guard, metadata/hash, input không hợp lệ, ngưỡng và CLI không đọc holdout. Fixture không phải số đo thực nghiệm.

`tests/test_t09_api.py`: TestClient kiểm tra API gọi cùng core, metadata ảnh hưởng route, lỗi request và đối chiếu health rectangle với AutoCVAT hiện có. Không phải luồng CVAT sống.

`reports/m31_t09/smoke_report.json`: thống kê thực chạy trên cache, hash đầu vào/code/config, số ảnh theo split và route. Đây là kiểm tra chức năng, không chứng minh B1 tốt hơn B0 hoặc tiết kiệm thời gian. Chưa dùng targets T-04, chưa fit T-13, chưa C90 T-14, chưa Test/Pilot, chưa xác nhận UI integrated.

Review của Hùng và quyết định giữ/chỉnh policy vẫn còn mở. Không tự điền AUROC/MAE/time saved hoặc F1 hậu QC khi chưa có phép đo tương ứng.
