# Quy Tắc Cập Nhật & Quản Lý Phiên Bản (Versioning Rules)
## Dự Án: AutoCVAT Assistant (Team A-005)

> Cập nhật sau refactor PAL/BBox (08/12/2026): nguồn widget là `web_client/src/`; builder chung ở `tools/build/extension.py`. `bump_version.py` sửa source rồi build, không sửa `server.py` và không xóa ZIP lịch sử. Luồng hiện tại được mô tả ở [runbook](docs/runbooks/Develop_and_Verify.md); các mô tả thao tác nội bộ theo bản v2 cũ bên dưới chỉ còn là tham khảo lịch sử.

Tài liệu này quy định chuẩn mực quản lý phiên bản, quy trình nâng cấp và cơ chế đồng bộ tự động cho toàn bộ hệ thống **AutoCVAT Assistant** (gồm Backend API Server, Browser Extension, Tampermonkey Userscript và DevTools Snippet).

---

## 1. Chuẩn Đánh Số Phiên Bản (Semantic Versioning 2.0.0)

Dự án áp dụng quy ước [SemVer 2.0.0](https://semver.org/spec/v2.0.0.html) theo định dạng:

$$\mathbf{MAJOR.MINOR.PATCH}$$

Ví dụ: `2.8.0`, `2.8.1`, `2.9.0`, `3.0.0`.

### A. MAJOR (Phiên bản chính - $X.0.0$)
Tăng khi có **thay đổi đột phá, phá vỡ tính tương thích ngược (Breaking Changes)**:
- Thay đổi cấu trúc giao tiếp API giữa Client $\leftrightarrow$ Server không tương thích với bản cũ.
- Tái cấu trúc cơ sở dữ liệu hoặc hệ thống format dữ liệu của CVAT SDK.
- Nâng cấp phiên bản framework lớn (ví dụ chuyển từ Manifest V2 sang Manifest V3, nâng cấp phiên bản Python/PyTorch yêu cầu cài đặt lại môi trường).

### B. MINOR (Phiên bản phụ - $x.Y.0$)
Tăng khi có **tính năng mới (New Features) nhưng vẫn tương thích ngược**:
- Thêm mô hình AI mới (ví dụ: bổ sung Segment Anything, Depth Estimation, OCR,...).
- Thêm cơ chế gán nhãn mới (như thêm Skeleton Pose VF17, MediaPipe Face Landmarks).
- Hỗ trợ thêm nền tảng mới (ví dụ: hỗ trợ `cvat.edufun.ai`, CVAT v3.x).
- Thêm các tính năng phụ trợ lớn (chế độ So sánh A/B, Export dữ liệu,...).
- *Lưu ý: Khi tăng `MINOR`, giá trị `PATCH` sẽ tự động reset về `0`.*

### C. PATCH (Bản vá - $x.y.Z$)
Tăng khi có **sửa lỗi (Bug Fixes), cải thiện giao diện hoặc tối ưu hiệu năng**:
- Sửa lỗi font chữ, layout bị vỡ dòng, thanh cuộn, màu sắc giao diện.
- Tối ưu tốc độ xử lý ảnh, giảm độ trễ (latency) inference.
- Sửa lỗi không nhận diện nhãn trong một số trường hợp góc cạnh.
- Cập nhật tài liệu hướng dẫn hoặc sửa lỗi chính tả.

---

## 2. Bản Đồ Vị Trí Cần Đồng Bộ Phiên Bản

Khi nâng phiên bản, đồng bộ các vị trí sau:

| STT | Vị Trí / Tệp | Nội Dung Cập Nhật | Ghi Chú |
| :---: | :--- | :--- | :--- |
| **1** | `VERSION` | `X.Y.Z` (ví dụ `2.8.0`) | Tệp nguồn chuẩn (Single Source of Truth) |
| **2** | `server.py` | `version="X.Y.Z"` | Khai báo trong FastAPI app và endpoint `/health` |
| **3** | `extension/manifest.json` | `"version": "X.Y.Z"` | Khai báo phiên bản Chrome Extension |
| **4** | `extension/popup.html` | `<span class="badge-version">vX.Y</span>` | Huy hiệu phiên bản trong cửa sổ Popup |
| **5** | `web_client/devtools_snippet.js` | Header comment + nhãn footer `vX.Y` | Snippet chạy trực tiếp trong Console |
| **6** | `extension/bundle.js` | Tương tự snippet | Tệp bundle nạp tự động của Extension |
| **7** | `web_client/autocvat_widget.user.js` | `// @version X.Y.Z` | Header cấu hình của Tampermonkey |
| **8** | `AutoCVAT_Extension_vX.Y.Z.zip` | Đóng gói lại thư mục `extension/` | Tệp ZIP phân phối |
| **9** | `README.md` | Phiên bản hiện tại và tên gói tải | Đồng bộ từ `VERSION` |

---

## 3. Công Cụ Tự Động Hóa Nâng Phiên Bản (`bump_version.py`)

Để tránh việc cập nhật thủ công dễ dẫn đến sai sót hoặc quên đồng bộ giữa các tệp, dự án cung cấp script tự động:

```bash
# Nâng bản vá lỗi (2.8.0 -> 2.8.1)
python tools/bump_version.py patch -m "Sửa lỗi font chữ và thanh cuộn"

# Nâng phiên bản tính năng mới (2.8.0 -> 2.9.0)
python tools/bump_version.py minor -m "Thêm mô hình nhận diện biển số xe"

# Nâng phiên bản đột phá (2.8.0 -> 3.0.0)
python tools/bump_version.py major -m "Tái cấu trúc API Engine v3"

# Hoặc chỉ định phiên bản chính xác:
python tools/bump_version.py 2.8.5 -m "Bản vá đặc biệt"
```

### Công việc script tự động thực hiện trong 1 giây:
1. Đọc phiên bản hiện tại từ `VERSION`.
2. Tính toán phiên bản mới theo quy tắc SemVer (`patch`, `minor`, `major`).
3. Cập nhật `VERSION`, `server.py`, `manifest.json`, `popup.html`, `devtools_snippet.js`, `bundle.js`, `autocvat_widget.user.js`.
4. Ghi một mục mới vào `CHANGELOG.md` và đồng bộ khối phiên bản trong `README.md`.
5. Đồng bộ thư mục cài đặt `AutoCVAT_Extension/`, cập nhật ZIP cố định và tạo gói phân phối `AutoCVAT_Extension_vX.Y.Z.zip`.
6. Chạy kiểm tra cú pháp JavaScript (`node -c`) trên toàn bộ các tệp vừa cập nhật.

GitHub Actions kiểm tra README và các bản bundle trên pull request. Sau khi các kiểm tra đạt trên `main` hoặc trong lượt chạy thủ công, tải gói phân phối ở mục **Artifacts** của lượt chạy.

---

## 4. Quy Trình Phát Hành (Release Workflow 6 Bước)

Khi chuẩn bị phát hành phiên bản mới, thực hiện tuần tự theo quy trình sau:

```mermaid
flowchart LR
    A["1. Code & Test"] --> B["2. Bump Version"]
    B --> C["3. Update CHANGELOG"]
    C --> D["4. Test Suite Pass"]
    D --> E["5. Git Commit & Tag"]
    E --> F["6. Push Origin & Tags"]
```

### Chi tiết các bước thực hiện:

#### Bước 1: Hoàn thành tính năng và kiểm thử cục bộ
Kiểm tra đảm bảo mã nguồn hoạt động ổn định và vượt qua test:
```bash
python test_v28_features.py
```

#### Bước 2: Chạy lệnh nâng phiên bản tự động
```bash
python tools/bump_version.py patch -m "Mô tả ngắn gọn về bản cập nhật"
```

#### Bước 3: Kiểm tra tệp `CHANGELOG.md`
Mở `CHANGELOG.md`, bổ sung chi tiết các mục:
- `Thêm Mới (Added)`
- `Cải Tiến (Changed)`
- `Sửa Lỗi (Fixed)`

#### Bước 4: Kiểm tra tính toàn vẹn cú pháp
```bash
node -c web_client/devtools_snippet.js
node -c extension/bundle.js
```

#### Bước 5: Tạo Git Commit & Git Tag
Sử dụng chuẩn [Conventional Commits](https://www.conventionalcommits.org/):
```bash
git add .
git commit -m "release: bump version to v2.8.1"
git tag -a v2.8.1 -m "Release version 2.8.1"
```

#### Bước 6: Đẩy lên GitHub Remote
```bash
git push origin main
git push origin --tags
```

---

## 5. Quy Ước Thông Điệp Commit (Conventional Commits)

Mỗi commit cần có tiền tố rõ ràng để hỗ trợ việc tổng hợp `CHANGELOG.md` tự động:

- `feat:` Thêm tính năng mới (tương ứng với nâng `minor`).
- `fix:` Sửa lỗi (tương ứng với nâng `patch`).
- `docs:` Cập nhật tài liệu hướng dẫn.
- `style:` Thay đổi định dạng giao diện, CSS, font chữ (không đổi logic).
- `refactor:` Tái cấu trúc mã nguồn (không sửa lỗi, không thêm tính năng).
- `perf:` Tối ưu hóa hiệu năng, giảm thời gian xử lý.
- `test:` Bổ sung hoặc cập nhật bộ kiểm thử tự động.
- `chore:` Các công việc bảo trì, cập nhật thư viện phụ thuộc, cấu hình repo.
- `release:` Commit nâng phiên bản chính thức.
