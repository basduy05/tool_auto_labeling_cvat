# Công cụ theo nhóm

P2: chuyển BDD 2018 ZIP → YOLO bằng `tools/bdd_to_yolo.py`; xem [hướng dẫn và ảnh kiểm tra](../docs/runbooks/P2_BDD_to_YOLO.md). Công cụ chuẩn bị nhãn, chưa chia tập AL hay chạy train.

P2 train/AL: `tools/pal_al_loop.py` nhận gói P4, chọn tập đầu, prepare/train và chọn vòng tiếp theo bằng Random/Entropy hoặc kết quả PAL gốc của P3. [Lệnh bàn giao/chạy GPU](../docs/runbooks/P2_Train_and_Handoff.md), [yêu cầu gửi Hùng](../docs/runbooks/P4_To_P2_Request.md). Chưa có job AL thực tế.

| Nhóm | Entrypoint |
| --- | --- |
| Build extension/widget | `tools/build/extension.py` (triển khai); `tools/propagate_bundle.py` (CLI giữ tương thích) |
| Đồng bộ tên CLI cũ | `tools/sync_and_clean.py` (không tự dọn/xóa) |
| Version / tài liệu / ZIP | `tools/bump_version.py`, `tools/release_docs.py` |
| PAL S1–S4 | `tools/validate_pal_contract.py`, `tools/create_pal_fixture.py` |
| Nghiên cứu và đánh giá đã chốt | `tools/m31_t13/`, `tools/m31_t14/`, `scripts/` — giữ đường dẫn bị pin |
| Nghiệm thu giao diện BBox | `tests/contract/bbox_widget.cjs` |

Không di chuyển CLI PAL đang giao việc hoặc source nghiên cứu đóng băng chỉ để gom đủ thư mục. Quy trình và nguồn cần sửa ở [runbook](../docs/runbooks/Develop_and_Verify.md).
