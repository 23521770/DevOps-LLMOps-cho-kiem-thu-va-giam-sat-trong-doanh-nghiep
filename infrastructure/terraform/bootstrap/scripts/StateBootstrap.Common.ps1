# Các hàm dùng chung; chạy Invoke-StateBootstrap.ps1 thay vì gọi trực tiếp file này.
Set-StrictMode -Version Latest

$script:BootstrapStateKey = 'nt548/bootstrap/terraform.tfstate'
$script:BootstrapResourceAddresses = @(
    'aws_s3_bucket.state',
    'aws_s3_bucket_ownership_controls.state',
    'aws_s3_bucket_policy.tls',
    'aws_s3_bucket_public_access_block.state',
    'aws_s3_bucket_server_side_encryption_configuration.state',
    'aws_s3_bucket_versioning.state'
)

function Invoke-BootstrapCommand {
    param([string]$Tool, [string[]]$Arguments, [switch]$Capture, [switch]$AllowFailure, [switch]$SensitiveOutput)
    # Giữ mã thoát của CLI; plan exit 2 là có thay đổi, không phải lỗi thực thi.
    $PSNativeCommandUseErrorActionPreference = $false
    $ErrorActionPreference = 'Continue'
    $global:LASTEXITCODE = 0
    if ($Capture) {
        $lines = @(& $Tool @Arguments 2>&1)
        $code = $LASTEXITCODE
        $result = @{ Code = $code; Text = (($lines | ForEach-Object { $_.ToString() }) -join "`n") }
    }
    else {
        # Không thu output vào biến khi Terraform đang hỏi xác nhận migration.
        & $Tool @Arguments | Out-Host
        $result = @{ Code = $LASTEXITCODE; Text = '' }
    }
    if ($result.Code -ne 0 -and -not $AllowFailure) {
        if ($SensitiveOutput) { throw "$Tool thất bại (exit $($result.Code)); không in output có thể chứa state/plan vào log." }
        throw "$Tool thất bại (exit $($result.Code)). $($result.Text)"
    }
    return $result
}

function ConvertFrom-BootstrapJson {
    param([string]$Text, [string]$Source)
    try { return ConvertFrom-Json -InputObject $Text -AsHashtable -ErrorAction Stop }
    catch { throw "Không đọc được JSON từ $Source. Không in nội dung state/plan ra log." }
}

function Read-BootstrapInputs {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw 'Chưa có bootstrap.tfvars. Chạy -Action Prepare rồi điền bốn giá trị.'
    }
    $values = @{}
    foreach ($line in [IO.File]::ReadAllLines($Path)) {
        if ($line -match '^\s*(#.*)?$') { continue }
        # Chỉ nhận bốn chuỗi literal của mẫu trong repo; không tự đoán biểu thức HCL.
        if ($line -notmatch '^\s*(aws_region|aws_account_id|state_bucket_name|owner)\s*=\s*("(?:[^"\\]|\\.)*")\s*(?:#.*)?$') {
            throw 'bootstrap.tfvars chỉ hỗ trợ bốn chuỗi một dòng như file mẫu; bỏ biến thừa/biểu thức HCL.'
        }
        $name = $Matches[1]
        $literal = $Matches[2]
        if ($values.ContainsKey($name)) { throw "Biến $name bị khai báo lặp trong bootstrap.tfvars." }
        try { $values[$name] = ConvertFrom-Json -InputObject $literal -ErrorAction Stop }
        catch { throw "Chuỗi của biến $name không hợp lệ." }
    }
    foreach ($name in @('aws_region', 'aws_account_id', 'state_bucket_name', 'owner')) {
        if (-not $values.ContainsKey($name)) { throw "Thiếu biến $name trong bootstrap.tfvars." }
        if ($values[$name] -match '\$\{|%\{') { throw "Biến $name phải là giá trị tĩnh, không dùng nội suy HCL." }
    }
    if ($values.aws_account_id -notmatch '^[0-9]{12}$' -or $values.aws_account_id -eq '000000000000') {
        throw 'aws_account_id phải là Account gồm 12 chữ số; không dùng UserId hoặc ARN.'
    }
    if ($values.aws_region -notmatch '^[a-z]{2}(-[a-z]+)+-[0-9]+$') { throw 'aws_region chưa đúng định dạng.' }
    $bucket = $values.state_bucket_name
    if ($bucket.Length -lt 3 -or $bucket.Length -gt 63 -or $bucket -notmatch '^[a-z0-9][a-z0-9-]*[a-z0-9]$' -or
        $bucket -match '^(xn--|sthree-|amzn-s3-demo-)' -or $bucket -match '(-s3alias|--ol-s3|--x-s3|--table-s3|-an)$') {
        throw 'Tên bucket phải hợp lệ cho S3 shared namespace: chữ thường, số, dấu gạch nối; không dùng hậu tố dành riêng.'
    }
    if ($values.owner.Trim().Length -lt 2 -or $values.owner.Length -gt 128) { throw 'owner cần dài 2–128 ký tự.' }
    return $values
}

function Assert-BootstrapEnvironment {
    param([hashtable]$Context)
    foreach ($variable in @(Get-ChildItem Env:)) {
        if (($variable.Name -eq 'TF_DATA_DIR' -or $variable.Name -match '^TF_CLI_ARGS($|_)') -and $variable.Value) {
            throw "Bỏ biến $($variable.Name) cho phiên chạy này để script dùng đúng backend và tham số đã review."
        }
    }
    if ($env:TF_WORKSPACE -and $env:TF_WORKSPACE -ne 'default') { throw 'Bootstrap chỉ dùng workspace default.' }
    $workspacePath = Join-Path $Context.Root '.terraform/environment'
    if ((Test-Path -LiteralPath $workspacePath) -and [IO.File]::ReadAllText($workspacePath).Trim() -ne 'default') {
        throw 'Thư mục hiện tại đang chọn workspace khác default; đối chiếu state trước khi tiếp tục.'
    }
    foreach ($tool in @('terraform', 'aws')) { $null = Get-Command $tool -ErrorAction Stop }
    $versionResult = Invoke-BootstrapCommand terraform @('version', '-json') -Capture
    $version = ConvertFrom-BootstrapJson $versionResult.Text 'terraform version'
    if ($version.terraform_version -notmatch '^1\.16\.[0-9]+$') { throw 'Dùng Terraform 1.16.x theo versions.tf; bản đã chọn là 1.16.6.' }
    $awsVersion = Invoke-BootstrapCommand aws @('--version') -Capture
    if ($awsVersion.Text -notmatch 'aws-cli/2\.') { throw 'Script cần AWS CLI v2.' }
    $identityResult = Invoke-BootstrapCommand aws @('sts', 'get-caller-identity', '--region', $Context.Inputs.aws_region, '--output', 'json', '--no-cli-pager') -Capture
    $identity = ConvertFrom-BootstrapJson $identityResult.Text 'STS'
    if ($identity.Account -cne $Context.Inputs.aws_account_id) { throw 'Danh tính AWS hiện tại không thuộc Account ID trong bootstrap.tfvars. Kiểm tra profile/session.' }
    if ($identity.Arn -notmatch '^arn:aws:') { throw 'Script hiện hỗ trợ AWS standard partition; không dùng cho China hoặc GovCloud.' }
    Write-Host '[OK] Toolchain và AWS Account khớp cấu hình.'
}

function Invoke-BootstrapS3 {
    param([hashtable]$Context, [string]$Operation, [string[]]$Extra = @(), [switch]$AllowFailure)
    $arguments = @('s3api', $Operation, '--bucket', $Context.Inputs.state_bucket_name,
        '--expected-bucket-owner', $Context.Inputs.aws_account_id, '--region', $Context.Inputs.aws_region,
        '--output', 'json', '--no-cli-pager') + $Extra
    return Invoke-BootstrapCommand aws $arguments -Capture -AllowFailure:$AllowFailure
}

function Get-BootstrapS3Json {
    param([hashtable]$Context, [string]$Operation)
    $result = Invoke-BootstrapS3 $Context $Operation
    return ConvertFrom-BootstrapJson $result.Text $Operation
}

function Test-BootstrapMissingObject {
    param([hashtable]$Result)
    # AccessDenied/403 không chứng minh bucket hoặc state chưa tồn tại.
    return $Result.Code -ne 0 -and $Result.Text -match '\((404|NoSuchBucket|NoSuchKey|NotFound)\)'
}

function Get-BootstrapRemoteObject {
    param([hashtable]$Context, [switch]$AllowMissing)
    $result = Invoke-BootstrapS3 $Context 'head-object' @('--key', $script:BootstrapStateKey) -AllowFailure
    if ($result.Code -ne 0) {
        if ($AllowMissing -and (Test-BootstrapMissingObject $result)) { return $null }
        throw "Không đọc được object state đích (exit $($result.Code)). $($result.Text)"
    }
    return ConvertFrom-BootstrapJson $result.Text 'head-object'
}

function Assert-BootstrapBucket {
    param([hashtable]$Context)
    $null = Invoke-BootstrapS3 $Context 'head-bucket'
    $location = Get-BootstrapS3Json $Context 'get-bucket-location'
    $region = $location.LocationConstraint
    if (-not $region) { $region = 'us-east-1' }
    if ($region -eq 'EU') { $region = 'eu-west-1' }
    if ($region -cne $Context.Inputs.aws_region) { throw 'Region thực tế của bucket không khớp cấu hình.' }
    $versioning = Get-BootstrapS3Json $Context 'get-bucket-versioning'
    if ($versioning.Status -ne 'Enabled') { throw 'Bucket chưa bật versioning.' }
    $encryption = Get-BootstrapS3Json $Context 'get-bucket-encryption'
    if (@($encryption.ServerSideEncryptionConfiguration.Rules | Where-Object { $_.ApplyServerSideEncryptionByDefault.SSEAlgorithm -eq 'AES256' }).Count -eq 0) {
        throw 'Mã hóa mặc định của bucket chưa phải SSE-S3/AES256.'
    }
    $public = (Get-BootstrapS3Json $Context 'get-public-access-block').PublicAccessBlockConfiguration
    foreach ($flag in @('BlockPublicAcls', 'IgnorePublicAcls', 'BlockPublicPolicy', 'RestrictPublicBuckets')) {
        if ($public[$flag] -ne $true) { throw "Cờ chặn public $flag chưa bật." }
    }
    $ownership = Get-BootstrapS3Json $Context 'get-bucket-ownership-controls'
    if (@($ownership.OwnershipControls.Rules | Where-Object { $_.ObjectOwnership -eq 'BucketOwnerEnforced' }).Count -eq 0) {
        throw 'Bucket chưa dùng BucketOwnerEnforced.'
    }
    $policyText = (Get-BootstrapS3Json $Context 'get-bucket-policy').Policy
    $policy = ConvertFrom-BootstrapJson $policyText 'bucket policy'
    $bucketArn = "arn:aws:s3:::$($Context.Inputs.state_bucket_name)"
    $deny = @($policy.Statement | Where-Object {
        $_.Effect -eq 'Deny' -and $_.Principal -eq '*' -and @($_.Action) -contains 's3:*' -and
        @($_.Resource) -contains $bucketArn -and @($_.Resource) -contains "$bucketArn/*" -and
        $_.Condition -and $_.Condition.Bool -and
        "$($_.Condition.Bool['aws:SecureTransport'])" -ieq 'false' -and
        "$($_.Condition.Bool['aws:PrincipalIsAWSService'])" -ieq 'false' -and
        $_.Condition.Count -eq 1 -and $_.Condition.Bool.Count -eq 2
    })
    if ($deny.Count -eq 0) { throw 'Thiếu policy Deny HTTP đúng phạm vi bucket/object và ngoại lệ AWS service.' }
    Write-Host '[OK] Owner, region, versioning, AES256, chặn public, ownership và HTTPS policy.'
}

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
    $repository = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../../../..'))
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
