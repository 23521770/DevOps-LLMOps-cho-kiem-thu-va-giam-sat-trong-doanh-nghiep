# Thiết kế CI/CD cho dev, staging và production

**Cập nhật:** 05/12/2026. **Trạng thái:** Contract triển khai; từng stage chỉ được coi là đạt khi checklist có run thật. Vân sở hữu CI/security; Phú evaluator/RAG; Lân registry/identity/foundation; Phúc Argo/rollout; Kiệt observability/cost.

Nguồn thống nhất là [thiết kế ba môi trường](../../architecture/environments.md): một cluster Kubernetes tự quản lý trên ba EC2 tổng cộng, ba app namespaces `rag-dev`, `rag-staging`, `rag-production`; không EKS. Production là môi trường demo/người dùng thử có kiểm soát, chưa có cam kết HA thương mại.

## 1. Hiện trạng và điều chỉnh

Tiến độ AUT/CI/EVAL/REL theo [checklist chung](../../evidence/README.md). Source local ngày 22/10 có Terraform foundation và workflow chất lượng automation; chưa xác nhận một run GitHub của workflow mới. `ci.yml` cài pytest rồi chạy tests; security/evaluation/deploy còn placeholder. Chưa có flow ứng dụng GitOps/evaluator/gate tích hợp được nghiệm thu; lần chỉnh docs này không chạy lại pytest. Lỗi import trong [audit 16/10](../../archive/reports/rag-review-history.md#repository-16-10) là kết quả lịch sử, không phải một lượt test mới.

Bản cũ thiếu dev triển khai, evaluation trước publish chưa khớp candidate theo digest, schema `cases[]`/30 case/1 USD chưa thống nhất RAG. [Lý do thay thế](../../archive/README.md#platform) được giữ dưới dạng tóm tắt; bản cũ đã xóa để chỉ có một contract triển khai. Contract/ngưỡng hiện hành theo kiến trúc và pilot Phú/Vân; không thêm schema cạnh tranh.

## 2. Git workflow và cấu trúc đích

`main` chứa code đã review, chưa đồng nghĩa mọi commit được duyệt phát hành. Nhánh ngắn `feat/`, `fix/`, `ci/`, `infra/`, `docs/`, PR gắn issue/acceptance; không cần ba nhánh code dài hạn cho ba môi trường. Promotion dùng PR sửa path môi trường tương ứng.

```text
Jenkinsfile                         # CI trusted main hiện có; PR cần agent cô lập
ci/                                 # runners, kiểm tra và policy CI
gitops/bootstrap/                   # root Apps/AppProjects, maintainer review
gitops/platform/                    # guard policies/platform apps
gitops/apps/rag/base/
gitops/environments/dev/
gitops/environments/staging/
gitops/environments/production/
contracts/                          # candidate/release/deployment/evaluation schemas
evaluation/                         # harness, manifests, baseline/policy
infra/environments/shared/          # một foundation/state, không ba cluster
```

Đây là cây/tên đề xuất, chưa tồn tại đầy đủ trong source. Khi implement phải map workflow names hiện có, tránh hai pipeline cùng publish/ghi GitOps. Ruleset đề xuất: PR, required checks mới nhất, review độc lập, CODEOWNERS theo path, dismiss stale approval, không force push/bypass thông thường. Workflow/IAM/policy/production cần reviewer đúng trách nhiệm; kiểm tra enforcement theo repo plan/visibility thật.

### 2.1. Quyết định CI cho monorepo hiện tại

Ngày 10/12, chủ đồ án chốt Jenkins là công cụ CI duy nhất, Argo CD giữ CD. Chuyển dần các kiểm tra đang nằm ở GitHub Actions sang Jenkins; các workflow `Security` và `Deploy` dạng placeholder không được coi là gate. Không tắt workflow kiểm tra có ích trước khi kiểm đủ coverage trên Jenkins, chạy thật trên commit được review và đối soát required checks. Agent hiện dùng chung instance role ECR và job `ci-root-tests` chỉ trỏ `main`, chưa có trigger PR; không chạy code PR chưa tin cậy bằng agent đó. Cần thiết kế agent PR tách credential/network và cách Jenkins báo trạng thái đúng commit trước khi tuyên bố Jenkins đã thay thế toàn bộ PR CI.

Trước khi thêm chức năng nhận PR, xử lý các plugin đang chạy thuộc phạm vi [Jenkins security advisory 09/12/2026](https://www.jenkins.io/security/advisory/2026-12-09/): `git` 5.10.1 (sửa từ 5.11.1), `git-client` 6.5.0 (sửa từ 6.7.2) và `pipeline-input-step` 495.ve9c153f6067b_ (sửa từ 569.v0f8e151653c2). Việc phiên bản nằm trong phạm vi ảnh hưởng không chứng minh có khai thác; điều kiện cụ thể khác nhau theo lỗ hổng. Controller dùng chart `initializeOnce`, nên không coi sửa version trong Git là đã nâng plugin runtime; cần backup và Plan/Apply/Verify riêng cho upgrade.

Repo là một **project monorepo**: frontend, RAG/evaluator, hạ tầng và GitOps ở
cùng nguồn Git nhưng có dependency và cách kiểm riêng. Không tách ba pipeline
build theo dev/staging/production; môi trường chỉ khác ở GitOps overlay và
promotion của cùng image digest.

```text
Jenkinsfile                    # điều phối và gate chung
ci/                            # policy/requirements/helper dùng chung
frontend/package*.json         # lint/test/build của frontend
llmops-model-eval-db-design/   # test RAG, evaluator và quality gate
infrastructure/                # test Terraform/Ansible, không tự Apply cloud
gitops/                        # render/validate; Argo CD mới là bên deploy
```

Luồng PR đi theo thứ tự: checkout một commit → secret scan toàn repo → chạy
check của thành phần bị ảnh hưởng → tổng hợp một kết quả CI. Khi số lượng job
còn nhỏ có thể chạy các unit test cốt lõi trên mọi PR để tránh bỏ sót do path
filter; chỉ tối ưu bằng Jenkins `changeset` sau khi đo thời gian và kiểm trường
hợp build đầu tiên. Candidate trusted trên `main` mới build/scan/push ECR.
Jenkins không `kubectl apply`; nó mở thay đổi GitOps, còn Argo CD đọc đúng path
Application và đồng bộ Kubernetes.

Quyết định này theo trade-off monorepo: một nguồn giúp thay đổi contract xuyên
frontend/backend trong cùng PR, đổi lại CI phải có ownership, cache và path
scope rõ. Tham khảo [Google monorepo](https://research.google/pubs/why-google-stores-billions-of-lines-of-code-in-a-single-repository/),
[tổng quan nghiên cứu monorepo](https://arxiv.org/abs/1810.09477),
[Jenkins Pipeline syntax](https://www.jenkins.io/doc/book/pipeline/syntax/),
[Docker build context](https://docs.docker.com/build/concepts/context/),
[`npm ci`](https://docs.npmjs.com/cli/v11/commands/npm-ci/) và
[Argo CD monorepo scaling](https://argo-cd.readthedocs.io/en/stable/operator-manual/high_availability/).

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

<a id="jenkins-source-layout"></a>
## Source Jenkins đang triển khai trong lab

Theo quyết định Jenkins của nhóm, pipeline kiểm tra ở `Jenkinsfile`/`ci/`; cấu hình agent và Terraform CI ở `infrastructure/jenkins/`, `infrastructure/terraform/enviroment/ci/`; controller/JCasC ở `gitops/platform/jenkins/`. Các tên workflow candidate/promotion ở phần thiết kế trên chưa đồng nghĩa đã được tạo hoặc chạy. Không dựng đồng thời một publisher GitHub Actions và một publisher Jenkins cho cùng candidate.

Luồng frontend trong source J4 là test → build/scan → Plan ECR → input duyệt → publish → Verify; mặc định publish tắt. Chỉ trusted main và EC2 role đúng repo. Source/Plan SHA được giữ qua bước duyệt, refresh SCM trước Apply; final job `SUCCESS` được kiểm riêng trước GitOps. Argo tiếp tục nhận manifest đã review, Jenkins không có quyền sửa live workload. Hướng dẫn, timeout/rerun và giới hạn tại [runbook Jenkins](../../../infrastructure/jenkins/README.md#99-publish-frontend-trong-job-jenkins).

Phần RAG bổ sung gate contract replay nhẹ và build/scan image CPU tùy chọn bằng `BUILD_RAG_IMAGE=false` mặc định. Policy thử 05/12 theo đề xuất Phú và người dùng duyệt: tối đa 10/50 từ chối sai, Faithfulness ≥0.70, Recall ≥0.75, giảm tối đa 0.05 điểm. Replay từ report lịch sử giữ `release_eligible=false`, không chứng minh image mới đã được evaluate; workflow Evaluation cũng chỉ kiểm contract này. RAG build chưa publish, restore KB hoặc gọi model. Có đường chuẩn bị OCI và Plan ECR chỉ đọc từ cùng artifact, kiểm source/scan/role/tag; chưa là publisher RAG hoặc promotion. Hướng dẫn nguồn/provenance và điều kiện đi tiếp ở [RAG CI](../../../infrastructure/jenkins/README.md#910-buildquét-rag-và-thử-quality-gate-không-gọi-model) và [Plan ECR RAG](../../../infrastructure/jenkins/README.md#911-chuẩn-bị-oci-và-plan-ecr-rag-chỉ-đọc).

Source bổ sung CLI publish RAG dùng cùng engine OCI/ECR, nhưng verifier RAG riêng, receipt/SHA và Plan → duyệt → Apply → Verify. Chưa coi source/fixtures là đã push thật hoặc có stage publisher RAG trong Jenkins; xem [runbook RAG publisher](../../../infrastructure/jenkins/README.md#912-planapplyverify-publish-candidate-rag). Source mới/DSL hợp lệ không phải bằng chứng publish trong Jenkins đã chạy. Agent vẫn dùng chung Unix user/instance role; chưa có isolation cho PR không tin cậy hoặc attestation. CI-02 và J5 vẫn mở cho RAG candidate/evaluation, identity tách biệt, promotion và enforcement staging/production; không tạo ba pipeline build theo ba app env. Trạng thái vận hành dùng [checklist chung](../../evidence/README.md).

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

### Nền cách ly CI cho nhánh/PR (source đang chuẩn bị)

Nhóm chọn Pod CI tạm trong Kubernetes hiện có để tránh thêm EC2. Namespace `jenkins-pr-ci` do Application `platform-namespaces` quản lý; Application `jenkins-pr-access` riêng dùng Kustomize, Sync thủ công và chỉ quản lý ServiceAccount cùng NetworkPolicy. ServiceAccount không tự mount token. Policy mặc định chặn ingress, egress chỉ đến DNS cụm và Jenkins qua selector hoặc NodePort TLS đã khai báo. DNS vẫn có thể là kênh rò rỉ; NodePort/NAT và việc chặn metadata/đường mạng khác phải kiểm chứng thực tế trên CNI. Pod dùng chung kernel node, không phải ranh giới an toàn như VM.

Preview source bằng `python infrastructure/jenkins/scripts/preview_pr_isolation.py --action plan` (cần Python, PyYAML và kubectl). Lệnh render Kustomize, kiểm hợp đồng YAML và in hash, không kết nối cluster; chạy lại sau mỗi lần đổi source. Test: `python -m unittest discover -s infrastructure/jenkins/tests -p test_preview_pr_isolation.py -v`. Preview không cấp quyền tạo Pod, chưa chạy ứng dụng PR và không chứng minh cách ly runtime.

Trước khi dùng thật còn cần: cài và kiểm plugin Kubernetes/GitHub Branch Source tương thích sau backup; thiết kế pipeline tin cậy không cho PR tự định nghĩa quyền; thiết lập RBAC Jenkins tối thiểu để tạo/xóa Pod đúng namespace; cấu hình Pod non-root, tài nguyên, không mount socket/host hay credential cloud; có nguồn checkout/dependency được kiểm soát; thử chặn mạng, metadata và quyền AWS; kiểm webhook hoặc polling đúng nhánh/PR; chứng minh build tự động và kết quả. Tách Plan/Apply/Verify, không tắt GitHub Actions trước khi có bằng chứng tương đương. Namespace này hiện chưa cho Internet, vì vậy chưa thể checkout hoặc cài dependency.
Snapshot source cho Pod được chuẩn bị bởi [package_pr_snapshot.py](../../../infrastructure/jenkins/scripts/package_pr_snapshot.py) trên agent **tin cậy**: nhận commit ID đầy đủ đã fetch sẵn, đọc trực tiếp Git blob để giữ nguyên nội dung và không áp dụng export attributes; từ chối symlink/submodule và output trong checkout; giới hạn kích thước trước khi archive. Script không tự chứng thực SHA thuộc PR, không quét secret và chưa chuyển archive sang Pod. Job điều phối tin cậy phải tự xác minh GitHub PR/ref/commit, quét snapshot và chỉ đưa snapshot sang Pod; tránh để source PR tự chọn label, bind credential hoặc sửa pipeline điều phối.

Lưu ý Kubernetes plugin cấp token kết nối agent Jenkins ngắn hạn cho Pod; không được hiểu “không có credential cloud/Git” là Pod không có bất kỳ bí mật nào. Cần giới hạn ảnh hưởng nếu Pod bị chiếm, kiểm soát Jenkins authorization, không bind token Git hoặc ECR quanh bước chạy code PR; chỉ bật sau thử nghiệm và review bảo mật. Chưa dùng chính sách tin cậy mặc định của Multibranch để suy luận rằng nhánh cùng repo không sửa được Jenkinsfile.
Chuyển snapshot vào Pod (source đang chuẩn bị): script `unpack_pr_snapshot.py` đối chiếu SHA-256 do pipeline tin cậy giữ, sao chép archive sang file tạm rồi từ chối symlink, đường dẫn thoát, file trùng và output đã tồn tại. Nó chưa chuyển file từ Jenkins sang Pod, chưa chứng thực commit thuộc PR và chưa quét secret. Hai script phải nằm trong môi trường điều phối/image tin cậy, không lấy từ snapshot PR. Kiểm thử chuỗi: `python -m unittest discover -s infrastructure/jenkins/tests -p test_snapshot_roundtrip.py -v`.
Plugin Kubernetes của Jenkins lưu thông tin kết nối agent trong Pod. Theo [hướng dẫn bảo mật plugin](https://plugins.jenkins.io/kubernetes/#security-considerations), người không tin cậy không được có cả quyền đọc Pod trong namespace agent; cần audit RBAC thực tế trước khi bật. Agent không được có quyền đọc namespace đó. Mặc định `automountServiceAccountToken: false` là cấu hình source, không thay thế kiểm `kubectl auth can-i` thực tế hoặc việc chặn mount token do Pod spec yêu cầu. Nếu giải nén thất bại sau khi tạo thư mục đích, có thể còn file dở; chỉ chạy trong workspace Pod tạm và dọn theo vòng đời Pod.
Trên cụm đã đọc ngày 12/12, controller là ServiceAccount `jenkins/nt548-jenkins`; namespace PR chưa có, controller chưa liệt kê quyền Pod trong namespace dự kiến. Ví dụ RBAC upstream của plugin có cả quyền đọc Secret và dùng Pod/exec rộng; không copy nguyên mẫu. Quyền tạo Pod có thể gián tiếp cho phép Pod mount Secret hoặc ServiceAccount trong namespace dù Role không có `get secrets`. Vì vậy phải xác thực policy/admission, không đặt credential thật cùng namespace PR, kiểm lại quyền và cơ chế vận hành trước khi cấp quyền này. [Ví dụ RBAC upstream](https://github.com/jenkinsci/kubernetes-plugin/blob/master/src/main/kubernetes/service-account.yml).