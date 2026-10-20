> **Historical:** ngân sách và profile EKS ngày 16/10, được thay thế ngày 20/10/2026. Đọc [ràng buộc tài khoản hiện tại](../architecture/aws-account-constraints.md). Các giá và hạn mức bên dưới phản ánh bản cũ, không phải dự toán cho ba EC2 mới.

# Ràng buộc AWS — Free account plan, $200 credit

Ngày cập nhật: 16/10/2026. Owner đề xuất: Lân (hạ tầng), Kiệt (chi phí); Phúc review vòng đời lab và khôi phục.

## 1. Thông tin đã biết và phần cần xác minh

| Thông tin | Trạng thái / nguồn |
|---|---|
| Account plan | **Free account plan**, người dùng xác nhận ngày 16/10 |
| Credit còn lại | **$200**, người dùng xác nhận; chưa đối chiếu Billing Console |
| EKS | Người dùng xác nhận **đã sử dụng được**; tiếp tục giữ EKS trong thiết kế |
| Cluster còn tồn tại, region, Kubernetes version, node group, add-ons | Chưa kiểm tra trực tiếp AWS trong lần rà soát repo này |
| Ngày kết thúc Free plan / hết hạn credit | Chưa biết; cần đủ thời gian tới ngày nộp đầu tháng 12/2026 |
| Bedrock generator/judge, ECR, S3, EC2 type và các tính năng khác | Xác minh riêng theo account, region, IAM, quota và model/profile; không suy từ việc EKS đã dùng được |

Free plan có giới hạn dịch vụ/tính năng, kết thúc sau sáu tháng hoặc khi hết credit, tùy điều kiện nào đến trước; tài khoản đóng khi plan kết thúc. Kiểm tra ngày thực tế trong Billing Console. [AWS: Choosing a plan](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html).

**Ràng buộc của đồ án:** giữ Free plan; không tự nâng Paid plan hoặc thay đổi loại tài khoản để thực hiện thiết kế. Các dịch vụ chưa xác nhận vẫn là lựa chọn có điều kiện. $200 credit không phải bằng chứng mọi thành phần trên sơ đồ đều được phép dùng.

## 2. Chi phí EKS cần tính trước

EKS standard support có giá control plane **$0.10/cluster-hour**; extended support **$0.60/cluster-hour**. Worker, storage và network tính riêng. EKS Auto Mode và managed EKS Capabilities có phí bổ sung. [AWS EKS Pricing](https://aws.amazon.com/eks/pricing/).

Ví dụ số học cho **một** cluster standard support, chưa gồm tài nguyên khác:

| Thời gian cluster tồn tại | Phí control plane |
|---|---:|
| 100 giờ | $10 |
| 300 giờ | $30 |
| 30 ngày liên tục (720 giờ) | $72 |
| 16/10 → 01/12, cùng giờ (46 ngày) | $110.40 |

Các số này là phép tính theo giá công bố, **không phải hóa đơn hay xác nhận credit đã trừ**. Giữ cluster liên tục tới tháng 12 có thể tiêu hơn nửa $200 chỉ cho control plane. Scale worker về 0 vẫn giữ phí cluster; lưu ý khi lập lịch lab. [AWS EKS Pricing](https://aws.amazon.com/eks/pricing/).

Không có thao tác dừng worker nào được xem là dừng toàn bộ chi phí. Nếu sau này chọn kết thúc một đợt lab, phải có phương án backup/restore, dựng lại và kiểm kê tài nguyên còn sót trước khi thực hiện. AWS có lưu ý load balancer và tài nguyên khác cần xử lý theo vòng đời riêng khi xóa cluster. Tài liệu này **không thực hiện hoặc lên lịch xóa cluster hiện có**. [AWS: Delete a cluster](https://docs.aws.amazon.com/eks/latest/userguide/delete-cluster.html).

## 3. Phương án triển khai vừa phạm vi đồ án

Các dòng sau là **đề xuất giảm phạm vi**, chưa phải cấu hình đã được nghiệm thu:

| Thành phần | Giai đoạn đầu | Điều kiện mở rộng |
|---|---|---|
| EKS | Một cluster dùng chung trong các đợt tích hợp; chọn version còn standard support | Có region/version, dự toán tổng và lịch dùng đã review |
| Argo CD | Cài Argo CD mã nguồn mở trong cluster, giới hạn namespace/quyền; truy cập nội bộ | Không tự bật dịch vụ managed Argo CD/EKS Capability |
| API + Qdrant | Workload CPU, giới hạn concurrency; một Qdrant có PVC và phép thử restore | Node size/replica theo RAM thực đo, không chọn từ bảng EC2 cũ |
| Ingestion/evaluation | CLI/Job theo đợt; PR chạy mock; evaluation thật theo thay đổi cần đo | Có quota, cost pilot và budget của generator lẫn judge |
| Truy cập ứng dụng | ClusterIP + port-forward cho thành viên có quyền | ALB/public URL chỉ khi cần demo từ xa, có TLS/auth và dự toán |
| Network egress | Chốt một đường egress sau khi kiểm tra khả năng của account | Không mặc định NAT Gateway, nhiều interface endpoints hoặc NAT mỗi AZ |
| Observability | Instrument ứng dụng trước; đưa từng công cụ lên theo nhu cầu và tài nguyên đo | Không bật đồng thời toàn bộ stack rồi mới kiểm tra RAM/credit |
| Logs | Structured stdout và thu thập có retention ngắn, phù hợp buổi lab | CloudWatch Logs là lựa chọn sau khi xác minh quyền và chi phí |
| Metadata experiment/trace | Lưu output có version trước; bổ sung backend bền vững khi triển khai Phoenix/MLflow | PostgreSQL lab theo yêu cầu/version của công cụ; RDS không phải mặc định |
| Secrets | Credentials tạm theo IAM; secret được cấp ngoài Git | Secrets Manager/CSI/External Secrets là lựa chọn có điều kiện |
| GPU, Redis, managed Prometheus/Grafana, nhiều cluster | Chưa thuộc baseline $200 | Chỉ thêm nếu có yêu cầu đo được và kế hoạch kinh phí mới |

Private workers cần đường egress được thiết kế; bỏ NAT mà không có phương án thay thế sẽ làm hỏng image pull/API calls. Nếu cân nhắc public workers cho lab để giảm thành phần mạng, phải review route, public IP, security groups và quản trị: không mở cổng ứng dụng/database/SSH rộng. Đây là phương án cần deep dive, **chưa phải quyết định đổi topology**. NAT và public IPv4 đều có yếu tố giá riêng. [Amazon VPC Pricing](https://aws.amazon.com/vpc/pricing/).

Một node, một Qdrant hoặc telemetry chạy cùng máy có điểm lỗi chung. Có thể dùng để chứng minh luồng và recovery trong lab; không ghi là hệ thống HA hoặc production đã bảo đảm SLO. Không cần thay EKS bằng k3s để giữ phương án này.

## 4. Phân bổ credit đề xuất

Đây là **hạn mức lập kế hoạch**, không phải báo giá hoặc cam kết từng dịch vụ dùng được:

| Khoản | Credit dự trù |
|---|---:|
| EKS control plane, tối đa 300 cluster-hours trong kế hoạch ban đầu | $30 |
| EC2 worker compute | $65 |
| EBS/S3/ECR storage và snapshots | $20 |
| Network, IPv4, truy cập demo | $10 |
| Bedrock generator + judge + retry | $15 |
| Logs/telemetry phát sinh | $5 |
| Khoản nhỏ chưa định danh | $5 |
| **Tổng phần dự kiến sử dụng** | **$150** |
| **Dự phòng tới ngày nộp** | **$50** |
| **Credit người dùng báo còn lại** | **$200** |

Chưa có region, node size, số giờ và ngày hết hạn thì chưa kết luận bảng trên đủ cho toàn bộ đồ án. Nếu compute thực cần hơn $65 hoặc evaluation hơn $15, giảm thời lượng/scope hoặc phân bổ lại trước khi chạy. Không lấy $60 của phương án EC2 cũ làm tổng EKS.

Lân và Kiệt điền bảng tính chi phí: `region`, `service/feature`, `resource`, `quantity`, `unit price + ngày nguồn`, `billable hours/GB/tokens`, `estimated usage cost`, `free allowance/credit applicability`, `owner`, `lifecycle`, `evidence`. Tách cost dự kiến khỏi số credit Billing thực tế.

Đề xuất review credit trước/sau mỗi đợt lab; mốc credit còn $150/$100/$50 kích hoạt rà soát kế hoạch, **không phải cơ chế tự động ngắt tài nguyên**. Mục tiêu là luôn biết tốc độ tiêu và thời gian còn tới buổi demo.

## 5. Điều kiện bàn giao trước khi triển khai tiếp

1. **Lân:** ghi region, cluster/version/node/add-ons đang có; phân biệt tạo thành công trước đây với tài nguyên hiện còn chạy.
2. **Lân + Kiệt:** ghi ngày Free plan kết thúc, credit, chi phí đang phát sinh và resource inventory; không đưa credentials/account secrets vào docs.
3. **Phú:** xác minh model/profile generator và judge riêng, quyền/quota/region, rồi mới lập smoke test có phí và ngân sách rõ.
4. **Cả nhóm:** duyệt profile lab tối thiểu, dự toán theo lịch sử dụng và cách backup/restore; tính cả thời gian cluster chờ giữa các buổi.
5. **Vân + Phúc:** CI mock không cần AWS; ECR/OIDC/GitOps được nghiệm thu riêng. Workflow xanh chưa xác nhận cloud deployment.

Đối chiếu [hiện trạng repo](../evidence/reports/project-audit-2026-10-16.md), [kiến trúc đích](../architecture/overview.md) và [kế hoạch tuần](../project/execution-plan.md). Khi profile $200 khác với deployment view đầy đủ, dùng profile đã được nhóm duyệt; các thành phần mở rộng tiếp tục giữ trạng thái đề xuất.
