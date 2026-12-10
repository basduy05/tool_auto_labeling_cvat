# ACE: phần bổ sung và danh sách nghiệm thu (09/12/2026)

Bổ sung cho `ACE_Ket_Qua.md`, theo đánh giá "đã đúng tên đề tài chưa".

Nguyên tắc khi làm phần bổ sung này:
- Không đọc lại Test.
- Không train hay refit detector, CLC hoặc policy.
- Không sửa code đang khóa của ACE.
- Mọi số liệu mới dưới đây đều đo trên **Calib**, tức tập phát triển. Calib cũng là tập đã dùng để chọn ngưỡng, nên các số này **không phải kiểm chứng độc lập**.

## 1. Đã làm thêm

| # | Lỗ hổng so với tên đề tài | Đã làm | File kết quả |
|---|---|---|---|
| 1 | Không chấm được pre-label mới | Chạy `tools/prenms_validate.py` trên 40 ảnh demo, có đối chiếu với S1. Kết quả: biến thể `all_overlaps` **ĐẠT**, recall 1,000, precision 1,000, đếm đúng 100%, sai lệch `p_tp` p95 khoảng 1e-6. Runtime đã bật "Chấm ảnh mới", và đã chấm thử thành công một ảnh ngoài S1. | `runs/ace_live/prenms_validation_round5.json` (sha `d93c60d8…`) |
| 2 | Chưa có ước lượng số thao tác sửa | Fit `correction_v1`: học trên L (1.250 ảnh, 24.044 box), đánh giá trên Calib. Widget đã nạp được, bảng "Công sửa dự kiến" không còn trống. | `runs/correction_v1/estimator.json` (sha `dab58044…`, artifact `d87a5f4c…`) |
| 3 | Không ước lượng được box bị bỏ sót | `correction_v1` có thêm thành phần `add_boxes`, tính cho từng ảnh. | như mục 2; `runs/model_vs_manual/add_check_calib.json` |
| 4 | Chưa trả lời được câu hỏi "Model hay Manual" | So công sửa pre-label với công vẽ lại toàn bộ trên Calib | `runs/model_vs_manual/model_vs_manual_calib.json` |

## 2. Kết quả trên Calib (500 ảnh)

### 2.1 Ước lượng số thao tác và box bị bỏ sót

| Mục tiêu | `correction_v1` | `effort_score` (ACE cũ) | Baseline đếm box `n_pred` |
|---|---|---|---|
| ρ với `B_full` | **0,816** | 0,796 | 0,739 |
| ρ với `B_add` (bỏ sót) | **0,553** | 0,535 | 0,465 |

| Sai số tuyệt đối trung bình | `correction_v1` | Đoán bằng trung vị của L |
|---|---|---|
| Tổng thao tác | **4,09** | 8,09 |
| Box bỏ sót | **3,86** | 4,85 |

**Đọc kết quả:**
- Giờ tool đưa ra được **con số** thao tác dự kiến, gồm cả số box bỏ sót, thay vì chỉ xếp hạng ảnh. Sai số tổng thao tác giảm còn một nửa so với cách đoán trung vị.
- Riêng phần bỏ sót mới cải thiện ít: ρ 0,55, chỉ hơn `effort_score` 0,02. Tool vẫn **chưa khoanh được vị trí** box bị bỏ sót trên ảnh.

### 2.2 Model hay Manual

Cách tính, theo đơn vị edit-unit của T-04:
- **Model** = `B_full`, tức tổng số thao tác sửa pre-label.
- **Manual** = vẽ mới toàn bộ box GT, mỗi box tính 1.

| Route ACE | n | Sửa pre-label (TB) | Vẽ lại (TB) | Tiết kiệm | % ảnh mà sửa rẻ hơn vẽ |
|---|---|---|---|---|---|
| Tất cả | 500 | 15,50 | 19,04 | **18,6%** | 80,0% |
| Full-assisted | 250 | 9,67 | 13,24 | 27,0% | 84,0% |
| Hybrid-assisted | 175 | 18,67 | 22,05 | 15,3% | 74,3% |
| Manual | 75 | 27,57 | 31,39 | 12,1% | 80,0% |

Tổng thao tác trên Calib theo từng chính sách:

| Chính sách | Tổng thao tác |
|---|---|
| Tất cả vẽ lại | 9.522 |
| Theo route ACE (vẽ lại ảnh route Manual) | 8.038 |
| Tất cả sửa pre-label | **7.752** |
| Oracle (biết trước GT) | 7.627 |

**Kết luận trung thực:**
1. Dùng pre-label giúp giảm khoảng 19% thao tác so với vẽ lại, và giảm 27% ở nhóm Full-assisted.
2. Mức tiết kiệm giảm dần theo route: 27% → 15% → 12%. Vậy route **xếp đúng thứ tự** độ khó.
3. **Nhưng nếu tính theo số thao tác, vẽ lại các ảnh route "Manual" lại tốn hơn sửa.** Chính sách theo route (8.038) tệ hơn chính sách sửa hết (7.752). Do đó:
   - route "Manual" nên đọc là "**cần review kỹ nhất**", không nên đọc là "bỏ pre-label";
   - phải nói rõ điểm này khi bảo vệ.
4. Giới hạn của đơn vị đo:
   - edit-unit coi việc chỉnh một box bằng với vẽ mới một box. Thực tế xóa hoặc chỉnh thường nhanh hơn vẽ, nên mức tiết kiệm thật có thể còn lớn hơn;
   - edit-unit cũng chưa tính thời gian người gán phải đọc và kiểm từng pre-label. Cần pilot đo thời gian thật mới kết luận được về **thời gian**.

## 3. Những gì vẫn chưa có

| Việc | Lý do | Ai / cần gì |
|---|---|---|
| Kiểm chứng `correction_v1` và Model-vs-Manual trên Test | Test đã bị xem một lần. Theo protocol, cả nhóm phải thống nhất protocol mới trước khi đưa ra kết luận mới. | Cả nhóm quyết; Hùng giữ GT Test |
| Pilot đo thời gian với người gán thật | Cần người và CVAT thật | Cả nhóm |
| Nghiệm thu trên CVAT thật (xóa/hoàn tác, chấm ảnh mới) | Cần một Job demo được phép ghi, không dùng Job 46 | Bạn chọn Job |
| Mâu thuẫn giữa `effort_validated = false` và Q11 đạt | Nằm trong code ACE đang khóa | Nhóm chốt cách gọi: "đã đạt Q11 trên Test, giá trị số chưa kiểm chứng" |
| Khoanh vùng box bị bỏ sót | `suspected_missed` hiện chỉ có ở ảnh rỗng | Bản sau |
| Đối chiếu bộ trích trên nhiều ảnh hơn | Mới có 40 ảnh, ngưỡng tối thiểu là 30 | Nên chạy thêm `--images` trên Pool hoặc Calib |

## 4. Danh sách nghiệm thu

| # | Kiểm | Cách kiểm | Đạt khi | Trạng thái |
|---|---|---|---|---|
| 1 | Số liệu Test | `runs/ace_v2/test_eval.json` | ρ 0,769, `q11_passed` = true | Đạt (đã đối chiếu) |
| 2 | Lock có trước khi mở GT | So sha của `ace_lock.json` với `test_gt_access.log` | Khớp mục 6 trong `ACE_Ket_Qua.md` | Bạn kiểm |
| 3 | Chấm cả Job | Job demo → tab ACE → "Đánh giá dataset" | Có hàng đợi, route, điểm box | Cần Job demo |
| 4 | Route đúng thứ tự | Bảng định tuyến (Test) và mục 2.2 (Calib) | Full < Hybrid < Manual | Đạt |
| 5 | Xóa / hoàn tác | `docs/ACE_xoa_hoan_tac_ban_giao.md`, mục 5 | Chỉ xóa đúng box đã chọn, hoàn tác về đúng annotation gốc | Cần Job demo |
| 6 | Chấm ảnh mới | `runs/ace_live/prenms_validation_round5.json`, rồi bấm "Chấm ảnh mới" | Báo cáo ĐẠT, hiện `p_tp`, route, số thao tác dự kiến | Đạt offline; chưa thử trên CVAT thật |
| 7 | Số thao tác dự kiến | Bảng "Công sửa dự kiến" trong tab ACE | Có số, ghi rõ "phát triển trên Calib" | Đạt offline |
| 8 | Model hay Manual | `runs/model_vs_manual/model_vs_manual_calib.json` | Có số tiết kiệm, có nói rõ giới hạn | Đạt trên Calib; chưa có trên Test |
| 9 | Giới hạn được nói rõ | `ACE_Ket_Qua.md` mục 4 và mục 3 của file này | Có nêu phần bỏ sót, route Manual, Test, pilot | Đạt |

## 5. Lệnh chạy lại

```
venv\Scripts\python.exe -X utf8 tools\prenms_validate.py --profile bdd10_round5 --images runs\ace_demo\images --out runs\ace_live\prenms_validation_round5.json
venv\Scripts\python.exe -X utf8 tools\correction_estimator.py fit --bundle runs\pal_v223_archive\round5\p1 --clc runs\ace\clc_params.json --gt-root runs\pal_v223_archive\final_round5\data_root --out runs\correction_v1
venv\Scripts\python.exe -X utf8 tools\ace_bfull.py runs\pal_v223_archive\round5\p1\<s1> --gt-root runs\pal_v223_archive\final_round5\data_root --split-manifest runs\pal_v223_archive\round5\p1\split_manifest.jsonl --round 5 --set calib --out runs\model_vs_manual\calib_bfull.jsonl
venv\Scripts\python.exe -X utf8 runs\model_vs_manual\compare.py runs\model_vs_manual
set PYTHONPATH=. && venv\Scripts\python.exe -X utf8 runs\model_vs_manual\add_check.py
```

Kiểm thử: 107 test ACE, correction và live đều pass. 7 lỗi collection đã có sẵn từ trước, do thiếu `pycocotools`. Không sửa dòng code nào.
