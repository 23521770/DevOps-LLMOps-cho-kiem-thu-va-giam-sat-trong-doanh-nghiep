# Dự toán chi phí lab offline

**Owner:** Kiệt; **người dùng/review:** Phúc. Công cụ dành cho **3 EC2 Kubernetes + 1 EC2 CI agent**, dùng trước buổi lab hoặc job để xem dự toán theo lịch dự kiến. Chạy trên laptop với **PowerShell 7.2+**, không cần cài package, AWS CLI, Terraform hay đăng nhập. Chỉ đọc JSON được chỉ định và in kết quả; không đọc AWS profile, state, credentials hoặc tự truy vấn giá/credit. Không tạo hay điều khiển tài nguyên.

## Chạy local từ PowerShell

Từ gốc repo, chạy ngay ví dụ **giá giả định**:

```powershell
pwsh -NoProfile -File ./infrastructure/terraform/scripts/Get-LabCostEstimate.ps1 -InputPath ./infrastructure/terraform/scripts/lab-cost.example.json
```

Để tự dự toán, chép example ra **ngoài repo**, chỉnh các giá trị bằng editor rồi chạy lại. Không đưa thông tin tài khoản/secrets vào file:

```powershell
$labCostInput = Join-Path $env:TEMP 'nt548-lab-cost.json'
# Chỉ chép lần đầu; không ghi đè file đã chỉnh.
if (-not (Test-Path -LiteralPath $labCostInput)) {
    Copy-Item ./infrastructure/terraform/scripts/lab-cost.example.json -Destination $labCostInput
}
notepad $labCostInput
pwsh -NoProfile -File ./infrastructure/terraform/scripts/Get-LabCostEstimate.ps1 -InputPath $labCostInput
# Thêm -OutputFormat Json để lấy số chưa làm tròn và threshold_exceeded.
```

Script có thể chạy lại với cùng file, không làm thay đổi file hoặc hệ thống. **Exit 0:** tính được, kể cả khi vượt ngưỡng; **exit 1:** file thiếu/JSON lỗi/input không hợp lệ hoặc tràn số, không có tổng thành công. Lỗi nêu tên field; sửa file rồi chạy lại. Nếu gọi từ automation, đọc `threshold_exceeded` trong JSON để quyết định bước review riêng. Công cụ này không có route `ops.ps1`; gọi trực tiếp entrypoint domain ở trên.

## Đầu vào bắt buộc và đơn vị

Mọi field trong [example](lab-cost.example.json) đều bắt buộc, kể cả khoản bằng **0**. Số phải là JSON number hữu hạn không âm (dấu thập phân `.`), không dùng chuỗi `"4 giờ"`, `"0.2 USD"`, null hay boolean. Tên field mang đơn vị là hợp đồng; thiếu/sai field, field thừa hoặc thiếu đơn vị bị từ chối. Chỉ nhận USD, không đổi tỷ giá.

| Field | Ý nghĩa / cách Phúc điền |
|---|---|
| `currency` | `USD`; mọi giá, chi phí và ngưỡng dùng cùng tiền tệ |
| `price_kind` | `hypothetical` cho giá giả định; `user-supplied` khi Phúc tự điền giá từ nguồn mới, vẫn chưa được script xác minh |
| `price_date` | Ngày của giá người dùng khai báo, đúng `YYYY-MM-DD`; không phải ngày script xác minh giá |
| `price_source` | Nguồn/bảng giá, region, từng loại máy/OS/purchase option và nguồn EBS/IPv4 tương ứng. Nếu nhiều ngày/nguồn, liệt kê từng khoản ở đây; `price_date` là ngày tổng hợp |
| `k8s_instance_type` | Nhãn loại máy cho ba node, cấu hình nền hiện tại `m7i-flex.large` |
| `ci_instance_type` | Nhãn loại máy CI để output không gộp nhầm loại. Cấu hình thật hiện là `c7i-flex.large`; `t3.medium` từng bị AWS từ chối và không được ghi như máy đang chạy |
| `k8s_usd_per_instance_hour` | USD/máy-giờ cho **mỗi** EC2 Kubernetes; ba máy cùng đơn giá |
| `ci_usd_per_instance_hour` | USD/máy-giờ cho một EC2 CI agent riêng |
| `k8s_hours_per_day` | Giờ/máy/ngày của từng máy Kubernetes, từ 0 đến 24, cho phép giờ lẻ |
| `ci_hours_per_day` | Giờ/ngày của CI agent, từ 0 đến 24; có thể khác Kubernetes |
| `days` | Số ngày chạy trong một tháng, số nguyên 1–31; các nhóm cùng số ngày, nhiều tháng phải tính riêng từng tháng |
| `k8s_ebs_gib_per_instance` | GiB EBS của **mỗi** EC2 Kubernetes; mặc định cấu hình là 30 GiB |
| `ci_ebs_gib` | GiB EBS của CI agent; cấu hình hiện tại là **40 GiB gp3** |
| `ebs_usd_per_gib_month` | USD/GiB-tháng cho gp3; script xuất riêng 3 ổ Kubernetes và ổ CI agent |
| `k8s_public_ipv4_total_ip_hours` | IP-giờ của 3 node Kubernetes; ví dụ 3 IP × 4 h/ngày × 30 ngày là `360` |
| `ci_public_ipv4_total_ip_hours` | IP-giờ CI agent; ví dụ 1 IP × 4 h/ngày × 30 ngày là `120`. Dùng giờ IP thực tế, không suy từ giờ compute |
| `public_ipv4_usd_per_ip_hour` | USD/IP-giờ |
| `other_usd` | Tổng USD cố định/khác cho cùng kỳ, điền 0 nếu không có; gồm các khoản tự dự toán như snapshots, extra IOPS/throughput, S3/ECR, traffic, telemetry, model/job nếu có |
| `warning_threshold_usd` | Ngưỡng USD do Phúc chọn cho **tổng dự toán cùng kỳ**, không phải hard spending cap |
| `worker2_vcpu`, `worker2_memory_gib` | Capacity worker-2 dùng để phân bổ chi phí cấu hình; profile hiện tại là 2 vCPU/8 GiB |
| `jenkins_controller_*_request_*` / `*_limit_*` | CPU (vCPU) và RAM (GiB) request/limit của controller lấy từ values; limit phải >= request và không vượt capacity worker-2 |

Compute = `3 × giá K8s × giờ K8s/ngày × days + giá CI × giờ CI/ngày × days`. EBS tách thành `3 × GiB/node` và `40 GiB CI`, giữ đủ một tháng kể cả khi EC2 stop. IPv4 được nhập riêng theo giờ của từng nhóm; public IPv4 tự gán thường được nhả khi Stop, còn địa chỉ giữ lại phải tính theo thời gian được giữ. Công cụ không mô phỏng billing/benefit/proration của AWS.

Controller được xếp trên worker-2 và **không có EC2/EBS riêng**. Để tránh cộng trùng, output phân bổ thêm chi phí worker-2 theo dominant resource: `max(CPU share, RAM share)` từ request và limit. Với values hiện tại, request 250m/1 GiB trên node 2 vCPU/8 GiB tương ứng 12.5%; limit 1 CPU/2 GiB tương ứng 50%. Hai số tiền này chỉ là **phân bổ theo cấu hình**, không phải usage thật, và không cộng vào tổng EC2 vì worker-2 đã nằm trong nhóm ba EC2 Kubernetes. PVC Jenkins 8 GiB là local PV trên root EBS worker-2, không phải thêm 8 GiB EBS.

## Đọc kết quả

Output của example, **GIÁ GIẢ ĐỊNH**, không phải giá AWS hiện tại hay bill thực tế:

```text
DỰ TOÁN OFFLINE / GIÁ GIẢ ĐỊNH / USD
Ngày giá: 2026-11-03 | Nguồn: GIA GIA DINH cho vi du va test; khong phai bang gia AWS
Giả định: 30 ngày; 3 K8s (m7i-flex.large) x 4 h/ngày; 1 CI (c7i-flex.large (actual; t3.medium rejected)) x 4 h/ngày; EBS đủ 1 tháng.
Item | Quantity | Unit | Rate (USD/unit) | Cost (USD)
EC2 Kubernetes (3 x m7i-flex.large) | 360 | instance-hour | 0.2 | 72
EC2 CI agent (c7i-flex.large (actual; t3.medium rejected)) | 120 | instance-hour | 0.1 | 12
EBS Kubernetes (3) | 90 | GiB-month | 0.08 | 7.2
EBS CI agent | 40 | GiB-month | 0.08 | 3.2
Public IPv4 Kubernetes | 360 | IP-hour | 0.01 | 3.6
Public IPv4 CI agent | 120 | IP-hour | 0.01 | 1.2
Other | 1 | period | 2 | 2
TOTAL (USD): 101.2
Phân bổ controller theo request (không cộng lại): 3 USD; share 12.5%
Phân bổ controller theo limit (không cộng lại): 12 USD; share 50%
Ngưỡng cảnh báo (USD): 90
CẢNH BÁO: Tổng vượt ngưỡng người dùng nhập. Phúc review trước khi bật máy/chạy job.
```

`Item` là khoản/nhóm máy; `Quantity` là tổng lượng sử dụng; `Cost` = `Quantity × Rate`; `TOTAL` cộng các dòng billable, **không** cộng hai dòng phân bổ controller. Bảng hiển thị tối đa 8 chữ số thập phân. `t3.medium` chỉ được dùng làm scenario riêng nếu có giá hợp lệ; không thay nó vào cấu hình hiện tại đã bị AWS từ chối và không gọi đó là usage thực tế.

Đề xuất kiểm trước mỗi buổi: Phúc tự xác minh giá, bill/credit còn dùng được và thời hạn mới qua công việc [#10](https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep/issues/10); trừ các khoản đã cam kết/dịch vụ khác, dành dự phòng rồi phân bổ phần còn lại cho **cùng kỳ dự toán**. Có thể chọn ngưỡng review bằng **80% phần phân bổ đó** để còn khoảng đệm 20%; đây là đề xuất, Phúc tự điền ngưỡng và quyết định bật/tắt/chạy job. Không lấy số dư snapshot cũ làm ngân sách mới. Chạy lại dự toán cả kỳ với buổi/job sắp tới đã nằm trong lịch, tránh so tổng gồm EBS tháng với ngưỡng riêng một buổi hoặc cộng EBS tháng lặp mỗi ngày.

**Chưa kiểm bill AWS hiện tại và chưa đo tải thật.** Ngày giá là ngày của inputs, không phải ngày script truy vấn/xác minh. Ghi snapshot account plan, credit còn lại, expiry và quota riêng với ngày/nguồn của từng giá; không dùng số dư cũ như số hiện tại. Script này chỉ tính giá do người dùng cung cấp, không đọc account/credit/quota, discount/tax, Free Tier hay eligibility. Một tổng thấp hơn ngưỡng không chứng minh tài khoản đủ credit hoặc workload đủ capacity.

## Kiểm thử offline và dependency

```powershell
pwsh -NoProfile -File ./infrastructure/terraform/tests/Test-LabCostEstimate.ps1
git diff --check
```

Runner PowerShell thuần, không Pester; dùng file temp với giá giả định, kiểm từng dòng EC2/EBS/IP, 40 GiB CI, phân bổ controller không cộng trùng, 0 giờ compute vẫn còn EBS, 4 h và 24 h/ngày, lịch CI riêng, ngưỡng và input lỗi. Workflow [automation quality](../../../.github/workflows/automation.yml) gọi cùng runner; chưa có run CI chỉ vì test local đạt.

Đối chiếu `origin/main` **ddb1a41** ngày **03/11/2026** trước thay đổi: shared wrapper chỉ có Init/Validate/Plan/Apply/Outputs/Status/Verify, **chưa có Stop/Start**; `.github/workflows/` chưa có Terraform CI (automation quality là lint/mock, không chạy Terraform CI). Đây là dependency cho tích hợp vòng đời/CI về sau, không phải dependency để chạy calculator. Không sao chép script local từ máy Phúc. [Compute walkthrough](../enviroment/shared/compute.md) mô tả ba máy nền tảng; dự toán thêm CI agent không chứng minh máy thứ tư đã triển khai.

INF-06 vẫn mở cho stop/start thật; **INF-07 chưa có trong checklist main tại mốc đối chiếu**, không tự tạo tiêu chí/đánh dấu hoàn thành thay người phụ trách. Snapshot bill/headroom và thử Stop/Start thật vẫn thuộc #10/INF-06. Xem [checklist](../../../docs/evidence/README.md) cho INF và CI; công cụ offline không nghiệm thu thay các mục đó.
