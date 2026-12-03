# Kịch bản demo M31 · 04/12/2026, 21:15

Có hai đường chạy. Dùng **đường A** nếu CVAT chạy được, nếu không thì chuyển sang **đường B** và nói rõ đó là demo batch.

**Câu phải nói khi mở đầu:** "Box và confidence là kết quả suy luận CPU thực tế từ checkpoint BDD10 đã khóa (`bdd10_best.pt`, 10 lớp BDD10). Ở bản MVP M1 dùng rule heuristic B1; từ R2 trở đi dùng Estimator ML (`track_a_light_linear`) kèm khoảng tin cậy Split Conformal C90 (`q=7.81`, `n_cal=300`)."

## Chuẩn bị trên máy trình bày

1. Chép cả thư mục `docs/m31/demo/`. Ảnh không nằm trong git vì giấy phép dữ liệu, nên `git pull` là chưa đủ.
2. Dùng `main` mới nhất, đã có tab M31. `server.py` chạy ở cổng **5000**. Trong tab M31, ô URL phải là `http://127.0.0.1:5000`.
3. Kiểm tra 30 ảnh, hash, thứ tự frame, và ảnh không thuộc Test hoặc Pilot:

```powershell
python tools/build_m31_demo.py --check --split data/split_registry.json data/pilot_manifest.jsonl data/manifest.jsonl
```

4. Trong CVAT, tạo một task **mới và trống**: dán `cvat_labels.json` vào Labels → Raw, upload 30 ảnh trong `images/`, chọn sắp xếp **Lexicographical**.
5. Nạp lại extension, mở job, vào tab **M31**, chọn chế độ **M31**, bấm **Nạp file…** và chọn `demo_fixture.json`. Phải thấy "Nạp 30/30 frame".

## Đường A: widget trong CVAT (khoảng 5 phút)

| Frame | Thao tác | Điều cần cho thấy |
|---|---|---|
| 3 | Đọc bảng score, rồi chỉ vào box `b4` | Model nhận **nắp capô** là `car 0.57`. Box nằm trong vùng xám để người xem lại. |
| 3 | Bỏ tick `b4` → Xem trước → Áp dụng | Tạo 4 box mới. Annotation có sẵn không đổi. |
| 3 | Kéo lệch một box → Ctrl+S → Hoàn tác M31 | Xóa 3 box, **giữ** box người vừa sửa. |
| 29 | Mở frame | Model trả 0 box. Widget cảnh báo và không cho áp dụng: 0 box không có nghĩa là ảnh sạch. |
| 23 | Mở frame | Ảnh Dhaka ngoài BDD100K. Có cảnh báo đỏ và route Manual. |
| 23 | **Tắt** `server.py`, bấm **Gọi API frame này** | Widget báo lỗi rõ và không tự dùng số khác thay thế. |

## Đường B: dự phòng không cần widget

1. Mở `overlays/` và đi theo thứ tự 3 → 29 → 23. Xanh là confidence từ 0.7, cam là cần xem lại.
2. Nếu CVAT còn chạy: job **trống** → Upload annotations → **CVAT 1.1** → `cvat_prelabels.xml`. Thao tác này **thay toàn bộ annotation** đang có trong job.
3. Nói rõ: "Đây là demo batch, phần tích hợp vào CVAT đang chờ kiểm chứng."

Nếu phải mở video dự phòng, nói đó là video và đọc ngày quay cùng commit: `ngày ____ · commit ____`. **Video chưa quay.**

## Giới hạn của bộ 30 ảnh

- Gồm 22 ảnh BDD100K và 8 ảnh từ **cùng một camera** ở Dhaka.
- Mức khó chia theo tổng (1 − confidence) của các box, không phải do người chấm. Frame 29 bị xếp "khó" vì model không trả box nào, dù ảnh là đường trống.
- Ảnh có mặt người và biển số. Chỉ chiếu trong nhóm, không đăng công khai.
- Dữ liệu BDD100K © 2018 The Regents of the University of California, theo BDD100K License.
