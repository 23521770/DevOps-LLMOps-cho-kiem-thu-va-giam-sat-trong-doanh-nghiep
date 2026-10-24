# Kiểm mapping/lineage/serial và backup state ra ngoài repository.
# Thư viện nội bộ, được nạp qua file Common; không chạy riêng.

$script:BootstrapStateKey = 'nt548/bootstrap/terraform.tfstate'
$script:BootstrapResourceAddresses = @(
    'aws_s3_bucket.state',
    'aws_s3_bucket_ownership_controls.state',
    'aws_s3_bucket_policy.tls',
    'aws_s3_bucket_public_access_block.state',
    'aws_s3_bucket_server_side_encryption_configuration.state',
    'aws_s3_bucket_versioning.state'
)

function Get-BootstrapStateSnapshot {
    param([hashtable]$State, [hashtable]$Context, [switch]$AllowPartial)
    if (-not $State.lineage -or -not $State.ContainsKey('serial') -or $State.serial -lt 0) { throw 'State thiếu lineage/serial hợp lệ.' }
    $bindings = @{}
    foreach ($resource in @($State.resources)) {
        if ($resource.mode -ne 'managed') { continue }
        if ($resource.ContainsKey('module')) { throw 'State chứa module ngoài phạm vi bootstrap.' }
        $address = "$($resource.type).$($resource.name)"
        if ($address -notin $script:BootstrapResourceAddresses -or @($resource.instances).Count -ne 1) { throw "State có resource ngoài thiết kế: $address." }
        if ($bindings.ContainsKey($address) -or -not $resource.instances[0].attributes.id) { throw "State có mapping trùng hoặc thiếu ID: $address." }
        $bindings[$address] = $resource.instances[0].attributes.id
        if ($address -eq 'aws_s3_bucket.state' -and $resource.instances[0].attributes.bucket -cne $Context.Inputs.state_bucket_name) {
            throw 'State local đang quản lý bucket khác với bootstrap.tfvars.'
        }
    }
    if ($bindings.Count -eq 0 -or (-not $AllowPartial -and $bindings.Count -ne 6)) { throw 'State chưa có đủ resource bootstrap cần chuyển.' }
    return @{ Lineage = $State.lineage; Serial = $State.serial; Bindings = $bindings }
}

function Read-BootstrapLocalState {
    param([hashtable]$Context)
    $path = Join-Path $Context.Root 'terraform.tfstate'
    if (-not (Test-Path -LiteralPath $path) -or (Get-Item -LiteralPath $path).Length -eq 0) { return $null }
    $state = ConvertFrom-BootstrapJson ([IO.File]::ReadAllText($path)) 'state local'
    if (@($state.resources).Count -eq 0) { return $null }
    return $state
}

function Backup-BootstrapLocalState {
    param([hashtable]$Context)
    $source = Join-Path $Context.Root 'terraform.tfstate'
    $directory = [IO.Path]::GetFullPath($Context.BackupDirectory)
    $repository = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../../../../..'))
    foreach ($protectedRoot in @($repository, $Context.Root)) {
        $prefix = $protectedRoot.TrimEnd([IO.Path]::DirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
        if ($directory.Equals($protectedRoot, [StringComparison]::OrdinalIgnoreCase) -or $directory.StartsWith($prefix, [StringComparison]::OrdinalIgnoreCase)) {
            throw 'Thư mục backup phải nằm ngoài repository và root bootstrap.'
        }
    }
    $null = New-Item -ItemType Directory -Path $directory -Force
    $name = 'nt548-bootstrap-{0}-{1}.tfstate' -f (Get-Date -Format 'yyyyMMdd-HHmmssfff'), ([guid]::NewGuid().ToString('N').Substring(0, 8))
    $destination = Join-Path $directory $name
    $before = (Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash
    [IO.File]::Copy($source, $destination, $false)
    if ((Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash -ne $before -or
        (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash -ne $before) { throw 'State thay đổi khi backup hoặc checksum lệch; dừng migration.' }
    Write-Host "[OK] Backup khớp SHA-256: $destination"
    return $destination
}
