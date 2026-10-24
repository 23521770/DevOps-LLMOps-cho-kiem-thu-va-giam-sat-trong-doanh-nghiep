#requires -Version 7.2
<#
.SYNOPSIS
Lấy IP live của đúng ba EC2 trong Terraform state và cập nhật inventory local.
.DESCRIPTION
Chạy trên Windows đã đăng nhập AWS. Chỉ đọc AWS/state; không init/apply/SSH.
Python trong Ansible venv của Ubuntu WSL cập nhật chín giá trị IP/ID trong YAML.
.EXAMPLE
pwsh -NoProfile -File ./infrastructure/kubernetes/ansible/scripts/Update-ClusterInventory.ps1
#>
[CmdletBinding()]
param(
    [Alias('Profile')]
    [string]$AwsProfile,
    [string]$CaBundle,
    [switch]$ShowHostFingerprints
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$previousAwsProfile = $env:AWS_PROFILE
$sharedRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../../../terraform/enviroment/shared'))
$helper = Join-Path $PSScriptRoot 'update_inventory.py'

function Invoke-InventoryCli {
    param([string]$Tool, [string[]]$Arguments)
    # Không in JSON backend/state hoặc credentials khi CLI lỗi.
    $global:LASTEXITCODE = 0
    $lines = @(& $Tool @Arguments 2>&1)
    if ($LASTEXITCODE -ne 0) {
        throw "CLI $([IO.Path]::GetFileNameWithoutExtension($Tool)) lỗi (exit $LASTEXITCODE). Kiểm phiên đăng nhập, kết nối/CA hoặc controller WSL."
    }
    return (($lines | ForEach-Object { $_.ToString() }) -join "`n")
}

try {
    if ($AwsProfile) { $env:AWS_PROFILE = $AwsProfile }
    $terraform = (Get-Command terraform -ErrorAction Stop).Source
    $aws = (Get-Command aws -ErrorAction Stop).Source
    $wsl = (Get-Command wsl.exe -ErrorAction Stop).Source
    $metadata = Get-Content -LiteralPath (Join-Path $sharedRoot '.terraform/terraform.tfstate') -Raw | ConvertFrom-Json -AsHashtable
    $backend = $metadata.backend.config
    if ($metadata.backend.type -cne 's3' -or $backend.key -cne 'nt548/shared/infrastructure.tfstate' -or
        @($backend.allowed_account_ids).Count -ne 1 -or $backend.allowed_account_ids[0] -notmatch '^\d{12}$' -or
        $backend.region -cne 'ap-southeast-1') {
        throw 'Cần backend shared đã init, đúng state key/region và một account guard của đồ án.'
    }
    $awsOptions = @('--region', $backend.region, '--output', 'json', '--no-cli-pager')
    if ($CaBundle) {
        if (-not (Test-Path -LiteralPath $CaBundle -PathType Leaf)) { throw 'Không tìm thấy CA bundle đã chỉ định.' }
        $awsOptions += @('--ca-bundle', $CaBundle)
    }
    $identity = Invoke-InventoryCli $aws (@('sts', 'get-caller-identity') + $awsOptions) | ConvertFrom-Json -AsHashtable
    if ($identity.Account -cne $backend.allowed_account_ids[0]) { throw 'AWS account không khớp backend shared; chưa truy vấn EC2.' }

    # Chỉ đọc outputs cần thiết; không refresh hoặc sửa state để lấy IP.
    $nodes = Invoke-InventoryCli $terraform @("-chdir=$sharedRoot", 'output', '-json', 'nodes') | ConvertFrom-Json -AsHashtable
    $network = Invoke-InventoryCli $terraform @("-chdir=$sharedRoot", 'output', '-json', 'network') | ConvertFrom-Json -AsHashtable
    $names = @('control-plane', 'worker-1', 'worker-2')
    if ($nodes.Count -ne 3) { throw 'Terraform state phải có đúng ba node.' }
    $ids = foreach ($name in $names) {
        if (-not $nodes.ContainsKey($name) -or $nodes[$name].instance_id -notmatch '^i-[0-9a-f]{17}$') {
            throw "Thiếu node/instance ID hợp lệ: $name."
        }
        $expectedRole = if ($name -ceq 'control-plane') { 'control-plane' } else { 'worker' }
        if ($nodes[$name].role -cne $expectedRole -or $nodes[$name].ssh_user -cne 'ubuntu') {
            throw "Role/user trong state không khớp baseline: $name."
        }
        $nodes[$name].instance_id
    }
    if (@($ids | Select-Object -Unique).Count -ne 3 -or $network.vpc_id -notmatch '^vpc-[0-9a-f]{17}$' -or
        $network.public_subnet_id -notmatch '^subnet-[0-9a-f]{17}$') { throw 'IDs hoặc network outputs không hợp lệ.' }

    # Không lọc bằng Name/tag: chỉ hỏi đúng các instance ID Terraform đang quản lý.
    $query = 'Reservations[].Instances[].{InstanceId:InstanceId,State:State.Name,PublicIp:PublicIpAddress,PrivateIp:PrivateIpAddress,VpcId:VpcId,SubnetId:SubnetId,KeyName:KeyName}'
    $liveNodes = @(Invoke-InventoryCli $aws (@('ec2', 'describe-instances', '--instance-ids') + $ids + @('--query', $query) + $awsOptions) | ConvertFrom-Json -AsHashtable)
    if ($liveNodes.Count -ne 3) { throw 'AWS chưa trả đúng ba máy; không sửa inventory.' }
    $rows = foreach ($name in $names) {
        $matched = @($liveNodes | Where-Object { $_.InstanceId -ceq $nodes[$name].instance_id })
        if ($matched.Count -ne 1) { throw "Không đối soát được đúng một EC2 cho $name." }
        $item = $matched[0]
        if ($item.State -cne 'running' -or $item.VpcId -cne $network.vpc_id -or
            $item.SubnetId -cne $network.public_subnet_id -or $item.KeyName -cne 'nt548-g5-k8s-2026' -or
            [string]::IsNullOrWhiteSpace($item.PublicIp) -or [string]::IsNullOrWhiteSpace($item.PrivateIp)) {
            throw "$name chưa running hoặc sai VPC/subnet/key pair/thiếu IP; giữ nguyên inventory."
        }
        [pscustomobject]@{ Node = $name; InstanceId = $item.InstanceId; PublicIp = $item.PublicIp; PrivateIp = $item.PrivateIp }
    }

    # Tùy chọn đọc fingerprint từ nguồn AWS đã xác thực, trước khi người dùng SSH.
    # Chỉ lấy ED25519 trong block host keys; không nhầm với fingerprint key đăng nhập.
    $fingerprints = @()
    if ($ShowHostFingerprints) {
        foreach ($row in $rows) {
            $console = Invoke-InventoryCli $aws (@('ec2', 'get-console-output', '--instance-id', $row.InstanceId, '--latest') + $awsOptions) | ConvertFrom-Json -AsHashtable
            if ($console.InstanceId -cne $row.InstanceId -or [string]::IsNullOrWhiteSpace($console.Output)) {
                throw "System log chưa có hoặc sai instance: $($row.Node); không tự chấp nhận SSH host key."
            }
            # AWS CLI đã decode console output. Chỉ đọc block hoàn chỉnh cuối cùng.
            $blocks = [regex]::Matches($console.Output, '(?s)-----BEGIN SSH HOST KEY FINGERPRINTS-----(.*?)-----END SSH HOST KEY FINGERPRINTS-----')
            if ($blocks.Count -eq 0) { throw "Chưa có host fingerprint block: $($row.Node)." }
            $keys = [regex]::Matches($blocks[$blocks.Count - 1].Groups[1].Value, '(SHA256:[A-Za-z0-9+/]{43})\s+[^\r\n]*\(ED25519\)')
            if ($keys.Count -ne 1) { throw "Cần đúng một ED25519 host fingerprint trong system log: $($row.Node)." }
            $fingerprints += [pscustomobject]@{
                Node = $row.Node; InstanceId = $row.InstanceId; Algorithm = 'ED25519'
                Fingerprint = $keys[0].Groups[1].Value; ConsoleTimestamp = $console.Timestamp
            }
        }
        if (@($fingerprints.Fingerprint | Select-Object -Unique).Count -ne 3) { throw 'Host fingerprints bị trùng giữa các EC2; dừng để đối soát image/host keys.' }
    }

    # WSL có PyYAML trong venv đã setup. Truyền dữ liệu qua stdin, không ghép thành lệnh shell.
    # Dùng dấu / để lớp chuyển lệnh của WSL không hiểu backslash Windows là escape.
    $wslHelper = (Invoke-InventoryCli $wsl @('-d', 'Ubuntu', '--exec', 'wslpath', '-a', $helper.Replace('\', '/'))).Trim()
    if (-not $wslHelper.StartsWith('/')) { throw 'Không chuyển được đường dẫn helper sang WSL.' }
    $linuxHome = (Invoke-InventoryCli $wsl @('-d', 'Ubuntu', '--exec', 'printenv', 'HOME')).Trim()
    if (-not $linuxHome.StartsWith('/') -or $linuxHome.Contains("`n")) { throw 'Không xác định được HOME của controller WSL.' }
    $controllerPython = "$linuxHome/.local/share/nt548/ansible-venv/bin/python"
    $payload = @{ nodes = @($rows) } | ConvertTo-Json -Depth 5 -Compress
    $global:LASTEXITCODE = 0
    # --exec truyền argv trực tiếp, tránh shell thứ hai mở rộng HOME hoặc $@ sai.
    $payload | & $wsl -d Ubuntu --exec $controllerPython $wslHelper
    if ($LASTEXITCODE -ne 0) { throw 'Không cập nhật được inventory; xem lỗi helper. Cần controller venv mặc định trong Ubuntu WSL.' }
    $rows | Format-Table -AutoSize | Out-Host
    if ($ShowHostFingerprints) {
        # Format-List giữ đầy đủ SHA256; không cắt chuỗi như cột bảng hẹp.
        $fingerprints | Format-List Node, InstanceId, Algorithm, Fingerprint, ConsoleTimestamp | Out-Host
        Write-Host '[INFO] Đối chiếu ED25519 fingerprint này khi SSH từ WSL; script không sửa known_hosts.'
    }
    Write-Host '[OK] Inventory dùng IP live, giữ các cấu hình khác. Chưa kiểm SSH hoặc Kubernetes.'
    exit 0
}
catch {
    Write-Error -Message $_.Exception.Message -ErrorAction Continue
    exit 1
}
finally {
    if ($null -eq $previousAwsProfile) { Remove-Item Env:AWS_PROFILE -ErrorAction SilentlyContinue }
    else { $env:AWS_PROFILE = $previousAwsProfile }
}
