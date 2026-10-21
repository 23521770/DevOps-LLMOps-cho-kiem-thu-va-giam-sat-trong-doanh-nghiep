# Báo cáo và bằng chứng

Phần này trả lời: **Phần nào đã chạy, bằng chứng và kết quả ở đâu?** Thư mục `reports/` được giữ nguyên bên trong `evidence/`.

## Báo cáo hiện có

| Báo cáo | Cách đọc |
|---|---|
| [Automation shared ngày 21/10/2026](reports/shared-automation-validation-2026-10-21.md) | Script key và Init/Plan/Apply/Verify foundation; 30 case CLI mô phỏng đạt, chưa chạy wrapper lên AWS/key thật; AGENTS.md ghi quy ước chủ động cập nhật script |
| [Compute discovery ngày 21/10/2026](reports/compute-discovery-2026-10-21.md) | API chỉ đọc: FREE/ACTIVE, credit 199.27 USD, type/AMI eligibility, quota và giá; code ba EC2 + key đã viết, chưa apply |
| [Network apply ngày 21/10/2026](reports/network-apply-2026-10-21.md) | Output người vận hành: VPC/subnet, routing active/associated, validate/plan/apply 6 tài nguyên SG; người vận hành xác nhận rules/no-change đạt, raw output hai kiểm tra cuối chưa đính kèm; chưa có EC2/Kubernetes |
| [Khắc phục key SSH ngày 20/10/2026](reports/ssh-key-remediation-2026-10-20.md) | Bỏ key khỏi Git index, giữ file local; account bootstrap có 17 region được kiểm, tổng 0 EC2/key pair; chưa xác minh account khác hoặc scrub history |
| [Rà soát trước push ngày 20/10/2026](reports/pre-push-review-2026-10-20.md) | Phát hiện private key đã tracked từ commit cũ; tăng ignore, quét snapshot và chạy lại 48 test mô phỏng; chưa thu hồi key hoặc rewrite history |
| [Kiểm tra automation ngày 20/10/2026](reports/automation-validation-2026-10-20.md) | 14 case mô phỏng cho checker và 8 mục CLI local thật đạt; kiểm kiến trúc/danh mục script, chưa gọi AWS/cluster hoặc nối CI |
| [Kiểm tra bootstrap ngày 20/10/2026](reports/bootstrap-validation-2026-10-20.md) | Tách kiểm tra Terraform ban đầu, output người vận hành chạy tay AWS đến `No changes`, và kiểm tra script PowerShell bằng CLI mô phỏng; chưa nghiệm thu concurrency/recovery/IAM đầy đủ |
| [Audit ba môi trường ngày 20/10/2026](reports/three-environments-audit-2026-10-20.md) | Đối chiếu 49 Markdown và HTML trước sửa; thiết kế dev/staging/production, bảo toàn tài liệu và kiểm tra link/diagram/Terraform; chưa deploy AWS |
| [Kiểm tra ví dụ Terraform ngày 20/10/2026](reports/terraform-guide-validation-2026-10-20.md) | Hai root modules trong tài liệu được validate trên WSL; phân biệt kiểm tra schema với triển khai AWS |
| [Quyết định platform ngày 20/10/2026](reports/platform-decision-2026-10-20.md) | Chuyển EKS sang ba EC2 tự dựng Kubernetes; phạm vi docs/sơ đồ, bản cũ được giữ và giới hạn xác minh |
| [Kiểm tra bảo toàn tài liệu trước merge ngày 17/10/2026](reports/docs-merge-audit-2026-10-17.md) | Đối chiếu toàn bộ file gốc trên main, phân biệt dời thư mục với xóa và bảng đường dẫn cũ → mới |
| [Rà soát repository ngày 16/10/2026](reports/project-audit-2026-10-16.md) | Phạm vi đã đọc, kết quả test/đối soát, giới hạn môi trường và khoảng trống triển khai tại thời điểm audit |
| [Review RAG prototype GĐ2](reports/rag-prototype-gd2.md) | Nhận xét thiết kế/prototype, phần còn thiếu và tiêu chí cần kiểm tra; phân biệt nhận xét với kết quả thực chạy |
| [Đối chiếu RAG–CI/CD ngày 11/10/2026](reports/rag-ci-cd-alignment-gd2-2026-10-11.md) | Những điểm đã khớp/chưa khớp giữa RAG và CI/CD tại thời điểm review |

Các báo cáo phản ánh thời điểm và phạm vi được ghi trong từng file. Một báo cáo lịch sử không xác nhận commit hiện tại hoặc hạ tầng live đã đạt cùng kết quả.

## Bổ sung kết quả mới

Đặt báo cáo có ngày trong `reports/`. Ghi mục tiêu kiểm tra, commit, môi trường, lệnh, exit code, kết quả, link log/artifact và các phần chưa chạy. Giữ số đo thực tế tách khỏi output ví dụ, mock và mục tiêu dự kiến; dẫn ngược về thiết kế liên quan trong [engineering/](../engineering/README.md).

Hướng dẫn tạo và đối soát evidence cho dữ liệu vẫn ở cạnh công cụ: [verify evidence guide](../../llmops-model-eval-db-design/verify/verify_evidence_README.md). Raw output lớn có thể giữ tại artifact của lần chạy và dẫn link từ báo cáo; không sao chép corpus hoặc thông tin bí mật vào tài liệu.

[Về mục lục tài liệu](../README.md).
