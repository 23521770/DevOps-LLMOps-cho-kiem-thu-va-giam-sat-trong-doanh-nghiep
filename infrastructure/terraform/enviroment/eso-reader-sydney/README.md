# Reader ESO cho RAG dev tại Sydney

**Owner:** Phúc, Lân review. Terraform sở hữu metadata Secret `nt548/rag/dev/provider`, IAM user và policy chỉ đọc một Secret tại account `685623625363`, region `ap-southeast-2`. Không quản lý giá trị Secret, phiên bản hoặc access key bằng Terraform. `prevent_destroy` bảo vệ metadata Secret.

## Terraform Plan → Apply → Verify

Chạy trên Ubuntu WSL, Terraform 1.16.6, profile AWS và CA được tin cậy. `manage_reader.py` kiểm STS đúng account, S3 backend riêng có lock, lưu saved plan/receipt mode 0600 ngoài Git, chỉ chấp nhận create/no-op đúng ba resource. Plan có hiệu lực hai giờ; source đổi thì Plan lại. Exit 0 khi action đạt, khác 0 khi lỗi. Apply chỉ nhận đúng saved plan/receipt, ghi marker ngăn replay. Nếu lỗi sau khi bắt đầu Apply, không tự xóa marker hoặc retry: đối soát AWS/state rồi Plan lại. Verify yêu cầu Plan no-change; nó không chứng minh reader đã gọi AWS thành công.

```bash
python3 infrastructure/terraform/enviroment/eso-reader-sydney/scripts/manage_reader.py --action plan --aws-cli /usr/local/bin/aws --aws-profile nt548-new
# Xem changes và plan_dir; thay <PLAN_DIR> sau review, không nhập nguyên dấu < >.
python3 infrastructure/terraform/enviroment/eso-reader-sydney/scripts/manage_reader.py --action apply --aws-cli /usr/local/bin/aws --aws-profile nt548-new --plan-dir <PLAN_DIR>
python3 infrastructure/terraform/enviroment/eso-reader-sydney/scripts/manage_reader.py --action verify --aws-cli /usr/local/bin/aws --aws-profile nt548-new --plan-dir <PLAN_DIR>
```

Nếu dùng AWS CLI Windows từ WSL, chỉ định `/mnt/c/Program Files/Amazon/AWSCLIV2/aws.exe` trong dấu nháy và đặt các biến `AWS_CONFIG_FILE`, `AWS_SHARED_CREDENTIALS_FILE`, `AWS_CA_BUNDLE` bằng đường dẫn WSL tới profile/CA; runner chuyển đường dẫn cho STS Windows, Terraform Linux giữ đường dẫn WSL. Không tắt TLS. Plan thật chưa đồng nghĩa đã Apply.

## Bootstrap và xoay key reader

Sau Verify IAM, `create_eso_reader_key.py --file <FILE_MOI> --aws-cli <AWS_CLI>` chạy tương tác từ WSL. Thư mục đích phải thuộc user, 0700, trong Linux home ngoài Git; file mới 0600, không in key. Script kiểm account, ARN, policy chính xác, không có group/managed policy và còn slot trước khi tạo. Timeout/ghi lỗi có thể đã tạo key: giữ file và đối soát IAM, không tự retry. Chưa xác minh SCP/resource policy hoặc quyền hiệu lực chỉ từ các kiểm tra này.

`verify_eso_reader_key.py --file <FILE_MOI> --aws-cli <AWS_CLI>` kiểm STS đúng reader và `DescribeSecret` không đọc giá trị; không chứng minh `GetSecretValue` hay ESO sync. Từ gốc repo trong phiên Ansible đã chuẩn bị, chạy `77-bootstrap-eso-reader-secret.yml` với `-e rag_secret_file_path=<FILE_MOI>` và `-e rag_secret_action=plan`, review rồi đổi action thành `apply`, sau đó `verify`. Không truyền nội dung file qua `-e`; không bật Ansible debug. Plan so với file hiện tại; nếu file đổi, Plan lại. Secret bootstrap do Ansible sở hữu, không commit hay để Argo quản lý cùng object.

Khi xoay, tạo key/file mới, Verify danh tính/DescribeSecret, Plan/Apply/Verify Secret bootstrap, rồi kiểm SecretStore/ExternalSecret Ready và ứng dụng trước khi người vận hành thu hồi key cũ riêng. Không xóa hoặc vô hiệu hóa key cũ tự động; retirement và cleanup file rõ sau bàn giao chưa tự động hóa, cần đối soát IAM. IAM tối đa hai access key; hết slot thì dừng review. Không sử dụng credential admin cho ESO. Key reader dài hạn cần rotation, RBAC, bảo vệ etcd/backups và giám sát.

Hướng dẫn chưa chứng minh ESO, AWS permission hay Bedrock hoạt động. Chưa có route `ops.ps1` vì runner sử dụng plan-dir và thao tác WSL riêng; không tạo route placeholder trước khi có wrapper/test tương ứng.

## Thử phiên bản Secret giả cho ESO

`scripts/smoke_secret_value.py` chỉ tạo chuỗi giả cố định cho key `AWS_BEARER_TOKEN_BEDROCK`, không nhận API key thật. Terraform giữ metadata AWS; người vận hành chạy script ở WSL để quản lý **giá trị thử**, sau Plan riêng. Plan kiểm STS đúng account, đúng Secret Sydney, không bị xóa và không có bất kỳ version nào; Apply kiểm lại, yêu cầu SHA từ Plan và chỉ tạo một version giả. Verify đọc đúng version ID để so sánh kín, không in giá trị. Không coi Verify là ESO đã đồng bộ hoặc Bedrock đã chạy. Các API Secrets Manager có thể phát sinh chi phí.

```bash
python3 infrastructure/terraform/enviroment/eso-reader-sydney/scripts/smoke_secret_value.py --action plan --aws-cli '<DUONG_DAN_AWS_CLI>' --aws-profile nt548-new
# Chỉ sau khi review Plan, truyền đúng SHA kết quả; người vận hành chạy Apply.
python3 infrastructure/terraform/enviroment/eso-reader-sydney/scripts/smoke_secret_value.py --action apply --aws-cli '<DUONG_DAN_AWS_CLI>' --aws-profile nt548-new --plan-sha '<PLAN_SHA>'
python3 infrastructure/terraform/enviroment/eso-reader-sydney/scripts/smoke_secret_value.py --action verify --aws-cli '<DUONG_DAN_AWS_CLI>' --aws-profile nt548-new --version-id '<VERSION_ID>'
```

Exit 0 khi từng action đạt. Nếu Secret đã có version, source/Plan đổi, hoặc Apply lỗi/timeout thì dừng, đối soát version trước khi quyết định; không retry hay xóa tự động. Kiểm tra lại trước ghi giảm rủi ro nhưng không khóa được trường hợp một người khác ghi đồng thời. Việc thay giá trị thử bằng key thật và xoay key là quy trình riêng chưa triển khai bằng script này.

Kiểm thử CLI giả: `python3 -m unittest discover -s infrastructure/terraform/enviroment/eso-reader-sydney/tests -v`. Không chạy AWS trong tests.
