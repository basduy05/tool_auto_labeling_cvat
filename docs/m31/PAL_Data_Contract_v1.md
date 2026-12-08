# Quy ước dữ liệu PAL phiên bản 1

**Ngày chốt:** 08/12/2026. **Phạm vi:** trao đổi S1–S4 cho kế hoạch PAL đã chốt phân công. Đây là hợp đồng dữ liệu triển khai; không phải kết quả đánh giá model.

| Luồng | Phụ trách | Trách nhiệm với dữ liệu |
| --- | --- | --- |
| P1 | Nguyễn Bá Duy | Xuất S1 và S4, khai báo đúng model, mapping và phương pháp đếm pre-NMS |
| P2 | Hoàng Nhật Anh | Đọc S1/S3, quản lý tập đã gán nhãn qua từng vòng, dùng cùng cấu hình cho các phương pháp |
| P3 | Cường | Xuất S2, nối bằng ID, tổng hợp fixture; không đọc GT của pool chưa được chọn hoặc Test để tính điểm |
| P4 | Phạm Mạnh Hùng | Xuất S3 và GT riêng, kiểm nguồn, nhóm và hash; tính công sửa offline |
| P5 | Đỗ Huy Kiên | Kiểm tra hợp đồng, đọc kết quả và đánh giá offline; giữ GT khỏi S1/S2 |

## 1 Quy ước chung

- JSON và JSONL dùng UTF-8 không BOM, số thập phân dùng dấu chấm, kết thúc dòng bằng LF. Mỗi dòng JSONL là một ảnh; không có dòng rỗng, comment, NaN hoặc Infinity.
- image_id là chuỗi ổn định lấy từ nguồn ảnh, duy nhất trong một bundle. Không dùng số thứ tự dòng làm ID. box_id ổn định trong một ảnh và một cache; lọc/sắp xếp lại không được tự đánh lại ID.
- Tất cả S1/S2/S3 và danh sách ID của S4 trong một bundle phải có cùng tập image_id. Thứ tự dòng JSONL có thể khác nhau; join theo ID. Riêng hàng embedding phải đúng thứ tự image_ids của S4.
- run_id phân biệt lần chạy và phương pháp; round_id bắt đầu từ 1 cho model học tập khởi tạo. Bốn lượt chọn thêm dẫn tới model round 5. Không trộn prediction hoặc score của các model/vòng khác nhau.
- Model có detector_id và SHA256 weights. Run thật bắt buộc có hash; fixture dùng weights_sha256=null và is_fixture=true. Hash chỉ xác nhận đúng tệp, không chứng minh provenance huấn luyện.
- Tệp bổ sung bắt buộc contract_manifest.json liên kết S1–S4, config inference, thứ tự lớp và thông tin run. Đây là metadata của bundle, không phải một luồng S5.
- Trường chưa có kết quả dùng null và trạng thái/lý do. Không dùng 0, chuỗi rỗng hoặc mảng rỗng để thay cho một ước lượng chưa chạy.
- Các trường lõi trong schema là bắt buộc. extensions={} dành cho thông tin bổ sung có namespace, không chứa GT/target. Thay nghĩa hoặc kiểu dữ liệu lõi phải tạo phiên bản hợp đồng mới.

Các schema PAL ở m31/schema/pal_v1 là định dạng trao đổi mới. Không thay schema API m31.prediction.v1 hoặc m31.core_output.v1 đang có; cần adapter rõ ràng khi tích hợp.

## 2 Tọa độ và ontology

**Box:** xyxy = [xmin, ymin, xmax, ymax] trên kích thước ảnh gốc, đơn vị pixel; gốc tọa độ ở góc trên trái, x tăng sang phải và y tăng xuống dưới. Cho phép số thực. Nếu detector chạy ảnh resize/letterbox thì phải đổi ngược về ảnh gốc trước khi xuất.

Điều kiện: 0 ≤ xmin < xmax ≤ image_width và 0 ≤ ymin < ymax ≤ image_height. xmax/ymax là cạnh box nên có thể bằng chiều rộng/chiều cao ảnh. Không xuất xywh hoặc tọa độ chuẩn hóa vào trường xyxy.

Thứ tự 10 lớp lấy từ configs/m31/scope_bdd10.json:

1. pedestrian
2. rider
3. car
4. truck
5. bus
6. train
7. motorcycle
8. bicycle
9. traffic light
10. traffic sign

class_name trong S1 và GT dùng đúng các chuỗi này. Không coi class ID của detector là thứ tự trên nếu chưa xác minh mapping. Không tự ép COCO person/stop sign thành lớp BDD10. Prediction thô và mapping gốc phải được giữ riêng khi chuyển đổi.

## 3 S1 prediction

**Tệp:** predictions.jsonl. **Schema:** m31.pal.prediction.v1. Mỗi ảnh có:

| Nhóm trường | Quy định |
| --- | --- |
| image_id, image_sha256, image_width, image_height | Khớp ảnh gốc và S3 |
| run_id, round_id, detector_id, weights_sha256 | Khớp contract_manifest.json |
| is_fixture | true chỉ cho mẫu giả lập |
| pre_nms_method | exact_iou_assigned, approximate_relaxed_nms, unavailable hoặc synthetic_fixture |
| boxes | Danh sách box; ảnh không có detection dùng [] |
| extensions | {} nếu không có phần bổ sung |

Mỗi box có box_id, xyxy, class_name, conf và pre_nms_count. conf là số 0–1. pre_nms_count là số nguyên không âm; khi chưa có phép đếm thì dùng null với pre_nms_method=unavailable, không giả lập bằng số box cuối sau NMS.

exact_iou_assigned nghĩa là thực sự truy xuất ứng viên trước NMS và đếm theo config khai báo. approximate_relaxed_nms phải ghi rõ là xấp xỉ; synthetic_fixture chỉ được dùng trong fixture. Kết quả xấp xỉ không được báo là tái lập nguyên bản PAL.

Config chung của bundle ghi imgsz, conf_threshold, nms_iou, pre_nms_topk, pre_nms_assign_iou và pre_nms_same_class. Thay config/model phải tạo run/cache mới, không ghép âm thầm với kết quả cũ.

Đổi từ prediction_normalized hiện có cần mapping tường minh: confidence → conf, class_canonical → class_name, image_hash → image_sha256; giữ box_id, xyxy và provenance. Schema cũ không chứa pre_nms_count nên không được suy nó từ số lượng box sau NMS.

## 4 S2 kết quả PAL

**Tệp:** assessments.jsonl. **Schema:** m31.pal.assessment.v1. Một ảnh tương ứng đúng một bản ghi S1; boxes trong S2 có cùng tập box_id với S1.

| Trường | Ý nghĩa và miền giá trị |
| --- | --- |
| boxes[].p_tp | Xác suất TP do CLC ước lượng, 0–1 hoặc null |
| boxes[].lius | Entropy nhị phân dùng log tự nhiên, 0–ln(2), hoặc null |
| difficulty | Max LIUS các box khi đã chấm đủ; null khi chưa tính được |
| novelty | 1 − max cosine với tập ảnh đã gán nhãn, 0–2; không tự khẳng định trong 0–1 |
| relevance | RCDI chuẩn hóa 0–1 trong ngữ cảnh ứng viên, hoặc null |
| pal_score | Điểm ưu tiên theo công thức/cấu hình đã khai báo; số không âm, không quảng bá là phần trăm |
| priority_level | low / medium / high hoặc null; chỉ ưu tiên chọn ảnh |
| quality_score | 100 × mean(p_tp) của các box đang có, 0–100; không đo FN |
| expected_fp | Tổng (1 − p_tp) trên các box đang có; không phải B_full hay số giây |
| effort_proxy | low / medium / high hoặc null; cần effort_policy_id đã khóa trên Calib |
| effort_level | null cho tới khi có báo cáo kiểm chứng và effort_validation_id |
| decision | Mảng ["review"] hoặc ["review", "train"]; train là khuyến nghị chọn ảnh, không tự chạy huấn luyện |
| reasons | Mảng mã lý do; không có lỗi dùng [] |
| assessment_status | not_run / ok / partial / unavailable |
| calibration_status | unavailable / uncalibrated / calibrated; calibrated cần calibration_id |

score_definition_id của v1 là tp_iou50_same_class_v1: TP đúng lớp, IoU ít nhất 0.5, ghép 1:1 theo quy tắc khai báo cho CLC. Đây là lựa chọn triển khai, không phải khẳng định paper đã chỉ định đầy đủ matcher. Chưa gọi p_tp là xác suất box không cần sửa theo matcher T-04 keep_iou=0.75.

Quy tắc null và ngữ cảnh:

- not_run/unavailable: mọi điểm và mức đều null; decision=["review"] và có reasons. Không điền điểm giả để giao diện có số.
- Nếu một box thiếu p_tp thì quality_score và expected_fp của cả ảnh là null; không lấy trung bình một tập con mà không thông báo.
- Không có detection: quality_score=null và review. Nếu phép chấm đã hoàn thành thì expected_fp=0 chỉ nói không có FP trong danh sách box, không nói ảnh không cần thêm đối tượng. Nếu chưa chạy thì expected_fp=null.
- selection_context_id bắt buộc khi có pal_score, priority_level hoặc relevance. ID này trỏ tới candidate set, lớp, rank, chuẩn hóa và cấu hình. Ảnh chấm độc lập chưa có ngữ cảnh này để các trường đó null.
- reference_set_id bắt buộc khi có novelty. novelty với tập đã gán nhãn khác RCSP theo thứ hạng; không tráo hai giá trị cho nhau.
- priority_level cần priority_policy_id; effort_proxy cần effort_policy_id. Chưa có ngưỡng Calib đã khóa thì để null.
- Khuyến nghị train chỉ áp dụng ảnh pool chưa được gán nhãn và có priority_level=high. Calib/Test và ảnh pool đã gán nhãn luôn giữ review.
- estimator_id chỉ rõ model CLC. Điểm chưa được hiệu chuẩn vẫn có thể được xuất với calibration_status=uncalibrated.

GT, B_full và các target đánh giá không có trong S1/S2, kể cả trong extensions. Chúng thuộc đầu vào GT riêng hoặc báo cáo đánh giá offline.

## 5 S3 split manifest và GT

**Tệp:** split_manifest.jsonl. **Schema:** m31.pal.split.v1.

Mỗi dòng gồm image_id, is_fixture, group_id, split, image_path, gt_path, sha256, gt_sha256, image_width, image_height, labeled_round và extensions.

- split chỉ gồm pool / calib / test, chữ thường.
- labeled_round=1 cho ảnh thuộc tập khởi tạo; 2–5 cho ảnh mới được thêm ở vòng tương ứng; null cho pool chưa chọn. Calib/Test luôn null.
- Một snapshot bundle không ghi labeled_round lớn hơn round_id của nó. Giữ snapshot từng vòng, không sửa ngược lịch sử chọn ảnh.
- Các ảnh cùng group_id hoặc cùng hash ảnh không được nằm ở nhiều split. Kiểm hash/nhóm không thay cho kiểm provenance checkpoint và near-duplicate.
- image_path và gt_path dùng dấu /, tương đối với data root. Mặc định data root là thư mục bundle; dữ liệu thật ở ổ khác truyền --data-root. Không dùng đường dẫn tuyệt đối hoặc ".." trong từng dòng.
- sha256 là hash bytes của tệp ảnh, chữ thường 64 ký tự; gt_sha256 là hash bytes của tệp GT tham chiếu.

Fixture có GT riêng trong gt/*.json theo schema m31.pal.ground_truth.v1: image_id, is_fixture, kích thước ảnh và boxes[{gt_id, xyxy, class_name}]. Box GT được giữ thêm ignore và attributes khi nguồn có các trường này. Dữ liệu thật cần adapter sang dạng này; giữ nguyên nhãn nguồn và các quy tắc ignore/unsupported riêng của matcher, không ghi đè nhãn gốc.

P4/P5 có thể dùng GT để kiểm hợp đồng và đánh giá offline. Luồng chọn ảnh không được đọc GT pool chưa chọn hoặc Test để tạo đặc trưng/xếp hạng. Oracle chỉ cung cấp GT của ảnh đã được chọn ở thời điểm cho phép.

Công sửa offline giữ hợp đồng T-04:
**B_full = delete + add + relabel + resize + 2 × both**.
both là một disposition tương ứng hai thao tác, không được bỏ khi box vừa khác lớp vừa cần chỉnh hình học. Đây là đơn vị thao tác quy ước, không phải thời gian.

## 6 S4 embedding

**Tệp:** embeddings.npy và embedding_ids.json. **Schema metadata:** m31.pal.embeddings.v1.

- embeddings.npy là mảng float32 có shape (N,D), không pickle, mọi phần tử hữu hạn; mỗi hàng có L2 norm xấp xỉ 1, không có vector zero.
- D do encoder quyết định và được ghi trong metadata; không hard-code 768 cho mọi encoder.
- Metadata gồm embedding_set_id, encoder_id, encoder_revision, dimension, dtype, normalized, embedding_sha256, image_ids và image_sha256s.
- Hàng i luôn thuộc image_ids[i] và image_sha256s[i]. Không sắp lại ID độc lập với vector.
- encoder_id/revision hoặc ảnh đổi thì tạo embedding_set_id/cache mới.
- embeddings trong fixture có 16 chiều nhân tạo; chúng không phải đầu ra Google ViT.

## 7 Kiểm tra và bộ mẫu bàn giao

Schema máy đọc ở m31/schema/pal_v1; trình kiểm tra ở tools/validate_pal_contract.py. Cần Python có numpy và jsonschema.

Từ thư mục gốc dự án, chạy:

    python -X utf8 tools/validate_pal_contract.py tests/fixtures/pal_v223 --report reports/plans/pal_contract_validation.json

Để kiểm bundle dữ liệu thật, thay đường dẫn và thêm --real-only; nếu ảnh/GT ở ngoài bundle thì thêm --data-root với thư mục đã chuẩn bị. Cờ --real-only từ chối fixture, không tự xác minh provenance huấn luyện.

Trình kiểm tra xác minh schema, join ID, hình học, model/vòng, hash ảnh/GT, nhóm split, công thức điểm đã có và thứ tự/dtype/norm/hash embedding. Nó không chạy detector, train CLC hay đo chất lượng nghiên cứu.

Kiểm tra hồi quy hợp đồng bằng: python -X utf8 -m unittest discover -s tests -p test_pal_data_contract.py -v. Bộ này gồm tái tạo fixture, công thức điểm trên dữ liệu giả lập và các ca dữ liệu sai giữa nhiều tệp.

Bộ tests/fixtures/pal_v223 có 20 PNG nhân tạo, GT giả lập, S1–S4 và fixture_cases.json. Bao gồm ca không detection, cả ảnh/GT rỗng, box trùng, sai lớp, lệch hình học, lớp hiếm, box chạm biên, FP, thiếu pre-NMS và ảnh khác kích thước. Các điểm model đều null/not_run.

Tạo lại fixture vào thư mục mới hoặc rỗng:

    python -X utf8 tools/create_pal_fixture.py <thu_muc_moi>

Không ghi đè fixture có sẵn. Bộ mẫu phục vụ tích hợp, không phải BDD thật hoặc kết quả thực nghiệm PAL.

## 8 Điều kiện bàn giao

1. Duy xuất S1/S4 đúng schema và đúng model/cache; Hùng xuất S3/GT khớp hash.
2. Cường nối theo image_id/box_id và xuất S2; trường chưa tính được giữ null với trạng thái.
3. Nhật Anh và Kiên đọc cùng bộ mẫu mà không tự đổi tên trường, tọa độ hoặc mapping lớp.
4. Validator báo passed cho bundle; bundle thật phải qua --real-only. Các cổng provenance, leakage đầy đủ và đánh giá nghiên cứu được theo dõi riêng.
