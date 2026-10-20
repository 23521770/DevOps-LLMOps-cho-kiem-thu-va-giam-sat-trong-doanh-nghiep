# Khắc phục private key SSH bị lộ — 20/10/2026

**Nguồn phát hiện:** [rà soát trước push](pre-push-review-2026-10-20.md). **Runbook:** [xử lý khóa SSH bị lộ](../../engineering/devsecops/leaked-ssh-key-runbook.md). **Source:** working tree trên `main`, nền `d8ea79b4eb0fba9c55e55492cc4ae83f1d0ce144`.

## 1. Kết quả đã thực hiện

- Chạy `git rm --cached -- devops-cloudstack-key.pem`: file private key đã ra khỏi index; file local vẫn tồn tại và khớp quy tắc ignore. Git sẽ hiển thị staged deletion; chưa commit/push.
- `.gitignore` chặn các file khóa và `.env.*`, giữ `.env.example`; thay đổi bảo vệ này được stage cùng việc bỏ key khỏi Git. Các thay đổi code/docs khác vẫn giữ trạng thái riêng.
- Không xóa file key trên máy, không tạo khóa mới, không sửa EC2, không xóa key pair hoặc thay đổi lịch sử Git trong bước này.

## 2. Kiểm kê AWS chỉ đọc

AWS CLI ban đầu gặp lỗi xác minh chứng chỉ TLS trong phiên thực thi. Kiểm tra tiếp dùng bundle từ các root certificate được Windows tin cậy, chỉ áp dụng cho process con; TLS vẫn được xác minh. Không sửa cấu hình AWS hoặc trust store toàn máy. File public CA tạm được dọn sau lần chạy.

STS xác nhận account hiện tại khớp `aws_account_id` trong inputs bootstrap; không ghi account ID/credentials vào tài liệu. `describe-regions --all-regions` lấy các region đã bật (`opt-in-not-required` hoặc `opted-in`). Ở mỗi region, gọi `describe-key-pairs --include-public-key` và `describe-instances`.

**Kết quả: 17/17 region truy vấn thành công; tổng 0 key pair và 0 EC2 instance**, gồm cả truy vấn không lọc riêng trạng thái running:

```text
ap-northeast-1  ap-northeast-2  ap-northeast-3  ap-south-1
ap-southeast-1  ap-southeast-2  ca-central-1    eu-central-1
eu-north-1     eu-west-1       eu-west-2       eu-west-3
sa-east-1      us-east-1       us-east-2       us-west-1
us-west-2
```

Chi tiết API đã được lưu ở file JSON kiểm kê local ngoài repo: `%TEMP%/nt548-key-incident-inventory-a94aa725c9434cc78c2f190a53056f21.json`; không chứa private key. Đây là snapshot tại thời điểm kiểm tra trong account đã xác minh, không phải kiểm kê mọi tài khoản của các thành viên.

## 3. Giới hạn và bước còn lại

Chưa có đích EC2/key pair trong account này để rotate hoặc xóa. **Không kết luận khóa đã bị thu hồi trên mọi nơi:** vẫn có thể thuộc account khác, đã được cài thủ công trên máy khác hoặc có trong AMI/hệ thống ngoài phạm vi kiểm tra. Cần chủ khóa/người phụ trách nơi sử dụng xác nhận và xử lý theo runbook.

Khóa vẫn tồn tại trong commit cũ `1f0e287` và lịch sử remote. Staged deletion chưa làm thay đổi GitHub. Chưa rewrite/force-push; cần quyết định riêng phối hợp nhóm sau khi xác định phạm vi sử dụng.

Một phép thử trích public key bằng OpenSSH local bị từ chối do quyền file; không thay ACL hay in private key. Việc kiểm kê AWS ở trên không dựa vào suy đoán fingerprint hay chỉ tên file. Không dùng SSH đăng nhập thử vào máy bất kỳ.

Không đổi logic script bootstrap/toolchain trong bước khắc phục này. Bộ 48 test mô phỏng đã chạy ở [lần rà soát trước push](pre-push-review-2026-10-20.md); không coi chúng là phép thử thu hồi SSH key. Kiểm tra lần này tập trung vào trạng thái index, file local/ignore và các API chỉ đọc được nêu ở trên.
