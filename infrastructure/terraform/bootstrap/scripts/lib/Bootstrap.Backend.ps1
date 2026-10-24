# Kiểm target backend, tạo cấu hình local và xác nhận workspace.
# Thư viện nội bộ, được nạp qua file Common; không chạy riêng.

function Get-BootstrapBackendMetadata {
    param([hashtable]$Context)
    $path = Join-Path $Context.Root '.terraform/terraform.tfstate'
    if (-not (Test-Path -LiteralPath $path)) { return $null }
    $metadata = ConvertFrom-BootstrapJson ([IO.File]::ReadAllText($path)) 'backend metadata local'
    return $metadata.backend
}

function Assert-BootstrapBackendTarget {
    param([hashtable]$Context, [switch]$RequireS3)
    $backend = Get-BootstrapBackendMetadata $Context
    if (-not $backend -or $backend.type -eq 'local') {
        if ($RequireS3) { throw 'Chưa init S3 backend. Máy mới dùng -Action Connect; máy có state local dùng -Action Migrate.' }
        return
    }
    if ($backend.type -ne 's3' -or $backend.config.bucket -cne $Context.Inputs.state_bucket_name -or
        $backend.config.key -cne $script:BootstrapStateKey -or $backend.config.region -cne $Context.Inputs.aws_region) {
        throw 'Backend đã init đang trỏ nơi khác. Script không tự reconfigure hoặc đổi state đích.'
    }
    if ($backend.config.encrypt -ne $true -or $backend.config.use_lockfile -ne $true -or
        @($backend.config.allowed_account_ids).Count -ne 1 -or $backend.config.allowed_account_ids[0] -cne $Context.Inputs.aws_account_id) {
        throw 'Backend metadata thiếu account guard, encryption hoặc native S3 locking; đối chiếu cấu hình trước khi init lại.'
    }
}

function Initialize-BootstrapBackendFiles {
    param([hashtable]$Context)
    $backendPath = Join-Path $Context.Root 'backend.tf'
    if (-not (Test-Path -LiteralPath $backendPath)) { [IO.File]::Copy((Join-Path $Context.Root 'backend.tf.example'), $backendPath, $false) }
    $backendText = [IO.File]::ReadAllText($backendPath) -replace '(?m)#.*$', ''
    if ($backendText -notmatch '^\s*terraform\s*\{\s*backend\s+"s3"\s*\{\s*\}\s*\}\s*$') { throw 'backend.tf cần dùng block backend S3 rỗng như file mẫu.' }
    $path = Join-Path $Context.Root 'backend.hcl'
    if (-not (Test-Path -LiteralPath $path)) {
        $text = @"
# Script tạo từ bootstrap.tfvars; không chứa credentials.
bucket              = "$($Context.Inputs.state_bucket_name)"
key                 = "$script:BootstrapStateKey"
region              = "$($Context.Inputs.aws_region)"
allowed_account_ids = ["$($Context.Inputs.aws_account_id)"]
encrypt             = true
use_lockfile        = true
"@
        $bytes = [Text.UTF8Encoding]::new($false).GetBytes($text + "`n")
        $file = [IO.File]::Open($path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
        try { $file.Write($bytes, 0, $bytes.Length) }
        finally { $file.Dispose() }
        Write-Host '[OK] Đã tạo backend.hcl từ inputs hiện tại.'
    }
    # Không ghi đè file đã có; chặn mismatch thay vì sửa đích state ngầm.
    $text = [IO.File]::ReadAllText($path)
    $patterns = @(
        ('(?m)^\s*bucket\s*=\s*"' + [regex]::Escape($Context.Inputs.state_bucket_name) + '"\s*(?:#.*)?$'),
        ('(?m)^\s*key\s*=\s*"' + [regex]::Escape($script:BootstrapStateKey) + '"\s*(?:#.*)?$'),
        ('(?m)^\s*region\s*=\s*"' + [regex]::Escape($Context.Inputs.aws_region) + '"\s*(?:#.*)?$'),
        ('(?m)^\s*allowed_account_ids\s*=\s*\[\s*"' + $Context.Inputs.aws_account_id + '"\s*\]\s*(?:#.*)?$'),
        '(?m)^\s*encrypt\s*=\s*true\s*(?:#.*)?$', '(?m)^\s*use_lockfile\s*=\s*true\s*(?:#.*)?$'
    )
    foreach ($pattern in $patterns) { if ($text -notmatch $pattern) { throw 'backend.hcl hiện có không khớp inputs/key/encryption/locking. Giữ file và sửa thủ công trước khi chạy lại.' } }
    $assignments = @([regex]::Matches($text, '(?m)^\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*='))
    if ($assignments.Count -ne 6 -or @($assignments | ForEach-Object { $_.Groups[1].Value } | Sort-Object -Unique).Count -ne 6) {
        throw 'backend.hcl chỉ hỗ trợ sáu tham số của mẫu; không thêm credentials, workspace prefix hoặc cấu hình khác.'
    }
}

function Assert-BootstrapDefaultWorkspace {
    $result = Invoke-BootstrapCommand terraform @('workspace', 'show', '-no-color') -Capture
    if ($result.Text.Trim() -cne 'default') { throw 'Bootstrap phải chạy trong workspace default.' }
}
