# Kịch bản nghiệm thu AutoCVAT v2.23.0

**Bản cần test:** tag `v2.23.0`, commit `96e94a5aa17cf724b42cf46ab1bd19020ef55197`.
**Phạm vi:** extension trên CVAT thật, hai nguồn annotation CVAT/XML, công sửa trước lọc,
preview, Full/Hybrid/Manual và các thao tác ghi có xác nhận. Tài liệu này không xác nhận
độ chính xác của model hoặc khả năng dự đoán thời gian sửa.

## 1. Chuẩn bị và phân công

Có thể chia ba người: A test điểm/công sửa (01–11, 19–20); B test ghi/hoàn tác
(12–18, 26–27); C test giao diện, cấu hình và hồi quy (21–25, 28). Mỗi người dùng
Job riêng. Ca đối chiếu hai nguồn cần cùng model/config và cùng ảnh, annotation.

- Chrome/Edge có extension **2.23.0**, backend cùng tag, CVAT đang đăng nhập.
- Dùng **Job demo được chủ dữ liệu cho phép ghi**, không dùng Job 46 hoặc Job làm thật.
- Hai Job: **A chỉ có ảnh** để chấm XML và áp dụng nhãn; **B có đúng ảnh và annotation
  tương ứng** để chấm nguồn CVAT. Không dùng CVAT Import để ghi đè Job làm thật.
- Nhận riêng bundle runtime từ người phụ trách. Git chứa code, không chứa model/dataset:
  `runs/pal_v223_archive/round5/p1/`, checkpoint `round5/checkpoint/last.pt`,
  `runs/ace/clc_params.json`, `runs/ace_v2/effort_policy.json`,
  `runs/correction_v1/estimator.json`, `runs/ace_ops/ops_policy.json`,
  `runs/ace_live/prenms_validation_round5.json`, `runs/ace_reference/yolov8m.pt`.
  Giữ nguyên đường dẫn và checksum. Không cần GT Test để chấm annotation.
- Nếu thiếu runtime hoặc không có Job được phép ghi, ghi **BLOCKED**, không ghi PASS.

Trên checkout test riêng, sau khi bảo đảm không có thay đổi cần giữ:

```powershell
git fetch origin --tags
git switch --detach v2.23.0
git rev-parse HEAD
python tools/propagate_bundle.py --check
python server.py --host 127.0.0.1 --port 5000
```

Nếu backend cũ đang giữ cổng, dừng nó rồi chạy lại; `python server.py --restart` là
cách thay backend cũ trên máy test. Không chạy hai backend cùng cổng.
Cài runtime theo [runbook](../runbooks/Develop_and_Verify.md) nếu máy chưa có môi trường.
Ghi Python, Ultralytics, CPU/GPU và phiên bản CVAT thực tế vào báo cáo; không đổi
model/config giữa hai nguồn khi đối chiếu.

Trong `chrome://extensions`: bật Developer mode → Load unpacked thư mục `extension/`
của checkout này, hoặc giải nén `releases/AutoCVAT_Extension.zip` để cài. Tắt bản
AutoCVAT cũ để tránh hai widget, Reload extension rồi F5 trang Job.

Kiểm tra cấu hình mà không chạy detector:

```powershell
Invoke-RestMethod http://127.0.0.1:5000/health
Invoke-RestMethod 'http://127.0.0.1:5000/m31/ace/preflight?profile=bdd10_round5'
```

Chấm annotation cần `score_uploaded_annotation`; pre-label mới cần bộ detector,
extractor, scorer và policy tương thích. Danh sách model `/predict` trống không
đồng nghĩa detector của profile bị thiếu. Trạng thái ready không chứng minh inference đã thành công.

## 2. Bộ dữ liệu test

Gói bàn giao cục bộ: **`QA_v2.23.0_20261210.zip`**, nhận từ Nhật Anh; ảnh không đưa
lên GitHub. Trong gói có `images.zip`, `annotations_test.xml`, `labels_cvat_raw.json`,
`expected_results.json`, `provenance.json`, các XML đầu vào lỗi và mẫu báo cáo.

Tạo Job A từ `images.zip` và đúng tên lớp trong `labels_cvat_raw.json`; chưa import
annotation. Tạo Job B giống A, import `annotations_test.xml` vào Job B mới, Save.
Tốt nhất có một Job/segment chứa đủ 8 ảnh; nếu CVAT chia Job, chỉ test XML có ảnh
khớp đúng Job tương ứng, không đoán frame theo thứ tự XML.

| Ảnh | Thay đổi có chủ đích so với nhãn nguồn |
|---|---|
| `01_original.jpg` | Nhãn nguồn chưa tiêm lỗi; không có nghĩa mọi box đều đúng |
| `02_wrong_class.jpg` | Một box đổi tên lớp, giữ tọa độ |
| `03_wrong_position.jpg` | Một box lệch vị trí, giữ lớp |
| `04_duplicate.jpg` | Một box trùng thêm vào |
| `05_missing.jpg` | Bỏ một box có đối chứng từ model kiểm tra |
| `06_spurious.jpg` | Thêm box ở vùng trống theo bộ đối chứng cố định |
| `07_manual.jpg` | Chỉ giữ một box không có đối chứng |
| `08_both.jpg` | Một box vừa sai lớp vừa lệch vị trí |

Đây là **8 bản sao cùng byte của một ảnh**, dùng kiểm hành vi, không phải 8 cảnh
độc lập hay GT để công bố accuracy. `expected_results.json` ghi kết quả theo một
model kiểm tra cố định; không dùng nó làm đầu vào chấm điểm. Dùng tọa độ
`target_original_xyxy` để tìm box mục tiêu. Nếu runtime khác model/config trong
`provenance.json`, ghi sai khác môi trường trước khi kết luận lỗi điểm.

## 3. Trình tự thao tác cơ bản

1. Job A → **ACE Review** → **Tải annotation XML lên** → chọn `annotations_test.xml`
   → **Chấm tất cả ảnh trong XML**. Chưa đưa XML vào CVAT bằng Menu của CVAT.
2. Xem tổng dataset và công sửa từng ảnh. Dùng **Ảnh trước / Ảnh sau**, hoặc mở
   **Danh sách ảnh** để chọn đúng ca.
3. Bấm thẻ/box để xem riêng, zoom bằng con lăn hoặc +/−, kéo ảnh, **Vừa box**,
   **Toàn ảnh**. Duyệt riêng các **Vùng nghi thiếu** bằng **Xem vùng**.
4. Chọn Full/Hybrid/Manual, giữ/loại, duyệt gợi ý đổi lớp/vị trí, nhập lý do khi
   chọn khác đề xuất. Chỉ bấm **Áp dụng** sau khi đã chụp bằng chứng trước ghi.
5. Job B → **Nhãn đang có trên CVAT** → Save CVAT → chấm tương ứng. Đây là cùng
   bộ chấm annotation; **Lưu lựa chọn review** không tạo/xóa/sửa shape trên CVAT.

Trước ca ghi, ghi số shape, lớp/tọa độ và thuộc tính của các box có sẵn. Nếu dùng
Network: lọc `/api/jobs/<id>/annotations/`, lưu GET trước/sau và PATCH. POST/PUT
lưu kết quả/bản nháp vào backend ACE không phải thao tác ghi annotation CVAT.
File HAR hoặc ảnh có token/cookie phải xóa thông tin đăng nhập trước khi chia sẻ.

## 4. Danh sách ca kiểm thử

Mỗi ca ghi **PASS / FAIL / BLOCKED / NOT_RUN**, người test, Job/frame, kết quả thực
tế và đường dẫn bằng chứng trong [mẫu báo cáo](Mau_bao_cao_v2.23.0.md).

| ID | Mức | Thao tác | Kết quả cần kiểm |
|---|---|---|---|
| QA-01 | P0 | Kiểm version/tag; mở tab Pre-label, mở cấu hình | Extension/backend là 2.23.0. Tự kiểm tra profile; thiếu thành phần báo đúng, không chỉ dựa danh sách `/predict`. Chưa chạy inference hoặc ghi nhãn chỉ vì mở tab. |
| QA-02 | P0 | Job A: chọn XML và chấm cả bộ; chưa bấm Áp dụng | Có điểm box/ảnh, tổng công sửa và phạm vi đã chấm. Shape trên CVAT không tăng/giảm, không có PATCH annotation. Box vẫn là nhãn từ XML. |
| QA-03 | P0 | Đối chiếu từng ảnh Job A/XML với Job B/CVAT trước khi chỉnh sửa | Cùng byte ảnh, lớp/tọa độ, model/config thì cùng điểm và công sửa, ghép theo ảnh/lớp/tọa độ thay vì ID/session. Không lấy S1 thay nhãn. Chênh lệch phải truy nguyên, không bỏ qua vì hai nguồn khác nhau. |
| QA-04 | P0 | Mở `02_wrong_class`, tìm box mục tiêu, xem gợi ý rồi duyệt đổi lớp trong nháp | Nhận diện tọa độ dùng lại được; có gợi ý lớp tham chiếu, không ép xóa/vẽ lại chỉ vì tên khác. Duyệt đổi lớp giữ tọa độ; XML gốc giữ nguyên. Model không bao phủ thì báo chưa hỗ trợ. |
| QA-05 | P0 | Mở `03_wrong_position`, duyệt gợi ý chỉnh vị trí | Gợi ý chỉnh tọa độ tách khỏi đổi lớp; lớp giữ nguyên khi chỉ duyệt chỉnh vị trí. Chưa duyệt thì không áp dụng ngầm tọa độ model. |
| QA-06 | P0 | Mở `08_both`, xem loại sửa và duyệt từng gợi ý | Phân biệt đổi lớp + vị trí; một box có hai loại sửa đóng góp hai đơn vị sửa. Điểm sau chỉnh nháp không giả là điểm đã chấm lại. |
| QA-07 | P0 | Mở `04_duplicate`, đối chiếu box gốc và box trùng | Không cho hai box dùng cùng một đối chứng để cùng nhận điểm cao. Có cảnh báo trùng/cần xem; không tự xóa nhãn đã có. |
| QA-08 | P0 | Mở `05_missing` → Vùng nghi thiếu → Xem vùng; zoom, kéo và Toàn ảnh | Preview riêng đúng vùng, lớp gợi ý và trạng thái chưa xác nhận. Xem vùng không tự chọn thêm hay gửi request ghi nhãn. Không vẽ box nếu chỉ có số đếm mà thiếu tọa độ. |
| QA-09 | P0 | Từ Manual, chọn một vùng nghi thiếu → Thêm vào nháp Hybrid; không giữ box gốc; nhập lý do và xác nhận | Bản nháp chỉ có vùng đã chọn. Sau xác nhận, Job A chỉ tăng đúng box đó, không tự lấy lại box gốc. Hủy/thiếu lý do không ghi. Candidate giả/không hợp lệ bị chặn. |
| QA-10 | P0 | Chọn thêm một vùng rồi Bỏ qua; sau đó xem Toàn ảnh và lưu nháp | Vùng không còn trong danh sách gửi; preview không biến thành annotation. Không PATCH CVAT khi xem/bỏ qua; có thể chọn thêm lại. |
| QA-11 | P0 | Ghi công sửa gốc; đổi Full→Hybrid→Manual, giữ/loại và duyệt sửa trong nháp | Công sửa **trước lọc** không giảm theo số box bỏ đi. Không báo tiết kiệm công giả. Tổng theo ảnh/phần đã chấm; đổi lớp+vị trí được tính hai thao tác. Không có số phút khi chưa đo. |
| QA-12 | P0 | Với ảnh đã chấm hợp lệ, tự chọn Full, nhập lý do nếu cần; kiểm nháp rồi hủy hoặc áp dụng ở Job A sạch | Full gửi toàn bộ box hợp lệ của đầu vào theo lựa chọn người dùng, không âm thầm loại box thấp. Đồng thuận model không tự chứng minh nhãn đúng; dữ liệu thiếu không được nâng thành Full tốt. |
| QA-13 | P0 | Chọn Hybrid; Giữ/Loại vài box, duyệt sửa còn chờ; áp dụng, sau đó giữ thêm một box và áp dụng lại trong cùng tab | Gửi đúng tập đã duyệt. Thay đổi sau lần đầu được báo bản nháp chưa áp dụng. Nếu xác minh được lịch sử và shape, chỉ thêm box mới; không trùng box đã thêm. Thiếu lý do hiện lỗi ngay cạnh nút. |
| QA-14 | P0 | Chọn Manual và xác nhận trên Job A có vài box mẫu trước đó | Không gửi prediction hoặc candidate; không xóa annotation cũ. Hiện hướng dẫn vẽ tay. Gợi ý nghi thiếu vẫn xem được, nhưng không tự thêm. |
| QA-15 | P0 | Job B nguồn CVAT: giữ/loại/chọn gợi ý; bấm Lưu lựa chọn review | Chỉ lưu kế hoạch review. Số shape, lớp, tọa độ, thuộc tính trên CVAT giữ nguyên; không nhập lại bản trùng. Sửa trực tiếp trên CVAT, Save và chấm lại để có điểm mới. |
| QA-16 | P0 | Job A: hủy hộp xác nhận; sau đó áp dụng một nháp nhỏ, F5, kiểm kết quả; thử hoàn tác theo trạng thái hỗ trợ | Hủy không ghi. Xác nhận chỉ thêm shape yêu cầu, GET/hiển thị CVAT khớp. Hoàn tác chỉ xóa shape do thao tác đó tạo, giữ shape gốc. Nếu mất journal/không đủ bằng chứng, báo chặn, không xóa theo suy đoán. |
| QA-17 | P0 | Vẽ/chỉnh một box trên CVAT nhưng chưa Save, thử chấm nguồn CVAT hoặc áp dụng XML | Chặn khi không xác minh được trạng thái đã lưu. Sau Save phải lấy/chấm đúng nhãn hiện tại; không ghi đè thay đổi đang dang dở. |
| QA-18 | P0 | Chấm xong; từ tab thứ hai sửa và Save cùng Job; quay lại áp dụng/lưu lựa chọn | Phát hiện annotation thay đổi và yêu cầu chấm lại. Không chỉ dựa `version` nếu CVAT vẫn trả 0; không ghi dựa snapshot cũ. |
| QA-19 | P0 | Xem lớp không được critic bao phủ, ảnh không có nhãn hoặc critic không có detection | Thiếu điểm hiện `—`/chưa hỗ trợ, không thành 0 hay 100. Không kết luận box đúng/sai hoặc ảnh sạch từ thiếu detection. Công sửa phần thiếu có coverage/partial, không bịa toàn phần. |
| QA-20 | P0 | Lần lượt nạp XML lỗi cú pháp, sai tên ảnh, sai kích thước, có track/shape không hỗ trợ từ thư mục negative | Báo lỗi cụ thể; không đoán frame theo ID/thứ tự, không tự co giãn tọa độ hay bỏ qua shape. Không gửi annotation CVAT. File tọa độ ngoài ảnh: báo hình học không hợp lệ/không gửi, không âm thầm sửa hộ. |
| QA-21 | P1 | Bắt đầu chấm cả bộ, Dừng sau vài ảnh; xem tổng rồi tiếp tục qua Chấm tất cả trong Tác vụ phiên | Dừng sau ảnh đang chạy. Hiện đã xử lý bao nhiêu/tổng bao nhiêu; chỉ cộng phần có kết quả, không ngoại suy hay tính ảnh chưa chấm thành 0. Tiếp tục không reset nháp đã lưu. |
| QA-22 | P1 | Dùng danh sách ảnh và Ảnh trước/sau; mở frame khác 0; thử chuyển Job khi đang có nháp | Ảnh, tên, frame, box và điểm khớp nhau. Tới biên thì nút điều hướng hợp lý. Không mang nháp/điểm qua Job khác; có nhắc khi bỏ nháp chưa lưu. |
| QA-23 | P1 | Bấm một box, zoom con lăn/+−, kéo, Giữ/Loại, Vừa box và Toàn ảnh | Xem riêng box chọn; ảnh và overlay zoom cùng nhau, không lệch. Giữ/Loại không reset zoom. Kéo ảnh không vô tình chọn box khác; Toàn ảnh hiện lại đúng các lớp overlay. |
| QA-24 | P1 | Kéo bốn cạnh, bốn góc, thanh tiêu đề; thu nhỏ cửa sổ, F5 và dùng nút mở rộng | Đổi rộng/cao độc lập; không tràn mất nút điều khiển. Bố cục đổi theo chiều rộng; cỡ/vị trí nhớ sau F5. Thu gọn không để khung trắng cao; mở lại dùng được. Arrow keys trên tay nắm đổi cỡ; Escape hủy kéo đang thực hiện. |
| QA-25 | P1 | Tắt backend trên môi trường test hoặc dùng profile test thiếu model/sai hash; kiểm lại/mở phiên mới | Không giữ trạng thái Sẵn sàng cũ, báo thành phần thiếu. Không tải model khác để thay ngầm, không gán điểm mới giả. Khôi phục môi trường rồi kiểm tra lại. Không đổi profile/model sản xuất để thử. |
| QA-26 | P1 | Bấm Áp dụng nhanh hai lần; trong môi trường mô phỏng mạng phù hợp, thử mất phản hồi sau PATCH | Không tạo hai bản nhãn. Nếu kết quả ghi chưa rõ, dùng Kiểm tra thao tác dang dở để đọc lại; không tự gửi PATCH lần nữa. Không dựng được mất phản hồi sau ghi thì ghi NOT_RUN cho nhánh đó, không đánh PASS từ lỗi offline trước ghi. |
| QA-27 | P1 | Lưu nháp XML, F5, mở lại phiên XML đã lưu trong tác vụ cũ; kiểm ảnh, tuyến và lựa chọn thêm | Khôi phục đúng nháp/nguồn/Job; không tự chấm lại rồi mất lựa chọn, không tự ghi lại box. Thiếu journal ghi trước thì chặn trùng/hoàn tác không an toàn. Bỏ qua không đồng nghĩa đã lưu một sự kiện review hoàn tất. |
| QA-28 | P1 | Mở/đóng Kết quả PAL/CLC đã lưu và chuyển sang Pre-label/Nâng cao | Phân biệt lịch sử prediction PAL với annotation đang chấm; bảng cũ không nhận là kết quả XML mới. Nút tạo pre-label dùng detector profile; model `/predict` ở Nâng cao không thay bộ chấm của phiên hiện tại. |

Các ca ghi nên lặp trên Job sạch hoặc lấy lại snapshot trước ca. Không chấm FAIL
chỉ vì model gợi ý khác quan sát con người: ghi riêng **lỗi suy luận model** với ảnh,
box và lập luận. Sai ảnh, dùng nhầm điểm, coi nhãn gốc là GT, hoặc tự sửa nhãn khi
chưa xác nhận là **lỗi chức năng**, cần dừng nghiệm thu.

## 5. Điều kiện bàn giao

- P0 phải được chạy trên CVAT thật và PASS; ca thiếu đầu vào phải là BLOCKED, không
  suy PASS từ test tự động. FAIL/BLOCKED ở P0 chưa đủ điều kiện dùng cho dữ liệu thật.
- P1 chưa chạy phải được kê rõ và đội phụ trách quyết định chấp nhận giới hạn nào.
- Ghi riêng thời gian chấm đầu tiên, ảnh tiếp theo, CPU/GPU, số box và lỗi. Chưa có
  SLA được đo nên không tự đặt một số giây để kết luận tốc độ đạt.
- Bằng chứng tối thiểu: version/tag, profile/preflight, điểm + công sửa trước lọc,
  đối chiếu hai nguồn, preview nghi thiếu, trước/sau apply/undo, kiểm xung đột và resize.
- Không ghi đã nghiệm thu live từ kết quả unit/mock hoặc bộ ảnh lặp 8 lần này.

## 6. Kiểm tra tự động đã chạy trước khi giao

Tại commit code nêu trên: **281 test Python + 31 subtest**, **6 test S4** và
**10 bộ JavaScript contract** đều đạt. Ruff (E9/F63/F7/F82), bundle/version,
README release và portable ZIP đã được kiểm. Đây là kiểm tra offline/mô phỏng;
**các ca live trong tài liệu này đều để đội test tự xác nhận**. Xem log GitHub Actions
theo commit để biết CI remote; kết quả local không tự thay thế trạng thái CI.
