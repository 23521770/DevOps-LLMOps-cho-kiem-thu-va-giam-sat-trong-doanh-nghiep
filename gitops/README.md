# GitOps desired state

**Owner:** Phúc (Argo CD, overlay, rollout/rollback). CI chỉ ghi `environments/<env>/release/`.
**Trạng thái:** khung manifest tối thiểu để CI có chỗ promote. Chưa có Argo CD Application/AppProject và chưa deploy lên cluster.

```text
gitops/
  apps/rag/base/            Deployment/Service/ServiceAccount dùng chung, probes theo health-checks.md
  environments/
    dev/ staging/ production/
      kustomization.yaml    Do người: namespace rag-<env>, cấu hình, resources
      release/              Do CI: image repository@digest + RELEASE_ID (kustomize Component)
        release.json        Deployment binding: commit, digest, candidate, gate decision, run
```

`release/kustomization.yaml` được sinh từ `release.json` bằng `python -m ci.delivery_records promote`. CI kiểm tra hai file luôn khớp nhau (`python -m ci.delivery_records check`); không sửa tay.

| Môi trường | Ai thay release | Điều kiện |
|---|---|---|
| dev | Workflow **Deploy**, commit thẳng lên `main` | CI + Security đạt, image qua Trivy và smoke test, đã push ECR |
| staging | Workflow **Promote** mở PR | Đúng image đang chạy ở dev + gate decision PASS mới nhất cho commit/digest đó |
| production | Workflow **Promote** mở PR | Đúng image đang chạy ở staging + gate PASS; người review khác người chạy |

Một candidate cũ không ghi đè được release mới hơn: commit mới phải là hậu duệ của commit đang chạy.

**Rollback:** staging/production `git revert` commit promotion; Argo CD reconcile về release trước (vẫn có PASS của nó), không rebuild image cũ. Dev luôn theo `main`, nên rollback dev là revert thay đổi code; revert riêng commit promote dev sẽ bị lần Deploy sau ghi lại.

Sau mỗi lần merge vào `main`, job `verify-releases` của Deploy tải decision theo `decision_uri` và kiểm hash, PASS, commit, digest của staging/production. Repo private gói Free không có branch protection, nên đây là lớp phát hiện; lớp chặn là sync thủ công.

## Việc còn lại cho người phụ trách GitOps

- Tạo Argo CD AppProject/Application cho ba namespace, trỏ `gitops/environments/<env>`. Dev auto-sync; staging và production **sync thủ công** sau khi `verify-releases` của lần merge đó đạt.
- Cấp quyền pull ECR cho node (kubelet credential provider). Tài nguyên ECR nằm ở [ci-delivery](../infrastructure/terraform/ci-delivery/README.md).
- Thay `QDRANT_MODE=memory` bằng Qdrant riêng cho từng môi trường khi đã có StatefulSet/PVC, và thay `LLM_PROVIDER=mock` khi workload có AWS identity để gọi Bedrock.
- Chỉnh requests/limits theo số đo thực của ba môi trường trên hai worker.

Kiểm tra cục bộ: `kubectl kustomize gitops/environments/dev`.
