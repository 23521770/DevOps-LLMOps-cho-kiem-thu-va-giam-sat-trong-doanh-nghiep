# Kiểm tra kiến trúc automation và toolchain checker — 20/10/2026

**Phạm vi:** [kiến trúc script](../../architecture/automation.md), [danh mục lệnh](../../../scripts/README.md), checker và bộ test mới. **Môi trường:** Windows, PowerShell 7.6.5. **Phiên bản source:** working tree chưa commit trên nền `d8ea79b4eb0fba9c55e55492cc4ae83f1d0ce144`; báo cáo này không xác nhận commit khác hoặc CI.

## 1. Kiểm tra mô phỏng

Từ gốc repo:

```powershell
pwsh -NoLogo -NoProfile -File .\scripts\tests\Test-ToolchainScript.ps1
```

**Kết quả: 14 passed, 0 failed; exit 0.** Mỗi case chạy checker trong PowerShell con, thay command discovery và toàn bộ CLI bằng fixture; không dùng API cloud hoặc binary Terraform/AWS/Docker/kubectl thật.

Các trường hợp được kiểm gồm bootstrap đạt; thiếu Git; AWS CLI v1; Terraform khác minor; khác patch cùng minor trả WARN; CLI exit lỗi dù output hợp lệ; JSON Terraform lỗi; Python dưới 3.11; phạm vi Python/Kubernetes; thiếu Compose plugin; All không gọi trùng; output bảng; pin Terraform không hợp lệ. Các case cũng chạy từ ngoài repo với đường dẫn có khoảng trắng và kiểm mọi CLI được gọi chỉ thuộc danh sách lệnh version.

## 2. Công cụ local thật

```powershell
pwsh -NoLogo -NoProfile -File .\scripts\Test-Toolchain.ps1 -Scope All -OutputFormat Json
```

**Kết quả: `passed: true`, 8 mục PASS; exit 0.**

| Công cụ | Version thực đọc được |
|---|---|
| PowerShell | 7.6.5 |
| Git | 2.55.0 |
| Terraform | 1.16.6 |
| AWS CLI | 2.35.9 |
| Python | 3.14.4 |
| Docker CLI | 29.7.2 |
| Docker Compose | 5.5.0 |
| kubectl client | 1.36.1 |

Đây là kiểm tra discovery/version theo PATH của process thực thi. Không kiểm IAM, đăng nhập AWS, state, Docker daemon, cluster server, dependencies ứng dụng hoặc khả năng build/chạy Compose của app. Version Git/Docker/kubectl đọc được chưa xác nhận tương thích với runtime triển khai.

## 3. Kiểm tra source và tài liệu

- Parser PowerShell: hai file checker/test mới, **0 lỗi cú pháp**.
- Link local/anchor và code fences trong các trang được thêm/cập nhật đã được kiểm tra.
- `docs/` giữ đúng sáu thư mục cấp đầu: project, architecture, engineering, evidence, reference, archive.
- `git diff --check` đạt; kiểm tra whitespace bổ sung cho các file mới vì chúng chưa được Git theo dõi.

Bootstrap entrypoint/helper và quy trình state không bị refactor trong thay đổi này. Không chạy lại bộ test bootstrap, Terraform apply/migration, kiểm tra cloud thật hoặc tích hợp workflow. [Bằng chứng bootstrap](bootstrap-validation-2026-10-20.md) là báo cáo riêng, có phạm vi riêng.
