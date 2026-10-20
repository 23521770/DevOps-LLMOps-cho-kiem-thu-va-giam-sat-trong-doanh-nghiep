# DevSecOps và CI/CD

Luồng hiện hành: [dev → staging → production](../../architecture/environments.md). CI tạo candidate một lần, quality gate trước staging/production, reviewer độc lập trước production; workflow trong source vẫn chưa triển khai luồng này.

**Phụ trách:** Tường Vân; phối hợp Phú về evaluator, Lân về image/identity và Phúc về promotion/GitOps.

| Tài liệu | Nội dung |
|---|---|
| [Git workflow](git-workflow.md) | Nhánh, PR, review và cách phối hợp |
| [Pipeline cơ bản](pipeline.md) | Các bước CI dự kiến và phần mở rộng |
| [Thiết kế CI/CD](ci-cd-design.md) | Security, evaluator contract, gate, artifact và promotion |

Tài liệu này tiếp nhận phần trước đây ở `docs/ci-cd/`. Các workflow thực thi nằm trong `.github/workflows/`; thiết kế không xác nhận pipeline đã hoạt động. Đọc [audit hiện trạng](../../evidence/reports/project-audit-2026-10-16.md) và [kiến trúc chung](../../architecture/overview.md) trước khi tích hợp.
