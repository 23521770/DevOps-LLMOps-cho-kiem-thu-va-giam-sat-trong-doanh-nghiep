# Hàm nội bộ của root shared; chạy Invoke-SharedInfrastructure.ps1.
Set-StrictMode -Version Latest

function Invoke-SharedTerraform {
    param([hashtable]$Context, [string[]]$Arguments, [switch]$Capture, [int[]]$AllowedCodes = @(0))
    $PSNativeCommandUseErrorActionPreference = $false
    $ErrorActionPreference = 'Continue'
    $global:LASTEXITCODE = 0
    $cliArguments = @("-chdir=$($Context.Root)") + $Arguments
    if ($Capture) {
        # JSON plan có thể chứa dữ liệu nhạy cảm: giữ trong bộ nhớ, không in toàn bộ.
        $lines = @(& $Context.Tool @cliArguments 2>&1)
        $result = @{ Code = $LASTEXITCODE; Text = (($lines | ForEach-Object { $_.ToString() }) -join "`n") }
    }
    else {
        & $Context.Tool @cliArguments | Out-Host
        $result = @{ Code = $LASTEXITCODE; Text = '' }
    }
    if ($result.Code -notin $AllowedCodes) {
        throw "Terraform $($Arguments[0]) thất bại (exit $($result.Code)); quy trình đã dừng."
    }
    return $result
}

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

function Get-SharedSourceHash {
    param([hashtable]$Context)
    # Hash code và inputs local; không ghi nội dung inputs vào manifest/log.
    $files = @(Get-ChildItem -LiteralPath $Context.Root -File | Where-Object {
        $_.Name -match '\.tf$|\.tfvars$|\.tfvars\.json$|^backend\.hcl$|^\.terraform\.lock\.hcl$'
    })
    $moduleDirectory = [IO.Path]::GetFullPath((Join-Path $Context.Root '../../module'))
    if (Test-Path -LiteralPath $moduleDirectory -PathType Container) {
        $files += @(Get-ChildItem -LiteralPath $moduleDirectory -Recurse -File -Filter '*.tf')
    }
    $lines = @($files | Sort-Object FullName | ForEach-Object {
        $_.FullName + ':' + (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash
    })
    $bytes = [Text.Encoding]::UTF8.GetBytes(($lines -join "`n"))
    return [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes))
}

function Write-SharedReceipt {
    param([hashtable]$Context, [hashtable]$Receipt)
    [IO.File]::WriteAllText($Context.ReceiptPath, ($Receipt | ConvertTo-Json -Depth 8), [Text.UTF8Encoding]::new($false))
}

function Read-SharedPlan {
    param([hashtable]$Context)
    $result = Invoke-SharedTerraform $Context @('show', '-json', $Context.PlanName) -Capture
    try { $plan = ConvertFrom-Json -InputObject $result.Text -AsHashtable -ErrorAction Stop }
    catch { throw 'Không đọc được JSON plan; không in toàn bộ plan ra log.' }
    if (-not $plan.ContainsKey('format_version') -or -not $plan.ContainsKey('planned_values')) {
        throw 'File không phải Terraform plan JSON hợp lệ.'
    }
    $changes = @(if ($plan.ContainsKey('resource_changes')) { $plan.resource_changes })
    foreach ($change in $changes) {
        $actions = @($change.change.actions)
        if ('delete' -in $actions) {
            throw 'Plan có xóa/thay thế tài nguyên. Script baseline dừng; review dữ liệu/backup và dùng runbook riêng.'
        }
        if (($actions -join ',') -ne 'no-op') { Write-Host ("[PLAN] {0}: {1}" -f $change.address, ($actions -join ',')) }
    }
    return $plan
}
