# ACE Studio — bộ hướng dẫn và demo

Biên soạn ngày **11/12/2026**, đối chiếu giao diện và backend trong checkout hiện tại.
Tài liệu dành cho **web ACE Studio** tại `http://127.0.0.1:5001/m31/ace/app`.
Các thay đổi local chưa chắc đã có trên `main`; khi chuyển máy, dùng cùng bản code và runtime trước khi luyện demo.

| Bạn cần làm gì? | Mở tài liệu |
|---|---|
| Lần đầu dùng tool, chưa biết bắt đầu từ đâu | [Hướng dẫn người mới](Huong_dan_nguoi_moi.md) |
| Thuyết trình hoặc quay video sản phẩm | [Kịch bản demo và lời dẫn](Kich_ban_demo.md) |
| Phân chia chức năng, xây bài test hoặc mô tả nghiệp vụ | [Các use case](Use_cases.md) |
| Cài lần đầu trên máy bạn cùng nhóm | [Cài ACE web trên Windows](../ACE_Local_Cho_Ban_Cung_Nhom.md) |
| Nghiệm thu chi tiết chức năng web | [Checklist web](../ACE_Web_Extension_Checklist.md) |

Luồng sử dụng chính:

```mermaid
flowchart LR
  A[Ảnh và annotation] --> B[PAL5 đối chiếu]
  P[Ảnh chưa có nhãn] --> Y[YOLO11s tạo nhãn]
  Y --> B
  B --> C[Xem điểm và công sửa]
  C --> D[Duyệt nháp Full / Hybrid / Manual]
  D --> E[Lưu nháp]
  E --> F[Kiểm tra bản gửi và xác nhận]
  F --> G[CVAT Local hoặc Online]
```

Ba điều cần nói đúng khi giới thiệu:

1. PAL5 đưa ra điểm đối chiếu và gợi ý; người dùng quyết định nhãn cuối cùng.
2. Công sửa là số thao tác ước lượng trên nhãn gốc, chưa phải số phút hoặc công đã đo thực tế.
3. Lưu nháp chưa gửi CVAT. Chỉ bước xác nhận gửi mới tạo Task/thêm annotation.

## Bộ dữ liệu luyện demo trên máy hiện tại

Thư mục: `data/local/ace_studio_demo_20261211/`.

- Upload ô **Image**: `images.zip`.
- Upload ô **Annotation**: `annotations.xml`.
- Có **5 ảnh, 58 box nguồn**, lấy một phần từ ảnh/XML đã có trên máy; không thêm lỗi nhân tạo hoặc sửa nhãn nguồn.
- `manifest.json` ghi nguồn, hash và kết quả chấm đã quan sát để chọn tình huống trình diễn.
- Không chứa GT riêng, model, token hoặc kết quả được gán sẵn làm điểm đầu vào. Tool vẫn phải chấm khi bạn yêu cầu.
- Đây là dữ liệu minh họa thao tác, không phải bộ kiểm chứng độ chính xác hay bằng chứng ảnh độc lập với train.

Gói chuyển cho nhóm được chuẩn bị tại `scratch/ACE_Studio_Demo_Kit_20261211.zip`,
gồm các tài liệu này và bộ dữ liệu nhỏ. Giải nén rồi chọn riêng `data/images.zip`
và `data/annotations.xml`; không upload cả gói tài liệu vào tool.

Ảnh và gói ZIP được giữ local, không tự đưa lên GitHub. Quyền sử dụng ảnh theo
`BDD100K_DATA_LICENSE.rst` kèm bộ dữ liệu.
