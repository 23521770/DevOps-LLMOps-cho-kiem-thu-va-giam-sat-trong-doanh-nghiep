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
