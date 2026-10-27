# Baseline Kubernetes tự quản lý trên ba EC2

**Trạng thái, đối chiếu 27/10:** ba EC2 Kubernetes đã được tạo lại; người vận hành đã chạy CNI/join và kiểm ba node Ready, Argo CD Synced/Healthy cho Namespace và Metrics API có số đo ba node. Kết quả theo ngày và phạm vi chưa đạt giữ tại [checklist INF/K8S](../../evidence/README.md). ID/IP và SSH/preflight trước incident bên dưới là lịch sử; mốc 4 giờ chưa có scheduler và bài phục hồi đầy đủ còn mở.

**Ba môi trường bắt buộc — cập nhật cùng ngày:** đề xuất một cluster/ba EC2 dùng chung, tách `rag-dev`, `rag-staging`, `rag-production` có app/data/PVC/config/SA/policy riêng. Một control plane không phải môi trường dev; một worker không đồng nghĩa một môi trường. [Thiết kế, capacity và nghiệm thu](../../architecture/environments.md).

**Quyết định nền tảng:** người dùng chốt ngày 20/10/2026: dùng ba EC2 tự dựng Kubernetes, bỏ EKS; giữ AWS và Argo CD.

**Automation:** [Ansible từ Ubuntu WSL](ansible-bootstrap.md) có source OS/runtime, kubeadm, Calico/join, bootstrap Argo và Metrics; YAML nguồn được giữ trong repo, file tải/render trên EC2 không phải nơi sửa source. Bằng chứng và phạm vi chưa triển khai/nghiệm thu giữ tại [checklist](../../evidence/README.md).

**Trạng thái, 21/10/2026:** network/compute đã apply theo log và [bằng chứng](../../archive/reports/infrastructure-history.md#compute). Người vận hành xác nhận SSH cả ba và báo preflight PASS sau sửa Registry HTTP 401; chưa có raw output/exit code từng node của lần PASS hoặc status checks/no-change sau compute apply. Kubernetes chưa bootstrap. [Preflight report](../../archive/reports/infrastructure-history.md#preflight), [network report](../../archive/reports/infrastructure-history.md#network), [hướng dẫn EC2](../../../infrastructure/terraform/enviroment/shared/compute.md).

**Owner:** Lân — IaC/bootstrap; Phúc — Kubernetes/GitOps/recovery. Kiệt review chi phí/tài nguyên; Vân review CI/identity; Phú bàn giao nhu cầu runtime/RAG.

## 1. Phần đã chốt và phần còn mở

| Nội dung | Trạng thái |
|---|---|
| AWS và ba EC2 tổng cộng cho Kubernetes | Đã chốt; không tạo EKS trong thiết kế mới |
| Một control plane và hai worker | Baseline đã chọn; chưa có HA control plane |
| Argo CD và flow evaluation/gate trước promotion | Giữ nguyên |
| Free account plan, credit | API ngày 21/10: FREE/ACTIVE, còn 199.27 USD, plan expiry 09/03/2027; snapshot trong [discovery report](../../archive/reports/infrastructure-history.md#discovery) |
| Ubuntu / kubeadm + containerd | Ubuntu 24.04 LTS amd64 theo AMI, containerd 2.3.6 và Kubernetes 1.36.5/crictl 1.36.0 theo source Ansible; mức nghiệm thu và rerun theo checklist |
| Automation bootstrap | Ansible từ Ubuntu WSL; một inventory shared. Source/phạm vi theo thiết kế Ansible; ba node đã Ready nhưng reboot/recovery đầy đủ còn mở |
| CNI và AWS integration | Calico VXLAN/kube-proxy iptables, Pod 10.244.0.0/16 và Service 10.96.0.0/12 đã có kiểm mạng; AWS integration/storage vẫn cần thiết kế/kiểm riêng, không dùng EKS managed add-ons |
| Region/AZ/subnet/egress | Đã chọn public lab: `ap-southeast-1`, một AZ `ap-southeast-1a`, subnet `10.50.0.0/24`, IGW; chưa tạo NAT |
| Loại EC2/RAM/disk và lịch chạy | Ba `m7i-flex.large` (2 vCPU/8 GiB mỗi máy), encrypted gp3 30 GiB/máy; 4 giờ/ngày rồi chủ động stop, dự toán ~53.53 USD/30 ngày cho EC2/EBS/IPv4 |
| Model/provider, embedding, retrieval, judge | Phú quyết định; tài liệu hạ tầng chỉ nhận runtime/network contract |

Quyết định mới thay A01 trước đây; các báo cáo audit theo ngày vẫn giữ bối cảnh lịch sử. Đây không phải lệnh xóa cluster EKS cũ nếu tài khoản còn tài nguyên đó. Lân/Kiệt cần kiểm kê và báo riêng tài nguyên/chi phí còn tồn tại.

## 2. Ba máy được dùng như thế nào?

| Máy | Vai trò | Trách nhiệm |
|---|---|---|
| EC2 số 1 | Control plane | API server, scheduler, controller manager, etcd; runtime/kubelet và hệ điều hành |
| EC2 số 2 | Worker | Chạy Pod ứng dụng/platform/data theo khả năng thực đo |
| EC2 số 3 | Worker | Chia sẻ workload của ba app env; hỗ trợ thử rollout/node recovery theo lịch bảo trì |

Giữ control-plane taint ở baseline để workload ứng dụng không chiếm tài nguyên điều phối. Các Pod trên hai worker được schedule theo requests/limits; không cố định node 2 chỉ chạy app và node 3 chỉ chạy database. Việc mở scheduling trên control plane phải là quyết định riêng kèm đo tài nguyên. [Kubeadm cluster setup](https://kubernetes.io/docs/setup/production-environment/tools/kubeadm/create-cluster-kubeadm/).

Một control plane không có HA. Nếu máy đó lỗi, các Pod đang chạy có thể tiếp tục nhưng scheduling, thay đổi workload và GitOps reconciliation bị ảnh hưởng. Hai worker không làm etcd có replication. [Kubernetes HA topology](https://kubernetes.io/docs/setup/production-environment/tools/kubeadm/ha-topology/).

## 3. Phần nhóm phải tự vận hành

| Phần | Đầu ra cần bàn giao |
|---|---|
| OS/runtime | OS image/version, containerd config, system dependencies và cách cập nhật |
| Kubernetes bootstrap | Init/join có thể lặp lại có kiểm soát, version pin, API address/certificate SAN, join-token lifecycle |
| Network | VPC/subnet/route/SG, node private IP, CNI, Pod/service CIDR và kiểm tra DNS/connectivity |
| Quản trị | Đường tới Kubernetes API, kubeconfig/PKI hoặc IdP đã chọn, RBAC cho thành viên/controller |
| Image pull | Cơ chế kubelet xác thực ECR, ví dụ credential-provider đã pin; không mặc định IAM instance profile tự cấu hình kubelet |
| Storage | StorageClass/PV/PVC, topology/AZ/node affinity, retention khi thay Pod/node và backup/restore |
| AWS integration | Chọn khi thật sự cần CSI/cloud controller/load balancer controller; version, IAM và provider/node identity phải tương thích |
| Platform | Argo CD, manifest/chart versions, secrets references, resource requests/limits và probes |
| Recovery | Etcd snapshot/restore, PKI/config cần bảo toàn, thay worker, khôi phục dữ liệu ứng dụng |
| Chi phí | Inventory ba máy và disk/IP/network, số giờ dự kiến, credit/expiry và tài nguyên còn sót |

Terraform quản lý AWS; Ansible quản lý OS/runtime và bootstrap Kubernetes; Argo CD quản lý workload đã bàn giao. Ubuntu cloud-init vẫn hoàn tất khởi tạo image; cấu hình cluster tiếp theo đặt trong playbooks, không duy trì thêm bộ cài cloud-init/Bash cho cùng cấu hình. Phạm vi và handoff CNI/Argo được ghi trong [thiết kế Ansible](ansible-bootstrap.md).

**Bước tiếp theo:** theo [README Kubernetes](../../../infrastructure/kubernetes/README.md) và checklist để chọn đúng phần còn mở; ba node Ready không chứng minh app RAG, policy/quota ba môi trường hoặc backup/recovery đã đạt. Người vận hành tự chạy thao tác có tác động và gửi recap; bài lab tài nguyên dùng file nguồn trong repo, tách khỏi GitOps production.

Ảnh control plane và lỗi phân loại Registry HTTP 401 được giữ trong [preflight report](../../archive/reports/infrastructure-history.md#preflight); người vận hành sau đó báo PASS. Đây chưa phải kết quả Ansible hoặc cluster Ready.

## 4. Network và truy cập

Thiết kế chi tiết ở [network-design.md](network-design.md). Một VPC là baseline; không mang yêu cầu hai AZ của EKS sang làm điều kiện bắt buộc cho cluster tự dựng.

Profile public đã được chọn cho lab một AZ; baseline EC2/disk/public IPv4 đã dự toán theo lịch 4 giờ/ngày trong [AWS constraints](../../architecture/aws-account-constraints.md), traffic/dịch vụ khác tính riêng. Hai hướng để đối chiếu:

- **Public EC2 cho lab — đã chọn:** node-to-node dùng private IP; public IP chỉ dùng cho các luồng cần thiết, inbound giới hạn theo nguồn. Ứng dụng/database/admin Services giữ nội bộ, truy cập qua port-forward ở mốc đầu.
- **Private EC2:** có đường quản trị và egress đã kiểm thử. NAT/endpoints có chi phí/giới hạn riêng; GitHub/provider ngoài AWS vẫn cần kết nối tương ứng.

Nếu tạo NAT instance EC2 riêng, tổng tài nguyên là bốn EC2, không còn chỉ ba máy. Không ghép control plane làm NAT mặc định để che khoản compute này. ALB/domain/TLS chỉ bổ sung khi cần URL demo và có dự toán.

Kubernetes API trên control-plane EC2 cần cấu hình và bảo vệ riêng; kubeadm mặc định dùng TCP 6443. Không có EKS endpoint toggle hay EKS access entries trong baseline mới. CNI cụ thể sẽ quyết định phần port matrix node-to-node bổ sung.

## 5. AWS identity và storage cần thiết kế lại

GitHub OIDC cho CI truy cập AWS tiếp tục dùng được theo trust policy đúng repo/ref/environment. Nó tách biệt với đăng nhập Kubernetes và quyền của Pod.

**EKS Pod Identity không còn là baseline.** Kubernetes service account/RBAC chưa cấp IAM. Cần chốt cơ chế AWS credentials tạm cho workload; nếu federation với token thì thiết kế issuer/JWKS/trust/SDK. Nếu dùng EC2 instance profile cho lab integration thì ghi rõ quyền cấp node, kiểm soát truy cập metadata và kiểm thử cách giới hạn các Pod khác. Không coi đây là isolation IAM theo Pod đã có sẵn.

EBS CSI là ứng viên storage cho cluster tự quản lý. Phải review manifests/Helm version, IAM, node/provider identity và AZ topology theo [hướng dẫn driver](https://github.com/kubernetes-sigs/aws-ebs-csi-driver/blob/master/docs/install.md). Không gọi EKS managed add-on API. Phương án local PV nếu được chọn phải ghi node affinity và giới hạn khi mất node; PVC không tự tạo replication.

Etcd backup bảo vệ trạng thái cluster; Qdrant snapshot/PostgreSQL backup bảo vệ dữ liệu ứng dụng. Một loại không thay thế loại kia. Kubeconfig, join tokens, certificate private keys và backup chứa secrets không được đưa vào Git.

## 6. Flow LLMOps được giữ

```text
Code/prompt/config/KB version
    -> test/scan/build -> candidate image digest
    -> Argo dev + smoke nội bộ -> isolated evaluation + quality gate
    -> PR staging + Argo + acceptance -> PR production được duyệt
    -> Argo production trên cùng cluster EC2 -> smoke/query/version
    -> telemetry -> review lỗi/chi phí -> thay đổi tiếp theo
```

Local/CI mock có nhãn rõ; candidate RAG thật phải được đánh giá trước promotion. Bootstrap cluster là năng lực hỗ trợ flow, không thay thế evaluator/gate hoặc evidence chất lượng.

## 7. Thứ tự triển khai và điều kiện xong

| Mốc | Chủ trì | Điều kiện nghiệm thu |
|---|---|---|
| Inventory và plan | Lân + Kiệt | Region/quyền/credit/expiry, network profile, dự toán ba máy và phần bổ sung được ghi |
| App contract/local image | Phú + Lân, Phúc review health | Start command, port/config/storage, image/query/health hoạt động; mock có nhãn |
| Terraform foundation | Lân | Backend/lock, VPC/network, IAM/ECR, ba EC2 và disks có plan/apply evidence |
| Ansible controller và inventory | Lân, Phúc/Vân review | Đúng ba node/role, SSH/Python và sudo đã kiểm; chưa cần cài package |
| Bootstrap cluster bằng Ansible | Lân + Phúc | 1 control plane + 2 worker Ready; DNS/CNI/node-to-node/API đúng quyền, rerun không init/join lại |
| GitOps ba môi trường | Phúc + Vân + Phú | ECR pull không phụ thuộc cache; ba Applications/data/bindings; cùng digest được promote, query/version và deny cross-env đúng |
| Storage + recovery | Lân + Phúc + Phú | Thay Pod không mất dữ liệu; thử restore app data; etcd snapshot/restore ở bài kiểm tra riêng |
| LLMOps integration | Vân + Phú + Kiệt + Phúc | PASS/FAIL/ERROR của gate, đúng artifact tới runtime, trace/metrics và rollback được xác minh |

Các kiểm tra trên chưa chạy trong lần viết này. Kết quả cập nhật tại [checklist K8S/ENV/REL](../../evidence/README.md), ghi ngày/commit/môi trường/lệnh/exit code, artifact và giới hạn. SLO dài ngày hoặc HA không được suy từ một buổi demo.

## 8. Việc cần chốt tiếp

1. Lân/Phúc: triển khai Ansible theo [cụm A–E](ansible-bootstrap.md); pin Kubernetes/runtime/CNI, CIDRs và API endpoint/SAN phù hợp stop/start trước init.
2. Lân/Kiệt: tiếp tục evidence SSH/preflight/node, đo capacity và theo dõi lịch 4 giờ/ngày/credit; status/no-change kiểm lại sau thay đổi hoặc ở phiên vận hành cần đối soát mới.
3. Lân/Vân/Phú: ECR pull và AWS identity cho từng principal, không dùng node admin role làm mặc định.
4. Lân/Phúc: lịch backup/restore etcd/PKI, storage retention và cách thay node.
5. Phú: runtime/RAG contract; vẫn tự quyết định provider/model.

[Về mục lục hạ tầng](README.md) · [Kiến trúc tổng thể](../../architecture/overview.md) · [AWS constraints](../../architecture/aws-account-constraints.md).
