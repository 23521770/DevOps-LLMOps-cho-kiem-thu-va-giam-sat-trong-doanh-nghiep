#requires -Version 7.2
# Chạy CLI giả trong PowerShell con; không AWS, Terraform thật hoặc key thật.
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$entryDirectory = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../scripts')).ProviderPath
$shellPath = (Get-Process -Id $PID).Path
$testRoot = Join-Path ([IO.Path]::GetTempPath()) ('nt548 shared automation tests ' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $testRoot
$script:passed = 0
$script:failed = 0
$script:caseNumber = 0

function Assert-Result {
    param([bool]$Condition, [string]$Message)
    if (-not $Condition) { throw $Message }
}

$wrapper = Join-Path $testRoot 'Run-Fixture.ps1'
[IO.File]::WriteAllText($wrapper, @'
param($Entry, $FixturePath, $ParametersPath, $CallLog)
$ErrorActionPreference = 'Stop'
$global:SharedFixture = Get-Content -LiteralPath $FixturePath -Raw | ConvertFrom-Json -AsHashtable
$global:SharedCallLog = $CallLog
$global:SharedFakeDirectory = $PSScriptRoot
function global:Get-Command {
    param([string]$Name)
    if ($Name -notin @('terraform', 'ssh-keygen')) { throw "CLI ngoài fixture: $Name" }
    [pscustomobject]@{ Source = Join-Path $global:SharedFakeDirectory ($Name + '.ps1') }
}
$parameters = Get-Content -LiteralPath $ParametersPath -Raw | ConvertFrom-Json -AsHashtable
$env:AWS_PROFILE = 'original-profile'
if ($global:SharedFixture.ContainsKey('Environment')) {
    foreach ($item in $global:SharedFixture.Environment.GetEnumerator()) { Set-Item -LiteralPath "Env:$($item.Key)" -Value $item.Value }
}
Set-Location -LiteralPath $global:SharedFakeDirectory
try {
    & $Entry @parameters
    $code = $LASTEXITCODE
}
catch {
    Write-Error -Message $_.Exception.Message -ErrorAction Continue
    exit 1
}
if ($env:AWS_PROFILE -cne 'original-profile') { throw 'Không khôi phục AWS_PROFILE.' }
exit $code
'@)

[IO.File]::WriteAllText((Join-Path $testRoot 'terraform.ps1'), @'
$f = $global:SharedFixture
[IO.File]::AppendAllText($global:SharedCallLog, ((@{ tool = 'terraform'; arguments = @($args); profile = $env:AWS_PROFILE } | ConvertTo-Json -Compress) + "`n"))
if ($args[0] -notlike '-chdir=*') { throw 'Thiếu -chdir hoặc đường dẫn bị tách.' }
$root = $args[0].Substring(7)
$command = $args[1]
$global:LASTEXITCODE = if ($f.ContainsKey($command + 'Code')) { [int]$f[$command + 'Code'] } else { 0 }
if ($global:LASTEXITCODE -notin @(0, 2)) { Write-Output 'Lỗi CLI mô phỏng'; return }
switch ($command) {
    'init' {
        $null = New-Item -ItemType Directory -Path (Join-Path $root '.terraform') -Force
        $key = if ($f.ContainsKey('BackendKey')) { $f.BackendKey } else { 'nt548/shared/infrastructure.tfstate' }
        $metadata = @{ backend = @{ type = 's3'; config = @{ key = $key; encrypt = $true; use_lockfile = $true; allowed_account_ids = @('111122223333') } } }
        [IO.File]::WriteAllText((Join-Path $root '.terraform/terraform.tfstate'), ($metadata | ConvertTo-Json -Depth 8))
    }
    'plan' {
        foreach ($argument in $args) {
            if ($argument -like '-out=*') { [IO.File]::WriteAllText((Join-Path $root $argument.Substring(5)), 'SAVED_PLAN_FIXTURE') }
        }
    }
    'show' {
        if ($f.ContainsKey('InvalidJson') -and $f.InvalidJson) { Write-Output 'NOT_JSON'; return }
        $actions = if ($f.ContainsKey('Actions')) { @($f.Actions) } else { @('create') }
        @{ format_version = '1.2'; planned_values = @{}; resource_changes = @(@{
            address = 'module.compute.aws_instance.nodes["control-plane"]'; change = @{ actions = $actions }
        }) } | ConvertTo-Json -Depth 10 -Compress
    }
    'output' { Write-Output 'NODE_OUTPUT_FIXTURE' }
}
'@)

[IO.File]::WriteAllText((Join-Path $testRoot 'ssh-keygen.ps1'), @'
[IO.File]::AppendAllText($global:SharedCallLog, ((@{ tool = 'ssh-keygen'; arguments = @($args) } | ConvertTo-Json -Compress) + "`n"))
$f = $global:SharedFixture
$global:LASTEXITCODE = if ($f.ContainsKey('KeygenCode')) { [int]$f.KeygenCode } else { 0 }
if ($global:LASTEXITCODE -ne 0) { return }
$index = [array]::IndexOf($args, '-f')
if ($index -lt 0) { throw 'Thiếu -f.' }
$target = $args[$index + 1]
[IO.File]::WriteAllText($target, 'NOT_A_REAL_PRIVATE_KEY')
[IO.File]::WriteAllText("$target.pub", 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA fixture')
'@)

function Invoke-Fixture {
    param([string]$Entry, [hashtable]$Fixture, [hashtable]$Parameters, [string]$Directory)
    $fixturePath = Join-Path $Directory 'fixture.json'
    $parametersPath = Join-Path $Directory 'parameters.json'
    $callLog = Join-Path $Directory ('calls-' + [guid]::NewGuid().ToString('N') + '.jsonl')
    [IO.File]::WriteAllText($fixturePath, ($Fixture | ConvertTo-Json -Depth 12))
    [IO.File]::WriteAllText($parametersPath, ($Parameters | ConvertTo-Json -Depth 6))
    $output = (& $shellPath -NoLogo -NoProfile -File $wrapper -Entry $Entry -FixturePath $fixturePath -ParametersPath $parametersPath -CallLog $callLog 2>&1 | Out-String)
    $code = $LASTEXITCODE
    $calls = @(if (Test-Path -LiteralPath $callLog) { Get-Content -LiteralPath $callLog | ForEach-Object { $_ | ConvertFrom-Json -AsHashtable } })
    return @{ Code = $code; Output = $output; Calls = $calls }
}

function New-CaseRoot {
    $script:caseNumber++
    $directory = Join-Path $testRoot "case $script:caseNumber"
    $root = Join-Path $directory 'terraform/enviroment/shared'
    $null = New-Item -ItemType Directory -Path $root -Force
    foreach ($name in @('main.tf', 'versions.tf', 'variables.tf', 'providers.tf', 'outputs.tf', 'backend.tf', 'backend.hcl', 'terraform.tfvars')) {
        [IO.File]::WriteAllText((Join-Path $root $name), '# FIXTURE ONLY')
    }
    return @{ Directory = $directory; Root = $root }
}

function Test-Case {
    param([string]$Name, [scriptblock]$Body)
    try { & $Body; $script:passed++; Write-Host "[PASS] $Name" }
    catch { $script:failed++; Write-Host "[FAIL] $Name`: $($_.Exception.Message)" }
}

$infraEntry = Join-Path $entryDirectory 'Invoke-SharedInfrastructure.ps1'
$keyEntry = Join-Path $entryDirectory 'New-AdminSshKey.ps1'

Test-Case 'Plan exit 2 thành công, path có khoảng trắng, không tự apply' {
    $c = New-CaseRoot
    $r = Invoke-Fixture $infraEntry @{ planCode = 2 } @{ Action = 'Plan'; RootPath = $c.Root; Profile = 'lab-profile' } $c.Directory
    Assert-Result ($r.Code -eq 0) $r.Output
    Assert-Result (@($r.Calls | Where-Object { $_.arguments[1] -eq 'apply' }).Count -eq 0) 'Plan đã tự apply.'
    Assert-Result (@($r.Calls | Where-Object { $_.profile -ne 'lab-profile' }).Count -eq 0) 'Sai profile khi gọi CLI.'
    $receipt = Get-Content (Join-Path $c.Root 'shared.tfplan.receipt.json') -Raw | ConvertFrom-Json
    Assert-Result ($receipt.status -eq 'ready') 'Chưa có receipt ready.'
}
Test-Case 'Plan exit 0 vẫn lưu kế hoạch hợp lệ' {
    $c = New-CaseRoot
    $r = Invoke-Fixture $infraEntry @{ planCode = 0; Actions = @('no-op') } @{ RootPath = $c.Root } $c.Directory
    Assert-Result ($r.Code -eq 0) $r.Output
}
foreach ($failure in @('init', 'validate', 'plan', 'show')) {
    Test-Case "$failure lỗi thì dừng, không có receipt ready" {
        $c = New-CaseRoot
        $fixture = @{ ($failure + 'Code') = 1 }
        $r = Invoke-Fixture $infraEntry $fixture @{ Action = 'Plan'; RootPath = $c.Root } $c.Directory
        Assert-Result ($r.Code -eq 1) $r.Output
        $receipt = Get-Content (Join-Path $c.Root 'shared.tfplan.receipt.json') -Raw | ConvertFrom-Json
        Assert-Result ($receipt.status -ne 'ready') 'Plan lỗi vẫn ready.'
    }
}
Test-Case 'Sai state key bootstrap bị chặn trước plan' {
    $c = New-CaseRoot
    $r = Invoke-Fixture $infraEntry @{ BackendKey = 'nt548/bootstrap/terraform.tfstate' } @{ Action = 'Plan'; RootPath = $c.Root } $c.Directory
    Assert-Result ($r.Code -eq 1) $r.Output
    Assert-Result (@($r.Calls | Where-Object { $_.arguments[1] -eq 'plan' }).Count -eq 0) 'Vẫn gọi plan sai backend.'
}
Test-Case 'Workspace khác default bị chặn' {
    $c = New-CaseRoot
    $r = Invoke-Fixture $infraEntry @{ Environment = @{ TF_WORKSPACE = 'production' } } @{ Action = 'Plan'; RootPath = $c.Root } $c.Directory
    Assert-Result ($r.Code -eq 1 -and $r.Calls.Count -eq 0) $r.Output
}
Test-Case 'TF_CLI_ARGS không được lén đổi tham số' {
    $c = New-CaseRoot
    $r = Invoke-Fixture $infraEntry @{ Environment = @{ TF_CLI_ARGS_plan = '-destroy' } } @{ Action = 'Plan'; RootPath = $c.Root } $c.Directory
    Assert-Result ($r.Code -eq 1 -and $r.Calls.Count -eq 0) $r.Output
}
Test-Case 'Tên plan không được thoát ra ngoài root' {
    $c = New-CaseRoot
    $r = Invoke-Fixture $infraEntry @{} @{ Action = 'Plan'; RootPath = $c.Root; PlanName = '../other.tfplan' } $c.Directory
    Assert-Result ($r.Code -ne 0 -and $r.Calls.Count -eq 0) $r.Output
}
foreach ($actions in @(@('delete'), @('delete', 'create'))) {
    Test-Case ('Chặn plan có ' + ($actions -join ',')) {
        $c = New-CaseRoot
        $r = Invoke-Fixture $infraEntry @{ Actions = $actions } @{ Action = 'Plan'; RootPath = $c.Root } $c.Directory
        Assert-Result ($r.Code -eq 1) $r.Output
    }
}
Test-Case 'JSON plan hỏng bị chặn' {
    $c = New-CaseRoot
    $r = Invoke-Fixture $infraEntry @{ InvalidJson = $true } @{ Action = 'Plan'; RootPath = $c.Root } $c.Directory
    Assert-Result ($r.Code -eq 1) $r.Output
}
Test-Case 'Apply đúng saved plan; không chạy lại plan hoặc init' {
    $c = New-CaseRoot
    $p = Invoke-Fixture $infraEntry @{ planCode = 2 } @{ Action = 'Plan'; RootPath = $c.Root } $c.Directory
    Assert-Result ($p.Code -eq 0) $p.Output
    $r = Invoke-Fixture $infraEntry @{} @{ Action = 'Apply'; RootPath = $c.Root } $c.Directory
    Assert-Result ($r.Code -eq 0) $r.Output
    Assert-Result (@($r.Calls | Where-Object { $_.arguments[1] -eq 'apply' }).Count -eq 1) 'Không có đúng một apply.'
    Assert-Result (@($r.Calls | Where-Object { $_.arguments[1] -in @('init', 'plan') }).Count -eq 0) 'Apply tự init/plan.'
    $again = Invoke-Fixture $infraEntry @{} @{ Action = 'Apply'; RootPath = $c.Root } $c.Directory
    Assert-Result ($again.Code -eq 1) 'Đã apply xong vẫn được chạy lại saved plan.'
}
foreach ($change in @('plan', 'code', 'inputs', 'receipt', 'failed-plan')) {
    Test-Case "Apply chặn $change thay đổi hoặc thiếu" {
        $c = New-CaseRoot
        $p = Invoke-Fixture $infraEntry @{} @{ Action = 'Plan'; RootPath = $c.Root } $c.Directory
        Assert-Result ($p.Code -eq 0) $p.Output
        switch ($change) {
            'plan' { [IO.File]::AppendAllText((Join-Path $c.Root 'shared.tfplan'), 'CHANGED') }
            'code' { [IO.File]::AppendAllText((Join-Path $c.Root 'main.tf'), 'CHANGED') }
            'inputs' { [IO.File]::AppendAllText((Join-Path $c.Root 'terraform.tfvars'), 'CHANGED') }
            'receipt' { [IO.File]::WriteAllText((Join-Path $c.Root 'shared.tfplan.receipt.json'), '{"status":"planning"}') }
            'failed-plan' {
                $failed = Invoke-Fixture $infraEntry @{ planCode = 1 } @{ Action = 'Plan'; RootPath = $c.Root } $c.Directory
                Assert-Result ($failed.Code -eq 1) 'Plan mới đáng ra phải lỗi.'
            }
        }
        $r = Invoke-Fixture $infraEntry @{} @{ Action = 'Apply'; RootPath = $c.Root } $c.Directory
        Assert-Result ($r.Code -eq 1) $r.Output
        Assert-Result (@($r.Calls | Where-Object { $_.arguments[1] -eq 'apply' }).Count -eq 0) 'Vẫn apply plan không hợp lệ.'
    }
}
Test-Case 'Apply lỗi giữ trạng thái applying, bắt buộc plan lại' {
    $c = New-CaseRoot
    $p = Invoke-Fixture $infraEntry @{} @{ Action = 'Plan'; RootPath = $c.Root } $c.Directory
    Assert-Result ($p.Code -eq 0) $p.Output
    $r = Invoke-Fixture $infraEntry @{ applyCode = 1 } @{ Action = 'Apply'; RootPath = $c.Root } $c.Directory
    Assert-Result ($r.Code -eq 1) $r.Output
    $receipt = Get-Content (Join-Path $c.Root 'shared.tfplan.receipt.json') -Raw | ConvertFrom-Json
    Assert-Result ($receipt.status -eq 'applying') 'Apply lỗi vẫn cho receipt ready.'
}
foreach ($code in @(0, 2)) {
    Test-Case "Verify plan exit $code" {
        $c = New-CaseRoot
        $r = Invoke-Fixture $infraEntry @{ planCode = $code } @{ Action = 'Verify'; RootPath = $c.Root } $c.Directory
        Assert-Result ($r.Code -eq $(if ($code -eq 0) { 0 } else { 1 })) $r.Output
        Assert-Result (-not (Test-Path (Join-Path $c.Root 'shared.tfplan'))) 'Verify ghi đè saved plan.'
    }
}
foreach ($mode in @('new', 'existing', 'private-only', 'public-only', 'invalid-public', 'what-if', 'cli-error')) {
    Test-Case "SSH key: $mode" {
        $c = New-CaseRoot
        $target = Join-Path $c.Directory 'keys/admin-key'
        $null = New-Item -ItemType Directory -Path (Split-Path -Parent $target)
        $validPublic = 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA fixture'
        if ($mode -in @('existing', 'private-only', 'invalid-public')) { [IO.File]::WriteAllText($target, 'NOT_A_REAL_PRIVATE_KEY') }
        if ($mode -in @('existing', 'public-only', 'invalid-public')) {
            [IO.File]::WriteAllText("$target.pub", $(if ($mode -eq 'invalid-public') { 'NOT_PUBLIC_KEY' } else { $validPublic }))
        }
        $parameters = @{ KeyPath = $target }
        if ($mode -eq 'what-if') { $parameters.WhatIf = $true }
        $fixture = if ($mode -eq 'cli-error') { @{ KeygenCode = 1 } } else { @{} }
        $r = Invoke-Fixture $keyEntry $fixture $parameters $c.Directory
        $expected = if ($mode -in @('new', 'existing', 'what-if')) { 0 } else { 1 }
        Assert-Result ($r.Code -eq $expected) $r.Output
        if ($mode -in @('existing', 'private-only', 'public-only', 'invalid-public', 'what-if')) {
            Assert-Result ($r.Calls.Count -eq 0) 'Đáng ra không gọi keygen.'
        }
        if ($mode -eq 'what-if') { Assert-Result (-not (Test-Path $target)) 'WhatIf vẫn tạo key.' }
        if ($mode -eq 'existing') { Assert-Result ([IO.File]::ReadAllText($target) -ceq 'NOT_A_REAL_PRIVATE_KEY') 'Ghi đè fixture private key.' }
        if ($mode -eq 'new') { Assert-Result ((Test-Path $target) -and (Test-Path "$target.pub")) 'Thiếu file key sau create.' }
    }
}
Test-Case 'Không cho đặt private key trong repo' {
    $c = New-CaseRoot
    $target = Join-Path $entryDirectory 'must-not-be-created'
    $r = Invoke-Fixture $keyEntry @{} @{ KeyPath = $target } $c.Directory
    Assert-Result ($r.Code -eq 1 -and $r.Calls.Count -eq 0 -and -not (Test-Path $target)) $r.Output
}

Write-Host "Kết quả: $script:passed đạt, $script:failed lỗi. Fixtures: $testRoot"
if ($script:failed -gt 0) { exit 1 }
exit 0
