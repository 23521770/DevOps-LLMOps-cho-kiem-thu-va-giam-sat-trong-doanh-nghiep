# Quy ước làm việc trong đồ án NT548 nhóm 5

## Đọc và giữ đúng quyết định

- Trước khi thay đổi một phần, đọc code hiện tại, README gần code và tài liệu thiết kế liên quan; kiểm tra Git status để giữ thay đổi của người dùng.
- Nền tảng: AWS, Kubernetes tự quản lý trên ba EC2 (1 control plane + 2 worker), không EKS. Dev/staging/production là ba môi trường ứng dụng dùng chung foundation; Phú quyết định RAG/model/provider.
- Phân lớp triển khai: Terraform quản lý AWS; Ansible chạy từ Ubuntu WSL cấu hình OS/runtime và bootstrap Kubernetes; Argo CD quản lý objects/workload sau handoff. Thiết kế nguồn ở `docs/engineering/infrastucture/ansible-bootstrap.md`; chưa coi playbook đã có chỉ vì đã chọn công cụ.
- Account/credit/sizing là snapshot có ngày trong `docs/architecture/aws-account-constraints.md`; không coi số dư cũ là số dư hiện tại.
- Giữ các tên `infrastructure/terraform/module`, `enviroment`, `docs/engineering/infrastucture`. Trong `docs/` chỉ có sáu thư mục: project, architecture, engineering, evidence, reference, archive.

## Giữ tài liệu gọn và có một nguồn trạng thái

- `docs/README.md` chỉ điều hướng; tiến độ và nghiệm thu dùng checklist có ID/owner/ngày/bằng chứng tại `docs/evidence/README.md`. Kế hoạch/tiêu chí thiết kế không tự đổi thành kết quả đã đạt.
- Mỗi đợt kiểm tra thông thường cập nhật checklist/nhật ký trong file hiện có; không tạo thêm Markdown audit/validation/pre-push theo ngày. Log lặp lại dùng artifact của run hoặc nơi local ngoài Git, không chứa secrets.
- Chỉ thêm tài liệu khi có câu hỏi/người đọc/owner riêng. Incident hoặc quyết định lớn có thể có bản ghi riêng; lịch sử cần giữ được gộp theo chủ đề trong `docs/archive/reports/`. Bài học/ví dụ dài nằm ở `docs/reference/`, hướng dẫn chạy thật ở README cạnh code.
- Ưu tiên gộp/xóa tài liệu trùng hoặc bị thay thế, không chỉ chuyển sang archive để số file tiếp tục tăng. Trước khi xóa, đưa thông tin riêng còn cần sang nguồn chính, cập nhật link/anchor và kiểm tra phạm vi; không sinh README chuyển hướng thay cho file đã xóa.
- Mỗi domain có README hướng dẫn chính; lib/setup không cần README riêng khi nội dung đã có ở README cha. README chuyên môn dẫn về checklist thay vì sao chép tiến độ vào nhiều nơi.

## Tự động hóa là một phần của việc triển khai

- **Mỗi khi thêm hoặc thay đổi một quy trình triển khai/vận hành có bước chạy tay lặp lại, phải tạo hoặc cập nhật script tương ứng ngay trong cùng đợt làm việc. Không đợi người dùng nhắc lại.**
- Bao gồm các bước chuẩn bị như tạo/kiểm SSH public key, kiểm inputs/toolchain, init/validate/plan, apply theo kế hoạch đã review và xác minh kết quả. Terraform vẫn sở hữu tài nguyên AWS; script điều phối Terraform, không tự dựng lại cùng tài nguyên bằng AWS CLI.
- Bài học chạy tay cần giữ để người dùng hiểu. Sau bài học, bổ sung đường chạy bằng script và liên kết giữa hai cách. Khi tìm thấy lỗi do bước chuẩn bị bị thiếu, cập nhật preflight/thông báo của script cùng hướng dẫn.
- Đặt script cạnh domain nó quản lý; `scripts/` ở gốc chỉ dành cho danh mục/công cụ dùng chung. Đọc `docs/architecture/automation.md` và cập nhật `scripts/README.md`.
- `ops.ps1` ở gốc là điểm gọi ngắn dùng chung; ưu tiên hướng dẫn task đã có qua giao diện này. Logic ở script/playbook domain. Khi thêm route phải cập nhật help, danh mục, README và fixture tests; không tạo lệnh deploy/health placeholder hoặc nhận command string tùy ý.
- Checker laptop nằm trong `scripts/setup/`, checker source trong `scripts/quality/`; các file Common chỉ nạp thư viện private ở `lib/` của domain. Runners PowerShell hiện không dùng Pester; không đổi đuôi `.Tests.ps1` nếu chưa chuyển framework. Dùng tham số `AwsProfile`, giữ alias `Profile` khi cần tương thích, tránh gán vào biến tự động `$PROFILE`.
- Entry point phải thực sự dùng được, có owner, inputs, tác động, exit code, cách chạy lại và README. Không tạo script placeholder hoặc framework chung khi chưa có nhu cầu.
- Với script có tác động cloud/state/key, kiểm tra các đường lỗi và việc chạy lại bằng fixture/CLI mô phỏng trước. Không dùng tài nguyên AWS thật để thử wrapper nếu chưa có yêu cầu chạy đó.
- Trước khi kết thúc task triển khai, rà soát: code, script, hướng dẫn, bằng chứng kiểm tra đã khớp chưa. Nếu phần chưa chốt nên chưa thể tự động hóa, ghi rõ lý do và phần còn thiếu; không báo đã hoàn tất automation.
- Task chỉ giải thích khái niệm không bắt buộc tạo script mới. Ưu tiên sửa/mở rộng entrypoint đã có cho cùng quy trình.
- Với OS/Kubernetes, playbook/roles Ansible là automation của domain; không bắt buộc thêm wrapper PowerShell/Bash chỉ để gọi playbook. Khi người dùng yêu cầu cập nhật tài liệu trước, chỉ sửa tài liệu và giữ code/playbook trong trạng thái chưa triển khai.

## Cách phối hợp và giới hạn thực thi

- Giải thích bằng tiếng Việt, theo từng cụm công việc vừa phải, sau đó giải thích file/lệnh và kết quả. Comments tiếng Việt, gọn và đủ hiểu.
- Trong walkthrough hạ tầng hiện tại, người dùng tự chạy Terraform/AWS có tác động và gửi kết quả. Viết code/script và kiểm tra offline được tiếp tục; có script không đồng nghĩa đã được yêu cầu chạy cloud.
- Tách Plan, Apply và Verify; không tự apply sau Plan, tự destroy/force, tắt TLS hoặc đổi sang Paid plan.
- Private key, credentials, state, saved plan và cấu hình local thực phải ở ngoài Git. Private SSH key mới giữ ngoài repo; Terraform chỉ nhận public key, không tạo private key trong state.
- Giữ thay đổi ngoài phạm vi. Không tự commit/push/merge khi chưa có yêu cầu cho đợt hiện tại.
- Báo rõ đã kiểm tra bằng mock/local hay cloud thật, và phần chưa chạy. Tài liệu Draft hoặc một lệnh validate thành công không phải bằng chứng hệ thống đã hoạt động.
