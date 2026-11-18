#requires -Version 7.2
<#
.SYNOPSIS
Dự toán offline cho ba EC2 Kubernetes và một EC2 CI agent bằng giá người dùng nhập.
.DESCRIPTION
Chỉ đọc file JSON được chỉ định, không đọc profile/state/credential hoặc gọi cloud.
EBS giữ đủ một tháng, độc lập số ngày và giờ compute. Ngưỡng chỉ là cảnh báo.
.EXAMPLE
pwsh -NoProfile -File ./infrastructure/terraform/scripts/Get-LabCostEstimate.ps1 -InputPath ./infrastructure/terraform/scripts/lab-cost.example.json
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$InputPath,
    [ValidateSet('Table', 'Json')][string]$OutputFormat = 'Table'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$culture = [Globalization.CultureInfo]::InvariantCulture

try {
    $inputData = Get-Content -LiteralPath $InputPath -Raw | ConvertFrom-Json -AsHashtable
    $numberFields = @(
        'k8s_usd_per_instance_hour', 'ci_usd_per_instance_hour',
        'k8s_hours_per_day', 'ci_hours_per_day', 'days',
        'k8s_ebs_gib_per_instance', 'ci_ebs_gib', 'ebs_usd_per_gib_month',
        'k8s_public_ipv4_total_ip_hours', 'ci_public_ipv4_total_ip_hours',
        'public_ipv4_usd_per_ip_hour', 'other_usd', 'warning_threshold_usd',
        'worker2_vcpu', 'worker2_memory_gib',
        'jenkins_controller_cpu_request_vcpu', 'jenkins_controller_memory_request_gib',
        'jenkins_controller_cpu_limit_vcpu', 'jenkins_controller_memory_limit_gib'
    )
    $textFields = @('currency', 'price_date', 'price_source', 'price_kind', 'k8s_instance_type', 'ci_instance_type')
    if ($inputData -isnot [System.Collections.IDictionary]) { throw 'Đầu vào phải là một JSON object.' }
    # Tên field chứa đơn vị là hợp đồng bắt buộc; không đoán đơn vị hoặc bỏ qua typo.
    foreach ($field in @($numberFields + $textFields)) {
        if (-not $inputData.Contains($field)) { throw "Thiếu field bắt buộc (kèm đơn vị): $field" }
    }
    foreach ($field in $inputData.Keys) {
        if ($field -cnotin @($numberFields + $textFields)) { throw "Field không được hỗ trợ hoặc sai đơn vị: $field" }
    }
    foreach ($field in $textFields) {
        if ($inputData[$field] -isnot [string] -or [string]::IsNullOrWhiteSpace($inputData[$field])) {
            throw "$field phải là chuỗi không rỗng."
        }
    }
    if ($inputData.currency -cne 'USD') { throw 'currency phải là USD; không tự chuyển tỷ giá.' }
    if ($inputData.price_kind -cnotin @('hypothetical', 'user-supplied')) {
        throw 'price_kind phải là hypothetical (giá giả định) hoặc user-supplied.'
    }
    $priceDate = [datetime]::MinValue
    if (-not [datetime]::TryParseExact($inputData.price_date, 'yyyy-MM-dd', $culture,
            [Globalization.DateTimeStyles]::None, [ref]$priceDate)) {
        throw 'price_date phải là ngày hợp lệ dạng YYYY-MM-DD.'
    }
    foreach ($field in $numberFields) {
        $value = $inputData[$field]
        if ($value -isnot [long] -and $value -isnot [double] -and $value -isnot [decimal] -and $value -isnot [System.Numerics.BigInteger]) {
            throw "$field phải là JSON number không âm, không dùng chuỗi kèm ký hiệu tiền/đơn vị."
        }
        if ([double]::IsNaN([double]$value) -or [double]::IsInfinity([double]$value) -or $value -lt 0) {
            throw "$field phải là số hữu hạn không âm."
        }
        $inputData[$field] = [decimal]$value
    }
    foreach ($field in @('k8s_hours_per_day', 'ci_hours_per_day')) {
        if ($inputData[$field] -gt 24) { throw "$field không được vượt 24 giờ/ngày." }
    }
    foreach ($field in @(
        'worker2_vcpu', 'worker2_memory_gib',
        'jenkins_controller_cpu_request_vcpu', 'jenkins_controller_memory_request_gib',
        'jenkins_controller_cpu_limit_vcpu', 'jenkins_controller_memory_limit_gib'
    )) {
        if ($inputData[$field] -le 0) { throw "$field phải lớn hơn 0." }
    }
    if ($inputData.jenkins_controller_cpu_request_vcpu -gt $inputData.jenkins_controller_cpu_limit_vcpu -or
        $inputData.jenkins_controller_memory_request_gib -gt $inputData.jenkins_controller_memory_limit_gib) {
        throw 'Resource request của controller không được vượt resource limit.'
    }
    if ($inputData.jenkins_controller_cpu_limit_vcpu -gt $inputData.worker2_vcpu -or
        $inputData.jenkins_controller_memory_limit_gib -gt $inputData.worker2_memory_gib) {
        throw 'Resource limit của controller không được vượt capacity worker-2.'
    }
    if ($inputData.days -lt 1 -or $inputData.days -gt 31 -or $inputData.days % 1 -ne 0) {
        throw 'days phải là số nguyên từ 1 đến 31 trong một tháng; nhiều tháng cần dự toán riêng.'
    }

    $rows = @(
        [pscustomobject]@{ item = "EC2 Kubernetes (3 x $($inputData.k8s_instance_type))"; quantity = 3 * $inputData.k8s_hours_per_day * $inputData.days; unit = 'instance-hour'; rate_usd = $inputData.k8s_usd_per_instance_hour }
        [pscustomobject]@{ item = "EC2 CI agent ($($inputData.ci_instance_type))"; quantity = $inputData.ci_hours_per_day * $inputData.days; unit = 'instance-hour'; rate_usd = $inputData.ci_usd_per_instance_hour }
        [pscustomobject]@{ item = 'EBS Kubernetes (3)'; quantity = 3 * $inputData.k8s_ebs_gib_per_instance; unit = 'GiB-month'; rate_usd = $inputData.ebs_usd_per_gib_month }
        [pscustomobject]@{ item = 'EBS CI agent'; quantity = $inputData.ci_ebs_gib; unit = 'GiB-month'; rate_usd = $inputData.ebs_usd_per_gib_month }
        [pscustomobject]@{ item = 'Public IPv4 Kubernetes'; quantity = $inputData.k8s_public_ipv4_total_ip_hours; unit = 'IP-hour'; rate_usd = $inputData.public_ipv4_usd_per_ip_hour }
        [pscustomobject]@{ item = 'Public IPv4 CI agent'; quantity = $inputData.ci_public_ipv4_total_ip_hours; unit = 'IP-hour'; rate_usd = $inputData.public_ipv4_usd_per_ip_hour }
        [pscustomobject]@{ item = 'Other'; quantity = [decimal]1; unit = 'period'; rate_usd = $inputData.other_usd }
    )
    $total = [decimal]0
    foreach ($row in $rows) {
        $amount = [decimal]$row.quantity * $row.rate_usd
        $row | Add-Member -NotePropertyName cost_usd -NotePropertyValue $amount
        $total += $amount
    }
    $exceeded = $total -gt $inputData.warning_threshold_usd
    $requestCpuShare = $inputData.jenkins_controller_cpu_request_vcpu / $inputData.worker2_vcpu
    $requestMemoryShare = $inputData.jenkins_controller_memory_request_gib / $inputData.worker2_memory_gib
    $limitCpuShare = $inputData.jenkins_controller_cpu_limit_vcpu / $inputData.worker2_vcpu
    $limitMemoryShare = $inputData.jenkins_controller_memory_limit_gib / $inputData.worker2_memory_gib
    $worker2Cost = $inputData.k8s_usd_per_instance_hour * $inputData.k8s_hours_per_day * $inputData.days
    $requestShare = [Math]::Max([double]$requestCpuShare, [double]$requestMemoryShare)
    $limitShare = [Math]::Max([double]$limitCpuShare, [double]$limitMemoryShare)
    $controllerRequestCost = [decimal]$requestShare * $worker2Cost
    $controllerLimitCost = [decimal]$limitShare * $worker2Cost
    $notes = @(
        'Stop EC2 chỉ bỏ giờ compute; EBS giữ lại vẫn tính đủ tháng trong dự toán này.',
        'Public IPv4 là IP-giờ nhập riêng theo Kubernetes/CI; đối chiếu IP còn được giữ và trạng thái Stop.',
        'Tỷ lệ controller dùng dominant resource (max CPU, RAM) từ request/limit; khoản phân bổ không cộng lại vào tổng vì EC2 worker-2 đã nằm trong EC2 Kubernetes.',
        'Phân bổ theo request/limit là quy ước kế toán từ cấu hình, không phải CPU/RAM thực tế khi chạy job.',
        'Ngưỡng cảnh báo không phải hard spending cap và không điều khiển cloud.',
        'Chưa kiểm bill/credit AWS hiện tại và chưa đo tải thật; chỉ tính các khoản đã nhập.'
    )
    $result = [ordered]@{
        currency = 'USD'; price_kind = $inputData.price_kind
        price_date = $inputData.price_date; price_source = $inputData.price_source
        assumptions = [ordered]@{
            k8s_instances = 3; ci_instances = 1; days = $inputData.days
            k8s_hours_per_day = $inputData.k8s_hours_per_day; ci_hours_per_day = $inputData.ci_hours_per_day
            k8s_instance_type = $inputData.k8s_instance_type; ci_instance_type = $inputData.ci_instance_type
            k8s_ebs_gib_per_instance = $inputData.k8s_ebs_gib_per_instance; ci_ebs_gib = $inputData.ci_ebs_gib
            ebs_full_months = 1
            k8s_public_ipv4_total_ip_hours = $inputData.k8s_public_ipv4_total_ip_hours
            ci_public_ipv4_total_ip_hours = $inputData.ci_public_ipv4_total_ip_hours
        }
        controller_allocation = [ordered]@{
            method = 'max(CPU share, memory share); resource request/limit, not measured usage'
            worker2_period_ec2_cost_usd = $worker2Cost
            request_cpu_share = $requestCpuShare; request_memory_share = $requestMemoryShare
            request_dominant_share = [decimal]$requestShare; request_allocated_cost_usd = $controllerRequestCost
            limit_cpu_share = $limitCpuShare; limit_memory_share = $limitMemoryShare
            limit_dominant_share = [decimal]$limitShare; limit_allocated_cost_usd = $controllerLimitCost
            included_in_total = $false
        }
        rows = $rows; total_usd = $total
        warning_threshold_usd = $inputData.warning_threshold_usd; threshold_exceeded = $exceeded
        notes = $notes
    }
    if ($OutputFormat -eq 'Json') { $result | ConvertTo-Json -Depth 5 }
    else {
        $label = if ($inputData.price_kind -eq 'hypothetical') { 'GIÁ GIẢ ĐỊNH' } else { 'GIÁ NGƯỜI DÙNG KHAI BÁO, CHƯA XÁC MINH' }
        Write-Output "DỰ TOÁN OFFLINE / $label / USD"
        Write-Output "Ngày giá: $($inputData.price_date) | Nguồn: $($inputData.price_source)"
        Write-Output "Giả định: $($inputData.days) ngày; 3 K8s ($($inputData.k8s_instance_type)) x $($inputData.k8s_hours_per_day) h/ngày; 1 CI ($($inputData.ci_instance_type)) x $($inputData.ci_hours_per_day) h/ngày; EBS đủ 1 tháng."
        Write-Output 'Item | Quantity | Unit | Rate (USD/unit) | Cost (USD)'
        foreach ($row in $rows) {
            Write-Output ($row.item + ' | ' + $row.quantity.ToString('0.########', $culture) + ' | ' + $row.unit + ' | ' + $row.rate_usd.ToString('0.########', $culture) + ' | ' + $row.cost_usd.ToString('0.########', $culture))
        }
        Write-Output ('TOTAL (USD): ' + $total.ToString('0.########', $culture))
        Write-Output ('Phân bổ controller theo request (không cộng lại): ' + $controllerRequestCost.ToString('0.########', $culture) + ' USD; share ' + ([decimal]$requestShare * 100).ToString('0.##', $culture) + '%')
        Write-Output ('Phân bổ controller theo limit (không cộng lại): ' + $controllerLimitCost.ToString('0.########', $culture) + ' USD; share ' + ([decimal]$limitShare * 100).ToString('0.##', $culture) + '%')
        Write-Output ('Ngưỡng cảnh báo (USD): ' + $inputData.warning_threshold_usd.ToString('0.########', $culture))
        if ($exceeded) { Write-Output 'CẢNH BÁO: Tổng vượt ngưỡng người dùng nhập. Phúc review trước khi bật máy/chạy job.' }
        else { Write-Output 'Tổng không vượt ngưỡng người dùng nhập.' }
        $notes | Write-Output
    }
    exit 0
}
catch {
    Write-Error -Message $_.Exception.Message -ErrorAction Continue
    exit 1
}
