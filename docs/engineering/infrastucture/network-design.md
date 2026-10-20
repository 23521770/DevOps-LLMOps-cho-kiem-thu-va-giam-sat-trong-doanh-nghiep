# Thiết kế mạng Kubernetes tự quản lý trên EC2

**Bổ sung ba môi trường:** cùng foundation VPC/ba EC2, ba app namespaces theo [environments.md](../../architecture/environments.md). Không bắt buộc thêm ba VPC/subnet/NAT để có dev/staging/production. Cần NetworkPolicy có CNI enforcement: default deny cross-env, allow đúng DNS/dependency/telemetry/egress; SG node không thay policy theo namespace. Fault node/CNI/SG ảnh hưởng chung cả ba môi trường.

**Cập nhật:** 20/10/2026. Owner: Lân; Phúc review Kubernetes/GitOps/truy cập, Kiệt review chi phí, Vân/Phú bàn giao nhu cầu kết nối.

**Quyết định nền tảng đã chốt:** ba EC2 tổng cộng, 1 control plane + 2 worker, Argo CD; bỏ EKS. **Thiết kế network:** Draft, public/private và số AZ chưa chốt. Chưa triển khai AWS trong lần cập nhật này.

## 1. Ranh giới quyết định

Đọc [baseline ba EC2](kubernetes-on-ec2.md) trước. Cụm tự quản lý không có yêu cầu tối thiểu hai AZ như EKS. VPC/subnet/route/SG vẫn cấu hình trên AWS; runtime/CNI/CoreDNS và Kubernetes API do nhóm vận hành.

Bản EKS trước đây được giữ trong [archive](../../archive/network-design-eks-2026-10-17.md). Hai public + hai private subnet là một phương án tham khảo, không tự chuyển thành yêu cầu cho ba EC2. Distro/version, CNI, instance type và provider/model chưa được chọn trong tài liệu mạng này.

## 2. Hai profile cần so sánh

| Profile | Bố trí | Đường Internet/quản trị | Đánh đổi |
|---|---|---|---|
| Public EC2 cho lab | Ba EC2 ở public subnet; giao tiếp nội bộ qua private IP | IGW/route/public IP phù hợp; inbound giới hạn nguồn và port | Giảm nhu cầu NAT riêng nhưng vẫn có phí IPv4; không công khai database/admin Services |
| Private EC2 | Ba EC2 ở private subnet; public subnet chỉ cho thành phần cần ra/vào | Có đường quản trị từ VPC/mạng kết nối và egress đã chọn | NAT/endpoints/đường quản trị có thể thêm chi phí và tài nguyên |

Public subnet có route trực tiếp tới IGW; private subnet không có route trực tiếp đó. Loại subnet được quyết định bởi routing, không phải tên Terraform. Security group và authentication vẫn cần trong cả hai profile. [AWS subnet types](https://docs.aws.amazon.com/vpc/latest/userguide/configure-subnets.html).

**Chưa apply profile nào trước khi Lân/Kiệt ghi region, số giờ, cost và xác minh Free account plan cho từng dịch vụ.** Không chọn private subnet rồi mặc định Internet vẫn hoạt động, hoặc chọn public subnet rồi mở tất cả cổng. Ràng buộc ngân sách dùng [AWS constraints](../../architecture/aws-account-constraints.md).

## 3. Danh sách tài nguyên mạng

| Tài nguyên/cấu hình | Phạm vi |
|---|---|
| VPC | Một VPC lab, DNS support/hostnames và CIDR không trùng mạng liên quan |
| Subnet/AZ | Theo profile; số AZ và placement của control plane/workers cần ghi riêng |
| Route tables + associations | Mỗi subnet liên kết đúng bảng; default route theo đường ra đã chọn |
| Internet Gateway | Khi profile có public subnet cần dùng Internet |
| Security groups/rules | Control plane, workers và ingress nếu có; phân nguồn quản trị với nguồn node-to-node |
| Public IP/EIP | Theo profile và thành phần cụ thể; có cost/lifecycle, không tạo mặc định cho private nodes |
| NAT hoặc endpoints | Có điều kiện, sau khi liệt kê đích truy cập và dự toán |
| Ingress/ALB/domain/TLS | Giai đoạn cần URL public; kiểm tra hỗ trợ controller trên Kubernetes tự quản lý |

Một NAT instance riêng là EC2 thứ tư; không nằm trong ba máy Kubernetes. NAT Gateway cũng là tài nguyên riêng. Không dùng control plane làm NAT mặc định để giữ con số ba EC2. Endpoints AWS không thay thế đường tới GitHub/provider ngoài AWS. [AWS NAT instances](https://docs.aws.amazon.com/vpc/latest/userguide/VPC_NAT_Instance.html).

## 4. CIDR và subnet tham khảo

Ví dụ giữ cho phương án hai AZ; chưa phải cấu hình apply và có thể giảm/đổi sau khi chốt profile:

| Thành phần | AZ | CIDR ví dụ |
|---|---|---|
| VPC | Toàn VPC | `10.50.0.0/16` |
| `public-a` | A | `10.50.0.0/24` |
| `public-b` | B | `10.50.1.0/24` |
| `private-a` | A | `10.50.16.0/20` |
| `private-b` | B | `10.50.32.0/20` |

Kiểm tra trùng lặp với Pod CIDR, service CIDR, mạng máy quản trị/VPN và các mạng có thể kết nối. Chọn một AZ cho lab không phải HA; chọn hai AZ cũng chưa làm một control plane hoặc một database thành HA.

Nếu chọn private + public NAT zonal: public route `0.0.0.0/0 -> IGW`; private default route tới NAT đã tạo. Nếu dùng một NAT cho nhiều AZ, ghi phụ thuộc vào AZ đặt NAT và traffic liên AZ. Nếu public lab: chỉ gắn IGW route cho public subnet thật sự sử dụng, node-to-node dùng private IP.

## 5. Luồng kết nối và quyền

```text
Người vận hành -> đường quản trị được phép -> Kubernetes API trên control-plane EC2
Argo CD trên worker -> Kubernetes API -> reconcile ứng dụng
Worker -> ECR/registries/artifacts; Argo CD -> GitHub
API/ingestion -> Qdrant nội bộ và provider do Phú chọn
Client nội bộ -> port-forward -> ứng dụng
Client public -> ingress/TLS/auth khi bổ sung -> ứng dụng
```

Kubeadm mặc định dùng TCP 6443 cho Kubernetes API. Nhóm cấu hình address, certificate SAN và quyền kubeconfig/RBAC; không có EKS public/private endpoint toggle hoặc access entries. CNI/OS/Kubernetes version quyết định port matrix bổ sung. [Kubeadm setup](https://kubernetes.io/docs/setup/production-environment/tools/kubeadm/create-cluster-kubeadm/).

| Luồng | Cách giới hạn đề xuất |
|---|---|
| Quản trị -> Kubernetes API | Source quản trị được duyệt, API certificate và RBAC |
| Control plane <-> workers, node <-> node | Private IP/SG; port Kubernetes/CNI cần thiết sau khi pin version |
| Pod -> DNS/services | Cho phép DNS và đúng dependency; thử allow/deny khi NetworkPolicy enforcement đã có |
| Node -> ECR | Network/DNS/TLS và cơ chế kubelet xác thực image pull đều phải đạt |
| Argo -> GitHub | HTTPS + quyền đọc đúng repo/revision |
| Workload -> AWS/provider | Endpoint theo Phú bàn giao, quota/credentials tạm theo quyết định identity |
| Người dùng -> ứng dụng | Port-forward trước; TLS/auth và hạn mức khi public |

API/health/query, Qdrant và admin backends dùng ClusterIP ở mốc đầu. Public IP trên node không yêu cầu mở NodePort/database/admin UI ra Internet. Không tự thêm ALB hoặc mặc định Service LoadBalancer hoạt động khi chưa có cloud integration/controller tương ứng.

## 6. Thứ tự và nghiệm thu

1. Lân kiểm kê tài nguyên có sẵn; Kiệt kiểm tra cost/credit/expiry; lưu nguyên dữ liệu cần giữ.
2. Chốt profile public/private, số AZ, egress, API access và port matrix; review Terraform plan trước tạo/thay thế.
3. Tạo network + ba EC2; bootstrap runtime/Kubernetes/CNI/DNS theo baseline đã review.
4. Kiểm tra ba node Ready, node-to-node, DNS, API từ nguồn được phép và từ nguồn bị từ chối.
5. Pull candidate ECR trên node không có cache; Argo đọc repo/sync; query/health/release đúng.
6. Tích hợp storage; thử thay Pod/node, restore dữ liệu và etcd theo các phép kiểm tra riêng.
7. Public ingress chỉ bổ sung khi đã có TLS/auth, controller và dự toán.

| Tình huống | Bằng chứng cần lấy |
|---|---|
| Private node không ra Internet | Route/NAT/endpoints/DNS, đích cụ thể và connectivity; không sửa bằng mở inbound rộng |
| Không truy cập được API | Address/SAN/SG/route, credentials và RBAC; phân biệt network với authentication |
| ImagePullBackOff | Digest, kubelet registry authentication, IAM và network |
| Argo không đọc Git | DNS/TLS/egress và quyền repo |
| Mất control plane | Ghi ảnh hưởng điều phối; thử phục hồi etcd/PKI, không gọi đây là HA |
| Mất worker hoặc PV bị ràng buộc node/AZ | Ghi Pod rescheduling, storage constraints và restore app data |

Chưa chạy các phép kiểm tra trên trong lần cập nhật tài liệu. Lưu kết quả theo ngày/commit/môi trường/lệnh/exit code tại [evidence/reports](../../evidence/reports/); không suy trạng thái triển khai từ tài liệu.

## 7. Các mục còn mở

- Region/AZ, profile public/private, IP quản trị và CIDR cuối: Lân + Phúc.
- Egress thực tế, public IPv4/NAT/endpoints và lịch lab: Lân + Kiệt.
- Kubeadm/runtime/CNI versions, port matrix và bootstrap automation: Lân + Phúc.
- ECR pull, workload AWS identity và metadata access: Lân + Vân + Phú.
- Ingress controller, domain/TLS/auth nếu demo public: Phúc + Lân.

[Về mục lục hạ tầng](README.md) · [Kiến trúc tổng thể](../../architecture/overview.md#12-topology-aws-và-kubernetes-tự-quản-lý-trên-ec2).
