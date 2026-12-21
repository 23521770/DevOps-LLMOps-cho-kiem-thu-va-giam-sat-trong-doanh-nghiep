# Ngày 1 — Terraform Azure

## Phạm vi
Tạo riêng hạ tầng Azure tại India South Central, không sửa môi trường AWS cũ.
Ba VM Linux Standard_B2as_v2 (2 vCPU, 8 GiB RAM mỗi máy) dùng Ubuntu 24.04 LTS:
- control-plane: 10.0.1.10
- worker-1: 10.0.1.11
- worker-2: 10.0.1.12

Mỗi máy có một IP công cộng Standard tĩnh, một NIC và ổ OS Standard SSD 32 GiB.
NSG chỉ mở SSH từ địa chỉ IPv4 /32 của quản trị viên, cho phép giao tiếp trong subnet giữa các node và chặn các kết nối inbound khác. Không tạo NAT Gateway hay Load Balancer. Không mở Jenkins, Kubernetes API, Grafana hoặc NodePort ra Internet; có thể dùng SSH tunnel khi cần.
Các VM chưa cài Kubernetes, Ansible, Jenkins, Argo CD, RAG hoặc monitoring.

## Kiểm tra trước khi chạy (PowerShell tại thư mục repo)

```powershell
git status
git branch --show-current
az account show -o table
az vm list-skus --location indiasouthcentral --resource-type virtualMachines --size Standard_B2as_v2 --all -o table
az vm list-usage --location indiasouthcentral -o table | Select-String "Total Regional vCPUs|Basv2|Virtual Machines"
az vm image show --location indiasouthcentral --urn Canonical:ubuntu-24_04-lts:server:latest -o table
```

Đảm bảo có ít nhất 6 vCPU regional còn trống và 6 vCPU Basv2 còn trống. SKU không bị hạn chế ở location. Kiểm tra Microsoft.Compute và Microsoft.Network đã Registered.
SKU/quota không bảo đảm việc cấp phát thành công: vẫn có thể gặp giới hạn dung lượng hoặc policy của subscription.

## Khai báo thông tin kết nối trong phiên PowerShell hiện tại

```powershell
$key = "$HOME\.ssh\nt548-azure"
Test-Path "$key.pub"
$env:TF_VAR_ssh_public_key = (Get-Content "$key.pub" -Raw).Trim()
$env:ARM_SUBSCRIPTION_ID = (az account show --query id -o tsv).Trim()
$env:TF_VAR_admin_ssh_cidr = "$(Invoke-RestMethod 'https://api.ipify.org')/32"
```

Test-Path phải trả về True. Azure CLI phải đang đăng nhập đúng Azure for Students.
Không đưa private key, state hay plan vào GitHub. Nếu IP mạng thay đổi, cập nhật biến CIDR rồi chạy lại plan và xem xét thay đổi NSG.

## Terraform Plan (chưa tạo tài nguyên)

```powershell
cd infrastructure/terraform/enviroment/azure
terraform version
terraform fmt -check
terraform init
terraform validate
terraform plan -out=tfplan
```

Kỳ vọng lần đầu trên state mới: 14 to add, 0 to change, 0 to destroy (gồm 5 tài nguyên mạng/resource group, 3 public IP, 3 NIC, 3 VM; OS disk do VM tạo).
Nếu lỗi ở bất kỳ lệnh nào, dừng lại và kiểm tra trước khi chạy lệnh tiếp theo.
Kiểm tra plan: đúng India South Central, 3 VM, đúng size, không có tài nguyên AWS và không có hành động destroy ngoài dự kiến.

**Dừng ở đây. Chưa chạy terraform apply.** Apply sẽ tạo tài nguyên tiêu tốn Azure credit. VM, disk, public IP và lưu lượng có thể tính phí. Việc deallocate VM chỉ dừng phần compute; disk/IP vẫn có thể phát sinh phí. Sau khi được duyệt plan mới triển khai.

## Ghi chú
- Dùng local state cho giai đoạn demo. Giữ state an toàn và không xóa khi còn tài nguyên; sau này có thể chuyển sang remote backend.
- Ubuntu image đặt latest, nên pin phiên bản nếu cần tái lập chính xác.
- Tên thư mục enviroment theo cấu trúc repo cũ.
- Tổng 6 vCPU dùng hết quota regional hiện đã ghi nhận, chưa tính workload VM bổ sung.
- B-series là burstable; cần theo dõi CPU credits và disk usage khi chạy Jenkins, Kubernetes và hệ thống giám sát.
- Tài liệu: https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs
- Ubuntu URN: https://ubuntu.com/azure/docs/azure-how-to/find-ubuntu-images/

## Ổ CI hiện hữu (worker-2)

Đã đối chiếu Azure CLI: nt548-worker-2-ci-data, LUN 0, 64 GiB, StandardSSD_LRS, caching None.
File ci-disk.tf mô tả disk và association. Mặc định manage_existing_ci_disk=false, không quản lý hoặc tạo thêm disk.
Chỉ bật quản lý sau khi đã xác nhận đúng subscription, đúng state đang quản lý 3 VM, sao lưu state ngoài Git và review resource ID. **Không apply plan có create/replace/destroy disk hiện hữu.**

Lệnh chỉ đọc để xem ID (WSL):
```bash
az disk show -g NT548-AZURE-RG -n nt548-worker-2-ci-data --query id -o tsv
az vm show -g NT548-AZURE-RG -n nt548-worker-2 --query id -o tsv
terraform state list
```

Việc import disk/attachment là thao tác ghi state riêng cần được duyệt trước. Khi được duyệt, bật TF_VAR_manage_existing_ci_disk=true trong đúng phiên làm việc rồi import chính ID disk hiện hữu vào azurerm_managed_disk.ci_data[0] và ID attachment (VM ID + /dataDisks/nt548-worker-2-ci-data) vào azurerm_virtual_machine_data_disk_attachment.ci_data[0]. Sau đó review terraform plan; không chạy Apply nếu có thay đổi ngoài dự kiến. Không chuyển lại flag false sau khi đã import.
