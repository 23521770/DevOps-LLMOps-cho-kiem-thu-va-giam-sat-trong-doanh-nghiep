#requires -Version 7.2
<#
.SYNOPSIS
Kiểm tra công cụ local theo phần việc của đồ án, không kết nối Azure hoặc cluster.
.DESCRIPTION
Mặc định kiểm tra Bootstrap. Python, Containers và Kubernetes chỉ kiểm công cụ
cho phần tương ứng; All gom tất cả. Exit 0 khi đạt, exit 1 khi thiếu hoặc lỗi.
JSON chứa kết quả có cấu trúc để CI sử dụng; phiên bản CLI không chứng minh quyền hoặc runtime đã sẵn sàng.
.EXAMPLE
pwsh -NoProfile -File ./scripts/setup/Test-Toolchain.ps1 -Scope Bootstrap
.EXAMPLE
pwsh -NoProfile -File ./scripts/setup/Test-Toolchain.ps1 -Scope Python -OutputFormat Json
#>
[CmdletBinding()]
param(
    [ValidateSet('Bootstrap', 'Python', 'Containers', 'Kubernetes', 'All')]
    [string]$Scope = 'Bootstrap',
    [ValidateSet('Table', 'Json')]
    [string]$OutputFormat = 'Table'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ($MyInvocation.InvocationName -eq '.') { throw 'Chạy bằng pwsh -File; không dot-source script kiểm tra.' }

function Get-LocalToolResult {
    param([hashtable]$Tool)
    $result = [ordered]@{
        Tool = $Tool.Name; Version = ''; Requirement = $Tool.Requirement
        Status = 'FAIL'; Message = ''; Path = ''
    }
    try {
        $command = Get-Command -Name $Tool.Command -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $command) { throw "Không tìm thấy $($Tool.Command) trong PATH." }
        $result.Path = $command.Source
        # Thu stderr vì một số CLI ghi version ở đó; chỉ mã thoát 0 mới được đọc tiếp.
        $PSNativeCommandUseErrorActionPreference = $false
        $ErrorActionPreference = 'Continue'
        $arguments = $Tool.Arguments
        $output = (& $command.Source @arguments 2>&1 | Out-String).Trim()
        $commandExit = $LASTEXITCODE
        $ErrorActionPreference = 'Stop'
        if ($commandExit -ne 0) { throw "Lệnh version trả exit $commandExit; kiểm tra lại công cụ." }
        $parsedVersion = & $Tool.Parse $output
        if (-not $parsedVersion) { throw 'Không đọc được version từ đầu ra CLI.' }
        $result.Version = [string]$parsedVersion
        if (-not (& $Tool.Accept ([version]$parsedVersion))) { throw 'Phiên bản chưa đáp ứng yêu cầu trong cột Requirement.' }
        $result.Status = 'PASS'
        $result.Message = 'CLI local đáp ứng yêu cầu.'
        if ($Tool.ContainsKey('Preferred') -and [version]$parsedVersion -ne $Tool.Preferred) {
            $result.Status = 'WARN'
            $result.Message = "Tương thích; nhóm ghim $($Tool.Preferred), nên đồng bộ trước khi bàn giao."
        }
    }
    catch { $result.Message = $_.Exception.Message }
    [pscustomobject]$result
}

try {
    $tools = @(@{
        Name = 'Git'; Command = 'git'; Arguments = @('--version'); Requirement = 'Git CLI đọc được version'
        Parse = { param($value) if ($value -match '^git version (\d+\.\d+\.\d+)') { $Matches[1] } }
        Accept = { param($value) $true }
    })

    if ($Scope -in @('Bootstrap', 'All')) {
        # Đọc pin theo vị trí repo, nên chạy từ thư mục nào cũng chọn cùng phiên bản.
        $pinPath = Join-Path $PSScriptRoot '../../infrastructure/terraform/.terraform-version'
        $pinText = (Get-Content -LiteralPath $pinPath -Raw).Trim()
        if ($pinText -notmatch '^\d+\.\d+\.\d+$') { throw 'File .terraform-version phải chứa version major.minor.patch.' }
        $terraformPin = [version]$pinText
        $tools += @{
            Name = 'Terraform'; Command = 'terraform'; Arguments = @('version', '-json')
            Requirement = "$($terraformPin.Major).$($terraformPin.Minor).x; ưu tiên $terraformPin"; Preferred = $terraformPin
            Parse = { param($value) ($value | ConvertFrom-Json -ErrorAction Stop).terraform_version }
            Accept = { param($value) $value.Major -eq $terraformPin.Major -and $value.Minor -eq $terraformPin.Minor }
        }
        $tools += @{
            Name = 'Azure CLI'; Command = 'az'; Arguments = @('version', '--output', 'json'); Requirement = 'Azure CLI v2'
            Parse = { param($value) ($value | ConvertFrom-Json -ErrorAction Stop).'azure-cli' }
            Accept = { param($value) $value.Major -eq 2 }
        }
    }
    if ($Scope -in @('Python', 'All')) {
        $tools += @{
            Name = 'Python'; Command = 'python'; Arguments = @('--version'); Requirement = '>= 3.11; theo pyproject.toml'
            Parse = { param($value) if ($value -match '^Python (\d+\.\d+\.\d+)(?:\s|$)') { $Matches[1] } }
            Accept = { param($value) $value -ge [version]'3.11' }
        }
    }
    if ($Scope -in @('Containers', 'All')) {
        $tools += @{
            Name = 'Docker CLI'; Command = 'docker'; Arguments = @('--version'); Requirement = 'Docker CLI đọc được version'
            Parse = { param($value) if ($value -match '^Docker version (\d+\.\d+\.\d+)') { $Matches[1] } }
            Accept = { param($value) $true }
        }
        $tools += @{
            Name = 'Docker Compose'; Command = 'docker'; Arguments = @('compose', 'version', '--short'); Requirement = 'Compose plugin >= 2'
            Parse = { param($value) if ($value -match '^v?(\d+\.\d+\.\d+)(?:[-+\s]|$)') { $Matches[1] } }
            Accept = { param($value) $value.Major -ge 2 }
        }
    }
    if ($Scope -in @('Kubernetes', 'All')) {
        $tools += @{
            Name = 'kubectl'; Command = 'kubectl'; Arguments = @('version', '--client=true', '--output=json')
            Requirement = 'Client đọc được version; chưa kiểm tương thích server'
            Parse = { param($value) $client = ($value | ConvertFrom-Json -ErrorAction Stop).clientVersion.gitVersion
                if ($client -match '^v(\d+\.\d+\.\d+)(?:[-+\s]|$)') { $Matches[1] } }
            Accept = { param($value) $true }
        }
    }

    $checks = @([pscustomobject]@{
        Tool = 'PowerShell'; Version = $PSVersionTable.PSVersion.ToString(); Requirement = '>= 7.2'
        Status = 'PASS'; Message = 'Runtime đang chạy script.'; Path = (Get-Process -Id $PID).Path
    })
    $checks += @($tools | ForEach-Object { Get-LocalToolResult $_ })
    $passed = @($checks | Where-Object Status -eq 'FAIL').Count -eq 0
    if ($OutputFormat -eq 'Json') {
        [pscustomobject]@{ schema_version = 1; scope = $Scope; passed = $passed; checks = $checks } | ConvertTo-Json -Depth 5
    }
    else {
        $checks | Format-Table Tool, Version, Status, Requirement, Message -Wrap
        Write-Host 'Chỉ kiểm CLI local; quyền Azure, Docker daemon, cluster và ứng dụng cần kiểm tra riêng.'
    }
    if ($passed) { exit 0 }
    exit 1
}
catch {
    if ($OutputFormat -eq 'Json') {
        [pscustomobject]@{ schema_version = 1; scope = $Scope; passed = $false; error = $_.Exception.Message; checks = @() } | ConvertTo-Json -Depth 5
    }
    else { Write-Error -Message $_.Exception.Message -ErrorAction Continue }
    exit 1
}
