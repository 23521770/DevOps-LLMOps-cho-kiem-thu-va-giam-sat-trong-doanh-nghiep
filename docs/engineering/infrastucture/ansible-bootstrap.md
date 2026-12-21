# Thiết kế Ansible cho ba EC2 Kubernetes

**Ngày đối chiếu source:** 27/10/2026. **Owner:** Lân; Phúc review Kubernetes/GitOps/recovery, Vân review automation/identity, Kiệt review chi phí.

**Trạng thái:** source hiện có playbook 00–68 cho OS/runtime, kubeadm, Calico, join worker, kiểm mạng, bootstrap Argo CD và Metrics Server; playbook 69 (kubelet worker kéo image ECR) mới là source chờ review. Người vận hành đã gửi kết quả ba node Ready, network policy và Metrics API; phạm vi nghiệm thu, thiếu sót và ngày đo xem [checklist](../../evidence/README.md). Ba Namespace đã được Argo CD Sync/Verify; ba workload RAG, policy môi trường, reboot/recovery và Jenkins vẫn chưa nghiệm thu. Lệnh thực hành tập trung tại [README Kubernetes](../../../infrastructure/kubernetes/README.md#5-ansible-cụm-a-controller-inventory-và-kết-nối).

Đọc cùng [baseline ba EC2](kubernetes-on-ec2.md), [network](network-design.md), [automation](../../architecture/automation.md) và [ba môi trường](../../architecture/environments.md). Tài liệu này là nguồn chung cho cách dùng Ansible; các trang khác tóm tắt và dẫn về đây.

## 1. Ansible giải quyết việc gì?

Terraform đã tạo ba máy Ubuntu. Nhóm còn phải cấu hình OS, container runtime, các thành phần Kubernetes và cho ba máy tham gia cùng cluster. Làm qua từng terminal dễ thiếu một bước hoặc để các máy khác cấu hình nhau; playbook lưu quy trình và trạng thái mong muốn trong Git để review, chạy lại và bàn giao.

Ansible kết nối tới EC2 bằng SSH. Máy chạy Ansible gọi là **Ansible control node**; trong lab này chọn Ubuntu WSL trên laptop. EC2 điều phối Kubernetes gọi là **Kubernetes control plane**. Hai vai trò này khác nhau: không cần thêm EC2 thứ tư hoặc đặt bộ điều khiển Ansible trên control plane. WSL được Ansible liệt kê là môi trường control node; managed node cần SSH và Python tương thích. [Nguồn Ansible](https://docs.ansible.com/projects/ansible/latest/installation_guide/intro_installation.html).

| Thuật ngữ | Hiểu trong đồ án |
|---|---|
| Inventory | Danh sách đúng ba EC2, địa chỉ SSH, private IP và nhóm vai trò |
| Playbook | Quy trình YAML chỉ định làm gì, trên nhóm máy nào và theo thứ tự nào |
| Role | Một phần cấu hình có trách nhiệm rõ, như OS baseline hoặc container runtime |
| Module | Thao tác chuyên dụng như quản lý package/file/service; ưu tiên module trước shell |
| Handler | Thao tác được thông báo khi cấu hình thay đổi, ví dụ restart containerd |

Ansible chạy khi người vận hành gọi playbook. Việc cài playbook không tạo một vòng tự sửa drift thường trực; nhóm vẫn cần lịch kiểm tra và runbook. Argo CD tiếp tục reconcile những object Kubernetes đã được bàn giao cho GitOps.

## 2. Ranh giới Terraform → Ansible → Argo CD

| Phần | Chủ sở hữu | Đầu ra bàn giao |
|---|---|---|
| S3 state, VPC/subnet/route/SG, EC2/EBS, AWS IAM/ECR theo thiết kế | Terraform | Resource IDs, địa chỉ/vai trò node, quyền và cấu hình AWS |
| Ubuntu, package/config/service, containerd, kubelet/kubeadm/kubectl | Ansible | Cấu hình có version, service hoạt động, cách kiểm tra/chạy lại |
| Kubeadm init/join, CNI ban đầu và kiểm cluster | Ansible điều phối theo từng giai đoạn | Một control plane + hai worker Ready, network/DNS/API được kiểm |
| Cài Argo CD lần đầu nếu được đưa vào bootstrap | Ansible, phạm vi manifest phải ghi rõ | Argo hoạt động và biết application gốc nào cần theo dõi |
| Ba app env, workload và platform objects sau handoff | Argo CD | Desired state trong Git, revision/release thực chạy và kiểm sau rollout |
| SSH tương tác và chẩn đoán | Termius/OpenSSH | Kết quả điều tra; thay đổi được duyệt phải đưa lại vào code cấu hình |

Không dùng Terraform `remote-exec` làm đường cài OS/Kubernetes song song với Ansible. Không để Ansible apply lại workload đã do Argo sở hữu. Kubeadm tạo static control-plane components và các addon ban đầu theo cơ chế của nó; không tạo bản khai báo thứ hai để hai công cụ cùng sửa chúng.

Nếu sau này chuyển CNI hoặc chính Argo CD từ bootstrap sang GitOps, phải ghi danh sách object, revision bàn giao, nơi khai báo mới và tắt task ghi tương ứng của bootstrap trước khi bật reconciliation. Đến lúc đó, ownership vẫn thuộc lớp bootstrap; chưa mặc định mọi addon đã do Argo quản lý.

## 3. Flow thiết kế

```mermaid
flowchart TB
    TF["Terraform: tạo và kiểm AWS foundation"] --> OUT["Đối soát IDs, vai trò và địa chỉ node"]
    OUT --> INV["Inventory shared cho đúng ba EC2"]
    WSL["Laptop / Ubuntu WSL chạy Ansible"] --> INV
    INV --> PRE["Preflight: SSH, Python, sudo và nền tảng node"]
    PRE --> OS["Cấu hình OS, runtime và Kubernetes packages"]
    OS --> CP["Init control plane khi đủ điều kiện"]
    CP --> JOIN["Join hai worker; bảo vệ join token"]
    JOIN --> VERIFY["CNI, ba node Ready, DNS và kiểm chạy lại"]
    VERIFY --> HANDOFF["Bootstrap Argo CD và bàn giao ownership"]
    HANDOFF --> GITOPS["Argo CD: rag-dev, rag-staging, rag-production"]
```

Đây là dependency flow, không phải yêu cầu chạy toàn bộ trong một lệnh. Dừng giữa các giai đoạn để review và học; bước kết nối Ansible đầu tiên chưa cài package trên EC2.

## 4. Inventory và kết nối trên Windows/WSL

Giữ **một inventory `shared` cho một cluster ba EC2**. Không nhân inventory thành dev/staging/production rồi cài cluster ba lần: ba môi trường ứng dụng vẫn là namespaces do GitOps quản lý.

| Nhóm/biến dự kiến | Nội dung |
|---|---|
| `control_plane` | Một alias `control-plane` |
| `workers` | Hai alias `worker-1`, `worker-2` |
| `kubernetes` | Nhóm cha gồm cả control plane và workers |
| `ansible_host` | Public IP live để WSL SSH tới EC2 trong profile public lab |
| `ansible_user` | `ubuntu` theo AMI hiện tại |
| `node_private_ip` | Private IP cho giao tiếp node/Kubernetes; không lấy public IP làm địa chỉ nội bộ |
| Instance ID, role | Đối soát với Terraform/AWS trước khi chạy task có tác động |

Public IP có thể đổi sau stop/start. Trước phiên chạy phải lấy địa chỉ live cho đúng ba instance ID; `terraform output` có thể còn snapshot cũ. [Update-ClusterInventory.ps1](../../../infrastructure/kubernetes/ansible/scripts/Update-ClusterInventory.ps1) chạy trên Windows dùng phiên AWS đã đăng nhập, đối soát backend/account/IDs/VPC/subnet/key pair rồi lấy IP live; helper Python trong venv WSL cập nhật chín giá trị trong YAML, giữ comments/config khác. Cách kiểm/điền tay bằng Console vẫn có trong [README](../../../infrastructure/kubernetes/README.md#53-bước-2--chuẩn-bị-key-và-điền-đúng-ba-máy). `infra status` kiểm health cho IDs từ state, không trả IP live. Inputs thật giữ trong `hosts.yml` bị Git ignore; template không chứa private key/token.

WSL dùng SSH client/known_hosts của môi trường chạy Ansible; việc Termius đã lưu host fingerprint không tự xác nhận SSH từ WSL. Key phải có quyền phù hợp trong filesystem Linux và ở ngoài repo. Xác minh host fingerprint trước, giữ host-key checking; không tắt kiểm tra để chạy qua lỗi. Mạng/VPN của WSL và nguồn IP được SG cho phép phải được kiểm ở preflight.

Entry point cập nhật inventory hỗ trợ `-ShowHostFingerprints`: đọc ED25519 từ system log AWS của đúng ba IDs, không tự ghi known_hosts. Người vận hành đối chiếu SHA256 khi SSH bằng ED25519, chạy `hostname` chỉ đọc rồi mới chạy playbook đầy đủ. [Lệnh và điều kiện dừng](../../../infrastructure/kubernetes/README.md#54-bước-3--kiểm-inputs-local-sau-đó-xác-minh-ssh-host).

## 5. Cấu trúc source và nơi lưu YAML

Đặt automation cạnh domain Kubernetes hiện có. Cây dưới là phần lõi A–D1; các playbook 50–68, template và helper mới nằm trong cùng `ansible/`, theo thứ tự chạy trong [README Kubernetes](../../../infrastructure/kubernetes/README.md). Giữ một README vận hành tại domain để không sinh thêm hướng dẫn trùng:

```text
infrastructure/kubernetes/
  README.md
  scripts/linux/check-node-prerequisites.sh   # Probe node độc lập
  tests/test_node_prerequisites.py
  tests/test_ansible_preflight.py            # CLI/SSH/key fixtures, không cloud
  tests/Test-ClusterInventory.ps1            # Collector Windows dùng CLI giả
  tests/test_inventory_update.py            # Writer YAML dùng fixtures
  tests/test_node_os.py                     # Flow OS, modules mô phỏng
  tests/test_container_runtime.py           # Package/config/service giả, flow thật
  tests/test_kubernetes_packages.py         # APT/CRI/pull/cache/rerun giả
  ansible/
    ansible.cfg
    requirements-controller.txt             # ansible-core==2.21.5
    scripts/setup-controller.sh              # Venv, key tùy chọn, mẫu inventory
    scripts/Update-ClusterInventory.ps1       # AWS read-only -> IP live -> writer
    scripts/update_inventory.py              # Helper YAML nội bộ trong WSL
    inventories/shared/hosts.yml.example     # Tracked
    inventories/shared/hosts.yml             # Người chạy tạo; ignored
    playbooks/00-preflight.yml
    playbooks/10-prepare-nodes.yml           # Chạy lại A, guard máy mới, role OS
    roles/node_os/tasks/main.yml            # fstab, overlay và IPv4 forwarding
    roles/node_os/handlers/main.yml         # daemon-reload khi fstab thay đổi
    playbooks/20-install-containerd.yml      # Import A/B, pin artifact và guard runtime
    roles/container_runtime/tasks/main.yml
    roles/container_runtime/handlers/main.yml
    roles/container_runtime/templates/config.toml.j2
    playbooks/30-install-kubernetes-tools.yml # Import A/B/C1; công cụ, CRI, pause
    roles/kubernetes_packages/tasks/main.yml
    roles/kubernetes_packages/templates/kubernetes.sources.j2
    roles/kubernetes_packages/templates/crictl.yaml.j2
    vars/bootstrap-versions.yml              # Pins dùng chung 20/30/40
    vars/cluster.yml                         # CIDR và kế hoạch CNI, không có secrets
    filter_plugins/cluster_network.py        # Chặn overlap trên controller
    playbooks/40-init-control-plane.yml      # Import A, không import 10/20/30
    roles/control_plane/tasks/main.yml       # Guard/init/API/receipt
    roles/control_plane/templates/kubeadm-init.yaml.j2
  tests/test_control_plane.py               # Init/API giả; guard và rerun
```

WSL đã kiểm Python **3.12.3**. Pin `ansible-core==2.21.5`, controller Python **3.12–3.14**; bước đọc nội dung CSR dùng `community.crypto` được pin trong `requirements-collections.yml`, và `setup-controller.sh` cài collection này. Pin core/collection chưa phải lock toàn bộ dependencies bắc cầu. [Ma trận chính thức](https://docs.ansible.com/projects/ansible/latest/reference_appendices/release_and_maintenance.html), [bản core](https://pypi.org/project/ansible-core/2.21.5/). Venv và key Linux nằm ngoài repo; `ANSIBLE_CONFIG` chỉ định tường minh vì repo trên `/mnt/c` có thể bị Ansible bỏ qua config nếu thư mục world-writable. [Quy tắc config](https://docs.ansible.com/projects/ansible/latest/reference_appendices/config.html).

Cụm B có `node_os` cho swap/overlay/IPv4 forwarding; C1 có `container_runtime` pin containerd 2.3.6 và kiểm service/socket/plugin. C2 có `kubernetes_packages`: Kubernetes 1.36.5, crictl 1.36.0, generic CNI binaries 1.9.1; kho APT có chữ ký, hold, CRI RPC/cgroup và pause image pull. D1 dùng `control_plane` để init đúng một máy và hỏi API/Pod/config/node trước khi ghi receipt. Cụm 50–56 cài Calico VXLAN, join và kiểm mạng; 57–60 bootstrap Argo CD và Namespace; 61–68 xử lý chứng chỉ và Metrics Server; 69 dùng role `ecr_credential_provider` cho kubelet hai worker kéo image ECR bằng instance profile. Source template/biến nằm trên WSL trong repo, file tải/render trên EC2 là bản triển khai; chỉ `gitops/platform/` được Argo CD đọc từ GitHub sau Sync. Lệnh/inputs/tác động ở README Kubernetes.

## 6. Triển khai theo các cụm vừa phải

| Cụm | Phạm vi playbook/role | Điều kiện xong | Chủ trì → review |
|---|---|---|---|
| A. Controller và inventory | Cài môi trường Ansible trong WSL, đọc inventory, kiểm SSH/Python/sudo | Đúng ba alias/instance/role; `ansible.builtin.ping` trả `pong` trên ba máy, quyền sudo kiểm riêng | Lân → Phúc/Vân |
| B. Preflight và OS | Tái dùng kiểm nền tảng đã có, xác nhận hostname/MAC/product_uuid khác nhau, chuẩn bị swap/kernel/sysctl theo baseline | Probe lỗi phải dừng trước thay đổi; cấu hình OS tồn tại qua reboot theo bài thử có kiểm soát | Lân → Phúc |
| C1. Runtime | Containerd 2.3.6, systemd cgroup, .deb/hash đã pin, template/handler | Đúng package/server version, service/socket/plugin hoạt động, run/rerun; chưa là CRI RPC hoặc pull image | Lân → Phúc |
| C2. Kubernetes packages và CRI | Có code pin Kubernetes/crictl, kho có chữ ký, pause 3.10.2; kubelet dừng trước init | Người vận hành báo rerun changed=0; chờ recap/CRI/image output đầy đủ, NetworkReady chưa bắt buộc trước CNI | Lân → Phúc |
| D1. Control plane | Có code guard/init; private endpoint, SAN, Pod/Service CIDR và receipt | Run đầu có log API/Pod/cluster/node đạt; chờ rerun không init lại, chưa yêu cầu node Ready trước CNI | Lân → Phúc |
| D2. Mạng và worker | Playbook 50–56 pin/cài Calico VXLAN, cấp token ngắn hạn, join hai worker và kiểm mạng | Đúng một control plane/hai worker; CNI/DNS/node-to-node và ingress NetworkPolicy có bằng chứng trong checklist | Lân → Phúc |
| E. Argo CD và Metrics API | Playbook 57–68 bootstrap Argo, trao quyền Namespace/Helm chart, kiểm TLS và Metrics API | Namespace Synced/Healthy và số đo ba node có bằng chứng; app RAG, chính sách ba môi trường và recovery vẫn còn | Phúc → Lân/Vân |

Ansible `ping` kiểm đăng nhập và Python qua transport đã chọn, không phải ICMP và không kiểm sudo hoặc Kubernetes. [Module ping](https://docs.ansible.com/projects/ansible/latest/collections/ansible/builtin/ping_module.html).

Bash preflight hiện tại tiếp tục dùng để học/chẩn đoán độc lập. Ansible có thể điều phối file chỉ đọc đó và kiểm exit code; không sao chép ngưỡng/policy thành hai bản khác nhau. Các cấu hình có tác động tiếp theo được viết bằng modules/templates/handlers, thay vì tạo thêm script cài OS song song.

## 7. Chạy lại, check mode và dữ liệu nhạy cảm

Mục tiêu idempotency: khi inputs và trạng thái hợp lệ không đổi, chạy lại các task cấu hình không gây thay đổi thực, không init control plane hoặc join node lần nữa. Module hỗ trợ trạng thái mong muốn giúp thực hiện điều này; task `command/shell` cần guard và phép kiểm riêng. [Playbooks](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_intro.html).

- Dùng modules quản lý package/file/service và template có kiểm cấu hình; handlers restart khi được notify bởi thay đổi cần restart. Tránh restart service ở mọi lần chạy. [Handlers](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_handlers.html).
- Guard init/join phải đối chiếu trạng thái cluster/node và cấu hình, không chỉ thấy file tồn tại rồi coi khỏe. Nếu gặp cài dở hoặc cấu hình khác cluster, dừng và hướng dẫn recovery; không tự `reset`, xóa etcd/PKI hoặc force join.
- `--syntax-check`, inventory/list-hosts và lint là kiểm source; `--check --diff` hỗ trợ dự đoán ở các module có hỗ trợ. Check mode không phải saved Terraform plan và không đảm bảo init/join/pull image sẽ thành công; không ép task ghi chạy thật trong check mode. [Check/diff mode](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_checkmode.html).
- Riêng `00-preflight.yml` chặn `--check` và chạy thiếu máy bằng `--limit`: bài kiểm này phải thực thi probe thật trên cả ba node. Dùng `--tags inventory` để chỉ kiểm inputs/key metadata trên controller, không SSH. Guard kiểm format/duplicates, đúng nhóm và key permissions; instance ID là input khai báo, chưa được playbook xác minh qua AWS/IMDS.
- `10-prepare-nodes.yml` import cụm A rồi mới probe/guard/cấu hình OS; cũng chặn check mode và tags/skip-tags. Review source bằng syntax/list-tasks, không coi đó là saved plan. Chạy lại chỉ dành cho trước bootstrap; sau khi có dấu vết cluster phải dùng flow bảo trì được review. Reboot test chưa thực hiện, không đánh đồng file cấu hình boot với persistence đã nghiệm thu.
- Giấu token, kubeconfig và PKI bằng `no_log`/`diff: false` đúng task; chúng không được vào Git, inventory công khai hoặc artifact/log chung. Quyền SSH và quyền Kubernetes được quản lý riêng.
- Khi đã có workload, update/restart/reboot phải có lịch bảo trì, kiểm sức khỏe và thứ tự từng node; một control plane vẫn là điểm lỗi chung. Đợt chuẩn bị đầu không tự tạo quy trình upgrade/recovery production.

## 8. Nghiệm thu và trạng thái hiện tại

| Bằng chứng | Đã có / còn cần |
|---|---|
| Terraform network/compute | [Dựng lại sau incident](../../archive/reports/infrastructure-history.md#recovery); Status/Verify/IP live và phạm vi tại [INF-04](../../evidence/README.md#1-aws-foundation--lân-phúc-review) |
| SSH và preflight | Cụm A remote đạt; fingerprint/key và IP live vẫn phải đối soát sau stop/start. Kết quả theo ngày ở [checklist](../../evidence/README.md) |
| Source/checks Ansible | Source 00–68 và fixtures nằm ở `infrastructure/kubernetes/`; kiểm offline khác với kết quả remote. README cạnh code là hướng dẫn chạy chính |
| Ansible tới EC2 | Người vận hành đã chạy các cụm CNI/join/Argo/Metrics; một số bước có recap, nhưng reboot test và vòng phục hồi stop/start đầy đủ chưa nghiệm thu |
| Kubernetes và GitOps | Ba node Ready, ba Namespace Argo Synced/Healthy, Metrics API có CPU/RAM ba node theo bằng chứng đã ghi. Ba workload RAG và policy/quyền/dữ liệu riêng vẫn chưa có |

Mỗi lần triển khai sau phải ghi commit/config, nhóm máy/instance IDs, lệnh, recap/exit code, kiểm sau chạy, lần chạy lại và giới hạn. Không dùng số `changed=0` đã bị che bằng `changed_when: false` làm bằng chứng idempotency cho task thực sự có sửa hệ thống; probe chỉ đọc có thể khai báo không thay đổi đúng bản chất của nó.

Quyết định D1: private API endpoint từ inventory, Pod `10.244.0.0/16`, Service `10.96.0.0/12`, Calico VXLAN; không cấp subnet AWS mới. Chặn CIDR trùng VPC/route WSL và mạng quản trị bổ sung. Giữ taint control plane; kubeconfig root trên EC2, token init TTL 15 phút/no_log. CNI và join đã được chạy; kiểm stop/start/token lifecycle, ECR/AWS identity/storage/etcd backup-restore là các contract tiếp theo, không tự hoàn tất chỉ vì đã chọn Ansible.

**Đầu việc kế tiếp:** bài lab tài nguyên có source riêng trong [bài lab lịch sử](https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep/tree/346520423eab3ccb5181952348cdd9d8dde840a2/infrastructure/kubernetes/labs/resource-budget); chưa apply lab hoặc chọn quota/LimitRange thật cho ba môi trường. Người vận hành vẫn tách Plan/Apply/Verify và ghi bằng chứng vào checklist, không dùng file gõ trên EC2 làm source Git.
