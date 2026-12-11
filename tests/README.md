# Chạy kiểm tra

Luồng hiện tại mặc định CLC, đối chiếu model là tùy chọn: [hướng dẫn và điều kiện chấm](../docs/runbooks/ACE_CLC_va_Doi_Chieu.md).

Nghiệm thu extension trên CVAT thật: [kịch bản v2.23.0](../docs/testing/Kich_ban_nghiem_thu_v2.23.0.md)
và [mẫu báo cáo chưa chạy](../docs/testing/Mau_bao_cao_v2.23.0.md).

P2 BDD → YOLO: `python -m pytest tests/test_bdd_to_yolo.py -q -p no:cacheprovider`. Test dùng ZIP tổng hợp, không tải dữ liệu thật; xem [runbook P2](../docs/runbooks/P2_BDD_to_YOLO.md).

P2 bàn giao/AL/train: `python -m pytest tests/test_p2_al.py -q -p no:cacheprovider`. Chỉ kiểm dữ liệu tổng hợp và lời gọi train mock; không chạy GPU, không sinh mAP thực nghiệm.

`contract/` chứa kiểm tra mới cho API/profile/build và các ca JavaScript mô phỏng bảo toàn annotation. `fixtures/pal_v223/` là 20 ảnh giả lập và S1–S4; không phải số liệu thực nghiệm.

```powershell
python -m pytest tests/contract tests/test_pal_data_contract.py -q -p no:cacheprovider
node tests/contract/bbox_widget.cjs
```

Các test BBox/QA/core đã được gom vào `tests/`; CI dùng đường dẫn mới. Test chỉ phục vụ face/pose/segmentation, SAM3/Cohere/Hub được gỡ cùng chức năng; phần kiểm dataset/export, No-GT, matcher và leakage vẫn giữ. Không tự bỏ qua lỗi bằng marker. `test_v2_features.py` cần server thật (`integration`, `model`). Các test R2/benchmark cần BDD, weights hoặc release manifest tương ứng; đọc phần đầu từng test trước khi chạy. Các test mock không chứng minh độ chính xác model hoặc bảo toàn trên live CVAT.

Chi tiết môi trường, build và nghiệm thu ở [runbook](../docs/runbooks/Develop_and_Verify.md).
# XML không confidence và hai vai trò model

Xem [hướng dẫn và checklist](../docs/runbooks/ACE_XML_khong_confidence_va_YOLO11s.md).
`test_annotation_classes.py`, `test_prelabel_roles.py` và
`contract/annotation_classes_widget.cjs` kiểm tra bằng dữ liệu/model giả,
không train, không đọc GT khi chấm và không ghi CVAT thật.

Web localhost: [ACE Studio](../docs/runbooks/ACE_Studio_Localhost.md).
`test_web_review_approval.py` xác minh bản nháp chưa duyệt/chấm lại/thay đổi không
được ghi CVAT; `browser/ace_studio_e2e.cjs` kiểm giao diện bằng Chrome headless,
chỉ mock phần chuyển nhãn CVAT.

Đối chiếu extension/web: `test_ace_web_parity.py` kiểm tra nguồn CVAT chỉ đọc,
XML thay thế, cô lập pipeline, tổng công sửa và quy tắc xuất nháp đã duyệt.
`browser/ace_studio_parity.cjs` kiểm tra mức công sửa, lọc/sắp xếp, xuất nhãn,
reset nháp và đổi pipeline. Chạy sau `browser/ace_studio_e2e.cjs` để có fixture.
Checklist cho đội test: [ACE web](../docs/runbooks/ACE_Web_Extension_Checklist.md).

`test_ace_suggestions.py` kiểm tra đồng ý gợi ý PAL5, giữ nguyên ảnh đã duyệt,
snapshot cũ, box chưa rõ và trường hợp lưu một phần. `test_cvat_transfer_review.py`
kiểm tra bỏ qua box đã có, frame/name/dimension mapping, candidate id trùng giữa
ảnh, Requests API mới và đối soát hoàn tác. Tất cả CVAT access trong test đều giả lập.
`browser/ace_review_suggestions.cjs` dùng fixture local hai ảnh/XML và PAL5 thật;
phần gửi CVAT được chặn bằng mock, không gọi hoặc ghi Job CVAT thật.

`test_cvat_connection.py` kiểm tra Token/Bearer, nhận diện chỉ qua GET, token sai,
read-only PAT, organization, lỗi API và không lộ token. `browser/ace_cvat_destinations.cjs`
chạy sau `ace_review_suggestions.cjs`: Local tạo Task, Online gửi Job, đổi máy chủ,
ghi chú lỗi, vô hiệu bản gửi khi đổi token, không lưu token và guard hoàn tác khác đích.
Các đích CVAT trong những test này đều giả lập.

Sau khi ghép giao diện main có đăng nhập, browser test dùng tài khoản tổng hợp
trên server riêng, không sửa tài khoản hoặc leaderboard của server người dùng:
chạy `python tests/browser/_studio_fixture_server.py` ở terminal thứ nhất; ở
PowerShell thứ hai đặt `$env:ACE_WEB_URL='http://127.0.0.1:5002'` và
`$env:ACE_STUDIO_FIXTURE_LOGIN='1'`, rồi chạy các script browser như trên.
`ace_main_integration.cjs` kiểm tra shell mới, guard đăng nhập, hủy/đồng ý dialog
bất đồng bộ và telemetry chỉ ghi thành công cho kết quả hoàn thành. State của
server kiểm thử nằm riêng ở `scratch/studio_integration_fixture_state/`.

`browser/ace_save_missing.cjs` phát lại lỗi thêm vùng nghi thiếu trên bản sao
dataset local (không chấm lại model, không ghi CVAT). Chạy PowerShell với fixture
có ảnh `6d971d30-a7b342ee` và kết quả PAL5: đặt
`$env:ACE_SAVE_FIXTURE_DATASET='ds_...'` rồi `node tests/browser/ace_save_missing.cjs`.
Kiểm tra Manual chỉ thêm vùng đã chọn, ghi chú cạnh nút lưu, box chưa duyệt vẫn bị
chặn, lỗi API có thể thử lại, lưu/ảnh tiếp và khôi phục lựa chọn sau tải lại.
