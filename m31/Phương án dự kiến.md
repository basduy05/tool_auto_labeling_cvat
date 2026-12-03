# Phương án triển khai M31 trên AutoCVAT

Phiên bản `M31-R2-2026-11-30`. Demo 04/12/2026 21:15; bàn giao 10/12/2026 21:15, Asia/Saigon. R2 là revision tài liệu; phần mềm hiện có AutoCVAT 2.16.0. Hai workbook cùng revision.

## Quyết định bổ sung ngày 03/12/2026 về matcher và taxonomy

Hoàng Nhật Anh chốt giữ **primary `pair_iou=0.50`, `keep_iou=0.75`** và
bốn GT Tune đã sửa trong `T04_v2_20261203` của Hùng. Đây là quyết định giữ
phương án siết ngưỡng hiện có, thay cho matcher bốn lượt trong bản R2 ban đầu.
Giữ ngưỡng cao hơn giúp định nghĩa công resize chặt hơn; đây là quy tắc proxy
được Nhật Anh chốt sử dụng, không phải kết luận đã đo về thời gian hay chất lượng tốt hơn.

Quy ước dự án: **đèn tín hiệu dành cho người đi bộ thuộc lớp `traffic light`**.
Quy ước này chốt căn cứ cho ca `c1504278-565f9d8f`, không tự sửa thêm GT khác.
Bốn GT đã sửa vẫn cần được người rà đếm lại sau sửa; quyết định này không
thay thế bước đó và không xác nhận review T-13/T-14 đã hoàn tất.

Thêm hàm R2 bốn lượt `0.10/0.50` chỉ để đối chiếu offline trên Tune, dùng
cùng GT/prelabels. Không thay targets chính, không dùng số R2 thay số primary
trong báo cáo, fit/chọn estimator hay calibration. Lưu quyết định và hashes tại
`configs/t04_matching_decision_20261203.json`.

## Quyết định và trạng thái thực tế

Tiếp tục AutoCVAT làm nền tảng thao tác với CVAT. Xây M31 thành module độc lập để đánh giá pre-label, ước lượng công sửa và đề xuất Full-assisted / Hybrid-assisted / Manual. Module dùng chung cho API và CLI batch; tận dụng widget, inference, audit hình học và exporter sau khi kiểm tra. Không xây ứng dụng Streamlit sản phẩm thứ hai.

AutoCVAT nằm tại `C:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT`, VERSION 2.16.0. Đã đọc server FastAPI, widget, RoadScene, CLI và các đường QA; chưa chạy server/model/CVAT end-to-end trong lần sửa tài liệu này. Việc A-005/source-tool chưa chứa mã không có nghĩa AutoCVAT chưa tồn tại. M31 core, endpoint và bảng M31 trong widget là sản phẩm cần triển khai, chưa phải tính năng đã nghiệm thu.

Lần cập nhật này sửa tài liệu/kế hoạch và bộ dựng; không sửa source AutoCVAT, không huấn luyện hoặc tạo số benchmark/Pilot giả. JSON nguồn lưu hash snapshot các tệp đã kiểm tra. Tất cả task triển khai còn Todo; những thành phần AutoCVAT đã có được ghi là tài sản tái sử dụng, không báo thành đóng góp mới của M31.

## Model và checkpoint phù hợp BDD100K

| Ứng viên | Vai trò | Điều kiện chọn |
|---|---|---|
| YOLO11 hiện có | Baseline gần đường chạy hiện tại | Đọc class names, nguồn và hash; tên file không chứng minh BDD10 |
| YOLO26n hoặc YOLO26s | Ứng viên mới ưu tiên thử | Ultralytics tương thích; đo BDD và CPU; COCO pretrained chưa phải BDD10 |
| Checkpoint detection BDD10 | Ưu tiên nếu sẵn và tích hợp được | Weights/nhãn/nguồn rõ, adapter chạy được, holdout chưa được học |
| RF-DETR Nano/Small | Đối chứng sau baseline | Cần adapter và đo tài nguyên; không suy Nano phù hợp CPU |
| YOLOE26 cục bộ | Kiểm tra bổ sung có chọn lọc | RoadScene hiện dùng một số đối tượng; chưa chứng minh đủ BDD10 |
| DEIMv2 | Nhánh nghiên cứu sau đường cơ sở | Môi trường, adapter và ngân sách riêng; ngoài đường bắt buộc |

YOLO26 có tài liệu chính thức và hỗ trợ fine-tune. Benchmark COCO/máy hãng không phải kết quả BDD100K của nhóm. Checkpoint cũ học đúng BDD10 có thể phù hợp hơn model mới chỉ học COCO. RF-DETR/DEIMv2 là ứng viên cần thí nghiệm, chưa được chọn mặc định.

Ưu tiên pre-label đủ 10 lớp khi checkpoint đạt kiểm tra. COCO7 là fallback công khai: car, truck, bus, train, motorcycle, bicycle, traffic light. Khi dùng fallback, pedestrian/rider/traffic sign do người bổ sung ở cả ba điều kiện; không đổi COCO person thành pedestrian/rider hoặc stop sign thành mọi traffic sign. Nhãn cuối và QC luôn đủ 10 lớp BDD. `scope.json` lưu supported/unsupported thực tế; 7 lớp không phải giới hạn M31. Nếu BTC bắt buộc pre-label đủ 10 lớp, fallback 7 lớp vẫn là acceptance gap.

## Protocol chọn detector và giới hạn chi phí

T-03 có 6h và T-07 có 2h: tổng 8h cho chọn detector, xuất prelabels và profiler. Tối đa ba lượt cấu hình: YOLO11 baseline; YOLO26n **hoặc** s; một checkpoint BDD10 sẵn dùng. Không có BDD10 thì ghi unavailable, không tự mở thêm họ model. Đây là ngân sách dự kiến, chưa bao gồm huấn luyện mới.

1. T-01 chốt thiết bị, ngân sách batch/latency và yêu cầu lớp trước xem kết quả. T-05 sửa evaluator/model identity trước benchmark.
2. T-02 khóa 200 ảnh từ Tune theo scene, mô tả day/night, lớp và độ khó. Không dùng Calib/Test/Pilot. Đây là sàng lọc thăm dò; lớp hiếm thiếu mẫu phải ghi rõ. Dưới 200 ảnh hợp lệ thì báo n thực và hạn chế.
3. Smoke 20 ảnh mỗi candidate; cài/tải/lỗi môi trường quá 1h mỗi candidate thì dừng candidate đó. Lưu requested/resolved/hash/class names/runtime/config và cả lý do không chạy được.
4. So cùng ảnh và scope chung, báo thêm toàn scope. Dùng COCOeval cho AP50/AP50:95, có category matching/confidence ranking/ignore/maxDets policy; ghi F1 tại operating threshold, FP/FN theo lớp, edit-units và CPU p50/p95/RAM. Không cắt PR curve bằng conf cao rồi gọi là AP đầy đủ.
5. Loại candidate sai taxonomy, thiếu provenance hoặc vượt ngân sách vận hành đã chốt. Trong các candidate hợp lệ, ưu tiên scope đáp ứng yêu cầu rồi công sửa proxy thấp; xem FN lớp quan trọng và latency. Anh/Kiên ghi lý do, đánh đổi và độ thiếu mẫu trong selection.json; không chỉ chọn mAP cao nhất.
6. Khóa model/config/scope trước 02/12 21:00 rồi sinh prelabels cả bốn split. Tune được phép chọn pipeline; kết quả cuối chỉ từ Test/Pilot chưa dùng. Đổi weights/conf/imgsz/NMS sau freeze cần version và targets/eval/calibration lại.

Fine-tune YOLO26 sang BDD10 là nhánh có điều kiện, không nằm trong 96h cơ sở. Chỉ nhận checkpoint đã sẵn hoặc mở ngân sách riêng trước khi làm, thử ngắn đo VRAM/thời gian và dùng DetectorTrain riêng không giao development/Pilot. Chưa có weights đạt trước freeze thì giữ model đã xác minh. Không hứa huấn luyện đủ BDD100K với quota GPU chưa biết.

Nếu weights đã học BDD train, development/Pilot cần nguồn chưa học được xác minh, ví dụ phần official val chưa dùng chọn checkpoint. Checkpoint đã chọn theo toàn val tạo thiên lệch lựa chọn trên val; cần công bố và tìm holdout khác nếu cần kết luận độc lập. Chưa rõ provenance thì chỉ báo exploratory.

## Các vấn đề AutoCVAT phải xử lý trước đo

| Vấn đề thấy trong source | Hậu quả | Task và bằng chứng |
|---|---|---|
| Golden evaluator ghép IoU thiếu điều kiện cùng lớp | Sai lớp có thể thành TP | T-05 sửa; GT pedestrian/pred car trùng hộp phải FP=1/FN=1/TP=0 |
| map50_pct lấy trung bình precision một cấu hình | Chưa phải AP50 | COCOeval hoặc N/A; kiểm tra ranking/duplicate/empty |
| load_model fallback YOLO11 khi thiếu weights | Tên yêu cầu có thể khác model chạy | Requested/resolved/hash/labels; benchmark thiếu weights phải lỗi |
| Health score phạt lỗi hình học | Chưa đo recall, công sửa hay P(TP) | Dùng làm feature; tách health_score/quality_score/effort/risk |
| /predict_ab so hai model, đường đã đọc chạy tuần tự | Không phải Pilot con người | Pilot riêng; không gọi hợp nhất box là WBF khi chưa có thuật toán |
| Widget có nhiều bundle sao chép | Dễ chạy UI cũ với server mới | T-01/06 chốt nguồn, propagate_bundle và bundle hash |

Đã tái hiện lỗi sai lớp bằng cách chạy riêng hàm evaluator hiện tại với inference giả lập, giữ nguyên logic: GT pedestrian và prediction car trùng hộp vẫn cho precision/recall/F1 tổng 100%. Đây là bằng chứng lỗi logic, không phải benchmark detector. Source AutoCVAT chưa được sửa bởi lần cập nhật tài liệu này; các task sửa lỗi vẫn Todo.

## Kiến trúc và hợp đồng triển khai dự kiến

`CVAT + extension → AutoCVAT API → detector adapter → prediction chuẩn hóa → m31_core → widget/CSV/XML`. CLI dùng cùng adapter/core. Offline evaluator nhận GT bằng lệnh riêng; API inference không nhận GT. Không đặt toàn bộ ML trong server.py.

| Thành phần | Hợp đồng / hành vi |
|---|---|
| Detector adapter | xyxy ảnh gốc; class canonical + original; confidence 0..1; image/weights/config hash; zero-box có record |
| M31 core | Score + score_kind; Bhat edit-units; Nhat supported; interval/status; route/reason/QC; artifact versions |
| API M31 dự kiến | Ảnh hoặc reference prediction đã xác minh; lỗi schema/version rõ; endpoint chưa viết không đưa vào quickstart như đã có |
| Widget | Preview/apply/undo; cảnh báo scope/uncalibrated/zero-box; tuyến Full/Hybrid/Manual khác điều kiện thí nghiệm |
| Telemetry | session/person/image/condition, start/end/pause/reason, import/export/QC/rework và versions; không suy giây từ click |
| Batch fallback | Cache + audit JSONL/CSV + overlay + XML; import/re-export CVAT thật mới xác nhận tích hợp |

Pilot dùng cùng bản AutoCVAT: base tắt M31 và nhận prelabels thô; M31 bật score/effort/route/đề xuất. Cùng detector/config và prediction snapshot. Các tính năng AutoQC/self-heal/ensemble khác tắt ở cả hai hoặc khóa giống nhau. Manual không thấy prelabels; các điều kiện dùng cùng UI nền/guideline, đủ 10 lớp. Không tự thay detector giữa hai assisted.

CPU là đường cơ sở. Colab/Kaggle dùng batch hoặc huấn luyện có điều kiện; tải artifacts kèm manifest về máy rồi dùng AutoCVAT local. Không phụ thuộc Colab phục vụ API online liên tục; quyền Gemini không chứng minh quota GPU.

## Lịch và cổng bàn giao R2

- 01/12 08:00–11:00: T-01 snapshot/readiness/schema; từ 12:00 data, evaluator/core và widget theo fixture.
- 02/12 12:00: evaluator/identity phải pass để benchmark; 21:00 khóa detector/config/scope. T-17.protocol khóa trước 03/12 21:00.
- 03/12: targets/rules/profiler/demo. 04/12 12:00 tích hợp MVP, 15:00 review xong, M1 trước 15:15, demo 21:15.
- 04–06/12: chọn estimator trên Tune, tính q trên Calib. 07/12 14:00 khóa RC; 08/12 21:00 Test/perf/tests và Pilot readiness.
- 09/12: mục tiêu 30 ảnh × 3 người = 90 sessions. 3h/người là dự toán; thiếu thời gian thì báo n thực và đổi lịch, không loại phiên chậm.
- 10/12 12:00: QC/phân tích/M2; gửi trước 15:15, 18:00 quyết định release, 21:15 bàn giao. QC 90 outputs trong 4h là dự toán cần kiểm tra; vượt thì dùng dự phòng hoặc lùi báo cáo.

139h = 96h thực hiện + 10h review + 17.5h họp + 15.5h dự phòng. Chuyển 3h đóng gói của Duy sang benchmark Kiên; tổng không tăng. Họp 21:15 ngày 01–10/12: 15 phút, riêng 04 và 10/12 là 45 phút; mỗi người 3.5h. Ngày lõi có thể cần 4–6h; T-01 xác nhận giờ rảnh và đổi lịch trước cam kết. Fine-tune không được cộng ngầm vào ngân sách.

Done cần output/commit/review/evidence. Có AutoCVAT source chưa có nghĩa M31 đã tích hợp. API/widget chưa pass báo batch-only; chưa CVAT round-trip báo integration_pending. Dữ liệu thiếu độc lập báo exploratory; thiếu Calib hợp lệ không gắn bảo đảm 90%. Không tag release đạt khi chưa chạy từ môi trường sạch trên ảnh thật. R1 giữ trong backups; proposal R1 ở gốc chỉ trỏ sang R2 để tránh dùng nhầm.

## Dữ liệu, nhãn và tính độc lập

T-02 phải xác minh quyền dùng tập nghiên cứu có GT, tách khỏi yêu cầu không xem GT của bài tập gán nhãn CVAT. Dataset tham chiếu là BDD100K có nhãn; không mặc định test chính thức có GT truy cập được. Chọn tập nghiên cứu được cấp quyền rồi chia theo scene/video; kiểm tra cả hash ảnh. Mục tiêu development 2.000 ảnh: MetaTrain/Tune/Calib/Test = 50/20/15/15, xấp xỉ 1000/400/300/300. Số thực có thể lệch do giữ nguyên scene, phải ghi trong split_registry.json. Tách thêm 30 ảnh Pilot độc lập với cả bốn tập. Không tái dùng ảnh demo để chứng minh kết quả final; demo chỉ lấy từ MetaTrain/Tune.

MetaTrain fit models; Tune chọn model/thresholds và policy; Calib chỉ tính q cho artifact đã khóa; Test đánh giá cuối và báo cáo, không dùng để chỉnh ngưỡng. Pilot không tham gia bất kỳ bước fit/tune/calibration. Cần kiểm tra provenance dữ liệu huấn luyện detector, không chỉ kiểm tra split của estimator. Không đủ dữ liệu độc lập thì ghi exploratory; không giữ tuyên bố coverage 90% bằng cách dùng lại dữ liệu train.

Với GT dataset: giữ annotation nguyên bản; đọc cờ ignore/crowd theo schema và ghi policy. Không tự lọc dưới 15px hoặc che khuất trên 70% từ QĐ lịch sử. Với nhãn người trong Pilot: dùng GUIDELINE.md hiện hành và tài liệu nguồn của bài, review ca mơ hồ; quy tắc hiện tại nói che khuất/cắt ảnh 80%, không phải ngưỡng 70% tự động. Thuộc tính occluded boolean không phải tỷ lệ che khuất. Các ngưỡng kích thước chỉ là metadata/risk tại tọa độ ảnh gốc, không là lý do xóa GT. Khóa guideline hash và taxonomy trong release_manifest.

## Định nghĩa đầu ra và quy tắc tính

Online chỉ nhận ảnh, prelabels và metadata được phép; reject trường ground_truth/targets. Offline evaluator là lệnh riêng nhận GT. Số đo có GT, ước lượng chưa nhãn, và trạng thái unavailable là ba loại khác nhau.

QualityScore = 100 × mean(P_hat_TP(box)) trên các box thuộc scope hỗ trợ. Đây là ước lượng precision của box đề xuất, không phải F1, mAP hoặc tỷ lệ đầy đủ đối tượng. Zero-box trả quality_score=null với lý do no_predictions và chuyển Manual; không đánh giá ảnh trống box là hoàn hảo. Nếu chạy rules, lưu score_kind=heuristic và không giả gọi số đó là xác suất đã hiệu chuẩn.

Edit Burden tính bằng edit-units, không phải giây hoặc số click chuột. Các nhóm hành động loại trừ nhau: delete, relabel, resize, relabel_and_resize, add. B_full = N_delete + N_relabel + N_resize + 2*N_both + N_add. B_manual = N_GT_supported. Đơn vị mỗi hành động ngữ nghĩa bằng 1 là proxy ban đầu, không phải trọng số được bài TIDE chứng minh. Thời gian và công review được kiểm chứng ở Pilot. Các lớp unsupported theo scope đã khóa vẫn được bổ sung ở cả ba điều kiện và tính đủ thời gian.

Matcher targets **chính** theo quyết định ngày 03/12/2026: dùng matcher nhận từ T-04, một lượt Hungarian tối đa tổng IoU, chỉ ghép khi IoU>=0.50; lớp không ràng buộc bước ghép. Với cặp đã ghép: cùng lớp và IoU>=0.75 là TP; khác lớp và IoU>=0.75 là relabel; cùng lớp với 0.50<=IoU<0.75 là resize; khác lớp trong dải đó là both. Pred chưa ghép là delete, GT chưa ghép là add. Giữ nguyên xử lý ignore/unsupported/invalid của T-04; mỗi pred/GT có đúng một disposition. Đây là operational matcher của dự án, không phải TIDE canonical hay detection TP.

Định nghĩa **R2 bốn lượt ban đầu, chỉ dùng đối chiếu**: (1) ghép cùng lớp IoU>=0.5 thành TP; (2) ghép khác lớp IoU>=0.5 thành relabel; (3) ghép cùng lớp 0.1<=IoU<0.5 thành resize; (4) ghép khác lớp 0.1<=IoU<0.5 thành both; (5) pred còn lại delete, GT còn lại add. Mỗi lượt dùng matching 1-1 với cặp không hợp lệ bị cấm trước tối ưu, có dummy unmatched. Duplicate thuộc delete. Mỗi pred/GT chỉ bị tiêu thụ một lần. Đây là operational matcher của R2, không phải TIDE canonical. F1 detection và mAP nếu bổ sung phải dùng evaluator riêng được ghi tên, không suy mAP từ một lượt Hungarian IoU=0.5.

Core estimator CPU: một classifier box TP/FP và các regressor mức ảnh cho B_full/N_GT_supported, dùng scikit-learn. Features gồm confidence, geometry và metadata ảnh có thể tính không GT; không bắt buộc TTA/DINOv2. Lưu seed, feature schema và môi trường. B0 heuristic: Bhat=N_pred*(1-mean_conf), Nhat=N_pred. B1 heuristic: Bhat=B0+N_box_flagged_once+I_blur+I_dark, Nhat=N_pred; mỗi box chỉ cộng một flag AutoQC. Các ngưỡng pixel/blur/brightness được ghi trong rules_v1.json và chọn trên Tune; thêm I_blur/I_dark là proxy cần kiểm chứng, không phải đếm được FN. Mean_conf zero-box trả null và chuyển Manual. So B0/B1/ML trên Tune, chọn trước Calib/Test. ML không cải thiện thì phát hành B1 có ghi model_mode=rules; không ép AUROC hoặc R² để tạo kết quả đẹp. Với B1, classifier ML không tồn tại thì AUROC của classifier ghi N/A; có thể báo AUROC của heuristic score nhưng phải ghi đúng loại score.

Split Conformal cho B_full: residual abs(B_true-Bhat) trên Calib độc lập; k=ceil((n_cal+1)*0.90), q là residual thứ k theo thứ tự tăng. Nếu k>n_cal hoặc không có đủ dữ liệu độc lập thì không cấp interval đã hiệu chuẩn. Interval=[max(0,Bhat-q),Bhat+q]. q cố định cho một artifact; độ rộng trước clipping là 2q. Không dùng P10-P90 để gọi là khoảng 90%; không nói interval tự nới ở ảnh OOD. Nominal coverage 90% là tính chất marginal dưới điều kiện phù hợp; báo n_cal, coverage Test, width và khoảng bất định của coverage. Không ép coverage thực nghiệm vào 88-92%.

Policy heuristic, không phải L2D đã học: Với classifier P_hat_TP, t_keep=0.90 và t_drop=0.10 chỉ là khởi đầu để đánh giá trên Tune. B1 heuristic dùng ngưỡng riêng theo score_kind, không diễn giải 0.90 thành xác suất. Chỉ khóa ngưỡng sau Tune, ghi sample counts và lý do. Box vùng xám vẫn giữ hiển thị để người review; box drop được lưu raw và có thể khôi phục. Full-assisted chỉ khi không cờ rủi ro, N_GT_hat>0 và B_upper<=0.8*N_GT_hat, score đạt ngưỡng giữ. Hybrid-assisted là ứng viên khi có box đáng giữ lẫn box cần review/xóa; chưa có bảo đảm Hybrid tối ưu công. Các ca còn lại Manual. Thiếu interval/score/schema hoặc rủi ro ngoài scope thì Manual hoặc B1 theo policy đã khóa. Mọi nhánh đều có QC; không hứa triệt tiêu Silent FN chỉ bằng Canny/Teacher.

Mỗi kết quả lưu detector_id, estimator_id, calibration_id, policy_id, schema_version và dataset/scope hash. Cache key chứa toàn bộ các version này cùng image hash. Đổi detector/threshold/schema phải vô hiệu cache và đánh giá lại; đổi estimator cần tính lại calibration. Detector khóa trước 02/12 21:00; fine-tune không nằm trong ngân sách cơ sở. Thay model sau đó cần dời fit/calibration/Test/Pilot và ghi lại hạn thực tế.

## Pilot thăm dò và tiêu chí hiệu quả

Thiết kế: 30 ảnh độc lập, chia A/B/C mỗi block 10 ảnh có độ khó gần nhau. Ba người Kiên/Cường/Hùng, mỗi người xem mỗi ảnh đúng một lần; tổng 90 sessions, không phải 90 ảnh độc lập. Gán Latin square: Kiên A=Manual/B=AutoCVAT-base/C=AutoCVAT+M31; Cường A=AutoCVAT-base/B=AutoCVAT+M31/C=Manual; Hùng A=AutoCVAT+M31/B=Manual/C=AutoCVAT-base. Xáo trộn thứ tự block theo seed đã lưu và báo thứ tự; ghi nhận hiệu ứng học công cụ. Với n nhỏ, chỉ kết luận thăm dò và báo biến thiên theo người/block, không suy rộng hoặc đếm box như mẫu người độc lập.

Nhật Anh không làm annotator trong Pilot, chịu trách nhiệm QC/adjudication độc lập với ba người gán. Manual không thấy prelabels; AutoCVAT-base nhận prelabels thô; AutoCVAT+M31 nhận route và đề xuất đã xử lý. Cùng detector/config và bản tool, bật/tắt M31 để cô lập đóng góp. Cả ba vẫn gán đủ 10 lớp và theo cùng guideline, cùng công cụ, cùng thiết bị người gán nếu khả thi. Không hiển thị GT cho annotator. Lưu start/end, pause có lý do, import/export, điều kiện, image/block/person IDs và version. Thời gian QC, sửa lại và lỗi workflow cần thiết phải được tính; không xóa phiên chậm.

T_human = import + annotate + export + QC + rework. TimeSaved_human = 1 - T_M31/T_Manual; báo thêm AutoCVAT-base so Manual và IncrementalSaved = 1 - T_M31/T_base. Cold-start cộng thời gian chuẩn bị inference/audit/export theo đúng số ảnh phục vụ. Nếu precompute chia sẻ cho nhiều phiên, ghi quy tắc phân bổ và cả wall time thô; không tính cache hit là hệ thống 0ms. Kết quả có thể âm. Báo riêng hiệu quả cho scope detector đã khóa (BDD10 hoặc fallback COCO7) và chất lượng nhãn cuối đủ 10 lớp; không dùng F1 của 7 lớp thay F1 hậu QC toàn bộ bài.

Mục tiêu chất lượng hậu QC F1 micro>=98% tại IoU>=0.5; báo thêm từng lớp và số mẫu, không coi IoU=0.5 là toàn bộ tiêu chí guideline. Nếu không đạt thì sửa lại và cộng thời gian hoặc công bố chưa đạt. Lợi ích dương không phải con số được bảo đảm trước; không đạt lợi ích thì báo công cụ chưa chứng minh tiết kiệm. False-Full tính trên ảnh đã chọn Full có B_full>B_manual, kèm Full coverage; không dùng số 0 khi hệ thống không chọn Full.

Với slice/class không có mẫu hoặc mẫu số F1 bằng 0, ghi N/A cùng n, không ghi 100% mặc định. Grouping Pilot theo ảnh/người/block; không báo CI bằng cách coi từng box là một thử nghiệm độc lập. Mọi kết quả thực nghiệm còn trống cho đến khi T-16/T-20 chạy thật.

MAE correction time không được suy từ edit-units. R2 báo MAE edit-units offline và time saved Pilot. T-01 ghi việc xác nhận với BTC xem MAE theo giây có bắt buộc không. Nếu bắt buộc, đây là khoảng thiếu acceptance phải thống nhất riêng hoặc mở rộng có ngân sách; không ghi yêu cầu đã được đáp ứng bằng proxy.


## Phân công và ngân sách

| Thành viên | Thực hiện | Review | Họp | Dự phòng | Tổng giờ |
|---|---|---|---|---|---|
| Nguyễn Bá Duy | 23 | 3 | 3.5 | 4.5 | 34.0 |
| Hoàng Nhật Anh | 23.25 | 3 | 3.5 | 4.25 | 34.0 |
| Phạm Mạnh Hùng | 24.25 | 2 | 3.5 | 3.25 | 33.0 |
| Đỗ Huy Kiên | 13.75 | 1 | 3.5 | 1.75 | 20.0 |
| Nguyễn Đức Cường | 11.75 | 1 | 3.5 | 1.75 | 18.0 |
| Tổng | 96 | 10 | 17.5 | 15.5 | 139 |

## Nguồn kiểm tra

- [YOLO26](https://docs.ultralytics.com/models/yolo26/): Ứng viên mới n/s; benchmark COCO của hãng không chứng minh chất lượng BDD100K.
- [BDD100K model zoo](https://github.com/SysCV/bdd100k-models/blob/main/det/README.md): Detection 10 lớp; kiểm tra checkpoint, framework và provenance train/val.
- [RF-DETR](https://github.com/roboflow/rf-detr): Ứng viên khác kiến trúc, cần adapter và benchmark riêng; chưa chọn làm mặc định.
- [YOLOE](https://docs.ultralytics.com/models/yoloe/): Open-vocabulary; model cục bộ có sẵn không chứng minh đủ BDD10.
- [COCOeval](https://github.com/cocodataset/cocoapi/blob/master/PythonAPI/pycocotools/cocoeval.py): Evaluator AP theo confidence, IoU và category; tách khỏi edit-unit matcher.
- [Fine-tuning YOLO](https://docs.ultralytics.com/guides/finetuning-guide/): Chuyển weights pretrained sang taxonomy mới bằng huấn luyện; không chỉ đổi tên lớp.
- [Colab FAQ](https://research.google.com/colaboratory/faq.html): Tài nguyên có giới hạn; không phụ thuộc GPU/cloud server luôn hoạt động.
- [BDD100K](https://github.com/bdd100k/bdd100k): Dataset, nhãn và công cụ chuyển đổi; xác minh giấy phép/quyền và schema.
- [TIDE](https://arxiv.org/abs/2008.08115): Tham khảo taxonomy lỗi; matcher edit-units của nhóm là định nghĩa riêng.
- [Conformal tutorial](https://arxiv.org/abs/2107.07511): Calibration độc lập; coverage marginal, không bảo đảm OOD.
- [DEIMv2](https://github.com/Intellindust-AI-Lab/DEIMv2): Ứng viên nghiên cứu sau đường cơ sở, cần môi trường và adapter riêng.
- [AutoCVAT local](../../autotools/AutoCVAT/server.py): Mã nguồn snapshot 2.16.0; đã đọc và kiểm chứng logic evaluator, chưa chạy server/CVAT.
