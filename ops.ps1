#requires -Version 7.2
<#
.SYNOPSIS
Điểm gọi ngắn cho các quy trình vận hành đã có trong đồ án NT548.
.DESCRIPTION
Chỉ chọn script domain và chuyển tham số; không gọi Terraform/AWS trực tiếp.
Không có tác vụ mặc định tạo tài nguyên. Help không cần công cụ hoặc inputs cloud.
#>
[CmdletBinding(PositionalBinding = $false)]
param(
    [Parameter(Position = 0)]
    [ValidateSet('help', 'check', 'test', 'lint')]
    [string]$Task = 'help',
    [Parameter(Position = 1)]
    [string]$Action,
    [ValidateSet('Bootstrap', 'Python', 'Containers', 'Kubernetes', 'All')]
    [string]$Scope,
    [ValidateSet('Table', 'Json')]
    [string]$OutputFormat,
    [string]$AnalyzerPath,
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
  pwsh -NoProfile -File ./ops.ps1 test toolchain|entrypoint|powershell
  pwsh -NoProfile -File ./ops.ps1 lint powershell [-AnalyzerPath duong-dan-PSScriptAnalyzer.psd1]

Azure Terraform and Ansible: infrastructure/README.md
No automatic cloud apply, stop, start or destroy.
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
        'test' {
            $tests = [ordered]@{
                toolchain = 'scripts/tests/Test-ToolchainScript.ps1'
                entrypoint = 'scripts/tests/Test-OpsEntrypoint.ps1'
            }
            if ($Action -ne 'powershell' -and -not $tests.Contains($Action.ToLowerInvariant())) {
                throw 'test nhận toolchain, entrypoint hoặc powershell.'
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
