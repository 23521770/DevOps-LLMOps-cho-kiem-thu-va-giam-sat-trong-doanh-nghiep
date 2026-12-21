# NT548.R11 — Nhóm 5 | LLMOps tự động hóa kiểm thử và giám sát ứng dụng RAG doanh nghiệp

Hệ thống hỗ trợ hỏi đáp dựa trên tài liệu pháp chế và quy chế mua sắm, kết hợp hạ tầng Cloud, CI/CD, đánh giá chất lượng RAG và giám sát vận hành.

**Nhánh triển khai:** `main` (Azure). **Mốc đối chiếu mã nguồn:** commit `f9744d50141d9420830f18c36aae13ec71fd70d6`, ngày 21/12/2026.

- Muốn chạy trên **cụm Azure sẵn có**: thực hiện các mục 2–8 dưới đây.
- Muốn chạy **riêng trên laptop**, không truy cập Azure/Bedrock: xem [README_LOCAL.md](README_LOCAL.md) (Mock hoặc Ollama, Qdrant local).
- Nhánh `archive/main-aws-20261221` lưu kiến trúc AWS cũ. Nhánh `chore/azure-infrastructure-alignment-20261221` là bản dọn cấu hình cần review; không mặc định coi đã merge hoặc thay thế Terraform State.

> Đây là hướng dẫn vận hành cụm đã dựng, không phải hướng dẫn tạo lại tài nguyên. Không chạy `terraform apply`, `terraform destroy`, xóa PVC, xóa collection, reset ledger hoặc bootstrap lại cluster chỉ để mở ứng dụng. Chỉ sử dụng tài khoản và SSH key được cấp quyền. Các thao tác start VM hoặc hỏi Claude có thể phát sinh phí.

## 1. Kiến trúc và cấu trúc mã nguồn

| Thành phần | Vai trò |
| --- | --- |
| Azure + Terraform | 3 VM Ubuntu 24.04, VNet, subnet, NSG, disk; region thực tế India South Central |
| Ansible + Kubernetes | Cấu hình node, containerd, kubeadm, Calico, bootstrap và maintenance |
| RAG | Frontend React/Vite/Nginx → FastAPI → BKAI → Qdrant → Claude Haiku 4.5 AU |
| CI/CD | GitHub Poll SCM → Jenkins CI1/CI2/CI3 → GHCR + GitOps → Argo CD |
| Evaluation | Dataset, RAGAS, report lịch sử, Quality Gate và kiểm thử regression |
| Observability | Prometheus, Grafana, Phoenix, Alertmanager, local webhook |
| SRE / FinOps | Health probes, recovery, rollback, token/cost và Budget Ledger |

```mermaid
flowchart TD
    T[Terraform] --> V[3 Azure VM]
    V --> K[Kubernetes / Ansible]
    U[Người dùng] --> F[Web chatbot]
    F --> R[RAG API]
    R --> E[BKAI embedding]
    E --> Q[(Qdrant)]
    Q --> R
    R --> B[Bedrock Claude AU]
    R --> P[Prometheus]
    P --> G[Grafana]
    P --> A[Alertmanager]
    R --> PH[Phoenix]
    GH[GitHub main] --> O[ci-github-trigger]
    O --> CI1[CI1 Tests + Gitleaks]
    CI1 --> CI2[CI2 BuildKit + Trivy]
    CI2 --> REG[GHCR candidate]
    CI2 --> CI3[CI3 historical gate demo]
    CI3 -->|FAIL: dừng| FIX[Phân tích và cải tiến]
    CI3 -->|PASS demo| CFG[GitOps metadata]
    CFG --> CD[Argo CD]
    CD --> K
    K --> F
    K --> R
    CD --> HOLD[Staging / Production HOLD]
```

| Folder | Nội dung |
| --- | --- |
| `infrastructure/` | Terraform Azure, Ansible Kubernetes và Jenkins |
| `frontend/` | Giao diện và reverse proxy |
| `llmops-model-eval-db-design/` | RAG prototype thực tế, dataset, evaluation, results |
| `ci/` | Jenkinsfile Azure, runner build/scan/publish và Quality Gate |
| `gitops/` | Manifest runtime, môi trường, bootstrap và observability |
| `.github/workflows/` | Kiểm tra mã nguồn qua GitHub Actions; không thay Jenkins/Argo CD |
| `src/rag_app/`, `tests/` | Package Python cơ bản và unit test cấp gốc |
| `scripts/`, `ops.ps1` | Công cụ hỗ trợ vận hành, kiểm tra source/toolchain |
| `docs/` | Thiết kế, kế hoạch, bằng chứng, kết quả và checklist |

Pipeline gốc `Jenkinsfile` có phần AWS/ECR lịch sử. Pipeline hiện tại nằm trong `ci/Jenkinsfile.*`. Không dùng job ECR hoặc workflow placeholder GitHub Actions để deploy Azure.

## 2. Chuẩn bị và lấy code (WSL Ubuntu trên laptop)

### 2.1 Điều kiện

- Git, OpenSSH, Python 3, curl; kết nối mạng quản trị/Tailscale đến các VM.
- Private key hợp lệ của người vận hành, quyền đọc repository và đăng nhập các dashboard.
- Azure CLI chỉ cần khi kiểm VM hoặc start máy đang tắt.
- Không cần Docker Desktop, Ollama, Terraform hoặc Ansible để truy cập cụm đã chạy. Jenkins Agent chạy trên Azure worker-2, không chạy agent trùng tên trên WSL.

### 2.2 Clone mới hoặc cập nhật repository

Clone mới (chỉ dành cho máy chưa có repo):

```bash
git clone --branch main https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep.git
cd DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep
git branch --show-current
git log -1 --oneline
```

Nếu đã có repo trên máy Vân:

```bash
cd /mnt/c/Users/ADMIN/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep
git status --short
```

Chỉ khi working tree sạch, không có commit local chưa bàn giao:

```bash
git fetch origin main
git switch main
git pull --ff-only origin main
git log -1 --oneline
```

Nếu có lỗi merge hoặc local changes, dừng và review; không reset/force pull. Nếu cập nhật README rồi push lên `main`, Jenkins Poll SCM có thể tự chạy chuỗi CI1–CI3 khi chế độ demo đang bật; review cùng nhóm trước khi push.

### 2.3 Kiểm VM (tùy chọn)

```bash
az account show -o table
az vm list -d -g NT548-AZURE-RG \
  --query '[].{Name:name,Location:location,Status:powerState}' -o table
```

Kỳ vọng 3 VM `nt548-control-plane`, `nt548-worker-1`, `nt548-worker-2` running, region `indiasouthcentral`. Nếu VM bị stop/deallocate, chỉ start máy chưa chạy khi đã được người quản lý ngân sách đồng ý (phát sinh phí compute):

```bash
az vm start -g NT548-AZURE-RG -n nt548-control-plane
az vm start -g NT548-AZURE-RG -n nt548-worker-1
az vm start -g NT548-AZURE-RG -n nt548-worker-2
```

Không chạy nhóm start nếu mọi VM đã chạy. Sau khi start, đợi node và workload Ready.

### 2.4 Kết nối control-plane

Địa chỉ Tailscale bên dưới là địa chỉ từng dùng trong lab; chỉnh lại nếu thay đổi. Dùng key cá nhân đã được cấp quyền, không sao chép key của thành viên khác.

```bash
export CP_HOST=100.71.65.15
export WORKER2_HOST=100.96.148.70
export SSH_KEY="$HOME/.ssh/nt548-azure"

test -r "$SSH_KEY" && ssh -i "$SSH_KEY" "ubuntu@$CP_HOST"
```

## 3. Kiểm tra hệ thống trước demo (terminal control-plane)

Sau SSH, terminal phải có hostname control-plane; chạy:

```bash
hostname
alias k='sudo kubectl --kubeconfig=/etc/kubernetes/admin.conf'

k get nodes -o wide
k get applications -n argocd
k get pods -n rag-dev -o wide
k get pods -n jenkins
k get pods -n observability
k get pvc -n rag-dev
k get svc -n rag-dev
k get svc -n observability
k get svc argocd-server -n argocd
```

Kỳ vọng: 3 node Ready, workload cần demo Ready, PVC Bound. Job restore KB `Completed` là kết quả thành công. Nếu Argo CD OutOfSync, kiểm diff, source revision và health trước; không sync/prune tùy tiện.

Kiểm tra backend không gọi LLM:

```bash
k exec -n rag-dev deployment/rag-api -c rag-api -- \
python -c 'import urllib.request as u; print(u.urlopen("http://127.0.0.1:8000/health/ready",timeout=10).read().decode())'

k exec -n rag-dev deployment/rag-api -c rag-api -- \
printenv LLM_PROVIDER AWS_REGION BEDROCK_MODEL_ID

k exec -n rag-dev deployment/rag-api -c rag-api -- \
python -m rag_prototype.bedrock_budget --status --path /app/budget/bedrock.sqlite
```

Cấu hình nguồn hiện tại: `bedrock`, `ap-southeast-2`, `au.anthropic.claude-haiku-4-5-20251001-v1:0`. Snapshot `ec48164d5b2508de0aad`. Budget Ledger phải đọc được và có ngân sách còn lại nếu muốn gọi model. Số lượt tối đa/đã dùng lấy từ ledger live, không lấy theo README cũ; reservation không phải chi phí đã thanh toán.

## 4. Mở tất cả giao diện (các terminal WSL riêng)

Không chạy các lệnh SSH dưới đây từ control-plane hoặc worker. Mỗi terminal giữ kết nối trong thời gian demo.

### 4.1 Kiểm cổng cũ

```bash
ss -lntp | grep -E ':(8088|8446|8447|13001|19091|16006|19094)\b' || true
```

Nếu cổng cũ vẫn truy cập được thì dùng lại. Nếu muốn đóng, ưu tiên Ctrl+C đúng terminal tunnel cũ. Chỉ dừng PID sau khi kiểm tra `ps -fp PID` xác nhận đúng SSH tunnel của mình. Không kill toàn bộ SSH, sshd, Kubernetes hoặc Jenkins Agent.

### 4.2 Một terminal để mở chatbot, Argo CD và observability

Các cổng remote là cổng loopback trên control-plane, không phải cổng public Azure. Block này kiểm xung đột trước, rồi chỉ dừng các kubectl port-forward do chính nó tạo.

```bash
(
set -eu

CP_HOST=100.71.65.15
SSH_KEY="$HOME/.ssh/nt548-azure"

if ss -H -lnt | grep -Eq ':(8088|8447|13001|19091|16006|19094)[[:space:]]'; then
    echo "LOCAL_PORT_BUSY: dùng lại hoặc đóng đúng tunnel cũ trước"
    exit 1
fi

ssh -T -i "$SSH_KEY" \
  -o ExitOnForwardFailure=yes \
  -o ServerAliveInterval=30 \
  -o ServerAliveCountMax=3 \
  -L 127.0.0.1:8088:127.0.0.1:28088 \
  -L 127.0.0.1:8447:127.0.0.1:28443 \
  -L 127.0.0.1:13001:127.0.0.1:23001 \
  -L 127.0.0.1:19091:127.0.0.1:29091 \
  -L 127.0.0.1:16006:127.0.0.1:26006 \
  -L 127.0.0.1:19094:127.0.0.1:29094 \
  "ubuntu@$CP_HOST" 'sudo bash -s' <<'REMOTE'
set -eu

if ss -H -lnt | grep -Eq ':(28088|28443|23001|29091|26006|29094)[[:space:]]'; then
    echo "REMOTE_PORT_BUSY: kiểm tra tunnel cũ trên control-plane"
    ss -lntp | grep -E ':(28088|28443|23001|29091|26006|29094)\b'
    exit 1
fi

k() { kubectl --kubeconfig=/etc/kubernetes/admin.conf "$@"; }

pids=()
cleanup() {
    if (("${#pids[@]}" > 0)); then
        kill "${pids[@]}" 2>/dev/null || true
    fi
}
trap cleanup EXIT
trap 'exit 0' INT TERM HUP

k -n rag-dev port-forward --address 127.0.0.1 svc/rag-frontend 28088:80 & pids+=("$!")
k -n argocd port-forward --address 127.0.0.1 svc/argocd-server 28443:443 & pids+=("$!")
k -n observability port-forward --address 127.0.0.1 svc/grafana 23001:3000 & pids+=("$!")
k -n observability port-forward --address 127.0.0.1 svc/prometheus 29091:9090 & pids+=("$!")
k -n observability port-forward --address 127.0.0.1 svc/phoenix 26006:6006 & pids+=("$!")
k -n observability port-forward --address 127.0.0.1 svc/alertmanager 29094:9093 & pids+=("$!")

wait -n
REMOTE
)
```

Đợi đủ các dòng Forwarding. Nếu một port-forward kết thúc, block sẽ đóng các tunnel còn lại do nó tạo. Khi Pod Ready, chạy lại. Nếu remote port bận, SSH control-plane để kiểm tra `sudo ss -lntp` và xác nhận tiến trình cụ thể; không xóa/khởi động lại Pod để chữa lỗi port.

Nếu chỉ muốn mở chatbot hoặc nhóm tunnel bị lỗi, mở chatbot riêng với **cặp cổng khác** (đảm bảo hai cổng chưa dùng):

```bash
ssh -i ~/.ssh/nt548-azure -o ExitOnForwardFailure=yes \
  -L 127.0.0.1:8089:127.0.0.1:28089 ubuntu@100.71.65.15 \
  'sudo kubectl --kubeconfig=/etc/kubernetes/admin.conf -n rag-dev port-forward --address 127.0.0.1 svc/rag-frontend 28089:80'
```

URL lúc này là http://localhost:8089, không phải 8088.

### 4.3 Terminal khác — Jenkins

```bash
ssh -i ~/.ssh/nt548-azure \
  -o ExitOnForwardFailure=yes \
  -o ServerAliveInterval=30 \
  -L 127.0.0.1:8446:10.0.1.12:32080 \
  ubuntu@100.71.65.15 -N
```

Jenkins Controller sử dụng HTTPS và NodePort nội bộ 32080. Không mở NodePort ra Internet.

| Giao diện | Địa chỉ mở trên browser Windows |
| --- | --- |
| Chatbot | http://localhost:8088 |
| Jenkins | https://localhost:8446 |
| Argo CD | https://localhost:8447 |
| Grafana | http://localhost:13001 |
| Prometheus | http://localhost:19091 |
| Phoenix | http://localhost:16006 |
| Alertmanager | http://localhost:19094 |

Đăng nhập bằng tài khoản được cấp quyền. Jenkins dùng chứng chỉ nội bộ; sử dụng public CA đã bàn giao, đối chiếu fingerprint theo quy trình nhóm. Không tắt TLS hoặc chia sẻ password/API token qua chat. Argo CD/Grafana sử dụng thông tin đăng nhập của người quản trị; nếu quên, liên hệ người quản trị để khôi phục, không reset trong buổi demo.

### 4.4 Test sau khi mở tunnel (WSL terminal khác)

```bash
curl -fsS http://localhost:8088/healthz
curl -fsS http://localhost:8088/api/health/ready
curl -fsS http://localhost:19091/-/ready
curl -fsS http://localhost:19094/-/ready
curl -fsS http://localhost:13001/api/health

export JENKINS_URL="https://localhost:8446"
export JENKINS_CA="$HOME/.local/share/nt548/jenkins/cert.pem"
export JENKINS_USER=admin

curl -fsS --cacert "$JENKINS_CA" \
  -o /dev/null -w 'JENKINS_HTTP=%{http_code}\n' \
  "$JENKINS_URL/login"
```

Nếu dùng cổng chatbot dự phòng 8089, thay 8088. Nếu curl báo Connection refused, kiểm tunnel và remote service trước; nếu SSL error, kiểm đúng CA và URL.

## 5. Chạy chatbot và kiểm thử chức năng RAG

### 5.1 Demo trả lời có dẫn nguồn (chỉ khi đồng ý phát sinh phí)

Trước khi hỏi, kiểm ledger tại mục 3 và bảo đảm Bedrock credential còn hiệu lực. Mở chatbot, nhập:

> Theo Khoản 2 Điều 183 Luật Doanh nghiệp số 68/2014/QH13, doanh nghiệp tư nhân có được phát hành chứng khoán không?

Kỳ vọng `ANSWERED`, có citation trỏ đúng điều/khoản tài liệu, lưu ý văn bản đã hết hiệu lực. Đây là truy vấn snapshot lịch sử, không phải tư vấn luật hiện hành. Lần smoke trước đây có latency 3,15 giây, 2.824 input tokens và 180 output tokens; không bảo đảm lượt mới có cùng latency/token.

Có thể demo thêm câu ngoài phạm vi kho tài liệu nếu được duyệt ngân sách, kỳ vọng `INSUFFICIENT_EVIDENCE`. Không gửi lặp khi chatbot báo lỗi.

### 5.2 Khi gặp lỗi Bedrock (control-plane)

```bash
alias k='sudo kubectl --kubeconfig=/etc/kubernetes/admin.conf'

k logs -n rag-dev deployment/rag-api -c rag-api --since=15m \
  | grep 'rag.request.completed' | tail -n 20

k exec -n rag-dev deployment/rag-api -c rag-api -- \
python -m rag_prototype.bedrock_budget --status --path /app/budget/bedrock.sqlite
```

- `AccessDeniedException`: kiểm token, IAM, region, quyền model; không đổi token mù quáng.
- `ResourceNotFoundException`: kiểm inference profile AU, Anthropic use case/model agreement bằng tài khoản đã được cấp quyền. Profile ACTIVE không bảo đảm mọi quyền gọi model.
- `ReadTimeoutError`: kiểm kết nối tới Bedrock, latency và log; không tăng retry liên tục vì mỗi reservation có thể tiêu ngân sách.
- `INSUFFICIENT_EVIDENCE` là từ chối hợp lệ, không phải lỗi hạ tầng.

Nếu xác minh nguyên nhân là token hết hạn, người quản trị thay **short-term Bedrock API key** đúng project/region. Không nhập token vào Git hay câu lệnh hiển thị. Chỉ thực hiện khi được phép, vì rollout một replica có thể gián đoạn ngắn:

```bash
(
set -eo pipefail
set +x
read -rsp 'Bedrock API key mới: ' TOKEN
printf '\n'
test -n "$TOKEN"
printf '%s' "$TOKEN" | python3 -c '
import sys,json,base64
token=sys.stdin.buffer.read()
print(json.dumps({"data":{"AWS_BEARER_TOKEN_BEDROCK":base64.b64encode(token).decode()}}))
' | sudo kubectl --kubeconfig=/etc/kubernetes/admin.conf \
  -n rag-dev patch secret rag-provider-credentials --type=merge --patch-file=/dev/stdin
unset TOKEN
sudo kubectl --kubeconfig=/etc/kubernetes/admin.conf \
  -n rag-dev rollout restart deployment/rag-api
sudo kubectl --kubeconfig=/etc/kubernetes/admin.conf \
  -n rag-dev rollout status deployment/rag-api --timeout=600s
)
```

Nếu không cần đổi key, bỏ qua toàn bộ block trên. Không reset ledger, không mở rộng ngân sách, không đổi provider sang Mock chỉ để giả lập thành công.

## 6. Jenkins, CI/CD và Quality Gate

### 6.1 Kiểm tra ci-linux-1 trên worker-2 (WSL)

```bash
ssh -i ~/.ssh/nt548-azure ubuntu@100.96.148.70 \
  'sudo systemctl is-active nt548-jenkins-agent nt548-buildkit; findmnt /mnt/nt548-ci; df -h /var/lib/jenkins-agent /var/lib/nt548-buildkit'
```

Kiểm Jenkins → Manage Jenkins → Nodes → ci-linux-1 Online, label `ci-linux`. Ổ CI 64 GiB trên worker-2 đã được gắn; không tạo VM CI thứ tư. Nếu service inactive, xem log trước:

```bash
ssh -i ~/.ssh/nt548-azure ubuntu@100.96.148.70 \
  'sudo journalctl -u nt548-jenkins-agent -u nt548-buildkit -n 40 --no-pager'
```

Nếu mount đúng, service đã cài và không có phiên agent trùng tên, người vận hành có thể start service đang dừng:

```bash
ssh -i ~/.ssh/nt548-azure ubuntu@100.96.148.70 \
  'mountpoint -q /mnt/nt548-ci && mountpoint -q /var/lib/jenkins-agent && mountpoint -q /var/lib/nt548-buildkit && sudo systemctl start nt548-buildkit nt548-jenkins-agent'
```

### 6.2 Luồng CI hiện tại

| Job | Jenkinsfile | Công dụng |
| --- | --- | --- |
| ci-github-trigger | `ci/Jenkinsfile.github-trigger` | Poll SCM, checkout main, truyền SHA và build number tuần tự |
| ci-root-tests (CI1) | `ci/Jenkinsfile.azure-tests` | Gitleaks, Quality Gate replay, backend/RAG/frontend tests; lưu `ci1-verdict.json` |
| ci-azure-ghcr (CI2) | `ci/Jenkinsfile.azure-ghcr` | Xác minh CI1 receipt, build image, scan Trivy, push GHCR, publication digest |
| ci-azure-multi-env-demo (CI3) | `ci/Jenkinsfile.azure-multi-env-demo` | Xác minh SHA/receipt CI1–CI2, gate report lịch sử, cập nhật metadata GitOps khi PASS |

`ci/azure-demo-report.txt` có ba chế độ:

- `off`: dừng điều phối CI tự động ở lần checkout kế tiếp; không hủy build đang chạy.
- `baseline`: chạy CI1 → CI2 → CI3 với report lịch sử baseline.
- `regression`: dùng report regression để chứng minh gate chặn cập nhật GitOps.

Mã nguồn đối chiếu đang dùng `baseline`. Kiểm file trên remote trước khi bấm Build Now. Không tự push thay chế độ nếu chưa thống nhất nhóm. CI2 cần credentials Jenkins `ghcr-push`; CI3 cần quyền push GitOps đã được cấu hình. Không đưa secret vào repository.

### 6.3 Demo thành công cũ hoặc chạy mới có kiểm soát

**Khuyến nghị xem build và artifact SUCCESS đã có**, tránh mất thời gian và tài nguyên. Mở Jenkins UI → từng job → Build History → Console Output / Artifacts. Build CI2 `PLAN_ONLY=true` chỉ preflight, không sinh publication.json; `false` mới build/scan/push. CI2 bản mới yêu cầu SHA và build number CI1 ngay cả ở plan-only; không bấm Build với tham số trống.

Tìm receipt còn được lưu thay vì cố định build #13/#23 (build cũ có thể hết retention). Chạy WSL sau khi có tunnel Jenkins; nhập **Jenkins API token của chính mình** khi curl hỏi password. Token tạo ở trang User → Configure/Security → API Token. Không dùng Bedrock key.

```bash
export JENKINS_URL="https://localhost:8446"
export JENKINS_CA="$HOME/.local/share/nt548/jenkins/cert.pem"
export JENKINS_USER=admin

(
set -eo pipefail
curl -fsS --globoff --cacert "$JENKINS_CA" -u "$JENKINS_USER" \
  "$JENKINS_URL/job/ci-azure-ghcr/api/json?tree=builds[number,result,artifacts[relativePath]]" \
| python3 -c '
import sys,json
data=json.load(sys.stdin)
for b in data.get("builds",[]):
    if b.get("result") != "SUCCESS":
        continue
    for a in b.get("artifacts",[]):
        p=a["relativePath"]
        if p.endswith("publication.json"):
            print("BUILD={}, PATH={}".format(b["number"],p))
'
)
```

Nếu không có output, không có receipt SUCCESS trong các build còn lưu; dùng minh chứng đã lưu, không khẳng định build plan-only có push. Chọn số build và đường dẫn đúng từ kết quả trên:

```bash
read -rp 'Build number: ' BUILD
read -rp 'Artifact relativePath: ' ARTIFACT_PATH

curl -fsS --cacert "$JENKINS_CA" -u "$JENKINS_USER" \
  "$JENKINS_URL/job/ci-azure-ghcr/$BUILD/artifact/$ARTIFACT_PATH" \
  | python3 -m json.tool
```

Receipt chứng minh image đã publish và digest xác minh; không phải bằng chứng quality_verified hoặc production deployment.

**Nếu cần test mới:** Chỉ khi nhóm đồng ý build/push image và cập nhật metadata GitOps, agent Online, repository main ổn định, điều phối job `ci-github-trigger` bằng Poll SCM khi có commit mới hoặc Build Now trên commit không phải GitOps bot. CI1 phải SUCCESS trước CI2; CI2 phải có receipt SUCCESS trước CI3. Không chạy thẳng CI3 với artifact khác SHA. Chuỗi này không gọi batch RAGAS có phí; CI3 sử dụng report lịch sử, không đánh giá image mới. Nếu muốn chỉ kiểm thử CI1, nhập SHA chính xác của main vào `EXPECTED_SOURCE_SHA` trong job CI1; chạy CI2 plan-only riêng khi đã có CI1 PASS cùng SHA và nhập số build tương ứng.

### 6.4 Replay Quality Gate miễn phí (WSL, trong repo main)

```bash
python3 ci/check-rag-quality.py --action replay | python3 -m json.tool
```

Kỳ vọng ba quyết định: baseline PASS (0), regression FAIL (1), incomplete ERROR (2). Replay kiểm logic gate, không gọi Claude, không chứng nhận candidate digest.

```bash
(
REPO="$PWD"
TMP="$(mktemp -d)"
cd "$TMP"
rc=0
python3 "$REPO/ci/check-local-runtime-gate.py" \
  "$REPO/docs/evidence/evaluation/local-quality-gate.json" || rc=$?
echo "GATE_EXIT_CODE=$rc"
test "$rc" -eq 1
)
```

Gate Ollama cũ FAIL do contract, coverage RAGAS và Faithfulness. Giữ kết quả làm minh chứng phát hiện regression; không chạy lại 40/230 ca để đổi màu Jenkins.

### 6.5 GitOps: dev và hai môi trường HOLD (control-plane)

```bash
alias k='sudo kubectl --kubeconfig=/etc/kubernetes/admin.conf'

k get applications -n argocd
k get deployment rag-api -n rag-dev \
  -o jsonpath='{.spec.template.spec.containers[0].image}{"\n"}'

for ENV in staging production
do
    echo "=== rag-$ENV ==="
    k get configmap release-status llmops-demo-release \
      -n "rag-$ENV" --ignore-not-found -o yaml
    k get networkpolicy,resourcequota -n "rag-$ENV"
    k get pods -n "rag-$ENV"
done
```

Source có `llmops-demo-release` với DEMO_GATE_RESULT=PASS, PROMOTION_STATUS=HOLD, RELEASE_ELIGIBLE=false tại cả staging/production. Runtime có thể khác nếu Application chưa sync. Dev đang pin image GHCR đã review; CI3 chỉ cập nhật release metadata và demo ConfigMaps, không tự đổi digest sang candidate mới. Argo CD có thể đồng bộ cấu hình dev và gây rollout sau commit. **Demo PASS không phải promotion thật.** Không tự sync/prune hoặc mở HOLD.

## 7. Observability, FinOps và SRE

### 7.1 Prometheus / Grafana

Mở http://localhost:19091/targets kiểm job rag-api và node-exporter; /rules xem alert. Grafana → dashboard RAG Observability / FinOps, Environment dev, Traffic class synthetic. Chọn thời gian có dữ liệu.

Trong Grafana Explore → Prometheus → Code (hoặc Prometheus Query):

```promql
sum(rate(rag_requests_total[5m]))
```

```promql
(sum(rate(rag_requests_total{outcome="ERROR"}[5m])) / clamp_min(sum(rate(rag_requests_total[5m])), 1e-9)) and on() (sum(rate(rag_requests_total[5m])) > 0)
```

```promql
histogram_quantile(0.95, sum by (le) (rate(rag_request_duration_seconds_bucket[5m])))
```

```promql
sum by (model, token_type) (rag_llm_tokens_total{usage_role="runtime"})
```

```promql
sum by (model) (increase(rag_llm_cost_usd_total{usage_role="runtime"}[1h]))
```

Lần lượt: Request rate, Error rate, P95 latency, token counter, chi phí token ước tính trong 1 giờ. No data không đồng nghĩa chi phí bằng 0. Minh chứng đã lưu: [Token](docs/evidence/observability/azure-claude/token-usage.json), [Cost](docs/evidence/observability/azure-claude/token-cost.json), [Targets](docs/evidence/observability/azure-claude/prometheus-targets.json).

### 7.2 Phoenix và Alertmanager

- Phoenix: mở http://localhost:16006, tìm trace của lượt hỏi có thật; xem rag.ask → embedding → retrieval → context → LLM generation. Trace lịch sử có thể mất theo retention/emptyDir.
- Alertmanager: http://localhost:19094, xem Alerts và receiver local-webhook. Không gây lỗi RAG nhằm tạo alert. Minh chứng synthetic alert chỉ xác nhận nhận/route, không chứng minh rule Prometheus tự firing.

### 7.3 Health probes và Qdrant (control-plane)

```bash
alias k='sudo kubectl --kubeconfig=/etc/kubernetes/admin.conf'

k get deployment rag-api -n rag-dev -o json | python3 -c '
import json,sys
d=json.load(sys.stdin)
for c in d["spec"]["template"]["spec"]["containers"]:
    if c["name"]=="rag-api":
        for name in ("startupProbe","livenessProbe","readinessProbe"):
            print(name, json.dumps(c.get(name)))
'
k get pods,pvc -n rag-dev -o wide
```

```bash
k exec -i -n rag-dev deployment/rag-api -c rag-api -- python - <<'PY'
import json, urllib.request
for path in ("/health/live","/health/ready"):
    with urllib.request.urlopen("http://127.0.0.1:8000"+path, timeout=10) as r:
        print(path, r.status, r.read().decode())
req=urllib.request.Request(
    "http://qdrant:6333/collections/bidding_prototype_v2_bkai_ec48164d5b2508de0aad/points/count",
    data=json.dumps({"exact":True}).encode(),
    headers={"Content-Type":"application/json"}
)
with urllib.request.urlopen(req, timeout=15) as r:
    count=json.load(r)["result"]["count"]
print("QDRANT_POINTS:",count)
assert count==21904
PY
```

Dữ liệu nghiệm thu: 405 tài liệu, 21.904 chunks/points, snapshot `ec48164d5b2508de0aad`. Kiểm probe, health và count không gọi LLM.

Kết quả đã lưu: [Recovery](docs/evidence/sre/nt548-sre-evidence/recovery.txt) (31 giây), [Rollback](docs/evidence/sre/nt548-sre-evidence/rollback.txt) (32 giây), [State sau rollback](docs/evidence/sre/nt548-sre-evidence/state-after-rollback.txt). Rollback đã nghiệm thu là Pod template cùng image; không khẳng định downgrade giữa hai image hoặc phục hồi Qdrant từ backup. Không cần gây lỗi/xóa Pod lại trong demo.

## 8. Evaluation và thực nghiệm (offline, WSL)

```bash
python3 -m json.tool docs/evidence/evaluation/local-quality-gate.json
python3 -m json.tool docs/evidence/evaluation/chunking/results/chunking-report.json
column -s, -t < docs/evidence/evaluation/chunking/results/chunking-summary.csv
```

| Minh chứng | Ý nghĩa |
| --- | --- |
| Dataset thiết kế 230 ca | 50 Dev, 50 CI, 100 Holdout, 30 Behavior; không đồng nghĩa đã chạy đủ 230 |
| Report lịch sử CI/Holdout/Behavior | 4 chỉ số RAGAS, phạm vi scored/refused ghi trong từng report |
| Ollama 40 ca | 37/40 contract PASS; 21/27 ca answerable scored, Faithfulness 0,5262; gate FAIL |
| Prompt mutant | Minh chứng gate phát hiện suy giảm Faithfulness |
| Top-K | So sánh ngữ cảnh, input tokens và trade-off retriever |
| Chunking offline | 3 cấu hình kích thước chunk, 5 câu lịch sử; không gọi Claude, không sửa Qdrant |

Đọc [results](llmops-model-eval-db-design/results/README.md), [biểu đồ](docs/evidence/evaluation/charts/) và [checklist nghiệm thu](docs/evidence/README.md). So sánh Haiku/Sonnet Judge là so sánh bộ chấm, không tự chứng minh generator nào tốt hơn. Các report lịch sử không xác nhận chất lượng của image mới. Không chạy batch trả phí để demo lại.

## 9. IaC và quản trị hạ tầng

Terraform được dùng để quản lý VM/mạng Azure; Ansible cấu hình OS và bootstrap Kubernetes; Argo CD quản lý ứng dụng bên trong cluster.

- [Terraform Azure](infrastructure/terraform/enviroment/azure/) (giữ tên thật `enviroment`).
- [Ansible Kubernetes](infrastructure/kubernetes/), [Ansible Jenkins](infrastructure/jenkins/).
- [Playbook maintenance Azure](infrastructure/kubernetes/ansible/playbooks/90-azure-maintenance.yml).
- [GitOps Azure dev](gitops/environments/azure-dev/), [observability](gitops/platform/observability/).

Không bắt buộc Terraform/Ansible để chạy demo. Nếu kiểm IaC, chạy trên máy giữ **đúng state** tương ứng ba VM:

```bash
TF="$PWD/infrastructure/terraform/enviroment/azure"
test -s "$TF/terraform.tfstate" && terraform -chdir="$TF" state list
terraform -chdir="$TF" validate
```

Nếu thiếu provider thì người quản trị init đúng version/lockfile; không tạo state mới. Khi review nhánh dọn Azure, sao lưu state ngoài Git trước và lập plan riêng đọc đúng state, subscription và biến hiện tại. Đặc biệt đối chiếu resource address SSD worker-2 (`jenkins_data` đã tạo trước đó so với tên trong nhánh review). Không import lại, state mv, apply hoặc destroy để sửa sự khác biệt chưa được duyệt. Việc dọn code AWS không đồng nghĩa xóa tài nguyên AWS hay Bedrock.

Inventory thật, SSH private key, Jenkins Agent secret, API token, kubeconfig và state giữ ngoài Git. Khôi phục cluster mới cần state và các dữ liệu/secret/KB artifact được bàn giao; không coi `terraform validate` hay file example là bằng chứng đã tái tạo toàn bộ.

## 10. Checklist demo bảo vệ

- [ ] Ba VM/ba Node Ready, PVC Bound; Jenkins Agent Online.
- [ ] Mở chatbot, health check; nếu được duyệt ngân sách, hỏi một câu có citation.
- [ ] Jenkins CI1 → CI2 → CI3: xem Console Output, test, Trivy, GHCR receipt và SHA.
- [ ] Quality Gate replay PASS/FAIL/ERROR, chứng minh regression không được phép promotion.
- [ ] Argo CD hiện trạng; staging/production HOLD.
- [ ] Grafana, Prometheus, Phoenix, Alertmanager: request, error, latency, trace, token, cost.
- [ ] Health probes, recovery/rollback đã nghiệm thu, Qdrant count 21.904.
- [ ] Trình bày report RAGAS, Prompt, Top-K, Chunking và giới hạn thực nghiệm.

Kết thúc: đóng các terminal tunnel bằng Ctrl+C; không tắt VM hoặc restart workload khi người khác còn dùng. Các VM/disk/IP có thể phát sinh chi phí; người quản trị quyết định lịch dừng riêng.

## 11. Tài liệu

- [Hướng dẫn local đầy đủ](README_LOCAL.md).
- [Hướng dẫn Azure và các minh chứng chi tiết trước cập nhật](README_AZURE.md) — ưu tiên tham số Jenkins và tên nhánh trong file hiện tại.
- [Tài liệu dự án](docs/README.md), [kiến trúc](docs/architecture/), [minh chứng](docs/evidence/).

**Phạm vi đã biết:** ứng dụng RAG dev, CI build/scan/publish, GitOps demo, đánh giá lịch sử, observability và recovery có minh chứng. Chưa xác nhận được candidate evaluation gắn đúng digest và promotion thật sang production, HA/SLO dài hạn hoặc khả năng tái tạo toàn bộ cụm mới. Cần kiểm tra live khi demo; mốc mã nguồn và kết quả cũ không bảo đảm trạng thái hiện tại.
