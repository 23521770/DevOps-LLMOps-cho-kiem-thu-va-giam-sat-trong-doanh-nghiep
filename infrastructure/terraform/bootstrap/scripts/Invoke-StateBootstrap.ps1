#requires -Version 7.2
<#
.SYNOPSIS
Tự động hóa các bước bootstrap S3 state đã thực hành của nhóm NT548.
.DESCRIPTION
Prepare tạo mẫu inputs. Create tạo bucket rồi backup/migrate/verify.
Migrate tiếp tục từ state local có sẵn. Connect dành cho người clone repo dùng state S3 hiện có.
Verify kiểm tra cấu hình AWS và yêu cầu plan No changes; đây là chế độ mặc định.
Script không tạo credentials, cấp IAM, destroy, import hoặc ghi đè remote state.
.EXAMPLE
pwsh -File ./infrastructure/terraform/bootstrap/scripts/Invoke-StateBootstrap.ps1 -Action Prepare
.EXAMPLE
pwsh -File ./infrastructure/terraform/bootstrap/scripts/Invoke-StateBootstrap.ps1 -Action Connect -Profile nhom5
.EXAMPLE
pwsh -File ./infrastructure/terraform/bootstrap/scripts/Invoke-StateBootstrap.ps1 -Action Verify
#>
[CmdletBinding()]
param(
    [ValidateSet('Prepare', 'Create', 'Migrate', 'Connect', 'Verify')]
    [string]$Action = 'Verify',
    [string]$BootstrapPath = (Split-Path -Parent $PSScriptRoot),
    [string]$BackupDirectory,
    [Alias('Profile')]
    [string]$AwsProfile,
    # Chỉ bỏ prompt review apply của Create; không tự trả lời prompt migration của Terraform.
    [switch]$Approve
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'StateBootstrap.Common.ps1')

$previousProfile = $env:AWS_PROFILE
$previousPager = $env:AWS_PAGER
$locationPushed = $false
try {
    $root = (Resolve-Path -LiteralPath $BootstrapPath -ErrorAction Stop).ProviderPath
    foreach ($name in @('versions.tf', 'providers.tf', 'variables.tf', 'main.tf', 'outputs.tf', 'state-access.tf',
            'bootstrap.tfvars.example', 'backend.tf.example', '.terraform.lock.hcl')) {
        if (-not (Test-Path -LiteralPath (Join-Path $root $name) -PathType Leaf)) { throw "Không đúng root bootstrap: thiếu $name." }
    }
    if (Test-Path -LiteralPath (Join-Path $root 'backend.tf.bootstrap-disabled')) {
        throw 'Còn backend.tf.bootstrap-disabled từ lần bị ngắt. Đối chiếu và khôi phục backend.tf trước khi chạy lại; không xóa state.'
    }
    if ($Approve -and $Action -ne 'Create') { throw '-Approve chỉ dùng với -Action Create.' }
    $inputsPath = Join-Path $root 'bootstrap.tfvars'
    if ($Action -eq 'Prepare') {
        if (-not (Test-Path -LiteralPath $inputsPath)) {
            [IO.File]::Copy((Join-Path $root 'bootstrap.tfvars.example'), $inputsPath, $false)
            Write-Host "[OK] Đã tạo $inputsPath"
        }
        else { Write-Host '[INFO] Đã có bootstrap.tfvars; giữ nguyên nội dung hiện tại.' }
        Write-Host 'Điền aws_region, aws_account_id (Account 12 số), state_bucket_name và owner, rồi lưu file.'
        Write-Host 'Bucket đã có remote state: dùng Connect. Chỉ dùng Create khi thực sự tạo bootstrap mới.'
    }
    else {
        $inputs = Read-BootstrapInputs $inputsPath
        if (-not $BackupDirectory) { $BackupDirectory = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'Terraform/state-backups' }
        $context = @{ Root = $root; Inputs = $inputs; BackupDirectory = $BackupDirectory }
        if ($AwsProfile) { $env:AWS_PROFILE = $AwsProfile }
        $env:AWS_PAGER = ''
        Push-Location -LiteralPath $root
        $locationPushed = $true
        Assert-BootstrapEnvironment $context
        switch ($Action) {
            'Create' { New-BootstrapDeployment $context -Approve:$Approve }
            'Migrate' { Move-BootstrapState $context }
            'Connect' { Connect-BootstrapDeployment $context }
            'Verify' {
                Initialize-BootstrapBackendFiles $context
                Test-BootstrapDeployment $context
            }
        }
    }
    exit 0
}
catch {
    Write-Error -Message $_.Exception.Message -ErrorAction Continue
    exit 1
}
finally {
    if ($locationPushed) { Pop-Location }
    $env:AWS_PROFILE = $previousProfile
    $env:AWS_PAGER = $previousPager
}
