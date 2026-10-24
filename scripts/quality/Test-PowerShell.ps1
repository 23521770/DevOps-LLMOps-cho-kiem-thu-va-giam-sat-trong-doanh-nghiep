#requires -Version 7.2.11
<#
.SYNOPSIS
Kiểm syntax và policy PSScriptAnalyzer cho automation PowerShell của repo.
.DESCRIPTION
Chỉ đọc source; không chạy các script được phân tích và không tự cài công cụ.
.EXAMPLE
pwsh -NoProfile -File ./ops.ps1 lint powershell
#>
[CmdletBinding()]
param([string]$AnalyzerPath)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

try {
    $repositoryRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).ProviderPath
    $files = @((Get-Item -LiteralPath (Join-Path $repositoryRoot 'ops.ps1')))
    foreach ($directory in @('scripts', 'infrastructure')) {
        $files += @(Get-ChildItem -LiteralPath (Join-Path $repositoryRoot $directory) -File -Recurse |
            Where-Object { $_.Extension -in @('.ps1', '.psm1', '.psd1') -and $_.FullName -notmatch '[\\/]\.terraform[\\/]' })
    }
    $files = @($files | Sort-Object FullName -Unique)
    foreach ($file in $files) {
        $parseTokens = $null
        $parseErrors = $null
        $null = [Management.Automation.Language.Parser]::ParseFile($file.FullName, [ref]$parseTokens, [ref]$parseErrors)
        if ($parseErrors.Count -ne 0) { throw "Syntax lỗi trong $($file.Name): $($parseErrors[0].Message)" }
    }

    $requiredVersion = [version]'1.25.0'
    if ($AnalyzerPath) {
        if (-not (Test-Path -LiteralPath $AnalyzerPath -PathType Leaf)) { throw 'Không có manifest analyzer tại -AnalyzerPath; xem scripts/quality/README.md.' }
        Import-Module -Name (Resolve-Path -LiteralPath $AnalyzerPath).ProviderPath -RequiredVersion $requiredVersion -ErrorAction Stop
    }
    else {
        Import-Module -Name PSScriptAnalyzer -RequiredVersion $requiredVersion -ErrorAction Stop
    }
    $settings = Join-Path $PSScriptRoot 'PSScriptAnalyzerSettings.psd1'
    $diagnostics = @(foreach ($file in $files) {
        Invoke-ScriptAnalyzer -Path $file.FullName -Settings $settings -Severity Error, Warning
    })
    if ($diagnostics.Count -ne 0) {
        $diagnostics | Format-Table ScriptName, Line, RuleName, Message -Wrap | Out-Host
        throw "Có $($diagnostics.Count) lỗi/cảnh báo trong policy; chưa đạt lint."
    }
    Write-Host "[OK] Syntax và policy PSScriptAnalyzer $requiredVersion đạt trên $($files.Count) file. Chưa chạy script hoặc kiểm cloud."
    exit 0
}
catch {
    Write-Error -Message $_.Exception.Message -ErrorAction Continue
    exit 1
}
