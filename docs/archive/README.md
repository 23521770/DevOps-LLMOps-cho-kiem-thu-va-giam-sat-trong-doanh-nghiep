# Tài liệu ban đầu và nguồn tham khảo

Các file ở đây được giữ để xem lại quá trình hình thành đề tài. Vị trí archive không có nghĩa mọi nội dung đều sai; các thông số và lịch cũ cần được đối chiếu trước khi sử dụng.

| Tài liệu | Nguồn gốc / cách đọc |
|---|---|
| [CI/CD trước yêu cầu ba môi trường](ci-cd-design-before-three-environments-2026-10-20.md) | Giữ flow/schema/policy cũ để đối chiếu; bản hiện hành dùng candidate digest và dev → staging → production |
| [Thiết kế mạng EKS ngày 17/10](network-design-eks-2026-10-17.md) | Bản nháp trước quyết định dùng ba EC2 tự dựng Kubernetes ngày 20/10; giữ nội dung và sửa liên kết theo vị trí archive |
| [Ràng buộc/ngân sách EKS ngày 16/10](aws-account-constraints-eks-2026-10-16.md) | Dự toán platform cũ; không dùng làm ngân sách hiện hành cho ba EC2 |
| [Tổng quan và phân công ban đầu](planning/initial-project-overview.md) | Bản tổng quan, năm vai trò và lịch GĐ1–GĐ9 trước khi có kế hoạch điều phối chi tiết |
| [Phạm vi LLMOps ban đầu](planning/llmops-responsibilities.md) | Ghi chép tư vấn/phân công cũ; không dùng làm chính sách bảo mật hoặc kế hoạch triển khai hiện tại |
| [Mẫu tài liệu ban đầu](planning/initial-document-template.md) | Giữ nguyên file `docs/how-to-write-doc.md` trên main trước khi tổ chức lại; mẫu đang dùng nằm ở [reference](../reference/design-document-template.md) |
| [Thiết kế LLMOps ngày 04/10/2026](rag/llmops-design-2026-10-04.md) | Giữ bản báo cáo thiết kế gốc; thiết kế chuyên môn RAG đang tham khảo đặt ở [pipeline-design.md](../engineering/llmops/pipeline-design.md) |
| [Prompt và ghi chép ban đầu](rag/initial-prompt.md) | Nội dung khởi tạo ý tưởng; không dùng như danh sách quyết định đã chốt |
| [Ảnh tham khảo kiến trúc ban đầu](rag/assets/architecture-prompt.jpg) | Giữ nguyên ảnh đã có trong thư mục thiết kế gốc |

Tài liệu đọc trước khi triển khai: [kiến trúc tổng thể](../architecture/overview.md) và [kế hoạch nhóm](../project/execution-plan.md). Bằng chứng review theo ngày nằm riêng ở [evidence/reports/](../evidence/reports/).
