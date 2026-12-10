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
