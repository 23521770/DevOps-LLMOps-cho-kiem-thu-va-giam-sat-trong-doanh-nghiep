#requires -Version 7.2
<#
.SYNOPSIS
Điều phối Terraform cho foundation network/compute dùng chung.
.DESCRIPTION
Plan là mặc định: init, format check, validate và lưu kế hoạch để review.
Apply dùng saved plan/receipt đúng root/code/inputs; ngoại lệ xoay CIDR chỉ nhận hai rule quản trị.
Verify yêu cầu no-change; không kiểm chứng SSH hoặc Kubernetes Ready.
Status đọc ID từ state rồi kiểm tra trạng thái EC2 bằng AWS CLI, không SSH hoặc sửa máy.
.EXAMPLE
pwsh -NoProfile -File ./infrastructure/terraform/enviroment/shared/scripts/Invoke-SharedInfrastructure.ps1 -Action Plan
#>
[CmdletBinding()]
param(
    [ValidateSet('Init', 'Validate', 'Plan', 'Apply', 'Verify', 'Outputs', 'Status')]
    [string]$Action = 'Plan',
    [string]$RootPath = (Split-Path -Parent $PSScriptRoot),
    [ValidatePattern('^[a-zA-Z0-9][a-zA-Z0-9_-]*\.tfplan$')]
    [string]$PlanName = 'shared.tfplan',
    [Alias('Profile')]
    [string]$AwsProfile,
    [string]$Region = 'ap-southeast-1',
    [switch]$RotateAdminCidr
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'SharedInfrastructure.Common.ps1')
$previousProfile = $env:AWS_PROFILE

try {
    if ($RotateAdminCidr -and $Action -notin @('Plan', 'Apply')) { throw '-RotateAdminCidr chỉ dùng với Plan/Apply.' }
    $operation = if ($RotateAdminCidr) { 'admin-cidr-rotation' } else { 'baseline' }
    $root = (Resolve-Path -LiteralPath $RootPath -ErrorAction Stop).ProviderPath
    foreach ($name in @('main.tf', 'versions.tf', 'variables.tf', 'providers.tf', 'outputs.tf', 'backend.tf', 'backend.hcl', 'terraform.tfvars')) {
        if (-not (Test-Path -LiteralPath (Join-Path $root $name) -PathType Leaf)) { throw "Root shared thiếu $name; giữ inputs thật ngoài Git theo README." }
    }
    foreach ($variable in @(Get-ChildItem Env:)) {
        if (($variable.Name -eq 'TF_DATA_DIR' -or $variable.Name -match '^TF_CLI_ARGS($|_)') -and $variable.Value) {
            throw "Bỏ biến $($variable.Name) trong phiên này để dùng đúng backend/tham số của script."
        }
    }
    if ($env:TF_WORKSPACE -and $env:TF_WORKSPACE -ne 'default') { throw 'Foundation shared chỉ dùng workspace default.' }
    $workspacePath = Join-Path $root '.terraform/environment'
    if ((Test-Path -LiteralPath $workspacePath) -and [IO.File]::ReadAllText($workspacePath).Trim() -ne 'default') {
        throw 'Root đang chọn workspace khác default; đối chiếu state trước khi chạy.'
    }
    if ($AwsProfile) { $env:AWS_PROFILE = $AwsProfile }
    $context = @{
        Root = $root; Tool = (Get-Command terraform -ErrorAction Stop).Source; PlanName = $PlanName; Region = $Region
        PlanPath = Join-Path $root $PlanName; ReceiptPath = Join-Path $root "$PlanName.receipt.json"
        RotateAdminCidr = $RotateAdminCidr.IsPresent
    }

    # Đánh dấu trước khi chạy để lỗi plan không làm saved plan cũ trông như mới.
    if ($Action -eq 'Plan') {
        Write-SharedReceipt $context @{ status = 'planning'; root = $root }
    }
    if ($Action -in @('Init', 'Plan', 'Verify')) {
        $null = Invoke-SharedTerraform $context @('init', '-input=false', '-backend-config=backend.hcl')
    }
    Assert-SharedBackend $context
    if ($Action -in @('Validate', 'Plan', 'Verify')) {
        $null = Invoke-SharedTerraform $context @('fmt', '-check')
        $null = Invoke-SharedTerraform $context @('validate')
    }
    switch ($Action) {
        'Init' { Write-Host '[OK] Đã init đúng backend shared; chưa plan/apply.' }
        'Validate' { Write-Host '[OK] Format/schema hợp lệ; chưa xác nhận điều kiện launch hoặc kết nối.' }
        'Plan' {
            $sourceHash = Get-SharedSourceHash $context
            $result = Invoke-SharedTerraform $context @('plan', '-input=false', '-detailed-exitcode', "-out=$PlanName") -AllowedCodes @(0, 2)
            $null = Read-SharedPlan $context
            if ((Get-SharedSourceHash $context) -cne $sourceHash) { throw 'Code/inputs đổi trong lúc plan; chạy Plan lại.' }
            Write-SharedReceipt $context @{
                status = 'ready'; root = $root; source_sha256 = $sourceHash; operation = $operation
                plan_sha256 = (Get-FileHash -LiteralPath $context.PlanPath -Algorithm SHA256).Hash
                created_at_utc = [DateTime]::UtcNow.ToString('o'); plan_exit_code = $result.Code
            }
            Write-Host '[OK] Đã lưu plan và receipt local. Đọc plan trước khi chủ động gọi -Action Apply.'
        }
        'Apply' {
            if (-not (Test-Path -LiteralPath $context.PlanPath -PathType Leaf) -or
                -not (Test-Path -LiteralPath $context.ReceiptPath -PathType Leaf)) {
                throw 'Thiếu saved plan/receipt của script; chạy -Action Plan. Không tự dùng compute.tfplan cũ.'
            }
            $receipt = [IO.File]::ReadAllText($context.ReceiptPath) | ConvertFrom-Json -AsHashtable
            $receiptOperation = if ($receipt.ContainsKey('operation')) { $receipt.operation } else { 'baseline' }
            if ($receiptOperation -cne $operation) { throw 'Chế độ Apply không khớp Plan; -RotateAdminCidr phải được chọn rõ ở cả hai bước.' }
            if ($receipt.status -cne 'ready' -or $receipt.root -cne $root -or
                $receipt.source_sha256 -cne (Get-SharedSourceHash $context) -or
                $receipt.plan_sha256 -cne (Get-FileHash -LiteralPath $context.PlanPath -Algorithm SHA256).Hash) {
                throw 'Plan/receipt/code/inputs không còn khớp; chạy -Action Plan và review lại.'
            }
            $null = Read-SharedPlan $context
            $receipt.status = 'applying'
            Write-SharedReceipt $context $receipt
            Write-Host '[INFO] Đang áp dụng saved plan; EC2 bắt đầu tiêu credit nếu được tạo.'
            $null = Invoke-SharedTerraform $context @('apply', '-input=false', $PlanName)
            $receipt.status = 'applied'
            Write-SharedReceipt $context $receipt
            Write-Host '[OK] Apply hoàn thành. Chạy Verify rồi kiểm tra SSH/egress theo walkthrough.'
        }
        'Verify' {
            $result = Invoke-SharedTerraform $context @('plan', '-input=false', '-detailed-exitcode') -AllowedCodes @(0, 2)
            if ($result.Code -eq 2) { throw 'Còn thay đổi/drift; Verify chưa đạt. Review bằng -Action Plan, không tự apply.' }
            Write-Host '[OK] No changes cho tài nguyên Terraform quản lý; chưa chứng minh SSH/Kubernetes hoạt động.'
        }
        'Outputs' { $null = Invoke-SharedTerraform $context @('output', 'nodes') }
        'Status' { Test-SharedNodeStatus $context }
    }
    exit 0
}
catch {
    Write-Error -Message $_.Exception.Message -ErrorAction Continue
    exit 1
}
finally {
    $env:AWS_PROFILE = $previousProfile
}
