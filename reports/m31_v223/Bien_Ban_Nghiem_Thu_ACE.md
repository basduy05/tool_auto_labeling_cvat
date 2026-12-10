# Biên bản nghiệm thu hệ thống M31 × AutoCVAT v2.23: Auto-Label Correction Estimator (ACE)

| | |
|---|---|
| Ngày nghiệm thu | 10/12/2026 |
| Người lập | P3 (Cường), có AI hỗ trợ kiểm lại |
| Nhánh / HEAD | `per/nguyen_duc_cuong/9_12_2026` @ `40bbc45` |
| Phạm vi | PAL vòng 1–5, ACE (`runs/ace`, `runs/ace_v2`), `correction_v1`, chấm ảnh mới (live), widget/demo |
| Thư mục bằng chứng | [`nghiem_thu/`](nghiem_thu/): script kiểm lại, kết quả JSON và hình |

Nguyên tắc của đợt nghiệm thu này:
- **Không đọc lại GT Test.** Phía Test chỉ được kiểm bằng hash, log truy cập và tính nhất quán nội tại. Lý do: Test đã mở một lần theo protocol, đọc lại để "kiểm" cũng là một lần nhìn mới.
- **Calib được tính lại độc lập**, bằng matcher và thống kê tự cài, không dùng `m31_core/ace` hay `edit_targets`. Kết quả so với số của tool.
- Không sửa code, không train lại, không commit.

---

## Kết luận nghiệm thu

> **ĐẠT CÓ ĐIỀU KIỆN.**
>
> - Phần lõi đạt yêu cầu và **đáng tin về số liệu**: xếp hạng công sửa mức ảnh, định tuyến, hiệu chuẩn `p_tp` và báo cáo theo lớp.
>   - Mọi số trên Calib tính lại độc lập đều khớp tuyệt đối (500/500 ảnh, sai khác 0).
>   - Chuỗi khóa Test toàn vẹn. Cổng Q11 đạt: ρ = 0,769, CI 0,739–0,796.
> - Điều kiện, cũng là những điểm **không được tuyên bố quá** khi bảo vệ:
>   1. ACE chỉ hơn baseline "đếm số box" khoảng +0,045 ρ trên Test.
>   2. Phần box bị bỏ sót (56% công sửa) dự đoán yếu (ρ ≈ 0,5) và chưa khoanh được vị trí.
>   3. Số thao tác dự kiến (`correction_v1`) mới chỉ có số trên Calib.
>   4. Chưa đo thời gian thật, chưa chạy trên CVAT thật.
>   5. Route "Manual" là "review kỹ nhất", **không** phải "nên vẽ lại".

| Tiêu chí | Kết quả | Mục |
|---|---|---|
| 1. Độ chính xác và tham chiếu thông số (độ tin cậy) | **Đạt.** Mọi phép kiểm ở §1.1–1.6 đều khớp. Có 4 lưu ý về văn bản đã cũ. | §1 |
| 2. Theo kế hoạch và định hướng | **Đạt phần bắt buộc.** DoD 3h: 6/6. Hướng sửa: A1 và A2 đạt, A3 và A4 đạt một phần, B1 đạt một phần, B2 và B3 chưa đủ. | §2 |
| 3. Theo đề tài | **Đạt mức "xếp hạng và định tuyến".** Mức "ước lượng số thao tác" mới đạt trên Calib. Mức "thời gian / bỏ sót" chưa đạt. | §3 |

---

## 1. Tiêu chí 1: độ chính xác và đầy đủ tham chiếu

### 1.1 Chuỗi dữ liệu PAL vòng 1 → 5
Script: [`verify_pal_test.py`](nghiem_thu/verify_pal_test.py). Kết quả: [`out/verify_pal_test.json`](nghiem_thu/out/verify_pal_test.json).

| Vòng | Checkpoint (sha256) | S1 | S3 | \|L\| | Selection | Kiểm |
|---|---|---|---|---|---|---|
| 1 | `348644f1…` | `ea67a7b6…` | `090643b3…` (gốc P4) | 250 | `f3245d34…` | ✅ |
| 2 | `c72f1b13…` | `4b9f66a6…` | `d650bad1…` | 500 | `41e05632…` | ✅ |
| 3 | `f79c0231…` | `323df854…` | `a23b716d…` | 750 | `a375ef01…` | ✅ |
| 4 | `0ffd0ceb…` | `ecfa0f7b…` | `0c4a930a…` | 1.000 | `a907e49e…` | ✅ |
| 5 | `765f50fb…` | `ae9bab8c…` | `314e723d…` | 1.250 | không chọn (vòng cuối) | ✅ |

Các điều đã kiểm, **tất cả ĐÚNG**:
- **Kích thước tập:** mỗi vòng có 11.500 ảnh S1. Split Pool 10.000 / Calib 500 / Test 1.000 giữ nguyên so với S3 gốc, cả `group_id`.
- **Selection:**
  - mỗi vòng chọn đúng 250 ảnh, không trùng nhau, tất cả là Pool chưa gán nhãn;
  - không giao với các vòng trước;
  - hash S1, S3 và checkpoint ghi trong selection khớp file thật của vòng đó.
- **Chuyển vòng:** S3 vòng sau chỉ khác vòng trước ở `labeled_round` của đúng 250 ảnh đã chọn.
- **Vòng 5:**
  - `fit_ids` = đúng L1250 (CLC chỉ fit trên L) và đúng Calib500 (để hiệu chỉnh);
  - L, Calib và Test rời nhau;
  - checkpoint `runs/pal_v223_archive/round5/checkpoint/last.pt` có sha `765f50fb…`, khớp.
- **Cấu hình:** `per_session_cap = null` trong `run_config.json` của vòng 2–5 (vòng 1 không có run_config), không có giới hạn session.

### 1.2 Khóa ACE và truy cập GT Test
Script: [`verify_lock.py`](nghiem_thu/verify_lock.py). Kết quả: [`out/verify_lock.json`](nghiem_thu/out/verify_lock.json).

| Kiểm | v1 (`runs/ace`) | v2 (`runs/ace_v2`, chính thức) |
|---|---|---|
| sha `ace_lock.json` | `8db21524…` | `240601cb…` |
| Thời điểm khóa (UTC) | 08/12 19:22:45 | 09/12 03:32:39 |
| Lần đầu mở GT Test (theo log) | 09/12 02:17:56, **sau khi khóa** ✅ | 09/12 03:32:42 |
| 12 file dữ liệu trong lock khớp sha | ✅ 9/9 | ✅ 12/12 |
| Code trong lock trùng HEAD | ❌ 7 file khác (đã sửa ở `d960481`) | ✅ 19/19 trùng HEAD và trùng worktree |
| Log GT: 1.000 dòng, đều split `test`, sha GT = `gt_sha256` của S3 | ✅ 1.000/1.000 | ✅ 1.000/1.000 |
| `test_eval.json` ghi đúng `lock_sha256` | ✅ | ✅ |
| Khác biệt v1 và v2 của `test_eval` | — | chỉ trường `lock_sha256` (đã so từng khóa) |

**Đánh giá trung thực:**
- v2 được khóa **sau** khi đã thấy Test ở v1, nên bản thân v2 không phải khóa "mù".
- Tính độc lập của kết quả Test dựa vào **v1**: policy, CLC, scores và các ngưỡng **giống hệt nhau** giữa v1 và v2 (cùng sha `6406fb5d…`, `6af5029b…`, `c3b5b17b…`). Phần sửa ở `d960481` chỉ là kiểm danh tính S1, liên kết lock và ghép box theo ảnh. Mọi chỉ số không đổi.
- Vì vậy **không có tham số nào được chỉnh sau khi thấy Test**. Cần ghi rõ điều này khi trình bày; hiện nó đã có trong §6 của `ACE_Ket_Qua.md`.

### 1.3 Hợp đồng đầu ra (S2 / score)
Script: [`verify_contract.py`](nghiem_thu/verify_contract.py).

| Kiểm | Kết quả |
|---|---|
| Bỏ khóa `ace` thì mỗi bản ghi giống baseline (không `--policy`) | ✅ 11.500/11.500 |
| Khối `ace` hợp lệ theo `m31/schema/ace_v1/score.schema.json` | ✅ 11.500/11.500 |
| `route_proxy` đúng theo ngưỡng t50/t85 của policy | ✅ 11.500/11.500 |
| `decision` = `["review"]` và `effort_validated = false` ở mọi ảnh (không có nhánh bỏ qua review) | ✅ |

### 1.4 Tính lại độc lập trên Calib (500 ảnh, 6.650 box)
Script: [`recompute_calib.py`](nghiem_thu/recompute_calib.py), viết mới: Hungarian của scipy, IoU tự cài, rank Spearman tự cài, bootstrap theo nhóm. Kết quả: [`out/recompute_calib.json`](nghiem_thu/out/recompute_calib.json).

| Chỉ số | Tool báo | Tính lại độc lập | Khớp |
|---|---|---|---|
| `B_full` từng ảnh (delete/add/relabel/resize/both) | `calib_bfull.jsonl` | 500/500 ảnh trùng mọi thành phần | ✅ |
| Tổng `B_full`, tổng `add` | 7.752 / 4.284 | 7.752 / 4.284 | ✅ |
| Ngưỡng t50 / t85 | 2,50785 / 4,34602 | 2,50785 / 4,34602 | ✅ (sai khác 0) |
| ρ(`effort_score`, `B_full`) | 0,796 | 0,7961, CI 0,758–0,828 | ✅ |
| ρ với `B_visible` / `B_add` | — / 0,535 | 0,892 / 0,535 | ✅ |
| ρ baseline `n_pred` | 0,739 | 0,7387 | ✅ |
| Brier `p_tp` / conf thô | 0,136 (pal_report vòng 5) | 0,1361 / 0,1654 | ✅ |
| TP rate / `p_tp` trung bình | 0,767 / 0,799 | 0,7669 / 0,7987 | ✅ |
| Route Calib: n, `B_full` TB | 250/175/75; 9,67 / 18,67 / 27,57 | giống hệt | ✅ |
| Sửa và vẽ lại (tổng) | 7.752 / 9.522 / route 8.038 / oracle 7.627 | giống hệt | ✅ |

![Calib: effort_score so với B_full](nghiem_thu/hinh/h1_calib_effort_vs_bfull.png)

![Calib: hiệu chuẩn p_tp](nghiem_thu/hinh/h3_calib_reliability.png)

Hình hiệu chuẩn cho thấy thêm một điều: `p_tp` gần đường chéo hơn conf thô nhiều (ECE 0,034 so với 0,161), nhưng **vẫn tự tin quá ở vùng 0,6–0,9**. Ví dụ bin 0,6–0,7 dự đoán 0,65 trong khi TP thật chỉ 0,55. Nhãn `uncalibrated` trong hợp đồng là đúng.

### 1.5 Phía Test: kiểm nhất quán nội tại, không mở GT

| Kiểm | Kết quả |
|---|---|
| Số ảnh theo route trên Test, đếm lại từ `scores.jsonl` (không cần GT): 511 / 311 / 175 / 3 | ✅ trùng `test_eval` |
| `B_full` TB toàn Test (bình quân theo route) = `B_full` vòng 5 trong bảng theo vòng (15,638) | ✅ |
| Tỷ lệ add (bình quân theo route) = `B_add_share` 0,5624 | ✅ |
| sha S1 của bảng "B_full theo vòng" = S1 lưu trữ từng vòng | ✅ 5/5 |
| Mẫu số các gợi ý: delete 2.841 (spurious = duplicate), relabel ∪ both 286, resize ∪ both 3.716 | ✅ nhất quán giữa các gợi ý |
| Cổng Q11: ρ ≥ 0,5, p < 0,01, cận dưới CI ≥ 0,5 | ✅ |
| Tái lập: hai lần chạy `ace_eval` (v1, v2, hai phiên bản code) | ✅ cùng mọi số |

### 1.6 `correction_v1` (ước lượng số thao tác)
Script: [`verify_correction.py`](nghiem_thu/verify_correction.py). Kết quả: [`out/verify_correction.json`](nghiem_thu/out/verify_correction.json).

| Kiểm | Kết quả |
|---|---|
| ρ tổng thao tác dự đoán với `B_full` | 0,816 ✅ (khớp báo cáo bổ sung) |
| MAE tổng / MAE add | 4,09 / 3,86 ✅ (khớp) |
| Hơn `effort_score` về ρ với `B_full` (bootstrap cặp theo nhóm) | +0,020, CI [+0,007; +0,033]: **có ý nghĩa nhưng nhỏ** |
| Hơn `effort_score` về ρ với `B_add` | +0,018, CI [−0,002; +0,037]: **chưa có ý nghĩa** |
| Bias tổng | −1,35, tức **dự đoán thấp hơn thật** khoảng 1,3 thao tác/ảnh |
| Thành phần `relabel` / `both` | MAE 0,41 / 0,19, **kém hơn** đoán trung vị L (0,33 / 0,12) |
| GT đã mở khi fit | 1.250 L + 500 Calib. ✅ Không có Test, không có Pool chưa gán. sha khớp S3. |

![Calib: correction_v1](nghiem_thu/hinh/h7_calib_correction_v1.png)

### 1.7 Kiểm thử phần mềm

| Bộ test | Kết quả |
|---|---|
| ACE, PAL, correction, live (13 file `test_ace_*`, `test_pal_*`, `test_correction_counts`) | **153 đạt / 1 lỗi.** Lỗi là `test_pal_data_contract::test_fixture_regeneration_is_deterministic`, đã có từ `413512c`, ghi trong §5 của `ACE_Ket_Qua.md`. |
| Toàn bộ `tests/` | 288 đạt, 19 lỗi, 1 bỏ qua, 7 lỗi collection. Các lỗi đều nằm ở phần v2.17–2.22 cũ: thiếu `weights/bdd10_best.pt`, server không chạy (`URLError`), RC manifest cũ, thiếu `pycocotools`. Không lỗi nào thuộc ACE/PAL. |
| Contract test widget (`tests/contract/*.cjs`) | **Không chạy được** trên máy này vì không có Node.js. |
| Đối chiếu bộ trích live (`prenms_validate`) | ĐẠT: 40 ảnh, 618/618 box, đếm đúng 100%, sai lệch `p_tp` p95 1,2e-6. Lưu ý: chỉ 40 ảnh, mức tối thiểu là 30. |

### 1.8 Lưu ý về độ đầy đủ tham chiếu (văn bản đã cũ)
1. `docs/ACE_cham_anh_moi_va_nghiem_thu.md` §0 vẫn ghi "chưa có checkpoint 765f50fb, chưa chạy `prenms_validate`". Thực tế cả hai đã có: checkpoint sha khớp, báo cáo `d93c60d8…` ĐẠT. → Cần cập nhật.
2. `ACE_Ket_Qua.md` §5 liệt kê "đưa ACE vào endpoint" là việc của bản sau, nhưng việc này đã làm (`3aae77c`, `/m31/ace`). Lệnh chạy lại ở cuối file vẫn trỏ `runs/ace/ace_lock.json` (v1). → Cần sửa thành v2.
3. `docs/Danh_gia_model_L2250_last_960.md` §1 ghi "PAL5 last.pt không có trên máy này", nay đã có. Model L2250 chỉ là tùy chọn thử nghiệm, đo trên Calib, **không** thuộc chuỗi ACE.
4. Hai file `ACE_Ket_Qua.md` (đã cập nhật §6) và `ACE_Bo_Sung_Nghiem_Thu.md` **chưa commit**.

---

## 2. Tiêu chí 2: theo kế hoạch và định hướng

### 2.1 DoD của kế hoạch 3 giờ ([`Ke_Hoach_AI_3h_ACE.md`](Ke_Hoach_AI_3h_ACE.md))

| DoD | Trạng thái | Bằng chứng |
|---|---|---|
| Có tool `ace_fit_clc`, `ace_bfull`, `ace_policy`, `pal_score --policy`, `ace_class_report`, `ace_eval`, kèm test `test_ace_*` | ✅ | §1.7 |
| Policy chốt trên Calib; lock hash cả code, S3 và Test lock | ✅ | §1.2: `test_lock.sha256_lf` = `dfdec5e1…` |
| Nhận GT Test **sau** khi có lock | ✅ (v1) | §1.2 |
| Không `--policy` thì trùng byte baseline; có thì đúng một khóa `ace` hợp lệ schema | ✅ | §1.3 |
| Đủ báo cáo lớp Pool/Calib, `test_eval`, `ACE_Ket_Qua.md`, hình | ✅ | `runs/ace_v2/` |
| Không commit/push trong phiên agent ACE | ✅ | Code ACE được commit sau đó (`3aae77c`, `d960481`, …) |

Luật cứng: 9/9 không vi phạm.
- GT Test chỉ được `ace_eval` mở.
- Không mở GT Pool chưa gán nhãn (log `correction_v1` cũng sạch).
- Ngưỡng chọn trên Calib.
- Không đụng selector / S2 / schema PAL.
- Vòng R = 5 thống nhất từ checkpoint tới policy.

### 2.2 Hướng sửa bám đề tài ([`Huong_Sua_Bam_De_Tai.md`](Huong_Sua_Bam_De_Tai.md))

| Hạng mục | Trạng thái | Ghi chú |
|---|---|---|
| A1: `effort_proxy` và route trên Calib | ✅ Đạt | t50/t85 tính lại khớp; luôn `review` |
| A2: kiểm chứng trên Test (Brier, ρ tách visible/add, P@k, bảng route, Q11) | ✅ Đạt | Q11 đạt và vững; vẫn giữ chữ "proxy" vì `effort_validated = false` |
| A3: `B_full` theo vòng | ⚠️ Một phần | Có vòng 1–5. **Không có** nhánh Random/Entropy để đối chứng. CI chồng nhau, nên chưa chứng minh được PAL làm giảm công sửa. |
| A4: sắp lại báo cáo và demo | ⚠️ Một phần | Có hướng dẫn 20 trang và video 85 giây, nhưng ảnh chụp từ **trang mô phỏng CVAT**. Checklist CVAT thật: chưa chạy. |
| B1: ước lượng bỏ sót (`expected_fn`) | ⚠️ Một phần | Có `add_boxes` (Poisson) trong `correction_v1`, nhưng chỉ có số trên Calib, không hơn `effort_score` một cách có ý nghĩa (§1.6). Chưa định vị được box sót. |
| B2: hiệu chỉnh isotonic/Platt `p_tp` | ❌ Chưa làm | ECE đã thấp (0,044 Test), nhưng vẫn tự tin quá ở vùng giữa (§1.4) |
| B3: tiêm lỗi (Bước 6.4) và ObjectLab | ⚠️ Một phần | Tiêm lỗi có (vòng 1, [`fault_injection_round1.md`](fault_injection_round1.md)); ObjectLab chưa chạy |
| C: không đổi PAL, không chọn trên Test, không bỏ qua review | ✅ Tuân thủ | §1.1–1.3 |

---

## 3. Tiêu chí 3: theo đề tài "Auto-Label Correction Estimator"

Đề tài yêu cầu: **ước lượng một pre-label tự động cần sửa bao nhiêu**, để định tuyến Full-assisted / Hybrid-assisted / Manual.

| Câu hỏi đề tài đặt ra | Hệ thống trả lời được chưa | Mức bằng chứng | Số liệu tham chiếu |
|---|---|---|---|
| Ảnh nào cần sửa nhiều hơn? (xếp hạng) | ✅ | **Test, khóa** | ρ 0,769 [0,739–0,796]; P@50 = 0,74 so với nền 0,18 |
| Ảnh nên đi route nào? | ✅ (proxy) | **Test, khóa** | `B_full` TB 10,3 → 18,6 → 26,1 tăng đúng thứ tự |
| Box nào có thể sai? | ✅ `p_tp` | **Test, khóa** | Brier 0,150 so với 0,175; ECE 0,044 so với 0,157 |
| Box sai kiểu gì? (gợi ý) | ⚠️ chỉ `suspected_spurious` dùng được | Test | P 0,53 / R 0,37; các gợi ý khác có recall ≤ 0,13 |
| Lớp nào yếu? | ✅ | Pool (không GT), Calib, Test | truck và bus nhầm lớp khớp giữa Pool và Test (2/4 cặp) |
| **Cần bao nhiêu thao tác?** (con số) | ⚠️ có số | **Chỉ Calib** (phát triển) | MAE 4,09 so với 8,09 (trung vị); bias −1,35 |
| Bỏ sót bao nhiêu box? | ⚠️ yếu | Calib | ρ 0,55; không hơn `effort_score` có ý nghĩa |
| Bỏ sót ở đâu trên ảnh? | ❌ | — | `suspected_missed` chỉ có ở 3 ảnh rỗng; proposals conf thấp chưa kiểm định vị |
| Tốn bao nhiêu **thời gian**? | ❌ | — | Chưa có pilot đo thời gian người gán |
| Dùng pre-label có lợi hơn vẽ tay không? | ⚠️ | Calib, edit-unit | Tiết kiệm 18,6% thao tác; 80% ảnh sửa rẻ hơn vẽ |

![Test: ACE so với baseline](nghiem_thu/hinh/h4_test_rho_ci.png)

Đọc hình trên: ACE vượt cổng Q11 rõ ràng, nhưng khoảng tin cậy của ACE và của baseline `n_pred` **gần chạm nhau**. Phần lớn tín hiệu đến từ "ảnh nhiều box thì nhiều việc". Giá trị riêng của CLC nằm ở `p_tp` từng box và các gợi ý review, không nằm ở ρ mức ảnh.

![Calib: sửa pre-label so với vẽ lại](nghiem_thu/hinh/h2_calib_model_vs_manual.png)

Đọc hình trên: ở **mọi** route, sửa pre-label vẫn rẻ hơn vẽ lại (tính theo edit-unit). Chính sách "vẽ lại các ảnh Manual" tốn 8.038 thao tác, **tệ hơn** "sửa hết" (7.752). Vì vậy tên route "Manual" dễ gây hiểu sai; khi trình bày nên gọi là "review kỹ".

![Test: gợi ý theo box](nghiem_thu/hinh/h6_test_hints.png)

![Test: B_full theo vòng PAL](nghiem_thu/hinh/h5_test_bfull_by_round.png)

Đọc hình trên: công sửa giảm từ 16,22 xuống 15,39 rồi tăng lại 15,64. CI chồng nhau, nên **không** được nói "PAL làm giảm công sửa".

**Đánh giá theo đề tài:**
- Hệ thống **đã đúng tên đề tài ở mức "estimator xếp hạng và định tuyến"**, có kiểm chứng độc lập trên Test.
- Ở mức "estimator số thao tác" mới có bằng chứng phát triển trên Calib.
- Thành phần nặng nhất của công sửa là box bỏ sót (56%). Đây cũng là điểm yếu nhất, nên là trọng tâm của bản sau.

---

## 4. Danh sách tồn tại và việc cần làm

| # | Mức | Tồn tại | Đề xuất | Người |
|---|---|---|---|---|
| 1 | Cao | Chưa kiểm chứng `correction_v1` trên tập độc lập | Cả nhóm chốt protocol mới: một Test mới hoặc một phần Pool giữ riêng, có khóa trước | Cả nhóm, P4 giữ GT |
| 2 | Cao | Chưa nghiệm thu trên CVAT thật (xóa/hoàn tác, chấm ảnh mới, thêm box) | Chạy checklist §7 của `ACE_cham_anh_moi_va_nghiem_thu.md` trên một Job demo được phép ghi | P3 + người chọn Job |
| 3 | Cao | Văn bản đã cũ (§1.8) | Cập nhật 3 tài liệu; quyết định commit `ACE_Ket_Qua.md`, `ACE_Bo_Sung_Nghiem_Thu.md` và biên bản này | P3 |
| 4 | Trung bình | Bỏ sót: ρ ≈ 0,55, chưa định vị | Kiểm proposals conf thấp trên Calib bằng `evaluate-proposals`; dùng số ứng viên conf 0,05–0,3 từ P1 | P1 + P2 |
| 5 | Trung bình | Không có đối chứng Random/Entropy cho "B_full theo vòng" | Chạy `ace_eval` trên S1 của nhánh Random nếu có checkpoint | P5 |
| 6 | Trung bình | Chưa đo thời gian thật | Pilot nhỏ: 2 người × 30 ảnh × 3 route | Cả nhóm |
| 7 | Thấp | `p_tp` tự tin quá ở 0,6–0,9 | Isotonic trên Calib (B2); kiểm lại trên tập độc lập mới | P3 |
| 8 | Thấp | Contract test widget chưa chạy được ở máy này | Cài Node.js hoặc chạy trên CI | P3 |
| 9 | Thấp | Đối chiếu bộ trích live mới có 40 ảnh | Chạy thêm `--images` trên 200 ảnh Pool hoặc Calib | P3 |

---

## 5. Phụ lục

### 5.1 Hash các artifact đã nghiệm thu

| Artifact | sha256 |
|---|---|
| `runs/ace_v2/ace_lock.json` (chính thức) | `240601cb830dc08cc5a8cde59b33d0436a6e5c265e9abcdc1238a2f43abf32ed` |
| `runs/ace_v2/test_eval.json` | `be061a193decd6e388315e75a4573776273ab17aeaed76916e6b47233717c70c` |
| `runs/ace_v2/test_gt_access.log` | `ad998083b81a1b0a885c3aa071164a2531e39e3b27f85ec3e36eefafefeeecd9` |
| `runs/ace/ace_lock.json` (v1, khóa trước khi mở Test) | `8db21524ddaced9965471f2028705c1d7d9b472af508c5e2494771cd110b068d` |
| `effort_policy.json` (policy_id `9630a97df923`) | `6406fb5d53e9f5a4eddb6bfbc3abdc50b77e41b631128bfc1e8f38b27947ceb3` |
| `clc_params.json` (CLC vòng 5, `lius_clc_v1:8957858cf185`) | `6af5029b877d44f038299865d563c69052210539899bb5258f5ebaa5df4cf51e` |
| `scores.jsonl` | `c3b5b17bebfe5c39b5046d5fdb856104b3551a64fe583fabe094a2f9a38820b9` |
| `calib_bfull.jsonl` | `92629122e94e358a…` |
| Checkpoint vòng 5 `last.pt` | `765f50fb64a1a32eb98d572a7858b83e071af6920253ac344f3fbec225394117` |
| S1 vòng 5 / S3 vòng 5 | `ae9bab8cb432a5c3…` / `314e723d8548b67e…` |
| Test lock (byte LF) | `dfdec5e12a31b97c8c30845595f4f14c947e133e45941ebca8d7aeb706e26343` |
| `runs/correction_v1/estimator.json` | `dab580443b274090…` |
| `runs/correction_v1/calib_report.json` | `c59da9748c2d9c63…` |
| `runs/ace_live/prenms_validation_round5.json` | `d93c60d8aa9a8ef9…` |
| `runs/model_vs_manual/model_vs_manual_calib.json` | `b40f5e4c19b40a31…` |

### 5.2 Lệnh tái lập nghiệm thu
Chạy tại thư mục repo. Không lệnh nào đọc GT Test.

```powershell
venv\Scripts\python.exe -X utf8 reports\m31_v223\nghiem_thu\verify_lock.py > reports\m31_v223\nghiem_thu\out\verify_lock.json
venv\Scripts\python.exe -X utf8 reports\m31_v223\nghiem_thu\verify_pal_test.py reports\m31_v223\nghiem_thu\out
venv\Scripts\python.exe -X utf8 reports\m31_v223\nghiem_thu\verify_contract.py reports\m31_v223\nghiem_thu\out
venv\Scripts\python.exe -X utf8 reports\m31_v223\nghiem_thu\recompute_calib.py reports\m31_v223\nghiem_thu\out
venv\Scripts\python.exe -X utf8 reports\m31_v223\nghiem_thu\verify_correction.py reports\m31_v223\nghiem_thu\out
venv\Scripts\python.exe -X utf8 reports\m31_v223\nghiem_thu\make_figs.py
```

`verify_lock.py` so code trong lock với `HEAD` của git. Chạy ở commit khác thì v2 có thể báo lệch. `recompute_calib.py` mất khoảng 1 phút, các script còn lại dưới 30 giây.

### 5.3 Hình gốc của tool (Test, do `ace_eval` vẽ)
![Hiệu chuẩn trên Test](nghiem_thu/hinh/goc_test_fig_reliability.png)
![effort_score so với B_full trên Test](nghiem_thu/hinh/goc_test_fig_effort_vs_bfull.png)
![B_full theo vòng trên Test](nghiem_thu/hinh/goc_test_fig_bfull_by_round.png)

### 5.4 Giới hạn của chính đợt nghiệm thu này
- Số Test **không được tính lại từ GT**: chỉ kiểm hash, log, tính nhất quán và tái lập v1/v2. Muốn tính lại độc lập trên Test phải mở GT thêm một lần, nên cần cả nhóm đồng ý.
- Matcher tự cài trong §1.4 bỏ qua vùng `ignore` của GT. Calib không có box `ignore` (`ignore` = 0 trong `calib_bfull`), nên không ảnh hưởng kết quả.
- Các thành phần UI (widget, demo) chỉ được kiểm qua test tự động có sẵn và tài liệu, không thao tác trực tiếp.
- Bảng màu dùng palette tham chiếu đã kiểm sẵn; không chạy lại validator màu vì máy không có Node.js.
