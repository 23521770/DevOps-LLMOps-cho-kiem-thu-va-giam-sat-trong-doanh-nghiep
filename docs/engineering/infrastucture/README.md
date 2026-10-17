# IaC và hạ tầng AWS

**Phụ trách:** Trần Nguyễn Lân; phối hợp Phúc về GitOps/restore và Kiệt về sizing/chi phí.

Giữ tên thư mục hiện có `infrastucture` theo cấu trúc nhóm đang sử dụng. Đây là nơi đặt tài liệu triển khai Terraform, Docker/runtime, VPC/EKS/IAM/storage và backup khi các phần được thực hiện.

- Đọc [topology AWS/EKS trong kiến trúc chung](../../architecture/overview.md#12-topology-aws-và-triển-khai-trên-eks).
- Áp dụng [Free account plan và $200 credit](../../architecture/aws-account-constraints.md).
- Đối chiếu [kế hoạch bàn giao](../../project/execution-plan.md) và [hiện trạng đã kiểm tra](../../evidence/reports/project-audit-2026-10-16.md).

README này là trang điều hướng, chưa phải hướng dẫn triển khai hoặc xác nhận hạ tầng. Khi bổ sung, ghi environment/region, commit/config, lệnh, kết quả, chi phí và giới hạn; không đưa credentials/state có secret vào tài liệu.
