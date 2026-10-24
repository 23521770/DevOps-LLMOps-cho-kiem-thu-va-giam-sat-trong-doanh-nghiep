# Thiết kế CI/CD cho dev, staging và production

**Cập nhật:** 20/10/2026. **Trạng thái:** Draft contract triển khai; chưa cài workflow trong lần sửa docs. Vân sở hữu CI/security; Phú evaluator/RAG; Lân registry/identity/foundation; Phúc Argo/rollout; Kiệt observability/cost.

**Triển khai 23/10/2026:** workflow, gate, Dockerfile, GitOps skeleton và Terraform `ci-delivery` đã có code theo contract này; xem [luồng đã triển khai](pipeline.md). Phần còn mở (evaluator, ngưỡng gate, Argo CD, apply AWS) ghi ở mục 4 của trang đó.

Nguồn thống nhất là [thiết kế ba môi trường](../../architecture/environments.md): một cluster Kubernetes tự quản lý trên ba EC2 tổng cộng, ba app namespaces `rag-dev`, `rag-staging`, `rag-production`; không EKS. Production là môi trường demo/người dùng thử có kiểm soát, chưa có cam kết HA thương mại.

## 1. Hiện trạng và điều chỉnh

Rà source ngày 20/10: `ci.yml` cài pytest rồi chạy tests; security/evaluation/deploy còn là placeholder. Compose là cấu hình local. Chưa có IaC/GitOps/evaluator/gate tích hợp để chứng minh flow dưới đây chạy được. Không chạy lại tests ứng dụng trong lần audit docs; lỗi import là kết quả lịch sử của [audit 16/10](../../evidence/reports/project-audit-2026-10-16.md).

Bản cũ thiếu dev triển khai, evaluation trước publish chưa khớp candidate theo digest, schema `cases[]`/30 case/1 USD chưa thống nhất RAG. Giữ nguyên nội dung để đối chiếu trong [archive](../../archive/ci-cd-design-before-three-environments-2026-10-20.md), chỉ chỉnh relative links theo vị trí. Contract/ngưỡng hiện hành theo kiến trúc và pilot Phú/Vân; không thêm schema cạnh tranh.

## 2. Git workflow và cấu trúc đích

`main` chứa code đã review, chưa đồng nghĩa mọi commit được duyệt phát hành. Nhánh ngắn `feat/`, `fix/`, `ci/`, `infra/`, `docs/`, PR gắn issue/acceptance; không cần ba nhánh code dài hạn cho ba môi trường. Promotion dùng PR sửa path môi trường tương ứng.

```text
.github/workflows/ci.yml             # PR/reusable checks không secrets cho untrusted code
.github/workflows/candidate.yml      # trusted main: build/scan/publish một candidate
.github/workflows/evaluate.yml       # trusted digest + manifest/policy/budget
.github/workflows/promote.yml        # validate evidence, mở PR env đích
gitops/bootstrap/                   # root Apps/AppProjects, maintainer review
gitops/platform/                    # guard policies/platform apps
gitops/apps/rag/base/
gitops/environments/dev/
gitops/environments/staging/
gitops/environments/production/
contracts/                          # candidate/release/deployment/evaluation schemas
evaluation/                         # harness, manifests, baseline/policy
ci/                                 # validators/gate/promotion checks
infra/environments/shared/          # một foundation/state, không ba cluster
```

Đây là cây/tên đề xuất, chưa tồn tại đầy đủ trong source. Khi implement phải map workflow names hiện có, tránh hai pipeline cùng publish/ghi GitOps. Ruleset đề xuất: PR, required checks mới nhất, review độc lập, CODEOWNERS theo path, dismiss stale approval, không force push/bypass thông thường. Workflow/IAM/policy/production cần reviewer đúng trách nhiệm; kiểm tra enforcement theo repo plan/visibility thật.

## 3. Flow và ranh giới gate

```mermaid
flowchart TD
  PR["Source PR: lint / unit / contract / security"] --> REVIEW["Review và merge main"]
  REVIEW --> BUILD["Recheck main SHA, build/scan candidate một lần"]
  BUILD --> REG["ECR digest + candidate descriptor"]
  REG --> DEV["PR dev → Argo → smoke/version"]
  DEV --> EVAL["Trusted isolated evaluator: digest + KB + baseline/policy"]
  EVAL --> GATE{"PASS / FAIL / ERROR"}
  GATE -->|"FAIL / ERROR"| HOLD["Giữ staging/production; lưu lý do và case lỗi"]
  GATE -->|PASS| STG["PR staging → Argo → prepare data / rollout / acceptance"]
  STG --> APPROVE["PR production: cùng candidate + staging evidence + reviewer độc lập"]
  APPROVE --> PROD["Merge được duyệt → Argo production → verify và quan sát"]
  PROD --> FEEDBACK["Telemetry / incident / feedback → issue / regression case"]
```

Dev tích hợp nội bộ candidate đã qua code/security checks. Quality gate ngăn promotion staging/production; publish ECR hoặc deploy dev chưa chứng minh chất lượng RAG. Evidence tách `candidate-published`, `dev-smoke-passed`, `quality-PASS`, `staging-accepted`, `production-deployed`.

| Bước | Trigger/quyền | Điều kiện và evidence |
|---|---|---|
| PR CI | PR/main reusable checks; contents read, không cloud/model secrets cho untrusted PR | Lint/unit/contract/security; lỗi chặn merge |
| Candidate | Trusted main; OIDC role ECR tối thiểu | Build/scan chính image được publish; digest/source/provenance |
| Dev | PR overlay dev, Argo pull sau merge | Smoke/schema/version; lỗi dừng candidate path |
| Evaluation | Trusted digest/KB/dataset/baseline/policy/budget | Report và PASS/FAIL/ERROR; lỗi không promote |
| Staging | PR chỉ sau PASS | Prepare dữ liệu riêng, rollout, query/version, runtime acceptance |
| Production | Staging accepted + PR review độc lập | Cùng digest/fingerprint/KB content; smoke/observation outcome |

Trusted evaluator dựng DB tạm, không ghi DB ba môi trường. CI không có kubeconfig hoặc quyền sửa live Deployment chỉ để promotion. Argo sync ứng dụng; smoke/query private do Job/prober nội bộ, CI lấy evidence qua kho được phép. Không mở DB/Argo API public để runner gọi thuận tiện.

## 4. Identity, schema và policy thống nhất

Build một lần trên trusted source; scan chính image đó, push ECR rồi evaluate/deploy bằng `repository@sha256:...`. Tag SHA để tra cứu, immutable policy phù hợp. Rerun kiểm digest/provenance, không ghi đè hoặc rebuild rồi gọi là cùng artifact. PR build và main candidate có thể khác nhau; chỉ candidate main đã chọn đi qua evaluation/promotion.

| Record | Contract đích |
|---|---|
| Candidate | Source/digest/mode real-mock, semantic RAG config hash, prompt/model/embedding/retrieval, KB content manifest |
| Evaluation | Candidate, dataset/split/hash/case IDs, baseline cùng scoring config, judge/evaluator/rubric, policy hash, samples/errors/usage/latency/cost scope |
| Gate | Report/hash/expected identity, validation result, PASS/FAIL/ERROR và lý do; exit 0 chỉ khi PASS |
| Approved release | Candidate + evaluation decision bất biến; không sửa report cũ để hợp thức release |
| Deployment binding/record | Env/namespace/URLs/target collection/Secret refs/resources/effective config checksum, GitOps revision, approval/staging refs, outcome/time |

Tên field/schema version cần Phú/Vân review trong một schema; xem [overview §9–10](../../architecture/overview.md#9-evaluation-baseline-và-quality-gate) và [identity theo env](../../architecture/environments.md#52-identity-nào-đi-qua-các-môi-trường). Chưa có schema/code mới trong task này. URLs/collection names/Secret refs có thể khác theo binding; semantic candidate/KB content được promote giữ nguyên. Prepare-data Job verify artifact, không re-crawl nguồn mutable hoặc dùng chung writable PVC.

Quality policy chốt sau pilot: required cases/metrics, baseline compatibility, allowed regression, budget/timeout và handling unknown. Số 30 case/1 USD/ngưỡng cũ chỉ là mẫu đã archive, không phải policy hiện hành. Budget tham chiếu [AWS constraints](../../architecture/aws-account-constraints.md). Split Dev/CI/Holdout khác ba app env; không dùng holdout để liên tục tinh chỉnh.

| Decision | Ý nghĩa | Ảnh hưởng |
|---|---|---|
| PASS | Đủ evidence hợp lệ, đúng identity và đạt policy/baseline | Được mở PR staging; chưa là production deployment |
| FAIL | Run hợp lệ nhưng không đạt quality/regression/policy | Không promote staging/production; trả case/lý do |
| ERROR | Missing/mismatch/hash/mock thay real, provider/evaluator/budget/timeout hoặc unknown bắt buộc chưa xử lý | Không promote, không đổi thành PASS hoặc cost bằng zero |

Gate validate IDs/counts/type/outcomes/finite/range/hash/digest/baseline; không chỉ tin summary. Partial/skipped/null có semantics theo metric/policy. Không chạy lại đến khi xanh hoặc hạ policy trong candidate mà thiếu review. CLI cụ thể chọn khi triển khai, nhưng input/output/exit semantics của serve/build KB/evaluate/gate/descriptor/smoke phải thống nhất.

## 5. Secrets, OIDC và approval

| Scope | Quyền / owner |
|---|---|
| PR | Không secrets; pin/review Actions/dependencies; Vân |
| Registry | OIDC role ECR đúng repo, không Terraform/admin; Lân + Vân |
| Evaluation | Read dữ liệu được duyệt, invoke model/judge đã chọn, write evidence; không GitOps admin; Phú + Lân + Vân |
| Promotion bot | Chỉ mở/cập nhật PR đúng paths; không bypass main/production; Vân + Phúc |
| Argo | Ba AppProjects với source/destination/resource kinds giới hạn; guard thuộc platform app; Phúc |
| Runtime/ingestion | SA/Secret/data credentials riêng theo env/nhiệm vụ; workload IAM self-managed còn deep dive; Lân + Phú |

GitHub job Environments `evaluation`, `registry` là scope phụ trợ, không phải app env thứ tư/thứ năm. OIDC trust phải kiểm audience và repo/ref/environment claim đúng; `id-token: write` không tự cấp IAM. Không checkout/chạy code PR bằng `pull_request_target` kèm secrets.

Baseline **PR production được duyệt trước merge**, Argo auto-sync sau merge đó. GitHub Environment reviewer chỉ chặn Actions job tương ứng, không tự chặn Argo watch Git. Nếu không enforce PR/ruleset được trên repo thật, dùng manual production sync giới hạn người có quyền trong lúc thiết kế biện pháp thay thế và ghi rõ giới hạn. [GitHub environments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments), [Argo automated sync](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/).

PR bot ưu tiên GitHub App token ngắn hạn khi nhóm cấu hình được; kiểm thử required checks thực chạy và bot không bypass. Task docs này không tạo token/secrets. IAM theo Pod chưa có sẵn trên self-managed Kubernetes; không dùng node admin role cho cả ba env rồi tuyên bố isolation.

## 6. Path filters, concurrency và rollback

- Source/dependency/Dockerfile/prompt/recipe/model/KB: candidate/evaluate theo impact; không bỏ sót vì path ngoài `src/`.
- Chỉ GitOps overlay: validate render/descriptor/binding/evidence/policy/env scope; không rebuild, tránh vòng lặp deploy PR → build.
- Platform/IaC/policy: reviewer đúng ownership, plan/render/phạm vi rủi ro riêng; không để app promotion sửa cả cluster.
- Chỉ docs: kiểm tra docs, không tự gọi model/cloud.

Serialize promotion theo env; compare expected current Git revision, revalidate trước merge. Run cũ không ghi đè release mới; cancel không là PASS. Giữ staging release window ổn định lúc acceptance; evidence candidate khác không duyệt production hiện tại.

Rollback qua Git về bộ image/config/KB tốt của env đích, không rebuild; dữ liệu/migration/retention phải tương thích. Verify query/version/trace/SLI theo env và timeline. Revert manifest không tự restore PVC/etcd; self-heal không sửa hallucination/data corruption.

## 7. Bàn giao và nghiệm thu

| Owner | Bàn giao | Acceptance |
|---|---|---|
| Vân | Workflow/permissions/gate/promotion checks/concurrency | PASS/FAIL/ERROR, wrong/stale identity đều được kiểm |
| Phú | Runtime/KB/candidate/evaluation schema/policy/baseline | Gate đọc đúng, cùng semantic content được deploy/rollback |
| Lân | Registry/OIDC/IAM/foundation shared state/storage | Push/pull đúng role; data/identity scope riêng |
| Phúc | Ba Apps/Projects/overlays, data prep/smoke/approval/rollback | Cùng candidate qua ba env, production review không bị bypass |
| Kiệt | Env/release labels, reports/dashboard/alerts/cost | Filter đúng env, user/synthetic/evaluation; không trộn lỗi staging |

GĐ4: foundation và ba app env; GĐ5: gate/staging/production approval; GĐ6: recovery/fault đúng env. Lịch ở [execution plan](../../project/execution-plan.md). Nghiệm thu bằng [ENV-01–ENV-12](../../architecture/environments.md#11-acceptance-matrix-bằng-chứng-để-báo-cáo-với-thầy); chưa có evidence thì chưa đạt. Mở PR, echo workflow xanh hoặc Argo Healthy riêng lẻ không đủ chứng minh release thành công.

Nguồn và tài liệu: [GitHub flow](https://docs.github.com/en/get-started/using-github/github-flow), [AWS OIDC](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws), [Argo projects](https://argo-cd.readthedocs.io/en/stable/user-guide/projects/), [sync waves](https://argo-cd.readthedocs.io/en/stable/user-guide/sync-waves/), [LLMOps lifecycle](../llmops/llmops-lifecycle.md).
