# Infrastructure hiện tại: Azure

## Kiến trúc đã đối chiếu

| VM | IP nội bộ | Vai trò |
| --- | --- | --- |
| nt548-control-plane | 10.0.1.10 | Kubernetes control plane |
| nt548-worker-1 | 10.0.1.11 | Workload |
| nt548-worker-2 | 10.0.1.12 | Workload, Jenkins Agent ci-linux-1 và rootless BuildKit |

Resource group NT548-AZURE-RG, region indiasouthcentral, Ubuntu 24.04, Standard_B2as_v2.
Worker-2 có managed disk nt548-worker-2-ci-data (64 GiB, LUN 0, StandardSSD_LRS, caching None).
Mount ext4 /mnt/nt548-ci; bind mounts /var/lib/jenkins-agent và /var/lib/nt548-buildkit.

- [Terraform Azure](terraform/enviroment/azure/README.md): khai báo VM, VNet/NSG và tùy chọn quản lý disk hiện hữu (import trước).
- [Kubernetes Ansible](kubernetes/README.md): bootstrap mới và kiểm tra cụm hiện tại.
- [Jenkins Ansible](jenkins/README.md): kiểm tra Agent/BuildKit và setup có kiểm soát.
- [Vận hành hệ thống](../README_AZURE.md): Jenkins, GHCR, Argo CD, dashboard.

## Inventory local

Chạy trong WSL từ gốc repo. Chỉ tạo nếu chưa có hosts.yml; không ghi đè inventory live.

```bash
for domain in kubernetes jenkins; do
  dir="infrastructure/$domain/ansible/inventories/azure"
  test -e "$dir/hosts.yml" || (umask 077; cp "$dir/hosts.yml.example" "$dir/hosts.yml")
done
```

Điền địa chỉ SSH/Tailscale thực tế của từng VM vào trường ansible_host; duy trì IP private cố định và tên VM đúng như trên. Jenkins sử dụng cùng địa chỉ SSH của worker-2, không có VM CI thứ tư. Không commit hosts.yml, private key, token hoặc Terraform state.
Xác minh fingerprint SSH và nạp key `ssh-add ~/.ssh/nt548-azure` trong ssh-agent trước khi kết nối.

## Kiểm tra không thay đổi hệ thống

```bash
cd infrastructure/kubernetes/ansible
ansible-inventory --graph
ansible-playbook playbooks/90-azure-maintenance.yml
cd ../../jenkins/ansible
ansible-inventory --graph
ansible-playbook playbooks/30-azure-ci-storage.yml
ansible-playbook playbooks/31-azure-agent-maintenance.yml
```

Nếu bất kỳ kiểm tra nào lỗi, dừng và đối chiếu, không tự sửa disk/service. Xác minh Jenkins UI ci-linux-1 Online và chạy pipeline thử sau review. Các playbook 00–68 phục vụ bootstrap/recovery có kiểm soát hoặc GitOps nền tảng, không chứng minh tất cả đã được chạy trên cụm Azure hiện tại.

## Phạm vi dọn dẹp
Loại bỏ Terraform AWS/EC2, ECR, EBS, ESO AWS, playbook danh tính CI Sydney và các helper/test gắn với chúng trong infrastructure. Các script CI và manifest GitOps ngoài phạm vi không bị thay đổi vì đang vận hành. AWS Bedrock là LLM provider vẫn có thể được dùng từ Azure, không phải hạ tầng EC2. Lịch sử AWS còn trong nhánh archive/main-aws-20261221 và lịch sử Git. 
