#requires -Version 7.2
# CLI Terraform giả trong temp: kiểm Plan/Apply/Verify và chặn resource ngoài phạm vi.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$entry = (Resolve-Path (Join-Path $PSScriptRoot '../scripts/Invoke-CiInfrastructure.ps1')).ProviderPath
$tmp = Join-Path ([IO.Path]::GetTempPath()) ('nt548-ci-fixture-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $tmp
$root = Join-Path $tmp 'ci root'
$null = New-Item -ItemType Directory -Path $root
foreach ($name in @('versions.tf', 'providers.tf', 'main.tf', 'variables.tf', 'outputs.tf', '.terraform.lock.hcl', 'terraform.tfvars')) {
    [IO.File]::WriteAllText((Join-Path $root $name), "fixture $name")
}
[IO.File]::WriteAllText((Join-Path $root 'backend.hcl'), @'
bucket="fixture-bucket"
key="nt548/ci/infrastructure.tfstate"
region="ap-southeast-1"
allowed_account_ids=["682849160611"]
encrypt=true
use_lockfile=true
'@)
$fake = Join-Path $tmp 'terraform.ps1'
[IO.File]::WriteAllText($fake, @'
$argsList = @($args)
$operation = @($argsList | Where-Object { $_ -in @('init','fmt','validate','plan','show','apply','output') })[0]
[IO.File]::AppendAllText($env:NT548_CI_FIXTURE_LOG, "$operation`n")
if ($operation -eq 'plan' -and $argsList -match '^-out=') {
    $planName = (@($argsList | Where-Object { $_ -match '^-out=' })[0] -replace '^-out=', '')
    [IO.File]::WriteAllText((Join-Path $env:NT548_CI_FIXTURE_ROOT $planName), 'saved-plan')
    exit 2
}
if ($operation -eq 'show') {
    if ($env:NT548_CI_ECR_PLAN -in @('1','2')) {
        $trust = @{ Version='2012-10-17'; Statement=@(@{ Effect='Allow'; Action='sts:AssumeRole'; Principal=@{ Service='ec2.amazonaws.com' } }) } | ConvertTo-Json -Depth 10 -Compress
        $actions = @('ecr:BatchCheckLayerAvailability','ecr:BatchGetImage','ecr:CompleteLayerUpload','ecr:DescribeImages','ecr:DescribeRepositories','ecr:InitiateLayerUpload','ecr:PutImage','ecr:UploadLayerPart')
        if ($env:NT548_CI_BAD_PLAN -eq '1') { $actions += 'ecr:BatchDeleteImage' }
        $policy = @{ Version='2012-10-17'; Statement=@(
            @{ Sid='RegistryLogin'; Effect='Allow'; Action=@('ecr:GetAuthorizationToken'); Resource=@('*') },
            @{ Sid='PushOneSharedRepository'; Effect='Allow'; Action=$actions; Resource=@('arn:aws:ecr:ap-southeast-2:685623625363:repository/nt548-g5-rag-api') }
        ) } | ConvertTo-Json -Depth 10 -Compress
        $before = @{ id='i-083a5ca8475996e20'; iam_instance_profile=$null; instance_type='c7i-flex.large' }
        $after = @{ id='i-083a5ca8475996e20'; iam_instance_profile='nt548-g5-ci-ecr-push'; instance_type='c7i-flex.large' }
        if ($env:NT548_CI_BAD_PLAN -eq '2') { $after.instance_type='t3.large' }
        $changes = @(
            @{ mode='managed'; address='aws_iam_role.ecr_push[0]'; change=@{ actions=@('create'); after=@{ name='nt548-g5-ci-ecr-push'; assume_role_policy=$trust } } },
            @{ mode='managed'; address='aws_iam_role_policy.ecr_push[0]'; change=@{ actions=@('create'); after=@{ name='push-one-shared-ecr-repository'; policy=$policy } } },
            @{ mode='managed'; address='aws_iam_instance_profile.ecr_push[0]'; change=@{ actions=@('create'); after=@{ name='nt548-g5-ci-ecr-push' } } },
            @{ mode='managed'; address='aws_instance.agent'; change=@{ actions=@('update'); before=$before; after=$after } }
        )
        if ($env:NT548_CI_ECR_PLAN -eq '2') {
            $oldActions = @('ecr:BatchCheckLayerAvailability','ecr:BatchGetImage','ecr:CompleteLayerUpload','ecr:DescribeImages','ecr:InitiateLayerUpload','ecr:PutImage','ecr:UploadLayerPart')
            if ($env:NT548_CI_BAD_PLAN -eq '4') { $oldActions += 'ecr:BatchDeleteImage' }
            $oldPolicy = @{ Version='2012-10-17'; Statement=@(
                @{ Sid='RegistryLogin'; Effect='Allow'; Action=@('ecr:GetAuthorizationToken'); Resource=@('*') },
                @{ Sid='PushOneSharedRepository'; Effect='Allow'; Action=$oldActions; Resource=@('arn:aws:ecr:ap-southeast-2:685623625363:repository/nt548-g5-rag-api') }
            ) } | ConvertTo-Json -Depth 10 -Compress
            $policyBefore = @{ id='fixture'; name='push-one-shared-ecr-repository'; role='nt548-g5-ci-ecr-push'; policy=$oldPolicy }
            $policyAfter = @{ id='fixture'; name='push-one-shared-ecr-repository'; role='nt548-g5-ci-ecr-push'; policy=$policy }
            if ($env:NT548_CI_BAD_PLAN -eq '2') { $policyAfter.role = 'wrong-role' }
            if ($env:NT548_CI_BAD_PLAN -eq '3') {
                $unsafe = $policy | ConvertFrom-Json -AsHashtable
                $unsafe.Statement[1].Resource = @('*')
                $policyAfter.policy = $unsafe | ConvertTo-Json -Depth 10 -Compress
            }
            $changes = @(@{ mode='managed'; address='aws_iam_role_policy.ecr_push[0]'; change=@{ actions=@('update'); before=$policyBefore; after=$policyAfter } })
            if ($env:NT548_CI_BAD_PLAN -eq '5') { $changes += @{ mode='managed'; address='aws_instance.agent'; change=@{ actions=@('update') } } }
        }
        @{ resource_changes=$changes; variables=@{ aws_region=@{ value='ap-southeast-2' }; aws_account_id=@{ value='685623625363' }; enable_ecr_push=@{ value=$true } } } | ConvertTo-Json -Depth 12 -Compress
    }
    elseif ($env:NT548_CI_ROTATE_PLAN -eq '1') {
        $common = @{ security_group_id='sg-0123456789abcdef0'; ip_protocol='tcp'; from_port=22; to_port=22; description='SSH from approved admin CIDR' }
        $old = $common.Clone(); $old.cidr_ipv4 = '198.51.100.10/32'
        $new = $common.Clone(); $new.cidr_ipv4 = '198.51.100.11/32'
        $changes = @(
            @{ mode='managed'; type='aws_vpc_security_group_ingress_rule'; name='admin_ssh'; index='198.51.100.10/32'; address='aws_vpc_security_group_ingress_rule.admin_ssh["198.51.100.10/32"]'; change=@{ actions=@('delete'); before=$old } },
            @{ mode='managed'; type='aws_vpc_security_group_ingress_rule'; name='admin_ssh'; index='198.51.100.11/32'; address='aws_vpc_security_group_ingress_rule.admin_ssh["198.51.100.11/32"]'; change=@{ actions=@('create'); after=$new } }
        )
        if ($env:NT548_CI_BAD_PLAN -eq '1') { $changes += @{ mode='managed'; address='aws_instance.agent'; change=@{ actions=@('delete') } } }
        @{ resource_changes = $changes } | ConvertTo-Json -Depth 8 -Compress
    }
    else {
        if ($env:NT548_CI_BAD_PLAN -eq '1') { $resource = 'aws_instance.nodes' }
        else { $resource = 'aws_instance.agent' }
        @{ resource_changes = @(@{ mode='managed'; address=$resource; change=@{ actions=@('create') } }) } | ConvertTo-Json -Depth 8 -Compress
    }
}
if ($operation -eq 'output') {
    @{ agent = @{ value = @{ instance_id = 'i-fixture'; private_ip = '10.50.0.66'; public_ip = '54.255.87.142'; ssh_user = 'ubuntu' } } } | ConvertTo-Json -Depth 8 -Compress
}
exit 0
'@)
$previousPath = $env:PATH
$env:PATH = "$tmp$([IO.Path]::PathSeparator)$previousPath"
$env:NT548_CI_FIXTURE_LOG = Join-Path $tmp 'calls.log'
$env:NT548_CI_FIXTURE_ROOT = $root
$shell = (Get-Process -Id $PID).Path
function Invoke-Case([string]$action) {
    & $shell -NoProfile -File $entry -RootPath $root -Action $action 2>&1 | Out-String | Out-Null
    return [int]$LASTEXITCODE
}
try {
    $env:NT548_CI_BAD_PLAN = '1'
    if ((Invoke-Case 'Plan') -ne 1) { throw 'Plan ngoài phạm vi không bị chặn.' }
    if ((Invoke-Case 'Apply') -ne 1) { throw 'Apply sau Plan lỗi không bị chặn.' }
    $env:NT548_CI_BAD_PLAN = '0'
    if ((Invoke-Case 'Plan') -ne 0) { throw 'Plan hợp lệ không đạt.' }
    [IO.File]::AppendAllText((Join-Path $root '.terraform.lock.hcl'), "`nchanged-lock")
    if ((Invoke-Case 'Apply') -ne 1) { throw 'Lockfile đổi sau Plan vẫn Apply được.' }
    if ((Invoke-Case 'Plan') -ne 0) { throw 'Plan lại sau đổi lockfile không đạt.' }
    [IO.File]::AppendAllText((Join-Path $root 'main.tf'), "`nchange")
    if ((Invoke-Case 'Apply') -ne 1) { throw 'Source đổi sau Plan vẫn Apply được.' }
    if ((Invoke-Case 'Plan') -ne 0 -or (Invoke-Case 'Apply') -ne 0) { throw 'Plan/Apply hợp lệ không đạt.' }
    if ((Invoke-Case 'Apply') -ne 1) { throw 'Saved plan dùng lại sau Apply.' }
    $env:NT548_CI_ROTATE_PLAN = '1'
    if ((Invoke-Case 'Plan') -ne 1) { throw 'Rotation không cờ vẫn được Plan.' }
    $env:NT548_CI_BAD_PLAN = '1'
    & $shell -NoProfile -File $entry -RootPath $root -Action Plan -RotateAdminCidr 2>&1 | Out-String | Out-Null
    if ($LASTEXITCODE -ne 1) { throw 'Rotation kèm xóa EC2 không bị chặn.' }
    $env:NT548_CI_BAD_PLAN = '0'
    & $shell -NoProfile -File $entry -RootPath $root -Action Plan -RotateAdminCidr 2>&1 | Out-String | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Plan xoay /32 hợp lệ không đạt.' }
    if ((Invoke-Case 'Apply') -ne 1) { throw 'Apply thiếu cờ RotateAdminCidr vẫn chạy.' }
    & $shell -NoProfile -File $entry -RootPath $root -Action Apply -RotateAdminCidr 2>&1 | Out-String | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Apply xoay /32 hợp lệ không đạt.' }
    & $shell -NoProfile -File $entry -RootPath $root -Action Verify -RotateAdminCidr 2>&1 | Out-String | Out-Null
    if ($LASTEXITCODE -ne 1) { throw 'Verify nhận nhầm cờ RotateAdminCidr.' }
    $env:NT548_CI_ROTATE_PLAN = '0'
    $env:NT548_CI_ECR_PLAN = '1'
    foreach ($bad in @('1', '2')) {
        $env:NT548_CI_BAD_PLAN = $bad
        & $shell -NoProfile -File $entry -RootPath $root -Action Plan -EnableEcrPush 2>&1 | Out-String | Out-Null
        if ($LASTEXITCODE -ne 1) { throw "Plan ECR sai $bad không bị chặn." }
    }
    $env:NT548_CI_BAD_PLAN = '0'
    $ecrOutput = & $shell -NoProfile -File $entry -RootPath $root -Action Plan -EnableEcrPush 2>&1 | Out-String
    if ($LASTEXITCODE -ne 0) { throw "Plan ECR hợp lệ không đạt: $ecrOutput" }
    if ((Invoke-Case 'Apply') -ne 1) { throw 'Apply ECR thiếu cờ vẫn chạy.' }
    & $shell -NoProfile -File $entry -RootPath $root -Action Apply -EnableEcrPush 2>&1 | Out-String | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Apply ECR theo saved plan không đạt.' }
    & $shell -NoProfile -File $entry -RootPath $root -Action Verify -EnableEcrPush 2>&1 | Out-String | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Verify ECR không đạt.' }
    $env:NT548_CI_ECR_PLAN = '2'
    foreach ($bad in @('1','2','3','4','5')) {
        $env:NT548_CI_BAD_PLAN = $bad
        & $shell -NoProfile -File $entry -RootPath $root -Action Plan -EnableEcrPush 2>&1 | Out-String | Out-Null
        if ($LASTEXITCODE -ne 1) { throw "Plan update quyền đọc sai $bad không bị chặn." }
    }
    $env:NT548_CI_BAD_PLAN = '0'
    $updateOutput = & $shell -NoProfile -File $entry -RootPath $root -Action Plan -EnableEcrPush 2>&1 | Out-String
    if ($LASTEXITCODE -ne 0) { throw "Plan update quyền đọc hợp lệ không đạt: $updateOutput" }
    & $shell -NoProfile -File $entry -RootPath $root -Action Apply -EnableEcrPush 2>&1 | Out-String | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Apply update quyền đọc theo saved plan không đạt.' }
    $env:NT548_CI_ECR_PLAN = '0'
    $outputJson = & $shell -NoProfile -File $entry -RootPath $root -Action Outputs
    if ($LASTEXITCODE -ne 0 -or (($outputJson -join "`n" | ConvertFrom-Json).agent.value.instance_id) -ne 'i-fixture') {
        throw 'Outputs không in JSON của Terraform.'
    }
    $calls = @(Get-Content $env:NT548_CI_FIXTURE_LOG)
    if ((@($calls | Where-Object { $_ -eq 'apply' })).Count -ne 4) { throw 'Terraform Apply đã được gọi sai số lần.' }
    Write-Host '[PASS] CI Plan/Apply guard, SSH /32, ECR, thay source, chống replay và Outputs với CLI giả.'
    exit 0
}
finally {
    $env:PATH = $previousPath
    Remove-Item Env:NT548_CI_FIXTURE_LOG,Env:NT548_CI_FIXTURE_ROOT,Env:NT548_CI_BAD_PLAN,Env:NT548_CI_ROTATE_PLAN,Env:NT548_CI_ECR_PLAN -ErrorAction SilentlyContinue
}
