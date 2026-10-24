# Ràng buộc AWS — Free account plan, $200 credit

Cập nhật: **21/10/2026**. Lân phụ trách hạ tầng, Kiệt review chi phí, Phúc review vòng đời lab và khôi phục.

## 1. Thông tin đã biết và phần cần xác minh

| Thông tin | Trạng thái / nguồn |
|---|---|
| Account plan | API chỉ đọc ngày 21/10: `FREE`, `ACTIVE` |
| Credit | API ngày 21/10: còn **199.27 USD**; không phải số dư được bảo đảm ở các ngày sau |
| Platform mới | Người dùng chốt 20/10: ba EC2 tự dựng Kubernetes, bỏ EKS; 1 control plane + 2 worker |
| Network / EC2 | Network đã apply theo log và xác nhận người vận hành; discovery Singapore chưa có EC2 pending/running/stopping/stopped. Chưa kiểm kê toàn bộ dịch vụ/region |
| Region / instance | `ap-southeast-1`, AZ `ap-southeast-1a`; người dùng chọn ba `m7i-flex.large`, mỗi máy 2 vCPU/8 GiB RAM, Ubuntu 24.04 LTS amd64, gp3 30 GiB |
| Quota và eligibility | Standard On-Demand quota 16 vCPU; ba máy cần 6. Type và AMI được API đánh dấu Free Tier eligible; chưa xác nhận capacity hoặc đủ mọi quyền launch |
| Free plan expiration | API trả 09/03/2027 02:17 UTC, tức **09/03/2027 09:17 giờ Việt Nam**; không đồng nghĩa mọi credit/benefit có cùng điều kiện |
| Lịch chạy | Người dùng chốt **4 giờ/ngày**, chủ động stop sau buổi lab; chưa có scheduler/hard cap |
| ECR/S3/model/provider và các tính năng khác | Xác minh riêng theo account, region, IAM/quota; Phú quyết định model/provider |

Giữ Free account plan; không tự nâng Paid plan. Kiểm tra dịch vụ/tính năng được phép và expiry thực tế; $200 credit không chứng minh mọi dịch vụ đều dùng được. Free Tier eligible vẫn có thể tiêu credit theo usage. [AWS account plans](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html), [EC2 eligibility](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-free-tier-usage.html). [Báo cáo discovery ngày 21/10](../archive/reports/infrastructure-history.md#discovery).

Sau snapshot discovery chưa có EC2, người vận hành đã [apply ba máy và key pair](../archive/reports/infrastructure-history.md#compute), xác nhận SSH cả ba và báo [preflight PASS](../archive/reports/infrastructure-history.md#preflight) trước incident. Số dư/quota trong bảng vẫn là snapshot trước apply, chưa phải usage/credit sau khi máy chạy. Ngày 23/10 có Status/Verify cho ba máy tạo lại: healthy/no-change, ghi tại [INF-04](../evidence/README.md#1-aws-foundation--lân-phúc-review). SSH/preflight Ansible trên máy mới và Kubernetes vẫn cần kiểm.

Thông tin trước đây đã dùng được EKS chỉ là lịch sử. Nếu tài khoản còn EKS hoặc tài nguyên cũ, phải ghi riêng inventory/cost/lifecycle; quyết định bỏ EKS trong thiết kế không tự xóa hoặc dừng tính phí tài nguyên đang tồn tại. Không thực hiện xóa cloud trong lần cập nhật docs này.

<a id="2-chi-phí-eks-cần-tính-trước"></a>

## 2. Cách tính chi phí cho ba EC2

Thiết kế mới không tạo cluster EKS hoặc dùng managed EKS Capabilities. Control plane tự quản lý vẫn tiêu compute/disk trên EC2 số 1; cả ba máy đều phải tính phí.

```text
Tổng dự toán = sum(giá EC2 từng máy × số giờ từng máy)
             + EBS/snapshots/S3/ECR
             + public IPv4/egress/traffic/NAT/endpoints/ingress nếu có
             + logs/telemetry dịch vụ AWS nếu bật
             + model generation/judge/evaluation theo lựa chọn của Phú
```

Baseline đã chọn để bắt đầu lab, chưa phải sizing đã chứng minh đủ tải. Giá Singapore đối chiếu ngày 21/10: EC2 Linux Shared On-Demand `0.1197 USD/máy-giờ`, gp3 `0.096 USD/GiB-tháng`, public IPv4 `0.005 USD/IP-giờ`. Với ba máy, 4 giờ/ngày trong 30 ngày và giữ 90 GiB EBS cả tháng:

| Khoản | USD / 30 ngày |
|---|---:|
| EC2 | 43.092 |
| Public IPv4 | 1.800 |
| EBS | 8.640 |
| **Tổng baseline** | **53.532 ≈ 53.53** |

Đây là dự toán EC2 + root disks + public IPv4; chưa gồm các khoản còn lại trong công thức trên. 8 giờ/ngày khoảng 98.42 USD, 24/7 khoảng 277.99 USD. Mốc discovery và giới hạn kiểm chứng trong [lịch sử hạ tầng](../archive/reports/infrastructure-history.md#discovery). Dừng EC2 không đồng nghĩa toàn bộ chi phí bằng 0: EBS và tài nguyên khác có lifecycle riêng. [EC2 pricing](https://aws.amazon.com/ec2/pricing/on-demand/), [EBS pricing](https://aws.amazon.com/ebs/pricing/), [VPC pricing](https://aws.amazon.com/vpc/pricing/).

[Quyết định bỏ EKS](../archive/README.md#platform) đã thay dự toán EKS cũ; không cộng khoản EKS đó vào dự toán mới, trừ khi inventory xác nhận tài nguyên EKS cũ còn tồn tại và phát sinh chi phí riêng.

## 3. Phương án triển khai vừa phạm vi đồ án

| Thành phần | Baseline / trạng thái |
|---|---|
| Compute | Ba `m7i-flex.large`: 1 control plane + 2 worker, một cluster lab chung cho dev/staging/production; chưa đo capacity ứng dụng |
| Bootstrap | Ubuntu 24.04 LTS amd64; [Ansible từ WSL](../engineering/infrastucture/ansible-bootstrap.md) giữ nguồn pins và cách triển khai; kết quả theo checklist K8S, CNI network implementation còn cần chốt |
| Argo CD | Bản mã nguồn mở trong cluster; truy cập nội bộ và quyền giới hạn |
| API/Qdrant | Ba app env, mỗi env API và DB/PVC/credential riêng; đo tổng RAM/concurrency, rollout headroom và recovery; Phú quyết định RAG |
| Ingestion/evaluation | Chạy theo đợt; PR mock có nhãn, real evaluation có budget/cap |
| Truy cập | ClusterIP + port-forward trước; ingress/domain/TLS/auth khi thật sự cần |
| Network | Public lab một AZ/subnet đã chọn, IGW và SG đã apply; chưa thêm NAT/EIP/ALB |
| Identity | CI dùng GitHub OIDC; workload AWS identity thiết kế riêng, bỏ EKS Pod Identity |
| Telemetry | Instrument trước; bật backend theo từng mốc/tài nguyên, retention phù hợp lab |
| Backup | Etcd/PKI và app-data backups riêng, quyền/retention và restore được thử |
| GPU, Redis, managed DB/observability, nhiều cluster | Có điều kiện; không thuộc baseline đã chốt |

Một control plane là điểm lỗi chung; không gọi baseline này là HA. Hai worker không tự làm database replicated. Hướng vận hành và giới hạn ở [baseline ba EC2](../engineering/infrastucture/kubernetes-on-ec2.md), network ở [thiết kế mạng](../engineering/infrastucture/network-design.md).

Ba môi trường là yêu cầu mới: xem [thiết kế môi trường](environments.md). Compute vẫn ba máy, nhưng ba API/DB/PVC và KB rollback/backup tăng memory/storage/model calls. Phải đo cả ba chạy đồng thời trong phiên nghiệm thu; không mặc định credit đủ, không bù bằng namespace trống. Trần trong bảng dưới là nơi tham chiếu chung cho các tài liệu chuyên môn, không phải budget đã duyệt.

## 4. Phân bổ credit đề xuất

Đây là **đề xuất phân bổ cũ trên mốc $200**, chưa được duyệt cho toàn dự án. Lịch chạy 4 giờ/ngày đã được người dùng chốt riêng; các trần dưới đây chưa tự trở thành ngân sách được duyệt. Cần đối chiếu số dư thực 199.27 USD và tổng số ngày còn lại, cùng chi phí các dịch vụ khác trước apply.

| Khoản | Trần dự trù |
|---|---:|
| Compute của cả ba EC2, bao gồm control plane | $95 |
| EBS/S3/ECR storage và snapshots | $20 |
| Network, IPv4, truy cập demo | $10 |
| Model generator + judge + retry | $15 |
| Logs/telemetry phát sinh | $5 |
| Khoản nhỏ chưa định danh | $5 |
| **Tổng phần dự kiến sử dụng** | **$150** |
| **Dự phòng** | **$50** |
| **Mốc credit dùng cho đề xuất ban đầu** | **$200** |

Với cấu hình mới, riêng EC2 khoảng 43.09 USD cho mỗi 30 ngày theo lịch đã chọn; EBS/IP tính riêng ở mục 2. Trần $95 compute là tổng dự trù cũ, không phải số tự tái cấp mỗi tháng. Nếu vượt trần, điều chỉnh lịch/scope hoặc phân bổ lại trước khi tạo tài nguyên. Không dùng lại giá EC2 ~$60 trong thiết kế RAG cũ như tổng chi phí mới.

Lân/Kiệt ghi: `region`, `service/feature`, `resource`, `quantity`, `unit price + ngày nguồn`, `hours/GB/tokens`, `estimated usage cost`, `credit applicability`, `owner`, `lifecycle`, `evidence`. Cảnh báo budget không phải hard spending cap; giới hạn thời lượng/job/calls phải có thiết kế riêng.

## 5. Điều kiện bàn giao trước khi triển khai tiếp

1. Lân: inventory tài nguyên hiện có, quyền/quota/region và network profile; không tạo trùng khi có thể sử dụng lại.
2. Lân + Kiệt: kiểm tra credit/expiry thực tế, giá cho ba máy và tài nguyên bổ sung; ghi rõ tài nguyên EKS cũ nếu còn.
3. Lân + Phúc: bootstrap/PKI/RBAC, CNI/DNS, cơ chế ECR pull, storage và etcd recovery.
4. Lân + Vân + Phú: identity AWS cho CI/workload theo nhiệm vụ; model access/quota do Phú xác minh sau khi chọn provider.
5. Cả nhóm: nghiệm thu một release qua Argo CD, query/version và rollback; lưu evidence và giới hạn, không suy từ workflow xanh.

Đối chiếu [audit hiện trạng theo ngày](../archive/reports/rag-review-history.md#repository-16-10), [kiến trúc](overview.md) và [kế hoạch nhóm](../project/execution-plan.md). Những thành phần mở rộng giữ trạng thái đề xuất cho tới khi được review và có bằng chứng.
