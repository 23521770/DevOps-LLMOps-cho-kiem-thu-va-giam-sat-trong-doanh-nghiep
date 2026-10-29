# Tài liệu đồ án nhóm 5

**Cập nhật 27/10/2026.** Đây là trang chọn đường đọc. Trạng thái triển khai và bằng chứng chỉ theo dõi tại [checklist chung](evidence/README.md); không lấy audit cũ làm hiện trạng.

## Đọc theo việc bạn đang làm

| Câu hỏi | Tài liệu cần mở |
|---|---|
| Hôm nay nhóm đã có gì, còn thiếu gì? | [Checklist nghiệm thu và hiện trạng](evidence/README.md) |
| Mình được giao gì, phụ thuộc ai, khi nào bàn giao? | [Kế hoạch nhóm](project/execution-plan.md) |
| Flow LLMOps cần chứng minh điều gì? | [Sơ đồ high level](architecture/llmops-high-level.md); cần giải thích sâu thì đọc [vòng đời LLMOps](engineering/llmops/llmops-lifecycle.md) |
| Hệ thống tách ba môi trường ra sao? | [Thiết kế dev/staging/production](architecture/environments.md) |
| Vừa làm đồ án Kubernetes vừa học và ôn CKA theo từng bước? | [Lộ trình Kubernetes/CKA](reference/kubernetes-cka-learning-path.md) |
| Chuẩn bị chạy code/script? | [Danh mục lệnh](../scripts/README.md), [hướng dẫn RAG](../llmops-model-eval-db-design/rag_prototype/GUIDE_LOCAL.md) |
| Thiết kế phần mình sở hữu nằm ở đâu? | [Mục lục engineering theo owner](engineering/README.md) |

Người mới chỉ cần đọc checklist → sơ đồ → kế hoạch, rồi vào phần chuyên môn. Không cần đọc hết archive hoặc bài học dài trước khi nhận việc.

## Sáu thư mục, mỗi phần một trách nhiệm

| Thư mục | Nội dung giữ tại đây | Không dùng để |
|---|---|---|
| [project/](project/) | Mục tiêu, phân công, lịch và cách phối hợp | Ghi lại từng lần test |
| [architecture/](architecture/) | Quyết định và contract liên phần, topology, môi trường, ràng buộc | Sao chép hướng dẫn chạy từng script |
| [engineering/](engineering/README.md) | Thiết kế chi tiết của từng chuyên môn | Tự công bố tiến độ khác checklist |
| [evidence/](evidence/README.md) | Checklist hiện hành và tham chiếu bằng chứng | Tạo audit Markdown cho mỗi lượt sửa |
| [reference/](reference/) | Tài liệu tự học, ví dụ và mẫu | Coi code trong bài học là code đang triển khai |
| [archive/](archive/README.md) | Quyết định đã thay thế và ba bản lịch sử theo chủ đề | Giữ thêm bản thiết kế trùng hoặc dùng snapshot cũ làm hiện trạng |

Năm thư mục chuyên môn vẫn giữ trong engineering: devsecops, gitops, infrastucture, llmops, observability. Hướng dẫn chạy giữ cạnh code.

## Nguồn chính của từng chủ đề

| Chủ đề | Nguồn chính |
|---|---|
| Tiến độ và nghiệm thu | [Checklist chung](evidence/README.md); lịch/owner chi tiết ở [execution plan](project/execution-plan.md) |
| Flow và hợp đồng toàn hệ thống | [High level](architecture/llmops-high-level.md), [overview](architecture/overview.md) khi cần deep dive |
| Môi trường, isolation, promotion | [environments.md](architecture/environments.md); ENV-01–ENV-12 giữ làm tiêu chí thiết kế |
| AWS account, sizing, chi phí | [aws-account-constraints.md](architecture/aws-account-constraints.md), luôn đọc ngày snapshot |
| Tool theo flow | [toolchain-map.md](architecture/toolchain-map.md) |
| Tổ chức automation | [automation.md](architecture/automation.md); lệnh chạy tại [scripts/README.md](../scripts/README.md) |
| Terraform AWS / OS và cluster | [Terraform README](../infrastructure/terraform/README.md), [thiết kế Ansible](engineering/infrastucture/ansible-bootstrap.md) |
| CI/CD / health / RAG / observability | Vào [engineering theo owner](engineering/README.md) |
| Học thêm | [Terraform practical guide](reference/terraform-practical-guide.md), [DevOps guide](project/devops-project-guide.md), [nguồn LLMOps](reference/llmops-resources.md) |

Overview là tài liệu tra cứu chi tiết; không bắt cả nhóm đọc hơn một nghìn dòng để biết việc tiếp theo. Hình xuất theo thời điểm chỉ để minh họa; sửa tại Markdown hoặc source diagram.

## Khi cập nhật tài liệu

1. Sửa tài liệu nguồn đã có trước. Chỉ tạo file mới khi có câu hỏi, người đọc và owner riêng.
2. Thay đổi thiết kế liên phần: sửa architecture; chi tiết của domain: sửa engineering; câu lệnh: sửa README cạnh code.
3. Khi kiểm tra: cập nhật dòng checklist có ID, owner, ngày, môi trường/commit, kết quả và link bằng chứng. Có code, mock PASS, CI PASS và cloud PASS là các mức riêng.
4. Test/scan lặp lại giữ log tại artifact của run hoặc nơi local ngoài Git rồi dẫn link; không tạo thêm file audit/validation cho từng lượt làm.
5. Incident hoặc quyết định lớn cần diễn giải: cập nhật lịch sử đúng chủ đề và dẫn từ checklist; chỉ tạo file khi chưa có nơi phù hợp.
6. 21 report rời trước đây đã được gộp: AWS/node, automation, RAG/CI ở [archive/reports/](archive/reports/); SSH key trong runbook; các mốc docs/quyết định tại archive README. Các bản gốc trùng đã xóa.
7. Chỉ giữ một nguồn cho mỗi chủ đề. Trước khi xóa bản trùng, gộp thông tin riêng còn cần, sửa link/anchor và kiểm tra phạm vi; không thêm README chỉ để chuyển hướng.
8. Không đưa key, credentials, state, saved plan hoặc inputs thật vào docs. Những hướng dẫn chạy và thiết kế còn mục đích riêng tiếp tục được giữ.

Nguồn dữ liệu/RAG: [prototype README](../llmops-model-eval-db-design/rag_prototype/README.md) và [verify guide](../llmops-model-eval-db-design/verify/verify_evidence_README.md). Mẫu thiết kế: [design-document-template.md](reference/design-document-template.md).
