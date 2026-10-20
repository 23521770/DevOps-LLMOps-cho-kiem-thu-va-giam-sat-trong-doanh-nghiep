# Quy trình làm việc với Git

**Ba môi trường:** dùng cùng `main` và PR sửa `gitops/environments/dev|staging|production`, không cần ba nhánh code dài hạn. Staging chỉ nhận candidate PASS; production phải có staging evidence và reviewer độc lập. Xem [CI/CD hiện hành](ci-cd-design.md).

## 1. Nhánh chính
- main chứa code đã được review và kiểm tra.
- Các thay đổi được đưa vào main thông qua Pull Request.

## 2. Quy tắc đặt tên nhánh
- feature/<ten-chuc-nang>: phát triển chức năng.
- fix/<ten-loi>: sửa lỗi.
- ci/<ten-cong-viec>: cấu hình pipeline.
- docs/<ten-tai-lieu>: viết tài liệu.

Ví dụ:
- feature/rag-retriever
- fix/document-parser
- ci/basic-build-test
- docs/git-workflow

## 3. Quy trình thực hiện
1. Lấy phiên bản mới nhất của main.
2. Tạo nhánh riêng cho công việc.
3. Viết code và kiểm tra trên máy.
4. Commit và push nhánh lên GitHub.
5. Mở Pull Request vào main.
6. Một thành viên khác review.
7. Sửa các vấn đề được phát hiện.
8. Merge khi được chấp thuận và các kiểm tra CI thành công.
9. Xóa nhánh đã hoàn thành.

Trước khi CI được thiết lập, ghi kết quả kiểm tra thủ công
trong Pull Request.

## 4. Quy tắc commit
Dùng định dạng: <loai>: <mo-ta-ngan>

Ví dụ:
- feat: add document chunking
- fix: handle empty documents
- ci: add build and unit tests
- docs: define git workflow

## 5. Nội dung Pull Request
- Công việc đã thực hiện.
- Các thay đổi chính.
- Cách kiểm tra và kết quả.
- Vấn đề còn tồn tại, nếu có.

## 6. Bảo vệ thông tin
- Không commit file .env, API key hoặc AWS credentials.
- Không đưa tài liệu doanh nghiệp nhạy cảm lên repository.
- Có thể dùng .env.example để mô tả biến môi trường,
  nhưng không chứa giá trị bí mật.