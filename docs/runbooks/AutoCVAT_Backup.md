# Sao lưu AutoCVAT Studio

Trong **Admin → Cấu hình**, Admin toàn quyền có thể xem sức khoẻ cơ sở dữ liệu, máy chủ và trình duyệt, yêu cầu tạo ZIP hiện tại, chuẩn bị bản sao Upstash gần nhất hoặc nhập ZIP. Lịch sử giữ lại thời điểm yêu cầu, thời gian xử lý, trạng thái và thời điểm tệp sẵn sàng hoặc được tải.

## Cơ sở dữ liệu

- Nếu chưa có cấu hình Turso, hệ thống tiếp tục dùng bộ `UPSTASH_REDIS_REST_URL` và `UPSTASH_REDIS_REST_TOKEN` đã có. Có thể dùng bộ tên tương đương `KV_REST_API_URL` và `KV_REST_API_TOKEN`.
- Để dùng Turso, đặt `TURSO_DATABASE_URL` và `TURSO_AUTH_TOKEN` trong Secrets của Space. Khi cơ sở dữ liệu Turso còn trống, hệ thống tự chuyển dữ liệu hiện có sang Turso trước lần đọc đầu tiên. Giữ nguyên Secrets của Upstash để bật lịch sao lưu.
- Khi Turso và Upstash cùng được cấu hình, bản sao ZIP mới được tạo mỗi hai giờ trong lúc ứng dụng đang chạy. Sau khi khởi động lại, ứng dụng kiểm tra thời điểm của bản sao gần nhất và sao lưu nếu đã đến hạn.

## Cấu hình lần đầu trên Hugging Face

1. Trên Space đang chạy, mở **Quản trị → Cấu hình → Tạo bản ZIP**. Tải tệp xuống, kiểm tra bằng `python -m zipfile -t <tệp.zip>` và giữ bản sao riêng tư. Kiểm tra phần lưu trữ Studio dưới đây trước khi sửa Settings vì thay đổi cấu hình Space sẽ khởi động lại ứng dụng. [Cấu hình Hugging Face Space](https://huggingface.co/docs/huggingface_hub/guides/manage-spaces)
2. Trong Upstash Console, mở Redis đang chứa dữ liệu AutoCVAT. Nếu chưa có Redis, tạo một database trong mục Redis. Trong **Connect → REST**, sao chép URL HTTPS và token có quyền đọc/ghi. Với Space đã dùng `KV_REST_API_URL` và `KV_REST_API_TOKEN`, giữ nguyên cặp đang hoạt động. Mã nguồn ưu tiên bộ tên `KV_REST_API_*` khi cả hai bộ tên cùng có mặt. [Upstash Redis REST API](https://upstash.com/docs/redis/features/restapi)
3. Tạo một cơ sở dữ liệu **libSQL** trống trong Turso Cloud. Có thể dùng CLI sau khi đăng nhập. Trên Windows, chạy các lệnh Turso trong WSL theo hướng dẫn cài đặt chính thức. [Turso Quickstart](https://docs.turso.tech/quickstart)

   ```bash
   turso auth login
   turso db create autocvat-studio
   turso db show autocvat-studio --url
   turso db tokens create autocvat-studio
   ```

   Mã nguồn kết nối qua HTTPS `/v2/pipeline`. Dán URL `libsql://…` hoặc URL HTTPS gốc vào cấu hình. Ứng dụng tự nối phần đường dẫn API. Token riêng cho database cần quyền ghi vì ứng dụng tự tạo bảng và chuyển dữ liệu. [Tạo token database](https://docs.turso.tech/cli/db/tokens/create)
4. Vào **Hugging Face → Space → Settings → Variables and secrets**. Thêm các giá trị sau vào Space đang triển khai. Dán token trực tiếp vào **Secrets** của Space.

   | Tên | Loại trên Hugging Face | Giá trị |
   | --- | --- | --- |
   | `UPSTASH_REDIS_REST_URL` | Variable hoặc Secret | URL HTTPS mục REST của Redis đang dùng |
   | `UPSTASH_REDIS_REST_TOKEN` | Secret | Token REST đọc/ghi |
   | `TURSO_DATABASE_URL` | Variable hoặc Secret | URL database libSQL |
   | `TURSO_AUTH_TOKEN` | Secret | Token database có quyền ghi |
   | `AUTOCVAT_STUDIO_DATA_DIR` | Variable | Đường dẫn tuyệt đối trên volume đã gắn, ví dụ `/data/autocvat-studio` |

5. Khi Space chạy lại, vào **Quản trị → Cấu hình → Kiểm tra nhanh**. Xác minh DB chính là Turso, trạng thái sao lưu là Upstash, tài khoản và log vẫn đọc được. Mở thử một bộ dữ liệu đã có và kiểm tra ảnh, nhãn, bản nháp. Sau khi đến lịch sao lưu, kiểm tra thời gian sao lưu gần nhất. Dung lượng của bản backup còn phụ thuộc kích thước ZIP và hạn mức Redis.

Việc khởi tạo tự động chỉ chạy nếu Turso chưa có bản ghi trạng thái AutoCVAT. Với cơ sở dữ liệu đã dùng, kiểm tra nội dung trước khi chuyển. Giữ nguyên Redis nguồn trong lúc xác minh. Nếu phải quay về Redis sau khi Turso đã nhận dữ liệu mới, xuất ZIP trước để bảo toàn những thay đổi phát sinh trên Turso.

## Nhập ZIP

ZIP chứa dữ liệu ứng dụng, nhật ký và nhóm dữ liệu Studio trên máy chủ. Phiên đăng nhập và biến môi trường được loại khỏi ZIP. Hãy giữ tệp trong kho riêng tư vì nó chứa thông tin tài khoản và dữ liệu người dùng. Giới hạn hiện tại là 64 MB cho ZIP và 256 MB sau giải nén.

Nhập ZIP bổ sung các tài khoản, nhật ký và nhóm dữ liệu Studio còn thiếu. Kho đích giữ các bản ghi đã có. Nếu ZIP và kho đích đều có tài khoản, hai kho cần dùng cùng mã xác thực nội bộ `admin_salt` để mật khẩu trong bản sao tiếp tục dùng được.

Sau khi yêu cầu xuất hoặc tải lên ZIP được máy chủ xác nhận, có thể đóng trình duyệt. Các tệp chờ xử lý và tải về dùng Upstash nếu có, hoặc dùng kho dữ liệu chính. Space phải đang chạy để xử lý. Khi khởi động lại, yêu cầu chờ được tiếp tục. Lượt nhập bị ngắt giữa chừng hiện **Không rõ**, có thể nhập lại để bổ sung phần còn thiếu. Máy chủ xoá ZIP xuất khi trình duyệt xác nhận đã nhận đủ dữ liệu, lịch sử vẫn được giữ. Tệp đang chờ tải chiếm dung lượng kho trong thời gian đó.

## Giữ dữ liệu Studio khi dựng lại Hugging Face Space

1. Khi Space hiện tại còn chạy, xuất ZIP và kiểm tra CRC bằng `python -m zipfile -t <tệp.zip>`. Kiểm tra ZIP chứa đủ các thư mục bộ dữ liệu, phiên XML và phiên OPS muốn giữ trong `runs/`. Lưu ZIP đầy đủ ở nơi riêng tư vì nó có cả dữ liệu tài khoản.
2. Dùng Storage Bucket **private**. Nếu nạp trước dữ liệu vào bucket, chỉ đưa các thư mục `ace_datasets`, `ace_xml_sessions`, `ace_ops_sessions` từ `runs/` lên gốc bucket. Thêm tệp `.autocvat-storage` ở gốc rồi gắn có quyền ghi tại `/data/autocvat-studio`. Có thể dùng đường dẫn volume khác bằng cách đặt `AUTOCVAT_STUDIO_DATA_DIR` thành đường dẫn tuyệt đối tới thư mục đó. Giữ lại các volume đã gắn trước đó nếu có.
3. Sau khi Space chạy bản mới, mở **Admin → Cấu hình** để kiểm tra trạng thái lưu trên volume. Kiểm tra tên bộ dữ liệu, số ảnh, nhãn và bản nháp trên Studio. Nếu chưa nạp trước các tệp, dùng **Nhập dữ liệu ZIP** để khôi phục từ bản sao đã kiểm tra. Giữ ZIP cục bộ cho đến khi xác minh xong.

Tài khoản, nhật ký và hàng đợi nằm trong kho dữ liệu chính. Volume giữ các tệp Studio. Khi khai báo volume mà ứng dụng không thấy mount hoặc không đọc/ghi được, khởi động báo lỗi để tránh tạo một kho tạm trống ngoài ý muốn. Xem [Storage Buckets](https://huggingface.co/docs/hub/storage-buckets), [cách gắn volume vào Space](https://huggingface.co/docs/hub/main/spaces-storage) và [hạn mức lưu trữ](https://huggingface.co/docs/hub/main/storage-limits).

## Đọc hạn mức và khả dụng

- **Upstash Redis** dùng `UPSTASH_DATABASE_ID`, `UPSTASH_API_EMAIL`, `UPSTASH_API_KEY` để đọc số lệnh, lượt đọc/ghi, dung lượng thực tế và hạn mức từ Developer API. Chọn quyền Read Only khi tạo API key. Khi thiếu cấu hình, giao diện hiển thị phần Redis INFO mà máy chủ hỗ trợ và ghi rõ các số liệu tháng chưa lấy được.
- **Turso** dùng `TURSO_PLATFORM_API_TOKEN` và `TURSO_ORGANIZATION` để đọc mức dùng của toàn tổ chức. Các hạn mức Turso hiển thị theo gói Free tham chiếu. Token dùng truy vấn DB chính không thay thế token Platform API.
- **Hugging Face** dùng `HF_USAGE_TOKEN` nếu cần xem số giây ZeroGPU còn lại của tài khoản sở hữu token. Token cần quyền đọc thông tin sử dụng và thanh toán. Trạng thái Space và loại phần cứng vẫn có thể đọc từ API công khai nếu Space mở công khai.
- **Khả dụng** được đo bằng kiểm tra kết nối và tối đa 100 lượt gọi cơ sở dữ liệu gần nhất mà tiến trình quan sát được. Tổng lượt đọc, ghi, lệnh của tiến trình được tính từ lần khởi động. Chúng khác với số đo tính hạn mức của từng nhà cung cấp. Dung lượng ổ đĩa hiển thị riêng cho phân vùng chứa AutoCVAT trên máy chủ.

## Vị trí đăng nhập

Có thể trỏ `AUTOCVAT_GEOIP_CITY_DB` tới tệp MaxMind City `.mmdb` đã được gắn vào máy chủ. Khi proxy không trả về thành phố, hệ thống dùng tệp này để tra IP tại chỗ. Múi giờ trình duyệt được hiển thị riêng. Vị trí mạng là ước lượng và có thể phản ánh điểm ra của VPN hoặc proxy.
