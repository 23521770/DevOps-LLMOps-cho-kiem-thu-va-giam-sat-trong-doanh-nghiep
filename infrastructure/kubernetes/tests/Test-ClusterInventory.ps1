#requires -Version 7.2
# Kiểm collector bằng CLI giả; không dùng AWS/state/key thật hoặc gọi WSL thật.
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$shell = (Get-Process -Id $PID).Path
$temporaryRoot = Join-Path ([IO.Path]::GetTempPath()) ('nt548 inventory tests ' + [guid]::NewGuid().ToString('N'))
$entry = Join-Path $temporaryRoot 'infrastructure/kubernetes/ansible/scripts/Update-ClusterInventory.ps1'
$metadataPath = Join-Path $temporaryRoot 'infrastructure/terraform/enviroment/shared/.terraform/terraform.tfstate'
$null = New-Item -ItemType Directory -Path (Split-Path $entry), (Split-Path $metadataPath) -Force
Copy-Item -LiteralPath (Join-Path $PSScriptRoot '../ansible/scripts/Update-ClusterInventory.ps1') -Destination $entry
$fixturePath = Join-Path $temporaryRoot 'fixture.json'
$log = Join-Path $temporaryRoot 'calls.jsonl'
$wrapper = Join-Path $temporaryRoot 'run.ps1'

[IO.File]::WriteAllText($wrapper, @'
param($Entry, $Fixture, $Log)
$global:InventoryFixture = Get-Content -LiteralPath $Fixture -Raw | ConvertFrom-Json -AsHashtable
$global:InventoryLog = $Log
$global:InventoryTemp = $PSScriptRoot
function global:Get-Command {
    param($Name)
    if ($Name -notin @('aws', 'terraform', 'wsl.exe')) { throw "CLI ngoài fixture: $Name" }
    [pscustomobject]@{ Source = Join-Path $global:InventoryTemp ($Name + '.ps1') }
}
$env:AWS_PROFILE = 'original-profile'
$parameters = @{ AwsProfile = 'fixture-profile' }
if ($global:InventoryFixture.Case -like 'fingerprint-*') { $parameters.ShowHostFingerprints = $true }
& $Entry @parameters
$code = $LASTEXITCODE
if ($env:AWS_PROFILE -cne 'original-profile') { throw 'Không khôi phục AWS_PROFILE.' }
exit $code
'@)
$mock = @'
$f = $global:InventoryFixture
$tool = [IO.Path]::GetFileNameWithoutExtension($PSCommandPath)
[IO.File]::AppendAllText($global:InventoryLog, ((@{ tool = $tool; arguments = @($args); profile = $env:AWS_PROFILE } | ConvertTo-Json -Compress) + "`n"))
$global:LASTEXITCODE = 0
if ($tool -eq 'aws') {
    if ($f.Case -eq 'aws-error') { $global:LASTEXITCODE = 12; return }
    if ($args[0] -eq 'sts') {
        @{ Account = $(if ($f.Case -eq 'account') { '999900001111' } else { '111122223333' }) } | ConvertTo-Json -Compress
        return
    }
    if ($args[0] -eq 'ec2' -and $args[1] -eq 'get-console-output') {
        if ($f.Case -eq 'fingerprint-cli-error') { $global:LASTEXITCODE = 12; return }
        $id = $args[[array]::IndexOf($args, '--instance-id') + 1]
        $number = [Convert]::ToByte($id.Substring($id.Length - 1), 16)
        if ($f.Case -eq 'fingerprint-duplicate') { $number = 1 }
        $digest = [Convert]::ToBase64String([byte[]](@($number) * 32)).TrimEnd('=')
        $block = "-----BEGIN SSH HOST KEY FINGERPRINTS-----`n256 SHA256:$digest root@fixture (ED25519)`n-----END SSH HOST KEY FINGERPRINTS-----"
        if ($f.Case -eq 'fingerprint-missing') { $block = 'No fingerprint block yet' }
        if ($f.Case -eq 'fingerprint-ambiguous') { $block = $block.Replace('-----END', "256 SHA256:$digest root@other (ED25519)`n-----END") }
        @{ InstanceId = $id; Output = $block; Timestamp = '2026-01-01T00:00:00Z' } | ConvertTo-Json -Compress
        return
    }
    if ($args[0] -ne 'ec2' -or $args[1] -ne 'describe-instances') { throw 'AWS operation ngoài fixture.' }
    $items = foreach ($number in 1..3) {
        @{ InstanceId = ('i-' + $number.ToString('x17')); State = 'running'; PublicIp = "192.0.2.$($number + 10)"; PrivateIp = "10.50.0.$($number + 10)";
           VpcId = 'vpc-00000000000000001'; SubnetId = 'subnet-00000000000000001'; KeyName = 'nt548-g5-k8s-2026' }
    }
    switch ($f.Case) {
        'stopped' { $items[0].State = 'stopped' }
        'vpc' { $items[0].VpcId = 'vpc-00000000000000009' }
        'subnet' { $items[0].SubnetId = 'subnet-00000000000000009' }
        'key' { $items[0].KeyName = 'wrong-key' }
        'no-ip' { $items[0].PublicIp = $null }
        'missing-ec2' { $items = $items[0..1] }
        'duplicate-ec2' { $items[1].InstanceId = $items[0].InstanceId }
    }
    $items | ConvertTo-Json -Compress
    return
}
if ($tool -eq 'terraform') {
    if ($args[0] -notlike '-chdir=*' -or $args[1] -ne 'output' -or $args[2] -ne '-json') { throw 'Terraform operation ngoài read-only fixture.' }
    if ($f.Case -eq 'terraform-error') { $global:LASTEXITCODE = 2; return }
    if ($args[3] -eq 'network') {
        @{ vpc_id = 'vpc-00000000000000001'; public_subnet_id = 'subnet-00000000000000001' } | ConvertTo-Json -Compress
        return
    }
    $nodes = @{}
    $names = @('control-plane', 'worker-1', 'worker-2')
    for ($i = 0; $i -lt 3; $i++) { $nodes[$names[$i]] = @{ instance_id = ('i-' + ($i + 1).ToString('x17')); role = $(if ($i -eq 0) { 'control-plane' } else { 'worker' }); ssh_user = 'ubuntu' } }
    if ($f.Case -eq 'missing-node') { $nodes.Remove('worker-2') }
    if ($f.Case -eq 'duplicate-id') { $nodes['worker-1'].instance_id = $nodes['control-plane'].instance_id }
    if ($f.Case -eq 'wrong-role') { $nodes['worker-1'].role = 'control-plane' }
    $nodes | ConvertTo-Json -Depth 5 -Compress
    return
}
if ($tool -eq 'wsl.exe') {
    if ('wslpath' -in $args) {
        if ($args[-1].Contains('\')) { throw 'Đường dẫn Windows chưa chuẩn hóa cho WSL.' }
        '/tmp/repo with spaces/update_inventory.py'; return
    }
    if ('printenv' -in $args) { '/home/fixture user'; return }
    if ('--exec' -notin $args -or $args.Count -ne 5 -or $args[3] -cne '/home/fixture user/.local/share/nt548/ansible-venv/bin/python' -or
        $args[4] -cne '/tmp/repo with spaces/update_inventory.py') { throw 'Không truyền argv trực tiếp, nguyên vẹn sang WSL.' }
    $payload = (($input | ForEach-Object { $_.ToString() }) -join "`n") | ConvertFrom-Json -AsHashtable
    if ($payload.nodes.Count -ne 3 -or $payload.nodes[0].PublicIp -cne '192.0.2.11') { throw 'Sai payload IP live.' }
    if ($f.Case -eq 'writer-error') { $global:LASTEXITCODE = 1; return }
    '[UPDATED] fixture only'
    return
}
throw 'Tool ngoài fixture.'
'@
foreach ($toolName in @('aws', 'terraform', 'wsl.exe')) {
    [IO.File]::WriteAllText((Join-Path $temporaryRoot ($toolName + '.ps1')), $mock)
}

$passed = 0
try {
    foreach ($case in @('ok', 'account', 'aws-error', 'terraform-error', 'missing-node', 'duplicate-id', 'wrong-role', 'stopped', 'vpc', 'subnet', 'key', 'no-ip', 'missing-ec2', 'duplicate-ec2', 'writer-error', 'backend-key', 'fingerprint-ok', 'fingerprint-missing', 'fingerprint-ambiguous', 'fingerprint-duplicate', 'fingerprint-cli-error')) {
        $metadata = @{ backend = @{ type = 's3'; config = @{ key = $(if ($case -eq 'backend-key') { 'wrong/key' } else { 'nt548/shared/infrastructure.tfstate' }); allowed_account_ids = @('111122223333'); region = 'ap-southeast-1' } } }
        [IO.File]::WriteAllText($metadataPath, ($metadata | ConvertTo-Json -Depth 6))
        [IO.File]::WriteAllText($fixturePath, (@{ Case = $case } | ConvertTo-Json))
        [IO.File]::WriteAllText($log, '')
        $output = (& $shell -NoProfile -File $wrapper -Entry $entry -Fixture $fixturePath -Log $log 2>&1 | Out-String)
        $code = $LASTEXITCODE
        if (($case -in @('ok', 'fingerprint-ok') -and $code -ne 0) -or ($case -notin @('ok', 'fingerprint-ok') -and $code -eq 0)) { throw "Case $case trả exit $code ngoài mong đợi: $output" }
        $calls = @(Get-Content -LiteralPath $log | ForEach-Object { $_ | ConvertFrom-Json -AsHashtable })
        if (@($calls | Where-Object { $_.profile -cne 'fixture-profile' }).Count -ne 0) { throw 'Không truyền profile cho CLI.' }
        if ($case -notin @('ok', 'writer-error', 'fingerprint-ok') -and @($calls | Where-Object { $_.tool -ceq 'wsl.exe' }).Count -ne 0) { throw "Case $case đã tới writer trước khi đủ guard." }
        if ($case -eq 'fingerprint-ok' -and @($calls | Where-Object { $_.tool -ceq 'aws' -and $_.arguments[1] -ceq 'get-console-output' }).Count -ne 3) { throw 'Thiếu truy vấn fingerprint đúng ba máy.' }
        if ($case -eq 'account' -and @($calls | Where-Object { $_.tool -cne 'aws' -or $_.arguments[0] -cne 'sts' }).Count -ne 0) { throw 'Sai account vẫn gọi tiếp CLI.' }
        $passed++
        Write-Host "[PASS] $case"
    }
    Write-Host "[OK] $passed case collector mô phỏng đạt; không gọi AWS/WSL thật."
}
finally {
    # Chỉ xóa thư mục temp được tạo riêng cho suite này, không đụng workspace.
    $resolvedTemp = [IO.Path]::GetFullPath($temporaryRoot)
    $expectedParent = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd([IO.Path]::DirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
    if ($resolvedTemp.StartsWith($expectedParent, [StringComparison]::OrdinalIgnoreCase) -and [IO.Path]::GetFileName($resolvedTemp).StartsWith('nt548 inventory tests ')) {
        Remove-Item -LiteralPath $resolvedTemp -Recurse -Force
    }
}

# Case cuối cố ý cho CLI giả trả lỗi; suite đã kiểm đúng lỗi đó nên phải trả 0.
# Khi một assertion throw, luồng sẽ dừng trước dòng này.
exit 0
