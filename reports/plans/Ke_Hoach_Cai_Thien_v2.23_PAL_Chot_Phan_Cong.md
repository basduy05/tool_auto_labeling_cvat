# Kế hoạch M31 × AutoCVAT — Pre-label Correction Estimator (điều chỉnh v2.23, 09/12/2026)

> **Nguồn:**
> - Biên bản họp mentor 07/12/2026 (`1207.txt`).
> - Paper: R. Sharma, J. T. C. Bersamin, K. Subramanian, *Portable Active Learning for Object Detection* (PAL), CVPR 2026 — đã đọc bản đầy đủ 10 trang (CVF Open Access), [arXiv:2605.10349](https://arxiv.org/abs/2605.10349).
> - Mốc code được bản gốc tham chiếu: AutoCVAT/M31 `v2.22.0` (commit `402bb3f`). Trạng thái gần nhất và các file hiện có được ghi riêng ở mục 3.2 và 5.1; không coi commit cũ là checkout hiện tại.
>
> **Cập nhật trọng tâm ngày 09/12/2026 theo yêu cầu của Nhật Anh:** sản phẩm chính là **ước lượng chất lượng và công sửa pre-label trước khi người dùng sửa**. PAL là thí nghiệm hỗ trợ chọn dữ liệu; mAP của detector không thay thế bằng chứng về estimator.
>
> **Bản này là kế hoạch đang áp dụng**, giữ tên file để các liên kết cũ tiếp tục dùng được. Bản trước điều chỉnh được lưu nguyên byte tại [bản lưu kế hoạch PAL](archive/Ke_Hoach_v2.23_PAL_Truoc_Dieu_Chinh_2026-12-09.md). Chi tiết công thức PAL bên dưới là tài liệu kỹ thuật được giữ lại; ưu tiên công việc theo mục 0, bảng quyết định, mục 5, mục 6 và checklist mục 9 của bản điều chỉnh.
>
> **Mốc lịch sử:** demo 09/12 và hạn bàn giao 10/12/2026 21:15 theo bản cũ; bản điều chỉnh không tự đổi hạn hoặc xác nhận lại giờ demo. Thực hiện theo các mốc bàn giao có điều kiện ở mục 5, không hồi tố công việc chưa xong thành đã hoàn thành.

> **Hướng triển khai bổ sung sau PAL5:** [Hướng sửa bám đề tài — bản đã chỉnh](Huong_Sua_Bam_De_Tai.md). Các mục A0–A3 của tài liệu này cụ thể hóa đầu ra dataset/ảnh/box/lớp, kiểm chứng công sửa và định tuyến; giữ nguyên các công thức và run AL đã làm.

---

## Giải thích thuật ngữ (đọc trước)

Phần này giải thích các từ chuyên ngành dùng trong kế hoạch bằng ngôn ngữ đơn giản, có ví dụ. Thuật ngữ được nhóm theo chủ đề; trong mỗi nhóm, khái niệm cơ bản đứng trước.

### A. Dữ liệu và cách chia dữ liệu

| Thuật ngữ | Giải thích dễ hiểu | Ví dụ trong đề tài |
|---|---|---|
| **Dataset** (bộ dữ liệu) | Tập ảnh kèm nhãn dùng để train hoặc đánh giá model | BDD100K: 100.000 ảnh đường phố có nhãn 10 lớp |
| **Nhãn / GT** (Ground Truth) | Đáp án đúng do con người vẽ: box quanh vật thể + tên lớp | Box quanh một người đi bộ, lớp `pedestrian` |
| **Pre-label** | Nhãn do model tự vẽ trước, người gán nhãn chỉ cần sửa | Tool AutoCVAT chạy YOLO rồi đẩy box lên CVAT |
| **Lớp** (class) | Loại vật thể cần nhận diện | `car`, `pedestrian`, `rider`, `bus`… (BDD có 10 lớp) |
| **Split** (chia tập) | Chia dữ liệu thành các phần riêng biệt, mỗi phần một vai trò | Train / Calib / Test |
| **Tập Train / Pool** | Ảnh dùng để model học. Trong active learning, *Pool* là kho ảnh chưa gán nhãn để chọn ra mà gán | 10.000 ảnh BDD train |
| **Tập Calib** (hiệu chỉnh) | Ảnh dùng để **chọn ngưỡng, chọn tham số** — không dùng để học, không dùng để báo cáo kết quả cuối | Chọn ngưỡng "effort cao" ở mức 85% |
| **Tập Test** | Ảnh dùng cho đợt đánh giá cuối của danh sách model/policy đã khóa; không dùng GT hoặc kết quả Test để chọn model, tham số hay ngưỡng | 1.000 ảnh BDD val, khóa bằng SHA-256 |
| **Khóa tập Test** | Ghi lại mã băm (SHA-256) của danh sách ảnh Test; nếu ai đó sửa danh sách thì mã băm thay đổi và lộ ra ngay | `test.lock.json` |
| **Lộ dữ liệu** (data leakage) | Ảnh test (hoặc ảnh gần giống nó) đã lọt vào lúc train → model "học thuộc đáp án", kết quả đẹp nhưng giả | Model train trên BDD val rồi lại test trên BDD val |
| **Overfit** (học thuộc) | Model làm rất tốt trên dữ liệu đã thấy nhưng kém trên dữ liệu mới | Điểm cao trên 2000 ảnh dev, tụt mạnh khi chạy ảnh thật |
| **Chia theo nhóm** (group split) | Các ảnh cùng một video/cảnh phải nằm **cùng một tập**, vì chúng rất giống nhau | 2 khung hình liên tiếp của một video không được nằm một bên Train, một bên Test |
| **Near-duplicate** (ảnh gần trùng) | Hai ảnh gần như giống hệt nhau (cùng cảnh, lệch vài khung hình) | Phát hiện bằng dHash |
| **dHash / Hamming** | Cách "lấy dấu vân tay" 64-bit của ảnh; đếm số bit khác nhau (khoảng cách Hamming) để biết hai ảnh giống nhau đến đâu | Khác ≤ 6 bit → coi là gần trùng |
| **Seed** | Con số khởi tạo cho phép chọn ngẫu nhiên; cùng seed thì kết quả lặp lại y hệt | `seed = 31` |
| **Provenance** (nguồn gốc) | Hồ sơ cho biết một model/file được tạo ra từ dữ liệu nào, bằng cách nào | `bdd10_best.pt` được train trên tập nào? |
| **Slice / ô điều kiện** | Một nhóm con của dữ liệu theo điều kiện | "pedestrian ban đêm", "rider trời mưa" |
| **Ma trận điểm yếu** | Bảng lớp × điều kiện, mỗi ô ghi model làm tốt/kém đến đâu | Ô `pedestrian × night` có recall thấp nhất |

### B. Model phát hiện vật thể (detector)

| Thuật ngữ | Giải thích dễ hiểu | Ví dụ |
|---|---|---|
| **Detector** | Model nhận ảnh, trả về các box + lớp + độ tin cậy | YOLO11s, RetinaNet |
| **Box / Bounding box** | Hình chữ nhật bao quanh vật thể, gồm toạ độ `x1, y1, x2, y2` | Box quanh chiếc xe |
| **Detection** | Một box mà model dự đoán | Ảnh có 12 detection |
| **Confidence** (độ tin cậy, `conf`) | Số 0–1 cho biết model "chắc" đến đâu rằng box này đúng | `conf = 0.92` rất chắc; `0.35` phân vân |
| **Checkpoint / weights** | File lưu trạng thái model đã train | `weights/bdd10_best.pt` |
| **Pretrained** | Model đã được train sẵn trên bộ dữ liệu lớn khác | YOLO11s pretrained trên COCO |
| **Fine-tune** | Train tiếp model pretrained trên dữ liệu của mình | Fine-tune YOLO11s trên BDD |
| **Epoch** | Một lượt model học hết toàn bộ tập train | 30 epoch = học qua tập train 30 lần |
| **IoU** (Intersection over Union) | Độ chồng nhau giữa hai box: phần giao chia phần hợp, từ 0 (không chồng) đến 1 (trùng khít) | IoU ≥ 0.5 thường coi là "trúng" |
| **NMS** (Non-Maximum Suppression) | Bước lọc cuối của detector: model sinh ra nhiều box chồng lên cùng một vật, NMS giữ box có `conf` cao nhất và xoá các box chồng lên nó | 8 box quanh một xe → còn 1 |
| **Box trước NMS / pre-NMS count** | Các box **trước khi** bị NMS lọc. *Pre-NMS count* = số box thô đã chồng lên một detection cuối. Nhiều box thô dồn vào một chỗ thường nghĩa là có vật thật | Xe thật: 15 box thô; bóng cây bị nhận nhầm: 2 box thô |
| **Threshold** (ngưỡng) | Giá trị cắt để quyết định giữ/bỏ | Bỏ mọi box có `conf < 0.3` |
| **TP** (True Positive) | Box model đoán **đúng**: có vật thật, đúng lớp, IoU đủ lớn | Đoán đúng người đi bộ |
| **FP** (False Positive) | Box model đoán **sai**: không có vật, hoặc sai lớp | Nhận cột điện là người |
| **FN** (False Negative) | Vật thật mà model **bỏ sót** | Không phát hiện người trong bóng tối |
| **Precision** | Trong các box model đưa ra, bao nhiêu % đúng (= TP / (TP + FP)) | 90% box đưa ra là đúng |
| **Recall** | Trong các vật thật, model tìm được bao nhiêu % (= TP / (TP + FN)) | Tìm được 70% số người đi bộ |
| **AP / mAP** | Điểm tổng hợp precision–recall cho một lớp (AP), trung bình các lớp (mAP). **mAP@0.5** = tính với ngưỡng IoU 0.5 | mAP@0.5 = 46.7% |
| **COCOeval** | Bộ công cụ chuẩn để tính AP/mAP | Dùng trong `evaluator.py` |
| **TTA** (Test-Time Augmentation) | Chạy model thêm trên ảnh lật/biến đổi rồi so kết quả, để đo độ ổn định | flip-TTA trong v2.22 |

### C. Active learning (học chủ động) — khung của paper PAL

| Thuật ngữ | Giải thích dễ hiểu | Ví dụ |
|---|---|---|
| **Active learning (AL)** | Thay vì gán nhãn hết, **để thuật toán chọn ảnh nào đáng gán nhãn nhất**, gán xong thì train lại, rồi chọn tiếp | Từ 10.000 ảnh, mỗi vòng chỉ gán 250 ảnh "đáng giá" |
| **Vòng AL** (round) | Một chu kỳ: train → chạy model trên kho ảnh → chọn ảnh → gán nhãn → thêm vào tập train | 5 vòng: 250 → 500 → … → 1250 ảnh |
| **Ngân sách** (budget, `b`) | Số ảnh được phép gán nhãn trong một vòng | `b = 250` |
| **Oracle** | Người (hoặc GT có sẵn) đóng vai gán nhãn cho ảnh được chọn | Trong thí nghiệm: lấy luôn nhãn BDD |
| **Random** (baseline) | Cách chọn đối chứng đơn giản nhất: chọn ảnh ngẫu nhiên | Mọi phương pháp phải thắng được Random |
| **Entropy** (baseline) | Chọn ảnh mà model "phân vân" nhiều nhất, đo bằng entropy | Cách chọn đối chứng thứ hai |
| **Baseline** | Phương pháp đối chứng để so sánh | Random, Entropy, PPAL |
| **Ablation** | Thí nghiệm bỏ bớt từng thành phần để xem thành phần đó đóng góp bao nhiêu | Bỏ GUIDE, chỉ giữ LIUS |
| **Uncertainty** (độ bất định) | Mức độ model không chắc chắn | `conf ≈ 0.5` → bất định cao |
| **Diversity** (độ đa dạng) | Các ảnh được chọn khác nhau, không trùng lặp | Không chọn 10 ảnh cùng một ngã tư |
| **Class imbalance** (mất cân bằng lớp) | Có lớp rất nhiều mẫu, có lớp rất ít | `car` hàng trăm nghìn, `train` chỉ vài trăm |

### D. Các thành phần của PAL

| Thuật ngữ | Giải thích dễ hiểu | Vai trò |
|---|---|---|
| **PAL** (Portable Active Learning) | Phương pháp chọn ảnh của paper CVPR 2026. "Portable" = chỉ cần đầu ra của model, cắm vào detector nào cũng được | Phương pháp cho nhánh AL hỗ trợ |
| **Entropy** (Shannon) | Con số đo mức "phân vân". Với xác suất `p`: `−[p·log p + (1−p)·log(1−p)]`. Lớn nhất khi `p = 0.5`, bằng 0 khi `p = 0` hoặc `1` | Model chắc chắn → entropy ≈ 0 |
| **Logistic regression** | Mô hình rất đơn giản (3 tham số) cho ra xác suất 0–1 từ vài đặc trưng | Dự đoán box là TP hay FP |
| **CLC** (Class-specific Logistic Classifier) | Mỗi lớp một logistic regression riêng, học từ ảnh đã có nhãn: "với `conf` và *pre-NMS count* thế này thì box có khả năng là TP bao nhiêu?" | 10 CLC cho 10 lớp |
| **Ranh giới quyết định** | Đường phân chia vùng "TP" và "FP" mà CLC học được | Box nằm sát ranh giới = khó nhất |
| **LIUS** | Entropy của xác suất TP do CLC dự đoán. LIUS cao = box nằm sát ranh giới TP/FP = model phân vân nhất | → **difficulty** |
| **Class budget** (`r_c`, `b_c`) | Chia ngân sách theo lớp: lớp càng hiếm thì `r_c` càng lớn và được nhiều suất chọn (`b_c`) hơn | → **relevance** |
| **GUIDE** | Nhóm 3 tín hiệu đo ở mức **cả ảnh** (CWIE, RCDI, RCSP), bổ sung cho LIUS (mức từng box) | Chiếm 10% điểm |
| **CWIE** | Tổng entropy các box trong ảnh, có nhân trọng số lớp hiếm. Cao = ảnh có nhiều box khó | → **difficulty** mức ảnh |
| **RCDI** | Tổng trọng số `r_c` của các lớp khác nhau có trong ảnh. Cao = ảnh chứa nhiều lớp, nhất là lớp hiếm | → **relevance** |
| **Embedding** | Vector số đại diện cho nội dung ảnh; hai ảnh giống nhau có vector gần nhau | Vector 768 chiều từ ViT |
| **ViT / CLIP / DINOv2** | Các model mã hoá ảnh thành embedding. Paper dùng ViT (tốt nhất ở các vòng đầu) | `google/vit-base-patch16-224` |
| **Cosine similarity** | Độ giống nhau giữa hai embedding, từ −1 đến 1; gần 1 = rất giống | 0.98 → hai ảnh gần như giống hệt |
| **RCSP** | Xếp ảnh theo LIUS; ảnh hạng 1 được 1 điểm; ảnh sau bị trừ điểm nếu giống ảnh đứng trước nó. **Thay cho việc chia K cụm** | → **novelty** |
| **Min-max** (chuẩn hoá) | Đưa các giá trị về khoảng 0–1 để cộng được với nhau | `(x − min) / (max − min)` |
| **α, β, γ** | Trọng số khi cộng điểm: `0.9·LIUS + 0.02·RCSP + 0.04·(CWIE + RCDI)` | Paper chọn sẵn, nhóm không chỉnh |

### E. Đầu ra của tool (yêu cầu của mentor)

| Thuật ngữ | Giải thích dễ hiểu |
|---|---|
| **Difficulty** (độ khó) | Model phân vân với ảnh này đến đâu |
| **Novelty** (độ mới) | Ảnh này khác những ảnh đã gán nhãn đến đâu |
| **Relevance** (độ liên quan) | Ảnh này có chứa thứ quan trọng (lớp hiếm, điều kiện đang yếu) không |
| **pal_score** | Điểm ưu tiên **chọn ảnh để gán nhãn/train** theo công thức PAL. Điểm cao = ảnh đáng học. **Không phải** điểm công sửa |
| **Priority level** (mức ưu tiên) | `low / medium / high` chia theo phân vị của `pal_score`; chỉ dùng cho active learning |
| **Quality score** | Điểm 0–100 ước lượng chất lượng của **các box đang có** (trung bình xác suất TP). Không nhìn thấy vật bị bỏ sót (FN). Ảnh không có box → `null` |
| **Expected FP** | Số box ước tính sẽ phải xoá/sửa, tính trên các box đang có |
| **Công sửa** (edit burden, `B_full`) | Số thao tác tham chiếu do matcher suy ra khi đối chiếu với GT: **xoá** box thừa, **thêm** vật bị thiếu, **đổi lớp**, **chỉnh hình học** box lệch. Đếm bằng matcher T-04 đã chốt, mỗi box/GT chỉ được tính một lần |
| **Effort level** (mức công sửa) | `low / medium / high` theo công sửa. **Chỉ được gọi là mức công sửa sau khi đã đối chiếu với công sửa thực tế**; trước đó phải ghi là *effort proxy* (ước lượng gián tiếp) |
| **Proxy** | Đại lượng thay thế, ước lượng gián tiếp, chưa được kiểm chứng là đo đúng thứ cần đo |
| **Decision** | `review` (cần người kiểm tra) / `train` (đáng đưa vào train) / `auto-accept` (chỉ dùng khi đã kiểm chứng). Không suy ra "điểm thấp → model đã tốt → skip" |
| **Brier score** | Sai số bình phương trung bình giữa xác suất dự đoán và kết quả thật (0/1). Càng nhỏ càng tốt; đo xem `p_tp` có "nói thật" không |
| **Biểu đồ hiệu chuẩn** (calibration / reliability plot) | Chia box theo `p_tp` (0–0.1, 0.1–0.2…), so với tỷ lệ TP thật trong mỗi nhóm. Model chuẩn thì các điểm nằm trên đường chéo |
| **Biến thể ứng dụng** | Công thức đã chỉnh so với paper gốc để dùng trong CVAT. Không được dùng để tuyên bố "đã tái lập nguyên bản PAL" |

### F. Đánh giá và kiểm chứng

| Thuật ngữ | Giải thích dễ hiểu | Ví dụ |
|---|---|---|
| **Spearman ρ** | Hệ số tương quan theo thứ hạng (−1 đến 1): ảnh tool chấm "khó" có thật sự cần sửa nhiều không | ρ = 0.6 → tương quan khá tốt |
| **Precision@k** | Trong `k` ảnh tool xếp đầu, bao nhiêu % thật sự có lỗi | Precision@100 = 0.58 |
| **OC-cost** | Thước đo chuẩn (CVPR 2022) cho "chi phí sửa" dự đoán thành GT của từng ảnh | Dùng làm công sửa thật |
| **ObjectLab** | Phương pháp của Cleanlab chấm điểm chất lượng nhãn từng ảnh | Baseline để so quality score |
| **Fault injection** (tiêm lỗi) | Cố ý làm hỏng nhãn theo kịch bản biết trước, rồi xem tool có bắt được không | Dịch box 50%, đổi `pedestrian` → `rider` |
| **Recall bắt lỗi** | Trong các lỗi đã tiêm, tool phát hiện được bao nhiêu % | Bắt được 80% lỗi "thiếu box" |
| **Tỷ lệ báo nhầm** (false alarm) | Tool báo lỗi trên ảnh thực ra không có lỗi | 5% ảnh sạch bị báo nhầm |
| **mean ± std** | Trung bình ± độ lệch chuẩn khi chạy lại nhiều seed | 46.7 ± 0.2 |
| **Unit test** | Đoạn code nhỏ kiểm tra một hàm cho kết quả đúng với ví dụ tính tay | Entropy của `p = 0.5` phải bằng `log 2` |

### G. Công cụ và hạ tầng

| Thuật ngữ | Giải thích |
|---|---|
| **CVAT** | Phần mềm gán nhãn ảnh/video mã nguồn mở; AutoCVAT là extension/widget gắn vào CVAT |
| **Ultralytics** | Thư viện Python chạy và train YOLO |
| **Colab / GPU T4** | Máy chủ Google có GPU miễn phí/trả phí để train model |
| **Endpoint** | Một địa chỉ API của server, ví dụ `/m31/pal/score` |
| **Widget / M31 Hub** | Giao diện của tool trong CVAT / trang web cục bộ |
| **Schema** | Quy ước cấu trúc file JSON đầu ra (tên trường, kiểu dữ liệu) |
| **SHA-256** | Mã băm "dấu vân tay" của file; file thay đổi một byte thì mã băm đổi hoàn toàn |
| **Manifest** | File liệt kê ảnh nào thuộc tập nào, kèm đường dẫn và mã băm |
| **Hợp đồng dữ liệu** (S1/S2/S3) | Thoả thuận cố định về tên trường và định dạng file trao đổi giữa các luồng việc, để mọi người code song song mà không phải chờ nhau |
| **Fixture** | Bộ dữ liệu mẫu nhỏ, giả lập đúng định dạng thật, dùng để code và test khi dữ liệu thật chưa có |
| **Mock** | Endpoint/hàm giả trả về dữ liệu mẫu, để giao diện chạy được trước khi backend xong |
| **Đường găng** (critical path) | Chuỗi việc phụ thuộc nhau dài nhất; chậm ở đây thì cả dự án chậm |
| **Code freeze** | Mốc thời gian sau đó chỉ sửa lỗi, không thêm tính năng mới |

### Hình dung toàn bộ luồng bằng một câu

> Model chạy trên kho ảnh → với mỗi box, **CLC** đoán xác suất box đúng → **LIUS** đo model phân vân đến đâu (**difficulty**) → **RCDI / class budget** ưu tiên lớp hiếm (**relevance**) → **RCSP** loại ảnh trùng lặp (**novelty**) → cộng điểm ra **pal_score / priority level** để **chọn ảnh train**. Song song, **quality score** và **công sửa** (đo bằng matcher T-04) cho biết ảnh cần **review** đến mức nào.
>
> Hai câu hỏi tách biệt: *"Ảnh nào đáng học?"* (pal_score) và *"Ảnh nào tốn công sửa?"* (effort). Không dùng điểm của câu này để trả lời câu kia khi chưa kiểm chứng.

---

## 0. Tóm tắt một trang

### Mục tiêu chính

Xây dựng **Pre-label Correction Estimator** cho AutoCVAT: từ ảnh, pre-label và metadata inference, ước lượng chất lượng các box hiện có và mức công sửa dự kiến để người dùng ưu tiên review. Lúc sử dụng không có GT; GT chỉ dùng để tạo mục tiêu huấn luyện và đánh giá offline.

Ba câu hỏi sản phẩm phải trả lời:
1. Các box hiện có đáng tin đến đâu?
2. Ảnh dự kiến cần bao nhiêu thao tác sửa, hoặc có tín hiệu cần sửa nhiều/ít đến mức nào?
3. Ảnh nào nên được đưa lên trước trong hàng đợi review?

**Đầu ra chính:** `p_tp`, `quality_score`, `expected_fp`, dự đoán số thao tác sửa khi có estimator hợp lệ, trạng thái ước lượng, lý do và ưu tiên review. Các trường chưa có bằng chứng giữ `null/not_run` hoặc ghi rõ proxy. Số thao tác không phải số phút.

### Vai trò các thành phần

| Thành phần | Vai trò trong đề tài | Bằng chứng cần có |
|---|---|---|
| YOLO11s | Tạo pre-label làm đầu vào | mAP/Precision/Recall mô tả detector và phân tích lỗi |
| CLC / quality estimator | Ước lượng box đúng và chất lượng box hiện có | Brier, reliability diagram, so confidence thô |
| Correction estimator | Ước lượng công sửa và xếp hàng review | Sai số so `B_full`, Spearman, Precision@k, baseline |
| PAL | Chọn ảnh để cải thiện dữ liệu/model | Thí nghiệm AL thu nhỏ, đặt sau kết quả estimator |
| CVAT | Nơi người dùng xem và sửa nhãn | Luồng chạy thật và đầu ra giải thích được; giữ nguyên giao diện hiện có |

### Thứ tự ưu tiên mới

**Khóa đầu ra và checkpoint → dựng mục tiêu công sửa → estimator/baseline → đánh giá và hàng đợi review → tích hợp → báo cáo; AL chạy song song với phần chính.**

Giữ nguyên các vòng PAL/Random đã làm, cấu hình 20 epochs và chuỗi checkpoint. Hoàn tất PAL vòng 5 đã chuẩn bị. Entropy vẫn thuộc bộ so sánh AL đã cam kết, nhưng việc còn thiếu Entropy không chặn P4/P5 đánh giá estimator. Bản train riêng tối đa 50 epochs là tối ưu model cho tool, có output riêng và không thay kết quả AL.

### Phạm vi và giới hạn phải công khai

- `quality_score = 100*mean(p_tp)` chỉ đánh giá các box đã có; không đo độ đầy đủ của annotation.
- `expected_fp` chỉ là số box sai kỳ vọng theo định nghĩa TP/FP; không tự trở thành tổng công sửa, không suy ra số lần đổi lớp/chỉnh hình học và không thấy FN.
- `B_full` là mục tiêu tham chiếu gồm thêm/xóa/đổi lớp/chỉnh box. Mô hình dự đoán `B_full` phải học và được đánh giá riêng.
- Không mặc định ảnh không detection là ảnh tốt hoặc công sửa bằng 0. Dùng `review`, ước lượng chưa hỗ trợ để `null` và báo riêng nhóm này.
- Không sử dụng GT trong input inference của estimator. Chia nhóm, khóa Test và truy vết checkpoint vẫn là điều kiện bắt buộc.
- Kết quả đang có là Calib và một seed; chưa công bố năng lực correction estimator trên Test khi chưa có báo cáo tương ứng.

---

## Quyết định đã chốt (08/12) và điều chỉnh áp dụng từ 09/12/2026

Bảng này thay phần ưu tiên và lịch của bản cũ. Các cấu hình thí nghiệm đã chạy được giữ nguyên, không hồi tố thay checkpoint hoặc nhãn.

| Mã | Nội dung áp dụng |
|---|---|
| Q1 | Thực hiện theo mốc bàn giao ở mục 5; giờ demo/hạn lịch sử không được coi là chứng cứ đã hoàn thành công việc. |
| Q2–Q3 | P1 Nguyễn Bá Duy; P2 Hoàng Nhật Anh; P3 Cường; P4 Phạm Mạnh Hùng; P5 Đỗ Huy Kiên. Phân công tiếp theo ở mục 5.2. |
| Q4 | P2 hiện chạy Kaggle. Không đổi môi trường thí nghiệm đang hoạt động chỉ để khớp lịch Colab cũ. |
| Q5–Q6 | AL: YOLO11s COCO, Pool10000/Calib500/Test1000, 250→500→750→1000→1250, 20 epochs, imgsz640, seed31, `last.pt`; giữ cùng recipe và khởi tạo COCO mỗi vòng. |
| Q7 | Không áp dụng lại quy tắc cắt pool theo ước tính của ngày 08/12 cho các run đã chạy. Thay đổi protocol phải là thí nghiệm mới. |
| Q8 | Giữ S1–S4 và schema v1; bổ sung có namespace trong `extensions`, không thay nghĩa trường lõi. |
| Q9 | Giữ cấu hình PAL, CLC, ViT và `per_session_cap=null` đã dùng; không thay lựa chọn ảnh để làm đẹp kết quả. |
| Q10 | `B_full` theo T-04: pair IoU0.50, keep IoU0.75, Hungarian 1:1; TP/FP CLC dùng same-class IoU0.50, greedy theo confidence. Hai matcher có vai trò khác nhau. |
| Q11 | Giữ điều kiện bật `effort_level`: Spearman ρ≥0.5 và p<0.01 với `B_full` trên Test cho điểm có chiều **cao = nhiều công sửa**, với ngưỡng đã khóa trên Calib. Không đạt thì giữ proxy; không chỉnh ngưỡng lại bằng Test. Quality score cao = tốt nên cần diễn giải dấu tương quan ngược. |
| Q12 | `priority_level` PAL chỉ nói về chọn train, không phải review. Phân vị 50%/85% Calib giữ cho nhánh PAL; ưu tiên review cần policy riêng khóa trên Calib. |
| Q13 | Báo toàn bộ 10 lớp và nhóm lỗi chính trước; `pedestrian × night` là slice dự kiến, chỉ công bố nếu có metadata, đủ mẫu và phân tích theo điều kiện đã chốt. Không tự gán thuộc tính night. |
| Q14 | Demo cốt lõi: pre-label → điểm chất lượng/công sửa hoặc proxy → hàng đợi review có lý do; kèm bảng kiểm chứng. AL và Fig.2/3 là phần hỗ trợ. |
| Q15 | Không sửa giao diện theo yêu cầu của Nhật Anh. Tích hợp dùng backend/CLI/export và khả năng hiển thị sẵn có; không thêm widget mới trong lần điều chỉnh này. |
| Q16–Q18 | OC-cost, ObjectLab, encoder mới, seed thêm và thư viện bổ sung chỉ triển khai sau các phép đo chính; không bắt buộc cài thư viện khi chưa dùng. |
| Q19 | Giữ quy tắc không commit dữ liệu/weights và không đụng thay đổi ngoài phạm vi; trạng thái commit cần kiểm thực tế khi thực hiện, không dùng danh sách file cũ như trạng thái hiện tại. |
| Q20 | Khóa estimator/model/config/matcher/baseline/phạm vi và cách xử lý ảnh không detection trước đợt Test cuối. Đánh giá nhiều checkpoint đã kê trước được phép; không lựa chọn cấu hình dựa trên Test. |
| Q21 | Train tối ưu riêng cho tool: L1250+Calib500, tối đa50 epochs, patience10, `best.pt` theo Calib. Checkpoint mới cần S1 mới và estimator tương thích; không ghép CLC của checkpoint cũ để công bố kết quả. |

---

## 1. Góp ý của mentor → yêu cầu cụ thể

| # | Mentor nói | Yêu cầu nhóm phải đáp ứng | Bằng chứng nộp kèm |
|---|---|---|---|
| M1 | Dữ liệu chia ngẫu nhiên, model học luôn tập test → overfit | Truy nguồn checkpoint, chia lại dữ liệu theo nhóm, khóa tập Test, gán trạng thái cho từng số liệu cũ | Báo cáo leakage, bảng trạng thái số liệu, bảng số trước/sau |
| M2 | Phạm vi rộng quá (data mining, catalog…) | Chốt 1–2 lớp × điều kiện cụ thể dựa trên dữ liệu | Ma trận điểm yếu + `scope_v2.23.json` |
| M3 | "Bám chắc phương pháp có sẵn, implement đúng kết quả paper rồi mới mở rộng" | Giữ công thức PAL cho nhánh AL; phân biệt với phương pháp ước lượng công sửa và bằng chứng riêng của estimator | Unit test, nguồn công thức, baseline và bảng đánh giá từng nhiệm vụ |
| M4 | "Vì sao 10 cụm, không phải 20, 30? Chia xong thì làm gì?" | Bỏ K tùy ý; dùng RCSP; nếu vẽ cụm thì chọn k có căn cứ | Biểu đồ silhouette, UMAP, hình kiểu Fig. 2 và Fig. 3 của paper |
| M5 | "Ra được 3 con số difficulty, novelty, relevance → effort level; thấp thì không train, cao thì train" | Đầu ra mỗi ảnh có đủ 3 số + `pal_score` / `priority_level` (chọn train) + quality score / effort proxy (công sửa), định nghĩa rõ từng trường | JSON/CSV đầu ra, khả năng hiển thị sẵn có, bảng kiểm chứng ở Bước 6 |
| M6 | "Mục tiêu là quality score, đừng lạc sang mAP model" | Sản phẩm chính là điểm chất lượng, dự đoán công sửa và ưu tiên review; mAP là bằng chứng cho detector/AL | Mở đầu kết quả bằng Brier, sai số công sửa và xếp hạng review so baseline |

---

## 2. Paper PAL — tài liệu kỹ thuật cho nhánh AL hỗ trợ

### 2.1 Bài toán (Sec. 3.1)

- `U` = tập chưa gán nhãn, `L` = tập đã gán nhãn (khởi tạo ngẫu nhiên), `U ∩ L = ∅`.
- Mỗi vòng `r`: chọn `S_r ⊆ U_r` với `|S_r| = b` (ngân sách). Sau khi gán nhãn: `L_{r+1} = L_r ∪ S_r`, `U_{r+1} = U_r − S_r`. Train lại detector trên `L_{r+1}`.
- PAL **chỉ dùng đầu ra inference** (box, confidence, class, số box trước NMS) và embedding ảnh. Không đụng vào bên trong detector. Vì vậy PAL lắp được vào adapter hiện tại của AutoCVAT.

### 2.2 LIUS — độ bất định từng box (Sec. 3.2.1)

1. Chạy inference trên cả `L` và `U`. Với mỗi detection lấy: **pre-NMS count**, **confidence**, **class**.
   - *Pre-NMS count:* lấy toàn bộ box trước NMS của ảnh. Sau NMS, gán mỗi box trước NMS cho detection cuối theo ngưỡng IoU. Số box được gán chính là pre-NMS count.
2. Với detection trên `L`: ghép với GT để biết **TP hay FP**.
3. Với mỗi lớp `c`, train một logistic regression (CLC):
   `P(Y=1|x) = 1 / (1 + exp(−(β0 + β1·x1 + β2·x2)))`, với `x1` = pre-NMS count, `x2` = confidence.
4. Với mỗi detection `j` trên `U`: `LIUS = −[p·log p + (1−p)·log(1−p)]`, với `p = P(Y=1|x_j)`.
   - Entropy cao nghĩa là box nằm sát ranh giới TP/FP, model "phân vân" nhất.
5. **Class budget:**
   - `r_c = 1 − 0.5·(n_c,l / N_l + n_c,u / N_u)`, trong đó `n` là số detection của lớp `c` và `N` là tổng số detection.
   - `b_c = min(n_c,u, b · r_c / Σ r)`. Lớp hiếm được nhiều ngân sách hơn.
6. Mỗi lớp lấy **top `2·b_c` ảnh** chứa detection có LIUS cao nhất của lớp đó, rồi đưa sang GUIDE.

### 2.3 GUIDE — tín hiệu mức ảnh (Sec. 3.2.2)

| Tín hiệu | Công thức | Chuẩn hóa | Ý nghĩa |
|---|---|---|---|
| **CWIE** | `−Σ_{i∈O} r_{c_i} · Σ_j p_ij·log p_ij` (O = các object phát hiện trong ảnh) | min-max trên `2·b_c` ứng viên, `X_min = 0`, `X_max` = giá trị lớn nhất | Ảnh có nhiều object khó, có trọng số theo độ hiếm của lớp |
| **RCDI** | `Σ_{k∈K} r_k` (K = các lớp duy nhất trong ảnh) | min-max như trên | Ảnh có nhiều lớp, nhất là lớp hiếm |
| **RCSP** | Xếp ứng viên theo LIUS giảm dần. Ảnh hạng 1: RCSP = 1. Ảnh hạng `i`: `1 − max_{m<i} cos(e_i, e_m)` | đã nằm trong [0,1] | Ảnh giống ảnh xếp trên thì bị phạt. Chỉ ảnh hạng thấp hơn bị phạt |

- Embedding: ViT pretrained (paper dùng [25], trong ablation gọi là "Google ViT"). Paper cho thấy ViT tốt hơn CLIP và DINOv2 ở các vòng đầu.

### 2.4 Điểm chọn cuối (Sec. 3.2.3)

`Score(I) = α·LIUS(I_j) + γ·RCSP(I) + β·(CWIE(I) + RCDI(I))`

- `α = 0.9`, `β = 0.04`, `γ = 0.02`, nên `d = 2β + γ = 0.1` và `α + d = 1`.
- `LIUS(I_j)`: LIUS của object `j` có điểm cao nhất thuộc lớp `c`, tức là lý do ảnh `I` được đưa vào danh sách ứng viên.
- Với mỗi lớp `c`: chọn **top `b_c`** ảnh theo `Score`.

### 2.5 Thiết lập thí nghiệm của paper

| Mục | Giá trị |
|---|---|
| Inference cho LIUS (RetinaNet, YOLO11s) | 1000 box trước NMS, NMS IoU 0.5, score threshold 0.3 |
| YOLOX-Tiny | NMS 0.5, conf 0.3, 50 epoch, MixUp, batch 64 |
| YOLO11s | hyper-parameter mặc định, 50 epoch |
| BDD100K | pool 70k train, đánh giá trên 10k val; khởi tạo 2.5%, +2.5%/vòng, 4 vòng (đến 12.5%) |
| Metric | BDD/VOC: mAP@0.5; COCO: AP@0.5:0.95 |
| Lặp lại | 3 seed với tập khởi tạo khác nhau, lấy trung bình ± std |
| Baseline Entropy trên BDD | Độ bất định của ảnh = **tổng entropy phân lớp** của mọi detection (theo PPAL) |

**Kết quả tham chiếu (Table 1, BDD, mAP@0.5 %, vòng 1→5):**

| Detector | Random | Entropy | PPAL | PAL |
|---|---|---|---|---|
| RetinaNet | 26.8 → 42.2 | 26.8 → 44.8 | 26.8 → 45.5 | 26.8 → **46.7** |
| YOLOX-Tiny | 9.9 → 11.5 | 9.9 → 12.2 | — | 9.9 → **13.3** |

YOLO11s trên COCO (Table 3, AP@0.5:0.95, vòng 2→5): Random 4.1 / 6.7 / 8.7 / 10.7, PAL **5.1 / 7.9 / 10.2 / 12.2**. PAL hơn Random ≥ +1 AP ở mọi vòng.

### 2.6 Ablation trong paper → cách nhóm dùng

| Ablation | Kết quả paper | Áp dụng cho M31 |
|---|---|---|
| Bỏ từng thành phần GUIDE | Mất mAP ở các vòng đầu; bỏ **CWIE** mất nhiều nhất. Vòng cuối, bỏ RCSP/CWIE lại tốt hơn một chút | Giữ đủ GUIDE; báo cáo ablation thu nhỏ nếu kịp |
| Chỉ dùng LIUS (`d = 0`) | Vòng đầu kém rõ rệt; vòng cuối gần bằng PAL | Chạy làm ablation chính, rẻ nhất |
| Thay trọng số GUIDE | `d = 0.1` gần tối ưu | Giữ nguyên 0.1, không tinh chỉnh |
| Dữ liệu train CLC | Train CLC trên tập validation riêng gần như không cải thiện so với train trên tập train | Mặc định train CLC trên `L`. Ghi lại rủi ro thiên lệch (detector đã thấy `L`) |
| Encoder | ViT > CLIP, DINOv2 ở các vòng đầu | Mặc định ViT; CLIP chỉ là đối chứng |
| Loại classifier | XGBoost **overfit**, nhất là lớp hiếm; logistic tốt hơn | Giữ logistic. Đây cũng là bài học trực tiếp cho vấn đề overfit mentor nêu |

### 2.7 Hình trong paper nên làm lại (trả lời yêu cầu "visualize" của mentor)

- **Fig. 2:** scatter TP/FP theo (confidence, pre-NMS count) cho một lớp hiếm qua các vòng 1–4, kèm ranh giới quyết định của CLC.
  - Nhóm làm lại cho lớp đã chọn ở Bước 1, ví dụ `pedestrian` ban đêm hoặc `bus`/`rider`.
- **Fig. 3:** không gian đặc trưng tô màu theo LIUS; viền trắng đánh dấu top-100 box được chọn; vùng được chọn dịch chuyển qua các vòng.
- *(Mở rộng, nếu còn thời gian)* **Fig. 6:** so ranh giới của XGBoost và logistic để minh hoạ chuyện overfit.

### 2.8 Chi tiết paper không nói rõ — nhóm tự chọn và ghi vào báo cáo

| Điểm chưa rõ | Lựa chọn của nhóm | Lý do |
|---|---|---|
| Ngưỡng IoU khi gán box trước NMS | 0.5, cùng lớp | Trùng với NMS IoU của paper |
| Cách tính 1000 box trước NMS với YOLO11 | Top-1000 theo score sau khi lọc `conf ≥ 0.3`, trước NMS | Khớp cấu hình RetinaNet/YOLO11s trong paper |
| `p_ij` trong CWIE (YOLO chỉ trả một xác suất) | Entropy nhị phân của confidence: `−[p log p + (1−p) log(1−p)]` | YOLO11 dùng sigmoid độc lập cho từng lớp |
| `Σ b_c < b` khi bị `min()` cắt | Chia phần dư cho các lớp còn ứng viên, theo tỷ lệ `r_c` | Đảm bảo dùng hết ngân sách `b` |
| Một ảnh lọt vào ứng viên của nhiều lớp | Chỉ tính một lần; ưu tiên lớp có `r_c` cao hơn | Không tính trùng ngân sách |
| Lớp quá ít mẫu để train CLC (paper có nhắc với COCO) | Dùng CLC chung của mọi lớp nếu lớp có < 20 detection hoặc < 5 mẫu ở một nhãn | Tránh lỗi fit và tránh overfit |
| Chuẩn hóa feature | `x1 = log1p(count)`, `x2 = conf`, chuẩn hóa z-score | Logistic hội tụ ổn định |

### 2.9 PAL gốc và biến thể ứng dụng cho CVAT — tách bạch

Thí nghiệm active learning ở Bước 5 dùng **PAL gốc** (cột 2, kèm các lựa chọn ở mục 2.8). Phần chấm điểm trong CVAT ở Bước 4 dùng **biến thể ứng dụng** (cột 3). Kết quả của biến thể **không được** dùng để tuyên bố "đã tái lập nguyên bản PAL".

| Thành phần | PAL gốc (paper) | Biến thể ứng dụng M31 | Lý do điều chỉnh |
|---|---|---|---|
| Pre-NMS count | Đếm box trước NMS, gán theo IoU (ngưỡng không nêu) | Top-1000 sau `conf ≥ 0.3`, gán cùng lớp IoU ≥ 0.5; dự phòng: predict lại với `iou=0.99` (xấp xỉ) | Ultralytics không trả box trước NMS |
| CWIE | Entropy phân lớp đa lớp `Σ_j p_ij log p_ij` | Entropy nhị phân của confidence | YOLO11 chỉ trả một xác suất cho mỗi box |
| RCSP / novelty | So với **các ứng viên xếp hạng cao hơn trong cùng lớp** (chỉ dùng khi chọn batch) | `novelty = 1 − max cos` so với **toàn bộ ảnh đã gán nhãn** | Khi chấm từng ảnh trong CVAT không có "batch ứng viên"; cần biết ảnh có khác những gì model đã học không |
| difficulty | Không có trường riêng; LIUS và CWIE là hai thành phần riêng | `difficulty` = LIUS lớn nhất trong ảnh (chỉ để **hiển thị**) | Mentor cần 3 con số dễ đọc |
| relevance | Không có trường riêng; class budget + RCDI | `relevance` = RCDI (min-max) | Như trên |
| Điểm tổng | `0.9·LIUS + 0.02·RCSP + 0.04·(CWIE + RCDI)` | **Giữ nguyên công thức gốc** trên các thành phần gốc; 3 trường hiển thị không được cộng lại thêm lần nữa | Tránh tính CWIE hai lần |
| Chọn ảnh | Top `b_c` mỗi lớp, ứng viên `2·b_c` | Giống gốc khi chọn batch; khi chấm từng ảnh thì chỉ xuất điểm, không chọn | — |

---

## 3. Dữ liệu lịch sử và code cần đối chiếu

### 3.1 Dữ liệu lịch sử trước khi chia lại

Các số liệu dưới đây là bối cảnh của bản kế hoạch gốc, không phải bộ chia hiện hành. Thí nghiệm hiện hành dùng P4 revision4af1fc3: Pool10000/Calib500/Test1000, hash và trạng thái ở mục5.1. Không dùng artifact 2000 ảnh cũ làm bằng chứng mới nếu chưa kiểm lại provenance.

- 2000 ảnh, **đều lấy từ BDD100K `val`**. Chia: MetaTrain 1000 / Tune 400 / Calib 300 / Test 300. Seed 31.
- `scene_id` = **tên keyframe của chính ảnh** (`scene_id_source = bdd100k_keyframe_name`). Mỗi ảnh là một nhóm riêng, nên `GroupKFold(scene_id)` thực chất vẫn là chia ngẫu nhiên theo ảnh.
- Detector `weights/bdd10_best.pt` có provenance `unverified` trong T-02 (sau đó T-03 ghi đã xác minh SHA). Tuy vậy, **chưa có bằng chứng checkpoint này không được train hoặc được chọn trên BDD val**.
  - Nếu checkpoint đã học hoặc được chọn trên val, cả 2000 ảnh dev đều không còn là dữ liệu chưa thấy. Đây là nghi vấn số 1 cho chuyện "lộ dữ liệu" mentor nói.
- Luồng SAM 3 critic chưa đi qua cổng kiểm tra leakage (`check_grouped_split_leakage`).

### 3.2 Code hiện có và phần cần nhận từ các luồng

| File / thành phần | Trạng thái tại lần điều chỉnh | Việc tiếp theo |
|---|---|---|
| `m31_core/estimator.py` | Có code quality score, dự đoán edit burden và interval | Kiểm artifact, detector identity, scope và provenance trước khi tái dùng |
| `m31_core/ml_estimator.py`, `router_rules.py` | Có guard model/config và phân biệt heuristic/ML | Giữ guard; không gắn output heuristic với nghĩa tổng công sửa khi chưa fit |
| `tools/m31_t13/`, `tools/m31_t14/` | Có luồng fit/evaluation trước đây | P3/P5 đánh giá khả năng tái dùng; không suy ra đã đạt trên split mới |
| `tools/m31_t04_compare/` | Có matcher snapshot và phép đối chiếu T-04 | P4 kiểm version/chính sách rồi tạo target mới đúng S1 |
| `tools/pal_al_loop.py`, `tools/p2/`, `tools/baselines/` | Luồng AL/prepare/train đã dùng cho handoff | Giữ recipe và chuỗi hash, tiếp tục theo trạng thái thực tế |
| `tools/validate_pal_contract.py` | Validator S1–S4 hiện có | Không gọi bundle S2 rỗng là post-selection passed; adapter bổ sung cần kiểm riêng |
| `m31_core/pal/`, `tools/pal_select.py`, `tools/eval_v223.py` | Chưa có tại checkout được kiểm trong lần điều chỉnh; có đầu ra P3 từ ZIP | Nhận đúng source/artifact từ người phụ trách, review và tích hợp trước khi gọi endpoint đã chạy |
| `notebooks/Tool_Model_Train_Kaggle.ipynb` | Bản train tối ưu riêng đã tạo, chưa có kết quả GPU | Output riêng; kiểm estimator tương thích nếu dùng checkpoint mới |

Bảng này mô tả sự hiện diện và việc cần kiểm, không xác nhận endpoint đang chạy hay mọi artifact đã được bật trong tool. Không yêu cầu sửa `nodes/` hoặc giao diện từ danh sách file lịch sử của bản trước.

### 3.3 Tận dụng code từ repo bên ngoài

Đã kiểm tra license và mã nguồn của 4 repo (07/12/2026). Kết luận nhanh:

| Repo | License | Dùng được không | Cách dùng | Phục vụ bước |
|---|---|---|---|---|
| [cleanlab/cleanlab](https://github.com/cleanlab/cleanlab) | Apache-2.0, còn bảo trì | **Có — dùng trực tiếp** | `pip install cleanlab`, gọi API, không chép code | 6.3, 6.4 |
| [mayu-ot/oc-cost](https://github.com/mayu-ot/oc-cost) | MIT | **Có — chép một file nhỏ** | Chép ~4 hàm vào `m31_core/third_party/oc_cost.py`, bỏ phụ thuộc MMDetection | 6.1 |
| [ChenhongyiYang/PPAL](https://github.com/ChenhongyiYang/PPAL) | Apache-2.0, ngừng cập nhật từ 04/2024 | **Một phần** | Chuyển (port) công thức baseline Entropy và logic chia tập labelled/unlabelled; **không** chạy nguyên repo | 5 |
| [schubertm/MetaDetect](https://github.com/schubertm/MetaDetect) | **Không có license** | **Không chép code** | Chỉ đọc để tham khảo ý tưởng, tự viết lại theo paper và ghi trích dẫn | 2.1 |

> **Lưu ý pháp lý:**
> - Repo không ghi license thì mặc định tác giả giữ toàn quyền: được đọc, không được sao chép hay phân phối lại.
> - AutoCVAT dùng **AGPL-3.0**. Code Apache-2.0 và MIT được phép đưa vào dự án AGPL-3.0, nhưng phải giữ thông báo bản quyền gốc và ghi rõ đã sửa gì.
> - Tạo mới `THIRD_PARTY_NOTICES.md` (repo chưa có) và ghi nguồn ở đầu mỗi file chép hoặc port.

#### 3.3.1 cleanlab — ObjectLab (dùng trực tiếp)

- **Code dùng:** `cleanlab/object_detection/`
  - `rank.get_label_quality_scores(labels, predictions)` → điểm chất lượng **nhãn** từng ảnh (0–1, thấp = nhiều khả năng có lỗi). Gộp 3 loại lỗi: *overlooked* (thiếu box), *swap* (sai lớp), *badloc* (lệch vị trí); trọng số chỉnh qua `aggregation_weights`.
  - `filter.find_label_issues(labels, predictions)` → cờ `True/False` ảnh có lỗi.
  - `summary.py` → thống kê/vẽ lỗi theo lớp (dùng cho slide).
- **Định dạng đầu vào** (phải viết hàm chuyển từ prediction chuẩn hoá của M31):
  - `labels[i] = {"bboxes": ndarray (L,4) xyxy, "labels": ndarray (L,)}` — annotation cần đánh giá.
  - `predictions[i] = list K mảng`, mảng thứ `k` có shape `(M_k, 5)` = `[x1, y1, x2, y2, prob]` của lớp `k`.
- **Vì sao hợp:** ObjectLab đánh giá **annotation** dựa vào **prediction** — đúng tình huống tiêm lỗi ở Bước 6.4 (tiêm lỗi vào annotation/pre-label, prediction giữ nguyên). Nó bắt được cả **thiếu box**, phần mà `quality_score` của M31 không thấy.
- **Điều kiện:** prediction phải đến từ model **chưa học** các annotation đang chấm (out-of-sample) → chỉ chạy trên tập Test đã khoá, với detector của Bước 5.
- **Việc cần làm:** `m31_core/adapters/cleanlab_adapter.py` (chuyển định dạng) + `tests/test_cleanlab_adapter.py`.

#### 3.3.2 OC-cost (chép file nhỏ, MIT)

- **Code dùng:** `src/extensions/metrics/ot_cost.py`, gồm 4 hàm:
  - `cost_func(x, y, mode="giou", alpha=0.8)` — chi phí một cặp = `alpha·chi phí vị trí (GIoU) + (1−alpha)·chi phí lớp`;
  - `get_cmap(a, b, alpha=0.8, beta=0.4)` — ma trận chi phí, thêm hàng/cột "dummy" với chi phí `beta` cho box thừa/thiếu;
  - `postprocess(M, P)` — chuẩn hoá kế hoạch vận chuyển, ra tổng chi phí;
  - `get_ot_cost(a, b, costmap_func)` — giải optimal transport bằng `ot.emd`.
- **Cần sửa khi chép:** thay `mmdet.core.evaluation.bbox_overlaps` bằng hàm IoU/GIoU numpy có sẵn trong `m31_core/evaluator.py`; thêm thư viện `pot` (`pip install pot`). Giữ nguyên `alpha = 0.8`, `beta = 0.4` theo paper.
- **Không dùng:** phần `src/tools/*` và `coco_otc.py` (gắn với MMDetection/Neptune).
- **Vai trò:** thước đo **công sửa thứ hai**, độc lập với matcher T-04, đã được công bố (CVPR 2022). Nếu `effort_proxy` tương quan tốt với **cả** `B_full` lẫn OC-cost thì kết luận chắc hơn.
- **Việc cần làm:** `m31_core/third_party/oc_cost.py` (kèm header MIT) + test: hai tập box giống hệt nhau → cost = 0; một bên rỗng → cost = `beta`.

#### 3.3.3 PPAL (port một phần, Apache-2.0)

- **Không chạy nguyên repo:** PPAL dựa trên MMDetection 2.x và RetinaNet có **head riêng** (`retinanet_uncertainty_head.py`, `retinanet_quality_head.py`). Sampler chính `DCUSSampler` đọc `cls_uncertainty` và `class_quality` từ checkpoint của head đó → không lắp được vào YOLO11. Dựng lại môi trường mmdet 2.x trên Colab tốn thời gian → **baseline PPAL đầy đủ = phần mở rộng**.
- **Phần port được:**

| File PPAL | Lấy gì | Dùng ở đâu |
|---|---|---|
| `mmdet/ppal/sampler/difficulty_calibrated_uncertainty_sampler.py::al_acquisition` | Công thức chọn ảnh theo **tổng entropy các detection × trọng số lớp**, bỏ box `score < score_thr` và box không hợp lệ. Paper PAL dùng đúng cách này làm baseline **Entropy** trên BDD | `tools/baselines/entropy_sampler.py`: thay `cls_uncertainty` bằng entropy nhị phân của confidence YOLO; trọng số lớp = 1 (bản Entropy thuần) |
| `mmdet/ppal/sampler/al_sampler_base.py::create_jsons`, `is_box_valid` | Cách tách file COCO JSON thành tập labelled / unlabelled sau mỗi vòng; lọc box hỏng | `tools/pal_al_loop.py` |
| `tools/al_data/create_al_dataset.py::generate_active_learning_dataset` | Tạo tập khởi tạo ngẫu nhiên có seed | `tools/pal_al_loop.py` (vòng 1, cùng tập khởi tạo cho mọi phương pháp) |
| `al_configs/coco/ppal_retinanet_coco.py` | Tham khảo giao thức: % ảnh khởi tạo, số vòng, ngân sách | Đối chiếu khi viết mục phương pháp |

- Ghi `Ported from PPAL (Apache-2.0), modified` ở đầu mỗi file port.

#### 3.3.4 MetaDetect (chỉ tham khảo, không chép)

- Hàm `src/meta_detect_metrics/md_metrics.py::get_nms_dict_temp` tính cho **mỗi detection cuối** các thống kê của **các box ứng viên trước NMS** bị nó gộp (dùng `nms_temp`, IoU 0.45): **số lượng ứng viên**, min/max/mean/std của toạ độ, kích thước, score và IoU với box cuối.
- Đặc trưng đầu tiên (số ứng viên) **chính là pre-NMS count** của PAL. Đây là bằng chứng độc lập rằng đặc trưng này có ích, và gợi ý cách tính ở Bước 2.1.
- Vì repo **không có license**: tự viết lại phần đếm theo mô tả trong paper MetaDetect ([arXiv:2010.01695](https://arxiv.org/abs/2010.01695)) và ghi trích dẫn; không sao chép code.
- *(Mở rộng)* Bổ sung vài thống kê kiểu MetaDetect (mean/std IoU của ứng viên, std score) làm đặc trưng cho estimator T-13. **Không** thêm vào CLC của PAL, để giữ đúng 2 đặc trưng của paper.

#### 3.3.5 Thư viện thêm

```
cleanlab>=2.6        # ObjectLab
pot>=0.9             # OC-cost (optimal transport)
transformers         # ViT encoder (đã có nếu dùng CLIP/DINOv2)
```
Ghi vào `requirements-v223.txt`, không sửa `requirements.txt` gốc cho đến khi test xong.

---

## 4. Kế hoạch triển khai chi tiết

### Bước 0 — Sửa lộ dữ liệu (08/12, sáng) — **chặn mọi bước sau**

| # | Việc | Đầu ra |
|---|---|---|
| 0.1 | Truy nguồn `bdd10_best.pt`: train trên tập nào, chọn checkpoint bằng tập nào | Ghi vào `reports/m31_v223/provenance.md` |
| 0.2 | Nếu checkpoint đã thấy BDD val: **không dùng nó làm detector cho thí nghiệm**. Dùng YOLO11s pretrained COCO và fine-tune trên pool BDD train (Bước 5). Tập test lấy từ BDD val | Quyết định ghi trong provenance |
| 0.3 | Nhóm theo video thật: dùng `videoName` từ nhãn BDD nếu có; nếu không thì dùng tiền tố tên file (`infer_session_group`). Gộp ảnh gần trùng (dHash Hamming ≤ 6) vào cùng nhóm | `data/v223/groups.json` |
| 0.4 | Chia lại theo nhóm: `Pool` (AL) / `Calib` / `Test`. `Test` khóa bằng SHA-256 và chỉ đọc khi báo cáo cuối | `data/v223/split_manifest.jsonl`, `test.lock.json` |
| 0.5 | Chạy `check_grouped_split_leakage` (session + embedding) và **bắt buộc chạy trong mọi script**; lỗi thì dừng | `reports/m31_v223/leakage.json` (`passed: true`) |
| 0.6 | Gán trạng thái cho từng số liệu/kết quả cũ (bảng dưới) | `reports/m31_v223/result_status.md` |
| 0.7 | Chạy lại estimator T-13 trên split mới; lập bảng trước/sau. *(Chạy lại SAM 3 critic → phần mở rộng)* | `reports/m31_v223/before_after.md` |

**Ba trạng thái cho số liệu cũ** — không kết luận "leaked" trước khi kiểm tra:

| Trạng thái | Khi nào dùng | Cách ghi trong báo cáo |
|---|---|---|
| **Đã xác nhận leakage** | Có bằng chứng ảnh đánh giá (hoặc ảnh gần trùng) đã được dùng để train / chọn checkpoint / chọn tham số | Chỉ rõ dữ liệu nào, kết quả nào bị ảnh hưởng; không dùng số đó |
| **Chưa xác minh provenance** | Không tìm được hồ sơ checkpoint đã học trên tập nào | Được trình bày như kết quả thăm dò; **không** dùng để khẳng định khả năng tổng quát |
| **Đã kiểm tra trong phạm vi xác định** | Đã chạy kiểm tra (nhóm video, near-duplicate, nguồn checkpoint) và không thấy vi phạm | Ghi phương pháp kiểm tra và giới hạn (ví dụ: chỉ kiểm dHash, không kiểm được dữ liệu train gốc của checkpoint) |

Lưu ý: **SHA-256 chỉ xác nhận đúng file checkpoint**, không chứng minh checkpoint chưa từng học trên tập Test.

**Hoàn thành khi:** có leakage `passed=true` cho split mới, bảng trạng thái số liệu cũ, bảng trước/sau.

### Bước 1 — Thu hẹp phạm vi (08/12, sáng)

1. Chạy detector trên tập Calib, rồi `build_slice_matrix` theo lớp × {weather, timeofday, scene, cỡ box nhỏ/vừa/lớn}.
2. Chỉ số mỗi ô: recall, FP/ảnh, số mẫu. Bỏ các ô có < 30 object.
3. Chọn **1 lớp chính + 1 điều kiện**, ví dụ `pedestrian × night` hoặc `rider × rain`. Tiêu chí: recall thấp nhất trong các ô đủ mẫu, và có ý nghĩa an toàn.
4. Ghi `m31/scope_v2.23.json`: lớp, điều kiện, số mẫu, lý do.

PAL vẫn chạy trên đủ 10 lớp vì class budget cần toàn bộ phân phối. Phạm vi thu hẹp được dùng để **báo cáo trọng tâm** (AP của ô yếu) và làm demo.

### Bước 2 — Triển khai PAL (08/12 chiều → 09/12 sáng)

**Cấu trúc module mới:**

```
m31_core/pal/
  __init__.py
  prenms.py       # lấy box trước NMS + đếm pre-NMS count cho mỗi detection
  lius.py         # gán TP/FP, CLC từng lớp (+ fallback), entropy
  budget.py       # r_c, b_c, phân bổ phần dư
  guide.py        # CWIE, RCDI, RCSP, min-max
  selector.py     # ghép điểm, chọn top b_c mỗi lớp, ghi manifest
  embed.py        # ViT encoder (cache .npy), CLIP để đối chứng
tools/pal_select.py      # CLI: predictions + embeddings → danh sách chọn
tools/pal_al_loop.py     # vòng AL đầy đủ (gọi train YOLO); port create_jsons/create_al_dataset từ PPAL
tools/baselines/entropy_sampler.py   # baseline Entropy, port từ PPAL al_acquisition
m31_core/third_party/oc_cost.py      # chép từ mayu-ot/oc-cost (MIT)
m31_core/adapters/cleanlab_adapter.py  # chuyển định dạng sang ObjectLab
tests/test_pal_*.py
```

**2.1 Lấy box trước NMS (`prenms.py`)**
- Ultralytics không trả box trước NMS. Cách làm: bọc hàm `non_max_suppression` của Ultralytics để giữ lại tensor đầu vào cho từng ảnh.
  - Lọc `conf ≥ 0.3`, lấy top-1000, rồi để NMS chạy bình thường (IoU 0.5).
- Với mỗi detection sau NMS: `pre_nms_count = #{box trước NMS cùng lớp, IoU ≥ 0.5}`.
- Ghi vào prediction chuẩn hóa: `boxes[i].pre_nms_count`. Cập nhật `detector_adapter.py`, `nodes/Inference.py` và `AnnotMaker.py`.
- Phương án dự phòng nếu bọc hàm không ổn định: chạy predict thêm một lần với `iou=0.99` (NMS gần như tắt) rồi tự đếm. Ghi rõ đây là cách xấp xỉ.

**2.2 LIUS (`lius.py`)**
- Gán TP/FP bằng `evaluator.py`: cùng lớp, IoU ≥ 0.5, ghép greedy theo confidence.
- Mỗi lớp: `LogisticRegression(C=1.0)` trên `[log1p(count), conf]`, chuẩn hóa z-score. Fallback sang CLC chung khi thiếu mẫu (mục 2.8).
- Xuất: `p_tp`, `lius` cho từng box; lưu hệ số β của từng lớp (để vẽ Fig. 2).

**2.3 Budget, GUIDE, Selector:** đúng công thức ở mục 2.2–2.4; hệ số trong `configs/pal.yaml`:

```yaml
pal:
  alpha: 0.9
  beta: 0.04
  gamma: 0.02
  candidate_factor: 2
  prenms_topk: 1000
  score_thr: 0.3
  nms_iou: 0.5
  prenms_assign_iou: 0.5
  clc_min_samples: 20
  clc_min_per_label: 5
  encoder: google/vit-base-patch16-224   # CLIP đối chứng: phần mở rộng
```

**2.4 Unit test (bắt buộc pass trước Bước 5):**
- Entropy: `p = 0.5` → `log 2`; `p = 1` → 0.
- `r_c`: ví dụ 3 lớp tính tay; `Σ b_c = b` sau khi chia phần dư.
- RCSP: 3 embedding, hai cái trùng nhau → ảnh hạng thấp hơn có RCSP = 0, ảnh hạng 1 có RCSP = 1.
- CWIE/RCDI sau min-max nằm trong [0,1]; `X_min = 0`.
- Pre-NMS count: một ảnh giả có 5 box chồng nhau → count = 5.
- Selector: tổng số ảnh chọn = `b`, không trùng ảnh, không chọn ảnh thuộc `L` hoặc `Test`.

### Bước 3 — Hình giải thích PAL (hỗ trợ, sau bảng estimator)

1. RCSP lo phần đa dạng nên **không cần K-means** trong pipeline chọn ảnh. Trả lời mentor: *"Paper PAL không chia cụm; độ đa dạng được phạt theo thứ hạng bằng cosine similarity."*
2. Làm lại **Fig. 2** (CLC của lớp đã chọn qua các vòng) và **Fig. 3** (không gian LIUS + top-100 được chọn). Hai hình này lấy trực tiếp từ dữ liệu của Bước 5, chi phí thấp.
3. *(Mở rộng)* Nếu vẫn muốn hình cụm cho slide: quét `k = 2…30`, chọn k theo silhouette, vẽ UMAP kèm ảnh đại diện.

### Bước 4 — Đầu ra chính: chất lượng pre-label, công sửa dự kiến và ưu tiên review

#### 4.1 Hợp đồng sản phẩm

| Đầu ra | Ý nghĩa | Điều kiện sử dụng |
|---|---|---|
| `boxes[].p_tp` | Xác suất TP theo định nghĩa CLC, không phải xác suất “không cần sửa” | Có estimator khớp checkpoint/inference; báo trạng thái hiệu chuẩn |
| `quality_score` | `100*mean(p_tp)` trên box hiện có | Không có box → null; không bao gồm độ đầy đủ/FN |
| `expected_fp` | `sum(1-p_tp)` | Proxy về box không đạt định nghĩa TP; không phải `B_full` |
| Công sửa dự kiến `B_hat` | Ước lượng số thao tác theo định nghĩa T-04 | Chỉ xuất số khi có estimator riêng và artifact đúng phiên; chưa có → null |
| `effort_proxy` / `effort_level` | Mức công sửa dự kiến và trạng thái đã kiểm chứng | Ngưỡng khóa trên Calib; `effort_level` theo Q11 |
| Ưu tiên review và lý do | Xếp ảnh có công sửa dự kiến cao lên trước | Policy riêng; không dùng trực tiếp `priority_level` PAL |
| `decision` | `review` mặc định; có thể kèm `train` ở nhánh AL | Không tự bỏ qua/auto-accept khi thiếu bằng chứng |
| Box/vùng nghi lỗi | box_id/candidate_id, tọa độ ảnh gốc, lớp, loại lỗi nghi vấn và lý do | CLC không tự cho biết tọa độ/lớp đúng; chỉ công bố vùng nghi thiếu khi có tín hiệu được kiểm riêng |
| Tổng hợp dataset và lớp | Coverage, ảnh lỗi/chưa chấm, tỷ lệ nghi lỗi theo lớp cùng mẫu số, loại lỗi và ví dụ | Không có GT gọi là lớp nghi yếu; xác nhận điểm yếu model cần nhãn tham chiếu và provenance |

Đây là hợp đồng đầu ra **cần hoàn thiện**, không khẳng định mọi trường đã có trong runtime. Giữ trường S2 v1 đã chốt. Các trường mới cho `B_hat`, trạng thái mô hình, policy và review rank được đề xuất ở `extensions.correction_estimator` với `schema_version` riêng; P3/P5 phải chốt tên/kiểu và kiểm adapter trước tích hợp. Nếu API hiện có `expected_edit_burden`, chỉ ánh xạ sang `B_hat` khi artifact thực sự dự đoán đúng mục tiêu T-04; giá trị heuristic `sum(1-score)` vẫn phải mang tên proxy.

GT, disposition tham chiếu và `target_B_full` chỉ lưu ở tệp target/evaluation riêng; không đưa vào S1/S2 hoặc extensions inference.

#### 4.2 Hai hàng đợi có mục đích khác nhau

- **Review:** dùng công sửa dự kiến/proxy và các cảnh báo; ảnh không detection hoặc estimator không tương thích luôn cần review, không gán công sửa bằng 0.
- Model-assisted nghĩa là dùng pre-label làm điểm xuất phát và vẫn duyệt; Hybrid-assisted tập trung phần đáng nghi; Manual khuyến nghị kiểm/gán lại toàn ảnh. Ban đầu giữ `route_proxy` nếu chưa có bằng chứng routing. Ngưỡng phân vị effort là baseline, không tự chứng minh lựa chọn Model/Manual tiết kiệm công.
- **Chọn batch train:** giữ `difficulty`, `novelty`, `relevance`, `pal_score`, `priority_level` theo PAL. Điểm cao nói rằng ảnh đáng học, không khẳng định ảnh tốn công sửa.
- Novelty trong biến thể CVAT vẫn là `1-max cosine` so L; RCSP gốc dùng trong selector PAL. Giữ phân biệt như mục 2.9.
- Giữ nguyên giao diện. Dùng backend/CLI/JSON/CSV và những thành phần hiển thị sẵn có để demo.

#### 4.3 Định nghĩa model được đánh giá

Chốt checkpoint detector và config inference trước khi tạo target, fit estimator và khóa Test. Cùng checkpoint phải có cùng S1 giữa các phương pháp estimator. So estimator với confidence thô cần dùng cùng box, cùng scope và cùng tập ảnh.

Model PAL20epochs và model tối ưu riêng là hai detector khác nhau. Model tối ưu chỉ được đưa vào tool sau khi kiểm detector và tạo lại/kiểm chứng estimator đi cùng. Không gắn số đo CLC của PAL vòng4 cho model train50epochs.

#### 4.4 Đánh giá toàn dataset và chỉ rõ phần cần sửa

- Chấm toàn bộ ảnh hợp lệ được giao, ghi đủ tổng số/đã xử lý/lỗi/bỏ qua/chưa chấm. Hàng đợi top-k chọn sau khi chấm; không gọi kiểm một job là đã quét cả dataset.
- Giữ liên kết từ dataset → ảnh → box/vùng để người dùng xem vì sao ảnh được ưu tiên và lỗi nghi vấn nằm ở đâu. Tách nghi thừa, thiếu, sai lớp và lệch vị trí; không tự sửa nhãn.
- Đếm FN bằng mô hình không chỉ được vị trí FN; chưa có proposal/critic đáng tin thì ghi chưa hỗ trợ định vị, không tạo vùng giả. `expected_fp+expected_fn` vẫn không tự bao gồm relabel/resize/both.
- Theo lớp: báo số mẫu, tỷ lệ với mẫu số rõ ràng, loại lỗi phổ biến và cặp lớp hay nhầm. Lớp ít mẫu/vắng prediction ghi thiếu bằng chứng. Không dùng số lỗi tuyệt đối hoặc confidence thấp để kết luận model yếu.
- Không có GT → cảnh báo lớp nghi yếu. Có GT/nhãn đã duyệt → xác nhận FP/FN/nhầm lớp/hình học và metric theo lớp. Muốn quy lỗi cho model phải truy vết pre-label tới đúng model/config, không trộn lỗi do người sửa hoặc import.
- Hợp đồng file/metric localization và class summary chốt theo A0–A3 của [hướng triển khai](Huong_Sua_Bam_De_Tai.md), không âm thầm đổi schema S2v1.

---

### Bước 5 — Thí nghiệm active learning hỗ trợ (tiếp tục protocol đã chạy)

> **Vai trò sau điều chỉnh:** đây là thí nghiệm hỗ trợ, không phải tiêu chí chính chứng minh correction estimator. Giữ nguyên các run đã làm và cấu hình so sánh; P4/P5 không chờ AL/Entropy xong để bắt đầu đánh giá công sửa. Không đổi recipe của run cũ sang bản train tối ưu.


**Thiết kế thu nhỏ (vì còn ~2 ngày):**

| Mục | Paper | M31 v2.23 |
|---|---|---|
| Pool | 70k BDD train | **10k ảnh BDD train**, lấy mẫu ngẫu nhiên theo nhóm video (seed cố định) |
| Test | 10k BDD val | **1k ảnh BDD val** không trùng nhóm với pool và chưa từng dùng để chọn checkpoint |
| Detector | RetinaNet / YOLOX-Tiny / YOLO11s | **YOLO11s** pretrained COCO (không dùng `bdd10_best.pt`) |
| Khởi tạo | 2.5% | 2.5% = 250 ảnh |
| Mỗi vòng | +2.5% | +250 ảnh, 4 vòng (đến 1250 = 12.5%) |
| Epoch | 50 | 20 (Q6) |
| Seed | 3 | ít nhất 1 seed cho cả 3 phương pháp; thêm seed 2–3 nếu GPU kịp |
| Phương pháp | Random, Entropy, PPAL, PAL | **Random, Entropy (tổng entropy phân lớp), PAL**; LIUS-only làm ablation |
| Metric | mAP@0.5 | mAP@0.5 toàn bộ + **AP@0.5 của ô phạm vi** (Bước 1) |

**Thời gian:** dùng `train_seconds` và log inference/selection thực tế để báo cáo. Các ước tính GPU ở bản lưu chỉ có giá trị lịch sử, không tự giảm pool/epoch của run đang chạy. Ghi riêng train, inference, chọn ảnh và tổng thời gian; không nhận thời gian ước lượng là kết quả đo.

**Công bằng giữa các phương pháp:** cùng tập khởi tạo, cùng seed, cùng cấu hình train, cùng tập Test khóa; chỉ khác bước chọn ảnh.

**Kết quả cần có:**
- Bảng giống Table 1 và đường mAP theo vòng.
- Tỷ lệ phần trăm ảnh lớp hiếm được chọn ở mỗi phương pháp (kiểm tra class budget có tác dụng).
- Thời gian chạy phần chọn ảnh (paper nói chi phí tuyến tính).

**Kỳ vọng hợp lý:** PAL ≥ Entropy > Random ở vòng 2–3. Nếu không đạt, báo đúng số và phân tích bằng ablation; không tinh chỉnh trên Test.

### Bước 6 — Thí nghiệm chính: kiểm chứng correction estimator

**6.0 Khóa protocol và artifact trước khi đánh giá cuối**

- P2 bàn giao checkpoint có provenance; P1 xuất S1 đúng hash/config; P3 bàn giao estimator/CLC và policy; P4 giữ GT; P5 ghi protocol, metric, baseline, k và cách xử lý null/zero-box.
- Train estimator chỉ dùng L có GT được phép; Calib dùng chọn cấu hình/hiệu chuẩn/ngưỡng; Test chỉ báo cáo sau khi khóa. Mọi đặc trưng runtime phải tính được từ ảnh/pre-label/metadata, không đọc target hoặc GT.
- Kiểm `m31_core/estimator.py`, `ml_estimator.py` và artifact T-13 hiện có trước khi tái sử dụng. Có code không chứng minh artifact tương thích split/checkpoint mới. Artifact không rõ provenance hoặc lệch detector phải fit lại hoặc giữ proxy/null.
- Nếu cần hoàn thiện số `B_hat`, ưu tiên estimator đơn giản/tái sử dụng được kiểm chứng với mục tiêu T-04; không bổ sung mô hình lớn trong đợt này. `expected_fp` không được đổi tên thành `B_hat` mà không có bước fit và kiểm chứng.
- Target trên L đến từ chính detector đã học L có thể lạc quan so với dữ liệu mới; ghi rõ rủi ro này, không dùng điểm trên L làm kết quả chính. Calib và Test vẫn là holdout theo nhóm; không đưa chúng vào train để tăng số mẫu.
- Lưu `evaluation_protocol.json`: checkpoint/estimator/policy hash, S3/Test-lock hash, ontology, config inference, TP definition, matcher, calibration version, k, metric, baseline, exclusions/null coverage. Danh sách tệp là đầu ra dự kiến, không phải artifact đã tạo.

**6.1 Định nghĩa công sửa tham chiếu (offline, cần GT)**

- Dùng **matcher M31 đã chốt** ở T-04 (`m31/T04_MATCHER_DECISION.md`): primary `pair_iou = 0.50`, `keep_iou = 0.75`, ghép Hungarian 1:1. Đối chiếu thêm bằng `edit_targets_r2_four_pass()`.
- Mỗi prediction / GT chỉ có **một** disposition, nên không đếm trùng:

| Thao tác | Khi nào |
|---|---|
| **Xoá** (delete) | Prediction không ghép được với GT nào |
| **Thêm** (add) | GT không ghép được với prediction nào (vật bị bỏ sót) |
| **Đổi lớp** (relabel) | Ghép được, khác lớp và IoU >= `keep_iou` |
| **Chỉnh hình học** (resize) | Ghép được, cùng lớp nhưng IoU < `keep_iou` |
| **Sửa cả hai** (both) | Ghép được, khác lớp và IoU < `keep_iou`; một disposition, hai thao tác |

- `B_full = delete + add + relabel + resize + 2 * both`, theo hợp đồng T-04 primary.
- **OC-cost** (mục 3.3.2, `alpha = 0.8`, `beta = 0.4`) làm thước đo công sửa thứ hai, độc lập với T-04. Chi phí thấp (một file, chạy CPU) nên làm luôn nếu kịp; nếu thiếu thời gian thì chỉ giữ `B_full`.
- **Hai định nghĩa TP, ghi riêng:**
  - nhãn TP/FP để **train CLC trong thí nghiệm PAL**: cùng lớp, IoU ≥ 0.5 (như paper);
  - **công sửa**: luôn tính bằng matcher T-04 ở trên.

**6.2 `p_tp` có đáng tin không** (trên Test)
- **Brier score** của `p_tp` so với nhãn TP/FP thật; so với Brier của confidence thô.
- **Biểu đồ hiệu chuẩn** (10 nhóm theo `p_tp`) cho toàn bộ và cho lớp trong phạm vi Bước 1.

**6.3 Công sửa dự kiến và xếp hạng review — kết quả chính** (trên Test)

- Nếu có `B_hat`: báo **MAE** (chính), RMSE và sai lệch trung bình `B_hat-B_full`. So với baseline dự đoán hằng bằng median `B_full` trên L; không lấy median Test.
- Nếu chỉ có proxy: báo phạm vi “xếp hạng công sửa”, không công bố đã dự đoán được đầy đủ số thao tác. MAE để `not_run` khi chưa có số `B_hat` có định nghĩa đúng.
- Đối chứng xếp hạng: mean confidence, `sum(1-conf)`, health score cũ nếu truy vết được và thứ tự ngẫu nhiên seed cố định. Cùng S1, cùng tập ảnh; không đổi tập đánh giá để tránh ảnh khó.
- Khóa k trước trên Calib; “ảnh công sửa cao” dùng ngưỡng tuyệt đối đã chốt bằng Calib rồi áp dụng Test. Báo k, mẫu số, coverage và số ảnh null, không chỉ báo một hệ số đẹp.
- Báo khoảng bất định khi đủ điều kiện; ưu tiên resample theo group S3 thay vì coi các ảnh cùng nhóm là độc lập. Không đặt ngưỡng thắng sau khi đã xem Test.

- Spearman ρ giữa (`quality_score`, `expected_fp`, `effort_proxy`) và `B_full`. Báo riêng phần **delete/relabel/resize** (những gì box đang có nhìn thấy được) và phần **add** (FN — quality score không thấy được), để chỉ rõ giới hạn.
- Precision@k: trong top-k ảnh bị chấm effort cao, bao nhiêu ảnh thật sự có `B_full` cao.
- Ảnh không có detection: báo riêng số lượng và `B_full` trung bình của nhóm này.
- Giữ ObjectLab và OC-cost là mở rộng; hoàn thành baseline đơn giản và bảng estimator trước.
- Chỉ bật `effort_level` (Bước 4.2) nếu đạt ngưỡng đã chốt trước (Q11: ρ ≥ 0.5 và p < 0.01).
- Q11 chỉ là cổng cho effort_level theo phạm vi đã chốt, không đủ chứng minh routing đúng hoặc auto-accept an toàn. Báo số ảnh/tỷ lệ, phân bố B_full, B_add, lỗi cao lọt vào nhóm ít công sửa và null/zero-box cho từng route. Tiêu chí routing khóa trên Calib trước Test; chưa đủ bằng chứng giữ route_proxy. Bản demo vẫn có review, không bật auto-accept.
- Phép đo box/vùng phải kiểm vị trí và loại lỗi ứng viên so tham chiếu theo định nghĩa đã khóa, kèm cảnh báo nhầm/lỗi bỏ sót/phần chưa hỗ trợ. Báo theo lớp và coverage toàn dataset; không chỉ báo điểm trung bình.
- Nếu không hoàn thiện được estimator số thao tác, giữ đầu ra proxy và công bố rõ giới hạn; không gọi nó là mô hình đã dự đoán đầy đủ B_full.

**6.4 Tiêm lỗi — kiểm tra bổ sung nhỏ**

PAL phục vụ **chọn ảnh**, không phải phát hiện lỗi nhãn. Khả năng bắt từng loại lỗi annotation phải được chứng minh riêng; phần này chỉ là kiểm tra nhỏ.

- **Tiêm lỗi vào bản pre-label / annotation cần đánh giá**, **giữ GT sạch làm tham chiếu**.
  - Không sửa GT Test rồi giữ nguyên ảnh và prediction: khi đó điểm PAL (vốn tính từ prediction) không đổi, nên phép đo recall bắt lỗi không kiểm chứng được gì.
- Thành phần được kiểm tra: `quality_score` / `p_tp` (tính lại trên bản đã tiêm lỗi) và các kiểm tra hình học sẵn có (`label_critic.py`).
- Kịch bản (seed cố định):

| Loại lỗi | Cách tiêm vào pre-label | Tỷ lệ |
|---|---|---|
| Dịch box | Dịch 30–60% kích thước box | 5% box |
| Sai kích thước | Co/giãn ×0.5 hoặc ×1.8 | 5% |
| Box trùng | Nhân đôi box, lệch nhẹ | 3% |
| Sai lớp | Đổi lớp (ví dụ pedestrian ↔ rider) | 5% |
| Thiếu box | Xoá box khỏi pre-label | 5% |

- Đo recall bắt lỗi theo từng loại và tỷ lệ báo nhầm trên bản chưa tiêm. Ghi rõ những loại lỗi mà tool **không** được thiết kế để bắt (ví dụ: thiếu box với quality score).
- *(Dời sang 10/12 — Q17)* **Đối chứng bằng ObjectLab** (mục 3.3.1): chạy `find_label_issues` / `get_label_quality_scores` trên cùng bản đã tiêm lỗi với cùng prediction. So recall bắt lỗi theo từng loại giữa M31 và ObjectLab. ObjectLab có nhánh *overlooked* nên là mốc so sánh cho loại "thiếu box" mà `quality_score` không thấy.
- Tham khảo cách báo cáo của **REC✓D** ([JonathanKlees/rechecked](https://github.com/JonathanKlees/rechecked)).

### Bước 7 — Tích hợp estimator, báo cáo và bàn giao

| Đầu ra | Yêu cầu |
|---|---|
| Backend/CLI chấm pre-label | Input không GT; output chất lượng/công sửa hoặc proxy, trạng thái, lý do; kiểm hash detector/estimator/config |
| Export review | JSONL/CSV có review rank, giá trị, trạng thái, policy và lý do; giữ riêng trường ưu tiên train |
| Demo | Ảnh → pre-label → estimator → review queue → người dùng sửa; dùng UI hiện có, không thay giao diện |
| Báo cáo | Mở đầu bằng bảng estimator/Brier/công sửa/xếp hạng; detector mAP và AL đặt sau; đưa giới hạn FN và zero-box |
| Artifact | Protocol, manifest hash, checkpoint/estimator/policy, targets riêng, kết quả thật; ghi `not_run` cho phần chưa đo |
| Kiểm tra | Các phép tính, adapter, schema/join, không lộ GT, zero-box, sai checkpoint và export dùng dữ liệu thật; không gọi fixture là kết quả nghiên cứu |
| Phát hành | Chỉ bàn giao tính năng đã chạy được. Gộp code/push/phát hành khi có yêu cầu tương ứng; không coi chỉnh kế hoạch là phát hành phiên bản |

---

## 5. Phân công và thứ tự bàn giao từ 09/12/2026

### 5.1 Trạng thái đã kiểm tra trong phiên làm việc

| Hạng mục | Trạng thái và phạm vi bằng chứng |
|---|---|
| Random seed31 | Đã kiểm 5 handoff vòng1–5; số đo nhận được là Calib, chưa xác nhận báo cáo Test cuối |
| PAL seed31 | Đã kiểm handoff model vòng1–5, đủ 20 epochs và chuỗi hash/selection; đã có gói bàn giao checkpoint cuối và toàn bộ vòng. S1/S2 PAL5 chưa nhận/kiểm; chưa có kết quả estimator/Test cuối |
| Entropy | Chưa nhận chuỗi kết quả hoàn chỉnh; không ghi completed hoặc tự tạo số |
| CLC vòng4 | Kiểm TP/FP, feature scaling, p_tp/S2 và Calib Brier0.1278705025. Đây không phải kết quả correction estimator trên Test |
| Model tối ưu riêng | Notebook/gói input đã tạo, kiểm thiết lập; chưa có kết quả train GPU trong phiên |
| Correction estimator cuối | Có code cũ cần kiểm artifact và provenance; chưa xác nhận tương thích checkpoint mới hoặc đo Test cuối |

Nguồn kiểm tra: `data/local/p2_pal_final_seed31/pal_final_review.json`, `data/local/p2_pal_round4_complete/pal_round4_review.json`, `data/local/p1_pal_round4_review/review.json`, `data/local/p2_pal_round5_seed31/review.json` và các handoff gốc. Các đường dẫn local dùng truy vết trên máy Nhật Anh, không thay thế artifact bàn giao cho cả nhóm. Trạng thái chỉ tính đến lần điều chỉnh này; có kết quả mới phải cập nhật bằng file thực tế.

### 5.2 Người phụ trách và đầu ra tiếp theo

| Người | Việc chính tiếp theo | Bàn giao cho |
|---|---|---|
| **P1 — Nguyễn Bá Duy** | Xuất S1 cho checkpoint cuối đã khóa; giữ mapping/config/hash và phương pháp pre-NMS xấp xỉ đã khai báo. Dùng lại S4 khi cùng bộ ảnh/encoder; xuất lại S1 khi đổi detector | P3/P4/P5: S1, manifest, metadata inference; ảnh demo khi có |
| **P2 — Hoàng Nhật Anh** | Bàn giao PAL1–5 đã hoàn tất, gom model/selection/recipe/runtime; cùng P5 khóa detector chính. Hoàn thiện Entropy song song sau khi chốt cache floor; giữ bản train tối ưu ở output riêng; không chờ selection vòng6 | P1/P5: checkpoint + run + selection + checksum; bảng AL hỗ trợ |
| **P3 — Cường** | Ưu tiên quality/correction estimator, policy review và adapter đầu ra. Kiểm artifact cũ, hoàn thiện `B_hat` khi đủ điều kiện; giữ proxy rõ ràng khi chưa có. Fit CLC trên L của checkpoint cuối; giữ PAL selector đã kiểm | P5: CLC/estimator/policy + fit IDs + hash + S2; backend/CLI/export cho demo |
| **P4 — Phạm Mạnh Hùng** | Cung cấp GT đúng hash cho evaluator; tính `B_full` và disposition theo T-04 cho cùng S1; giữ dữ liệu target khỏi runtime; kiểm lỗi/zero-box và provenance | P3: targets L được phép; P5: targets Calib/Test qua luồng evaluator, matcher/config/hash |
| **P5 — Đỗ Huy Kiên** | Chủ trì protocol estimator, baseline, ngưỡng trên Calib, Test cuối, MAE/RMSE khi có `B_hat`, Brier, Spearman/Precision@k, số null và phân tích FN; tự sinh bảng/hình | Cả nhóm: báo cáo đánh giá, policy hiệu chuẩn đã khóa, kết luận được/không được công bố |

### 5.3 Hợp đồng bàn giao giữ tương thích

- **S1/S3/S4:** giữ định dạng và hash đã chốt tại [PAL Data Contract v1](../../docs/m31/PAL_Data_Contract_v1.md).
- **S2:** giữ trường lõi và ý nghĩa; không gộp `priority_level` PAL với review priority. Bổ sung estimator theo namespace có version tại mục4.1, kiểm schema/adapter trước khi dùng.
- **Target file riêng** (dự kiến `correction_targets.jsonl`): image_id, checkpoint/S1 hash, split, matcher_version, các disposition, `B_full`, trạng thái. Không đưa tệp này vào endpoint chấm ảnh.
- **Evaluation file riêng** (dự kiến `correction_eval.json`/CSV): coverage, metric và kết quả theo đúng protocol; tách các số đo Calib/Test, các checkpoint và estimator.
- Các tệp dự kiến là yêu cầu bàn giao mới; chỉ đánh dấu hoàn thành khi có file và kiểm được nội dung.

### 5.4 Các mốc bàn giao theo phụ thuộc

| Mốc | Đầu vào / việc thực hiện | Điều kiện xong |
|---|---|---|
| A — Khóa phạm vi | P2/P3/P5 chốt checkpoint, đầu ra, metric, baseline, k, null policy; P4 kiểm split | Có protocol và identity; chưa dùng Test để chọn cấu hình |
| B — Dữ liệu cùng model | P1 tạo S1; P4 tính targets; P3 fit/kiểm artifact trên L | Join đủ, không lộ GT, fit IDs đúng scope; sai checkpoint bị từ chối |
| C — Chọn cấu hình trên Calib | P3/P5 so proxy/estimator với baseline; khóa ngưỡng, artifact và config | Có bản frozen để đưa vào Test; không tiếp tục tune từ kết quả Test |
| D — Đánh giá cuối | P5 dùng Test GT qua evaluator, cùng S1 cho mọi estimator; P4 đối chiếu matcher | Có bảng sai số/ranking/Brier/coverage, FN/zero-box và giới hạn |
| E — Demo và báo cáo | P3/P2 xuất review queue, dùng UI hiện có; P5 tổng hợp | Có luồng chạy được và kết quả đúng artifact; không cần thay UI |
| Song song — AL | P2 bàn giao PAL1–5 đã kiểm, hoàn thiện Entropy theo protocol gốc; P1/P3 hỗ trợ inference/selector của nhánh còn thiếu | Bảng AL riêng; không chặn B–D, không đổi recipe đã chạy, không chọn PAL6 |
| Tùy chọn — Model tool | Chạy notebook tối ưu riêng, kiểm chất lượng/tốc độ/công sửa, estimator tương thích | Chỉ đề xuất thay model sau khi kiểm; giữ model cũ để quay lại |

PAL5 đã hoàn tất và có thể được P2/P5 khóa làm detector chính trước Test; P1/P3 phải bàn giao S1/S2 và estimator đúng checkpoint5. Vòng4 dùng được để kiểm pipeline, nhưng không tự chuyển policy vòng4 sang vòng5. Không chọn detector theo kết quả Test. Bản train tối ưu không tự thay detector của báo cáo.

### 5.5 Checklist nghiệm thu chính

- [ ] Estimator inference không có GT/target và kiểm đúng model/config.
- [ ] Có targets theo T-04, đủ disposition và công thức không đếm trùng; zero-box có tham chiếu công sửa thật.
- [ ] Có baseline cùng S1 và split; Calib dùng chọn ngưỡng, Test dùng báo cáo.
- [ ] Có Brier/reliability của p_tp; không gọi xác suất chưa hiệu chuẩn là đã hiệu chuẩn.
- [ ] Có MAE/RMSE/bias nếu xuất B_hat; nếu chưa có chỉ công bố proxy/ranking và ghi phần dự đoán số thao tác chưa đạt.
- [ ] Có Spearman/Precision@k/coverage, dấu tương quan đúng chiều, phân tích FN và ảnh không detection.
- [ ] `effort_level` chỉ bật khi Q11 đạt; không đạt vẫn ghi proxy và báo số thật.
- [ ] Có JSON/CSV review queue và demo dùng UI hiện có; kết quả estimator mở đầu báo cáo.
- [ ] Có box/vùng và loại lỗi nghi vấn; có dataset/class summary cùng mẫu số/coverage và trạng thái nghi yếu hoặc đã xác nhận, không suy ra accuracy từ confidence.
- [ ] Bảng định tuyến có lỗi thực tế theo nhánh; không dùng Q11 làm điều kiện duy nhất cho routing/auto-accept.
- [ ] AL/optimized-tool được ghi đúng vai trò và trạng thái; không mượn mAP để kết luận công sửa dự đoán đúng.

### 5.6 Quy tắc phối hợp

P1 giữ inference; P2 giữ train/AL; P3 giữ scoring/estimator/adapter; P4 giữ dữ liệu và targets; P5 giữ protocol/evaluation. Khi sửa file đã có người sở hữu cần phối hợp để tránh ghi đè. P4/P5 có thể dùng fixture để kiểm pipeline trong lúc chờ checkpoint, nhưng fixture không được làm số liệu kết quả.

Nếu thiếu người: P4/P5 ưu tiên hoàn thành target/evaluation cùng nhau; P3 phụ trách điểm và adapter, P2 giữ bàn giao model. Cắt hình PAL mở rộng, model/encoder mới và thư viện ngoài trước; không cắt phép đối chiếu công sửa chính.

### 5.7 Git và dữ liệu

Giữ các nhánh/thay đổi đang có; không tạo lại nhánh theo lịch cũ. PR chỉ chứa phạm vi người phụ trách. Không commit BDD/GT/weights; dùng manifest+hash và gói bàn giao riêng. Mọi push/merge/phát hành cần yêu cầu tương ứng. Không sửa giao diện trong phạm vi này.

---

## 6. Rủi ro và phương án dự phòng

| Rủi ro | Dấu hiệu | Phương án |
|---|---|---|
| Không biết `bdd10_best.pt` đã học tập nào | Không tìm thấy log train | Không dùng nó cho thí nghiệm; dùng YOLO11s COCO + fine-tune (Bước 5) |
| Bọc NMS của Ultralytics không chạy với phiên bản hiện tại | Không gọi được hàm / lỗi shape | Dùng phương án predict với `iou=0.99`, ghi rõ là xấp xỉ |
| GPU thiếu hoặc phiên Kaggle mất | Không còn phiên/file | Khôi phục từ handoff đã kiểm; không ghi đè run. Giữ protocol AL hiện tại; giảm quy mô chỉ ở thí nghiệm mới. Estimator/đánh giá có thể chạy CPU khi phù hợp |
| Lớp hiếm không đủ mẫu cho CLC | Lỗi fit, hệ số vô lý | Fallback sang CLC chung (mục 2.8) |
| PAL không thắng Random/Entropy | Bảng Bước 5 | Báo trung thực; phân tích bằng ablation và tỷ lệ lớp hiếm; không chỉnh tham số trên Test |
| Số liệu cũ trong slide chưa rõ có bị lộ dữ liệu không | Bảng trạng thái ở Bước 0.6 | Ghi đúng một trong ba trạng thái; chỉ thay bằng số mới khi số cũ ở trạng thái "đã xác nhận leakage" hoặc "chưa xác minh provenance" |
| `effort_proxy` không tương quan với công sửa thật | ρ thấp ở Bước 6.3 | Không bật `effort_level`; giữ nhãn "proxy" và báo đúng giới hạn (đặc biệt là phần FN) |
| PAL/mAP chiếm hết thời gian | Chưa có bảng công sửa | Ưu tiên protocol/target/evaluation estimator; AL chạy song song, báo phần còn thiếu trung thực |
| Nhầm chất lượng box với công sửa toàn ảnh | expected_fp được báo là B_full | Tách định nghĩa, đo riêng FN/resize/relabel; chỉ công bố B_hat khi có estimator và sai số kiểm chứng |
| Đổi detector làm estimator lệch | Hash/config không khớp | Tạo S1 mới, fit/hiệu chỉnh artifact tương thích; từ chối gắn score của checkpoint cũ |

---

## 6b. Phạm vi bắt buộc và phần hỗ trợ/mở rộng

Ưu tiên **đầu ra correction estimator → targets/metric/baseline → kiểm chứng → tích hợp và báo cáo**.

| Bắt buộc cho kết luận estimator | Hỗ trợ / mở rộng |
|---|---|
| Provenance, split theo nhóm, Test lock, input không GT | PAL/Random/Entropy theo protocol giữ lại; hoàn thiện kết quả đã cam kết song song |
| Chất lượng pre-label, công sửa/proxy và review priority có định nghĩa | Difficulty/novelty/relevance và hình PAL giải thích chọn train |
| Targets T-04, baseline, MAE nếu có B_hat, Brier, calibration, Spearman/Precision@k, coverage | OC-cost, ObjectLab, tiêm lỗi quy mô lớn, encoder/seed thêm |
| FN/zero-box/null và phạm vi áp dụng được công khai | Đo thời gian sửa thật: mở rộng hữu ích, chưa có thì không gọi output là phút |
| Estimator khớp checkpoint, export review và demo bằng UI hiện có | Model train50epochs và các tối ưu detector, kiểm riêng trước dùng |
| Kết quả thực tế, protocol khóa trước Test, báo cả kết quả không đạt | Biểu đồ cụm/UMAP, Cohere, SAM3 và giao diện mới |

Tiêm lỗi bản nhỏ có thể dùng minh họa sau phép đo chính; không thay kết quả trên pre-label thật. Nếu thiếu số B_hat hợp lệ, giao bản quality/effort proxy có giới hạn và ghi phần dự đoán số thao tác chưa hoàn thành; không đổi tên proxy để đạt checklist.

---

## 7. Câu hỏi mentor có thể hỏi — trả lời chuẩn bị sẵn

| Câu hỏi | Trả lời |
|---|---|
| Vì sao 10 cụm? | Không còn chia K cụm. PAL dùng RCSP (phạt theo cosine theo thứ hạng) |
| Làm sao lấy đúng ảnh model đang yếu, không lấy ảnh đã tốt? | LIUS đo khoảng cách tới ranh giới TP/FP do CLC học từ dữ liệu có nhãn; ảnh có box sát ranh giới được ưu tiên (Fig. 3). Lưu ý: entropy thấp **không** có nghĩa là ảnh tốt — box chắc chắn sai cũng có entropy thấp, nên tool không tự bỏ qua ảnh mà vẫn đưa vào review |
| 3 con số difficulty / novelty / relevance lấy từ đâu? | difficulty = LIUS lớn nhất; novelty = 1 − max cosine so với ảnh đã gán nhãn; relevance = RCDI. Điểm tổng `pal_score` giữ đúng công thức PAL gốc |
| Effort level có đo đúng công sửa không? | Công sửa thật đo bằng matcher T-04 (xoá/thêm/đổi lớp/chỉnh hình học). Effort chỉ được gọi là "mức công sửa" khi đã có tương quan với số này; trước đó ghi là proxy. Quality score không thấy vật bị bỏ sót — báo rõ giới hạn |
| Có overfit nữa không? | Chia nhóm, truy nguồn và giữ Test khỏi tuning giúp kiểm soát rủi ro; không bảo đảm hết overfit. Kết luận dựa trên holdout, coverage và trạng thái artifact đã kiểm. |
| Kết quả có đúng paper không? | Thí nghiệm AL dùng PAL gốc (với các lựa chọn ghi ở mục 2.8), so với Table 1 ở quy mô nhỏ hơn. Phần chấm trong CVAT là biến thể ứng dụng, ghi rõ khác biệt ở mục 2.9 |
| Tool cho người gán nhãn được gì? | Ước lượng chất lượng/công sửa pre-label và xếp thứ tự review, có lý do và trạng thái; người dùng sửa trên CVAT hiện có. PAL chọn train là chức năng hỗ trợ riêng. |
| Tại sao 5 vòng train? | Để kiểm chứng cách chọn dữ liệu, không chứng minh trực tiếp estimator đo đúng công sửa. Kết quả chính vẫn là so dự đoán công sửa với tham chiếu. |
| Công sửa là bao nhiêu phút? | B_full là số thao tác theo matcher; chưa có đo thời gian người dùng thì không quy đổi sang phút. |
| Vì sao model mAP cao hơn chưa đủ? | Estimator còn phải có xác suất và số công sửa/xếp hạng đúng trên dữ liệu mới; đánh giá bằng metric riêng, cùng pre-label với baseline. |

---

## 8. Tài liệu và repo tham khảo

| Công trình | Dùng để | License | Cách dùng code (mục 3.3) | Link |
|---|---|---|---|---|
| PAL (CVPR 2026) | Phương pháp cho nhánh chọn dữ liệu AL hỗ trợ | — | Không có code, tự triển khai | [arXiv:2605.10349](https://arxiv.org/abs/2605.10349) |
| PPAL (CVPR 2024) | Code nền của PAL, baseline Entropy | Apache-2.0 | Port công thức Entropy + chia tập AL | [ChenhongyiYang/PPAL](https://github.com/ChenhongyiYang/PPAL) |
| ObjectLab (Cleanlab) | Đối chứng phát hiện lỗi nhãn | Apache-2.0 | `pip install cleanlab`, gọi API | [cleanlab/cleanlab](https://github.com/cleanlab/cleanlab) |
| OC-cost (CVPR 2022) | Thước đo công sửa thứ hai | MIT | Chép `ot_cost.py` (4 hàm) | [mayu-ot/oc-cost](https://github.com/mayu-ot/oc-cost) |
| MetaDetect | Căn cứ cho đặc trưng pre-NMS count | Không có | Chỉ tham khảo, không chép | [schubertm/MetaDetect](https://github.com/schubertm/MetaDetect) |
| REC✓D / Rechecked | Cách báo cáo lỗi nhãn và tiêm lỗi | — | Tham khảo cách báo cáo | [JonathanKlees/rechecked](https://github.com/JonathanKlees/rechecked) |
| TmoTA (CHI 2023) | Thiết kế đo thời gian gán nhãn thật | — | Tham khảo | [sgumhold/TmoTA](https://github.com/sgumhold/TmoTA) |

---

## 9. Việc cần làm ngay

1. **P2 + P5:** bàn giao PAL5 đã kiểm và chốt checkpoint/protocol estimator trước đợt Test cuối; giữ bản train tối ưu riêng.
2. **P1:** bàn giao S1 đúng checkpoint/config cho L/Calib/Test; reuse S4 đã kiểm. Không cần chọn batch sau PAL5 để làm estimator cuối.
3. **P4:** tạo target T-04 cho cùng S1, kiểm số thao tác và ảnh không detection; GT/target để ngoài input scoring.
4. **P3:** kiểm artifact cũ có phù hợp không, bàn giao CLC/S2 và correction estimator hoặc proxy đúng nghĩa; khóa fit IDs, policy review và trường bổ sung.
5. **P5:** baseline, MAE nếu có B_hat, Brier/reliability, Spearman/Precision@k/coverage; chọn cấu hình trên Calib rồi đóng băng trước Test.
6. **P3 + P2:** kiểm luồng backend/CLI/export với UI hiện có; không thay giao diện.
7. **P5 cùng cả nhóm:** mở đầu báo cáo bằng kết quả estimator và giới hạn; đưa AL/mAP và model tối ưu thành phần hỗ trợ riêng.

### Nhật ký điều chỉnh

- **09/12/2026:** theo yêu cầu trực tiếp của Nhật Anh, chuyển trọng tâm từ tái lập PAL sang Pre-label Correction Estimator; giữ công thức và kết quả AL, bổ sung protocol/metric/baseline cho công sửa, đổi phân công và thứ tự nghiệm thu, tách train tối ưu model cho tool và giữ nguyên UI.
- **Bổ sung sau khi kiểm PAL5:** đồng bộ [hướng triển khai](Huong_Sua_Bam_De_Tai.md), thêm đầu ra dataset/ảnh/box/lớp, phân biệt routing với auto-accept, proxy FP/FN với tổng công sửa và cập nhật phân công sau vòng5.
- Chỉnh kế hoạch không đồng nghĩa đã triển khai estimator mới hoặc đã có kết quả Test. Các trạng thái kỹ thuật và phép đo phải cập nhật bằng artifact thực tế.
