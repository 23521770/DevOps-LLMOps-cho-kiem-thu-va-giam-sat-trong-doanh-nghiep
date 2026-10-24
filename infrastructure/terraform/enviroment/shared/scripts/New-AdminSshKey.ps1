#requires -Version 7.2
<#
.SYNOPSIS
Tạo cặp SSH key quản trị ngoài repo; giữ nguyên cặp đã có.
.DESCRIPTION
Chỉ chạy local, không gọi Terraform/AWS. ssh-keygen tự hỏi passphrase trong terminal.
Nếu chỉ còn một file, dừng để người dùng khôi phục; không tự ghi đè hoặc đổi key đang dùng.
.EXAMPLE
pwsh -NoProfile -File ./infrastructure/terraform/enviroment/shared/scripts/New-AdminSshKey.ps1
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    [string]$KeyPath = (Join-Path ([Environment]::GetFolderPath('UserProfile')) '.ssh/nt548-g5-k8s-2026'),
    [string]$Comment = 'nt548-g5-k8s-2026'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false

try {
    $repoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../../../..')).ProviderPath
    $target = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($KeyPath)
    $relative = [IO.Path]::GetRelativePath($repoRoot, $target)
    if (-not [IO.Path]::IsPathRooted($relative) -and $relative -ne '..' -and
        -not $relative.StartsWith('../') -and -not $relative.StartsWith('..\')) {
        throw 'Private key phải nằm ngoài repo. Dùng đường dẫn trong ~/.ssh.'
    }
    if ($target.EndsWith('.pub', [StringComparison]::OrdinalIgnoreCase)) {
        throw '-KeyPath là tên private key không có đuôi .pub; script tự thêm .pub cho public key.'
    }
    $publicPath = "$target.pub"
    $hasPrivate = Test-Path -LiteralPath $target
    $hasPublic = Test-Path -LiteralPath $publicPath
    if ($hasPrivate -xor $hasPublic) {
        throw 'Chỉ có một file của cặp key. Giữ nguyên file còn lại; khôi phục public key từ private key hoặc chọn tên mới theo README.'
    }
    if ($hasPrivate -and $hasPublic) {
        if (-not (Test-Path -LiteralPath $target -PathType Leaf) -or
            -not (Test-Path -LiteralPath $publicPath -PathType Leaf)) { throw 'Đường dẫn key phải là file.' }
        # Chỉ đọc public key, không mở hoặc in private key.
        $publicText = [IO.File]::ReadAllText($publicPath).Trim()
        if ($publicText -notmatch '^(ssh-ed25519|ssh-rsa) [A-Za-z0-9+/]+={0,2}( [^\r\n]*)?$') {
            throw 'Public key hiện có không đúng định dạng OpenSSH; giữ nguyên để đối chiếu.'
        }
        Write-Host '[OK] Đã có hai file key; giữ nguyên, không tạo lại. Chưa kiểm chứng hai file tương ứng về mật mã.'
        Write-Host "Public key để Terraform đọc: $publicPath"
        exit 0
    }
    if ($PSCmdlet.ShouldProcess($target, 'Tạo cặp SSH key Ed25519 mới ngoài repo')) {
        $keygen = (Get-Command ssh-keygen -ErrorAction Stop).Source
        $null = New-Item -ItemType Directory -Path (Split-Path -Parent $target) -Force
        Write-Host 'ssh-keygen sẽ hỏi passphrase trực tiếp; không truyền passphrase qua tham số script.'
        & $keygen -t ed25519 -a 64 -f $target -C $Comment | Out-Host
        if ($LASTEXITCODE -ne 0) { throw "ssh-keygen thất bại (exit $LASTEXITCODE); giữ nguyên file đã tạo để đối chiếu." }
        if (-not (Test-Path -LiteralPath $target -PathType Leaf) -or
            -not (Test-Path -LiteralPath $publicPath -PathType Leaf)) { throw 'ssh-keygen chưa tạo đủ hai file key.' }
        Write-Host '[OK] Đã tạo cặp SSH key mới; Terraform chỉ cần file .pub.'
        Write-Host "Public key: $publicPath"
    }
    exit 0
}
catch {
    Write-Error -Message $_.Exception.Message -ErrorAction Continue
    exit 1
}
