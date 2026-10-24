#requires -Version 7.2
<#
.SYNOPSIS
Giữ tương thích đường dẫn checker cũ; source chính ở scripts/setup/Test-Toolchain.ps1.
#>
[CmdletBinding()]
param(
    [ValidateSet('Bootstrap', 'Python', 'Containers', 'Kubernetes', 'All')]
    [string]$Scope = 'Bootstrap',
    [ValidateSet('Table', 'Json')]
    [string]$OutputFormat = 'Table'
)
if ($MyInvocation.InvocationName -eq '.') { throw 'Chạy bằng pwsh -File; không dot-source checker.' }
# Gọi trong cùng phiên để giữ nguyên stdout/JSON, exit code và cơ chế mock của callers cũ.
& (Join-Path $PSScriptRoot 'setup/Test-Toolchain.ps1') @PSBoundParameters
exit $LASTEXITCODE
