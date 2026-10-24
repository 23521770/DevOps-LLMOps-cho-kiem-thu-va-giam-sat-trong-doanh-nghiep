# Lịch sử triển khai AWS và node

**Phạm vi:** tổng hợp các kết quả đã ghi ngày 20–21/10/2026; không chạy lại cloud trong lần gộp tài liệu. Nguồn là log người vận hành, API chỉ đọc và kết quả local được phân biệt bên dưới. Log cũ không gắn một commit triển khai cố định; các phần automation dựa working tree trên HEAD `4abd4ed`.

Trạng thái cần làm tiếp theo nằm ở [checklist INF/K8S](../../evidence/README.md); cách chạy ở [Terraform README](../../../infrastructure/terraform/README.md). File này thay tám report rời về bootstrap, network, discovery, plan/apply, incident/recovery và preflight.

<a id="bootstrap"></a>
## Bootstrap — 20/10/2026

Người vận hành tạo bucket, backup local state rồi migrate; trợ lý không chạy Apply/Migrate. Output được gửi và metadata local được đối chiếu:

| Mục | Bằng chứng ở thời điểm ghi nhận |
|---|---|
| Backend | Bucket `uit-nt548-g5-llmops-tfstate-2026-a7c9`, region `ap-southeast-1`, key `nt548/bootstrap/terraform.tfstate` |
| Bảo vệ S3 | Versioning Enabled, AES256/SSE-S3, bốn public block flags true, BucketOwnerEnforced, policy Deny HTTP đúng bucket/object |
| Backup | Ngoài repo; 11.808 byte, SHA-256 khớp state local trước migration |
| Remote object | 11.808 byte; AES256; VersionId `YaVpofZR0vP9h.bjcsoHY30WABUrxJ92` |
| Mapping và plan | State list đủ sáu resources; người vận hành cung cấp `No changes` sau migration |
| Backend client | Account guard, encrypt và use_lockfile được đối chiếu |

Đây là bằng chứng luồng chạy tay. Chưa nghiệm thu concurrency thật, recovery drill, IAM đối kháng hoặc người khác thực chạy từ máy mới. Buổi chạy tay chưa đối chiếu lineage/serial qua state pull; script có kiểm riêng trong luồng migration. [Walkthrough và BS-01–BS-08](../../../infrastructure/terraform/bootstrap/README.md#10-tiêu-chí-để-gọi-bootstrap-đã-nghiệm-thu).

<a id="network"></a>
## Network — 21/10/2026

Nguồn: log validate/plan/apply và AWS CLI do người vận hành gửi; root `infrastructure/terraform/enviroment/shared`, Singapore, AZ `ap-southeast-1a`.

| Thành phần | ID / kết quả lịch sử |
|---|---|
| VPC | `vpc-03b0160a7c3d8e930`, `10.50.0.0/16`, available |
| Subnet | `subnet-03e8d5cf4ddd4df95`, `10.50.0.0/24` |
| Internet gateway | `igw-0bd362ad83b2f69d5` |
| Route table / association | `rtb-0e3c4fa34eaac9fb5` / `rtbassoc-0f04cfedc4a90db74` |
| Routes | local VPC và `0.0.0.0/0 → IGW` active; association đúng subnet, associated |
| SG nodes / control plane | `sg-07b1bfc408d8fc28e` / `sg-0600d447735e66ee3` |
| SG apply | Validate hợp lệ; plan/apply **6 add, 0 change, 0 destroy** |

SG cho SSH 22 và Kubernetes API 6443 từ admin CIDR /32, nội bộ theo SG reference, outbound IPv4. Control plane nhận hai SG; worker nhận SG nodes. Người vận hành xác nhận rules/no-change đúng kỳ vọng nhưng chưa đính kèm hai raw outputs cuối; deny từ IP khác và kết nối node chưa được kiểm ở đợt network. [Thiết kế nguồn](../../engineering/infrastucture/network-design.md).

<a id="discovery"></a>
## Discovery và cấu hình compute — 21/10/2026

API chỉ đọc trước lần tạo máy ghi nhận account FREE/ACTIVE, credit **199,27 USD**, hạn plan **09/03/2027**, quota Standard On-Demand **32 vCPU**. Đây là snapshot, không phải số dư/quota hiện tại. Offering/eligibility không bảo đảm capacity hoặc quyền launch.

Baseline chọn ba `m7i-flex.large` (2 vCPU, 8 GiB), Ubuntu 24.04 amd64, AMI `ami-0080f2c6aa4e378b7` owner Canonical `099720109477`, root gp3 30 GiB mã hóa, IMDSv2 required. Dự toán/lịch **4 giờ/ngày** và phép tính giá đã nằm tại [AWS constraints](../../architecture/aws-account-constraints.md); chưa có scheduler tự tắt.

Schema compute đã validate trong bản sao cô lập trên WSL: Terraform 1.16.6, AWS provider 6.69.1, valid true/0 errors/0 warnings; không dùng backend, credentials, tfvars hoặc key thật. Lỗi mTLS provider trên Windows trước đó không được coi là đã sửa. Lượt plan đầu người vận hành bị thiếu public key; chỉ sau khi chuẩn bị đủ inputs mới có plan thành công.

<a id="compute"></a>
## Plan và apply ban đầu — 21/10/2026

Người vận hành gửi saved plan `compute.tfplan`: **4 add, 0 change, 0 destroy** (ba EC2 và một key pair). Review log: AMI/type/subnet/SG đúng baseline, root gp3 30 GiB/encrypted, IMDSv2 required; control plane hai SG, worker một SG. Đây là review plan, không phải phép kiểm SSH.

Người vận hành sau đó apply thành công **4 added, 0 changed, 0 destroyed**, key pair `nt548-g5-k8s-2026`, username `ubuntu`:

| Node | ID ban đầu | Private IPv4 ban đầu | Public IPv4 ban đầu |
|---|---|---|---|
| control-plane | `i-004d8671f1770a651` | `10.50.0.79` | `54.179.245.175` |
| worker-1 | `i-09c0e71a5a0a44da4` | `10.50.0.174` | `47.129.101.153` |
| worker-2 | `i-04ca3e14f23925def` | `10.50.0.17` | `54.255.197.150` |

Người vận hành xác nhận SSH cả ba qua Termius. Các máy này về sau đã bị terminate; không dùng IP cũ để kết nối hoặc dùng PASS cũ cho máy mới.

<a id="incident"></a>
## Incident terminate — tối 21/10/2026

API lúc **20:16 giờ Việt Nam** cho thấy ba máy terminated. CloudTrail ghi hai `TerminateInstances` từ root/Console, không có errorCode, lúc **19:53:07** và **19:53:21**; event IDs `10e00e00-f5a0-4920-a58c-83eacef35e33`, `c567eabe-9eaf-4f5a-8cde-6d2984acf89e`. Event thứ hai có cả một instance ngoài đồ án. Người vận hành sau đó xác nhận thành viên nhóm xóa máy; không suy người thật chỉ từ danh tính root của event.

VPC và metadata state S3 vẫn còn; shared state object 52.744 byte, AES256, LastModified 07:34:37 UTC. Kiểm API lúc **20:37** thấy subnet/SG/key pair còn. Không kiểm riêng mọi volume/snapshot; state không phải backup nội dung ổ root. Trợ lý chỉ dùng API đọc, không Start/Stop/Terminate hoặc Apply.

Lịch 4 giờ/ngày chưa có tự tắt, không gây ra termination này. Terraform cần refreshed plan mới để thấy drift, rồi Apply theo review; không chạy lại saved plan cũ, không sửa state hoặc tắt refresh. [Runbook recovery](../../../infrastructure/terraform/enviroment/shared/scripts/README.md#7-tạo-lại-ec2-bị-xóa-ngoài-terraform).

<a id="recovery"></a>
## Recovery — 21/10/2026 lúc 21:55

Người vận hành gửi plan mới `recreate-compute.tfplan` và apply **3 added, 0 changed, 0 destroyed**; chỉ tạo lại EC2, giữ network/key pair. Đây là máy và ổ root mới:

| Node | ID mới | Private IPv4 mới | Public IPv4 mới |
|---|---|---|---|
| control-plane | `i-0790a71c1290213aa` | `10.50.0.98` | `13.212.6.253` |
| worker-1 | `i-02abfdb27fbfbbd7e` | `10.50.0.142` | `56.10.132.202` |
| worker-2 | `i-0410e3ea749bacd7d` | `10.50.0.15` | `56.10.139.220` |

API chỉ đọc lúc **21:55 giờ Việt Nam / 14:55 UTC** xác nhận cả ba running, System/Instance/EBS ok, không có scheduled event được trả về; IDs/IP/subnet/SG khớp outputs. TLS vẫn được xác minh bằng CA bundle tạm, không đổi cấu hình AWS lâu dài. Không SSH hoặc kiểm cluster trong đợt này.

Còn thiếu Verify no-change sau recovery, SSH/host fingerprint và preflight từng máy mới. Public IP có thể đổi sau stop/start; lấy lại trước kết nối. Ansible inventory/playbooks/roles, init/join/CNI và ba node Ready chưa có bằng chứng.

<a id="preflight"></a>
## Node preflight — 21/10/2026

Ảnh máy control plane cũ `10.50.0.79` cho thấy Ubuntu 24.04/x86_64, 2 CPU, RAM khoảng 8 GiB, root trống khoảng 26 GiB, cloud-init done, swap off, NTP sync, cgroup v2, IP/default route và HTTPS GitHub đạt. Registry /v2/ trả 401 bị bản đầu dùng curl --fail báo sai thành FAIL.

Script được sửa để phân biệt curl exit với HTTP status; 401 chỉ được chấp nhận nếu có API header registry/2.0 và challenge xác thực phù hợp. Test tăng từ 4 lên **6 unittest methods đạt**, CLI/network đều mô phỏng, không SSH/AWS thật. Người vận hành sau đó báo PASS nhưng không gửi raw output đủ ba node; đây là trước incident.

Preflight không chứng minh image pull, node-to-node/CNI, Kubernetes Ready hoặc capacity toàn stack. Trên máy được tạo lại phải chạy lại [hướng dẫn hiện hành](../../../infrastructure/kubernetes/README.md).
