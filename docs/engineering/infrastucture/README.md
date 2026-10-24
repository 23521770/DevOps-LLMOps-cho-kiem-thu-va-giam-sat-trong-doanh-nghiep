# IaC và hạ tầng AWS

**Phụ trách:** Trần Nguyễn Lân; Phúc review cluster/GitOps/recovery, Kiệt phối hợp chi phí.

Nền tảng: một foundation AWS, ba EC2 tự quản lý Kubernetes, không EKS; ba môi trường ứng dụng dùng chung cluster. [Hiện trạng và việc kế tiếp](../../evidence/README.md) là nguồn theo dõi INF/AUT/K8S; README này chỉ dẫn thiết kế và cách chạy.

## Đọc để triển khai

| Việc | Nguồn cần đọc |
|---|---|
| Hiểu network, quyền và topology | [Network design](network-design.md), [AWS constraints](../../architecture/aws-account-constraints.md), [ba môi trường](../../architecture/environments.md) |
| Tạo/kết nối S3 state | [Bootstrap walkthrough](../../../infrastructure/terraform/bootstrap/README.md), [script](../../../infrastructure/terraform/bootstrap/scripts/README.md) |
| Network và ba EC2 Ubuntu | [Terraform README](../../../infrastructure/terraform/README.md), [shared root](../../../infrastructure/terraform/enviroment/shared/README.md), [compute walkthrough](../../../infrastructure/terraform/enviroment/shared/compute.md) |
| Chạy lại hoặc kiểm hạ tầng | [Danh mục task](../../../scripts/README.md), [shared scripts và recovery](../../../infrastructure/terraform/enviroment/shared/scripts/README.md) |
| Kiểm node trước Ansible | [Node preflight](../../../infrastructure/kubernetes/README.md) |
| Cấu hình OS và bootstrap cluster | [Thiết kế Ansible](ansible-bootstrap.md), [baseline Kubernetes](kubernetes-on-ec2.md) |

Ansible quản lý OS, runtime và chuẩn bị Kubernetes; nguồn thiết kế và README cạnh code ghi phạm vi đã có. Kết quả remote, local tests và phần chưa chạy giữ tại [checklist](../../evidence/README.md); cluster còn cần triển khai/nghiệm thu. [Hướng dẫn chạy](../../../infrastructure/kubernetes/README.md#5-ansible-cụm-a-controller-inventory-và-kết-nối). Public network một AZ là profile lab đã chốt; đối soát máy hiện tại trước khi triển khai tiếp.

## Học thêm và đối chiếu

[Terraform practical guide](../../reference/terraform-practical-guide.md) là bài học dài và HCL minh họa; source triển khai thật nằm trong infrastructure/terraform. [Lý do thay thế phương án EKS](../../archive/README.md#platform) giữ dưới dạng tóm tắt quyết định, không giữ thêm bản thiết kế cũ.

Thiết kế liên phần theo [overview](../../architecture/overview.md); lịch/owner theo [execution plan](../../project/execution-plan.md). Giữ tên thư mục `infrastucture` theo quyết định của repo.
