# Kế hoạch cải thiện M31 × AutoCVAT — v2.23 (chi tiết, bám paper PAL)

> **Nguồn:**
> - Biên bản họp mentor 07/12/2026 (`1207.txt`).
> - Paper: R. Sharma, J. T. C. Bersamin, K. Subramanian, *Portable Active Learning for Object Detection* (PAL), CVPR 2026 — đã đọc bản đầy đủ 10 trang (CVF Open Access), [arXiv:2605.10349](https://arxiv.org/abs/2605.10349).
> - Code hiện tại: AutoCVAT/M31 `v2.22.0` (commit `402bb3f`), dữ liệu trong `data/`.
>
> **Demo:** 09/12/2026 (xem phân công song song ở mục 5). **Hạn bàn giao:** 10/12/2026 21:15 (Asia/Saigon).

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
| **Tập Test** | Ảnh **chỉ dùng một lần** để báo cáo kết quả cuối; model và người làm thí nghiệm không được "nhìn" trước | 1.000 ảnh BDD val, khóa bằng SHA-256 |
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
| **PAL** (Portable Active Learning) | Phương pháp chọn ảnh của paper CVPR 2026. "Portable" = chỉ cần đầu ra của model, cắm vào detector nào cũng được | Phương pháp chính của v2.23 |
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
| **Công sửa** (edit burden, `B_full`) | Số thao tác thực tế người gán nhãn phải làm: **xoá** box thừa, **thêm** vật bị thiếu, **đổi lớp**, **chỉnh hình học** box lệch. Đếm bằng matcher T-04 đã chốt, mỗi box/GT chỉ được tính một lần |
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

**Vấn đề hiện tại (theo mentor):**
1. Kết quả bị "ảo" do **lộ dữ liệu**.
2. Phạm vi đề tài quá rộng.
3. Nhóm tự dò phương pháp, chưa bám một paper cụ thể.
4. Chia **K=10 cụm** mà không có căn cứ và không có bước xử lý tiếp theo.
5. Chưa ra được **đầu ra cuối cùng là quality score / effort level**.

**Hướng đi v2.23:**
- Tái lập **PAL** đúng như paper, ở quy mô nhỏ vừa với thời gian còn lại.
- Dùng PAL làm lõi để mỗi ảnh có 3 con số mentor yêu cầu: **difficulty, novelty, relevance**, gộp thành **pal_score / priority level** để **chọn ảnh train**.
- Tách riêng đầu ra **công sửa**: quality score (box đang có) + công sửa đối chiếu offline (xoá / thêm / đổi lớp / chỉnh hình học). **Effort level** chỉ được gọi đúng tên sau khi đã kiểm chứng; trước đó là *proxy*.
- Chứng minh bằng 3 loại bằng chứng, theo thứ tự ưu tiên:
  - (a) vòng active learning thu nhỏ, công bằng, so với Random/Entropy;
  - (b) `p_tp` có hiệu chuẩn tốt không (Brier, biểu đồ hiệu chuẩn) và quality score tương quan với công sửa thật đến đâu;
  - (c) kiểm tra bổ sung nhỏ: tiêm lỗi vào pre-label, đo tool bắt được bao nhiêu.
- Công thức PAL gốc và biến thể ứng dụng cho CVAT được tách bạch (mục 2.9).

**Điều kiện tiên quyết:** kiểm tra lộ dữ liệu trước. Mỗi số liệu cũ được gán một trong ba trạng thái (*đã xác nhận leakage / chưa xác minh provenance / đã kiểm tra trong phạm vi xác định*), không kết luận trước khi kiểm tra.

---

## Quyết định đã chốt (08/12/2026)

Nguyên tắc: **ưu tiên những gì chắc chắn xong trước code freeze 12:00 ngày 09/12; phần rủi ro có sẵn phương án cắt.** Khi mục nào khác trong tài liệu mâu thuẫn với bảng này, **bảng này được ưu tiên**.

### Tổ chức và hạ tầng

| # | Việc | Quyết định |
|---|---|---|
| Q1 | Mốc thời gian | Code freeze **12:00 ngày 09/12**, bất kể giờ demo. Demo sớm thì bỏ bớt một lượt tập dượt |
| Q2 | Số người | 5 người; vắng người thì dùng phương án 4 người (mục 5.7) |
| Q3 | Xếp luồng | **P1: Nguyễn Bá Duy; P2: Hoàng Nhật Anh; P3: Cường; P4: Phạm Mạnh Hùng; P5: Đỗ Huy Kiên.** Phạm vi file và đầu ra theo mục 5.2 |
| Q4 | GPU | 3 tài khoản Colab chạy song song Random / Entropy / PAL; **Kaggle (T4 miễn phí, 30 giờ/tuần) làm dự phòng** khi Colab ngắt phiên |

### Thí nghiệm

| # | Việc | Quyết định |
|---|---|---|
| Q5 | Detector | **YOLO11s pretrained COCO**; không dùng `bdd10_best.pt` cho thí nghiệm |
| Q6 | Quy mô | Pool 10k ảnh BDD train, Test 1k ảnh BDD val, 250 ảnh/vòng, 4 vòng (5 lần train), **20 epoch**, imgsz 640, 1 seed |
| Q7 | Quy tắc cắt | Nếu lượt chạy thử 17:00 ngày 08/12 cho thấy một vòng > 35 phút → **pool giảm xuống 5k**, giữ nguyên các thông số khác. Không bàn lại |
| Q8 | Hợp đồng dữ liệu | Chấp nhận nguyên S1–S4 ở mục 5.3; họp chốt tối đa 30 phút |
| Q9 | Chi tiết paper bỏ ngỏ | Chấp nhận nguyên mục 2.8 (IoU gán 0.5 cùng lớp, entropy nhị phân, fallback CLC 20/5, ViT, α = 0.9, β = 0.04, γ = 0.02). **Không tinh chỉnh** |
| Q10 | Matcher | Công sửa đo bằng matcher T-04 primary (pair 0.5 / keep 0.75); TP ở IoU 0.5 chỉ dùng để train CLC trong PAL |

### Ngưỡng (chốt trước khi xem kết quả trên Test)

| # | Việc | Quyết định |
|---|---|---|
| Q11 | Bật `effort_level` | Chỉ khi **Spearman ρ ≥ 0.5 và p < 0.01** giữa `effort_proxy` và `B_full` trên Test. Chưa đạt thì giữ tên `effort_proxy` |
| Q12 | `priority_level` | Phân vị 50% / 85% của `pal_score` trên Calib |
| Q13 | Phạm vi thu hẹp | Mặc định **`pedestrian × night`**. Chỉ đổi nếu ma trận Bước 1 cho thấy ô này < 30 object hoặc recall không thấp hơn các ô khác |

### Phạm vi demo 09/12

| # | Việc | Quyết định |
|---|---|---|
| Q14 | Bắt buộc có | Bảng leakage + trạng thái số liệu cũ; AL vòng 1–3 (Random / Entropy / PAL); Brier + biểu đồ hiệu chuẩn; ρ giữa `effort_proxy` và `B_full`; Fig. 2, Fig. 3; `pal_select` + `/m31/pal/score` chạy trên ảnh thật; bảng tiêm lỗi bản nhỏ (chỉ M31) |
| Q15 | Hình thức demo | Chạy CLI + mở `results.md` tự sinh. **Widget chỉ làm nếu xong trước 16:00 ngày 09/12**, không thì bỏ |
| Q16 | OC-cost | Làm **chỉ khi** P5 xong phần đánh giá chính trước 18:00 ngày 08/12 |
| Q17 | Dời sang 10/12 | ObjectLab (cả 6.3 và 6.4), seed 2–3, ablation, PPAL đầy đủ, M31 Hub, Cohere, chạy lại SAM 3 |

### Repo

| # | Việc | Quyết định |
|---|---|---|
| Q18 | Thư viện | `pot` vào `requirements-v223.txt` ngay; `cleanlab` thêm ngày 10/12 |
| Q19 | 4 file chưa commit | `nodes/Inference.py`, `nodes/AnnotMaker.py` (thêm confidence) → commit lên nhánh của P1. Hai file `project_config.json`: chủ máy tự kiểm tra có khoá/thông tin cá nhân không rồi mới quyết |

---

## 1. Góp ý của mentor → yêu cầu cụ thể

| # | Mentor nói | Yêu cầu nhóm phải đáp ứng | Bằng chứng nộp kèm |
|---|---|---|---|
| M1 | Dữ liệu chia ngẫu nhiên, model học luôn tập test → overfit | Truy nguồn checkpoint, chia lại dữ liệu theo nhóm, khóa tập Test, gán trạng thái cho từng số liệu cũ | Báo cáo leakage, bảng trạng thái số liệu, bảng số trước/sau |
| M2 | Phạm vi rộng quá (data mining, catalog…) | Chốt 1–2 lớp × điều kiện cụ thể dựa trên dữ liệu | Ma trận điểm yếu + `scope_v2.23.json` |
| M3 | "Bám chắc phương pháp có sẵn, implement đúng kết quả paper rồi mới mở rộng" | Tái lập PAL đúng công thức và hệ số | Unit test từng công thức, bảng so với Table 1 của paper |
| M4 | "Vì sao 10 cụm, không phải 20, 30? Chia xong thì làm gì?" | Bỏ K tùy ý; dùng RCSP; nếu vẽ cụm thì chọn k có căn cứ | Biểu đồ silhouette, UMAP, hình kiểu Fig. 2 và Fig. 3 của paper |
| M5 | "Ra được 3 con số difficulty, novelty, relevance → effort level; thấp thì không train, cao thì train" | Đầu ra mỗi ảnh có đủ 3 số + `pal_score` / `priority_level` (chọn train) + quality score / effort proxy (công sửa), định nghĩa rõ từng trường | JSON/CSV đầu ra, widget hiển thị, bảng kiểm chứng ở Bước 6 |
| M6 | "Mục tiêu là quality score, đừng lạc sang mAP model" | mAP chỉ dùng để đánh giá cách chọn ảnh; sản phẩm chính là điểm số cho từng ảnh | Phần kết quả mở đầu bằng quality score |

---

## 2. Paper PAL — các chi tiết cần tái lập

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

## 3. Hiện trạng dữ liệu và code (đã kiểm tra)

### 3.1 Dữ liệu (`data/manifest.jsonl`, `split_registry.json`)

- 2000 ảnh, **đều lấy từ BDD100K `val`**. Chia: MetaTrain 1000 / Tune 400 / Calib 300 / Test 300. Seed 31.
- `scene_id` = **tên keyframe của chính ảnh** (`scene_id_source = bdd100k_keyframe_name`). Mỗi ảnh là một nhóm riêng, nên `GroupKFold(scene_id)` thực chất vẫn là chia ngẫu nhiên theo ảnh.
- Detector `weights/bdd10_best.pt` có provenance `unverified` trong T-02 (sau đó T-03 ghi đã xác minh SHA). Tuy vậy, **chưa có bằng chứng checkpoint này không được train hoặc được chọn trên BDD val**.
  - Nếu checkpoint đã học hoặc được chọn trên val, cả 2000 ảnh dev đều không còn là dữ liệu chưa thấy. Đây là nghi vấn số 1 cho chuyện "lộ dữ liệu" mentor nói.
- Luồng SAM 3 critic chưa đi qua cổng kiểm tra leakage (`check_grouped_split_leakage`).

### 3.2 Code có thể dùng lại

| File | Đang làm | Dùng cho v2.23 |
|---|---|---|
| `detector_adapter.py::run_yolo_inference` | `model.predict(conf, iou)`, chỉ trả kết quả sau NMS | Thêm chế độ lấy box trước NMS (Bước 2.1) |
| `nodes/Inference.py` (đang sửa, chưa commit) | Thêm `element.scores` (confidence) | Giữ lại; bổ sung `pre_nms_count` |
| `nodes/AnnotMaker.py` (đang sửa, chưa commit) | Ghi `score` vào COCO annotation | Giữ lại; ghi thêm `pre_nms_count`, `lius` |
| `m31_core/evaluator.py` | Ghép box cùng lớp theo IoU, COCOeval | Gán nhãn TP/FP cho CLC |
| `m31_core/embedding_mining.py` | dHash, CLIP/DINOv2 (tùy chọn), `check_grouped_split_leakage` | Thêm backend ViT; cổng chống lộ dữ liệu |
| `m31_core/slice_eval.py` | Ma trận lớp × điều kiện | Bước 1: chọn phạm vi |
| `m31_core/mining_queue.py` | `P = (aU + bN + cR)/C`, hệ số PPAL cố định | Thêm `policy="pal"` gọi sang `pal_selector` |
| `m31_core/estimator.py` | `quality_score = 100·mean P(TP)` | Định nghĩa lại đầu ra (Bước 4) |
| `tools/run_mining_retrain_benchmark.py` | Khung thí nghiệm retrain, có cổng chống lộ dữ liệu, chạy được trên Colab | Vòng AL ở Bước 5 |
| `notebooks/AutoCVAT_SAM3_Colab.ipynb` | Chạy GPU trên Colab | Train YOLO cho từng vòng AL |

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

### Bước 3 — Bỏ K=10, thay bằng hình có căn cứ (09/12)

1. RCSP lo phần đa dạng nên **không cần K-means** trong pipeline chọn ảnh. Trả lời mentor: *"Paper PAL không chia cụm; độ đa dạng được phạt theo thứ hạng bằng cosine similarity."*
2. Làm lại **Fig. 2** (CLC của lớp đã chọn qua các vòng) và **Fig. 3** (không gian LIUS + top-100 được chọn). Hai hình này lấy trực tiếp từ dữ liệu của Bước 5, chi phí thấp.
3. *(Mở rộng)* Nếu vẫn muốn hình cụm cho slide: quét `k = 2…30`, chọn k theo silhouette, vẽ UMAP kèm ảnh đại diện.

### Bước 4 — Đầu ra cho tool: tách "ưu tiên chọn ảnh" và "công sửa" (09/12)

**Nguyên tắc:** hai câu hỏi khác nhau, hai nhóm trường khác nhau.

| Câu hỏi | Nhóm trường | Dùng cho |
|---|---|---|
| *Ảnh nào đáng đưa vào gán nhãn/train?* | `difficulty`, `novelty`, `relevance`, `pal_score`, `priority_level` | Active learning |
| *Ảnh này tốn bao nhiêu công sửa?* | `quality_score`, `expected_fp`, `effort_proxy` → `effort_level` (sau khi kiểm chứng) | Người gán nhãn trong CVAT |

Có hai chế độ dùng chung lõi PAL:
- **(a) Chọn batch (AL):** đúng PAL gốc (mục 2.9), xuất danh sách `S_r`.
- **(b) Chấm từng ảnh trong CVAT:** dùng biến thể ứng dụng (mục 2.9), xuất các trường dưới đây.

**4.1 Nhóm ưu tiên chọn ảnh**

| Trường | Cách tính | Ghi chú |
|---|---|---|
| `difficulty` | LIUS lớn nhất trong ảnh | Chỉ hiển thị, không cộng thêm vào điểm |
| `novelty` | `1 − max cos` so với toàn bộ embedding ảnh đã gán nhãn | Biến thể ứng dụng (khác RCSP gốc) |
| `relevance` | RCDI (min-max) | Chỉ hiển thị |
| `pal_score` | Công thức gốc: `0.9·LIUS + 0.02·RCSP + 0.04·(CWIE + RCDI)` | CWIE chỉ xuất hiện **một lần** |
| `priority_level` | `low / medium / high` theo phân vị 50% / 85% của `pal_score` trên Calib | Chỉ nói về mức ưu tiên chọn ảnh, **không** nói về công sửa |

**4.2 Nhóm công sửa**

| Trường | Cách tính | Ghi chú |
|---|---|---|
| `quality_score` | `100 · mean(p_tp)` trên các box đang có | Không thấy vật bị bỏ sót (FN). Ảnh **không có detection → `null`** |
| `expected_fp` | `Σ (1 − p_tp)` | Chỉ phần box thừa/sai, không gồm FN |
| `effort_proxy` | `low / medium / high` từ `expected_fp` và `quality_score` (ngưỡng chọn trên Calib) | Ghi rõ **proxy** trong JSON và widget |
| `effort_level` | Chỉ bật khi Bước 6 chứng minh `effort_proxy` tương quan đủ với công sửa thật (ρ ≥ 0.5 và p < 0.01 trên Test — Q11) | Nếu chưa đạt: không hiển thị trường này |

**4.3 Quyết định (`decision`)**

| Điều kiện | Quyết định | Lý do |
|---|---|---|
| Ảnh không có detection | `review` | Có thể toàn bộ vật bị bỏ sót; không mặc định là tốt |
| `priority_level = high` | `train` + `review` | Ảnh đáng học |
| `effort_proxy` medium/high | `review` | Có khả năng phải sửa nhiều |
| Còn lại | `review` (mặc định) | **Không** có nhánh `skip` tự động |

Bỏ hẳn suy luận *"điểm thấp → model đã tốt → skip"*: entropy thấp xảy ra cả khi box **gần như chắc chắn đúng** (`p_tp ≈ 1`) lẫn **gần như chắc chắn sai** (`p_tp ≈ 0`, box cần xoá). Nhánh `auto-accept` chỉ được thêm sau khi có bằng chứng ở Bước 6.

**4.4 Khác**
- Mọi ngưỡng chỉ được chọn trên **Calib**; Test chỉ dùng để báo cáo.
- Widget/M31 Hub: 3 thanh (difficulty/novelty/relevance), nhãn priority, nhãn effort (ghi "proxy" nếu chưa kiểm chứng), lý do.
- Schema `m31.core_output.v2` giữ tương thích với các trường cũ.
- *(Mở rộng)* Cohere explain đọc thêm các trường mới.

### Bước 5 — Thí nghiệm active learning (09/12 → 10/12 sáng, chạy nền trên Colab)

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

**Chi phí ước tính (chưa kiểm chứng):** 3 phương pháp × 5 lần train × ~10–15 phút (YOLO11s, ≤ 1250 ảnh, GPU T4) ≈ 3–4 giờ GPU cho 1 seed. Với 20 epoch (Q6), ước tính mỗi vòng ~20 phút gồm train + inference 10k ảnh, mỗi phương pháp ~1,5–2 giờ; chạy song song trên 3 tài khoản.

**Chạy thử bắt buộc trước khi chạy thật:** một vòng đầy đủ với 250 ảnh gồm *train → inference toàn pool (kèm pre-NMS) → embedding → chọn ảnh PAL*. Đo thời gian từng khâu, rồi cập nhật lại ước tính. Nếu vượt ngân sách GPU thì giảm pool/epoch theo bảng rủi ro **trước** khi chạy 3 phương pháp.

**Công bằng giữa các phương pháp:** cùng tập khởi tạo, cùng seed, cùng cấu hình train, cùng tập Test khóa; chỉ khác bước chọn ảnh.

**Kết quả cần có:**
- Bảng giống Table 1 và đường mAP theo vòng.
- Tỷ lệ phần trăm ảnh lớp hiếm được chọn ở mỗi phương pháp (kiểm tra class budget có tác dụng).
- Thời gian chạy phần chọn ảnh (paper nói chi phí tuyến tính).

**Kỳ vọng hợp lý:** PAL ≥ Entropy > Random ở vòng 2–3. Nếu không đạt, báo đúng số và phân tích bằng ablation; không tinh chỉnh trên Test.

### Bước 6 — Kiểm chứng `p_tp`, quality score và công sửa (09/12 → 10/12)

**6.1 Định nghĩa công sửa thật (offline, cần GT)**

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

**6.3 Quality score / effort proxy có phản ánh công sửa không** (trên Test)
- Spearman ρ giữa (`quality_score`, `expected_fp`, `effort_proxy`) và `B_full`. Báo riêng phần **delete/relabel/resize** (những gì box đang có nhìn thấy được) và phần **add** (FN — quality score không thấy được), để chỉ rõ giới hạn.
- Precision@k: trong top-k ảnh bị chấm effort cao, bao nhiêu ảnh thật sự có `B_full` cao.
- Ảnh không có detection: báo riêng số lượng và `B_full` trung bình của nhóm này.
- Baseline: mean confidence, health score cũ. *(Mở rộng: ObjectLab xếp hạng ảnh theo `get_label_quality_scores`.)*
- Chỉ bật `effort_level` (Bước 4.2) nếu đạt ngưỡng đã chốt trước (Q11: ρ ≥ 0.5 và p < 0.01).
- Chưa xây mô hình dự đoán công sửa mới nếu không đủ thời gian.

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

### Bước 7 — Tích hợp, báo cáo, phát hành (10/12)

| Việc | File |
|---|---|
| Endpoint `/m31/pal/score` (chấm từng ảnh) và `/m31/pal/select` (chọn batch) trong `server.py` | `server.py` |
| Widget: 3 thanh, nhãn priority, nhãn effort (ghi "proxy" nếu chưa kiểm chứng), nút "Chọn batch cần gán nhãn" | `web_client/devtools_snippet.js` → `tools/propagate_bundle.py` |
| Báo cáo khoa học | `reports/M31_PAL_Report_v2.23.md` |
| Slide: Fig. 2/3 tự làm, bảng AL, tương quan, tiêm lỗi, ablation | `m31/M31_Architecture_Presentation_v2.23.html` |
| Phiên bản | `tools/bump_version.py` → `2.23.0`, `CHANGELOG.md` |
| Test | `pytest tests/test_pal_*.py` và bộ test cũ phải pass |

---

## 5. Phân công song song — mục tiêu demo 09/12

> **Mốc:** demo hoàn chỉnh **09/12** (giả định 21:15; nếu demo sớm hơn thì dời các mốc chiều 09/12 lên tương ứng). Ngày 10/12 chỉ để chạy nốt vòng/seed, hoàn thiện báo cáo và phát hành v2.23.0.
>
> **Cách chia:** chia theo **module code và đường phụ thuộc**, không theo phân công cũ. **Cả 5 người đều code.** Giao diện, slide, báo cáo và các việc lặt vặt dồn về **sau code freeze** (chiều 09/12) và làm chung.

### 5.1 Nguyên tắc

1. **Chốt hợp đồng dữ liệu trước, code sau.** 30 phút đầu ngày 08/12 chốt S1/S2/S3 + fixture (mục 5.3). Sau đó ai cũng code và test trên fixture, không chờ dữ liệu thật.
2. **Mỗi người sở hữu một nhóm file**; không hai người sửa cùng một file. Nối giữa các module chỉ qua định dạng S1/S2/S3.
3. **GPU bắt đầu chạy sớm nhất có thể.** Vòng 1 (250 ảnh ngẫu nhiên) **giống nhau cho cả 3 phương pháp** → train ngay khi có split, trong lúc lõi PAL còn đang viết.
4. **3 tài khoản Colab chạy song song** Random / Entropy / PAL từ vòng 2.
5. **Báo cáo là sản phẩm phụ của code:** script đánh giá tự sinh bảng và hình (`reports/m31_v223/results.md` + PNG). Chiều 09/12 chỉ cần ghép vào slide.
6. Ba điểm đồng bộ 15 phút: 12:00, 17:00, 21:15. Bị chặn thì nhắn ngay.

### 5.2 Năm luồng code

| Luồng | Phụ trách | Sở hữu file | Kỹ năng phù hợp | Bước trong kế hoạch |
|---|---|---|---|---|
| **P1. Inference + pre-NMS + embedding** | **Nguyễn Bá Duy** | `m31_core/pal/prenms.py`, `m31_core/pal/embed.py`, `tools/run_inference_v223.py`, sửa `detector_adapter.py` / `nodes/Inference.py` | Quen bên trong Ultralytics/PyTorch | 2.1 |
| **P2. Train + vòng AL + baseline** | **Hoàng Nhật Anh** | `tools/pal_al_loop.py`, `tools/bdd_to_yolo.py`, `tools/baselines/{random,entropy}_sampler.py`, notebook Colab | Quen train YOLO, Colab, quản lý chạy dài | 5 |
| **P3. Lõi toán PAL** | **Cường** | `m31_core/pal/{lius,budget,guide,selector}.py`, `tools/pal_select.py`, `tests/test_pal_*.py`, fixture; sau đó endpoint trong `server.py` | Giỏi numpy/sklearn, cẩn thận công thức | 2.2–2.4, 4, 7 (endpoint) |
| **P4. Dữ liệu + chống lộ dữ liệu + công sửa thật** | **Phạm Mạnh Hùng** | `tools/build_split_v223.py`, `data/v223/*`, `reports/m31_v223/{provenance,leakage,result_status}.*`, `tools/fault_inject.py`, `tools/edit_cost_v223.py` | Cẩn thận dữ liệu, hiểu matcher T-04 | 0, 1, 6.1, 6.4 (sinh lỗi) |
| **P5. Đánh giá + thư viện ngoài + tự sinh báo cáo** | **Đỗ Huy Kiên** | `m31_core/third_party/oc_cost.py`, `m31_core/adapters/cleanlab_adapter.py`, `tools/eval_v223.py`, `tools/plot_v223.py`, `reports/m31_v223/thresholds_prereg.md` | Thống kê, vẽ biểu đồ | 3 (Fig. 2/3), 6.2–6.4 (đo) |

**Phân công đã chốt theo Q3:** P1 — Nguyễn Bá Duy; P2 — Hoàng Nhật Anh; P3 — Cường; P4 — Phạm Mạnh Hùng; P5 — Đỗ Huy Kiên. P1 và P2 nằm trên đường găng; phạm vi sở hữu file, đầu ra và các mốc phối hợp giữ theo bảng trên và mục 5.4–5.5.

### 5.3 Hợp đồng dữ liệu — chốt 08:00–08:30 ngày 08/12

| Mã | Nội dung | Người soạn | Ai dùng |
|---|---|---|---|
| **S1** — prediction v2 | 1 dòng JSONL/ảnh: `image_id`, `boxes[i] = {xyxy, class_name, conf, pre_nms_count}` | P1 | P2, P3, P5 |
| **S2** — đầu ra PAL | Mỗi ảnh: `difficulty, novelty, relevance, pal_score, priority_level, quality_score (nullable), expected_fp, effort_proxy, decision, reasons[]`; mỗi box: `p_tp, lius` | P3 | P5, endpoint, widget |
| **S3** — split manifest | `image_id, group_id, split ∈ {pool, calib, test}, image_path, gt_path, sha256` | P4 | P1, P2, P5 |
| **S4** — embedding | `embeddings.npy` + `embedding_ids.json` (cùng thứ tự) | P1 | P3 |
| **Fixture** | `tests/fixtures/pal_v223/`: 20 ảnh giả lập, S1-S4 và GT riêng; S1 ở `predictions.jsonl`; có ảnh không box, box trùng, lớp hiếm | P3 tổng hợp; P1/P4 hỗ trợ | Tất cả |

Quy ước S1-S4 đã chốt tại [PAL Data Contract v1](../../docs/m31/PAL_Data_Contract_v1.md). Schema máy đọc ở `m31/schema/pal_v1/`. Kiểm tra bộ mẫu bằng `python -X utf8 tools/validate_pal_contract.py tests/fixtures/pal_v223`.

Sau khi chốt: không đổi/xoá hoặc đổi nghĩa trường lõi. Trường bổ sung dùng `extensions`; thay đổi không tương thích phải tạo phiên bản hợp đồng mới. Các điểm chưa chạy để `null/not_run`; fixture không được dùng làm kết quả nghiên cứu.

### 5.4 Lịch theo giờ

**Ngày 08/12**

| Giờ | P1 — Inference | P2 — Train/AL | P3 — Lõi PAL | P4 — Dữ liệu | P5 — Đánh giá |
|---|---|---|---|---|---|
| 08:00–08:30 | **Cả nhóm:** chốt S1–S4, tạo nhánh, chuẩn bị 3 tài khoản Colab | ← | ← | ← | ← |
| 08:30–12:00 | `prenms.py`: bọc NMS Ultralytics, đếm `pre_nms_count`; test trên 20 ảnh; phương án dự phòng `iou=0.99` | Tải ảnh BDD train/val lên Drive; `bdd_to_yolo.py` (JSON BDD → nhãn YOLO, 10 lớp); hàm train YOLO11s từ một danh sách ảnh | Fixture; `lius.py` (gán TP/FP, CLC từng lớp + fallback, entropy) + test | 0.1 truy nguồn `bdd10_best.pt`; 0.3–0.4 nhóm video, chia pool/calib/test, khoá Test; 0.5 leakage gate | khung `eval_v223.py` (Brier, hiệu chuẩn, Spearman, Precision@k) trên fixture |
| **12:00** | **Đồng bộ 1:** P4 giao S3 → P2 bắt đầu **train vòng 1** (250 ảnh ngẫu nhiên, dùng chung) | | | | |
| 12:30–17:00 | `run_inference_v223.py` xuất S1 cho pool/calib/test; `embed.py` (ViT) chạy embedding toàn pool → S4 | Train vòng 1 (GPU); `pal_al_loop.py` (port `create_jsons` từ PPAL); `random_sampler`, `entropy_sampler` (port `al_acquisition` từ PPAL) | `budget.py`, `guide.py` (CWIE, RCDI, RCSP), `selector.py`, CLI `pal_select.py` + test | 0.6 bảng trạng thái số liệu cũ; Bước 1 ma trận điểm yếu → xác nhận `pedestrian × night` (Q13) → `scope_v2.23.json`; `edit_cost_v223.py` (`B_full` bằng matcher T-04) trên fixture | Ghi ngưỡng Q11–Q12 vào `thresholds_prereg.md`; `oc_cost.py` nếu kịp (Q16); `plot_v223.py` (Fig. 2, Fig. 3, biểu đồ hiệu chuẩn, đường mAP); `eval_v223.py` tự sinh `results.md` |
| **17:00** | **Đồng bộ 2 — chạy thử tích hợp:** model vòng 1 → inference (P1) → chọn ảnh PAL (P3) → train vòng 2. Đo thời gian từng khâu → chốt pool/epoch | | | | |
| 18:00–21:00 | Khởi chạy **PAL** trên Colab tài khoản 1 (Kaggle dự phòng — Q4); tối ưu tốc độ inference nếu chậm | Khởi chạy **Random** (tk 2) và **Entropy** (tk 3); theo dõi | Endpoint `/m31/pal/score`, `/m31/pal/select` theo S2 | `fault_inject.py` (tiêm lỗi vào pre-label, giữ GT sạch); chạy `B_full` trên Test với model vòng 1 | 0.7 chạy lại estimator T-13 trên split mới; chạy `eval_v223.py` trên Test với model vòng 1 |
| **21:15** | **Họp ngày:** kiểm tra checklist 5.6 | | | | |
| Qua đêm | Colab chạy vòng 2→4 | | | | |

**Ngày 09/12**

| Giờ | P1 | P2 | P3 | P4 | P5 |
|---|---|---|---|---|---|
| 08:00–12:00 | Xuất dữ liệu CLC/LIUS mỗi vòng cho Fig. 2/3; hỗ trợ P2 nếu Colab lỗi | Theo dõi vòng 4–5; gom mAP từng vòng vào một file | Chạy `pal/score` trên ảnh demo; quyết định `effort_proxy` theo ngưỡng đã chốt | Chạy M31 trên bộ tiêm lỗi → bảng recall bắt lỗi (ObjectLab dời sang 10/12) | `eval_v223.py` trên model vòng mới nhất: Brier, hiệu chuẩn, ρ, Precision@k; OC-cost nếu đã làm (Q16) |
| **12:00** | **Code freeze:** sau mốc này chỉ sửa lỗi | | | | |
| 12:00–16:00 | **Việc lặt vặt, làm chung:** P3 nối widget tối thiểu (3 thanh + nhãn priority/effort) với endpoint — **bỏ nếu chưa xong lúc 16:00 (Q15)**; P5 + P4 ghép `results.md` vào slide; P1 + P2 slide phần AL; ai xong trước làm `requirements-v223.txt`, `THIRD_PARTY_NOTICES.md` | | | | |
| 16:00–17:30 | **Tập dượt 1** | | | | |
| 17:30–19:30 | Sửa theo tập dượt; quay video dự phòng | | | | |
| 19:30 | **Tập dượt 2 → demo** | | | | |

**Ngày 10/12:** P2 chạy nốt vòng/seed; P5 chạy lại đánh giá cuối; P4 + P5 hoàn thiện báo cáo từ `results.md`; P3 phát hành v2.23.0; widget/M31 Hub đầy đủ nếu còn thời gian.

### 5.5 Phụ thuộc và cách tránh bị chặn

| Ai chờ | Chờ gì | Từ ai, khi nào | Trong lúc chờ |
|---|---|---|---|
| P2 | S3 (split) | P4, 12:00 ngày 08/12 | Chuyển nhãn BDD → YOLO cho toàn bộ ảnh đã tải, viết hàm train |
| P3 | S1 thật, S4 | P1, ~15:00 ngày 08/12 | Code + test hoàn toàn trên fixture |
| P1 | Model vòng 1 | P2, ~15:00 ngày 08/12 | Chạy inference bằng YOLO11s COCO gốc để kiểm tra pipeline; chạy embedding (không cần model) |
| P5 | S1 trên Test, `B_full` | P1, P4, tối 08/12 | Viết và test toàn bộ trên fixture |
| Mọi người | Kết quả AL | Colab qua đêm | Đánh giá trên model vòng mới nhất đã có |

**Đường găng:** P4 (split) → P2 (train vòng 1) → chạy thử tích hợp 17:00 (P1 + P3) → Colab qua đêm.
- Nếu 12:00 chưa có split: P2 dùng tạm pool chia theo `infer_session_group` và **đánh dấu "split tạm"**; khi P4 xong thì train lại vòng 1 (~1 lần train).
- Nếu bọc NMS không chạy trước 15:00: P1 chuyển sang phương án `iou=0.99` để không chặn chạy thử 17:00.

### 5.6 Checklist trước code freeze (12:00 ngày 09/12)

| Luồng | Phải có |
|---|---|
| P1 | S1 có `pre_nms_count` cho pool/calib/test; S4 embedding; dữ liệu Fig. 2/3 |
| P2 | Vòng 1–3 (tối thiểu) của Random/Entropy/PAL, seed 1; bảng thời gian chạy |
| P3 | `m31_core/pal/` pass toàn bộ unit test; `pal_select.py` và hai endpoint chạy trên ảnh thật |
| P4 | `leakage.json` passed; bảng trạng thái số liệu cũ; `scope_v2.23.json`; `B_full` trên Test; bộ pre-label đã tiêm lỗi |
| P5 | Ngưỡng đã chốt trước; `results.md` tự sinh có Brier, hiệu chuẩn, ρ, Precision@k, Fig. 2/3 |

### 5.7 Nếu nhóm chỉ có 4 người

Gộp **P5 vào P4 và P3**:
- P4 xong phần dữ liệu buổi sáng thì nhận `eval_v223.py` + `plot_v223.py` buổi chiều (cùng làm với GT/Test nên liền mạch).
- P3 nhận `oc_cost.py` + `cleanlab_adapter.py` (thuần numpy, nhỏ) sau khi xong lõi PAL.
- Colab song song vẫn dùng 3 tài khoản của P1, P2, P3.

**Không gộp P1 với P2** (cả hai trên đường găng, chạy GPU cùng lúc).

### 5.8 Quy tắc git

- Nhánh: `v223/inference` (P1), `v223/al-loop` (P2), `v223/pal-core` (P3), `v223/data` (P4), `v223/eval` (P5). P3 gộp vào `v223/integration` sau mỗi điểm đồng bộ.
- Review chéo theo cặp phụ thuộc: P1 ↔ P3, P2 ↔ P4, P5 ↔ P4.
- PR chỉ chạm file của luồng mình. Không commit ảnh/dữ liệu BDD và weights; chỉ commit manifest + SHA-256.

---

## 6. Rủi ro và phương án dự phòng

| Rủi ro | Dấu hiệu | Phương án |
|---|---|---|
| Không biết `bdd10_best.pt` đã học tập nào | Không tìm thấy log train | Không dùng nó cho thí nghiệm; dùng YOLO11s COCO + fine-tune (Bước 5) |
| Bọc NMS của Ultralytics không chạy với phiên bản hiện tại | Không gọi được hàm / lỗi shape | Dùng phương án predict với `iou=0.99`, ghi rõ là xấp xỉ |
| GPU Colab không đủ | Hết quota hoặc phiên bị ngắt | Giảm pool xuống 5k, epoch xuống 20, chạy 1 seed; ghi rõ giới hạn |
| Lớp hiếm không đủ mẫu cho CLC | Lỗi fit, hệ số vô lý | Fallback sang CLC chung (mục 2.8) |
| PAL không thắng Random/Entropy | Bảng Bước 5 | Báo trung thực; phân tích bằng ablation và tỷ lệ lớp hiếm; không chỉnh tham số trên Test |
| Số liệu cũ trong slide chưa rõ có bị lộ dữ liệu không | Bảng trạng thái ở Bước 0.6 | Ghi đúng một trong ba trạng thái; chỉ thay bằng số mới khi số cũ ở trạng thái "đã xác nhận leakage" hoặc "chưa xác minh provenance" |
| `effort_proxy` không tương quan với công sửa thật | ρ thấp ở Bước 6.3 | Không bật `effort_level`; giữ nhãn "proxy" và báo đúng giới hạn (đặc biệt là phần FN) |
| Ước tính 3–4 giờ GPU sai | Lượt chạy thử ở Bước 5 | Cập nhật lại kế hoạch trước khi chạy đủ 3 phương pháp |

---

## 6b. Phạm vi bắt buộc và phần mở rộng

Với hạn 10/12, ưu tiên theo thứ tự: **lõi PAL → đầu ra có định nghĩa rõ → một thí nghiệm thu nhỏ công bằng**. Những việc không trực tiếp phục vụ phép kiểm chứng chính được chuyển sang phần mở rộng.

| Bắt buộc | Mở rộng (làm nếu còn thời gian) |
|---|---|
| Bước 0: truy nguồn checkpoint, split theo nhóm, khoá Test, bảng trạng thái | Chạy lại SAM 3 critic trên split mới |
| Bước 2: lõi PAL + unit test | Encoder CLIP/DINOv2 đối chứng |
| Bước 4: đầu ra 2 nhóm trường, định nghĩa rõ | Cohere explain cho trường mới |
| Bước 5: chạy thử + Random/Entropy/PAL, 1 seed | Seed 2–3, ablation GUIDE từng thành phần |
| Bước 6.1–6.3: công sửa T-04, Brier, hiệu chuẩn, Spearman | OC-cost (Q16: chỉ làm nếu xong đánh giá chính trước 18:00 ngày 08/12) |
| Baseline Entropy port từ PPAL | Baseline PPAL đầy đủ (MMDetection 2.x + RetinaNet) |
| 6.4: tiêm lỗi bản nhỏ, chỉ đo M31 | ObjectLab (6.3, 6.4); đặc trưng kiểu MetaDetect cho estimator T-13 |
| Fig. 2, Fig. 3 | Quét K / UMAP, Fig. 6 |
| Bước 6.4 tiêm lỗi (nhỏ) | Mở rộng kịch bản tiêm lỗi |

---

## 7. Câu hỏi mentor có thể hỏi — trả lời chuẩn bị sẵn

| Câu hỏi | Trả lời |
|---|---|
| Vì sao 10 cụm? | Không còn chia K cụm. PAL dùng RCSP (phạt theo cosine theo thứ hạng) |
| Làm sao lấy đúng ảnh model đang yếu, không lấy ảnh đã tốt? | LIUS đo khoảng cách tới ranh giới TP/FP do CLC học từ dữ liệu có nhãn; ảnh có box sát ranh giới được ưu tiên (Fig. 3). Lưu ý: entropy thấp **không** có nghĩa là ảnh tốt — box chắc chắn sai cũng có entropy thấp, nên tool không tự bỏ qua ảnh mà vẫn đưa vào review |
| 3 con số difficulty / novelty / relevance lấy từ đâu? | difficulty = LIUS lớn nhất; novelty = 1 − max cosine so với ảnh đã gán nhãn; relevance = RCDI. Điểm tổng `pal_score` giữ đúng công thức PAL gốc |
| Effort level có đo đúng công sửa không? | Công sửa thật đo bằng matcher T-04 (xoá/thêm/đổi lớp/chỉnh hình học). Effort chỉ được gọi là "mức công sửa" khi đã có tương quan với số này; trước đó ghi là proxy. Quality score không thấy vật bị bỏ sót — báo rõ giới hạn |
| Có overfit nữa không? | Đã truy nguồn checkpoint, split theo nhóm video, khoá Test, cổng leakage tự động; mỗi số liệu ghi rõ trạng thái kiểm tra. CLC là logistic 3 tham số (paper cho thấy XGBoost overfit) |
| Kết quả có đúng paper không? | Thí nghiệm AL dùng PAL gốc (với các lựa chọn ghi ở mục 2.8), so với Table 1 ở quy mô nhỏ hơn. Phần chấm trong CVAT là biến thể ứng dụng, ghi rõ khác biệt ở mục 2.9 |
| Tool cho người gán nhãn được gì? | Mỗi ảnh có mức ưu tiên chọn train, quality score, effort (proxy hoặc đã kiểm chứng) và quyết định review/train ngay trong CVAT |

---

## 8. Tài liệu và repo tham khảo

| Công trình | Dùng để | License | Cách dùng code (mục 3.3) | Link |
|---|---|---|---|---|
| PAL (CVPR 2026) | Phương pháp chính | — | Không có code, tự triển khai | [arXiv:2605.10349](https://arxiv.org/abs/2605.10349) |
| PPAL (CVPR 2024) | Code nền của PAL, baseline Entropy | Apache-2.0 | Port công thức Entropy + chia tập AL | [ChenhongyiYang/PPAL](https://github.com/ChenhongyiYang/PPAL) |
| ObjectLab (Cleanlab) | Đối chứng phát hiện lỗi nhãn | Apache-2.0 | `pip install cleanlab`, gọi API | [cleanlab/cleanlab](https://github.com/cleanlab/cleanlab) |
| OC-cost (CVPR 2022) | Thước đo công sửa thứ hai | MIT | Chép `ot_cost.py` (4 hàm) | [mayu-ot/oc-cost](https://github.com/mayu-ot/oc-cost) |
| MetaDetect | Căn cứ cho đặc trưng pre-NMS count | Không có | Chỉ tham khảo, không chép | [schubertm/MetaDetect](https://github.com/schubertm/MetaDetect) |
| REC✓D / Rechecked | Cách báo cáo lỗi nhãn và tiêm lỗi | — | Tham khảo cách báo cáo | [JonathanKlees/rechecked](https://github.com/JonathanKlees/rechecked) |
| TmoTA (CHI 2023) | Thiết kế đo thời gian gán nhãn thật | — | Tham khảo | [sgumhold/TmoTA](https://github.com/sgumhold/TmoTA) |

---

## 9. Việc cần làm ngay

- [ ] Commit hoặc ghi chú 4 file đang sửa: `nodes/Inference.py` và `nodes/AnnotMaker.py` (thêm confidence — giữ lại cho Bước 2), cùng 2 × `project_config.json`.
- [ ] Bước 0.1: truy nguồn `bdd10_best.pt`.
- [ ] Gửi lại paper active learning mentor chia sẻ trên Discord cho cả nhóm.
- [x] Chốt tên phụ trách 5 luồng P1–P5 (mục 5.2).
- [ ] Cả nhóm xác nhận nhận việc và chốt S1–S4 trước khi code.
- [ ] Chuẩn bị 3 tài khoản Colab có GPU (P1, P2, P3).
- [ ] Tạo `requirements-v223.txt` (cleanlab, pot) và tạo `THIRD_PARTY_NOTICES.md` ghi nguồn cho PPAL (Apache-2.0) và OC-cost (MIT).
