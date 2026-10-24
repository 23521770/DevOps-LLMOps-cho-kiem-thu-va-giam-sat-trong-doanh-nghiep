# Nạp các nhóm hàm nội bộ; entrypoint Invoke-* và đường dẫn cũ tiếp tục dùng được.
Set-StrictMode -Version Latest

foreach ($libraryFile in @(
    'lib/Bootstrap.Commands.ps1',
    'lib/Bootstrap.Inputs.ps1',
    'lib/Bootstrap.S3.ps1',
    'lib/Bootstrap.Backend.ps1',
    'lib/Bootstrap.State.ps1',
    'lib/Bootstrap.Workflows.ps1'
)) {
    . (Join-Path $PSScriptRoot $libraryFile)
}
