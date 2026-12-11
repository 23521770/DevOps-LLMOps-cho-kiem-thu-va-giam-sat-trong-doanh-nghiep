#requires -Version 7.2
# AWS/Terraform CLI giả: không kết nối cloud hoặc thay đổi EC2 thật.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$entry = (Resolve-Path (Join-Path $PSScriptRoot '../scripts/Set-CiAgentPower.ps1')).ProviderPath
$tmp = Join-Path ([IO.Path]::GetTempPath()) ('nt548-ci-power-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $tmp
[IO.File]::WriteAllText((Join-Path $tmp 'terraform.ps1'), @'
if ($args -contains 'output') { '{"instance_id":"i-0123456789abcdef0","private_ip":"10.50.0.200","public_ip":"1.2.3.4"}'; exit 0 }
exit 1
'@)
[IO.File]::WriteAllText((Join-Path $tmp 'aws.ps1'), @'
$op = @($args | Where-Object { $_ -in @('get-caller-identity','describe-instances','start-instances','stop-instances') })[0]
[IO.File]::AppendAllText($env:NT548_CI_POWER_LOG, "$op`n")
if ($op -eq 'get-caller-identity') { $env:NT548_CI_ACCOUNT; exit 0 }
if ($op -eq 'describe-instances') {
  $instance = @{ InstanceId='i-0123456789abcdef0'; State=@{Name=$env:NT548_CI_STATE}; PrivateIpAddress='10.50.0.200'; Tags=@(@{Key='Name';Value=$env:NT548_CI_NAME},@{Key='Role';Value='ci-agent'}) }
  if ($env:NT548_CI_STATE -ne 'stopped') { $instance.PublicIpAddress = '1.2.3.4' }
  @{ Reservations=@(@{ Instances=@($instance) }) } | ConvertTo-Json -Depth 8 -Compress
  exit 0
}
exit 0
'@)
$previousPath = $env:PATH
$env:PATH = "$tmp$([IO.Path]::PathSeparator)$previousPath"
$env:NT548_CI_POWER_LOG = Join-Path $tmp 'calls.log'
$env:NT548_CI_ACCOUNT = '682849160611'
$env:NT548_CI_NAME = 'nt548-g5-ci-agent'
$env:NT548_CI_STATE = 'stopped'
$shell = (Get-Process -Id $PID).Path
function Invoke-Case([string[]]$arguments) {
    [IO.File]::WriteAllText($env:NT548_CI_POWER_LOG, '')
    $output = & $shell -NoProfile -File $entry -RootPath $tmp @arguments 2>&1 | Out-String
    return @{ code = [int]$LASTEXITCODE; calls = @(Get-Content $env:NT548_CI_POWER_LOG); output = $output }
}
try {
    $result = Invoke-Case @('-Action', 'Status')
    if ($result.code -ne 0 -or $result.calls.Count -ne 2 -or $result.output -notmatch 'stopped public=<none>') { throw 'Status phải chỉ đọc và xử lý EC2 không có public IP.' }
    $result = Invoke-Case @('-Action', 'Start', '-WhatIf')
    if ($result.code -ne 0 -or $result.calls.Count -ne 2) { throw 'WhatIf không được đổi EC2.' }
    $result = Invoke-Case @('-Action', 'Start')
    if ($result.code -ne 0 -or $result.calls[-1] -ne 'start-instances') { throw 'Start không gọi đúng EC2.' }
    $env:NT548_CI_STATE = 'running'
    $result = Invoke-Case @('-Action', 'Start')
    if ($result.code -ne 0 -or $result.calls.Count -ne 2) { throw 'Start chạy lại phải no-op.' }
    $result = Invoke-Case @('-Action', 'Stop')
    if ($result.code -ne 0 -or $result.calls[-1] -ne 'stop-instances') { throw 'Stop không gọi đúng EC2.' }
    $env:NT548_CI_NAME = 'other-instance'
    $result = Invoke-Case @('-Action', 'Stop')
    if ($result.code -ne 1 -or $result.calls.Count -ne 2) { throw 'Sai tag không bị chặn.' }
    $env:NT548_CI_NAME = 'nt548-g5-ci-agent'
    $env:NT548_CI_ACCOUNT = '000000000000'
    $result = Invoke-Case @('-Action', 'Stop')
    if ($result.code -ne 1 -or $result.calls.Count -ne 1) { throw 'Sai account không bị chặn.' }
    Write-Host '[PASS] CI power Status/WhatIf/Start/Stop, rerun, tag và account với CLI giả.'
    exit 0
}
finally {
    $env:PATH = $previousPath
    foreach ($name in @('NT548_CI_POWER_LOG','NT548_CI_ACCOUNT','NT548_CI_NAME','NT548_CI_STATE')) {
        Remove-Item "Env:$name" -ErrorAction SilentlyContinue
    }
}
