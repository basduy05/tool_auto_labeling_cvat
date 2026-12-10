# Hướng triển khai bám đề tài Auto-Label Correction Estimator

**Điều chỉnh ngày 09/12/2026 theo yêu cầu của Nhật Anh.** Bản nhận ban đầu được giữ nguyên tại [bản lưu](archive/Huong_Sua_Bam_De_Tai_Ban_Nhan_2026-12-09.md). Hướng dẫn này bổ sung cho [kế hoạch chính](Ke_Hoach_Cai_Thien_v2.23_PAL_Chot_Phan_Cong.md), tập trung vào việc tiếp theo sau PAL5. Đây là yêu cầu triển khai và đánh giá; các đầu ra chưa tạo không được coi là đã hoàn thành.

**Trạng thái:** đã kiểm handoff PAL vòng1–5, đúng 20 epochs và chuỗi selection/checkpoint. Checkpoint PAL5 có SHA-256 `765f50fb64a1a32eb98d572a7858b83e071af6920253ac344f3fbec225394117`. S1/S2 PAL5 và kết quả correction estimator trên Test chưa được nhận/kiểm. Hạn 10/12/2026 21:15 là mốc của bản trước; thứ tự bàn giao dưới đây áp dụng theo dữ liệu thực tế, không tự xác nhận công việc đã xong.

## 1. Mục tiêu sản phẩm

Quét **toàn bộ dataset được giao**, xác định ảnh nào có khả năng cần sửa nhiều, chỉ box/vùng và loại lỗi cần xem lại, tổng hợp các lớp có rủi ro để tìm điểm yếu của model. Luồng chính:

**Ảnh + pre-label → ước lượng lỗi theo box/vùng → chất lượng và công sửa dự kiến theo ảnh → hàng đợi review/định tuyến → tổng hợp theo lớp và dataset → kiểm chứng bằng nhãn tham chiếu.**

- YOLO tạo pre-label; estimator đánh giá pre-label; PAL hỗ trợ chọn dữ liệu để cải thiện model.
- `p_tp` là xác suất TP theo định nghĩa CLC, không đồng nghĩa box có thể giữ nguyên mà không cần chỉnh.
- `quality_score` và `expected_fp` chỉ mô tả box đã có. Không được gọi chúng là độ đầy đủ của annotation hoặc tổng công sửa.
- Công sửa tham chiếu `B_full` là số thao tác do matcher suy ra khi có GT. Dự đoán `B_hat` phải tạo được lúc không có GT. Cả hai không phải số phút nếu chưa có dữ liệu đo thời gian.
- PAL5 đã kết thúc; không cần chọn batch vòng6. Các kết quả AL đã làm được giữ nguyên.

## 2. Quy tắc chung

1. Giữ nguyên cấu hình PAL/AL đã chạy, `per_session_cap=null`, recipe20epochs và checkpoint `last.pt`.
2. Trước Test, khóa checkpoint, S1/config inference, estimator/CLC, matcher, baseline, policy, cách xử lý null/zero-box và metric/k. Calib dùng chọn cấu hình/ngưỡng/hiệu chuẩn; Test dùng cho đợt báo cáo của danh sách đã khóa. Có thể đánh giá nhiều checkpoint đã kê trước, không tune theo Test.
3. S1 PAL5 phải được xuất mới từ đúng checkpoint. CLC/scaler fit trên L1250, không gộp Calib500 vào L. Có thể dùng vòng4 để kiểm pipeline; policy vòng4 không tự chuyển sang vòng5.
4. GT/target chỉ dùng trong train/evaluator được phép, không nằm trong S1/S2 hoặc input scoring. Runtime dùng ảnh, pre-label và metadata inference.
5. Không sửa giao diện trong đợt này. Demo dùng backend/CLI/export và chức năng hiển thị hiện có. Tên endpoint/file dự kiến không được coi là đã có hoặc đã chạy.
6. Bản train tối ưu50epochs cho tool là luồng riêng. Nếu dùng detector mới, cần S1 và estimator tương thích; không ghép CLC PAL5 với checkpoint khác.

## A. Bắt buộc

### A0. Chốt đầu ra ở ba cấp và thống kê theo lớp

| Cấp | Đầu ra cần có | Giới hạn cần công khai |
|---|---|---|
| Dataset | Tổng ảnh đầu vào/đã xử lý/lỗi/bỏ qua/chưa chấm, số ảnh cần review, phân bố công sửa/proxy và lớp rủi ro | Không gọi đánh giá toàn bộ nếu chỉ chấm một job hoặc một phần dataset; hàng đợi top-k chỉ là cách chọn review sau khi chấm |
| Ảnh | image_id, quality score, expected_fp, B_hat nếu hợp lệ, trạng thái, review rank, route/proxy và lý do | Giá trị chưa hỗ trợ để null; ảnh không detection không phải công sửa0 |
| Box/vùng | image_id, box_id hoặc candidate_id, tọa độ ảnh gốc, lớp đang có, loại lỗi nghi vấn, điểm/trạng thái và lý do | Phân biệt nghi thừa/thiếu/sai lớp/lệch vị trí với lỗi đã xác nhận; không tự sửa nhãn |
| Lớp | Số mẫu/ảnh/box, tỷ lệ nghi lỗi cùng mẫu số, loại lỗi phổ biến, lớp hay bị nhầm, ví dụ ảnh và mức thiếu bằng chứng | Không dùng tổng số lỗi đơn thuần để xếp lớp yếu; lớp đông dễ có nhiều lỗi hơn. Lớp không được model phát hiện không mặc định là tốt |

- Khi **không có GT/nhãn đã duyệt**, tổng hợp là “lớp có rủi ro/nghi yếu”; không báo Precision/Recall/AP thật từ confidence hoặc quality score.
- Khi **có GT/nhãn đã duyệt** cho đánh giá, báo FP/FN/nhầm lớp/lỗi hình học và chỉ số detector theo lớp; công khai lớp vắng mẫu hoặc quá ít mẫu, không xếp hạng chắc chắn.
- Để suy ra điểm yếu của **model**, phải truy vết pre-label đến đúng model/config và kiểm độc lập. Nhãn người dùng đã sửa hoặc lỗi nhập nhãn không tự được quy cho model.
- CLC có thể chỉ ra box đáng nghi, nhưng một xác suất không tự cho biết phải đổi sang lớp nào hoặc tọa độ đúng. Các gợi ý lỗi chi tiết cần detector/critic/kiểm tra hình học có bằng chứng riêng. Chưa định vị được vùng bỏ sót thì ghi chưa hỗ trợ, không tạo tọa độ giả.
- `label_critic.py` hiện có ứng viên lỗi kèm tọa độ; `batch_audit.py` có thống kê batch/lớp. P3/P5 kiểm khả năng nối và chất lượng thật trước khi tái dùng; sự hiện diện của code không chứng minh luồng mới đã chạy.

### A1. Tạo công sửa tham chiếu cho cùng pre-label (P4, phối hợp P1/P5)

1. P2 bàn giao PAL5; P1 xuất S1 cho bộ S3 cố định với cùng config đã chốt. Lấy target cho L1250/Calib500 và Test qua luồng evaluator riêng.
2. Dùng T-04 đã khóa: `tools/m31_t04_compare/primary_snapshot.py::edit_targets`, pair IoU0.50, keep IoU0.75, Hungarian1:1; kiểm lại identity/config của implementation trước khi chạy.
3. Mỗi prediction/GT có một disposition; lưu riêng delete/add/relabel/resize/both:

   `B_full = delete + add + relabel + resize + 2*both`.

4. Báo `B_existing = delete + relabel + resize + 2*both` và `B_add = add` riêng. Khi phân tích chi tiết, both tương ứng một thao tác đổi lớp và một thao tác chỉnh hình học; không cộng lại both lần nữa.
5. Target file giữ image_id, checkpoint/S1 hash, split, matcher/version và disposition tham chiếu riêng. Join bằng ID; không chép GT/target vào endpoint estimator.
6. Đối với thống kê theo lớp: quy định rõ FN theo lớp GT, box thừa theo lớp prediction, lỗi nhầm lớp lưu cặp GT→prediction. Không cộng các nhóm khác mẫu số để tạo “tỷ lệ sai” chung không có định nghĩa.

**Điều kiện xong:** kiểm phép tính và ví dụ target có cả ảnh không detection, box thừa, đổi lớp, chỉnh box và both; GT đúng hash S3. Chưa có GT Test đúng hash thì báo chưa đủ đầu vào, không tự cho evaluator passed.

### A2. Chốt estimator, effort proxy và policy trên Calib (P3/P5)

1. Kiểm artifact cũ trong `m31_core/estimator.py` / `ml_estimator.py`: provenance, checkpoint, feature schema, ontology và inference config. Nhánh PAL có `effort_proxy=null` không đồng nghĩa toàn tool không có estimator; cũng không chứng minh artifact cũ còn dùng được với PAL5.
2. Nếu dùng `expected_fp=sum(1-p_tp)` để xếp hạng, giữ tên **proxy**. Phân vị50%/85% trên Calib có thể dùng làm **baseline policy**, không mặc định đó là ngưỡng tốt nhất cho công sửa hoặc định tuyến.
3. Nếu xuất số `B_hat`, cần estimator đúng mục tiêu T-04, fit bằng L được phép và kiểm trên Calib. Không đổi tên expected_fp hoặc expected_fp+expected_fn thành B_hat khi chưa có phép fit/đánh giá phù hợp.
4. Lưu `effort_policy.json` và `evaluation_protocol.json` (đầu ra dự kiến): checkpoint/CLC/estimator/S1/S3 hash, config inference, calibration version, score definition, ngưỡng, chiều điểm, null/zero-box policy, baseline, k và metric. Nếu một tên file/endpoint chưa có, P3 nhận đúng source từ người phụ trách và xác nhận interface; không ghi là đã hoạt động.
5. Ánh xạ Model/Hybrid/Manual ban đầu chỉ là **route_proxy**, được kiểm và đóng băng trước Test:

| Nhánh | Ý nghĩa sử dụng | Điều kiện |
|---|---|---|
| Model-assisted | Dùng pre-label làm điểm xuất phát, người dùng vẫn duyệt | Nhóm dự kiến ít công sửa theo policy; không mang nghĩa auto-accept |
| Hybrid-assisted | Giữ phần có bằng chứng tốt, tập trung review phần đáng nghi | Có box/vùng và lý do review, không tự xóa/đổi nhãn |
| Manual | Khuyến nghị kiểm toàn ảnh hoặc gán lại bằng tay | Rủi ro/công sửa cao, không detection, input thiếu hoặc estimator không tương thích |

Không có box → expected_fp có thể bằng0 nhưng quality_score/B_hat chưa hỗ trợ vẫn là null, bắt buộc review; không xếp Model-assisted chỉ vì expected_fp thấp. Việc thiếu metadata hoặc không đủ tín hiệu cần lý do rõ ràng và không được gán là chất lượng tốt.

Nếu muốn chọn route theo lợi ích công sửa so với làm thủ công, cần ước lượng/đo được cả hai chi phí trong cùng đơn vị và kiểm trên holdout. Không lấy phân vị để tự kết luận model-assisted luôn tiết kiệm công.

6. Giữ `decision` có `review` trong bản demo. `route_proxy` và review priority không thay nghĩa `priority_level` PAL. Giữ core S2v1; trường mới dùng namespace/version trong extensions và adapter được kiểm.
7. Báo số đo Calib phục vụ chọn policy: phân bố B_full và B_add trong mỗi nhóm, số ảnh null, so baseline. Đây là kết quả phát triển, không phải kết quả Test độc lập.

### A3. Kiểm chứng trên Test — Bước 6.2–6.3 (P5, P4 đối chiếu targets)

Chỉ chạy đợt cuối khi A1/A2 và danh sách artifact/cấu hình đã khóa. Dùng cùng pre-label cho mọi estimator/baseline.

| Nội dung | Metric / bảng cần báo |
|---|---|
| `p_tp` | Brier so confidence thô và reliability diagram; cùng định nghĩa TP/FP CLC: same-class IoU≥0.5, greedy theo confidence, tách với matcher công sửa |
| Dự đoán số thao tác | MAE chính, RMSE, bias B_hat−B_full; so baseline hằng từ median B_full trên L. Chưa có B_hat hợp lệ → not_run |
| Xếp hạng công sửa | Spearman và Precision@k so confidence thô, sum(1-conf), thứ tự ngẫu nhiên seed cố định; k và ngưỡng “công sửa cao” đã khóa trên Calib |
| Giới hạn FN | Kết quả đối với B_existing và B_add riêng; số lượng/chi phí tham chiếu thực tế, không mặc định FN chiếm phần lớn |
| Định tuyến | Số ảnh/tỷ lệ mỗi route, phân bố B_full, tỷ lệ lỗi cao lọt vào nhóm ít công sửa, B_add, null/zero-box và coverage. Không chỉ báo trung bình |
| Box/vùng cần review | Đối chiếu loại lỗi và vị trí ứng viên với lỗi tham chiếu được định nghĩa trước; báo tỷ lệ cảnh báo đúng, lỗi bỏ sót, cảnh báo nhầm và phần chưa hỗ trợ |
| Theo lớp/dataset | Metric và mẫu số từng lớp, nhầm lẫn, FN và hình học; ảnh xử lý/lỗi/bỏ qua/chưa chấm. Lớp ít mẫu phải ghi thiếu bằng chứng |

- Quality score cao mang nghĩa tốt, nên tương quan với công sửa thường có chiều ngược; không dùng cùng chiều với expected_fp/B_hat.
- Với effort_proxy dạng low/medium/high, khóa mã thứ tự trước khi tính tương quan; phân biệt tương quan của điểm liên tục và của nhóm rời rạc.
- **Q11 giữ cho việc công bố `effort_level`:** ρ≥0.5 và p<0.01 giữa điểm có chiều cao=nhiều công sửa và B_full theo protocol. Không đạt thì giữ proxy và báo kết quả thật.
- **Q11 không phải điều kiện đủ để xác nhận routing hoặc auto-accept.** Routing cần bảng kết quả/tiêu chí lỗi theo từng nhánh đã chốt trước Test. Chưa đủ bằng chứng giữ tên route_proxy. Auto-accept nằm ngoài bản demo này.
- Nếu có ảnh cùng nhóm S3, lưu ý phụ thuộc khi tính khoảng bất định/kiểm định; không coi mọi ảnh là độc lập một cách mặc định.
- Không tune lại sau khi xem Test. Biến thể mới đưa vào nghiên cứu phát triển riêng; không lặp Test đến khi qua cổng.

### A4. Báo cáo và demo đúng mục tiêu (cả nhóm)

1. Mở đầu bằng vấn đề người dùng: quét dataset, ảnh cần sửa nhiều, box/vùng nghi lỗi, lớp có rủi ro và model yếu ở đâu khi có bằng chứng.
2. Trình bày đầu ra thật và trạng thái: chất lượng/công sửa hoặc proxy, hàng đợi review và route có lý do. Không gọi “dự đoán đủ công sửa” nếu mới có expected_fp.
3. Trình bày bằng chứng A3, so baseline, FN/zero-box, giới hạn theo lớp và coverage. Dùng ví dụ có nhãn đã duyệt để minh họa định vị lỗi; số liệu minh họa không thay đánh giá.
4. PAL/đường mAP hoặc B_full theo vòng đặt sau phần estimator. Tiêm lỗi là kiểm tra bổ sung, không thay pre-label thật.
5. Demo bằng CLI/backend/export và UI hiện có. Endpoint `/m31/pal/score` hay `pal_score.py` chỉ ghi là đã chạy khi nhận đủ source, nối đúng artifact và có kiểm tra thực tế. Không yêu cầu sửa widget trong đợt này.

**Gói bàn giao tối thiểu:** scoring output theo ảnh/box, dataset/class summary, policy/protocol, target riêng, bảng đánh giá và manifest nối ID/hash. Tên trường/file mới phải được P3/P5 chốt; đây chưa phải tuyên bố schema đã triển khai.

## B. Hỗ trợ hoặc mở rộng sau phép đo chính

### B1. Công sửa theo vòng — nối PAL với đề tài

- P5/P1 tính B_full trung bình và B_add/B_existing trên cùng bộ đánh giá cho S1 vòng1→5; so Random/Entropy trong phạm vi thực sự có kết quả.
- Khóa danh sách checkpoint, config inference, matcher và đơn vị trước đợt Test cuối. Không tùy chọn vòng có kết quả đẹp.
- Đặt tên hình **“Công sửa pre-label theo vòng”**. Chỉ kết luận giảm khi dữ liệu cho thấy giảm; có thể không đơn điệu. Đây là kết quả hỗ trợ về detector/dữ liệu, không thay khả năng dự đoán công sửa của estimator.

### B2. Ước lượng vật bị bỏ sót `expected_fn`

- Có thể thử mô hình đếm đơn giản như Poisson trên L, với target số GT không ghép được theo matcher đã định nghĩa. Feature chỉ từ ảnh/pre-label: số box theo lớp, confidence/p_tp, kích thước box…; kiểm Calib trước khi chọn.
- Detector đã học L có thể làm targets L lạc quan; không dùng điểm fit L làm kết quả chính. Ảnh không box cần feature và policy riêng, không coi conf thiếu là bằng0 mà không định nghĩa.
- **Dự đoán số FN không định vị được FN.** Muốn chỉ vùng nghi bỏ sót cần proposal/critic hoặc tín hiệu ảnh riêng, được đánh giá độc lập. Không nhận một số đếm là đã giải quyết yêu cầu “cụ thể ở đâu”.
- `expected_fp + expected_fn` là proxy bổ sung, không tự bao gồm relabel/resize/both và không tự bằng B_full. Báo MAE từng thành phần nếu có, rồi kiểm tổng với đúng đơn vị.
- Nếu lấy thêm ứng viên conf0.05–0.3: đó là cache inference bổ sung có version/hash/config riêng, không đổi S1/recipe của 5 vòng AL đã chạy và không yêu cầu vòng6.
- Chọn biến thể trên Calib và khóa cùng A2 **trước Test**. Nếu chỉ phát triển sau khi đã xem Test, giữ ở nhánh phát triển, không dùng Test cũ để tối ưu lặp.

### B3. Hiệu chỉnh `p_tp`

Trên Calib vòng4, mean p_tp≈0.822 và TP rate≈0.789 là dấu hiệu lệch trung bình, chưa mô tả đầy đủ hiệu chuẩn theo lớp/mức điểm. Dùng reliability diagram và Brier để kiểm; không chuyển các số vòng4 sang checkpoint5.

Nếu thử Platt/isotonic, chọn/fit trên dữ liệu Calib được phép, lưu version và thứ tự hiệu chỉnh rồi khóa policy đi cùng trước Test. Điểm trên chính Calib dùng fit không phải bằng chứng độc lập về cải thiện. Giữ CLC gốc và baseline confidence để báo trước/sau trung thực.

### B4. ObjectLab và tiêm lỗi

Làm sau A0–A3 nếu đủ thời gian. Kiểm phiên bản và API thực tế, nguồn prediction/critic và độc lập dữ liệu. Ứng viên lỗi từ tool ngoài không phải GT. Tiêm lỗi vào bản annotation cần kiểm, giữ GT sạch, khóa kịch bản/seed; báo cảnh báo nhầm và lỗi thiếu box mà hệ thống chưa thấy.

## C. Phân công sau PAL5

| Người | Việc tiếp theo | Đầu vào cần có |
|---|---|---|
| **Nguyễn Bá Duy — P1** | Xuất S1 PAL5 đúng checkpoint cho L/Calib/Test; giữ S4; lưu S1 từng vòng để đánh giá hỗ trợ. Tín hiệu conf thấp/critic chỉ làm thêm theo protocol riêng | Checkpoint PAL5 từ P2; S3/config đã chốt |
| **Hoàng Nhật Anh — P2** | Bàn giao checkpoint/run/selection/hash vòng1–5; phối hợp khóa detector cho estimator; giữ model train tối ưu ở luồng riêng | Các handoff đã kiểm; không chờ selection vòng6 |
| **Cường — P3** | Nhận S1 PAL5, fit CLC trên L1250; kiểm/tái dùng correction estimator; nối output ảnh/box và policy review. Không trả selection train tiếp | S1 từ P1; targets L từ P4; protocol Calib từ P5 |
| **Phạm Mạnh Hùng — P4** | GT đúng hash, target T-04 và disposition; kiểm theo lớp/FN/zero-box. GT Test chỉ cung cấp qua luồng evaluator sau khi khóa | S1 và model/config identity; S3/Test lock |
| **Đỗ Huy Kiên — P5** | Chủ trì protocol/baseline, kiểm targets, Calib/policy, A3 và bảng dataset/lớp/route; Q11 không thay bằng chứng routing | CLC/estimator/S2 từ P3; targets/GT qua P4; checkpoint và S1 từ P2/P1 |

Thứ tự: **P2 bàn giao → P1 S1 → P4 targets + P3 scoring → P3/P5 Calib và freeze → P5 Test → cả nhóm demo/báo cáo.** Phần target/evaluator có thể kiểm bằng vòng4 trong lúc chờ, nhưng artifact cuối phải khớp model đã khóa. Lịch giờ chi tiết do nhóm xác nhận theo tình trạng bàn giao; không tự điền đã hoàn thành.

## D. Checklist trước khi công bố

- [ ] Có S1/S2 cuối và identity checkpoint/config khớp; chưa có để pending.
- [ ] Có bảng đủ ảnh đã xử lý/lỗi/bỏ qua/chưa chấm; không nhận top-k là toàn dataset.
- [ ] Có output nghi lỗi theo box/vùng và loại lỗi; phần FN chưa định vị được ghi rõ.
- [ ] Có class summary, mẫu số và trạng thái nghi yếu/đã xác nhận; không gọi confidence là accuracy.
- [ ] GT/target tách khỏi input scoring; công thức B_full và both đúng.
- [ ] Null/zero-box/không tương thích luôn có policy review, không nhận low effort vì expected_fp=0.
- [ ] Có baseline, Brier, ranking, routing breakdown và MAE khi có B_hat hợp lệ.
- [ ] Policy/metric/k khóa trên Calib trước Test; không sửa theo kết quả Test.
- [ ] Q11 chỉ áp dụng đúng phạm vi; không bật auto-accept từ tương quan.
- [ ] Không sửa UI; chưa nối backend thì dùng export, không trình bày endpoint giả là đã chạy.
- [ ] Không chọn PAL6; AL/optimized-tool tách khỏi kết quả estimator.
