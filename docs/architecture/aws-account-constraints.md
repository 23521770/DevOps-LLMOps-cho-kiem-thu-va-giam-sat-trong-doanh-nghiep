# Ràng buộc AWS — Free account plan, $200 credit

Cập nhật platform: **20/10/2026**. Lân phụ trách hạ tầng, Kiệt review chi phí, Phúc review vòng đời lab và khôi phục.

## 1. Thông tin đã biết và phần cần xác minh

| Thông tin | Trạng thái / nguồn |
|---|---|
| Account plan | Free account plan, người dùng xác nhận ngày 16/10; chưa kiểm tra lại Console |
| Credit | Người dùng báo còn $200 ngày 16/10; số dư hiện tại chưa đối chiếu Billing |
| Platform mới | Người dùng chốt 20/10: ba EC2 tự dựng Kubernetes, bỏ EKS; 1 control plane + 2 worker |
| EC2/VPC/disks và tài nguyên đang có | Chưa kiểm kê AWS live; không suy đã có cluster từ tài liệu |
| Region, instance types/quota, ngày hết hạn plan/credit | Cần xác minh trước apply; phải bao phủ lịch nộp đầu tháng 12 |
| ECR/S3/model/provider và các tính năng khác | Xác minh riêng theo account, region, IAM/quota; Phú quyết định model/provider |

Giữ Free account plan; không tự nâng Paid plan. Kiểm tra dịch vụ/tính năng được phép và expiry thực tế; $200 credit không chứng minh mọi dịch vụ đều dùng được. [AWS account plans](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html).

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

Không chọn giá/instance type khi chưa có region và phép đo workload. Dừng EC2 không đồng nghĩa toàn bộ chi phí bằng 0: EBS và tài nguyên khác có lifecycle riêng. [EC2 pricing](https://aws.amazon.com/ec2/pricing/on-demand/), [EBS pricing](https://aws.amazon.com/ebs/pricing/), [VPC pricing](https://aws.amazon.com/vpc/pricing/).

Bảng phí EKS và ngân sách cũ giữ trong [archive ngày 16/10](../archive/aws-account-constraints-eks-2026-10-16.md); không cộng khoản EKS đó vào dự toán mới, trừ khi inventory xác nhận tài nguyên EKS cũ còn tồn tại và phát sinh chi phí riêng.

## 3. Phương án triển khai vừa phạm vi đồ án

| Thành phần | Baseline / trạng thái |
|---|---|
| Compute | Ba EC2: 1 control plane + 2 worker, một cluster lab chung cho dev/staging/production; sizing chưa chốt |
| Bootstrap | Kubeadm/containerd đề xuất; pin OS/Kubernetes/CNI và thử dựng lại |
| Argo CD | Bản mã nguồn mở trong cluster; truy cập nội bộ và quyền giới hạn |
| API/Qdrant | Ba app env, mỗi env API và DB/PVC/credential riêng; đo tổng RAM/concurrency, rollout headroom và recovery; Phú quyết định RAG |
| Ingestion/evaluation | Chạy theo đợt; PR mock có nhãn, real evaluation có budget/cap |
| Truy cập | ClusterIP + port-forward trước; ingress/domain/TLS/auth khi thật sự cần |
| Network | Public/private, số AZ và egress còn review; NAT instance riêng làm tổng thành bốn EC2 |
| Identity | CI dùng GitHub OIDC; workload AWS identity thiết kế riêng, bỏ EKS Pod Identity |
| Telemetry | Instrument trước; bật backend theo từng mốc/tài nguyên, retention phù hợp lab |
| Backup | Etcd/PKI và app-data backups riêng, quyền/retention và restore được thử |
| GPU, Redis, managed DB/observability, nhiều cluster | Có điều kiện; không thuộc baseline đã chốt |

Một control plane là điểm lỗi chung; không gọi baseline này là HA. Hai worker không tự làm database replicated. Hướng vận hành và giới hạn ở [baseline ba EC2](../engineering/infrastucture/kubernetes-on-ec2.md), network ở [thiết kế mạng](../engineering/infrastucture/network-design.md).

Ba môi trường là yêu cầu mới: xem [thiết kế môi trường](environments.md). Compute vẫn ba máy, nhưng ba API/DB/PVC và KB rollback/backup tăng memory/storage/model calls. Phải đo cả ba chạy đồng thời trong phiên nghiệm thu; không mặc định credit đủ, không bù bằng namespace trống. Trần trong bảng dưới là nơi tham chiếu chung cho các tài liệu chuyên môn, không phải budget đã duyệt.

## 4. Phân bổ credit đề xuất

Đây là **trần lập kế hoạch để review**, không phải báo giá, phân bổ đã được người dùng duyệt hay bằng chứng đủ chạy đến ngày nộp. Phải đo và điền giá/giờ trước triển khai.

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
| **Credit theo thông tin người dùng ngày 16/10** | **$200** |

Chưa có phép tính cho ba instance types và số giờ thực chạy thì chưa khẳng định $95 đủ compute. Nếu vượt trần, điều chỉnh lịch/scope hoặc phân bổ lại trước khi tạo tài nguyên; không mặc định ba máy chạy 24/7. Không dùng lại giá EC2 ~$60 trong thiết kế RAG cũ như tổng chi phí mới.

Lân/Kiệt ghi: `region`, `service/feature`, `resource`, `quantity`, `unit price + ngày nguồn`, `hours/GB/tokens`, `estimated usage cost`, `credit applicability`, `owner`, `lifecycle`, `evidence`. Cảnh báo budget không phải hard spending cap; giới hạn thời lượng/job/calls phải có thiết kế riêng.

## 5. Điều kiện bàn giao trước khi triển khai tiếp

1. Lân: inventory tài nguyên hiện có, quyền/quota/region và network profile; không tạo trùng khi có thể sử dụng lại.
2. Lân + Kiệt: kiểm tra credit/expiry thực tế, giá cho ba máy và tài nguyên bổ sung; ghi rõ tài nguyên EKS cũ nếu còn.
3. Lân + Phúc: bootstrap/PKI/RBAC, CNI/DNS, cơ chế ECR pull, storage và etcd recovery.
4. Lân + Vân + Phú: identity AWS cho CI/workload theo nhiệm vụ; model access/quota do Phú xác minh sau khi chọn provider.
5. Cả nhóm: nghiệm thu một release qua Argo CD, query/version và rollback; lưu evidence và giới hạn, không suy từ workflow xanh.

Đối chiếu [audit hiện trạng theo ngày](../evidence/reports/project-audit-2026-10-16.md), [kiến trúc](overview.md) và [kế hoạch nhóm](../project/execution-plan.md). Những thành phần mở rộng giữ trạng thái đề xuất cho tới khi được review và có bằng chứng.
