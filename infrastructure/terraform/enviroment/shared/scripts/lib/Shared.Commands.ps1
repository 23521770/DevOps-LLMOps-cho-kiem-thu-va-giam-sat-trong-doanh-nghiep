# Gọi Terraform/AWS CLI và giữ mã thoát; không nạp output nhạy cảm vào log.
# Thư viện nội bộ, được nạp qua file Common; không chạy riêng.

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

function Invoke-SharedAws {
    param([string]$Tool, [string[]]$Arguments)
    $PSNativeCommandUseErrorActionPreference = $false
    $ErrorActionPreference = 'Continue'
    $global:LASTEXITCODE = 0
    $lines = @(& $Tool @Arguments 2>&1)
    if ($LASTEXITCODE -ne 0) { throw "AWS CLI $($Arguments[0]) thất bại (exit $LASTEXITCODE); không in output JSON ra log." }
    return (($lines | ForEach-Object { $_.ToString() }) -join "`n")
}
