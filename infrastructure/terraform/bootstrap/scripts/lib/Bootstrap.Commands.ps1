# Gọi CLI, giữ mã thoát và đọc JSON; không thực hiện workflow khi nạp file.
# Thư viện nội bộ, được nạp qua file Common; không chạy riêng.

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
