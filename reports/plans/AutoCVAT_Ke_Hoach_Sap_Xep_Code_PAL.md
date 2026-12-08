# Kế hoạch sắp xếp code AutoCVAT theo phạm vi PAL

> **Đã triển khai và thu gọn phạm vi theo yêu cầu bổ sung ngày 08/12/2026.** Nội dung bên dưới là kế hoạch gốc; trạng thái thực tế, chức năng đã gỡ và các giới hạn kiểm chứng nằm trong [báo cáo triển khai](../refactor/IMPLEMENTATION.md). Chế độ tương thích không còn bật lại các tính năng ngoài PAL/BBox.

**Ngày:** 08/12/2026. **Trạng thái:** kế hoạch triển khai để nhóm review.
**Checkout khảo sát:** D:/tool_auto_labeling_cvat, commit 402bb3f. Phân công PAL và quy ước S1–S4 đã chốt tiếp tục được giữ.

Mục tiêu là có một đường chạy rõ: **dữ liệu → detector → S1/S4 → PAL → S2 → đánh giá/CLI/CVAT**. Giảm các nơi phải sửa cùng một chức năng, tách dependency không cần cho PAL và gỡ những script đã hết vai trò. Việc sắp xếp phải giữ đúng kết quả, mapping lớp, dữ liệu và đường khởi động hiện có.

Bản này đề xuất thay đổi code, chưa thực hiện di chuyển hoặc xóa code. Bảng từng nhóm tệp ở [AutoCVAT_Refactor_File_Actions.csv](AutoCVAT_Refactor_File_Actions.csv); kiểm kê và quan hệ import ở [autocvat_structure_inventory.json](autocvat_structure_inventory.json).

## 1 Những điểm rối đã xác minh

| Hiện trạng | Hệ quả và hướng xử lý |
| --- | --- |
| server.py có 7.184 dòng, 63 khai báo method/path bằng decorator | Đang trộn API, inference, model, cập nhật, face, QA, SAM3, mining và Cohere. Tách theo trách nhiệm, giữ entrypoint cũ |
| web_client/devtools_snippet.js có 15.118 dòng | HTML/CSS, API, CVAT write, widget và nhiều tính năng dùng chung một tệp. Tách nguồn thành module rồi build lại một bundle |
| extension/ và AutoCVAT_Extension/ có 15 tệp tương ứng giống byte | Chọn extension/ làm nguồn extension; AutoCVAT_Extension/ là đầu ra cài đặt. Giữ đường dẫn cài hiện tại |
| Snippet, hai bundle.js và phần thân userscript được nhân bản | Đây là các bản phân phối có chủ đích. Chỉ sửa nguồn chuẩn, không xóa các bản đang được loader dùng |
| tools/ có nhiều script apply_v28* và update_popup_* | Script sửa chuỗi theo phiên bản cũ dễ ghi ngược widget; đưa vào danh sách gỡ |
| Cùng tồn tại scripts/, tools/, test ở root, nhiều thư mục tài liệu | Chia nhóm lệnh/test/tài liệu, giữ wrapper cho lệnh cũ còn được gọi |
| .gitignore bỏ qua JSON/PNG của fixture PAL | Checkout khác có thể thiếu metadata và ảnh mẫu. Thêm whitelist đúng tests/fixtures/pal_v223/, không mở toàn bộ dữ liệu thật |
| propagate_bundle.py --check đạt; release_docs.py --check báo README lỗi thời | Parity bundle hiện đúng, nhưng tài liệu release chưa đồng bộ. Ghi thành lỗi baseline và sửa riêng, không coi đó là hồi quy do refactor |
| Import server.py dùng Sequence nhưng phần import typing chưa có; CORS có allow_private_network | Phải thiết lập baseline chạy được trước khi dùng kết quả hồi quy để đánh giá refactor |
| Widget có nhánh ghi annotation với tracks/tags rỗng | Kiểm tra bảo toàn annotation là cổng bắt buộc trước khi thay lớp tích hợp CVAT |

Kiểm kê có 525 tệp Git đang theo dõi hoặc untracked không bị ignore, trong đó 147 tệp Python phân tích cú pháp được và 339 cạnh import tĩnh. Đây là snapshot trước khi tạo kế hoạch này; không bao gồm mọi dữ liệu bị ignore. Parse thành công không chứng minh import/backend hoặc live CVAT hoạt động.

Không thấy import hoặc tham chiếu tên tệp trong mã/tài liệu/CI đã tìm chưa đủ để khẳng định một CLI không có người dùng ngoài repo. Bảng hành động ghi rõ các cổng cần vượt qua trước khi gỡ.

## 2 Giữ những gì và đưa gì ra khỏi đường chạy PAL

| Nhóm | Quyết định |
| --- | --- |
| BBox detector, model identity, mapping BDD10, prediction cache | Giữ và gom vào dịch vụ inference dùng chung. Không tạo lại loader riêng cho API, CLI và AL |
| m31_core/pal/ theo kế hoạch P1–P3 | Giữ đường dẫn đã giao việc. prenms/embed của PAL gọi runtime chung khi đã tách được, không nhân đôi thuật toán |
| Guards No-GT, metadata, scope, matcher T-04, exporter và CVAT preservation | Giữ. Đây là hợp đồng đầu vào/đầu ra và tính đúng, không phải code thừa |
| nodes/AnnotMaker.py và elements/Element.py | Giữ đến khi exporter có thay thế đã chứng minh tương đương; m31_core/exporter.py đang import trực tiếp |
| embedding_mining.py | Giữ dHash, nhóm nguồn và chống leakage cho P4. Chỉ tách các backend/luồng legacy sau khi kiểm tra caller |
| T-13 v3, B0/B1, T-14 và source snapshot đã đóng băng | Giữ làm baseline/hồ sơ tái lập. Không xóa vì có PAL mới; không thay hash/target để làm loader chạy qua |
| Face, pose, segmentation/SAM/FastSAM, SAM3 committee | Đưa ra khỏi dependency mặc định của profile PAL; giữ thành tính năng tùy chọn trước khi quyết định gỡ hẳn |
| Cohere, mascot, M31 Hub, auto-update/autostart | Tách nhóm tùy chọn; không để lỗi khóa/API/model của nhóm này chặn CLI và PAL |
| RoadGuide/RoadScene, label_critic.py | Kiểm tra từng hàm. Giữ helper metadata/geometry/audit đang được dùng, không xóa cả module theo tên |
| scripts vá giao diện phiên bản cũ | Gỡ theo danh sách mục 3 sau kiểm tra tham chiếu và có dấu vết Git |

Profile là cấu hình bật/tắt chức năng trong cùng ứng dụng, không dựng thêm service hoặc hệ thống plugin động. Bước đầu giữ hành vi khởi động tương thích; profile PAL chỉ trở thành mặc định khi bản tích hợp đã qua kiểm chứng.

Tính năng tắt phải ẩn điều khiển tương ứng trên UI và trả lỗi có cấu trúc FEATURE_DISABLED nếu bị gọi; không âm thầm chuyển sang model/chế độ khác. Nếu tính năng cũ còn caller hoặc người dùng cần, giữ chế độ tương thích.

## 3 Danh sách đề xuất gỡ và những thứ không gỡ

**Bảy script đề xuất gỡ khỏi nhánh phát triển chính:**

- tools/apply_v282_snippet.py
- tools/apply_v283_fonts_dropfields.py
- tools/apply_v284_features.py
- tools/apply_v285_fonts_bold.py
- tools/update_popup_fonts.py
- tools/update_popup_v284.py
- tools/update_popup_v285.py

Chúng là script sửa trực tiếp nội dung widget/popup theo phiên bản, không có cạnh import trong snapshot và không tìm thấy caller tên tệp trong các nguồn đã rà. Trước khi gỡ, kiểm lại CI, launcher, notebook, tài liệu và lệnh nhóm còn dùng; ghi thay thế là sửa nguồn + build. Nội dung lịch sử được giữ qua commit/tag gốc, không tạo thêm một bản sao code trong thư mục archive chỉ để dọn mắt nhìn.

**Gỡ sau khi có thay thế:**

- Thao tác đồng bộ/chỉnh version trùng nhau trong sync_and_clean.py, bump_version.py và propagate_bundle.py: gom triển khai chung; giữ tên CLI cũ làm wrapper đến khi các caller đã chuyển.
- AutoCvat.py và pipeline nodes/Inference.py: chỉ thu hẹp hoặc bỏ phần trùng khi CLI/API đã dùng chung dịch vụ inference và export tương đương. Không xóa hai tệp ngay.
- Test version cũ, ví dụ test_v2_features.py kiểm version 2.0.0: chuyển thành integration test phù hợp hoặc bỏ assertion lỗi thời bằng test hợp đồng thay thế. Không xóa test để che lỗi baseline.
- Module/route của tính năng tùy chọn: chỉ gỡ hẳn khi đã hết UI/caller, dependency chung đã tách, tài liệu và test đã chuyển.

**Giữ nguyên dữ liệu và hồ sơ:** data/, GT, weights/, artifacts/, releases/, export CVAT, báo cáo thực nghiệm, bản kế hoạch và fixture đã bàn giao. Các bản source trong artifacts có thể trùng byte với code hiện tại nhưng thuộc manifest tái lập, không coi là rác.

scratch/, log root và CSV profiling chỉ là ứng viên dọn sau khi có người sở hữu/phạm vi lưu rõ ràng. Không quét xóa theo đuôi .json/.zip/.pt, không chạy sync_and_clean.py như công cụ dọn tự động trong đợt khảo sát này.

## 4 Cấu trúc đích

    AutoCVAT/
      server.py                         # entrypoint tương thích; tạo app và chạy server
      detector_adapter.py               # facade tương thích sau khi runtime được chuyển
      AutoCvat.py                       # wrapper CLI cũ khi còn người dùng
      autocvat/
        api/
          app.py                        # khởi tạo app, CORS và đăng ký route
          routes/
            system.py                   # health/status/load-model metadata
            inference.py                # predict
            pal.py                      # score/select; không chứa thuật toán PAL
            qa.py                       # QA/export cần giữ
            assets.py                   # widget/userscript/static
        services/
          model_service.py              # registry, identity, cache model
          inference_service.py          # luồng inference dùng chung
          annotation_service.py         # preview/apply/undo, giữ tracks/tags
        features/                       # nhóm tùy chọn, import khi bật
          face.py
          pose_segmentation.py
          sam3.py
          cohere.py
          legacy_hub.py
        config.py
      m31_core/
        guards.py, metadata.py, ...      # giữ domain/core đang dùng và baseline
        pal/                            # giữ các module trong kế hoạch PAL
        adapters/                       # chuyển đổi schema/thư viện ngoài
      web_client/
        src/
          bootstrap.js
          api/
          cvat/
          pal/
          ui/
          optional/
        devtools_snippet.js             # hiện là nguồn; chỉ thành build output sau khi builder đạt
        autocvat_widget.user.js         # bản phân phối sinh ra, giữ header
      extension/                        # nguồn manifest, bridge, popup, icons/fonts
      AutoCVAT_Extension/                # đầu ra cài đặt, giữ đường dẫn đang được Chrome nạp
      tools/
        pal/
        data/
        eval/
        build/
        maintenance/
      scripts/                          # wrapper lệnh còn được dùng; bỏ dần có điều kiện
      tests/
        unit/
        contract/
        integration/
        model/
        fixtures/
      docs/
        architecture/
        runbooks/
        research/

Cây trên là đích sau migration, không phải trạng thái đã tạo. Không đổi đường dẫn các configs, source/artifact hoặc công cụ T-04/T-13/T-14 đang bị pin hash chỉ để khớp cây. Các script PAL theo phân công vẫn giữ tên/đường dẫn hiện tại trong đợt demo; đổi sau bằng wrapper và cập nhật notebook/lệnh cùng một PR.

server.py không còn chứa loader, logic face, thuật toán audit hoặc HTML lớn. Route chỉ kiểm request, gọi service và trả response. Mục tiêu khoảng 100–200 dòng cho entrypoint là định hướng đọc code, không phải chỉ số nghiệm thu bằng cách giấu logic vào một tệp lớn khác.

## 5 Thứ tự thực hiện

| Giai đoạn | Việc chính | Phụ trách đề xuất | Cổng hoàn thành |
| --- | --- | --- | --- |
| R0 Chốt baseline | Ghi Git/dirty files, route/method/schema, lệnh launcher, dependency, mẫu response và hash nguồn | Hùng + Kiên, Duy hỗ trợ runtime | Phân biệt lỗi có sẵn với lỗi refactor; có snapshot/rollback; giữ toàn bộ file chưa commit |
| R1 Dọn nguồn và công cụ build | Ghi nguồn canonical, whitelist fixture hẹp, gỡ 7 patch cũ khi đủ căn cứ; hợp nhất logic build vào một nơi | Duy + Kiên | Fixture có đủ trong checkout sạch; launcher cũ còn chạy; parity bundle/header/assets/zip/version đạt |
| R2 Tách backend | Tách app/config, registry, service inference rồi từng nhóm route; giữ facade cũ | Cường + Duy; Nhật Anh rà CLI | API cũ có cùng method/schema/status; không thêm model fallback; PAL không cần khởi tạo tính năng tùy chọn |
| R3 Tách widget | Tách API client, CVAT write/undo, PAL UI và phần tùy chọn; build ra một bundle | Duy + Cường; Hùng rà annotation | Fixture/mock request không đổi; live CVAT bảo toàn shapes/tracks/tags, có preview/confirm/undo |
| R4 Gom CLI và test | Phân loại tools/scripts/test; giữ shim command; đánh dấu integration/model/optional | Nhật Anh + Hùng; Kiên rà CI | Notebook/CLI cũ còn dùng được; test nhanh không tự tải model hoặc cần server/GPU |
| R5 Bỏ phần đã thay thế | Xóa implementation trùng và phần legacy hết caller; cập nhật hướng dẫn, dependency, release | Kiên tổng hợp, chủ module review | Có bằng chứng thay thế, không thiếu artifact; clean checkout dựng và chạy lại được |

Phân công R0–R5 là đề xuất bổ sung, không thay nhiệm vụ P1–P5 đã chốt cho PAL. Trước code freeze 12:00 ngày 09/12 chỉ nên thực hiện R0 và thay đổi nhỏ không đụng đường găng. R2–R5 làm sau demo/bàn giao 10/12, trừ khi một lỗi cụ thể đang chặn PAL. Không ghép đổi cấu trúc, thay công thức score và thay matcher trong cùng PR.

Mỗi PR chuyển một nhóm chức năng có thể review và rollback. PR tách backend đầu tiên chưa cần thay UI; PR tách nguồn JS đầu tiên giữ thứ tự chạy và không minify để đối chiếu dễ hơn.

## 6 Cách gom backend và frontend cụ thể

**Backend:** chuyển các nhóm health/assets trước, tiếp đến registry/load-model và predict. Các nhóm QA, dataset/CVAT, critic/SAM3, mining và Cohere chuyển sau. Ưu tiên giữ contract bên ngoài trước khi đổi tổ chức bên trong. Kiểm cả route alias, HEAD và daemon flag -d; root server.py phải tiếp tục hỗ trợ import app từ test và python server.py.

Không để m31_core hoặc lớp dữ liệu phụ thuộc FastAPI/server. Hạn chế side effect khi import: không tự tải weights, bật MediaPipe, chạy Colab, đọc khóa Cohere hoặc khởi chạy training. Tính năng tùy chọn không hoạt động không được làm hỏng /health và CLI PAL.

**Frontend:** hiện web_client/devtools_snippet.js là canonical. Trong PR chuyển nguồn, tạo web_client/src rồi builder xác định thứ tự bootstrap và build thử ra đường dẫn tạm. Chỉ chuyển canonical sang src khi output tương đương trên các luồng đã kiểm. Không chỉnh tay bundle.js/userscript hoặc build output sau chuyển đổi.

Dùng một quy trình build chung để sinh snippet, bundle extension, userscript giữ nguyên header, AutoCVAT_Extension và ZIP. tools/propagate_bundle.py --check tiếp tục dùng để kiểm parity; các lệnh cũ gọi chung triển khai mới. Thay thế cơ chế tự xóa các bản version cũ trong sync_and_clean bằng dọn artifact có đường dẫn và phạm vi rõ ràng.

## 7 Kiểm chứng và điều kiện xóa

| Nhóm | Kiểm chứng cần có |
| --- | --- |
| Dữ liệu/PAL | Validator S1–S4; 20 fixture; JSON thiếu/null/zero-box/ngoài phạm vi; không có GT trong đầu vào score; đúng B_full và source hashes |
| API/CLI | Import/app startup, health/status, predict/load-model/audit, response contract và trạng thái lỗi; các launcher/CLI đang có |
| Model | Chỉ loader model đã cài; weights/mapping/config/round identity không đổi; thiếu weights trả lỗi rõ ràng |
| Export/CVAT | So nội dung/geometry/attributes, giữ tracks/tags, preview/confirm/undo; không coi shape index không ổn định là ID nghiệp vụ |
| Frontend/build | node --check, bridge/proxy, nguồn/bundle/userscript/ZIP parity và VERSION/docs đồng nhất |
| Tính năng tùy chọn | Profile PAL không import dependency không cần; caller nhận FEATURE_DISABLED đúng; profile tương thích có smoke test riêng |
| Baseline đóng băng | T-13/T-14 loader/hash guard còn nguyên; không xóa runtime_source hoặc dùng lại q/policy ngoài phạm vi |
| Cài lại | Checkout sạch có đủ schema/fixture/dependency, không chứa ảnh BDD thật, weights hoặc khóa cục bộ trong gói code |

Trước khi xóa một tệp: (1) ghi caller và lý do, (2) kiểm static import + text reference + launcher/CI/notebook/entrypoint, (3) chứng minh phần thay thế trên cùng input hoặc xác nhận chức năng đã bị loại khỏi profile, (4) commit riêng để rollback. Tệp chỉ không có import chưa đủ điều kiện xóa.

Lỗi import/CORS và rủi ro PUT với tracks/tags rỗng được xử lý như lỗi baseline có ca tái hiện riêng; không chôn vào PR di chuyển file. Tính năng cần weights, server thật hoặc CVAT được báo trạng thái kiểm riêng; không làm bộ test trông xanh bằng cách xóa các ca thất bại.

Không cần chạy AL đầy đủ cho từng PR chuyển file thuần túy. Dùng parity/contract và smoke test phù hợp; chỉ chạy lại phép đánh giá nghiên cứu khi thay đổi ảnh hưởng prediction, feature, target, lựa chọn ảnh hoặc model. Nếu hash/runtime contract cần bản phát hành mới thì tạo manifest/version mới và ghi tương đương, không sửa manifest cũ hay bỏ guard.

## 8 Kết quả bàn giao

- Một sơ đồ entrypoint → API/CLI → service → detector/core → CVAT/export và hướng dẫn chạy hiện tại.
- Danh sách giữ/tách/gỡ với caller, điều kiện, PR và trạng thái; ghi nhận phần gỡ được, không đặt chỉ tiêu phải xóa bao nhiêu tệp.
- Backend và widget chia trách nhiệm; một nguồn chuẩn cho từng nhóm; cấu hình dependency theo tính năng.
- Một cách build có thể kiểm lại được, giữ đường dẫn extension người dùng đã nạp.
- Test chia nhóm chạy nhanh và nhóm cần môi trường thật; báo cáo lỗi có sẵn và hồi quy.
- Dữ liệu/GT/artifact/baseline/fixture còn nguyên, lệnh quan trọng có đường tương thích.

**Giới hạn khảo sát:** đã đọc entrypoint, launcher, workflow, module liên quan và quét AST/reference/hash; chưa thực hiện refactor, xóa tệp, cài dependency hoặc nghiệm thu live CVAT trong lượt này. Những vị trí và số lượng ở trên là bằng chứng để lập kế hoạch, không phải kết quả sau khi sắp xếp.
