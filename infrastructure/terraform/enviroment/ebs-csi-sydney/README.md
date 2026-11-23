# Identity EBS CSI cho cụm Sydney

**Owner:** Phúc; Lân review hạ tầng/IAM. Root này tạo IAM user riêng và inline policy cho controller CSI tại account `685623625363`, region `ap-southeast-2`. Chỉ cho tạo volume có hai tag sở hữu và attach/detach lên hai worker đang ghi trong source; không cấp EC2 admin. Hai worker đổi instance ID thì phải review source và Plan lại. Policy hiện chỉ phục vụ volume trống dùng EBS-managed encryption, không cấp snapshot hoặc KMS key tự quản lý.

Terraform **không tạo access key** và không lưu key vào state. Đây là phương án credential dài hạn tạm thời của lab vì account hiện chưa có IAM OIDC provider; cần RBAC, bảo vệ etcd/backup, quy trình xoay và thu hồi key. Không dùng key quản trị hoặc chia sẻ key ESO. Trước khi dùng cần hoàn thiện bootstrap Secret `ebs-csi-aws-credentials` trong `kube-system`, chỉ người vận hành quản lý object đó; Argo không sở hữu Secret. Chưa tạo key/Secret bằng runner này.

## Plan → Apply → Verify riêng

`manage_ebs_csi.py` kiểm STS/account, Terraform 1.16.6 và S3 backend riêng có lock; Plan chỉ chấp nhận tạo hoặc no-op đúng IAM user/policy. Saved plan, log và receipt ở thư mục Linux ngoài Git, mode riêng; receipt khóa source/plan trong hai giờ, Apply chặn replay. Khi Apply lỗi, đối soát state/AWS trước; không xóa marker hay retry mù. Verify kiểm no-change, không chứng minh CSI đã có quyền thật. Exit 0 là action thành công, khác 0 là lỗi.

Trong Ubuntu WSL, từ gốc worktree đã review, profile/CA đã cấu hình:

```bash
python3 infrastructure/terraform/enviroment/ebs-csi-sydney/scripts/manage_ebs_csi.py \
  --action plan --aws-profile nt548-new \
  --aws-cli '/mnt/c/Program Files/Amazon/AWSCLIV2/aws.exe'
```

Review `plan.txt` và `changes` ở `plan_dir` được in ra. Apply cần duyệt riêng và thêm `--action apply --plan-dir <plan_dir>`; Verify dùng cùng đường dẫn với `--action verify`. Không chạy Apply với plan cũ, action ngoài hai resource hoặc source chưa review.

Trước Apply, có thể mô phỏng policy trong saved plan bằng `simulate_ebs_policy.py --plan-dir <plan_dir> --aws-cli <AWS_CLI> --aws-profile nt548-new`. Các case kiểm tạo volume có/không có tag, gắn lên worker/control plane, xóa volume có/không có tag và quyền tạo key. IAM simulation không thực thi identity thật và không đảm bảo SCP/quyền runtime.

## Key và Secret bootstrap

Sau IAM Verify và quyết định tạo key riêng, tạo thư mục Linux home ngoài Git mode 0700. Người vận hành chạy `create_ebs_csi_key.py --file <FILE_MỚI> --aws-cli <AWS_CLI> --aws-profile nt548-new` trong terminal WSL tương tác. Script kiểm đúng account/user, không có group/managed policy lạ và policy khớp `policy-contract.json`; chỉ ghi file mới mode 0600, không in key hoặc tự thu hồi key cũ. Nếu request tạo key timeout, giữ file/đối soát IAM, không tự retry.

Chạy `verify_ebs_csi_key.py --file <FILE_MỚI> --aws-cli <AWS_CLI>`: STS phải đúng IAM user CSI, EC2 `CreateVolume --dry-run` có tag phải được phép và thiếu tag phải bị từ chối. Không có volume được tạo bởi bước này. Sau đó `79-bootstrap-ebs-csi-secret.yml` nhận `csi_secret_action=plan|apply|verify`, `csi_secret_file_path=<FILE_MỚI>` và `csi_aws_cli=<AWS_CLI>`, cần inventory ba EC2 đã xác thực. Playbook kiểm identity/DryRun trước, chỉ quản lý Secret `kube-system/ebs-csi-aws-credentials` với owner riêng, nhận hai giá trị qua file WSL và gửi stdin, không in giá trị; Plan và Apply tách riêng. Không truyền key bằng Ansible `-e` hoặc commit Secret vào Git.

Với AWS CLI Windows có khoảng trắng, truyền riêng tham số đường dẫn dưới dạng `-e '{"csi_aws_cli":"/mnt/c/Program Files/Amazon/AWSCLIV2/aws.exe"}'`; kiểu `-e 'csi_aws_cli=/mnt/c/Program Files/...'` có thể bị Ansible cắt đường dẫn.

## Chart và StorageClass

Nguồn chart pin 2.68.1 và checksum tại `gitops/platform/ebs-csi/`; preview với Helm v3, PyYAML và chart `.tgz` đã tải/kiểm từ upstream:

```bash
python3 infrastructure/kubernetes/ansible/scripts/preview_ebs_chart.py \
  --helm "$HOME/.local/share/nt548/eso-chart-preview/helm" \
  --chart "$HOME/.local/share/nt548/ebs-csi-review/aws-ebs-csi-driver-2.68.1.tgz"
```

Preview chỉ đọc file và render offline, không Sync cluster. Node plugin cần host network và đặc quyền để đọc metadata/gắn volume; controller không dùng host network và dừng khi thiếu credential riêng. StorageClass `nt548-ebs-gp3-retain` không đặt mặc định, mã hóa gp3 và đợi Pod được schedule; `Retain` giữ EBS sau xóa PVC nên cần quy trình kiểm và xóa riêng khi không còn dùng. Volume EBS/snapshot có thể phát sinh phí. VolumeSnapshot CRD/controller chưa cài; chưa có backup/restore EBS snapshot.

Preview cũng liệt kê image của controller, node và sidecar, bao gồm init container nếu có. Danh sách này phục vụ review và quét image; không chứng minh image sạch CVE. Checksum kiểm chart tải về ở bước preview, không tự xác minh chart Argo CD tải khi Sync. Các image trong chart hiện được tham chiếu theo tag, chưa pin theo digest.

Không Sync khi chưa có identity đã kiểm, bootstrap credential và review RBAC/image/tài nguyên. Một PVC thử nghiệm cần Plan chi phí/cleanup, test ghi/đọc sau thay Pod, xác nhận tag/attach và xóa theo quy trình có kiểm soát; một lần render không chứng minh CSI hoạt động.

Playbook `80-bootstrap-ebs-csi-application.yml` chỉ Plan/Apply/Verify hai object AppProject/Application và không Sync; Apply yêu cầu source đã khớp `origin/main` cùng source/state SHA từ Plan. Guard từ chối tiếp quản object CSI có sẵn. **Chưa có runner Sync/Verify CSI và runner thử PVC/cleanup**, nên chưa coi quy trình cài CSI hoặc thử storage là tự động hóa hoàn chỉnh; bổ sung và kiểm thử chúng trước khi thực thi Sync.
