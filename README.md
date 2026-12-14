---
title: AutoCVAT Studio
emoji: 🥚
colorFrom: yellow
colorTo: blue
sdk: gradio
sdk_version: 5.20.0
python_version: "3.12"
app_file: app.py
pinned: false
---

# AutoCVAT Studio · M31 × PAL

<!-- autocvat-release:start -->
**Phiên bản hiện tại** `v2.23.2` · **Gói tải từ Actions** `AutoCVAT_Extension_v2.23.2.zip`
<!-- autocvat-release:end -->

**Team A-005 · Crack The Egg** xây dựng AutoCVAT Studio để kiểm tra và duyệt nhãn hộp giới hạn trước khi gửi sang CVAT. Người dùng chọn bộ demo hoặc nhập ảnh và nhãn, chấm bằng PAL5, xem gợi ý sửa từng box, lưu bản nháp và xác nhận đích gửi. Kho mã cũng chứa extension Chrome cho CVAT, cùng mã và tài liệu nghiên cứu **M31 × PAL** cho chọn ảnh active learning và ước lượng công sửa.

## Hồ sơ dự án

| Hạng mục | Tài liệu |
| --- | --- |
| Mã nguồn chính | Nhánh `main`; các điểm vào và hướng dẫn chạy ở bên dưới |
| Sơ đồ kiến trúc | [Cấu trúc hệ thống và luồng xử lý](docs/architecture/Architecture.md) |
| Đặc tả và thiết kế | [Yêu cầu, trạng thái dữ liệu, phân quyền và quy tắc xử lý](docs/specification/Studio_Specification.md) |
| Tài liệu kiểm thử | [Ma trận kiểm thử, bằng chứng và kịch bản nghiệm thu](docs/testing/Studio_Test_Plan.md) |
| Nhật ký tuần | [Mốc triển khai và commit đối chiếu](docs/project/Weekly_Logs.md) |

## Các phần của sản phẩm

| Phần | Chức năng |
| --- | --- |
| Trang giới thiệu `/home` | Tổng quan M31 × PAL, QR, sơ đồ và hướng dẫn |
| Studio `/studio` | Chọn dữ liệu → Nhập dữ liệu → Đánh giá & duyệt → Gửi sang CVAT; báo cáo và lịch sử chấm |
| Quản trị `/admin` | Tài khoản và quyền truy cập, nhật ký, hàng đợi, phản hồi, cấu hình và sao lưu |
| Extension Chrome | Công cụ BBox trong CVAT, giao tiếp với backend cục bộ |
| M31 × PAL | Hợp đồng S1–S4, chia tập chống rò rỉ và công cụ thử nghiệm offline |

[Mở AutoCVAT Studio trên Hugging Face](https://basduy05-autocvat-cracktheegg.hf.space/studio)

- [Kế hoạch PAL và phân công đã chốt](reports/plans/Ke_Hoach_Cai_Thien_v2.23_PAL_Chot_Phan_Cong.md)
- [Hợp đồng S1–S4 và 20 ảnh giả lập](docs/m31/PAL_Data_Contract_v1.md)
- [Bản đồ code](docs/architecture/Code_Map.md) · [Hướng dẫn chạy/build/test](docs/runbooks/Develop_and_Verify.md)
- [Những gì đã sắp xếp, gỡ và kiểm tra](reports/refactor/IMPLEMENTATION.md)

## Cấu trúc kho mã

- `autocvat/`: FastAPI, dịch vụ Studio, CVAT, chấm điểm và lưu trữ. `app.py` là điểm vào trên Space.
- `web_client/ace_app/`: giao diện Studio; `web_client/landing/`: trang giới thiệu và quản trị.
- `web_client/src/` và `extension/`: nguồn widget và extension. `m31_core/`, `m31/` và `tools/`: mã nghiên cứu, hợp đồng và công cụ chạy.
- `tools/windows/`: cài đặt, kiểm tra môi trường và launcher ẩn; file mở server vẫn ở gốc.
- `tools/cli/auto_cvat.py`: CLI xuất annotation cũ; cấu hình ở `configs/auto_cvat.yaml`.
- `requirements/`: runtime, PAL và dependency nghiên cứu; `pip install -r requirements.txt` vẫn dùng được.
- `tests/`: toàn bộ test; `releases/AutoCVAT_Extension.zip`: ZIP hiện tại.
- `reports/plans/Ke_Hoach_Cai_Thien_v2.23_PAL_Chot_Phan_Cong.md`: kế hoạch đang áp dụng.

Quy ước version ở [docs/runbooks/Versioning.md](docs/runbooks/Versioning.md). Hướng dẫn đổi lệnh cũ nằm trong [runbook](docs/runbooks/Develop_and_Verify.md#đường-dẫn-sau-khi-gom-file-gốc).

## Chạy tool

### Bạn cùng nhóm pull về và bật web trên Windows

Yêu cầu Python 3.12 hoặc 3.13 và quyền đọc repo này trên GitHub.

```powershell
git pull --ff-only origin main
powershell -NoProfile -ExecutionPolicy Bypass -File tools/windows/Setup_ACE_Web.ps1
.\.venv-ace\Scripts\python.exe tools/start_ace_web.py
```

Mở **http://127.0.0.1:5001/m31/ace/app**. Bộ cài tạo `.venv-ace`, cài PyTorch CPU,
dependency và tải gói model/runtime đúng phiên bản từ GitHub Releases (có kiểm SHA-256).
Không cần npm, extension hay CVAT để upload ảnh/XML và đánh giá trên web.
Nếu chưa tải được gói trong repo private, xem [hướng dẫn cài local](docs/runbooks/ACE_Local_Cho_Ban_Cung_Nhom.md).
Không ghi đè model/cấu hình khác đã có trên máy bạn.

Trên Windows, dùng [Start_Qwen_Local.bat](Start_Qwen_Local.bat) để chạy thử Qwen3-VL 4B qua Ollama. PAL5 vẫn được chọn sẵn. Xem [hướng dẫn thử một ảnh và mở lại nháp](docs/runbooks/ACE_Studio_Localhost.md). Cùng tài liệu có cách đặt khóa và chấm bằng Qwen3.8-Flash qua OpenRouter hoặc QwenCloud, có thể phát sinh phí.

Bản web localhost (upload ảnh/annotation → chấm → duyệt → xác nhận gửi CVAT):

```powershell
python tools/start_ace_web.py
```

Mở **http://127.0.0.1:5001/m31/ace/app**. Xem [hướng dẫn ACE Studio](docs/runbooks/ACE_Studio_Localhost.md).
Người mới hoặc chuẩn bị thuyết trình: [bộ hướng dẫn, kịch bản demo và use case](docs/runbooks/ace_studio/README.md).
Web dùng cổng 5001 riêng; extension vẫn dùng server cổng 5000 như bên dưới.

Trong environment Python của dự án:

```powershell
python server.py --host 127.0.0.1 --port 5000
```

Mở `http://127.0.0.1:5000/health` để kiểm tra. Profile mặc định là `pal`. BAT/VBS hiện có, `-d`, `--reload`, `--restart` và `import server` được giữ. `--profile compat` chỉ là tên tương thích CLI, không bật lại chức năng đã gỡ.

Extension cài từ thư mục `AutoCVAT_Extension/`. Sau khi sửa/build, vào `chrome://extensions` bấm Reload, rồi tải lại trang CVAT. Trên Job CVAT: nạp Job/nhãn, chọn model BBox đã cài và frame, chạy detector, kiểm tra preview rồi xác nhận. Thiếu weights sẽ báo lỗi; không tự thay bằng model khác.

Tool chỉ PATCH thêm BBox mới, giữ annotation/tracks/tags có sẵn. Luồng ghi yêu cầu xác minh được trạng thái lưu của CVAT; nếu không, chỉ preview. Trang tải lại sau khi ghi, và thông tin hoàn tác được giữ trong phiên trình duyệt. Đây là hành vi đã kiểm bằng mock; vẫn cần nghiệm thu trên CVAT thật trước khi dùng job quan trọng.

## PAL hiện có gì

Có schema/validator S1–S4, 20 ảnh giả lập và bảng đọc `assessments.jsonl` (S2). Widget hiển thị các trường difficulty, novelty, relevance, pal_score, quality_score, expected_fp, priority và effort đúng như file cung cấp. Không thay giá trị thiếu bằng 0, không coi fixture là số liệu thực nghiệm, không gán score nhập từ file cho prediction vừa chạy.

Web hiện có upload ảnh/annotation, chấm PAL5 theo ảnh và nhãn, công sửa trước lọc,
duyệt Full/Hybrid/Manual, xem vùng nghi thiếu và gửi bản nháp đã xác nhận sang CVAT.
CLC và các module nghiên cứu cũ được giữ trong code; giao diện hiện chỉ hiện PAL5.
Điểm đối chiếu là mức đồng thuận với model, không phải accuracy; công sửa/ngưỡng
chưa được coi là phép đo đã kiểm chứng. Xem [checklist web](docs/runbooks/ACE_Web_Extension_Checklist.md).

Đã gỡ khỏi ứng dụng: face landmarks/pose/segmentation, SAM3–Colab, Cohere, Hub/mascot, Road guidance, camera 3D/LiDAR, auto-update/autostart và mining policy legacy. API cũ thuộc nhóm này trả `410 FEATURE_REMOVED`. Dữ liệu, GT, weights, artifacts và releases được giữ; một số source/notebook nghiên cứu lịch sử còn lại để tái lập baseline, không được nạp vào runtime.

## Sửa nguồn và build

Backend ở `autocvat/`. Nguồn widget ở `web_client/src/`, thứ tự ghép trong `web_client/sources.json`. `extension/` là nguồn popup/manifest/bridge/assets.

```powershell
python tools/propagate_bundle.py
python tools/propagate_bundle.py --check
python tools/release_docs.py --check
node --check web_client/devtools_snippet.js
```

Không chỉnh tay các bundle hoặc phần thân userscript. Builder sinh snippet, hai bundle extension, userscript và ZIP cùng một nguồn, giữ header và config cục bộ của bản đã cài. ZIP portable không đóng gói config cục bộ. `tools/sync_and_clean.py` gọi cùng builder và không tự xóa file. Chỉ chạy `python tools/bump_version.py patch -m "..."` khi phát hành; lệnh giữ ZIP lịch sử.

## Kiểm tra

```powershell
python -m pytest tests/contract tests/test_pal_data_contract.py -q -p no:cacheprovider
node tests/contract/bbox_widget.cjs
```

Danh sách đầy đủ các kiểm tra đã chạy nằm trong [báo cáo triển khai](reports/refactor/IMPLEMENTATION.md). Các kiểm tra nghiên cứu cần dữ liệu/weights thật phải chạy riêng; không sửa hash guard để vượt lỗi thiếu artifact.

Trước khi thay đổi cấu hình lưu trữ hoặc dựng lại Space, xem [runbook sao lưu](docs/runbooks/AutoCVAT_Backup.md). Model, dữ liệu thật, ZIP sao lưu và cấu hình bí mật được cấp theo môi trường triển khai.
