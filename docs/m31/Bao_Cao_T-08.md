# Báo cáo T-08 · Mẫu demo và bản nháp M1

**Người làm:** Nguyễn Đức Cường · **Review:** Phạm Mạnh Hùng · **Ngày:** 03/12/2026

## Kết luận

Đã có bộ 30 ảnh demo, kịch bản demo và bản nháp M1. Không ảnh nào thuộc tập Test hoặc Pilot. **Còn thiếu:** chạy thử trên máy trình bày và gửi M1 cho Duy.

## Đã làm theo từng yêu cầu

**1. Chọn 30 ảnh với 3 mức khó**

| Mức | Số ảnh | Nguồn |
|---|---|---|
| Dễ | 10 | BDD100K |
| Vừa | 10 | BDD100K |
| Khó | 10 | 8 ảnh từ một camera ở Dhaka, 2 ảnh BDD100K |

- **Lệch kế hoạch:** kế hoạch yêu cầu ảnh MetaTrain/Tune, nhưng máy tôi không có bộ này. Tôi dùng ảnh BDD100K từ các bài lab và bổ sung ảnh Dhaka. Trong 22 ảnh BDD100K có 1 ảnh Tune (frame 13), 1 ảnh Calib (frame 17) và 20 ảnh nằm ngoài bộ T-02.
- Mức khó chia theo độ không chắc chắn của model, không phải do người chấm.

**2. Overlay và kịch bản chạy**
- Chạy `yolo11m` thật trên cả 30 ảnh, ra 362 box thuộc 7 lớp. Detector T-03 đã khóa là `bdd10_best.pt`, file weights không có trong git nên demo chưa chạy lại bằng detector này.
- Đường chính là widget trong CVAT. Đường dự phòng là ảnh overlay và file XML.
- Ca demo tốt nhất là frame 3: model nhận nắp capô thành ô tô, người gán bỏ box đó trước khi áp dụng.

**3. Bản nháp M1**
- Ghi riêng việc xong, việc chờ xác nhận và lỗi đã biết.
- Nêu rõ MVP chưa cần estimator học máy.
- Mỗi số trong bảng số liệu được ghi là đo thật, minh họa hoặc chưa có.

**4. Tên file và đường dẫn**
- Script kiểm tra đủ 30 ảnh, đúng hash và đúng thứ tự frame. Đã chạy trên máy tôi, **chưa chạy trên máy trình bày**.

## Đầu ra

| Yêu cầu | File |
|---|---|
| demo_manifest.jsonl | [demo_manifest.jsonl](demo/demo_manifest.jsonl) |
| demo_steps.md | [demo_steps.md](demo/demo_steps.md) |
| Mentor_Report_M1.md | [Mentor_Report_M1.md](demo/Mentor_Report_M1.md) |
| File để chạy demo | [demo_fixture.json](demo/demo_fixture.json), [cvat_labels.json](demo/cvat_labels.json), [cvat_prelabels.xml](demo/cvat_prelabels.xml) |
| Script dựng và kiểm tra | [build_m31_demo.py](../../tools/build_m31_demo.py) |

Ảnh gốc và overlay không đưa vào git vì giấy phép dữ liệu. Khi đổi máy, chép cả thư mục `docs/m31/demo/` (15 MB).

## Kiểm chứng

| Kiểm tra | Kết quả |
|---|---|
| 30 ảnh đọc được, đúng hash | Đạt 30/30 |
| Nạp vào widget trên CVAT giả lập | Đạt 30/30 frame |
| Diễn tập frame 3 trên CVAT giả lập | Tạo 4 box. Sau khi sửa 1 box và hoàn tác: xóa 3, giữ 1 |
| Dò trùng Test/Pilot với file T-02 | Đạt, 0/22 ảnh BDD100K bị trùng |
| CVAT thật và nhập file XML | **Chưa chạy** |

Chạy lại:

```powershell
python tools/build_m31_demo.py --check --split data/split_registry.json data/pilot_manifest.jsonl data/manifest.jsonl
```

## Đối chiếu tiêu chí nghiệm thu

| Tiêu chí | Đánh giá |
|---|---|
| 30 ảnh truy xuất được | Đạt trên máy tôi |
| Không lấy từ Test hoặc Pilot | Đạt |
| Mọi số minh họa có nhãn | Đạt |
| Bản nháp sẵn cho Duy trước 15:15 ngày 04/12 | Đã viết xong, chưa gửi |

## Còn lại

1. Gửi bản nháp M1 cho Duy.
2. Chạy thử kịch bản trên CVAT thật ở máy trình bày. Cần widget từ nhánh `per/nguyen-duc-cuong/t-06`.
3. Quay video dự phòng, ghi ngày quay và commit.
