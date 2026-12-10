# Kubernetes tự quản lý trên ba EC2

**Owner:** Lân; Phúc review cluster/GitOps/recovery. Theo [checklist INF/K8S](../../docs/evidence/README.md), người vận hành đã chạy Ansible preflight đạt trên ba EC2 mới ngày 23/10. Terraform quản lý AWS, Ansible từ Ubuntu WSL cấu hình OS/runtime/bootstrap, Argo CD nhận workload sau handoff.

**Đối chiếu 27/10:** người vận hành đã chạy Calico/join, thấy ba node Ready và verify Metrics API có số đo ba node; Argo CD đã Synced/Healthy cho Namespace và Metrics Server. Đây là kết quả theo thời điểm kiểm, chưa nghiệm thu khôi phục sau stop/start hoặc workload của ba môi trường. Mục 5–9 giữ hướng dẫn các bước bootstrap ban đầu, không mô tả trạng thái hiện tại; bằng chứng và phần còn mở tập trung ở [checklist](../../docs/evidence/README.md). Đọc [thiết kế Ansible](../../docs/engineering/infrastucture/ansible-bootstrap.md), [baseline](../../docs/engineering/infrastucture/kubernetes-on-ec2.md) và [ba môi trường](../../docs/architecture/environments.md) trước khi vận hành.

Hướng dẫn probe trước đây ở scripts/README đã gộp vào đây:

**Owner:** Lân + Phúc; Vân review automation. **Ngày:** 21/10/2026.

Entrypoint hiện có: [linux/check-node-prerequisites.sh](scripts/linux/check-node-prerequisites.sh). Đây là script Bash chạy **trong Ubuntu trên từng EC2**, cùng một file cho control plane và hai worker. Terraform tiếp tục quản lý AWS; script này chỉ kiểm tra OS/network, chưa cài runtime/Kubernetes/CNI.

Đã chọn [Ansible từ WSL](../../docs/engineering/infrastucture/ansible-bootstrap.md) cho OS/runtime/cluster; playbook và role tương ứng đã có ở `ansible/`. Bash probe giữ vai trò kiểm chỉ đọc độc lập; không mở thêm bộ cài OS bằng Bash song song.

**Phân biệt nơi chạy:** `ops.ps1 check -Scope Kubernetes` trên laptop chỉ kiểm version kubectl client; `ops.ps1 infra status` kiểm EC2 health qua AWS. Probe trong trang này phải chạy trên chính EC2. Chưa có lệnh `deploy` hoặc `cluster health` được triển khai. Đợt tổ chức script 22/10 giữ đường dẫn `scripts/linux/` để cách chuyển file bằng Termius bên dưới vẫn dùng được; các script mới sẽ được đặt theo tác vụ khi có nhu cầu thực.

## 1. Điều kiện, đầu vào và tác động

- Ubuntu 24.04 LTS amd64, Bash, các công cụ sẵn có trên image: `cat`, `awk`, `uname`, `hostname`, `nproc`, `df`, `swapon`, `cloud-init`, `ip`, `timedatectl`, `curl`, `stat`.
- SSH bằng user `ubuntu` qua Termius hoặc OpenSSH đã xác minh host fingerprint. Không cần `sudo`, AWS credentials hay Terraform backend trên EC2.
- Không nhận tham số. Chạy độc lập trên mỗi node, đọc OS/CPU/RAM/root/swap/cloud-init/NTP/cgroup/IP/routes; gửi HTTPS GET tới GitHub và Kubernetes registry, bỏ response body. Mỗi endpoint timeout tối đa 15 giây; không retry vô hạn.
- Không cài package, sửa file/service, đổi hostname, tắt swap, restart/stop máy, tạo cluster hoặc tải/chạy script từ Internet. Không đọc private key, kubeconfig, join token hay instance metadata.
- Không tạo tài nguyên AWS. Ba EC2 đang bật vẫn có chi phí theo lịch lab hiện tại.

## 2. Chạy bằng Termius

1. Trong SFTP của Termius, kết nối đúng host và chuyển file `infrastructure/kubernetes/scripts/linux/check-node-prerequisites.sh` từ repo trên Windows vào `/home/ubuntu/` trên EC2. Làm tương tự cho cả ba host. Chỉ chuyển file `.sh`; private key giữ trên máy quản trị.
2. Trong terminal Ubuntu của từng host, chạy cùng lệnh:

```bash
bash /home/ubuntu/check-node-prerequisites.sh
echo $?
```

`echo $?` cần chạy ngay sau script. Exit **0** khi các kiểm tra của node đạt; **1** khi thiếu công cụ, sai tham số, probe lỗi hoặc có điều kiện chưa đạt. Chạy lại an toàn vì script chỉ đọc. Không dùng `sudo` hoặc bỏ kiểm tra để biến FAIL thành PASS; xem nguyên nhân cụ thể.

File Bash dùng LF. Nếu bị trình soạn thảo/transfer đổi thành CRLF và báo `$'\r'`, lưu lại dạng LF trước khi chạy; không paste lệnh sửa toàn hệ thống.

### Cách kiểm tay để hiểu từng phần

Chạy trong **terminal Ubuntu của từng máy**, không chạy trong PowerShell local. Các lệnh này đọc các mục tương ứng với script; người vận hành tự đối chiếu output, chưa có tổng hợp exit code như script:

```bash
hostname
cat /etc/os-release
uname -m
nproc
free -h
df -h /
cloud-init status
swapon --show
timedatectl show --property=NTPSynchronized --value
stat -fc %T /sys/fs/cgroup
ip -brief -4 address
ip -4 route show default
curl --fail --silent --show-error --location --connect-timeout 5 --max-time 15 --output /dev/null --write-out 'GitHub HTTP %{http_code}\n' https://github.com
curl --silent --show-error --location --proto '=https' --proto-redir '=https' --connect-timeout 5 --max-time 15 --output /dev/null --dump-header - --write-out '\nRegistry HTTP %{http_code}\n' https://registry.k8s.io/v2/
```

Khi cần tổng hợp và chạy lại, dùng script ở trên; không cần tạo một bản script riêng cho từng node. Network dùng private IP giữa các EC2; public IP phục vụ SSH từ máy quản trị.

Riêng lệnh registry hiển thị status/headers để phân loại: HTTP **200** là phản hồi thành công; HTTP **401** kèm `Docker-Distribution-API-Version: registry/2.0` và `WWW-Authenticate` là endpoint đã nhận request và yêu cầu xác thực. Đây là kiểm tiếp cận API, chưa chứng minh đăng nhập hoặc pull image thành công. Script nhận diện trường hợp này riêng ở đúng `/v2/`; lỗi DNS/TLS/timeout, 401 thiếu headers, 403/404/429/5xx hoặc GitHub 401 vẫn FAIL. Không bỏ `--fail` rồi coi mọi HTTP response là thành công.

Nếu bản script trước trên EC2 báo `curl: (22)` ở registry HTTP 401: tải lại file đã sửa từ local qua SFTP vào đúng `/home/ubuntu/check-node-prerequisites.sh`, rồi chạy lại. Không cần đổi SG/route, nhập AWS credentials hoặc đăng nhập registry chỉ để vượt qua preflight. Chỉ kết luận tiếp cận registry khi output/headers xác nhận; bước pull image thật thuộc nghiệm thu runtime sau đó.

## 3. Cách hiểu kết quả

| Kiểm tra | Điều kiện trong script | Ý nghĩa và giới hạn |
|---|---|---|
| OS/arch | Ubuntu 24.04, x86_64 | Khớp AMI đã chọn |
| CPU/RAM/root | >= 2 CPU, >= 7 GiB MemTotal, root còn >= 10 GiB | Ngưỡng preflight của đồ án trên m7i-flex.large 8 GiB/root 30 GiB; không phải sizing đủ cho mọi workload |
| cloud-init | Exit 0 và `status: done` | Image hoàn tất khởi tạo; running thì đợi, degraded/error thì đọc `cloud-init status --long` |
| Swap | Không có swap đang hoạt động | Chọn baseline không dùng swap; bước này chỉ phát hiện, việc thay cấu hình thuộc bước chuẩn bị OS |
| NTP | `NTPSynchronized=yes` | Đồng hồ đã đồng bộ tại lúc đọc; cần cho TLS/token/log |
| Cgroup | `cgroup2fs` | Dữ liệu đầu vào để chọn cấu hình systemd cgroup phù hợp cho runtime/kubelet |
| IPv4/default route | Đọc được địa chỉ và có route mặc định | Người vận hành đối chiếu private IP của ba node; chưa kiểm node-to-node |
| HTTPS | GitHub trả 2xx; `registry.k8s.io/v2/` trả 2xx hoặc 401 kèm header Registry V2/challenge của response cuối; curl exit 0, TLS được xác minh | Kiểm tiếp cận hai endpoint; 401 là yêu cầu xác thực, chưa xác nhận quyền/pull image; chưa kiểm apt mirror, pkgs.k8s.io hoặc toàn bộ registry/CDN |

IP mới sau [dựng lại ngày 21/10](../../docs/archive/reports/infrastructure-history.md#recovery): control plane `10.50.0.98`, worker-1 `10.50.0.142`, worker-2 `10.50.0.15`. IP trước incident là lịch sử; public IP có thể đổi sau stop/start, dùng địa chỉ live để mở SSH/SFTP. PASS trên máy cũ không thay lần chạy lại trên ba EC2 mới.

**PASS ở ba máy chưa có nghĩa cluster Ready.** Còn phải kiểm hostname/MAC/product_uuid khác nhau, network/ports giữa các node, chọn/pin versions, chuẩn bị OS, cài runtime và Kubernetes, init/join, CNI/DNS rồi nghiệm thu workload. Chưa chốt version/CNI hoặc cài chúng trong đợt preflight này.

## 4. Kiểm tra offline

Đợt refactor script 22/10 giữ tên và chức năng probe, chỉ chuẩn hóa định dạng bằng shfmt. [Checker quality](../../scripts/quality/README.md) và [workflow automation](../../.github/workflows/automation.yml) kiểm Bash syntax/ShellCheck/shfmt và gọi lại unittest; kết quả local không thay kết quả preflight thật của EC2.

Trên Linux/WSL có Python 3 và Bash, từ gốc repo:

```bash
bash -n infrastructure/kubernetes/scripts/linux/check-node-prerequisites.sh
python3 infrastructure/kubernetes/tests/test_node_prerequisites.py
```

Tests dùng CLI giả trong thư mục tạm, PATH giới hạn để không rơi về curl thật. Gồm node hợp lệ/chạy lại, 13 trạng thái lỗi ban đầu, thiếu công cụ/tham số sai, registry 401 hợp lệ/chạy lại và 13 subcases HTTP/challenge/DNS/TLS lỗi. Có kiểm headers không phân biệt hoa/thường và không lấy challenge cũ từ redirect trước. Không gọi HTTPS/SSH/AWS thật trong bộ test. Mọi kết quả chạy trên EC2 thật phải ghi riêng với node/ngày/lệnh/exit code; không lấy mock PASS thay kết quả của ba máy.

[Kết quả local ngày 21/10/2026](../../docs/archive/reports/infrastructure-history.md#preflight): bản đầu đạt 4 unittest methods; bản sửa xử lý Registry V2 đạt **6 methods**. Người vận hành đã gửi ảnh control plane và sau bản sửa xác nhận preflight PASS; raw output/exit code từng node của lần PASS chưa được gửi. Đây chưa phải kết quả Ansible hoặc cluster Ready.

Nguồn: [kubeadm prerequisites](https://kubernetes.io/docs/setup/production-environment/tools/kubeadm/install-kubeadm/), [container runtimes/cgroups](https://kubernetes.io/docs/setup/production-environment/container-runtimes/), [cloud-init status](https://cloudinit.readthedocs.io/en/latest/howto/status.html), [Registry V2 API version check](https://distribution.github.io/distribution/spec/api/#api-version-check). [Thiết kế cluster](../../docs/engineering/infrastucture/kubernetes-on-ec2.md) · [Danh mục script](../../scripts/README.md).

## 5. Ansible cụm A: controller, inventory và kết nối

**Owner:** Lân; Phúc/Vân review. Mục tiêu: từ **Ubuntu WSL trên laptop**, kiểm được đúng một control plane và hai worker. Đây chưa phải bước cài Kubernetes. Sau khi cả ba máy đạt, chuyển sang cụm B ở mục 6, rồi runtime/packages và init/join/CNI theo [thiết kế](../../docs/engineering/infrastucture/ansible-bootstrap.md#6-triển-khai-theo-các-cụm-vừa-phải).

```text
PowerShell: kiểm AWS bằng Terraform/scripts hiện có
                         ↓ đối soát IDs và IP live
Ubuntu WSL: Ansible → SSH → control-plane, worker-1, worker-2
                         ↓ ping + facts + sudo chỉ đọc
                 Review output trước cụm B
```

### 5.1. Các file và tác động

| File trong `ansible/` | Vì sao cần / tác động |
|---|---|
| `requirements-controller.txt` | Pin `ansible-core==2.21.5`; chưa lock mọi dependency bắc cầu. `requirements-collections.yml` pin riêng `community.crypto` để kiểm CSR. |
| `ansible.cfg` | Inventory mặc định, Python, timeout; giữ xác minh SSH host key |
| `scripts/setup-controller.sh` | Cài core vào venv ngoài repo, tùy chọn sao chép key vào Linux và tạo mẫu inventory nếu thiếu; không gọi AWS/SSH |
| `scripts/prepare-session.sh` | Source trong WSL: giữ venv/config/agent, kiểm key đã nạp, SSH ba máy từ inventory rồi chạy preflight; host mới vẫn hỏi xác nhận |
| `scripts/Update-ClusterInventory.ps1` | Từ Windows: đọc account/backend, IDs từ state và IP live qua AWS; đối soát VPC/subnet/key pair trước khi gọi writer WSL |
| `scripts/update_inventory.py` | Helper nội bộ trong venv WSL: kiểm dữ liệu, chỉ sửa chín giá trị IP/ID, giữ comments và cấu hình khác; ghi file nguyên tử |
| `inventories/shared/hosts.yml.example` | Template tracked; một inventory shared cho cả cluster |
| `inventories/shared/hosts.yml` | Inputs thật do người vận hành điền, Git ignore; giữ nguyên khi setup chạy lại |
| `playbooks/00-preflight.yml` | Guard inputs/key, kiểm SSH/Python, Ubuntu/private IP và sudo; không cài package, sửa service/sysctl hoặc init/join |

Ansible control node là **WSL trên laptop**; Kubernetes control plane là **một EC2**. Không cần thêm EC2 để chạy Ansible. Core đã pin hỗ trợ controller Python 3.12–3.14; WSL local được kiểm Python 3.12.3 ngày 23/10. [Ma trận Ansible](https://docs.ansible.com/projects/ansible/latest/reference_appendices/release_and_maintenance.html), [core 2.21.5](https://pypi.org/project/ansible-core/2.21.5/).

### 5.2. Bước 1 — chuẩn bị controller local

Trong PowerShell mở Ubuntu, sau đó **toàn bộ lệnh Bash dưới đây chạy trong Ubuntu WSL**, không chạy trên EC2:

```powershell
wsl -d Ubuntu
```

Trên máy Ubuntu WSL mới, cần `python3-venv` để tạo môi trường riêng. Lệnh cài bên dưới chạy trên laptop. Ngày 23/10, người vận hành đã gửi output core 2.21.5/Python 3.12.3 từ đúng venv/config; máy đó có thể tiếp tục bước 2, không cần lặp phần setup cơ bản. [Mốc K8S-01](../../docs/evidence/README.md#3-os-kubernetes-và-môi-trường--lân-phúc).

```bash
sudo apt update
sudo apt install -y python3-venv
cd /mnt/c/Users/MSi/IdeaProjects/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep
bash infrastructure/kubernetes/ansible/scripts/setup-controller.sh
source "$HOME/.local/share/nt548/ansible-venv/bin/activate"
export ANSIBLE_CONFIG="$PWD/infrastructure/kubernetes/ansible/ansible.cfg"
ansible --version
```

Kết quả cần có: `ansible [core 2.21.5]`, config file trỏ đúng `ansible/ansible.cfg`, Python trong venv. Script exit **0** khi các lệnh đạt; guard exit **1**, lỗi pip/CLI giữ mã lỗi khác 0. Nếu có lỗi thì dừng, không chạy tiếp các lệnh phía sau. Có thể gọi script từ thư mục khác bằng đường dẫn đầy đủ; `--venv` cho phép đổi vị trí nhưng phải ngoài repo, trên filesystem Linux.

`venv` là môi trường Python riêng: tránh cài đè package hệ thống. Script dùng Internet để tải Python dependencies; lần đầu cần kết nối PyPI. Nó tạo `hosts.yml` mẫu khi chưa có, **chưa có địa chỉ thật hoặc SSH tới EC2**. Chạy lại giữ inventory đã sửa và venv hiện có; không dùng `--clear`. Khi mở terminal mới, chạy lại `source` và `export`. Đặt `ANSIBLE_CONFIG` rõ vì config trong thư mục world-writable có thể bị Ansible bỏ qua, thường gặp với `/mnt/c`. [Quy tắc config](https://docs.ansible.com/projects/ansible/latest/reference_appendices/config.html).

### 5.3. Bước 2 — chuẩn bị key và điền đúng ba máy

Trước khi chạy remote, trong **PowerShell ở gốc repo**:

```powershell
pwsh -NoProfile -File .\ops.ps1 infra status
pwsh -NoProfile -File .\ops.ps1 infra verify
```

`status` cần đúng ba IDs, running và health ok; `verify` cần no-change. Nếu lỗi/drift thì review trước khi tiếp tục, không tự Apply. `status` không trả IP live; `infra outputs` có thể là snapshot cũ.

**Lấy IP live và điền inventory bằng script**, chạy trong PowerShell từ gốc repo, sau khi controller WSL đã setup:

```powershell
pwsh -NoProfile -File .\infrastructure\kubernetes\ansible\scripts\Update-ClusterInventory.ps1
```

**Owner:** Lân; Phúc/Vân review. Cần Windows PowerShell 7.2+, Terraform/AWS CLI đã đăng nhập, backend shared đã init và Ubuntu WSL có venv mặc định. Script đọc account guard/region/state key từ metadata backend, chỉ hỏi đúng ba IDs từ Terraform outputs, yêu cầu máy running và khớp VPC/subnet/key pair baseline. IP lấy từ `describe-instances`, không lấy snapshot IP trong state. Không init/refresh/apply, sửa AWS/state, SSH hoặc đọc private key.

Inputs tùy chọn: `-AwsProfile ten-profile` (alias `-Profile`, khôi phục biến profile khi xong), `-CaBundle duong-dan-CA-da-tin-cay` nếu phiên CLI cần CA riêng, `-ShowHostFingerprints` để in ED25519 fingerprints từ system log của đúng ba EC2. TLS vẫn được xác minh, không đổi config AWS lâu dài. Script hiện dùng distro `Ubuntu` và venv mặc định của setup; nếu chọn venv khác, chưa dùng đường này trước khi thống nhất cấu hình.

Writer giữ group vars, key path, các trường khác và comments của inventory; chỉ cập nhật public/private IP và instance ID của ba alias. Chưa có file thì dùng template; chạy lại cùng dữ liệu trả `[KEEP]`. YAML sai, key trùng, anchor/alias/merge, topology lạ hoặc dữ liệu live thiếu/sai thì dừng; không reset file để chạy qua lỗi. Exit 0 khi cập nhật/giữ nguyên thành công, khác 0 khi lỗi. Inventory thật vẫn bị Git ignore. Helper Python là nội bộ, không cần gọi trực tiếp.

**Cách kiểm tay để hiểu:** trong AWS Console đúng account/region ap-southeast-1, tìm từng instance ID vừa kiểm và đối soát Name/role, public IPv4, private IPv4. Không tìm máy chỉ dựa trên public IP cũ hoặc name. Có thể điền tay theo bảng bên dưới; script là đường chạy lại để tránh tra từng máy.

Trong **WSL**, chuẩn bị key mới đã dùng cho Terraform, nằm ngoài repo Windows. Script chỉ sao chép khi chỉ định rõ nguồn; không tạo key SSH mới, không in nội dung và không ghi đè key Linux khác:

```bash
bash infrastructure/kubernetes/ansible/scripts/setup-controller.sh \
  --key-source /mnt/c/Users/MSi/.ssh/nt548-g5-k8s-2026
nano infrastructure/kubernetes/ansible/inventories/shared/hosts.yml
```

Key đích mặc định `~/.ssh/nt548-g5-k8s-2026` trên Linux, quyền `0600`; preflight cũng chấp nhận `0400`. Nếu key có passphrase, nạp qua `ssh-agent` của phiên WSL theo chính sách máy quản trị, không đưa passphrase vào inventory. Không dùng key cũ `devops-cloudstack-key.pem` đã lộ hoặc bất kỳ key trong repo. Không gửi nội dung key khi báo lỗi.

Trong `hosts.yml`, thay **ba giá trị `REPLACE_*` của từng node** bằng dữ liệu đã đối soát:

| Biến | Điền gì? |
|---|---|
| `ansible_host` | Public IPv4 **live**, để WSL SSH tới máy |
| `node_private_ip` | Private IPv4 trong subnet `10.50.0.0/24`, cho kiểm đúng máy và giao tiếp nội bộ sau này |
| `ec2_instance_id` | ID thật `i-...` của chính máy đó; đây là input, playbook chưa đối soát ID qua AWS/IMDS |

Giữ đúng aliases/groups/user/Python/key path trong template. Ba public IP, private IP và instance ID phải khác nhau; không nhân inventory theo ba môi trường ứng dụng. Mọi IP ghi ở report cũ chỉ là snapshot. Sau stop/start hoặc recreate, chạy lại `Update-ClusterInventory.ps1` trước preflight; `setup-controller.sh` chỉ chuẩn bị môi trường và giữ inventory, không tự cập nhật IP.

### 5.4. Bước 3 — kiểm inputs local, sau đó xác minh SSH host

Trong **WSL**, sau khi activate venv và export config ở bước 1:

```bash
ansible-inventory --graph
ansible-playbook infrastructure/kubernetes/ansible/playbooks/00-preflight.yml --syntax-check
ansible-playbook infrastructure/kubernetes/ansible/playbooks/00-preflight.yml --list-hosts
ansible-playbook infrastructure/kubernetes/ansible/playbooks/00-preflight.yml --tags inventory
```

Ba lệnh đầu chỉ kiểm cách đọc source/danh sách host; `--tags inventory` mới chạy guard topology, định dạng/trùng IP/ID và metadata quyền key **trên controller**, không SSH. Cần exit 0 và danh sách đúng ba alias. Dừng nếu còn placeholder, thiếu inventory hoặc guard lỗi. Đây chưa chứng minh EC2 thật đúng ID, SSH hay sudo hoạt động.

Lấy IP live kèm fingerprint bằng entrypoint hiện có, chạy trong **PowerShell**:

```powershell
pwsh -NoProfile -File .\infrastructure\kubernetes\ansible\scripts\Update-ClusterInventory.ps1 -ShowHostFingerprints
```

Tùy chọn này đọc `get-console-output --latest` theo từng instance ID qua AWS đã xác thực; chỉ trích ED25519 trong block `BEGIN SSH HOST KEY FINGERPRINTS` hoàn chỉnh cuối cùng. Không dùng fingerprint key đăng nhập hoặc in toàn bộ system log. Thiếu/mập mờ/trùng fingerprint giữa các máy thì dừng trước khi cập nhật inventory; script không tự ghi `known_hosts`. Đây là snapshot từ log khởi tạo, chưa chứng minh máy đang nhận SSH. [AWS: đối chiếu host fingerprint](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/connection-prereqs-general.html), [CLI console output](https://docs.aws.amazon.com/cli/latest/reference/ec2/get-console-output.html).

Tiếp theo kiểm SSH từ WSL **tới từng máy**, chọn ED25519 để so đúng thuật toán với output vừa lấy. Thay `PUBLIC_IP_DA_DOI_SOAT` bằng IP live tương ứng; không paste nguyên placeholder:

```bash
ssh -o HostKeyAlgorithms=ssh-ed25519 -o StrictHostKeyChecking=ask \
  -i "$HOME/.ssh/nt548-g5-k8s-2026" ubuntu@PUBLIC_IP_DA_DOI_SOAT hostname
```

Trước khi chấp nhận host key, đối chiếu đủ chuỗi SHA256 và thuật toán cho **đúng instance ID**. Khớp mới nhập `yes` để WSL lưu vào `known_hosts`. Lệnh chỉ chạy `hostname` trên EC2 rồi tự trở về WSL; chạy lần lượt cho ba IP, không cần giữ ba phiên SSH hoặc gõ `exit`. Termius có known hosts riêng, không chuyển sự tin cậy sang WSL. Nếu fingerprint đổi sau recreate, xác minh lại máy mới trước khi sửa đúng entry cũ; không xóa toàn bộ known_hosts hoặc tắt checking. Nếu lỗi/timeout/fingerprint khác thì dừng, chưa chạy bước 4.

Private key chứng minh quyền đăng nhập của bạn; host fingerprint nhận diện máy chủ. Nếu key có passphrase, SSH có thể hỏi khi kết nối. Trước khi chạy Ansible không tương tác, cần nạp key vào ssh-agent của WSL nếu chưa có agent giữ key; không đưa passphrase vào inventory hoặc log.

Trong phiên WSL mới, kiểm agent và mở khóa key theo [BUG-SSH-01](#bug-ssh-01). Chạy trong cùng terminal sẽ gọi Ansible; không lưu passphrase vào file cấu hình.

### 5.5. Bước 4 — chạy preflight từ WSL

**Đường chạy gọn sau khi đã cập nhật inventory:** owner Phúc, Lân review. Trong terminal **Bash của Ubuntu WSL**, từ gốc repo:

```bash
source infrastructure/kubernetes/ansible/scripts/prepare-session.sh
```

Một lệnh này thay phần activate/export, chuẩn bị agent, SSH ba máy và gọi `00-preflight.yml`. Script kiểm inputs local trước khi mở agent/SSH, đọc IP từ inventory thay vì hard-code. Dùng controller venv mặc định ở `$HOME/.local/share/nt548/ansible-venv`; chưa có thì chạy `setup-controller.sh`. Inventory cần được đối soát live bằng collector ở bước 2; session script không gọi AWS hoặc tự cập nhật IP.

Script so fingerprint **khóa đăng nhập EC2** với danh tính agent đã nạp; khớp thì giữ agent, không hỏi passphrase thừa. Thiếu agent thì mở agent trong terminal hiện tại; thiếu đúng key thì `ssh-add` hỏi passphrase qua terminal. Không đọc/lưu passphrase hoặc bỏ mã hóa key. Fingerprint của khóa đăng nhập khác với fingerprint **máy chủ** mà SSH hiển thị tiếp theo. [OpenSSH ssh-add](https://man.openbsd.org/ssh-add).

Khi IP chưa có trong `known_hosts`, từng lệnh SSH vẫn yêu cầu bạn đối chiếu ED25519 của đúng EC2 như bước 3 rồi mới nhập `yes`. Script không tự chấp nhận host lạ, không lấy `ssh-keyscan` làm nguồn tin cậy và không xóa entry khi fingerprint khác. Host đã tin cậy đi tiếp tự động; IP mới sau Stop/Start có thể cần xác nhận lại. Nếu console output không còn block fingerprint sau Start, collector với `-ShowHostFingerprints` sẽ dừng; có thể lấy riêng IP bằng collector không có switch đó, nhưng phải đối chiếu host key với bản đã tin cậy của **cùng instance** hoặc nguồn AWS đã xác minh trước khi xác nhận SSH.

Mỗi SSH chỉ chạy `hostname`, trở về WSL rồi chuyển máy kế tiếp. Sau ba máy, script gọi full preflight kiểm Python/Ubuntu/private IP/sudo. Đây là các probe qua SSH, không cài OS/Kubernetes hoặc gọi playbook triển khai. Session hiện chỉ hỗ trợ baseline SSH trực tiếp cổng 22, cùng key; chặn inventory có SSH common/extra args riêng hoặc biến `ANSIBLE_INVENTORY` ghi đè thay vì bỏ qua chúng. Tên/IP/ID sai, nạp key lỗi, SSH lỗi hoặc preflight lỗi đều trả khác `0` và dừng, chưa chạy bước triển khai sau đó.

**Vì sao dùng `source`:** venv, `ANSIBLE_CONFIG` và socket agent cần giữ trong chính terminal sẽ chạy Ansible. Gọi bằng `bash .../prepare-session.sh` sẽ bị từ chối; gọi từ `ops.ps1` cũng không thể đổi môi trường của terminal WSL cha nên không thêm route PowerShell chỉ để gọi hộ. Script giữ thư mục hiện tại và tùy chọn Bash; không sửa startup profile. Chạy lại cùng lệnh an toàn: giữ agent có đúng key, chỉ hỏi host chưa tin cậy và chạy lại probe. Khi lỗi, sửa nguyên nhân rồi source lại; venv/config/agent đã chuẩn bị có thể vẫn tồn tại trong terminal.

Đạt khi ba node `changed=0 unreachable=0 failed=0` và có dòng `[OK] Phiên WSL và preflight ba EC2 đạt`. Giữ terminal đó để chạy playbook tiếp theo; kết quả này chưa kiểm API Kubernetes, node Ready hoặc Argo CD. Nếu dừng giữa chừng, các host bạn đã xác nhận vẫn được OpenSSH lưu như khi SSH tay.

**Cách chạy tay để học hoặc chẩn đoán:** sau khi đã tự chuẩn bị venv/config/agent và xác minh ba host theo bước 3:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/00-preflight.yml
```

Playbook có thứ tự: guard local → `ping` → facts Ubuntu 24.04/x86_64/private IP → `sudo -n id -u` phải trả `0`. `ping` là kiểm đăng nhập/Python qua SSH, **không phải ICMP**, chưa kiểm sudo hoặc cluster. [Module ping](https://docs.ansible.com/projects/ansible/latest/collections/ansible/builtin/ping_module.html).

Đạt khi task ping thành công trên cả ba và recap từng máy `unreachable=0`, `failed=0`, `changed=0`; exit **0**. Lỗi có exit khác 0 và phải xử lý trước cụm B. Ansible có thể tạo file module tạm trong home trên máy đích; playbook này không thay cấu hình OS hoặc cài package. Số `changed=0` ở probe chỉ đọc chưa là bằng chứng idempotency của một cluster đã bootstrap.

Không dùng `--limit`, `--check` hoặc bỏ task để nhận PASS: cụm A bắt buộc kiểm cả ba máy thật, nên guard chặn chạy thiếu máy/check mode. Không có task tự cài Python/đổi SG/khởi động máy khi kết nối lỗi. Chạy lại cùng lệnh sau khi sửa nguyên nhân; nguồn và đầu vào không đổi thì probe vẫn chỉ đọc. Gửi recap và lỗi nếu có, không gửi key/token. Ghi ngày, instance IDs và kết quả tại [checklist K8S-01](../../docs/evidence/README.md#3-os-kubernetes-và-môi-trường--lân-phúc).

| Triệu chứng | Cách xử lý |
|---|---|
| `ensurepip`/venv lỗi | Cài `python3-venv` trong Ubuntu WSL rồi chạy lại setup; không dùng `sudo pip` |
| `config file = None` | Activate venv và export `ANSIBLE_CONFIG` bằng đường dẫn đúng từ gốc repo |
| No hosts/placeholder/trùng máy | Sửa inventory local; không coi syntax-check thành công là inputs hợp lệ |
| Key thiếu/quyền sai | Dùng `--key-source` ngoài repo để chuẩn bị; nếu key Linux đã khác, dừng đối soát, không ghi đè |
| Host key verification failed | Đối chiếu fingerprint đúng EC2; trust riêng trong WSL |
| Timeout | Kiểm EC2 live/IP mới, mạng/VPN và SG cho public IP quản trị hiện tại; không mở SSH toàn Internet |
| Permission denied | Kiểm user `ubuntu`, đúng key đã đăng ký với EC2; nếu kèm `ssh_askpass`, xem [BUG-SSH-01](#bug-ssh-01) |
| Ping đạt nhưng sudo lỗi | Kiểm quyền sudo của image/user; không bỏ task hoặc lưu mật khẩu trong inventory |

<a id="bug-ssh-01"></a>
#### BUG-SSH-01 — Ansible không dùng được key EC2 qua SSH agent

**Owner:** Phúc; Lân review. **Ghi nhận:** 25/10/2026. **Triệu chứng:** task Ansible ping báo `ssh_askpass: exec(/usr/bin/ssh-askpass): No such file or directory`, `Permission denied (publickey)` và `UNREACHABLE` trên ba node. Lỗi xảy ra khi SSH từ WSL vào EC2, trước bước cấu hình deploy key GitHub cho Argo CD.

**Nguyên nhân của lần này:** có agent giữ đúng key EC2 đã mở khóa, nhưng phiên SSH/Ansible cần biến `SSH_AUTH_SOCK` để tìm agent. Sau khi trỏ phiên chạy tới socket đã xác minh, SSH và preflight đều đạt. Cùng thông báo `publickey` cũng có thể do sai user/key; chỉ kết luận lỗi agent sau khi đối chiếu.

**Chẩn đoán trong chính terminal Ubuntu WSL chạy Ansible:**

```bash
ssh-add -l
```

- `Could not open a connection to your authentication agent`: terminal chưa kết nối được agent; chuẩn bị agent bằng hai lệnh dưới.
- `The agent has no identities`: agent đã kết nối nhưng chưa giữ key; chỉ cần chạy lệnh `ssh-add` dưới.
- Có fingerprint: đối chiếu với `ssh-keygen -lf "$HOME/.ssh/nt548-g5-k8s-2026.pub"`. Nếu vẫn lỗi, kiểm inventory đang chọn đúng key EC2 và user `ubuntu`.

Để làm các bước chuẩn bị bằng một lệnh, dùng [prepare-session.sh ở bước 4](#55-bước-4--chạy-preflight-từ-wsl). Script kiểm đúng fingerprint của key trong inventory, giữ agent đang dùng được và chỉ nạp key khi cần; không cần tạo agent mới mỗi lần.

**Khắc phục khi cần mở agent trong terminal mới:**

```bash
eval "$(ssh-agent -s)"
ssh-add "$HOME/.ssh/nt548-g5-k8s-2026"
```

`ssh-agent` giữ danh tính đã mở khóa trong bộ nhớ; `ssh-add` hỏi passphrase tại terminal, không hiện ký tự khi nhập. Nếu dùng lại agent đã có, export `SSH_AUTH_SOCK` tới đúng socket còn sống đã đối chiếu fingerprint, thay vì tạo agent mới. Socket là đường dẫn tạm; không chép socket của lần xử lý này vào Git, inventory hoặc cấu hình cố định. Không cài `ssh-askpass` chỉ để vượt lỗi, bỏ passphrase hay tắt host-key checking.

**Xác minh và chạy tiếp trong cùng terminal:**

```bash
ssh-add -l
ansible-playbook infrastructure/kubernetes/ansible/playbooks/00-preflight.yml
```

Đạt khi fingerprint đúng và cả ba node `changed=0 unreachable=0 failed=0`; sau đó chạy lại playbook đã bị chặn. Với bước 59, key mở khóa ở đây là `nt548-g5-k8s-2026`; key `nt548-g5-argocd-github-2026` là credential riêng để Argo CD đọc GitHub. Phạm vi kiểm chứng của lần sửa và kết quả thật ghi tại [nhật ký chung](../../docs/evidence/README.md#7-nhật-ký-kiểm-chứng-gọn).

### 5.6. Kiểm tra code trước khi chạy thật

Sau khi chuẩn bị venv ở bước 1, từ gốc repo trong WSL:

```bash
python -m unittest discover -s infrastructure/kubernetes/tests -v
```

Collector Windows được kiểm riêng trong PowerShell bằng CLI giả, không dùng account/WSL thật:

```powershell
pwsh -NoProfile -File .\infrastructure\kubernetes\tests\Test-ClusterInventory.ps1
```

Suite collector kiểm account/backend, CLI lỗi, IDs/role/user, máy stopped, VPC/subnet/key pair, IP thiếu, EC2 thiếu/trùng, truyền dữ liệu WSL, khôi phục profile và console host fingerprints (đạt/thiếu/mập mờ/trùng/API lỗi). Suite Python writer trong lệnh unittest trên kiểm IP/ID sai/trùng, bảo toàn comments/config, YAML lỗi/anchor/symlink và rerun. Hai lớp tách biệt để kiểm lỗi trước khi ghi inventory; CI Windows gọi collector fixture, CI Linux tự discover writer tests.

Kiểm riêng session bằng `python -m unittest discover -s infrastructure/kubernetes/tests -p test_prepare_session.py -v`. Suite dùng HOME/repo/venv/CLI giả để kiểm giữ môi trường terminal, agent có đúng key/thiếu/rỗng/sai key, rerun, topology/IP/ID lỗi, SSH lỗi dừng trước preflight, preflight lỗi và cách gọi sai. Một fixture tạo key OpenSSH giả có passphrase trong temp để kiểm đọc fingerprint không cần mở khóa; không dùng key hoặc agent thật, không gọi AWS/SSH thật. CI Linux tự discover suite này.

Bộ Ansible dùng core thật trong thư mục tạm với inventory/key giả và SSH executable giả; setup dùng CLI Python/pip giả. Kiểm input, topology, key permissions/path, lỗi SSH, syntax/list-hosts, lỗi pip/venv và chạy lại không ghi đè. Không dùng key/SSH/AWS thật. Nếu không có Ansible thì các test inventory bị **SKIP**, không lấy đó làm kết quả đạt toàn bộ. Checker Bash còn kiểm syntax/ShellCheck/shfmt theo [quality README](../../scripts/quality/README.md); [workflow](../../.github/workflows/automation.yml) gọi cùng suite. Kết quả local và output preflight remote do người vận hành gửi được phân biệt tại [checklist](../../docs/evidence/README.md); chưa có run GitHub Actions hoặc nghiệm thu cluster.

## 6. Ansible cụm B: chuẩn bị hệ điều hành

**Owner:** Lân; Phúc review OS/kernel, Vân review automation. Điều kiện: cụm A đạt trên đúng ba EC2 trong cùng phiên lab, inventory/IP/known_hosts đúng, key đã nạp vào agent. Nếu stop/start hoặc recreate, làm lại đối soát IP/host theo mục 5. Không dùng cụm này để bảo trì một cluster đã chạy.

### 6.1. Cụm này giải quyết gì?

| Việc | Giải thích và tác động |
|---|---|
| Kiểm nền tảng và danh tính | Tái dùng Bash probe hiện có: CPU/RAM/disk/cloud-init/swap/NTP/cgroup/HTTPS; kiểm hostname/MAC/product_uuid khác nhau. Giữ hostname Ubuntu hiện tại |
| Guard máy mới | Nếu có kubelet.conf/admin.conf/kubelet config/etcd member thì dừng toàn cụm trước khi role sửa OS; không reset hoặc xóa dữ liệu |
| Giữ swap tắt | Probe yêu cầu swap **đang tắt**. Role comment mọi dòng swap đang bật trong `/etc/fstab`, giữ dòng mount khác, tạo backup nếu sửa. Không xóa swapfile hoặc cưỡng bức `swapoff` |
| Nạp `overlay` | Module kernel hỗ trợ filesystem phân lớp của containerd. Lưu vào `/etc/modules-load.d/nt548-kubernetes.conf`, `modprobe` chỉ khi chưa nạp |
| Bật IPv4 forwarding | Cho Linux chuyển gói IPv4 giữa các interface. Lưu `net.ipv4.ip_forward = 1` vào `/etc/sysctl.d/99-nt548-kubernetes.conf`, bật ngay nếu giá trị runtime chưa là `1` |
| Kiểm sau thay đổi | Đọc lại overlay/forwarding/swap; sai phải FAIL. Chạy lại trước bootstrap cần không thay đổi nếu trạng thái không drift |

Nguồn: [prerequisites kubeadm: danh tính và swap](https://kubernetes.io/docs/setup/production-environment/tools/kubeadm/install-kubeadm/), [IPv4 forwarding và yêu cầu phụ thuộc network implementation](https://kubernetes.io/docs/setup/production-environment/container-runtimes/#enable-ipv4-packet-forwarding). `overlay` là lựa chọn theo hướng containerd của đồ án. Chưa chốt CNI nên chưa tự đặt các tham số bridge/filter, `br_netfilter`, port matrix hoặc Pod CIDR.

Nếu probe báo swap/NTP/cloud-init/network lỗi, dừng và xử lý nguyên nhân trước; playbook không tự vượt qua lỗi. Swap qua `systemd.swap`/zram/service khác ngoài fstab cần review riêng; cụm này không tuyên bố quản lý mọi nguồn swap. Cấu hình boot đã được ghi, nhưng phải có bài kiểm reboot có kiểm soát sau đó mới nghiệm thu persistence. Không tự reboot hoặc sửa SSH, SG, route, package repository trong bước này.

### 6.2. File mới nằm đâu và dùng làm gì?

| File | Trách nhiệm |
|---|---|
| [playbooks/10-prepare-nodes.yml](ansible/playbooks/10-prepare-nodes.yml) | Entry point: chạy lại toàn bộ `00-preflight.yml`, probe/danh tính/guard cả ba máy, rồi gọi role |
| [roles/node_os/tasks/main.yml](ansible/roles/node_os/tasks/main.yml) | Trạng thái OS mong muốn và phép kiểm cuối; không cài containerd/kubeadm hoặc init/join |
| [roles/node_os/handlers/main.yml](ansible/roles/node_os/handlers/main.yml) | Chỉ `systemd daemon-reload` khi đã sửa fstab; không restart dịch vụ hoặc reboot |
| [tests/test_node_os.py](tests/test_node_os.py) | Ansible chạy flow thật với action modules mô phỏng, key/hosts/state giả; không SSH hoặc sửa `/etc`/kernel của laptop |

`roles_path = roles` trong `ansible.cfg` giúp playbook ở `playbooks/` tìm đúng role ở thư mục kế bên. Role gom các task cùng mục đích để những playbook về sau có thể dùng lại phần thích hợp, không nhân bản lệnh shell.

### 6.3. Review → áp dụng → kiểm chạy lại

Chạy **từ gốc repo trong Ubuntu WSL trên laptop**, với venv/config/agent của mục 5:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/10-prepare-nodes.yml --syntax-check
ansible-playbook infrastructure/kubernetes/ansible/playbooks/10-prepare-nodes.yml --list-tasks
```

Hai lệnh chỉ kiểm source và liệt kê việc sẽ làm, không kết nối EC2 hoặc chứng minh node đạt. Cụm A/B dùng probe thực nên **không hỗ trợ `--check --diff`** làm bản plan. Không dùng `--limit`, `--tags`, `--skip-tags`, `--start-at-task` hoặc `--step` để bỏ qua kiểm tra; giữ thứ tự đã viết.

Sau khi đọc phạm vi ở trên, người vận hành tự áp dụng:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/10-prepare-nodes.yml
```

Lệnh này có tác động OS trên **cả ba EC2** qua SSH/sudo. Nó chạy lại cụm A trước nên sẽ thấy các task cũ lặp lại; đó là kiểm điều kiện đầu vào, không tạo lại EC2. Probe HTTPS có timeout, lỗi phải hiện FAILED và dừng. Không có saved plan kiểu Terraform và không tự rollback các task đã thành công nếu lỗi ở giữa; sửa nguyên nhân rồi chạy lại trọn playbook trên cùng ba máy.

Cuối run đầu: cả ba `unreachable=0`, `failed=0`; `changed` tùy trạng thái trước đó. Sau khi run đầu đạt, chạy lại **cùng lệnh**, trước khi bootstrap cluster: cả ba cần `changed=0`, `unreachable=0`, `failed=0`, handler không chạy vô cớ. Nếu có drift thì lần chạy lại có thể sửa lại; review thay đổi thực thay vì ép `changed_when: false`.

Gửi hai recap để ghi [K8S-02](../../docs/evidence/README.md#3-os-kubernetes-và-môi-trường--lân-phúc). Chưa tick cluster Ready: runtime/packages, init/join, CNI/DNS và reboot test là các bước sau. Sau bootstrap, guard máy mới sẽ chặn playbook này; bảo trì node đang phục vụ workload cần flow riêng.

### 6.4. Kiểm offline trước khi chạy thật

```bash
python -m unittest discover -s infrastructure/kubernetes/tests -p test_node_os.py -v
```

Fixture kiểm cả ba probe trước thay đổi, identity trùng, cluster đã có, chạy thiếu/check/tags, lỗi kernel, sysctl ghi nhưng đọc lại sai, swap xuất hiện, bảo toàn dòng mount, chạy lại và sửa drift. Action modules là giả: kết quả này không chứng minh kernel/systemd/fstab thực đã được cấu hình, không thay run và reboot test trên EC2. [Workflow](../../.github/workflows/automation.yml) đã discover suite qua `test_*.py`; chưa có run CI mới.

## 7. Ansible cụm C1: cài và kiểm containerd

**Owner:** Lân; Phúc review runtime/cgroup, Vân review automation. Điều kiện: cả ba máy đạt cụm B và chưa init/join cluster; dùng đúng phiên WSL/venv/config/agent đã chuẩn bị. Người vận hành tự chạy các lệnh có tác động EC2.

### 7.1. Vì sao cần containerd?

Containerd là dịch vụ chạy và quản lý container trên từng node. Kubelet sẽ giao việc qua **CRI** (Container Runtime Interface); containerd dùng runtime cấp thấp như runc để chạy tiến trình container. Đợt này chỉ cài containerd, chưa cài kubelet/kubeadm/kubectl/crictl và chưa tạo cluster.

**Baseline kiểm ngày 23/10/2026:** containerd **2.3.6**, nhánh 2.3 LTS; gói Ubuntu Noble amd64 chính thức là `containerd.io` và có kèm runc. [Support/matrix containerd](https://containerd.io/releases/) liệt kê nhánh 2.3 cho Kubernetes 1.36/1.37; Kubernetes đã pin ở C2; CNI network implementation còn cần chốt. [Release 2.3.6](https://github.com/containerd/containerd/releases/tag/v2.3.6).

| Quyết định | Thực hiện |
|---|---|
| Nguồn package | File .deb từ kho chính thức Docker cho Ubuntu 24.04; không cài Docker Engine hoặc thêm đường cài Ubuntu containerd/runc song song |
| Pin artifact | Version, URL và SHA-256 trong [20-install-containerd.yml](ansible/playbooks/20-install-containerd.yml); hash đối chiếu từ [Packages.gz Noble amd64](https://download.docker.com/linux/ubuntu/dists/noble/stable/binary-amd64/Packages.gz), HTTPS giữ xác minh TLS |
| Cài package | APT cài .deb đã kiểm hash; dependencies dùng kho APT của máy và giữ xác thực. Không mặc định APT xác minh chữ ký riêng của file .deb tải lẻ |
| Quản lý version | Hold containerd.io bằng dpkg; nâng cấp cần review pin, artifact, tương thích và lịch bảo trì. Không tự unhold/downgrade |
| Cấu hình | TOML schema v3, CRI images/runtime được yêu cầu khởi tạo, overlayfs, socket `/run/containerd/containerd.sock`, runc `SystemdCgroup=true` |
| Phạm vi | Đúng version, service active/enabled, socket trả lời, config parse được và plugin CRI status ok. Chưa là bằng chứng CRI RPC, image pull hoặc chạy Pod |

Nguồn: [Docker: cài từ package](https://docs.docker.com/engine/install/ubuntu/#install-from-a-package), [containerd 2.3: CRI config](https://github.com/containerd/containerd/blob/v2.3.6/docs/cri/config.md), [Kubernetes: cgroup/runtime](https://kubernetes.io/docs/setup/production-environment/container-runtimes/). Với cgroup v2 trên Ubuntu, kubelet và runtime cần driver thống nhất; bước này đặt **file cấu hình** runtime, bước crictl/kubelet sau sẽ kiểm tiếp trạng thái dùng thực.

### 7.2. Các file và thứ tự chạy

| File | Trách nhiệm |
|---|---|
| [playbooks/20-install-containerd.yml](ansible/playbooks/20-install-containerd.yml) | Import B, do đó kiểm lại A/B; giữ pin artifact, đọc package và guard cả ba máy trước role |
| [roles/container_runtime/tasks/main.yml](ansible/roles/container_runtime/tasks/main.yml) | Tải/kiểm hash, cài đúng gói, hold, template, enable/start service và đọc lại kết quả |
| [roles/container_runtime/templates/config.toml.j2](ansible/roles/container_runtime/templates/config.toml.j2) | Cấu hình containerd 2.x; validate bằng chính containerd trước khi thay file, có backup |
| [roles/container_runtime/handlers/main.yml](ansible/roles/container_runtime/handlers/main.yml) | Restart chỉ khi package/template đổi; cùng một run gom thông báo thành một lần gọi handler |
| [tests/test_container_runtime.py](tests/test_container_runtime.py) | Tái dùng fixture OS; kiểm guard/failure/rerun bằng modules giả, không APT/SSH thật |

Không tự gỡ runtime khác. Có package xung đột, containerd.io khác pin, binary cài tay `/usr/local/bin/containerd` hoặc config không thuộc package thì dừng để review. Sau init/join, guard B sẽ chặn để tránh dùng flow cài đầu cho bảo trì cluster.

### 7.3. Review rồi người vận hành áp dụng

Từ **gốc repo trong Ubuntu WSL trên laptop**, sau khi chắc chắn recap B có failed/unreachable=0 và rerun changed=0 trên cả ba máy:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/20-install-containerd.yml --syntax-check
ansible-playbook infrastructure/kubernetes/ansible/playbooks/20-install-containerd.yml --list-tasks
```

Hai lệnh trên không cấu hình EC2. Đọc danh sách và phạm vi rồi tự chạy:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/20-install-containerd.yml
```

Playbook có tác động cả ba EC2 qua SSH/sudo. Nó tạo cache package, cài containerd.io và dependencies nếu cần, đặt hold, cấu hình service. Package install có thể tự start service; handler áp dụng cấu hình sau đó. Không reboot hoặc tạo EC2. Lỗi giữa chừng không tự rollback các task đã xong: sửa nguyên nhân rồi chạy lại trọn playbook; không dùng force/gỡ package/tắt TLS để bỏ qua.

Nếu thiếu `python3-apt`, package_facts/apt sẽ lỗi trước khi cài runtime; review dependency của image, không cài pip package thay thư viện APT hệ thống. Download/checksum/dependencies/lock/service/parser/plugin lỗi đều cần xử lý nguyên nhân. Không dùng check/limit/tags để bỏ qua guard A/B.

Run đầu cần failed/unreachable=0 trên ba máy; changed có thể lớn hơn 0. Sau khi đạt, chạy lại **cùng lệnh**: trạng thái không đổi cần changed=0, không tải/cài lại hoặc restart vô cớ. Service bị stop là drift, playbook có thể start lại và báo changed đúng thực tế.

### 7.4. Phạm vi bằng chứng

- `ctr version` gọi daemon qua socket và kiểm version phía **Server**, không chỉ CLI.
- `ctr plugins ls` kiểm CRI images/runtime đã khởi tạo; chưa gọi API CRI qua crictl.
- `containerd config dump` đọc/parse **file cấu hình**, không truy vấn cấu hình cgroup đang dùng của container chạy.
- Chưa pull image hoặc chạy container/Pod. CNI chưa cài thì chưa nghiệm thu network readiness đầy đủ.
- Default sandbox image binary 2.3.6 trả về là `registry.k8s.io/pause:3.10.2`; sẽ đối chiếu khi pin kubeadm, chưa xác nhận pull được.
- Run đầu/rerun/reboot và output service thực ghi riêng tại [checklist K8S](../../docs/evidence/README.md#3-os-kubernetes-và-môi-trường--lân-phúc).

Kiểm source bằng suite offline:

```bash
python -m unittest discover -s infrastructure/kubernetes/tests -p test_container_runtime.py -v
```

APT/download/service trong fixture là giả. Ngoài suite, đã tải .deb vào temp WSL, đối chiếu SHA-256 rồi chỉ giải nén/chạy `containerd config dump` kiểm template; không cài package, chạy daemon/service hoặc gọi SSH/AWS. C2 đã có source ở mục 8; kết quả chạy thực giữ riêng tại checklist.

## 8. Ansible cụm C2: công cụ Kubernetes và kiểm CRI

**Owner:** Lân; Phúc review Kubernetes/CRI, Vân review automation. Người vận hành báo đã cài containerd 2.3.6, chưa cung cấp recap C1; C2 luôn chạy lại A/B/C1 để kiểm đúng máy và runtime trước. Cụm này dành cho ba node **chưa init/join cluster**.

### 8.1. Cài công cụ nào và vì sao?

| Package / công cụ | Mục đích | Pin ngày 23/10/2026 |
|---|---|---|
| kubeadm | Tạo/join cluster ở bước sau; bước này chỉ kiểm version và danh sách image | 1.36.5-1.1 |
| kubelet | Nhận việc và quản lý Pod trên từng node sau bootstrap | 1.36.5-1.1 |
| kubectl | CLI gọi Kubernetes API; hiện chỉ kiểm client vì chưa có API server | 1.36.5-1.1 |
| cri-tools / crictl | Gọi CRI Version/Status/RuntimeConfig/ImageService để kiểm containerd thật | 1.36.0-1.1 |
| kubernetes-cni | Bộ binary CNI cơ bản do package kubelet cần; **chưa triển khai mạng Calico/Cilium** | 1.9.1-1.1 |

Kubernetes 1.36 còn trong support window, containerd 2.3 được liệt kê cho nhánh này. Metadata chính thức đã kiểm có đúng các gói amd64 trên; crictl cùng minor 1.36. Nguồn: [release Kubernetes](https://kubernetes.io/releases/1.36/), [matrix containerd](https://containerd.io/releases/), [kho v1.36](https://pkgs.k8s.io/core:/stable:/v1.36/deb/), [cri-tools 1.36.0](https://github.com/kubernetes-sigs/cri-tools/releases/tag/v1.36.0). Đây là lựa chọn baseline, chưa là chứng nhận tích hợp trên ba EC2.

### 8.2. Luồng và file nguồn

| File | Trách nhiệm |
|---|---|
| [30-install-kubernetes-tools.yml](ansible/playbooks/30-install-kubernetes-tools.yml) | Import A/B/C1, đọc pins và key hash từ [bootstrap-versions.yml](ansible/vars/bootstrap-versions.yml), guard version/binary cài tay trước thay đổi C2 |
| [kubernetes_packages/tasks/main.yml](ansible/roles/kubernetes_packages/tasks/main.yml) | Kho có chữ ký, cài/hold package, trạng thái kubelet, kiểm binary/CRI và image cache/pull |
| [kubernetes.sources.j2](ansible/roles/kubernetes_packages/templates/kubernetes.sources.j2) | Kho APT deb822 đúng minor; Signed-By chỉ tin key của kho này |
| [crictl.yaml.j2](ansible/roles/kubernetes_packages/templates/crictl.yaml.j2) | Ghim runtime/image endpoint vào Unix socket của containerd |
| [test_kubernetes_packages.py](tests/test_kubernetes_packages.py) | Fixtures cho guard, APT lỗi, CRI lỗi, pull lỗi/cache và rerun; không cloud |

Role tải public signing key với TLS và SHA-256 cố định; key ASCII `.asc` được APT hỗ trợ. Sau đó APT kiểm metadata có chữ ký và cài đúng năm phiên bản; không dùng kho cũ apt.kubernetes.io. Trường hợp package đã có khác pin hoặc binary cài tay trong `/usr/local/bin` thì dừng, không tự unhold/gỡ/downgrade. [Hướng dẫn upstream](https://kubernetes.io/docs/setup/production-environment/tools/kubeadm/install-kubeadm/).

Kubelet được **enable nhưng giữ stopped trước init/join**. Package install dùng `policy_rc_d: 101` để chặn auto-start lúc cài; bước bootstrap sau sẽ tạo cấu hình và start/restart kubelet. Task stopped này chỉ hợp lệ cho máy mới; guard A/B chặn node đã có dấu vết cluster. Cài package xong không có nghĩa kubelet phải active ngay.

Nếu boot lại trước init, service đã enable có thể thử chạy nhưng chưa có cấu hình kubeadm; không dùng việc đó làm bằng chứng cluster hỏng/đã hoạt động. Cụm này không tự reboot; bước init/join sẽ quản lý trạng thái kubelet tiếp theo.

### 8.3. Kiểm CRI và image pull cụ thể

1. Kiểm package/binary versions, không gọi Kubernetes API.
2. `crictl version` gọi Version RPC: containerd, đúng runtime version và CRI v1.
3. `crictl runtime-config` gọi RuntimeConfig RPC: cần `cgroup driver: SYSTEMD` từ runtime đang chạy. Crictl 1.36 trả text ở lệnh này, không dùng cờ JSON.
4. `crictl info --quiet -o json` cần RuntimeReady=true; NetworkReady=false được chấp nhận trước CNI. Quiet tránh xuất verbose config không cần thiết.
5. `kubeadm config images list --kubernetes-version v1.36.5` phải chọn đúng một sandbox image `registry.k8s.io/pause:3.10.2`, khớp default của containerd 2.3.6 đã kiểm parser.
6. Đọc cache qua CRI, chỉ `crictl pull` pause khi chưa có; đọc lại để xác nhận cache chứa image đó. Báo `pulled_this_run` để phân biệt pull trong run này với cache sẵn.

Nguồn: [crictl](https://github.com/kubernetes-sigs/cri-tools/blob/v1.36.0/docs/crictl.md), [RuntimeConfig CLI](https://github.com/kubernetes-sigs/cri-tools/blob/v1.36.0/cmd/crictl/runtime_config.go), [containerd Runtime/NetworkReady](https://github.com/containerd/containerd/blob/v2.3.6/internal/cri/server/status.go). Không tạo Pod/container, không xóa cache để giả lập lần pull mới và không gọi init/join.

### 8.4. Review → người vận hành áp dụng → chạy lại

Từ gốc repo trong **Ubuntu WSL trên laptop**, giữ venv/config/agent đã chuẩn bị và đối soát IP nếu vừa stop/start:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/30-install-kubernetes-tools.yml --syntax-check
ansible-playbook infrastructure/kubernetes/ansible/playbooks/30-install-kubernetes-tools.yml --list-tasks
```

Sau khi đọc phạm vi, tự chạy cấu hình thật:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/30-install-kubernetes-tools.yml
```

Lệnh có thể áp dụng lại A/B/C1 nếu đang thiếu/drift, thêm kho/key APT, cài/hold công cụ, enable/stop kubelet trước bootstrap, ghi crictl config và tải pause image vào EC2 nếu chưa có. Không tạo EC2, reboot, init/join hoặc mở cổng. Không có rollback tự động khi lỗi giữa chừng; sửa nguyên nhân rồi chạy lại trọn playbook, không bỏ guard hoặc tắt xác thực.

Run đầu cần failed/unreachable=0 cả ba máy. Khi đạt, chạy lại **cùng lệnh**: không drift cần changed=0; package đúng không cài lại, cache có sẵn không pull/restart vô cớ. Gửi recap và dòng `pulled_this_run` từng node. Cache sẵn chứng minh ImageService đọc được image, không chứng minh vừa truy cập registry trong run này.

Sau C2, chưa dùng `kubectl get nodes` làm nghiệm thu: chưa có API server/kubeconfig. Còn chốt CNI/Pod-Service CIDR/API endpoint-SAN, kubeadm init/join và nghiệm thu node Ready/DNS/network. [Checklist](../../docs/evidence/README.md#3-os-kubernetes-và-môi-trường--lân-phúc) giữ trạng thái.

### 8.5. Kiểm local và giới hạn

```bash
python -m unittest discover -s infrastructure/kubernetes/tests -p test_kubernetes_packages.py -v
```

Fixtures dùng Ansible thật với package/service/CRI/image state giả. Ngoài fixture, đã kiểm public metadata/key, APT update trong temp với signature checks bật và kubeadm binary thật chỉ đọc danh sách image sau giải nén/hash check; không sửa kho hệ thống, cài package, chạy runtime hoặc gọi SSH/AWS. Workflow đã discovery suite domain, chưa có run CI hoặc C2 trên EC2 được nghiệm thu.

## 9. Ansible cụm D1: khởi tạo control plane

**Owner:** Lân; Phúc review cluster/network, Vân review automation. Đầu vào: C2 run/rerun đạt trên đúng ba EC2, giữ venv/config/SSH agent của WSL. D1 đã có log run đầu đạt từ người vận hành; chờ chạy lại theo mục 9.3, kết quả giữ tại checklist. Cụm này kết thúc ở **một control plane có API khỏe**, chưa join worker/cài CNI/Argo hoặc nghiệm thu ba node Ready.

### 9.1. Bản chất và lựa chọn mạng

Ba EC2 có runtime/package vẫn là ba máy riêng. `kubeadm init` tạo API server, etcd, scheduler/controller manager, PKI và cấu hình kubelet trên control plane. Kubeadm có bước ghi cấu hình rồi khởi động kubelet; không cần tự start kubelet trước. [Flow upstream](https://kubernetes.io/docs/setup/production-environment/tools/kubeadm/create-cluster-kubeadm/), [kubelet-start của phiên bản đã pin](https://github.com/kubernetes/kubernetes/blob/v1.36.5/cmd/kubeadm/app/cmd/phases/init/kubelet.go).

| Mạng/địa chỉ | Lựa chọn D1 | Tác dụng |
|---|---|---|
| VPC | `10.50.0.0/16` đã dựng | Mạng của các EC2, Terraform tiếp tục sở hữu |
| Pod CIDR | `10.244.0.0/16` | Không gian địa chỉ cho Pod, không phải subnet AWS mới |
| Service CIDR | `10.96.0.0/12` | IP ảo để các Pod gọi Service; không cấp cho EC2 |
| Kubernetes API | Private IP của control plane từ inventory, port `6443` | Worker tìm control plane qua VPC; không lấy public IP thay đổi sau stop/start làm endpoint nội bộ |
| CNI dự kiến | Calico VXLAN, giữ kube-proxy iptables | Mạng overlay và NetworkPolicy; D1 chưa tải/cài Calico |

Calico nhánh 3.33 được upstream kiểm với Kubernetes 1.36; VXLAN cho phép underlay không cần biết route Pod. Patch/manifest checksum và cài đặt sẽ được pin ở cụm CNI sau, chưa coi generic CNI binaries của C2 là mạng đã chạy. [Compatibility](https://docs.tigera.io/calico/latest/getting-started/kubernetes/requirements), [overlay](https://docs.tigera.io/calico/latest/networking/configuring/vxlan-ipip).

Pod/Service CIDR không được trùng nhau, VPC hoặc mạng quản trị/VPN. Filter kiểm CIDR canonical và các route IPv4 nhìn thấy trong WSL trước mọi thay đổi. Default route không bị coi là xung đột. Nếu VPN có route ở Windows nhưng không hiện trong WSL, thêm dải đó vào `additional_management_cidrs` trong [cluster.yml](ansible/vars/cluster.yml). Mạng Windows/WSL hiện đã đọc local không trùng lựa chọn này; mở VPN/mạng mới phải đối soát lại. Đây chưa phải bài kiểm packet/CNI trên EC2.

Private IPv4 của cùng EC2 giữ qua stop/start; terminate/recreate không được coi là cùng node và cần recovery riêng. Public IP vẫn dùng SSH từ WSL; ban đầu quản trị Kubernetes trên control plane qua SSH. SAN có private IP, `127.0.0.1` và `localhost` để hỗ trợ tunnel TLS sau này. Chưa tạo tunnel/kubeconfig laptop/LB/EIP hoặc đổi SG; endpoint private không tự thay luật SG hay chứng minh API không lắng nghe public interface. [AWS IP lifecycle](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/using-instance-addressing.html).

### 9.2. Các file và thứ tự chạy

| File | Công việc |
|---|---|
| [40-init-control-plane.yml](ansible/playbooks/40-init-control-plane.yml) | Import A; đọc package/OS/CRI cả ba node, chặn worker đã join, rồi chỉ gọi role trên nhóm control_plane |
| [bootstrap-versions.yml](ansible/vars/bootstrap-versions.yml) | Một nguồn version cho 20/30/40; không đổi version trong đợt này |
| [cluster.yml](ansible/vars/cluster.yml) | Tên cluster, CIDR và kế hoạch CNI; không chứa IP live/credentials |
| [cluster_network.py](ansible/filter_plugins/cluster_network.py) | Filter thuần Python kiểm CIDR/overlap, Ansible gọi trên controller |
| [control_plane/tasks/main.yml](ansible/roles/control_plane/tasks/main.yml) | Guard máy mới/receipt, render, init, hỏi API và ghi receipt khi đúng cluster |
| [kubeadm-init.yaml.j2](ansible/roles/control_plane/templates/kubeadm-init.yaml.j2) | Render bốn cấu hình: InitConfiguration, ClusterConfiguration, KubeletConfiguration, KubeProxyConfiguration |

**40 không import 10/20/30**: các cụm chuẩn bị máy mới có guard chặn cluster và task dừng kubelet. D1 dùng kiểm chỉ đọc riêng. Token init ngẫu nhiên TTL 15 phút, `--skip-token-print` và `no_log` cho task init; cụm join sẽ cấp token mới khi cần. Kubeconfig và PKI giữ root trên EC2, không fetch vào repo hoặc in ra log.

Role tạo `/etc/kubernetes/nt548-init.yaml` root `0600`, dùng `kubeadm config validate` kiểm schema rồi init. Sau đó hỏi `/readyz`, bốn Pod control plane Running/Ready, ConfigMap kubeadm và node identity/private IP/version/taint. Chỉ khi đạt mới ghi `/etc/kubernetes/nt548-bootstrap.json`: receipt không có credential, giữ instance ID và hash cấu hình để chặn chạy lại sai máy/config. Thấy file tồn tại chưa đủ kết luận API khỏe. API/config/Pod lỗi không được ghi receipt thành công.

### 9.3. Review → người vận hành chạy → kiểm lại

Tại gốc repo trong **Ubuntu WSL trên laptop**, không chạy trên EC2:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/40-init-control-plane.yml --syntax-check
ansible-playbook infrastructure/kubernetes/ansible/playbooks/40-init-control-plane.yml --list-tasks
```

Hai lệnh chỉ đọc source. Danh sách phải có kiểm cả ba node và role init riêng control plane. Không dùng `--check`, `--limit`, tags/skip-tags/start-at-task/step để bỏ guard. Sau khi đọc phạm vi, người vận hành chạy:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/40-init-control-plane.yml
```

Lệnh ghi config, tạo PKI/etcd/static Pods và khởi động kubelet trên control plane; tải image cần thiết có thể mất vài phút. Hai worker chỉ được kiểm đọc; không tạo EC2/AWS resource, join, cài Calico, reboot hoặc reset. Init không có saved plan hoặc tự rollback. Nếu fail, dừng gửi task lỗi đã loại secrets; không chạy init/reset tay để ép qua. Log init bị giấu có chủ ý; gợi ý chẩn đoán kubelet/CRI xuất ở rescue.

Mong đợi: cả ba failed/unreachable=0; worker changed=0, control plane có thay đổi lần đầu; dòng cuối `API readyz=ok`. Có đúng một node tên **control-plane** (tên node Kubernetes được cấu hình riêng, hostname Ubuntu không đổi). Trước CNI, node có thể NotReady và CoreDNS Pending; không bỏ taint để ép CoreDNS chạy trên control plane.

Khi D1 đạt, chạy lại **cùng lệnh 40** trước khi join worker: không drift cần cả ba changed=0. Lượt sau kiểm receipt/hash và API/Pod/config/node thật, không init lại, không tạo token mới hoặc restart kubelet. Gửi hai recap và dòng tổng kết, không gửi admin.conf/PKI/token. Sau join, guard D1 sẽ chặn worker đã bootstrap; bảo trì/verify toàn cluster cần cụm riêng.

Nếu muốn tự quan sát thêm, trong Termius **đúng control plane**, hai lệnh chỉ đọc sau dùng credential root tại chỗ:

```bash
sudo kubectl --kubeconfig /etc/kubernetes/admin.conf get nodes -o wide
sudo kubectl --kubeconfig /etc/kubernetes/admin.conf get pods -n kube-system -o wide
```

`--kubeconfig` chỉ đường tới thông tin kết nối/xác thực, không in nội dung file. `get nodes` liệt kê node đã gia nhập; `get pods -n kube-system` liệt kê thành phần hệ thống. D1 mới có control plane; hai worker chưa xuất hiện là đúng phạm vi.

### 9.4. Kiểm offline và bước sau

```bash
python -m unittest discover -s infrastructure/kubernetes/tests -p test_control_plane.py -v
```

Fixtures dùng Ansible thật với file/package/CRI/API/init mô phỏng. Kiểm init đúng một máy, chạy lại không đổi nhưng vẫn hỏi API, dừng trước write nếu runtime/package/worker/mạng sai, chặn init dở, config/receipt drift và không báo thành công khi API/Pod/identity sai. Không có SSH/AWS, kubeadm init hoặc daemon thực trong tests. Schema template được kiểm riêng bằng kubeadm binary đã pin trong temp; kết quả cụ thể giữ ở checklist.

Tiếp theo là pin/cài CNI và join worker bằng token ngắn hạn; nghiệm thu ba node Ready, DNS, Pod-to-Pod và NetworkPolicy sau đó. Chưa có playbook cho những bước ấy trong D1, chưa có HA, workload hoặc Argo CD được nghiệm thu.

## 10. Mở giao diện Argo CD từ laptop

**Owner:** Lân/Phúc. Sau khi bước cài Argo CD đạt, dùng [scripts/argocd/open-ui.sh](scripts/argocd/open-ui.sh) trong **Ubuntu WSL trên laptop**, từ gốc repo. Đây là thao tác truy cập Kubernetes; thư mục `ansible/scripts/` dành cho công cụ chuẩn bị controller và inventory.

Đầu vào: public IPv4 hiện tại của control plane, key `$HOME/.ssh/nt548-g5-k8s-2026`, SSH host key đã xác minh, các lệnh `ssh`, `base64`, `openssl`. Trên control plane cần sudo không tương tác và Argo CD đã chạy với chứng chỉ mặc định của bước 58. Thay IP ví dụ bằng IP trong inventory đã cập nhật:

```bash
bash infrastructure/kubernetes/scripts/argocd/open-ui.sh <PUBLIC_IP_CONTROL_PLANE>
```

`<PUBLIC_IP_CONTROL_PLANE>` là chỗ điền giá trị, không gõ nguyên dấu `< >`. Script đọc riêng chứng chỉ công khai `tls.crt`, in SHA-256 fingerprint rồi nối `127.0.0.1:8443` trên laptop qua SSH tới `127.0.0.1:8080` trên EC2; `kubectl port-forward` nối tiếp tới Service `argocd-server:443`. Khi thấy dòng `Forwarding`, mở `https://localhost:8443`. Với chứng chỉ tự ký, đối chiếu fingerprint trình duyệt với terminal trước khi xác nhận tin cậy cho site lab. Script không lấy mật khẩu, đổi Service/SG, apply manifest hoặc sao chép kubeconfig về laptop.

Giữ terminal mở; `Ctrl+C` để dừng, chạy lại cùng lệnh để mở lại. Chỉ mở một phiên với các cổng này; cổng đang bận sẽ báo lỗi. Exit `1` khi kiểm đầu vào/công cụ/key hoặc đọc chứng chỉ lỗi; SSH giữ mã thoát của nó, thường `255` khi kết nối hoặc mở tunnel lỗi, `0` khi kết thúc bình thường. Mở tunnel thành công chưa chứng minh đăng nhập hoặc đồng bộ Git thành công.

## 11. Kết nối repo GitHub private cho Argo CD

**Owner:** Phúc; Lân/Vân review SSH và credentials. [59-connect-github-repository.yml](ansible/playbooks/59-connect-github-repository.yml) cấu hình Secret `argocd/repo-nt548-github` cho repo SSH của nhóm. Ansible bootstrap sở hữu Secret này; không đưa private key hoặc Secret đã render vào GitOps. Bước này không tạo Application hoặc sync ba namespace.

Điều kiện: Argo CD đã cài; chủ repo đã thêm public deploy key với `Allow write access` không được chọn; giữ phiên WSL/venv/SSH agent/config như khi chạy 58. Cặp deploy key riêng được tạo ngoài repo và private deploy key không có passphrase để Argo dùng không tương tác. Tài khoản `ubuntu` dùng key EC2 trong inventory để vận chuyển dữ liệu, không dùng deploy key GitHub để SSH vào EC2.

Trong **cùng terminal Ubuntu WSL sẽ chạy Ansible**, kiểm agent bằng `ssh-add -l`; xem [BUG-SSH-01](#bug-ssh-01) nếu thiếu agent/key. Agent của terminal khác hoặc Termius không tự được chia sẻ với phiên WSL này. Xem [chuẩn bị SSH](#54-bước-3--kiểm-inputs-local-sau-đó-xác-minh-ssh-host) để đối chiếu key và host fingerprint.

Trước khi cấu hình Secret, kiểm kết nối chỉ đọc:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/00-preflight.yml
```

Chỉ tiếp tục khi cả ba máy `failed=0 unreachable=0`. Nếu gặp `ssh_askpass` cùng `Permission denied (publickey)`, xử lý theo [BUG-SSH-01](#bug-ssh-01) trước khi chạy lại; đây là bước xác thực SSH vào EC2.

Trong Ubuntu WSL, từ gốc repo, review cú pháp rồi chạy thật bằng hai lệnh riêng:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/59-connect-github-repository.yml --syntax-check
ansible-playbook infrastructure/kubernetes/ansible/playbooks/59-connect-github-repository.yml -e 'argocd_repository_private_key_path=/mnt/c/Users/MSi/.ssh/nt548-g5-argocd-github-2026'
```

Đường dẫn trong `-e` là file private key trên laptop nhìn từ WSL; thành viên khác thay phần tên tài khoản/đường dẫn. Không truyền nội dung key qua `-e`. Playbook kiểm metadata và đường dẫn thật, chặn `.pub`, file thiếu/symlink hoặc key trong repo; chuẩn hóa CRLF thành LF và một newline cuối trong bộ nhớ, rồi yêu cầu Python của venv Ansible mở được key không cần password qua thư viện `cryptography` trước khi gọi kubectl. Đây là dependency có sẵn của ansible-core; probe không tự cài thư viện. Probe và Secret dùng đúng cùng nội dung chuẩn hóa, không sửa file key trên đĩa. Probe nhận key qua stdin, không tạo file private key riêng, task có `no_log`; chỉ kiểm được khả năng mở key, chưa chứng minh GitHub cấp quyền cho key đó. Sau preflight chỉ cấu hình trên control plane; chặn Secret trùng tên do nguồn khác quản lý. Diff/apply dùng stdin và `no_log`, giữ kiểm SSH host key, không force hoặc bỏ xác minh GitHub host key. Key được mã hóa Base64 trong trường `data` của Kubernetes Secret; Base64 không phải mã hóa bảo mật và không chứng minh etcd đã mã hóa khi lưu.

Lần đầu kỳ vọng control plane `changed=1`, hai worker `changed=0`; cả ba `failed=0 unreachable=0`. Chạy lại cùng lệnh khi không đổi key/cấu hình: kỳ vọng `changed=0`. Exit `0` chỉ xác nhận các bước cấu hình đạt; khác `0` khi guard/SSH/API/diff/apply lỗi. Script không rollback tự động; sửa nguyên nhân rồi chạy lại, không force tiếp quản Secret.

Sau khi chạy đạt, mở Argo CD **Settings → Repositories**, refresh và kiểm repo `git@github.com:23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep.git` có **Connection Status: Successful**. Không tạo thêm kết nối cùng URL bằng `Connect Repo`; Secret của playbook đã khai báo kết nối. Nếu lỗi, gửi thông báo kết nối và recap đã che credentials. Bước verify GitHub này vẫn do người vận hành kiểm trong UI: chưa có CLI/API session tự động trên controller và playbook không tự lấy mật khẩu admin.

### 11.1. Khi Connection Status là Failed

Đưa chuột lên **dấu × đỏ bên trái chữ `Failed`**, giữ yên để tooltip hiện nguyên thông báo lỗi. Argo CD 3.5.6 gắn `connectionState.message` vào thuộc tính `title` của icon, không phải chữ trạng thái; bấm chữ `Failed` không phải cách mở lỗi. [Mã giao diện được pin](https://github.com/argoproj/argo-cd/blob/v3.5.6/ui/src/app/shared/components/connection-state-icon.tsx). Ghi lại thời điểm và lỗi đã che credentials; chưa tạo/sync Application cho tới khi kết nối đạt. `Failed` là kết quả kiểm kết nối, chưa chỉ ra một nguyên nhân cụ thể. Việc SSH vào EC2 thành công cũng chưa kiểm được chiều **Argo CD → GitHub**.

| Dấu hiệu trong thông báo | Cần kiểm trước khi sửa |
|---|---|
| `Permission denied (publickey)` hoặc `unable to authenticate` | URL đúng repo; public deploy key trên đúng repo GitHub có khớp private key cấp cho Argo không |
| `passphrase` hoặc `encrypted private key` | Deploy key Argo phải dùng được không tương tác; key EC2 có passphrase là cặp khác, không bỏ passphrase của key EC2 để sửa lỗi này |
| `knownhosts` hoặc `host key verification failed` | Đối chiếu SSH host fingerprint GitHub từ nguồn chính thức và cấu hình known hosts; không bật bỏ kiểm host key |
| `timeout`, `no such host`, `connection refused` | DNS, đường ra mạng và port tới GitHub từ repo-server; key có thể chưa được kiểm tới |

Không xuất Secret bằng `-o yaml/json`, không gửi private key/token/passphrase để chẩn đoán. Chỉ sửa đúng nhánh sau khi đọc lỗi; nếu cần đổi credentials, cập nhật qua playbook 59 để giữ một nguồn cấu hình. Sau đó kiểm lại trạng thái trong UI. Nguồn: [SSH credentials và known hosts của Argo CD](https://argo-cd.readthedocs.io/en/stable/user-guide/private-repositories/).

<a id="bug-git-01"></a>
#### BUG-GIT-01 — Deploy key của Argo CD còn passphrase

**Owner:** Phúc; Lân/Vân review. **Ghi nhận:** 25/10/2026. **Triệu chứng đã thấy trong ảnh UI:** `failed to list refs: ssh: this private key is passphrase protected`. Argo không mở được private key để kiểm repo; thông báo này chưa chứng minh quyền deploy key trên GitHub đúng hay sai. SSH agent của WSL chỉ phục vụ kết nối tới EC2, không mở khóa key trong Pod Argo CD.

Nếu đây đúng là deploy key riêng cho Argo và còn nhớ passphrase, người vận hành chạy **trong PowerShell Windows**:

```powershell
ssh-keygen -p -N "" -f "$env:USERPROFILE\.ssh\nt548-g5-argocd-github-2026"
```

`-p` đổi passphrase của file đã có; `-N ""` đặt mật khẩu mới rỗng một cách tường minh; `-f` chọn đúng private deploy key. Khi hỏi `Enter old passphrase`, nhập mật khẩu hiện tại của key; nếu trước đó đã đổi sang mật khẩu mới, dùng mật khẩu mới đó. Lệnh này không hỏi nhập mật khẩu mới nữa. Không đưa mật khẩu hiện tại vào tham số `-P` hoặc gửi vào chat. Cách này chỉ đổi lớp bảo vệ file private key, giữ nguyên cặp khóa/public fingerprint nên không cần nhờ chủ repo thêm lại public key. Giữ file ngoài Git, chỉ cấp quyền đọc repo này; **không làm lệnh trên với key EC2 `nt548-g5-k8s-2026`**. Nguồn: [OpenSSH ssh-keygen](https://man.openbsd.org/ssh-keygen).

Dòng `Your identification has been saved with the new passphrase` chỉ xác nhận lưu thành công, không xác nhận mật khẩu mới rỗng. Sau khi lưu, kiểm chỉ đọc trong cùng PowerShell (bỏ stdout public key):

```powershell
ssh-keygen -y -P "" -f "$env:USERPROFILE\.ssh\nt548-g5-argocd-github-2026" > $null
$LASTEXITCODE
```

Chỉ tiếp tục khi mã trả về là `0`; nếu báo incorrect passphrase, file vẫn có mật khẩu. Hai lệnh với tham số rỗng đã được kiểm trên PowerShell 7.6.7/Windows OpenSSH bằng key sinh tạm: đổi mật khẩu exit 0, đọc lại không cần mật khẩu exit 0, public key giữ nguyên. Không đổi cấu hình native argument passing của máy.

Sau khi công cụ báo lưu key thành công, quay lại **terminal Ubuntu WSL** đang có venv/config và agent EC2, từ gốc repo chạy lại playbook 59 với cùng đường dẫn ở mục 11. Đây là lần cập nhật Secret trên cluster, do người vận hành chạy; kỳ vọng control plane `changed=1`, workers `changed=0`, cả ba `failed=0 unreachable=0`. Bấm `REFRESH LIST` trong Repositories, chờ trạng thái cập nhật và kiểm `Successful`; nếu vẫn `Failed`, lấy tooltip mới. Rerun khi Secret đã khớp kỳ vọng `changed=0`. Nếu quên passphrase, cần tạo deploy key mới và đăng ký lại public key; không thể gỡ passphrase cũ bằng cách bỏ trống câu trả lời.

**Phòng tái diễn:** playbook 59 hiện kiểm mở key với passphrase rỗng và chặn key hỏng/còn mã hóa trước bước ghi Secret. Việc đổi passphrase vẫn do người vận hành tương tác tại máy local; playbook không nhận hoặc lưu passphrase. Fixtures dùng key sinh tạm không có quyền Git/EC2, có cả key hợp lệ, key có passphrase và dữ liệu không phải private key.

**Nếu probe báo `ok` nhưng task sau FAILED:** task probe có `failed_when: false` để ghi nhận mã trả về và giấu stdout/stderr bằng `no_log`; task assert kế tiếp mới quyết định đạt. `ok` ở probe chưa chứng minh key mở được. Run người vận hành gửi ngày 25/10 có control-plane `ok=16 changed=0 failed=1`, workers `ok=5 changed=0 failed=0`; dừng trước kubectl, Secret chưa được cập nhật. Thông báo cũ chưa phân biệt được nguyên nhân.

Kiểm local với key sinh tạm cho thấy CRLF hoặc thiếu newline cuối cũng trả `error in libcrypto` dù key không có passphrase. Cùng lỗi libcrypto có thể xuất hiện khi ssh-keygen đọc key có passphrase qua pipe `/dev/stdin`; không dùng riêng chuỗi lỗi đó để kết luận. Playbook đã bổ sung chuẩn hóa xuống dòng cho cả probe/Secret và dùng parser `cryptography` trong bộ nhớ với mã lỗi cố định, không in stderr hoặc key. [API parser chính thức](https://cryptography.io/en/latest/hazmat/primitives/asymmetric/serialization/). Chạy lại lệnh 59 ở mục 11 bằng bản đã cập nhật:

| Kết quả | Hướng xử lý |
|---|---|
| Qua probe và cập nhật Secret đạt | Kiểm Connection Status trong UI, chưa tự coi GitHub đã chấp nhận key |
| `DEPLOY_KEY_ENCRYPTED` | Key tại đúng đường dẫn `-e` vẫn cần passphrase; kiểm lại bước `ssh-keygen -p` phía trên |
| `DEPLOY_KEY_FORMAT` | Không phân tích được sau chuẩn hóa; đối chiếu đúng private key, không gửi nội dung file vào chat |
| `DEPLOY_KEY_TOOL` hoặc `DEPLOY_KEY_PROBE` | Cần kiểm Python/cryptography trong venv WSL; chưa kết luận key còn passphrase |

Chuẩn hóa xuống dòng không giải mã được key có passphrase và không đổi cặp khóa. Bằng chứng fixture không xác định định dạng thực của key người vận hành. Kiểm chỉ đọc trong sự cố này đã đối chiếu cùng file Windows/WSL và parser trả `PASSWORD_REQUIRED`, không có CRLF; chỉ xuất trạng thái, không xuất nội dung key hoặc sửa file. Nguyên nhân là deploy key có passphrase; các cải thiện định dạng là phòng ngừa. Trạng thái khắc phục và bằng chứng cập nhật tại [checklist chung](../../docs/evidence/README.md), không suy từ kết quả probe thành kết nối Git thành công.

**Sau khi repo Successful:** chuyển sang [cụm 60](#12-argo-cd-quản-lý-ba-namespace-đầu-tiên). Source AppProject/Application và automation Plan/Apply/Verify đã được chuẩn bị; trạng thái chạy thật theo checklist. Chỉ ba namespace chưa chứng minh ứng dụng hoặc cách ly môi trường hoạt động.

Kiểm offline bằng `python -m unittest discover -s infrastructure/kubernetes/tests -p test_argocd_repository.py -v` trong venv Ansible. Fixtures dùng key giả, kubectl giả và localhost; không thay kết quả kết nối repo thật. [Hướng dẫn private repositories](https://argo-cd.readthedocs.io/en/stable/user-guide/private-repositories/).

## 12. Argo CD quản lý ba namespace đầu tiên

**Owner:** Phúc; Lân review cluster, Vân review Git/quyền. Mục tiêu là thấy luồng **Git → Argo → Kubernetes** hoạt động với ba Namespace. Đây chưa phải ba ứng dụng RAG chạy đủ tính năng, NetworkPolicy/RBAC/data isolation hoặc CI/CD hoàn chỉnh.

| File | Vai trò và chủ sở hữu |
|---|---|
| [namespaces-project.yaml](../../gitops/bootstrap/namespaces-project.yaml) | AppProject `nt548-platform-namespaces`: đúng repo/cluster, chỉ cho phép Namespace có ba tên đã chốt, chặn toàn bộ namespaced resources |
| [namespaces-application.yaml](../../gitops/bootstrap/namespaces-application.yaml) | Application `platform-namespaces`: đọc `main`, path `gitops/platform/namespaces`; sync thủ công, chặn tài nguyên đang do Argo app khác quản lý |
| [60-bootstrap-namespace-application.yml](ansible/playbooks/60-bootstrap-namespace-application.yml) | Ansible từ WSL bootstrap hai object trên qua SSH; mặc định Plan, Apply/Verify gọi riêng |
| [namespaces.yaml](../../gitops/platform/namespaces/namespaces.yaml) | Ba Namespace `rag-dev`, `rag-staging`, `rag-production`, được Argo quản lý sau sync |

Ansible sở hữu hai object bootstrap trong `argocd`; Argo sở hữu ba Namespace. Application không theo dõi `gitops/bootstrap/` để tránh hai bên cùng reconcile AppProject/Application. Project này không dùng cho app RAG/Jenkins; chúng cần project/quyền riêng ở cụm sau. CRD/controller baseline là Argo CD **3.5.6**: [CRD chính thức](https://raw.githubusercontent.com/argoproj/argo-cd/v3.5.6/manifests/crds/appproject-crd.yaml) có trường whitelist `name`. Playbook chặn CRD cũ thay vì để trường lọc tên bị bỏ. Đây là giới hạn của Argo, chưa thay thế RBAC/admission policy của cluster.

### 12.1. Điều kiện và Plan

Trong UI kiểm **Settings → Repositories → Connection Status: Successful**. Giữ WSL venv, `ANSIBLE_CONFIG`, inventory ba node và SSH agent đã chuẩn bị; nếu gặp `ssh_askpass`, xem [BUG-SSH-01](#bug-ssh-01). Repo Secret tồn tại chưa chứng minh GitHub chấp nhận key.

Từ gốc repo trong **Ubuntu WSL**:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/60-bootstrap-namespace-application.yml --syntax-check
ansible-playbook infrastructure/kubernetes/ansible/playbooks/60-bootstrap-namespace-application.yml -e argocd_bootstrap_action=plan
```

Plan chạy preflight ba máy, đọc CRD/metadata Secret/nhãn owner rồi dùng server-side dry-run để so sánh **hai object bootstrap**, không tạo Application hoặc sync namespace. Xem diff chỉ có AppProject `nt548-platform-namespaces` và Application `platform-namespaces`, đúng repo/path/main và manual sync. Recap kỳ vọng `changed=0 failed=0 unreachable=0` cả ba. Diff rc `1` nghĩa có thay đổi; rc khác `0/1` là lỗi và dừng. Không chạy `--limit`/`--check` để bỏ guard.

### 12.2. Apply bootstrap rồi xem Application

Sau khi review Plan, người vận hành chạy riêng:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/60-bootstrap-namespace-application.yml -e argocd_bootstrap_action=apply
```

Lần đầu thường control plane `changed=1`, workers `changed=0`, tất cả failed/unreachable `0`; một lệnh apply cấu hình hai object. Chạy lại khi không đổi source/live config kỳ vọng `changed=0`. Apply đọc lại owner và diff hiện tại, không phải saved plan bất biến của Terraform. Nếu apply một phần rồi lỗi, dừng đối soát, sửa nguyên nhân rồi chạy lại; không force hoặc tự rollback/xóa project. Chặn object cùng tên có nhãn owner khác/thiếu.

Apply không gửi lệnh sync. Mở Argo **Applications**, bỏ filter cũ nếu cần và chọn `platform-namespaces`. Kiểm Project, repo, revision `main`, path `gitops/platform/namespaces`, cluster in-cluster. Nếu có `ComparisonError`, sửa lỗi repo/manifest/quyền trước. Những file Namespace của path này đã có trên remote `main` ở commit `3fc1a12`; file local chưa push không được Argo nhìn thấy khi render. Hai file bootstrap được Ansible đọc local; commit/push chúng được thực hiện riêng khi có yêu cầu.

### 12.3. Sync đầu tiên và Verify

Trong Application: **Refresh → xem Diff → Sync** bình thường, chỉ đúng ba Namespace; giữ Prune/Force/Replace tắt. Đợi sync hoàn tất, không bật auto-sync/self-heal trong cụm này. Application không có finalizer cascade; các Namespace còn có `Prune=false,Delete=false`. Các cơ chế này không ngăn người có quyền xóa namespace bằng kubectl. [Argo sync options](https://argo-cd.readthedocs.io/en/stable/user-guide/sync-options/).

**Đọc cửa sổ Sync của Argo CD 3.5.6:** checkbox `PRUNE` trên cùng là cờ cho phép prune của lần Sync; để trống. Hai dropdown `PRUNE: true`, `DELETE: true` ở phần Sync Options hiển thị giá trị mặc định khi chưa khai báo tùy chọn, không tự bật checkbox `PRUNE` hoặc gửi lệnh xóa. Không cần đổi hai dropdown trong bước này. Annotation `Prune=false,Delete=false` trên từng Namespace được ưu tiên hơn tùy chọn cấp Application. Giữ các checkbox khác ở mặc định tắt, chọn đủ ba Namespace rồi bấm **Synchronize** ở đầu cửa sổ. [Mã UI đúng phiên bản](https://github.com/argoproj/argo-cd/blob/v3.5.6/ui/src/app/applications/components/application-sync-options/application-sync-options.tsx), [cách gửi thao tác Sync](https://github.com/argoproj/argo-cd/blob/v3.5.6/ui/src/app/applications/components/application-sync-panel/application-sync-panel.tsx).

Sau khi UI đã hiển thị `Synced` và `Healthy`, chạy trong WSL:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/60-bootstrap-namespace-application.yml -e argocd_bootstrap_action=verify
```

Verify chỉ đọc: AppProject phải khớp quyền source, Application đúng source/project/destination/manual policy và `Synced/Healthy`, danh sách đúng ba Namespace `Synced`, từng Namespace thực `Active`/đúng nhãn môi trường. Kỳ vọng cả ba node `changed=0 failed=0 unreachable=0`. Đây là snapshot revision Argo đã quan sát, không tự refresh hoặc khẳng định là HEAD mới nhất nếu Git đổi trong lúc kiểm. Ghi revision/ảnh UI/recap không có credentials vào [checklist ENV/REL](../../docs/evidence/README.md).

Exit `0` khi hành động được chọn đạt, khác `0` khi guard/SSH/API/diff/apply/trạng thái lỗi. Verify lỗi trước sync là bình thường; chờ controller hoàn tất, xem UI rồi chạy lại. Không gửi private key hoặc dump Secret khi báo lỗi. Thiếu CRD hỗ trợ `name` phải đối soát bộ cài 58; script không tự upgrade Argo CD.

Nếu Verify dừng ở kiểm `Synced/Healthy`, đọc `sync`, `health`, `operation` trong thông báo mới. `OutOfSync` + `Missing` và chưa ghi nhận operation nghĩa là chưa có kết quả Sync hoàn tất trong snapshot đó; không phải lỗi SSH hoặc lý do để Apply bootstrap lại. Mở **Applications → platform-namespaces → Refresh → Sync**, chọn đúng ba Namespace rồi bấm nút **Synchronize ở đầu cửa sổ**; việc chỉ mở cửa sổ và chọn tài nguyên chưa gửi lệnh Sync. Theo dõi **Last Sync/Conditions**: nếu đang chạy thì chờ, nếu Failed thì lấy lỗi cụ thể; chỉ Verify lại sau khi Synced/Healthy. Giữ Prune/Force/Replace tắt, không bỏ assertion để lấy PASS.

Kiểm offline: `python -m unittest discover -s infrastructure/kubernetes/tests -p test_argocd_namespace_bootstrap.py -v`. Fixtures dùng localhost/kubectl giả để kiểm quyền manifest, default Plan không apply, rerun, chặn takeover/CRD cũ/lỗi CLI, partial apply và Verify sai trạng thái. Không dùng SSH/key/cloud thật; không thay bằng chứng Sync/Healthy trên cluster.

## 13. Dừng cụm lab và phục hồi buổi sau

Dùng `pwsh -File ./ops.ps1 infra stop -WhatIf` rồi `infra stop` riêng khi hết buổi; `infra start` bật lại máy đã có, không cài lại Kubernetes. Source dùng EBS, private endpoint và autostart containerd/kubelet; vẫn phải kiểm phục hồi thực tế. Script chỉ kiểm EC2 power/health; bước IP mới → inventory/host fingerprint → preflight SSH → API readyz/ba nodes Ready/Argo nằm trong [runbook Stop/Start](../terraform/enviroment/shared/scripts/README.md#10-dừng-và-bật-lại-cụm-lab-để-tiết-kiệm-credit). Không reset/init/join lại chỉ vì vừa Stop/Start. Trạng thái nghiệm thu theo INF-06 ở [checklist](../../docs/evidence/README.md).

## 14. Học Kubernetes và ôn CKA khi triển khai

Đọc [lộ trình học duy nhất](../../docs/reference/kubernetes-cka-learning-path.md): ánh xạ curriculum CKA, thứ tự các cụm YAML/lab và bài lỗi để tự chẩn đoán. Bắt đầu từ baseline node, requests/limits, ResourceQuota và LimitRange; người học tự viết/chạy từng phần rồi gửi output. Các lệnh vận hành chính thức tiếp tục dùng README này; tiến độ học/lab không tự thành nghiệm thu ENV/REL.

Curriculum/version CKA cần đối chiếu lại trước kỳ thi. Thực hành ghi thủ công dùng namespace lab riêng; cấu hình thật ba môi trường vẫn đi qua Argo CD. Bài gây gián đoạn node/control plane hoặc restore etcd dành cho cluster lab riêng, chưa triển khai ở đây. Source lab LimitRange ở mục 20 mới được tạo sau đợt lập lộ trình; chưa apply lên cluster hoặc chọn quota chính thức.

## 15. Chuẩn bị chứng chỉ kubelet cho Metrics Server

### Nhìn cả luồng bằng lời dễ hiểu

Mỗi EC2 có một **kubelet**: người giữ số đo CPU/RAM của node và các Pod trên đó. **Metrics Server** là người đi gom số đo từ ba kubelet. Khi bạn gõ `kubectl top`, Kubernetes API hỏi Metrics Server rồi trả số CPU/RAM về màn hình. `metrics.k8s.io` là đường API để hỏi số đo; Metrics Server là chương trình cung cấp dữ liệu cho đường đó. Luồng khi đã cài xong: **kubelet → Metrics Server → Kubernetes API → `kubectl top`**. [Luồng metrics của Kubernetes](https://kubernetes.io/docs/tasks/debug/debug-cluster/resource-metrics-pipeline/).

Trước khi cho Metrics Server hỏi kubelet qua HTTPS, phải bảo đảm nó đang nói chuyện với đúng node. Việc này giống kiểm thẻ của người đưa số liệu:

1. **Bật xin thẻ — playbook 61:** cấu hình `serverTLSBootstrap: true` để từng kubelet gửi đơn xin chứng chỉ HTTPS (CSR). Đây mới là *xin*, chưa được cấp.
2. **Kiểm đơn — playbook 62 và Plan của 63:** kiểm đơn do đúng node gửi, chữ ký hợp lệ và tên/private IP trên đơn khớp node thật. Plan chọn một đơn mới nhất cho mỗi node; tên CSR có thể đổi khi kubelet gửi đơn khác. Kết quả Plan `changed=0` nghĩa là chưa ký đơn nào.
3. **Duyệt và kiểm thẻ:** người vận hành chạy Apply sau khi review; Kubernetes ký chứng chỉ cho CSR được duyệt. Apply của playbook 63 đợi chứng chỉ được cấp. Playbook 64 kiểm **kubelet đang trình chứng chỉ được CA cluster tin và khớp private IP**, không chỉ thấy chữ `Approved`.
4. **Cài người gom số liệu — GitOps:** Argo CD triển khai Metrics Server cùng Service, quyền truy cập và APIService. Sau đó kiểm đường Metrics Server → kubelet và Kubernetes API → Metrics Server.
5. **Thử từ đầu đến cuối:** kiểm APIService sẵn sàng, `kubectl top nodes` và `kubectl top pods -A` trả CPU/RAM. Đạt bước 1–3 chưa chứng minh Metrics API đã chạy. Kết quả thực tế từng buổi ghi ở [checklist bằng chứng](../../docs/evidence/README.md).

Metrics Server phục vụ số CPU/RAM cơ bản cho `kubectl top` và autoscaling; nếu đồ án cần biểu đồ, lịch sử dài hoặc cảnh báo thì đó là luồng giám sát khác. [Phạm vi Metrics Server](https://github.com/kubernetes-sigs/metrics-server/blob/master/README.md#use-cases).

**Owner:** Lân quản lý kubelet/Ansible; Phúc học và review YAML, Vân review GitOps sau bước này. `kubectl top` cần Metrics Server, nhưng chứng chỉ HTTPS kubelet của ba máy hiện tự ký theo từng node. Ngày 26/10, kiểm chỉ đọc cho thấy cả ba file `/var/lib/kubelet/config.yaml` chưa bật `serverTLSBootstrap`; chứng chỉ hiện có chỉ chứa DNS hostname và CA riêng của node. Metrics Server sẽ ưu tiên private IP của Node, nên cần chứng chỉ do CA cluster ký và có SAN đúng private IP. [Tài liệu kubeadm](https://kubernetes.io/docs/tasks/administer-cluster/kubeadm/kubeadm-certs/#enabling-signed-kubelet-serving-certificates) yêu cầu cập nhật cả `kube-system/kubelet-config` và file trên từng node; CSR serving không được Kubernetes tự phê duyệt.

[Playbook 61](ansible/playbooks/61-configure-kubelet-serving-certificates.yml) xử lý phần cấu hình đó từ WSL: nhập preflight ba EC2, đọc ConfigMap/kubelet file thật, Plan chỉ hiện thay đổi; Apply cập nhật ConfigMap có kiểm `resourceVersion` rồi sửa lần lượt worker-2, worker-1, control-plane và chỉ restart kubelet nếu file đổi. Không sửa template khởi tạo D1 đã dùng: [role control-plane](ansible/roles/control_plane/tasks/main.yml) gắn hash template với receipt của cluster hiện tại, nên đổi template sẽ làm rerun D1 báo lệch. Với cluster dựng mới từ source này vẫn cần chạy 61 sau init/join; thay đổi thiết kế bootstrap gốc cần migration receipt riêng. Verify chỉ xác nhận cấu hình, kubelet active và ba Node Ready; **chưa** chứng minh CSR đã được duyệt, chứng chỉ mới đã được dùng hoặc Metrics API chạy.

Trong Ubuntu WSL đã có venv, `ANSIBLE_CONFIG`, inventory/IP live và SSH agent đúng key, từ gốc repo chạy **riêng từng bước**:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/61-configure-kubelet-serving-certificates.yml --syntax-check
ansible-playbook infrastructure/kubernetes/ansible/playbooks/61-configure-kubelet-serving-certificates.yml -e metrics_kubelet_action=plan --diff
```

Plan dùng check mode **chỉ ở task `lineinfile`**; recap `changed=1` là thay đổi *dự kiến*, handler restart bị skip. Không truyền `--check` toàn playbook vì preflight yêu cầu chạy thật các phép kiểm chỉ đọc. Xem diff chỉ thêm `serverTLSBootstrap: true` ở ba file, ConfigMap báo `False -> true`, không có task Patch hoặc restart chạy. Sau khi review Plan, người vận hành mới chạy:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/61-configure-kubelet-serving-certificates.yml -e metrics_kubelet_action=apply
ansible-playbook infrastructure/kubernetes/ansible/playbooks/61-configure-kubelet-serving-certificates.yml -e metrics_kubelet_action=verify
```

Apply thay đổi cấu hình cluster và restart kubelet từng máy; control plane cuối có thể làm API ngắt ngắn. Nếu lỗi giữa chừng, không chạy tiếp bước Metrics Server: xem máy/ConfigMap đã đổi, sửa nguyên nhân rồi chạy lại Plan. Rerun Apply khi đã khớp kỳ vọng `changed=0`. Sau Verify, dùng `kubectl get csr` để phân loại CSR `kubernetes.io/kubelet-serving`; chỉ phê duyệt CSR khi đã kiểm signer, danh tính node, usages và SAN khớp private IP. Bước phê duyệt và cấp chứng chỉ cho Metrics Server sẽ có automation riêng sau khi kiểm output CSR thật. Không đưa private key/Secret vào Git. Metrics Server được triển khai bằng Argo CD từ chart có version pin và TLS được kiểm ở hai chiều; đến thời điểm viết mục này **chưa tạo Application, chưa cài Metrics Server**. [Yêu cầu mạng và TLS của Metrics Server](https://github.com/kubernetes-sigs/metrics-server/blob/master/README.md#requirements).

[Playbook 62](ansible/playbooks/62-review-kubelet-serving-csrs.yml) kiểm chỉ đọc Node, signer, người yêu cầu, usages, chữ ký CSR, Subject và DNS/IP của các CSR Pending. [Playbook 63](ansible/playbooks/63-approve-kubelet-serving-csrs.yml) mặc định **chỉ Plan**: gọi lại 62, yêu cầu mỗi node có đúng một CSR mới nhất theo thời điểm tạo, đọc lại ba CSR đã chọn để đối chiếu UID/nội dung đơn/trạng thái Pending, rồi in tên/UID để xem. Kubelet có thể gửi CSR mới trong lúc học và review; mỗi lần chạy đọc dữ liệu live, không nhận file `csr-review.yml` chứa tên cũ. Chạy từ gốc repo trong WSL đã chuẩn bị Ansible/SSH:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/63-approve-kubelet-serving-csrs.yml --syntax-check
ansible-playbook infrastructure/kubernetes/ansible/playbooks/63-approve-kubelet-serving-csrs.yml
```

Kỳ vọng Plan `changed=0`, `failed=0`, `unreachable=0`; ba dòng cuối là ứng viên của **lần đọc đó**, không phải chứng chỉ đã cấp. Sau khi xem ba dòng này, chạy **riêng** Apply:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/63-approve-kubelet-serving-csrs.yml -e kubelet_csr_action=apply
```

Apply chạy lại toàn bộ kiểm tra từ dữ liệu mới, đọc lại CSR và xác nhận nó vẫn là đơn mới nhất ngay trước khi duyệt từng node, chỉ duyệt một CSR cho mỗi node và đợi `Approved` cùng `status.certificate`. Nếu đã có CSR kubelet-serving được duyệt, Apply dừng để tránh duyệt thêm sau một lần chạy dở. **Nếu Apply lỗi sau khi đã duyệt một node, không chạy lại hàng loạt:** đọc `kubectl get csr -o wide`, kiểm node/chứng chỉ đã cấp rồi xử lý phần chưa đạt. Kết quả Apply có chứng chỉ chưa chứng minh kubelet đã dùng chứng chỉ đó; chưa cài Metrics Server.

Sau Apply, chạy [playbook 64](ansible/playbooks/64-verify-kubelet-serving-tls.yml) **chỉ đọc** từ WSL:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/64-verify-kubelet-serving-tls.yml
```

Nó đối chiếu Node Ready/private IP với inventory, rồi từ control plane bắt tay TLS tới cổng `10250` của từng kubelet qua IP nội bộ. OpenSSL chỉ tin `/etc/kubernetes/pki/ca.crt` và yêu cầu chứng chỉ hợp lệ cho đúng IP; lỗi CA, SAN, TLS hoặc kết nối đều làm task thất bại. Nó thử lại trong thời gian ngắn nếu kubelet chưa kịp nhận chứng chỉ mới. Kỳ vọng cả ba máy `failed=0`, `unreachable=0`, `changed=0` và dòng tổng kết `ĐẠT`. Không truyền `--check` vì preflight đã chặn chế độ đó. Verify này không phụ thuộc CSR cũ vì Kubernetes có thể dọn chúng sau khi cấp. Chỉ sau khi Verify đạt mới sang GitOps Metrics Server; khi đó vẫn phải kiểm riêng APIService và `kubectl top`. Tên CSR là dữ liệu tạm, không ghim trong Git hoặc file review để dùng lại sau nhiều phút. [Vòng đời CSR](https://kubernetes.io/docs/reference/access-authn-authz/certificate-signing-requests/).

Nếu bản Verify cũ dừng ở `kubeletEndpoint.port`, đó là lỗi điều kiện của playbook: [Node API](https://kubernetes.io/docs/reference/kubernetes-api/core/node-v1/) mô tả thuộc tính `Port` viết hoa, còn code đã dùng `port`. Bản hiện tại kiểm cổng bằng chính kết nối TLS, nên lỗi này không nói lên chứng chỉ hay kubelet đang hỏng.

## 16. Chuẩn bị HTTPS cho Metrics Server

Playbook 64 kiểm **Metrics Server → kubelet**: mỗi kubelet trình chứng chỉ cho đúng private IP. Khi cài Metrics Server còn chiều **Kubernetes API → Metrics Server**. API cần một CA để xác minh chứng chỉ của Service `metrics-server.kube-system.svc`. [Chart chính thức](https://github.com/kubernetes-sigs/metrics-server/tree/metrics-server-helm-chart-3.14.0/charts/metrics-server) mặc định cho APIService bỏ kiểm chứng chỉ; đồ án sẽ dùng Secret TLS riêng và CA công khai để đặt `insecureSkipTLSVerify: false` khi tạo Application. Chưa cài chart ở bước này.

[Playbook 65](ansible/playbooks/65-prepare-metrics-server-tls.yml) chạy lại preflight và phép thử 64 trước khi chạm Secret. Helper [metrics_server_tls.py](ansible/scripts/metrics_server_tls.py) làm việc **trên control plane** bằng quyền root: Plan chỉ đọc; Apply tạo một CA riêng và chứng chỉ server có đúng hai tên DNS của Service, kiểm cặp cert/key rồi tạo Secret `kube-system/metrics-server-serving-tls`. Private key CA chỉ nằm trong thư mục tạm quyền riêng lúc tạo và bị xóa sau đó; private key server nằm trong Secret Kubernetes, không ghi Git hoặc log. Rerun gặp Secret đúng owner và chứng chỉ hợp lệ thì không tạo lại. Secret cùng tên do nguồn khác sở hữu, chứng chỉ sai/hết hạn trong bảy ngày, hoặc Metrics Server đã tồn tại trước khi có Secret đều làm quy trình dừng để đối soát; không tự ghi đè/xóa. CA riêng hết hạn thì cần quy trình xoay vòng có review, không âm thầm tạo lại Secret.

**Owner:** Lân; Phúc review chứng chỉ và Vân review handoff GitOps. Input: ba EC2/SSH/Node Ready, kubelet TLS 64 đạt, `/usr/bin/python3`, OpenSSL và `kubectl` trên control plane. Từ gốc repo trong WSL đã nạp venv, `ANSIBLE_CONFIG`, ssh-agent và inventory IP mới:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/65-prepare-metrics-server-tls.yml --syntax-check
ansible-playbook infrastructure/kubernetes/ansible/playbooks/65-prepare-metrics-server-tls.yml
```

Mặc định là **Plan**: dòng `WOULD_CREATE` nghĩa sẽ tạo đúng một Secret khi Apply; `READY` nghĩa Secret đã có và hợp lệ. Kỳ vọng `changed=0`, `failed=0`, `unreachable=0`. Chỉ sau khi xem Plan, chạy riêng:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/65-prepare-metrics-server-tls.yml -e metrics_server_tls_action=apply
ansible-playbook infrastructure/kubernetes/ansible/playbooks/65-prepare-metrics-server-tls.yml -e metrics_server_tls_action=verify
```

Apply lần đầu in `CREATED` và control plane có `changed=1`; Verify in `READY`, cả ba máy `changed=0`. Exit code `0` khi đạt; khác `0` nếu preflight/TLS/kubectl/chứng chỉ không đạt. Không dùng `--check` hoặc `--limit` vì preflight chặn; không in `kubectl get secret -o yaml` ra chat. Apply có thể dừng sau khi Secret đã tạo; chạy lại Plan/Verify trước để nhận biết trạng thái, không xóa Secret để “thử lại”. Bước GitOps kế tiếp sẽ pin chart Metrics Server, đọc **CA công khai** từ Secret để khai báo APIService, dùng Secret này làm serving TLS và kiểm `APIService Available` cùng `kubectl top` thật. Secret chuẩn bị xong **chưa có Metrics API**.

Kiểm offline: `python3 -m unittest discover -s infrastructure/kubernetes/tests -p test_metrics_server_tls.py -v`. Fixture dùng kubectl giả nhưng OpenSSL thật để kiểm Plan không ghi, Apply/Verify/rerun, chặn owner khác/deployment đã tồn tại và chứng chỉ hỏng. Syntax-check không thay việc chạy trên ba EC2.

## 17. Chuẩn bị nguồn GitOps để cài Metrics Server

Secret ở bước 65 đã có trên cluster, nhưng **chưa có Metrics Server Pod**. Bước 66 chỉ tạo file cấu hình Helm trong Git từ `ca.crt` **công khai** của Secret. File này cho Argo CD biết phải dùng Secret sẵn có, kiểm TLS ở cả hai chiều và chỉ gọi kubelet qua private IP. `tls.key` không được tải về WSL hoặc ghi Git. Chart [Metrics Server 3.14.0 / app 0.9.0](https://github.com/kubernetes-sigs/metrics-server/releases/tag/metrics-server-helm-chart-3.14.0) được pin, phù hợp cụm Kubernetes 1.36 theo [ma trận upstream](https://github.com/kubernetes-sigs/metrics-server#compatibility-matrix).

**Các file:** [mẫu values](../../gitops/platform/metrics-server/values.yaml.j2) là cấu hình có chỗ chèn CA; [playbook 66](ansible/playbooks/66-prepare-metrics-server-gitops.yml) đọc đúng `ca.crt` từ cluster, kiểm CA của Pod khớp CA đã dùng cho kubelet rồi sinh `gitops/platform/metrics-server/values.yaml` trên **WSL local**. [AppProject](../../gitops/bootstrap/metrics-server-project.yaml) chỉ cho chart và repo nhóm triển khai vào `kube-system`, với allowlist tài nguyên chart cần; [Application](../../gitops/bootstrap/metrics-server-application.yaml) chỉ chart public pin phiên bản và file values của repo private. Bốn file GitOps đã push lên `main` tại `4079afb`, nhưng **hai object bootstrap chưa apply**. Chart được render offline: Deployment, Service, ServiceAccount, RBAC và APIService; **không** render Secret TLS mới. [Argo CD dùng Helm values từ nguồn Git thứ hai](https://argo-cd.readthedocs.io/en/stable/user-guide/multiple_sources/#helm-value-files-from-external-git-repository).

Từ gốc repo trong WSL đã chuẩn bị Ansible/SSH, chạy **Plan** trước:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/66-prepare-metrics-server-gitops.yml --syntax-check
ansible-playbook infrastructure/kubernetes/ansible/playbooks/66-prepare-metrics-server-gitops.yml
```

Plan đọc cluster và file local, không ghi; `WOULD_WRITE` nghĩa sẽ sinh/cập nhật đúng `values.yaml`, `READY` nghĩa file đã khớp. Nếu Plan đạt, chạy riêng **Apply nguồn local** rồi **Verify**:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/66-prepare-metrics-server-gitops.yml -e metrics_gitops_action=apply
ansible-playbook infrastructure/kubernetes/ansible/playbooks/66-prepare-metrics-server-gitops.yml -e metrics_gitops_action=verify
```

Apply bước 66 **chỉ ghi file vào repo local** và có thể chạy lại không đổi; không gọi `kubectl apply`, không tạo Application/Pod, không tiêu thêm EC2. File đã sinh mang dấu nguồn; nếu file cùng tên từ nguồn khác hoặc là symlink thì dừng. Exit `0` khi kiểm đạt, khác `0` khi cluster/CA/file/SSH lỗi. Không dùng `--check` hoặc `--limit` vì có preflight. Review `values.yaml` sau Apply: CA là chứng chỉ công khai, không có `tls.key`/private key. File đã lên `main` ở commit nêu trên; nếu CA được xoay vòng, phải chạy lại 66 và push values mới trước khi Sync. Bước 67 mới bootstrap AppProject/Application; `APIService Available` và `kubectl top` phải kiểm riêng sau Sync.

Kiểm offline: `python3 -m unittest discover -s infrastructure/kubernetes/tests -p test_metrics_server_gitops.py -v`; bài test kiểm cấu hình TLS, nguồn Argo và, khi có Helm/chart local, render chart để so allowlist và các tài nguyên thực. Syntax/Helm render không thay bằng chứng cluster.

## 18. Bootstrap Application Metrics Server trong Argo CD

[Playbook 67](ansible/playbooks/67-bootstrap-metrics-server-application.yml) chạy từ WSL: dùng preflight ba EC2, kiểm file values và quyền Project, đọc **tên** repo Secret (không đọc key), rồi so sánh AppProject/Application với API server. Nếu Application chưa tồn tại nhưng Deployment/APIService Metrics Server đã có, playbook dừng để tránh tiếp quản bản cài của nguồn khác. Hai object bootstrap ở namespace `argocd`; workload tương lai ở `kube-system` do Argo CD quản lý. Apply **không gửi lệnh Sync**.

**Owner:** Phúc; Lân/Vân review. Cần bước 65 và 66 đạt, repo Argo CD `Successful`, bốn file GitOps có trên remote `main`, WSL đã chuẩn bị venv/config/SSH/inventory. Từ gốc repo trong WSL chạy Plan:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/67-bootstrap-metrics-server-application.yml --syntax-check
ansible-playbook infrastructure/kubernetes/ansible/playbooks/67-bootstrap-metrics-server-application.yml
```

Plan chỉ đọc/diff: xem đúng AppProject `nt548-platform-metrics` và Application `platform-metrics-server`, chart `3.14.0`, nguồn values ở repo nhóm và sync thủ công. Kỳ vọng cả ba máy `changed=0 failed=0 unreachable=0`. Diff rc `1` là có thay đổi dự kiến; lỗi khác làm playbook dừng. Không dùng `--check`/`--limit` để bỏ preflight.

Sau khi xem diff, người vận hành chạy Apply và Verify **riêng**:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/67-bootstrap-metrics-server-application.yml -e metrics_bootstrap_action=apply
ansible-playbook infrastructure/kubernetes/ansible/playbooks/67-bootstrap-metrics-server-application.yml -e metrics_bootstrap_action=verify
```

Apply lần đầu thường control plane `changed=1`, workers `changed=0`; chạy lại khi source/live khớp thì `changed=0`. Verify chỉ kiểm quyền Project, chart/values/destination và chính sách manual sync trên hai object; **chưa kiểm Pod hoặc Metrics API**. Nếu Apply dừng giữa chừng, xem trạng thái hai object rồi chạy lại Plan; không dùng force hoặc xóa Project để thử lại. Exit `0` nghĩa hành động đã chọn đạt, khác `0` là preflight/diff/owner/spec lỗi.

Sau Verify, thao tác trên UI theo thứ tự:

1. Mở **Applications → platform-metrics-server → Refresh**. `OutOfSync` trước lần Sync đầu là bình thường; nếu có `ComparisonError`/nguồn Git hoặc chart lỗi, dừng và đọc **Conditions**, chưa Sync.
2. Xem **App Details/Sources**: chart `metrics-server` phiên bản `3.14.0`, nguồn values ở repo nhóm nhánh `main`, project `nt548-platform-metrics`, đích `kube-system`. Mở **Diff** để xem tài nguyên Argo sẽ tạo. Chart đã render offline ra đúng chín object: ServiceAccount, hai ClusterRole, hai ClusterRoleBinding, RoleBinding, Service, Deployment và APIService `v1beta1.metrics.k8s.io`; không có Secret mới. Nếu danh sách khác, đối soát trước.
3. Khi diff đúng, bấm **Sync** ở trang Application; trong hộp thoại giữ **Prune, Force, Replace** tắt, chọn đúng các object dự kiến rồi bấm **Synchronize** để gửi lệnh. Chỉ mở hộp thoại chưa phải đã Sync. Theo dõi **Last Sync/Conditions**; nếu Failed, lấy lỗi ở tài nguyên tương ứng thay vì force thử lại.

Chỉ sau Sync mới kiểm rollout, APIService và `kubectl top`; Plan/Apply/Verify 67 không chứng minh ba phép kiểm này. [Tài liệu Argo CD về Helm values từ Git](https://argo-cd.readthedocs.io/en/stable/user-guide/multiple_sources/#helm-value-files-from-external-git-repository), [Sync Options](https://argo-cd.readthedocs.io/en/release-3.5/user-guide/sync-options/).

Kiểm offline: `python3 -m unittest discover -s infrastructure/kubernetes/tests -p test_metrics_server_bootstrap.py -v`. Fixture dùng kubectl giả để kiểm default Plan không ghi, Apply/rerun/Verify và các đường chặn owner, workload cũ, CRD, repo hoặc diff lỗi; không SSH hoặc cài workload thật.

## 19. Verify Metrics Server sau khi Argo CD Sync

[Playbook 68](ansible/playbooks/68-verify-metrics-server.yml) chỉ đọc; **Owner:** Lân, Phúc review. Chạy từ gốc repo trong Ubuntu WSL sau khi Argo CD báo Sync thành công, với venv, `ANSIBLE_CONFIG`, inventory và SSH agent đã chuẩn bị như bước 67:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/68-verify-metrics-server.yml
```

Playbook chạy preflight đúng ba EC2, rồi từ control plane lần lượt đợi Deployment rollout, đợi APIService `Available`, kiểm APIService trỏ đúng Service và **không bỏ xác minh TLS**. Nó gọi `kubectl top nodes` và Metrics API để xác nhận cả ba node có CPU/RAM, gọi `kubectl top pods -A` để thấy số đo Pod, cuối cùng xác nhận Application `Synced/Healthy`. Mọi task đều chỉ đọc; chạy lại được, kỳ vọng ba máy `changed=0 failed=0 unreachable=0` và dòng `ĐẠT` có số đo ba node. Exit `0` chỉ khi toàn bộ kiểm tra đạt; khác `0` thì xem task đầu tiên lỗi. Việc Metrics Server vừa khởi chạy có thể cần ít thời gian lấy mẫu nên `top` tự thử lại trong khoảng ngắn.

Lần chạy đầu ngày 27/10 dừng ở assert vì JSON APIService không có `insecureSkipTLSVerify`: API server lược bỏ trường boolean khi giá trị là `false`. Playbook đã sửa để chấp nhận trường vắng mặt/`false`, vẫn chặn `true` và yêu cầu `caBundle` cùng trạng thái `Available`. Người vận hành đã gửi dòng ĐẠT và recap của lần chạy lại; số đo và phạm vi nghiệm thu nằm ở [K8S-03](../../docs/evidence/README.md).

Nếu Verify lỗi, không Sync với Force hoặc tắt TLS. Xem đúng task lỗi: rollout → Pod/events; APIService → `kubectl describe apiservice v1beta1.metrics.k8s.io`; `top` → log Deployment và đường tới kubelet; Argo → Conditions/Diff. Bằng chứng `top` là ảnh chụp mức dùng hiện tại, không phải hệ thống lưu lịch sử/cảnh báo. Gửi recap và dòng lỗi liên quan, không gửi Secret hay private key. [Metrics API và `kubectl top`](https://kubernetes.io/docs/tasks/debug/debug-cluster/resource-metrics-pipeline/).

Kiểm offline: `python3 -m unittest discover -s infrastructure/kubernetes/tests -p test_metrics_server_verify.py -v`. Fixture dùng kubectl giả để thử ca đạt và chặn API/TLS/metrics/Sync lỗi; không nối cluster thật.

## 20. Bài lab tài nguyên: file nguồn nằm trong repo

Hai manifest học tập nằm ở [labs/resource-budget](labs/resource-budget/): `namespace.yaml` tạo `nt548-resource-lab`, `limit-range.yaml` minh họa defaults cho container. **Sửa file trong repo trên máy Windows/WSL**, không dùng `~/limit-range-lab.yaml` trên EC2 làm bản nguồn. Đường dẫn WSL `/mnt/c/Users/MSi/IdeaProjects/...` và đường dẫn Windows `C:\Users\MSi\IdeaProjects\...` là cùng một working tree; EC2 là máy khác. Bài lab không thuộc nguồn Argo CD của ba môi trường `rag-*`; các policy chính thức sau khi đo và review sẽ nằm ở `gitops/platform/environments/`.

Nếu đã gõ YAML trên EC2, giữ nó để đối chiếu với bản trong repo trước khi bỏ. Kiểm `git status` và remote branch để biết source đã commit/push chưa. Kết quả `kubectl`/recap không tự vào Git: lưu số đo, ngày, phiên bản và giới hạn tại [checklist](../../docs/evidence/README.md), tránh đưa Secret/kubeconfig vào repo. Hai YAML lab hiện mới là source, **chưa apply lên cluster**; bước thực thi từ WSL sẽ dùng Ansible chuyển nội dung file repo tới `kubectl` trên control plane, tách Plan/Apply/Verify để giữ một nguồn YAML duy nhất.

## 21. Kubelet trên worker kéo image private từ ECR

**Owner:** Lân viết source (issue #16); Phúc review rồi tự chạy thật theo #9. **Trạng thái:** Terraform và playbook 69 đã Apply/Verify; smoke Pod theo pilot digest được người vận hành xác nhận đạt ngày 08/11. Giới hạn và bằng chứng nằm tại [INF-07](../../docs/evidence/README.md).

### 21.1. Vì sao cần và cách hoạt động

Workload sẽ khai báo image `<account>.dkr.ecr.<region>.amazonaws.com/nt548-g5-rag-api@sha256:...`. Khi node chưa có image, kubelet phải xác thực với ECR. Token ECR hết hạn sau 12 giờ, nên Secret chứa password tĩnh sẽ hỏng sau một buổi lab hoặc sau Stop/Start. Cơ chế [kubelet credential provider](https://kubernetes.io/docs/tasks/administer-cluster/kubelet-credential-provider/) giải quyết việc này:

1. Image khớp `matchImages` trong `CredentialProviderConfig` → kubelet chạy binary `ecr-credential-provider`.
2. Provider lấy credentials tạm của **instance profile** qua IMDSv2 rồi gọi `ecr:GetAuthorizationToken`.
3. Kubelet nhận token, giữ trong bộ nhớ theo `cacheDuration` và đưa cho containerd để pull.
4. Token hết hạn hoặc kubelet restart → kubelet gọi lại provider. Credentials của instance profile do AWS tự xoay vòng, nên không có access key dài hạn trên node, trong Secret hay trong Terraform state.

So với các cách khác: access key trên node hoặc trong Secret là dài hạn và phải xoay tay; CronJob làm mới `imagePullSecret` vẫn cần một danh tính AWS trong cluster và để token đọc được qua API; IAM Roles Anywhere cần PKI riêng; EKS Pod Identity/IRSA không có trên cluster tự quản lý.

### 21.2. Quyền dự kiến

| Ai gọi ECR | Action | Resource | Ghi chú |
|---|---|---|---|
| Provider trên worker-1/2, instance profile `nt548-g5-worker-ecr-pull` | `ecr:GetAuthorizationToken` | `*` | API đăng nhập registry không hỗ trợ giới hạn theo repository; token chỉ có tác dụng với quyền pull ở dòng dưới |
| Containerd dùng token đó | `ecr:BatchGetImage`, `ecr:GetDownloadUrlForLayer` | `arn:aws:ecr:ap-southeast-1:<account>:repository/nt548-g5-rag-api` | Chỉ đọc manifest/layer; không push, tag, xóa hoặc đọc repository khác |
| Jenkins publish (#9, Vân) | Push/tag | Cùng repository | Danh tính riêng, **không** nằm trong role của node |
| Control plane | — | — | Không gắn profile; giữ taint NoSchedule, không chạy workload ứng dụng |

Cùng account nên không cần sửa repository policy của ECR; nếu repository policy có `Deny` thì phải đối chiếu trước khi kiểm thật.

### 21.3. Rủi ro đã biết

- Mọi tiến trình trên worker đọc được IMDS đều dùng được role này: kubelet, containerd và Pod `hostNetwork` (như Calico). Module compute đã bắt buộc IMDSv2 với hop limit 1, nên Pod mạng thường không lấy được token metadata. Muốn chặn chắc hơn, thêm NetworkPolicy chặn egress tới `169.254.169.254/32` cho namespace ứng dụng. Phạm vi lộ giới hạn ở quyền **đọc** image của một repository.
- Image đã kéo về node có thể được Pod khác trên cùng node dùng lại (`imagePullPolicy: IfNotPresent`) mà không cần credentials. Không coi node là ranh giới phân quyền image giữa dev/staging/production.
- `matchImages` khớp theo tiền tố đường dẫn, nên `nt548-g5-rag-api-khac` cũng khớp. Mẫu này chỉ quyết định khi nào kubelet gọi provider; ranh giới thật là IAM theo ARN repository.
- artifacts.k8s.io chưa có bản provider 1.36.x được promote; dùng **v1.37.0** vì API exec `credentialprovider.kubelet.k8s.io/v1` đã GA từ 1.26. Khi nâng version: đổi URL và SHA-256 trong [vars](ansible/vars/ecr-image-pull.yml) sau khi đối chiếu file `.sha256` của release.

### 21.4. File, đầu vào và tác động

- **Terraform:** [worker-ecr-pull.tf](../terraform/module/compute/worker-ecr-pull.tf) chỉ tạo role, policy và instance profile khi được bật. Root `enviroment/shared` có biến `enable_worker_ecr_pull` (mặc định `false`) và `ecr_pull_repository_name`, cùng output `worker_ecr_pull`. [ecr.tf](../terraform/enviroment/shared/ecr.tf) khai báo repository `nt548-g5-rag-api` đã có trong shared state; không tạo kho thứ hai hoặc import. Plan với cờ mặc định không đổi tài nguyên AWS, nhưng có thể cập nhật output IP công khai sau khi EC2 được bật lại.
- **Ansible:** [playbook 69](ansible/playbooks/69-configure-ecr-image-pull.yml), role [ecr_credential_provider](ansible/roles/ecr_credential_provider/) và [vars/ecr-image-pull.yml](ansible/vars/ecr-image-pull.yml) (version, URL, SHA-256, đường dẫn). Chỉ chạy trên hai worker.
- **Inventory:** thêm `ecr_account_id` (12 chữ số, đặt trong nháy đơn) và `ecr_region` vào `kubernetes.vars` của `hosts.yml` local, giống [mẫu](ansible/inventories/shared/hosts.yml.example).
- **Trên worker:** binary `/usr/local/libexec/kubelet/credential-providers/ecr-credential-provider` (0755), `/etc/kubernetes/credential-providers/ecr.yaml` và `/etc/default/kubelet` chứa `KUBELET_EXTRA_ARGS`. Dùng `/etc/default/kubelet` vì unit kubeadm nạp file này và kubeadm không ghi đè nó; không sửa template init/join vì hash của chúng đã gắn vào receipt D1.
- **File `/etc/default/kubelet` có sẵn:** gói kubelet của pkgs.k8s.io cài file này (conffile) với đúng một dòng `KUBELET_EXTRA_ARGS=`. Playbook nhận nội dung mặc định đó; nội dung khác không do playbook 69 quản lý, hoặc symlink, làm playbook dừng để gộp tay. Rollback trả file về `KUBELET_EXTRA_ARGS=` thay vì xóa. Gói kubelet đang được hold; khi nâng cấp có chủ đích, dpkg sẽ hỏi về conffile đã sửa: giữ bản local.
- **Tác động:** Apply restart kubelet trên worker-2 rồi worker-1. Unit kubelet dùng `Restart=always`, nên ngay sau restart systemd đã báo active, và Node vẫn Ready vài chục giây dù kubelet có thể sắp thoát. Vì vậy, trước khi sang máy kế, playbook:
  1. đợi `http://127.0.0.1:10248/healthz` trả `ok`;
  2. theo dõi 20 giây (lâu hơn `RestartSec=10`), yêu cầu PID và `NRestarts` không đổi, tiến trình đang chạy có đúng hai cờ;
  3. đợi Node Ready.

  Nếu lần chạy trước đã ghi file nhưng bị ngắt trước khi restart, lần sau vẫn restart vì so với cờ của tiến trình đang chạy. Restart kubelet không dừng container đang chạy; node có thể NotReady vài giây. Worker-2 đang chạy Jenkins.

### 21.5. Kiểm offline

Từ gốc repo trong Ubuntu WSL đã có venv Ansible:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/69-configure-ecr-image-pull.yml --syntax-check
python3 -m unittest discover -s infrastructure/kubernetes/tests -p test_ecr_image_pull.py -v
(cd infrastructure/terraform/enviroment/shared && terraform init -backend=false && terraform test)
git diff --check
```

Fixture chạy Ansible thật với file, IMDS, kubelet và provider giả; không SSH, IMDS, ECR hay AWS thật. Các ca kiểm:
- Plan mặc định không ghi gì.
- Apply restart mỗi worker đúng một lần; chạy lại thì `changed=0` và không tải lại binary.
- Kubelet trên worker-2 tự restart liên tục sau Apply thì rollout dừng, worker-1 không bị đụng tới.
- Lần chạy bị ngắt sau khi ghi file nhưng trước khi restart: lần sau vẫn restart.
- Config chỉ khớp đúng repository.
- Verify đạt mà không in token, kể cả khi chạy với `-v`.
- Verify lỗi khi kubelet chưa restart, kubelet đã dừng, provider bị từ chối hoặc thiếu binary.
- Apply dừng trước mọi bước ghi khi thiếu hoặc sai instance profile, hay IMDS lỗi.
- Không tiếp quản file do nguồn khác quản lý hoặc symlink.
- Tải lỗi thì kubelet không bị đụng tới.
- Từ chối đầu vào placeholder và `--check`.
- Rollback chạy được.

`terraform test` dùng mock provider: mặc định không có danh tính, chỉ hai worker được gắn profile, policy đúng hai statement, repository wildcard bị chặn. Kiểm offline **không** chứng minh quyền AWS hay image pull thật.

### 21.6. Thứ tự chạy thật cho người vận hành sau review

1. **Terraform:** thêm `enable_worker_ecr_pull = true` vào `enviroment/shared/terraform.tfvars` local, chạy `pwsh -File ./ops.ps1 infra plan -PlanName worker-ecr-pull.tfplan`. Kỳ vọng:
   - tạo 3 tài nguyên IAM (role, inline policy, instance profile);
   - **cập nhật tại chỗ** `iam_instance_profile` của worker-1 và worker-2;
   - không destroy/replace, control plane không đổi.

   Trước khi bật cờ, Plan phải là `No changes`. Nếu Plan báo `iam_instance_profile -> ""` ở node nào thì máy đó đang có profile gắn ngoài Terraform: dừng và đối soát, đừng Apply. Review xong mới chạy `ops.ps1 infra apply -PlanName worker-ecr-pull.tfplan`, rồi `ops.ps1 infra verify`.

   Phiên AWS của người Apply cần:
   - `iam:CreateRole`, `iam:TagRole`, `iam:PutRolePolicy`;
   - `iam:CreateInstanceProfile`, `iam:TagInstanceProfile`, `iam:AddRoleToInstanceProfile`;
   - `iam:PassRole` cho role này;
   - `ec2:AssociateIamInstanceProfile`, `ec2:DescribeIamInstanceProfileAssociations`;
   - khi gỡ: `ec2:DisassociateIamInstanceProfile` và các quyền IAM xóa/gỡ tương ứng.

   Thiếu một quyền thì Apply dừng giữa chừng; chạy lại Plan để xem phần còn lại.
2. **Plan Ansible** (mặc định, chỉ đọc):

   ```bash
   ansible-playbook infrastructure/kubernetes/ansible/playbooks/69-configure-ecr-image-pull.yml
   ```

   Kỳ vọng mỗi worker in `WOULD_INSTALL`/`WOULD_WRITE` và `Instance profile: OK`, cả ba máy `changed=0 failed=0`. Nếu báo `THIẾU`, quay lại bước 1; không thay bằng access key.
3. **Apply và Verify riêng:**

   ```bash
   ansible-playbook infrastructure/kubernetes/ansible/playbooks/69-configure-ecr-image-pull.yml -e ecr_image_pull_action=apply
   ansible-playbook infrastructure/kubernetes/ansible/playbooks/69-configure-ecr-image-pull.yml -e ecr_image_pull_action=verify
   ```

   Chạy lại Apply phải `changed=0`. Verify chỉ đọc, kiểm tiến trình kubelet đang có hai cờ, và gọi provider lấy token thật (`ecr:GetAuthorizationToken`) nhưng không in token. Mỗi worker phải in một dòng `ĐẠT:`. Không dùng `--check`/`--limit` vì preflight chặn. Không bật `ANSIBLE_DEBUG=1` khi chạy Verify: chế độ đó của Ansible bỏ qua `no_log` và có thể in token.
4. **Kiểm pull thật:** [playbook smoke ECR](ansible/playbooks/69-smoke-ecr-image-pull.yml) mặc định Plan chỉ đọc; truyền digest cụ thể và `ecr_image_pull_smoke_action=run` để thử. Chạy từ Ubuntu WSL với `ANSIBLE_CONFIG` và SSH agent như bước 2:

   ```bash
   ansible-playbook infrastructure/kubernetes/ansible/playbooks/69-smoke-ecr-image-pull.yml \
     -e ecr_smoke_image_digest=sha256:41580bd356e82b05311ec6629a835db9e5ea53205fc3852fb459f05365340296
   # Chỉ chạy dòng dưới sau khi Plan trên đạt và đã đọc digest:
   ansible-playbook infrastructure/kubernetes/ansible/playbooks/69-smoke-ecr-image-pull.yml \
     -e ecr_smoke_image_digest=sha256:41580bd356e82b05311ec6629a835db9e5ea53205fc3852fb459f05365340296 \
     -e ecr_image_pull_smoke_action=run
   ```

   Digest trên là image **pilot**, chỉ dùng để kiểm đường pull, không phải bản phát hành RAG. Playbook tạo namespace tên ngẫu nhiên, NetworkPolicy chặn traffic Pod, rồi đặt một Pod ngủ ngắn trên mỗi worker với `imagePullPolicy: Always`, không `imagePullSecrets` hay token Kubernetes. Nó kiểm Pod Ready, vị trí và digest, sau đó xóa namespace kể cả khi phép thử lỗi. Nếu bị ngắt cứng trước cleanup, tìm namespace `nt548-ecr-pull-*` có nhãn `app.kubernetes.io/name=nt548-ecr-pull-smoke`, đối chiếu owner rồi mới xóa thủ công. Pod có hạn hoạt động 10 phút; namespace không tự hết hạn.

   Kiểm offline trước khi chạy cluster: `python3 -m unittest discover -s infrastructure/kubernetes/tests -p test_ecr_image_pull_smoke.py -v`. Fixture chạy Ansible thật với `kubectl` giả để kiểm Plan không ghi, Run tạo đúng hai Pod đã harden, lỗi pull vẫn thu diagnostics và cleanup, input sai dừng trước mọi lệnh. Kết quả này không thay bằng chứng pull ECR thật.

   Plan smoke chưa chứng minh pull thật. Sau lần `run` đạt, lặp lại sau Stop/Start và sau hơn 12 giờ để kiểm token tự làm mới. Phép thử từ chối repository khác cần thiết kế riêng, không dùng image không kiểm soát trong namespace ứng dụng. Ghi kết quả vào INF-07.
5. **Rollback:** `-e ecr_image_pull_action=rollback` trả `/etc/default/kubelet` về `KUBELET_EXTRA_ARGS=`, gỡ config và binary, rồi restart kubelet từng worker với cùng phép kiểm healthz/ổn định. Pod đang chạy giữ nguyên; image ECR mới sẽ `ImagePullBackOff`.

   Gỡ quyền AWS sau rollback Ansible: đặt lại `enable_worker_ecr_pull = false` rồi chạy Plan. Kỳ vọng gỡ profile tại chỗ ở hai worker và xóa 3 tài nguyên IAM. Terraform xóa instance profile và policy trước, gỡ profile khỏi worker, rồi mới xóa role. Thứ tự này không ảnh hưởng nếu đã rollback Ansible trước, vì kubelet không còn gọi provider. Review rồi Apply.

## 22. Bootstrap Secret provider cho RAG

**Owner:** Phúc quản lý bootstrap; Phú xác nhận provider và loại credential. Playbook [72-bootstrap-rag-provider-secret.yml](ansible/playbooks/72-bootstrap-rag-provider-secret.yml) tạo hoặc cập nhật Secret `rag-provider-credentials` trong namespace RAG đã tồn tại. Argo CD quản lý workload và chỉ tham chiếu Secret; không khai báo giá trị hoặc cùng Secret này trong GitOps. Chạy mock không cần Secret.

Đầu vào là file JSON **ngoài repo, trên filesystem Linux của WSL**, mode `0600`, chỉ chứa một key `AWS_BEARER_TOKEN_BEDROCK` hoặc `OPENAI_API_KEY`. Không đưa nguyên `.env`, giá trị key hay file JSON vào Git/log. Với Bedrock, xác nhận loại key, phạm vi, hạn sử dụng và quy trình xoay vòng với chủ key; Secret tĩnh không tự gia hạn.

Sau khi cập nhật inventory, xác minh host key và chạy preflight ba EC2 trong WSL, Plan bằng đường dẫn file local. Chỉ truyền đường dẫn, không truyền key qua `-e`:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/72-bootstrap-rag-provider-secret.yml \
  -e "rag_secret_file_path=$HOME/.local/share/nt548/secrets/rag-dev-bedrock.json" \
  -e rag_secret_namespace=rag-dev -e rag_secret_action=plan
```

Plan kiểm tra input và trạng thái hiện có; kết quả là `WOULD_CREATE`, `WOULD_UPDATE` hoặc `NO_CHANGE`. Nó đọc key vào bộ nhớ Ansible nhưng không gọi Bedrock hay ghi Secret. Đây không phải saved plan: nếu file, Secret hoặc cấu hình thay đổi trước Apply, chạy Plan lại. Sau khi review, người vận hành chủ động thay `plan` thành `apply`, rồi chạy riêng với `verify`. Apply gửi manifest qua stdin và không tự rollout Pod; Verify đối chiếu dữ liệu mà không in ra. Nếu Secret cùng tên có owner khác, playbook dừng. Tránh chạy hai phiên quản trị Secret cùng lúc: kiểm owner và Apply chưa là thao tác compare-and-swap nguyên tử.

Không bật `ANSIBLE_DEBUG=1`: chế độ debug có thể làm lộ dữ liệu dù task dùng `no_log`. Không xuất `kubectl get secret -o yaml/json` vào chat hay artifact. Kubernetes Base64 không phải mã hóa; RBAC, quyền tạo/exec Pod, mã hóa etcd và backup phải được kiểm riêng. Chạy fixture offline bằng `python3 -m unittest infrastructure.kubernetes.tests.test_rag_secret_bootstrap -v` trong WSL với Ansible venv; fixture dùng token và `kubectl` giả, không kiểm quyền Bedrock, API thật hoặc chi phí. Trước khi gọi model thật, báo Phú và đối chiếu tổng ngân sách 50 USD cùng số đã dùng; playbook Secret không áp hạn mức chi phí.

## 23. Chuẩn bị public OIDC cho ESO dev

**Owner:** Phúc chuẩn bị; Lân/Vân review AWS identity và ảnh hưởng control plane. [Playbook 73](ansible/playbooks/73-prepare-rag-oidc-public.yml) và helper [rag_oidc_public.py](ansible/scripts/rag_oidc_public.py) chỉ đọc public metadata qua API đã xác thực, không đọc `/etc/kubernetes/pki/sa.key`, provider key, Secret hoặc token. Người vận hành đã chọn hướng public S3/OIDC tại [thiết kế GitOps](../../docs/engineering/gitops/README.md#env-config-secret); playbook này không tạo AWS resource hoặc thay API server.

Chạy trong **Ubuntu WSL**, tại gốc repo, sau cập nhật inventory IP/host key và nạp SSH key. Cấu hình/venv Ansible dùng cùng cụm preflight hiện có. Plan mặc định kiểm cả ba EC2, đọc discovery/JWKS và argv API server rồi in kế hoạch issuer/audience cùng fingerprint public keys:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/73-prepare-rag-oidc-public.yml -e rag_oidc_action=plan
```

Plan cần `changed=0`, không có failed/unreachable. Nó không phải Terraform Plan và chưa kiểm IAM. Chỉ sau khi metadata đạt, có thể chạy riêng Export để chuẩn bị hai tài liệu public **trên laptop WSL**:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/73-prepare-rag-oidc-public.yml -e rag_oidc_action=export
```

Export tạo `public-jwks.json` và `discovery.json` tại `$HOME/.local/share/nt548/rag-oidc-dev/`, mode `0600`, thư mục mới `0700`. Đây là khóa xác minh công khai và cấu hình issuer đích, không phải credential. Không upload lên AWS, sửa manifest, tạo ServiceAccount/Secret hoặc restart Pod. Chạy lại khi khớp cho `NO_CHANGE`; nếu nội dung cũ khác hoặc symlink thì dừng, xuất sang thư mục mới để review rotation, không ghi đè.

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/73-prepare-rag-oidc-public.yml -e rag_oidc_action=verify
```

Verify chỉ so file với public metadata hiện tại, cần `PUBLIC_DOCUMENTS_MATCH`, `changed=0`. Có file không có nghĩa STS đã truy cập được issuer. Guard chặn private/unknown key fields, RSA nhỏ hơn 2048 bit, thuật toán khác RS256, kid trùng, bucket state/account khác, issuer ngoài baseline, đưa audience STS vào audience API, đường artifact trong repo hoặc `/mnt`. Exit `0` là đúng action vừa chạy; khác `0` xem thông báo metadata đã che nội dung, không bật debug dump.

Root/state AWS và runner riêng nằm tại [Terraform identity](../terraform/enviroment/secrets/README.md); runner kiểm lại 73 Verify trước Plan/Apply. Automation issuer nằm ở [bước 74](#25-cấu-hình-issuer-oidc-trên-control-plane), không sửa control plane bằng tay để bỏ qua bước đó. Helper 73 nhận baseline cũ hoặc trạng thái migration đầy đủ: issuer public đứng đầu, giữ issuer cũ, khai báo API audience cũ rõ ràng và JWKS public. Bảy fixture tests helper và syntax playbook chỉ kiểm phạm vi chuẩn bị; chưa thay thế STS/đọc chéo thật.

```bash
python3 -m unittest infrastructure.kubernetes.tests.test_rag_oidc_public -v
ansible-playbook infrastructure/kubernetes/ansible/playbooks/73-prepare-rag-oidc-public.yml --syntax-check
```

## 24. Xem trước chart ESO và cấu hình dev trên laptop

**Owner:** Phúc chuẩn bị; Lân/Vân review quyền và sizing, Phú xác nhận provider. Đây là chuẩn bị source/local render, chưa cài ESO. Thiết kế đích ở [GitOps](../../docs/engineering/gitops/README.md#env-config-secret); kết quả có ngày ở [SEC-02](../../docs/evidence/README.md). Chart upstream được dùng nguyên gói, không tự viết lại chart.

Các file của nhóm:

- [values.yaml](../../gitops/platform/external-secrets/values.yaml): controller chính chỉ `rag-dev`, một replica; tắt chức năng cluster/PushSecret và quyền TokenRequest rộng. Giữ webhook và cert controller; requests/limits là ngân sách khởi điểm chưa đo tải.
- [chart-source.json](../../gitops/platform/external-secrets/chart-source.json): pin chart/app 2.15.0, Helm CLI 3.20.0 dùng cho preview, SHA-256 và namespace/release. Đây là metadata của công cụ preview, **không phải** Helm `Chart.yaml` hoặc Argo Application.
- [RBAC Kustomize](../../gitops/platform/external-secrets/rbac/kustomization.yaml): thay RBAC mặc định của cert controller. Chart tạo Role của controller chính ở `rag-dev`; Role riêng tại `external-secrets` cho cert controller đọc/sửa đúng Secret TLS `nt548-eso-dev-webhook`. ClusterRole chỉ đọc metadata và patch đúng hai CRD/hai webhook, không quyền Secret cấp cluster.

Chỉ `scopedNamespace` không giới hạn được mọi thành phần của chart. Vì vậy **không cài riêng values mà bỏ nguồn RBAC đi kèm**. Chart giữ validating webhook; chưa dùng cert-manager hoặc tắt kiểm chứng chỉ để đơn giản hóa.

Học bằng cách xem file trước: trong PowerShell tại gốc repo chạy `Get-Content .\gitops\platform\external-secrets\values.yaml`. File này chỉ chứa cấu hình công khai, không có API key. Đọc `replicaCount`, `scopedNamespace`, `scopedRBAC` trước rồi đến các chức năng bị tắt, tài nguyên và hai thành phần phụ.

Đường chạy lặp lại nằm ở [preview_eso_chart.py](ansible/scripts/preview_eso_chart.py). Trong **Ubuntu WSL tại gốc repo**, dùng Python của Ansible venv:

```bash
"$HOME/.local/share/nt548/ansible-venv/bin/python" \
  infrastructure/kubernetes/ansible/scripts/preview_eso_chart.py \
  --ca-bundle /mnt/c/Users/MSi/AppData/Local/nt548-aws-ca-bundle.pem
```

Script cần Internet để tải lần đầu; chạy lại dùng cache đã kiểm checksum. Không cần SSH/kubeconfig hoặc AWS credential. Nếu không cần CA bổ sung có thể bỏ `--ca-bundle`. Helm chỉ được đặt trong `$HOME/.local/share/nt548/eso-chart-preview/`, không cài vào PATH hay dùng sudo. Chỉ trích đúng binary từ archive có checksum; sai hash/symlink dừng, không ghi đè cache khác nội dung. Artifact mới nằm ngoài Git, thư mục mới 0700, file 0600/binary 0700.

Script kiểm chart metadata, chạy `helm lint --strict` và `helm template` cho Kubernetes 1.36.5; đọc bốn RBAC objects từ danh sách resources đơn giản của Kustomize để kiểm hợp đồng phối hợp. Chưa chạy Argo render hoặc `kubectl kustomize`; nếu thêm transforms vào Kustomize, checker dừng để cập nhật renderer. Guard chặn Secret/RBAC ngoài namespace, ClusterRole đọc Secret, binding sai account, quyền TokenRequest rộng, image/securityContext lệch, thiếu RBAC và object trùng giữa hai nguồn. Log/render/summary ghi ngoài Git; không in data của Secret.

Exit 0 và `LOCAL_PREVIEW_PASS` là local render đạt; exit 1 xem lỗi, không coi là đã cài. `cluster_changed=false`, `aws_calls=false`, `runtime_verified=false` phải được hiểu đúng. Cache checksum sai cần đối soát file/pin, không sửa pin để vượt kiểm tra. Fixture không cần Internet:

```bash
"$HOME/.local/share/nt548/ansible-venv/bin/python" \
  -m unittest infrastructure.kubernetes.tests.test_eso_chart_preview -v
```

Source Application/AppProject đã có tại `gitops/bootstrap/external-secrets-*.yaml` và `rag-dev-secrets-*.yaml`. Namespace `external-secrets` được bổ sung vào nguồn Namespace hiện có; playbook 60 kiểm đủ bốn Namespace sau Sync. Application chỉ ignore data của đúng Secret TLS và caBundle của hai validating webhook; không ignore toàn bộ Secret/namespace. Preview kiểm 38 objects của chart/RBAC, năm objects binding dev, hai Application và quyền Project; 14 fixture tests không Internet. Nguồn chưa publish/bootstrap/Sync không được coi là đã cài.

Automation bootstrap Project/Application có ở [bước 75](#26-bootstrap-argo-applications-cho-eso-dev); Sync và Verify workload/STS vẫn là cổng tiếp theo sau khi nguồn đã publish. Binding TokenRequest đúng ServiceAccount là bước riêng trước kết nối AWS thật. Không dùng `helm install` trực tiếp để bỏ qua owner Argo.

## 25. Cấu hình issuer OIDC trên control plane

**Owner:** Phúc vận hành, Lân/Vân review control plane và identity. [Playbook 74](ansible/playbooks/74-configure-rag-oidc.yml) gọi [configure_rag_oidc.py](ansible/scripts/configure_rag_oidc.py) bằng Python root trên đúng một control plane. Helper cần PyYAML của Ubuntu, kubectl/admin kubeconfig; cụm thật đã kiểm có PyYAML 6.0.1. Không cài package, sinh key hoặc đọc `/etc/kubernetes/pki/sa.key`.

Plan mặc định chỉ đọc: kiểm ba Node Ready, manifest/live issuer cùng trạng thái và hai HTTPS public docs khớp public JWKS của cluster. Nó đề xuất giữ signing key, đổi issuer thành `[public, internal cũ]`, thêm public JWKS URI và giữ API audiences nội bộ rõ ràng. Nếu bỏ `api-audiences`, Kubernetes có thể lấy issuer mới làm audience mặc định, nên không được chỉ đổi issuer rồi bỏ qua audience.

Chạy từ gốc repo trong **Ubuntu WSL**, dùng Ansible venv và phiên SSH đã nạp key:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/74-configure-rag-oidc.yml \
  -e rag_oidc_action=plan
```

Kết quả cần nhìn: `WOULD_UPDATE_APISERVER_IDENTITY`, `changed=false`, ba host không failed/unreachable. Ghi lại `manifest_sha256` và `helper_sha256`; đây là hash public metadata/code để ràng buộc Apply với đúng Plan, không phải credential. Manifest hoặc helper đổi thì Plan lại. Không lưu raw manifest/saved plan hoặc kubeconfig trong Git.

Sau khi đã review và duyệt Plan, nhập đúng hai hash rồi gọi Apply riêng:

```bash
read -r -p 'manifest_sha256 trong Plan đã duyệt: ' manifest_sha
read -r -p 'helper_sha256 trong Plan đã duyệt: ' helper_sha
ansible-playbook infrastructure/kubernetes/ansible/playbooks/74-configure-rag-oidc.yml \
  -e rag_oidc_action=apply \
  -e "rag_oidc_expected_manifest_sha=$manifest_sha" \
  -e "rag_oidc_expected_helper_sha=$helper_sha"
```

Apply chỉ đổi các flag identity trong `/etc/kubernetes/manifests/kube-apiserver.yaml`, giữ mọi cấu hình khác. Backup bản gốc mode 0600 tại `/var/lib/nt548/oidc-apiserver-backups/<manifest-sha>.yaml`, ngoài thư mục kubelet theo dõi; file tạm cũng ngoài thư mục đó, sau đó rename nguyên tử. Chỉ có một control plane nên API có thể gián đoạn ngắn trong lúc kubelet restart static Pod. Chờ tối đa 120 giây cho **ready và issuer mới**, không nhầm API cũ còn ready là migration đã xong.

Nếu readiness/kiểm runtime thất bại, helper phục hồi đúng bản gốc nếu manifest chưa bị bên khác đổi, rồi kiểm issuer cũ ready. `ROLLED_BACK` vẫn trả exit 1 và `changed=true`; `RECOVERY_REQUIRED` yêu cầu đối soát backup trực tiếp, không tự ghi đè thay đổi của bên khác hoặc force. Chạy lại Apply khi đã đúng trả không đổi; Verify đọc lại file/live API/public keys và ba Node Ready:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/74-configure-rag-oidc.yml \
  -e rag_oidc_action=verify
```

Verify đạt `APISERVER_OIDC_VERIFIED` chưa chứng minh STS hoặc ESO đã chạy: chưa xin token, tạo ServiceAccount hoặc đọc Secret. Trước kubeadm upgrade phải đối soát cấu hình issuer/extraArgs của kubeadm để không dựng lại flag cũ; playbook này không phải quy trình upgrade. Các receipt Terraform cũ có hash helper 73 khác sau cập nhật source cần Plan mới trước khi dùng lại, không replay Apply cũ.

Kiểm offline của helper có 11 cases: Plan không ghi, hash stale, cấu hình sai, backup/rerun, timeout/khôi phục, lỗi recovery, thay đổi từ bên khác và chờ đúng issuer. Fixtures dùng filesystem/API giả, không gọi cluster hoặc AWS:

```bash
python3 -m unittest infrastructure.kubernetes.tests.test_configure_rag_oidc -v
ansible-playbook infrastructure/kubernetes/ansible/playbooks/74-configure-rag-oidc.yml --syntax-check
```

## 26. Bootstrap Argo Applications cho ESO dev

**Owner:** Phúc vận hành; Lân/Vân review GitOps/RBAC. [Playbook 75](ansible/playbooks/75-bootstrap-eso-applications.yml) và [helper](ansible/scripts/manage_eso_bootstrap.py) chuẩn bị đường Argo CD lấy cấu hình. Đây là bước khai báo cho Argo biết **đọc gì, từ đâu, được phép tạo những object nào**. Nó chưa cài chart, chưa xin token STS và chưa nạp key Bedrock.

Ba cặp bootstrap dùng chung đúng file nguồn hiện có:

| Project / Application | Nhiệm vụ sau khi được Sync riêng |
|---|---|
| `nt548-platform-namespaces` / `platform-namespaces` | Giữ ba namespace ứng dụng, bổ sung `external-secrets`; không tạo Namespace bằng helper |
| `nt548-platform-external-secrets` / `platform-external-secrets` | Render chart upstream 2.15.0, values và RBAC phụ trợ rồi cài ba Deployment ESO |
| `nt548-platform-rag-dev-secrets` / `platform-rag-dev-secrets` | Áp dụng SecretStore/ExternalSecret tại dev khi đến cổng kết nối AWS; credential reader bootstrap do Ansible sở hữu |

Ansible sở hữu sáu object bootstrap trong `argocd`. Namespace/workload/RBAC bên trong Application vẫn do Argo quản lý. Playbook 60 và 75 tái sử dụng cùng file namespaces và field manager, không sinh thêm nguồn cấu hình Namespace.

**Plan** chạy từ gốc repo trong Ubuntu WSL, sau prepare-session/nạp key như bước 74:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/75-bootstrap-eso-applications.yml \
  -e eso_bootstrap_action=plan
```

Playbook chạy preview chart local, kiểm contract SecretStore reader Sydney, so nội dung các file GitOps với commit `origin/main` đọc từ remote, rồi kiểm API/ba Node, CRD AppProject có whitelist tên, owner và server-side dry-run. Luồng reader Sydney không dùng issuer OIDC cũ; xem [runbook reader](../terraform/enviroment/eso-reader-sydney/README.md). Source ở main chưa đủ/khác local thì Plan vẫn in `source_published=false` và danh sách file cần review; Apply/Verify bị chặn. Đây không phải lỗi SSH hay dấu hiệu ESO đang chạy. Với worktree tạo bằng Windows, helper tự dùng Git Windows trong WSL để tránh lỗi `gitdir C:/...`; không sửa file `.git`. Git fetch chỉ lấy commit còn thiếu về laptop, không push hoặc đổi nhánh.

Cert controller ESO 2.15.0 dùng informer EndpointSlice ở phạm vi cluster. RBAC phụ trợ cho service account cert chỉ cấp `list`/`watch` EndpointSlice; quyền này cho thấy metadata mạng toàn cluster nhưng không cho sửa EndpointSlice hoặc đọc Secret toàn cluster. Verify kiểm cả quyền được phép và quyền bị từ chối; render local không chứng minh controller đã Ready.

Nếu chỉ cần sửa quyền cert, playbook 76 hỗ trợ `eso_sync_component=eso-rbac`: Plan vẫn kiểm nguồn Git, inventory đủ 38 object và namespace, nhưng operation chỉ chứa ClusterRole `nt548-eso-dev-cert-metadata` đã có tracking ID chính xác. Apply cần hai SHA từ Plan; Verify vẫn kiểm ba Deployment, 20 CRD và RBAC. Không nhận object chưa có tracking, không prune/force, không Sync CRD hoặc Secret. Chạy lại Plan nếu source hoặc trạng thái đổi; không tự retry khi kết quả gửi operation không chắc chắn.

Đọc `operations` của cả sáu object, `source_sha256`, `cluster_state_sha256`, và `source_published`. `CREATE/UPDATE` trong Plan chỉ là dự kiến; `changed=false`, `sync_requested=false`. Bootstrap cần được đưa qua review Git trước. Nếu source đổi, helper đổi hoặc object bootstrap đổi spec/UID thì phải Plan lại. Status Argo thay đổi đơn thuần không làm hash Plan hết hiệu lực.

Sau khi source đã publish, chạy lại Plan, review rồi được duyệt Apply riêng mới dùng:

```bash
read -r -p 'source_sha256 từ Plan đã duyệt: ' source_sha
read -r -p 'cluster_state_sha256 từ Plan đã duyệt: ' state_sha
ansible-playbook infrastructure/kubernetes/ansible/playbooks/75-bootstrap-eso-applications.yml \
  -e eso_bootstrap_action=apply \
  -e "eso_bootstrap_expected_source_sha=$source_sha" \
  -e "eso_bootstrap_expected_state_sha=$state_sha"
```

Helper chỉ tạo object đang vắng bằng `create`; object sẵn có phải đúng owner, không cascade finalizer/auto-sync/operation đang chạy. Update dùng server-side apply, field manager bootstrap và resourceVersion hiện tại; không force. Nếu bị timeout sau khi gửi lệnh ghi, `PARTIAL_APPLY_REVIEW_REQUIRED` trả exit 1 và coi có thể đã thay đổi: đối soát `attempted_objects`/`applied_objects`, kiểm live rồi Plan lại. Không tự xóa/rollback Project hoặc tiếp tục Sync.

**Verify** là lượt đọc riêng sau Apply:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/75-bootstrap-eso-applications.yml \
  -e eso_bootstrap_action=verify
```

`BOOTSTRAP_VERIFIED` chỉ chứng minh sáu object bootstrap đúng nguồn và owner. Nó không chứng minh Namespace ESO đã có, chart được cài hay Secret đã đồng bộ. Sau đó mới review/Sync `platform-namespaces`, cài/Verify `platform-external-secrets`; giữ `platform-rag-dev-secrets` chưa Sync đến cổng kiểm quyền/giá trị giả/handoff. Playbook 76 điều phối Sync namespaces/chart, không Sync binding dev; Verify runtime chưa chứng minh STS. Không dùng kết quả bootstrap để đóng SEC-02. Tài liệu Argo về [manual Sync và nguồn Application](https://argo-cd.readthedocs.io/en/stable/user-guide/application-specification/), [SSA và bảo vệ shared resource](https://argo-cd.readthedocs.io/en/stable/user-guide/sync-options/).

## 27. Sync binding ESO dev

**Owner:** Phúc; Lân review quyền. [Playbook 78](ansible/playbooks/78-sync-eso-dev-binding.yml) có Plan, Apply và Verify riêng cho đúng `SecretStore/rag-aws-secrets-manager` và `ExternalSecret/rag-provider-credentials` qua Application `platform-rag-dev-secrets`. Plan kiểm source đã publish trên main, ESO Healthy, bootstrap reader đúng owner, inventory và Secret đích chưa tồn tại. Apply yêu cầu hai SHA từ Plan; không force/prune. Nếu gửi operation không chắc chắn, đối soát Argo trước, không tự retry.

Sau khi xác nhận nguồn AWS đã có giá trị thử, từ phiên WSL/inventory đã chuẩn bị:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/78-sync-eso-dev-binding.yml -e binding_action=plan
# Sau review và chấp thuận Plan, truyền hai SHA từ kết quả:
ansible-playbook infrastructure/kubernetes/ansible/playbooks/78-sync-eso-dev-binding.yml -e binding_action=apply -e binding_source_sha='<SOURCE_SHA>' -e binding_state_sha='<STATE_SHA>'
ansible-playbook infrastructure/kubernetes/ansible/playbooks/78-sync-eso-dev-binding.yml -e binding_action=verify
```

Verify kiểm hai điều kiện Ready, owner UID và so sánh kín data của Secret đích với giá trị giả cố định; không in data và không gọi Bedrock. Đây là kiểm thử giá trị giả, chưa chứng minh key thật hoặc ứng dụng RAG chạy. Exit 0 khi action đạt; Plan `changed=false`, Apply gửi operation và Verify đọc riêng. Nếu secret đích đã tồn tại trước Sync, dừng để đối soát owner. Kiểm fixture không cloud: `python3 -m unittest infrastructure.kubernetes.tests.test_eso_binding -v`.

Lỗi trả exit 1, xem thông báo metadata; không bật dump Secret. Chạy lại khi đã đúng không ghi thêm. Fixtures chạy Git/kubectl giả, gồm owner/source drift, dry-run failure, race/state hash, Apply/Verify/rerun và timeout chưa rõ kết quả:

```bash
"$HOME/.local/share/nt548/ansible-venv/bin/python" \
  -m unittest infrastructure.kubernetes.tests.test_eso_bootstrap -v
ansible-playbook infrastructure/kubernetes/ansible/playbooks/75-bootstrap-eso-applications.yml --syntax-check
```

## Kiểm bundle KB trước khi restore

Người vận hành nhận archive và checksum SHA-256 qua kênh release tin cậy. Từ gốc repo chạy trên Windows hoặc WSL (thay hai đường dẫn cho đúng máy):

```bash
python3 infrastructure/kubernetes/ansible/scripts/inspect_kb_handoff.py \
  --archive /duong-dan-ngoai-repo/bundle.zip \
  --sha256 SHA256_CUA_RELEASE \
  --corpus llmops-model-eval-db-design/datasets_raw/bidding_knowledge_corpus.jsonl
```

Script chỉ đọc archive, giới hạn snapshot 1 GiB, kiểm ba tên file, checksum, identity, số tài liệu và hash corpus. `BUNDLE_INTEGRITY_OK` là exit 0; file lỗi hoặc không khớp là exit 2, sửa nguyên nhân rồi chạy lại. Không giải nén, không sửa cluster, không gọi model. Checksum phải được đối chiếu độc lập với release; lấy checksum do chính file không xác thực nguồn.

Kết quả preflight **chưa** kiểm image RAG thật, version/packages thực tế trong image, nội dung vectors đã restore hay NetworkPolicy. Source Job theo [bàn giao của Phú](../../llmops-model-eval-db-design/rag_prototype/GUIDE_HANDOFF.md); kết quả các lần chạy thật nằm tại [checklist](../../docs/evidence/README.md). Không tự upload snapshot vào collection đang phục vụ; xác nhận không có writer hoặc restore chạy đồng thời. Đọc trạng thái thực tế sau lỗi, không tự retry hay xóa EBS.

### Đưa Job vào Argo CD

Chạy từ WSL đã nạp SSH key, đúng inventory, host key và Ansible venv theo preflight thông thường. Playbook `84-manage-kb-restore.yml` có hai component riêng: `bootstrap` tạo AppProject/Application, `sync` yêu cầu Argo tạo ConfigMap và Job. Cả hai đều có `plan`, `apply`, `verify`; Apply yêu cầu source khớp `origin/main` và hai SHA từ **Plan mới nhất**. Sync yêu cầu report Trivy đúng digest, không HIGH/CRITICAL và dưới 72 giờ; mặc định `kb_local_kubectl` trỏ tới Docker Desktop `kubectl.exe`, có thể truyền đường dẫn tuyệt đối khác.

```bash
# Plan bootstrap chỉ đọc + server dry-run; in operations và source/state SHA.
ansible-playbook infrastructure/kubernetes/ansible/playbooks/84-manage-kb-restore.yml \
  -e kb_gitops_component=bootstrap -e kb_gitops_action=plan

# Sau review, sao chép SHA từ Plan vào biến KB_SOURCE_SHA và KB_STATE_SHA.
ansible-playbook infrastructure/kubernetes/ansible/playbooks/84-manage-kb-restore.yml \
  -e kb_gitops_component=bootstrap -e kb_gitops_action=apply \
  -e "kb_expected_source_sha=$KB_SOURCE_SHA" -e "kb_expected_state_sha=$KB_STATE_SHA"
ansible-playbook infrastructure/kubernetes/ansible/playbooks/84-manage-kb-restore.yml \
  -e kb_gitops_component=bootstrap -e kb_gitops_action=verify
```

Sau bootstrap Verify, chạy lại cùng ba action với `kb_gitops_component=sync` và thêm `-e "kb_trivy_report=$KB_TRIVY_REPORT"` ở cả ba lệnh; `KB_TRIVY_REPORT` là đường dẫn tuyệt đối WSL tới report ngoài Git. Nếu report được quét từ containerd và ghi config digest, thêm `-e "kb_oci_proof=$KB_OCI_PROOF" -e "kb_trivy_db_metadata=$KB_TRIVY_DB_METADATA"`: proof là hai manifest OCI gốc được kiểm hash, metadata cho biết DB quét còn mới. Không sửa `ImageID` trong report. Dùng **SHA của Plan Sync**, không dùng SHA Plan bootstrap. Sync tạo Job đợi bundle, không restore ngay. Verify chỉ xác nhận Job đang đợi; `KB_JOB_WAITING_VERIFIED` không phải restore thành công. Nếu `PARTIAL_APPLY_REVIEW_REQUIRED` hoặc `SYNC_REQUEST_UNCERTAIN`, dừng và đối soát; không tự retry, prune hay force. Job template bất biến, thay version cần kế hoạch và review mới.

### Quét image RAG bằng worker 1

Nếu Docker/laptop thiếu RAM, script `scan_rag_worker.py` dùng image linux/amd64 đã cache trên worker 1. Người vận hành cần SSH agent và known-hosts đã xác minh, AWS CLI profile đúng account Sydney, file CA được tin cậy và binary Trivy 0.76.2 đúng checksum. Script kiểm account, IP/ID/tag worker, chuỗi digest ECR, RAM/disk và image cache trước khi quét; scan chạy trong systemd scope giới hạn CPU 100% và RAM 3 GiB, không triển khai workload. Report, metadata DB và proof là file ngoài Git; không chứa credential. DB và report phải mới dưới 72 giờ để qua gate.

Trong WSL từ gốc repo, đặt `WORKER1_IP`, `KNOWN_HOSTS`, `TRIVY_BIN` và `SCAN_DIR` là các đường dẫn/IP đã kiểm. `SCAN_DIR` phải là thư mục tuyệt đối **chưa tồn tại**, nằm ngoài repo; truyền AWS CLI Windows như ví dụ:

```bash
common=(--host "$WORKER1_IP" --known-hosts "$KNOWN_HOSTS" \
  --aws-cli '/mnt/c/Program Files/Amazon/AWSCLIV2/aws.exe' --aws-profile nt548-new \
  --trivy "$TRIVY_BIN")
python3 infrastructure/kubernetes/ansible/scripts/scan_rag_worker.py --action plan "${common[@]}"
python3 infrastructure/kubernetes/ansible/scripts/scan_rag_worker.py --action scan "${common[@]}" --output-dir "$SCAN_DIR"
python3 infrastructure/kubernetes/ansible/scripts/scan_rag_worker.py --action proof "${common[@]}" --proof-output "$SCAN_DIR/oci-proof.json"
python3 infrastructure/kubernetes/ansible/scripts/scan_rag_worker.py --action cleanup "${common[@]}" --output-dir "$SCAN_DIR"
```

`plan` chỉ đọc; `scan` ghi cache/binary vào một thư mục tạm root-only mới trên worker và lưu report local. Exit 0 là không có HIGH/CRITICAL, 1 là có finding, 2 là lỗi. `proof` lưu manifest gốc từ ECR sau đối chiếu hash; `cleanup` chỉ xóa đúng thư mục tạm do đợt scan này tạo sau khi kiểm report, owner, tên và không còn tiến trình scanner. Nếu kết nối mất hoặc `cleanup` lỗi, giữ nguyên trạng và đối soát trước khi chạy lại. Sau đó dùng `trivy-report.json`, `trivy-db-metadata.json` và `oci-proof.json` cùng nhau cho Plan Sync.

Khi Job đã được Argo Sync và Pod đang chờ, người vận hành chạy `stage_kb_bundle.py` từ WSL. Các tham số đều bắt buộc: `--host` là IPv4 control-plane hiện tại, `--known-hosts` là file tuyệt đối đã xác minh host key, `--archive` là archive release ngoài Git, `--corpus` là corpus source, `--trivy-report` là report quét image pin digest ở ngoài Git, và `--receipt` là đường dẫn tuyệt đối mới ngoài Git. Với report ghi config digest, thêm `--oci-proof` và `--trivy-db-metadata` như trên. SSH agent phải nạp key; file `receipt` không chứa credential. Mỗi lệnh bên dưới thêm cùng các tham số vừa nêu:

```bash
python3 infrastructure/kubernetes/ansible/scripts/stage_kb_bundle.py --action plan [các tham số]
python3 infrastructure/kubernetes/ansible/scripts/stage_kb_bundle.py --action apply [các tham số]
python3 infrastructure/kubernetes/ansible/scripts/stage_kb_bundle.py --action verify [các tham số]
```

Đây là **mẫu mô tả**, `[các tham số]` không phải tham số thật. Plan kiểm bundle, report Trivy đúng image có đủ kết quả Wolfi/Python, không HIGH/CRITICAL và dưới 72 giờ, UID cluster, owner Argo, revision, Job/Pod/image và ghi receipt mới; không ghi Qdrant. Chỉ Apply sau khi review Plan: script kiểm lại report và state rồi stream archive qua SSH vào Pod, kiểm checksum trước khi publish nguyên tử; Job tự bắt đầu restore, có ghi Qdrant. Verify đọc trạng thái Job và đối chiếu hash manifest; exit 0 khi action đạt, lỗi exit 2. Nếu kết nối mất hoặc có file upload dở, kết quả có thể chưa rõ: dừng và đối soát Job/Qdrant, không chạy Apply lặp. Job một lần không tự retry; thay Job/template cần source và kế hoạch mới. Chỉ sau Verify mới chuẩn bị ConfigMap runtime từ đúng manifest đã kiểm.

## RAG API dev qua Argo CD

Owner: Phúc vận hành, Phú review cấu hình ứng dụng. `gitops/apps/rag/base` và `gitops/environments/dev` là source Kustomize; `gitops/bootstrap/rag-api-dev-*` giới hạn Argo quản lý hai ConfigMap, Deployment và Service trong `rag-dev`. Service là ClusterIP, không mở trực tiếp internet. ConfigMap chứa cấu hình không bí mật và manifest KB đã Verify; không chứa bundle, model hoặc API key. Image RAG được pin digest, kết nối `http://qdrant:6333`; nhãn Pod phù hợp NetworkPolicy hiện có.

Corpus của snapshot hiện tại được tạo trên Windows với CRLF (SHA `823431e5…`), trong khi Git blob/image CI dùng LF (SHA `ec914248…`). Hai file có cùng JSONL nhưng `recipe.corpus_hash` kiểm byte chính xác. Lượt rollout 05/12 đã thất bại tại kiểm này; không đổi manifest/snapshot ID hoặc bỏ qua guard để vượt lỗi. Source khắc phục thêm initContainer `prepare-kb-corpus`, dùng **cùng image đã Verify**, chạy chương trình `rag_corpus_compat.PROGRAM` đã review và ghi đúng byte corpus vào `emptyDir` 32 MiB. Chỉ thử original/LF/CRLF; phải có một biểu diễn khớp SHA trong manifest, JSONL/count đúng, ghi atomic và không ghi đè output khác. API mount corpus read-only tại `/runtime-corpus/bidding_knowledge_corpus.jsonl`; ConfigMap chỉ đổi `CORPUS_PATH` so với lượt lỗi. KB manifest, Qdrant/PVC, image digest và provider không thay đổi. Không tải model/gọi provider trong initContainer.

Preflight mới kiểm cả corpus source hash trong publication và phiên bản PyVi/Sentence Transformers/Transformers/Tokenizers/Torch trong report so với recipe KB. Corpus được chuyển byte chỉ khi checksum chứng minh tương đương; thay nội dung hoặc đổi model/dependency cần candidate/KB tương thích mới. Bài kiểm `test_rag_corpus_compat` dùng cả corpus 405 văn bản thật để tái lập và khắc phục lỗi LF/CRLF.

Lần đầu chỉ dùng `LLM_PROVIDER=mock` và embedding BKAI thật đúng revision của KB, chưa nạp Secret hay gọi Bedrock. Bước nối Secret giả được tách riêng tại [hướng dẫn bên dưới](#nạp-secret-giả-vào-rag-dev); không suy trạng thái live từ source. Pod cần tải model và ghi cache vào `emptyDir`; mạng/tài nguyên thực tế cần kiểm khi chạy, cache mất khi Pod bị thay thế. Một replica với chiến lược `Recreate` có thể gián đoạn khi cập nhật. Các probe không phải bằng chứng chất lượng câu trả lời. Muốn dùng Bedrock thật phải có bước riêng kiểm credential ESO, cấu hình, thông báo Phú và chi phí.

Image chạy UID 1000 không có tên trong `/etc/passwd`. Deployment cấp `USER=rag-api` để thư viện Python nhận tên người dùng và `TORCHINDUCTOR_CACHE_DIR=/cache/torchinductor` để PyTorch ghi cache vào volume cho phép ghi; không chuyển sang root hoặc sửa image. Trạng thái khởi động thật xem checklist, không suy từ việc thêm cấu hình.

Trong WSL từ gốc checkout, dùng Ansible venv, inventory/host key và SSH agent đã xác minh. `preview_rag_api.py --kubectl <đường-dẫn-kubectl>` render cục bộ với LF, kiểm source, không đổi cluster. `prepare_rag_runtime_manifest.py --archive <zip> --corpus <jsonl> --receipt <receipt.json> --verify-log <verify.log>` chỉ ghi manifest công khai khớp bundle và Verify restore; inputs receipt/log nằm ngoài Git, file khác nội dung không bị ghi đè. Hai lệnh trả exit 0 khi đạt, exit 2 khi lỗi. Chạy lại được nếu file đã khớp.

Playbook có hai component `bootstrap` và `sync`, mỗi component tách `plan`, `apply`, `verify`. Plan là chỉ đọc và server dry-run; Apply chỉ chấp nhận source đã ở `main` và hai hash từ Plan mới, không tự Sync, prune hay force:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/85-manage-rag-api.yml \
  -e rag_api_component=bootstrap -e rag_api_action=plan
# Sau review, lấy hai SHA từ chính Plan trên và đặt RAG_SOURCE_SHA, RAG_STATE_SHA.
ansible-playbook infrastructure/kubernetes/ansible/playbooks/85-manage-rag-api.yml \
  -e rag_api_component=bootstrap -e rag_api_action=apply \
  -e "rag_expected_source_sha=$RAG_SOURCE_SHA" -e "rag_expected_state_sha=$RAG_STATE_SHA"
ansible-playbook infrastructure/kubernetes/ansible/playbooks/85-manage-rag-api.yml \
  -e rag_api_component=bootstrap -e rag_api_action=verify
```

Sau bootstrap Verify, dùng `rag_api_component=sync` và ba action tương tự, với **hai SHA từ Plan Sync mới**. Source đường serving của đợt cập nhật dùng candidate RAG từ Jenkins, receipt publication đã Verify và report gốc của chính archive; không dùng report của image restore KB cũ. `rag_api_candidate.py` ghim commit, image/OCI config digest và Plan publication đã review; kiểm ECR theo tag/digest bằng STS đúng account, hash toàn bộ manifest trả về và kiểm inventory **Wolfi + Python**. Report/DB phải khớp byte/hash receipt, đúng Trivy 0.76.2, dưới 72 giờ, không HIGH/CRITICAL. Đây là gate an toàn image cho **dev integration**, chưa có report chất lượng candidate và luôn `release_eligible=false`.

Lấy ba JSON bằng SSH CI đã pin, vào **thư mục mới ngoài Git**. Các biến dưới đây lấy từ receipt publication và phiên SSH đang vận hành; không chứa giá trị credential:

```bash
python3 infrastructure/kubernetes/ansible/scripts/fetch_frontend_publication.py --image-kind rag \
  --host "$CI_IP" --host-alias "$CI_HOST_KEY_ALIAS" \
  --known-hosts "$KNOWN_HOSTS" --key "$HOME/.ssh/nt548-g5-k8s-2026" \
  --agent-sock "$SSH_AUTH_SOCK" --remote-receipt "$RAG_RECEIPT" \
  --plan-sha "$RAG_PUBLISH_PLAN_SHA" --output "$RAG_PUBLICATION_DIR"
ansible-playbook infrastructure/kubernetes/ansible/playbooks/85-manage-rag-api.yml \
  -e rag_api_component=sync -e rag_api_action=plan \
  -e "rag_publication_evidence=$RAG_PUBLICATION_DIR" \
  -e "rag_ca_bundle=$AWS_CA_BUNDLE"
```

Tên fetcher giữ để tương thích frontend; thiếu `--image-kind` vẫn là frontend và phải từ chối receipt RAG. Exit 0 khi lấy đúng ba file/hash; exit 1 khi lỗi, không lấy key/token hoặc ghi đè thư mục cũ. `rag_aws_profile` mặc định `nt548-new`, `rag_aws_cli` là AWS CLI Windows; có thể truyền đường dẫn CLI khác. Prepare chỉ đọc STS/ECR và Git; chặn context runtime/Dockerfile/corpus thay đổi sau publication. Source GitOps/automation chưa ở main thì chưa Sync; preview/draft không phải Plan vận hành có thể Apply.

Với source khắc phục, Plan `WOULD_RECOVER_RAG_CORPUS_COMPATIBILITY` liệt kê ConfigMap mới, Deployment có corpus init/volume và danh sách ConfigMap cũ được prune. Baseline chấp nhận **hai trường hợp đã ghim**: image cũ Ready với `rag-config-7gcfb2hb2b`, hoặc image candidate đang lỗi corpus, zero Ready với `rag-config-m5d4828dhk`. Chỉ hai ConfigMap này có thể được nhận làm baseline; dữ liệu/owner/ref phải khớp chính xác. Lượt phục hồi thực tế có thể cần dọn cả hai sau cùng. Không chấp nhận baseline image khác, tự bỏ qua readiness ngoài trường hợp lỗi đã review hoặc sửa object trực tiếp.

Helper kiểm đầy đủ Deployment sau loại đúng default API, kiểm code initContainer và chỉ cho bốn volume đã chốt; corpus chỉ ghi trong emptyDir tạm, API mount read-only. Inventory chỉ được có bốn object mới và tối đa hai ConfigMap baseline trên. Operation chọn ConfigMap mới + Deployment + đúng từng ConfigMap baseline và dùng [PruneLast=true](https://argo-cd.readthedocs.io/en/stable/user-guide/sync-options/#prune-last); không chọn Secret, Job, Service hoặc PVC, không force. Selective Sync không ghi release history/hook: rollback bằng PR Git về bộ image/config/KB đã review và Plan mới.

Apply riêng cần duyệt cả cập nhật và từng ConfigMap được prune, dùng `rag_api_action=apply`, `rag_expected_source_sha`/`rag_expected_state_sha` từ Plan và cùng evidence directory/CA. Một replica `Recreate` có gián đoạn và tải lại model vào cache `emptyDir`. Khi operation cũ còn chạy hoặc chuyển đổi đã bắt đầu mà chưa hoàn tất, dừng đối soát, không tự lặp Sync. Chỉ lập Plan phục hồi sau khi operation lỗi đã kết thúc và source đã ở main. Khi hoàn tất, Plan trả `RAG_API_ALREADY_CURRENT` và không patch. Verify yêu cầu Argo Synced/Healthy, ConfigMap/ref/image/init đúng và không còn ConfigMap baseline; HTTP/retrieval cần smoke riêng. Job restore đã thành công giữ nguyên image/template, không restore lại hoặc ghi đè dữ liệu Qdrant để thử rollout serving.

Sau Sync/Verify, `python3 infrastructure/kubernetes/ansible/scripts/smoke_rag_api.py --host <public-ip-control-plane> --known-hosts <file-known-hosts>` dùng SSH agent, kiểm owner/image/provider, `RELEASE_ID` đúng candidate rồi gọi readiness, version và `/ask` mock trong Pod. `RAG_API_SMOKE_OK` kiểm snapshot và có kết quả truy xuất, không in câu trả lời; chưa kiểm truy cập qua Service hay Bedrock thật. Lỗi trả exit 2 và không tự sửa cụm. Fixture tests chạy `PYTHONPATH=infrastructure/kubernetes/tests python3 -m unittest test_rag_corpus_compat test_rag_api_candidate test_preview_rag_api test_rag_runtime_manifest test_rag_api_gitops test_smoke_rag_api test_fetch_frontend_publication test_smoke_frontend_dev`.

## Cập nhật image frontend dev qua Argo CD

**Owner:** Phúc vận hành/GitOps, Vân review CI/evidence; Lân review cluster. Source ở `gitops/apps/frontend/dev/`, renderer `preview_frontend_dev.py`, helper `sync_frontend_dev.py` và playbook `87-sync-frontend.yml`. Argo CD tiếp tục sở hữu ba object ConfigMap/Service/Deployment. Cấu hình Nginx lấy từ ConfigMapGenerator; frontend không nhận Secret provider. Bước cập nhật này chỉ đổi image Deployment, không đổi ConfigMap, Service hay RAG.

Đầu vào là image đã publish và receipt `verified` từ [runner CI](../jenkins/README.md#98-planapplyverify-publish-frontend-bằng-oci). Helper ghim candidate commit, digest mới, digest trước và Plan SHA đã review. Mỗi release mới phải review/cập nhật các pin tương ứng; đây chưa phải promotion engine tổng quát. Receipt local không phải attestation đã ký: còn phụ thuộc main/agent và review đáng tin cậy. Trạng thái thực nằm ở [checklist](../../docs/evidence/README.md).

Trong Ubuntu WSL tại root checkout, chuẩn bị `CI_AGENT_IP`, `CI_HOST_ALIAS`, `CI_KNOWN_HOSTS`, `CI_RECEIPT`, `PUBLISH_PLAN_SHA`, `EVIDENCE_DIR` theo lượt đã review; `EVIDENCE_DIR` phải là đường dẫn tuyệt đối **chưa tồn tại**, parent ngoài Git. Dùng SSH agent đã nạp key, không đưa token vào tham số:

```bash
python3 infrastructure/kubernetes/ansible/scripts/fetch_frontend_publication.py \
  --host "$CI_AGENT_IP" --host-alias "$CI_HOST_ALIAS" \
  --known-hosts "$CI_KNOWN_HOSTS" --key "$HOME/.ssh/nt548-g5-k8s-2026" \
  --agent-sock "$SSH_AUTH_SOCK" --remote-receipt "$CI_RECEIPT" \
  --plan-sha "$PUBLISH_PLAN_SHA" --output "$EVIDENCE_DIR"
```

Script chỉ lấy `publication.json`, `trivy-report.json`, `trivy-db-metadata.json` qua SSH với host key đã pin và quyền OS user `jenkins`; kiểm publication Plan hash và hash từng report. Thư mục 0700/file 0600 ngoài Git; chạy lại chọn output mới, không ghi đè. Lỗi chỉ dọn output do lượt hiện tại tạo. Không lấy credential hoặc archive, không gọi Bedrock hay sửa cluster.

Nguồn JSON report/DB giữ nguyên byte. Gate đối chiếu config digest Docker trong Trivy với publication, rồi kiểm OCI manifest/config từ ECR theo digest; không sửa `ImageID` trong report để khớp registry. Plan SHA ghim trong source ràng buộc đúng bản publisher đã review, vốn đã kiểm nội dung config và diff ID trước push. Gate vẫn yêu cầu Trivy 0.76.2, inventory Alpine, 0 HIGH/CRITICAL và scan/DB dưới 72 giờ. Main chứa publication phải là tổ tiên main triển khai và cây `frontend/` không đổi; nếu thay source frontend phải build/scan/publish lại.

Sau khi source đã merge, kích hoạt phiên Ansible theo `prepare-session.sh`, đặt `FRONTEND_CA_BUNDLE` tới CA bundle công khai ngoài Git rồi chạy **Plan riêng**:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/87-sync-frontend.yml \
  -e frontend_sync_action=plan \
  -e "frontend_evidence_dir=$EVIDENCE_DIR" -e "frontend_ca_bundle=$FRONTEND_CA_BUNDLE"
```

Các tool mặc định trong playbook là kubectl/AWS CLI Windows qua WSL và profile `nt548-new`; nếu khác máy cần truyền đường dẫn thật. Helper tự đổi đường dẫn CA `/mnt/...` sang Windows khi dùng `aws.exe`, không tắt kiểm TLS. Plan chưa đổi cluster. Lần đầu chọn ba object. Nếu cả ba đã tồn tại đúng owner, ConfigMap/Service khớp, Deployment Ready và chỉ khác image cũ đã ghim, Plan trả `WOULD_UPDATE_FRONTEND_IMAGE`, chọn đúng một Deployment. Drift runtime khác, Secret/env mới, object thiếu một phần hoặc owner khác đều bị chặn; không prune/force. Khi image đã đúng và Argo Synced/Healthy thì no-op.

Đọc Plan và lưu hai hash `source_sha256`, `cluster_state_sha256` thành `FRONTEND_SOURCE_SHA`, `FRONTEND_STATE_SHA`. Người vận hành chủ động Apply riêng:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/87-sync-frontend.yml \
  -e frontend_sync_action=apply \
  -e "frontend_evidence_dir=$EVIDENCE_DIR" -e "frontend_ca_bundle=$FRONTEND_CA_BUNDLE" \
  -e "frontend_expected_source_sha=$FRONTEND_SOURCE_SHA" -e "frontend_expected_state_sha=$FRONTEND_STATE_SHA"
```

Helper chỉ gửi operation vào Argo Application có kiểm resourceVersion; không patch trực tiếp Deployment. Timeout/`FRONTEND_SYNC_UNCERTAIN` cần đọc lại Argo, không lặp request mù. Sau Sync, chạy lại cùng playbook với `frontend_sync_action=verify` và cùng evidence/CA. Verify kiểm image, runtime, owner và Argo Synced/Healthy; smoke HTTP/proxy RAG mock bằng `smoke_frontend_dev.py` là bước riêng. Nhiều replica/default rolling update không tự bảo đảm zero downtime; chưa có smoke thì chưa nghiệm thu ứng dụng.

Fixture local: `python3 -m unittest discover -s infrastructure/kubernetes/tests -p 'test_*frontend*.py' -v`. Chỉ syntax/render/fixture đạt không thay bằng chứng Sync/HTTP thật.

## Reloader dev: bootstrap trước khi thử xoay Secret

**Owner:** Phúc vận hành/GitOps; Lân/Vân review quyền, Phú xác nhận provider. Đây là phần tiếp theo của P1/SEC-02: thử đổi **giá trị giả** qua Secrets Manager → ESO → Secret → Pod mới trước khi dùng key Bedrock thật. Trạng thái thực theo [checklist](../../docs/evidence/README.md); source không đồng nghĩa controller đã cài hoặc rotation đã đạt.

Source Helm ở `gitops/platform/reloader/`: chart upstream **2.2.21**, app **v1.4.25**, archive SHA-256 và image **linux/amd64 digest** được pin trong `chart-source.json`/`values.yaml`. `preview_reloader_chart.py` tải Helm/chart qua HTTPS, xác minh checksum/binary, lint/render trong cache Linux home ngoài Git, không dùng kubeconfig thật. Chart sinh ServiceAccount và Deployment; Kustomize `access/` sinh Role, RoleBinding và NetworkPolicy. Tổng cộng năm object namespaced; AppProject không cho tài nguyên cluster. [Release upstream](https://github.com/stakater/Reloader/releases/tag/chart-v2.2.21), [values của bản pin](https://github.com/stakater/Reloader/blob/chart-v2.2.21/deployments/kubernetes/chart/reloader/values.yaml).

Controller chỉ xem Secret trong `rag-dev`, bỏ qua ConfigMap, Job/CronJob, không auto-reload mọi workload hoặc xử lý create/delete. Strategy `annotations` dành cho Deployment thường. RBAC riêng chỉ cho patch/update Deployment **`rag-api`**, không ghi Secret, không sửa frontend/Qdrant/Job hoặc đọc môi trường khác. Tuy nhiên informer vẫn cần get/list/watch Secret **trong cả namespace rag-dev**; đây không phải quyền đọc duy nhất một Secret. Reloader có quyền get/list các loại workload để tìm tham chiếu, tạo/patch Event, get/update đúng ConfigMap runtime `reloader-meta-info` và create ConfigMap trong namespace. RBAC không giới hạn tên khi create; ConfigMap metadata này do Reloader tạo, không thêm vào desired state Argo. RBAC patch không giới hạn được từng field của Deployment: giới hạn annotation là hợp đồng controller cần kiểm, không phải cưỡng chế theo field. NetworkPolicy chỉ cho Pod controller tới Kubernetes API VIP `10.96.0.1:443` và endpoint `10.50.0.98:6443`; preflight dừng nếu các địa chỉ đổi. Chưa dùng label selector để tuyên bố RBAC đọc Secret bị thu hẹp theo tên.

Từ gốc checkout trên **Ubuntu WSL**, dùng Ansible venv, inventory/SSH đã xác minh. Có thể preview riêng:

```bash
python3 infrastructure/kubernetes/ansible/scripts/preview_reloader_chart.py
ansible-playbook infrastructure/kubernetes/ansible/playbooks/88-bootstrap-reloader-dev.yml
```

Preview trả `RELOADER_CHART_PREVIEW_OK`; có thể truyền `--ca-bundle` và `--artifact-dir` để dùng CA/cache riêng. Playbook mặc định `reloader_action=plan`, kiểm ba node/UID cụm Sydney, source/render, owner, API endpoint và server dry-run; trả `RELOADER_BOOTSTRAP_PLAN`, `changed=0`, chỉ CREATE/UPDATE/NO_CHANGE AppProject `nt548-platform-reloader-dev` và Application `platform-reloader-dev`. Khi source chưa ở remote main, Plan là draft có `published=false`; phải review/publish rồi Plan lại trước Apply. Không tự thêm route `ops.ps1` cho playbook WSL.

Sau khi source đã merge và người vận hành duyệt **Plan mới**, dùng hai SHA từ Plan, chạy riêng:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/88-bootstrap-reloader-dev.yml \
  -e reloader_action=apply \
  -e "reloader_expected_source_sha=$RELOADER_SOURCE_SHA" \
  -e "reloader_expected_state_sha=$RELOADER_STATE_SHA"
ansible-playbook infrastructure/kubernetes/ansible/playbooks/88-bootstrap-reloader-dev.yml \
  -e reloader_action=verify
```

Các lần chạy dùng cùng inventory/inputs. Nếu cần CA/cache riêng, thêm `-e "reloader_ca_bundle=$CA_BUNDLE"` và `-e "reloader_artifact_dir=$RELOADER_CACHE"`. Exit 0 khi action đạt, 2 khi input/source/owner/prerequisite lỗi, 1 khi Apply có thể đã ghi một phần. Không dùng `--check`/`--limit` để bỏ preflight. Apply chỉ tạo/cập nhật **hai object bootstrap**, không Sync chart và không restart RAG. Verify chỉ xác nhận hai object khớp source; chưa nghiệm thu controller, quyền hiệu lực, network hoặc Secret rotation. Sau timeout/partial apply, giữ log và đối soát objects rồi Plan lại; không tự retry, force, rollback hoặc xóa.

Trước Sync cần quét đúng digest bằng Trivy và review báo cáo còn hạn, thêm quy trình Sync/Verify qua Argo cùng kiểm quyền thực (được patch rag-api, bị chặn workload/môi trường khác). Trước khi opt-in RAG cần source/ref Secret, narrow ignore đúng annotation `/spec/template/metadata/annotations/reloader.stakater.com~1last-reloaded-from` trên duy nhất Deployment RAG và `RespectIgnoreDifferences`, cập nhật guard tương ứng; kiểm self-heal không gây vòng lặp. **Đợt bootstrap này chưa sửa Application/Deployment RAG, chưa gắn Secret vào container và chưa thêm ignore.** Sau đó mới thử rotation bằng giá trị giả, readiness/Argo stable và phục hồi nguồn. Không thay giá trị giả thành key thật hoặc gọi Bedrock chỉ vì bootstrap/controller khỏe. Cần phối hợp Phú trước khi dùng key thật và duyệt smoke có ngân sách riêng; 50 USD không phải hard cap do ESO/Reloader cung cấp. [Argo diffing](https://argo-cd.readthedocs.io/en/stable/user-guide/diffing/).

Kiểm offline: `python3 -m unittest discover -s infrastructure/kubernetes/tests -p test_reloader_bootstrap.py -v`. Fixture chặn sai cluster/node/API endpoint, owner/operation, source chưa publish/hash đổi, mở rộng quyền, race/partial apply và replay Plan cũ; loader Ansible được chạy bằng kubectl giả. Không dùng kết quả này thay phép thử controller hoặc rotation trên cụm thật.

### Sync Reloader dev: image gate và quyền hiệu lực

**Owner:** Phúc vận hành, Lân/Vân review quyền và gate. `89-sync-reloader-dev.yml` dùng cùng inventory/SSH đã kiểm trên **Ubuntu WSL**. Playbook 88 phải Verify trước. Playbook 89 chỉ đề nghị Argo quản lý **ServiceAccount, Deployment, Role, RoleBinding, NetworkPolicy** của controller; không sửa Deployment RAG, Secret, PVC hoặc CRD. Đây là một đợt Plan/Apply/Verify riêng.

Trên **CI agent, user `jenkins`**, từ checkout chứa source đã review, quét image pin bằng:

```bash
python3 infrastructure/kubernetes/ansible/scripts/reloader_image.py --action scan
```

Script giữ lock chung với builder, dùng Trivy 0.76.2 do root cài, bỏ môi trường AWS/model/Trivy tùy chỉnh; chỉ tải image từ GHCR để scan, không chạy container. Cần ít nhất 1 GiB RAM khả dụng/disk, DB hiện có còn hạn 72 giờ. Nếu DB cũ, dừng để cập nhật DB có kiểm soát rồi quét lại. Không bỏ qua finding chưa có bản vá. Thư mục artifact 0700 trong `/var/lib/jenkins-agent/reloader-scan-*` có `scan-bundle.json`, report và log; exit 0 khi scan/gate đạt, 2 khi lỗi/gate chặn. Chạy lại tạo thư mục mới, không ghi đè report cũ. Không tự khởi động scan khi builder đang giữ lock.

Chuyển **chỉ artifact scan**, không credential, về một đường tuyệt đối trong Linux home của WSL **ngoài Git** và đặt `RELOADER_SCAN_BUNDLE` là đường tới `scan-bundle.json`. Đây là artifact từ máy CI tin cậy, **chưa phải attestation có chữ ký**: hash ràng buộc nội dung với Plan, không chứng minh người tạo artifact. Gate kiểm lại ở laptop và control plane: raw manifest đúng digest → config digest đúng report linux/amd64, Trivy pin, inventory Debian + Go đầy đủ, 0 HIGH/CRITICAL, report/DB không quá 72 giờ và DB không mới hơn report. Có thể kiểm riêng bằng `reloader_image.py --action verify --scan-bundle "$RELOADER_SCAN_BUNDLE"`. Artifact scan chẩn đoán trước đó chỉ được dùng nếu đã đối soát byte/hash report và metadata/hash DB trên agent; không đổi timestamp hoặc điền kết quả đạt giả.

Trên **WSL**, Plan với cùng artifact/cache trong mọi action:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/89-sync-reloader-dev.yml \
  -e "reloader_sync_scan_bundle=$RELOADER_SCAN_BUNDLE"
```

Nếu dùng cache/CA riêng, thêm `reloader_sync_artifact_dir` và `reloader_sync_ca_bundle`. Plan draft được phép khi source mới chưa có trên main; Apply/Verify bị chặn cho đến khi source merge và đã Plan lại. `WOULD_CREATE_RELOADER` liệt kê đúng năm object, image/scan/source/state SHA, `changed=false`, không gửi operation thật. Plan kiểm nguồn Argo đã compare đúng ba revision, cluster UID/node/API, inventory, owner và server dry-run. Chỉ cài khi cả năm object còn thiếu; nếu đã có đủ và runtime đúng thì trả no-op. Trạng thái dở dang/owner lạ phải đối soát, không takeover hay Sync lại tự động.

Sau khi duyệt Plan mới, chạy **Apply riêng**, dùng đúng hai SHA từ Plan:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/89-sync-reloader-dev.yml \
  -e "reloader_sync_scan_bundle=$RELOADER_SCAN_BUNDLE" \
  -e reloader_sync_action=apply \
  -e "reloader_sync_expected_source_sha=$RELOADER_SYNC_SOURCE_SHA" \
  -e "reloader_sync_expected_state_sha=$RELOADER_SYNC_STATE_SHA"
```

`RELOADER_SYNC_REQUESTED` chỉ xác nhận operation đã gửi; không phải controller đã khỏe. Apply pin đúng revisions, không prune/force và kiểm resourceVersion để tránh operation chạy chồng. Exit 1 với `SYNC_REQUEST_UNCERTAIN` nghĩa là có thể đã gửi thành công trước timeout: đọc Argo/Verify trước khi cân nhắc Plan mới, không tự lặp Apply. Exit 2 khi guard/input lỗi.

Chạy Verify riêng cùng inputs với `-e reloader_sync_action=verify`. Verify đợi tối đa 300 giây (0–600 qua `reloader_sync_wait_seconds`), dừng nếu Argo Failed/Error; kiểm Synced/Healthy, năm manifest và các default API đã biết, Deployment/Pod đúng image/SA/Ready, chuỗi owner Pod → ReplicaSet → Deployment đúng UID và **17 kiểm quyền impersonation**. API có thể bỏ trường `ingress: []` rỗng; checker chỉ coi trường bị bỏ này tương đương deny-all trong Git khi toàn bộ policy còn lại (gồm policyTypes) khớp, không chấp nhận rule mở ingress/egress. Không đọc Secret value để thử quyền. `RELOADER_SYNC_VERIFIED` chưa chứng minh fake rotation, network deny hoặc self-heal của RAG; các bài thử đó là bước tiếp theo. ConfigMap runtime `reloader-meta-info` do controller tạo, theo [source upstream bản pin](https://github.com/stakater/Reloader/blob/v1.4.25/pkg/common/metainfo.go), không thêm vào danh sách Argo. [Hàm tạo metadata](https://github.com/stakater/Reloader/blob/v1.4.25/pkg/common/common.go) chỉ ghi tên/namespace từ env, **không có UID**: checker xác nhận schema, build version và flags; ConfigMap này không phải attestation hay bằng chứng owner UID.

Kiểm fixture: `python3 -m unittest discover -s infrastructure/kubernetes/tests -p 'test_reloader_*.py' -v`. Trên Windows dùng `python -X utf8` vì source/comments tiếng Việt; walkthrough thực chạy trên WSL. Fixture YAML dưới `tests/fixtures/reloader-2.2.21.yaml` là render chart pin và access Git để thử drift/defaults, không dùng làm nguồn deploy. **Chưa gắn Secret vào RAG hoặc gọi Bedrock ở bước Sync controller này.**

## Nạp Secret giả vào RAG dev

**Owner:** Phúc vận hành; Phú review cấu hình ứng dụng, Lân/Vân review quyền và automation. Bước này nối Secret đã có từ ESO vào container để chuẩn bị bài thử đổi Secret. Không thay model/provider, image, ConfigMap hoặc dữ liệu Qdrant; `LLM_PROVIDER=mock` vẫn bắt buộc. Trạng thái thật xem [SEC-02 và nhật ký](../../docs/evidence/README.md), không suy đã triển khai từ patch trong Git.

Patch Kustomize **chỉ dev** ở `gitops/environments/dev/rag-provider-secret.yaml`: khai báo một biến `AWS_BEARER_TOKEN_BEDROCK` qua `secretKeyRef` tới `rag-dev/rag-provider-credentials`, bật `secret.reloader.stakater.com/reload` cho đúng Secret. Base không đổi để tránh áp dụng ngầm sang môi trường khác. Hai biến USER/cache giữ nguyên. App không cần RBAC đọc Secret hoặc ServiceAccount token; kubelet cấp env lúc tạo container. Không chép nguyên `.env` vào YAML hoặc image.

Application `rag-api-dev` chỉ ignore `/spec/template/metadata/annotations/reloader.stakater.com~1last-reloaded-from` trên đúng Deployment `rag-api` trong `rag-dev`, thêm `RespectIgnoreDifferences=true`, vẫn Sync thủ công. Argo giữ ownership workload; Reloader chỉ cập nhật annotation runtime đó. Không ignore toàn bộ Pod template, env, image, annotations hoặc mọi Deployment. `RespectIgnoreDifferences` cần có để giữ field runtime khi Sync, không chỉ khi tính diff; xem [Argo diffing](https://argo-cd.readthedocs.io/en/stable/user-guide/diffing/) và [sync option](https://argo-cd.readthedocs.io/en/stable/user-guide/sync-options/#respect-ignore-differences-configs).

`rag_fake_secret.py` là thư viện guard của playbook 85 và smoke, không có CLI nhận key. Chế độ fixture mặc định chỉ chấp nhận **hai chuỗi fixture công khai cố định** baseline/rotated, không chấp nhận giá trị chỉ có prefix giống fixture. Chế độ metadata cho image rollout bên dưới kiểm owner/type/tên key mà không đưa data Secret về tiến trình điều phối, không chứng minh nội dung credential. Cả hai kiểm ESO Ready, source dev/region/identity, Secret Owner đúng UID ExternalSecret, một key duy nhất và controller Reloader Ready/đúng image/flags. ESO sao chép tracking annotation của ExternalSecret xuống Secret: chỉ chấp nhận đúng token không tự tham chiếu đó hoặc không có token, vẫn bắt buộc owner UID; chặn token tự nhận Secret là object của Argo. [Quy tắc tracking không tự tham chiếu](https://argo-cd.readthedocs.io/en/stable/user-guide/resource_tracking/#non-self-referencing-annotations).

Tại **Ubuntu WSL**, dùng Ansible venv, inventory và SSH đã xác minh. Đầu tiên Plan phần Application:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/85-manage-rag-api.yml \
  -e rag_api_component=bootstrap -e rag_api_action=plan
```

Plan trên baseline hiện có phải là Project NO_CHANGE, Application UPDATE riêng ignore/syncOptions; chưa restart RAG hoặc mount Secret. Bản local chưa lên main là draft `published=false`. Sau review/merge phải Plan lại; chỉ Apply khi người vận hành duyệt đúng source/state SHA. Dùng `rag_api_action=apply`, `rag_expected_source_sha`, `rag_expected_state_sha` như phần RAG API ở trên, rồi Verify bootstrap riêng. Với object đã có, cập nhật dùng JSON Patch có test UID/resourceVersion/spec cũ; tránh xung đột giữa create và SSA cùng field manager mà không dùng `force-conflicts`. Object mới dùng create, không takeover.

Sau bootstrap Verify, Plan Sync bằng publication evidence **ngoài Git** của image đang chạy (thư mục chứa `publication.json`, `trivy-report.json`, `trivy-db-metadata.json`), AWS CLI profile/CA đã kiểm:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/85-manage-rag-api.yml \
  -e rag_api_component=sync -e rag_api_action=plan \
  -e "rag_publication_evidence=$RAG_PUBLICATION_EVIDENCE" \
  -e "rag_ca_bundle=$CA_BUNDLE" -e rag_aws_profile=nt548-new
```

Nếu scan hoặc DB gốc quá hạn 72 giờ, Phúc/Vân chạy lại từ checkout đã review trên CI agent, bằng user `jenkins`. Hai biến lấy từ receipt publication đã Verify và Plan SHA đã duyệt lúc publish.

```bash
python3 ci/refresh-rag-image-scan.py \
  --publication "$RAG_PUBLISH_RECEIPT" \
  --expected-plan-sha "$RAG_PUBLISH_PLAN_SHA"
```

Script đọc đúng archive đã publish, kiểm checksum và config trước scan, giữ lock chung với builder. Trivy tải DB vào cache riêng, chạy quét với môi trường không AWS/model credential. Exit 0 nếu 0 HIGH/CRITICAL, 1 nếu có finding, 2 nếu lỗi hoặc đầu vào sai. Mỗi lần tạo thư mục `rescan-*` mới trong `/var/lib/jenkins-agent/rag-image-reviews`, có thể chạy lại khi DB hết hạn. Script cần archive gốc còn trên agent, không khôi phục archive đã bị xóa.

Chuyển ba file `rescan.json`, `rescan-report.json` và `rescan-db-metadata.json` qua SSH đã xác minh host key vào thư mục evidence mới cùng `publication.json` gốc. Đối chiếu checksum với output của lần quét. Giữ nguyên receipt/report lịch sử. Plan đọc lại ECR, kiểm quan hệ giữa archive, publication và digest đang chạy, so checksum report/DB metadata, kiểm tuổi DB và scan, inventory Wolfi/Python, dependencies của KB và 0 HIGH/CRITICAL. Nếu bộ quét lại thiếu file thì dừng. Source SHA của Plan ràng buộc toàn bộ evidence hiện dùng. Bằng chứng này dựa vào CI agent tin cậy và host key đã kiểm, chưa có attestation ký số.

Trên baseline image/config/corpus đã hiện hành nhưng chưa nối Secret, Plan trả `WOULD_CONNECT_RAG_FAKE_SECRET`, mode `CONNECT_FAKE_SECRET`, chỉ chọn Deployment `rag-api`, không prune/đụng Secret, Service, Job hoặc PVC. Sau khi compare Git mới, Argo có thể báo `OutOfSync`; chỉ chấp nhận trạng thái đó khi baseline kiểm đầy đủ và app vẫn Healthy, không chấp nhận diff lạ hoặc trạng thái Unknown. State SHA gồm UID/resourceVersion Secret và danh tính ESO/Reloader; Apply so lại ngay trước operation. Nếu đã nối, khớp và Synced thì no-op; nếu ref/opt-in dở dang hoặc drift thì dừng. Các mode phục hồi corpus cũ vẫn cần review phạm vi riêng, không dùng để giả nghiệm thu bước nối Secret.

Sau khi duyệt Plan mới, Apply Sync riêng bằng cùng evidence/CA và hai SHA; Verify riêng dùng `rag_api_action=verify`. Một replica `Recreate` **có gián đoạn**, tải lại model vào `emptyDir`; chờ Pod mới Ready, không gửi Sync chồng khi đang tải. Exit 0 khi action đạt, 1 khi guard lỗi hoặc kết quả Apply không chắc chắn; giữ log và đối soát trước khi chạy lại, không force/rollback tự động. Verify chỉ kiểm refs/runtime; để chứng minh env đã được cấp và retrieval mock hoạt động, chạy smoke riêng:

```bash
python3 infrastructure/kubernetes/ansible/scripts/smoke_rag_api.py \
  --host "$CONTROL_PLANE_PUBLIC_IP" --known-hosts "$KNOWN_HOSTS_FILE" \
  --require-fake-secret
```

Smoke kiểm owner Pod/ReplicaSet, so env container với fixture **trước HTTP**, rồi kiểm readiness/version và `/ask` mock. Không in env hoặc đáp án. `fake_secret_loaded=true` mới xác nhận container nhận fixture; smoke không chứng minh Bedrock thật hoặc chất lượng trả lời. Không gửi key qua argv, chat hoặc file Git.

Trong cửa sổ thử không để người khác thay giá trị trên Secrets Manager. Secret env không ghim resourceVersion khi kubelet tạo Pod, nên kiểm trước Sync không khóa được writer đồng thời; giữ provider mock và smoke sau rollout để phát hiện sai giá trị. Đợt nối này **chưa có thao tác đổi phiên bản AWS**, chưa chứng minh Reloader tự restart khi ESO đổi Secret hoặc chống lặp khi manual Sync. Phải bổ sung/kiểm runner rotation Plan/Apply/Verify và restore fixture trước khi chạy bài thử đó; script khởi tạo fake cũ không được dùng để ghi đè version hiện có. Chỉ sau fake flow đạt mới phối hợp Phú nhập key thật ngoài Git và duyệt smoke có ngân sách.

Kiểm offline trên WSL: `python3 -m unittest discover -s infrastructure/kubernetes/tests -p 'test_rag_fake_secret.py' -v` cùng các suite preview/GitOps/smoke liên quan. Fixture chặn key không phải mẫu, owner/ref sai, ESO/Reloader chưa ready, ignore quá rộng, field drift, Secret đổi version và Plan cũ. Một test preview mô phỏng Linux `pwd`, nên bộ đầy đủ chạy WSL; Windows có thể chạy các suite fake/GitOps bằng `python -X utf8`.

## Cập nhật image budget guard, giữ RAG mock

**Owner:** Phúc vận hành, Phú review RAG. Candidate `67d561136b5b194d1f00bd28fde8f9d4a291f78a` đã build/scan CI, OCI digest `sha256:f9feadcc24322c150dd87a53546c54392d98a50aec26a01f28117bdc79189e83` đã Verify ECR. Sync lần này chỉ chuyển image và ConfigMap release, **không bật Bedrock**; không tạo PVC, Secret, hay ledger. Muốn bật API Bedrock sau đó vẫn cần provision ledger bền vững, giới hạn được nhóm duyệt và một đợt triển khai riêng. Một replica `Recreate` sẽ gián đoạn trong khi Pod mới tải model.

Lấy publication và hai report đã khớp hash từ CI theo `fetch_frontend_publication.py --image-kind rag`; receipt RAG chấp nhận cả namespace `rag-publish-reviewed-*` và `rag-budget-publish-plan-*` được guard. Dùng lại lệnh Plan playbook 85 ở mục trên với evidence mới. Nếu source chưa merge, draft Plan được phép thiếu đúng ConfigMap mới trong inventory Argo, nhưng `published=false` và Apply bị chặn. Sau khi source lên main và Argo compare revision đó, chạy **Plan mới**, xem chỉ có ConfigMap release mới, Deployment image/ref, và ConfigMap cũ được prune cuối; không chọn Service, Secret, Job hay PVC. Chỉ sau review mới Apply bằng hai SHA của Plan mới, rồi Verify riêng như hướng dẫn playbook 85.

Guard metadata chỉ đọc UID/resourceVersion/type/tên key và kiểm owner ESO, store, Reloader; không đọc hoặc in giá trị Secret. Không chứng minh credential hợp lệ hay giá trị trong Pod khớp AWS. Giữ không có người thay Secret trong cửa sổ Sync; resourceVersion được đối chiếu trước khi gửi operation nhưng không khóa writer khác sau đó. Sau Verify, dùng smoke mock riêng với `--metadata-only` để kiểm Pod có biến Secret, readiness/version và retrieval; không in token hay gọi Bedrock:

```bash
python3 infrastructure/kubernetes/ansible/scripts/smoke_rag_api.py \
  --host "$CONTROL_PLANE_PUBLIC_IP" --known-hosts "$KNOWN_HOSTS_FILE" --metadata-only
```

Exit 0 nếu smoke đạt; 2 nếu sai owner/ref, Pod chưa sẵn sàng hoặc lỗi. Nếu Apply timeout/không rõ, đối soát Argo trước khi làm tiếp, không tự retry. Xem [handoff budget API](../../llmops-model-eval-db-design/rag_prototype/GUIDE_HANDOFF.md#chuẩn-bị-ngân-sách-cho-api-bedrock) để phân biệt ledger ước tính với giới hạn account AWS.

## Chuẩn bị PVC riêng cho ledger RAG dev

**Owner:** Phúc vận hành; Phú review policy Bedrock, Lân review lưu trữ. Source Kustomize tại `gitops/apps/rag-budget/dev/` chỉ chứa PVC `rag-budget-ledger` 1 GiB; Project/Application riêng ở `gitops/bootstrap/rag-budget-dev-*`. Argo Sync thủ công, whitelist chỉ PVC, không quản lý Deployment hoặc Secret. StorageClass `nt548-ebs-gp3-retain` dùng gp3 mã hóa, `Retain` và `WaitForFirstConsumer`. Có thể có chi phí EBS khi volume được cấp phát. Dùng `Prune=false,Delete=false` để Argo không tự dọn PVC; cấu hình này không ngăn người có quyền xóa trực tiếp.

Chạy trong WSL với inventory ba máy và SSH key đã kiểm. Hai playbook dưới đây có `plan`, `apply`, `verify` tách riêng; `apply` cần hai SHA từ Plan mới và source đã merge vào main. Bootstrap chỉ tạo AppProject/Application, không Sync, không tạo PVC. Sync chỉ chọn PVC, không mount hoặc khởi tạo ledger và không gọi Bedrock. Lệnh lỗi trả mã khác 0; nếu timeout/`SYNC_REQUEST_UNCERTAIN` hoặc `PARTIAL_APPLY_REVIEW_REQUIRED`, đối soát Argo/PVC rồi lập Plan mới, không tự chạy lại Apply.

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/88-bootstrap-rag-budget.yml -e rag_budget_bootstrap_action=plan
# Sau review Plan bootstrap, lấy SHA từ output tương ứng.
ansible-playbook infrastructure/kubernetes/ansible/playbooks/88-bootstrap-rag-budget.yml -e rag_budget_bootstrap_action=apply -e "rag_budget_expected_source_sha=$BOOT_SOURCE_SHA" -e "rag_budget_expected_state_sha=$BOOT_STATE_SHA"
ansible-playbook infrastructure/kubernetes/ansible/playbooks/88-bootstrap-rag-budget.yml -e rag_budget_bootstrap_action=verify

# Khi Application đã compare main, lập Plan Sync riêng và review trước Apply.
ansible-playbook infrastructure/kubernetes/ansible/playbooks/89-sync-rag-budget.yml -e rag_budget_sync_action=plan
ansible-playbook infrastructure/kubernetes/ansible/playbooks/89-sync-rag-budget.yml -e rag_budget_sync_action=apply -e "rag_budget_expected_source_sha=$SYNC_SOURCE_SHA" -e "rag_budget_expected_state_sha=$SYNC_STATE_SHA"
ansible-playbook infrastructure/kubernetes/ansible/playbooks/89-sync-rag-budget.yml -e rag_budget_sync_action=verify
```

PVC có thể `Pending` cho tới khi Pod tiêu thụ; Verify báo đúng phase chứ không chứng minh volume đã gắn hay ledger đã khởi tạo. `ReadWriteOnce` là giới hạn theo node, không bảo đảm chỉ một Pod; phải giữ một replica RAG và không dùng các ledger độc lập. Không xóa/tạo lại claim hay khởi tạo lại ledger để đặt lại ngân sách: cần đối soát dữ liệu và chi phí với chủ tài khoản trước. Bước mount, khởi tạo policy một lần, kiểm bền vững và bật `LLM_PROVIDER=bedrock` chưa được tự động hóa hoặc triển khai bởi hai playbook này; giữ API mock cho tới khi có source, Plan và review riêng.

### Gắn PVC ledger vào RAG dev, vẫn dùng mock

Patch `gitops/environments/dev/rag-budget-mount.yaml` chỉ gắn claim `rag-budget-ledger` vào `/app/budget` của container RAG. Không đổi image, ConfigMap, Secret hay provider. Với PVC Pending không có Pod tiêu thụ, Plan của playbook 85 nhận `WOULD_MOUNT_RAG_BUDGET_LEDGER` và chỉ chọn Deployment `rag-api`; Apply qua Argo không prune. Khi Pod được tạo lại, EBS CSI có thể cấp **một volume gp3 1 GiB có phí**; một replica `Recreate` khiến API gián đoạn khi rollout/tải model. Không áp dụng nếu PVC đã Bound hoặc có Pod khác sử dụng; cần đối soát trước, không tạo lại ledger để reset số lượt.

Chuẩn bị lại publication evidence RAG, CA bundle và inventory đã kiểm theo phần RAG API ở trên. Chạy riêng Plan; chỉ sau review source/state SHA và tác động EBS mới Apply; sau đó chờ Argo Synced/Healthy và chạy Verify, rồi smoke mock bằng `--metadata-only`. Dùng các biến SHA từ chính Plan mới, không dùng Plan nháp hoặc receipt cũ khi state/source đổi:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/85-manage-rag-api.yml -e rag_api_component=sync -e rag_api_action=plan -e "rag_publication_evidence=$RAG_PUBLICATION_DIR" -e "rag_ca_bundle=$AWS_CA_BUNDLE"
ansible-playbook infrastructure/kubernetes/ansible/playbooks/85-manage-rag-api.yml -e rag_api_component=sync -e rag_api_action=apply -e "rag_publication_evidence=$RAG_PUBLICATION_DIR" -e "rag_ca_bundle=$AWS_CA_BUNDLE" -e "rag_expected_source_sha=$RAG_SOURCE_SHA" -e "rag_expected_state_sha=$RAG_STATE_SHA"
ansible-playbook infrastructure/kubernetes/ansible/playbooks/85-manage-rag-api.yml -e rag_api_component=sync -e rag_api_action=verify -e "rag_publication_evidence=$RAG_PUBLICATION_DIR" -e "rag_ca_bundle=$AWS_CA_BUNDLE"
```

Verify kiểm PVC Bound, PV EBS đúng claim/Retain, một Pod RAG Ready và `/app/budget` là mountpoint có quyền ghi. Nếu ledger tồn tại, probe đọc và kiểm policy cùng mức sử dụng bằng CLI; nếu ledger lỗi thì dừng, không tạo hoặc reset file. Probe không đọc Secret. Kiểm quyền truy cập chưa thay cho thử dữ liệu tồn tại sau khi Pod được tạo lại. Không tự lặp Apply nếu trạng thái Sync chưa rõ. Bước khởi tạo ledger và bật Bedrock là thay đổi riêng; USD trong ledger chỉ là ước tính cho caller này, không phải hard cap tài khoản AWS.

### Khởi tạo một lần ledger cho RAG dev

**Owner:** Phúc vận hành, Phú xác nhận tài khoản tính phí và theo dõi usage. `manage_rag_budget_init.py` chạy trên Ubuntu WSL từ checkout đã review, qua SSH host key đã xác minh tới Kubernetes API. Script kiểm source/image/ECR, Argo và Deployment RAG mock, Secret chỉ bằng metadata, PVC/PV EBS và mount; không gọi Bedrock hay in giá trị credential. Plan không ghi ledger; Apply cần source trùng `main`, đúng SHA source/state và chính sách đã duyệt. CLI ledger tạo file bằng `O_EXCL`, không ghi đè. Nếu có ledger hoặc SQLite sidecar thì Plan/Apply dừng, không xóa hoặc tự reset.

Chuẩn bị `RAG_PUBLICATION_DIR`, `AWS_CA_BUNDLE`, `CONTROL_PLANE_PUBLIC_IP`, `KNOWN_HOSTS_FILE` và SSH agent đã nạp key theo phiên hiện tại. Ví dụ policy **1 USD và 10 lượt** chỉ dùng khi owner đã duyệt; không tính các caller khác, chi phí trước đó hay hóa đơn thật. Dùng cùng inputs cho ba lệnh; `SOURCE_SHA`/`STATE_SHA` lấy từ Plan mới:

```bash
ARGS=(--host "$CONTROL_PLANE_PUBLIC_IP" --known-hosts "$KNOWN_HOSTS_FILE"
  --kubectl '/mnt/c/Program Files/Docker/Docker/resources/bin/kubectl.exe'
  --evidence-dir "$RAG_PUBLICATION_DIR" --aws-cli '/mnt/c/Program Files/Amazon/AWSCLIV2/aws.exe'
  --aws-profile nt548-new --ca-bundle "$AWS_CA_BUNDLE" --budget-usd 1 --max-calls 10)
python3 infrastructure/kubernetes/ansible/scripts/manage_rag_budget_init.py --action plan "${ARGS[@]}"
# Sau khi review Plan, đặt SOURCE_SHA và STATE_SHA; không chạy Apply tự động.
python3 infrastructure/kubernetes/ansible/scripts/manage_rag_budget_init.py --action apply "${ARGS[@]}" --expected-source-sha "$SOURCE_SHA" --expected-state-sha "$STATE_SHA"
python3 infrastructure/kubernetes/ansible/scripts/manage_rag_budget_init.py --action verify "${ARGS[@]}"
```

Verify yêu cầu ledger đúng policy, chưa có reservation và không có sidecar. Exit 0 là action đạt; exit 1 là lỗi hoặc `LEDGER_INIT_UNCERTAIN`. Nếu timeout, kết quả không rõ, file đã tồn tại hoặc Verify sai: **không chạy lại Apply, không xóa file**; đối soát Pod/PVC, ledger và usage với owner. Ledger là SQLite trên một volume RWO, không được xem như giải pháp chịu lỗi nhiều replica. Bước này chưa kiểm restart/restore và chưa bật `LLM_PROVIDER=bedrock`; áp dụng provider và thử có phí phải được review riêng.

### Thử ledger sau khi Pod RAG mock được tạo lại

`verify_rag_budget_restart.py` dùng cùng inputs và policy như bước trên. Plan chỉ đọc cluster, policy và hash của file ledger; Apply xóa đúng Pod RAG theo UID sau khi kiểm Plan, để ReplicaSet tạo Pod mới. API có một replica nên bị gián đoạn trong lúc thay Pod. Verify đòi Pod mới Ready, đúng PVC/PV/EBS và hash/policy ledger không đổi. Không xóa Deployment/PVC/PV, không reset ledger, không gọi Bedrock. Chỉ dùng khi ledger chưa có reservation và RAG đang mock; đây không thay thế kiểm tra backup/restore.

Lưu Plan ngoài Git và review trước Apply; trong WSL, dùng cùng các biến `ARGS` từ bước khởi tạo:

```bash
PLAN_FILE="$HOME/.local/share/nt548/rag-budget-restart-plan.json"
python3 infrastructure/kubernetes/ansible/scripts/verify_rag_budget_restart.py --action plan "${ARGS[@]}" > "$PLAN_FILE"
cat "$PLAN_FILE"
# Sau khi source đã merge, Plan có source_published=true và đã được duyệt:
python3 infrastructure/kubernetes/ansible/scripts/verify_rag_budget_restart.py --action apply "${ARGS[@]}" --plan "$PLAN_FILE"
# Chờ Pod RAG Ready, sau đó:
python3 infrastructure/kubernetes/ansible/scripts/verify_rag_budget_restart.py --action verify "${ARGS[@]}" --plan "$PLAN_FILE"
```

Exit 0 là action thành công; exit 1 là lỗi hoặc `POD_DELETE_UNCERTAIN`. Nếu timeout, Pod chưa Ready hoặc kết quả không rõ, không lặp Apply; đối soát trước. Khi source/state thay đổi, lập Plan mới. Script từ chối Apply nếu source chưa được phát hành trên main. Không xóa ledger khi Verify không đạt.

### Xem trước cấu hình Bedrock cho RAG dev

`preview_rag_bedrock.py` kiểm RAG mock, image và snapshot, Secret qua metadata cùng ledger 1 USD/10 lượt chưa sử dụng. Script render Kustomize trong thư mục tạm: đổi `LLM_PROVIDER` sang `bedrock` và thêm `RAG_BEDROCK_LEDGER_PATH=/app/budget/bedrock.sqlite`. Công cụ kiểm rằng chỉ ConfigMap và tham chiếu tên của Deployment thay đổi, không thay Secret, image, Service hoặc PVC. Nó **không sửa file cấu hình đang dùng, không tạo Plan Apply/Sync và không gọi Bedrock**.

Trên WSL, chuẩn bị các biến đầu vào như phần khởi tạo ledger, rồi chạy:

```bash
python3 infrastructure/kubernetes/ansible/scripts/preview_rag_bedrock.py \
  --host "$CONTROL_PLANE_PUBLIC_IP" --known-hosts "$KNOWN_HOSTS_FILE" \
  --kubectl '/mnt/c/Program Files/Docker/Docker/resources/bin/kubectl.exe' \
  --evidence-dir "$RAG_PUBLICATION_DIR" --aws-cli '/mnt/c/Program Files/Amazon/AWSCLIV2/aws.exe' \
  --aws-profile nt548-new --ca-bundle "$AWS_CA_BUNDLE"
```

Exit 0 và `RAG_BEDROCK_CONFIG_PREVIEW` chỉ chứng minh preflight/render đã kiểm; exit 1 cần đối soát, không thử Apply. Để thực sự bật Bedrock còn phải chuẩn bị, review và merge thay đổi GitOps cùng automation Sync riêng, sau đó lập Plan/Apply/Verify riêng. Khi bật provider, mọi request hợp lệ tới RAG có thể gọi model và tính phí; ledger chỉ giới hạn ước tính của ứng dụng, không giới hạn hóa đơn AWS toàn tài khoản. Cần báo Phú trước khi dùng token.

### Sync Bedrock dev qua Argo CD

`manage_rag_bedrock_sync.py` là đường chuyển provider riêng, không dùng helper mock để vượt guard. Owner Phúc chạy từ WSL; cần image đã có bằng chứng scan/ECR, Secret ESO Ready, Qdrant/KB đúng baseline, Pod RAG mock Ready, ledger 1 USD/10 lượt chưa dùng và SSH host key đã kiểm. Plan render baseline và target, chỉ chấp nhận thay hai biến, kiểm owner/PVC/Secret và dry-run patch Application. Nếu `published=false` đây chỉ là Plan nháp: chưa có target trên main nên Apply bị chặn.

Sau khi target và helper đã review/merge, chờ Argo compare main và lập Plan mới. Apply đòi đúng hai SHA của Plan, kiểm lại Deployment, ConfigMap, Secret/PVC/ledger; resourceVersion Argo chỉ đổi do refresh được đọc lại, còn thay đổi nội dung/sync bị chặn và thao tác ghi dùng CAS theo phiên bản mới. Sau đó Argo tạo ConfigMap mới, cập nhật Deployment và prune ConfigMap cũ ở wave cuối. Một replica khiến API gián đoạn khi rollout; ngay khi Pod Bedrock Ready, request hợp lệ có thể tính phí. Verify kiểm cấu hình thực và ledger, không tự gửi câu hỏi hay xác minh chất lượng model. Nếu timeout/`SYNC_REQUEST_UNCERTAIN`, đối soát Argo và ledger, không tự chạy lại Apply; rollback cần review qua GitOps, không reset ledger.

Trong WSL, dùng các biến input ở phần khởi tạo ledger và chạy cùng tham số cho ba action:

```bash
SYNC_ARGS=(--host "$CONTROL_PLANE_PUBLIC_IP" --known-hosts "$KNOWN_HOSTS_FILE"
  --kubectl '/mnt/c/Program Files/Docker/Docker/resources/bin/kubectl.exe'
  --evidence-dir "$RAG_PUBLICATION_DIR" --aws-cli '/mnt/c/Program Files/Amazon/AWSCLIV2/aws.exe'
  --aws-profile nt548-new --ca-bundle "$AWS_CA_BUNDLE")
python3 infrastructure/kubernetes/ansible/scripts/manage_rag_bedrock_sync.py --action plan "${SYNC_ARGS[@]}"
# Sau khi review Plan mới và source đã publish, điền hai SHA từ Plan:
python3 infrastructure/kubernetes/ansible/scripts/manage_rag_bedrock_sync.py --action apply "${SYNC_ARGS[@]}" --expected-source-sha "$SOURCE_SHA" --expected-state-sha "$STATE_SHA"
# Sau khi rollout hoàn tất:
python3 infrastructure/kubernetes/ansible/scripts/manage_rag_bedrock_sync.py --action verify "${SYNC_ARGS[@]}"
```

Exit 0 là action đạt; exit 1 là lỗi hoặc trạng thái Sync chưa chắc chắn. Các SHA gắn với source và trạng thái cụm, không tái sử dụng khi bất kỳ yếu tố nào thay đổi. Secret chỉ kiểm metadata và tính hiện diện trong Pod; không in token, không kiểm quyền model. Ledger là dự toán cho một ứng dụng, không bảo đảm trần chi phí tài khoản AWS.
