# Thiết kế luồng CI/CD

**Flow triển khai hiện hành:** candidate → dev smoke → evaluation/gate → staging acceptance → production PR được duyệt → Argo verify. Ba env là bắt buộc; xem [CI/CD chi tiết](ci-cd-design.md) và [contract môi trường](../../architecture/environments.md). Các bước CI cơ bản bên dưới chưa triển khai CD.

> Đây là luồng dự kiến. Workflow hiện tại chưa cài package hoặc build; root tests còn lỗi import. Xem [bằng chứng ngày 16/10](../../evidence/reports/project-audit-2026-10-16.md) và [thiết kế tích hợp](ci-cd-design.md) trước khi dùng danh sách bước bên dưới như checklist triển khai.

## 1. Mục tiêu
Tự động kiểm tra thay đổi trước khi merge và triển khai
ứng dụng RAG.

## 2. CI cơ bản — Task 2
Công cụ: GitHub Actions.

Workflow được kích hoạt khi:
- Có Pull Request vào main.
- Có commit được push lên main.
- Thành viên chạy workflow thủ công.

Các bước:
1. Checkout mã nguồn.
2. Thiết lập môi trường Python.
3. Cài ứng dụng và dependencies.
4. Chạy unit test bằng pytest.
5. Build Python package bằng công cụ build.

Điều kiện thành công:
- Dependencies được cài thành công.
- Toàn bộ unit test vượt qua.
- Build package thành công.

Nếu một bước thất bại, CI báo lỗi để thành viên sửa
trước khi merge.

## 3. Mở rộng trong các giai đoạn tiếp theo
1. Kiểm tra mã nguồn bằng SAST.
2. Quét dependencies bằng SCA.
3. Build và quét Docker image bằng Trivy.
4. Chạy RAG evaluation.
5. Kiểm tra Security Gate và Quality Gate.
6. Triển khai phiên bản đạt yêu cầu.
7. Theo dõi hệ thống sau triển khai.

## 4. Phối hợp giữa các thành viên
- Vân: thiết lập CI và tích hợp security checks.
- Phú: cung cấp ứng dụng RAG, dependencies và evaluation.
- Lân: cung cấp Dockerfile và hạ tầng triển khai.
- Kiệt: thiết lập observability và dashboard.
- Phúc: phối hợp cơ chế triển khai và kiểm tra reliability.

## 5. Các quyết định cần thống nhất
- Phiên bản Python.
- Cấu trúc mã nguồn và cách build ứng dụng.
- Lệnh chạy unit test.
- Môi trường và phương thức triển khai.

Task 2 triển khai CI cơ bản; CD được bổ sung ở giai đoạn sau.
