# Identity AWS cho ESO của RAG dev

**Owner:** Phúc vận hành, Lân/Vân review IAM và control plane. Thiết kế nguồn nằm tại [luồng Secret](../../../../docs/engineering/gitops/README.md#env-config-secret); kết quả chạy có ngày nằm tại [checklist SEC-02](../../../../docs/evidence/README.md). Có source hoặc Plan đạt chưa có nghĩa ESO đã đọc được Secret.

## 1. Phần này làm gì?

ESO cần chứng minh với AWS rằng nó là ServiceAccount được cho phép. Root này chuẩn bị chỗ công bố thông tin xác minh chữ ký và quyền đọc dev. Khóa ký bí mật vẫn nằm ở control plane; API key Bedrock không phải đầu vào Terraform.

| Thành phần | Phạm vi của root này |
|---|---|
| S3 OIDC | Bucket mới `nt548-g5-oidc-public-682849160611-a7c9`; public GET đúng hai object `.well-known/openid-configuration` và `openid/v1/jwks`. ACL bị chặn, yêu cầu HTTPS; không public list hoặc write |
| IAM OIDC provider | Issuer `https://nt548-g5-oidc-public-682849160611-a7c9.s3.ap-southeast-1.amazonaws.com`, audience `sts.amazonaws.com` |
| IAM role | `nt548-g5-eso-rag-dev-reader`; trust khớp chính xác subject `system:serviceaccount:rag-dev:eso-aws-reader` và audience STS |
| IAM policy | Chỉ `GetSecretValue` và `DescribeSecret` trên ARN của Secret dev do root tạo |
| Secrets Manager | Tạo **vỏ Secret** `nt548/rag/dev/provider`, recovery window 30 ngày; chưa có phiên bản hay giá trị key |

Tổng cộng 11 Terraform resources. Không quản lý EC2, ECR, worker instance profile, API server, ESO/Reloader hoặc workload RAG. Cấu hình bucket có `force_destroy=false`; bucket/OIDC provider/Secret có `prevent_destroy`. Runner mặc định chỉ chấp nhận create/no-op. Chế độ `tls-hardening` ở mục 7 chỉ cho sửa đúng điều kiện deny HTTP của một bucket policy; không mở quyền update tùy ý hoặc delete/replace.

State dùng key riêng **`nt548/secrets/infrastructure.tfstate`** trong bucket state kín hiện có `uit-nt548-g5-llmops-tfstate-2026-a7c9`. Root chỉ kết nối backend; không sửa policy/public-access-block của bucket state. Account cố định `682849160611`, region `ap-southeast-1`, workspace `default`. Mẫu backend ở [backend.hcl.example](backend.hcl.example). Policy mẫu của bootstrap hiện chỉ có bootstrap/shared; người dùng IAM hạn chế cần policy backend đúng key mới và lockfile, không dùng policy shared rồi nới quyền đọc mọi state.

S3/Secrets Manager có thể phát sinh phí sau Apply. Quy trình này không gọi Bedrock và không đặt hạn mức chi tiêu cho Bedrock.

## 2. Chuẩn bị trong Ubuntu WSL

Chạy tại **gốc repo chính** trong Ubuntu WSL. Cần Terraform **1.16.6**, Ansible venv của nhóm, inventory IP hiện tại và SSH key đã nạp. Runner dùng AWS credential/profile có sẵn của WSL qua SDK Terraform; không cần cài thêm AWS CLI Linux. Dùng `--aws-profile TEN_PROFILE` nếu không dùng default. Không truyền access key hoặc API key trên command line.

Trước tiên chạy [playbook 73 Plan → Export → Verify](../../../kubernetes/README.md#23-chuẩn-bị-public-oidc-cho-eso-dev). Nó tạo hai tài liệu public trong `$HOME/.local/share/nt548/rag-oidc-dev/`. Runner đọc `public-jwks.json` và tự gọi lại 73 Verify trước Plan/Apply; dữ liệu cũ, SSH sai hoặc issuer ngoài baseline sẽ chặn thao tác. Không đọc private signing key.

Các lệnh dưới giả định terminal đã có `SSH_AUTH_SOCK` hợp lệ. Nếu đổi terminal, chuẩn bị lại phiên theo runbook Kubernetes; không copy passphrase vào script.

## 3. Plan AWS, chưa tạo 11 resources

```bash
"$HOME/.local/share/nt548/ansible-venv/bin/python" \
  infrastructure/terraform/enviroment/secrets/scripts/manage_identity.py \
  --action plan \
  --ca-bundle /mnt/c/Users/MSi/AppData/Local/nt548-aws-ca-bundle.pem
```

`manage_identity.py` là entrypoint của root này. Nó kiểm phiên bản, backend/account, public JWKS và cluster; chạy `init`, `validate`, `plan`, đọc saved plan để chặn resource ngoài allowlist rồi ghi receipt. Không tự Apply. CA bundle phải tồn tại và tin cậy; không dùng `--no-verify-ssl`. Máy không cần CA bổ sung có thể bỏ `--ca-bundle`.

Kết quả cần nhìn là `PLAN_READY`, `create_count` và `plan_dir`. Lần tạo đầu đầy đủ dự kiến 11 create; sau partial progress có thể ít hơn, phải đọc từng action. Xem `plan.txt`, `summary.json` trong `plan_dir` trước khi duyệt. Không đưa state/saved plan/receipt vào Git hoặc gửi toàn bộ log có thể chứa dữ liệu nhạy cảm.

Artifact nằm ngoài Git trong `$HOME/.local/share/nt548/rag-secret-infrastructure/`: backend config, Terraform data, từng thư mục Plan chứa `identity.tfplan`, inputs chỉ đường dẫn public JWKS, receipt và log. Thư mục mới mode `0700`, file mới `0600`. Backend S3 có khóa đồng thời; Plan có thể tạo/xóa lockfile tạm, không tạo tài nguyên của module.

Runner từ chối `TF_CLI_ARGS*`, `TF_LOG*`, `TF_DATA_DIR`, custom AWS endpoint và workspace khác default. Bỏ override cũ của terminal trước khi chạy; không bật log debug để vượt guard.

## 4. Apply riêng sau khi duyệt Plan

Đặt đường dẫn **đúng thư mục `plan_dir` đã review**, không tự chọn Plan mới nhất:

```bash
plan_dir="$HOME/.local/share/nt548/rag-secret-infrastructure/THU_MUC_PLAN_DA_REVIEW"
```

`THU_MUC_PLAN_DA_REVIEW` là chỗ cần thay bằng tên thật từ `PLAN_READY`. Chỉ sau khi người vận hành duyệt, chạy cụm Apply riêng:

```bash
"$HOME/.local/share/nt548/ansible-venv/bin/python" \
  infrastructure/terraform/enviroment/secrets/scripts/manage_identity.py \
  --action apply --plan-dir "$plan_dir" \
  --ca-bundle /mnt/c/Users/MSi/AppData/Local/nt548-aws-ca-bundle.pem
```

Runner so source/lock/helper/JWKS/inputs/saved-plan với receipt, giới hạn Plan trong 24 giờ, kiểm lại metadata live và chỉ Apply saved plan đã review. Nó ghi marker trước lúc Apply; Plan đã bắt đầu Apply không được replay. `APPLY_FINISHED` chỉ xác nhận lệnh Terraform thành công.

Nếu CLI lỗi giữa chừng, giữ artifact/state, kiểm Verify hoặc tạo Plan mới để đối soát tài nguyên đã tạo. Không xóa marker, force-unlock, destroy hoặc sửa state để cố chạy lại. Nếu source/public key thay đổi hay Plan quá hạn, tạo Plan mới và duyệt lại.

## 5. Verify AWS riêng, sau Apply

```bash
"$HOME/.local/share/nt548/ansible-venv/bin/python" \
  infrastructure/terraform/enviroment/secrets/scripts/manage_identity.py \
  --action verify --plan-dir "$plan_dir" \
  --ca-bundle /mnt/c/Users/MSi/AppData/Local/nt548-aws-ca-bundle.pem
```

Verify chạy refreshed Plan, yêu cầu không còn thay đổi và trả `AWS_NO_CHANGE`. Exit `0` là action hiện tại đạt; khác `0` dừng và đọc thông báo/log local. `sts_federation_verified=false` nhắc rằng Terraform no-change **chưa kiểm được token STS hay ESO**.

Sau no-change, kiểm endpoint thực tế bằng entrypoint chỉ đọc, không cần AWS credential:

```bash
python3 infrastructure/terraform/enviroment/secrets/scripts/check_oidc_endpoints.py \
  --ca-bundle /mnt/c/Users/MSi/AppData/Local/nt548-aws-ca-bundle.pem
```

Checker xác minh HTTPS discovery/JWKS trả 200, issuer/thuật toán đúng, bộ public keys khớp file export từ cluster; anonymous list bucket OIDC, đọc object khác, HTTP không TLS, list bucket state và đọc state identity đều phải trả 403. Không theo redirect; TLS vẫn được xác minh. Với phép kiểm state chỉ đọc HTTP status, không tải nội dung nếu phát hiện public nhầm. Hai tài liệu public có giới hạn kích thước 64 KiB. Exit 0 và `PUBLIC_ENDPOINTS_VERIFIED` mới đạt phạm vi này; HTTP 200 ngoài hai tài liệu hoặc sai keys là lỗi, dù Terraform no-change.

Giai đoạn sau còn phải kiểm hai endpoint public, chuẩn bị automation thay API server có backup/recovery, giữ issuer cũ và audience API nội bộ, rồi Apply issuer riêng. Sau đó kiểm TokenRequest/STS với đúng và sai subject/audience, hết hạn/đọc chéo, mới cài ESO bằng GitOps và nhập key thật bằng quy trình được duyệt. Hiện root không có automation thay issuer hoặc nhập Secret value; không làm thủ công để bỏ qua cổng này.

## 6. Kiểm offline trước khi chạy cloud

Từ gốc repo trong Ubuntu WSL, fixture runner dùng Terraform giả, không cần AWS credential và không gọi Ansible thật:

```bash
python3 -m unittest discover \
  -s infrastructure/terraform/enviroment/secrets/tests -v
```

Suite có **13 runner fixtures và 6 HTTP fixtures**. Runner kiểm Plan không Apply, no-change, actions ngoài phạm vi, receipt/source/JWKS/saved-plan/inputs bị đổi, quá hạn, partial Apply/replay, artifact path/override và giới hạn bản sửa TLS. HTTP fixtures kiểm hai public documents, năm deny cases, key/issuer sai, không tải nội dung state và không theo redirect. Sáu tests helper ở [Kubernetes README](../../../kubernetes/README.md#23-chuẩn-bị-public-oidc-cho-eso-dev); sáu Terraform mock tests và cách init backend-free ở [Terraform README](../../README.md#identity-secret-rag-dev).

Các phép kiểm này không chứng minh AWS đã tạo tài nguyên, HTTPS issuer truy cập được hay federation hoạt động. Chỉ checklist có ngày ghi nhận kết quả thật.

## 7. Plan bản sửa điều kiện HTTP

`aws:PrincipalIsAWSService` không có trong request ẩn danh. Nếu ghép nó với `SecureTransport` trong cùng toán tử `Bool`, deny có thể không áp dụng cho HTTP ẩn danh. Source dùng `Bool` cho `SecureTransport=false` và **`BoolIfExists`** cho `PrincipalIsAWSService=false`, giữ ngoại lệ service principal và chặn HTTP ẩn danh. [AWS condition key](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_condition-keys.html#condition-keys-principalisawsservice).

Nếu bucket đã có điều kiện cũ, tạo Plan riêng trong WSL, sau khi nạp SSH key:

```bash
"$HOME/.local/share/nt548/ansible-venv/bin/python" \
  infrastructure/terraform/enviroment/secrets/scripts/manage_identity.py \
  --action plan --plan-mode tls-hardening \
  --ca-bundle /mnt/c/Users/MSi/AppData/Local/nt548-aws-ca-bundle.pem
```

Runner so before/after: chỉ `aws_s3_bucket_policy.documents` được update và chỉ chuyển đúng điều kiện trên; các principal/action/resource, public permissions và metadata bucket phải giữ nguyên. Các resource khác chỉ no-op. Kết quả cần review là `create_count=0`, `update_count=1`, không delete/replace.

Sau khi được duyệt, dùng **thư mục Plan mới** với Apply và Verify ở mục 4/5; mode được lưu trong receipt, không chọn lại khi Apply. Chạy lại endpoint checker sau Apply. Không replay Plan tạo 11 resources cũ. Không thay source/lock giữa Plan và Apply; nếu thay phải Plan và review lại. Không Apply bản sửa ngay sau Plan khi chưa được duyệt.
