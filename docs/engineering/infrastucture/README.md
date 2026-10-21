# IaC và hạ tầng AWS

Đọc [thiết kế ba môi trường](../../architecture/environments.md) trước: một AWS foundation/state dùng chung, ba app namespaces do GitOps sở hữu; không nhân ba root dựng cluster. Terraform practical guide đã đổi root ví dụ thành `infra/environments/shared/`.

**Phụ trách:** Trần Nguyễn Lân; phối hợp Phúc về GitOps/restore và Kiệt về sizing/chi phí.

Giữ tên thư mục hiện có `infrastucture` theo cấu trúc nhóm đang sử dụng. Quyết định ngày 20/10/2026: Kubernetes tự quản lý trên ba EC2 (1 control plane + 2 worker), bỏ EKS; giữ AWS và Argo CD. Đây là nơi đặt thiết kế Terraform, Docker/runtime, VPC/EC2/Kubernetes/IAM/storage và backup.

## Tài liệu thiết kế

- [Code bootstrap và walkthrough thực tế](../../../infrastructure/terraform/bootstrap/README.md): S3 backend, local→remote state, account/IAM guardrails và checklist nghiệm thu. Người vận hành đã chạy tay đến `No changes`; [script PowerShell](../../../infrastructure/terraform/bootstrap/scripts/README.md) gom các bước, có kiểm tra CLI mô phỏng riêng. [Báo cáo kiểm tra](../../evidence/reports/bootstrap-validation-2026-10-20.md).
- [Học Terraform qua hạ tầng ba EC2](terraform-practical-guide.md): đủ 10 phần về execution model, repository/modules, HCL theo từng file, state/backend, walkthrough và hướng nâng cấp production. Code nằm trong tài liệu; chưa triển khai AWS.
- [Baseline Kubernetes trên ba EC2](kubernetes-on-ec2.md): vai trò ba máy, Ubuntu 24.04 và m7i-flex.large đã chọn; Kubernetes/runtime/CNI và capacity ứng dụng còn cần nghiệm thu.
- [Thiết kế mạng Kubernetes/EC2 cho lab](network-design.md): public subnet một AZ, IGW/routes/SG đã apply theo log người vận hành; giới hạn và kiểm tra kết nối khi có EC2.
- [Tạo ba EC2 Ubuntu, từng file và lệnh chạy](../../../infrastructure/terraform/enviroment/shared/compute.md): code compute, key SSH mới, plan dự kiến bốn tài nguyên, chi phí 4 giờ/ngày và vòng đời stop/start. **Code đã viết, chưa apply.** [Discovery AWS ngày 21/10](../../evidence/reports/compute-discovery-2026-10-21.md).
- [Bản nháp mạng EKS trước đây](../../archive/network-design-eks-2026-10-17.md) và [ngân sách EKS trước đây](../../archive/aws-account-constraints-eks-2026-10-16.md) được giữ để đối chiếu; không dùng làm cấu hình hiện hành.

## Tài liệu liên quan

- Đọc [topology AWS/Kubernetes trên EC2 trong kiến trúc chung](../../architecture/overview.md#12-topology-aws-và-kubernetes-tự-quản-lý-trên-ec2).
- Áp dụng [Free account plan và $200 credit](../../architecture/aws-account-constraints.md).
- Đối chiếu [kế hoạch bàn giao](../../project/execution-plan.md) và [hiện trạng đã kiểm tra](../../evidence/reports/project-audit-2026-10-16.md).

README này là trang điều hướng, chưa phải hướng dẫn triển khai hoặc xác nhận hạ tầng. Khi bổ sung, ghi environment/region, commit/config, lệnh, kết quả, chi phí và giới hạn; không đưa credentials/state có secret vào tài liệu.
