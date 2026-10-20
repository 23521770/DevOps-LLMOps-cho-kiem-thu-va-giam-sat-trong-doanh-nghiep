> Bản thiết kế trước yêu cầu ba môi trường ngày 20/10/2026. Giữ nội dung để đối chiếu; liên kết được chỉnh theo vị trí archive. Không dùng schema/ngưỡng/flow cũ này làm contract triển khai hiện hành. Đọc [CI/CD hiện hành](../engineering/devsecops/ci-cd-design.md) và [thiết kế môi trường](../architecture/environments.md).

# Thiết kế Git workflow CI CD và GitHub Actions

> **Trạng thái 16/10/2026:** đây là thiết kế, không phải trạng thái workflow trên main. CI hiện chỉ cài pytest/chạy pytest và còn lỗi import; security/evaluation/deploy là khung. `ci.quality_gate` chưa có trong snapshot này dù root tests còn tham chiếu. Policy/schema trong tài liệu vẫn cần đồng bộ với RAG trước triển khai. Xem [audit mới](../evidence/reports/project-audit-2026-10-16.md); cloud áp dụng [Free plan/$200](../architecture/aws-account-constraints.md).

## 1. Mục tiêu và quyết định

Thay đổi code, prompt, chunking, retriever hoặc model phải được kiểm thử và đánh
giá trước khi triển khai. Mỗi phiên bản cần truy ngược được commit, dataset,
cấu hình RAG, evaluator, kết quả gate và image digest. Luồng vận hành là
Develop -> Evaluate -> Deploy -> Monitor -> Improve.

Phạm vi GĐ1 là chốt thiết kế và giao diện tích hợp. App RAG, cloud, evaluator,
Argo CD và hệ thống monitoring chưa được dựng bằng bộ bàn giao này.

| Hạng mục | Quyết định đề xuất | Lý do |
| --- | --- | --- |
| Git | main + nhánh ngắn + PR | Ít nhánh dài, dễ tích hợp cho nhóm 5 người |
| Merge | Squash merge | Một commit cho một thay đổi đã review |
| Runtime | Python 3.12, Docker linux/amd64 | Giao diện ban đầu cho RAG; Lân và Phú cần xác nhận |
| Registry | AWS ECR, tag bằng commit SHA | Khớp hướng AWS trong kế hoạch; triển khai dùng digest |
| Deployment | PR manifest rồi Argo CD sync | Phúc Phan quản lý GitOps, CI không cần kubeconfig |
| Authentication | GitHub OIDC tới AWS | Không lưu AWS access key dài hạn trong Actions |
| Evaluation | RAGAS qua module evaluation.run | Phú chọn model, Vector DB, metrics và adapter |
| Observability | Phoenix/MLflow + Prometheus/Grafana | Đối chiếu chất lượng, latency, token, error và cost |

Nếu hạ tầng chốt ECS/VM thay vì Kubernetes, phải đổi tầng CD tương ứng; không
thể bật Argo CD chỉ bằng cách đưa manifest này lên một máy Docker. AWS ở đây là
hướng kiến trúc của đề tài, không phải yêu cầu tạo tài nguyên tính phí ngay.

## 2. Git workflow

```mermaid
flowchart LR
  I[Issue và tiêu chí nghiệm thu] --> B[Nhánh từ main]
  B --> PR[Pull request]
  PR --> CI[Lint test security build]
  CI --> R[Reviewer và CODEOWNERS]
  R --> M[Squash merge vào main]
  M --> E[Evaluation trên commit vừa merge]
  E --> G{Quality gate}
  G -->|Không đạt| F[Sửa trên nhánh mới]
  F --> PR
  G -->|Đạt| A[Publish image và PR GitOps]
```

### Quy tắc nhánh và commit

- `main`: code đã review; không push trực tiếp, không force push hoặc xóa nhánh.
- `feat/rag-retriever`, `fix/evaluation-timeout`, `ci/security-gate`,
  `infra/ecr-oidc`, `docs/git-workflow`: nhánh ngắn, gắn issue, mục tiêu 1-3 ngày.
- `deploy/staging/<run-id>-<attempt>`: nhánh manifest được Actions tạo.
- Commit theo Conventional Commits: `feat(rag): add reranking`,
  `fix(eval): reject incomplete scores`, `ci: scan container before publish`.
- PR có mục tiêu, phạm vi, cách test, thay đổi config/dataset, rủi ro và rollback.
- Rebase nhánh cá nhân nếu cần; không viết lại lịch sử nhánh đang dùng chung.
- Không tạo nhánh develop dài hạn vì staging là môi trường, không phải nhánh code.

### Ruleset cho main

1. Bắt buộc PR, tối thiểu 1 reviewer; người viết không tự duyệt.
2. Bắt buộc CODEOWNERS review, dismiss approvals khi có commit mới, resolve
   conversations và check `ci-gate` thành công trên commit mới nhất.
3. Giới hạn merge cho maintainer; tắt force push và bypass thông thường.
4. Workflow/security/IAM/production manifest cần thêm một người review độc lập.
   Điền CODEOWNERS bằng tài khoản có quyền write thực tế, không dùng tên hiển thị.
5. Nếu bật merge queue, thêm event `merge_group` vào CI và kiểm thử trước khi áp
   dụng. Mẫu hiện tại không giả định nhóm đang dùng merge queue.

Evaluation trực tuyến có khóa LLM chạy sau merge, trước publish/deploy. Do đó
`main` đạt kiểm thử code không đồng nghĩa mọi commit đã đạt chất lượng RAG.
Một commit không đạt evaluation không được triển khai; sửa bằng PR tiếp theo.
PR vẫn phải có unit test không gọi model thật cho thay đổi RAG.

## 3. Cấu trúc repository đích

```text
.github/workflows/ci.yml
.github/workflows/evaluate.yml
.github/workflows/release.yml
.github/PULL_REQUEST_TEMPLATE.md
.github/CODEOWNERS
.github/dependabot.yml
app/
tests/
evaluation/run.py
evaluation/datasets/regression.jsonl
evaluation/baseline.json
evaluation/quality-policy.json
ci/quality_gate.py
gitops/environments/staging/deployment.json
gitops/environments/production/
infra/terraform/
prompts/
Dockerfile
requirements.lock
requirements-dev.lock
```

Dataset, prompt và cấu hình nhỏ được version bằng Git. Tài liệu doanh nghiệp
nhạy cảm, vector index và dataset lớn nằm ngoài Git trong kho có kiểm soát
truy cập. Git chỉ giữ metadata/version/hash. Không upload nội dung hỏi đáp,
tài liệu nội bộ hoặc khóa API trong Actions artifact/log.

## 4. CI CD flow

```mermaid
flowchart TD
  PR[PR vào main] --> L[Lint format unit test coverage]
  PR --> S[SAST Bandit và SCA pip-audit]
  PR --> D[Docker build và Trivy scan]
  L --> C{ci-gate}
  S --> C
  D --> C
  C --> REVIEW[Review rồi merge]
  REVIEW --> MAIN[Push main]
  MAIN --> RECHECK[Gọi cùng CI trên SHA main]
  RECHECK --> EVAL[Environment evaluation và chạy regression]
  EVAL --> Q{Quality gate và baseline}
  Q -->|Đạt| LOAD[Load lại image đã build và scan]
  LOAD --> OIDC[OIDC vào AWS ECR]
  OIDC --> PUSH[Push tag SHA và ghi digest]
  PUSH --> GITOPS[PR staging manifest trỏ digest]
  GITOPS --> APPROVE[Review và merge manifest]
  APPROVE --> ARGO[Argo CD sync staging]
  ARGO --> SMOKE[Readiness smoke test và monitoring]
  SMOKE --> PROD[PR production cùng digest và phê duyệt]
  Q -->|Không đạt hoặc lỗi| STOP[Dừng publish và deploy]
  PROD --> MON[Monitor quality latency token error cost]
  MON --> ISSUE[Issue cải thiện hoặc rollback]
```

### Sự kiện và quyền

| Workflow | Trigger | Secrets/quyền | Kết quả |
| --- | --- | --- | --- |
| ci.yml | pull_request, workflow_call | contents read; không khóa LLM/AWS | ci-gate, coverage, image đã scan |
| evaluate.yml | workflow_call từ release/main | environment evaluation; LLM_API_KEY | báo cáo tối giản và gate |
| release.yml | push main, trừ thay đổi chỉ gitops/docs | OIDC tại registry; token PR tại staging | image ECR và PR staging |
| Production promotion | PR manifest được duyệt sau staging | owner production/Argo RBAC | cùng digest, không rebuild |

CD mẫu hoàn thành tới việc **mở PR staging**. Việc merge PR, Argo CD sync,
smoke test và production promotion phải được nhóm cấu hình và nghiệm thu.
Không gọi thao tác mở PR là deploy thành công.

Không dùng `pull_request_target` để checkout/chạy code PR. PR fork chỉ chạy
kiểm thử không bí mật; không tự động cấp khóa cloud hoặc LLM cho fork.
Chưa dùng self-hosted runner cho PR chưa được tin cậy.

### Gate bắt buộc

| Gate | Điều kiện ban đầu | Khi lỗi |
| --- | --- | --- |
| Lint/format | Ruff check và format check thành công | Dừng PR merge |
| Unit | pytest thành công, coverage >= 80% | Dừng PR merge |
| SAST | Bandit severity high, confidence medium trở lên không có lỗi | Dừng PR merge |
| SCA | pip-audit không còn advisory chưa được xử lý | Dừng PR merge |
| Container | Trivy HIGH/CRITICAL = 0; scanner lỗi cũng thất bại | Không publish |
| Evaluation | Đủ case, đủ metric, đúng SHA/dataset/evaluator, đạt policy | Không publish/deploy |
| Staging | Argo Healthy/Synced và smoke test đạt | Không promote production |

Các ngưỡng chất lượng/coverage là **đề xuất ban đầu**, chưa phải kết quả thực
nghiệm của nhóm. Ngoại lệ security phải có owner, issue, ngày hết hạn và PR
review; không thêm `continue-on-error` hoặc bỏ qua scanner để pipeline xanh.

## 5. Hợp đồng evaluation và quality gate

CLI yêu cầu từ Phú:

```sh
python -m evaluation.run \
  --dataset evaluation/datasets/regression.jsonl \
  --output reports/evaluation.json \
  --commit-sha "$GITHUB_SHA" \
  --max-cases 30 --max-cost-usd 1.0

python ci/quality_gate.py \
  --report reports/evaluation.json \
  --baseline evaluation/baseline.json \
  --policy evaluation/quality-policy.json \
  --dataset evaluation/datasets/regression.jsonl \
  --expected-commit "$GITHUB_SHA"
```

Evaluator cần thực thi budget trước/trong lúc gọi model, không chỉ ghi cost
sau khi đã chi tiền. CLI giới hạn không được coi là đã triển khai cho tới khi
module evaluation.run của Phú có kiểm thử budget/timeout/retry.

Báo cáo JSON bắt buộc:

```json
{
  "status": "completed",
  "commit_sha": "<40 hex>",
  "dataset_sha256": "<SHA256 của bytes dataset đã chạy>",
  "judge_id": "<model evaluator và phiên bản>",
  "configuration_id": "<hash model prompt chunking retriever>",
  "cases": [
    {
      "id": "case-001",
      "status": "ok",
      "faithfulness": 0.90,
      "answer_relevance": 0.85,
      "context_precision": 0.80,
      "context_recall": 0.80,
      "latency_ms": 1500,
      "cost_usd": 0.002
    }
  ]
}
```

Số trong ví dụ chỉ minh họa schema, không là kết quả RAG thật. Không đưa answer,
question, context có thông tin nhạy cảm vào báo cáo CI này.

Policy ban đầu: ít nhất 30 case; mean Faithfulness >= 0.85, Answer Relevance >=
0.80, Context Precision/Recall >= 0.70; p95 latency <= 5000 ms; tổng cost <=
1 USD/run. Giảm tuyệt đối mỗi mean không quá 0.03 so với baseline.

Gate tự tính từ case thay vì tin summary. NaN, null, duplicate ID, metric ngoài
[0,1], case lỗi, thiếu baseline hoặc khác dataset/judge đều làm gate thất bại.
So sánh baseline yêu cầu cùng tập case ID. Baseline được Phú tạo và nhóm review
trước lần release đầu; thay baseline cần PR và giải thích, không tự thay sau
mỗi lần chạy vì sẽ che suy giảm chất lượng.

Dataset regression cho mẫu này gồm đúng 30 case có ID duy nhất. Gate đối chiếu
toàn bộ ID trong JSONL với cả report và baseline, không cho bỏ case khó. Nếu
tăng dataset, phải tăng budget/max-cases và review policy cùng một PR.
Artifact chỉ lưu summary do gate tính, không upload report evaluator thô.

Nondeterminism: cố định dataset, cấu hình model/judge và tham số sampling khi
provider hỗ trợ; báo cáo nêu các giới hạn tái lập. Không chỉ chạy lại đến khi
đạt. GĐ6 bổ sung benchmark lặp, khoảng biến thiên và experiment tracking.

## 6. Environments variables và secrets

| Phạm vi | Tên | Người cung cấp |
| --- | --- | --- |
| Repository variable | TRIVY_IMAGE | Vân; image scanner đã duyệt, ghim @sha256 |
| Environment evaluation secret | LLM_API_KEY | Phú/maintainer; khóa riêng cho evaluation, giới hạn quota |
| Environment registry variable | AWS_ROLE_ARN, AWS_REGION, AWS_ACCOUNT_ID, ECR_REPOSITORY | Lân |
| Environment staging secret | GITOPS_PR_TOKEN: fine-grained PAT của bot, chỉ repo đích, Contents/PR write, có hạn dùng | Vân và Phúc |
| staging settings | CODEOWNERS, approvers và branch restriction main | Vân và Phúc |
| production settings | Reviewers và branch restriction main | Phúc/maintainer |

Environments phải chỉ cho nhánh main triển khai; evaluation có required reviewer
nếu ngân sách API chưa được cấp. Khả năng protection rules phụ thuộc gói GitHub
và visibility repository, cần kiểm tra trên repo thật. Nếu tính năng không có,
không tuyên bố đã có approval gate: dùng PR được review và quyền IAM/Argo thực tế.

Mẫu dùng GITOPS_PR_TOKEN để PR bot tự kích hoạt CI. Theo tài liệu GitHub hiện tại,
PR tạo/cập nhật bằng GITHUB_TOKEN có thể cần người có quyền write bấm phê duyệt
workflow trước khi chạy; không giả định required checks đã tự chạy. Token bot
không được bypass ruleset, không có quyền quản trị hay đọc secrets. Ưu tiên đổi
sang GitHub App installation token ngắn hạn khi nhóm có App và bước cấp token.
Không lưu installation token cố định vì token đó hết hạn nhanh.

AWS role chỉ có quyền ECR cần thiết trên repository RAG; GetAuthorizationToken
có resource `*` theo API nhưng quyền upload/get image giới hạn repo ARN. Trust
OIDC kiểm tra audience sts.amazonaws.com và subject đúng
`repo:OWNER/REPO:environment:registry`. Không dùng wildcard mọi repository.
Runner ngoài registry job không có AWS credentials.

Actions trong mẫu ghim full commit SHA. Dependabot tạo PR cập nhật, không tự
merge. Mẫu dùng các commit đã xác minh từ upstream, không tuyên bố đây là bản
release mới nhất. Review cả dependency/action lồng nhau khi nâng phiên bản.
TRIVY_IMAGE phải là digest được kiểm tra từ registry của nhà phát hành; không
dùng tag latest hoặc Dockerfile base image thay đổi không kiểm soát.

## 7. Image GitOps rollout và rollback

CI trên main build một image, scan image đó và lưu artifact. Publish job tải
artifact trong **cùng workflow run**, không tải artifact của PR khác hoặc build
lại. ECR bật immutable tags. Manifest dùng `repository@sha256:...`, không latest.
Mỗi release lưu commit SHA, image ID/digest, run ID và evaluation artifact.

Mẫu chưa tự xử lý rerun khi tag SHA đã tồn tại trong ECR immutable: publish sẽ
thất bại thay vì ghi đè image. Khi tích hợp, cần đối chiếu digest đã lưu để
resume promotion có kiểm soát; không tắt immutable tags để chạy lại cho qua.
Concurrency không phải hàng đợi đảm bảo giữ mọi commit; GitHub có thể thay thế
run đang pending. Nhóm ưu tiên release trạng thái main mới nhất và kiểm tra
run/SHA cụ thể khi nghiệm thu.

Mẫu CD mở PR cập nhật container `rag-api` trong manifest JSON staging. Argo CD
theo dõi thư mục `gitops/environments/staging`. Thay đổi chỉ gitops/docs không
kích hoạt release mới, tránh vòng lặp deploy PR -> build -> deploy PR.

Production: chỉ promote digest đã qua staging; PR production cần người độc lập
duyệt, Argo RBAC giới hạn người sync. Phúc bổ sung kiểm tra rollout/readiness,
smoke test truy vấn RAG và quan sát SLO trước khi đánh dấu deployment thành công.

Rollback: revert commit manifest về digest trước đã biết tốt, merge PR khẩn có
review, để Argo sync rồi xác nhận health và chất lượng. Không rebuild phiên bản
cũ. Backup/migration tương thích là điều kiện trước rollback database/vector
index; rollback image không tự khôi phục dữ liệu. Ghi sự cố, nguyên nhân, phiên
bản và kết quả phục hồi vào issue.

## 8. Bàn giao theo nhóm và giai đoạn

| Người | GĐ1 bàn giao cho CI CD | Giai đoạn tích hợp |
| --- | --- | --- |
| Tường Vân | Workflow, gate, PR/ruleset, security policy | GĐ2 build/test; GĐ3 SAST/SCA; GĐ4 Trivy; GĐ5 CI/CD; GĐ6 gate; GĐ7-8 báo cáo |
| Lân | Docker interface, ECR repo, AWS OIDC/IAM, compute architecture | GĐ3-4 docker/hạ tầng; GĐ5 backup |
| Trần Phú | evaluator CLI/schema, metric definitions, dataset/baseline | GĐ4 RAGAS/dataset; GĐ5 automated evaluation; GĐ6 benchmark |
| Kiệt | Trace/version tags, dashboard metrics và cost signals | GĐ2 Phoenix; GĐ3-4 metrics; GĐ5-6 token/cost |
| Phúc Phan | Health endpoints, Argo paths/RBAC, rollout và rollback | GĐ2 health; GĐ4 SLO; GĐ5 GitOps; GĐ6 chaos |

Không tự đổi ngày deadline: Excel có các ngày bị diễn giải tháng/ngày khác
nhau. Nhóm cần xác nhận lại lịch, nhất là GĐ1/GĐ2/GĐ5/GĐ6.

## 9. Tiêu chí nghiệm thu thiết kế GĐ1

1. Nhóm thống nhất nhánh, review, merge và rollback policy.
2. Có workflow mẫu với CI không bí mật và release/evaluation được tách quyền.
3. Có hợp đồng evaluator, gate chạy được và test các ca lỗi quan trọng.
4. Có danh sách cấu hình GitHub/AWS và owner chịu trách nhiệm.
5. Thể hiện rõ CI pass, evaluation pass, image publish và deployment healthy là
   các kết quả khác nhau. Chưa có app/cloud thì không ghi hoàn thành CI/CD online.

## 10. Nguồn kỹ thuật

- GitHub Flow: https://docs.github.com/en/get-started/using-github/github-flow
- Reusable workflows: https://docs.github.com/en/actions/sharing-automations/reusing-workflows
- Trigger bằng token: https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow
- GitHub environments: https://docs.github.com/en/actions/deployment/targeting-different-environments/using-environments-for-deployment
- AWS OIDC: https://docs.github.com/en/actions/security-for-github-actions/security-hardening-your-deployments/configuring-openid-connect-in-amazon-web-services
- Action hardening: https://docs.github.com/en/actions/security-for-github-actions/security-guides/security-hardening-for-github-actions
- Argo CD automated sync: https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/
- RAGAS metrics: https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/
- Scanner upstream: https://github.com/aquasecurity/trivy
- Action commit refs: https://github.com/actions/checkout/commit/11bd71901bbe5b1630ceea73d27597364c9af683
