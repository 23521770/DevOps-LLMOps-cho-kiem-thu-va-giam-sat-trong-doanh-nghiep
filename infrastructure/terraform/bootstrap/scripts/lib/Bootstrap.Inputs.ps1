# Đọc inputs bootstrap và kiểm môi trường/account trước khi thao tác.
# Thư viện nội bộ, được nạp qua file Common; không chạy riêng.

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
