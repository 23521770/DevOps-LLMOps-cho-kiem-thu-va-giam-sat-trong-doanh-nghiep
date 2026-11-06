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
| `price_source` | Nguồn/bảng giá, region, loại máy/OS/purchase option và nguồn EBS/IPv4 tương ứng. Nếu nhiều ngày/nguồn, liệt kê từng khoản ở đây; `price_date` là ngày tổng hợp |
| `k8s_usd_per_instance_hour` | USD/máy-giờ cho **mỗi** EC2 Kubernetes; ba máy cùng đơn giá |
| `ci_usd_per_instance_hour` | USD/máy-giờ cho một EC2 CI agent riêng |
| `k8s_hours_per_day` | Giờ/máy/ngày của từng máy Kubernetes, từ 0 đến 24, cho phép giờ lẻ |
| `ci_hours_per_day` | Giờ/ngày của CI agent, từ 0 đến 24; có thể khác Kubernetes |
| `days` | Số ngày chạy trong một tháng, số nguyên 1–31; các nhóm cùng số ngày, nhiều tháng phải tính riêng từng tháng |
| `ebs_gib_full_month` | **Tổng GiB EBS giữ cả tháng của bốn máy**, kể cả ổ giữ khi stop; không phải GiB mỗi máy |
| `ebs_usd_per_gib_month` | USD/GiB-tháng cho loại EBS chọn; công cụ dùng một mức giá storage |
| `public_ipv4_total_ip_hours` | **Tổng IP-giờ trong kỳ**, tự cộng cho mọi địa chỉ. Ví dụ giả định bốn IP cùng chạy 4 h/ngày × 30 ngày là `480`; IP giữ cả khi stop phải cộng đủ giờ giữ, không suy từ compute |
| `public_ipv4_usd_per_ip_hour` | USD/IP-giờ |
| `other_usd` | Tổng USD cố định/khác cho cùng kỳ, điền 0 nếu không có; gồm các khoản tự dự toán như snapshots, extra IOPS/throughput, S3/ECR, traffic, telemetry, model/job nếu có |
| `warning_threshold_usd` | Ngưỡng USD do Phúc chọn cho **tổng dự toán cùng kỳ**, không phải hard spending cap |

Compute = `3 × giá K8s × giờ K8s/ngày × days + giá CI × giờ CI/ngày × days`. EBS = `tổng GiB × giá/GiB-tháng × 1 tháng`, **không nhân giờ compute hoặc chia theo days**. Stop EC2 chỉ bỏ giờ compute; EBS giữ lại vẫn phát sinh chi phí. Dự toán một ngày vẫn giữ phần EBS cả tháng và mọi IPv4/chi phí khác đã nhập. Nếu bốn máy có nhiều loại disk/đơn giá hoặc lịch phức tạp, gộp có giải thích trong nguồn/giả định hoặc dự toán riêng; công cụ không mô phỏng billing/benefit/proration của AWS.

## Đọc kết quả

Output của example, **GIÁ GIẢ ĐỊNH**, không phải giá AWS hiện tại:

```text
DỰ TOÁN OFFLINE / GIÁ GIẢ ĐỊNH / USD
Ngày giá: 2026-11-03 | Nguồn: GIA GIA DINH cho vi du va test; khong phai bang gia AWS
Giả định: 30 ngày; 3 K8s x 4 h/ngày; 1 CI x 4 h/ngày; EBS đủ 1 tháng.
Item | Quantity | Unit | Rate (USD/unit) | Cost (USD)
EC2 Kubernetes (3) | 360 | instance-hour | 0.2 | 72
EC2 CI agent (1) | 120 | instance-hour | 0.1 | 12
EBS (full month) | 120 | GiB-month | 0.08 | 9.6
Public IPv4 | 480 | IP-hour | 0.01 | 4.8
Other | 1 | period | 2 | 2
TOTAL (USD): 100.4
Ngưỡng cảnh báo (USD): 90
CẢNH BÁO: Tổng vượt ngưỡng người dùng nhập. Phúc review trước khi bật máy/chạy job.
```

Script còn in ghi chú EBS/IPv4 và giới hạn kiểm chứng. `Item` là khoản/nhóm máy; `Quantity` là tổng lượng sử dụng, đã nhân số máy khi tính compute; `Unit` là đơn vị; `Rate` là USD/đơn vị; `Cost` = `Quantity × Rate`; `TOTAL` cộng năm dòng. Bảng hiển thị tối đa 8 chữ số thập phân; JSON giữ kết quả decimal, so ngưỡng bằng tổng chưa làm tròn. Vượt **hẳn** ngưỡng mới cảnh báo, bằng ngưỡng không cảnh báo. Ngày/nguồn và lịch giờ được giữ trong cả hai dạng output.

Đề xuất kiểm trước mỗi buổi: Phúc tự xác minh giá, bill/credit còn dùng được và thời hạn mới qua công việc [#10](https://github.com/23521770/DevOps-LLMOps-cho-kiem-thu-va-giam-sat-trong-doanh-nghiep/issues/10); trừ các khoản đã cam kết/dịch vụ khác, dành dự phòng rồi phân bổ phần còn lại cho **cùng kỳ dự toán**. Có thể chọn ngưỡng review bằng **80% phần phân bổ đó** để còn khoảng đệm 20%; đây là đề xuất, Phúc tự điền ngưỡng và quyết định bật/tắt/chạy job. Không lấy số dư snapshot cũ làm ngân sách mới. Chạy lại dự toán cả kỳ với buổi/job sắp tới đã nằm trong lịch, tránh so tổng gồm EBS tháng với ngưỡng riêng một buổi hoặc cộng EBS tháng lặp mỗi ngày.

**Chưa kiểm bill AWS hiện tại và chưa đo tải thật.** Chưa tính tự động discount/tax, Free Tier, credit applicability, billing tối thiểu hay các dịch vụ không điền trong `other_usd`. Một tổng thấp hơn ngưỡng không chứng minh tài khoản đủ credit hoặc workload đủ capacity.

## Kiểm thử offline và dependency

```powershell
pwsh -NoProfile -File ./infrastructure/terraform/tests/Test-LabCostEstimate.ps1
git diff --check
```

Runner PowerShell thuần, không Pester; dùng file temp với giá giả định, kiểm từng dòng, 0 giờ compute vẫn còn EBS, 4 h và 24 h/ngày cho tổng khác, lịch CI riêng, ngưỡng và input lỗi. Workflow [automation quality](../../../.github/workflows/automation.yml) gọi cùng runner; chưa có run CI chỉ vì test local đạt.

Đối chiếu `origin/main` **ddb1a41** ngày **03/11/2026** trước thay đổi: shared wrapper chỉ có Init/Validate/Plan/Apply/Outputs/Status/Verify, **chưa có Stop/Start**; `.github/workflows/` chưa có Terraform CI (automation quality là lint/mock, không chạy Terraform CI). Đây là dependency cho tích hợp vòng đời/CI về sau, không phải dependency để chạy calculator. Không sao chép script local từ máy Phúc. [Compute walkthrough](../enviroment/shared/compute.md) mô tả ba máy nền tảng; dự toán thêm CI agent không chứng minh máy thứ tư đã triển khai.

INF-06 vẫn mở cho stop/start thật; **INF-07 chưa có trong checklist main tại mốc đối chiếu**, không tự tạo tiêu chí/đánh dấu hoàn thành thay người phụ trách. Snapshot bill/headroom và thử Stop/Start thật vẫn thuộc #10/INF-06. Xem [checklist](../../../docs/evidence/README.md) cho INF và CI; công cụ offline không nghiệm thu thay các mục đó.
