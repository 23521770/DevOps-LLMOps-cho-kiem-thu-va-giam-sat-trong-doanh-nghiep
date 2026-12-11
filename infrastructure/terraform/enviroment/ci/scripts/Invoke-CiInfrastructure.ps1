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
    [switch]$EnableEcrPush,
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
    $paths = @(Get-ChildItem -LiteralPath $root -File -Force | Where-Object {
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
    param([switch]$RotateAdminCidr, [switch]$EnableEcrPush)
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
    if ($EnableEcrPush) {
        if ($plan.variables.aws_account_id.value -cne '685623625363' -or
            $plan.variables.aws_region.value -cne 'ap-southeast-2' -or
            $plan.variables.enable_ecr_push.value -ne $true) { throw 'Plan ECR chỉ nhận account Sydney và enable_ecr_push=true.' }
        $changed = @($plan.resource_changes | Where-Object { $_.mode -ceq 'managed' -and (@($_.change.actions) -join ',') -cne 'no-op' })
        if ($changed.Count -eq 0) { Write-Host '[PLAN] Quyền ECR CI không cần đổi.'; return }
        # Chỉ cho phép bổ sung đúng quyền đọc cấu hình repository, không đổi IAM khác.
        if ($changed.Count -eq 1 -and $changed[0].address -ceq 'aws_iam_role_policy.ecr_push[0]') {
            $change = $changed[0].change
            if ((@($change.actions) -join ',') -cne 'update') { throw 'Policy ECR chỉ được update tại chỗ.' }
            $before = $change.before.Clone(); $after = $change.after.Clone()
            if ($before.name -cne 'push-one-shared-ecr-repository' -or $after.name -cne $before.name -or
                $before.role -cne 'nt548-g5-ci-ecr-push' -or $after.role -cne $before.role) {
                throw 'Tên policy hoặc role khác bản review.'
            }
            $beforePolicy = $before.policy; $afterPolicy = $after.policy
            $before.Remove('policy'); $after.Remove('policy')
            if (($before | ConvertTo-Json -Depth 100 -Compress) -cne ($after | ConvertTo-Json -Depth 100 -Compress)) {
                throw 'Policy có thuộc tính khác thay đổi ngoài nội dung policy.'
            }
            $repo = 'arn:aws:ecr:ap-southeast-2:685623625363:repository/nt548-g5-rag-api'
            $baseActions = @('ecr:BatchCheckLayerAvailability','ecr:BatchGetImage','ecr:CompleteLayerUpload','ecr:DescribeImages','ecr:InitiateLayerUpload','ecr:PutImage','ecr:UploadLayerPart')
            $documents = @($beforePolicy, $afterPolicy)
            for ($i = 0; $i -lt $documents.Count; $i++) {
                $doc = $documents[$i] | ConvertFrom-Json -AsHashtable
                if ($doc.Count -ne 2 -or $doc.Version -cne '2012-10-17' -or @($doc.Statement).Count -ne 2) { throw 'Policy ECR sai cấu trúc.' }
                $login = @($doc.Statement | Where-Object Sid -CEQ 'RegistryLogin')
                $push = @($doc.Statement | Where-Object Sid -CEQ 'PushOneSharedRepository')
                $expectedActions = if ($i -eq 0) { $baseActions } else { @($baseActions) + @('ecr:DescribeRepositories') }
                if ($login.Count -ne 1 -or $push.Count -ne 1 -or $login[0].Count -ne 4 -or $push[0].Count -ne 4 -or
                    $login[0].Effect -cne 'Allow' -or (@($login[0].Action) -join ',') -cne 'ecr:GetAuthorizationToken' -or
                    (@($login[0].Resource) -join ',') -cne '*' -or $push[0].Effect -cne 'Allow' -or
                    (@($push[0].Resource) -join ',') -cne $repo -or
                    (@($push[0].Action | Sort-Object) -join ',') -cne (@($expectedActions | Sort-Object) -join ',')) {
                    throw 'Policy ECR trước/sau khác bản bổ sung một quyền đọc.'
                }
            }
            Write-Host "[PLAN] Chỉ bổ sung ecr:DescribeRepositories cho $repo; không đổi EC2 hoặc quyền ghi."
            return
        }
        $expected = @('aws_iam_role.ecr_push[0]', 'aws_iam_role_policy.ecr_push[0]', 'aws_iam_instance_profile.ecr_push[0]', 'aws_instance.agent')
        $addresses = @($changed | ForEach-Object { $_.address })
        if ($changed.Count -ne 4 -or @($changed | Where-Object { $_.address -cnotin $expected }).Count -ne 0 -or
            @($addresses | Select-Object -Unique).Count -ne 4) { throw "Plan ECR CI phải có đúng 3 IAM create và 1 EC2 update: $($addresses -join ', ')." }
        foreach ($change in $changed) {
            $action = @($change.change.actions) -join ','
            if ($change.address -ceq 'aws_instance.agent') {
                if ($action -cne 'update') { throw 'Agent chỉ được update tại chỗ.' }
                $before = $change.change.before.Clone(); $after = $change.change.after.Clone()
                if ($before.id -cne 'i-083a5ca8475996e20' -or $before.iam_instance_profile -or $after.iam_instance_profile -cne 'nt548-g5-ci-ecr-push') {
                    throw 'Profile trước/sau không khớp; không ghi đè profile đang có.'
                }
                $before.Remove('iam_instance_profile'); $after.Remove('iam_instance_profile')
                if (($before | ConvertTo-Json -Depth 100 -Compress) -cne ($after | ConvertTo-Json -Depth 100 -Compress)) {
                    throw 'Agent còn thuộc tính thay đổi ngoài IAM profile.'
                }
            }
            elseif ($action -cne 'create') { throw "IAM chỉ được create: $($change.address)" }
        }
        $role = @($changed | Where-Object address -CEQ 'aws_iam_role.ecr_push[0]')[0].change.after
        $instanceProfile = @($changed | Where-Object address -CEQ 'aws_iam_instance_profile.ecr_push[0]')[0].change.after
        $policy = @($changed | Where-Object address -CEQ 'aws_iam_role_policy.ecr_push[0]')[0].change.after
        if ($role.name -cne 'nt548-g5-ci-ecr-push' -or $instanceProfile.name -cne $role.name -or
            $policy.name -cne 'push-one-shared-ecr-repository') { throw 'Tên IAM khác bản review.' }
        $trust = $role.assume_role_policy | ConvertFrom-Json -AsHashtable
        $trustStatements = @($trust.Statement)
        if ($trustStatements.Count -ne 1 -or $trustStatements[0].Count -ne 3 -or $trustStatements[0].Principal.Count -ne 1 -or $trustStatements[0].Effect -cne 'Allow' -or
            (@($trustStatements[0].Action) -join ',') -cne 'sts:AssumeRole' -or
            (@($trustStatements[0].Principal.Service) -join ',') -cne 'ec2.amazonaws.com') { throw 'IAM trust khác EC2.' }
        $doc = $policy.policy | ConvertFrom-Json -AsHashtable
        $statements = @($doc.Statement)
        if ($statements.Count -ne 2) { throw 'Policy ECR phải có đúng hai statement.' }
        $login = @($statements | Where-Object Sid -CEQ 'RegistryLogin')
        $push = @($statements | Where-Object Sid -CEQ 'PushOneSharedRepository')
        $requiredActions = @('ecr:BatchCheckLayerAvailability','ecr:BatchGetImage','ecr:CompleteLayerUpload','ecr:DescribeImages','ecr:DescribeRepositories','ecr:InitiateLayerUpload','ecr:PutImage','ecr:UploadLayerPart')
        $repo = 'arn:aws:ecr:{0}:{1}:repository/nt548-g5-rag-api' -f $plan.variables.aws_region.value, $plan.variables.aws_account_id.value
        if ($login.Count -ne 1 -or $push.Count -ne 1 -or $login[0].Count -ne 4 -or $push[0].Count -ne 4 -or $login[0].Effect -cne 'Allow' -or
            (@($login[0].Action) -join ',') -cne 'ecr:GetAuthorizationToken' -or (@($login[0].Resource) -join ',') -cne '*' -or
            $push[0].Effect -cne 'Allow' -or (@($push[0].Resource) -join ',') -cne $repo -or
            (@($push[0].Action | Sort-Object) -join ',') -cne (@($requiredActions | Sort-Object) -join ',')) {
            throw 'Policy ECR khác quyền/repository đã review.'
        }
        Write-Host "[PLAN] Tạo role/policy/profile; gắn profile cho agent, push chỉ $repo. Không cấp xóa image."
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
    if ($EnableEcrPush -and ($RotateAdminCidr -or $Action -notin @('Plan', 'Apply', 'Verify'))) { throw '-EnableEcrPush chỉ dùng CI Plan/Apply/Verify, không kết hợp RotateAdminCidr.' }
    $operation = if ($RotateAdminCidr) { 'admin-cidr-rotation' } elseif ($EnableEcrPush) { 'enable-ecr-push' } else { 'baseline' }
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
        $planArgs = @('plan', '-input=false', '-detailed-exitcode', "-out=$PlanName")
        if ($EnableEcrPush) { $planArgs += '-var=enable_ecr_push=true' }
        $null = Invoke-Tf $planArgs @(0, 2)
        Assert-CiPlan -RotateAdminCidr:$RotateAdminCidr -EnableEcrPush:$EnableEcrPush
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
        Assert-CiPlan -RotateAdminCidr:$RotateAdminCidr -EnableEcrPush:$EnableEcrPush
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
        $verifyArgs = @('plan', '-input=false', '-detailed-exitcode')
        if ($EnableEcrPush) { $verifyArgs += '-var=enable_ecr_push=true' }
        $null = Invoke-Tf $verifyArgs @(0)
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
