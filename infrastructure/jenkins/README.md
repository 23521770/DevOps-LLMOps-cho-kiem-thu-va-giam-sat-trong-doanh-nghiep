# Jenkins cho đồ án NT548

**Owner:** Vân (CI), Lân (EC2/agent), Phúc (GitOps/controller), Kiệt (cost/backup). [Cấu trúc source và thiết kế gates](../../docs/engineering/devsecops/ci-cd-design.md#jenkins-source-layout) là nguồn kiến trúc; README này chỉ hướng dẫn vận hành. [Checklist](../../docs/evidence/README.md) là nguồn nghiệm thu. Jenkins chạy **CI**, Argo CD tiếp tục chạy **CD**. Không dùng GitHub Actions security/evaluation/deploy còn `echo` làm bằng chứng.

```text
GitHub PR/main → Jenkins controller (Kubernetes worker-2, PVC local 8 GiB)
                              │ lên lịch job, không chạy build (0 executor)
                              └─ HTTPS WebSocket → EC2 ci-linux-1 (4 GiB, 1 executor)
GitOps đã review → Argo CD → rag-dev/staging/production
```

Controller chart Jenkins 5.9.45 / core 2.568.1-jdk21 trong [Application](../../gitops/bootstrap/jenkins-application.yaml). [values](../../gitops/platform/jenkins/values.yaml) giữ JCasC: admin đăng nhập, 0/1 executor, node inbound và job `ci-agent-smoke`. [PV/PVC](../../gitops/platform/jenkins/storage/kustomization.yaml) giữ `/var/jenkins_home` trên **worker-2**. Secret admin và JKS được tạo bởi Ansible trên cluster, **không có trong Git**. HTTPS NodePort `32080` chỉ nhận từ SG CI agent hoặc lưu lượng nội bộ ba node. Không mở Jenkins ra Internet, không mở agent TCP 50000. Agent chưa có IAM role/ECR publish; `ci-agent-smoke` chỉ kiểm toolchain.

Frontend dùng Node.js 22.23.4/npm 10.9.9 từ archive Node.js chính thức, pin SHA-256 trong playbook. Toolchain nằm dưới `/opt/jenkins/tools`, do root sở hữu; job Jenkins chỉ được chạy, không được thay binary. Root `Jenkinsfile` chạy `npm ci`, lint, contract test, typecheck, production build và audit dependency; BuildKit rootless và Trivy trên agent build/quét image frontend. Jenkins chưa push image hay deploy; bước publish ECR cần thiết kế quyền và Plan/Apply/Verify riêng.

Stage Secret scan trong `Jenkinsfile` cần Gitleaks 8.24.2 trên máy `ci-linux-1`. Playbook [10-agent.yml](ansible/playbooks/10-agent.yml) cài release đã pin checksum bằng [installer chung](../../scripts/quality/install-gitleaks.py) vào `/opt/jenkins/tools/gitleaks-8.24.2` do root sở hữu, thêm thư mục này vào PATH của systemd service và kiểm version cùng quyền file khi Verify. Job Jenkins chỉ được chạy scanner, không được sửa nó. Apply chạy lại giữ bản cài đúng; nếu version sai thì dừng. Cần chạy Plan → Apply → Verify trên **đúng CI agent** sau khi rule SSH /32 được Terraform cập nhật theo [hướng dẫn CI](../terraform/enviroment/ci/README.md#đổi-ip-ssh-quản-trị-sau-khi-mạng-laptop-thay-đổi). Sau đó đợi node Jenkins Online rồi chạy lại `ci-root-tests`; thiếu scanner trả exit 2 là lỗi toolchain, chưa phải phát hiện secret.

## 1. Chuẩn bị EC2 CI

Từ PowerShell ở gốc repo, xem [Terraform CI](../terraform/enviroment/ci/README.md). `backend.hcl`/`terraform.tfvars` local đã được chuẩn bị trên máy tác giả ngày 28/10; kiểm lại account, bucket và IP trước Plan. Lần đầu AWS Free plan từ chối `t3.medium` sau khi tạo SG + ba rule. Plan khôi phục chỉ tạo EC2 `c7i-flex.large`; người vận hành đã Apply, `ci verify` đạt no-change, `ci status` thấy máy running và `ci outputs` có địa chỉ. SSH từ WSL đã trả hostname `ip-10-50-0-66` sau khi xác nhận fingerprint với AWS console output. Sau này nếu sửa Terraform, chạy `ci plan` với plan mới, đọc diff rồi chủ động Apply. EC2 running tiêu credit; nghiệm thu agent và job smoke được ghi tại [checklist](../../docs/evidence/README.md). Mỗi action trả 0 khi đạt, 1 khi guard/lệnh lỗi. Không dùng `-target`, `destroy`, `force`.

## 2. Chuẩn bị storage và Secret trên cluster

Trước hết bật ba EC2 Kubernetes; cập nhật inventory K8s và `ssh-agent` theo [README Kubernetes](../kubernetes/README.md#5-ansible-cụm-a-controller-inventory-và-kết-nối). Trong **WSL Ubuntu** ở gốc repo:

```bash
source "$HOME/.local/share/nt548/ansible-venv/bin/activate"
export ANSIBLE_CONFIG="$PWD/infrastructure/kubernetes/ansible/ansible.cfg"
ansible-playbook infrastructure/kubernetes/ansible/playbooks/70-prepare-jenkins-controller.yml --syntax-check
ansible-playbook infrastructure/kubernetes/ansible/playbooks/70-prepare-jenkins-controller.yml
```

Plan đọc đúng node `worker-2`, private IP `10.50.0.15`, thư mục và Secret; không tạo gì. **Apply riêng** rồi Verify:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/70-prepare-jenkins-controller.yml -e jenkins_prepare_action=apply
ansible-playbook infrastructure/kubernetes/ansible/playbooks/70-prepare-jenkins-controller.yml -e jenkins_prepare_action=verify
```

Apply tạo `/var/lib/nt548/jenkins-home` (UID 1000) trên worker-2; tạo namespace `jenkins`; sinh admin password và JKS TLS self-signed trên control-plane, tạo hai Kubernetes Secret, rồi lưu **public cert** `~/.local/share/nt548/jenkins/cert.pem` và password admin `~/.local/share/nt548/jenkins/admin-password` trong WSL ngoài repo (file password mode 0600). Chạy lại Apply giữ password/JKS, không xoay ngoài ý muốn. Nếu worker-2 đổi private IP hoặc bị thay EC2, playbook dừng: PV, Jenkins URL và TLS phải được sửa/khôi phục cùng nhau. Local PV 8 GiB là capacity claim, **không** tạo ổ EBS mới; dữ liệu nằm trên root EBS worker-2 và mất nếu worker bị terminate. Bắt buộc backup/restore trước khi coi CI-03 hoàn tất.

## 3. Đưa source lên main rồi bootstrap Argo CD

Argo CD chỉ đọc `main`: người vận hành review và đưa các file `gitops/platform/jenkins/**`, `gitops/bootstrap/jenkins-*.yaml` lên main trước khi Apply bootstrap. Đừng sync khi source còn ở nhánh local. Trong WSL:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/71-bootstrap-jenkins-application.yml --syntax-check
ansible-playbook infrastructure/kubernetes/ansible/playbooks/71-bootstrap-jenkins-application.yml
ansible-playbook infrastructure/kubernetes/ansible/playbooks/71-bootstrap-jenkins-application.yml -e jenkins_bootstrap_action=apply
ansible-playbook infrastructure/kubernetes/ansible/playbooks/71-bootstrap-jenkins-application.yml -e jenkins_bootstrap_action=verify
```

Plan in diff AppProject/Application; Apply chỉ khai báo hai object, **chưa sync Jenkins**. Trong Argo CD, mở `platform-jenkins`, xem diff (PV/PVC, ServiceAccount, ConfigMap, Service, StatefulSet) rồi Sync thủ công, **không Prune/Force/Replace**. Chờ `Synced/Healthy`; trên control plane kiểm `kubectl -n jenkins get pvc,pod,svc`, `kubectl -n jenkins rollout status statefulset/nt548-jenkins --timeout=10m` và PV `Bound`. Nếu Pod Pending, xem `kubectl -n jenkins describe pod` để phân biệt PV/taint/resource. Helm render offline thành công **không** chứng minh cluster đã sync.

## 4. Đăng nhập Jenkins và nối agent

Trên WSL, mở SSH tunnel từ laptop qua control plane; giữ terminal này mở:

```bash
ssh -N -L 8444:10.50.0.15:32080 -i "$HOME/.ssh/nt548-g5-k8s-2026" ubuntu@13.212.213.162
```

Mở `https://localhost:8444/` trên browser, đối chiếu fingerprint chứng chỉ với `openssl x509 -in "$HOME/.local/share/nt548/jenkins/cert.pem" -noout -fingerprint -sha256`; self-signed nên browser cần tin cậy cert này theo quy trình lab. Username `admin`; password đọc **trên máy của bạn**, không gửi qua chat: `cat "$HOME/.local/share/nt548/jenkins/admin-password"`. Nếu public IP control plane đổi sau Stop/Start, lấy IP **live** từ bảng `ops.ps1 infra start` hoặc `Update-ClusterInventory.ps1`; Terraform output có thể còn snapshot cũ.

Vào **Manage Jenkins → Nodes → ci-linux-1** để thấy lệnh inbound agent; chỉ copy **secret 64 ký tự** vào prompt local, không gửi ai và không commit:

```bash
bash infrastructure/jenkins/scripts/save-agent-secret.sh
```

Từ `pwsh ... ops.ps1 ci outputs`, điền instance ID/private/public IP vào `infrastructure/jenkins/ansible/inventories/ci/hosts.yml` (copy từ `.example`, file thật bị ignore). Kiểm SSH fingerprint của EC2 mới, nạp key bằng `ssh-add` như ba node K8s. Trong **cùng WSL**:

```bash
export ANSIBLE_CONFIG="$PWD/infrastructure/jenkins/ansible/ansible.cfg"
ansible-playbook infrastructure/jenkins/ansible/playbooks/10-agent.yml --syntax-check
ansible-playbook infrastructure/jenkins/ansible/playbooks/10-agent.yml
ansible-playbook infrastructure/jenkins/ansible/playbooks/10-agent.yml -e jenkins_agent_action=apply
ansible-playbook infrastructure/jenkins/ansible/playbooks/10-agent.yml -e jenkins_agent_action=verify
```

Plan không cài. Apply cài Java 21/Git/Python và Gitleaks 8.24.2, tạo user `jenkins` không sudo, copy cert/agent secret ngoài Git, tải `agent.jar` **từ controller thật** qua TLS và bật systemd. Verify kiểm version scanner, service và HTTPS từ EC2; cuối cùng UI **Nodes → ci-linux-1 phải Online**. Chạy job `ci-agent-smoke` bằng nút **Build Now**; console phải hiện UID `jenkins`, Java/Git/Python versions và `SUCCESS`. Cả job và Terraform Plan không tự chứng minh test RAG, security scan hoặc deploy.

Nếu Playbook lỗi sau khi đã chạy một phần, sửa đúng nguyên nhân rồi chạy lại Plan/Apply; tasks không thay password/JKS khi file đã có. Nếu Secret hoặc PVC thuộc owner khác, dừng và đối chiếu, không xóa/force. Khi cần đổi cert, node IP hoặc thay EC2, xem lại luồng từ bước 2, không tự xóa Secret/PV.

Nếu task `Cài runtime tối thiểu cho agent` báo APT `File has unexpected size ... Mirror sync in progress?`, mirror Ubuntu đang phục vụ chỉ mục chưa đồng bộ với Release file. Khi `PLAY RECAP` còn `changed=0`, chưa có package hoặc cấu hình agent nào được cài. Đợi mirror đồng bộ rồi chạy lại **cùng lệnh Apply**; Ansible sẽ kiểm lại đầu vào và tiếp tục. Không bỏ xác minh hash APT, không chạy Verify trước khi Apply đạt. Nếu lỗi vẫn lặp lại, kiểm mirror và nguồn APT trên EC2 rồi sửa qua playbook, không tự sửa tay trên máy.

### Jenkins Pod kẹt ở init sau khi bật lại EC2

Nếu SSH tunnel vào control plane thành công nhưng `10.50.0.15:32080` báo `Connection refused`, kiểm Pod, PVC và EndpointSlice trên control plane trước. Trường hợp 30/10: `worker-2` Ready, PVC `Bound`, nhưng Pod `nt548-jenkins-0` có init container `CrashLoopBackOff` và Service không có endpoint Ready. Log `kubectl -n jenkins logs nt548-jenkins-0 -c init --previous` dừng ở `cp: overwrite ...?`: Helm chart 5.9.45 chạy `yes n | cp -i` vào thư mục plugin tạm còn dữ liệu sau Stop/Start. Khi từ chối ghi đè, `cp` trả exit 1 và script `set -e` làm init thất bại. Cảnh báo API `Endpoints` deprecated không liên quan lỗi này.

`gitops/platform/jenkins/values.yaml` đặt `controller.initializeOnce: true`: sau một lần init thành công, chart ghi file `/var/jenkins_home/initialization-completed` trên PVC và bỏ qua việc tải/copy plugin ở các lần khởi động sau. **Đã triển khai qua PR #13 ngày 30/10**: Argo CD Sync, rollout và thử tạo lại Pod đều đạt; init log xác nhận đã bỏ qua bước khởi tạo. Khi thay đổi cấu hình lần sau, vẫn phải review, đưa lên `main` và Sync Application `platform-jenkins`. Chart tính lại `checksum/config` trong Pod template nên Sync sẽ tạo Pod theo cấu hình mới; đợi StatefulSet rollout, rồi xác minh Pod `1/1 Running`, PVC `Bound`, EndpointSlice `ready=true`, file marker có thật và Jenkins/agent qua tunnel. Có thể kiểm marker bằng `kubectl -n jenkins exec nt548-jenkins-0 -c jenkins -- test -f /var/jenkins_home/initialization-completed`; exit `0` nghĩa là marker tồn tại. Nếu Pod cũ kẹt trước khi source được Sync, một lần tạo lại **chỉ Pod** dưới StatefulSet có thể khôi phục vì plugin staging là `emptyDir`; không xóa PVC/PV hoặc Secret. Sau khi bật `initializeOnce`, thay plugin/JCasC không tự áp dụng ở lần restart: cần quy trình cập nhật được review, có backup Jenkins home trước khi thay marker hay nâng phiên bản.

### Kiểm bản sao lưu Jenkins home trên laptop

Ngày 30/10, bản sao lưu Jenkins home được lấy từ `worker-2` ra **WSL ngoài Git**, tách `secrets/master.key` khỏi archive và mã hóa riêng. Hai Kubernetes Secret `nt548-jenkins-admin`/`nt548-jenkins-tls` cũng được lưu trong một file GPG khác. Không đưa archive, khóa hoặc Secret vào Git. Dùng [script kiểm restore](scripts/test-home-restore.sh) trong **Ubuntu WSL**; Docker Desktop cần bật **Resources → WSL integration → Ubuntu**. Nếu image chưa có, chạy `docker pull jenkins/jenkins:2.568.1-jdk21` trước. Thay timestamp khi tạo bản sao lưu mới:

```bash
bash infrastructure/jenkins/scripts/test-home-restore.sh --action plan \
  --archive "$HOME/.local/share/nt548/jenkins-backups/jenkins-home-20261030T074402Z.tar.gz.gpg" \
  --master-key "$HOME/.local/share/nt548/jenkins-recovery-keys/master-key-20261030T074402Z.gpg"
bash infrastructure/jenkins/scripts/test-home-restore.sh --action verify \
  --archive "$HOME/.local/share/nt548/jenkins-backups/jenkins-home-20261030T074402Z.tar.gz.gpg" \
  --master-key "$HOME/.local/share/nt548/jenkins-recovery-keys/master-key-20261030T074402Z.gpg"
```

`plan` chỉ kiểm đầu vào/image/Docker. `verify` giải mã vào thư mục tạm riêng, chạy đúng Jenkins 2.568.1 với **không có mạng, không mở cổng**, kiểm log khởi động, `/login` và job smoke, rồi dừng container và xóa bản rõ tạm kể cả khi lỗi. Script hỏi **một passphrase trong terminal WSL**, ký tự gõ không hiện; không gửi qua chat. Exit `0` là local restore check đạt; khác `0` là chưa đạt, sửa nguyên nhân rồi chạy lại. Đây là phép thử dữ liệu Jenkins home trên laptop; chưa khôi phục PVC trên EC2 thay thế, chưa apply hai Kubernetes Secret hay kiểm agent sau thảm họa. Việc sao lưu định kỳ và thử phục hồi trọn cluster vẫn thuộc CI-03.

### Tạo bản sao lưu Jenkins mới từ hai node

Chạy trên **Ubuntu WSL**, trong thư mục gốc repo, sau khi ba máy Kubernetes đã bật và đã xác minh SSH host key cho **IP public hiện tại**. Lấy IP live từ `ops.ps1 infra start/status`, không lấy IP cũ trong Terraform output. Nạp key EC2 vào `ssh-agent` trong cùng phiên WSL; script dùng `BatchMode=yes` và `StrictHostKeyChecking=yes`, nên sẽ dừng nếu key chưa mở hoặc IP/host key chưa được tin. CI agent EC2 thứ tư không cần bật để sao lưu controller.

Thay hai IP ở ví dụ bằng IP live của `control-plane` và `worker-2`. Giữ Jenkins không chạy build khi sao lưu; tar đang chạy trên Jenkins online nên đây **chưa phải snapshot nguyên tử** nếu cấu hình/job đang được ghi đồng thời.

```bash
control_ip=IP_PUBLIC_CONTROL_PLANE
worker_ip=IP_PUBLIC_WORKER_2
bash infrastructure/jenkins/scripts/backup-jenkins.sh --action plan \
  --control-ip "$control_ip" --worker-ip "$worker_ip"
bash infrastructure/jenkins/scripts/backup-jenkins.sh --action create \
  --control-ip "$control_ip" --worker-ip "$worker_ip"
```

`plan` chỉ đọc: kiểm IPv4, quyền private key, SSH host key, đúng hostname/private IP và khả năng đọc Jenkins home/hai Secret. `create` lặp lại preflight, đưa stream Jenkins home thẳng vào GPG, mã hóa `master.key` riêng và mã hóa hai Kubernetes Secret vào file thứ ba. Không có bản rõ trung gian hoặc mật khẩu GPG trong Git/CLI. Script hỏi **một passphrase trong terminal WSL**, ẩn ký tự khi gõ; nhập xong bấm Enter. Cả ba file dùng passphrase này. Mỗi lần tạo thư mục có timestamp riêng dưới `~/.local/share/nt548/jenkins-backups/`; lệnh không ghi đè backup cũ. Nếu lỗi, thư mục chưa hoàn chỉnh không có `SHA256SUMS`; không dùng nó để restore.

Nếu IP public thay đổi nhưng đã có host key tin cậy cho cùng EC2, có thể truyền **cùng lúc** `--known-hosts`, `--control-host-alias` và `--worker-host-alias` cho cả Plan và Create. Hai alias phải khác nhau và có sẵn trong file known-hosts đã đối chiếu; SSH vẫn kiểm chữ ký host key, script không tự tin host key mới hay sửa known-hosts. Đường dẫn known-hosts phải tuyệt đối, không có khoảng trắng, `%`, dấu nháy hoặc gạch chéo ngược. Ví dụ dùng các biến do người vận hành đã xác minh:

```bash
bash infrastructure/jenkins/scripts/backup-jenkins.sh --action plan \
  --control-ip "$control_ip" --worker-ip "$worker_ip" \
  --known-hosts "$known_hosts" \
  --control-host-alias "$control_host_alias" --worker-host-alias "$worker_host_alias"
```

Chỉ chạy `create` riêng sau khi Plan đạt và dùng đúng các input đã kiểm; `verify` không nhận các tham số SSH này. Nếu host key thay đổi, dừng để xác minh danh tính máy thay vì thêm key chưa kiểm hoặc tắt kiểm tra SSH.

Lấy đường dẫn thư mục vừa được `create` in ra, rồi kiểm **riêng**:

```bash
backup_dir=/home/phandinhphuc/.local/share/nt548/jenkins-backups/backup-YYYYMMDDTHHMMSSZ-XXXXXX
bash infrastructure/jenkins/scripts/backup-jenkins.sh --action verify --backup-dir "$backup_dir"
bash infrastructure/jenkins/scripts/test-home-restore.sh --action plan \
  --archive "$backup_dir/jenkins-home.tar.gz.gpg" --master-key "$backup_dir/master-key.gpg"
bash infrastructure/jenkins/scripts/test-home-restore.sh --action verify \
  --archive "$backup_dir/jenkins-home.tar.gz.gpg" --master-key "$backup_dir/master-key.gpg"
```

`backup-jenkins.sh verify` đối chiếu SHA-256, đọc lại archive qua GPG/tar, kiểm `master.key` tách riêng và JSON có đúng hai Secret; **không** khởi động Jenkins. `test-home-restore.sh verify` mới chạy bản Jenkins clone cô lập mạng để kiểm ứng dụng khởi động. Exit `0` chỉ chứng minh bước được gọi đạt; full restore lên node/cluster thay thế và lịch sao lưu định kỳ vẫn cần nghiệm thu. Owner: Phúc; Kiệt review backup/cost. Nếu Jenkins đang có job hoặc các file thay đổi trong lúc tar, dừng job/đợi idle rồi tạo bản mới, không dùng thư mục backup lỗi.

Bài thử restore mặc định giới hạn container ở 2048 MiB. Máy thiếu RAM có thể chọn `--memory-mib 1024` (chỉ nhận số từ 1024 đến 2048) cho cả Plan và Verify. Giới hạn thấp giúp chặn container dùng quá nhiều RAM, nhưng Jenkins có thể không khởi động nếu thiếu bộ nhớ: khi đó kết quả **chưa kết luận được khả năng restore**, cần đối chiếu OOM/log và thử lại với tài nguyên phù hợp. Luôn kiểm RAM trống của máy trước khi Verify; con số giới hạn container không phải RAM đảm bảo còn lại cho hệ điều hành.

Để thử một bộ plugin trên bản clone, thêm đồng thời `--plugins-archive /duong-dan/candidate.tar` và `--plugins-sha256 <sha256-da-review>` vào cả Plan và Verify. Archive phải ở ngoài Git, có SHA-256 khớp và chỉ chứa các file `.jpi`. Mặc định tập tên phải giống plugin trong backup; nếu candidate cần thêm dependency thì khai báo đúng tên bằng `--additional-plugins name1,name2`, không cho mất plugin cũ. Script thay các gói trong bản rõ tạm, kiểm Jenkins khởi động và không có lỗi nạp plugin phổ biến trong log, sau đó dọn container và dữ liệu tạm. Đây là kiểm tra khởi động, không thay thế kiểm toàn bộ plugin đã active hay chạy job trên agent.

Để kiểm plugin runtime của bản clone, thêm `--plugins-lock` trỏ tới lock đã review và `--admin-password-file` trỏ tới file password admin ngoài Git, owner hiện tại và mode riêng tư. Script xác nhận container không mạng/cổng trước khi gửi thông tin đăng nhập qua stdin tới `curl`; đối chiếu tên, version, `enabled` và `active` qua API, không in password. Thêm `--clone-pipeline-smoke` để tạo một job giả trong home tạm, cấp một executor riêng có label chỉ cho clone và đợi Pipeline đó thành công. Bài thử **không dùng agent thật** và không kiểm checkout/ECR/Bedrock. Khi kết thúc, toàn bộ home clone, job giả và container bị dọn; Jenkins thật không đổi. Đây là kiểm thử chức năng cục bộ, không thay thế chạy job trên agent thật sau rollout.

### Chuẩn bị nâng plugin bảo mật

Ngày 11/12, controller dùng Jenkins `2.568.1`; `git`, `git-client` và `pipeline-input-step` thuộc phạm vi [cảnh báo 09/12](https://www.jenkins.io/security/advisory/2026-12-09/). Cần xét thêm `script-security` và `workflow-cps` theo [cảnh báo 25/11](https://www.jenkins.io/security/advisory/2026-11-25/), thay vì chỉ nâng dependency tối thiểu của Git. Cảnh báo chỉ xác định điều kiện và phiên bản có thể bị ảnh hưởng; không chứng minh đã bị khai thác.

Phân tích thử với bản sao plugin manager của chính image controller và `--no-download` đưa ra candidate v1 gồm 60 plugin, cùng 60 tên với inventory thực tế nhưng 21 phiên bản khác. Lần sau dùng thêm WAR từ image local: SHA-256 `58f24f3965fbef7708629fbe158d51bf138ffd577cadbc86b46367e8ad0beb83` trùng WAR đọc từ controller. Chạy lại trên agent với bản sao của 60 file plugin `.jpi` hiện có cũng đề xuất tải 21 phiên bản. Đã tải vào thư mục tạm trên agent, đọc manifest đối chiếu đủ 60 tên/phiên bản và lưu archive ngoài Git; Jenkins thật không thay đổi. Dữ liệu candidate ở `~/.local/share/nt548/jenkins-plugin-review/plugin-manager-war-installed-candidate.txt`. Đây chưa phải Plan thay đổi cuối cùng. Đối chiếu riêng từng advisory: cảnh báo tự động SECURITY-4429 của `configuration-as-code` chỉ ảnh hưởng các bản 2134–2147 trừ bản vá được nêu; runtime 2103 không thuộc khoảng đó.

Ngày 11/12 người vận hành đã thử restore local từ bản backup mã hóa: Jenkins khởi động, `/login` trả lời và job smoke có mặt trong container không mạng/cổng, giới hạn 1024 MiB. Đã kiểm không còn container restore hay dữ liệu tạm sau bài thử. Đây chưa phải diễn tập khôi phục cả node/cluster.

Cùng ngày, người vận hành báo bài thử clone với archive candidate SHA-256 `fcfa01ab4ce46435ed0339aada26310a5391cbad95280ea437a2b9eb2b2de7af` cũng khởi động và trả `/login`, thấy file job smoke; đã kiểm container và thư mục tạm được dọn. Bài thử chặn một số lỗi nạp plugin thường gặp trong log, nhưng chưa kiểm API từng plugin active hoặc chạy job với agent; không suy luận Jenkins thật đã được nâng.

Đã kiểm chỉ đọc 60 marker `*.jpi.version_from_image` trên worker: giá trị khớp 60 phiên bản plugin runtime tại thời điểm kiểm. Thử riêng `copy_reference_file` của image Jenkins trong container không mạng với bản sao 60 plugin, marker và candidate: cả 60 archive đích khớp SHA-256 candidate sau khi sao chép. Đây là thử cục bộ cơ chế entrypoint, chưa kiểm Helm/Argo rollout hay tình huống marker bị đổi; trước Apply phải kiểm lại trạng thái thực và thử cả đường triển khai hoàn chỉnh.

**Tái tạo archive từ lock:** [rebuild-plugin-bundle.py](scripts/rebuild-plugin-bundle.py) dùng danh sách tên, version và SHA-256 đã review để tải từng plugin từ nguồn Jenkins qua HTTPS; kiểm hash từng file, tạo tar có thứ tự và metadata cố định, chỉ xuất archive mới ngoài Git khi hash cuối khớp lock. `plan` không tải hoặc ghi archive; `build` tải và tạo file, không ghi đè file đã có, không push/deploy. Với plugin release, script thử kho artifact Jenkins rồi update site/mirror cố định khi lỗi mạng hoặc HTTP; checksum sai sẽ dừng ngay, không thử nguồn khác. Cần Python 3.11+, `curl`, HTTPS và CA phù hợp. Ví dụ thử v3 trong WSL:

```bash
root="$HOME/.local/share/nt548/jenkins-plugin-review"
script=infrastructure/jenkins/scripts/rebuild-plugin-bundle.py
python3 "$script" --action plan --lock "$root/plugins-v3-unmerged.lock.json" \
  --output "$root/candidate-v3-rebuilt.tar" --allow-experimental-incremental
python3 "$script" --action build --lock "$root/plugins-v3-unmerged.lock.json" \
  --output "$root/candidate-v3-rebuilt.tar" --allow-experimental-incremental
```

Nếu máy cần CA riêng, thêm `--ca-file /duong-dan/ca.pem` vào cả hai lệnh. Cờ `--allow-experimental-incremental` chỉ cho phép đúng tên/version/hash v3 từ PR upstream chưa merge; nó **không phải duyệt bảo mật hoặc cho phép deploy**. Không thêm cờ với bundle phát hành thông thường. Lock phải được review độc lập: checksum không chứng minh chữ ký, provenance của build hay độ an toàn của plugin. Jenkinsfile trong source có bước chạy fixture offline của script; chưa chạy job Jenkins trên commit chứa thay đổi này, và chưa nối bước tải/build bundle vào Jenkins. Sau khi gói được tạo, vẫn phải quét, kiểm đầu ra, review và lập Plan publish/rollout riêng.
**Thử image plugin tại local:** [lock](plugin-image/plugins.lock.json) pin base image, SHA-256 archive và từng plugin; [Dockerfile](plugin-image/Dockerfile) đóng gói vào image để init container chép tới `emptyDir`. Candidate v2 có 63 plugin (60 tên gốc và 3 dependency thêm); từ Ubuntu WSL có Docker, dùng archive candidate đã kiểm ở ngoài Git:

```bash
archive="$HOME/.local/share/nt548/jenkins-plugin-review/candidate-v2-plugin-archives.tar"
tag=nt548-jenkins-plugin-candidate:candidate-v2
python3 infrastructure/jenkins/scripts/build-plugin-image.py --action plan --archive "$archive" --image-tag "$tag"
python3 infrastructure/jenkins/scripts/build-plugin-image.py --action build --archive "$archive" --image-tag "$tag"
python3 infrastructure/jenkins/scripts/build-plugin-image.py --action verify --archive "$archive" --image-tag "$tag"
```

Plan kiểm tập file và hash, Docker và base image cục bộ; build chỉ tạo tag local, verify chạy init hai lần trong container không mạng, home chỉ đọc, kiểm hash từng file và chặn thiếu marker. Context tạm được dọn. Script không push/deploy; Docker vẫn có thể liên hệ registry để tra metadata base dù lệnh build dùng `--network none` cho các bước build. Archive candidate hiện do bước tải trên agent tạo và nằm ngoài Git: lock chưa tự tái tạo archive từ nguồn upstream, cần bổ sung luồng CI xác thực trước khi phát hành.

Lần quét image thử đầu dùng base Jenkins trả 15 CRITICAL/275 HIGH; bản init base BusyBox nhỏ hơn không có kết quả HIGH/CRITICAL khi scan image nhưng Trivy không nhận diện Java trong các `.jpi`. Quét riêng JAR dưới `WEB-INF/lib` bằng `scan-plugin-jars.py` với Trivy rootfs và DB đã tải, candidate v1 trả 5 CRITICAL/9 HIGH; nâng Jackson và Mina cho candidate v2 còn **1 HIGH** liên quan OWASP Java HTML Sanitizer trong `antisamy-markup-formatter`. Kết quả là finding cần đánh giá phạm vi và chính sách, chưa chứng minh khai thác hay cho phép phát hành. Quét này chưa bao phủ mọi class/dependency có thể có trong plugin; image controller Jenkins gốc cũng chưa được vá bởi việc đổi base init. Report ngoài Git tại `~/.local/share/nt548/jenkins-plugin-review/reports/`.

Với [CVE-2025-66021](https://github.com/advisories/GHSA-g9gq-3pfx-2gw2), ngày 11/12 đã chạy `check-sanitizer-policy.py` bằng binary plugin candidate và WAR trùng SHA controller trong container không mạng. Với **hai payload** từ advisory, `BasicPolicy` của plugin không cho chuỗi `<script` xuất hiện trong kết quả, còn policy đối chứng theo advisory có chuỗi đó. `check-markup-formatter.py` đọc giao diện cấu hình Jenkins qua SSH/TLS pin và xác nhận lựa chọn global là **Plain text**. Tuy vậy, kiểm manifest/binary candidate bằng `inspect-plugin-dependencies.py` cho thấy `configuration-as-code` phụ thuộc bắt buộc `prism-api`, plugin này phụ thuộc bắt buộc `antisamy-markup-formatter`, và class `prism.Sanitizer` tham chiếu formatter này; bytecode cho thấy nó tự tạo `RawHtmlMarkupFormatter`. Do vậy, Plain text không chứng minh thư viện không được dùng ở đường khác. Hai payload và tham chiếu tĩnh không chứng minh mọi tình huống khai thác; chưa tự miễn finding. Bản plugin `173.v680e3a_b_69ff3` trong candidate khớp SHA-256 [bản upstream](https://updates.jenkins.io/download/plugins/antisamy-markup-formatter/); chưa tìm thấy bản phát hành plugin mới hơn khi kiểm. Trước exception phải xác định luồng thực tế, rà soát bổ sung và được owner security duyệt theo chính sách.

**Thử nghiệm v3, chưa đủ điều kiện phát hành:** [PR upstream #186](https://github.com/jenkinsci/antisamy-markup-formatter-plugin/pull/186) còn mở, nâng thư viện sanitizer lên `20261110.1`. Build Jenkins Incrementals `197.v568337ccfe03` từ head `568337ccfe0300ce548483e6966b5ba768deae3d` có SHA-256 khớp metadata kho upstream; 17 check upstream báo thành công khi kiểm, nhưng PR chưa merge và build không phải release ổn định. Thay đúng một plugin trong bản sao candidate tạo archive SHA-256 `3788b70fe97495a26f2f9c9c5aef75e8b03e78506b8588e3faced83698850262`; plugin manager với WAR thật/bản sao plugin đề xuất không cần tải thêm. Quét 142 JAR nhận diện 156 package: 0 HIGH/CRITICAL theo DB ngày 11/12; thử hai payload advisory và một HTML hợp lệ trong container cô lập cho kết quả mong đợi. Image init v3 build/verify local đạt, chưa push; Trivy scan image không nhận diện target/language, nên **không dùng scan image rỗng làm bằng chứng không lỗ hổng**. Ngày 12/12, Verify clone v3 trả `CLONE_PLUGINS_VERIFIED`: 63 plugin active và Pipeline giả SUCCESS; container và dữ liệu tạm đã được dọn. Đối chiếu nguồn ngày 12/12: 45 checksum metadata từ kho Jenkins và 18 file tải qua Jenkins update site đều khớp SHA-256 lock; đây không phải chữ ký hoặc chứng thực CI. Chưa kiểm agent thật, review/approval cho mã PR chưa merge, CI provenance đầy đủ hay triển khai. Lock và archive v3 hiện chỉ ở `~/.local/share/nt548/jenkins-plugin-review/`, không thay lock v2 đã commit.

Kiểm `config.xml` live cùng ngày còn cho thấy authorization strategy là `FullControlOnceLoggedInAuthorizationStrategy`: [mọi tài khoản đăng nhập được cấp toàn quyền Jenkins](https://www.jenkins.io/doc/book/security/managing-security/). Đây là giới hạn của lab, không phải phân quyền theo vai trò; cần kiểm người có tài khoản và thiết kế phân quyền trước khi mở rộng người dùng hoặc cho PR không tin cậy chạy trên agent có quyền nhạy cảm. Không suy đoán danh sách người dùng từ kết quả này.

Đã render thử chart 5.9.45 với image minh họa `example.invalid`: chỉ StatefulSet đổi, init mới đứng trước init chart và mount Jenkins home chỉ đọc cùng `plugin-dir` emptyDir. Một thử nghiệm local khác đã copy candidate v2 từ init staging vào bản sao home cùng marker, đối chiếu 63/63 hash. Người vận hành báo Jenkins clone dùng candidate v2 khởi động, `/login` trả lời; kết quả `CLONE_PLUGINS_VERIFIED` cho biết 63 plugin đúng lock, enabled và active, Pipeline giả `SUCCESS` trên executor trong clone. Đã kiểm container và thư mục bản rõ tạm được dọn. Chưa chạy job với agent thật. Đây chưa là rollout thực; chưa khai báo image thật trong GitOps, push ECR hay kiểm rollback. Trước khi deploy phải giải quyết security gate, đưa image đã kiểm lên registry bằng quy trình review, pin digest, kiểm chart/marker live và lập Plan Argo; không dùng image minh họa trong cluster.

Trước khi nâng: đánh giá finding còn lại và thử chức năng candidate đầy đủ hơn; chuẩn bị cơ chế cập nhật tương thích `initializeOnce` qua Git/Argo và Plan tác động; sau Apply riêng phải Verify phiên bản runtime, controller, agent và job. Không xóa marker, ghi plugin trực tiếp hay tắt `initializeOnce` chỉ dựa trên candidate metadata.

## 5. Kiểm thử source trong root Jenkinsfile

`Jenkinsfile` ở gốc chạy lần lượt `Checkout` → `Secret scan` → `Root Python tests` → `RAG prototype tests` → `Frontend checks` trên label `ci-linux`. RAG stage cài [bộ dependency test](../../ci/requirements-prototype-tests.txt) rồi chạy `pytest` trên `llmops-model-eval-db-design/rag_prototype/tests`; đây là fixture/mock, không tải Torch/BKAI và không gọi Bedrock/OpenAI. Frontend stage cài đúng `package-lock.json`, sau đó lint, contract test, typecheck, build và audit dependency. Một lệnh trả mã khác 0 phải làm Jenkins job FAIL.

Hiện tại các source gate chạy trên mọi build để tránh path filter bỏ sót contract dùng chung hoặc build đầu tiên không có changelog. Chỉ thêm `changeset` sau khi đo thời gian CI và có test cho trường hợp PR đầu tiên. Chưa có Docker build, Trivy image scan, ECR publish hoặc GitOps promotion trong root pipeline này.

Ngày 31/10, [PR #15](https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep/pull/15) chứa hai file CI này đã squash merge vào `main` tại `ddb1a41`. Trên Ubuntu WSL venv sạch của branch PR, 20 root và 20 prototype tests qua. Jenkins `ci-rag-pr-15` #1 đạt trên PR; sau merge, `ci-root-tests` #3 đọc đúng `main` SHA `ddb1a41ead797907a6a986b7d257ac0762743ad6` trên `ci-linux-1`: cả hai stage đều `20 passed`, `SUCCESS`. CI-01 đạt theo checklist; test mock chưa chứng minh model RAG thật.

## 6. Kết thúc buổi và bàn giao nhóm

Drain/hủy job đang chạy, xem Nodes agent idle, rồi từ PowerShell: `pwsh -NoProfile -File .\ops.ps1 ci stop -WhatIf`, sau đó `ci stop`. Controller vẫn chạy nếu ba node K8s còn bật. Buổi sau bật ba node K8s trước, rồi `ci start` và `ci status`; lấy public IP CI **live** từ Status để cập nhật inventory CI. Cập nhật public IP K8s bằng `Update-ClusterInventory.ps1`, mở lại SSH tunnel tới control plane mới và kiểm Node Online. Jenkins agent gọi controller bằng private IP `10.50.0.15:32080` và systemd service đã enabled/Restart=always; Stop/Start **cùng EC2** giữ private IP nên thường tự kết nối lại khi controller sẵn sàng, không cần cài lại. Nếu node vẫn Offline, SSH/Ansible Verify và xem service log. **Không có tự tắt sau 4 giờ.**

| Người | Việc ngay sau smoke | Bằng chứng bàn giao | GitHub Issue |
|---|---|---|---|
| Vân | Jenkinsfile CI chạy root/prototype tests, report đúng SHA, job FAIL thật; đánh giá quyền PR/SCM | URL hai run PASS/FAIL, log/commit SHA, đối chiếu Actions Linux/Windows | [#8](https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep/issues/8) |
| Lân | IAM tối thiểu/builder và ECR scan sau khi review 3 HIGH pilot; quyền pull image của cluster | Plan quyền, digest ECR, scan triage, không đưa credential dài hạn vào job | [#9](https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep/issues/9) |
| Phú | Contract build/start/test/evaluator RAG và image/model/dataset dùng cho dev | Lệnh chạy local lặp được, schema/config rõ, test fixture và giới hạn 4 GiB | [#6](https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep/issues/6) |
| Phúc | Backup/restore Jenkins home + Secret, GitOps RAG dev Deployment/Service; rollout do Argo | Restore thử, Argo diff/sync/Healthy, Pod Ready, smoke API dev | [#7](https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep/issues/7) |
| Kiệt | Cost/headroom controller+agent, lịch Stop/Start, cảnh báo OOM/disk | Snapshot giá/credit mới có ngày, CPU/RAM/disk lúc chạy job | [#10](https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep/issues/10) |

## 7. Đo controller, worker-2 và agent trong một job

Collector [capture-resource-snapshot.sh](scripts/capture-resource-snapshot.sh) chạy trên Ubuntu WSL, chỉ đọc Kubernetes Metrics API và SSH; không gọi AWS, không sửa cluster. Cần `kubectl` với context đúng, SSH key đã nạp, public IP hiện tại và host keys đã xác minh. Lấy tên node worker-2 từ `kubectl get nodes -o wide`; không mặc định tên Kubernetes node trùng alias Ansible.

Artifact CSV mặc định nằm dưới `~/.local/share/nt548/jenkins/measurements/`; nếu chỉ định `--output`, đường dẫn vẫn phải ở ngoài Git. Mỗi sample ghi controller container CPU/RAM, worker-2 node CPU/RAM, restart/last termination reason, CPU/RAM host, root disk/inodes, Jenkins home disk/inodes và CI agent service restart count. Collector dùng SSH `BatchMode=yes` + `StrictHostKeyChecking=yes`; không gửi hoặc ghi credentials/IP vào Git. Jenkins queue count cần ghi riêng từ UI Nodes/Build Queue ở thời điểm idle, lúc job chạy và sau job. Host kernel OOM log cũng cần đối chiếu riêng nếu có restart.

Trước phép đo, xác nhận `ci-agent-smoke` vẫn PASS, agent Online và dùng một job có tải như `ci-root-tests` trên commit chứa Jenkinsfile đã sửa. `ci-agent-smoke` chỉ kiểm version toolchain, không được tính là job tải. Dùng IP public live; sau Stop/Start cập nhật inventory/known_hosts theo bước 6 trước khi collector SSH.

```bash
mkdir -p "$HOME/.local/share/nt548/jenkins/measurements"
nodes="$(kubectl get nodes -o wide)"
printf '%s\n' "$nodes"  # Ghi đúng NAME của worker-2 để truyền --worker2-node.

bash infrastructure/jenkins/scripts/capture-resource-snapshot.sh \
  --phase idle-before \
  --worker2-host IP_PUBLIC_WORKER_2 --worker2-node TEN_NODE_WORKER_2 \
  --agent-host IP_PUBLIC_CI_AGENT \
  --output "$HOME/.local/share/nt548/jenkins/measurements/idle-before.csv" \
  --samples 3 --interval 10
```

Sau đó mở collector với sampling trong terminal WSL, rồi bấm **Build Now** cho job tải đã chọn:

```bash
bash infrastructure/jenkins/scripts/capture-resource-snapshot.sh \
  --phase job-running \
  --worker2-host IP_PUBLIC_WORKER_2 --worker2-node TEN_NODE_WORKER_2 \
  --agent-host IP_PUBLIC_CI_AGENT \
  --output "$HOME/.local/share/nt548/jenkins/measurements/job-running.csv" \
  --samples 60 --interval 10
```

Khi job xong, capture `--phase idle-after` như lần idle-before. Ghi SHA/job URL, giờ bắt đầu-kết thúc, Build Queue count và kết quả/OOM/restart cạnh artifact ở nơi lưu evidence ngoài repo; tổng hợp median/peak và free disk/inode thấp nhất. Mỗi lần collector chạy tạo file mới, không ghi đè. Lỗi kubectl/SSH hoặc thiếu Metrics API trả exit khác 0, không tạo kết quả PASS.

Ngưỡng khởi đầu để **cảnh báo và điều tra**, chưa phải alert đã triển khai: disk hoặc Jenkins home dùng ≥80% (critical ≥90%); inode dùng ≥70% (critical ≥85%); worker-2 CPU >80% kéo dài 5 phút hoặc RAM >85%; controller >80% CPU/memory limit kéo dài 5 phút; queue tồn tại >5 phút; bất kỳ OOMKilled/restart mới nào cần review. So sánh resource theo từng sample, không chỉ peak đơn lẻ; sau job thật điều chỉnh ngưỡng theo baseline và phần trống cần giữ cho rollout/recovery. Chưa có bằng chứng hiện tại để kết luận headroom đủ/thiếu; **không tăng instance chỉ từ request/limit hoặc số đo idle**.

## 8. Dự toán cost và phân bổ controller

Dùng [calculator offline](../terraform/scripts/README.md) để nhập từng giá đã xác minh có ngày, giờ chạy dự kiến, ba máy Kubernetes, CI `c7i-flex.large`/gp3 40 GiB/public IPv4 và các khoản khác. Nó tách gp3 40 GiB CI khỏi ba root disk, IP-giờ Kubernetes khỏi CI, và xuất allocation controller theo request/limit trên worker-2 mà không cộng trùng EC2. `t3.medium` từng bị AWS từ chối; chỉ tính nó như scenario giả định, không ghi là máy đang chạy. Snapshot credit/account-plan/quota phải tự lấy từ AWS console/API có ngày và lưu riêng; calculator không truy cập account. Giá ví dụ là giả định, không dùng làm giá hiện thời.

Ngày 28/10, cả năm Issue đã gán theo tài khoản GitHub được đối chiếu trong repo private: Vân `23521770` (tên hiển thị `haiTrieuHackathon`), Lân `LanTran0901`, Phú `giaphu39`, Phúc `phandinhphuc1234`, Kiệt `Kietchickengang` (tên hiển thị `hero2kk5`). Tên hiển thị không phải lúc nào cũng là username để gán Issue.

GitHub Actions hiện có tiếp tục giữ required checks tới khi Jenkins có parity và đúng status SHA. Không dùng Jenkins để apply Kubernetes trực tiếp; phát hành đi qua PR GitOps → Argo CD.

## 9. Chuẩn bị builder và scanner trên agent Sydney

**Owner:** Phúc; Lân/Vân review. [Playbook 20](ansible/playbooks/20-image-tools.yml) quản lý riêng BuildKit rootless 0.35.0 và Trivy 0.76.2 trên `ci-linux-1` Sydney. Đây là bước chuẩn bị công cụ, chưa phải Jenkins stage build/scan/push. Trạng thái và bằng chứng chỉ lấy từ [checklist](../../docs/evidence/README.md), không suy ra từ source này.

Plan chỉ đọc cấu hình agent, AppArmor và các đường dẫn; kiểm account `685623625363`, region `ap-southeast-2`, instance `i-083a5ca8475996e20` qua IMDSv2, giữ token trong tác vụ `no_log`. Dùng inventory ngoài Git chứa IP public mới, host key đã xác minh và SSH key đã nạp trong WSL. Không tái sử dụng inventory của account cũ. Trên WSL, từ gốc checkout có source đã review:

```bash
export ANSIBLE_CONFIG="$PWD/infrastructure/jenkins/ansible/ansible.cfg"
ansible-playbook -i "$CI_INVENTORY" infrastructure/jenkins/ansible/playbooks/20-image-tools.yml -e ci_image_tools_action=plan
```

`CI_INVENTORY` là đường dẫn tuyệt đối tới inventory thật ngoài Git. Plan thành công có `WOULD_ENSURE`, `changed=0`; đọc lại cả recap và ghi log ngoài Git. Apply được yêu cầu riêng sau khi review source và Plan, kiểm agent idle và chạy lại Plan nếu code, máy hoặc cấu hình thay đổi. Playbook kiểm lại guard khi Apply, nhưng **không có receipt ràng buộc hash** với Plan trước; người vận hành phải đối chiếu cùng source và đầu vào.

```bash
ansible-playbook -i "$CI_INVENTORY" infrastructure/jenkins/ansible/playbooks/20-image-tools.yml -e ci_image_tools_action=apply
ansible-playbook -i "$CI_INVENTORY" infrastructure/jenkins/ansible/playbooks/20-image-tools.yml -e ci_image_tools_action=verify
```

Apply cài `uidmap`, `rootlesskit`, `slirp4netns` qua APT, archive BuildKit/Trivy pin checksum, user và service builder riêng; không thay service Jenkins, không tạo IAM hoặc đẩy ECR. Verify kiểm version, socket, worker và UID mapping thật; chưa chứng minh build Dockerfile hoặc quét image. Dừng khi checksum/host/ownership sai; khi Apply lỗi hoặc dở dang phải đối soát trước khi chạy lại, không force/xóa tùy tiện. BuildKit rootless giảm quyền nhưng Jenkins job được phép dùng socket vẫn có thể khởi chạy build; cần phân lập job không tin cậy với credential release. Cold build RAG cần đo RAM/disk/thời gian thực, chưa suy ra từ Plan. Không dùng AWS/model secrets trong build context.

Kiểm cục bộ trong WSL có venv Ansible: `python -m unittest discover -s infrastructure/jenkins/tests -p test_image_tools.py -v`. Fixture không cài tool thật hay gọi AWS. Nguồn release: [BuildKit 0.35.0](https://github.com/moby/buildkit/releases/tag/v0.35.0), [Trivy 0.76.2](https://github.com/aquasecurity/trivy/releases/tag/v0.76.2).

### 9.1. Smoke build và quét image thử

Sau Verify mục 9, [playbook 21](ansible/playbooks/21-smoke-image-tools.yml) kiểm đúng EC2 bằng IMDSv2, BusyBox static, service và quyền Jenkins tới BuildKit. Plan chỉ đọc; phải review và chạy riêng `run` khi agent idle. `CI_INVENTORY` vẫn là inventory đã xác minh, nằm ngoài Git:

```bash
ansible-playbook -i "$CI_INVENTORY" infrastructure/jenkins/ansible/playbooks/21-smoke-image-tools.yml -e ci_image_smoke_action=plan
ansible-playbook -i "$CI_INVENTORY" infrastructure/jenkins/ansible/playbooks/21-smoke-image-tools.yml -e ci_image_smoke_action=run
```

Run tạo Dockerfile `scratch` và một BusyBox static để kiểm lệnh `RUN`, xuất archive rồi quét đúng archive bằng Trivy; lần đầu có thể tải database lỗ hổng. Script giữ log/report trong `/var/lib/jenkins-agent/image-tool-smokes/`, dọn source tạm và không push image, không gọi model. Đối chiếu hash source/đầu vào với Plan và chạy lại Plan nếu thay đổi; playbook chưa tự ràng buộc receipt. Exit khác 0 cần đọc artifact an toàn, không tự chạy lại khi trạng thái chưa rõ.

Đây chỉ là thử builder và scanner. Image `scratch` không có package database nên kết quả sạch **không chứng minh khả năng phát hiện CVE** và không phải gate bảo mật cho RAG/frontend; cần quét image ứng dụng thực và chứng minh case bị chặn riêng. Fixture: `python -m unittest discover -s infrastructure/jenkins/tests -p test_image_smoke.py -v`.

### 9.2. Build và quét image frontend thật

**Owner:** Vân/Phúc; Phú review hành vi ứng dụng. Job `ci-root-tests` cần hoàn thành trên commit đã chọn, agent Online/idle, đúng inventory và công cụ mục 9. [Playbook 22](ansible/playbooks/22-build-scan-frontend.yml) chạy [runner](../../ci/build-scan-frontend.py) bằng user Jenkins. Runner dựng context từ blob Git **HEAD** đúng commit 40 ký tự, từ chối `.env`, dependency/build output được track, symlink/submodule và base image không pin digest. Không đọc working tree hoặc đóng gói credential. Plan chỉ đọc và yêu cầu tối thiểu 10 GiB disk trống.

```bash
export FRONTEND_COMMIT='<SHA_DAY_DU_DA_REVIEW>'
ansible-playbook -i "$CI_INVENTORY" infrastructure/jenkins/ansible/playbooks/22-build-scan-frontend.yml \
  -e ci_frontend_image_action=plan -e "ci_frontend_image_commit=$FRONTEND_COMMIT"
```

Plan đạt có status `PLAN`, `changed=0` và đúng SHA. Trước Run, đối chiếu lại source playbook/runner/vars, commit, agent idle và Plan; nếu thay đổi phải Plan lại. Playbook chưa tự ràng buộc receipt Plan vào Run. Chỉ sau khi review và chủ động duyệt:

```bash
ansible-playbook -i "$CI_INVENTORY" infrastructure/jenkins/ansible/playbooks/22-build-scan-frontend.yml \
  -e ci_frontend_image_action=run -e "ci_frontend_image_commit=$FRONTEND_COMMIT"
```

Run lấy Node/Nginx base đã pin và dependency từ registry, build archive bằng BuildKit, rồi Trivy quét chính archive. Báo cáo cần có inventory Alpine, ImageID khớp config và archive hash không đổi; lỗi scanner/scan rỗng là ERROR, finding HIGH/CRITICAL là FAIL. Runner lưu `trivy-db-version.json` ngay sau quét, kiểm timestamp scan và DB không cũ quá 72 giờ; metadata này không phải chữ ký hay bằng chứng bất biến chống agent bị xâm nhập. Artifact nằm trong `/var/lib/jenkins-agent/frontend-image-reviews/` và context tạm được dọn. Runner không push ECR, gọi Bedrock hoặc deploy; archive/config digest không phải registry manifest digest. Không coi PASS là chứng minh chất lượng app hay runtime Kubernetes. Job không tin cậy cần cách ly với credential release.

Fixture local: `python -m unittest discover -s ci/tests -p test_build_scan_frontend.py -v`. Kết quả thật, commit và giới hạn ghi tại [checklist](../../docs/evidence/README.md). Jenkins đã dùng runner này trong stage build/scan; cơ chế archive và retention artifact cần được hoàn thiện trước release tự động.

### 9.3. Stage frontend image trong Jenkinsfile

Source [Jenkinsfile](../../Jenkinsfile) bổ sung stage `Frontend image build and scan` sau Gitleaks và frontend checks: dùng đúng SHA checkout, gọi runner mục 9.2, scanner FAIL/ERROR làm build thất bại. Timeout stage 35 phút bao phủ giới hạn build 20 phút và scan 11 phút; timeout toàn pipeline hiện là 120 phút để bao gồm build RAG tùy chọn ở mục 9.10 và publication ở mục 9.9. Riêng stage này chỉ build/scan archive ở agent, chưa push ECR, cập nhật GitOps hay gọi model. Archive image và report Trivy nằm trên agent, **chưa được Jenkins archive**; metadata publication ở mục 9.9 được archive riêng. Cần cơ chế retention/bàn giao artifact trước release tự động.

ECR Sydney đang dùng chung một repository cho RAG, Qdrant và frontend. Quyền ECR cấp theo repository không tách biệt được riêng tag `frontend-*`; gắn IAM role push vào EC2 agent làm code có quyền truy cập metadata trên máy có thể dùng role. Chỉ đưa publish vào CI sau khi chọn ranh giới job tin cậy và review quyền, kiểm đúng image/digest, tag immutable và hành vi retry; không cấp profile/admin hay thêm secret vào pipeline chỉ để vượt bước. Với registry chung, quyền ghi đồng thời bao phủ repository chứa image các thành phần còn lại. Xem [AWS ECR actions](https://docs.aws.amazon.com/service-authorization/latest/reference/list_ecr.html) và [EC2 instance metadata credentials](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/instance-metadata-security-credentials.html).

Sau khi IAM Apply, kiểm role thật bằng [verify-ecr-identity.py](scripts/verify-ecr-identity.py) với user `jenkins` trên agent qua SSH từ Ubuntu WSL. Lấy IP agent live từ AWS, nạp SSH key và đối chiếu host key theo EC2; điền `CI_AGENT_IP`, `CI_HOSTKEY_ALIAS`, `CI_KNOWN_HOSTS` tương ứng vào shell. Ở gốc repo:

```bash
ssh -o BatchMode=yes -o StrictHostKeyChecking=yes \
  -o "HostKeyAlias=$CI_HOSTKEY_ALIAS" -o "UserKnownHostsFile=$CI_KNOWN_HOSTS" \
  -i "$HOME/.ssh/nt548-g5-k8s-2026" "ubuntu@$CI_AGENT_IP" \
  'sudo -n -u jenkins env -i HOME=/var/lib/jenkins-agent PATH=/usr/bin:/bin python3 -' \
  < infrastructure/jenkins/scripts/verify-ecr-identity.py
```

Script yêu cầu boto3 trên agent, chỉ nhận credential tạm từ EC2 role, kiểm account/role, gọi `DescribeRepositories` để đối chiếu đúng repository và `IMMUTABLE`, rồi mới gọi `DescribeImages` và lấy token ECR trong bộ nhớ. Chỉ in kết quả, không in token. `AGENT_ECR_READ_AUTH_OK` với `repository_immutability_verified=true` xác nhận đọc cấu hình/đăng nhập, **không xác nhận push thành công**, Jenkins job dùng được role hay quyền xóa bị từ chối thực tế. Thiếu quyền đọc hoặc cấu hình repository khác bản review thì dừng trước đăng nhập. Lỗi trả exit 1, chỉ in loại lỗi; đối chiếu network/IMDS/IAM trước khi chạy lại. Fixture: `python -m unittest discover -s infrastructure/jenkins/tests -p test_ecr_identity.py -v`.

### 9.4. Chuẩn bị Skopeo trên agent Sydney

**Owner:** Vân/Lân; Phúc review. [Playbook 23](ansible/playbooks/23-skopeo.yml) và [guard APT](scripts/check-skopeo-apt.py) chỉ quản lý tool, không push image. Plan xác minh SSH/IMDSv2, bảo vệ Jenkins, package hiện có và mô phỏng APT; chỉ chấp nhận Skopeo `1.13.3+ds1-2ubuntu0.24.04.3` cùng ba dependency/phiên bản đã đối chiếu, không upgrade/remove. Metadata SHA-256 được pin từ index APT của agent; APT vẫn phải xác thực repository/gói khi cài. Bản pin không tự cập nhật bảo mật: cần review nâng cấp và cập nhật guard khi Ubuntu thay version.

Trong Ubuntu WSL, tại checkout có source đã review và inventory ngoài Git (`CI_INVENTORY`), SSH agent/host key đã kiểm:

```bash
ansible-playbook -i "$CI_INVENTORY" infrastructure/jenkins/ansible/playbooks/23-skopeo.yml -e ci_skopeo_action=plan
```

Đọc danh sách package, bảo đảm `changed=0`, lưu `playbook_sha256` và `guard_sha256` từ Plan. Kiểm Jenkins agent Online, không có job đang chạy; nếu source, package index, host hoặc trạng thái đổi thì Plan lại. Apply do người vận hành chủ động chạy sau review; dùng đúng hai hash Plan, không tự thay bằng hash của source chưa review:

```bash
ansible-playbook -i "$CI_INVENTORY" infrastructure/jenkins/ansible/playbooks/23-skopeo.yml \
  -e ci_skopeo_action=apply -e "ci_skopeo_expected_playbook_sha256=$PLAYBOOK_SHA" \
  -e "ci_skopeo_expected_guard_sha256=$GUARD_SHA"
ansible-playbook -i "$CI_INVENTORY" infrastructure/jenkins/ansible/playbooks/23-skopeo.yml \
  -e ci_skopeo_action=verify -e "ci_skopeo_expected_playbook_sha256=$PLAYBOOK_SHA" \
  -e "ci_skopeo_expected_guard_sha256=$GUARD_SHA"
```

Apply cài gói và dependency qua APT rồi `hold` Skopeo; Verify kiểm package version, hold và thực thi binary bằng user Jenkins. Playbook kiểm lại metadata/mô phỏng và SHA khi Apply, nhưng không khóa độc quyền index APT giữa mô phỏng và cài; nếu thay đổi/lỗi cần đối soát, không force. Verify chưa thử registry, copy/push, Jenkins stage hoặc deploy. Nếu cần update, review version, checksum và dependency mới rồi Plan lại.

Fixture: `python -m unittest discover -s infrastructure/jenkins/tests -p 'test_skopeo_*.py' -v` trong venv Ansible. Tham khảo [gói Ubuntu](https://packages.ubuntu.com/en/noble/skopeo) và [Skopeo copy](https://github.com/containers/skopeo/blob/main/docs/skopeo-copy.1.md).

### 9.5. Đối chiếu artifact frontend trước publish

**Owner:** Phúc/Vân. [Bộ kiểm artifact](../../ci/verify-frontend-candidate.py) chạy chỉ đọc trên agent, với user có quyền đọc thư mục kết quả. Lệnh nhận đường dẫn run và commit đầy đủ từ kết quả build đã xác minh:

```bash
python3 ci/verify-frontend-candidate.py --run-dir /var/lib/jenkins-agent/frontend-image-reviews/run-EXAMPLE --expected-commit COMMIT_SHA_40_KY_TU
```

Script đối chiếu summary PASS, archive và config; xác minh hash từng blob, diff ID sau giải nén và báo cáo Trivy/DB trong hạn 72 giờ. Kết quả có hash archive, report, summary và DB để dùng làm đầu vào review tiếp theo; exit khác 0 thì dừng. Chạy lại sau khi artifact, source hoặc báo cáo thay đổi. Fixture: `python3 -m unittest discover -s ci/tests -p test_verify_frontend_candidate.py -v`.

Đây là kiểm nội dung, **chưa tự xác thực Jenkins job thành công hay commit thuộc main đáng tin cậy**, chưa chứng minh provenance khi agent hoặc các file bị xâm nhập, chưa kiểm ECR, push, chạy trong pipeline hay deploy. Phải xác minh job/source riêng và ràng buộc lại hash trước mọi thao tác phát hành.

### 9.6. Plan chỉ đọc frontend lên ECR

**Owner:** Phúc/Vân. [Script Plan](../../ci/plan-frontend-ecr.py) dùng user Jenkins trên agent, boto3 và EC2 instance role `nt548-g5-ci-ecr-push`. Script chỉ đọc Git, artifact, STS, ECR `DescribeRepositories` và `DescribeImages`; không lấy token ECR, ghi registry hoặc deploy. Quyền đọc repository phải được Terraform Apply/Verify trước, nếu không Plan dừng. Trước khi chạy, người vận hành đối chiếu main từ GitHub bằng kênh tin cậy, xác nhận job Jenkins thành công và có checkout root sạch của đúng commit main đã chọn. Thư mục artifact phải là kết quả đã review.

```bash
python3 ci/plan-frontend-ecr.py --repo /DUONG_DAN_CHECKOUT   --run-dir /var/lib/jenkins-agent/frontend-image-reviews/run-EXAMPLE   --candidate-commit COMMIT_IMAGE_40_KY_TU --main-commit COMMIT_MAIN_40_KY_TU
```

Plan yêu cầu checkout HEAD và `origin/main` **local** bằng main được truyền; commit image là tổ tiên main và cây `frontend/` giống nhau. Sau đó gọi verifier 9.5, kiểm role/account, repository immutable và cho biết tag `frontend-<12 ký tự commit image>` đã tồn tại chưa. Exit khác 0 thì đối soát và chạy lại; nếu tag đã tồn tại, không ghi đè, phải kiểm digest độc lập.

Lưu ý: main local có thể cũ; script không kết nối GitHub để kiểm độ mới, không tự xác nhận Jenkins job và không chứng minh provenance khi agent bị xâm nhập. `pushed=false` trong kết quả là xác nhận **chưa publish**, không phải Apply plan. Verify sau này cần kiểm registry manifest và liên hệ lại image đã quét. Fixture: `python3 -m unittest discover -s ci/tests -p test_plan_frontend_ecr.py -v`.

### 9.7. Chuẩn bị OCI để đối chiếu trước publish

**Owner:** Phúc/Vân. [Script chuẩn bị OCI](../../ci/prepare-frontend-oci.py) chạy bằng user Jenkins trên agent, không gọi AWS hay registry. Input là thư mục artifact đã build/scan; output root phải thuộc user chạy, quyền riêng và nằm ngoài repo:

```bash
python3 ci/prepare-frontend-oci.py   --run-dir /var/lib/jenkins-agent/frontend-image-reviews/run-EXAMPLE   --output-root /var/lib/jenkins-agent/frontend-image-reviews   --expected-commit COMMIT_SHA_40_KY_TU
```

Script chạy lại verifier 9.5, dùng Skopeo 1.13.3 chuyển archive Docker thành một OCI archive mới, kiểm hash các blob, diff ID sau giải nén và toàn bộ nội dung JSON config so với image đã scan. Nó kiểm lại hash nguồn/report sau chuyển đổi, ghi `image.oci.tar` và `proof.json` trong thư mục `oci-*` mới, quyền riêng. Khi lỗi, chỉ thư mục vừa tạo được dọn; không đụng artifact nguồn. Test: `python3 -m unittest discover -s ci/tests -p test_prepare_frontend_oci.py -v`.

Docker và OCI có thể serialize config khác nhau nên config digest có thể khác dù nội dung bằng nhau. OCI manifest digest và hash của file archive cũng là hai giá trị khác nhau; phải đối chiếu đúng loại. `FRONTEND_OCI_PREPARED` chưa xác thực Jenkins job/main, không chứng minh provenance nếu agent bị xâm nhập, chưa push ECR hay kiểm registry. Chạy lại kiểm scan còn hạn và toàn bộ hash ngay trước mọi bước publish; không coi receipt local là chữ ký. Candidate tạo thành công được giữ trên agent để review, cần quản lý dung lượng/lifecycle.

### 9.8. Plan/Apply/Verify publish frontend bằng OCI

**Owner:** Vân (CI), Lân (IAM); Phúc review/vận hành. [Runner](../../ci/publish-frontend-ecr.py) dùng Skopeo 1.13.3 và EC2 role trên agent Sydney; mục này là đường gọi trực tiếp, kết nối Jenkins trong source ở [mục 9.9](#99-publish-frontend-trong-job-jenkins). Chạy bằng user `jenkins`, từ root checkout Linux sạch của source đã merge, với `HEAD` và `origin/main` local cùng SHA main đã chọn. Với đường gọi trực tiếp, người vận hành phải đối chiếu riêng main GitHub mới nhất và build Jenkins SUCCESS của commit image trước khi duyệt Apply; runner không tự xác nhận hai điều đó hoặc chứng minh provenance khi agent bị xâm nhập.

Input gồm artifact mục 9.5, thư mục OCI mục 9.7, candidate commit và main commit đầy đủ. Thư mục OCI và parent receipt phải ngoài Git, thuộc user chạy, quyền 0700; OCI/receipt quyền 0600. Plan xác minh lại source/frontend tree, report/DB trong hạn 72 giờ, hash/config/layers, đúng EC2 role và repository immutable. Ví dụ sau cần thay SHA main và tên receipt theo lượt review:

```bash
python3 ci/publish-frontend-ecr.py --action plan --repo "$PWD" \
  --run-dir /var/lib/jenkins-agent/frontend-image-reviews/run-rmtuj2n1 \
  --oci-dir /var/lib/jenkins-agent/frontend-image-reviews/oci-0uc5kx89 \
  --candidate-commit 3143673bcdab448e4a68c56d251ca1ea891c59e9 \
  --main-commit COMMIT_MAIN_DA_DOI_CHIEU_40_KY_TU \
  --receipt /var/lib/jenkins-agent/frontend-image-reviews/publish-plan-EXAMPLE.json
```

Plan ghi receipt mới, không ghi đè file cũ; trả `plan_sha256`, tag `frontend-<12 ký tự candidate>` và OCI manifest digest. Exit 0 chưa có nghĩa image đã lên registry. Đọc Plan, đối chiếu job/main rồi mới chạy Apply riêng với đúng hash được trả; chỉ được push khi Plan trong hạn hai giờ và artifact còn đạt policy:

```bash
python3 ci/publish-frontend-ecr.py --action apply \
  --receipt /var/lib/jenkins-agent/frontend-image-reviews/publish-plan-EXAMPLE.json \
  --plan-sha SHA256_PLAN_DA_REVIEW_64_KY_TU
```

Apply kiểm lại toàn bộ binding, nhận ECR token vào file tạm 0600 trong thư mục 0700 ngoài Git, không đưa token vào argv/stdout. File tạm được dọn cả khi copy lỗi/timeout. Skopeo dùng `--preserve-digests`; runner không tắt TLS, đổi tag, xóa image hoặc tự rollback. [Skopeo 1.13.3](https://github.com/containers/skopeo/blob/v1.13.3/docs/skopeo-copy.1.md) mô tả cơ chế giữ digest và auth file.

Sau copy, runner kiểm tag và đọc manifest từ ECR **theo digest**, đối chiếu hash byte với OCI đã review; đọc theo digest tránh chuyển đổi định dạng manifest theo tag. [AWS ECR manifest formats](https://docs.aws.amazon.com/AmazonECR/latest/userguide/image-manifest-formats.html), [BatchGetImage](https://docs.aws.amazon.com/AmazonECR/latest/APIReference/API_BatchGetImage.html). Verify riêng chỉ đọc registry và cập nhật receipt local:

```bash
python3 ci/publish-frontend-ecr.py --action verify \
  --receipt /var/lib/jenkins-agent/frontend-image-reviews/publish-plan-EXAMPLE.json \
  --plan-sha SHA256_PLAN_DA_REVIEW_64_KY_TU
```

`FRONTEND_ECR_MANIFEST_VERIFIED` xác nhận manifest/tag, chưa runtime smoke, deploy GitOps, chất lượng RAG hoặc full CI/CD. Nếu tag đã đúng digest, Apply chỉ Verify, không copy lại. Nếu copy lỗi/timeout, receipt thành `needs_reconcile`: rerun chỉ đọc registry, không lặp push khi kết quả cũ chưa rõ. Tag vắng thì đối soát trước khi lập Plan mới; tag thuộc digest khác thì dừng, không ghi đè/xóa. Exit 1 cần đối soát, không force hoặc sửa receipt để replay. Fixture: `python3 -m unittest discover -s ci/tests -p test_publish_frontend_ecr.py -v`.

BatchGetImage theo digest có thể trả nhiều bản ghi khi image mang nhiều tag. Publisher và gate frontend kiểm **từng bản ghi** phải có cùng account, repository, digest, media type OCI và byte manifest giống nhau; vẫn chặn response rỗng, failure hoặc bất kỳ bản ghi khác. Không chỉ lấy phần tử đầu rồi bỏ qua phần còn lại. Nếu bản cũ FAIL sau push vì giả định đúng một record, đối soát tag/digest/receipt trước; không push lại hoặc đổi trạng thái job thành SUCCESS. Lượt Jenkins mới từ source đã sửa vẫn phải có Plan và duyệt riêng.

Job `ci-root-tests` hiện chạy `main`; source pipeline hoặc runner có thể bị thay đổi trong PR nên không tự chứng minh được enforcement chống PR sửa gate. Lab chỉ cho code tin cậy dùng chung agent/builder/instance role hiện có. Trước khi cho PR không tin cậy chạy trên Jenkins, phải tách agent và identity publish khỏi vùng kiểm thử đó; input duyệt không thay thế ranh giới này. Jenkins build #8 đã chạy stage trên commit merge; kiểm kết quả và giới hạn tại [checklist](../../docs/evidence/README.md).

### 9.9. Publish frontend trong job Jenkins

**Owner:** Vân; Lân review IAM, Phúc review/vận hành. `Jenkinsfile` và [helper](../../ci/jenkins-frontend-publish.py) nối runner 9.8 vào job `ci-root-tests`. Đây là source; kết quả chạy thật và bước còn chờ xem [CI-02](../../docs/evidence/README.md). Không có job mới, không thay controller/agent/IAM hay tạo ECR, không tự sửa GitOps.

Mặc định `PUBLISH_FRONTEND=false`: job giữ luồng test/build/scan. Lần đầu sau merge, chạy **Build Now** một lần để Jenkins đăng ký parameter; build này không publish. Khi build đạt và cần candidate ECR, chọn **Build with Parameters → PUBLISH_FRONTEND=true**. Sau các stage kiểm tra, pipeline chạy theo thứ tự:

1. **Frontend publication plan:** refresh checkout bằng credential SCM đã có; chặn khi main khác commit đã build. Helper chỉ nhận job/branch/workspace/repository đã định, build PASS của chính lượt này; tạo OCI và receipt riêng ngoài Git rồi đối chiếu ECR. Plan chưa push.
2. **Approve frontend publication:** Jenkins hiển thị commit, tag, digest và Plan SHA của chính candidate. `input` chỉ định `admin`, chờ tối đa 10 phút; Abort/timeout dừng trước publish. Không nhập key hoặc password vào form. [Jenkins Input Step](https://www.jenkins.io/doc/pipeline/steps/pipeline-input-step/) lưu ý Jenkins administrator vẫn có thể duyệt; đây chưa phải tách nhiệm vụ hai người.
3. **Publish frontend candidate:** sau duyệt, refresh SCM lại, chặn main đổi rồi Apply đúng Plan SHA được controller giữ từ trước input. Không build lại image. Runner kiểm lại source/artifact/report và hạn Plan hai giờ; chỉ dùng credential tạm của EC2 role đúng repository.
4. **Verify frontend publication:** đọc ECR theo tag/digest và kiểm byte manifest riêng. `disableConcurrentBuilds()` xếp hàng build kế tiếp; `disableRestartFromStage()` chặn bỏ qua các stage trước bằng chức năng restart. Tổng timeout 120 phút bao gồm cold build RAG tùy chọn, frontend, Plan, thời gian duyệt, copy và Verify. [Jenkins Pipeline syntax](https://www.jenkins.io/doc/book/pipeline/syntax/).

Job còn `IN_PROGRESS` khi chờ duyệt hoặc publish; các stage trước đạt không phải final `SUCCESS`. Giữ nguyên `jenkins_job_success_verified=false` trong kết quả runner. Chỉ sau khi job kết thúc `SUCCESS` và kiểm lại candidate/evidence mới được đi tiếp GitOps. Image đã có trong ECR nhưng job FAIL/ABORTED không đủ điều kiện promotion; không xóa image hay tự rollback.

Metadata không bí mật từng build nằm ở `.ci-frontend-publication/build-<number>-*.json`, được ignore và archive trên Jenkins. Chúng chứa đường dẫn receipt và Plan hash, không chứa credential hoặc archive image. Receipt thật mode 0600 vẫn ngoài checkout, dưới `/var/lib/jenkins-agent/frontend-publish-source-jenkins-*`; `fetch_frontend_publication.py` tiếp tục lấy proof sau Verify. Thư mục này không tự dọn hoặc ghi đè Plan cũ. Khi timeout/copy chưa rõ kết quả, đối soát receipt/ECR bằng đường 9.8; không replay, sửa receipt hoặc tự đổi tag. Nếu checkout đã đổi, dừng để review cách đối soát, không sửa Git refs cho qua guard.

Các guard job/branch và input là kiểm soát của pipeline tin cậy, không phải attestation hay sandbox chống administrator/agent bị xâm nhập. Agent hiện dùng chung Unix user và instance role; chỉ chạy main đã review, chưa dùng cho PR không tin cậy. RAG candidate/evaluation, publish identity tách biệt, promotion staging/production và enforcement trên repo vẫn là việc tiếp theo; không nghiệm thu full CI/CD từ frontend.

Fixture Linux user thường, không AWS: `python3 -m unittest discover -s ci/tests -p test_jenkins_frontend_publish.py -v`. Lỗi helper trả exit 1 với thông báo không chứa lỗi SDK nhạy cảm; Jenkins dừng stage. Cú pháp DSL/controller được kiểm riêng, không thay việc chạy build, input, publish và Verify thật sau merge.

### 9.10. Build/quét RAG và thử quality gate không gọi model

**Owner:** Vân tích hợp CI, Phú sở hữu runtime/evaluator, Phúc vận hành. Cùng job `ci-root-tests`, không thêm EC2 hoặc publisher thứ hai. [Runner RAG](../../ci/build-scan-rag.py) dùng BuildKit/Trivy đã có; [gate adapter](../../ci/check-rag-quality.py) dùng logic [gate của Phú](../../llmops-model-eval-db-design/evaluation/quality_gate.py). Kết quả chạy thật và phần chưa đạt xem [CI-02/EVAL-02](../../docs/evidence/README.md).

Sau khi source được review/merge, chạy một build mặc định để Jenkins đăng ký `BUILD_RAG_IMAGE=false`. Gate replay chạy ở mọi build; RAG image được skip. Khi cần build RAG, chọn **Build with Parameters → BUILD_RAG_IMAGE=true, PUBLISH_FRONTEND=false**. RAG build stage giới hạn 45 phút: build tối đa 30 phút, scan tối đa 11 phút và thời gian lưu/dọn context. Không publish RAG, restore KB, gọi Bedrock hoặc sửa GitOps.

Runner lấy Git blobs của đúng commit, chỉ đưa `rag_prototype/`, Docker ignore và corpus vào context; không dùng `.env`, cache, KB hay evaluator. Base ngoài phải pin digest. Dockerfile hiện tại chạy fixture/mock trong image và kiểm CPU runtime; runner thêm revision label, kiểm command/platform/config digest rồi quét chính archive đó. Report phải có inventory **Wolfi và Python**, đúng image, Trivy 0.76.2 và scan/DB dưới 72 giờ. HIGH/CRITICAL trả exit 1; thiếu evidence, scanner/build lỗi hoặc mismatch trả exit 2. Guard trước build yêu cầu tối thiểu **2 GiB RAM khả dụng và 20 GiB disk trống**; đây là điều kiện khởi chạy, không bảo đảm peak RAM hoặc thời gian. Dùng chung lock frontend; không tự xóa artifact/cache để vượt guard.

Người vận hành Ubuntu trên CI, bằng user `jenkins`, có thể đọc Plan trước từ root checkout:

```bash
python3 ci/build-scan-rag.py --action plan --repo "$PWD" \
  --expected-commit "$(git rev-parse HEAD)" \
  --buildctl /opt/jenkins/tools/buildkit-0.35.0/bin/buildctl \
  --trivy /opt/jenkins/tools/trivy-0.76.2/trivy
```

Chỉ đổi `--action run` khi chủ động build. Artifact ở `/var/lib/jenkins-agent/rag-image-reviews/run-*`; lỗi giữ log/report, context tạm được dọn. Không ghi đè run cũ, không tự retry build lỗi. JSON stdout có `config_digest` (Docker config), `archive_sha256` (file) và flags `runtime_smoke_verified=false`, `quality_verified=false`; chúng **không phải registry manifest digest hoặc release đã đạt chất lượng**. Jenkins archive metadata `.ci-rag-review/build-<number>-*.json`; image/report gốc vẫn trên agent, chưa có retention tự động.

Gate replay dùng **policy thử được người dùng duyệt ngày 05/12**, từ [đề xuất Phú trong PR #28](https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep/pull/28): 50 ca, từ chối sai tối đa 10, Faithfulness ≥0.70, Recall ≥0.75, mức giảm mỗi metric tối đa 0.05 điểm. Ca từ chối sai tính 0, mẫu số giữ 50. Policy và baseline byte hash nằm ở [rag-trial.v1.json](../../ci/policies/rag-trial.v1.json); hash dataset/config/evaluator/ID list phải khớp, không dùng subset.

```bash
python3 ci/check-rag-quality.py --action replay
python3 ci/check-rag-quality.py --action assess \
  --candidate ci/fixtures/rag-quality/regression.json
```

Lệnh đầu exit 0 khi tái lập đúng **baseline PASS/0, regression FAIL/1, incomplete ERROR/2**. Lệnh thứ hai phải exit 1. Fixtures là projection 50 ca từ hai report thật tại head Phú `6ca23676b5f194725a575cff6925a08b586eca92`, bỏ câu hỏi/đáp án và lưu nguồn/hash gốc. Chỉ nhận riêng module gate/projection, **chưa merge toàn PR #28**. Module gốc được giữ API, thêm dung sai float 1e-12 tại biên regression. `ci/quality_gate.py` cũ dùng schema khác, không đưa report này vào gate cũ.

Replay chỉ kiểm logic và cách xử lý lỗi, luôn `release_eligible=false`; report lịch sử chưa gắn image RAG mới, dataset manifest thật chưa được tái xác minh và không có evaluation mới. GitHub workflow `evaluation.yml` cũng chạy replay này thay echo placeholder, không phải Ragas thật trên PR. Để gate chặn promotion phải có report candidate đúng digest/runtime/KB/dataset/evaluator và policy được owner review; không dùng self-compare hoặc approval thay evidence đó. Fixtures: `python3 -m unittest discover -s ci/tests -p 'test_*rag*.py' -v`.

### 9.11. Chuẩn bị OCI và Plan ECR RAG chỉ đọc

**Owner:** Vân/Lân; Phú review runtime/KB, Phúc vận hành. [Verifier RAG](../../ci/verify-rag-candidate.py) và [Plan](../../ci/plan-rag-ecr.py) dùng chính archive đã build/quét ở mục 9.10. Không build lại, không dùng publisher frontend để gắn nhãn RAG. Dùng chung kiểm hash/layer/config/OCI và account/role/repository ECR hiện có; không tạo registry mới. Chưa nối publisher RAG vào Jenkins hoặc cấp phép promotion.

Chạy bằng user `jenkins` trên CI Linux, từ checkout main sạch đã đối chiếu. SHA candidate là commit của image và job Jenkins đã SUCCESS; SHA main là GitHub main được kiểm riêng ngay trước Plan. Chúng có thể khác khi chỉ thêm automation/docs ngoài context RAG. Runner chặn mọi thay đổi trong Dockerfile, runtime, corpus hoặc `.dockerignore` kể từ candidate, kể cả file thêm/xóa/mode. Thư mục input/output và JSON thực giữ ngoài Git; ví dụ sau phải thay path/SHA bằng lượt đang review:

```bash
python3 ci/verify-rag-candidate.py --run-dir /var/lib/jenkins-agent/rag-image-reviews/run-EXAMPLE \
  --expected-commit CANDIDATE_SHA_40_KY_TU
python3 ci/prepare-frontend-oci.py --image-kind rag \
  --run-dir /var/lib/jenkins-agent/rag-image-reviews/run-EXAMPLE \
  --output-root /var/lib/jenkins-agent/rag-image-reviews \
  --expected-commit CANDIDATE_SHA_40_KY_TU
```

Lệnh đầu đối chiếu command Uvicorn, revision label, source manifest, archive/layers, Trivy Wolfi + Python và scan/DB dưới 72 giờ. Lệnh thứ hai tái dùng converter OCI, chọn rõ `--image-kind rag`; thiếu cờ vẫn là frontend và phải từ chối image RAG. Skopeo/CA giữ như mục 9.7; Python/Torch layer có giới hạn giải nén riêng 2 GiB, frontend giữ 1 GiB. Converter kiểm source trước/sau, tạo output mới 0700 và `image.oci.tar`/`proof.json` 0600; không in credential hoặc gọi AWS.

Lấy `candidate_dir` từ `RAG_OCI_PREPARED`, rồi chạy Plan:

```bash
python3 ci/plan-rag-ecr.py --repo "$PWD" \
  --run-dir /var/lib/jenkins-agent/rag-image-reviews/run-EXAMPLE \
  --oci-dir /var/lib/jenkins-agent/rag-image-reviews/oci-EXAMPLE \
  --candidate-commit CANDIDATE_SHA_40_KY_TU --main-commit MAIN_SHA_40_KY_TU
```

Plan chỉ đọc STS và ECR, yêu cầu EC2 credential tạm của CI role, đúng account Sydney và repository `nt548-g5-rag-api` immutable. Trả tag `rag-<12 ký tự candidate>`, **OCI manifest digest** dự kiến và tình trạng tag. Config ImageID, SHA archive và manifest digest là ba giá trị khác nhau. Tag đã có cùng digest được báo lại; tag khác digest bị chặn, không ghi đè/xóa hoặc tự đổi tên.

Exit 0 là `RAG_ECR_READ_ONLY_PLAN`, exit 1 là lỗi cần đối soát. Chạy lại chỉ kiểm và tạo một output Plan mới ở nơi người vận hành lưu; không tự push. `jenkins_job_success_verified=false`/`remote_main_freshness_verified=false` giữ đúng giới hạn của runner: người vận hành kiểm controller và GitHub riêng. `release_eligible=false` và quality/runtime smoke chưa đạt; cần publisher Plan/Apply/Verify được review riêng, rồi kiểm KB/candidate theo digest trước promotion. Không dùng Plan chỉ đọc này như saved Plan có thể Apply. Fixtures tại `ci/tests/test_rag_candidate_plan.py`; mốc thật ở [CI-02](../../docs/evidence/README.md).

### 9.12. Plan/Apply/Verify publish candidate RAG

**Owner:** Vân/Lân; Phúc review/vận hành, Phú review runtime/KB. [CLI RAG](../../ci/publish-rag-ecr.py) dùng engine upload/đối soát của [publisher frontend](../../ci/publish-frontend-ecr.py), nhưng bắt buộc verifier/Plan RAG ở mục 9.11 và OCI reference `rag`. Loại image được giữ trong inputs/binding/Plan hash; CLI frontend không nhận receipt RAG và ngược lại. Frontend giữ schema/giá trị mặc định cũ.

Đây là source chuẩn bị publish; nghiệm thu thật xem [CI-02](../../docs/evidence/README.md). Chưa có stage publish RAG trong Jenkins. Người vận hành phải xác nhận riêng build candidate Jenkins SUCCESS và main GitHub mới nhất; source đang chạy phải là checkout main sạch đã review. Candidate có thể là commit main cũ khi toàn bộ context RAG không đổi. Không rebuild rồi coi là cùng artifact.

Sau khi verifier/OCI đạt, từ root checkout Linux trên agent, bằng user `jenkins`, thay path/SHA mẫu theo lượt review:

```bash
python3 ci/publish-rag-ecr.py --action plan --repo "$PWD" \
  --run-dir /var/lib/jenkins-agent/rag-image-reviews/run-EXAMPLE \
  --oci-dir /var/lib/jenkins-agent/rag-image-reviews/oci-EXAMPLE \
  --candidate-commit CANDIDATE_SHA_40_KY_TU --main-commit MAIN_SHA_40_KY_TU \
  --receipt /var/lib/jenkins-agent/rag-image-reviews/publish-plan-EXAMPLE.json
```

Plan kiểm source/artifact/report/OCI/role/repository/tag, lưu receipt mới 0600 ngoài Git, trả `RAG_PUBLISH_PLAN_READY` và `plan_sha256`; chưa đăng nhập ECR hoặc copy. Plan có hiệu lực hai giờ trước lần copy đầu, còn scan/DB phải dưới 72 giờ cả khi Apply/Verify. Không ghi đè receipt cũ. `RAG_ECR_READ_ONLY_PLAN` ở mục 9.11 không thay thế receipt này.

Đọc Plan và duyệt riêng trước khi chủ động Apply, sau đó Verify riêng:

```bash
python3 ci/publish-rag-ecr.py --action apply \
  --receipt /var/lib/jenkins-agent/rag-image-reviews/publish-plan-EXAMPLE.json \
  --plan-sha SHA256_PLAN_DA_REVIEW_64_KY_TU
python3 ci/publish-rag-ecr.py --action verify \
  --receipt /var/lib/jenkins-agent/rag-image-reviews/publish-plan-EXAMPLE.json \
  --plan-sha SHA256_PLAN_DA_REVIEW_64_KY_TU
```

Apply revalidate toàn binding trước copy và sau copy, dùng CI instance role tạm; token ECR chỉ ở file 0600 trong thư mục tạm 0700, được dọn cả khi lỗi/timeout. Không cần key Bedrock cho quy trình này. Skopeo giữ manifest digest và TLS verification; không đổi tag, xóa image hoặc tự rollback. Nếu tag đã đúng digest thì chỉ Verify; tag khác digest bị chặn. Sau lỗi copy, receipt là `needs_reconcile`, chạy lại chỉ đối soát registry, không tự push lần hai khi kết quả chưa rõ.

`RAG_ECR_MANIFEST_VERIFIED` xác nhận tag/byte manifest OCI trong ECR, không xác nhận chất lượng, KB hoặc deployment. Cờ `jenkins_job_success_verified`, `quality_verified`, `runtime_smoke_verified`, `release_eligible` giữ false; operator xác minh job riêng, promotion vẫn cần evidence đúng image/KB/dataset. Exit 0 là thao tác hiện tại đạt, exit 1 là lỗi cần đối soát. Fixtures: `python3 -m unittest discover -s ci/tests -p 'test_publish_rag_ecr.py' -v`.
