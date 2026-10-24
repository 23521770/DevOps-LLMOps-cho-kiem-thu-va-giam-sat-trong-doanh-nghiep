# Document Title

Khi viết thiết kế cho đồ án này, dùng [contract dev/staging/production](../architecture/environments.md): ghi tài nguyên dùng chung/tách riêng, quyền/data/budget/promotion và acceptance theo môi trường. Không coi ba file cấu hình là bằng chứng ba môi trường đã chạy.

**Owner:** <người chịu trách nhiệm>
**Reviewers:** <người nhận bàn giao / reviewer>
**Status:** <Draft / Accepted / Implemented / Verified / Historical>
**Last Updated:** <YYYY-MM-DD>
**Related Phase:** <giai đoạn / issue>
**Code snapshot:** <commit / PR, nếu có>

Chỉ ghi Accepted khi đã có quyết định review; Implemented cần source và Verified cần bằng chứng chạy. Một tài liệu có thể chứa các phần ở trạng thái khác nhau; ghi rõ từng phần.

## 1. Overview

Mục tiêu của tài liệu.

## 2. Requirements

Functional / Non-functional requirements.

Ghi ràng buộc account plan, credit/ngân sách, region, dịch vụ chưa xác minh và phạm vi triển khai. Với đồ án này, dẫn [AWS constraints](../architecture/aws-account-constraints.md) thay vì sao chép một bảng giá khác.

## 3. Proposed Design

Kiến trúc, diagrams, flows.

## 4. Technical Decisions

Lựa chọn công nghệ và lý do.

## 5. Failure Scenarios

Các trường hợp lỗi và cách xử lý.

## 6. Dependencies

Những thành phần hoặc thành viên liên quan.

## 7. Validation Plan

Cách chứng minh thiết kế hoạt động.

Tách kế hoạch kiểm tra khỏi kết quả đã chạy. Cập nhật ID tương ứng trong [checklist chung](../evidence/README.md), ghi ngày, commit, môi trường, lệnh, exit code, đầu ra và giới hạn. Dẫn link artifact/run khi có; không tạo Markdown audit riêng cho mỗi lượt kiểm. Không lưu credentials hoặc raw secret trong evidence.

## 8. Open Questions

Vấn đề chưa được thống nhất.
