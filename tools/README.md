# Công cụ theo nhóm

| Nhóm | Entrypoint |
| --- | --- |
| Build extension/widget | `tools/build/extension.py` (triển khai); `tools/propagate_bundle.py` (CLI giữ tương thích) |
| Đồng bộ tên CLI cũ | `tools/sync_and_clean.py` (không tự dọn/xóa) |
| Version / tài liệu / ZIP | `tools/bump_version.py`, `tools/release_docs.py` |
| PAL S1–S4 | `tools/validate_pal_contract.py`, `tools/create_pal_fixture.py` |
| Nghiên cứu và đánh giá đã chốt | `tools/m31_t13/`, `tools/m31_t14/`, `scripts/` — giữ đường dẫn bị pin |
| Nghiệm thu giao diện BBox | `tests/contract/bbox_widget.cjs` |

Không di chuyển CLI PAL đang giao việc hoặc source nghiên cứu đóng băng chỉ để gom đủ thư mục. Quy trình và nguồn cần sửa ở [runbook](../docs/runbooks/Develop_and_Verify.md).
