#requires -Version 7.2
# Kiểm routing bằng script giả trong thư mục temp; không gọi cloud, Terraform hoặc tạo key thật.
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$entry = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../ops.ps1')).ProviderPath
$testRoot = Join-Path ([IO.Path]::GetTempPath()) ('nt548 ops tests ' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $testRoot
$fixtureEntry = Join-Path $testRoot 'ops.ps1'
Copy-Item -LiteralPath $entry -Destination $fixtureEntry
$shell = (Get-Process -Id $PID).Path
$callLog = Join-Path $testRoot 'calls.jsonl'
$fixturePath = Join-Path $testRoot 'fixture.json'
$previousLog = $env:NT548_OPS_TEST_LOG
$previousFixture = $env:NT548_OPS_TEST_FIXTURE
$env:NT548_OPS_TEST_LOG = $callLog
$env:NT548_OPS_TEST_FIXTURE = $fixturePath
$script:passed = 0
$script:failed = 0

$fakeChild = @'
param($Action, $Scope, $OutputFormat, $PlanName, [Alias('Profile')]$AwsProfile, $Region, $KeyPath, $AnalyzerPath, [switch]$RotateAdminCidr, [switch]$EnableEcrPush, [switch]$UseWslTerraform, [switch]$WhatIf)
$name = [IO.Path]::GetFileName($PSCommandPath)
$record = @{ entry = $name; parameters = $PSBoundParameters }
[IO.File]::AppendAllText($env:NT548_OPS_TEST_LOG, ($record | ConvertTo-Json -Depth 5 -Compress) + [Environment]::NewLine)
$fixture = Get-Content -LiteralPath $env:NT548_OPS_TEST_FIXTURE -Raw | ConvertFrom-Json -AsHashtable
if ($OutputFormat -eq 'Json') { '{"passed":true,"fixture":true}' }
if ($fixture.ContainsKey($name)) { exit ([int]$fixture[$name]) }
exit 0
'@
$paths = @(
    'scripts/setup/Test-Toolchain.ps1',
    'scripts/quality/Test-PowerShell.ps1',
    'infrastructure/terraform/bootstrap/scripts/Invoke-StateBootstrap.ps1',
    'infrastructure/terraform/enviroment/shared/scripts/Invoke-SharedInfrastructure.ps1',
    'infrastructure/terraform/enviroment/ci/scripts/Invoke-CiInfrastructure.ps1',
    'infrastructure/terraform/enviroment/ci/scripts/Set-CiAgentPower.ps1',
    'infrastructure/terraform/enviroment/shared/scripts/New-AdminSshKey.ps1',
    'scripts/tests/Test-ToolchainScript.ps1',
    'infrastructure/terraform/bootstrap/tests/Test-StateBootstrapScripts.ps1',
    'infrastructure/terraform/enviroment/shared/tests/Test-SharedInfrastructureScripts.ps1',
    'infrastructure/terraform/enviroment/ci/tests/Test-CiInfrastructure.ps1',
    'infrastructure/terraform/enviroment/ci/tests/Test-CiPower.ps1',
    'scripts/tests/Test-OpsEntrypoint.ps1'
)
foreach ($path in $paths) {
    $destination = Join-Path $testRoot $path
    $null = New-Item -ItemType Directory -Path (Split-Path -Parent $destination) -Force
    [IO.File]::WriteAllText($destination, $fakeChild)
}

function Assert-Result {
    param([bool]$Condition, [string]$Message)
    if (-not $Condition) { throw $Message }
}

function Invoke-Case {
    param(
        [string]$Name, [string[]]$Arguments = @(), [int]$ExpectedExit = 0,
        [string[]]$ExpectedEntries = @(), [hashtable]$Fixture = @{}, [scriptblock]$Check = {}
    )
    try {
        [IO.File]::WriteAllText($callLog, '')
        [IO.File]::WriteAllText($fixturePath, ($Fixture | ConvertTo-Json))
        # Thư mục chạy khác repo; đường dẫn fixture có khoảng trắng.
        Push-Location -LiteralPath $testRoot
        try {
            $output = (& $shell -NoProfile -File $fixtureEntry @Arguments 2>&1 | Out-String)
            $code = $LASTEXITCODE
        }
        finally { Pop-Location }
        Assert-Result ($code -eq $ExpectedExit) "Exit $code, mong đợi $ExpectedExit. $output"
        $calls = @(Get-Content -LiteralPath $callLog | ForEach-Object { $_ | ConvertFrom-Json -AsHashtable })
        $names = @($calls | ForEach-Object { $_.entry })
        Assert-Result (($names -join '|') -ceq ($ExpectedEntries -join '|')) "Routing sai: $($names -join ', ')"
        & $Check $calls $output
        $script:passed++
        Write-Host "[PASS] $Name"
    }
    catch { $script:failed++; Write-Host "[FAIL] $Name — $($_.Exception.Message)" }
}

try {
    Invoke-Case 'Không có tham số chỉ hiện help'
    Invoke-Case 'help không gọi script domain' @('help')
    Invoke-Case '-Help không gọi Apply' @('infra', 'apply', '-Help')
    foreach ($taskName in @('state', 'infra', 'ci', 'key', 'test', 'lint')) {
        Invoke-Case "$taskName thiếu action chỉ hiện help" @($taskName)
    }
    Invoke-Case 'check chuyển scope/JSON và giữ stdout sạch' @('check', '-Scope', 'Python', '-OutputFormat', 'Json') -ExpectedEntries @('Test-Toolchain.ps1') -Check {
        param($calls, $output)
        Assert-Result ($calls[0].parameters.Scope -eq 'Python') 'Mất Scope.'
        Assert-Result (($output | ConvertFrom-Json).fixture -eq $true) 'Stdout không còn JSON thuần.'
    }
    Invoke-Case 'check không tự thêm scope hoặc action' @('check') -ExpectedEntries @('Test-Toolchain.ps1') -Check {
        param($calls, $output)
        Assert-Result ($calls[0].parameters.Count -eq 0) 'Thay đổi mặc định checker.'
    }
    foreach ($action in @('prepare', 'connect', 'verify', 'migrate', 'create')) {
        Invoke-Case "state $action giữ action/profile và chỉ một lời gọi" @('state', $action, '-Profile', 'fixture profile') -ExpectedEntries @('Invoke-StateBootstrap.ps1') -Check {
            param($calls, $output)
            Assert-Result ($calls[0].parameters.Action -ieq $action) 'Sai action bootstrap.'
            Assert-Result ($calls[0].parameters.AwsProfile -eq 'fixture profile') 'Mất profile hoặc tách chuỗi có khoảng trắng.'
        }
    }
    foreach ($action in @('init', 'validate', 'verify', 'status', 'outputs')) {
        Invoke-Case "infra $action gọi đúng action" @('infra', $action) -ExpectedEntries @('Invoke-SharedInfrastructure.ps1') -Check {
            param($calls, $output)
            Assert-Result ($calls[0].parameters.Action -ieq $action) 'Sai action shared.'
        }
    }
    foreach ($action in @('plan', 'apply')) {
        Invoke-Case "infra $action giữ PlanName/Profile/Region, không ghép thêm bước" @('infra', $action, '-PlanName', 'review.tfplan', '-Profile', 'fixture profile', '-Region', 'ap-southeast-1') -ExpectedEntries @('Invoke-SharedInfrastructure.ps1') -Check {
            param($calls, $output)
            Assert-Result ($calls[0].parameters.Action -ieq $action) 'Sai action.'
            Assert-Result ($calls[0].parameters.PlanName -eq 'review.tfplan') 'Mất tên saved plan.'
            Assert-Result ($calls[0].parameters.Region -eq 'ap-southeast-1') 'Mất region.'
            Assert-Result ($calls[0].parameters.AwsProfile -eq 'fixture profile') 'Mất profile.'
        }
    }
    Invoke-Case 'Apply thiếu PlanName bị chặn trước khi gọi domain' @('infra', 'apply') -ExpectedExit 1
    foreach ($action in @('plan', 'apply')) {
        Invoke-Case "infra $action chuyển cờ xoay CIDR, chỉ gọi đúng một domain" @('infra', $action, '-PlanName', 'admin-ip.tfplan', '-RotateAdminCidr') -ExpectedEntries @('Invoke-SharedInfrastructure.ps1') -Check {
            param($calls, $output)
            Assert-Result ($calls[0].parameters.RotateAdminCidr.IsPresent) 'Mất cờ xoay CIDR.'
            Assert-Result ($calls[0].parameters.PlanName -ceq 'admin-ip.tfplan') 'Mất saved plan.'
        }
    }
    Invoke-Case 'Cờ xoay CIDR không dùng cho Status' @('infra', 'status', '-RotateAdminCidr') -ExpectedExit 1
    Invoke-Case 'Cờ xoay CIDR không được truyền sang state' @('state', 'verify', '-RotateAdminCidr') -ExpectedExit 1
    Invoke-Case 'Sai action bị chặn' @('infra', 'destroy') -ExpectedExit 1
    Invoke-Case 'Không nhận task deploy giả' @('deploy') -ExpectedExit 1
    Invoke-Case 'Không bỏ qua tham số đặt nhầm task' @('state', 'verify', '-PlanName', 'wrong.tfplan') -ExpectedExit 1
    Invoke-Case 'PlanName không dùng cho Status' @('infra', 'status', '-PlanName', 'wrong.tfplan') -ExpectedExit 1
    Invoke-Case 'infra apply không nhận WhatIf' @('infra', 'apply', '-PlanName', 'review.tfplan', '-WhatIf') -ExpectedExit 1
    Invoke-Case 'check không nhận action ngầm' @('check', 'apply') -ExpectedExit 1
    Invoke-Case 'Không nhận tham số lạ' @('infra', 'plan', '-Force') -ExpectedExit 1
    Invoke-Case 'KeyPath có khoảng trắng và WhatIf được chuyển nguyên' @('key', 'create', '-KeyPath', (Join-Path $testRoot 'fake key'), '-WhatIf') -ExpectedEntries @('New-AdminSshKey.ps1') -Check {
        param($calls, $output)
        Assert-Result ($calls[0].parameters.KeyPath -eq (Join-Path $testRoot 'fake key')) 'Sai đường dẫn key.'
        Assert-Result ($calls[0].parameters.WhatIf.IsPresent) 'Mất WhatIf.'
    }
    Invoke-Case 'Giữ nguyên exit code lỗi từ domain' @('infra', 'verify') -ExpectedExit 42 -Fixture @{ 'Invoke-SharedInfrastructure.ps1' = 42 } -ExpectedEntries @('Invoke-SharedInfrastructure.ps1')
    Invoke-Case 'Exit 2 không bị biến thành thành công' @('infra', 'plan') -ExpectedExit 2 -Fixture @{ 'Invoke-SharedInfrastructure.ps1' = 2 } -ExpectedEntries @('Invoke-SharedInfrastructure.ps1')
    Invoke-Case 'AwsProfile là tên chính, Profile cũ vẫn là alias' @('infra', 'status', '-AwsProfile', 'fixture profile') -ExpectedEntries @('Invoke-SharedInfrastructure.ps1') -Check {
        param($calls, $output)
        Assert-Result ($calls[0].parameters.AwsProfile -eq 'fixture profile') 'Không chuyển AwsProfile.'
    }
    foreach ($action in @('plan', 'apply')) {
        Invoke-Case "ci $action chuyển saved plan và profile tới đúng script" @('ci', $action, '-PlanName', 'ci-agent.tfplan', '-AwsProfile', 'fixture profile') -ExpectedEntries @('Invoke-CiInfrastructure.ps1') -Check {
            param($calls, $output)
            Assert-Result ($calls[0].parameters.Action -ieq $action) 'Sai action CI.'
            Assert-Result ($calls[0].parameters.PlanName -eq 'ci-agent.tfplan') 'Mất tên CI plan.'
            Assert-Result ($calls[0].parameters.AwsProfile -eq 'fixture profile') 'Mất profile CI.'
        }
        Invoke-Case "ci $action chuyển cờ xoay SSH /32" @('ci', $action, '-PlanName', 'ci-admin-ip.tfplan', '-RotateAdminCidr') -ExpectedEntries @('Invoke-CiInfrastructure.ps1') -Check {
            param($calls, $output)
            Assert-Result ($calls[0].parameters.RotateAdminCidr.IsPresent) 'Mất cờ xoay CI.'
        }
        Invoke-Case "ci $action chuyển cờ ECR" @('ci', $action, '-PlanName', 'ci-ecr.tfplan', '-EnableEcrPush') -ExpectedEntries @('Invoke-CiInfrastructure.ps1') -Check {
            param($calls, $output)
            Assert-Result ($calls[0].parameters.EnableEcrPush.IsPresent) 'Mất cờ ECR CI.'
        }
        Invoke-Case "ci $action chuyển chế độ Terraform WSL" @('ci', $action, '-PlanName', 'ci-admin-ip.tfplan', '-UseWslTerraform') -ExpectedEntries @('Invoke-CiInfrastructure.ps1') -Check {
            param($calls, $output)
            Assert-Result ($calls[0].parameters.UseWslTerraform.IsPresent) 'Mất cờ Terraform WSL.'
        }
    }
    foreach ($action in @('verify', 'outputs')) {
        Invoke-Case "ci $action gọi script Terraform CI" @('ci', $action) -ExpectedEntries @('Invoke-CiInfrastructure.ps1') -Check {
            param($calls, $output)
            Assert-Result ($calls[0].parameters.Action -ieq $action) 'Sai action CI.'
        }
    }
    foreach ($action in @('status', 'start', 'stop')) {
        Invoke-Case "ci $action gọi script power CI" @('ci', $action, '-AwsProfile', 'fixture profile', '-WhatIf') -ExpectedEntries @('Set-CiAgentPower.ps1') -Check {
            param($calls, $output)
            Assert-Result ($calls[0].parameters.Action -ieq $action) 'Sai action power CI.'
            Assert-Result ($calls[0].parameters.WhatIf.IsPresent) 'Mất cờ WhatIf.'
            Assert-Result ($calls[0].parameters.AwsProfile -eq 'fixture profile') 'Mất profile power CI.'
        }
    }
    Invoke-Case 'ci apply thiếu plan bị chặn trước khi gọi AWS' @('ci', 'apply') -ExpectedExit 1
    Invoke-Case 'ci plan không nhận WhatIf' @('ci', 'plan', '-WhatIf') -ExpectedExit 1
    Invoke-Case 'ci verify không nhận PlanName' @('ci', 'verify', '-PlanName', 'wrong.tfplan') -ExpectedExit 1
    Invoke-Case 'ci verify không nhận RotateAdminCidr' @('ci', 'verify', '-RotateAdminCidr') -ExpectedExit 1
    Invoke-Case 'ci status không nhận EnableEcrPush' @('ci', 'status', '-EnableEcrPush') -ExpectedExit 1
    Invoke-Case 'ci không kết hợp ECR và xoay SSH' @('ci', 'plan', '-EnableEcrPush', '-RotateAdminCidr') -ExpectedExit 1
    Invoke-Case 'ci verify chuyển cờ ECR' @('ci', 'verify', '-EnableEcrPush') -ExpectedEntries @('Invoke-CiInfrastructure.ps1') -Check {
        param($calls, $output)
        Assert-Result ($calls[0].parameters.EnableEcrPush.IsPresent) 'Mất cờ ECR khi verify.'
    }
    Invoke-Case 'ci status không nhận RotateAdminCidr' @('ci', 'status', '-RotateAdminCidr') -ExpectedExit 1
    Invoke-Case 'ci status không nhận UseWslTerraform' @('ci', 'status', '-UseWslTerraform') -ExpectedExit 1
    Invoke-Case 'ci stop không nhận PlanName' @('ci', 'stop', '-PlanName', 'wrong.tfplan') -ExpectedExit 1
    Invoke-Case 'ci không nhận action khác' @('ci', 'destroy') -ExpectedExit 1
    Invoke-Case 'ci giữ exit code lỗi của script domain' @('ci', 'verify') -ExpectedExit 42 -Fixture @{ 'Invoke-CiInfrastructure.ps1' = 42 } -ExpectedEntries @('Invoke-CiInfrastructure.ps1')
    Invoke-Case 'lint powershell chuyển đường dẫn analyzer nguyên vẹn' @('lint', 'powershell', '-AnalyzerPath', (Join-Path $testRoot 'fake analyzer.psd1')) -ExpectedEntries @('Test-PowerShell.ps1') -Check {
        param($calls, $output)
        Assert-Result ($calls[0].parameters.AnalyzerPath -eq (Join-Path $testRoot 'fake analyzer.psd1')) 'Mất AnalyzerPath.'
    }
    Invoke-Case 'Lint sai action dừng trước khi gọi script' @('lint', 'deploy') -ExpectedExit 1
    Invoke-Case 'AnalyzerPath không được bỏ qua ở task khác' @('check', '-AnalyzerPath', 'fake.psd1') -ExpectedExit 1
    $testActions = @{ toolchain = 'Test-ToolchainScript.ps1'; state = 'Test-StateBootstrapScripts.ps1'; infra = 'Test-SharedInfrastructureScripts.ps1'; ci = 'Test-CiInfrastructure.ps1'; 'ci-power' = 'Test-CiPower.ps1'; entrypoint = 'Test-OpsEntrypoint.ps1' }
    foreach ($action in $testActions.Keys) {
        Invoke-Case "test $action gọi đúng bộ mô phỏng" @('test', $action) -ExpectedEntries @($testActions[$action])
    }
    Invoke-Case 'test powershell chạy đúng sáu bộ, không cloud' @('test', 'powershell') -ExpectedEntries @('Test-ToolchainScript.ps1', 'Test-StateBootstrapScripts.ps1', 'Test-SharedInfrastructureScripts.ps1', 'Test-CiInfrastructure.ps1', 'Test-CiPower.ps1', 'Test-OpsEntrypoint.ps1')
    Invoke-Case 'test powershell dừng tại bộ đầu tiên lỗi' @('test', 'powershell') -ExpectedExit 9 -Fixture @{ 'Test-StateBootstrapScripts.ps1' = 9 } -ExpectedEntries @('Test-ToolchainScript.ps1', 'Test-StateBootstrapScripts.ps1')
    $missing = Join-Path $testRoot 'infrastructure/terraform/enviroment/shared/scripts/Invoke-SharedInfrastructure.ps1'
    # Chỉ đổi tên file fixture đã đối chiếu nằm trong temp riêng của bộ test.
    Move-Item -LiteralPath $missing -Destination ($missing + '.fixture-disabled')
    Invoke-Case 'Thiếu script domain báo lỗi, không fallback sang CLI thật' @('infra', 'status') -ExpectedExit 1
}
finally {
    $env:NT548_OPS_TEST_LOG = $previousLog
    $env:NT548_OPS_TEST_FIXTURE = $previousFixture
}
Write-Host "Kết quả: $script:passed đạt, $script:failed lỗi. Fixtures: $testRoot"
if ($script:failed -ne 0) { exit 1 }
exit 0
