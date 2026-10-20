> **Historical:** bản nháp mạng EKS ngày 17/10, được thay thế theo quyết định 20/10/2026. Đọc [thiết kế mạng hiện tại](../engineering/infrastucture/network-design.md). Nội dung cũ được giữ; chỉ điều chỉnh liên kết theo vị trí archive.

# Thiết kế mạng AWS/EKS cho môi trường lab

**Owner:** Trần Nguyễn Lân — IaC & Infrastructure.

**Reviewers đề xuất:** Phúc — GitOps/truy cập/khôi phục; Kiệt — chi phí; Vân — kết nối CI; Phú — nhu cầu kết nối của ứng dụng.

**Status:** Draft — để nhóm đọc và review, chưa xác nhận triển khai.

**Last Updated:** 2026-10-17.

**Related Phase:** GĐ3–GĐ4, nền tảng tích hợp đầu tiên.

**Code snapshot đối chiếu:** `fcf95cfe191a25d41a73009f82bb20cf7a56a0ec`.

## 1. Đề xuất để nhóm review

**Thiết kế đích đề xuất: một VPC, hai Availability Zones, hai public subnet và hai private subnet; worker nodes EKS đặt trong private subnet.** Public subnet dành cho đường truy cập public và egress khi cần. Giai đoạn đầu dùng một môi trường lab chung.

Đây là cách tổ chức mạng được đề xuất cho đồ án. EKS yêu cầu subnet thuộc ít nhất hai AZ; không bắt buộc phải có cả public và private subnet. AWS khuyến nghị private subnet khi phù hợp. [AWS: EKS networking requirements](https://docs.aws.amazon.com/eks/latest/userguide/network-reqs.html).

Nhóm đã xác nhận hướng AWS/EKS/Argo CD, Free account plan và còn $200 credit theo thông tin người dùng. Region, tài nguyên đang tồn tại, ngày hết hạn và khả năng dùng từng dịch vụ chưa được kiểm tra trực tiếp trong lần viết này. Áp dụng [ràng buộc tài khoản và ngân sách](../architecture/aws-account-constraints.md).

Những việc còn cần review trước khi apply:

- Region, hai AZ, CIDR và tài nguyên AWS có thể sử dụng lại.
- Đường egress của private workers và dự toán theo thời gian lab.
- Danh sách IP quản trị được phép truy cập EKS API.
- Thời điểm cần ALB/URL public và phạm vi ứng dụng được công khai.

Tài liệu này chưa chọn loại EC2, số worker/replica, model/provider hoặc cách triển khai chi tiết RAG. Phú quyết định phần RAG và bàn giao nhu cầu network/IAM cho Lân.

## 2. Hiểu public subnet và private subnet

| Khái niệm | Cách hiểu | Áp dụng trong đồ án |
|---|---|---|
| VPC | Mạng riêng về mặt logic trong AWS | Chứa mạng của môi trường lab |
| Availability Zone — AZ | Một vùng hạ tầng tách biệt trong một region | Thiết kế subnet ở hai AZ |
| Public subnet | Route table có đường trực tiếp tới Internet Gateway | Dành cho internet-facing ALB; zonal public NAT Gateway nếu chọn phương án đó |
| Private subnet | Không có đường trực tiếp tới Internet Gateway | Dành cho EKS workers và workload |
| Ingress | Luồng truy cập đi vào ứng dụng | Người dùng gọi API qua ALB khi mở demo public |
| Egress | Luồng kết nối do workload khởi tạo đi ra ngoài | Argo CD đọc GitHub; node pull image; ứng dụng gọi provider |

Public/private được quyết định bởi routing. Đặt tên subnet là `private` trong Terraform không tự làm nó thành private subnet. [AWS: Subnet types](https://docs.aws.amazon.com/vpc/latest/userguide/configure-subnets.html).

Public subnet không đồng nghĩa mọi tài nguyên trong đó đều được phép truy cập từ Internet: còn phụ thuộc địa chỉ public, routing, security group và các lớp kiểm soát liên quan. Tương tự, private subnet không thay thế authentication, IAM, phân quyền database hoặc Kubernetes NetworkPolicy.

## 3. Bố trí subnet đề xuất

Bảng dưới là ví dụ phục vụ review, **chưa phải CIDR để apply**. Lân cần kiểm tra trùng lặp với mạng hiện có, mạng có thể kết nối sau này và Kubernetes service CIDR.

| Thành phần | AZ | CIDR ví dụ | Vai trò |
|---|---|---|---|
| VPC lab | Toàn VPC | `10.50.0.0/16` | Phạm vi địa chỉ của lab |
| `public-a` | AZ A | `10.50.0.0/24` | Một subnet gắn với ALB khi cần; vị trí NAT zonal nếu được chọn |
| `public-b` | AZ B | `10.50.1.0/24` | Subnet thứ hai gắn với ALB khi cần |
| `private-a` | AZ A | `10.50.16.0/20` | Vị trí workers/workload khi được bố trí ở AZ A |
| `private-b` | AZ B | `10.50.32.0/20` | Vị trí workers/workload khi được bố trí ở AZ B |

Hai AZ trong thiết kế mạng không yêu cầu nhóm phải chạy worker ở cả hai AZ ngay trong mốc đầu. Việc phân bố worker cần chốt theo tài nguyên và mục tiêu kiểm thử. Thiết kế này cũng chưa chứng minh ứng dụng/database có HA; một Qdrant hoặc một worker vẫn có điểm lỗi chung.

EKS control plane do AWS quản lý; không xem nó như một EC2 do nhóm đặt vào private subnet. Lân phải ghi riêng subnet cấu hình cho cluster và subnet thực tế của node group. [AWS: Cluster and node subnet requirements](https://docs.aws.amazon.com/eks/latest/userguide/network-reqs.html).

## 4. Các luồng kết nối cần hoạt động

### 4.1. Thành viên truy cập ở mốc lab đầu tiên

```text
Laptop có quyền quản trị
    -> EKS API: xác thực và phân quyền
    -> kubectl port-forward
    -> Service/Pod nội bộ
```

Ứng dụng và Argo CD dùng Service nội bộ; nhóm truy cập qua port-forward. Phải kiểm tra kết nối EKS API, quyền Kubernetes và đường API server tới workload, không chỉ kiểm tra Pod có trạng thái Running.

### 4.2. Người dùng truy cập khi mở demo public

```text
Người dùng
    -> ALB HTTPS, gắn với hai public subnet
    -> RAG API chạy trên workers trong private subnet
    -> Qdrant nội bộ
```

Đây là luồng đích cho giai đoạn cần URL demo. ALB chỉ được thêm khi có nhu cầu, dự toán và cấu hình TLS/auth phù hợp; AWS Load Balancer Controller quản lý ALB từ Ingress theo [kiến trúc chung](../architecture/overview.md#12-topology-aws-và-triển-khai-trên-eks). Không tạo thêm API Gateway chỉ vì có Ingress.

Qdrant và các giao diện quản trị Argo CD/Phoenix/MLflow/Grafana được giữ nội bộ theo baseline. Việc mở API ứng dụng public không yêu cầu công khai các backend này.

### 4.3. Workload kết nối ra ngoài

| Bên khởi tạo | Đích cần truy cập | Lý do / điều kiện |
|---|---|---|
| Worker/container runtime | ECR và các endpoint phục vụ image pull | Khởi động đúng image ứng dụng |
| Argo CD | GitHub qua HTTPS | Đọc desired state; quyền đọc repo cấp riêng nếu cần |
| Ứng dụng/ingestion | Model/provider và artifact store đã chọn | Phú bàn giao danh sách endpoint và nhu cầu IAM |
| Workload có nhu cầu | S3, AWS identity APIs hoặc dịch vụ AWS liên quan | Chỉ cấu hình theo cơ chế identity và tính năng thật sự sử dụng |
| Telemetry components khi bổ sung | Collector/backend đã chọn | Kiệt bàn giao protocol, endpoint và retention |

Với private workers, cần đường egress hoặc endpoints phù hợp. Chỉ tạo private subnet rồi bỏ phần này có thể khiến image pull hoặc gọi dịch vụ thất bại. VPC endpoints dành cho AWS không tự cung cấp kết nối tới GitHub hay provider bên ngoài AWS. [AWS: Node subnet requirements](https://docs.aws.amazon.com/eks/latest/userguide/network-reqs.html).

## 5. Route table và lựa chọn egress

### 5.1. Routing khi chọn private workers với NAT zonal

Đây là một phương án cụ thể để dự toán, chưa phải quyết định tạo NAT:

| Route table | Subnet liên kết | Route cần thể hiện |
|---|---|---|
| Public | `public-a`, `public-b` | Route nội bộ VPC; `0.0.0.0/0 -> Internet Gateway` |
| Private A | `private-a` | Route nội bộ VPC; default route tới NAT chỉ khi NAT đã được triển khai |
| Private B | `private-b` | Route nội bộ VPC; default route tới NAT đã chọn và ghi rõ nếu đi liên AZ |

Nếu dùng một zonal public NAT Gateway, đặt nó trong một public subnet và cấu hình đường ra Internet tương ứng. Private workers không cần public IPv4 trong phương án này. NAT phục vụ kết nối đi ra; đường vào ứng dụng public đi qua ALB và các rule đã cho phép.

### 5.2. So sánh các phương án cho lab $200

| Phương án | Lợi ích | Đánh đổi cần ghi nhận | Trạng thái |
|---|---|---|---|
| Private workers + một zonal NAT dùng chung | Đường ra Internet phục vụ cả GitHub và provider; ít NAT hơn phương án mỗi AZ một NAT | Phí NAT/IPv4/data; phụ thuộc AZ đặt NAT; có thể phát sinh traffic liên AZ | Ứng viên để dự toán cho đợt lab ngắn |
| Private workers + NAT riêng theo AZ | Giảm phụ thuộc vào một NAT/AZ chung | Tăng chi phí khi nhiều NAT tồn tại | Xem xét khi mục tiêu reliability và ngân sách yêu cầu |
| Private workers + VPC endpoints phù hợp | Một số kết nối AWS dùng đường private | Interface endpoints có thể tính phí; vẫn cần giải quyết GitHub/provider ngoài AWS | Chỉ chọn sau khi liệt kê đầy đủ đích truy cập |
| Public workers cho lab | Có thể giảm thành phần NAT | Workers cần địa chỉ public/route phù hợp; vẫn có phí IPv4; phải hạn chế inbound và ghi rõ khác biệt với thiết kế đích | Phương án dự phòng nếu dự toán private workers vượt ngân sách |

NAT được tính phí theo giờ và dữ liệu xử lý; public IPv4, interface endpoints và traffic cũng có các khoản phí tương ứng. Xác minh quyền dùng từng dịch vụ trên account trước khi tạo. Không coi bất kỳ dòng nào trong bảng là phương án rẻ nhất khi chưa có region và thời lượng. [AWS: VPC pricing](https://aws.amazon.com/vpc/pricing/).

**Đề xuất để review:** giữ thiết kế đích hai public + hai private subnet; ưu tiên private workers. Lân và Kiệt tính đường egress trước khi triển khai. ALB chỉ bổ sung lúc cần demo public. Tham chiếu [bảng ngân sách chung](../architecture/aws-account-constraints.md#4-phân-bổ-credit-đề-xuất) thay vì lập một tổng ngân sách khác ở đây.

## 6. EKS API endpoint và quyền truy cập

Public/private subnet và public/private **EKS API endpoint** là hai quyết định riêng. Endpoint này phục vụ `kubectl` và Kubernetes controllers; nó khác API `/ask` của ứng dụng. [AWS: Cluster API server endpoint](https://docs.aws.amazon.com/eks/latest/userguide/cluster-endpoint.html).

Đề xuất cho giai đoạn lab:

- Bật private endpoint để giao tiếp từ VPC tới Kubernetes API dùng đường private.
- Bật public endpoint có giới hạn CIDR quản trị để thành viên dùng laptop truy cập; cập nhật danh sách khi public IP thay đổi.
- Quyền truy cập vẫn cần IAM/EKS access và Kubernetes RBAC; được phép kết nối mạng chưa có nghĩa được phép quản trị.
- Nếu chuyển sang private-only, bàn giao đường quản trị từ VPC hoặc mạng kết nối trước khi tắt public endpoint.

CI build/test/push ECR không cần quyền cluster-admin. Baseline GitOps để Argo CD lấy desired state từ Git và triển khai trong cluster; không mở EKS API cho mọi IP của hosted runners chỉ để thay image. Công việc bootstrap/triển khai platform có quyền và đường truy cập riêng.

Security groups kiểm soát các kết nối ở lớp AWS; NetworkPolicy kiểm soát luồng workload khi cơ chế enforcement đã được cấu hình. Các rule cụ thể được viết và thử theo [ma trận kết nối của kiến trúc chung](../architecture/overview.md#122-network-và-ingress). Khi áp dụng NetworkPolicy, phải giữ DNS và các luồng thiết yếu hoạt động.

## 7. Thứ tự dựng infrastructure và bàn giao

Mốc đầu là **một image đi từ Git tới EKS qua Argo CD và gọi API thành công**. Có thể dùng API mô phỏng có nhãn rõ để kiểm tra đường triển khai; phát hành RAG thật vẫn cần evaluation/gate trước promotion theo [flow LLMOps](../engineering/llmops/llmops-lifecycle.md).

| Thứ tự | Việc | Owner / phối hợp | Đầu ra để bên tiếp theo sử dụng |
|---|---|---|---|
| 1 | Kiểm kê AWS hiện có và chốt region/CIDR/profile lab | Lân; Kiệt review chi phí, Phúc review truy cập | Inventory tài nguyên và danh sách sử dụng lại/tạo mới; credit/expiry được kiểm tra |
| 2 | Chốt cách chạy ứng dụng, đóng gói và kiểm tra local | Phú bàn giao runtime contract; Lân đóng gói; Phúc review health | Start command, port, config/secret references, image chạy được, nơi lưu dữ liệu |
| 3 | Chuẩn bị Terraform backend, ECR và IAM theo nhiệm vụ | Lân; Vân review CI | State backend có versioning/locking/quyền; CI push được đúng ECR repo |
| 4 | Network, EKS/node group, add-ons nền tảng và quyền quản trị | Lân; Phúc review, Kiệt đối chiếu dự toán | Terraform plan/apply evidence; subnet/route/SG outputs; node/DNS/image pull hoạt động |
| 5 | Bootstrap Argo CD và workload đầu tiên | Phúc; phối hợp Lân/Vân | GitOps manifest pin image digest; sync, query, health và phiên bản được kiểm tra |
| 6 | Đưa Qdrant lên với storage bền vững khi tích hợp RAG | Lân + Phú; Phúc review recovery | StorageClass/PVC, dữ liệu còn khi thay Pod; thử backup/restore riêng |
| 7 | Bổ sung telemetry, public ingress và backend theo nhu cầu | Kiệt/Phúc/Lân theo từng thành phần | Trace/metrics thật; ALB/TLS/auth nếu có; chi phí và cách vận hành được ghi lại |

Những việc này có thể làm song song sau khi chốt đầu nối; Vân chuẩn bị CI và Phúc chuẩn bị manifest trong lúc Lân dựng nền. Nếu EKS/VPC đã có, kiểm tra để sử dụng lại. Khi tiếp quản bằng Terraform, import tài nguyên phù hợp và review plan, đặc biệt các hành động replace/destroy.

Terraform quản lý tài nguyên AWS và phần bootstrap đã phân công; Argo CD quản lý workload được bàn giao. Không để hai công cụ cùng quản lý một resource. Xem [ranh giới Terraform/bootstrap](../architecture/overview.md#126-terraform-và-bootstrap) và [kế hoạch theo tuần](../project/execution-plan.md).

## 8. Kế hoạch nghiệm thu

Các dòng dưới đây đều **chưa chạy trong lần viết tài liệu này**. Khi triển khai, lưu kết quả có ngày/commit/môi trường/lệnh/exit code tại [evidence/reports](../evidence/reports) và liên kết ngược về đây.

| ID | Cần chứng minh | Tiêu chí đạt |
|---|---|---|
| NET-01 | Subnet và route đúng thiết kế | Đúng AZ/CIDR/association; public route ra IGW; private egress khớp phương án đã duyệt |
| NET-02 | Truy cập quản trị có giới hạn | Laptop từ IP được phép chạy được lệnh theo RBAC; nguồn ngoài allowlist không kết nối được public EKS API |
| NET-03 | Node và DNS hoạt động | Nodes Ready; Pod phân giải được service nội bộ và đích cần truy cập |
| NET-04 | Pull đúng image | Pod mới pull được candidate ECR theo digest, không phụ thuộc image đã cache sẵn trên node |
| NET-05 | Argo CD đọc được Git | Đọc đúng repo/revision và sync được ứng dụng; lỗi quyền và lỗi mạng được phân biệt |
| NET-06 | Luồng ứng dụng nội bộ hoạt động | Port-forward gọi query/health được, xác định đúng release; Qdrant truy cập được từ workload cần dùng |
| NET-07 | Backend được giữ nội bộ | Không có public load balancer hoặc inbound rule ngoài thiết kế cho database/giao diện quản trị |
| NET-08 | Model/artifact egress hoạt động khi được chọn | Kiểm tra DNS/TLS/quyền; gọi model có phí chỉ sau khi chốt provider và ngân sách |
| NET-09 | Demo public khi bổ sung | HTTPS/auth hoạt động; ALB chuyển tới workload; backend vẫn nội bộ |
| NET-10 | Chi phí và dựng lại được kiểm soát | Ghi tài nguyên phát sinh phí, lịch dùng, plan và hướng dẫn dựng lại; kiểm tra dữ liệu cần giữ trước khi kết thúc lab |

Pod Ready hoặc Argo Synced/Healthy là tín hiệu hỗ trợ; nghiệm thu đường ứng dụng cần gọi API và kiểm tra kết quả/phiên bản. Qdrant còn dữ liệu sau restart và restore từ backup là hai phép kiểm tra riêng.

## 9. Tình huống lỗi cần dự trù

| Hiện tượng | Kiểm tra trước | Người phối hợp |
|---|---|---|
| `ImagePullBackOff` | Image/digest, quyền pull, DNS và đường tới ECR/các endpoint liên quan | Lân + Vân |
| Argo không đọc được repository | DNS/HTTPS tới GitHub, quyền repo và revision | Phúc + Lân |
| Laptop không gọi được EKS API | Public IP hiện tại/allowlist, endpoint mode, IAM/EKS access/RBAC | Phúc + Lân |
| API không kết nối được Qdrant | Service/DNS/port, readiness và rule network | Phú + Lân + Phúc |
| Gọi model thất bại | Tách lỗi mạng khỏi IAM, model access, quota và cấu hình provider | Phú + Lân |
| Một AZ có sự cố khi dùng NAT chung | AZ đặt NAT, route và phạm vi workload bị ảnh hưởng | Lân + Phúc |
| Credit giảm nhanh hơn dự kiến | Giờ tồn tại EKS/NAT/ALB, workers, IPv4, endpoints, storage và traffic | Kiệt + Lân |

Không tự mở toàn bộ inbound hoặc gán quyền admin để che một lỗi kết nối; tìm đúng lớp đang chặn và kiểm tra lại luồng được phép.

## 10. Quyết định còn mở trước khi viết/apply Terraform

- [ ] Lân: tài nguyên hiện có, region, hai AZ và CIDR nào sẽ được sử dụng?
- [ ] Lân + Kiệt: account cho phép dùng những dịch vụ/tính năng nào; credit/plan hết hạn lúc nào?
- [ ] Lân + Kiệt: phương án egress nào đáp ứng GitHub/ECR/provider, với số giờ lab và dự toán bao nhiêu?
- [ ] Phúc + Lân: EKS API endpoint, CIDR quản trị và quyền mỗi thành viên là gì?
- [ ] Phú: runtime cần những đích kết nối và quyền AWS nào? Provider/model tiếp tục do Phú quyết định.
- [ ] Phúc + Lân: subnet cấu hình cho cluster, subnet node group và phạm vi workers ở mốc đầu là gì?
- [ ] Cả nhóm: khi nào cần URL public; ai phụ trách domain/certificate/auth nếu mở demo?
- [ ] Lân + Phúc: tài nguyên nào do Terraform sở hữu, tài nguyên nào do Argo CD sở hữu?

Sau review, cập nhật lựa chọn đã chốt vào tài liệu và sổ quyết định trong [kiến trúc chung](../architecture/overview.md#20-sổ-quyết-định-kiến-trúc-và-phần-còn-mở); chỉ chuyển trạng thái khi có review hoặc bằng chứng phù hợp.

[Về mục lục hạ tầng](../engineering/infrastucture/README.md).
