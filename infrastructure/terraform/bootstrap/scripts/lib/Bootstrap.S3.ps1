# Đọc và kiểm owner, encryption, versioning, policy và object state trên S3.
# Thư viện nội bộ, được nạp qua file Common; không chạy riêng.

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
