# Nền tảng LLMOps cho kiểm thử và giám sát ứng dụng RAG

Đồ án nhóm 5, NT548.R11, năm học 2026–2027. Nhóm xây dựng vòng phát triển → đánh giá → phát hành → quan sát → cải tiến RAG, truy ngược được từ thay đổi đến kết quả vận hành.

**Nền tảng ban đầu (AWS, lưu để đối chiếu):** AWS, Kubernetes tự quản lý trên ba EC2 (1 control plane + 2 worker), không EKS. Terraform quản lý AWS; Ansible từ Ubuntu WSL cấu hình OS/bootstrap; Argo CD quản lý workload sau handoff. Dev/staging/production dùng chung foundation, tách cấu hình, dữ liệu và quyền. Phú quyết định RAG/model/provider.

**Bản triển khai hiện tại:** Azure, Jenkins Poll SCM (CI 1 → CI 2 → CI 3), GHCR và Argo CD. Xem [README_AZURE.md](README_AZURE.md) để vận hành cụm, [README_LOCAL.md](README_LOCAL.md) để chạy local. Nhánh đích triển khai là `main` (bản Azure); `archive/main-aws-20261221` lưu nhánh AWS cũ để đối chiếu. Hạ tầng Azure hiện tại được mô tả tại [infrastructure/README.md](infrastructure/README.md); cấu hình EC2/ECR/EBS cũ đã được loại bỏ khỏi infrastructure. Các manifest và script CI ngoài phạm vi vẫn giữ nguyên. Mã nguồn trước cleanup được lưu tại [commit gốc](https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep/tree/346520423eab3ccb5181952348cdd9d8dde840a2).

## Bắt đầu ở đây

| Bạn cần biết gì? | Mở tài liệu |
|---|---|
| Đã làm gì, việc nào chưa xong, ai phụ trách? | [Checklist và hiện trạng chung](docs/evidence/README.md) |
| Cần đọc gì cho phần mình làm? | [Mục lục tài liệu](docs/README.md) |
| Hệ thống phối hợp như thế nào? | [Sơ đồ LLMOps](docs/architecture/llmops-high-level.md), [ba môi trường](docs/architecture/environments.md) |
| Ai làm gì và khi nào bàn giao? | [Kế hoạch nhóm](docs/project/execution-plan.md) |
| Chạy thao tác nào, ở đâu? | [Danh mục script](scripts/README.md), [RAG prototype GUIDE](llmops-model-eval-db-design/rag_prototype/GUIDE_LOCAL.md) |

Checklist ghi mốc và phạm vi bằng chứng; không phải trạng thái AWS live. Mốc 23/10 có output người vận hành xác nhận ba EC2 healthy và shared Verify no-change; các kết quả SSH/Ansible được ghi riêng tại checklist. Kết quả hiện tại cập nhật tại checklist, không suy từ log cũ. Lịch 4 giờ/ngày chưa có cơ chế tự tắt.

Xem lệnh vận hành từ gốc repo bằng PowerShell 7.2+:

```powershell
pwsh -NoProfile -File .\ops.ps1 help
```

Help chỉ đọc local. Plan, Apply và Verify là các thao tác riêng; người vận hành chủ động chọn task cloud theo [hướng dẫn](scripts/README.md).

## Cấu trúc hiện tại

```text
docs/                         project, architecture, engineering, evidence, reference, archive
ops.ps1                       Điểm gọi ngắn: help/check/state/infra/key/test/lint
scripts/                      setup kiểm công cụ, quality kiểm source, tests
infrastructure/terraform/     bootstrap, module, enviroment/shared
infrastructure/kubernetes/    Node probe, Ansible bootstrap và lab học Kubernetes
gitops/bootstrap/             AppProject/Application đầu tiên do Ansible apply
gitops/platform/              Cấu hình Namespace và Metrics Server do Argo CD đọc từ Git
.github/workflows/            CI nguồn và automation quality; xem checklist để biết đã chạy gì
src/, tests/                  Source/tests gốc
llmops-model-eval-db-design/   RAG prototype, corpus, notebook và công cụ đối soát
```

Nguồn ở Windows và `/mnt/c/...` trong WSL là cùng working tree; file tạo trên EC2 là bản riêng. `git status` cho biết file local nào chưa được theo dõi; chỉ commit rồi push mới đưa source lên GitHub để Argo CD đọc. Inventory live, private key, Secret và kubeconfig không đưa vào Git. Ranh giới chi tiết và lệnh chạy ở [README Kubernetes](infrastructure/kubernetes/README.md).

## Cách phối hợp

Đọc [quy trình Git](docs/engineering/devsecops/git-workflow.md), [thiết kế CI/CD](docs/engineering/devsecops/ci-cd-design.md) và [ràng buộc AWS có ngày](docs/architecture/aws-account-constraints.md). Credit cũ không phải số dư hiện tại; workflow có tên không có nghĩa chức năng đã chạy.

Cập nhật thiết kế tại nguồn của chủ đề, hướng dẫn cạnh code và trạng thái tại checklist chung. Lịch sử cần thiết được gộp theo chủ đề trong [archive](docs/archive/README.md); cập nhật tài liệu hiện có, gộp/xóa bản trùng thay vì sinh thêm Markdown audit hoặc README chuyển hướng.
