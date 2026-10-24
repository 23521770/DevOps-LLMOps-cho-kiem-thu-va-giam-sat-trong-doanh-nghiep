# Thiết kế và triển khai từng phần

Cả năm phần phải tuân theo [thiết kế ba môi trường](../architecture/environments.md): dev tích hợp, staging kiểm thử phát hành, production bản được duyệt; một foundation ba EC2, app/data/config/quyền riêng.

Phần này trả lời: **Từng phần được thiết kế và triển khai thế nào?** Năm thư mục chuyên môn được giữ nguyên tên, tài liệu, ảnh và các thư mục con; chỉ chuyển xuống dưới `engineering/`.

| Thư mục | Phụ trách | Phạm vi |
|---|---|---|
| [devsecops/](devsecops/README.md) | Tường Vân | Git workflow, CI/CD, security, artifact và promotion |
| [gitops/](gitops/README.md) | Phúc | GitOps/Argo CD, SRE, health, SLI/SLO và recovery |
| [infrastucture/](infrastucture/README.md) | Lân | Terraform cho AWS, Ansible cho OS/bootstrap Kubernetes, Docker/runtime/IAM/network/storage và backup |
| [llmops/](llmops/README.md) | Phú | RAG, KB, dữ liệu, evaluator, baseline và quality gate |
| [observability/](observability/README.md) | Kiệt | Traces/logs/metrics, dashboards/alerts, usage và cost |

Tên `infrastucture` được giữ theo thư mục hiện có. Thiết kế tích hợp dùng [kiến trúc chung](../architecture/overview.md) và [ràng buộc AWS](../architecture/aws-account-constraints.md); việc bàn giao dùng [kế hoạch nhóm](../project/execution-plan.md).

Đọc [vòng đời LLMOps](llmops/llmops-lifecycle.md) để thấy năm phần phối hợp từ một thay đổi tới evaluation, release, vận hành và cải tiến. Đây là thiết kế quy trình đề xuất, chưa phải bằng chứng triển khai.

[Bản đồ công cụ theo flow](../architecture/toolchain-map.md) liệt kê tool, đầu ra, người phụ trách và hiện trạng; phần model/provider RAG để Phú quyết định.

Mỗi thiết kế ghi cách nghiệm thu; tiến độ chung cập nhật tại [checklist evidence](../evidence/README.md). Ghi đúng ID, owner, ngày, môi trường/commit và bằng chứng; không tạo một audit Markdown mới cho mỗi lần kiểm. Sự tồn tại của thư mục hoặc thiết kế không xác nhận triển khai đã hoàn tất.

[Về mục lục tài liệu](../README.md).
