# Nạp các nhóm hàm nội bộ; entrypoint Invoke-* và đường dẫn cũ tiếp tục dùng được.
Set-StrictMode -Version Latest

foreach ($libraryFile in @(
    'lib/Shared.Commands.ps1',
    'lib/Shared.Backend.ps1',
    'lib/Shared.Plans.ps1',
    'lib/Shared.Ec2Status.ps1'
)) {
    . (Join-Path $PSScriptRoot $libraryFile)
}
