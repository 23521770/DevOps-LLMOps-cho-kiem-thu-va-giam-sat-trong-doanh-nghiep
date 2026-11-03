#requires -Version 7.2
<#
.SYNOPSIS
Xem, bật hoặc dừng đúng EC2 CI agent từ Terraform state CI.
.DESCRIPTION
Status và -WhatIf chỉ đọc. Start/Stop đổi trạng thái EC2, không terminate hoặc đổi Terraform state.
Sau Start public IP có thể đổi; cập nhật inventory Ansible CI.
#>
[CmdletBinding()]
param(
    [ValidateSet('Status', 'Start', 'Stop')][string]$Action = 'Status',
    [Alias('Profile')][string]$AwsProfile,
    [switch]$WhatIf,
    [string]$RootPath = (Split-Path -Parent $PSScriptRoot)
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$previousProfile = $env:AWS_PROFILE
try {
    $root = (Resolve-Path -LiteralPath $RootPath -ErrorAction Stop).ProviderPath
    if ($AwsProfile) { $env:AWS_PROFILE = $AwsProfile }
    $account = (& aws sts get-caller-identity --query Account --output text --no-cli-pager)
    if ($LASTEXITCODE -ne 0 -or $account.Trim() -ne '682849160611') { throw 'AWS account không phải account NT548 đã chốt.' }
    $raw = & terraform "-chdir=$root" output -json agent
    if ($LASTEXITCODE -ne 0) { throw 'Chưa có Terraform output CI; chạy Plan/Apply/Verify trước.' }
    $agent = ($raw -join "`n") | ConvertFrom-Json -AsHashtable
    if ($agent.instance_id -notmatch '^i-[0-9a-f]+$') { throw 'Instance ID trong CI state không hợp lệ.' }
    $desc = & aws ec2 describe-instances --region ap-southeast-1 --instance-ids $agent.instance_id --output json --no-cli-pager
    if ($LASTEXITCODE -ne 0) { throw 'Không đọc được EC2 CI agent.' }
    $instance = ((($desc -join "`n") | ConvertFrom-Json).Reservations | Select-Object -First 1).Instances | Select-Object -First 1
    if ($null -eq $instance -or $instance.InstanceId -ne $agent.instance_id) { throw 'AWS không trả đúng CI instance.' }
    $tags = @{}; foreach ($tag in $instance.Tags) { $tags[$tag.Key] = $tag.Value }
    if ($tags['Name'] -ne 'nt548-g5-ci-agent' -or $tags['Role'] -ne 'ci-agent') { throw 'EC2 thiếu tag CI agent; không đổi power.' }
    $state = [string]$instance.State.Name
    # EC2 thường không trả PublicIpAddress sau Stop vì địa chỉ này đã được nhả.
    $publicIpProperty = $instance.PSObject.Properties['PublicIpAddress']
    $publicIp = if ($null -ne $publicIpProperty -and $publicIpProperty.Value) { [string]$publicIpProperty.Value } else { '<none>' }
    Write-Host "[CI] $($agent.instance_id) $state public=$publicIp private=$($instance.PrivateIpAddress)"
    if ($Action -eq 'Status') { exit 0 }
    $desired = if ($Action -eq 'Start') { 'running' } else { 'stopped' }
    if ($state -eq $desired) { Write-Host "[OK] Đã $desired; không gọi AWS mutation."; exit 0 }
    if ($Action -eq 'Start' -and $state -ne 'stopped') { throw "Start chỉ nhận máy stopped; hiện $state." }
    if ($Action -eq 'Stop' -and $state -ne 'running') { throw "Stop chỉ nhận máy running; hiện $state." }
    if ($WhatIf) { Write-Host "[WHATIF] Sẽ $Action đúng $($agent.instance_id); chưa đổi EC2."; exit 0 }
    $verb = if ($Action -eq 'Start') { 'start-instances' } else { 'stop-instances' }
    & aws ec2 $verb --region ap-southeast-1 --instance-ids $agent.instance_id --no-cli-pager | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "AWS $verb thất bại." }
    Write-Host "[OK] Đã yêu cầu $Action; chờ Status rồi cập nhật public IP của inventory CI."
}
catch { Write-Error -Message $_.Exception.Message -ErrorAction Continue; exit 1 }
finally { $env:AWS_PROFILE = $previousProfile }
