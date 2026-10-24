# Xử lý private key SSH bị lộ

**Owner:** chủ tài khoản/máy còn cho phép khóa; Lân phối hợp hạ tầng, Vân phối hợp Git. **Cập nhật tài liệu:** 22/10/2026. [Lịch sử xử lý 20/10](#incident-2026-10-20) được gộp cuối runbook; chưa phải xác nhận đã đóng sự việc.

Mục tiêu là vô hiệu quyền truy cập của khóa đã lộ, giữ đường truy cập hợp lệ và ngăn tái đưa khóa vào Git. File `.pem` đang xét là khóa SSH; không dùng nó làm bằng chứng rằng AWS IAM access key cũng đã bị lộ.

## 1. Xác định nơi còn chấp nhận khóa

1. Xác nhận đúng AWS account/profile trước khi kiểm tra tài nguyên. Tài khoản của người commit file có thể khác tài khoản đang dùng cho đồ án.
2. Liệt kê key pairs và EC2 ở các region đã bật; kiểm cả instance stopped. Tên file local chỉ là gợi ý về KeyName, không phải bằng chứng hai khóa giống nhau.
3. Khi có key pair cần đối chiếu, dùng public key/fingerprint đúng định dạng. Không gửi private key hoặc ảnh chụp nội dung khóa. AWS phân biệt cách tính fingerprint cho RSA được tạo và được import; có thể lấy public key bằng `describe-key-pairs --include-public-key`. [AWS CLI](https://docs.aws.amazon.com/cli/latest/reference/ec2/describe-key-pairs.html).
4. Chủ máy kiểm những user/máy đã được cài public key thủ công, AMI/bastion hoặc hệ thống ngoài tài khoản hiện tại. Không thấy key pair trong EC2 chưa chứng minh không có public key trong `authorized_keys`.

## 2. Nếu còn máy sử dụng khóa

Thực hiện trên từng đích đã xác minh, bằng phiên quản trị hợp lệ:

1. Chuẩn bị đường truy cập thay thế: khóa mới cho người dùng tương ứng hoặc Session Manager đã kiểm chứng. Khóa mới lưu ngoài repo với quyền file phù hợp; không đưa private key vào log/Git/chat.
2. Giữ phiên quản trị đang có, thêm **public key mới** vào đúng user và kiểm tra đăng nhập từ một phiên mới.
3. Sau khi phiên mới thành công, gỡ đúng entry public key cũ trong `~/.ssh/authorized_keys` của từng user/máy liên quan. Giữ những entry hợp lệ khác.
4. Kiểm tra phương thức mới vẫn dùng được, public key cũ không còn được cho phép, và rà log đăng nhập/thay đổi đáng ngờ trong khoảng thời gian khóa đã lộ. Nếu phát hiện truy cập trái phép, mở rộng điều tra tài khoản/secrets trên máy theo phạm vi thực tế.
5. Rà launch template/configuration, AMI hoặc script cấu hình còn tham chiếu khóa cũ; cập nhật nguồn tạo máy để tránh đưa khóa trở lại. Xử lý key pair cũ trong AWS sau khi xác định các tham chiếu này.

Trình tự thêm khóa mới → kiểm đăng nhập → gỡ khóa cũ theo [hướng dẫn AWS](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/replacing-key-pair.html). **Xóa key pair trong AWS Console không gỡ public key khỏi instance đang có**; phải xử lý trên máy. [AWS: xóa key pair](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/delete-key-pair.html).

## 3. Bỏ private key khỏi phiên bản Git tiếp theo

Trong trường hợp hiện tại, đã chạy từ gốc repo:

```powershell
git rm --cached -- devops-cloudstack-key.pem
```

Lệnh chỉ bỏ theo dõi trong index; file local vẫn còn. `.gitignore` đã chặn các file khóa và cấu hình `.env.*`, giữ `.env.example` làm mẫu. Kiểm tra trước khi commit:

```powershell
git diff --cached --name-status
```

`D devops-cloudstack-key.pem` là bỏ file khỏi snapshot của commit sắp tạo. Không chia sẻ diff chứa nội dung private key bị xóa. Đưa cả thay đổi `.gitignore` vào commit để bảo vệ máy clone sau này; stage các thay đổi khác theo phạm vi cần review.

## 4. Xử lý bản trong lịch sử GitHub

Bỏ theo dõi và commit xóa file không loại nó khỏi commit cũ. Ưu tiên thu hồi quyền của khóa ở nơi sử dụng trước. Sau đó quyết định có cần rewrite history hay không, theo [hướng dẫn GitHub](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository).

Nếu phải scrub history: thống nhất thời điểm với nhóm, kiểm tra refs/PR bị ảnh hưởng, chuẩn bị bản phục hồi được bảo vệ, thử lọc trong checkout riêng và kiểm chứng trước khi cập nhật remote. Các thành viên xử lý clone cũ theo hướng dẫn để không đưa history chứa khóa trở lại. Việc rewrite/force-push cần một thay đổi riêng đã xác định rõ phạm vi; bản khắc phục hiện tại chưa thực hiện bước đó.

## 5. Điều kiện đóng sự việc

- Mọi nơi đã xác định dùng khóa đều đã gỡ quyền của khóa cũ; nơi chưa kiểm được có owner tiếp nhận rõ ràng.
- Người vận hành đăng nhập được bằng phương thức thay thế ở những máy cần duy trì.
- Commit bỏ private key và quy tắc ignore đã lên remote cần bảo vệ.
- Quyết định xử lý history được ghi lại; báo cáo phân biệt phần đã xác minh với phần còn chưa biết.
- Nhóm dùng khóa mới cho các lần triển khai sau, duy trì secret scanning/push protection khi được cấu hình; không tái sử dụng khóa đã lộ.

<a id="incident-2026-10-20"></a>
## 6. Lịch sử trường hợp trong đồ án — 20/10/2026

Phát hiện file devops-cloudstack-key.pem đã nằm trong commit `1f0e2879973015a51865fd2719d737a0ec2b37a8` ngày 12/10 và lịch sử origin/main tại lúc kiểm. Chỉ phân loại marker, không in payload. Người vận hành chưa rõ khóa còn được dùng ở đâu.

Ở working tree main trên nền `d8ea79b4eb0fba9c55e55492cc4ae83f1d0ce144`, đã bỏ key khỏi Git index nhưng giữ file local; ignore chặn key và .env thật, giữ examples. Đây là trạng thái tại lúc xử lý, không khẳng định commit xóa đã lên remote hôm nay.

Sau STS account guard, API chỉ đọc ở **17/17 region đã bật** của account bootstrap trả tổng **0 EC2 và 0 key pair** tại ngày 20/10, gồm cả kiểm instance không chỉ running. TLS vẫn được xác minh bằng CA bundle tạm từ Windows trust store; không sửa AWS config lâu dài. Không kiểm account khác, public key cài thủ công hoặc AMI/máy ngoài AWS. Thử trích public key bị từ chối bởi quyền file; không thay ACL hoặc dùng private key để SSH thử.

Rà trước push cùng ngày: 116 file text theo mẫu không có thêm mẫu secret được tìm; 22 ignore probes và 48 test mô phỏng đạt. Pattern scan snapshot không phải scan toàn Git history hoặc bằng chứng thu hồi quyền khóa.

**Còn mở:** chưa có bằng chứng khóa cũ bị gỡ ở mọi nơi, chưa scrub/rewrite history hoặc force-push. Không có EC2 trong account lúc đó để rotate; cần chủ khóa tiếp nhận phần ngoài phạm vi. Theo dõi tại SEC-01 trong [checklist](../../evidence/README.md), không tick Done chỉ vì file đã ra khỏi snapshot.
