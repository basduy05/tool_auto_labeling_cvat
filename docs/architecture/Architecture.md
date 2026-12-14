# Kiến trúc AutoCVAT Studio

**Team A-005 · Crack The Egg** — 13/12/2026

## Thành phần và ranh giới lưu trữ

```mermaid
flowchart LR
    U["Người dùng trên trình duyệt"]
    EX["Extension Chrome trong CVAT"]
    CV["Máy chủ CVAT"]
    subgraph APP["AutoCVAT · localhost hoặc Hugging Face Space"]
        WEB["Trang giới thiệu /home<br/>Studio /studio · Quản trị /admin"]
        API["FastAPI · API Studio, Auth và Admin"]
        DS["Quản lý dữ liệu, nhãn gốc và bản nháp"]
        Q["Hàng đợi chấm điểm"]
        SCORE["PAL5 · Đối chiếu ảnh và nhãn"]
        TX["Lập kế hoạch gửi · Ghi và đối soát CVAT"]
        OPS["Nhật ký, phản hồi, tình trạng hệ thống và ZIP"]
    end
    FILES["Ổ đĩa hoặc volume Studio<br/>Ảnh, nhãn, kết quả, bản nháp"]
    DB["Kho trạng thái chính<br/>Turso, Upstash hoặc tệp cục bộ"]
    BACKUP["Upstash<br/>Bản sao định kỳ khi Turso là kho chính"]

    U --> WEB --> API
    EX --> API
    EX --> CV
    API --> DS
    API --> Q --> SCORE
    SCORE --> DS
    API --> TX --> CV
    TX --> DS
    DS <--> FILES
    API --> OPS
    Q <--> DB
    OPS <--> DB
    OPS --> FILES
    OPS --> BACKUP
```

| Thành phần | Nguồn và trách nhiệm |
| --- | --- |
| Web | [Studio](../../web_client/ace_app/index.html), [trang giới thiệu/quản trị](../../web_client/landing/templates) và [tài nguyên dùng chung](../../web_client/landing/static). Web quản lý bước hiện tại, hiển thị ảnh gốc trong khung duyệt và truy vấn tiến độ hàng đợi. |
| API | [FastAPI](../../autocvat/api/app.py) với các route [Studio](../../autocvat/api/routes/ace_app.py), [ACE](../../autocvat/api/routes/ace_review.py) và [Landing/Auth/Admin](../../autocvat/api/routes/landing.py). [app.py](../../app.py) khởi chạy ứng dụng trên Space. |
| Hàng đợi và chấm | [scoring_queue.py](../../autocvat/services/scoring_queue.py) xử lý yêu cầu và cập nhật tiến độ theo ảnh. [ace_dataset.py](../../autocvat/services/ace_dataset.py), [ace_pipeline.py](../../autocvat/services/ace_pipeline.py) và [annotation_reference.py](../../autocvat/services/annotation_reference.py) quản lý ảnh, phiên chấm và đối chiếu model. |
| Bản nháp và CVAT | [annotation_draft.py](../../autocvat/services/annotation_draft.py) quản lý lựa chọn/sửa box. [cvat_apply.py](../../autocvat/services/cvat_apply.py) lập kế hoạch, ghi CVAT sau xác nhận và đối soát các thay đổi. |
| Vận hành | [landing_core.py](../../autocvat/services/landing_core.py) và [visit_context.py](../../autocvat/services/visit_context.py) giữ trạng thái tài khoản và phiên. [service_health.py](../../autocvat/services/service_health.py), [system_data.py](../../autocvat/services/system_data.py) và [archive_jobs.py](../../autocvat/services/archive_jobs.py) phục vụ kiểm tra và sao lưu. |
| Extension | [extension](../../extension) và [mã widget](../../web_client/src) là nguồn build; extension được cài riêng vào Chrome. |

## Luồng chấm và gửi nhãn

```mermaid
sequenceDiagram
    actor R as Người duyệt
    participant W as Studio
    participant A as API
    participant Q as Hàng đợi / PAL5
    participant C as CVAT
    R->>W: Chọn bộ dữ liệu hoặc xác nhận nhập
    W->>A: Mở bộ đã có hoặc lưu bộ mới
    R->>W: Chọn phạm vi chấm
    W->>A: Yêu cầu chấm
    A->>Q: Đưa vào hàng
    loop Xử lý từng ảnh
        Q->>A: Ghi trạng thái, thời gian, kết quả hoặc lỗi
        W->>A: Đọc tiến độ
    end
    R->>W: Duyệt box, chọn tuyến và lưu nháp
    W->>A: Lưu phiên bản nháp đã duyệt
    R->>W: Chọn đích và kiểm tra kế hoạch
    W->>A: Kiểm tra nội dung gửi và đích CVAT
    R->>W: Xác nhận ghi
    W->>A: Thực hiện kế hoạch
    A->>C: Ghi nhãn và đọc lại để đối soát
    A-->>W: Trả trạng thái và nhật ký chuyển nhãn
```

## Đường nghiên cứu M31 × PAL

Hợp đồng S1–S4 giữ riêng prediction, điểm PAL, phân tập và embedding. P1 sinh prediction và embedding, P2 chạy các vòng chọn ảnh, P3 tính điểm, P4 khóa phân tập và chuẩn bị đánh giá công sửa, P5 kiểm tra hợp đồng và đánh giá offline. Tài liệu đi kèm mô tả ID ổn định, hash model, thứ tự embedding và ranh giới dữ liệu nhãn chuẩn. Điểm PAL cho chọn ảnh và điểm đối chiếu PAL5 trong Studio phục vụ hai quyết định khác nhau. [Hợp đồng S1–S4](../m31/PAL_Data_Contract_v1.md)

## Triển khai và lưu trữ

Turso là kho trạng thái chính khi có cấu hình. Nếu thiếu Turso, ứng dụng dùng Upstash khi có cấu hình tương ứng, sau đó dùng tệp cục bộ. Ảnh, nhãn và nháp cần volume bền vững hoặc bản sao ZIP để giữ qua lần dựng lại. Trường hợp Turso và Upstash cùng được cấu hình, ứng dụng tạo bản sao định kỳ khoảng hai giờ khi tiến trình hoạt động. Hạn mức, quy trình nhập ZIP và yêu cầu đối với volume nằm trong [runbook sao lưu](../runbooks/AutoCVAT_Backup.md).

## Bộ chấm tùy chọn trong Studio

Giao diện chỉ cho chọn PAL5 (mặc định) và `openrouter_38_flash_alibaba`. Các profile Qwen khác còn ở máy chủ để đọc kết quả cũ. Với Qwen3-VL, backend dùng nhãn tải lên hoặc bản gốc YOLO11s đã lưu. Mặc định chỉ Qwen đề xuất vật thể thiếu dựa trên ảnh, nhãn và hướng dẫn, không quét thêm bằng detector, kể cả khi Qwen lỗi. Riêng `local_4b_tiles` dùng YOLO11s tìm vùng và Qwen gọi tên từng ô cắt. Studio đối chiếu mã phiên, người dùng, ảnh và phiên bản đầu vào trước khi lưu. Mỗi phiên Qwen có thư mục riêng dưới `vlm/` trong vùng dữ liệu của dataset. Bản nháp và bản gửi CVAT gắn với `result_id`. Khi chưa đủ bằng chứng, người dùng quyết định từng box. Không suy ra yêu cầu xóa từ lỗi model.

Qwen3.8-Flash chạy qua OpenRouter (`openrouter_38_flash`) hoặc QwenCloud (`qwencloud_38_flash`). `vlm_client.CLOUD` ánh xạ tên nhà cung cấp tới module của nó. `vlm_cloud` giữ phần chung gồm sổ ngân sách, chống gửi trùng, gửi đúng một lần và đọc phản hồi. `vlm_openrouter` và `vlm_qwencloud` khai báo địa chỉ, khóa, cách dựng yêu cầu, chi phí và ý nghĩa lỗi. Riêng `vlm_openrouter` kiểm tra endpoint trên danh sách công khai trước khi ảnh rời máy. Profile `openrouter_38_flash` bắt buộc Zero Data Retention. `openrouter_38_flash_alibaba` không có cam kết này và giao diện nói rõ. `vlm_dense` giữ prompt và bước kiểm tra phản hồi. Nhà cung cấp cloud luôn cần xác nhận theo lượt và không đi qua đường Ollama. Để thêm nhà cung cấp, viết module có cùng các hàm, đăng ký vào `CLOUD`, thêm profile, thêm tên vào `CLOUD_SCORERS` và một lựa chọn trong `#scoring-method` của Studio. `ScoringQueue.token_usage` cộng token theo lượt từ nhật ký hàng đợi cho trang Cấu hình của Quản trị.

Trình khởi động Windows chỉ bật Ollama trên loopback. Không nạp Qwen khi chọn PAL5. Xem [hướng dẫn local](../runbooks/ACE_Studio_Localhost.md).
