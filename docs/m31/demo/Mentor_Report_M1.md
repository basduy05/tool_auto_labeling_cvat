# Báo cáo M1 · M31 × AutoCVAT

> **BẢN NHÁP 03/12/2026. Duy duyệt và gửi trước 15:15 ngày 04/12. Xóa khung này trước khi gửi.**
>
> Các dòng T-02, T-03, T-05, T-07, T-09 lấy từ file trên `main` tại `dbdbfb6`, không chạy lại. Chủ task xem lại giúp.

## Tóm tắt

Nhóm đã có bảng M31 trong widget AutoCVAT và bộ 30 ảnh demo chạy bằng detector thật. Dữ liệu, detector, evaluator và luật định tuyến đã có trên `main`. Đường đi trọn vẹn từ ảnh đến CVAT **chưa được chứng minh**, nên trạng thái tích hợp là `integration_pending`. MVP dùng luật, **chưa cần estimator học máy**. Estimator thuộc chặng R2 (T-13, bắt đầu 04/12).

## Trạng thái

| Hạng mục | Trạng thái | Bằng chứng hoặc phần còn thiếu |
|---|---|---|
| Baseline AutoCVAT 2.16.0 (T-01) | Xong | 15/15 test lõi đạt ngày 01/12, theo ghi nhận trong kế hoạch |
| Widget M31 (T-06) | Xong phần code, chờ kiểm chứng | Test tự động đạt trên CVAT giả lập. Widget gọi trực tiếp `server.py` thật ở cổng 5000 và đọc đúng phản hồi với 1 ảnh. Chưa áp dụng/hoàn tác trên CVAT thật |
| Bộ demo 30 ảnh (T-08) | Xong, chưa chạy trên máy trình bày | `demo_manifest.jsonl`, 30/30 ảnh đúng hash, không ảnh nào thuộc Test hoặc Pilot |
| Dữ liệu và split (T-02) | Có trên `main`, trạng thái `exploratory` | `data/split_registry.json`: 2.000 ảnh phát triển và 30 ảnh Pilot |
| Khóa detector (T-03) | Đã khóa | `bdd10_best.pt` (`47a879aff374…`), xem `reports/m31_t03/selection.json` |
| Vá evaluator, `m31_core` (T-05) | Có trên `main` | Endpoint `/m31/audit`, `tests/test_m31_t05.py` |
| Luật B0/B1 và router (T-09) | Có trên `main`, ngưỡng còn là bản nháp | `configs/rules_v1.json`, log 29 test đạt trong `reports/m31_t09/` |
| Profiler CPU (T-07) | Có trên `main` | `reports/m31_t07/` |
| Targets (T-04) | Đã đẩy lên nhánh, chưa merge | `per/phammanhhung/t-04` |
| Round-trip CVAT (T-10), nghiệm thu MVP (T-11) | Chưa bắt đầu | Điều kiện để tuyên bố đã tích hợp CVAT |

## Lỗi và điểm chưa đạt

- **Evaluator cũ báo điểm sai:** nhãn thật là người, model đoán là ô tô ở cùng vị trí, kết quả vẫn ra F1 100%. T-05 đã vá. Không dùng số F1/mAP tính trước bản vá.
- **Demo chưa dùng detector đã khóa:** box demo do `yolo11m` bản COCO tạo, không phải `bdd10_best.pt`.
- **Ngưỡng của luật chưa hiệu chuẩn:** điểm là heuristic, không phải xác suất.

## Số liệu

| Số liệu | Giá trị | Loại |
|---|---|---|
| Ảnh demo | 30 (dễ 10, vừa 10, khó 10) | Đếm thật. Mức khó chia theo luật |
| Box do `yolo11m` trả về, confidence từ 0.25, 7 lớp | 362 | Đo thật |
| Thời gian xử lý một ảnh trên CPU | trung vị 317 ms, n = 30, một máy | Đo thật, gồm đọc ảnh. Không thay số đo T-07 |
| Quality score, effort, route trong demo | xem từng frame | **Minh họa** |
| Detector đã khóa, AP50 đủ 10 lớp trên 200 ảnh Tune | 54,00% | Đo thật bởi T-03, không phải kết quả trên Test |
| Detector đã khóa, thời gian suy luận một ảnh trên CPU | trung vị 89,6 ms, p95 122,0 ms, n = 100 | Đo thật bởi T-07, batch 1, ảnh 640 |
| Thời gian tiết kiệm cho người gán nhãn | chưa có | Chờ Pilot 09/12 |

## Việc tiếp theo

1. Áp dụng và hoàn tác trên một job CVAT thử nghiệm, rồi đối chiếu XML (T-06, T-10).
2. Nghiệm thu MVP và quyết định Go/No-Go (T-11).
3. Demo lúc 21:15 ngày 04/12. Nếu CVAT chưa sẵn sàng thì trình bày bản batch và nói rõ điều đó.
