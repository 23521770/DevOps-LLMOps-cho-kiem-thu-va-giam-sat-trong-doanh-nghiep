# GitOps, SRE và phục hồi

Thiết kế mới: [ba môi trường, ba Argo Applications/AppProjects](../../architecture/environments.md), policy/data/bindings riêng và acceptance ENV-01–ENV-12. Thử lỗi node/cluster ảnh hưởng cả ba, cần lịch bảo trì riêng.

**Phụ trách:** Phan Đình Phúc; phối hợp Lân về runtime/storage, Phú về health/query và Kiệt về đo lường/cảnh báo.

| Tài liệu | Nội dung |
|---|---|
| [Kiến trúc SRE](sre-architecture.md) | Ranh giới phục vụ, health, SLI/SLO, GitOps và recovery |
| [Health checks](health-checks.md) | Live/ready/startup, dependency diagnostics và kế hoạch kiểm tra |
| [Reliability strategy](reliability-strategy.md) | Error budget, cảnh báo, incident và thử nghiệm phục hồi |

Ba tài liệu trên được gom từ `docs/sre/` để cùng nằm trong phạm vi GitOps/SRE của nhóm. Luồng Argo CD, rollout và rollback dùng [kiến trúc chung](../../architecture/overview.md#11-gitops-rollout-và-rollback). Đây vẫn là thiết kế cần nghiệm thu; xem [hiện trạng](../../evidence/reports/project-audit-2026-10-16.md) và [giới hạn AWS](../../architecture/aws-account-constraints.md).
