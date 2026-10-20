# Rà soát trước khi push — 20/10/2026

**Phạm vi:** working tree chưa commit trên `main`, nền `d8ea79b4eb0fba9c55e55492cc4ae83f1d0ce144`; Terraform bootstrap, kiến trúc/danh mục automation và checker. Remote `main` được kiểm bằng `git ls-remote`, cùng SHA tại thời điểm rà soát. **Kết luận:** phần bổ sung không phát hiện secret theo các mẫu đã quét, nhưng repository có private key đã commit từ trước và chưa xác nhận hết hiệu lực. Chưa thể xác nhận toàn bộ repo an toàn để xuất bản.

## 1. Phát hiện cần xử lý: private key trong Git

`devops-cloudstack-key.pem` ở gốc repo được Git theo dõi. Chỉ kiểm dòng header để xác nhận loại private key; không in hoặc đưa phần dữ liệu khóa vào báo cáo.

- Commit thêm file: `1f0e2879973015a51865fd2719d737a0ec2b37a8` — `Add infrastructure configuration`.
- Git Author và Committer: `23521770`; thời gian `2026-10-12T19:44:43+07:00`.
- Commit nằm trong lịch sử `origin/main`; Git local không chứng minh ai thực hiện lần push lên GitHub.
- Người vận hành chưa rõ khóa còn được dùng trên EC2 nào. Chưa kiểm AWS/authorized_keys, nên không xác nhận khóa đã vô hiệu hay đã bị sử dụng trái phép.

`.gitignore` đã bổ sung chặn khóa mới và `.env.*`, giữ `.env.example` trackable. Quy tắc ignore không bỏ theo dõi file key đã commit: file hiện vẫn được tracked. Không xóa file local, thay khóa EC2, stage/commit/push hoặc rewrite history trong lần kiểm tra này.

Trình tự xử lý: xác định các nơi còn cho phép public key tương ứng; chuẩn bị đường truy cập thay thế; kiểm chứng đăng nhập bằng khóa mới rồi gỡ quyền của khóa cũ trên tất cả nơi sử dụng. Sau đó bỏ theo dõi file private key, giữ bản local được bảo vệ nếu còn cần, và commit thay đổi bảo vệ repo. Xem [hướng dẫn AWS về thay public key](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/replacing-key-pair.html). Chỉ xóa key pair trong AWS Console không xóa public key đã cài trong `authorized_keys` của instance. [AWS: tác động của việc xóa key pair](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/delete-key-pair.html).

Nếu cần loại bỏ file khỏi lịch sử, lập kế hoạch phối hợp các thành viên trước khi rewrite/force-push. Việc xóa file ở commit mới không thu hồi khóa hoặc xóa bản trong commit cũ. GitHub khuyến nghị thu hồi/rotate secret trước; rewrite history có ảnh hưởng tới clones/PR/commit hashes. [Hướng dẫn GitHub](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository).

## 2. Phần mới và các file Terraform local

- Kiểm 33 file mới/sửa ban đầu: 31 file text được quét mẫu; hai ảnh kiến trúc Terraform đã xem, không thấy credential trong ảnh.
- Quét bổ sung 116 file text thuộc snapshot tracked và untracked có thể đưa lên Git: không có kết quả khớp các mẫu AWS access key, GitHub token, OpenAI key, private-key marker hoặc secret assignment đã dùng. File private key được xử lý riêng như mục 1.
- `bootstrap.tfvars`, `backend.hcl`, saved plan, state, state backup, metadata `.terraform/` và backend tạm đều bị ignore và chưa tracked.
- `backend.tf` chỉ có partial backend S3 rỗng; templates và provider lock file có thể đưa lên Git. Tên bucket/region trong hướng dẫn không phải credential.
- Đây là quét pattern ở snapshot hiện tại và rà soát source, không phải quét toàn bộ mọi commit cũ bằng công cụ chuyên dụng.

## 3. Kiểm tra hành vi và hồi quy

```powershell
pwsh -NoLogo -NoProfile -File .\scripts\tests\Test-ToolchainScript.ps1
pwsh -NoLogo -NoProfile -File .\infrastructure\terraform\bootstrap\tests\Test-StateBootstrapScripts.ps1
```

Kết quả chạy lại: **14/14 checker tests, 34/34 bootstrap tests đạt; cả hai exit 0.** CLI AWS/Terraform trong bộ bootstrap và CLI trong bộ checker đều được mô phỏng; không apply/migrate hoặc gọi cloud thật.

Rà source xác nhận checker chỉ gọi version local. Bootstrap mặc định Verify, phân biệt plan exit 2; Create có plan/review guard, chặn delete/replace/update; migration có backup/checksum, giữ lineage/mapping và dừng khi state đích đã tồn tại. Các guard này không thay cho concurrency/recovery drill trên AWS. Verify/Connect có Terraform plan nên có thể tạo/xóa lock S3 khi chạy thật.

**22 phép kiểm ignore đạt**, gồm `.env.production`, khóa mới, artifacts Terraform, và việc vẫn theo dõi được examples/code/lock file. `git diff --check` đạt. Lần rà soát này không commit/push, không đổi branch và không sửa tài nguyên AWS.

## 4. Khắc phục tiếp theo trong cùng ngày

Sau lần rà soát, người dùng yêu cầu xử lý key: đã bỏ theo dõi trong index nhưng giữ file local, và kiểm kê AWS ở 17 region đã bật của account bootstrap. Kết quả, trạng thái mới và giới hạn được ghi trong [báo cáo khắc phục](ssh-key-remediation-2026-10-20.md); các mô tả ở mục 1–3 phía trên là snapshot trước bước khắc phục.
