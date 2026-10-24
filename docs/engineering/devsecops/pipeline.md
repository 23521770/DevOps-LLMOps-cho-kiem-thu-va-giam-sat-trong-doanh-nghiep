# Luồng CI/CD đã triển khai

**Cập nhật:** 24/10/2026. **Owner:** người phụ trách CI/CD. **Thiết kế gốc:** [ci-cd-design.md](ci-cd-design.md), [ba môi trường](../../architecture/environments.md).
**Trạng thái:** workflow, gate, Dockerfile, GitOps skeleton và Terraform `ci-delivery` đã có code và được kiểm tra cục bộ, gồm build + Trivy + smoke image runtime ([báo cáo](../../evidence/reports/ci-cd-validation-2026-10-23.md)). Chưa chạy trên GitHub Actions thật, chưa apply AWS, chưa có cluster/Argo CD.

## 1. Luồng

```mermaid
flowchart TD
  PR["Pull request"] --> CHK["CI: ruff, actionlint, pytest 3 bộ, CLI smoke, kustomize + kubeconform<br/>Security: gitleaks, Bandit, pip-audit, Trivy config"]
  CHK -->|review + merge| MAIN["Push main → workflow Deploy"]
  MAIN --> RECHK["Gọi lại CI + Security trên commit main"]
  RECHK --> BUILD["Build image một lần → Trivy (HIGH/CRITICAL có bản vá) → smoke HTTP mock"]
  BUILD -->|OIDC role publish| ECR["ECR tag sha-commit, ghi digest + candidate descriptor vào S3"]
  ECR --> DEV["Commit gitops/environments/dev/release → Argo CD dev"]
  DEV --> EVAL{"Evaluator đã có?"}
  EVAL -->|có| GATE["Evaluation: chạy đúng digest, quality_gate.py → decision PASS/FAIL/ERROR vào S3"]
  EVAL -->|chưa| BLOCK["Staging/production bị chặn: chưa có PASS"]
  GATE -->|"Promote target=staging (chạy tay)"| STG["PR staging: cùng image dev + PASS"]
  STG -->|merge| VERIFY["Deploy trên main: verify-releases đối chiếu decision trong S3"]
  VERIFY -->|"đạt → sync Argo CD staging, rồi Promote target=production"| PROD["PR production: cùng image staging + PASS, review độc lập"]
```

Build một lần, deploy theo digest: staging và production nhận đúng image (`repository@sha256`) đã scan, smoke và đánh giá, không rebuild. Gate decision do role `evaluate` ghi; role `publish` chỉ đọc nên không tự cấp PASS cho mình.

Evaluator (code và dependency của nhóm LLMOps) chạy trong container riêng, chỉ thấy repo read-only, ghi được duy nhất `reports/evaluator/` (không chạm được candidate, gate hay decision), và một session AWS bị session policy giới hạn ở `bedrock:InvokeModel*`. Candidate cũng chỉ nhận session đó. Credentials đầy đủ của role `evaluate` chỉ dùng ở bước tải candidate và bước lưu decision (assume lại ngay trước khi lưu), không đưa vào biến môi trường của job. Bước khởi động candidate giới hạn 20 phút, evaluator 35 phút; lỗi, timeout hay bị hủy trước khi gate quyết định vẫn ghi decision `ERROR` (`EVALUATION_FAILED`). Trong Deploy, Trivy quét bản `docker save` của image, không mount docker socket.

## 2. Các workflow

| File | Kích hoạt | Việc chính | Quyền |
|---|---|---|---|
| [ci.yml](../../../.github/workflows/ci.yml) | PR (bỏ qua docs), gọi từ Deploy, chạy tay | Lint, toàn bộ test, CLI smoke, render/kiểm manifests và release binding | `contents: read` |
| [security.yml](../../../.github/workflows/security.yml) | PR, gọi từ Deploy, thứ Hai hằng tuần | Secret scan cây + commit mới, Bandit, pip-audit các pin, Trivy misconfig (Dockerfile/Terraform/K8s) | `contents: read` |
| [deploy.yml](../../../.github/workflows/deploy.yml) | Push `main`, chạy tay (`force_build`) | Phát hiện thay đổi runtime so với release dev → build/scan/smoke (rerun thì scan lại đúng digest đã push) → push ECR → promote dev → evaluation (khi có evaluator). Job `verify-releases` tải decision theo `decision_uri` và kiểm hash, PASS, commit, digest của staging/production; môi trường có promotion mới trong lần push đó còn phải dùng decision mới nhất, policy hiện tại, và (production) đã qua staging. Rollback về release cũ chỉ kiểm cơ bản | OIDC `publish` (credentials chỉ truyền cho bước cần AWS); `contents: write` cho job promote-dev |
| [evaluation.yml](../../../.github/workflows/evaluation.yml) | Gọi từ Deploy, chạy tay | Chạy candidate theo digest trên runner, evaluator trong container cô lập + gate, lưu decision vào S3. Mỗi lúc chỉ một lần đánh giá | OIDC `evaluate` (session Bedrock-only cho candidate/evaluator) |
| [promote.yml](../../../.github/workflows/promote.yml) | Chạy tay: `target`, `source_commit` | Kiểm image môi trường trước + PASS mới nhất (đúng policy hiện tại) → tag `release-<env>-*` theo digest trong ECR → PR GitOps | OIDC `publish`; `contents`/`pull-requests: write` |

Mọi workflow chạy `bash` với `pipefail`. Không có job "gate" gom kết quả: repo không bắt buộc được required check, và mỗi job thêm đều tốn phút Actions.

Mọi action ghim full commit SHA, mọi image công cụ ghim digest; Dependabot đề xuất cập nhật hằng tháng. Logic phát hành nằm trong Python có test ([ci/](../../../ci/)), workflow chỉ điều phối.

## 3. Chạy lại tại máy

```powershell
python -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.14.1  # theo pin trong requirements_runtime.txt
python -m pip install -r llmops-model-eval-db-design/rag_prototype/requirements_prototype.txt
python -m pytest                                    # root + gate, RAG prototype (mock), verify evidence
python -m ci.delivery_records check                 # release.json khớp component kustomize
docker build -f deployment/Dockerfile -t rag-api:local .
docker compose -f deployment/docker-compose.yml up  # API mock tại 127.0.0.1:8000
python -m ci.smoke_test --base-url http://127.0.0.1:8000 --expect-status DEMO_MOCK
```

Một lệnh `python -m pytest` chạy cả ba bộ test nhờ `testpaths` trong `pyproject.toml`. CI dùng Python 3.11 cho khớp pin của prototype và base image.

## 4. Để pipeline chạy hết đường

| Việc | Ai | Hiện trạng |
|---|---|---|
| Apply [Terraform ci-delivery](../../../infrastructure/terraform/ci-delivery/README.md), dán output vào `ci/delivery-config.json` | CI/CD + người có quyền IAM | Chưa apply. Trước bước này Deploy chỉ build/scan/smoke, **không publish** (có cảnh báo trong summary) |
| Bật "Allow GitHub Actions to create and approve pull requests" | Owner repo `23521770` | Chưa bật. Promote vẫn chạy được nhưng phải mở PR bằng link |
| Evaluator theo contract: `evaluation/run.py` nhận `--runtime-base-url --dataset --output --commit-sha`, xuất report đúng schema của [quality_gate.py](../../../ci/quality_gate.py); kèm `evaluation/requirements.txt`, `runtime.env`, `datasets/regression.jsonl`, `baseline.json` | Phú | Chưa có. Staging/production bị chặn đúng thiết kế |
| Chốt ngưỡng trong [ci/quality-policy.json](../../../ci/quality-policy.json): đang là bản khôi phục 0.70/0.03/30 case/$1, khác đề xuất RAG 0.75/0.02 | Phú + CI/CD | Mở, xem [audit](../../evidence/reports/project-audit-2026-10-16.md#6-docs-hiện-đã-hợp-lý-chưa) |
| Argo CD Applications (dev auto-sync; staging/production sync thủ công sau khi `verify-releases` đạt), quyền pull ECR cho node, Qdrant theo môi trường | Phúc + Lân | Chưa có; xem [gitops/README.md](../../../gitops/README.md) |
| Chốt `evaluation/runtime.env` khớp cấu hình staging (provider, model, Qdrant, corpus). Hiện gate đo candidate với cấu hình của evaluator, có thể khác cấu hình deploy trong `gitops/environments/staging` | Phú + Phúc + CI/CD | Mở |
| Review [Dockerfile](../../../deployment/Dockerfile) (torch CPU, user 10001, read-only root, HOME ở thư mục cache) và sizing | Lân + Phú | Mới |
| Chạy test BKAI thật (không mock) với torch 2.14.1, FastAPI 0.162/Starlette 1.9 và các pin đã nâng | Phú + Lân | Mới; CI chỉ chạy mock |

## 5. Giới hạn đã biết

- Repo private gói Free: không có branch protection, ruleset, CODEOWNERS hay GitHub Environments. Không cấu hình được "PR production phải được người khác duyệt". Bù lại: PR promotion có evidence trong body; `verify-releases` phát hiện sau merge một release staging/production không có PASS hợp lệ; Argo CD staging/production sync thủ công là lớp chặn thật.
- Dev được bot commit thẳng lên `main` (tương đương PR tự merge). Commit bằng `GITHUB_TOKEN` không kích hoạt lại workflow nên không tạo vòng lặp.
- PR promotion do bot mở bằng `GITHUB_TOKEN` cũng không kích hoạt CI/Security. Khi người merge PR, push lên `main` chạy Deploy: CI kiểm release binding và `verify-releases` kiểm decision.
- Rollback: staging/production `git revert` commit promotion (release trước vẫn có PASS của nó). Dev luôn theo `main`, nên rollback dev là revert thay đổi code; revert riêng commit promote dev sẽ bị lần Deploy sau ghi lại.
- Tag `release-<env>-*` được gắn khi Promote chạy, trước khi PR merge. Đóng PR promotion không dùng thì nên xóa tag đó, nếu không nhiều PR bỏ dở có thể đẩy image đang chạy ra khỏi quota lifecycle (10 image mỗi môi trường).
- Chạy lại một run Deploy rất cũ, khi tag `sha-*` của nó đã hết hạn, sẽ build digest mới cho cùng commit. Promote vẫn từ chối vì digest không khớp image đang chạy, nên chỉ cần chạy Deploy mới thay vì rerun.
- Concurrency `evaluation` chỉ giữ một lần đánh giá đang chờ: lần chờ cũ bị hủy khi có lần mới và không ghi decision. Commit đó chưa có decision thì Promote từ chối; chạy lại Evaluation bằng tay nếu cần.
- Actions private gói Free có 2.000 phút/tháng. Build image với torch mất vài phút, nên Deploy chỉ build khi file runtime đổi so với release dev; CI bỏ qua PR chỉ sửa docs.
- pip-audit chỉ kiểm các pin trong file requirements; dependency bắc cầu được Trivy quét trong image. Khi Trivy tìm thấy lỗ hổng ở gói bắc cầu, ghim bản đã vá trong `requirements_runtime.txt` (đang ghim starlette, filelock, setuptools). Secret scan chỉ quét cây hiện tại và commit mới, không quét lại toàn bộ lịch sử: private key cũ ở commit `1f0e287` vẫn cần thu hồi và xử lý riêng.
