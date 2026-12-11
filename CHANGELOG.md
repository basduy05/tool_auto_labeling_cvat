# Changelog - AutoCVAT Assistant

Tất cả những thay đổi quan trọng của dự án **AutoCVAT Assistant** sẽ được ghi chép lại tại tài liệu này.
Định dạng dựa trên [Keep a Changelog](https://keepachangelog.com/vi/1.0.0/) và tuân thủ [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---




## [2.23.2] - 2026-12-10

### Cải Tiến / Sửa Lỗi
- Add confidence-free PAL5 annotation audit, public YOLO11s prelabel and class warning exports
- Add ACE Studio localhost web with separate image/annotation upload, review drafts,
  CVAT transfer verification and exports; add Windows setup and verified runtime installer.

## [2.23.1] - 2026-12-10

### Cải Tiến / Sửa Lỗi
- Restore CLC as default annotation scorer; keep reference assessment as explicit experimental option

## [2.23.0] - 2026-12-10

### Cải Tiến / Sửa Lỗi
- Unified CVAT/XML annotation review, before-filter effort estimates, missing-region preview and resizable extension

## [Unreleased]

### Thêm mới
- Tab **M31** trong widget với 3 chế độ Manual / Base / M31. Bảng score, effort, route và QC đọc từ `/m31/audit`, cache hoặc fixture. Phải xem trước mới áp dụng được. Chỉ tạo shape mới, và hoàn tác chỉ xóa shape M31 còn nguyên. Có log phiên Pilot (`docs/m31/`).

### Sửa lỗi
- `tools/propagate_bundle.py` bỏ sót `AutoCVAT_Extension/bundle.js` và `AutoCVAT_Extension.zip`. Nay cập nhật cả 4 bundle và so SHA-256 sau khi chép.

## [2.22.0] - 2026-12-06

### Thêm mới
- Gộp nút **Xem trước Overlay** và **Ẩn overlay** thành 1 nút toggle gọn trong thanh 3 nút (`Xem trước / Ẩn overlay`, `Áp dụng vào CVAT`, `Hoàn tác M31`) và bổ sung đầy đủ biểu tượng SVG cho toàn bộ các nút bấm trong tab M31.
- Hỗ trợ hiển thị chuẩn **Bảng Markdown GFM** (`<table>`, căn lề, kẻ ngang, khối code) trong phần giải thích & chat Cohere AI trên cả CVAT Widget và M31 Control Hub (`/hub`).
- Bổ sung bộ tài liệu kiến trúc chuẩn `v2.22.0`: Báo cáo kiến trúc chuyên sâu (`reports/M31_Architecture_Deep_Dive_Report_v2.22.md`), Slide HTML tương tác 14 trang (`m31/M31_Architecture_Presentation_v2.22.html`) và Kịch bản thuyết trình chi tiết (`m31/M31_Architecture_Presentation_Script_v2.22.md`).

### Sửa lỗi
- Sửa triệt để lỗi Preview Overlay lúc ẩn lúc hiện do `renderAuditBeacon()` tự ghi đè overlay sau mỗi chu kỳ 1 giây (bổ sung quản lý trạng thái `overlayMode` và `userHidOverlayFrame`).

## [2.21.2] - 2026-12-05

### Cải tiến
- Thay mascot bằng GIF động gốc do người dùng cung cấp (Pikachu, Snorlax, Kirby, Nyan Cat).

## [2.21.1] - 2026-12-05

### Cải tiến / Sửa lỗi
- Mascot thông báo báo cáo hiển thị thuần ảnh GIF động nền trong suốt ở góc dưới trái, bỏ toàn bộ viền, nền trắng, bóng đổ, khung chữ và animation giả; tự động phát `.gif` thật (`GET /m31/assets/mascots` và `GET /m31/assets/mascot/{name}`).

## [2.21.0] - 2026-12-05

### Thêm mới
- Tích hợp 5 pixel mascot (`nyan_rainbow.png`, `pikachu.png`, `snorlax.png`, `kirby.png`, `nyan.png`) cố định góc dưới trái, xoay ngẫu nhiên sau mỗi lượt truy vấn và chỉ tắt khi bấm nút `x`.
- `tools/propagate_bundle.py` đồng bộ thêm `manifest.json` vào `AutoCVAT_Extension.zip` và cảnh báo nếu `VERSION` lệch `APP_VERSION` / `manifest.json`.

### Cải tiến / Sửa lỗi
- Sửa cơ chế rê chuột xem thông tin lỗi bbox trên canvas CVAT bằng capture-phase `document` `pointermove`/`mousemove` + DOM hit-test `cvat_canvas_shape_<id>`, đồng bộ tự động khi chuyển frame và debounce ẩn 90ms.
- Tinh chỉnh sóng loading 3D trong frame thành lưới ô vuông đồng kích thước dịu mắt.

## [2.20.0] - 2026-12-05

### Thêm mới
- Viền loading ngoài frame mô phỏng hiệu ứng phát sáng bo tròn kiểu Apple Intelligence.
- Banner **Báo cáo Tổng hợp M31** hiển thị xuyên suốt 3 subtab M31.

### Sửa lỗi
- Sửa lỗi đọc sai khóa `p_tp` thay vì `p_tp_or_score` trong `m31_core/batch_audit.py` và `server.py`, giúp **Category Score** tính điểm thực tế theo từng lớp nhãn thay vì kẹt ở `50.0 · WARNING`.

## [2.19.0] - 2026-12-05

### Thêm mới
- Tích hợp Cohere multi-pass reasoning (`command-a-reasoning-08-2025`, fallback `command-a-03-2025`) qua `/m31/dataset/{batch_id}/explain_full` và `/m31/dataset/{batch_id}/explain_pass`, hỗ trợ 2 chế độ Chi tiết / Ngắn gọn và hiển thị tiến trình Chain-of-Thought theo thời gian thực.
- Hỗ trợ Horizontal-Flip TTA (`flip_boxes_horizontal`, `merge_flip_tta_detections`) và endpoint kiểm định trực quan `/m31/job/verify_frame_visual`.

### Sửa lỗi
- Chuẩn hóa ontology giao thông Việt Nam (`VIETNAM_CVAT_ONTOLOGY_ALIASES`) và tách cảnh báo thiếu `confidence` ở mức frame khỏi lỗi box thực sự trong `_frame_box_details`, loại bỏ tình trạng gắn nhầm `Problem` lên các box đúng.

## [2.18.0] - 2026-12-05

### Thêm mới
- M31 hỗ trợ dùng GPU Colab chung của nhóm hoặc kết nối GPU Colab cá nhân.
- Notebook kiểm tra phiên bản Worker trước khi chạy và có thể tải bản đã phát hành từ GitHub.
- AutoCVAT Server hỗ trợ chế độ chạy nền `-d` trên Windows và ghi nhật ký vào `scratch/autocvat_server.log`.

### Sửa lỗi
- Worker dùng cổng khả dụng khi chạy lại và kiểm tra trạng thái FastAPI trước khi mở tunnel.
- Hub ưu tiên liên kết notebook đã lưu hoặc bản notebook GitHub đã xác minh.
- Các lệnh Git do server gọi chạy ẩn để tránh làm nháy cửa sổ trên Windows.

## [2.16.0] - 2026-11-26

### Cải Tiến / Sửa Lỗi
- Thêm chiếu cuboid 3D lên ảnh camera, tự chuyển camera và review bằng tay xuất báo cáo plain text

## [2.15.1] - 2026-11-20

- Tách thao tác nạp lại extension cục bộ khỏi thao tác kéo bản mới từ GitHub.

## [2.15.0] - 2026-11-20

### Thêm mới

- Vẽ vạch theo điểm mốc trong ảnh, duyệt từng vạch và tạo polygon vùng xe chạy giữa hai vạch kề nhau.
- Mở, sửa và xác nhận tag ảnh độc lập với nhận diện hình. Đối chiếu thêm nội dung ảnh Road v1.0 khi CVAT trả tên frame chung.

## [2.14.3] - 2026-11-20

### Sửa lỗi

- Giữ riêng các polyline vạch sơn chạm nhau trong mask và giảm điểm thừa dọc theo vạch.
- Phân biệt bóng đèn đang sáng với vỏ màu và phản xạ. Gợi ý hướng đèn từ dấu hiệu trên bóng và vỏ.

## [2.14.2] - 2026-11-20

### Sửa lỗi

- Đối chiếu bốn tag theo bảng 28 ảnh Road v1.0 Ngày 11 và hiển thị chênh lệch với giá trị đã lưu.
- Giữ tâm vệt sơn, chiều gần xe ra xa và quy tắc vị trí lane cho camera fisheye phía sau.
- Kết hợp nhận diện đèn và biển ở nhiều độ phân giải, giữ hình chữ nhật độc lập với thuộc tính loại đèn.

## [2.14.1] - 2026-11-20

### Sửa lỗi

- Tách vùng xe chạy thành polygon theo từng làn và gợi ý thuộc tính vạch làn từ hình học và màu sơn.
- Đọc tag hiện có, gợi ý tag từ tên frame và lưu thay đổi vào đúng tag CVAT.
- Sửa lỗi logger của updater và dùng Git fast-forward để giữ an toàn cho thay đổi cục bộ.

## [2.14.0] - 2026-11-20

### Thêm mới

- Tự nhận diện schema cảnh đường bộ trong CVAT. Tạo đề xuất polyline, polygon và khung chữ nhật, cho phép chỉnh thuộc tính và chọn tag theo từng frame.

## [2.13.3] - 2026-11-20

### Sửa lỗi

- Tự chọn mô hình phân vùng cho nhãn Polygon và Mask, đồng bộ lựa chọn tác vụ với mô hình và giữ đường viền hợp lệ khi lưu vào CVAT.
- Khôi phục Handjet và Manrope có dấu tiếng Việt bằng font đóng gói cục bộ.





























## [2.11.0] - 2026-11-18

### Cải Tiến / Sửa Lỗi
- Cập nhật phiên bản và cải thiện hiệu năng hệ thống.

## [2.10.1] - 2026-11-18

### Cải Tiến / Sửa Lỗi
- Cập nhật phiên bản và cải thiện hiệu năng hệ thống.

## [2.10.0] - 2026-11-18

### Cải Tiến / Sửa Lỗi
- Cập nhật phiên bản và cải thiện hiệu năng hệ thống.

## [2.9.8] - 2026-11-18

### Cải Tiến / Sửa Lỗi
- Cập nhật phiên bản và cải thiện hiệu năng hệ thống.

## [2.9.7] - 2026-11-18

### Tăng Tốc Độ Đột Phá & Huấn Luyện Thật (Real Training)
- **Cơ chế Early-Exit Short-Circuit (Tăng tốc 52x)**:
  - Tối ưu hóa `FaceLandmarkDetector.extract_landmarks` trong `server.py`: Tầng 1 (Full-frame) khi phát hiện khuôn mặt hợp lệ sẽ trả kết quả ngay lập tức mà không chạy tiếp các tầng Haar, 4-tiling, CLAHE và YOLO Pose.
  - Đo đạc thực tế: Thời gian quét giảm từ **10.081ms xuống còn 194.4ms / frame** trên CPU!
  - Khử hoàn toàn tình trạng bắt nhầm ảo ảnh trên gương chiếu hậu ở trần xe.
- **Huấn Luyện Thật (Fine-Tuning) Dữ Liệu Thực Nghiệm In-Cabin DMS**:
  - Trích xuất dữ liệu thực nghiệm chuẩn từ CVAT exports của học viên (`NguyenBaDuy_persons.zip`, `NguyenBaDuy_bonus_persons.zip`, `NguyenBaDuy_faces.zip`).
  - Xây dựng pipeline [train_empirical_pose.py](file:///c:/Users/basduy05/Downloads/VINAI/autotools/AutoCVAT/tools/train_empirical_pose.py) huấn luyện thành công mô hình **`yolo11_face_dms.pt`** và xuất bản tối ưu **`yolo11_face_dms.onnx`**.
  - Kết quả kiểm định thực nghiệm: **mAP50 (Pose) đạt 64.93%**, mAP50-95 đạt 33.99%, tốc độ suy luận 30.6ms trên CPU.
- **Tích Hợp Production Model**:
  - Đăng ký `yolo11_face_dms.pt` trong `MODEL_PROFILES`, tự động ưu tiên cho bài toán Pose/Khuôn mặt in-cabin.
  - Bổ sung tùy chọn `YOLO11 Face DMS (Fine-tuned In-Cabin Pose - Khuyên dùng)` trên giao diện widget UI.

## [2.9.6] - 2026-11-18

### Cải Tiến / Sửa Lỗi
- fix(v2.9.6): fix button lockup on empty detections and add multi-tier face detection

## [2.9.5] - 2026-11-18

### Cải Tiến / Sửa Lỗi
- ui(v2.9.5): remove redundant minimize button from header

## [2.9.4] - 2026-11-17

### Cải Tiến / Sửa Lỗi
- fix(v2.9.4): fix IndexError in FaceCalibration and auto-routing for face landmarks

## [2.9.3] - 2026-11-17

### Cải Tiến / Sửa Lỗi
- fix(v2.9.3): filter mirror false faces, deduplicate points/boxes, and add DMS training pipeline

## [2.9.2] - 2026-11-17

### Cải Tiến / Sửa Lỗi
- fix: resolve face skeleton elements outside flag and prioritize face landmark labels

## [2.9.1] - 2026-11-17

### Cải Tiến / Sửa Lỗi
- fix: resolve CVAT API 400 invalid length for shape type 'skeleton' error in formatCvatShape

## [2.9.0] - 2026-11-17

### Cải Tiến / Sửa Lỗi
- feat(v2.9.0): Tích hợp MediaPipe Face Landmarks & Calibration, bổ sung cơ chế phân loại lỗi thông minh, nút Thử lại (Retry) và nút Sao chép báo cáo lỗi 1 chạm

## [2.8.13] - 2026-11-17

### Cải Tiến / Sửa Lỗi
- Tự động hóa toàn diện cài đặt máy mới (winget Python, PyTorch CPU nhẹ, MediaPipe an toàn) và tối ưu cập nhật

## [2.8.11] - 2026-11-17

### Cải Tiến / Sửa Lỗi
- Tích hợp Live Dynamic Loader Bridge cho Extension: tự động nạp mã nguồn Live trực tiếp từ AI Server (`127.0.0.1:5000/widget.js`) qua Background Proxy, loại bỏ triệt để tình trạng dính cache bundle cũ sau khi bấm Cập nhật tự động.
- Chuẩn hóa 100% biểu tượng vector SVG, triệt tiêu toàn bộ emoji (`🚀`, `⏹`, `🛑`, `⚙️`, `⚡`, `🔄`, `⏳`) khi cập nhật động trạng thái các nút bấm trong tab Cấu hình.
- Loại bỏ hộp thoại `alert()` chặn luồng, thay bằng thông báo tiến trình và đếm ngược tự động tải lại giao diện sau 2.5s khi cập nhật thành công.
- Tự động đồng bộ hóa `web_client/devtools_snippet.js` sang `bundle.js`, `autocvat_widget.user.js` và đóng gói zip trong `tools/sync_and_clean.py`.
- Đồng bộ hiển thị huy hiệu version động trên thanh Header (`v2.8.11`) gắn kết với `APP_VERSION` và dữ liệu từ backend AI server.
- Loại bỏ hoàn toàn tệp nén phiên bản rút gọn (`AutoCVAT_Extension_v2.8.zip`), chỉ duy nhất phát hành tệp zip đầy đủ phiên bản chuẩn (`AutoCVAT_Extension_v2.8.11.zip`).

## [2.8.10] - 2026-11-17

### Cải Tiến / Sửa Lỗi
- Pack full version zip AutoCVAT_Extension_v2.8.10.zip and self-bootstrapping installer

## [2.8.10] - 2026-11-17

### Cải Tiến / Sửa Lỗi
- Auto-updater in settings tab, temp folder cleanup, automated update notification triggers

## [2.8.9] - 2026-11-17

### Cải Tiến / Sửa Lỗi
- Move version & CPU to header, remove footer, unify SVG icons in server manager, fix widget height to 510px based on settings tab, lift confidence value

## [2.8.8] - 2026-11-17

### Cải Tiến / Sửa Lỗi
- Fix Extension context invalidated error with lifecycle safety, self-cleanup, and smart fallback

## [2.8.7] - 2026-11-17

### Cải Tiến / Sửa Lỗi
- Add 1-click backend server launcher, fix badge count, increase labels tab height, full semver v2.8.7, conf slider right-aligned count

## [2.8.6] - 2026-11-17

### Cải Tiến / Sửa Lỗi
- Dropfield toggle on click 2, CVAT REST API frame retrieval, dynamic batch frame preset label, subtle font bolding

## [2.8.5] - 2026-11-17

### Cải Tiến / Sửa Lỗi
- Universal font enforcer, Handjet w:800-900 & Manrope w:600-800 bold typography, Handjet #ID cells

## [2.8.4] - 2026-11-17

### Cải Tiến / Sửa Lỗi
- Apply Handjet & Manrope fonts, custom review checkbox, reactive conf slider, CVAT batch frame range, compact badge

## [2.8.3] - 2026-11-17

### Cải Tiến / Sửa Lỗi
- Apply VT323 & Readex Pro Google Fonts, unify 100% of dropdown fields with Neo-Brutalist popovers

## [2.8.2] - 2026-11-17

### Cải Tiến / Sửa Lỗi
- Custom Neo-Brutalist dropdown popover, V/X checkboxes, 530px panel width, nowrap column headers

## [2.8.1] - 2026-11-17

### Cải Tiến / Sửa Lỗi
- Fix skeleton points 400 error, restore label auto-rendering, remove v2.7 text, and clean Vietnamese fonts

## [2.8.0] - 2026-11-17

### Cải Tiến / Sửa Lỗi
- Test versioning system verification

## [2.8.0] - 2026-11-17

### Thêm Mới (Added)
- **Hỗ trợ Khung xương người Skeleton Pose (VF17)**: Tích hợp mô hình `yolo11n-pose.pt` trích xuất 17 khớp xương người theo cấu trúc `elements: [...]` chuẩn của CVAT.
- **Hỗ trợ 7 vùng giải phẫu khuôn mặt (Face Landmarks)**: Tích hợp MediaPipe FaceMesh nhận diện `longmaytrai`, `longmayphai`, `songmui`, `mattrai`, `matphai`, `moingoai`, `moitrong` và `face`.
- **Hỗ trợ tên miền CVAT tùy biến & Online**: Hỗ trợ đầy đủ `https://cvat.edufun.ai/tasks/359/jobs/1407` và các hệ thống CVAT Online chạy HTTPS.
- **Cột Tham Chiếu Nhãn Model (Model Label Mapping)**: Thêm menu chọn tham chiếu trực tiếp giữa nhãn CVAT và danh mục model (Detection, Pose VF17, Face Landmarks, hoặc Bỏ qua), tự động lưu vào `localStorage`.
- **Đọc chính xác Thuộc tính từ CVAT**: Trích xuất chi tiết `spec_id`, `input_type`, `values`, `default_value` từ API thay vì hiển thị giá trị mặc định.
- **Kéo thả khi thu nhỏ (Badge Draggable)**: Nút huy hiệu góc màn hình có thể kéo thả tự do khắp màn hình với cơ chế phân biệt thông minh giữa click và drag.
- **Bộ nhận diện Team A-005 Crack The Egg**: Logo vector quả trứng pixel xanh nứt vỏ kèm ngôi sao vàng, búa thợ rèn và tia sét từ hình ảnh nguyên bản 100%.

### Cải Tiến (Changed)
- **Thiết kế Neo-Brutalist & Technical Blueprint**: Viền đen đậm `2.5px`, đổ bóng góc cứng `3px - 6px #000`, họa tiết lưới vi điểm (micro-dot grid) và bảng màu an toàn lao động (`#fbbf24`, `#2563eb`).
- **Font chữ Việt hóa Be Vietnam Pro**: Nhúng Google Font `Be Vietnam Pro` hiển thị hoàn hảo dấu tiếng Việt, chống gãy dòng tab (`white-space: nowrap !important`).
- **Thanh cuộn siêu mảnh (Custom Slim Scrollbar)**: Thay thế thanh cuộn mặc định bằng thanh cuộn $4.5\text{px}$ bo góc nhẹ.
- **Bố cục Header/Footer**: Chuyển nhãn `v2.8` từ header xuống góc dưới bên trái của footer.

### Sửa Lỗi (Fixed)
- Sửa lỗi Chrome Extension Manifest V3 không nạp được `bundle.js` trên trang HTTPS: chuyển cơ chế tiêm tự động qua `content_bridge.js` (world: `ISOLATED`).
- Sửa lỗi mixed content khi CVAT Online gọi backend server local thông qua Extension Background Proxy.
- Sửa lỗi nhảy dòng tiêu đề nhãn `NHÃN ( 10 )` trên thanh navigation.

---

## [2.7.0] - 2026-11-16
- Tích hợp mô hình VinAI Vehicle chuyên sâu xe cộ giao thông Việt Nam.
- Hệ thống thử nghiệm và so sánh A/B giữa 2 model trên frame hiện tại.
- Bổ sung cửa sổ xem trước (Preview Modal) và SVG Overlay bám dính thời gian thực.
- Cơ chế đồng bộ RAM in-memory tức thì không cần F5 trình duyệt.
