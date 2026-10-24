#requires -Version 7.2
# Mỗi case gọi checker trong PowerShell con; mọi CLI/discovery đều là fixture.
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
if ($MyInvocation.InvocationName -eq '.') { throw 'Chạy bằng pwsh -NoProfile -File; không dot-source bộ test.' }
$entry = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../setup/Test-Toolchain.ps1')).ProviderPath
$legacyEntry = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../Test-Toolchain.ps1')).ProviderPath
$pinText = (Get-Content -LiteralPath (Join-Path $PSScriptRoot '../../infrastructure/terraform/.terraform-version') -Raw).Trim()
$pin = [version]$pinText
$shellPath = (Get-Process -Id $PID).Path
$testRoot = Join-Path ([IO.Path]::GetTempPath()) ('nt548 toolchain tests ' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $testRoot
$script:passed = 0
$script:failed = 0
$script:caseNumber = 0

function Assert-Result {
    param([bool]$Condition, [string]$Message)
    if (-not $Condition) { throw $Message }
}

# Command discovery chỉ trả về file giả, nên child không chạm binary/cấu hình thật.
$wrapper = Join-Path $testRoot 'Run-CheckerFixture.ps1'
[IO.File]::WriteAllText($wrapper, @'
param($Entry, $FixturePath, $Scope, $OutputFormat, $CallLog)
$global:ToolchainFixture = Get-Content -LiteralPath $FixturePath -Raw | ConvertFrom-Json -AsHashtable
$global:ToolchainCallLog = $CallLog
$global:ToolchainFakeDirectory = Split-Path -Parent $PSCommandPath
function global:Get-Command {
    [CmdletBinding()]
    param([string]$Name, $CommandType)
    if (-not $global:ToolchainFixture.ContainsKey($Name)) { throw "CLI ngoài fixture: $Name" }
    if ($global:ToolchainFixture[$Name].Missing) { return }
    [pscustomobject]@{ Source = Join-Path $global:ToolchainFakeDirectory ($Name + '.ps1') }
}
Set-Location -LiteralPath $global:ToolchainFakeDirectory
& $Entry -Scope $Scope -OutputFormat $OutputFormat
exit $LASTEXITCODE
'@)
$fakeCli = @'
$commandName = [IO.Path]::GetFileNameWithoutExtension($PSCommandPath)
$record = $commandName + ' ' + ($args -join ' ')
[IO.File]::AppendAllText($global:ToolchainCallLog, $record + [Environment]::NewLine)
$tool = $global:ToolchainFixture[$commandName]
if ($commandName -eq 'docker' -and $args[0] -eq 'compose') { $tool = $global:ToolchainFixture.compose }
$global:LASTEXITCODE = [int]$tool.Code
Write-Output $tool.Output
'@
foreach ($commandName in @('git', 'terraform', 'aws', 'python', 'docker', 'kubectl')) {
    [IO.File]::WriteAllText((Join-Path $testRoot ($commandName + '.ps1')), $fakeCli)
}

function Invoke-CheckerCase {
    param(
        [string]$Name, [string]$Scope = 'Bootstrap', [int]$ExpectedExit = 0,
        [scriptblock]$ChangeFixture = {}, [scriptblock]$Check = {},
        [string]$Format = 'Json', [switch]$InvalidPin, [switch]$CompatibilityEntry
    )
    $script:caseNumber++
    $fixturePath = Join-Path $testRoot "case-$script:caseNumber.json"
    $callLog = Join-Path $testRoot "calls-$script:caseNumber.txt"
    $fixture = @{
        git = @{ Output = 'git version 2.50.0.windows.1'; Code = 0; Missing = $false }
        terraform = @{ Output = (@{ terraform_version = $pinText } | ConvertTo-Json -Compress); Code = 0; Missing = $false }
        aws = @{ Output = 'aws-cli/2.38.1 Python/3.13.0 Windows/11'; Code = 0; Missing = $false }
        python = @{ Output = 'Python 3.14.4'; Code = 0; Missing = $false }
        docker = @{ Output = 'Docker version 28.5.0, build fixture'; Code = 0; Missing = $false }
        compose = @{ Output = 'v2.40.0'; Code = 0 }
        kubectl = @{ Output = '{"clientVersion":{"gitVersion":"v1.34.1"}}'; Code = 0; Missing = $false }
    }
    try {
        & $ChangeFixture $fixture
        [IO.File]::WriteAllText($fixturePath, ($fixture | ConvertTo-Json -Depth 6))
        $caseEntry = if ($CompatibilityEntry) { $legacyEntry } else { $entry }
        if ($InvalidPin) {
            $caseRoot = Join-Path $testRoot 'invalid pin repo'
            $null = New-Item -ItemType Directory -Path (Join-Path $caseRoot 'scripts/setup') -Force
            $null = New-Item -ItemType Directory -Path (Join-Path $caseRoot 'infrastructure/terraform') -Force
            $caseEntry = Join-Path $caseRoot 'scripts/setup/Test-Toolchain.ps1'
            [IO.File]::Copy($entry, $caseEntry, $false)
            [IO.File]::WriteAllText((Join-Path $caseRoot 'infrastructure/terraform/.terraform-version'), 'not-a-version')
        }
        $output = (& $shellPath -NoLogo -NoProfile -File $wrapper -Entry $caseEntry -FixturePath $fixturePath -Scope $Scope -OutputFormat $Format -CallLog $callLog 2>&1 | Out-String).Trim()
        $code = $LASTEXITCODE
        Assert-Result ($code -eq $ExpectedExit) "Exit $code, cần $ExpectedExit. Output: $output"
        $report = $null
        if ($Format -eq 'Json') {
            $report = $output | ConvertFrom-Json -ErrorAction Stop
            Assert-Result ($report.passed -eq ($ExpectedExit -eq 0)) 'JSON passed không khớp exit code.'
            Assert-Result ($report.schema_version -eq 1) 'Schema JSON không đúng.'
        }
        $calls = @(if (Test-Path -LiteralPath $callLog) { Get-Content -LiteralPath $callLog })
        # Bắt cả lỗi vô tình thêm lệnh gọi AWS/API/daemon vào checker.
        $allowed = @('git --version', 'terraform version -json', 'aws --version', 'python --version',
            'docker --version', 'docker compose version --short', 'kubectl version --client=true --output=json')
        foreach ($call in $calls) { Assert-Result ($call -in $allowed) "Lệnh ngoài phạm vi version local: $call" }
        & $Check $report $calls $output
        $script:passed++
        Write-Host "[PASS] $Name"
    }
    catch {
        $script:failed++
        Write-Host "[FAIL] $Name`: $($_.Exception.Message)"
    }
}

Invoke-CheckerCase 'Bootstrap đạt; chạy từ ngoài repo và đường dẫn có khoảng trắng' -Check {
    param($report, $calls)
    Assert-Result ($report.checks.Count -eq 4 -and $calls.Count -eq 3) 'Sai phạm vi bootstrap.'
}
Invoke-CheckerCase 'Thiếu Git vẫn thu thập kết quả tool còn lại' -ExpectedExit 1 -ChangeFixture {
    param($fixture) $fixture.git.Missing = $true
} -Check { param($report) Assert-Result ($report.checks.Count -eq 4) 'Dừng sớm khi thiếu một tool.' }
Invoke-CheckerCase 'AWS CLI v1 bị từ chối' -ExpectedExit 1 -ChangeFixture {
    param($fixture) $fixture.aws.Output = 'aws-cli/1.42.0 Python/3.10.0'
}
Invoke-CheckerCase 'Terraform khác minor bị từ chối' -ExpectedExit 1 -ChangeFixture {
    param($fixture) $fixture.terraform.Output = (@{ terraform_version = "$($pin.Major).$($pin.Minor + 1).0" } | ConvertTo-Json -Compress)
}
Invoke-CheckerCase 'Terraform khác patch cùng minor trả WARN và exit 0' -ChangeFixture {
    param($fixture) $fixture.terraform.Output = (@{ terraform_version = "$($pin.Major).$($pin.Minor).$($pin.Build + 1)" } | ConvertTo-Json -Compress)
} -Check { param($report) Assert-Result (($report.checks | Where-Object Tool -eq 'Terraform').Status -eq 'WARN') 'Thiếu WARN.' }
Invoke-CheckerCase 'CLI exit lỗi dù output giống version hợp lệ' -ExpectedExit 1 -ChangeFixture {
    param($fixture) $fixture.aws.Code = 7
}
Invoke-CheckerCase 'Terraform JSON lỗi không thành PASS' -ExpectedExit 1 -ChangeFixture {
    param($fixture) $fixture.terraform.Output = 'not-json'
}
Invoke-CheckerCase 'Python cũ hơn baseline bị từ chối' -Scope Python -ExpectedExit 1 -ChangeFixture {
    param($fixture) $fixture.python.Output = 'Python 3.10.15'
}
Invoke-CheckerCase 'Python scope không gọi AWS hoặc Terraform' -Scope Python -Check {
    param($report, $calls) Assert-Result ($calls.Count -eq 2 -and 'python --version' -in $calls) 'Sai phạm vi Python.'
}
Invoke-CheckerCase 'Thiếu Compose plugin trả lỗi' -Scope Containers -ExpectedExit 1 -ChangeFixture {
    param($fixture) $fixture.compose.Code = 1; $fixture.compose.Output = 'unknown command compose'
}
Invoke-CheckerCase 'Kubernetes chỉ kiểm client' -Scope Kubernetes -Check {
    param($report, $calls) Assert-Result ($calls.Count -eq 2 -and 'kubectl version --client=true --output=json' -in $calls) 'Sai phạm vi kubectl.'
}
Invoke-CheckerCase 'All gom đủ tool và không gọi version trùng' -Scope All -Check {
    param($report, $calls) Assert-Result ($report.checks.Count -eq 8 -and $calls.Count -eq 7) 'Sai tập công cụ All.'
}
Invoke-CheckerCase 'Output bảng dùng cho người đọc' -Format Table -Check {
    param($report, $calls, $output) Assert-Result ($output -match 'PowerShell' -and $output -match 'Terraform') 'Thiếu bảng kết quả.'
}
Invoke-CheckerCase 'Pin không hợp lệ trả JSON lỗi và exit 1' -ExpectedExit 1 -InvalidPin -Check {
    param($report, $calls) Assert-Result ($report.error -and $calls.Count -eq 0) 'Lỗi cấu hình chưa được chặn.'
}

Invoke-CheckerCase 'Đường dẫn cũ giữ JSON và cùng tập lệnh version' -CompatibilityEntry -Check {
    param($report, $calls)
    Assert-Result ($report.checks.Count -eq 4 -and $calls.Count -eq 3) 'Shim làm đổi contract checker.'
}
Invoke-CheckerCase 'Đường dẫn cũ giữ scope và exit code lỗi' -CompatibilityEntry -Scope Kubernetes -ExpectedExit 1 -ChangeFixture {
    param($fixture) $fixture.kubectl.Code = 7
}

Write-Host "Kết quả: $script:passed passed, $script:failed failed. Fixtures mô phỏng: $testRoot"
if ($script:failed -gt 0) { exit 1 }
exit 0
