# Kế hoạch 3 giờ cho AI agent: CLI prototype "Auto-Label Correction Estimator" (M31)

Tài liệu này để giao cho một AI agent (Claude Code hoặc tương đương), chạy trong repo `C:\Users\Admin\build_phase`.
Agent làm đúng thứ tự và đúng khung giờ. Trễ giờ thì cắt theo §6.
Chỉ hỏi người dùng ở **P0** (§2.3) và ở **P4 bước 0** (nhận GT Test).

**Phạm vi bản này:** CLI prototype.
- Ngoài phạm vi, để bản sau: endpoint `/m31/pal/score`, mô hình `expected_fn` (Poisson), widget.

---

## 0. Nhiệm vụ

Đề tài: **ước lượng một pre-label cần sửa nhiều đến đâu, để định tuyến ảnh sang Full-assisted / Hybrid-assisted / Manual**.

Hiện có:
- S1, tức pre-label của detector, có cho từng vòng PAL.
- CLC cho ra `p_tp` từng box, `quality_score`, `expected_fp` (`m31_core/pal/scoring.py`).
- Matcher T-04 tính công sửa thật `B_full` (`tools/m31_t04_compare/primary_snapshot.py::edit_targets`).

Agent phải làm thêm:
1. `B_full` thật trên Calib (P1) và Test (P4).
2. `effort_policy.json`: ngưỡng `effort_proxy`, ngưỡng luật gợi ý, luật lớp yếu. Tất cả chọn **chỉ trên Calib**.
3. Khối `ace` trong đầu ra của `tools/pal_score.py` (CLI), gồm:
   - mức ảnh: `effort_score`, `effort_proxy`, `route_proxy`;
   - mức box: `xyxy`, lớp, gợi ý review và lý do.
4. Báo cáo theo lớp:
   - "lớp nghi yếu" trên Pool, không dùng GT;
   - "điểm yếu đã xác nhận" trên Calib, Test có GT.

   Trạng thái gắn **theo từng dạng yếu**.
5. Kiểm chứng một lần trên Test:
   - Brier và hiệu chuẩn `p_tp`;
   - ρ với `B_full`, khoảng tin cậy theo nhóm, Precision@k;
   - bảng định tuyến;
   - đối chiếu gợi ý với lỗi thật;
   - điểm yếu theo lớp;
   - cổng Q11.
6. Báo cáo kèm hash.

**Cách gọi tên (bắt buộc dùng đúng):**
- `effort_score` là **điểm xếp hạng công sửa**, không phải dự đoán `B_full`.
  - Ở bản này `effort_score = expected_fp`.
  - Nó chỉ nhìn được phần sửa trên box đang có, không thấy vật bị bỏ sót.
- `effort_proxy` và `route_proxy` luôn giữ chữ "proxy". Chỉ khi nhóm duyệt kết quả Q11 mới được đổi tên.
- `review_hints` là gợi ý cần xem, không phải kết luận lỗi.

### Định nghĩa hoàn thành (DoD)
**DoD đầy đủ** (cần GT Test):
- [ ] Các tool chạy được, có test trong `tests/test_ace_*.py`:
  - `tools/ace_fit_clc.py`, `tools/ace_bfull.py`, `tools/ace_policy.py`;
  - `tools/pal_score.py --policy`;
  - `tools/ace_class_report.py`, `tools/ace_eval.py`.
  - Toàn bộ test PAL cũ vẫn qua.
- [ ] `effort_policy.json` chốt ở P2. `ace_lock.json` chốt ở P4 bước 0, sau khi P3, P3b và mọi test đã qua. Lock hash cả code, S3, Test lock.
- [ ] Agent nhận quyền truy cập GT Test **sau khi** đã gửi hash lock cho người dùng.
- [ ] `pal_score.py` không có `--policy` cho ra đầu ra **giống từng byte** baseline P0. Có `--policy` thì thêm đúng một khóa `ace`, hợp lệ theo `m31/schema/ace_v1/score.schema.json`.
- [ ] Có đủ `class_report_pool.json/.md`, `class_report_calib.json/.md`, `test_eval.json`, `ACE_Ket_Qua.md` và các hình.
- [ ] Không commit, không push.

**Nếu chưa nhận GT Test:** bàn giao **bản Calib**: P0–P3b xong, `ace_eval.py` đã test trên GT giả, lock đã ghi, `test_status: "pending"`.
- Trong trường hợp này **DoD chưa hoàn tất**. Không được viết bất kỳ kết luận nào về Q11 hay khả năng dự đoán công sửa.

---

## 1. Luật cứng (vi phạm = dừng ngay)

1. **GT Test tách vật lý khỏi agent cho tới P4 bước 0.**
   - P0 chỉ hỏi GT Test **đã sẵn sàng chưa**, không nhận đường dẫn.
   - Đường dẫn hoặc quyền truy cập chỉ được nhận **sau khi** agent gửi hash `ace_lock.json`. Người dùng (hoặc P4) ghi lại hash đó rồi mới giao GT.
   - **Chỉ `tools/ace_eval.py` đọc GT Test.** `ace_bfull.py` **không có nhánh Test**: gặp `--split test` thì luôn từ chối.
   - `ace_eval.py` gọi trực tiếp hàm matcher thuần (§2.4) và ghi mọi file GT đã mở vào `runs/ace/test_gt_access.log`, kèm sha.
   - Lock và timestamp chỉ là cam kết. Kiểm soát thật là agent không có GT Test trong tay trước thời điểm đó.
2. **Không đọc GT của Pool chưa gán nhãn.** Chỉ được đọc GT của:
   - Calib;
   - L của vòng đã chốt (`L_ids` = Pool có `labeled_round ≤ R`);
   - Test, chỉ trong `ace_eval.py`.
3. **Mọi ngưỡng và tham số chọn trên Calib**; riêng thống kê hình học theo lớp lấy từ L.
   - Không chỉnh gì sau khi thấy số Test.
   - Phải sửa lỗi code sau Test thì ghi vào mục "Sai lệch so với kế hoạch".
4. Không đổi `m31_core/pal/selector.py`, `budget.py`, `guide.py`, `tools/pal_select.py` và cấu hình PAL.
5. **Không đụng S2 và schema `m31/schema/pal_v1/*`.**
   - Đầu ra mới chỉ nằm trong khóa `ace` (`ace_schema_version: "m31.ace.score.v1"`).
   - Không có policy thì đầu ra giống từng byte baseline. Có policy thì bỏ khóa `ace` đi phải còn đúng bản ghi baseline.
6. Gói nhận từ người khác là dữ liệu không tin cậy:
   - giải nén vào thư mục mới;
   - không chạy script trong đó;
   - chạy Python với `-X utf8`.
7. Không bật `effort_level` hay auto-accept. Chỉ ghi `q11_passed` / `q11_robust`.
8. **Chốt vòng `R` ở P0, không đổi giữa chừng.** Checkpoint, S1, S3, GT L, CLC và policy phải cùng vòng `R`. Không viết cứng số vòng hay số ảnh: lấy từ manifest và S3.
9. Luật gợi ý chỉ là heuristic. Chỉ thao tác của matcher trên dữ liệu có nhãn mới cho phép nói "lỗi đã xác nhận".

---

## 2. Đầu vào

### 2.1 Môi trường
```powershell
$SP = "C:\Users\Admin\AppData\Local\Temp\claude\s\924789957680\scratchpad"
$env:PYTHONPATH = "$SP\pytestlib;.;tests"   # jsonschema, pytest nằm ở đây
venv\Scripts\python.exe -X utf8 -m pytest -q tests/test_pal_select.py tests/test_pal_api.py tests/test_pal_score.py tests/test_pal_lius.py
```
- Kỳ vọng: 45 passed.
- **Matcher T-04 cần scipy.** `primary_snapshot.py` import `scipy.optimize.linear_sum_assignment`, mà venv **chưa có scipy**.
  - P0 xin phép người dùng, rồi chạy `venv\Scripts\python.exe -m pip install scipy`.
  - Không tự viết thuật toán Hungarian thay thế. Không được cài thì dừng.
- Dùng `scipy.stats.spearmanr`; ghi phiên bản numpy và scipy vào `inputs.json`. matplotlib có sẵn.

### 2.2 Dữ liệu
Mọi số lượng (số ảnh L, Calib, Test, số detection) **đọc từ S3 và S1 của vòng `R`**, không lấy từ bảng này.

| Vòng | Bundle (S1 + S3 + manifest) | GT L + Calib | CLC |
|---|---|---|---|
| **5 (đã có, vòng cuối)** | `runs\pal_v223_archive\round5\p1\` (S1 `ae9bab8c…`, S3 `314e723d…`, checkpoint `765f50fb…`); S4 ở `runs\pal_v223_archive\final_round5\bundle\` | `runs\pal_v223_archive\final_round5\data_root\` (L1250 + Calib500, 1.750 file) | tự fit bằng `ace_fit_clc.py`; phải trùng `runs\pal_v223_archive\round5\p3\clc_params.json` (`6af5029b…`, `lius_clc_v1:8957858cf185`) |
| 4 (prototype, chỉ khi cần) | `runs\pal_v223_archive\round4\p1\` (checkpoint `0ffd0ceb…`) | dùng chung `runs\pal_v223_archive\final_round5\data_root\` (GT là tập cha) | phải trùng `runs\pal_v223_archive\round4\p3\clc_params.json` (`78851466…`) |
| 1–5 (chỉ S1 Test, cho đường theo vòng) | `runs\pal_v223_archive\round1..5\p1\predictions.jsonl` | không cần | không cần |

S2 cuối của P3 (`runs\pal_v223_archive\round5\p3\assessments.jsonl`, `d7d84e34…`) và `review_policy_draft.json` (ngưỡng nháp t50/t85 trên Calib) chỉ dùng để đối chiếu. Policy chính thức vẫn do pha P2 của kế hoạch này tạo. Kiểm toàn vẹn thư mục lưu trữ bằng `runs\pal_v223_archive\MANIFEST.json`.

### 2.3 Hỏi người dùng ở P0 (một lần)
1. Cho phép cài scipy?
2. **Vòng `R`:**
   - **Đã đủ bộ vòng 5** (PAL kết thúc ở vòng 5, ngày 09/12): mặc định `R = 5`, kết quả gọi là **kết quả cuối**. Chỉ hỏi để người dùng xác nhận.
   - Nếu chưa đủ thì `R = 4`; kết quả gọi là **prototype**.
   - Nhận bộ vòng 5 sau P0 cũng không đổi.
3. GT Test **đã sẵn sàng để giao ở P4 chưa** (có/không). Không gửi đường dẫn lúc này.

### 2.4 Định dạng và hàm cần biết
- **S1:** `image_id`, `boxes[]` gồm `box_id`, `class_name`, `xyxy`, `conf`, `pre_nms_count`.
- **S3:** `image_id`, `split`, `group_id`, `labeled_round`, `gt_path`, `gt_sha256`, `image_width`, `image_height`.
- **GT** (`m31.pal.ground_truth.v1`): `image_id`, `image_width`, `image_height`, `boxes[]` gồm `gt_id`, `xyxy`, `class_name`, `ignore` (tùy chọn).
- **Matcher T-04:** `edit_targets(predictions, ground_truth, supported_classes, *, pair_iou=0.50, keep_iou=0.75)` nhận list `Box(label, xyxy, confidence, ignored)`.
  - Thao tác: TP, delete, add, relabel (khác lớp, IoU ≥ keep), resize (cùng lớp, IoU < keep), **both** (khác lớp và IoU < keep), ignore, unsupported.
  - `B_full = delete + relabel + resize + 2·both + add`.
  - Box có hình học lỗi bị loại khỏi phép ghép, ghi lý do `invalid_geometry`, và làm `needs_adjudication = true`.
  - Tham số theo `m31/T04_MATCHER_DECISION.md`.
- **Module matcher thuần mới:** `m31_core/ace/edit_ops.py`.
  - `edit_ops_for_image(s1_record, gt_record, classes) -> dict`: đổi định dạng, gọi `edit_targets`, trả `B_full`, `counts`, `box_ops`, `missed`, `needs_adjudication`, `review_reasons`.
  - Không đọc file. Dùng chung cho `ace_bfull.py` (Calib, L) và `ace_eval.py` (Test).
- **Nhãn TP/FP cho Brier của `p_tp`:** cùng lớp, IoU ≥ 0,5, giống lúc train CLC.
  - Tách phần ghép trong `lius.label_calibration_boxes` thành hàm thuần `match_tp(records, gt_by_image, iou_thr)`. `label_calibration_boxes` gọi lại hàm này sau guard, hành vi không đổi; test PAL cũ phải còn qua.
- **Kiểm GT từng file — hàm `load_verified_gt(s3_row, gt_root, expected_split)` trong `m31_core/ace/gt_io.py`.** Bắt buộc mọi chỗ đọc GT đều đi qua hàm này. Nó kiểm:
  1. `s3_row.split == expected_split`; với L thì thêm điều kiện `labeled_round ≤ R`;
  2. `gt_path` nằm trong `gt_root` (không có `..`, không phải đường dẫn tuyệt đối);
  3. `sha256(file) == gt_sha256`;
  4. hợp lệ schema GT;
  5. `image_id`, `image_width`, `image_height` trong GT khớp S3.

  Sai bất kỳ điều nào thì lỗi, không bỏ qua im lặng.

### 2.5 Xử lý trường hợp đặc biệt (chốt trước)
| Trường hợp | Cách xử lý |
|---|---|
| GT box `ignore: true` | Truyền `ignored=True`. Prediction nằm trong vùng ignore được matcher tính `ignore`, không tính vào `B_full`. |
| Box hình học lỗi (S1 hoặc GT) | Matcher loại box đó, ảnh có `needs_adjudication = true`. |
| Ảnh `needs_adjudication` | **Chỉ số chính tính trên tất cả ảnh.** Báo thêm số ảnh bị cờ, và chạy lại ρ và bảng định tuyến khi bỏ các ảnh này (phân tích độ nhạy). |
| Ảnh không có detection | `B_full = số GT hỗ trợ` (toàn bộ là add). `effort_score = 0`, `route_proxy = Manual`, gợi ý `suspected_missed`. Trong bảng định tuyến báo thành nhóm riêng. |
| Ảnh `unavailable` (thiếu `pre_nms_count`) | `route_proxy = Manual`, báo riêng; không tính vào ρ của `effort_score`. |
| Lớp ngoài 10 lớp BDD | Matcher tính `unsupported`, không vào `B_full`; báo tổng số. |

---

## 3. Lịch 3 giờ

| Giờ | Pha | Đầu ra |
|---|---|---|
| 0:00–0:15 | P0 Chuẩn bị | scipy, test cũ qua, chốt `R`, `inputs.json`, baseline chấm điểm, CLC vòng `R` |
| 0:15–0:50 | P1 `B_full` Calib + L | `edit_ops.py`, `gt_io.py`, `ace_bfull.py` + test, `calib_bfull.jsonl`, `l_bfull.jsonl` |
| 0:50–1:15 | P2 Policy trên Calib | `ace_policy.py` + test, `effort_policy.json` |
| 1:15–1:40 | P3 Chấm điểm có khối `ace` | `review_hints.py`, `pal_score.py --policy`, schema, regression, `scores.jsonl` |
| 1:40–2:05 | P3b Báo cáo theo lớp | `ace_class_report.py`, `class_report_pool.*`, `class_report_calib.*` |
| 2:05–2:40 | P4 Evaluator → lock → nhận GT Test → chạy một lần | `ace_eval.py` + test GT giả, `ace_lock.json`, `test_eval.json`, hình |
| 2:40–3:00 | P5 Báo cáo và đóng gói | `ACE_Ket_Qua.md`, `ACE_handoff.zip`, chạy lại toàn bộ test |

Mốc kiểm tra: 0:50, 1:15, 1:40, 2:05. Trễ quá 10 phút thì cắt theo §6.

---

## 4. Chi tiết từng pha

### P0 — Chuẩn bị (0:00–0:15)
1. Hỏi §2.3. Cài scipy, kiểm `import tools.m31_t04_compare.primary_snapshot`, chạy test §2.1.
2. Ghi `runs/ace/inputs.json`:
   - `R`, nhãn `final` hoặc `prototype`;
   - sha của manifest, S1, S3, checkpoint (lấy từ manifest);
   - từ S3: `L_ids`, `calib_ids`, `test_ids`; số ảnh mỗi tập và sha của từng danh sách id;
   - phiên bản numpy, scipy; `git rev-parse HEAD`, cờ dirty.
3. **CLC chỉ-fit** — `tools/ace_fit_clc.py <bundle> --data-root <dir> --out runs/ace/clc_params.json`:
   - Gọi đúng các hàm `pal_select` dùng: `L.load_bundle`, rồi `choose_feature_mode`, `label_calibration_boxes` trên `train_labeled`, rồi `fit_clc`.
   - **Không chọn ảnh, không ghi `selection.json`.**
   - **Kiểm chứng:** chạy trên bundle vòng 4 phải cho `clc_params.json` **trùng sha** `78851466…`. Không trùng thì dừng, vì nghĩa là đã fit khác PAL.
4. **Baseline regression:** `pal_score.py` (code chưa sửa) trên S1 vòng `R` với CLC vừa fit, lưu `runs/ace/baseline_scores.jsonl` và sha.

### P1 — `B_full` trên Calib và L (0:15–0:50)
1. Viết `m31_core/ace/gt_io.py` (§2.4) và `m31_core/ace/edit_ops.py` (§2.4, §2.5).
2. `tools/ace_bfull.py <S1> --gt-root <dir> --split-manifest <S3> --round R --set {calib|L} --out <file>`:
   - Chỉ nhận `calib` hoặc `L`. **Không có tùy chọn Test.**
   - Lọc id từ S3 trước, rồi mới mở GT qua `load_verified_gt`.
   - Mỗi dòng đầu ra gồm:
     - `image_id`, `group_id`, `B_full`, `counts`;
     - `B_visible = delete + relabel + resize + 2·both`, `B_add = add`;
     - `n_pred`, `n_gt`, `needs_adjudication`, `review_reasons`;
     - `box_ops[]`: `{box_id, class_name, xyxy, kind, gt_class?}`;
     - `missed[]`: `{gt_id, class_name, xyxy}`.
   - File `.meta.json` ghi: sha S1, S3, danh sách `gt_file:sha`, tham số matcher, tổng counts, số ảnh bị cờ.
3. **Test (`tests/test_ace_bfull.py`):**
   - một ảnh dựng tay gồm 1 TP, 1 delete, 1 add, 1 relabel (IoU 0,8), 1 resize (IoU 0,6), **1 both (khác lớp, IoU 0,6)**, kỳ vọng `B_full = 1+1+1+1+2 = 6`;
   - **ảnh không có detection**, có 3 GT, kỳ vọng `B_full = 3` toàn bộ là add;
   - box nằm trong vùng `ignore`, không tính vào `B_full`;
   - box hình học lỗi làm `needs_adjudication = true`;
   - `load_verified_gt` lỗi khi sai sha, sai kích thước, sai `image_id`, `gt_path` chứa `..`, hoặc split không khớp;
   - `--set test` hay mọi giá trị khác `calib|L` đều bị từ chối.
4. **Chạy:** Calib và L của vòng `R`. Ghi: trung bình `B_full`, tỷ lệ `B_add / B_full`, số ảnh bị cờ.

### P2 — Policy trên Calib (0:50–1:15)
`tools/ace_policy.py --clc-params runs/ace/clc_params.json --s1 <S1> --split-manifest <S3> --round R --calib-bfull … --l-bfull … --out runs/ace/effort_policy.json`

1. Chấm Calib bằng `scoring.score_record` để lấy `expected_fp` và `p_tp`.
2. `effort_score = expected_fp`. Ghi định nghĩa này, kèm câu: "điểm xếp hạng công sửa phần nhìn thấy; không dự đoán add".
3. **Ngưỡng `effort_proxy`:** phân vị 50% và 85% của `effort_score` trên các ảnh Calib có box.
   - `low` nếu < t50, `medium` nếu trong [t50, t85), `high` nếu ≥ t85.
4. **`route_proxy`:**
   - `low` → `Full-assisted`, `medium` → `Hybrid-assisted`, `high` → `Manual`;
   - ảnh không có box hoặc `unavailable` → `Manual`;
   - mọi route kèm `review`. Full-assisted là duyệt nhanh, không bỏ qua.
5. **Luật gợi ý review theo box** (chỉ dùng S1 và CLC):

   | `type` | Luật | `reason` | Đối chiếu thao tác matcher |
   |---|---|---|---|
   | `suspected_spurious` | `p_tp` < `t_fp` | `LOW_P_TP_REVIEW` | delete |
   | `suspected_duplicate` | cùng lớp, IoU ≥ `t_dup` với box conf cao hơn | `SAME_CLASS_OVERLAP_REVIEW` | delete |
   | `class_conflict` | khác lớp, IoU ≥ `t_cc` (ghi `competing_class`) | `OTHER_CLASS_OVERLAP_REVIEW` | relabel ∪ both |
   | `localization_mismatch` | log tỷ lệ cạnh lệch > `t_ar` độ lệch chuẩn so với thống kê lớp trên L; hoặc box cắt mép kèm `p_tp` < 0,7 | `ASPECT_OUTLIER_REVIEW` / `EDGE_TRUNCATED_REVIEW` | resize ∪ both |
   | `suspected_missed` (mức ảnh) | ảnh không có box | `NO_BOXES_REVIEW` | ảnh có add ≥ 1 |

   - Lưới dò, chốt trước:
     - `t_fp` ∈ {0,3; 0,4; 0,5};
     - `t_dup`, `t_cc` ∈ {0,6; 0,7; 0,8};
     - `t_ar` ∈ {2,5; 3,0}.

     Chọn giá trị có F1 cao nhất trên Calib; hoà thì chọn giá trị chặt hơn.
   - Precision và recall trên Calib là **lạc quan**, vì tham số chọn trên chính Calib. Số khách quan là số trên Test.
6. **`bfull_high_threshold`:** phân vị 85% của `B_full` trên Calib. Đây là định nghĩa "`B_full` cao" duy nhất cho Precision@k.
7. **`weak_class_rule`** (§4 P3b). Ghi nguyên văn vào policy.
8. Ghi `effort_policy.json`:
   - `schema_version: "m31.ace.effort_policy.v1"`, `policy_id` (sha12 nội dung);
   - `round_id = R`, `estimator_id`, `clc_params_sha256`, `checkpoint_sha256`;
   - các mục 2–7;
   - mô tả trên Calib: ρ(`effort_score`, `B_full`), `B_full` trung bình theo mức.

   **Không** ghi lock ở pha này.
9. **Test:** ngưỡng đúng phân vị trên dữ liệu giả; `policy_id` ổn định khi chạy lại; `both` được tính trúng cho cả `class_conflict` và `localization_mismatch`.

### P3 — Chấm điểm có khối `ace` (1:15–1:40)
1. `m31_core/ace/review_hints.py`: các luật ở P2.5 và hàm `ace_block(score_row, s1_record, policy)`. Dùng chung cho `pal_score.py`, `ace_policy.py`, `ace_class_report.py`, `ace_eval.py`.
2. `tools/pal_score.py --policy <file>`:
   - kiểm `policy_id` và `estimator_id` khớp CLC;
   - thêm khóa `ace` vào mỗi bản ghi:
     - mức ảnh: `ace_schema_version`, `policy_id`, `effort_score`, `effort_proxy`, `route_proxy`, `decision` (luôn có `"review"`), `effort_validated: false`, `region_hints[]`;
     - mức box: `boxes[]` gồm `{box_id, class_name, xyxy, p_tp, review_hints[{type, reason, score}], competing_class?}`;
     - `review_boxes[]` sắp theo `score` giảm dần.
   - meta ghi `policy_id` và số ảnh mỗi `route_proxy`.
   - Không có `--policy` thì **không đổi gì**.
3. Viết `m31/schema/ace_v1/score.schema.json` (`additionalProperties: false`).
4. **Test:**
   - không policy: sha trùng `baseline_scores.jsonl`;
   - có policy: bỏ khóa `ace` thì bằng baseline từng bản ghi; khối `ace` hợp lệ schema;
   - ảnh rỗng → `Manual` + `suspected_missed`;
   - cặp car/truck IoU 0,85 → `class_conflict` cả hai box;
   - cặp cùng lớp IoU 0,9 → box conf thấp hơn có `suspected_duplicate`;
   - policy bị sửa số → exit 1;
   - `git diff --quiet -- m31/schema/pal_v1`.
5. Chạy `pal_score.py <S1 vòng R> --clc-params runs/ace/clc_params.json --policy runs/ace/effort_policy.json --out runs/ace/scores.jsonl` trên toàn bộ ảnh. Không đọc GT.

### P3b — Báo cáo theo lớp (1:40–2:05)
`tools/ace_class_report.py --scores runs/ace/scores.jsonl --split-manifest <S3> --round R --calib-bfull … --l-bfull … --policy … --out-dir runs/ace/`

**Bốn dạng yếu, tách riêng. Mỗi dạng một tỷ lệ, một mẫu số, không gộp:**

| Dạng | Tập có nhãn: lỗi thật (matcher) | Mẫu số | Pool: gợi ý (không GT) | Mẫu số |
|---|---|---|---|---|
| `missed` (bỏ sót) | add | **số GT** của lớp | — (không có ở bản này) | — |
| `class_confusion` | relabel + both | số **prediction** của lớp | `class_conflict` | số prediction |
| `geometry` | resize + both | số **prediction** | `localization_mismatch` | số prediction |
| `spurious` (box thừa) | delete | số **prediction** | `suspected_spurious` + `suspected_duplicate` | số prediction |

`both` được tính trong cả `class_confusion` lẫn `geometry`. Phải ghi rõ điều này trong báo cáo.

**`weak_class_rule`, áp cho từng (lớp, dạng):**
- `insufficient_evidence` nếu mẫu số < `n_min` (Pool: 200; Calib, Test: 30).
- Trong các lớp đủ mẫu của cùng dạng, gắn yếu khi **đủ ba** điều kiện:
  1. tỷ lệ ≥ 1,5 × trung vị;
  2. tỷ lệ − trung vị ≥ 5 điểm phần trăm;
  3. (chỉ tập có nhãn) cận dưới Wilson 95% > tỷ lệ chung của dạng đó.
- Trạng thái:
  - Pool: `suspected_weak`;
  - Calib, Test: `confirmed_weak`;
  - còn lại: `not_flagged` (không đủ bằng chứng là yếu, **không** có nghĩa là tốt).
- **Tổng hợp theo lớp:** `weak_kinds[]` gồm các dạng bị gắn, mỗi dạng kèm tỷ lệ, mẫu số, trung vị, lý do. Không có điểm yếu chung gộp nhiều dạng.

**Đầu ra:**
- `class_report_pool.json/.md`:
  - dòng đầu ghi "Không có GT — lớp nghi yếu";
  - theo lớp: số box, số ảnh, `p_tp` trung bình, ba dạng gợi ý, top cặp nghi nhầm (`class_name` → `competing_class`), 5 ví dụ.
- `class_report_calib.json/.md`:
  - dòng đầu ghi "Có nhãn đã duyệt (Calib) — điểm yếu đã xác nhận";
  - theo lớp: bốn dạng lỗi thật, ma trận nhầm lớp (relabel + both), precision/recall gợi ý theo lớp (ghi "lạc quan"), 5 ví dụ.
  - Số trên **L** chỉ in ở phụ lục với nhãn `in_sample`, không có `status`.

**Test:**
- dữ liệu giả 3 lớp: đúng mẫu số từng dạng;
- trung vị = 0 thì lớp tỷ lệ 0 không bị gắn;
- lớp dưới `n_min` ra `insufficient_evidence`;
- Pool không bao giờ ra `confirmed_weak`;
- L không có `status`;
- không mở GT Pool chưa gán nhãn.

### P4 — Kiểm chứng trên Test (2:05–2:40)
**Bước 0 — evaluator, lock, giao GT:**
1. Viết `tools/ace_eval.py`. Test toàn bộ trên **GT giả** do test tự sinh, không phải Test thật.
2. Ghi `runs/ace/ace_lock.json` với sha256 của:
   - `inputs.json`, `effort_policy.json`, `clc_params.json`, S1, S3, `baseline_scores.jsonl`, `scores.jsonl`;
   - danh sách `test_ids`, `original_test_lock_sha256` (`dfdec5e1…`);
   - code: `m31_core/ace/*.py`, `m31_core/pal/scoring.py`, `m31_core/pal/lius.py`, `tools/m31_t04_compare/primary_snapshot.py`, `tools/ace_*.py`, `tools/pal_score.py`;
   - phiên bản numpy, scipy; git HEAD, cờ dirty.
3. Gửi hash lock cho người dùng, **dừng chờ** quyền truy cập GT Test. Từ đây không sửa code trong lock.
4. Nếu không nhận được GT trước 2:40: ghi `test_status: "pending"`, sang P5 với bản Calib (§0 DoD).

**Chạy:** `ace_eval.py --lock … --test-gt-root <dir> --out runs/ace/test_eval.json [--round-s1 1=… 2=… 3=… 4=…]`
- Kiểm toàn bộ hash trong lock trước, sai thì exit 2.
- Đọc GT Test qua `load_verified_gt(..., expected_split="test")`, gọi `edit_ops_for_image` và `match_tp`. Ghi `test_gt_access.log`.

**Chỉ số:**
1. **`p_tp`:** Brier của `p_tp` so với Brier của `conf` thô; 10 nhóm hiệu chuẩn; ECE.
2. **Tương quan** (`scipy.stats.spearmanr`):
   - giữa `B_full` và `effort_score`, baseline `n_pred`, baseline `1 − mean conf`;
   - mỗi điểm báo thêm ρ với `B_visible` và `B_add`;
   - **khoảng tin cậy 95% bootstrap theo `group_id` của S3** (lấy mẫu lại nhóm, 2.000 lần, seed 31);
   - `quality_score`: coverage và ρ trên các ảnh có giá trị;
   - phân tích độ nhạy khi bỏ ảnh `needs_adjudication`.
3. **Precision@k** (k = 50, 100): tỷ lệ ảnh trong top-k `effort_score` có `B_full ≥ bfull_high_threshold` (ngưỡng tuyệt đối từ Calib).
4. **Bảng định tuyến:** mỗi `route_proxy` (ảnh không box là nhóm riêng): số ảnh, `B_full` trung bình và trung vị, `B_add` trung bình, tỷ lệ `B_full = 0`. Báo đúng thứ tự thực tế, kể cả khi không tăng dần.
5. **Gợi ý theo box so với lỗi thật:** precision, recall, tỷ lệ box TP bị gắn gợi ý, theo bảng đối chiếu ở P2.5.
6. **Điểm yếu theo lớp trên Test:** chạy lại `weak_class_rule` (bốn dạng) trên Test. So với Pool `suspected_weak`: báo số cặp (lớp, dạng) trùng và lệch.
7. **Q11:**
   - `q11_passed = ρ(effort_score, B_full) ≥ 0,5 và p < 0,01`, theo đúng định nghĩa nhóm đã chốt;
   - `q11_robust = cận dưới CI bootstrap theo nhóm ≥ 0,5`;
   - nếu bootstrap không chạy thì `q11_robust: "not_run"`, `rho_ci: null`. **Không** suy ra đạt hay không đạt;
   - đạt cổng mà `q11_robust` sai thì ghi "đạt cổng nhưng chưa vững".
8. *(Tùy chọn)* `B_full` trên Test theo vòng 1→4 (S1 các vòng), kèm CI bootstrap theo nhóm.

**Hình:** `fig_reliability.png`, `fig_effort_vs_bfull.png`, `fig_bfull_by_round.png` (nếu có mục 8).

### P5 — Báo cáo và đóng gói (2:40–3:00)
1. `reports/m31_v223/ACE_Ket_Qua.md`, tối đa 2 trang:
   1. Ghi rõ `R`, nhãn final/prototype, `test_status`.
   2. Kết luận một câu. Nếu Test pending thì chỉ mô tả Calib, **không** kết luận.
   3. Brier/ECE; bảng ρ (tổng / nhìn thấy / add) kèm CI theo nhóm; Precision@k; bảng định tuyến.
   4. Gợi ý theo box: precision/recall từng loại, ví dụ trúng và sai.
   5. Theo lớp: bảng lớp nghi yếu (Pool) đặt cạnh bảng điểm yếu xác nhận (Calib/Test), tách bốn dạng, ma trận nhầm lớp.
   6. **Giới hạn:**
      - `effort_score` không thấy vật bị bỏ sót (add);
      - `suspected_missed` chỉ có cho ảnh rỗng;
      - `p_tp` chưa hiệu chỉnh;
      - một detector, một tập dữ liệu;
      - precision trên Calib lạc quan.
   7. Sai lệch so với kế hoạch; những phần đã cắt.
   8. Bảng hash: `inputs.json`, CLC, policy, lock, `scores.jsonl`, `test_eval.json`, các `class_report_*`.
2. `runs/ace/ACE_handoff.zip`: mọi file `runs/ace/*.json*` (trừ baseline nếu quá lớn), các hình, `ACE_Ket_Qua.md`. **Không có GT nào.**
3. Chạy lại toàn bộ test; `git status --short`. Không commit.

---

## 5. Gợi ý cài đặt
- **Bootstrap theo nhóm:** dùng `group_id` của S3 (nhóm do P4 chia, chặt hơn so với 8 ký tự đầu `image_id`). Lấy mẫu lại nhóm có hoàn lại, rồi tính lại chỉ số trên mọi ảnh của các nhóm được chọn. Dùng `np.random.default_rng(31)`.
- **Wilson 95%:** `(p + z²/2n ± z·√(p(1−p)/n + z²/4n²)) / (1 + z²/n)`, với z = 1,96.
- Đọc S1 từng dòng. Lọc theo id trước khi mở GT.
- File JSON: `indent=2`, `ensure_ascii=False`, có newline cuối. Hash tính trên byte của file.

## 6. Thứ tự cắt khi thiếu thời gian
Bỏ từ trên xuống:
1. `B_full` theo vòng (P4.8).
2. ECE.
3. Ảnh ví dụ trong markdown; precision/recall gợi ý **theo lớp** (giữ tổng).
4. Dò lưới luật gợi ý (lấy giá trị giữa của mỗi lưới, ghi rõ là không dò).
5. Phân tích độ nhạy `needs_adjudication`.

**Không cắt:**
- scipy và matcher thật; kiểm GT từng file;
- `B_full` Calib;
- policy và lock trước GT Test;
- khối `ace` theo box;
- hai báo cáo theo lớp với bốn dạng;
- Brier, ρ kèm **bootstrap theo nhóm**, bảng định tuyến, Q11;
- giới hạn.

Nếu bootstrap vẫn không kịp: `rho_ci: null`, `q11_robust: "not_run"`, và ghi vào mục sai lệch.

## 7. Báo cáo cuối của agent (trả cho người dùng)
- `R`, final hay prototype, `test_status`.
- Nếu đã có Test:
  - Q11: ρ, p, n, CI theo nhóm, `q11_robust`;
  - Brier `p_tp` so với `conf`;
  - `B_full` trung bình theo route;
  - precision/recall từng loại gợi ý;
  - các cặp (lớp, dạng) yếu đã xác nhận so với nghi yếu.
- Đường dẫn file, hash policy, lock, `test_eval.json`.
- Phần đã cắt, sai lệch, và việc cho bản sau: endpoint, `expected_fn`, ứng viên conf thấp từ P1 để khoanh vùng bỏ sót.
