# Demo & M1 Submission Record (T-12)

- **Mục tiêu gửi M1:** Trước `15:15 04/12/2026` (cách giờ demo `21:15` $\ge 6$ giờ).
- **Timestamp gửi M1 thực tế:** `[ĐIỀN KHI GỬI M1]`
- **Commit/nhánh bản demo:** `feat/m31-r2`
- **Detector bản demo:** `weights/bdd10_best.pt` (`sha256: 47a879aff374b22093da1744812f15b8b586e3b15b7a9b52a099f4c7d1e43ac0`, 10 lớp BDD10)
- **Tập 30 ảnh demo (`docs/m31/demo/`):** 23 ảnh `MetaTrain` + 7 ảnh `Tune` (10 easy, 10 medium, 10 hard), 0 ảnh thuộc `Calib`/`Test`/`Pilot`. Tổng 391 box, CPU median `144 ms`, p95 `211 ms`.

## Checklist chuẩn bị demo `21:15 04/12/2026`

- [x] Chạy lại 30 ảnh demo bằng detector đã khóa `weights/bdd10_best.pt` (`tools/build_m31_demo.py --check --split ...` PASS)
- [x] Kiểm tra bundle extension `tools/propagate_bundle.py --check` & `tools/check_m31_panel.py` PASS
- [x] Chuẩn bị sẵn `overlays/` và `cvat_prelabels.xml` cho đường dự phòng batch
- [ ] Khởi động `python server.py --restart` và chạy thử 1 lượt trên CVAT task test (Preview → bỏ box sai → Apply → chỉnh 1 box → Undo M31 → Export XML)
- [ ] Quay video dự phòng trước 17:00 và ghi rõ `ngày quay / commit` vào đây trước khi trình chiếu nếu dùng video

## Khoảng còn thiếu chuyển sang chặng R2 (10/12)

1. Triển khai & chọn lọc CPU Estimator (T-13) trên `MetaTrain`/`Tune` (kèm Track B Flip-TTA ablation).
2. Tính Split Conformal `q` trên `Calib` (`n_cal=300`) và khóa `policy.json` trên `Tune` (T-14).
3. Đồng bộ logger widget đủ 5 mốc thời gian (`import_ms`, `annotate_ms`, `export_ms`, `qc_ms`, `rework_ms`) và đóng gói Release Candidate (T-15).
