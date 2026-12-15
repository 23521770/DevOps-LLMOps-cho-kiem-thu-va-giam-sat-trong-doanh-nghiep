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

### Nhận GitHub webhook cho CI main

Vân/Phúc review và vận hành. Argo CD quản lý Helm chart Jenkins 5.9.45. Image init chứa plugin đã pin digest ECR; bản nâng OWASP Markup Formatter của đợt này lấy từ [PR upstream #186](https://github.com/jenkinsci/antisamy-markup-formatter-plugin/pull/186) và chỉ được duyệt cho lab Sydney. Init đọc marker hiện có trên Jenkins home và ghi vào *plugin-dir* (emptyDir). JCasC đọc riêng cấu hình webhook từ ConfigMap chart vì init chuẩn bỏ qua home đã bootstrap. File này chỉ chứa ID credential.

**Plan** từ Ubuntu WSL ở root repo, có Python 3.11+, PyYAML, Git và Helm. Đặt $JENKINS_CHART là file chart 5.9.45 đã pin SHA, $JENKINS_BASE là commit 40 ký tự Argo đang dùng, $JENKINS_INIT_IMAGE là URI ECR kèm digest từ Verify và $HELM là đường dẫn Helm. Nếu worktree do Windows Git tạo, thêm tùy chọn `--git '/mnt/c/Program Files/Git/cmd/git.exe'`.

```bash
python3 infrastructure/jenkins/scripts/plan-github-webhook.py \
  --helm "$HELM" --chart "$JENKINS_CHART" \
  --base "$JENKINS_BASE" --image "$JENKINS_INIT_IMAGE"
```

Exit 0 và `JENKINS_WEBHOOK_CHART_PLAN_VERIFIED` xác nhận chỉ ConfigMap và StatefulSet `nt548-jenkins` thay đổi. Khi exit khác 0, đối chiếu lại SHA của chart, commit live, image ECR và diff trước khi chạy lại. Render thực hiện cục bộ. Bằng chứng môi trường xem [checklist dự án](../../docs/evidence/README.md).

**Trước Sync**, xác minh credential `nt548-jenkins-github-webhook` là Secret text scope System ở Jenkins, agent online và rảnh, queue trống, Jenkins home có bản sao lưu đã Verify sau thay đổi credential, và Argo đang xem đúng commit. Giữ giá trị ký webhook bên ngoài Git và dùng cùng giá trị khi chủ repo bật webhook. Trình tự Sync và rollback phải qua review riêng. Controller có một replica nên Jenkins gián đoạn khi Pod được tạo lại. Bản revert Helm không tự hạ plugin đã được ghi vào PVC. Dùng backup Jenkins home nếu phải khôi phục plugin cũ.

**Verify sau Sync** qua tunnel SSH nội bộ, kiểm StatefulSet sẵn sàng, PVC Bound, agent online, plugin `github` hoạt động đúng version đã duyệt. Thử POST ping có chữ ký qua HTTPS mong đợi 200, POST thiếu hoặc sai chữ ký mong đợi 400. Cấu hình trigger cho `ci-root-tests` trên `main` trước khi bàn giao webhook, rồi nghiệm thu bằng push thật và đối chiếu đúng commit và nguyên nhân chạy trong Jenkins.

Sau khi source trigger vào main, chạy `ci-root-tests` một lần để Jenkins nạp `githubPush()` từ Jenkinsfile, sau đó kiểm trigger đã có trên job. GitHub push sẽ báo Jenkins kiểm SCM một lần ngay lúc nhận sự kiện; job hiện chọn main. Kiểm webhook có chữ ký và thử push thật khi endpoint công khai sẵn sàng. Cách ly CI nhánh/PR tiếp tục được triển khai riêng. Dùng `python3 infrastructure/jenkins/scripts/check-main-webhook.py --help` để kiểm trạng thái job qua tunnel Jenkins trước và sau lần chạy nạp trigger.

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

Đây là source chuẩn bị publish; nghiệm thu thật xem [CI-02](../../docs/evidence/README.md). Với CLI thủ công, người vận hành xác nhận build Jenkins SUCCESS riêng. Stage Jenkins mới ở phần dưới dùng cùng artifact trong một job, vì vậy job vẫn đang chạy lúc hiển thị Plan và chờ duyệt. Plan không xác minh độc lập GitHub main mới nhất; người duyệt đối chiếu commit/nhánh trước Apply. Source phải là checkout main sạch đã review; không rebuild rồi coi là cùng artifact.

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

### Publish RAG có duyệt trong Jenkins

PUBLISH_RAG_IMAGE mặc định là false. Để tạo và publish một candidate mới, chạy job ci-root-tests trên main với BUILD_RAG_IMAGE=true và PUBLISH_RAG_IMAGE=true; để chạy riêng RAG, giữ PUBLISH_FRONTEND=false. Pipeline từ chối publish nếu thiếu build cùng lượt, sai job/nhánh, build/scan không PASS, source đổi hoặc artifact không thuộc thư mục run của RAG trên agent.

Sau toàn bộ test và scan, Jenkins dùng chính artifact vừa tạo, kiểm source/report, đổi sang OCI và lập receipt Plan ngoài checkout. Stage Plan chỉ đọc ECR. Màn hình duyệt hiển thị commit, tag, OCI manifest digest, Plan SHA-256 và việc tag đã có cùng digest hay chưa. Plan cũng ghi rõ GitHub main freshness chưa được xác minh độc lập; người duyệt cần đối chiếu commit/nhánh trước khi bấm Apply RAG ECR Plan.

Chỉ sau khi tài khoản admin duyệt, Jenkins mới gọi Apply; tiếp theo Verify phải xác nhận tag trỏ đúng manifest digest. Abort/timeout trước Apply không copy image. Nếu Apply lỗi hoặc timeout, không bấm rerun mù; đối chiếu registry/receipt rồi chạy Verify theo đúng Plan. Kết quả Plan/Apply/Verify được archive cùng build. Việc này chỉ publish candidate vào ECR dùng chung, không triển khai Argo/Kubernetes, sửa ConfigMap/Secret, restore KB, gọi Bedrock hay đánh dấu quality_verified/release_eligible.

Đây mới là source trong nhánh review. Chỉ coi stage hoạt động sau khi merge source, chạy một Jenkins build thật trên main và thấy Verify đạt. Lượt chạy đã có trước thay đổi này không thể nghiệm thu publisher mới.
### Giao diện Jenkins và Argo CD qua Cloudflare Access

Phúc vận hành. Hai hostname `jenkins.flashsale123.tech` và `argocd.flashsale123.tech` dùng connector `nt548-admin-ui` trong namespace `jenkins`. Cloudflare Access quản lý ai được mở từng hostname. Argo CD quản lý Deployment và ConfigMap CA của connector. Token của tunnel nằm trong Secret riêng. Có thể giữ Jenkins và Argo CD ở trong cụm và mở hai hostname từ trình duyệt.

1. **Bật Access trước DNS.** Trong Cloudflare One, tạo một ứng dụng Self-hosted cho từng hostname, để Path trống. Mỗi app có một chính sách Allow theo đúng email được duyệt. Có thể gắn policy `jenkins-admin` cho cả hai nếu cùng nhóm quản trị. Kiểm tra các app xuất hiện trong Applications với đúng hostname và policy. Tạo tunnel mới tên `nt548-admin-ui` trong Networking → Tunnels. Lưu tunnel ID và lấy lệnh Docker trong dashboard.
2. **Lưu token ở WSL.** Thay `TUNNEL_UUID` bằng ID của tunnel `nt548-admin-ui`. Chạy lệnh rồi dán token hoặc lệnh Docker ở prompt ẩn. File token mới có quyền `0600`. Lệnh trả exit `0` khi lưu thành công và từ chối ghi đè file có sẵn.

   ```bash
   python3 infrastructure/jenkins/scripts/capture-cloudflare-tunnel-token.py --admin-tunnel-id TUNNEL_UUID
   ```

3. **Plan Secret trên cụm Sydney.** Chạy bằng Ubuntu WSL từ root repo, với Ansible config của dự án, inventory của ba node Sydney và SSH agent đã kiểm tra. Thay `TUNNEL_UUID` bằng ID thật và `HOSTS_FILE` bằng inventory vừa kiểm. Plan xác nhận file token, ID tunnel, UID cụm và metadata Secret đích. Nếu Secret đã tồn tại, playbook xác nhận nội dung và owner trước khi báo `NO_CHANGE`.

   ```bash
   ANSIBLE_CONFIG=infrastructure/kubernetes/ansible/ansible.cfg \
   ansible-playbook -i HOSTS_FILE infrastructure/kubernetes/ansible/playbooks/90-bootstrap-jenkins-tunnel-secret.yml \
     -e cloudflare_tunnel_target=admin-ui -e cloudflare_admin_tunnel_id=TUNNEL_UUID \
     -e cloudflare_tunnel_secret_action=plan
   ```

   Sau khi duyệt, chạy lại lệnh trên với `-e cloudflare_tunnel_secret_action=apply`. Chạy `verify` riêng để đối chiếu Secret `jenkins/nt548-admin-ui-tunnel-token` mà không in token. Nếu đổi tunnel, token hoặc inventory, lập Plan mới trước Apply.

4. **Bootstrap và Sync connector.** Sau khi các manifest đã có trên `main`, dùng kubeconfig Sydney đã kiểm chứng. Xem bản render bằng `kubectl kustomize gitops/platform/admin-ui-tunnel`. AppProject chỉ cấp quyền với Deployment và ConfigMap trong namespace `jenkins`.

   ```bash
   ANSIBLE_CONFIG=infrastructure/kubernetes/ansible/ansible.cfg \
   ansible-playbook -i HOSTS_FILE infrastructure/kubernetes/ansible/playbooks/91-bootstrap-jenkins-tunnel-application.yml \
     -e tunnel_bootstrap_target=admin-ui -e tunnel_bootstrap_action=plan
   ```

   Sau khi duyệt Plan bootstrap, chạy lại playbook với `-e tunnel_bootstrap_action=apply` và hai SHA từ Plan như hướng dẫn bootstrap bên dưới. Dừng và lập Plan mới nếu source hoặc state đổi. Sau Apply chạy riêng với `-e tunnel_bootstrap_action=verify`. Trên Argo CD xem diff và Sync `admin-ui-tunnel`. Kiểm tra `kubectl -n jenkins rollout status deployment/admin-ui-tunnel --timeout=120s` và connector Healthy trên dashboard.
5. **Xuất bản hai route trên tunnel mới.** Route cần kiểm chứng chỉ HTTPS và bật **Protect with Access**. Chọn đúng Access app ứng với mỗi hostname. Cấu hình giữ nguyên host ngoài khi proxy tới giao diện. Dùng từng CA công khai đã xác nhận ở thư mục Kustomize.

   | Hostname | Service HTTPS | Origin Server Name | CA Pool |
   |---|---|---|---|
   | `jenkins.flashsale123.tech` | `https://nt548-jenkins.jenkins.svc.cluster.local:8080` | `localhost` | `/etc/cloudflared/ca/jenkins-origin-ca.crt` |
   | `argocd.flashsale123.tech` | `https://argocd-server.argocd.svc.cluster.local:443` | `argocd-server.argocd.svc.cluster.local` | `/etc/cloudflared/ca/argocd-origin-ca.crt` |

   Giữ **Disable TLS certificate verification** ở trạng thái Off. Lưu mỗi route và kiểm tra bản ghi DNS đi qua tunnel `nt548-admin-ui`.

6. **Verify.** Chạy `python3 infrastructure/jenkins/scripts/verify-admin-ui-access.py --team TEAM_NAME` từ laptop. Điền Team name trong Cloudflare One. Script chỉ đọc HTTPS, kiểm hai đường dẫn trên mỗi app chuyển tới trang Access của đúng team và kiểm lại ba mã HTTP của webhook hiện có. Exit `0` nghĩa là lớp Access và baseline webhook khớp. Exit `1` yêu cầu đối chiếu lại DNS, route hoặc policy. Sau đó mở cả hai URL bằng phiên ẩn danh, đăng nhập Access bằng email đã duyệt, và xác nhận đến được trang đăng nhập riêng của Jenkins và Argo CD. Lần kiểm không có phiên Access và lần kiểm đăng nhập đều cần đạt.

Nếu đổi chứng chỉ origin, lấy lại chứng chỉ công khai qua đường quản trị đã xác thực, đối chiếu fingerprint, cập nhật ConfigMap qua GitOps và kiểm lại HTTPS. Khi thực hiện lại, giữ token hiện có nếu đúng tunnel ID. Mọi bước đi tới dashboard quản trị Cloudflare và thao tác Sync vẫn do người vận hành thực hiện.

### Token và connector Cloudflare Tunnel Jenkins

Tunnel quản lý từ dashboard có ID `963ed11d-97e2-415e-9b6d-10b031db0363`. Trong WSL, chạy `python3 infrastructure/jenkins/scripts/capture-cloudflare-tunnel-token.py` rồi dán tunnel token hoặc nguyên lệnh Docker được Cloudflare cung cấp khi được hỏi; script chỉ trích token, không chạy lệnh. Script kiểm tra ID tunnel, ghi file riêng 0600 ngoài Git và không ghi đè file cũ. Exit 0 chỉ chứng minh file local được lưu, không chứng minh token hợp lệ ở Cloudflare, connector đã kết nối hay webhook công khai. Token này khác secret ký webhook GitHub. Khi cần xoay token phải kiểm và xử lý file cũ trước; không gửi token hoặc file vào chat.

Playbook `infrastructure/kubernetes/ansible/playbooks/90-bootstrap-jenkins-tunnel-secret.yml` có ba action `plan`, `apply`, `verify`, mặc định Plan; nó tạo riêng Secret `jenkins/jenkins-webhook-tunnel-token` từ file WSL, gửi qua stdin và không quản lý Secret bằng Argo. Chạy với inventory ba node đã kiểm và `SSH_AUTH_SOCK` của phiên hiện tại; sau Plan cần duyệt Apply. Không hỗ trợ ghi đè token khác: dừng và thiết kế xoay token nếu Secret đã tồn tại. Plan đọc lại file khi Apply, vì vậy lập Plan lại nếu file thay đổi. Token Cloudflare không phải credential ký webhook Jenkins.

**Trạng thái connector:** Manifest và AppProject/Application đã merge qua PR #85 tại `55409cac73f378abd994d494cbc7070d772b205e`. Image distroless vá trong ECR dùng chung `nt548-g5-rag-api`, digest `sha256:4d30554b3a299c2198a9fcde342daab8a083672760986e43e12e7a5080827c2a` (tag vận hành `cloudflared-2026-12-0-distroless-b3ad66008b92`), đã Apply/Verify ngày 13/12; report Trivy local không có HIGH/CRITICAL. Secret tunnel đã Apply/Verify riêng. Chưa bootstrap AppProject/Application lên cluster hoặc Sync connector; chưa chứng minh connector online hay route TLS/path hoạt động.

### Chứng chỉ TLS công khai cho Jenkins origin

Kustomize cần public certificate `jenkins-origin-ca.crt` để cloudflared xác thực HTTPS đến Jenkins. Không đưa private key vào Git. File đuôi `.crt` không bị quy tắc `.gitignore` bỏ qua mọi `.pem`. Kustomize tạo ConfigMap có hậu tố hash; khi chứng chỉ đổi, Pod connector được rollout.

Trong WSL, sau khi cập nhật inventory và nạp SSH key vào agent, lấy chứng chỉ từ Jenkins HTTPS NodePort qua SSH tới control plane:

    python3 infrastructure/jenkins/scripts/capture_jenkins_origin_ca.py --control-host <IP-public-control-plane>

Script chỉ mở SSH port-forward tạm tới `10.50.0.15:32080` và đọc X.509 certificate công khai; không đọc Kubernetes Secret, không thay đổi cluster. Script kiểm tra SAN khớp IP origin, cert còn hạn, in fingerprint và không ghi đè cert khác nếu không có `--replace`. Review fingerprint và diff trước khi commit. Origin service phải khớp SAN, hiện là `https://10.50.0.15:32080`; giữ xác minh TLS bật.

### Bootstrap connector Cloudflare Tunnel qua Argo CD

Playbook `infrastructure/kubernetes/ansible/playbooks/91-bootstrap-jenkins-tunnel-application.yml` khai báo đúng hai object trong `argocd`: AppProject `nt548-jenkins-webhook-tunnel` và Application `jenkins-webhook-tunnel`. Ansible chỉ bootstrap cặp này; sau đó Argo CD là owner Deployment và ConfigMap connector. AppProject giới hạn repo dự án, namespace `jenkins`, và hai loại workload cần thiết; Application theo `main`, Sync thủ công. Plan kiểm source từng file với `origin/main`, namespace/Secret tồn tại theo metadata, đúng cluster ba node, owner/collision và server-side dry-run. Apply cần hai SHA lấy từ Plan mới; Verify chỉ so lại bootstrap objects. Không đọc token value, không tạo Secret, không gọi Sync.

Trong Ubuntu WSL, từ gốc checkout đã được review, sau khi ba node và SSH preflight đạt:

```bash
ansible-playbook infrastructure/kubernetes/ansible/playbooks/91-bootstrap-jenkins-tunnel-application.yml
# Sau khi đọc Plan và duyệt riêng Apply:
ansible-playbook infrastructure/kubernetes/ansible/playbooks/91-bootstrap-jenkins-tunnel-application.yml \
  -e tunnel_bootstrap_action=apply \
  -e "tunnel_bootstrap_expected_source_sha=$SOURCE_SHA" \
  -e "tunnel_bootstrap_expected_state_sha=$STATE_SHA"
ansible-playbook infrastructure/kubernetes/ansible/playbooks/91-bootstrap-jenkins-tunnel-application.yml \
  -e tunnel_bootstrap_action=verify
```

Nếu source chưa merge hoặc có file khác `origin/main`, Plan chỉ là bản nháp và Apply/Verify bị chặn; sau khi merge phải chạy Plan mới. Bootstrap thành công vẫn chưa cài connector. Argo Sync cần Plan riêng, duyệt riêng và Verify pod/Cloudflare connection. Public hostname/DNS route `ci-hook.flashsale123.tech` và GitHub webhook là những bước sau nữa; webhook signing secret không phải Cloudflare Tunnel token.

**Publication image connector:** chạy `python infrastructure/jenkins/scripts/publish-cloudflared-ecr.py --action plan` trong PowerShell Windows từ checkout đang review. Plan kiểm AWS account, repo immutable, tag chưa tồn tại, scan dưới 72 giờ và ràng buộc image bằng layer/config/index digest; receipt nằm ngoài Git, không tự ghi đè. Người vận hành tự gọi `--action apply --plan-sha <sha-tu-plan>` sau khi review, rồi chạy `--action verify --plan-sha <sha-tu-plan>`. Plan hết hạn sau hai giờ. ECR credential helper dùng cấu hình Docker tạm và tắt cache token. Nếu push lỗi hoặc digest không khớp, dừng, đối soát ECR và receipt, không tự retry/ghi đè. Exit 0 chỉ chứng minh bước hiện tại, chưa deploy hoặc kết nối tunnel. Fixture: `python -m unittest discover -s infrastructure/jenkins/tests -p test_publish_cloudflared_ecr.py -v`.

### 9.13. Dọn artifact review trước build RAG

`ci/cleanup-ci-artifacts.py` chạy trong Jenkins khi `BUILD_RAG_IMAGE=true`, trước stage build/quét RAG. Pipeline thực hiện đủ ba bước `plan` → `apply` → `verify` với Plan lưu trong checkout tạm của chính build. Script chỉ xem các thư mục review artifact có prefix đã allowlist trong `/var/lib/jenkins-agent/rag-image-reviews`, `/var/lib/jenkins-agent/frontend-image-reviews` và `$HOME/.cache/nt548/rag-image-reviews`; chỉ mục cũ hơn 10 phút mới được chọn. Symlink, root sai loại, chạy bằng root, checksum Plan sai hoặc path ngoài allowlist đều bị chặn.

Apply chỉ xóa các thư mục artifact đã có trong Plan; không chạm workspace, `$JENKINS_HOME`, BuildKit cache, ECR, Kubernetes hay Secret. `verify` xác nhận từng path đã biến mất. Fixture chạy offline bằng `python -m unittest ci.tests.test_cleanup_ci_artifacts -v`; bước này không thay thế việc kiểm tra disk/RAM của `ci/build-scan-rag.py` và không tự chứng minh build cloud đã thành công.

### Đối chiếu publication RAG sau khi Jenkins kết thúc

Owner Vân, Phúc review. Từ WSL với tunnel SSH tin cậy đang kết nối Jenkins HTTPS tại
`localhost:8444`, chạy trên checkout chứa script:

```bash
python3 ci/verify-jenkins-rag-publication.py --build 32 \
  --ca-file "$HOME/.local/share/nt548/jenkins/cert.pem" \
  --password-file "$HOME/.local/share/nt548/jenkins/admin-password"
```

Thay số build và port nếu cần. Script dùng CA và file mật khẩu admin cục bộ;
không in mật khẩu, chỉ gửi HTTP GET tới localhost, kiểm TLS, build kết thúc
SUCCESS, commit, tham số build/publish, artifact và khớp digest. Exit 0 nghĩa là
metadata Jenkins hợp lệ, 1 là thiếu dữ liệu hoặc không khớp. Có thể chạy lại;
không push, mở PR hoặc thay tài nguyên. Script không mở tunnel. Build không bật
cả `BUILD_RAG_IMAGE` và `PUBLISH_RAG_IMAGE` sẽ bị từ chối.

Đây là một kiểm tra đầu vào cho promotion, **chưa** xác minh lại ECR hiện tại,
tuổi scan, tương thích KB, quality gate, runtime hay tình trạng deploy. Cần kiểm
các điều kiện đó và đối chiếu main trước khi tạo PR; sau đó Argo Sync vẫn là
bước riêng. Không xem output này là release approval hoặc production readiness.

### Đối chiếu candidate RAG với ECR và KB

Sau khi lấy ba file publication/report/DB bằng `fetch_frontend_publication.py
--image-kind rag` theo [runbook Kubernetes](../kubernetes/README.md#nạp-secret-giả-vào-rag-dev),
chạy từ WSL khi tunnel Jenkins tin cậy đang mở:

```bash
python3 ci/verify-rag-promotion-evidence.py --build 32 \
  --jenkins-ca "$HOME/.local/share/nt548/jenkins/cert.pem" \
  --password-file "$HOME/.local/share/nt548/jenkins/admin-password" \
  --evidence-dir "$HOME/.local/share/nt548/rag-ci32-evidence-20261215" \
  --aws-cli '/mnt/c/Program Files/Amazon/AWSCLIV2/aws.exe' \
  --aws-profile nt548-new \
  --aws-ca '/mnt/c/Users/MSi/AppData/Local/nt548-aws-ca-bundle.pem'
```

Owner Vân; Phúc review. Thay số build và evidence directory tương ứng; script
không tạo tunnel hoặc tải evidence. Exit 0 chỉ chứng minh Jenkins SUCCESS,
receipt/report khớp, ECR manifest khớp, scan/DB trong hạn và dependency/corpus
khớp manifest KB **của checkout đang chạy**. Exit 1 khi sai hoặc thiếu; chạy lại
được vì chỉ đọc. Không sửa Git/cluster, publish hay gọi model. Chưa xác nhận
checkout bằng main hiện tại, KB thực trên cluster, quality hoặc runtime; chưa
tạo PR promotion. Identity candidate mặc định của playbook vẫn được ghim như cũ.

### Plan diff cập nhật image RAG dev

Owner Vân; Phúc review. Sau khi công cụ ở mục trước và phần Plan này được merge
vào main, dùng checkout main sạch, tunnel Jenkins tin cậy, evidence của đúng
build và kubectl để render Kustomize. Ví dụ trên WSL:

```bash
python3 ci/plan-rag-dev-gitops.py --build 32 \
  --jenkins-ca "$HOME/.local/share/nt548/jenkins/cert.pem" \
  --password-file "$HOME/.local/share/nt548/jenkins/admin-password" \
  --evidence-dir "$HOME/.local/share/nt548/rag-ci32-evidence-20261215" \
  --aws-cli '/mnt/c/Program Files/Amazon/AWSCLIV2/aws.exe' \
  --aws-profile nt548-new \
  --aws-ca '/mnt/c/Users/MSi/AppData/Local/nt548-aws-ca-bundle.pem' \
  --kubectl '/mnt/c/Program Files/Docker/Docker/resources/bin/kubectl.exe'
```

Thay inputs theo build; lệnh **chỉ lập Plan**. Nó đọc remote main, yêu cầu
checkout sạch đúng main, candidate thuộc lịch sử main và context RAG chưa đổi,
đối chiếu Jenkins/ECR/scan/KB, render Kustomize rồi trả diff và hash. Nếu image
đã là hiện tại thì trả `RAG_DEV_GITOPS_ALREADY_CURRENT`. Exit 1 khi điều kiện
không đạt. Có thể chạy lại; không ghi Git, tạo PR, Sync, thay Secret hay gọi
Bedrock. Plan không phải bằng chứng quality/runtime và chưa là saved plan Apply.

Guard bổ sung chỉ nhận baseline ConfigMap, image, release đã ghim, Secret đã nối,
ledger đã mount và Deployment Ready; drift bị chặn. Mỗi PR release mới cần cập
nhật đúng các pin baseline theo bản đã review. Việc tự tạo PR và chạy Plan trong
Jenkins vẫn chưa tích hợp hay được xác minh.

### Tạo PR GitOps dev qua fork riêng

Runner `ci/publish-rag-dev-gitops-pr.py` dùng cùng inputs như lệnh Plan ở mục
trên, thêm `--action plan`. Plan trả `plan_sha256` và diff; nếu candidate đã
đang dùng, nó trả no-op. Sau review, `--action apply --plan-sha <SHA>` tự
kiểm lại Jenkins, ECR, scan, KB và main rồi mới tạo branch/commit trên fork
private `phandinhphuc1234/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep`
và PR nháp về repo gốc. Không merge hoặc Sync. Nếu main thay đổi, Plan hết
điều kiện; lập lại. Nếu lỗi/timeout sau Apply, đối soát branch và PR trước khi
thử lại; runner không ghi đè branch hoặc tự xóa.

Apply yêu cầu **hai token riêng**: token fork chỉ có Contents write trên fork;
token repo gốc có Contents read và Pull requests write, **không** cấp Contents
write trên repo gốc. Khi chạy tương tác WSL, runner hỏi qua prompt ẩn; khi
Jenkins chạy, cần credential được cấu hình riêng và inject vào biến
`NT548_GITHUB_FORK_TOKEN` và `NT548_GITHUB_PR_TOKEN`. Không đưa token vào
Git, lệnh, log hay chat. Không gọi Apply nếu chưa có cơ chế bảo vệ credential
trên trusted job/agent. Main gốc hiện chưa protected; cách tách quyền này giảm
quyền ghi trực tiếp của token mở PR. Fork phải chứa commit main đã chọn; nếu
không có, đồng bộ fork và lập Plan mới.

Đây mới là source và fixture GitHub giả; **chưa** tạo PR promotion thật, chưa
cài job Jenkins, chưa cấp token. CI agent hiện chưa có AWS CLI hoặc kubectl;
cần chuẩn bị toolchain và chứng minh cách lấy evidence an toàn trước khi bật job.
Jenkins hiện dùng `loggedInUsersCanDoAnything`; không tạo account đăng nhập giả
định là read-only khi chưa thay chiến lược phân quyền.
