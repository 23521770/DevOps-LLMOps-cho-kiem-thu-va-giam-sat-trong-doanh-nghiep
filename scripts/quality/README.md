# Kiểm chất lượng source automation

**Owner:** Tường Vân; Lân review state/key, Phúc review probe Linux. **Cập nhật:** 22/10/2026.

Các checker ở đây chỉ đọc/phân tích source, không thực thi script AWS hoặc probe trên EC2. Workflow GitHub hiện hữu ở [automation.yml](../../.github/workflows/automation.yml); stage Jenkins thay thế đang được chuẩn bị trong [Jenkinsfile](../../Jenkinsfile). Fixture không chạy Plan/Apply AWS thật; agent Jenkins hiện vẫn có instance profile, nên không coi việc xóa biến môi trường là cách ly code PR.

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

[check-bash.sh](check-bash.sh) kiểm dependency/version, tìm Bash source trong `scripts/`, `infrastructure/` và `ci/`, rồi gọi `bash -n`, `shellcheck` và `shfmt -i 2 -d`. Danh sách file dùng temp local và được dọn khi exit; discovery lỗi phải dừng, không kiểm một phần rồi báo PASS. Nó không chạy các script được kiểm, không SSH hoặc gọi endpoint registry. Exit khác 0 khi thiếu tool/version, syntax, lint hoặc format lỗi; script chạy lại an toàn và không tự sửa định dạng. Sửa định dạng có chủ đích bằng `shfmt -i 2 -w DUONG_DAN_FILE.sh`, rồi kiểm lại.

Node unittest dùng CLI giả và PATH giới hạn; không thay output thật của ba EC2. Tests Python ở đây là `unittest`, tên `test_*.py` cũng tương thích discovery của pytest nhưng không có nghĩa đã chuyển framework.

## Secret scan cho Jenkins PR/source

**Owner:** Vân; Phúc review và vận hành agent. Runtime: Python **3.11+**, Git, Gitleaks **8.24.2** (Linux/Windows x64). [Jenkinsfile](../../Jenkinsfile) gọi [scan-secrets.py](scan-secrets.py) ngay sau Checkout, trước hai stage test hiện có. Hướng dẫn job và ranh giới tại [README CI](../../docs/engineering/devsecops/README.md#jenkins-prsource--gitleaks-gate).

### Cài scanner một lần, ngoài repository

Script không tự cài trong job. [Playbook agent](../../infrastructure/jenkins/ansible/playbooks/10-agent.yml) cài một lần trên `ci-linux-1` sau review; thành viên có thể cài local để chạy fixture. [install-gitleaks.py](install-gitleaks.py) tải đúng release qua HTTPS, kiểm SHA-256 đã pin trước khi lấy binary; không dùng `latest`, không cần sudo. Chỉ hỗ trợ Linux/Windows x64, không tự fallback kiến trúc. Destination phải mới và ngoài mọi Git repo; có sẵn thì exit 2, giữ nguyên bộ cài. Nếu tải/checksum lỗi, dừng, kiểm mạng/TLS hoặc release; không bỏ kiểm checksum. Nếu ghi file lỗi giữa chừng, kiểm và dọn đúng destination riêng trước khi thử lại.

```bash
# Linux/WSL, từ gốc repo; dùng thư mục chưa tồn tại
python3 scripts/quality/install-gitleaks.py --destination "$HOME/.local/nt548-gitleaks-8.24.2"
export PATH="$HOME/.local/nt548-gitleaks-8.24.2:$PATH"
gitleaks version
```

```powershell
# Windows x64; python là Python 3.11+ đã cài trên máy
python scripts/quality/install-gitleaks.py --destination "$env:LOCALAPPDATA/nt548-gitleaks-8.24.2"
$env:PATH = "$env:LOCALAPPDATA/nt548-gitleaks-8.24.2;$env:PATH"
gitleaks version
```

Checksum của [release 8.24.2](https://github.com/gitleaks/gitleaks/releases/tag/v8.24.2), từ [checksums chính thức](https://github.com/gitleaks/gitleaks/releases/download/v8.24.2/gitleaks_8.24.2_checksums.txt):

| Asset | SHA-256 |
|---|---|
| `gitleaks_8.24.2_linux_x64.tar.gz` | `fa0500f6b7e41d28791ebc680f5dd9899cd42b58629218a5f041efa899151a8e` |
| `gitleaks_8.24.2_windows_x64.zip` | `cc47fdc0364964e2d346fbbcbe4cc87f34d490b2647508fb05930d0ec2fbff07` |

### Chạy local và fixture

```bash
python3 scripts/quality/scan-secrets.py
python3 -m unittest discover -s scripts/quality -p 'test_*gitleaks.py' -v
python3 -m unittest discover -s scripts/quality -p 'test_scan_secrets.py' -v
```

Windows dùng `python` thay `python3`. Scanner không ở PATH thì truyền `--gitleaks /duong/dan/gitleaks`; fixture nhận biến môi trường `GITLEAKS_BIN` là đường dẫn binary thật. Thiếu binary khi chạy fixture là lỗi, không skip. Test bộ cài chỉ dùng archive giả trong bộ nhớ; test gate dùng Git và Gitleaks thật với repo tạm ngoài Git, sinh chuỗi hex ngẫu nhiên chưa từng được provider cấp phát, kiểm xong dọn repo/report. Không có token thật hoặc chuỗi giả cố định được commit.

| Kết quả | Exit của gate |
|---|---|
| Source sạch | `0` PASS |
| Phát hiện secret giả/thật | `1` FAIL |
| Thiếu/sai version scanner, checkout/HEAD lỗi, submodule chưa hỗ trợ, timeout, scan/report lỗi | `2` ERROR |

CLI có `--repo` (mặc định cwd, phải là root checkout), `--gitleaks` (mặc định PATH) và `--report` (file JSON mới **ngoài repo**). Có thể gọi script bằng đường dẫn tuyệt đối từ nơi khác với `--repo`. Gate chỉ đọc Git/source; chỉ ghi snapshot tạm và report, không fetch/cài scanner/SSH/cloud/deploy. Chạy lại an toàn; report đã tồn tại bị từ chối, cần chọn tên mới. Scanner dùng mã finding nội bộ `10`; wrapper ánh xạ thành `1`, mọi lỗi thành `2`.

### Phạm vi, report và false positive

Quét **snapshot tất cả blob được theo dõi tại HEAD** bằng `gitleaks dir`, không chỉ diff và không chỉ `src/`. Dùng `git ls-tree`/`git cat-file` để lấy đúng nội dung object, kể cả file bị `.gitignore` hoặc `export-ignore` che. Checkout shallow vẫn chứa tree/blob của HEAD nên không cần base SHA/unshallow; thiếu object làm ERROR, không quét một phần rồi PASS. Symlink chỉ quét text target, không đi theo link; submodule làm ERROR vì chưa có contract quét source lồng nhau. File local chưa commit, untracked, cache và venv nằm ngoài phạm vi. Local muốn quét thay đổi mới phải commit vào repo fixture/nhánh trước; lệnh trên không chứng minh working tree chưa commit sạch.

Theo [Gitleaks CLI 8.24.2](https://github.com/gitleaks/gitleaks/blob/v8.24.2/README.md#commands), `gitleaks git` đọc patch từ Git history; `gitleaks dir` đọc file thư mục. Gate này **không kiểm lịch sử**, kể cả secret thêm rồi xóa trong các commit trước HEAD. Incident/key cũ vẫn xử lý theo [runbook riêng](../../docs/engineering/devsecops/leaked-ssh-key-runbook.md); không coi gate PASS là bằng chứng đã thu hồi key hay sạch history. Nếu cần gate commit range sau này phải review contract base/merge-base và full history riêng.

Scanner luôn có `--redact=100`; stdout/stderr scanner và Git được capture, không chuyển vào console kể cả khi lỗi. Raw JSON đã redact chỉ tồn tại trong temp và được dọn. Report bàn giao còn commit/scope/version và vị trí/rule/line; loại hẳn `Match`, `Secret` và metadata tự do. Mặc định lưu tại thư mục temp riêng `nt548-secret-report-*/report.json` ngoài Git; console in đường dẫn để reviewer xem. Report tồn tại sau gate (kể cả finding); người chạy dọn sau review, không commit. Fixture truyền đường dẫn temp và tự dọn tất cả. Chưa archive report lên Jenkins; Phúc cần quyết định retention/quyền đọc khi chạy thật. Không in/copy raw secret để chẩn đoán.

Gate ép config `useDefault = true` trong temp, bỏ biến môi trường `GITLEAKS_*`, dùng ignore file rỗng và `--ignore-gitleaks-allow`. `.gitleaks.toml`, `.gitleaksignore` và inline allow của source không tắt gate. Với false positive: ghi rule/file/line và lý do không chứa secret, Vân đề xuất ngoại lệ nhỏ kèm fixture, Phúc review trước khi sửa config do gate sở hữu. Không thêm blanket allowlist/baseline hoặc đổi exit code để xanh. Nếu là secret thật: thu hồi/rotate trước, bỏ khỏi source, làm theo runbook rồi scan lại; redact không thay cho rotate.

Kết quả/ngày và giới hạn nghiệm thu tại [CI-03 trong checklist](../../docs/evidence/README.md#5-cicd-gitops-và-vận-hành--vân-phúc-kiệt). Fixture local không xác nhận Jenkins hoặc trigger/required check đã hoạt động.

## Local và CI automation

`ops.ps1 test powershell` chạy bốn bộ runner mô phỏng; `ops.ps1 lint powershell` là checker source riêng. Workflow gọi cùng các entrypoint này và checker Bash. Kiểm local đạt không xác nhận một GitHub Actions run đã thành công; kết quả CI phải ghi URL/run riêng khi thực sự chạy.

Nguồn: [PSScriptAnalyzer](https://learn.microsoft.com/en-us/powershell/utility-modules/psscriptanalyzer/overview), [Pester naming](https://pester.dev/docs/quick-start/), [GitHub Actions security](https://docs.github.com/en/actions/reference/security/secure-use), [ShellCheck 0.11.0](https://github.com/koalaman/shellcheck/releases/tag/v0.11.0), [shfmt 3.12.0](https://github.com/mvdan/sh/releases/tag/v3.12.0).
