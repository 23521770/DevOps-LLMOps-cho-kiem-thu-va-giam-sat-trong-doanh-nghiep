param(
    [Parameter(Mandatory)] [string] $JavaHome,
    [Parameter(Mandatory)] [string] $Manager,
    [Parameter(Mandatory)] [string] $ManagerSha256,
    [Parameter(Mandatory)] [string] $War,
    [Parameter(Mandatory)] [string] $WarSha256,
    [Parameter(Mandatory)] [string] $Lock,
    [Parameter(Mandatory)] [string] $CaPem,
    [string[]] $Propose = @()
)
$ErrorActionPreference = 'Stop'
$base = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
$dir = [IO.Path]::GetFullPath((Join-Path $base ('nt548-plugin-plan-' + [guid]::NewGuid().ToString('N'))))
if (-not $dir.StartsWith($base, [StringComparison]::OrdinalIgnoreCase)) { throw 'Sai thư mục tạm.' }
New-Item -ItemType Directory -Path $dir | Out-Null
try {
    $pem = [IO.File]::ReadAllText((Resolve-Path -LiteralPath $CaPem))
    if (([regex]::Matches($pem, '-----BEGIN CERTIFICATE-----')).Count -ne 1) { throw 'Chỉ nhận đúng một chứng chỉ CA PEM công khai.' }
    $null = [Security.Cryptography.X509Certificates.X509Certificate2]::CreateFromPem($pem)
    $store = Join-Path $dir 'cacerts'
    Copy-Item -LiteralPath (Join-Path $JavaHome 'lib/security/cacerts') -Destination $store
    & (Join-Path $JavaHome 'bin/keytool.exe') -importcert -noprompt -keystore $store -storepass changeit -alias nt548-selected-ca -file $CaPem 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Không tạo được truststore tạm.' }
    $pythonArgs = @(
        (Join-Path $PSScriptRoot 'plan_pr_plugins.py'),
        '--java', (Join-Path $JavaHome 'bin/java.exe'),
        '--manager', $Manager, '--manager-sha256', $ManagerSha256,
        '--war', $War, '--war-sha256', $WarSha256,
        '--lock', $Lock, '--truststore', $store
    )
    foreach ($entry in $Propose) { $pythonArgs += @('--propose', $entry) }
    & python @pythonArgs
    $result = $LASTEXITCODE
} finally {
    if ([IO.Path]::GetFullPath($dir).StartsWith($base, [StringComparison]::OrdinalIgnoreCase) -and (Test-Path -LiteralPath $dir)) {
        Remove-Item -LiteralPath $dir -Recurse -Force
    }
}
exit $result