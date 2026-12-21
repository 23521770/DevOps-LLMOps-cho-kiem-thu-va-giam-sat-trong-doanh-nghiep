#requires -Version 7.2
$ErrorActionPreference = 'Stop'
$entry = Join-Path $PSScriptRoot '../../ops.ps1'
$output = & pwsh -NoProfile -File $entry help
if ($LASTEXITCODE -ne 0 -or ($output -join "`n") -notmatch 'Azure Terraform and Ansible') { throw 'Azure help failed' }
& pwsh -NoProfile -File $entry lint invalid 2>$null
if ($LASTEXITCODE -eq 0) { throw 'Invalid action should fail' }
Write-Host '[OK] Azure entrypoint help and rejection guard'
