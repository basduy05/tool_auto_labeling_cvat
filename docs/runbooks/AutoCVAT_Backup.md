# Sao lưu AutoCVAT Studio

Trong **Admin → Cấu hình**, Admin toàn quyền có thể xem sức khoẻ cơ sở dữ liệu, máy chủ và trình duyệt, tải ZIP hiện tại, tải bản sao Upstash gần nhất hoặc nhập ZIP.

## Cơ sở dữ liệu

- Nếu chưa có cấu hình Turso, hệ thống tiếp tục dùng bộ `UPSTASH_REDIS_REST_URL` và `UPSTASH_REDIS_REST_TOKEN` đã có. Có thể dùng bộ tên tương đương `KV_REST_API_URL` và `KV_REST_API_TOKEN`.
- Để dùng Turso, đặt `TURSO_DATABASE_URL` và `TURSO_AUTH_TOKEN` trong Secrets của Space. Khi cơ sở dữ liệu Turso còn trống, hệ thống tự chuyển dữ liệu hiện có sang Turso trước lần đọc đầu tiên. Giữ nguyên Secrets của Upstash để bật lịch sao lưu.
- Khi Turso và Upstash cùng được cấu hình, bản sao ZIP mới được tạo mỗi hai giờ trong lúc ứng dụng đang chạy. Sau khi khởi động lại, ứng dụng kiểm tra thời điểm của bản sao gần nhất và sao lưu nếu đã đến hạn.

## Nhập ZIP

ZIP chứa dữ liệu ứng dụng, nhật ký và nhóm dữ liệu Studio trên máy chủ. Phiên đăng nhập và biến môi trường được loại khỏi ZIP. Hãy giữ tệp trong kho riêng tư vì nó chứa thông tin tài khoản và dữ liệu người dùng. Giới hạn hiện tại là 64 MB cho ZIP và 256 MB sau giải nén.

Nhập ZIP bổ sung các tài khoản, nhật ký và nhóm dữ liệu Studio còn thiếu. Kho đích giữ các bản ghi đã có. Nếu ZIP và kho đích đều có tài khoản, hai kho cần dùng cùng mã xác thực nội bộ `admin_salt` để mật khẩu trong bản sao tiếp tục dùng được.

## Vị trí đăng nhập

Có thể trỏ `AUTOCVAT_GEOIP_CITY_DB` tới tệp MaxMind City `.mmdb` đã được gắn vào máy chủ. Khi proxy không trả về thành phố, hệ thống dùng tệp này để tra IP tại chỗ. Múi giờ trình duyệt được hiển thị riêng. Vị trí mạng là ước lượng và có thể phản ánh điểm ra của VPN hoặc proxy.
