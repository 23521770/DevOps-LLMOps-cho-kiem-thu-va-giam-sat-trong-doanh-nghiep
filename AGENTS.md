# Quy ước làm việc trong đồ án NT548 nhóm 5

## Đọc và giữ đúng quyết định

- Trước khi thay đổi một phần, đọc code hiện tại, README gần code và tài liệu thiết kế liên quan; kiểm tra Git status để giữ thay đổi của người dùng.
- Nền tảng: AWS, Kubernetes tự quản lý trên ba EC2 (1 control plane + 2 worker), không EKS. Dev/staging/production là ba môi trường ứng dụng dùng chung foundation; Phú quyết định RAG/model/provider.
- Account/credit/sizing là snapshot có ngày trong `docs/architecture/aws-account-constraints.md`; không coi số dư cũ là số dư hiện tại.
- Giữ các tên `infrastructure/terraform/module`, `enviroment`, `docs/engineering/infrastucture`. Trong `docs/` chỉ có sáu thư mục: project, architecture, engineering, evidence, reference, archive.

## Tự động hóa là một phần của việc triển khai

- **Mỗi khi thêm hoặc thay đổi một quy trình triển khai/vận hành có bước chạy tay lặp lại, phải tạo hoặc cập nhật script tương ứng ngay trong cùng đợt làm việc. Không đợi người dùng nhắc lại.**
- Bao gồm các bước chuẩn bị như tạo/kiểm SSH public key, kiểm inputs/toolchain, init/validate/plan, apply theo kế hoạch đã review và xác minh kết quả. Terraform vẫn sở hữu tài nguyên AWS; script điều phối Terraform, không tự dựng lại cùng tài nguyên bằng AWS CLI.
- Bài học chạy tay cần giữ để người dùng hiểu. Sau bài học, bổ sung đường chạy bằng script và liên kết giữa hai cách. Khi tìm thấy lỗi do bước chuẩn bị bị thiếu, cập nhật preflight/thông báo của script cùng hướng dẫn.
- Đặt script cạnh domain nó quản lý; `scripts/` ở gốc chỉ dành cho danh mục/công cụ dùng chung. Đọc `docs/architecture/automation.md` và cập nhật `scripts/README.md`.
- Entry point phải thực sự dùng được, có owner, inputs, tác động, exit code, cách chạy lại và README. Không tạo script placeholder hoặc framework chung khi chưa có nhu cầu.
- Với script có tác động cloud/state/key, kiểm tra các đường lỗi và việc chạy lại bằng fixture/CLI mô phỏng trước. Không dùng tài nguyên AWS thật để thử wrapper nếu chưa có yêu cầu chạy đó.
- Trước khi kết thúc task triển khai, rà soát: code, script, hướng dẫn, bằng chứng kiểm tra đã khớp chưa. Nếu phần chưa chốt nên chưa thể tự động hóa, ghi rõ lý do và phần còn thiếu; không báo đã hoàn tất automation.
- Task chỉ giải thích khái niệm không bắt buộc tạo script mới. Ưu tiên sửa/mở rộng entrypoint đã có cho cùng quy trình.

## Cách phối hợp và giới hạn thực thi

- Giải thích bằng tiếng Việt, theo từng cụm công việc vừa phải, sau đó giải thích file/lệnh và kết quả. Comments tiếng Việt, gọn và đủ hiểu.
- Trong walkthrough hạ tầng hiện tại, người dùng tự chạy Terraform/AWS có tác động và gửi kết quả. Viết code/script và kiểm tra offline được tiếp tục; có script không đồng nghĩa đã được yêu cầu chạy cloud.
- Tách Plan, Apply và Verify; không tự apply sau Plan, tự destroy/force, tắt TLS hoặc đổi sang Paid plan.
- Private key, credentials, state, saved plan và cấu hình local thực phải ở ngoài Git. Private SSH key mới giữ ngoài repo; Terraform chỉ nhận public key, không tạo private key trong state.
- Giữ thay đổi ngoài phạm vi. Không tự commit/push/merge khi chưa có yêu cầu cho đợt hiện tại.
- Báo rõ đã kiểm tra bằng mock/local hay cloud thật, và phần chưa chạy. Tài liệu Draft hoặc một lệnh validate thành công không phải bằng chứng hệ thống đã hoạt động.
