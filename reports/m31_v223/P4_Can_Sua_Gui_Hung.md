# Bàn giao P4 → P2 (bước 0, v2.23): những gì cần sửa

> **Cập nhật 08/12, sau khi nhận `P4_to_P2.zip`:** đã sửa đủ 2.1–2.6.
>
> - `pack_p4_handoff.py verify` đạt 27/27 kiểm tra.
> - S3 mới có SHA `090643b3…0676`; `test_ids_sha256` là `51fc6d10…d5d3`.
> - Gói có đúng 750 file GT (500 Calib + 250 ảnh vòng 1).
> - Các mục bên dưới giữ lại làm lịch sử.

- **Người kiểm:** Cường (P3), ngày 08/12/2026.
- **Gói được kiểm:** `P4_handoff_step0_v223`. S3 có SHA `86d45b44…266ff`, 11.500 dòng.
- **Cách kiểm:** đọc trực tiếp file trong gói, đối chiếu với `P4_To_P2_Request.md` và schema `m31/schema/pal_v1/s3_split.schema.json`. Cường không chạy lại phép chia vì máy không có ZIP BDD.

## 1. Phần đã đạt, giữ nguyên

| Mục | Kết quả |
|---|---|
| Schema S3 | 0 lỗi trên 11.500 dòng |
| `image_id` | Không trùng |
| `is_fixture` | Đều `false` |
| Định dạng file | UTF-8, ngắt dòng LF |
| Cỡ các tập | Pool 10.000 lấy từ BDD train; Test 1.000 và Calib 500 lấy từ BDD val |
| `labeled_round` | Đúng 250 ảnh pool bằng `1`; Test, Calib và pool còn lại đều `null` |
| `image_path` | Đúng dạng `images/100k/{train,val}/<id>.jpg` |
| Hash S3 trong `test.lock.json` | Khớp hash thật của file S3 |
| Danh sách ảnh trong lock | Khớp đúng 1.000 ảnh Test |
| Trùng lặp giữa các tập | Không ảnh nào trùng SHA. Cường tính lại dHash từ `extensions.dhash64`: không cặp nào khác tập có Hamming ≤ 6 (nhỏ nhất là 7) |
| Kết luận về checkpoint trong `provenance.md` | Đúng |

## 2. Phải sửa

### 2.1. [Chặn] Cách chia nhóm không theo video, mỗi ảnh thành một nhóm riêng

- **Hiện trạng:** cả 11.500 dòng có `base_group_source = infer_session_group`.
  - Với tên ảnh BDD như `b1ceb32e-51852abe`, hàm này chỉ cắt các chữ số ở cuối, nên gần như trả lại nguyên tên ảnh.
  - Kết quả: 11.481 nhóm cho 11.500 ảnh. Đây chính là lỗi kế hoạch đã chỉ ra ở dòng 358.
- **Hậu quả:** nếu nhóm theo tiền tố phiên ghi hình (8 ký tự hex đầu, theo bước 0.3), có **73 tiền tố nằm ở hai tập**: 72 tiền tố chung giữa Calib và Test, 1 tiền tố chung giữa Pool và Test.
  - Ví dụ: `b1ceb32e-51852abe` thuộc Calib, `b1ceb32e-3f481b43` thuộc Test.
  - `group_leakage_count = 0` chỉ đúng vì nó được tính trên nhóm đã bị chia sai.
- **Cách sửa (đã làm trong bản vá):** nhóm theo tiền tố BDD trước, sau đó mới tới `videoName` (chỉ dùng khi khác tên ảnh), cuối cùng là `infer_session_group`.
  - Bước lấy mẫu trước (`--max-scan-*`) cũng gom theo cùng quy tắc này.
  - S3 ghi thêm `extensions.base_group` để P2 tự kiểm lại.
- **Nếu nhóm không muốn dùng tiền tố:** phải ghi rõ lý do trong `provenance.md`, không ghi là "chia theo video thật".

### 2.2. [Chặn] `test.lock.json` thiếu khóa mà P2 kiểm

- Thêm `test_count`.
- Thêm `test_ids_sha256`: sắp xếp ID Test tăng dần, nối bằng LF, có LF ở cuối, rồi băm SHA-256 trên UTF-8.
  - `test_set_sha256` hiện có là hash của JSON các mục trong lock, không phải hash này.
- Bản vá tự sinh cả hai khóa. Giữ `n_test_images` và `test_set_sha256` như cũ.

### 2.3. [Chặn] `leakage.json` thiếu khóa và chưa chứng minh độ phủ

- **Còn thiếu:**
  - `split_manifest_sha256`.
  - Khối `near_duplicate_check`, gồm `passed`, `dhash_images_checked`, `embedding_images_checked`, `dhash_hamming_threshold`.
- **Bản vá:**
  - Viết lại bước kiểm leakage: luôn so toàn bộ cặp ảnh khác tập bằng cả dHash và cosine.
  - Số ảnh đã kiểm được đếm từ những ảnh thật sự đưa vào ma trận. Ảnh nào thiếu dHash hoặc embedding thì bước kiểm báo fail.
  - Kiểm thêm nhóm gốc (`base_group_leakage_count`).
  - Ghi `split_manifest_sha256` sau khi đã ghi file S3.
  - Bỏ dùng `check_grouped_split_leakage`, vì nó có thể trả `passed` dù không được cấp dHash hay embedding.
- **Cần ghi rõ:** "embedding" ở đây là `fast_descriptor`, tức đặc trưng ảnh thủ công, không phải embedding của model. Bản vá đã ghi `embedding_backend` vào báo cáo; cũng nên nói rõ trong `provenance.md`.

### 2.4. [Chặn] GT: nội dung đúng, nhưng gửi thừa

Cường đã kiểm `pal_v223_gt.zip` Hùng gửi ngày 08/12.

**Phần đúng:**
- Đủ 11.500 file, đều khớp `gt_sha256` trong S3.
- Schema `ground_truth` không có lỗi. Không có CRLF.
- `image_id` và kích thước ảnh khớp S3.
- Chỉ có 10 lớp BDD10; không có box tràn ra ngoài ảnh, box suy biến hay `gt_id` trùng.
- Tổng 218.017 box, khoảng 19 box/ảnh, phân bố lớp hợp lý (car nhiều nhất, train 32 box).

**Phải sửa:**
- ZIP đang chứa GT của **cả 11.500 ảnh**, gồm 1.000 ảnh Test và 9.750 ảnh pool chưa chọn. Gói gửi P2 chỉ được có GT của **500 ảnh Calib và 250 ảnh pool có `labeled_round = 1`**. Script `pack` (mục 3) tự lọc đúng như vậy.
- GT của Test giữ riêng cho bước đánh giá cuối (P5). GT của pool chưa chọn giữ trong kho oracle. Không đưa hai phần này vào thư mục mà vòng AL đọc.
- **65 box bị bỏ khi chuẩn hóa** (`dropped_invalid_gt_boxes = 65` trong `groups.json`): đây là các box suy biến sau khi cắt theo khung ảnh. JSON nguồn không bị sửa, nhưng phải ghi rõ con số và lý do trong `provenance.md`.
- GT này đi theo S3 cũ. Nội dung từng file không phụ thuộc vào việc ảnh thuộc tập nào, nên sau khi chia lại thì file của ảnh nào vẫn dùng lại được cho ảnh đó. Tuy vậy, danh sách ảnh có thể thay đổi, nên phải sinh lại cùng S3 mới.

### 2.5. `provenance.md` còn thiếu phần dữ liệu

Hiện file chỉ nói về checkpoint. Cần thêm một mục, ví dụ dưới đây. Hùng điền giá trị thật, không chép số từ đây.

```markdown
## 5. Nguồn dữ liệu và cách chia (S3 v2.23)
- Ảnh: bdd100k_images_100k.zip (SHA-256 file ZIP: <điền>), dùng 100k/train và 100k/val.
- Nhãn: BDD 2018 per-image JSON trong bdd100k_labels.zip (SHA-256: <điền>), đọc frames[0].objects[].box2d.
  Không phải Detection 2020.
- GT chuẩn hóa: m31.pal.ground_truth.v1, chỉ giữ 10 lớp BDD10 theo configs/m31/scope_bdd10.json.
  Box có tọa độ không hợp lệ bị bỏ khi chuẩn hóa (dropped_invalid_gt_boxes = <điền từ groups.json>);
  JSON nguồn không bị sửa.
- Nhóm: tiền tố phiên BDD (8 hex đầu của image_id), hợp với trùng SHA-256 và dHash Hamming <= 6.
  Nhóm nằm cả ở train lẫn val bị loại (excluded_cross_source_groups = <điền>).
- Lấy mẫu: seed 31, --max-scan-train <điền>, --max-scan-val <điền> (đã quét <điền> ảnh).
- Gần trùng: dHash Hamming <= 6 và cosine >= 0.93 của fast_descriptor (không phải embedding model),
  so toàn bộ cặp giữa các tập.
- Lệnh tái tạo: <lệnh đã chạy> ; commit: <điền>.
```

### 2.6. Đóng gói lại

- Hiện các file nằm rải ở `data/v223/` và `reports/m31_v223/`.
- Gói gửi P2 phải có một thư mục gốc duy nhất chứa `split_manifest.jsonl`, `test.lock.json`, `leakage.json`, `provenance.md`, cùng `pal_v223_gt/...` của các ảnh được phép gửi.

## 3. Bản vá và công cụ Cường đã chuẩn bị

Tất cả nằm trong repo `build_phase`, chưa commit.

| File | Nội dung |
|---|---|
| `tools/build_split_v223.py` | Bản của Hùng, đã sửa các mục 2.1–2.3. Ngoài ra, khi không chia vừa đủ số ảnh bằng nhóm nguyên vẹn thì báo lỗi, thay vì lấy dư (bản cũ có thể ra 10.003 ảnh) |
| `tests/test_build_split_v223.py` | Giữ test cũ, thêm test tiền tố BDD (3 ảnh cùng phiên phải chung một tập, tiền tố nằm cả ở train lẫn val thì bị loại) và test các khóa P2 kiểm |
| `tools/pack_p4_handoff.py` | Lệnh `pack`: gom file về một thư mục gốc, chép GT được phép gửi, tạo ZIP và kiểm. Lệnh `verify`: kiểm một gói giống cách P2 nhận |
| `tests/test_pack_p4_handoff.py` | Đóng gói đầu ra thật của bộ chia rồi kiểm; bắt được gói dạng cũ và tiền tố nằm ở nhiều tập |
| `reports/m31_v223/build_split_v223_fix.patch` | Diff so với bản Hùng gửi, để Hùng xem lại |

Toàn bộ test (bộ chia, đóng gói, PAL) đều pass.

Chạy `verify` trên gói hiện tại cho kết quả fail đúng ở các mục trên:
- `bdd_session_prefix_single_split`: 73.
- Lock thiếu khóa.
- Leakage thiếu khóa và chưa có độ phủ.
- Thiếu 750 file GT.

## 4. Hùng cần chạy lại

Giữ đúng seed và các giá trị `--max-scan-*` đã dùng lần trước (lần trước quét 18.500 ảnh), rồi ghi lại vào `provenance.md`.

```powershell
python -X utf8 tools/build_split_v223.py --data-root <bdd_root> --images-zip <...>/bdd100k_images_100k.zip --labels-zip <...>/bdd100k_labels.zip --seed 31 --max-scan-train <N> --max-scan-val <M>
```

```powershell
python -X utf8 tools/pack_p4_handoff.py pack --data-root <bdd_root> --manifest data/v223/split_manifest.jsonl --lock data/v223/test.lock.json --leakage reports/m31_v223/leakage.json --provenance reports/m31_v223/provenance.md --groups data/v223/groups.json --out dist/P4_to_P2 --zip
```

- **Điều kiện gửi:** chỉ gửi `dist/P4_to_P2.zip` khi lệnh `pack` trả mã thoát 0 và mọi dòng đều `[OK]`. File `handoff_verify.json` nằm trong gói.
- **Nếu vẫn fail:** gửi kèm kết quả fail, không sửa tay báo cáo cho đủ khóa.
- **Lưu ý về tập Test:** chia lại nhóm sẽ làm thay đổi S3, test lock, danh sách Test và 250 ảnh khởi tạo. Vì Test chưa từng được dùng để báo cáo kết quả, khóa lại bây giờ không vi phạm quy tắc khóa Test.
