#requires -Version 7.2
<#
.SYNOPSIS
Điểm gọi ngắn cho các quy trình vận hành đã có trong đồ án NT548.
.DESCRIPTION
Chỉ chọn script domain và chuyển tham số; không gọi Terraform/AWS trực tiếp.
Không có tác vụ mặc định tạo tài nguyên. Help không cần công cụ hoặc inputs cloud.
.EXAMPLE
pwsh -NoProfile -File ./ops.ps1 infra plan -PlanName shared.tfplan
.EXAMPLE
pwsh -NoProfile -File ./ops.ps1 infra apply -PlanName shared.tfplan
#>
[CmdletBinding(PositionalBinding = $false)]
param(
    [Parameter(Position = 0)]
    [ValidateSet('help', 'check', 'state', 'infra', 'ci', 'key', 'test', 'lint')]
    [string]$Task = 'help',
    [Parameter(Position = 1)]
    [string]$Action,
    [ValidateSet('Bootstrap', 'Python', 'Containers', 'Kubernetes', 'All')]
    [string]$Scope,
    [ValidateSet('Table', 'Json')]
    [string]$OutputFormat,
    [string]$PlanName,
    [switch]$RotateAdminCidr,
    [switch]$EnableEcrPush,
    [switch]$UseWslTerraform,
    [Alias('Profile')]
    [string]$AwsProfile,
    [string]$Region,
    [string]$KeyPath,
    [string]$AnalyzerPath,
    [switch]$WhatIf,
    [switch]$Help
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$script:childExitCode = 0

function Show-OpsHelp {
    # Help chỉ dùng nội dung local, không kiểm hoặc kết nối cloud.
    @'
NT548 — lệnh vận hành từ gốc repo (PowerShell 7.2+)

  pwsh -NoProfile -File ./ops.ps1 help
  pwsh -NoProfile -File ./ops.ps1 check [-Scope Bootstrap|Python|Containers|Kubernetes|All] [-OutputFormat Table|Json]
  pwsh -NoProfile -File ./ops.ps1 state prepare|connect|verify|migrate|create [-AwsProfile ten-profile]
  pwsh -NoProfile -File ./ops.ps1 infra init|validate|plan|apply|verify|status|outputs [-AwsProfile ten-profile] [-Region ap-southeast-1]
  pwsh -NoProfile -File ./ops.ps1 ci plan [-PlanName ci-agent.tfplan] [-RotateAdminCidr|-EnableEcrPush] [-UseWslTerraform] [-AwsProfile ten-profile]
  pwsh -NoProfile -File ./ops.ps1 ci apply -PlanName ci-agent.tfplan [-RotateAdminCidr|-EnableEcrPush] [-UseWslTerraform] [-AwsProfile ten-profile]
  pwsh -NoProfile -File ./ops.ps1 ci verify [-EnableEcrPush] [-UseWslTerraform] [-AwsProfile ten-profile]
  pwsh -NoProfile -File ./ops.ps1 ci outputs [-UseWslTerraform] [-AwsProfile ten-profile]
  pwsh -NoProfile -File ./ops.ps1 ci status|start|stop [-WhatIf] [-AwsProfile ten-profile]
  pwsh -NoProfile -File ./ops.ps1 key create [-KeyPath duong-dan-ngoai-repo] [-WhatIf]
  pwsh -NoProfile -File ./ops.ps1 test toolchain|state|infra|ci|ci-power|entrypoint|powershell
  pwsh -NoProfile -File ./ops.ps1 lint powershell [-AnalyzerPath duong-dan-PSScriptAnalyzer.psd1]

Ví dụ:
  pwsh -NoProfile -File ./ops.ps1 infra plan -PlanName shared.tfplan
  pwsh -NoProfile -File ./ops.ps1 infra apply -PlanName shared.tfplan
  pwsh -NoProfile -File ./ops.ps1 infra status
  pwsh -NoProfile -File ./ops.ps1 infra plan -PlanName admin-ip.tfplan -RotateAdminCidr
  pwsh -NoProfile -File ./ops.ps1 infra apply -PlanName admin-ip.tfplan -RotateAdminCidr

state/infra/ci/key/test/lint không có action sẽ chỉ hiện hướng dẫn.
infra/ci apply bắt buộc -PlanName; chỉ script domain quyết định plan/receipt có hợp lệ không.
-RotateAdminCidr chỉ cho infra Plan/Apply đổi cặp SSH/API /32 hoặc CI Plan/Apply đổi một rule SSH /32.
-UseWslTerraform chạy Terraform Linux trong WSL cho CI; Plan và Apply phải dùng cùng cờ.
-EnableEcrPush chỉ dùng CI Plan/Apply/Verify cho quyền push ECR đã review; không kết hợp xoay IP.
state create là workflow tạo bucket + migrate có prompt; state đã có dùng verify/connect.
ci dùng state Terraform riêng cho máy agent thứ tư; stop/start không terminate EC2.
test powershell chạy sáu bộ test mô phỏng; chưa bao gồm test Bash hoặc cloud thật.
lint powershell kiểm syntax và policy PSScriptAnalyzer 1.25.0; không tự cài công cụ.
-Profile là alias tương thích của -AwsProfile. Lint Bash chạy trong WSL: bash scripts/quality/check-bash.sh.
Preflight node chạy trực tiếp trên EC2 bằng Bash; xem infrastructure/kubernetes/scripts/README.md.
Deploy/cluster health chưa có entrypoint trong ops.ps1; kiểm workload theo runbook Kubernetes.
Danh mục, tác động và lệnh nâng cao: scripts/README.md.
'@ | Write-Output
}

function Invoke-OpsChild {
    param([string]$RelativePath, [hashtable]$Parameters = @{})
    $entry = Join-Path $PSScriptRoot $RelativePath
    if (-not (Test-Path -LiteralPath $entry -PathType Leaf)) { throw "Thiếu entrypoint: $RelativePath" }
    # Process riêng giữ nguyên prompt, stdout/stderr và exit code của script gốc.
    $arguments = @('-NoProfile', '-File', $entry)
    foreach ($name in $Parameters.Keys) {
        if ($Parameters[$name] -is [System.Management.Automation.SwitchParameter]) {
            if ($Parameters[$name].IsPresent) { $arguments += "-$name" }
        }
        else { $arguments += @("-$name", [string]$Parameters[$name]) }
    }
    $shell = (Get-Process -Id $PID).Path
    & $shell @arguments
    $script:childExitCode = [int]$LASTEXITCODE
}

try {
    $taskName = $Task.ToLowerInvariant()
    if ($Help) { Show-OpsHelp; exit 0 }
    $allowed = @{
        help = @()
        check = @('Scope', 'OutputFormat')
        state = @('AwsProfile')
        infra = @('PlanName', 'AwsProfile', 'Region', 'RotateAdminCidr')
        ci = @('PlanName', 'AwsProfile', 'RotateAdminCidr', 'EnableEcrPush', 'UseWslTerraform', 'WhatIf')
        key = @('KeyPath', 'WhatIf')
        test = @()
        lint = @('AnalyzerPath')
    }
    foreach ($name in $PSBoundParameters.Keys) {
        if ($name -notin @('Task', 'Action', 'Help') -and $name -notin $allowed[$taskName]) {
            throw "-$name không dùng cho tác vụ $taskName. Xem: pwsh -File ./ops.ps1 help"
        }
    }
    if ($taskName -eq 'help' -or ($taskName -ne 'check' -and [string]::IsNullOrWhiteSpace($Action))) {
        Show-OpsHelp
        exit 0
    }
    $parameters = @{}
    foreach ($name in $allowed[$taskName]) {
        if ($PSBoundParameters.ContainsKey($name)) { $parameters[$name] = $PSBoundParameters[$name] }
    }
    switch ($taskName) {
        'check' {
            if ($Action) { throw 'check không nhận action; dùng -Scope để chọn nhóm công cụ.' }
            Invoke-OpsChild 'scripts/setup/Test-Toolchain.ps1' $parameters
        }
        'state' {
            $actions = @{ prepare = 'Prepare'; connect = 'Connect'; verify = 'Verify'; migrate = 'Migrate'; create = 'Create' }
            if (-not $actions.ContainsKey($Action)) { throw 'state nhận prepare, connect, verify, migrate hoặc create.' }
            $parameters.Action = $actions[$Action]
            Invoke-OpsChild 'infrastructure/terraform/bootstrap/scripts/Invoke-StateBootstrap.ps1' $parameters
        }
        'infra' {
            $actions = @{ init = 'Init'; validate = 'Validate'; plan = 'Plan'; apply = 'Apply'; verify = 'Verify'; status = 'Status'; outputs = 'Outputs' }
            if (-not $actions.ContainsKey($Action)) { throw 'infra nhận init, validate, plan, apply, verify, status hoặc outputs.' }
            if ($PSBoundParameters.ContainsKey('PlanName') -and $Action -notin @('plan', 'apply')) {
                throw '-PlanName chỉ dùng với infra plan/apply.'
            }
            if ($PSBoundParameters.ContainsKey('RotateAdminCidr') -and $Action -notin @('plan', 'apply')) {
                throw '-RotateAdminCidr chỉ dùng với infra plan/apply.'
            }
            if ($Action -eq 'apply' -and [string]::IsNullOrWhiteSpace($PlanName)) {
                throw 'infra apply cần -PlanName của kế hoạch đã review. Không tự plan hoặc chọn plan thay bạn.'
            }
            $parameters.Action = $actions[$Action]
            Invoke-OpsChild 'infrastructure/terraform/enviroment/shared/scripts/Invoke-SharedInfrastructure.ps1' $parameters
        }
        'ci' {
            # Chỉ định tuyến; script domain mới kiểm state, account, plan và EC2.
            if ($Action -in @('status', 'start', 'stop')) {
                if ($PSBoundParameters.ContainsKey('PlanName')) { throw 'ci status/start/stop không nhận PlanName.' }
                if ($PSBoundParameters.ContainsKey('RotateAdminCidr') -or $PSBoundParameters.ContainsKey('EnableEcrPush') -or $PSBoundParameters.ContainsKey('UseWslTerraform')) {
                    throw 'ci status/start/stop không nhận RotateAdminCidr, EnableEcrPush hoặc UseWslTerraform.'
                }
                $parameters.Action = $Action
                Invoke-OpsChild 'infrastructure/terraform/enviroment/ci/scripts/Set-CiAgentPower.ps1' $parameters
                break
            }
            $actions = @{ plan = 'Plan'; apply = 'Apply'; verify = 'Verify'; outputs = 'Outputs' }
            if (-not $actions.ContainsKey($Action)) { throw 'ci nhận plan, apply, verify, outputs, status, start hoặc stop.' }
            if ($PSBoundParameters.ContainsKey('WhatIf')) { throw 'ci -WhatIf chỉ dùng với status/start/stop.' }
            if ($PSBoundParameters.ContainsKey('PlanName') -and $Action -notin @('plan', 'apply')) {
                throw '-PlanName chỉ dùng với ci plan/apply.'
            }
            if ($PSBoundParameters.ContainsKey('RotateAdminCidr') -and $Action -notin @('plan', 'apply')) {
                throw '-RotateAdminCidr chỉ dùng với ci plan/apply.'
            }
            if ($PSBoundParameters.ContainsKey('EnableEcrPush') -and ($Action -notin @('plan', 'apply', 'verify') -or $RotateAdminCidr)) {
                throw '-EnableEcrPush chỉ dùng ci plan/apply/verify, không kết hợp RotateAdminCidr.'
            }
            if ($Action -eq 'apply' -and [string]::IsNullOrWhiteSpace($PlanName)) {
                throw 'ci apply cần -PlanName của saved plan đã review.'
            }
            $parameters.Action = $actions[$Action]
            Invoke-OpsChild 'infrastructure/terraform/enviroment/ci/scripts/Invoke-CiInfrastructure.ps1' $parameters
        }
        'key' {
            if ($Action -ne 'create') { throw 'key nhận create; cặp key hiện có được script domain giữ nguyên.' }
            Invoke-OpsChild 'infrastructure/terraform/enviroment/shared/scripts/New-AdminSshKey.ps1' $parameters
        }
        'test' {
            $tests = [ordered]@{
                toolchain = 'scripts/tests/Test-ToolchainScript.ps1'
                state = 'infrastructure/terraform/bootstrap/tests/Test-StateBootstrapScripts.ps1'
                infra = 'infrastructure/terraform/enviroment/shared/tests/Test-SharedInfrastructureScripts.ps1'
                ci = 'infrastructure/terraform/enviroment/ci/tests/Test-CiInfrastructure.ps1'
                'ci-power' = 'infrastructure/terraform/enviroment/ci/tests/Test-CiPower.ps1'
                entrypoint = 'scripts/tests/Test-OpsEntrypoint.ps1'
            }
            if ($Action -ne 'powershell' -and -not $tests.Contains($Action.ToLowerInvariant())) {
                throw 'test nhận toolchain, state, infra, ci, ci-power, entrypoint hoặc powershell.'
            }
            $selected = if ($Action -eq 'powershell') { @($tests.Values) } else { @($tests[$Action.ToLowerInvariant()]) }
            foreach ($entry in $selected) {
                Invoke-OpsChild $entry
                if ($script:childExitCode -ne 0) { break }
            }
        }
        'lint' {
            if ($Action -ne 'powershell') { throw 'lint nhận powershell; lint Bash chạy bằng bash scripts/quality/check-bash.sh trong Linux/WSL.' }
            Invoke-OpsChild 'scripts/quality/Test-PowerShell.ps1' $parameters
        }
    }
    exit $script:childExitCode
}
catch {
    Write-Error -Message $_.Exception.Message -ErrorAction Continue
    exit 1
}
