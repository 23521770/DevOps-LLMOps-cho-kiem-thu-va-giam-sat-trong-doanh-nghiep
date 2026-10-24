# Lịch sử kiểm chứng automation

**Phạm vi:** tóm tắt kết quả local ngày 20–22/10/2026, thay bốn báo cáo toolchain/shared/audit/refactor. Đây là kết quả đã ghi trước lần gộp tài liệu; không chạy lại các suite hoặc gọi AWS trong lần này. Source lúc refactor: working tree nhánh `codex/terraform-bootstrap-automation`, HEAD `4abd4ed`.

Cách tổ chức hiện hành ở [automation.md](../../architecture/automation.md); lệnh chạy và owner ở [scripts/README.md](../../../scripts/README.md). Tiến độ theo AUT trong [checklist](../../evidence/README.md).

<a id="toolchain"></a>
## Toolchain — 20/10/2026

- Checker có **14 case mô phỏng đạt**: thiếu tool, version, CLI lỗi, cảnh báo, JSON và exit code.
- Kiểm CLI local thật theo scope All đạt 8 mục; chỉ gọi lệnh version, không xác nhận AWS session, IAM, Docker daemon hoặc cluster.
- Rà trước push cùng ngày chạy lại **14 checker + 34 bootstrap = 48 case đạt**, 22 ignore probes đạt. Pattern scan snapshot không thay secret scan toàn Git history.
- Bootstrap script ngày 20/10 có **34 mock cases đạt**; Terraform/AWS đều giả. Sáu Terraform mock tests của đợt code ban đầu là phép kiểm riêng, không được coi là đã chạy lại cùng PowerShell.

<a id="shared"></a>
## Foundation/key wrapper — 21/10/2026

Suite ban đầu **30 case đạt**, về sau mở rộng Status lên **43 case đạt**. Dùng child PowerShell, temp paths có khoảng trắng, CLI/key giả; không gọi AWS hoặc tạo private key thật.

Những hành vi đã kiểm:

- Plan chấp nhận exit 0/2, dừng khi init/validate/show lỗi, không tự Apply.
- Backend/account/workspace đúng scope; chặn bootstrap state key, tham số môi trường ngoài dự kiến và tên plan thoát root.
- Saved plan/receipt/code/input hashes phải khớp; chặn delete/replacement, plan cũ, replay sau apply hoặc receipt không ready.
- Verify yêu cầu no-change; Status chỉ đọc đúng ba IDs từ state, phân biệt health EC2 với SSH/Kubernetes.
- SSH key mới phải ngoài repo; giữ cặp có sẵn, chặn cặp thiếu hoặc public key sai; WhatIf không tạo; native CLI lỗi trả lỗi.
- Profile có hiệu lực trong tiến trình gọi và được khôi phục. Fixture key không phải khóa sử dụng được.

Lượt đầu lỗi ở harness xử lý parameter-binding error đã sửa rồi chạy lại đủ suite. Mock không chứng minh effective IAM, capacity, lock concurrency hoặc khôi phục cloud.

<a id="cli"></a>
## CLI chung — 22/10/2026, đợt 1

Thêm ops.ps1: route cố định tới script domain, kiểm task/params, dùng child process và giữ stdout/stderr/exit code. Không nhận chuỗi lệnh tùy ý; task thiếu action chỉ help; Apply không tự Plan; không tạo deploy/cluster-health placeholder.

Baseline trước tách thư viện: **130 case PowerShell đạt = 14 toolchain + 34 bootstrap + 43 shared/key + 39 CLI**. Node suite riêng có 6 methods đạt. Không đổi AWS, key, inputs hoặc state.

<a id="refactor"></a>
## Refactor — 22/10/2026, đợt 2

Checker chuyển vào scripts/setup, file cũ thành shim. Common bootstrap/shared thành loader cho 6 và 4 nhóm hàm; 28 hàm giữ hành vi, ngoại lệ cần thiết là tính repo root của backup tăng một cấp do chuyển vào lib. Có regression test chặn backup trong repo.

Tham số chính đổi thành AwsProfile, giữ alias Profile để tránh đụng biến tự động PROFILE. Giữ Invoke-* vì điều phối nhiều action; tests là PowerShell runner, chưa chuyển sang Pester. Giữ các tên thư mục module/enviroment theo quyết định repo.

| Phép kiểm đã chạy | Kết quả tại mốc này |
|---|---|
| PowerShell fixtures | **139 đạt = 16 toolchain + 36 bootstrap + 43 shared/key + 44 CLI**, exit 0 |
| Node preflight fixtures | **6 unittest methods đạt**, 23,560 giây; không kiểm node thật |
| PowerShell syntax/policy | 24 file đạt với PSScriptAnalyzer 1.25.0, **10 rules được chọn**, không phải toàn bộ rules mặc định |
| Bash syntax/lint/format | 2 file đạt; ShellCheck 0.11.0, shfmt v3.12.0; không thực thi probe |
| Đường lỗi | Thiếu analyzer/ShellCheck trả lỗi; không tự cài tool hoặc biến lỗi thành PASS |
| Workflow source | YAML và sáu run steps parse hợp lệ; Windows/Linux jobs, contents:read, dependencies pin |
| Terraform | fmt check đạt; không init/validate/plan/apply/refresh trong đợt refactor |
| Docs ở mốc đó | 15 Markdown, 222 link local, 16 anchors đạt; snapshot trước các lần dọn docs sau đó |

Có source [automation.yml](../../../.github/workflows/automation.yml) nhưng chưa có URL/run ID GitHub được xác nhận; local PASS không phải CI PASS. Workflow không có AWS secrets/OIDC/apply. Pin/checksum cụ thể giữ tại workflow và [quality README](../../../scripts/quality/README.md), tránh thêm một bảng cấu hình cạnh tranh.

Các bộ kiểm hiện hành: [bootstrap](../../../infrastructure/terraform/bootstrap/tests/Test-StateBootstrapScripts.ps1), [shared](../../../infrastructure/terraform/enviroment/shared/tests/Test-SharedInfrastructureScripts.ps1), [CLI](../../../scripts/tests/Test-OpsEntrypoint.ps1), [node](../../../infrastructure/kubernetes/tests/test_node_prerequisites.py). Chưa có triển khai Ansible/cluster, CLI deploy/cluster-health hoặc xác nhận production readiness từ các kết quả trên.
