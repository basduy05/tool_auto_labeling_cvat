# Hướng dẫn demo AutoCVAT (có hình)

Luồng demo khoảng 10 phút gồm hai phần:
- **Pre-label BBox**: chạy model và thêm box vào CVAT.
- **ACE review**: chấm điểm, mở đúng ảnh và box cần xem, xóa có kiểm soát, xem báo cáo.

**Về ảnh minh họa trong tài liệu này:**
- Tất cả ảnh là ảnh chụp widget thật (bundle v2.22 trên `main`), chạy trên một trang mô phỏng CVAT 2.74.1, với ảnh BDD100K thật.
- Kết quả ACE lấy từ backend thật (`autocvat/services/ace_review.py`, profile `bdd10_round5`).
- Kết quả pre-label lấy từ `/predict` thật, chạy model L2250 trên CPU.
- Riêng ảnh 12 là **minh họa với số giả lập**, có ghi rõ trên ảnh.
- Chưa chụp trên CVAT thật. Danh sách việc cần làm trên CVAT thật ở mục cuối.

**Video hướng dẫn (85 giây, không lời, có chú thích tiếng Việt):** [huong_dan_demo/AutoCVAT_huong_dan_su_dung.mp4](huong_dan_demo/AutoCVAT_huong_dan_su_dung.mp4). Video dùng đúng các ảnh trong tài liệu này.

## 0. Chuẩn bị (làm một lần, trước buổi demo)

1. **Chạy server AI.** Bấm đúp `Start_AutoCVAT_Server.bat`, hoặc chạy:
   ```powershell
   venv\Scripts\python.exe -X utf8 server.py --port 5000 --no-sam3-worker
   ```
   Server chỉ mở ở `127.0.0.1:5000`.
2. **Cài model** vào `weights\`. Weights không có trong git.
   - `bdd10_best.pt`: model mặc định (`auto`).
   - `bdd10_l2250_rare_last_960_v1.pt` (tùy chọn, thử nghiệm): phải đúng hash, nếu không server sẽ từ chối nạp.
     ```powershell
     Get-FileHash -Algorithm SHA256 weights\bdd10_l2250_rare_last_960_v1.pt
     ```
     Hash đúng: `d420109938e2db94a1ea15961df31d71cfb58fa9229bb3c37af6689b04a3802d`.
   - Checkpoint PAL5 cho ACE: `runs\pal_v223_archive\round5\checkpoint\last.pt` (sha `765f50fb…`).
3. **Cài extension:**
   - Chrome → `chrome://extensions`, bật **Developer mode**.
   - Chọn **Load unpacked**, trỏ vào thư mục `extension\`. Nếu đã cài trước đó thì bấm **Reload**.
4. **Chuẩn bị Job demo trên CVAT.** Bộ có sẵn ở `runs\ace_demo` (40 ảnh Pool):
   - tạo task với nhãn trong `labels.json`;
   - upload ảnh trong `images\`;
   - *Upload annotations* → **CVAT 1.1** → `prelabels_cvat_images_1.1.xml`.

   **Chỉ dùng Job demo, không dùng Job 46 hay job làm thật.**

## 1. Kết nối server

Mở Job trên CVAT, widget hiện ở bên phải. Vào tab **Server** và bấm **Kết nối lại**. Dòng trạng thái phải báo "Đã kết nối" và số model BBox đã cài.

![Kết nối server](huong_dan_demo/01_ket_noi_server.jpg)

## 2. Pre-label BBox

### 2.1 Chọn model

Vào tab **Pre-label**. Ô **Model đã cài** chỉ liệt kê những file có trong `weights\`.
- Model thử nghiệm hiện với hậu tố **(thử nghiệm)**.
- Model L2250 tự chạy ở imgsz 960; các model khác chạy ở 1280 như cũ.

![Chọn model](huong_dan_demo/02_chon_model.jpg)

> Nói khi demo: "L2250 last cho mAP50-95 cao nhất trong 4 model trên Calib500 (0,288, so với 0,278 của PAL5 fine-tune). Công sửa nhãn chỉ tốt hơn khoảng 1–2%. Vì vậy model này để ở dạng thử nghiệm, không làm mặc định." Chi tiết ở `docs/Danh_gia_model_L2250_last_960.md`.

### 2.2 Chạy detector và xem trước

Nhập frame (hoặc bấm **Lấy frame hiện tại**), chỉnh Confidence, rồi bấm **Chạy detector → xem preview**.
- Box màu vàng chỉ là bản xem trước, **chưa ghi vào CVAT**.
- Bấm **Xác nhận thêm BBox vào CVAT** thì box mới được ghi. Annotation đang có được giữ nguyên.
- Nút **Hoàn tác lần thêm BBox gần nhất** xóa đúng các box vừa thêm.

![Preview pre-label](huong_dan_demo/03_preview_prelabel.jpg)

> Dòng "Điểm ACE: Chưa có điểm" ở đây là đúng. Prediction từ `/predict` không có `pre_nms_count` có nguồn gốc rõ ràng, nên tool không chấm thay vì đoán điểm.

## 3. ACE review

### 3.1 Chọn bộ chấm và đánh giá

Vào tab **ACE Review**. Ô **Bộ chấm (profile)** phải ghi round 5 · checkpoint `765f50fb` · policy `9630a97df923`. Nếu lệch checkpoint, policy hay class mapping, tool báo lỗi chứ không tự đổi.

Bấm **Đánh giá dataset (cả Job)** để chấm cả Job, hoặc **Đánh giá ảnh hiện tại** để chấm một ảnh.

![Chọn profile](huong_dan_demo/04_chon_profile_ace.jpg)

### 3.2 Hàng đợi review

Khi chạy xong, tiến độ báo **Hoàn tất** cùng nguồn gốc: checkpoint, bộ chấm, policy, thời điểm.
- Hàng đợi sắp ảnh theo **mức review** và **tổng rủi ro**, lọc được theo nhãn, gợi ý, mức review và trạng thái.
- Bấm **Ảnh cần kiểm tra tiếp theo**, hoặc bấm một dòng: CVAT chuyển đến đúng frame đó.
- Ảnh không có detection vẫn có trong hàng đợi, xếp vào mức **Kiểm tra đầy đủ/thủ công**.

![Hàng đợi review](huong_dan_demo/05_hang_doi_review.jpg)

### 3.3 Xem ảnh và điểm từng box

Khung trên cùng giải thích vì sao ảnh được xếp vào mức review đó, và nêu ngưỡng lấy từ policy nào. Bật **Hiện điểm** để thấy điểm trên ảnh.

Màu khung box:
- **Cam nét đứt** = ưu tiên kiểm tra;
- **vàng** = nên xem (có gợi ý);
- **xanh** = ít bị cảnh báo. Xanh không có nghĩa là chắc chắn đúng.

![Ảnh và điểm box](huong_dan_demo/06_anh_va_diem_box.jpg)

### 3.4 Chi tiết một box

Bấm vào box trên ảnh hoặc trong danh sách, rồi chọn **Chi tiết**. Bảng chi tiết tách riêng:
- **confidence của detector**;
- **điểm box**: p_tp × 100, tức xác suất box khớp GT cùng lớp với IoU ≥ 0,5.

Có thêm shape CVAT tương ứng. Các nút **Phóng to**, **Giữ**, **Chọn xóa** nằm trên từng box.

![Chi tiết box](huong_dan_demo/07_chi_tiet_box.jpg)

### 3.5 Xóa có kiểm soát

1. Bấm **Chọn xóa** trên box sai. Khung đỏ **Box đã chọn để xóa** ghi số box, frame, và tách riêng box có trên CVAT với prediction chỉ có cục bộ.
2. Bấm **Xem lại & xác nhận xóa** → hộp xác nhận → **OK**.

![Chọn xóa](huong_dan_demo/08_chon_xoa.jpg)

Sau khi CVAT tải lại:
- box đã xóa không còn được vẽ;
- box chuyển sang mục **Đã xóa / đã loại** kèm điểm trước sửa, chỉ để đối chiếu;
- bấm **Hoàn tác lần xóa box gần nhất** thì box trở lại.

![Sau khi xóa](huong_dan_demo/09_sau_khi_xoa.jpg)

> Cơ chế an toàn nên nhắc khi demo:
> - tool chặn xóa khi CVAT còn thay đổi chưa lưu, khi box khớp nhiều shape, hoặc khi Job đã bị sửa ở chỗ khác;
> - mỗi lần xóa gửi đúng một `PATCH` chứa shape đầy đủ;
> - chỉ báo "đã xóa" sau khi đọc lại CVAT và xác nhận.

Review tay: bấm **Bắt đầu review ảnh**, sửa trong CVAT và lưu (Ctrl+S), rồi bấm **Xác nhận đã review ảnh**. Tool ghi lại các thao tác quan sát được: xóa, thêm, đổi lớp, chỉnh box.

### 3.6 Báo cáo và xuất

Vào tab **Báo cáo** → **Báo cáo theo nhãn**. Bảng cho thấy mỗi nhãn có bao nhiêu box, bao nhiêu có gợi ý, nghi thừa, nghi trùng, nghi nhầm lớp. Bấm vào một số để mở hàng đợi đã lọc sẵn.

**Xuất dữ liệu** có các định dạng JSONL, CSV và Markdown.

![Báo cáo theo nhãn](huong_dan_demo/10_bao_cao_theo_nhan.jpg)

### 3.7 Chấm ảnh mới (ảnh không có trong S1)

Nút **Chấm ảnh mới** yêu cầu server chạy checkpoint PAL5 cùng bộ trích `pre_nms_count`.

**Hiện tại nút này vẫn báo "Chưa có điểm"**, vì bộ trích chưa được đối chiếu với S1. Đây là trạng thái thật.

![Chấm ảnh mới - chưa sẵn sàng](huong_dan_demo/11_cham_anh_moi_chua_san_sang.jpg)

Muốn bật chức năng này, chạy bước đối chiếu một lần (xem `docs/ACE_cham_anh_moi_va_nghiem_thu.md`):
```powershell
venv\Scripts\python.exe -X utf8 tools\prenms_validate.py --profile bdd10_round5 --images runs\ace_demo\images --out runs\ace_live\prenms_validation_round5.json
```
Khi đạt, kết quả có dạng như ảnh dưới: mức review, conf detector, `pre_nms_count` và `p_tp` từng box. **Số trong ảnh này là giả lập.**

![Chấm ảnh mới - minh họa](huong_dan_demo/12_cham_anh_moi_minh_hoa.jpg)

## 4. Kịch bản nói ngắn (khoảng 10 phút)

| Phút | Làm | Ý chính |
|---|---|---|
| 0–1 | Ảnh 1: kết nối | Server chạy cục bộ, widget nằm ngay trong CVAT |
| 1–3 | Ảnh 2–3: pre-label | Chọn model, xem trước rồi mới ghi, có hoàn tác. L2250 là bản thử nghiệm |
| 3–5 | Ảnh 4–5: đánh giá, hàng đợi | Chấm cả Job, xếp ảnh theo rủi ro, mở đúng frame |
| 5–7 | Ảnh 6–7: điểm box | Điểm là p_tp chứ không phải confidence. Màu khung theo ngưỡng policy |
| 7–9 | Ảnh 8–9: xóa, hoàn tác | Xóa có kiểm soát, xác minh lại, hoàn tác được |
| 9–10 | Ảnh 10: báo cáo | Nhãn nào nhiều rủi ro, xuất file |

## 5. Giới hạn cần nói rõ

- Bộ chấm ở trạng thái `uncalibrated`, và `effort_validated = false`. Mức review chỉ là thứ tự ưu tiên; mọi ảnh vẫn cần người review.
- Bảng "Công sửa dự kiến" hiện **Chưa có ước lượng**, vì chưa fit artifact `runs/correction_v1/estimator.json`.
- L2250 mới được đánh giá trên Calib500 (tập đã dùng để chọn checkpoint), chưa có Test.
- **Chưa nghiệm thu trên CVAT thật.** Cần một Job demo được phép ghi, rồi chạy checklist ở `docs/ACE_xoa_hoan_tac_ban_giao.md` mục 5 và `docs/ACE_cham_anh_moi_va_nghiem_thu.md`. Các điểm phụ thuộc CVAT thật gồm: chuyển frame, chọn object, thumbnail, `PATCH create/delete`.

## Phụ lục: chụp lại ảnh khi giao diện thay đổi

Trang mô phỏng và script chụp nằm trong `runs/demo_guide/` (không commit). Dữ liệu ACE lấy từ `runs/ace_widget_harness/build.sh`.
```powershell
venv\Scripts\python.exe -X utf8 runs\demo_guide\gen_demo.py
venv\Scripts\python.exe runs\demo_guide\serve.py 8765
```
Sau đó mở `http://127.0.0.1:8765/demo.html#s=N`, với N = 1–12, để xem từng bước. Chụp lại bằng Chrome headless (`--screenshot`, `--window-size=1600,1000`, `--virtual-time-budget=60000`) vào `runs/demo_guide/shots/sN.png`, rồi dựng lại video bằng `venv\Scripts\python.exe -X utf8 runs\demo_guide\make_video.py`.
