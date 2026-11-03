# DevSecOps và CI/CD

**Phụ trách:** Tường Vân; Phú cung cấp evaluator, Lân image/identity, Phúc promotion/GitOps.

Nguồn thiết kế pipeline đang dùng là [ci-cd-design.md](ci-cd-design.md), theo [dev/staging/production](../../architecture/environments.md). Tiến độ AUT/CI/EVAL/REL theo [checklist chung](../../evidence/README.md).

| Cần làm gì? | Đọc ở đâu? |
|---|---|
| Nhánh, commit, PR và review | [Git workflow](git-workflow.md) |
| Test/security, build candidate, evaluation và promotion | [Thiết kế CI/CD](ci-cd-design.md) |
| Tổ chức script và kiểm local | [Automation design](../../architecture/automation.md), [danh mục lệnh](../../../scripts/README.md), [quality checker](../../../scripts/quality/README.md) |
| Xử lý SSH key cũ bị lộ | [Runbook](leaked-ssh-key-runbook.md) |

CI cơ bản cần cài đúng ứng dụng/dependencies, chạy đúng test và tạo artifact; khi đó mới nối scan, evaluator/gate và promotion. Source workflow automation đã có; cần run GitHub thật để đánh dấu CI đạt. Tên workflow security/evaluation/deploy chưa chứng minh chức năng đang hoạt động.

Bản pipeline Task 2 ngắn trước đây đã chuyển vào [archive](ci-cd-design.md), tránh hai tài liệu cùng hướng dẫn triển khai CI/CD. Chi tiết thiết kế và tiêu chí chỉ cập nhật ở ci-cd-design; kết quả cập nhật tại checklist.

## Jenkins PR/source — Gitleaks gate

Vân viết source/fixture; Phúc review rồi chuẩn bị scanner và chạy trên `ci-linux-1` (job hiện chọn label `ci-linux`). [Jenkinsfile](../../../Jenkinsfile) giữ nguyên Checkout, Root Python tests và RAG prototype tests; thêm Secret scan sau Checkout để gọi [gate](../../../scripts/quality/scan-secrets.py) và để `sh` chặn job khi exit khác 0. Không `catchError`, `returnStatus` bỏ qua lỗi hoặc stage echo placeholder.

Job dùng source checkout và quyền đọc repo đã có. Không thêm AWS/model credentials, kubeconfig, quyền deploy, ECR hoặc Argo. Chạy code PR chỉ trên agent có quyền tối thiểu; gate trong source vẫn cần review thay đổi Jenkinsfile/script trước merge, không tự là enforcement chống PR sửa pipeline. [Issue #8](https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep/issues/8) quản lý CI test/source; task này chỉ nối secret scanning. GitHub Actions security ở [PR #3](https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep/pull/3) không thay cho gate Jenkins và không đổi CD khỏi Argo.

Cài scanner **8.24.2**, kiểm checksum, chạy local/fixture, exit PASS/FAIL/ERROR, vị trí report đã redact, shallow checkout và false positive xem [hướng dẫn source quality](../../../scripts/quality/README.md#secret-scan-cho-jenkins-prsource). Gate quét snapshot tracked HEAD; không quét lịch sử hoặc file local chưa commit. Report nằm ngoài Git, console chỉ nêu tổng số finding và đường dẫn report.

**Chưa chạy job Jenkins, chưa cấu hình trigger PR/required check.** Sau review, Phúc cài scanner vào PATH của user chạy agent nếu cần, tự chạy một build source sạch và một build fixture giả để lấy PASS/FAIL thật. Không dùng credentials thật cho build FAIL. Thiếu scanner hoặc sai version phải báo ERROR yêu cầu cài, không skip. Không coi fixture local hoặc GHA xanh là bằng chứng Jenkins đạt; ghi build URL/commit và kết quả vào [CI-03](../../evidence/README.md#5-cicd-gitops-và-vận-hành--vân-phúc-kiệt) khi thực sự chạy.
