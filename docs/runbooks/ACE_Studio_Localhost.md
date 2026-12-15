# ACE Studio trên localhost

Web và extension dùng chung backend, model và các quy tắc chấm. Bản web chạy cổng
5001 để không phải dừng server extension ở cổng 5000.

## Bộ chấm trong Studio

**Bộ chấm** luôn có hai lựa chọn là **PAL5** (mặc định) và **Qwen3.8-Flash (Alibaba)**, kể cả khi bộ dữ liệu có kết quả từ các bộ chấm cũ. Studio giữ lại dữ liệu và bản nháp cũ. Các phần về Qwen3-VL Local, OpenRouter qua Featherless và QwenCloud bên dưới chỉ dùng để tra cứu.

Admin toàn quyền xem token từng lượt ở **Quản trị → Cấu hình → Token Qwen theo lượt chấm**. Bảng gồm token vào, token ra, chi phí, tổng hôm nay và tổng tất cả, và tự cập nhật khi đang chấm. Số có dấu ≈ là ước tính. Ảnh đọc từ kết quả đã lưu không tốn token.

## Chạy Qwen3-VL cục bộ trên Windows (đã gỡ khỏi Bộ chấm)

Mở `Start_Qwen_Local.bat` ở thư mục gốc. Trình khởi động dùng Ollama trong `scratch/ollama-local` hoặc trên PATH, tải `qwen3-vl:4b-instruct` nếu thiếu rồi mở [Studio](http://127.0.0.1:5001/studio). Cần Python có các thư viện của Studio và Ollama trên Windows. Lần đầu phải có mạng để tải model. Không cần khóa API. Nếu cổng 5001 đã chạy một cấu hình khác, lưu nháp và dừng phiên đó trước khi mở lại.

1. Lần đầu trên máy chưa có tài khoản, tự đặt Admin key cho Studio. Đây là khóa đăng nhập cục bộ.
2. Chọn demo **B · Chạng vạng** và mở ảnh **B04**. Bấm **Bộ chấm · PAL5** cạnh thanh chuyển ảnh.
3. Chọn **Nhãn tải lên** để dùng XML của demo, **Qwen3-VL Local** và **Ollama · 4B · Quét theo lớp (1 lượt)**. Bấm **Lưu cấu hình**. Với ảnh không có nhãn, chọn **Pre-label** để YOLO11s tạo box.
4. Chọn **Chấm điểm → Ảnh đang mở** trước khi thử cả bộ. Đợi kết quả, xem từng box, duyệt từng thay đổi lớp hoặc khung và kiểm tra vùng thiếu. Box chưa chắc cần quyết định giữ hay loại. Lưu nháp chỉ lưu vào Studio.
5. Đổi bộ chấm bằng cùng menu. Để đọc lại phiên Qwen cũ, chọn đúng cấu hình và mã phiên trong **Phiên kết quả**. Trước khi gửi CVAT, kiểm tra tên bộ chấm, mã phiên, danh sách ảnh và số box.

### Tìm ảnh nghi thiếu vật thể

Trong **Bộ chấm**, chọn **Qwen3-VL Local** và **Ollama · 4B · Quét theo lớp (1 lượt)**. Nếu đã chấm bằng phiên cũ, chọn **Phiên kết quả → Cấu hình hiện tại**, lưu cấu hình rồi chấm lại ảnh cần kiểm tra. Kết quả phiên trước vẫn mở được bằng mã phiên cũ.

- **Quét theo lớp (1 lượt)** gửi một ảnh và nhãn gốc trong một yêu cầu local. Qwen trả tọa độ cho từng nhóm cùng với kết luận cho các ID gốc. Giới hạn mỗi phản hồi là 16 xe máy, 36 ô tô, 16 người lái và 12 vật thể thuộc các lớp còn lại. Studio loại vùng trùng nhãn và chuỗi từ 5 box cùng lớp, cùng kích thước, chồng nhau và dịch đều. Bộ lọc có thể bỏ nhầm. Mọi vùng mới cần duyệt và không được tự thêm vào nháp.
- **Cắt từng box (nhiều lượt)** cắt từng nhãn gốc và từng vùng nghi thiếu do YOLO11s tìm, ghép 6 ô vào một ảnh có đánh số. Qwen tự gọi tên vật mà không biết lớp đang ghi. Trùng lớp thì giữ nhãn hoặc xác nhận vùng. Khác lớp hoặc không thấy rõ thì ghi chưa chắc kèm tên Qwen nhận ra, không tự đề xuất sửa. Mỗi ảnh ghép mất khoảng 40 giây trên CPU, tối đa 16 vùng nghi thiếu mỗi ảnh. Cách này không đánh giá độ khít của khung.
- **Cơ bản (1 lượt)** yêu cầu Qwen đánh giá nhãn và nêu trực tiếp vùng nghi thiếu. Các cấu hình local đều không tự gửi lại ảnh nếu lỗi. Nếu trùng ảnh, nhãn và cấu hình đã chấm thành công, Studio có thể đọc kết quả đã lưu. Các phiên hai lượt cũ vẫn xem được theo mã phiên.
- Chọn **Nhãn tải lên** để Qwen kiểm tra trực tiếp ảnh và nhãn gốc. Với **Pre-label**, YOLO11s chỉ tạo nhãn đầu vào. Trừ chế độ **Cắt từng box**, Qwen tự đề xuất lớp và tọa độ cho từng vật thể nghi thiếu. Studio kiểm tra hình học, lớp và trùng lặp trước khi hiển thị.
- Chọn **Gợi ý box → Nghi thiếu** để lọc ảnh, kể cả những ảnh chỉ có vùng chưa chắc. Chọn thêm lớp như `rider` hoặc `motorcycle` để thu hẹp danh sách. Bấm biểu tượng mắt để xem từng vùng. Chỉ bấm **Thêm vào nháp** khi đã kiểm tra.
- Vùng chưa chắc vẫn hiển thị để duyệt và không được tính vào công sửa. Qwen có thể bỏ sót vật thể nhỏ hoặc bị che khuất. Nếu Qwen lỗi hoặc không đề xuất vùng nào, Studio không dùng detector để bổ sung, trừ chế độ **Cắt từng box**.
- Phiên cũ vẫn giữ nguyên kết quả và nguồn gợi ý. Lưu nháp cần giữ trước khi đổi phiên.

PAL5 vẫn là mặc định. Qwen3-VL đang thử nghiệm, chưa kiểm chứng. Tỷ lệ giữ nguyên chỉ tính trên các box có kết luận. Công sửa là số thao tác gợi ý trên nhãn gốc. Không tự chọn Full hay Manual. Khi lỗi hãy xem `scratch/autocvat_server.log` và trạng thái [Ollama](http://127.0.0.1:11434/api/tags).

Trình khởi động đặt `AUTOCVAT_VLM_LOCAL_ONLY=1` riêng cho tiến trình Studio, bật ba cấu hình Ollama cục bộ. Qwen3.8-Flash chỉ dùng được khi đã đặt khóa API. Để tắt Qwen, lưu nháp, dừng phiên Studio local và dùng lệnh khởi động thường với `enabled=false` trong `configs/vlm_review_v1.json`. Các phiên đã lưu vẫn đọc được. Cấu hình OpenRouter cũ (`web_8b`) đã được gỡ, `openrouter_38_flash` là cấu hình riêng. Phiên cũ của nó vẫn xem được, không chấm thêm được.

## Chấm bằng Qwen3.8-Flash qua OpenRouter

Studio gửi ảnh và nhãn gốc đến OpenRouter rồi chuyển tiếp tới Alibaba theo cấu hình `openrouter_38_flash_alibaba`. PAL5 vẫn là mặc định khi mở Studio lần đầu.

### Đặt khóa API trên Windows

Tạo khóa tại trang [OpenRouter Keys](https://openrouter.ai/settings/keys). Nên đặt hạn mức chi tiêu cho khóa. Lệnh sau hỏi khóa, che ký tự và chỉ giữ khóa cho lần chạy Studio này.

```powershell
$env:OPENROUTER_API_KEY = (New-Object Net.NetworkCredential('', (Read-Host "Dan khoa OpenRouter" -AsSecureString))).Password
```

```powershell
python tools/start_ace_web.py --restart
```

Khóa chỉ nằm trong biến môi trường của máy chủ. Không dán khóa vào chat, issue hoặc tệp được commit.

### Chấm ảnh

1. Mở **Bộ chấm**, chọn **Qwen3.8-Flash (Alibaba)** rồi **Lưu cấu hình**. Bước này không gọi mạng.
2. Chọn **Chấm điểm → Ảnh đang mở** để thử một ảnh.
3. Kiểm tra số ảnh, endpoint, mức phí tối đa rồi xác nhận.

Trước khi gửi ảnh, Studio đọc danh sách công khai của OpenRouter. Lần đọc này không kèm khóa hay ảnh và dùng lại trong 10 phút. Studio kiểm tra endpoint, khả năng nhận ảnh, tham số và đơn giá. Nếu không đạt, Studio báo điều kiện còn thiếu và giữ ảnh ở máy. Cấu hình Alibaba cho phép nhà cung cấp lưu nội dung.

Mỗi ảnh là một yêu cầu chấm. Studio không gửi lại, không đổi endpoint hay model. Studio yêu cầu `json_object` rồi kiểm tra cấu trúc ở máy chủ. Suy luận được tắt bằng `reasoning.enabled: false`. Nếu OpenRouter vẫn báo token suy luận, bảng kết quả hiện số đó.

### Chi phí

Bảng kết quả hiện riêng số OpenRouter báo đã trừ và số ước tính. Ngân sách chỉ cộng số OpenRouter báo. Nếu phản hồi thiếu số này, khoản dự phòng được giữ và lượt chấm dừng đến khi đối soát:

```powershell
python tools/vlm_budget.py
```

Thêm `--provider openrouter --usd 0.001` để ghi số đã tra trên trang OpenRouter, hoặc `--provider openrouter --accept-max` để ghi mức cao nhất. Lệnh này không gọi API.

### Lựa chọn Alibaba

Khởi động lại Studio và chọn **Phiên kết quả → Cấu hình hiện tại**. Dòng **BDD10 · Qwen kiểm tra riêng 10 lớp** xác nhận máy chủ đã nạp phiên bản `bdd10-class-inventory-v4`. Với **Nhãn tải lên**, Qwen nhận ảnh và nhãn gốc trong một yêu cầu. PAL5 không tham gia chấm hoặc tìm vùng thiếu.

Trong **Duyệt ảnh**, điểm 0–100 do Qwen ước lượng cho lớp và độ khít của từng box gốc. Điểm này chưa được hiệu chuẩn. Studio tính trung bình các box có điểm trong ảnh chấm đủ. Box chưa chắc chắn hiển thị **Chưa có điểm**. Nếu thiếu điểm của box đã có kết luận, sai ID hoặc trùng ID, Studio bỏ điểm không hợp lệ và không công bố điểm trung bình ảnh. Các phiên Qwen cũ vẫn hiển thị tỷ lệ giữ nguyên.

Xem lý do, chọn đổi lớp, chỉnh khung hoặc giữ nhãn gốc trước khi lưu. Box đã sửa hiện **Chưa chấm lại**. **Xem gợi ý** cho phép duyệt bản xem trước khi đủ thông tin. Box chưa chắc chắn và vùng nghi thiếu chưa xác nhận cần duyệt riêng.

Studio gửi ảnh toàn cảnh trước danh sách nhãn. Ảnh có cạnh dài tối đa 1.024 px được phóng 2× mỗi chiều, có thể tốn thêm token đầu vào. Tọa độ lưu theo kích thước gốc. Qwen liệt kê ô tô từ xa đến gần, sau đó kiểm tra biển báo và đèn giao thông trước các nhóm còn lại.

Mở **Nghi thiếu → BDD10** để xem số vùng Qwen trả trước khi lọc trùng và đối chiếu nhãn gốc. Các lớp theo [phạm vi BDD10](../../configs/m31/scope_bdd10.json) gồm `pedestrian`, `rider`, `car`, `truck`, `bus`, `train`, `motorcycle`, `bicycle`, `traffic light` và `traffic sign`. Số 0 nghĩa là danh sách rỗng. Dấu — cho biết Qwen chưa trả danh sách hợp lệ cho lớp đó. Ngay cả khi có đủ 10 danh sách, người duyệt vẫn cần kiểm tra các vật thể nhỏ, biển chung cột và các vật thể bị che khuất.

Trong **Duyệt ảnh → Có cảnh báo**, Studio nhắc xem lại box `bus` hoặc `truck` có cạnh dài nhất tối đa 64 pixel trên ảnh gốc nếu Qwen trả `KEEP` và box đang được giữ trong bản nháp. Đây là lời nhắc theo kích thước, kể cả với kết quả cũ. Điểm và nhãn vẫn giữ nguyên. Bấm biểu tượng mắt để phóng to, sau đó chọn **Giữ** hoặc **Sửa lớp / tọa độ**. Lời nhắc không chặn lưu và không cần gọi lại API.

**Qwen3.8-Flash (Alibaba)** dùng cùng khóa, cùng credit và cùng ngân sách, nhưng ảnh do Alibaba xử lý. Theo thông tin OpenRouter công bố ngày 14/12/2026, Alibaba **có lưu** nội dung gửi lên, không dùng để huấn luyện và đặt máy chủ ở Singapore. Chỉ chọn với ảnh được phép gửi cho bên thứ ba lưu lại. Hộp xác nhận ghi rõ điều này trước mỗi lượt.

Tên `alibaba` trên OpenRouter gồm cả endpoint `alibaba/us-east-1` ở Mỹ, nên cấu hình loại endpoint đó bằng `provider_ignore`. Nếu Alibaba thêm khu vực mới, Studio chặn gửi đến khi cấu hình được cập nhật. Lựa chọn này gửi `data_collection: "allow"` vì `deny` loại nhà cung cấp có lưu dữ liệu. Giá trị `allow` không tự chặn nếu Alibaba đổi chính sách huấn luyện, nên hãy tắt nhà cung cấp dùng dữ liệu để huấn luyện trong [cài đặt quyền riêng tư](https://openrouter.ai/settings/privacy). Nếu tài khoản bật chỉ dùng ZDR, Alibaba sẽ bị từ chối.

Ở cảnh rất đông, Qwen có thể dừng sớm hoặc vẽ khung nối tiếp theo khuôn. Với các lựa chọn cloud, Studio bỏ dãy từ sáu khung cùng lớp có cùng cỡ và cùng bước, hoặc sát cạnh nhau trên một hàng. Nếu hơn 20% khung thuộc dạng này, ảnh không có điểm và Studio báo không nên dùng gợi ý vùng thiếu.

Gửi ảnh kèm sáu vùng phóng to trong một yêu cầu đã được thử ngày 15/12/2026 trên ba ảnh đông và bị bỏ: hai ảnh có khung vẽ theo lưới, một ảnh bị cắt ở 12.288 token.

Cấu hình nằm ở `openrouter_38_flash` và `openrouter_38_flash_alibaba` trong `configs/vlm_review_v1.json`. `json_mode` nhận `prompt` hoặc `json_object`. Chỉ dùng `json_object` với endpoint liệt kê `response_format`. `timeout_s` là tổng thời gian chờ một ảnh, mặc định 600 giây. Lần gọi thật đầu tiên ngày 14/12/2026 đo được 15,2 token mỗi giây, nên 8.192 token cần khoảng 540 giây. Đổi số này không cần khởi động lại.

## Chấm bằng Qwen3.8-Flash qua API QwenCloud (đã gỡ khỏi Bộ chấm)

Bộ chấm này gửi ảnh và nhãn gốc lên QwenCloud ở Singapore. Nó độc lập với PAL5 và Qwen3-VL Local, không cần Ollama. PAL5 vẫn là mặc định.

### Đặt khóa API trên Windows

Tạo khóa pay-as-you-go cho khu vực Singapore trên trang QwenCloud. Khóa Token Plan (`sk-sp-`) dùng địa chỉ khác nên không chạy với cấu hình này. Trong PowerShell, chạy hai lệnh sau rồi dán khóa khi được hỏi. Cách này không để khóa trong lịch sử lệnh.

```powershell
$k = Read-Host "Khoa QwenCloud"
```

```powershell
[Environment]::SetEnvironmentVariable("DASHSCOPE_API_KEY", $k, "User"); Remove-Variable k
```

Mở cửa sổ PowerShell mới rồi khởi động lại Studio bằng `python tools/start_ace_web.py --restart`. Tiến trình đang chạy không tự nhận khóa mới. Để gỡ khóa, đặt biến thành `$null` bằng cùng lệnh.

Khóa chỉ nằm trong biến môi trường của máy chủ. Studio không ghi khóa vào cấu hình, log, kết quả hay trình duyệt. Không dán khóa vào chat, issue hoặc tệp được commit.

### Chấm ảnh

1. Mở bộ dữ liệu, bấm **Bộ chấm**, chọn **Qwen3.8-Flash API (QwenCloud)** rồi **Lưu cấu hình**. Mở bảng này không gọi API.
2. Chọn **Chấm điểm → Ảnh đang mở** để thử một ảnh trước.
3. Kiểm tra số ảnh, mức phí ước tính tối đa và ngân sách còn lại, rồi xác nhận. Không xác nhận thì không có ảnh nào được gửi.
4. Duyệt từng box và vùng nghi thiếu như với bộ chấm khác. Studio không tự sửa nhãn gốc và không tự ghi CVAT.

Mỗi ảnh là đúng một yêu cầu HTTP. Yêu cầu đó vừa đánh giá mọi box vừa tìm vật thể thiếu. Studio không gửi lại khi lỗi, không gọi lần hai để sửa JSON và không chuyển sang model khác. Kết quả hợp lệ của cùng ảnh, nhãn và cấu hình được đọc lại mà không gọi API. Phản hồi thiếu nhãn được ghi là chưa đầy đủ, không có tỷ lệ giữ và không được lưu để dùng lại.

Qwen liệt kê mọi vật thể nó thấy trước, sau đó mới xét nhãn. Studio so danh sách này với nhãn để tìm vùng thiếu, không dùng YOLO11s. Với nguồn **Pre-label**, YOLO11s chỉ tạo nhãn đầu vào.

### Chi phí và ngân sách

Đơn giá, ngân sách, `max_tokens` và thời gian chờ nằm ở `qwencloud_38_flash` trong `configs/vlm_review_v1.json`. Ngân sách mặc định là 1 USD, tính cộng dồn cho mọi lượt trên máy này. Chi phí hiển thị là ước tính từ số token và đơn giá, không phải số tiền QwenCloud đã trừ.

Trước mỗi ảnh, Studio giữ chỗ mức phí cao nhất có thể. Nếu không đủ ngân sách, ảnh không được gửi. Khi quá hạn, mất kết nối hoặc máy chủ QwenCloud lỗi, chi phí không rõ nên lượt chấm dừng. Tra khoản đó trên trang QwenCloud rồi đối soát:

```powershell
python tools/vlm_budget.py
```

Thêm `--provider qwencloud --usd 0.001` để ghi số tiền đã tra, hoặc `--provider qwencloud --accept-max` để ghi mức cao nhất. Lệnh này không gọi API.

Nếu phản hồi bị cắt vì hết token, tăng `max_tokens` rồi tự chấm lại. Ảnh sau mã hóa không được vượt 10 MB. Studio chỉ giảm chất lượng JPEG khi vượt mức này, không thu nhỏ ảnh.

## Khởi động

Trong PowerShell tại thư mục dự án:

```powershell
python tools/start_ace_web.py
```

Mở **http://127.0.0.1:5001/m31/ace/app**. Giữ cửa sổ server chạy.
Giao diện main hiện có trang đăng nhập Studio; dùng tài khoản được quản trị viên
duyệt, độc lập với token dùng kết nối CVAT. Các kiểm tra đăng nhập/khóa trang được giữ nguyên.
Nếu đã có server cũ và cần nạp code mới:

```powershell
python tools/start_ace_web.py --restart
```

Có thể thêm `--daemon` để chạy nền. Không cần npm để dùng web. Font và script được
phục vụ tại localhost; không cần CDN. Python dùng các dependency của dự án.

## 1. Nhập dữ liệu

- Mục **1. Image**: chọn ảnh hoặc ZIP ảnh. Mục **2. Annotation**: chọn CVAT for
  images XML, COCO JSON, YOLO labels + classes (hoặc ZIP nhãn), hay record m31.
  Có thể để trống annotation để tạo pre-label. Giữ nguyên tên ảnh khớp annotation.
  Chọn/kéo thả thêm tệp vào từng ô; bấm dấu × cạnh tên để bỏ tệp trước khi tải lên.
- Chọn bộ cấu hình, đặt tên dataset rồi bấm **Tải lên & kiểm tra**.
- Ảnh và annotation được lưu trong `runs/ace_datasets/`. Annotation gốc không bị sửa.
- Chưa có annotation: chọn nguồn **Tạo pre-label bằng YOLO11s** ở bước 2.
- Có thể mở lại bộ đã tải lên; không cần upload lại.
- Hoặc mở **Lấy ảnh và nhãn từ CVAT**, nhập URL/token/Job ID. Để trống XML
  để đọc annotation hiện có; chọn XML để lấy ảnh từ CVAT nhưng chấm đúng nhãn XML.
  Bước này chỉ GET CVAT và tạo snapshot trên máy. Track, box xoay và tên ảnh
  không khớp duy nhất bị chặn; tool không tự đoán ánh xạ. Snapshot không tự cập nhật
  theo các thay đổi sau đó trong CVAT; đọc lại Job nếu annotation đã đổi.

## 2. Đánh giá và duyệt

- Web dùng **PAL5** để đánh giá ảnh + nhãn. XML không cần confidence hoặc
  pre_nms_count nguồn. CLC và đối chiếu YOLOv8m được giữ trong code, tạm ẩn khỏi giao diện.
- Nguồn tạo nhãn có hai lựa chọn: **YOLO11s tạo nhãn → PAL5 đánh giá** hoặc
  **PAL5 tạo pre-label** (chỉ tạo nhãn, không tự chấm prediction của chính mình).
  Thiếu cấu hình thì báo lỗi, không tự chuyển sang bộ chấm khác. Trạng thái model
  được kiểm tra khi mở dataset và khi bấm **Kiểm tra model**.
- **Chấm ảnh này** để thử, hoặc **Chấm toàn bộ** cho toàn dataset (kể cả ảnh ẩn bởi bộ lọc). Model
  chạy trên CPU có thể chậm; nút Dừng kết thúc sau ảnh hiện tại.
- Bên trái là ảnh, bên phải là điểm/công sửa và danh sách box. Chọn **Xem box** để
  xem riêng; lăn chuột zoom, kéo để pan; **Toàn ảnh** đặt lại góc nhìn.
- Chọn **Full** dùng toàn bộ box hợp lệ; **Hybrid** chọn/sửa một phần; **Manual**
  không dùng pre-label. Các thao tác chỉ thay bản nháp, chưa ghi CVAT.
- Box cần sửa: dùng gợi ý hoặc sửa lớp/tọa độ. Nếu quyết định giữ nhãn gốc trái
  gợi ý thì xác nhận giữ nguyên và ghi chú. Box đang cần sửa chưa duyệt bị chặn lưu.
- Vùng nghi thiếu: **Xem vùng** rồi chọn **Thêm vào nháp** nếu đồng ý. Chỉ thêm vùng
  có tọa độ từ model; không tạo box từ con số ước lượng.
- Bấm **Đồng ý & lưu bản nháp** cho từng ảnh. Lưu là xác nhận review cục bộ, chưa
  gửi sang CVAT. Thay đổi/chấm lại làm bản nháp cần được duyệt lại.
- Nếu đồng ý toàn bộ gợi ý, bấm **Xem & dùng gợi ý PAL5**. Hộp xem trước ghi rõ
  số box giữ, sửa, bỏ, thêm và tổng box trong nháp. **Xem bản nháp** chỉ thay bản
  nháp đang xem; **Đồng ý gợi ý & lưu bản nháp** mới xác nhận lưu. Các thao tác
  áp dụng cả đổi lớp/chỉnh vị trí lẫn vùng nghi thiếu, không chỉ giữ box điểm cao.
- **Xem gợi ý nhiều ảnh** dùng phạm vi đang lọc hoặc toàn dataset (tối đa 2.000
  ảnh mỗi lần). Ảnh đã duyệt được giữ nguyên; ảnh chưa chấm/chưa có gợi ý hợp lệ
  được báo riêng, không tự giữ hoặc loại box chưa rõ. Kết quả/bản nháp đổi sau
  khi xem trước thì phải xem lại. Lỗi phát sinh giữa lượt lưu được báo là lưu một phần.
- Bộ lọc **Chưa chọn gửi** là trạng thái chọn box trong nháp; **Có cảnh báo** là
  cảnh báo model, độc lập với trạng thái giữ/loại. Một box có thể nằm ở cả hai nhóm.
- Preview **Bản nháp** mặc định chỉ hiện box sẽ gửi. Tích **Hiện box chưa chọn gửi**
  nếu muốn đối chiếu; chọn **Nhãn gốc** để xem nguyên đầu vào. Box đang chọn vẫn
  hiện riêng để bạn kiểm tra. **Lưu & ảnh tiếp** duyệt tuần tự nhanh hơn.
- Bảng **Lớp pre-label cần kiểm tra** có ví dụ và xuất CSV/JSON; đó là cảnh báo từ
  model, không phải Precision/Recall/AP đã đo bằng GT. Ít mẫu/chưa hỗ trợ được tách riêng.
- Mức công sửa **Thấp / Vừa / Cao** dùng chung policy với extension, tính trên
  tổng xóa + đổi lớp + chỉnh vị trí + thêm của nhãn gốc. Cùng sửa lớp và vị trí
  tính hai thao tác; chưa phải số phút, ngưỡng chưa kiểm chứng bằng công sửa thực tế.
- Danh sách ảnh mặc định **Công sửa cao trước**; giá trị chưa đủ dữ liệu đứng cuối.
  Có thể lọc tên ảnh/lớp/gợi ý, đổi sang điểm thấp trước, tới ảnh chưa duyệt hoặc box
  cần xem tiếp theo. Tổng công sửa dataset báo rõ số ảnh có ước lượng, không suy
  rộng phần chưa chấm và không tự tính công tiết kiệm sau khi lọc.
- **Tải kết quả** xuất XML nhãn gốc/pre-label, XML nháp đã duyệt, JSONL điểm từng
  ảnh/box hoặc JSON báo cáo dataset. XML là bản xuất box 2D theo tên lớp/tọa độ,
  không phải bản sao mọi metadata của file nguồn. XML nháp chỉ có ảnh đã duyệt;
  Manual xuất image rỗng để vẽ tay. File nguồn lưu trong dataset vẫn được giữ nguyên.
- **Khôi phục gợi ý** bỏ bản nháp sau khi bạn xác nhận, không xóa nhãn gốc hoặc
  annotation trên CVAT. Điểm sau khi sửa box chưa được tính lại; UI ghi rõ điểm trước sửa.

## 3. Chỉ gửi khi đồng ý với nhãn

1. Bấm **Đến bước gửi CVAT**. Chọn **Nơi gửi**:
   - **CVAT Local**: `http://localhost:8080` (sửa port nếu máy bạn dùng port khác).
   - **CVAT Online**: `https://app.cvat.ai`.
   - **Máy chủ CVAT khác**: địa chỉ gốc do nhóm cung cấp, không kèm `/api` hoặc đường dẫn Job.
   Nhập token tạo trên đúng máy chủ đó. Token Local không dùng cho Online và ngược lại.
   Đổi máy chủ sẽ xóa token và Job/Project ID cũ để tránh nhầm đích.
2. Chọn **Job có sẵn** hoặc **Tạo Task mới**. Với Job có sẵn, ảnh phải khớp tên;
   lưu annotation đang sửa trong CVAT trước khi tiếp tục.
3. Mặc định phạm vi là **Chỉ ảnh đã duyệt**. Nếu chọn toàn bộ mà có ảnh chưa duyệt,
   bản gửi bị chặn. Manual không gửi box; Task mới vẫn có thể chứa ảnh đó để vẽ tay.
4. **Kiểm tra bản gửi** chỉ đọc CVAT và lập kế hoạch, chưa tạo Task hay ghi nhãn.
   Có thể bấm **Kiểm tra kết nối CVAT** trước để xem tài khoản, kiểu xác thực,
   quyền đọc của token và Job/số ảnh/lớp (nếu đã nhập Job). Nút này cũng dùng được
   khi tạo Task mới, không bắt buộc có Job ID. Danh sách
   **Chọn ảnh gửi** cho bỏ chọn từng ảnh hoặc quay lại xem nháp. Thay đổi phạm vi,
   đích hay nháp làm bản gửi cũ hết hiệu lực.
   Mặc định **Bỏ qua box đã có đúng lớp và tọa độ**: box đã có được giữ nguyên,
   không gửi lần nữa và không nằm trong danh sách hoàn tác. Chỉ trùng gần nhau,
   khác lớp hoặc khác vị trí thì báo xung đột, không tự sửa CVAT. Tên ảnh trùng,
   kích thước không khớp hoặc box trùng ngay trong nháp cũng bị chặn.
5. Xem số ảnh/box và đích, tích **Tôi đã kiểm tra nhãn…**, rồi bấm gửi và xác nhận
   hộp thoại. Chỉ bước này mới ghi. Không xóa annotation sẵn có, không tự hoàn thành Job.
6. Sau gửi, tool đọc lại CVAT để xác minh. Nếu mất phản hồi, bấm **Kiểm tra kết quả
   gửi**; không gửi lại mù. Thông tin lần gửi được giữ để đối soát sau khi tải lại web.
   Giao diện đọc nhật ký để hiện tiến trình tạo Task/tải ảnh/xử lý/gửi/xác minh.
   Sau xác minh có số box mới, box đã có và liên kết mở đúng Job CVAT.
7. **Hoàn tác lần gửi này** chỉ xóa shape do lần gửi tạo và còn nguyên; không xóa
   Task, shape khác hoặc shape đã bị người dùng chỉnh sửa.

Token chỉ ở bộ nhớ trang, không ghi localStorage hoặc log phía client. Sau tải lại
trang phải nhập token lại để đối soát/hoàn tác. Địa chỉ CVAT và mã lần gửi có thể
được lưu cục bộ; không có token trong các dữ liệu đó.

### Token và lỗi kết nối

Trong CVAT, mở **Profile → Security**, tạo **Personal Access Token** có quyền
**Read/Write**, sao chép giá trị token và dán vào web. Giữ **Kiểu token: Tự nhận diện**.
PAT dùng `Bearer`; token API cũ của bản CVAT cũ dùng `Token`. Có thể dán kèm tiền tố,
tool không tự ghép thêm `Token` phía trước `Bearer`. Nếu làm trong organization,
mở **Lấy token / cấu hình organization** và nhập slug của organization.

Tool chỉ thử nhận diện bằng GET. Nó không gửi lại POST/PATCH để thử kiểu token khác.
Kiểm tra bản gửi phải xác minh tài khoản; token sai hoặc PAT chỉ đọc bị chặn trước
khi tạo Task. Kết nối/token cho phép ghi chưa chứng minh bạn có quyền sửa mọi Job
hoặc Project: quyền đó vẫn do CVAT kiểm tra khi thực hiện thao tác.

- **401**: token sai máy chủ, hết hạn/thu hồi hoặc sai kiểu xác thực. Tạo token mới
  trên đúng Local/Online, rồi kiểm tra lại. Lỗi hiện ngay trong bước gửi.
- **403**: kiểm tra Read/Write của token, quyền của tài khoản trên Job/Project và organization.
- **Không kết nối được**: kiểm tra CVAT đã chạy, địa chỉ/port, mạng hoặc VPN của máy chạy backend.
- **Đã đổi máy chủ/organization sau khi kiểm tra**: kiểm tra bản gửi lại. Đối soát/hoàn tác
  phải dùng đúng máy chủ/organization của lần gửi; tải lại web chỉ khôi phục đích, không khôi phục token.

Tham chiếu: [CVAT Access Tokens](https://docs.cvat.ai/docs/api_sdk/access_tokens/),
[organization API](https://docs.cvat.ai/docs/api_sdk/querying/).

## Phạm vi bằng chứng

- Test API dùng CVAT giả kiểm tra bắt buộc duyệt, snapshot thay đổi và confirm.
- Test Chrome headless kiểm tra upload, chấm PAL5 thật một ảnh, preview/zoom,
  sửa/thêm box, lưu review, xuất báo cáo và responsive. Gửi/hoàn tác CVAT được mock.
- Chưa coi đó là nghiệm thu CVAT thật. Người test chỉ thao tác ghi trên Job demo
  được cho phép; không dùng Job đang làm thật để nghiệm thu.

```powershell
python -m pytest -q tests/test_web_review_approval.py tests/test_ace_upload_flow.py
python -m pytest -q tests/test_ace_web_parity.py tests/test_effort_level.py tests/test_effort_sort.py
node tests/contract/ace_app_logic.cjs
# Optional browser test (Chrome installed, web server running at :5001):
npm install --prefix scratch/ace_web_browser --no-audit --no-fund playwright-core@1.58.2
node tests/browser/ace_studio_e2e.cjs
node tests/browser/ace_studio_parity.cjs
node tests/browser/ace_review_suggestions.cjs
node tests/browser/ace_cvat_destinations.cjs
```

Browser test cần ảnh BDD local và XML fixture của lần demo. Không chạy thay cho
checklist ghi/GET/canvas/undo trên CVAT thật.
