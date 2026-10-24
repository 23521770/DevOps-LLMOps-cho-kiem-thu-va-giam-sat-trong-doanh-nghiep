# Kiểm metadata backend của foundation shared trước khi dùng state.
# Thư viện nội bộ, được nạp qua file Common; không chạy riêng.

function Assert-SharedBackend {
    param([hashtable]$Context)
    $metadataPath = Join-Path $Context.Root '.terraform/terraform.tfstate'
    if (-not (Test-Path -LiteralPath $metadataPath -PathType Leaf)) { throw 'Root chưa init; chạy -Action Init trước.' }
    try { $metadata = [IO.File]::ReadAllText($metadataPath) | ConvertFrom-Json -AsHashtable }
    catch { throw 'Không đọc được metadata backend local; không in nội dung file ra log.' }
    if ($metadata.backend.type -ne 's3' -or $metadata.backend.config.key -cne 'nt548/shared/infrastructure.tfstate') {
        throw 'Sai backend: shared phải dùng S3 key nt548/shared/infrastructure.tfstate, không dùng key bootstrap.'
    }
    if ($metadata.backend.config.encrypt -ne $true -or $metadata.backend.config.use_lockfile -ne $true -or
        @($metadata.backend.config.allowed_account_ids).Count -ne 1 -or
        $metadata.backend.config.allowed_account_ids[0] -notmatch '^[0-9]{12}$') {
        throw 'Backend shared phải bật encrypt/use_lockfile và có một allowed_account_ids hợp lệ.'
    }
}
