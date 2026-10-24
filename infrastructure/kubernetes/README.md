# Kubernetes tự quản lý trên ba EC2

**Owner:** Lân; Phúc review cluster/GitOps/recovery. Theo [checklist INF/K8S](../../docs/evidence/README.md), người vận hành đã chạy Ansible preflight đạt trên ba EC2 mới ngày 23/10. Terraform quản lý AWS, Ansible từ Ubuntu WSL cấu hình OS/runtime/bootstrap, Argo CD nhận workload sau handoff.

**Cập nhật 23/10:** A và run đầu D1 có log đạt từ người vận hành; D1 đã tạo/kiểm một control plane, chờ rerun trước khi sang CNI/join. B/C2 chạy lại changed=0 và containerd 2.3.6 trước đó là người vận hành báo; chưa có recap đầy đủ B/C1/C2. Trạng thái/bằng chứng tập trung tại checklist; mục 5–9 là hướng dẫn vận hành, chưa nghiệm thu toàn cluster. Đọc [thiết kế Ansible](../../docs/engineering/infrastucture/ansible-bootstrap.md), [baseline](../../docs/engineering/infrastucture/kubernetes-on-ec2.md) và [ba môi trường](../../docs/architecture/environments.md) trước khi cài.

Hướng dẫn probe trước đây ở scripts/README đã gộp vào đây:

**Owner:** Lân + Phúc; Vân review automation. **Ngày:** 21/10/2026.

Entrypoint hiện có: [linux/check-node-prerequisites.sh](scripts/linux/check-node-prerequisites.sh). Đây là script Bash chạy **trong Ubuntu trên từng EC2**, cùng một file cho control plane và hai worker. Terraform tiếp tục quản lý AWS; script này chỉ kiểm tra OS/network, chưa cài runtime/Kubernetes/CNI.

Đã chọn [Ansible từ WSL](../../docs/engineering/infrastucture/ansible-bootstrap.md) cho các bước cấu hình tiếp theo; preflight kết nối đã có, roles cấu hình chưa có. Bash probe giữ vai trò kiểm chỉ đọc độc lập; không mở thêm bộ cài OS bằng Bash song song.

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
| `requirements-controller.txt` | Pin `ansible-core==2.21.5`; chưa lock mọi dependency bắc cầu, chưa cần collections riêng |
| `ansible.cfg` | Inventory mặc định, Python, timeout; giữ xác minh SSH host key |
| `scripts/setup-controller.sh` | Cài core vào venv ngoài repo, tùy chọn sao chép key vào Linux và tạo mẫu inventory nếu thiếu; không gọi AWS/SSH |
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

Nếu cần agent trong phiên WSL mới, chạy hai lệnh dưới rồi nhập passphrase tại terminal. `ssh-agent` cung cấp agent cho phiên; `ssh-add` nạp key cho các lần SSH của Ansible sau đó:

```bash
eval "$(ssh-agent -s)"
ssh-add "$HOME/.ssh/nt548-g5-k8s-2026"
```

### 5.5. Bước 4 — chạy preflight từ WSL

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
| Permission denied | Kiểm user `ubuntu`, đúng key đã đăng ký với EC2 và ssh-agent nếu key có passphrase |
| Ping đạt nhưng sudo lỗi | Kiểm quyền sudo của image/user; không bỏ task hoặc lưu mật khẩu trong inventory |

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
