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
