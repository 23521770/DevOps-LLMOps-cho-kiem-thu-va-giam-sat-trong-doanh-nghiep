# NT548 – Nhóm 5 | Hướng dẫn chạy dự án LLMOps trên Azure

> Nhánh triển khai: `feat/azure-deployment`. Tài liệu này dành cho cụm Azure hiện có, không phải quy trình dựng lại AWS. Không cần Ollama trên laptop để chạy chatbot hiện tại.
>
> Cập nhật theo cấu hình và minh chứng đã lưu ngày 18/12/2026. Trạng thái live cần kiểm tra lại trước khi demo.

## 1. Kiến trúc và phạm vi

- **Cloud / IaC:** Azure, ba VM Ubuntu 24.04 (control-plane, worker-1, worker-2), Kubernetes tự quản, containerd, Terraform và Ansible. Region trong Terraform Azure là `indiasouthcentral`; Bedrock chạy riêng tại Sydney `ap-southeast-2`.
- **RAG:** Frontend React/Vite/Nginx → RAG API → BKAI Vietnamese Bi-Encoder → Qdrant → Claude Haiku 4.5 AU qua Amazon Bedrock. Snapshot `ec48164d5b2508de0aad`: 405 tài liệu, 21.904 chunks.
- **CI/CD:** GitHub → Jenkins (controller trong cluster, agent `ci-linux-1` trên worker-2) → automated tests, Gitleaks, BuildKit, Trivy, GHCR → Argo CD triển khai manifest theo image digest.
- **Evaluation:** RAGAS, bộ dataset 230 ca, report lịch sử CI/Holdout/Behavior; Quality Gate phát hiện regression. Không cần chạy lại 40 câu Ollama hoặc 230 câu để demo report cũ.
- **Observability:** Prometheus, Grafana FinOps, Phoenix (OpenTelemetry), Node Exporter, Alertmanager và local webhook.
- **Release:** dev đã chạy; staging/production là foundation tách namespace/RBAC/quota/network policy, giữ HOLD. Chưa có candidate hiện tại được đánh giá và phê duyệt để promotion.

```mermaid
flowchart LR
    U[Người dùng] --> F[Frontend]
    F --> R[RAG API]
    R --> E[BKAI embedding]
    E --> Q[Qdrant]
    R --> B[Bedrock Claude AU]
    R --> P[Prometheus]
    P --> G[Grafana]
    P --> A[Alertmanager]
    R --> PH[Phoenix]
    D[Developer] --> GH[GitHub Azure branch]
    GH --> J[Jenkins agent worker-2]
    J --> T[Tests and Security Scan]
    T --> REG[GHCR candidate]
    GH --> CD[Argo CD]
    REG --> CD
    CD --> R
    J --> QG[Evaluation report and Quality Gate]
    QG --> HOLD[Promotion HOLD when not approved]
```

## 2. Điều kiện trước khi chạy

- Laptop Windows có WSL Ubuntu và Git, OpenSSH, Python 3. Azure CLI chỉ cần khi quản lý VM.
- Có private key hợp lệ `~/.ssh/nt548-azure` và kết nối Tailscale/đường mạng quản trị tới các VM. Không đưa key, token, mật khẩu, kubeconfig, inventory live hoặc Terraform state lên Git.
- Cụm hiện tại đã được bootstrap. Chỉ người vận hành có quyền được mở SSH và truy cập giao diện. Giữ các cổng forward ở localhost.

### 2.1. WSL – lấy code

Nếu chưa clone:

```bash
git clone --branch feat/azure-deployment \
  https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep.git
cd DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep
```

Nếu đã có repository ở laptop:

```bash
cd /mnt/c/Users/ADMIN/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep
git status --short
git switch feat/azure-deployment
git pull --ff-only origin feat/azure-deployment
```

Nếu có thay đổi local, review hoặc commit trước khi pull. Không reset hoặc xóa dữ liệu để đồng bộ.

### 2.2. Kiểm tra Azure VM (chỉ khi cần)

```bash
az account show -o table
az vm list -d -g NT548-AZURE-RG \
  --query '[].{Name:name,Location:location,Status:powerState}' -o table
```

Nếu VM đang dừng, xác nhận đúng subscription và ngân sách trước khi khởi động các VM đang dừng. **Các lệnh start có thể phát sinh chi phí compute; không tạo VM mới.**

```bash
az vm start -g NT548-AZURE-RG -n nt548-control-plane
az vm start -g NT548-AZURE-RG -n nt548-worker-1
az vm start -g NT548-AZURE-RG -n nt548-worker-2
```

Bỏ qua nhóm lệnh start nếu tất cả VM đã running.

### 2.3. WSL – cấu hình địa chỉ SSH

Các địa chỉ dưới đây là endpoint Tailscale của lab trong lần nghiệm thu; sửa nếu IP đã đổi.

```bash
export CP_HOST=100.71.65.15
export WORKER2_HOST=100.96.148.70
export SSH_KEY="$HOME/.ssh/nt548-azure"

test -r "$SSH_KEY"
ssh -i "$SSH_KEY" "ubuntu@$CP_HOST"
```

Trong control-plane:

```bash
alias k='sudo kubectl --kubeconfig=/etc/kubernetes/admin.conf'

k get nodes -o wide
k get applications -n argocd
k get pods -n rag-dev -o wide
k get pods -n observability
k get pods -n jenkins
k get pvc -n rag-dev
```

Kỳ vọng: ba node Ready, các workload cần demo hoạt động, các PVC Qdrant/Budget Ledger Bound. Job restore KB Completed là trạng thái thành công. Nếu Argo CD OutOfSync, xem Diff và revision trước khi Sync; không prune hoặc apply toàn bộ bootstrap AWS.

## 3. Mở giao diện dự án

### 3.1. WSL – mở tunnel chatbot và dashboard

Kiểm tra tunnel cũ trước; nếu cổng đang dùng và truy cập được thì dùng lại. Nếu cổng lỗi, đóng đúng terminal SSH cũ (Ctrl+C) hoặc kiểm tra PID bằng `ps -fp PID` rồi dừng riêng tiến trình đã xác nhận. Không kill toàn bộ SSH hay Jenkins agent.

```bash
ss -lntp | grep -E ':(8088|13001|19091|16006|19094|8447)\b' || true
```

Mở terminal WSL riêng, khai báo lại CP_HOST và SSH_KEY nếu chưa có. Giữ terminal chạy trong buổi demo.

```bash
export CP_HOST=100.71.65.15
export SSH_KEY="$HOME/.ssh/nt548-azure"

ssh -T -i "$SSH_KEY" \
  -o ExitOnForwardFailure=yes \
  -o ServerAliveInterval=30 \
  -L 127.0.0.1:8088:127.0.0.1:28088 \
  -L 127.0.0.1:13001:127.0.0.1:23001 \
  -L 127.0.0.1:19091:127.0.0.1:29091 \
  -L 127.0.0.1:16006:127.0.0.1:26006 \
  -L 127.0.0.1:19094:127.0.0.1:29094 \
  -L 127.0.0.1:8447:127.0.0.1:28443 \
  "ubuntu@$CP_HOST" 'sudo bash -s' <<'SH'
set -eu

k() {
    kubectl --kubeconfig=/etc/kubernetes/admin.conf "$@"
}

pids=()
trap 'kill "${pids[@]}" 2>/dev/null || true' EXIT
trap 'exit 0' INT TERM HUP

k -n rag-dev port-forward svc/rag-frontend 28088:80 & pids+=("$!")
k -n observability port-forward svc/grafana 23001:3000 & pids+=("$!")
k -n observability port-forward svc/prometheus 29091:9090 & pids+=("$!")
k -n observability port-forward svc/phoenix 26006:6006 & pids+=("$!")
k -n observability port-forward svc/alertmanager 29094:9093 & pids+=("$!")
k -n argocd port-forward svc/argocd-server 28443:443 & pids+=("$!")

wait -n
SH
```

Nếu một port-forward kết thúc vì Pod được thay thế, nhóm tunnel này sẽ kết thúc. Sau khi Pod Ready, mở lại tunnel; không restart workload để sửa xung đột cổng.

### 3.2. WSL – mở Jenkins HTTPS

Terminal WSL khác:

```bash
ssh -i ~/.ssh/nt548-azure \
  -o ExitOnForwardFailure=yes \
  -o ServerAliveInterval=30 \
  -L 127.0.0.1:8446:10.0.1.12:32080 \
  ubuntu@100.71.65.15 -N
```

| Giao diện | Địa chỉ |
|---|---|
| Chatbot RAG | [http://localhost:8088](http://localhost:8088) |
| Jenkins | [https://localhost:8446](https://localhost:8446) |
| Argo CD | [https://localhost:8447](https://localhost:8447) |
| Grafana FinOps | [http://localhost:13001/d/rag-observability-finops](http://localhost:13001/d/rag-observability-finops) |
| Prometheus | [http://localhost:19091](http://localhost:19091) |
| Phoenix | [http://localhost:16006](http://localhost:16006) |
| Alertmanager | [http://localhost:19094](http://localhost:19094) |

Đăng nhập bằng tài khoản của nhóm. Jenkins sử dụng HTTPS và CA nội bộ; với curl, dùng CA đã lưu, không tắt kiểm tra TLS:

```bash
curl -fsS --cacert "$HOME/.local/share/nt548/jenkins/cert.pem" \
  -o /dev/null -w 'JENKINS_HTTP=%{http_code}\n' \
  https://localhost:8446/login
```

## 4. Chạy và kiểm thử chatbot

### 4.1. Kiểm tra miễn phí (WSL)

Sau khi mở chatbot tunnel:

```bash
curl -fsS http://localhost:8088/healthz
curl -fsS http://localhost:8088/api/health/live
curl -fsS http://localhost:8088/api/health/ready
```

Readiness phải trả về snapshot đang phục vụ. Kiểm tra model hiện tại và Budget Ledger trên control-plane:

```bash
k exec -n rag-dev deployment/rag-api -c rag-api -- \
  printenv LLM_PROVIDER AWS_REGION BEDROCK_MODEL_ID

k exec -n rag-dev deployment/rag-api -c rag-api -- \
  python -m rag_prototype.bedrock_budget \
    --status --path /app/budget/bedrock.sqlite
```

Kỳ vọng: `bedrock`, `ap-southeast-2`, `au.anthropic.claude-haiku-4-5-20251001-v1:0`. Ledger giới hạn 1 USD và 10 lượt reservation (không reset ledger để kéo dài demo).

### 4.2. Demo một câu hỏi thực tế (tùy chọn, có thể mất phí)

Kiểm tra token Bedrock và ngân sách còn lại trước. Nếu đồng ý phát sinh phí, mở chatbot và nhập:

> Theo Khoản 2 Điều 183 Luật Doanh nghiệp số 68/2014/QH13, doanh nghiệp tư nhân có được phát hành chứng khoán không?

Lần smoke đã ghi nhận trạng thái ANSWERED, citation `[46751:ec48164d5b2508de0aad:262133:262207]`, lưu ý văn bản đã hết hiệu lực, độ trễ 3,15 giây. Đây là câu hỏi về snapshot lịch sử, không phải tư vấn pháp luật hiện hành.

Nếu không muốn gọi API, demo bằng minh chứng đã lưu và health check. Không chạy batch 40/230 câu.

### 4.3. Nếu Bedrock credential hết hạn

Chỉ cập nhật token khi có lỗi authentication/authorization, sau khi xác minh token mới thuộc đúng project và region Sydney. Secret `rag-provider-credentials` đã tồn tại; không lưu token vào Git hoặc hiển thị bằng lệnh get secret -o yaml. Trên control-plane, tắt shell xtrace nếu bật:

```bash
set +x
read -rsp 'Bedrock API key mới: ' BEDROCK_TOKEN; printf '\n'

printf '%s' "$BEDROCK_TOKEN" | python3 -c '
import sys, json, base64
token = sys.stdin.buffer.read()
assert token
print(json.dumps({"data": {
    "AWS_BEARER_TOKEN_BEDROCK": base64.b64encode(token).decode()
}}))
' | k patch secret rag-provider-credentials -n rag-dev \
    --type=merge --patch-file=/dev/stdin

unset BEDROCK_TOKEN
```

Chỉ sau khi patch thành công mới restart RAG API để nạp biến môi trường mới. Dev có một replica nên sẽ gián đoạn ngắn:

```bash
k rollout restart deployment/rag-api -n rag-dev
k rollout status deployment/rag-api -n rag-dev --timeout=600s
```

Kiểm tra Argo CD Diff nếu phát sinh annotation restart. Không xóa PVC, ledger hoặc collection. Không tạo token mới bằng tài khoản chưa được cấp quyền.

## 5. Jenkins CI, Quality Gate và GitOps

### 5.1. Kiểm tra agent (WSL)

```bash
ssh -i ~/.ssh/nt548-azure ubuntu@100.96.148.70 \
  'sudo systemctl is-active nt548-jenkins-agent nt548-buildkit; df -h /mnt/nt548-ci'
```

Nếu dịch vụ inactive, kiểm tra log trước. Nếu cả hai service và mount đã tồn tại đúng cấu hình, có thể khởi động lại dịch vụ đã cài trên worker-2:

```bash
ssh -i ~/.ssh/nt548-azure ubuntu@100.96.148.70 \
  'mountpoint -q /mnt/nt548-ci && sudo systemctl start nt548-buildkit nt548-jenkins-agent'
```

Jenkins → Manage Jenkins → Nodes → `ci-linux-1`: online, label `ci-linux`. Không khởi động agent trùng tên trên WSL.

### 5.2. Các job đã có

| Job | Cách demo |
|---|---|
| `ci-azure-ghcr` | Xem build 13 đã SUCCESS và artifact publication của RAG; tests, secret scan, Trivy, push digest |
| `ci-agent-smoke` / `ci-github-trigger` | Xem lịch sử kiểm toolchain và trigger |
| `ci-azure-local-gate` | Giữ kết quả FAIL cũ; gate chặn report 40 câu không đạt, không phải lỗi hệ thống |
| `ci-azure-evaluation` | Giữ lịch sử; không chạy lại batch Ollama |
| `ci-azure-bedrock-evaluation` (nếu đã tạo) | Không chạy thêm; giữ disabled hoặc PLAN_ONLY, không bật ALLOW_PAID |

Nếu cần demo chạy CI mới, dùng **Build with Parameters** của `ci-azure-ghcr`, chọn `PLAN_ONLY=true`, `IMAGE_KIND=both`. Chế độ này vẫn chạy kiểm tra/test nhưng không build/push image. Chế độ false thực hiện build, scan và push GHCR; tốn tài nguyên/registry, chỉ chạy khi cần candidate mới. Không phải thao tác tự động promotion. Có thể giữ kết quả build cũ mà không chạy bất kỳ job nào.

### 5.3. Replay Quality Gate offline tại WSL

Chạy từ gốc repository, không gọi LLM:

```bash
python3 ci/check-rag-quality.py --action replay | python3 -m json.tool
```

Kỳ vọng PASS/0 (baseline), FAIL/1 (regression), ERROR/2 (report thiếu ca); replay tổng thể PASS nghĩa là logic gate đúng, không phải release pass.

Kiểm report Ollama đã lưu mà không ghi đè verdict lịch sử:

```bash
REPO="$PWD"
(
    cd "$(mktemp -d)"
    rc=0
    python3 "$REPO/ci/check-local-runtime-gate.py" \
      "$REPO/docs/evidence/evaluation/local-quality-gate.json" || rc=$?
    echo "GATE_EXIT_CODE=$rc"
    test "$rc" -eq 1
)
```

Kỳ vọng FAIL vì runtime contract, RAGAS coverage và Faithfulness không đạt. Giữ gate đỏ làm bằng chứng.

### 5.4. Kiểm tra GitOps và Promotion HOLD (control-plane)

```bash
k get applications -n argocd
k get deployment rag-api -n rag-dev \
  -o jsonpath='{.spec.template.spec.containers[0].image}{"\n"}'

for ENV in staging production
do
    k get configmap release-status -n "rag-$ENV" -o yaml
done
```

Kỳ vọng dev sử dụng digest đã pin trong [overlay Azure](gitops/environments/azure-dev/kustomization.yaml). Staging/production giữ `PROMOTION_STATUS=HOLD`, `QUALITY_GATE=NOT_VERIFIED`, `APPROVED_RELEASE=NONE`. Không đổi thành PASS để demo.

Argo CD: mở application → kiểm Diff và source path → Sync đúng revision đã review, không prune tùy tiện. Không sync các manifest bootstrap AWS trên Azure. Chỉ promote khi có report gắn đúng candidate digest và được phê duyệt; chưa có nghiệm thu end-to-end của promotion như vậy.

## 6. Observability và FinOps

Trong Grafana chọn dashboard RAG Observability / FinOps, Environment dev, Traffic class synthetic. Điều chỉnh khoảng thời gian phù hợp dữ liệu còn giữ. Các truy vấn trong Prometheus hoặc Grafana Explore (Code mode):

```promql
sum by (model, token_type) (rag_llm_tokens_total{usage_role="runtime"})
```

```promql
sum by (model) (rag_llm_cost_usd_total{usage_role="runtime"})
```

```promql
sum(rate(rag_requests_total{outcome="ERROR"}[5m])) / clamp_min(sum(rate(rag_requests_total[5m])), 1e-9)
```

```promql
histogram_quantile(0.95, sum by (le) (rate(rag_request_duration_seconds_bucket[5m])))
```

- [Prometheus Targets](http://localhost:19091/targets) và [Rules](http://localhost:19091/rules): kiểm RAG API, node-exporter và alert.
- Phoenix: tìm trace theo trace ID từ câu trả lời. Trace Claude smoke trước đây: `41898ec6691ece090dfb7cc5310b68a7`. Nếu trace không còn do retention, dùng minh chứng cũ, không bắt buộc gọi lại.
- Alertmanager: xem alert và receiver đã cấu hình; không cần gây lỗi lại hệ thống chỉ để chụp ảnh.

Minh chứng Claude đã lưu: 2.824 input tokens, 180 output tokens, chi phí ước tính theo cấu hình 0,0040964 USD. Đây không phải hóa đơn AWS hoặc tổng chi phí cloud.

[Token usage](docs/evidence/observability/azure-claude/token-usage.json) · [Cost](docs/evidence/observability/azure-claude/token-cost.json) · [Targets](docs/evidence/observability/azure-claude/prometheus-targets.json).

Prometheus, Grafana và Phoenix hiện dùng emptyDir; khi Pod bị thay thế có thể mất dữ liệu giám sát/trace/thiết lập UI. Lưu minh chứng trước khi restart. Không xem No data là chi phí bằng 0. Screenshot trace Claude chưa được xác minh có trong Git ở lần audit; nếu có ảnh đã chụp, bổ sung vào thư mục evidence.

## 7. SRE và Recovery

Kiểm tra read-only trên control-plane:

```bash
k get pods -n rag-dev -o wide
k get pvc -n rag-dev
k get deployment rag-api -n rag-dev -o json | python3 -c '
import json,sys
d=json.load(sys.stdin)
for c in d["spec"]["template"]["spec"]["containers"]:
    if c["name"] == "rag-api":
        for name in ["startupProbe","livenessProbe","readinessProbe"]:
            print(name, json.dumps(c[name]))
'
```

Kiểm trạng thái KB mà không sinh câu trả lời:

```bash
k exec -i -n rag-dev deployment/rag-api -c rag-api -- python - <<'PY'
import json, urllib.request
for path in ["/health/live", "/health/ready"]:
    with urllib.request.urlopen("http://127.0.0.1:8000"+path, timeout=10) as r:
        print(path, r.status, r.read().decode())
request = urllib.request.Request(
    "http://qdrant:6333/collections/bidding_prototype_v2_bkai_ec48164d5b2508de0aad/points/count",
    data=json.dumps({"exact": True}).encode(),
    headers={"Content-Type":"application/json"}
)
with urllib.request.urlopen(request, timeout=15) as r:
    count = json.load(r)["result"]["count"]
print("QDRANT_POINTS:",count)
assert count == 21904
PY
```

Kết quả nghiệm thu đã lưu, không cần lặp sự cố trong buổi báo cáo:

| Bài kiểm thử | Kết quả |
|---|---|
| Xóa Pod RAG API, Kubernetes tự tạo Pod mới Ready | PASS, 31 giây |
| Readiness Probe cấu hình sai (HTTP 404) và rollback Deployment | PASS, 32 giây |
| Health sau rollback | Live/Ready HTTP 200 |
| Qdrant / snapshot | 21.904 points, cùng snapshot |
| Budget Ledger / PVC | Ledger giữ nguyên; PVC Bound |

Minh chứng: [Recovery](docs/evidence/sre/nt548-sre-evidence/recovery.txt), [Rollback](docs/evidence/sre/nt548-sre-evidence/rollback.txt), [State after rollback](docs/evidence/sre/nt548-sre-evidence/state-after-rollback.txt).

Rollback đã nghiệm thu là rollback cấu hình Pod template (cùng image), không phải downgrade giữa hai image. Kiểm thử Pod recovery không đồng nghĩa khôi phục Qdrant từ backup hoặc HA; chưa chứng minh SLO 28 ngày. Không chạy lại fault injection nếu đang demo chatbot.

## 8. Kết quả thực nghiệm có sẵn (không gọi Claude)

| Bộ đánh giá | Kết quả |
|---|---|
| Dataset thiết kế | 230 ca: 50 Dev, 50 CI, 100 Holdout, 30 Behavior |
| Haiku Judge, CI-50 | 41/50 scored; Faithfulness 0,8699; Answer Relevancy 0,6661; Context Precision 0,7825; Context Recall 0,9431 |
| Sonnet Judge, CI-50 | 41/50 scored; Faithfulness 0,9579; Answer Relevancy 0,6433; Context Precision 0,7886; Context Recall 0,9390 |
| Holdout-100 | 86 scored, 14 refused; Faithfulness 0,8811 |
| Behavior-30 | 21 PASS, 9 FAIL |
| Ollama local 40 ca | 37/40 contract PASS; 21/27 answerable được chấm RAGAS, Faithfulness 0,5262; gate FAIL |

Các điểm RAGAS trên là trung bình ca scored; không phải điểm toàn tập hoặc chứng nhận chất lượng của image Claude AU hiện tại. Báo cáo lịch sử có kết quả của 180 ca thuộc ba split CI/Holdout/Behavior, không khẳng định đã đánh giá đủ 230. Haiku/Sonnet ở bảng này là so sánh **LLM Judge**, không phải thử nghiệm đổi generator được kiểm soát.

- **Prompt mutant:** Faithfulness giảm từ 0,9778 xuống 0,3806 trên 5 ca; gate composite CI50 giảm 0,7134 → 0,6536, vượt ngưỡng drop cho phép 0,05 và FAIL.
- **Retriever:** Top-K=2 giảm 36,96% input tokens so với K=4 trên 5 ca pilot.
- **Chunking offline:** 5 câu lịch sử, 10 điều trích từ một văn bản, BKAI local, Top-K=4, overlap=32.

| Max tokens | Chunks | Chunking (s) | Embedding (s) | Citation coverage@4 | Context BKAI tokens TB |
|---:|---:|---:|---:|---:|---:|
| 128 | 52 | 0,482 | 9,899 | 100% | 236,8 |
| 192 | 45 | 0,267 | 9,014 | 100% | 238,0 |
| 224 | 43 | 0,202 | 9,454 | 100% | 238,0 |

Giữ baseline 224 tokens đang dùng: ít chunks nhất trong mẫu này, không giảm coverage quan sát. Đây là thực nghiệm truy xuất nhỏ trong RAM, citation cũ làm proxy chứ không phải gold label do người xác minh; tốc độ tìm kiếm trong RAM không phải độ trễ end-to-end. Token BKAI không phải token hóa đơn Claude. Không gọi LLM có phí và không thay đổi Qdrant.

Xem output thực nghiệm:

```bash
column -s, -t < docs/evidence/evaluation/chunking/results/chunking-summary.csv
python3 -m json.tool docs/evidence/evaluation/chunking/results/chunking-report.json
```

Nguồn: [Report lịch sử](llmops-model-eval-db-design/results/README.md), [Report local](docs/evidence/evaluation/local-quality-gate.json), [Report chunking](docs/evidence/evaluation/chunking/results/chunking-report.json), [Biểu đồ hiện có](docs/evidence/evaluation/charts/).

## 9. IaC và tái tạo môi trường

Đối với cụm hiện có, không chạy terraform apply để khởi động ứng dụng. Cấu hình nguồn:

- [Terraform Azure](infrastructure/terraform/enviroment/azure/) — đường dẫn `enviroment` là tên thực tế trong repo.
- [Ansible kiểm tra/bảo trì Azure](infrastructure/kubernetes/ansible/playbooks/90-azure-maintenance.yml).
- [GitOps Azure dev](gitops/environments/azure-dev/), [Frontend](gitops/apps/frontend/azure-dev/), [Observability](gitops/platform/observability/), [Qdrant](gitops/platform/qdrant/azure/), [bootstrap Azure](gitops/bootstrap/azure/).

Kiểm tra Terraform an toàn từ máy đang giữ state đúng dự án:

```bash
cd infrastructure/terraform/enviroment/azure
terraform init
terraform validate
terraform state list
```

Chỉ chạy plan sau khi xác minh state cũ, Azure subscription, region, biến SSH public key và admin SSH CIDR. Không apply nếu plan đề xuất destroy/replace các VM. README Terraform Day 1 có region East Asia lịch sử; ưu tiên cấu hình `variables.tf` và state thực tế (India South Central).

Lưu ý tái tạo: ổ CI 64 GiB và các thao tác Ansible agent Azure đã được người vận hành thực hiện trên worker-2, nhưng audit nhánh Azure chưa thấy file Terraform managed disk/attachment và playbook Azure agent 30/31 được commit. Cần đối chiếu và bổ sung các file cấu hình an toàn từ máy quản trị nếu yêu cầu tái tạo toàn bộ cụm mới từ Git. Không push state/credentials, không tạo lại disk hoặc VM hiện tại. Các secret, dữ liệu Qdrant, registry credentials và KB artifact phải được cung cấp theo quy trình bàn giao riêng.

## 10. Kịch bản demo cuối kỳ (khuyến nghị)

1. Kiểm node, workload, PVC và Argo CD (3 node Ready).
2. Mở chatbot → health checks; nếu ngân sách được duyệt, hỏi một câu có citation.
3. Mở Jenkins: build đã SUCCESS, tests/Trivy và publication digest; không bắt buộc build lại.
4. Trình bày RAGAS report lịch sử và gate replay PASS/FAIL/ERROR; mở job đỏ local-gate để chứng minh phát hiện không đạt.
5. Mở Grafana, Prometheus, Phoenix và Alertmanager: đọc request, latency, error, token, cost và trace.
6. Mở log Recovery 31 giây, Rollback 32 giây và kiểm Qdrant hiện tại.
7. Trình bày thực nghiệm Prompt, Top-K, Chunking và so sánh judge.
8. Kết luận dev đã triển khai, staging/production HOLD, vòng Develop → Evaluate → Deploy (dev có review) → Monitor → Improve; không khẳng định production release hoặc HA đã hoàn thành.

Khi kết thúc, đóng các terminal tunnel bằng Ctrl+C (không ảnh hưởng Pod). Nếu không cần chạy VM nữa, người quản trị có thể cân nhắc deallocate sau khi lưu minh chứng và kiểm tra ảnh hưởng; disk/IP có thể vẫn phát sinh phí. Không terminate/xóa tài nguyên.

## 11. Phạm vi nghiệm thu và giới hạn

Các chức năng cốt lõi đủ minh chứng demo: Azure RAG, CI build/scan/push, GitOps dev, report RAGAS và gate replay, observability/token/cost, Kubernetes recovery/rollback, thực nghiệm chunking offline. Những điểm không được xem là đã nghiệm thu: candidate quality gate gắn đúng digest Claude AU và promotion tự động, đánh giá generator đối chứng quy mô đầy đủ, HA/SLO dài hạn, phục hồi Qdrant từ backup, và tái tạo trọn vẹn cụm Azure mới từ Git khi cấu hình disk/agent còn thiếu. Các kết quả quá khứ được lưu làm evidence, không tự động đảm bảo mọi dịch vụ đang hoạt động ở thời điểm đọc tài liệu.
