# P2 — Nhận dữ liệu Hùng và chạy vòng AL

Code thuộc nhánh `codex/p2-pal-al`. Không thay giao diện. Đây là các lệnh theo từng bước; không phải một job AL đã chạy thành công. Hiện chưa có gói P4 thực, chưa có model vòng đầu, S1 thật hoặc kết quả PAL gốc của P3. Test của P2 dùng dữ liệu tổng hợp và model mock; không có số liệu mAP thực nghiệm.

**Môi trường người dùng đã chọn: Kaggle.** Dùng `notebooks/P2_PAL_Kaggle.ipynb`; hướng dẫn ở mục 8 bên dưới. Notebook Colab vẫn là bản tham khảo, không cần sử dụng cho lần chạy này.

**Bộ chia hiện hành: P4 revision `4af1fc3`, S3 SHA-256 `090643b3b9f373af40ca0870e1f6895baa7c34c555b6fb13d49e4c7fa85f0676`.** Gói mới ở `data/local/p2_ready_4af1fc3/`. Bộ cũ `86d45b44…266ff` đã bị thay thế vì có 73 tiền tố phiên cắt ngang tập; P2 hiện chặn trường hợp này. Xem mục 10 trước khi chạy Kaggle.

## 1. Yêu cầu Hùng bàn giao

Gửi [nội dung yêu cầu P4 → P2](P4_To_P2_Request.md). Bốn tệp gốc: S3 `split_manifest.jsonl`, `test.lock.json`, `leakage.json`, `provenance.md`. Thêm GT chuẩn hóa đúng đường dẫn/hash nếu P4 không dùng nguyên JSON BDD 2018. Metadata test lock/leakage vừa có quy ước tích hợp P2, cần Hùng dùng hoặc gửi file thật để viết adapter. Không tạo passed/ảnh/hashes giả.

## 2. Trong lúc chờ Hùng: chạy test code

```powershell
cd D:\tool_auto_labeling_cvat
python -m pytest tests/test_p2_al.py tests/test_bdd_to_yolo.py -q -p no:cacheprovider
python tools/pal_al_loop.py --help
```

Test không cần GPU, checkpoint hay dữ liệu Hùng. Có thể đóng gói code để chuyển sang GPU:

```powershell
python tools/pal_al_loop.py package-code --output data/local/p2_code.zip
```

ZIP này chỉ có code, schema, mapping, notebook, dependency và hướng dẫn. Không chứa ảnh/GT/checkpoint hoặc config cục bộ. Không ghi đè ZIP cũ. Notebook ở `notebooks/P2_PAL_Colab.ipynb`; gói code phải lấy từ nhánh P2 hiện tại, vì phần mới chưa được push lên remote.

## 3. Nhận bộ bàn giao vào thư mục riêng

Thay đường dẫn source bằng ZIP Hùng gửi:

```powershell
python -X utf8 tools/pal_al_loop.py import-handoff --source "C:/Users/Laptop/Downloads/P4_to_P2.zip" --output data/local/p4_handoff
```

Nếu Hùng gửi thư mục, dùng `--source "D:/DuongDan/ThuMucHung"`. Thư mục source cần chứa bốn tệp gốc. Lệnh copy vào thư mục mới, không merge/ghi đè dữ liệu cũ. ZIP có một thư mục bọc ngoài cũng được nhận. Đường dẫn thoát gốc/symlink/trùng tên sẽ bị chặn.

Chạy lại kiểm tra độc lập từ dữ liệu đã nhận:

```powershell
python -X utf8 tools/pal_al_loop.py check --handoff data/local/p4_handoff
```

`accepted_p4_evidence` nghĩa là P2 kiểm schema, nhóm, hash trùng và lock; đồng thời nhận báo cáo provenance/near-duplicate đã gắn đúng hash S3 của P4. Không có nghĩa P2 tự xác minh lại checkpoint provenance hoặc tự chạy lại dHash/embedding. Thiếu file, fixture, sai group/hash, stale lock, coverage gần trùng chưa đủ đều làm chương trình dừng.

## 4. Tập khởi tạo dùng chung 250 ảnh

```powershell
python -X utf8 tools/pal_al_loop.py init --handoff data/local/p4_handoff --output data/local/p2/initial --seed 31
```

Đầu ra là `selection.json`, `selected_ids.txt`, `labeled_ids.txt`. Nếu S3 đã chỉ định đúng 250 ảnh `labeled_round=1`, giữ chính tập này. Nếu S3 base chưa chọn ảnh, chọn uniform random từ pool với seed 31. Dùng chung toàn bộ trạng thái này cho Random/Entropy/PAL; không tự chọn lại 250 ảnh cho từng phương pháp.

## 5. Chuẩn bị nhãn đúng tập đã được chọn

```powershell
python -X utf8 tools/pal_al_loop.py prepare --handoff data/local/p4_handoff --selection data/local/p2/initial/selection.json --images-zip "C:/Users/Laptop/Downloads/bdd100k_images_100k.zip" --labels-zip "C:/Users/Laptop/Downloads/bdd100k_labels.zip" --output data/local/p2/prepared_round1
```

Chỉ xuất ảnh/GT pool đã chọn và Calib riêng cho validation. Không đọc GT pool chưa chọn/Test. Xác minh hash ảnh/GT và kích thước với S3 trước khi chuyển YOLO. Nếu S3 trỏ vào GT chuẩn hóa, đọc đúng file Hùng giao và kiểm schema; nếu không có, chỉ dùng GT trong ZIP nhãn khi hash bằng S3. Giữ ảnh nhỏ/occluded/truncated; lỗi geometry không được tự clip/xóa.

Đầu ra có `prepared.json` cùng inventory/hash ảnh/nhãn. Không dùng thư mục preview 20 ảnh hoặc conversion_report cũ làm đầu vào train. Trạng thái failed không được dùng để train.

## 6. Train trên GPU

Môi trường GPU cài `requirements/p2-train.txt`. Version Ultralytics cố định **8.4.208**, tương ứng version hiện có trong môi trường phát triển; chưa kiểm cài mới/GPU. Dùng cùng phiên bản và môi trường cho ba phương pháp.

```powershell
python -m pip install -r requirements/p2-train.txt
```

Cần file **YOLO11s pretrained COCO chính thức**, tên `yolo11s.pt`, có sẵn trên GPU. Notebook có cell tải model này từ Ultralytics; script train không tự tải model hoặc đổi fallback. Ghi hash của base weights; từ vòng sau phải giữ cùng hash với vòng chung đầu tiên.

Kiểm tra đầu vào trước, chưa train:

Preflight kiểm dữ liệu/hash/recipe/weights, không load model và không kiểm CUDA/version runtime. Hai kiểm tra môi trường được thực hiện khi có `--execute`; trạng thái preflight không chứng minh GPU hoạt động.

```powershell
python tools/pal_al_loop.py train --handoff data/local/p4_handoff --prepared data/local/p2/prepared_round1 --weights weights/yolo11s.pt --output data/local/p2/shared_round1 --device 0
```

Để thực sự train, thêm `--execute` **trên máy có CUDA GPU**:

```powershell
python tools/pal_al_loop.py train --handoff data/local/p4_handoff --prepared data/local/p2/prepared_round1 --weights weights/yolo11s.pt --output data/local/p2/shared_round1 --device 0 --execute
```

Recipe P2 đã chọn để cố định giữa các phương pháp: 20 epoch, imgsz 640, batch 16, optimizer SGD (lr0=0.01, momentum=0.937, weight_decay=0.0005), seed từ trạng thái, deterministic, workers=0, AMP tắt. Mỗi vòng khởi tạo lại từ cùng COCO weights, không warm-start checkpoint vòng trước. Đây là lựa chọn triển khai P2 cần được giữ thống nhất, không phải tuyên bố mọi tham số đều được paper chỉ định. Không tự giảm batch/epoch hay đổi optimizer khi lỗi/OOM.

Chọn **last.pt sau 20 epoch** để chuyển vòng, không chọn checkpoint bằng Test. `val=False` tắt validation thường kỳ; Ultralytics vẫn có thể validation cuối lượt trên Calib. Dữ liệu Calib chỉ dùng validation, không đưa vào train. Metric train/Calib không phải kết quả Test cuối và không dùng tuyên bố PAL thắng baseline.

Đầu ra: `run.json` (recipe/hash/thời gian/trạng thái), `yolo/weights/last.pt`, log Ultralytics. Lệnh dừng nếu không có GPU, wrong version/model, dữ liệu đổi hash hoặc output tồn tại. Không xóa checkpoint cũ. Round đầu giống nhau nên có thể dùng chung checkpoint cho ba phương pháp trước khi rẽ sang ba cách chọn ảnh.

API train và tham số được đối chiếu với [Ultralytics Train](https://docs.ultralytics.com/modes/train/) và [Configuration](https://docs.ultralytics.com/usage/cfg/). Chưa chạy train GPU thực tế trong đợt triển khai này.

## 7. Chọn thêm 250 ảnh, rồi prepare/train vòng sau

Random vòng 2:

```powershell
python tools/pal_al_loop.py select --handoff data/local/p4_handoff --previous-selection data/local/p2/initial/selection.json --model-run data/local/p2/shared_round1/run.json --method random --output data/local/p2/random_round2_selection
```

Entropy cần S1 thật trên pool từ Duy, đúng checkpoint hash/round/model; không dùng fixture hoặc GT. Cách chọn: tổng entropy nhị phân confidence trên box có conf ≥ 0.25, trọng số lớp 1; ảnh không detection có tổng bằng 0, đồng điểm thì theo ID. Threshold được ghi vào selection, không tune bằng Test.

```powershell
python tools/pal_al_loop.py select --handoff data/local/p4_handoff --previous-selection data/local/p2/initial/selection.json --model-run data/local/p2/shared_round1/run.json --method entropy --predictions PATH_TO_REAL_POOL_S1 --output data/local/p2/entropy_round2_selection
```

PAL gốc do Cường chọn, P2 không thay bằng sort pal_score của biến thể CVAT. Adapter P2 nhận JSON gồm `selector="pal-original"`, `weights_sha256`, `round_id` của model hiện tại, `split_manifest_sha256`, `selection_context_id`, `selected_ids` (đúng 250 ID). Đây là giao diện tích hợp đề xuất cho P3; điều chỉnh adapter theo kết quả thật khi nhận được, không giả lập selection để chạy tiếp.

```powershell
python tools/pal_al_loop.py select --handoff data/local/p4_handoff --previous-selection data/local/p2/initial/selection.json --model-run data/local/p2/shared_round1/run.json --method pal --pal-selection PATH_TO_P3_ORIGINAL_PAL_SELECTION --output data/local/p2/pal_round2_selection
```

Sau đó dùng lệnh prepare với selection tương ứng, rồi train sang thư mục mới. Lặp đến 250 → 500 → 750 → 1000 → 1250 ảnh; chỉ cho phép tối đa round 5. Không chọn lặp, không đổi phương pháp giữa chừng. S3 gốc và Test lock không đổi; mỗi phương pháp có lịch sử selection/checkpoint/hash riêng. Mỗi script CLI đều kiểm lại P4 gate.

P2 bàn giao checkpoint/selection/config/log thời gian cho P1 và P5; P5 đánh giá Test theo protocol đã khóa. Bảng mAP/đường học và Fig. 2/3 cần dữ liệu thật của cả vòng chạy và đầu ra P1/P3/P5, chưa tự sinh từ các mock test.

## 8. Chạy trên Kaggle — lựa chọn hiện tại

1. Import file `notebooks/P2_PAL_Kaggle.ipynb` vào Kaggle Notebook.
2. Tạo Dataset **Private** chứa gói code `p2_code_kaggle.zip` mới cùng ảnh/nhãn BDD, hoặc tạo các Dataset riêng. Không cần Google Drive. Dùng **Add Input** để gắn các Dataset này vào notebook.
3. Trong Settings/Session options, chọn Accelerator GPU có sẵn và bật Internet để cài dependency/tải base weights. Code dùng GPU 0; không bật DDP dù Kaggle cấp hai GPU.
4. Chạy các cell cài code/dependency, kiểm môi trường, tìm dữ liệu. Chưa có gói Hùng vẫn chạy được; notebook in trạng thái đang chờ thay vì tạo split giả hay train.
5. Khi Hùng bàn giao, thêm ZIP/thư mục P4 làm Input. Bật `PREPARE_DATA=True`, giữ `TRAIN_NOW=False` để kiểm/prepare/preflight trước. Khi sẵn sàng chạy GPU thật mới đặt `TRAIN_NOW=True`.

Ba đầu vào cần có hiện tại:

| Đầu vào | Nguồn |
| --- | --- |
| `p2_code_kaggle.zip` | Gói code mới được tạo bằng lệnh package-code bên dưới |
| `bdd100k_images_100k.zip` | ZIP 100k ảnh đã kiểm |
| `bdd100k_labels.zip` | ZIP JSON nhãn BDD 2018 đã kiểm |

Gói `P4_to_P2.zip` thêm sau. Không dùng file `bdd100k_det_20_labels.zip` bị trả nhầm ảnh ở nguồn tải. Kaggle có thể bung ZIP khi tạo Dataset: code, ảnh/nhãn và gói P4 đều được notebook nhận dưới dạng ZIP hoặc thư mục. Không phải tự zip lại. Không hardcode tên owner/slug: notebook tìm qua các lớp thư mục Input, từ chối khi có nhiều phiên bản khớp thay vì tự chọn nhầm.

```powershell
python tools/pal_al_loop.py package-code --output data/local/p2_code_kaggle.zip
```

Gói Kaggle mới thay cho ZIP code cũ trong lần chạy này; không upload đồng thời nhiều bản code. Nó có cả notebook Kaggle, cùng source/schema/requirements/hướng dẫn; không có ảnh, GT, checkpoint hoặc config cục bộ.

Nguồn `/kaggle/input` chỉ đọc. Code ZIP còn nguyên được bung vào thư mục riêng trong `/kaggle/working`; nếu Kaggle đã bung code thì đọc thẳng từ Input. Ảnh/nhãn cũng đọc trực tiếp, chỉ xuất những ID được chọn + Calib. Output ở `/kaggle/working/p2_runs/<hash-bộ-P4>/`, không ghi đè lên Input. Metadata P4 thay đổi thì tạo output root mới; không âm thầm dùng lại split cũ.

Sau job thật, giữ output bằng Save Version và tải checkpoint last.pt, run.json, selection về. Mặc định cả hai cờ prepare/train đều False; notebook chưa thực thi và chưa chứng minh phiên Kaggle/GPU cụ thể của người dùng hoạt động.

Thiết lập Input, GPU/Internet và lưu Output đối chiếu theo [Kaggle Notebooks documentation](https://www.kaggle.com/docs/notebooks). Không giả định GPU/quota luôn có sẵn trên mọi tài khoản.

## 9. Lịch sử: bộ P4 Step 0 đầu tiên — đã được thay thế

**Không dùng bộ chia/gói dữ liệu ở mục này để train thí nghiệm hiện hành.** Kiểm tra cũ đã xét group_id/hash/dHash/fast_descriptor nhưng còn thiếu ràng buộc tiền tố phiên BDD. Chỉ khi kiểm bổ sung mới phát hiện 73 tiền tố cắt ngang tập. Giữ nguyên artifact để truy vết; dùng revision 4af1fc3 ở mục 10.

Nguồn gốc: thư mục người dùng cung cấp `P4_handoff_step0_v223/`, có cấu trúc repo (data/v223, reports/m31_v223, tools, tests). Không phải gói phẳng bốn metadata. Bản gốc được giữ nguyên; không chạy script do P4 gửi. S3 có 10.000 pool / 500 Calib / 1.000 Test và đã đánh dấu đúng 250 ảnh pool cho vòng đầu. Khóa Test gốc được kiểm cả danh sách entries và test_set_sha256.

P2 đã kiểm độc lập hash ảnh, kích thước, dHash và fast descriptor trên toàn bộ 11.500 ảnh từ ZIP gốc; không đọc GT Test/pool chưa chọn. Không có cặp chéo tập ở dHash ≤6 hoặc cosine fast_descriptor ≥0.93. Đây là phạm vi kiểm gần trùng, không phải bảo đảm độc lập mọi cảnh, cũng không phải S4 ViT/PAL hay kết quả chất lượng model.

Gói P4 thiếu toàn bộ file `pal_v223_gt/*.json` được S3 tham chiếu. P2 khôi phục 750 file cần cho 250 ảnh đầu + 500 Calib theo đúng writer P4 đã được đọc/đối chiếu, và chỉ chấp nhận khi bytes có SHA-256 bằng S3. Chính sách P4 gồm clip trong ảnh, bỏ box lỗi/suy biến và làm tròn 4 chữ số; không phải chính sách sửa GT mới của P2. Trong 750 file này, 2 box suy biến đã được P4 loại, 0 box bị clip; có log ở gt_recovery_audit.json. Không sửa ZIP nhãn nguồn. Các vòng sau chỉ khôi phục GT đã được chọn, dưới đúng builder hash đã review và kiểm GT hash bắt buộc; không khớp thì dừng, cần file GT thật của P4.

Bản nhận tương thích P2 đặt tại `data/local/p4_received_step0_v223/`:

- S3 giữ nguyên byte; Test lock giữ nguyên entries/hash gốc, thêm alias tên trường để P2 đọc.
- `upstream/` giữ nguyên bảy artifact P4 gửi; source .py chỉ lưu bằng chứng, không thực thi.
- `leakage.json` ở gốc là báo cáo **P2 tự kiểm lại**, gắn hash S3 và hash các bằng chứng. Báo cáo Hùng gốc ở upstream/reports/m31_v223/leakage.json, không bị sửa thành passed theo yêu cầu P2.
- `normalization_policy.json` khóa đúng builder P4 đã review; GT khôi phục phải khớp hash S3. Mọi event mới được ghi trong prepared.json của vòng tương ứng.
- `P2_REVIEW.md` ghi giới hạn và các mục P4 cần hoàn thiện cho báo cáo cuối. Không dùng kết luận provenance cũ chưa xác minh làm bằng chứng cho thí nghiệm mới.

Gói sẵn cho Kaggle được xuất riêng trong `data/local/p2_ready/`, tên file chuẩn để notebook nhận:

1. `P4_to_P2.zip`: bản nhận tương thích, GT 750 file và bằng chứng; không ảnh 100k, weights hay GT Test.
2. `p2_code_kaggle.zip`: source mới có adapter GT P4 và phân biệt metadata chuẩn với bản gốc trong upstream. Thay gói code cũ bằng gói này, không attach hai bản code đồng thời.

Giữ nguyên hai Input ảnh/nhãn BDD đang có. Thêm gói P4 đã chuẩn bị và dùng notebook Kaggle mới nhất. Chạy `PREPARE_DATA=True`, `TRAIN_NOW=False` trước; sau khi preflight đạt trên GPU mới chạy train thật. Không upload cả thư mục bản nhận kèm ảnh chuẩn bị từ ổ Windows; chỉ dùng ZIP cần thiết ở p2_ready.

## 10. Bộ P4 mới: revision 4af1fc3

Người dùng gửi `P4_to_P2.zip` và changelog mới. Đây là bộ chia khác, không chỉ bổ sung metadata: 9.255 ID mới; 912/1.000 ảnh Test đổi; cả 250 ID khởi tạo đổi. Người dùng xác nhận chưa train nên không phải chạy lại job GPU đã hoàn thành.

P2 đã kiểm trực tiếp: 10.000 pool / 500 Calib / 1.000 Test; 250 pool có labeled_round=1; không có prefix BDD 8 hex cắt ngang tập; Test lock đầy đủ entries/hash/ID hash khớp; GT đúng 750 file được phép, không có GT Test/pool chưa chọn. GT canonical khớp schema, ID, kích thước và SHA-256 S3; kiểm với ZIP nhãn BDD 2018 cũng khớp đúng writer cho cả 750 file. Báo cáo dHash/fast_descriptor mới là kết quả P4 cung cấp, đã được kiểm ràng buộc hash/coverage nhưng P2 chưa tự tính lại toàn bộ descriptor trên bộ chia mới. Kết quả CPU audit của bộ cũ không được gán sang bộ mới.

Gói ở `data/local/p2_ready_4af1fc3/`:

- `P4_to_P2.zip`: copy nguyên byte ZIP mới của Hùng, SHA-256 `d8fdad51ac7fba2d08aebb5998d955cd11aba5cf339ae1a5107044f5d769eeb3`.
- `p2_code_kaggle.zip`: code mới có guard tiền tố phiên và kiểm đầy đủ native Test lock. Thay Input code cũ bằng gói này.
- Changelog Hùng để đối chiếu; không phải file code cần chạy.

Khi lên Kaggle: thay Input P4 cũ bằng gói mới, thay Input code bằng bản mới; dùng notebook hiện tại. Giữ Input ảnh/nhãn nếu đã có. Lần chạy sẽ tạo output root khác theo hash metadata. Bật PREPARE_DATA=True, TRAIN_NOW=False để prepare/preflight bộ mới rồi mới train. Không dùng selection, prepared data, checkpoint hoặc metric của S3 cũ cho so sánh hiện hành.

250 GT train có 4.876 box; 500 GT Calib có 9.522 box. Trong 750 ảnh này writer P4 loại 5 box suy biến; không ghi đè JSON BDD gốc. Gói chỉ cung cấp GT ban đầu; khi các vòng sau chọn thêm ảnh, P4/oracle cần cấp GT canonical của các ID đã chọn, đúng hash S3. Không tự sử dụng normalization policy của gói P4 cũ cho một gói mới không khai báo policy đó.

Ảnh gốc đã bị người dùng xóa khỏi máy và chưa tải lên Kaggle. Vì vậy hiện chưa hoàn thành prepare ảnh của bộ mới trên Windows. Nhãn `bdd100k_labels.zip` vẫn có và SHA-256 khớp provenance; SHA toàn ZIP ảnh chưa kiểm lại vì file đã mất. Có thể tạo Kaggle Dataset từ Remote Files/URL với nguồn ảnh:

```text
http://128.32.162.150/bdd100k/bdd100k_images_100k.zip
```

P2 đã kiểm HTTP Range: server trả ZIP kích thước 5.669.071.832 byte, prefix chứa ảnh train đúng cấu trúc. Đây chưa phải xác nhận tác vụ import Kaggle đã thành công hay đã kiểm SHA toàn ZIP. Sau khi gắn Input, prepare vẫn kiểm hash từng ảnh với S3 trước khi train. Cách nhập Remote URL theo [Kaggle Datasets](https://www.kaggle.com/docs/datasets).
