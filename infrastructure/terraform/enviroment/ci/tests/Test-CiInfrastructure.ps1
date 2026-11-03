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
    if ($env:NT548_CI_BAD_PLAN -eq '1') { $resource = 'aws_instance.nodes' }
    else { $resource = 'aws_instance.agent' }
    @{ resource_changes = @(@{ mode='managed'; address=$resource; change=@{ actions=@('create') } }) } | ConvertTo-Json -Depth 8 -Compress
}
if ($operation -eq 'output') {
    @{ agent = @{ value = @{ instance_id = 'i-fixture'; private_ip = '10.50.0.66'; public_ip = '54.255.87.142'; ssh_user = 'ubuntu' } } } | ConvertTo-Json -Depth 8 -Compress
}
exit 0
'@)
$previousPath = $env:PATH
$env:PATH = "$tmp;$previousPath"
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
    [IO.File]::AppendAllText((Join-Path $root 'main.tf'), "`nchange")
    if ((Invoke-Case 'Apply') -ne 1) { throw 'Source đổi sau Plan vẫn Apply được.' }
    if ((Invoke-Case 'Plan') -ne 0 -or (Invoke-Case 'Apply') -ne 0) { throw 'Plan/Apply hợp lệ không đạt.' }
    if ((Invoke-Case 'Apply') -ne 1) { throw 'Saved plan dùng lại sau Apply.' }
    $outputJson = & $shell -NoProfile -File $entry -RootPath $root -Action Outputs
    if ($LASTEXITCODE -ne 0 -or (($outputJson -join "`n" | ConvertFrom-Json).agent.value.instance_id) -ne 'i-fixture') {
        throw 'Outputs không in JSON của Terraform.'
    }
    $calls = @(Get-Content $env:NT548_CI_FIXTURE_LOG)
    if ((@($calls | Where-Object { $_ -eq 'apply' })).Count -ne 1) { throw 'Terraform Apply đã được gọi sai số lần.' }
    Write-Host '[PASS] CI Plan/Apply guard, thay source, chống replay và Outputs với CLI giả.'
    exit 0
}
finally {
    $env:PATH = $previousPath
    Remove-Item Env:NT548_CI_FIXTURE_LOG,Env:NT548_CI_FIXTURE_ROOT,Env:NT548_CI_BAD_PLAN -ErrorAction SilentlyContinue
}
