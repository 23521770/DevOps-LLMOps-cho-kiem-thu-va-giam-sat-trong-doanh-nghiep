#requires -Version 7.2
# Test CLI với giá giả định, không gọi AWS/Terraform hoặc đọc dữ liệu tài khoản.
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$originalOutputEncoding = [Console]::OutputEncoding
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$entry = Join-Path $PSScriptRoot '../scripts/Get-LabCostEstimate.ps1'
$example = Get-Content -LiteralPath (Join-Path $PSScriptRoot '../scripts/lab-cost.example.json') -Raw | ConvertFrom-Json -AsHashtable
$shell = (Get-Process -Id $PID).Path
$testRoot = Join-Path ([IO.Path]::GetTempPath()) ('nt548 cost tests ' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $testRoot
$fixture = Join-Path $testRoot 'input.json'
$passed = 0

function Invoke-Estimate {
    param([hashtable]$Data, [int]$ExpectedExit = 0, [string]$Format = 'Json')
    $Data | ConvertTo-Json | Set-Content -LiteralPath $fixture -Encoding utf8
    $output = & $shell -NoProfile -File $entry -InputPath $fixture -OutputFormat $Format 2>&1
    if ($LASTEXITCODE -ne $ExpectedExit) { throw "Exit $LASTEXITCODE thay vì ${ExpectedExit}: $output" }
    if ($ExpectedExit -eq 0 -and $Format -eq 'Json') { return (($output -join "`n") | ConvertFrom-Json) }
    return ($output -join "`n")
}

function Assert-Equal {
    param($Actual, $Expected)
    if ($Actual -is [bool] -or $Expected -is [bool]) {
        $equal = $Actual -ceq $Expected
    }
    elseif ($Actual -is [ValueType] -and $Expected -is [ValueType]) {
        $equal = [Math]::Abs([double]$Actual - [double]$Expected) -lt 0.00000001
    }
    else { $equal = $Actual -ceq $Expected }
    if (-not $equal) { throw "Nhận '$Actual', cần '$Expected'." }
}

try {
    $normal = Invoke-Estimate $example
    Assert-Equal $normal.total_usd 101.2
    Assert-Equal $normal.rows[0].cost_usd 72
    Assert-Equal $normal.rows[1].cost_usd 12
    Assert-Equal $normal.rows[2].cost_usd 7.2
    Assert-Equal $normal.rows[3].cost_usd 3.2
    Assert-Equal $normal.rows[4].cost_usd 3.6
    Assert-Equal $normal.rows[5].cost_usd 1.2
    Assert-Equal $normal.rows[6].cost_usd 2
    Assert-Equal $normal.price_kind 'hypothetical'
    Assert-Equal $normal.price_date $example.price_date
    Assert-Equal $normal.price_source $example.price_source
    Assert-Equal $normal.assumptions.k8s_instances 3
    Assert-Equal $normal.assumptions.ci_instances 1
    Assert-Equal $normal.assumptions.k8s_instance_type $example.k8s_instance_type
    Assert-Equal $normal.assumptions.ci_instance_type $example.ci_instance_type
    Assert-Equal $normal.assumptions.k8s_ebs_gib_per_instance 30
    Assert-Equal $normal.assumptions.ci_ebs_gib 40
    Assert-Equal $normal.controller_allocation.request_dominant_share 0.125
    Assert-Equal $normal.controller_allocation.request_allocated_cost_usd 3
    Assert-Equal $normal.controller_allocation.limit_dominant_share 0.5
    Assert-Equal $normal.controller_allocation.limit_allocated_cost_usd 12
    Assert-Equal $normal.controller_allocation.included_in_total $false
    $passed++; Write-Host '[PASS] Example, EC2/EBS/IP breakdown, controller allocation and metadata.'

    $data = $example.Clone()
    $data.k8s_hours_per_day = 0; $data.ci_hours_per_day = 0
    $data.k8s_public_ipv4_total_ip_hours = 0; $data.ci_public_ipv4_total_ip_hours = 0; $data.other_usd = 0
    $zero = Invoke-Estimate $data
    Assert-Equal $zero.rows[0].cost_usd 0
    Assert-Equal $zero.rows[1].cost_usd 0
    Assert-Equal $zero.total_usd 10.4
    $passed++; Write-Host '[PASS] 0 giờ compute vẫn còn EBS cả tháng.'

    $data = $example.Clone()
    $data.k8s_hours_per_day = 24; $data.ci_hours_per_day = 24
    $full = Invoke-Estimate $data
    Assert-Equal $full.total_usd 521.2
    Assert-Equal ($full.total_usd -gt $normal.total_usd) $true
    Assert-Equal $full.rows[2].cost_usd $normal.rows[2].cost_usd
    Assert-Equal $full.rows[4].cost_usd $normal.rows[4].cost_usd
    $passed++; Write-Host '[PASS] 4 và 24 giờ/ngày khác tổng; IPv4 nhập độc lập.'

    $data = $example.Clone(); $data.days = 1; $data.ci_hours_per_day = 0.5
    $short = Invoke-Estimate $data
    Assert-Equal $short.total_usd 19.65
    Assert-Equal $short.assumptions.ci_hours_per_day 0.5
    $passed++; Write-Host '[PASS] Lịch CI riêng, giờ lẻ và EBS vẫn giữ cả tháng.'

    foreach ($threshold in @(90, 100.4, 101)) {
        $data = $example.Clone(); $data.warning_threshold_usd = $threshold
        $result = Invoke-Estimate $data
        Assert-Equal $result.threshold_exceeded ($threshold -lt 101.2)
        $passed++
    }
    Write-Host '[PASS] Vượt/bằng/dưới ngưỡng; cảnh báo vẫn exit 0.'

    $table = Invoke-Estimate $example -Format Table
    foreach ($marker in @('GIÁ GIẢ ĐỊNH', 'CẢNH BÁO', '101.2', 'm7i-flex.large', 'c7i-flex.large', 'Phân bổ controller', 'hard spending cap', 'chưa đo tải thật')) {
        if (-not $table.Contains($marker)) { throw "Output thiếu: $marker" }
    }
    $passed++; Write-Host '[PASS] Output đọc được có nhãn và giới hạn kiểm chứng.'

    $numericFields = @($example.Keys | Where-Object { $example[$_] -is [ValueType] })
    foreach ($field in $numericFields) {
        foreach ($bad in @(-1, $null, '4 USD', $true)) {
            $data = $example.Clone(); $data[$field] = $bad
            $null = Invoke-Estimate $data -ExpectedExit 1
            $passed++
        }
    }
    Write-Host '[PASS] Mọi field số từ chối âm/null/chuỗi/boolean.'
    foreach ($field in $example.Keys) {
        $data = $example.Clone(); $data.Remove($field)
        $null = Invoke-Estimate $data -ExpectedExit 1
        $passed++
    }
    foreach ($case in @(
        @{ k8s_hours_per_day = 24.01 }, @{ ci_hours_per_day = 25 },
        @{ days = 0 }, @{ days = 32 }, @{ days = 1.5 },
        @{ currency = 'VND' }, @{ price_date = '2026-02-30' },
        @{ price_date = '03/11/2026' }, @{ price_source = ' ' },
        @{ price_kind = 'current' }, @{ price_source = 123 }, @{ k8s_instance_type = ' ' },
        @{ ci_instance_type = ' ' },
        @{ jenkins_controller_cpu_request_vcpu = 1.1 },
        @{ jenkins_controller_memory_request_gib = 2.1 },
        @{ jenkins_controller_cpu_limit_vcpu = 2.1 },
        @{ jenkins_controller_memory_limit_gib = 9 },
        @{ worker2_vcpu = 0 }, @{ worker2_memory_gib = 0 },
        @{ k8s_price = 0.2 }, @{ ebs_gib_full_month = 1e100 }
    )) {
        $data = $example.Clone()
        foreach ($field in $case.Keys) { $data[$field] = $case[$field] }
        $null = Invoke-Estimate $data -ExpectedExit 1
        $passed++
    }
    Write-Host '[PASS] Thiếu field/đơn vị, sai lịch/ngày/nguồn và số ngoài phạm vi bị từ chối.'

    foreach ($raw in @('{', '[]', 'null', '{"days":NaN}')) {
        Set-Content -LiteralPath $fixture -Value $raw -Encoding utf8
        $null = & $shell -NoProfile -File $entry -InputPath $fixture 2>&1
        Assert-Equal $LASTEXITCODE 1
        $passed++
    }
    $null = & $shell -NoProfile -File $entry -InputPath (Join-Path $testRoot 'missing.json') 2>&1
    Assert-Equal $LASTEXITCODE 1
    $passed++
    Write-Host "[PASS] $passed cases offline; giá giả định, không kiểm cloud."
}
finally {
    # Chỉ xóa đúng hai file/thư mục temp do runner này tạo, không xóa đệ quy.
    if (Test-Path -LiteralPath $fixture) { Remove-Item -LiteralPath $fixture }
    Remove-Item -LiteralPath $testRoot
    [Console]::OutputEncoding = $originalOutputEncoding
}
