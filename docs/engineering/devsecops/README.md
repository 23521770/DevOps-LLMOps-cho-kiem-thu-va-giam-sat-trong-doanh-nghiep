# DevSecOps và CI/CD

Luồng hiện hành: [dev → staging → production](../../architecture/environments.md). CI tạo candidate một lần, quality gate trước staging/production, reviewer độc lập trước production; workflow trong source vẫn chưa triển khai luồng này.

**Phụ trách:** Tường Vân; phối hợp Phú về evaluator, Lân về image/identity và Phúc về promotion/GitOps.

| Tài liệu | Nội dung |
|---|---|
| [Git workflow](git-workflow.md) | Nhánh, PR, review và cách phối hợp |
| [Pipeline cơ bản](pipeline.md) | Các bước CI dự kiến và phần mở rộng |
| [Thiết kế CI/CD](ci-cd-design.md) | Security, evaluator contract, gate, artifact và promotion |
| [Kiến trúc automation](../../architecture/automation.md) | Nơi đặt script, hợp đồng lệnh, phân quyền quản lý và tích hợp CI |
| [Xử lý private key SSH bị lộ](leaked-ssh-key-runbook.md) | Tìm nơi sử dụng, thay/gỡ quyền khóa cũ, bảo vệ Git và phối hợp xử lý history |

[Danh mục script dùng chung](../../../scripts/README.md) có checker theo scope và các entrypoint bootstrap. Checker đã có code; chưa nối vào workflow CI. Vân duy trì danh mục/quy ước cùng owner chuyên môn.

Tài liệu này tiếp nhận phần trước đây ở `docs/ci-cd/`. Các workflow thực thi nằm trong `.github/workflows/`; thiết kế không xác nhận pipeline đã hoạt động. Đọc [audit hiện trạng](../../evidence/reports/project-audit-2026-10-16.md) và [kiến trúc chung](../../architecture/overview.md) trước khi tích hợp.
