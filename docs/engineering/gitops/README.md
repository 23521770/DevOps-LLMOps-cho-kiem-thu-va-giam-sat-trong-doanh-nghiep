# GitOps, SRE và phục hồi

**Phụ trách:** Phan Đình Phúc; Lân sở hữu foundation/cluster/storage, Phú API/KB, Kiệt telemetry và Vân CI/gate/promotion. Trạng thái ENV/REL/OBS theo [checklist chung](../../evidence/README.md).

<a id="reliability-contract"></a>
## Ranh giới và hợp đồng cần giữ

- Ưu tiên journey hỏi đáp /ask; ingestion có kiểm soát, queue/worker chỉ thêm khi cần. Một khối logic không bắt buộc là một microservice.
- Tách process health, khả năng phục vụ request, chất lượng câu trả lời và GitOps sync; một tín hiệu đạt không thay các tín hiệu còn lại.
- Terraform quản lý AWS; Ansible bootstrap OS/cluster; Argo CD nhận desired state workload sau handoff. Rollback qua Git về bộ image/config/KB tương thích, không chỉ đổi image.
- Ba app env dùng chung cluster ba EC2; labels, RBAC/data/network/quota và approval phải được kiểm. Lỗi node/CNI/etcd ảnh hưởng cả cluster, cần maintenance drill riêng.
- Phúc định nghĩa health/SLO/recovery và nghiệm thu end-to-end; Phú tích hợp health trong app; Kiệt cung cấp metrics/alert datasource. SLO là mục tiêu đề xuất cho đến khi nhóm chốt và có phép đo.

## Chọn một nguồn cho từng phần

| Cần thiết kế gì? | Nguồn chính |
|---|---|
| Flow tích hợp, rollout và rollback | [Overview §11](../../architecture/overview.md#11-gitops-rollout-và-rollback), [CI/CD](../devsecops/ci-cd-design.md) |
| Ba môi trường và approval/isolation | [Environments](../../architecture/environments.md) |
| HTTP live/ready/startup, diagnostics, probe tests | [Health checks](health-checks.md) |
| SLI/SLO, error budget, alerts, incident, chaos/recovery | [Reliability strategy](reliability-strategy.md) |
| OS/cluster, etcd/PKI và tài nguyên lab | [Baseline](../infrastucture/kubernetes-on-ec2.md), [Ansible](../infrastucture/ansible-bootstrap.md), [AWS constraints](../../architecture/aws-account-constraints.md) |

Bản SRE architecture tổng hợp trước đây được gộp vào trang này và các nguồn trên để tránh lặp cùng sơ đồ, health contract, SLO và timeline. Lịch/người bàn giao dùng [execution plan](../../project/execution-plan.md); tiêu chí thiết kế không tự chứng minh đã triển khai.

## Cấu hình và bí mật RAG

`.env` thật dành cho máy developer và không commit. Trên cluster, cấu hình không nhạy cảm dự kiến nằm trong ConfigMap; credential provider được bootstrap bằng Ansible thành Secret riêng theo namespace. Workload GitOps chỉ tham chiếu Secret, không lưu giá trị trong Git. Hướng dẫn Plan/Apply/Verify và giới hạn bảo mật nằm tại [bootstrap Secret RAG](../../../infrastructure/kubernetes/README.md#22-bootstrap-secret-provider-cho-rag). Có Secret không đồng nghĩa đã có RAG Deployment hay model được nghiệm thu.
