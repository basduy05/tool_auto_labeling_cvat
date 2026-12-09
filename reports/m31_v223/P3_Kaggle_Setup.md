# P3 trên Kaggle — set up một lần, mỗi vòng chỉ bấm chạy

## Mục tiêu

Phần P3 chạy CPU, khoảng 1–2 phút. Kaggle không làm P3 nhanh hơn. Lợi ích là bỏ bước tải zip về rồi gửi lại:

```
Notebook P1 (Duy) ──output──▶ Notebook P3 (Cường) ──output──▶ Notebook P2 (Nhật Anh)
                          ▲
   Dataset code P3 ───────┤   (đóng gói từ repo, có commit + hash)
   Dataset S3 gốc P4 ─────┘   (090643b3…, upload một lần)
```

Mỗi vòng: thêm output mới của P1 làm input, rồi Save & Run All. Notebook xuất `P3_to_P2_round<N>.zip` và in ra mọi hash P2 cần.

## 1. Cài đặt một lần trên máy

1. Kaggle → Settings → API → **Create New Token**. Lưu `kaggle.json` vào `C:\Users\Admin\.kaggle\kaggle.json`. Bước này anh tự làm, đừng gửi file token cho ai.
2. Cài CLI vào venv của repo:

```powershell
venv\Scripts\python.exe -m pip install kaggle
```

## 2. Dataset code P3 (làm lại mỗi khi sửa code)

Nên commit trước khi đóng gói. `p3_code_info.json` ghi commit, cờ `dirty` và hash từng file. Nếu chưa commit, cờ `dirty` sẽ là true.

```powershell
venv\Scripts\python.exe -X utf8 tools/kaggle/pack_p3_code.py dist/kaggle_p3_code
```

Lần đầu tạo dataset:

```powershell
venv\Scripts\kaggle.exe datasets init -p dist/kaggle_p3_code
```

Sửa `dist/kaggle_p3_code/dataset-metadata.json`: `"id": "<username>/m31-p3-code"`, `"title": "m31-p3-code"`. Script pack giữ nguyên file này giữa các lần đóng gói.

```powershell
venv\Scripts\kaggle.exe datasets create -p dist/kaggle_p3_code --dir-mode zip
```

Mặc định dataset là **private**. Những lần sau chỉ cần tạo version mới:

```powershell
venv\Scripts\kaggle.exe datasets version -p dist/kaggle_p3_code -m "mo ta thay doi" --dir-mode zip
```

Dataset chỉ có code và schema: 17 file, không có dữ liệu, GT hay weights.

## 3. Dataset S3 gốc của P4 (một lần)

Tạo dataset private `m31-v223-s3-original` chỉ chứa `split_manifest.jsonl` có sha `090643b3…0676`, hoặc dùng luôn dataset của Hùng nếu Hùng đã có. Runner tự tìm file S3 theo hash trong mọi input, nên đặt tên gì cũng được.

## 4. Thống nhất với Duy và Nhật Anh

- **Duy (P1):** output notebook P1 phải giữ đúng bố cục `bundle/` (có contract_manifest.json, predictions.jsonl…) và `data_root/pal_v223_gt/` như gói vòng 2. Chỉ để GT của L và Calib, không có Test hay Pool chưa chọn. Notebook hoặc dataset phải **private** và share cho anh (Share → Add collaborators).
- **Nhật Anh (P2):** thêm output notebook P3 làm input, đọc `selection.json` trong `p3_round<N>_out/` hoặc dùng file zip.

## 5. Notebook P3 (tạo một lần)

1. New Notebook, đặt tên `m31-p3-pal-select`.
2. Settings: **Accelerator = None** (CPU), **Internet = Off**.
3. Add Input:
   - dataset `m31-p3-code`;
   - dataset S3 gốc;
   - output notebook P1 của vòng hiện tại (Add Input → Your Work / Shared with you → notebook của Duy).
4. Notebook chỉ có một cell:

```python
!python /kaggle/input/m31-p3-code/kaggle_p3_run.py --budget 250 --seed 31
```

Nếu đường dẫn khác (Kaggle có thể mount theo tên khác), xem bằng `!ls -R /kaggle/input | head`. Runner tự tìm `bundle` và S3 gốc. Nếu thấy nhiều hơn một bundle, nó dừng và báo; khi đó truyền `--bundle` và `--data-root` vào.

5. **Save Version → Save & Run All (Commit)**. Chỉ bản commit mới giữ output lại cho người khác dùng làm input. Bản chạy interactive không giữ.

## 6. Mỗi vòng

1. Duy báo đã có output P1 vòng N.
2. Trong notebook P3: bỏ input P1 cũ, Add Input bản mới (hoặc bấm Update version của input), rồi Save & Run All.
3. Xem log và đối chiếu với `validation.json` của P1:
   - `checkpoint_sha256` khớp `weights_sha256` của P1;
   - S3 vòng khớp `round_context_S3_sha256`, S3 gốc là `090643b3…`;
   - `fit on L` có số ảnh và detection P2 báo (vòng 3: 750 ảnh);
   - validator `passed`.
4. Báo P2 kèm version notebook và các hash in ở cuối log (đã có trong README trong zip).

Nếu đã sửa code giữa hai vòng, chạy lại bước 2 và cập nhật input `m31-p3-code` lên version mới. Log in `P3 code: <commit> (tree sha …)` để truy ra đúng code.

## 7. Chạy bằng CLI, không cần mở web (tùy chọn)

Tạo thư mục `dist/kaggle_p3_kernel/` gồm `run.py` (một dòng `subprocess` gọi runner như trên) và `kernel-metadata.json`:

```json
{
  "id": "<username>/m31-p3-pal-select",
  "title": "m31-p3-pal-select",
  "code_file": "run.py",
  "language": "python",
  "kernel_type": "script",
  "is_private": true,
  "enable_gpu": false,
  "enable_internet": false,
  "dataset_sources": ["<username>/m31-p3-code", "<username>/m31-v223-s3-original"],
  "kernel_sources": ["<duy-username>/<notebook-p1-vong-N>"]
}
```

```powershell
venv\Scripts\kaggle.exe kernels push -p dist/kaggle_p3_kernel
```

```powershell
venv\Scripts\kaggle.exe kernels status <username>/m31-p3-pal-select
```

```powershell
venv\Scripts\kaggle.exe kernels output <username>/m31-p3-pal-select -p runs/kaggle_round3
```

Mỗi vòng chỉ cần sửa `kernel_sources` rồi push lại.

## Lưu ý

- `data_root` của P1 có GT. Mọi dataset và notebook trong chuỗi này phải private, chỉ share trong nhóm.
- Runner dùng đúng `tools/pal_select.py` trong repo, với `--validate --skip-image-hash --original-split-manifest`. Đã thử trên gói vòng 2 ở bố cục /kaggle giả lập: `selection.json` (`41e05632…`) và `assessments.jsonl` trùng từng byte với lần chạy local.
- Muốn chạy lại thì dùng thư mục output mới. Runner không ghi đè `p3_round<N>_out` đã có file.
