#requires -Version 7.2
# Chạy trong pwsh -NoProfile; mọi lời gọi aws/terraform được thay bằng mô phỏng trong process này.
[CmdletBinding()]
param([switch]$InternalIsolatedRun)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
# Luôn cô lập mocks và env; chạy file trực tiếp cũng không làm đổi phiên AWS của người dùng.
if ($MyInvocation.InvocationName -eq '.') { throw 'Không dot-source bộ test. Chạy bằng pwsh -NoProfile -File như README.' }
if (-not $InternalIsolatedRun) {
    $powerShellExecutable = (Get-Process -Id $PID).Path
    & $powerShellExecutable -NoLogo -NoProfile -File $PSCommandPath -InternalIsolatedRun
    exit $LASTEXITCODE
}
$entry = Join-Path $PSScriptRoot '../scripts/Invoke-StateBootstrap.ps1'
$sourceRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).ProviderPath
$testRoot = Join-Path ([IO.Path]::GetTempPath()) ('nt548-bootstrap-script-tests-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $testRoot
$script:passed = 0
$script:failed = 0
$script:caseNumber = 0

# Không dùng credentials hoặc các tham số Terraform của phiên người vận hành.
Get-ChildItem Env: | Where-Object { $_.Name -match '^(AWS_|TF_)' } | ForEach-Object { Remove-Item -LiteralPath "Env:$($_.Name)" }
$env:AWS_EC2_METADATA_DISABLED = 'true'
$env:AWS_CONFIG_FILE = Join-Path $testRoot 'no-aws-config'
$env:AWS_SHARED_CREDENTIALS_FILE = Join-Path $testRoot 'no-aws-credentials'

function Assert-True {
    param([bool]$Condition, [string]$Message)
    if (-not $Condition) { throw $Message }
}

function Write-TestJson {
    param([string]$Path, $Value)
    [IO.File]::WriteAllText($Path, ($Value | ConvertTo-Json -Depth 40), [Text.UTF8Encoding]::new($false))
}

function New-TestState {
    param([int]$Count = 6, [switch]$OtherLineage)
    $types = @('aws_s3_bucket', 'aws_s3_bucket_ownership_controls', 'aws_s3_bucket_policy',
        'aws_s3_bucket_public_access_block', 'aws_s3_bucket_server_side_encryption_configuration', 'aws_s3_bucket_versioning')
    $resources = @()
    foreach ($type in $types | Select-Object -First $Count) {
        $resources += @{ mode = 'managed'; type = $type; name = $(if ($type -eq 'aws_s3_bucket_policy') { 'tls' } else { 'state' });
            instances = @(@{ attributes = @{ id = 'nt548-test-state-a1b2'; bucket = 'nt548-test-state-a1b2' } }) }
    }
    return @{ version = 4; lineage = $(if ($OtherLineage) { 'changed-lineage' } else { 'fixture-lineage' }); serial = 3; resources = $resources; outputs = @{} }
}

function Write-TestBackendMetadata {
    $directory = Join-Path $global:BootstrapMock.Root '.terraform'
    $null = New-Item -ItemType Directory -Path $directory -Force
    Write-TestJson (Join-Path $directory 'terraform.tfstate') @{ backend = @{ type = 's3'; config = @{
                bucket = 'nt548-test-state-a1b2'; key = 'nt548/bootstrap/terraform.tfstate'; region = 'ap-southeast-1';
                allowed_account_ids = @('111122223333'); encrypt = $true; use_lockfile = $true } } }
}

function New-TestFixture {
    $script:caseNumber++
    $root = Join-Path $testRoot "case $script:caseNumber"
    $null = New-Item -ItemType Directory -Path $root
    Get-ChildItem -LiteralPath $sourceRoot -File -Force | Where-Object {
        $_.Extension -eq '.tf' -or $_.Name -like '*.example' -or $_.Name -eq '.terraform.lock.hcl'
    } | ForEach-Object { [IO.File]::Copy($_.FullName, (Join-Path $root $_.Name), $false) }
    # Mô phỏng repo đã commit backend.tf sau buổi bootstrap đầu tiên.
    if (-not (Test-Path -LiteralPath (Join-Path $root 'backend.tf'))) {
        [IO.File]::Copy((Join-Path $root 'backend.tf.example'), (Join-Path $root 'backend.tf'), $false)
    }
    [IO.File]::WriteAllText((Join-Path $root 'bootstrap.tfvars'), @'
aws_region        = "ap-southeast-1"
aws_account_id    = "111122223333"
state_bucket_name = "nt548-test-state-a1b2"
owner             = "test-owner"
'@)
    $global:BootstrapMock = @{
        Root = $root; Calls = [Collections.Generic.List[object]]::new(); BucketExists = $true; RemoteExists = $true;
        IdentityAccount = '111122223333'; HeadBucketCode = 0; HeadObjectCode = 0; VerifyPlanCode = 0;
        PublicEnabled = $true; Encryption = 'AES256'; HttpsPolicy = $true; UnsafePlan = $false;
        ShowFails = $false; PartialApply = $false; ChangedLineage = $false; ChangedBinding = $false;
        ChangeInputsAfterPlan = $false; SkipMigrationCopy = $false; PullFails = $false
    }
    return $root
}

function Add-TestCommand {
    param([string]$Tool, [object[]]$Arguments)
    $global:BootstrapMock.Calls.Add(@{ Tool = $Tool; Arguments = @($Arguments); Profile = $env:AWS_PROFILE })
    $global:LASTEXITCODE = 0
}

function global:aws {
    Add-TestCommand 'aws' $args
    $mock = $global:BootstrapMock
    if ($args[0] -eq '--version') { 'aws-cli/2.38.1 mock-only'; return }
    if ($args[0] -eq 'sts') {
        @{ Account = $mock.IdentityAccount; UserId = 'AIDATEST'; Arn = 'arn:aws:iam::111122223333:user/test' } | ConvertTo-Json -Compress
        return
    }
    $operation = $args[1]
    switch ($operation) {
        'head-bucket' {
            if ($mock.HeadBucketCode -ne 0) { $global:LASTEXITCODE = 254; 'An error occurred (403) when calling HeadBucket'; return }
            if (-not $mock.BucketExists) { $global:LASTEXITCODE = 254; 'An error occurred (404) when calling HeadBucket'; return }
            '{}'
        }
        'get-bucket-location' { '{"LocationConstraint":"ap-southeast-1"}' }
        'get-bucket-versioning' { '{"Status":"Enabled"}' }
        'get-bucket-encryption' { @{ ServerSideEncryptionConfiguration = @{ Rules = @(@{ ApplyServerSideEncryptionByDefault = @{ SSEAlgorithm = $mock.Encryption } }) } } | ConvertTo-Json -Depth 8 -Compress }
        'get-public-access-block' { @{ PublicAccessBlockConfiguration = @{ BlockPublicAcls = $mock.PublicEnabled; IgnorePublicAcls = $true; BlockPublicPolicy = $true; RestrictPublicBuckets = $true } } | ConvertTo-Json -Compress }
        'get-bucket-ownership-controls' { '{"OwnershipControls":{"Rules":[{"ObjectOwnership":"BucketOwnerEnforced"}]}}' }
        'get-bucket-policy' {
            $statements = @()
            if ($mock.HttpsPolicy) {
                $statements += @{ Effect = 'Deny'; Principal = '*'; Action = 's3:*'; Resource = @('arn:aws:s3:::nt548-test-state-a1b2', 'arn:aws:s3:::nt548-test-state-a1b2/*');
                    Condition = @{ Bool = @{ 'aws:SecureTransport' = 'false'; 'aws:PrincipalIsAWSService' = 'false' } } }
            }
            @{ Policy = (@{ Version = '2012-10-17'; Statement = $statements } | ConvertTo-Json -Depth 10 -Compress) } | ConvertTo-Json -Compress
        }
        'head-object' {
            if ($mock.HeadObjectCode -ne 0) { $global:LASTEXITCODE = 254; 'An error occurred (403) when calling HeadObject'; return }
            if (-not $mock.RemoteExists) { $global:LASTEXITCODE = 254; 'An error occurred (404) when calling HeadObject'; return }
            '{"ContentLength":11808,"VersionId":"fixture-version","ServerSideEncryption":"AES256"}'
        }
        default { throw "Test chưa mô phỏng AWS operation: $operation" }
    }
}

function global:terraform {
    Add-TestCommand 'terraform' $args
    $mock = $global:BootstrapMock
    switch ($args[0]) {
        'version' { '{"terraform_version":"1.16.6","platform":"mock"}' }
        'init' {
            if ($args -contains '-migrate-state') {
                Assert-True ($mock.RemoteExists -eq $false) 'Migration không được ghi đè remote state.'
                $mock.RemoteExists = -not $mock.SkipMigrationCopy
                Write-TestBackendMetadata
            }
            elseif ($args -contains '-backend-config=backend.hcl') { Write-TestBackendMetadata }
            else {
                Assert-True (-not (Test-Path -LiteralPath (Join-Path $mock.Root 'backend.tf'))) 'Init local phải tạm cất backend.tf.'
            }
            'Terraform has been successfully initialized!'
        }
        'workspace' { 'default' }
        'fmt' { }
        'validate' { 'Success! The configuration is valid.' }
        'plan' {
            $outputArgument = @($args | Where-Object { $_ -like '-out=*' })
            if ($outputArgument.Count -gt 0) {
                [IO.File]::WriteAllText((Join-Path $mock.Root $outputArgument[0].Substring(5)), 'mock-plan-not-a-real-terraform-plan')
                $global:LASTEXITCODE = 2
                'Plan: 6 to add, 0 to change, 0 to destroy.'
            }
            else {
                $global:LASTEXITCODE = $mock.VerifyPlanCode
                if ($mock.VerifyPlanCode -eq 0) { 'No changes. Your infrastructure matches the configuration.' }
                elseif ($mock.VerifyPlanCode -eq 2) { 'Plan: 0 to add, 1 to change, 0 to destroy.' }
                else { 'Error: mock provider failure' }
            }
        }
        'show' {
            if ($mock.ShowFails) { $global:LASTEXITCODE = 1; 'Error: mock schema failure'; return }
            if ($mock.ChangeInputsAfterPlan) { [IO.File]::AppendAllText((Join-Path $mock.Root 'bootstrap.tfvars'), "`n# thay đổi trong lúc review`n") }
            $changes = @((New-TestState).resources | ForEach-Object {
                    @{ mode = 'managed'; address = "$($_.type).$($_.name)"; change = @{ actions = $(if ($mock.UnsafePlan) { @('delete', 'create') } else { @('create') }) } }
                })
            @{ errored = $false; complete = $true; applyable = $true; resource_changes = $changes } | ConvertTo-Json -Depth 12 -Compress
        }
        'apply' {
            $mock.BucketExists = $true
            if ($mock.PartialApply) {
                Write-TestJson (Join-Path $mock.Root 'terraform.tfstate') (New-TestState -Count 3)
                $global:LASTEXITCODE = 1
                'Error: mock apply interrupted after three resources'
            }
            else { Write-TestJson (Join-Path $mock.Root 'terraform.tfstate') (New-TestState); 'Apply complete! Resources: 6 added, 0 changed, 0 destroyed.' }
        }
        'state' {
            if ($args[1] -eq 'list') { (New-TestState).resources | ForEach-Object { "$($_.type).$($_.name)" } }
            elseif ($args[1] -eq 'pull') {
                if ($mock.PullFails) { $global:LASTEXITCODE = 1; 'SENSITIVE_STATE_FIXTURE'; return }
                $state = New-TestState -Count $(if ($mock.SkipMigrationCopy) { 0 } else { 6 }) -OtherLineage:$mock.ChangedLineage
                if ($mock.ChangedBinding) { $state.resources[0].instances[0].attributes.id = 'different-resource-id' }
                $state | ConvertTo-Json -Depth 20 -Compress
            }
            else { throw 'Test chưa mô phỏng state command này.' }
        }
        default { throw "Test chưa mô phỏng Terraform command: $($args[0])" }
    }
}

function Invoke-TestEntry {
    param([string]$Action = 'Verify', [switch]$Approve, [Alias('Profile')][string]$AwsProfile, [string]$BackupDirectory = (Join-Path $testRoot 'backups'))
    $lines = @(& $entry -Action $Action -BootstrapPath $global:BootstrapMock.Root -BackupDirectory $BackupDirectory -AwsProfile $AwsProfile -Approve:$Approve *>&1)
    return @{ Code = $LASTEXITCODE; Text = (($lines | ForEach-Object { $_.ToString() }) -join "`n") }
}

function Get-TestCalls {
    param([string]$Tool, [string]$FirstArgument)
    return ,@($global:BootstrapMock.Calls | Where-Object { $_.Tool -eq $Tool -and $_.Arguments[0] -eq $FirstArgument })
}

function Test-Case {
    param([string]$Name, [scriptblock]$Body)
    try {
        $null = New-TestFixture
        & $Body
        $script:passed++
        Write-Host "PASS $Name"
    }
    catch {
        $script:failed++
        Write-Host "FAIL $Name -- $($_.Exception.Message)"
    }
}

Test-Case 'Prepare giữ nguyên inputs và không gọi CLI' {
    $path = Join-Path $global:BootstrapMock.Root 'bootstrap.tfvars'
    $before = (Get-FileHash -LiteralPath $path).Hash
    $result = Invoke-TestEntry Prepare
    Assert-True ($result.Code -eq 0) $result.Text
    Assert-True ($before -eq (Get-FileHash -LiteralPath $path).Hash) 'Inputs bị ghi đè.'
    Assert-True ($global:BootstrapMock.Calls.Count -eq 0) 'Prepare không cần AWS hoặc Terraform.'
}

Test-Case 'Chặn UserId trước mọi lời gọi AWS' {
    $path = Join-Path $global:BootstrapMock.Root 'bootstrap.tfvars'
    [IO.File]::WriteAllText($path, ([IO.File]::ReadAllText($path).Replace('111122223333', 'AIDAEXAMPLEUSERID')))
    $result = Invoke-TestEntry
    Assert-True ($result.Code -eq 1 -and $result.Text -match '12 chữ số') $result.Text
    Assert-True ($global:BootstrapMock.Calls.Count -eq 0) 'Không được gọi CLI khi inputs sai.'
}

Test-Case 'Sai account dừng trước init/apply' {
    $global:BootstrapMock.IdentityAccount = '999900001111'
    $result = Invoke-TestEntry Connect
    Assert-True ($result.Code -eq 1 -and $result.Text -match 'không thuộc Account') $result.Text
    Assert-True ((Get-TestCalls terraform init).Count -eq 0) 'Đã init với account sai.'
}

Test-Case 'Verify thành công khi backend/config/plan khớp' {
    Write-TestBackendMetadata
    $result = Invoke-TestEntry
    Assert-True ($result.Code -eq 0 -and $result.Text -match 'No changes') $result.Text
    Assert-True ((Get-TestCalls terraform apply).Count -eq 0) 'Verify không được apply.'
}

Test-Case 'Verify phân biệt plan exit 2 với No changes' {
    Write-TestBackendMetadata
    $global:BootstrapMock.VerifyPlanCode = 2
    $result = Invoke-TestEntry
    Assert-True ($result.Code -eq 1 -and $result.Text -match 'exit 2') $result.Text
    Assert-True ((Get-TestCalls terraform apply).Count -eq 0) 'Không tự apply drift.'
}

Test-Case 'Verify không biến lỗi provider thành PASS' {
    Write-TestBackendMetadata
    $global:BootstrapMock.VerifyPlanCode = 1
    $result = Invoke-TestEntry
    Assert-True ($result.Code -eq 1 -and $result.Text -match 'thất bại') $result.Text
}

Test-Case 'Chặn public flag bị tắt' {
    Write-TestBackendMetadata
    $global:BootstrapMock.PublicEnabled = $false
    $result = Invoke-TestEntry
    Assert-True ($result.Code -eq 1 -and $result.Text -match 'BlockPublicAcls') $result.Text
    Assert-True ((Get-TestCalls terraform plan).Count -eq 0) 'Không plan khi guard AWS chưa đạt.'
}

Test-Case 'Chặn encryption khác baseline' {
    Write-TestBackendMetadata
    $global:BootstrapMock.Encryption = 'aws:kms'
    $result = Invoke-TestEntry
    Assert-True ($result.Code -eq 1 -and $result.Text -match 'AES256') $result.Text
}

Test-Case 'Chặn thiếu HTTPS deny policy' {
    Write-TestBackendMetadata
    $global:BootstrapMock.HttpsPolicy = $false
    $result = Invoke-TestEntry
    Assert-True ($result.Code -eq 1 -and $result.Text -match 'Deny HTTP') $result.Text
}

Test-Case 'Clone mới Connect vào state hiện có, không apply' {
    $result = Invoke-TestEntry Connect
    Assert-True ($result.Code -eq 0) $result.Text
    Assert-True ((Get-TestCalls terraform init).Count -eq 1) 'Connect phải init backend.'
    Assert-True ((Get-TestCalls terraform apply).Count -eq 0) 'Connect không được tạo lại bucket.'
    Assert-True ((Get-TestCalls terraform init)[0].Arguments -notcontains '-migrate-state') 'Connect không migrate state local.'
}

Test-Case 'Connect không bỏ qua state local đang có resources' {
    Write-TestJson (Join-Path $global:BootstrapMock.Root 'terraform.tfstate') (New-TestState)
    $result = Invoke-TestEntry Connect
    Assert-True ($result.Code -eq 1 -and $result.Text -match 'Dùng Migrate') $result.Text
    Assert-True ((Get-TestCalls terraform init).Count -eq 0) 'Không được init bỏ qua state local.'
}

Test-Case 'Create dừng nếu root đã dùng S3' {
    Write-TestBackendMetadata
    $result = Invoke-TestEntry Create -Approve
    Assert-True ($result.Code -eq 1 -and $result.Text -match 'Root đã dùng S3') $result.Text
    Assert-True ((Get-TestCalls terraform apply).Count -eq 0) 'Không được tạo lại bootstrap hiện có.'
}

Test-Case 'Không coi HeadBucket 403 là bucket chưa tồn tại' {
    $global:BootstrapMock.HeadBucketCode = 403
    $result = Invoke-TestEntry Create -Approve
    Assert-True ($result.Code -eq 1 -and $result.Text -match '403') $result.Text
    Assert-True ((Get-TestCalls terraform init).Count -eq 0) '403 phải dừng trước init/apply.'
}

Test-Case 'Không tạo bucket đã có nhưng thiếu state local' {
    $result = Invoke-TestEntry Create -Approve
    Assert-True ($result.Code -eq 1 -and $result.Text -match 'Bucket đã tồn tại') $result.Text
    Assert-True ((Get-TestCalls terraform apply).Count -eq 0) 'Không tự import/create bucket có sẵn.'
}

Test-Case 'Create đầy đủ từ repo đã có backend.tf' {
    $global:BootstrapMock.BucketExists = $false
    $global:BootstrapMock.RemoteExists = $false
    $backendPath = Join-Path $global:BootstrapMock.Root 'backend.tf'
    $backendHash = (Get-FileHash -LiteralPath $backendPath).Hash
    $result = Invoke-TestEntry Create -Approve
    Assert-True ($result.Code -eq 0) $result.Text
    Assert-True ((Get-TestCalls terraform apply).Count -eq 1) 'Create phải apply đúng một lần.'
    Assert-True ($backendHash -eq (Get-FileHash -LiteralPath $backendPath).Hash) 'backend.tf không được thay nội dung.'
    Assert-True (-not (Test-Path -LiteralPath "$backendPath.bootstrap-disabled")) 'Phải khôi phục backend.tf.'
    Assert-True ($result.Text -match 'Backup khớp SHA-256' -and $result.Text -match 'giữ nguyên lineage') 'Thiếu backup hoặc kiểm chứng migration.'
    Assert-True (@($global:BootstrapMock.Calls | Where-Object { $_.Arguments -contains '-force-copy' -or $_.Arguments -contains '-reconfigure' -or $_.Arguments -contains '-lock=false' }).Count -eq 0) 'Không dùng cờ bỏ bảo vệ state.'
}

Test-Case 'Lỗi provider trước apply vẫn khôi phục backend.tf' {
    $global:BootstrapMock.BucketExists = $false
    $global:BootstrapMock.RemoteExists = $false
    $global:BootstrapMock.ShowFails = $true
    $path = Join-Path $global:BootstrapMock.Root 'backend.tf'
    $before = (Get-FileHash -LiteralPath $path).Hash
    $result = Invoke-TestEntry Create -Approve
    Assert-True ($result.Code -eq 1) 'Phải báo lỗi show schema.'
    Assert-True ($before -eq (Get-FileHash -LiteralPath $path).Hash) 'Backend không được mất khi lỗi.'
    Assert-True ((Get-TestCalls terraform apply).Count -eq 0) 'Không apply nếu chưa đọc được plan.'
}

Test-Case 'Create từ chối plan replace/delete' {
    $global:BootstrapMock.BucketExists = $false
    $global:BootstrapMock.RemoteExists = $false
    $global:BootstrapMock.UnsafePlan = $true
    $result = Invoke-TestEntry Create -Approve
    Assert-True ($result.Code -eq 1 -and $result.Text -match 'không sửa, replace hoặc xóa') $result.Text
    Assert-True ((Get-TestCalls terraform apply).Count -eq 0) 'Không apply plan phá hủy.'
}

Test-Case 'Giữ state khi apply dở, rồi tiếp tục được lần sau' {
    $global:BootstrapMock.BucketExists = $false
    $global:BootstrapMock.RemoteExists = $false
    $global:BootstrapMock.PartialApply = $true
    $first = Invoke-TestEntry Create -Approve
    Assert-True ($first.Code -eq 1) 'Lần đầu phải báo apply thất bại.'
    Assert-True (Test-Path -LiteralPath (Join-Path $global:BootstrapMock.Root 'terraform.tfstate')) 'State dở phải được giữ.'
    $global:BootstrapMock.PartialApply = $false
    $second = Invoke-TestEntry Create -Approve
    Assert-True ($second.Code -eq 0) $second.Text
}

Test-Case 'Migrate không ghi đè state đích đã có' {
    $path = Join-Path $global:BootstrapMock.Root 'terraform.tfstate'
    Write-TestJson $path (New-TestState)
    $before = (Get-FileHash -LiteralPath $path).Hash
    $result = Invoke-TestEntry Migrate
    Assert-True ($result.Code -eq 1 -and $result.Text -match 'State đích đã tồn tại') $result.Text
    Assert-True ($before -eq (Get-FileHash -LiteralPath $path).Hash) 'State local bị thay đổi.'
    Assert-True ((Get-TestCalls terraform init).Count -eq 0) 'Không init migrate vào state đã có.'
}

Test-Case 'Migrate phát hiện lệch lineage sau copy' {
    Write-TestJson (Join-Path $global:BootstrapMock.Root 'terraform.tfstate') (New-TestState)
    $global:BootstrapMock.RemoteExists = $false
    $global:BootstrapMock.ChangedLineage = $true
    $result = Invoke-TestEntry Migrate
    Assert-True ($result.Code -eq 1 -and $result.Text -match 'Lineage/serial') $result.Text
    Assert-True ($result.Text -match 'Backup khớp SHA-256') 'Backup phải tạo trước migration.'
}

Test-Case 'Migrate lần hai chỉ verify backend S3 hiện có' {
    Write-TestBackendMetadata
    $result = Invoke-TestEntry Migrate
    Assert-True ($result.Code -eq 0) $result.Text
    Assert-True ((Get-TestCalls terraform init).Count -eq 0 -and (Get-TestCalls terraform apply).Count -eq 0) 'Không migrate hoặc apply lặp.'
}

Test-Case 'HeadObject 403 không được coi là state chưa có' {
    $global:BootstrapMock.HeadObjectCode = 403
    $result = Invoke-TestEntry Connect
    Assert-True ($result.Code -eq 1 -and $result.Text -match '403') $result.Text
    Assert-True ((Get-TestCalls terraform init).Count -eq 0) 'Không Connect khi chưa đọc được state đích.'
}

Test-Case 'backend.hcl sai key được giữ nguyên và bị chặn' {
    Write-TestBackendMetadata
    $path = Join-Path $global:BootstrapMock.Root 'backend.hcl'
    [IO.File]::WriteAllText($path, 'key = "wrong/key.tfstate"')
    $before = (Get-FileHash -LiteralPath $path).Hash
    $result = Invoke-TestEntry
    Assert-True ($result.Code -eq 1 -and $result.Text -match 'backend.hcl hiện có không khớp') $result.Text
    Assert-True ($before -eq (Get-FileHash -LiteralPath $path).Hash) 'Không ghi đè cấu hình sai để che lỗi.'
}

Test-Case 'Giữ đúng mã thoát của executable thật' {
    . (Join-Path $PSScriptRoot '../scripts/StateBootstrap.Common.ps1')
    $result = Invoke-BootstrapCommand pwsh @('-NoProfile', '-NonInteractive', '-Command', 'Write-Output fixture-only; exit 2') -Capture -AllowFailure
    Assert-True ($result.Code -eq 2 -and $result.Text.Trim() -eq 'fixture-only') 'Runner làm mất mã thoát hoặc stdout của native executable.'
    $streamed = Invoke-BootstrapCommand pwsh @('-NoProfile', '-NonInteractive', '-Command', 'exit 2') -AllowFailure
    Assert-True ($streamed.Code -eq 2) 'Runner làm mất mã thoát khi hiển thị output trực tiếp.'
}

Test-Case 'Connect dùng đúng profile và khôi phục profile cũ' {
    $env:AWS_PROFILE = 'profile-before-test'
    try {
        $result = Invoke-TestEntry Connect -Profile 'nhom5-fixture'
        Assert-True ($result.Code -eq 0) $result.Text
        Assert-True ((Get-TestCalls aws sts)[0].Profile -eq 'nhom5-fixture') 'STS chưa dùng profile yêu cầu.'
        Assert-True ($env:AWS_PROFILE -eq 'profile-before-test') 'Profile không được khôi phục.'
    }
    finally { Remove-Item -LiteralPath Env:AWS_PROFILE }
}

Test-Case 'Chặn workspace app trước mọi lời gọi CLI' {
    $env:TF_WORKSPACE = 'staging'
    try {
        $result = Invoke-TestEntry
        Assert-True ($result.Code -eq 1 -and $result.Text -match 'workspace default') $result.Text
        Assert-True ($global:BootstrapMock.Calls.Count -eq 0) 'Không chạy bootstrap trên workspace staging.'
    }
    finally { Remove-Item -LiteralPath Env:TF_WORKSPACE }
}

Test-Case 'Create chặn backend block trong file khác và khôi phục file gốc' {
    $global:BootstrapMock.BucketExists = $false
    $global:BootstrapMock.RemoteExists = $false
    [IO.File]::WriteAllText((Join-Path $global:BootstrapMock.Root 'another-backend.tf'), 'terraform { backend "s3" {} }')
    $result = Invoke-TestEntry Create -Approve
    Assert-True ($result.Code -eq 1 -and $result.Text -match 'Còn backend block') $result.Text
    Assert-True ((Get-TestCalls terraform init).Count -eq 0) 'Không init khi còn backend ngoài dự kiến.'
    Assert-True (Test-Path -LiteralPath (Join-Path $global:BootstrapMock.Root 'backend.tf')) 'Phải khôi phục backend.tf.'
}

Test-Case 'Không apply nếu inputs đổi sau plan' {
    $global:BootstrapMock.BucketExists = $false
    $global:BootstrapMock.RemoteExists = $false
    $global:BootstrapMock.ChangeInputsAfterPlan = $true
    $result = Invoke-TestEntry Create -Approve
    Assert-True ($result.Code -eq 1 -and $result.Text -match 'Code/inputs/lock thay đổi') $result.Text
    Assert-True ((Get-TestCalls terraform apply).Count -eq 0) 'Không apply saved plan sau khi source thay đổi.'
}

Test-Case 'Không tự xử lý file backend còn lại sau lần bị ngắt' {
    $path = Join-Path $global:BootstrapMock.Root 'backend.tf.bootstrap-disabled'
    [IO.File]::WriteAllText($path, 'fixture-backend-for-recovery')
    $result = Invoke-TestEntry Create -Approve
    Assert-True ($result.Code -eq 1 -and $result.Text -match 'khôi phục backend.tf') $result.Text
    Assert-True ([IO.File]::ReadAllText($path) -eq 'fixture-backend-for-recovery') 'Không được xóa bản backend cần khôi phục.'
}

Test-Case 'Connect không init nếu state đích trả 404' {
    $global:BootstrapMock.RemoteExists = $false
    $result = Invoke-TestEntry Connect
    Assert-True ($result.Code -eq 1 -and $result.Text -match '404') $result.Text
    Assert-True ((Get-TestCalls terraform init).Count -eq 0) 'Không khởi tạo state rỗng trên máy clone.'
}

Test-Case 'Backup bên trong root bootstrap bị từ chối' {
    Write-TestJson (Join-Path $global:BootstrapMock.Root 'terraform.tfstate') (New-TestState)
    $global:BootstrapMock.RemoteExists = $false
    $directory = Join-Path $global:BootstrapMock.Root 'local-backups'
    $result = Invoke-TestEntry Migrate -BackupDirectory $directory
    Assert-True ($result.Code -eq 1 -and $result.Text -match 'phải nằm ngoài') $result.Text
    Assert-True (-not (Test-Path -LiteralPath $directory)) 'Không tạo thư mục backup trong root.'
    Assert-True ((Get-TestCalls terraform init).Count -eq 0) 'Chưa có backup hợp lệ thì không migrate.'
}

Test-Case 'Backup vẫn chặn thư mục trong repo sau khi tách lib' {
    Write-TestJson (Join-Path $global:BootstrapMock.Root 'terraform.tfstate') (New-TestState)
    $global:BootstrapMock.RemoteExists = $false
    $repositoryRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../../..')).ProviderPath
    $directory = Join-Path $repositoryRoot ('must-not-create-backup-' + [guid]::NewGuid().ToString('N'))
    $result = Invoke-TestEntry Migrate -BackupDirectory $directory
    Assert-True ($result.Code -eq 1 -and $result.Text -match 'phải nằm ngoài') $result.Text
    Assert-True (-not (Test-Path -LiteralPath $directory)) 'Không được tạo thư mục backup trong repo.'
    Assert-True ((Get-TestCalls terraform init).Count -eq 0) 'Không migrate khi nơi backup bị chặn.'
}

Test-Case 'Entrypoint bootstrap vẫn nhận alias Profile cũ' {
    $output = @(& $entry -Action Connect -BootstrapPath $global:BootstrapMock.Root -Profile 'legacy-profile-fixture' *>&1)
    Assert-True ($LASTEXITCODE -eq 0) (($output | ForEach-Object { $_.ToString() }) -join [Environment]::NewLine)
    Assert-True ((Get-TestCalls aws sts)[0].Profile -eq 'legacy-profile-fixture') 'Alias Profile không còn được dùng cho STS.'
}

Test-Case 'Migration kiểm cả resource IDs ngoài lineage' {
    Write-TestJson (Join-Path $global:BootstrapMock.Root 'terraform.tfstate') (New-TestState)
    $global:BootstrapMock.RemoteExists = $false
    $global:BootstrapMock.ChangedBinding = $true
    $result = Invoke-TestEntry Migrate
    Assert-True ($result.Code -eq 1 -and $result.Text -match 'Resource mapping thay đổi') $result.Text
}

Test-Case 'Init thành công nhưng không copy state không được coi là migration PASS' {
    Write-TestJson (Join-Path $global:BootstrapMock.Root 'terraform.tfstate') (New-TestState)
    $global:BootstrapMock.RemoteExists = $false
    $global:BootstrapMock.SkipMigrationCopy = $true
    $result = Invoke-TestEntry Migrate
    Assert-True ($result.Code -eq 1 -and $result.Text -match 'chưa có đủ resource') $result.Text
    Assert-True ($result.Text -match 'Backup khớp SHA-256') 'Phải giữ backup khi không copy state.'
}

Test-Case 'Không đưa state thô vào log khi state pull lỗi' {
    Write-TestJson (Join-Path $global:BootstrapMock.Root 'terraform.tfstate') (New-TestState)
    $global:BootstrapMock.RemoteExists = $false
    $global:BootstrapMock.PullFails = $true
    $result = Invoke-TestEntry Migrate
    Assert-True ($result.Code -eq 1 -and $result.Text -match 'không in output') $result.Text
    Assert-True ($result.Text -notmatch 'SENSITIVE_STATE_FIXTURE') 'Output state bị lộ qua thông báo lỗi.'
}

Write-Host "`nKết quả: $script:passed passed, $script:failed failed. Fixture mô phỏng: $testRoot"
if ($script:failed -gt 0) { exit 1 }
exit 0
