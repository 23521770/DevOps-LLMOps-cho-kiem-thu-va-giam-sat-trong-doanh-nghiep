#requires -Version 7.2
<#
.SYNOPSIS
Plan, Apply, Verify hạ tầng EC2 agent CI trong state riêng.
.DESCRIPTION
Plan lưu saved plan và receipt local. Apply chỉ nhận plan còn khớp source/hash và chỉ tạo
EC2/SG/rule CI. Verify yêu cầu no-change. Không tự tạo/dừng/xóa cloud khi chỉ Plan.
#>
[CmdletBinding()]
param(
    [ValidateSet('Plan', 'Apply', 'Verify', 'Outputs')][string]$Action = 'Plan',
    [Alias('Profile')][string]$AwsProfile,
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_-]*\.tfplan$')][string]$PlanName = 'ci-agent.tfplan',
    [string]$RootPath = (Split-Path -Parent $PSScriptRoot)
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$previousProfile = $env:AWS_PROFILE

function Invoke-Tf([string[]]$Arguments, [int[]]$AllowedCodes = @(0)) {
    & terraform "-chdir=$root" @Arguments
    $code = [int]$LASTEXITCODE
    if ($code -notin $AllowedCodes) { throw "Terraform $($Arguments[0]) trả exit $code." }
    return $code
}

function Get-SourceHash {
    $paths = @(Get-ChildItem -LiteralPath $root -File | Where-Object {
        $_.Extension -eq '.tf' -or $_.Name -in @('terraform.tfvars', 'backend.hcl', '.terraform.lock.hcl')
    } | Sort-Object Name)
    if ($paths.Count -lt 7) { throw 'Thiếu nguồn Terraform CI hoặc file input local.' }
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        foreach ($file in $paths) {
            $name = [Text.Encoding]::UTF8.GetBytes($file.Name + "`n")
            $bytes = [IO.File]::ReadAllBytes($file.FullName)
            $null = $sha.TransformBlock($name, 0, $name.Length, $name, 0)
            $null = $sha.TransformBlock($bytes, 0, $bytes.Length, $bytes, 0)
        }
        $null = $sha.TransformFinalBlock([byte[]]::new(0), 0, 0)
        return [Convert]::ToHexString($sha.Hash)
    }
    finally { $sha.Dispose() }
}

function Assert-CiPlan {
    $raw = & terraform "-chdir=$root" show -json $planPath
    if ($LASTEXITCODE -ne 0) { throw 'Không đọc được saved plan CI.' }
    $plan = ($raw -join "`n") | ConvertFrom-Json -AsHashtable
    $allowed = @(
        'aws_instance.agent', 'aws_security_group.agent',
        'aws_vpc_security_group_egress_rule.agent_ipv4',
        'aws_vpc_security_group_ingress_rule.jenkins_private'
    )
    foreach ($change in @($plan.resource_changes)) {
        if ($change.mode -eq 'data') { continue }
        $address = [string]$change.address
        if ($address -notin $allowed -and $address -notmatch '^aws_vpc_security_group_ingress_rule\.admin_ssh\["[0-9./]+"\]$') {
            throw "Plan CI có resource ngoài phạm vi: $address"
        }
        if ((@($change.change.actions) -join ',') -notin @('create', 'no-op')) {
            throw "Plan CI có thay đổi/xóa/thay thế: $address ($(@($change.change.actions) -join ','))"
        }
    }
    $creates = @($plan.resource_changes | Where-Object { (@($_.change.actions) -join ',') -eq 'create' })
    Write-Host "[PLAN] $($creates.Count) resource CI được tạo; không có delete/replace."
}

try {
    $root = (Resolve-Path -LiteralPath $RootPath -ErrorAction Stop).ProviderPath
    $planPath = Join-Path $root $PlanName
    $receiptPath = "$planPath.receipt.json"
    foreach ($name in @('versions.tf', 'providers.tf', 'main.tf', 'variables.tf', 'outputs.tf', 'backend.hcl', 'terraform.tfvars')) {
        if (-not (Test-Path -LiteralPath (Join-Path $root $name) -PathType Leaf)) { throw "Thiếu $name trong root CI." }
    }
    if ($env:TF_WORKSPACE -and $env:TF_WORKSPACE -ne 'default') { throw 'CI chỉ dùng Terraform workspace default.' }
    foreach ($variable in @(Get-ChildItem Env:)) {
        if (($variable.Name -eq 'TF_DATA_DIR' -or $variable.Name -match '^TF_CLI_ARGS($|_)') -and $variable.Value) {
            throw "Bỏ biến $($variable.Name) trong phiên CI."
        }
    }
    $backend = [IO.File]::ReadAllText((Join-Path $root 'backend.hcl'))
    if ($backend -notmatch 'key\s*=\s*"nt548/ci/infrastructure\.tfstate"' -or
        $backend -notmatch 'use_lockfile\s*=\s*true' -or $backend -notmatch 'encrypt\s*=\s*true' -or
        $backend -notmatch 'allowed_account_ids\s*=\s*\["[0-9]{12}"\]') {
        throw 'backend.hcl CI phải có key riêng, lockfile, encrypt và account guard.'
    }
    if ($AwsProfile) { $env:AWS_PROFILE = $AwsProfile }
    if ($Action -eq 'Plan') {
        @{ status = 'planning' } | ConvertTo-Json | Set-Content -LiteralPath $receiptPath
        $null = Invoke-Tf @('init', '-input=false', '-reconfigure', '-backend-config=backend.hcl')
        $null = Invoke-Tf @('fmt', '-check')
        $null = Invoke-Tf @('validate')
        $sourceHash = Get-SourceHash
        $null = Invoke-Tf @('plan', '-input=false', '-detailed-exitcode', "-out=$PlanName") @(0, 2)
        Assert-CiPlan
        if ((Get-SourceHash) -cne $sourceHash) { throw 'Source đổi khi Plan; chạy lại.' }
        @{
            status = 'ready'; root = $root; source_sha256 = $sourceHash
            plan_sha256 = (Get-FileHash -LiteralPath $planPath -Algorithm SHA256).Hash
        } | ConvertTo-Json | Set-Content -LiteralPath $receiptPath
        Write-Host '[OK] Plan CI đã lưu; đọc toàn bộ trước khi chủ động Apply.'
    }
    elseif ($Action -eq 'Apply') {
        if (-not (Test-Path -LiteralPath $planPath) -or -not (Test-Path -LiteralPath $receiptPath)) { throw 'Thiếu plan/receipt; chạy Plan.' }
        $receipt = Get-Content -LiteralPath $receiptPath -Raw | ConvertFrom-Json -AsHashtable
        if ($receipt.status -cne 'ready' -or $receipt.root -cne $root -or
            $receipt.source_sha256 -cne (Get-SourceHash) -or
            $receipt.plan_sha256 -cne (Get-FileHash -LiteralPath $planPath -Algorithm SHA256).Hash) {
            throw 'Plan/receipt/source không khớp; chạy Plan và review lại.'
        }
        Assert-CiPlan
        $receipt.status = 'applying'
        $receipt | ConvertTo-Json | Set-Content -LiteralPath $receiptPath
        $null = Invoke-Tf @('apply', '-input=false', $PlanName)
        $receipt.status = 'applied'
        $receipt | ConvertTo-Json | Set-Content -LiteralPath $receiptPath
        Write-Host '[OK] CI agent đã Apply; chạy Verify và kiểm AWS/SSH riêng.'
    }
    elseif ($Action -eq 'Verify') {
        $null = Invoke-Tf @('init', '-input=false', '-reconfigure', '-backend-config=backend.hcl')
        $null = Invoke-Tf @('fmt', '-check')
        $null = Invoke-Tf @('validate')
        $null = Invoke-Tf @('plan', '-input=false', '-detailed-exitcode') @(0)
        Write-Host '[OK] Terraform CI no-change; chưa chứng minh Jenkins agent online.'
    }
    else {
        # Outputs cần đi ra stdout để người vận hành lấy IP điền inventory Ansible.
        & terraform "-chdir=$root" output -json
        if ($LASTEXITCODE -ne 0) { throw "Terraform output trả exit $LASTEXITCODE." }
    }
}
catch { Write-Error $_; exit 1 }
finally { $env:AWS_PROFILE = $previousProfile }
