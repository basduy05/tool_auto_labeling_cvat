# Kết quả sắp xếp AutoCVAT theo PAL/BBox

**Thực hiện:** 08/12/2026 tại `D:/tool_auto_labeling_cvat`, từ commit `402bb3f`. Chưa commit/push, chưa tăng VERSION. Phạm vi cuối cùng áp dụng yêu cầu bổ sung của người dùng: gỡ phần không còn liên quan, thay vì giữ mọi tính năng trong một profile tùy chọn.

## Code và chức năng hiện tại

- `server.py` còn 9 dòng, giữ CLI/import tương thích; backend chia vào `autocvat/api`, `autocvat/services`, config và phạm vi tính năng. Runtime có 36 route tính cả docs, thay vì 67 trước refactor.
- Widget giảm từ 15.118 xuống 590 dòng, gồm 7 mảnh nguồn theo trách nhiệm. Giao diện tập trung vào nạp Job/nhãn, chọn model đã cài, lấy ảnh frame, pre-label BBox, preview, xác nhận ghi, tải prediction JSON và đọc S2 PAL.
- Giữ BBox inference, QA, dataset/batch/export/telemetry, chống leakage, No-GT, matcher T-04 và các baseline cần cho nghiên cứu. Thao tác dataset/batch còn qua API/CLI; Hub và panel batch/critic cũ không còn trên widget.
- `extension/` là nguồn popup/manifest/bridge/assets; `AutoCVAT_Extension/`, snippet, userscript và ZIP là bản sinh. Các CLI build cũ dùng chung `tools/build/extension.py`; không còn tự xóa ZIP lịch sử hoặc ghi đè config cục bộ của extension đã cài.
- Model loader không tự thay weights thiếu bằng model khác. `/models/evaluate` chỉ xét model đã cài và không báo accuracy giả lập. Profile mặc định `pal`; `compat` chỉ giữ tên CLI, không bật lại tính năng đã gỡ.
- PATCH create chỉ thêm các BBox đã preview. Shape/attributes hiện có, tracks và tags không được đưa vào request thay thế toàn job. Kiểm trạng thái chưa lưu, snapshot/version và thay đổi đồng thời; đọc lại để kiểm dữ liệu. Undo giữ qua tải lại trang trong session storage và chỉ xóa ID do lần thêm đó tạo ra, có kiểm version.

## Đã gỡ

Face landmarks/pose/segmentation, SAM3–Colab/critic API, Cohere, Hub/mascot, Road guidance, camera 3D/LiDAR, auto-update/autostart và mining policy legacy đã được gỡ khỏi runtime và widget. API thuộc phạm vi này trả `410 FEATURE_REMOVED`, không âm thầm chuyển sang chế độ khác.

Gỡ các module/CLI train-calibrate-evaluate chỉ phục vụ face/pose, worker SAM3 local, công cụ kiểm panel/LiDAR cũ, Hub HTML, mascot assets và bảy script vá widget/popup theo phiên bản. Test chỉ phục vụ tính năng đã bỏ được gỡ cùng chức năng; các test dataset/export, No-GT, matcher và leakage vẫn giữ. Xem [danh sách tệp](removed_application_files.json), [thay đổi phạm vi test](test_scope_changes.json) và [tệp Git đã xóa](verification.json). Source cũ khôi phục được từ commit gốc.

Một số source/notebook nghiên cứu lịch sử vẫn được giữ vì benchmark hoặc hồ sơ tái lập còn tham chiếu, gồm SAM3 critic core. Chúng không được nạp vào runtime hiện tại. Không xóa `AutoCvat.py`, `nodes/Inference.py`, `nodes/AnnotMaker.py`, `elements/Element.py` vì đường BBox/export còn caller. Không đổi đường dẫn/pin/hash guard T-13/T-14 để làm loader vượt kiểm tra.

## Bằng chứng kiểm tra

| Kiểm tra | Kết quả quan sát |
| --- | --- |
| Pytest của phạm vi BBox/QA/core/contract | **93 passed, 31 subtests passed**, 0 lỗi; [JUnit](pytest-results.xml) |
| Browser/extension/CVAT mô phỏng | `node tests/contract/bbox_widget.cjs` đạt: khởi tạo widget, HTTPS proxy, preview không ghi, cancel, chặn trạng thái chưa lưu, chặn snapshot cũ, PATCH create, bảo toàn dữ liệu, reload/undo và chặn undo khi có thay đổi đồng thời |
| Bảng S2 | Đọc 20 fixture `not_run`, quality null hiển thị “—”; không tính hoặc bịa score |
| Server chạy tiến trình thật | `/health` HTTP 200, profile pal, model cache rỗng; không khởi chạy worker/model; đã dừng tiến trình thử. [Kết quả](server_smoke.json) |
| API đã gỡ | Cả 29 path OpenAPI bị loại đều trả 410; [OpenAPI hiện tại](openapi_after.json) |
| Syntax và phụ thuộc runtime | 146 file Python compile được; không còn tham chiếu `_autocvat` đến symbol đã mất; Node syntax đạt |
| Build | Source/snippet/hai bundle/userscript/assets/ZIP/version đạt parity; build lặp cho ZIP giống byte; config portable rỗng và config cài đặt được giữ |
| Version bump | Kiểm trong checkout tạm: đổi source version, build tất cả đầu ra, giữ archive cũ; VERSION repo thật vẫn 2.22.0 |
| Fixture S1–S4 | Validator đạt: 20 ảnh, 48 tệp; toàn bộ đủ điều kiện vào Git; No-GT, join/hash/embedding/split/formula/state được kiểm |
| Dữ liệu/baseline | **101 hash** của data/weights/artifacts/releases và core nghiên cứu cần giữ không đổi; mọi file untracked có trước vẫn tồn tại |
| Tài liệu/diff | Release README và `git diff --check` đạt |

Lệnh pytest đã chạy:

```powershell
python -m pytest tests/contract tests/test_pal_data_contract.py tests/test_t09_api.py tests/test_t09_rules.py tests/test_label_critic_and_temporal.py tests/test_embedding_slice_and_mining.py test_data_contract.py test_qa_audit.py test_universal_autoqc.py test_golden_dataset.py tests/test_targets.py -q --tb=short -p no:cacheprovider --junitxml=reports/refactor/pytest-results.xml
```

Trước khi gỡ tính năng, giai đoạn di chuyển tương thích đã đối chiếu cùng 39 ca trước/sau: đều 31 đạt, 8 lỗi có sẵn liên quan đầu vào/môi trường Hub/R2; lỗi mới về `server.__file__` đã sửa trước khi chốt. Hai báo cáo [baseline](baseline_regression.json) và [sau di chuyển](compat_stage_regression.json) chỉ chứng minh giai đoạn đó, không phải hợp đồng của UI/API đã thu gọn sau yêu cầu bổ sung. Các test nghiên cứu còn cần BDD/weights thật chưa được tuyên bố xanh.

## Giới hạn và phần chưa triển khai

Chưa inference bằng weights BDD thật, chưa nghiệm thu roundtrip trên CVAT thật, chưa cài sạch environment và chưa chạy CI trên GitHub. Ruff không có sẵn trong environment local; kiểm syntax đã chạy, cấu hình Ruff vẫn nằm trong CI.

Trình duyệt công cụ chặn mở URL `file://`, nên không hoàn tất kiểm trực quan bằng browser; không thử đi vòng qua chặn này. Có [trang preview cục bộ](widget_preview.html) để người dùng mở, với health giả lập và không có CVAT write.

Thuật toán PAL mới (CLC/LIUS/GUIDE), vòng active learning và model quality/effort đã hiệu chỉnh **chưa được thêm**. Phần đã có là hợp đồng/fixture/validator và viewer S2; score nhập từ file không được tự gắn vào prediction đang chạy. Các chỉ số mock/fixture và health không chứng minh accuracy hoặc kết quả nghiên cứu.

Hướng dẫn tiếp tục sửa code: [bản đồ module](../../docs/architecture/Code_Map.md), [runbook](../../docs/runbooks/Develop_and_Verify.md). Trạng thái từng mục của kế hoạch ở [bảng hành động](../plans/AutoCVAT_Refactor_File_Actions.csv).

## Dọn phần còn sót theo yêu cầu bổ sung

Kiểm tra/sửa nền tảng tiếp theo để triển khai bản kế hoạch PAL: [báo cáo readiness ngày 08/12](PAL_Readiness_20261208.md). Kết quả 93 test ở bảng trên là giai đoạn refactor ban đầu; kết quả kiểm tra rộng và các lỗi xử lý đã sửa tiếp được ghi trong báo cáo mới.

Đã xóa 6 file: hai công cụ kiểm camera/manual-review của widget cũ, script đồng bộ Colab, script thử face mesh và hai bản `content_loader.js` không còn được manifest sử dụng. Đã bỏ 3 thư mục widget rỗng và 13 thư mục cache Python (79 file bytecode). `web_client/README_BROWSER.md` được thay nội dung cũ bằng liên kết đến runbook hiện tại.

Đã build lại extension/ZIP, xác minh loader cũ không còn trong gói, chạy lại 2 test build và mô phỏng widget BBox đều đạt. Đối chiếu 101 hash bảo vệ vẫn không đổi. Chi tiết ở [nhật ký dọn phần còn lại](remaining_cleanup_20261208.json). Cache có thể tự sinh lại khi chạy Python.

## Gom file gốc và dọn phạm vi kế hoạch — 08/12/2026

Theo yêu cầu bổ sung của người dùng: gom file lẻ, bỏ kế hoạch/code cũ không phù hợp bản PAL đã chốt, giữ nguyên giao diện. Số file ở gốc giảm từ **31 xuống 11**; di chuyển 20 file và cập nhật import, đường dẫn BAT/VBS/protocol, CI, builder và tài liệu hiện hành. Đợt gom file không đổi version ứng dụng.

### File đã chuyển

| Trước | Sau |
| --- | --- |
| `AutoCvat.py` | `tools/cli/auto_cvat.py` |
| `profile_cpu.py` | `tools/m31_t07/profile_cpu.py` |
| `config.yaml` | `configs/auto_cvat.yaml` |
| `VERSIONING_RULES.md` | `docs/runbooks/Versioning.md` |
| `Install_AutoCVAT.bat` | `tools/windows/Install_AutoCVAT.bat` |
| `Check_And_Repair_AutoCVAT.bat` | `tools/windows/Check_And_Repair_AutoCVAT.bat` |
| `Start_AutoCVAT_Silent.vbs` | `tools/windows/Start_AutoCVAT_Silent.vbs` |
| `AutoCVAT_Extension.zip` | `releases/AutoCVAT_Extension.zip` |
| `perf_cpu.csv` | `reports/m31_t07/root_snapshot/perf_cpu.csv` |
| `smoke_log.txt` | `reports/m31_t07/root_snapshot/smoke_log.txt` |
| `test_data_contract.py` | `tests/test_data_contract.py` |
| `test_golden_dataset.py` | `tests/test_golden_dataset.py` |
| `test_qa_audit.py` | `tests/test_qa_audit.py` |
| `test_universal_autoqc.py` | `tests/test_universal_autoqc.py` |
| `test_v2_features.py` | `tests/test_v2_features.py` |
| `requirements-runtime.txt` | `requirements/runtime.txt` |
| `requirements-pal-contract.txt` | `requirements/pal-contract.txt` |
| `requirements-pal.txt` | `requirements/pal.txt` |
| `requirements-t09.txt` | `requirements/t09.txt` |
| `requirements-t13.txt` | `requirements/t13.txt` |

Profiler không còn tự sao chép CSV/log ra gốc. ZIP phiên bản mới do bump_version tạo nằm trong releases/; ZIP lịch sử đã có được giữ nguyên. Đường cài extension AutoCVAT_Extension/ không đổi. Protocol autocvat:// đang trỏ vào chính checkout này đã được đổi sang VBS mới; không sửa đăng ký của checkout khác.

### File đã xóa

| File | Lý do |
| --- | --- |
| `reports/plans/M31_Ke_Hoach_Moi_v2.24_Draft.md` | Bản nháp cũ, thay bằng kế hoạch PAL đã chốt. |
| `reports/plans/M31_Ke_Hoach_Moi_v2.25_Draft.md` | Bản nháp cũ, thay bằng kế hoạch PAL đã chốt. |
| `odcspandera(docs)/plan_job33_realistic_evaluation_and_visual_charts.md` | Kế hoạch Job 33 cũ, không phải thí nghiệm PAL hiện tại. |
| `odcspandera(docs)/plan_modern_tooling_integration_and_evaluation.md` | Kế hoạch governance/tooling mở rộng ngoài phạm vi PAL hiện tại. |
| `tools/enable_autostart.bat` | Tính năng autostart đã gỡ khỏi phạm vi ứng dụng. |
| `tools/disable_autostart.bat` | Script autostart cũ, không còn caller trong tool. |
| `tools/upload_day09_to_cvat.py` | Upload lab Day 09, độc lập kế hoạch PAL và không có caller. |
| `scratch/benchmark_live_experiment.py` | Benchmark DMS v2.12, dùng face weights và công sửa thủ công cũ. |
| `scratch/plot_academic_figures.py` | Vẽ kết quả benchmark DMS cũ vào đường dẫn máy cá nhân. |
| `scratch/inspect_shapes.py` | Debug ảnh đường dẫn cá nhân đã hết vai trò. |
| `scratch/inspect_van_overlap.py` | Debug mapping/overlap ảnh cá nhân cũ. |
| `scratch/test_hybrid_debug.py` | Debug hybrid API/ảnh cá nhân cũ. |
| `scratch/test_labels_parse.py` | Debug dựa trên checkout cá nhân cũ, đã có contract test thay thế. |

Hai draft v2.24/v2.25 trước đó chỉ có ở máy, chưa commit. Không xóa bản kế hoạch PAL đã chốt, fixture S1–S4 hay chứng cứ/baseline nghiên cứu. Giữ tools/run_mining_retrain_benchmark.py và notebook SAM3 vì mục 3.2 của kế hoạch còn chỉ định tái sử dụng; giữ matcher, estimator và các source bị pin. Việc giữ khung cũ không chứng minh nó đã đáp ứng vòng AL Random/Entropy/PAL mới.

### Kiểm chứng

- Bộ offline hiện hành: **119 passed, 31 subtests passed**.
- Nhóm profiler T-07 sau đổi đường dẫn: **6 passed**. Lần chạy sandbox đầu bị quyền thư mục tạm Windows; chạy lại riêng với quyền cần thiết và thư mục tạm riêng đã đạt. Không đổi test để né lỗi.
- Ruff E9/F63/F7/F82 cho các Python đổi/chuyển: đạt.
- Builder --check, release docs --check, Node BBox/CVAT contracts và CLI --help: đạt.
- 41 file nguồn/phân phối giao diện không có thay đổi Git; canonical widget hash giữ nguyên 6555df0505279b78024b3e7c885c17464f87785aa3a3d280797b6dd14f94ad37. Không chỉnh widget, popup, HTML/CSS hay luồng CVAT.
- 134 file baseline/data/fixture được đối chiếu SHA-256 trước/sau, không thay đổi; ZIP chuyển vị trí giữ nguyên byte.
- 6 file requirements và toàn bộ include -r trỏ tới file tồn tại; không thực hiện cài lại environment.
- Không chạy installer, không thay dữ liệu/GT/weights và không chạy lại AL/inference/live CVAT trong đợt gom file.

## Dọn weights face/DMS không còn dùng — 08/12/2026

Theo yêu cầu xóa phần dữ liệu/tài nguyên cũ không cần thiết, đã kiểm tra tham chiếu trong source/config/script/test và xóa đúng 3 tài nguyên face không còn caller thực thi. Tham chiếu còn lại chỉ nằm trong tài liệu và inventory lịch sử; giữ các chứng cứ đó nguyên trạng.

| File đã xóa | Byte | SHA-256 trước khi xóa |
| --- | --- | --- |
| `weights/face_landmark_calibration.json` | 1452 | `d2e12fff3fef087de1bc2969249c9635654b3852f592ed4cd380ca356bc94d59` |
| `weights/face_landmarker.task` | 3758596 | `64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff` |
| `weights/haarcascade_frontalface_default.xml` | 930127 | `0f7d4527844eb514d4a4948e822da90fbb16a34a0bbbbc6adc6498747a5aafb0` |

Tổng dung lượng giải phóng: 4,690,175 byte. Giữ thư mục weights/ để đặt detector PAL sau này; không xóa manifest/split registry, dữ liệu/GT, artifact T-13/T-14, bản kế hoạch PAL hay file giao diện.

Kiểm chứng sau khi xóa: 19 test API/phạm vi BBox đạt; 131 file baseline/data/fixture còn lại giữ nguyên SHA-256; giao diện không có thay đổi Git; git diff --check đạt.
