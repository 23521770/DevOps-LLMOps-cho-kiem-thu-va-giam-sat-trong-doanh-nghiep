# Kiểm chất lượng source automation

**Owner:** Tường Vân; Lân review state/key, Phúc review probe Linux. **Cập nhật:** 22/10/2026.

Các checker ở đây chỉ đọc/phân tích source, không thực thi script AWS hoặc probe trên EC2. Source của workflow nằm tại [automation.yml](../../.github/workflows/automation.yml). Workflow chỉ có quyền `contents: read`, không nhận credentials AWS và không chạy Plan/Apply.

## PowerShell

Yêu cầu PowerShell **7.2.11+** cho PSScriptAnalyzer **1.25.0**. Các entrypoint vận hành khác giữ minimum PowerShell 7.2. Chuẩn bị module một lần bằng công cụ quản lý module của PowerShell, hoặc dùng manifest của module đã tải ngoài repo:

```powershell
Install-Module -Name PSScriptAnalyzer -RequiredVersion 1.25.0 -Scope CurrentUser
pwsh -NoProfile -File ./ops.ps1 lint powershell
```

Nếu module nằm ngoài đường dẫn tìm module mặc định:

```powershell
pwsh -NoProfile -File ./ops.ps1 lint powershell -AnalyzerPath 'DUONG_DAN_NGOAI_REPO/PSScriptAnalyzer/PSScriptAnalyzer.psd1'
```

Đây là input đường dẫn manifest, không phải nơi nhập credentials. Checker không tự tải/cài module; module thiếu hoặc sai version trả exit 1. Trong CI, module được tải vào runner temp từ release 1.25.0 và kiểm SHA-256 trước khi giải nén.

[Test-PowerShell.ps1](Test-PowerShell.ps1) parse syntax của `ops.ps1`, các file `.ps1/.psm1/.psd1` trong `scripts/` và `infrastructure/`, bỏ `.terraform`. Sau đó chạy 10 rules đã chọn tại [PSScriptAnalyzerSettings.psd1](PSScriptAnalyzerSettings.psd1); warning/error của policy làm exit 1. Rule set tập trung vào command injection, automatic variables, password/plaintext, empty catch, hashing và biến/tên hàm. PASS này không có nghĩa đã thỏa mọi rule style của PSScriptAnalyzer.

Không bắt UTF-8 BOM theo Windows PowerShell 5 vì repo yêu cầu PowerShell 7; không đổi các log `Write-Host` hoặc globals của fixture chỉ để đạt rule style. Các thay đổi policy phải được review cùng code và test. Exit 0 khi syntax/policy đạt; exit 1 khi syntax lỗi, thiếu tool hoặc có diagnostics. Chạy lại không sửa source.

## Bash

Yêu cầu Linux/Ubuntu WSL, Bash và đúng **ShellCheck 0.11.0**, **shfmt v3.12.0** trong PATH. Repo pin hai version này; cách tải và SHA-256 nằm trong bước chuẩn bị của workflow. Thành viên có thể đặt binaries đã xác minh ngoài repo rồi thêm thư mục đó vào PATH của phiên WSL.

Từ gốc repo trong WSL:

```bash
bash scripts/quality/check-bash.sh
python3 -m unittest discover -s infrastructure/kubernetes/tests -v
```

[check-bash.sh](check-bash.sh) kiểm dependency/version, tìm Bash source trong `scripts/` và `infrastructure/`, rồi gọi `bash -n`, `shellcheck` và `shfmt -i 2 -d`. Danh sách file dùng temp local và được dọn khi exit; discovery lỗi phải dừng, không kiểm một phần rồi báo PASS. Nó không chạy các script được kiểm, không SSH hoặc gọi endpoint registry. Exit khác 0 khi thiếu tool/version, syntax, lint hoặc format lỗi; script chạy lại an toàn và không tự sửa định dạng. Sửa định dạng có chủ đích bằng `shfmt -i 2 -w DUONG_DAN_FILE.sh`, rồi kiểm lại.

Node unittest dùng CLI giả và PATH giới hạn; không thay output thật của ba EC2. Tests Python ở đây là `unittest`, tên `test_*.py` cũng tương thích discovery của pytest nhưng không có nghĩa đã chuyển framework.

## Local và CI

`ops.ps1 test powershell` chạy bốn bộ runner mô phỏng; `ops.ps1 lint powershell` là checker source riêng. Workflow gọi cùng các entrypoint này và checker Bash. Kiểm local đạt không xác nhận một GitHub Actions run đã thành công; kết quả CI phải ghi URL/run riêng khi thực sự chạy.

Nguồn: [PSScriptAnalyzer](https://learn.microsoft.com/en-us/powershell/utility-modules/psscriptanalyzer/overview), [Pester naming](https://pester.dev/docs/quick-start/), [GitHub Actions security](https://docs.github.com/en/actions/reference/security/secure-use), [ShellCheck 0.11.0](https://github.com/koalaman/shellcheck/releases/tag/v0.11.0), [shfmt 3.12.0](https://github.com/mvdan/sh/releases/tag/v3.12.0).
