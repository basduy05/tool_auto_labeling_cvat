# ACE — Auto-Label Correction Estimator: kết quả

**R = 5 (final) · `test_status: evaluated` · policy `9630a97df923` · lock `240601cb830d…` (chạy lại sau `d960481`) · Test 1.000 ảnh (nhóm theo `group_id` của S3)**

> **Kết luận:** Trên Test giữ riêng, `effort_score` xếp hạng ảnh theo công sửa thật với ρ = 0,769 so với `B_full` (CI 95% bootstrap theo nhóm từ 0,739 đến 0,796), **đạt Q11 và đạt cả mức vững**. Tuy vậy, so với baseline đơn giản là đếm số box, ACE chỉ hơn khoảng +0,045. Điểm này cũng không nhìn thấy phần add, vốn chiếm 56% công sửa.

## 1. ACE trả ra gì
Mỗi dòng `scores.jsonl` giữ nguyên các trường PAL `m31.pal.score.v1` và thêm một khóa `ace` (schema `m31/schema/ace_v1/score.schema.json`).
- **Mức ảnh:**
  - `effort_score` = `expected_fp`. Đây là điểm xếp hạng công sửa phần nhìn thấy được, không phải dự đoán `B_full`.
  - `effort_proxy`: low, medium hoặc high.
  - `route_proxy`: Full-assisted, Hybrid-assisted hoặc Manual.
  - `decision` luôn có `review`.
  - `suspected_missed` cho ảnh không có box.
- **Mức box:** `p_tp`, `review_hints[]` (`suspected_spurious`, `suspected_duplicate`, `class_conflict` kèm `competing_class`, `localization_mismatch`), và `review_boxes[]` đã sắp theo điểm gợi ý.
- **Mức lớp:** lớp nghi yếu trên Pool (không có GT) và lớp yếu đã xác nhận trên Calib/Test, tách bốn dạng lỗi.

Chạy không có `--policy` thì file ra trùng byte với baseline.

Ngưỡng và tham số gợi ý chọn **chỉ trên Calib**. Policy, điểm số và code được khóa (`ace_lock.json`) **trước** khi nhận GT Test. GT Test do Hùng gửi (`P4_GT_Test_v223.zip`): 1.000/1.000 file khớp `gt_sha256` của S3 và của `test.lock.json` (`dfdec5e1…`).

## 2. Kết quả trên Test
**Q11:**

| Chỉ số | Giá trị |
|---|---|
| ρ(`effort_score`, `B_full`) | 0,769 |
| p | 4e-196 |
| n | 1.000 |
| CI 95% theo nhóm | 0,739 – 0,796 |
| `q11_passed` | đúng |
| `q11_robust` | đúng |

Không có ảnh `needs_adjudication`, nên phân tích độ nhạy cho kết quả không đổi.

**Spearman với ba mục tiêu (CI theo nhóm, 2.000 lần lấy mẫu lại, seed 31):**

| Điểm | `B_full` | `B_visible` | `B_add` |
|---|---|---|---|
| **`effort_score` (ACE)** | **0,769** (0,739 – 0,796) | **0,905** (0,892 – 0,916) | 0,491 (0,444 – 0,535) |
| baseline `n_pred` | 0,724 (0,690 – 0,754) | 0,869 | 0,444 |
| baseline 1 − conf trung bình | 0,399 (0,336 – 0,456) | 0,426 | 0,299 |

- `quality_score`: phủ 99,7% số ảnh, ρ với `B_full` là −0,350.
- **Precision@k:** lấy các ảnh có `B_full` ≥ 24 (ngưỡng tuyệt đối từ Calib). Tỷ lệ nền là 18%.
  - Trong top-50 theo `effort_score`: 74%.
  - Trong top-100: 67%.
- **Hiệu chuẩn `p_tp`** trên 12.536 box:

  | Điểm | Brier | ECE |
  |---|---|---|
  | `p_tp` | 0,150 | 0,044 |
  | conf thô | 0,175 | 0,157 |

  CLC cải thiện rõ so với conf thô.

**Bảng định tuyến (tăng dần đúng thứ tự):**

| Route | n | `B_full` TB | Trung vị | `B_add` TB |
|---|---|---|---|---|
| Full-assisted | 511 | 10,3 | 9 | 6,5 |
| Hybrid-assisted | 311 | 18,6 | 18 | 10,1 |
| Manual | 175 | 26,1 | 25 | 13,2 |
| Không có box (Manual) | 3 | 7,3 | 7 | 7,3 |

Không route nào an toàn để bỏ qua review: ngay cả Full-assisted cũng chỉ 0,4% ảnh có `B_full` = 0.

**Gợi ý theo box so với thao tác matcher T-04:**

| Gợi ý | Precision | Recall | Box TP bị gắn nhầm |
|---|---|---|---|
| `suspected_spurious` → delete | 0,532 | 0,365 | 3,6% |
| `class_conflict` → relabel ∪ both | 0,255 | 0,126 | 0,4% |
| `localization_mismatch` → resize ∪ both | 0,329 | 0,019 | 0,9% |
| `suspected_duplicate` → delete | — (không bắn) | 0 | 0 |
| `suspected_missed` (mức ảnh) | 1,0 (3/3) | 0,003 (3/983 ảnh có add) | — |

So với Calib, các số trên Test thấp hơn một chút, đúng như dự đoán vì số Calib lạc quan. `suspected_spurious` là gợi ý duy nhất dùng được thực tế. `localization_mismatch` và `suspected_duplicate` gần như vô dụng trên dữ liệu đã qua NMS.

## 3. Theo lớp
Dạng lỗi `both` được tính ở cả `class_confusion` lẫn `geometry`.

| Lớp, dạng | Pool, nghi yếu (không GT) | Test, đã xác nhận | Calib |
|---|---|---|---|
| truck, class_confusion | 20,9% | **17,7%** (44/249) | 17,3% |
| bus, class_confusion | 20,7% | **24,5%** (23/94) | 19,0% |
| traffic light, geometry | — | **45,4%** (772/1.701) | 42,2% |
| bicycle, spurious | — | **37,5%** (15/40) | n < 30 |
| rider, class_confusion | 18,5% | n = 25 < 30 | n = 26 < 30 |
| traffic sign, spurious | 21,4% | không gắn (29,7%) | không gắn |

- Pool và Test trùng 2/4 cặp: bus và truck ở dạng class_confusion.
- Pool không có dạng `missed`. Nó cũng gần như không bắt được dạng `geometry`, vì luật `localization_mismatch` yếu.
- Nhầm lớp trên Test (dự đoán → GT): car → truck 121, car → bus 29, truck → car 28, traffic light → traffic sign 24, truck → bus 16.
- Tỷ lệ bỏ sót cao ở mọi lớp (car 40%, pedestrian 56%, traffic sign 59%). Vì cả nhóm cùng cao nên không lớp nào bị gắn cờ.

**`B_full` trên Test theo vòng PAL (S1 vòng 1→5):**

| Vòng | `B_full` trung bình | CI theo nhóm |
|---|---|---|
| 1 | 16,22 | 15,54 – 16,86 |
| 2 | 15,79 | 15,12 – 16,41 |
| 3 | 15,67 | 15,01 – 16,29 |
| 4 | 15,39 | 14,75 – 16,02 |
| 5 | 15,64 | 15,00 – 16,28 |

Công sửa giảm nhẹ nhưng các khoảng CI chồng nhau, nên **chưa thấy cải thiện có ý nghĩa** qua các vòng.

Hình: `fig_reliability.png`, `fig_effort_vs_bfull.png`, `fig_bfull_by_round.png`.

## 4. Giới hạn
- `effort_score` không thấy phần add (56% `B_full`). ρ với `B_add` chỉ 0,49. Phần lớn tín hiệu đến từ việc ảnh nhiều box thì cũng nhiều việc, thể hiện qua baseline `n_pred` đã đạt 0,724.
- `suspected_missed` chỉ có ở 3 ảnh rỗng. Bản này chưa khoanh được vùng bị bỏ sót.
- `p_tp` gắn nhãn `uncalibrated` theo hợp đồng PAL, dù ECE trên Test chỉ 0,044.
- Một detector (vòng 5) và một tập dữ liệu (BDD10).
- `effort_validated` vẫn là `false` trong output. Ngưỡng route không có nghĩa là được bỏ qua review.

## 5. Sai lệch và việc cho bản sau
- Không cắt mục nào trong kế hoạch.
- `original_test_lock_sha256` = `dfdec5e1…`, đã đối chiếu với `data/v223/test.lock.json` trên nhánh `v223/data` (commit `baf300a`), tính theo byte gốc LF. File `9225ff0b…` trong gói P4 step 0 cũ là bản khóa trước đó. Checkout trên Windows với `autocrlf` làm sha khác, nên luôn băm byte của blob git.
- Test `test_pal_data_contract::test_fixture_regeneration_is_deterministic` đã lỗi sẵn ở HEAD `413512c`, không do ACE gây ra.
- Bản sau:
  - thêm `expected_fn` hoặc ứng viên conf thấp từ P1 để ước lượng phần add;
  - thay luật `localization_mismatch`;
  - đưa ACE vào endpoint.

## 6. Hash
| File | sha256 |
|---|---|
| `inputs.json` | `7bd3c487e5f0…` |
| `clc_params.json` | `6af5029b877d…` (trùng CLC PAL vòng 5) |
| `effort_policy.json` | `6406fb5d53e9…` (policy_id `9630a97df923`) |
| `scores.jsonl` | `c3b5b17bebfe…` |
| `class_report_pool.json` | `0fdae332da12…` |
| `class_report_calib.json` | `d4ba043b5486…` |
| `ace_lock.json` (chạy lại sau `d960481`, `runs/ace_v2/`; code trùng HEAD) | `240601cb830dc08cc5a8cde59b33d0436a6e5c265e9abcdc1238a2f43abf32ed` |
| GT Test (zip của Hùng) | `02c929ae6ab73cc813336831c879efb0868c2ed8c4dd10dddafa9aa9461f85a0` |
| `test_eval.json` (`runs/ace_v2/`) | `be061a193decd6e388315e75a4573776273ab17aeaed76916e6b47233717c70c` |
| `test_gt_access.log` (`runs/ace_v2/`) | `ad998083b81a1b0a885c3aa071164a2531e39e3b27f85ec3e36eefafefeeecd9` |
| Bản trước `d960481` (`runs/ace/`, chỉ để truy vết) | lock `8db21524ddac…`, test_eval `c59c69eaea66…`, log `904c290c28a0…`. Mọi chỉ số giống bản mới; `test_eval` chỉ khác trường `lock_sha256`. |

Lệnh chạy lại:
```
venv/Scripts/python.exe -X utf8 tools/ace_eval.py --lock runs/ace/ace_lock.json --test-gt-root runs/ace_test_gt --out runs/ace/test_eval.json --figures-dir runs/ace --round-s1 1=… 2=… 3=… 4=… 5=…
```
