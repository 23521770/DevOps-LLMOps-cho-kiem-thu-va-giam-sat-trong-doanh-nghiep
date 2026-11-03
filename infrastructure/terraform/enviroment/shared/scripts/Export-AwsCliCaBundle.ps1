#requires -Version 7.2
<#
.SYNOPSIS
Tạo CA bundle local cho AWS CLI khi Avast đang kiểm tra HTTPS trên Windows.
.DESCRIPTION
Ghép bộ CA công khai của Ubuntu WSL với Avast root đang được Windows tin cậy.
Chỉ ghi chứng chỉ công khai vào LOCALAPPDATA; không gọi AWS hoặc tắt xác minh TLS.
.EXAMPLE
pwsh -NoProfile -File .\infrastructure\terraform\enviroment\shared\scripts\Export-AwsCliCaBundle.ps1
#>
[CmdletBinding()]
param(
    [string]$OutputPath = (Join-Path $env:LOCALAPPDATA 'nt548-aws-ca-bundle.pem'),
    [string]$WslDistro = 'Ubuntu'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false

$roots = @(Get-ChildItem -LiteralPath Cert:\CurrentUser\Root | Where-Object {
    $_.Subject -like 'CN=Avast Web/Mail Shield Root,*' -and
    $_.Subject -ceq $_.Issuer -and
    $_.NotBefore -le (Get-Date) -and $_.NotAfter -gt (Get-Date)
})
if ($roots.Count -ne 1) {
    throw "Cần đúng một Avast Web/Mail Shield Root còn hạn trong Cert:\CurrentUser\Root; tìm thấy $($roots.Count). Không tự chọn CA khác."
}

$wslTool = (Get-Command wsl.exe -ErrorAction Stop).Source
$wslPem = @(& $wslTool -d $WslDistro -- cat /etc/ssl/certs/ca-certificates.crt)
if ($LASTEXITCODE -ne 0 -or $wslPem.Count -lt 10 -or $wslPem[0] -notmatch '^-----BEGIN CERTIFICATE-----') {
    throw "Không đọc được bộ CA công khai từ WSL distro $WslDistro. Chưa ghi file."
}

$avastPem = "-----BEGIN CERTIFICATE-----`n" +
    [Convert]::ToBase64String($roots[0].RawData, [Base64FormattingOptions]::InsertLineBreaks) +
    "`n-----END CERTIFICATE-----`n"
$bundle = ($wslPem -join "`n").TrimEnd() + "`n" + $avastPem
$target = [IO.Path]::GetFullPath($OutputPath)
$parent = [IO.Path]::GetDirectoryName($target)
if (-not (Test-Path -LiteralPath $parent -PathType Container)) {
    throw "Thư mục đích chưa có: $parent. Chưa ghi file."
}
if ((Test-Path -LiteralPath $target -PathType Leaf) -and [IO.File]::ReadAllText($target) -ceq $bundle) {
    Write-Host "[OK] CA bundle đã đúng, không ghi lại: $target"
    exit 0
}

$temp = Join-Path $parent ('.nt548-aws-ca-' + [guid]::NewGuid().ToString('N') + '.pem')
try {
    [IO.File]::WriteAllText($temp, $bundle, [Text.Encoding]::ASCII)
    Move-Item -LiteralPath $temp -Destination $target -Force
}
finally {
    if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp }
}
Write-Host "[OK] CA bundle đã tạo trong phiên Windows này: $target"
Write-Host '[INFO] AWS CLI vẫn xác minh TLS; chỉ dùng file này nếu bạn tin Avast root trên máy mình.'
