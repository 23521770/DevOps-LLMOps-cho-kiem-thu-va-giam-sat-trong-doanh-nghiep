# Điều phối Create, Migrate, Connect và Verify bằng các hàm chuyên môn.
# Thư viện nội bộ, được nạp qua file Common; không chạy riêng.

function Test-BootstrapDeployment {
    param([hashtable]$Context)
    Assert-BootstrapBackendTarget $Context -RequireS3
    Assert-BootstrapDefaultWorkspace
    Assert-BootstrapBucket $Context
    $object = Get-BootstrapRemoteObject $Context
    if ($object.ContentLength -le 0 -or $object.ServerSideEncryption -ne 'AES256' -or
        -not $object.VersionId -or $object.VersionId -eq 'null') { throw 'Object state thiếu dữ liệu, AES256 hoặc VersionId.' }
    $resources = Invoke-BootstrapCommand terraform @('state', 'list', '-no-color') -Capture
    $addresses = @($resources.Text -split '\r?\n' | Where-Object { $_.Trim() } | ForEach-Object { $_.Trim() })
    if (@(Compare-Object ($script:BootstrapResourceAddresses | Sort-Object) ($addresses | Sort-Object)).Count -ne 0) { throw 'Danh sách resources trên remote state không khớp sáu resources bootstrap.' }
    Write-Host '[OK] State S3 có dữ liệu, version, AES256 và đủ sáu resources.'
    $plan = Invoke-BootstrapCommand terraform @('plan', '-var-file=bootstrap.tfvars', '-detailed-exitcode', '-input=false', '-lock-timeout=30s', '-no-color') -AllowFailure
    if ($plan.Code -eq 2) { throw 'Plan còn thay đổi (exit 2). Script không tự apply khi Verify/Connect; review drift trước.' }
    if ($plan.Code -ne 0) { throw "Plan kiểm chứng thất bại (exit $($plan.Code))." }
    Write-Host '[OK] No changes. Kiểm chứng bootstrap thành công; đây chưa phải bài test concurrency hoặc recovery.'
}

function Move-BootstrapState {
    param([hashtable]$Context)
    Assert-BootstrapBackendTarget $Context
    $backend = Get-BootstrapBackendMetadata $Context
    if ($backend -and $backend.type -eq 's3') {
        Write-Host '[INFO] Đã dùng S3 backend; chỉ kiểm chứng, không migrate lại.'
        Test-BootstrapDeployment $Context
        return
    }
    $local = Read-BootstrapLocalState $Context
    if (-not $local) { throw 'Không có state local để chuyển. Máy mới dùng -Action Connect.' }
    $before = Get-BootstrapStateSnapshot $local $Context
    Assert-BootstrapBucket $Context
    if ($null -ne (Get-BootstrapRemoteObject $Context -AllowMissing)) { throw 'State đích đã tồn tại. Dừng để đối chiếu lineage/serial; script không ghi đè state từ xa.' }
    $null = Backup-BootstrapLocalState $Context
    Initialize-BootstrapBackendFiles $Context
    Write-Host '[INFO] Đọc prompt local -> S3. Chỉ xác nhận copy state khi đích chưa có state.'
    $null = Invoke-BootstrapCommand terraform @('init', '-migrate-state', '-backend-config=backend.hcl', '-lockfile=readonly', '-no-color')
    Assert-BootstrapBackendTarget $Context -RequireS3
    $remoteResult = Invoke-BootstrapCommand terraform @('state', 'pull') -Capture -SensitiveOutput
    $after = Get-BootstrapStateSnapshot (ConvertFrom-BootstrapJson $remoteResult.Text 'state sau migration') $Context
    if ($after.Lineage -cne $before.Lineage -or $after.Serial -lt $before.Serial) { throw 'Lineage/serial không khớp sau migration; giữ backup và đối chiếu trước khi tiếp tục.' }
    foreach ($address in $before.Bindings.Keys) {
        if ($before.Bindings[$address] -cne $after.Bindings[$address]) { throw "Resource mapping thay đổi sau migration: $address." }
    }
    Write-Host '[OK] Migration giữ nguyên lineage và resource mapping.'
    Test-BootstrapDeployment $Context
}

function Get-BootstrapSourceFingerprint {
    param([hashtable]$Context)
    $paths = @((Get-ChildItem -LiteralPath $Context.Root -Filter '*.tf' -File).FullName) +
        @((Join-Path $Context.Root 'bootstrap.tfvars'), (Join-Path $Context.Root '.terraform.lock.hcl'))
    return (($paths | Sort-Object | ForEach-Object { "$_=$((Get-FileHash -LiteralPath $_ -Algorithm SHA256).Hash)" }) -join "`n")
}

function New-BootstrapDeployment {
    param([hashtable]$Context, [switch]$Approve)
    Assert-BootstrapBackendTarget $Context
    $backend = Get-BootstrapBackendMetadata $Context
    if ($backend -and $backend.type -eq 's3') { throw 'Root đã dùng S3. Dùng Verify hoặc Connect; không chạy Create cho bucket hiện có.' }
    $local = Read-BootstrapLocalState $Context
    if ($local) { $null = Get-BootstrapStateSnapshot $local $Context -AllowPartial }
    $bucket = Invoke-BootstrapS3 $Context 'head-bucket' -AllowFailure
    if ($bucket.Code -eq 0) {
        if (-not $local) { throw 'Bucket đã tồn tại nhưng không có state local tương ứng. Dùng Connect nếu đã có remote state; không tự import.' }
        if ($null -ne (Get-BootstrapRemoteObject $Context -AllowMissing)) { throw 'Bucket đã có remote state; dùng Connect thay vì Create.' }
    }
    elseif (-not (Test-BootstrapMissingObject $bucket)) { throw "Không xác minh được bucket (không coi 403 là bucket trống). $($bucket.Text)" }

    $backendPath = Join-Path $Context.Root 'backend.tf'
    $disabledPath = Join-Path $Context.Root 'backend.tf.bootstrap-disabled'
    $moved = $false
    try {
        # Repo clone có thể đã có backend.tf; chỉ tạm cất file, giữ state và khôi phục bằng finally.
        if (Test-Path -LiteralPath $backendPath) {
            Move-Item -LiteralPath $backendPath -Destination $disabledPath -ErrorAction Stop
            $moved = $true
        }
        foreach ($configurationFile in Get-ChildItem -LiteralPath $Context.Root -Filter '*.tf' -File) {
            $configurationText = [IO.File]::ReadAllText($configurationFile.FullName) -replace '(?m)#.*$', ''
            if ($configurationText -match '\bbackend\s+"[^"]+"\s*\{') { throw 'Còn backend block trong file .tf khác; không thể bảo đảm lượt Create dùng local state.' }
        }
        $null = Invoke-BootstrapCommand terraform @('init', '-input=false', '-lockfile=readonly', '-no-color')
        $localBackend = Get-BootstrapBackendMetadata $Context
        if ($localBackend -and $localBackend.type -ne 'local') { throw 'Create chưa dùng local backend; dừng trước plan/apply.' }
        Assert-BootstrapDefaultWorkspace
        $null = Invoke-BootstrapCommand terraform @('fmt', '-check', '-recursive')
        $null = Invoke-BootstrapCommand terraform @('validate', '-no-color')
        $fingerprint = Get-BootstrapSourceFingerprint $Context
        $planName = 'bootstrap-create-{0}.tfplan' -f ([guid]::NewGuid().ToString('N'))
        $plan = Invoke-BootstrapCommand terraform @('plan', '-var-file=bootstrap.tfvars', "-out=$planName", '-detailed-exitcode', '-input=false', '-lock-timeout=30s', '-no-color') -AllowFailure
        if ($plan.Code -notin @(0, 2)) { throw "Không tạo được plan (exit $($plan.Code))." }
        $json = Invoke-BootstrapCommand terraform @('show', '-json', $planName) -Capture -SensitiveOutput
        $document = ConvertFrom-BootstrapJson $json.Text 'saved plan'
        $changes = @($document.resource_changes | Where-Object { $_.mode -eq 'managed' })
        $plannedAddresses = @($changes | ForEach-Object { $_['address'] } | Sort-Object)
        if ($document.errored -or -not $document.complete -or
            @(Compare-Object ($script:BootstrapResourceAddresses | Sort-Object) $plannedAddresses).Count -ne 0) {
            throw "Plan lỗi/chưa đầy đủ hoặc chứa resources ngoài bootstrap. Các địa chỉ nhận được: $($plannedAddresses -join ', ')."
        }
        foreach ($change in $changes) {
            if (($change.change.actions -join ',') -notin @('create', 'no-op')) { throw 'Create chỉ nhận thêm mới/no-op; không sửa, replace hoặc xóa tài nguyên hiện có.' }
        }
        if ($plan.Code -eq 2) {
            if (-not $document.applyable) { throw 'Saved plan không thể apply.' }
            Write-Host '[REVIEW] Plan phía trên chỉ gồm sáu resources bootstrap. Apply sẽ thực thi ngay saved plan.'
            if (-not $Approve) {
                $answer = Read-Host "Nhập đúng tên bucket '$($Context.Inputs.state_bucket_name)' để apply"
                if ($answer -cne $Context.Inputs.state_bucket_name) { throw 'Đã dừng trước apply; giữ plan và state để review.' }
            }
            if ((Get-BootstrapSourceFingerprint $Context) -cne $fingerprint) { throw 'Code/inputs/lock thay đổi sau plan; tạo và review plan mới.' }
            $null = Invoke-BootstrapCommand terraform @('apply', '-input=false', '-lock-timeout=30s', '-no-color', $planName)
        }
    }
    finally {
        if ($moved) {
            if (Test-Path -LiteralPath $backendPath) { throw 'Có backend.tf mới xuất hiện; giữ cả hai file để đối chiếu, không ghi đè.' }
            Move-Item -LiteralPath $disabledPath -Destination $backendPath -ErrorAction Stop
        }
    }
    Move-BootstrapState $Context
}

function Connect-BootstrapDeployment {
    param([hashtable]$Context)
    Assert-BootstrapBackendTarget $Context
    $backend = Get-BootstrapBackendMetadata $Context
    if ((Read-BootstrapLocalState $Context) -and (-not $backend -or $backend.type -ne 's3')) {
        throw 'Đang có state local chứa resources. Dùng Migrate, không Connect để bỏ qua state này.'
    }
    $null = Get-BootstrapRemoteObject $Context
    Initialize-BootstrapBackendFiles $Context
    $null = Invoke-BootstrapCommand terraform @('init', '-backend-config=backend.hcl', '-input=false', '-lockfile=readonly', '-no-color')
    Test-BootstrapDeployment $Context
}
