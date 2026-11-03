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
    [switch]$RotateAdminCidr,
    [switch]$UseWslTerraform,
    [string]$RootPath = (Split-Path -Parent $PSScriptRoot)
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$previousProfile = $env:AWS_PROFILE

function Invoke-Tf([string[]]$Arguments, [int[]]$AllowedCodes = @(0)) {
    if ($UseWslTerraform) {
        & wsl -- env @wslEnv $wslTerraform "-chdir=$wslRoot" @Arguments
    }
    else {
        & terraform "-chdir=$root" @Arguments
    }
    $code = [int]$LASTEXITCODE
    if ($code -notin $AllowedCodes) { throw "Terraform $($Arguments[0]) trả exit $code." }
    return $code
}

function ConvertTo-WslPath([string]$WindowsPath) {
    $converted = & wsl -- wslpath -a ($WindowsPath.Replace('\', '/'))
    if ($LASTEXITCODE -ne 0 -or @($converted).Count -ne 1) { throw "Không đổi được đường dẫn WSL: $WindowsPath" }
    return [string]$converted
}

function Get-SourceHash {
    $paths = @(Get-ChildItem -LiteralPath $root -File | Where-Object {
        $_.Extension -eq '.tf' -or $_.Name -in @('terraform.tfvars', 'backend.hcl', '.terraform.lock.hcl')
    } | Sort-Object Name)
    # Receipt còn ràng buộc chính script kiểm plan; không được đổi guard giữa Plan/Apply.
    $paths += Get-Item -LiteralPath (Join-Path $PSScriptRoot 'Invoke-CiInfrastructure.ps1')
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

function Assert-CiAdminCidrRotation([array]$Changes) {
    # Chế độ này chỉ đổi đúng một rule SSH /32 của SG CI; mọi thay đổi khác dừng.
    $changed = @($Changes | Where-Object { $_.mode -cne 'data' -and (@($_.change.actions) -join ',') -cne 'no-op' })
    if ($changed.Count -eq 0) { Write-Host '[PLAN] CI admin SSH không cần đổi.'; return }
    if ($changed.Count -ne 2) { throw 'Đổi IP CI chỉ được tạo một rule SSH mới và xóa một rule SSH cũ.' }
    $rules = @{}
    foreach ($change in $changed) {
        if ($change.address -cnotmatch '^aws_vpc_security_group_ingress_rule\.admin_ssh\["([0-9.]+/32)"\]$') {
            throw "Plan đổi IP CI có resource ngoài SSH quản trị: $($change.address)"
        }
        $cidr = $Matches[1]
        $actions = @($change.change.actions)
        if ($change.mode -cne 'managed' -or $change.type -cne 'aws_vpc_security_group_ingress_rule' -or
            $change.name -cne 'admin_ssh' -or $change.index -cne $cidr -or
            $actions.Count -ne 1 -or $actions[0] -cnotin @('create', 'delete')) {
            throw 'Rule CI sai danh tính hoặc action; không cho update/replace.'
        }
        $action = $actions[0]
        if ($rules.ContainsKey($action)) { throw 'Plan CI có hai rule cùng action.' }
        $values = if ($action -ceq 'delete') { $change.change.before } else { $change.change.after }
        $ip = $cidr.Split('/')[0]
        $parsed = $null
        if (-not [Net.IPAddress]::TryParse($ip, [ref]$parsed) -or
            $parsed.AddressFamily -ne [Net.Sockets.AddressFamily]::InterNetwork -or
            $parsed.ToString() -cne $ip -or $parsed.GetAddressBytes()[0] -in @(0, 127) -or
            $parsed.GetAddressBytes()[0] -ge 224 -or $null -eq $values -or
            $values.cidr_ipv4 -cne $cidr -or $values.ip_protocol -cne 'tcp' -or
            $values.from_port -ne 22 -or $values.to_port -ne 22 -or
            $values.description -cne 'SSH from approved admin CIDR' -or
            $values.security_group_id -cnotmatch '^sg-[0-9a-f]{8}([0-9a-f]{9})?$') {
            throw 'Rule CI phải giữ nguyên SG, TCP/22 và chỉ dùng public IPv4 canonical /32.'
        }
        foreach ($field in @('cidr_ipv6', 'prefix_list_id', 'referenced_security_group_id')) {
            if ($values.ContainsKey($field) -and -not [string]::IsNullOrEmpty($values[$field])) {
                throw 'Rule CI không được thêm nguồn IPv6, prefix-list hoặc SG khác.'
            }
        }
        $rules[$action] = @{ cidr = $cidr; group = $values.security_group_id }
    }
    if (-not $rules.ContainsKey('create') -or -not $rules.ContainsKey('delete') -or
        $rules.create.cidr -ceq $rules.delete.cidr -or $rules.create.group -cne $rules.delete.group) {
        throw 'Plan CI phải đổi một IP cũ sang một IP mới trên cùng Security Group.'
    }
    Write-Host ("[PLAN] CI admin SSH {0} -> {1}; chỉ rule TCP/22." -f $rules.delete.cidr, $rules.create.cidr)
}

function Assert-CiPlan {
    param([switch]$RotateAdminCidr)
    if ($UseWslTerraform) {
        $raw = & wsl -- env @wslEnv $wslTerraform "-chdir=$wslRoot" show -json $PlanName
    }
    else {
        $raw = & terraform "-chdir=$root" show -json $planPath
    }
    if ($LASTEXITCODE -ne 0) { throw 'Không đọc được saved plan CI.' }
    $plan = ($raw -join "`n") | ConvertFrom-Json -AsHashtable
    if ($RotateAdminCidr) {
        Assert-CiAdminCidrRotation -Changes @($plan.resource_changes)
        return
    }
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
    if ($RotateAdminCidr -and $Action -notin @('Plan', 'Apply')) { throw '-RotateAdminCidr chỉ dùng với CI Plan/Apply.' }
    $operation = if ($RotateAdminCidr) { 'admin-cidr-rotation' } else { 'baseline' }
    $root = (Resolve-Path -LiteralPath $RootPath -ErrorAction Stop).ProviderPath
    $planPath = Join-Path $root $PlanName
    $receiptPath = "$planPath.receipt.json"
    $execution = if ($UseWslTerraform) { 'wsl-terraform-1.16.6' } else { 'windows-terraform' }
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
    if ($UseWslTerraform) {
        $wslRoot = ConvertTo-WslPath $root
        $wslTerraform = (& wsl -- bash -lc 'printf %s "$HOME/.local/share/nt548/terraform/1.16.6/terraform"')
        if ($LASTEXITCODE -ne 0 -or @($wslTerraform).Count -ne 1) { throw 'Không tìm thấy đường dẫn Terraform Linux.' }
        & wsl -- test -x $wslTerraform
        if ($LASTEXITCODE -ne 0) { throw 'Chưa cài Terraform Linux 1.16.6 trong WSL.' }
        $ca = Join-Path $env:LOCALAPPDATA 'nt548-aws-ca-bundle.pem'
        if (-not (Test-Path -LiteralPath $ca -PathType Leaf)) { throw 'Thiếu AWS CA bundle công khai ở LOCALAPPDATA.' }
        $wslEnv = @("AWS_CA_BUNDLE=$(ConvertTo-WslPath $ca)")
        if ($AwsProfile) { $wslEnv += "AWS_PROFILE=$AwsProfile" }
    }
    if ($Action -eq 'Plan') {
        @{ status = 'planning' } | ConvertTo-Json | Set-Content -LiteralPath $receiptPath
        $null = Invoke-Tf @('init', '-input=false', '-reconfigure', '-backend-config=backend.hcl')
        $null = Invoke-Tf @('fmt', '-check')
        $null = Invoke-Tf @('validate')
        $sourceHash = Get-SourceHash
        $null = Invoke-Tf @('plan', '-input=false', '-detailed-exitcode', "-out=$PlanName") @(0, 2)
        Assert-CiPlan -RotateAdminCidr:$RotateAdminCidr
        if ((Get-SourceHash) -cne $sourceHash) { throw 'Source đổi khi Plan; chạy lại.' }
        @{
            status = 'ready'; operation = $operation; execution = $execution; root = $root; source_sha256 = $sourceHash
            plan_sha256 = (Get-FileHash -LiteralPath $planPath -Algorithm SHA256).Hash
        } | ConvertTo-Json | Set-Content -LiteralPath $receiptPath
        Write-Host '[OK] Plan CI đã lưu; đọc toàn bộ trước khi chủ động Apply.'
    }
    elseif ($Action -eq 'Apply') {
        if (-not (Test-Path -LiteralPath $planPath) -or -not (Test-Path -LiteralPath $receiptPath)) { throw 'Thiếu plan/receipt; chạy Plan.' }
        $receipt = Get-Content -LiteralPath $receiptPath -Raw | ConvertFrom-Json -AsHashtable
        if ($receipt.status -cne 'ready' -or $receipt.operation -cne $operation -or $receipt.execution -cne $execution -or $receipt.root -cne $root -or
            $receipt.source_sha256 -cne (Get-SourceHash) -or
            $receipt.plan_sha256 -cne (Get-FileHash -LiteralPath $planPath -Algorithm SHA256).Hash) {
            throw 'Plan/receipt/source không khớp; chạy Plan và review lại.'
        }
        Assert-CiPlan -RotateAdminCidr:$RotateAdminCidr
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
        if ($UseWslTerraform) {
            & wsl -- env @wslEnv $wslTerraform "-chdir=$wslRoot" output -json
        }
        else {
            & terraform "-chdir=$root" output -json
        }
        if ($LASTEXITCODE -ne 0) { throw "Terraform output trả exit $LASTEXITCODE." }
    }
}
catch { Write-Error $_; exit 1 }
finally { $env:AWS_PROFILE = $previousProfile }
