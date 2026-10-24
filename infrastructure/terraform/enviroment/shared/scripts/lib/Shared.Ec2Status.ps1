# Đối chiếu account và kiểm health đúng ba EC2 từ instance IDs trong state.
# Thư viện nội bộ, được nạp qua file Common; không chạy riêng.

function Test-SharedNodeStatus {
    param([hashtable]$Context)
    # ID lấy từ state; IP trong state có thể cũ sau stop/start nên không dùng để kết luận kết nối.
    $output = Invoke-SharedTerraform $Context @('output', '-json', 'nodes') -Capture
    try { $nodes = ConvertFrom-Json -InputObject $output.Text -AsHashtable -ErrorAction Stop }
    catch { throw 'Không đọc được output nodes; cần apply compute thành công trước.' }
    $names = @('control-plane', 'worker-1', 'worker-2')
    if ($nodes.Count -ne 3) { throw 'Status yêu cầu đúng ba node của baseline shared.' }
    $ids = @()
    foreach ($name in $names) {
        if (-not $nodes.ContainsKey($name) -or $nodes[$name].instance_id -notmatch '^i-[0-9a-f]{17}$') {
            throw "Thiếu node hoặc instance ID không hợp lệ: $name."
        }
        $ids += $nodes[$name].instance_id
    }
    if (@($ids | Select-Object -Unique).Count -ne 3) { throw 'Ba node phải có ba instance ID khác nhau.' }

    $aws = (Get-Command aws -ErrorAction Stop).Source
    $version = Invoke-SharedAws $aws @('--version')
    if ($version -notmatch 'aws-cli/2\.') { throw 'Status cần AWS CLI v2.' }
    $metadata = [IO.File]::ReadAllText((Join-Path $Context.Root '.terraform/terraform.tfstate')) | ConvertFrom-Json -AsHashtable
    $identity = Invoke-SharedAws $aws @('sts', 'get-caller-identity', '--region', $Context.Region, '--output', 'json', '--no-cli-pager') | ConvertFrom-Json -AsHashtable
    if ($identity.Account -cne $metadata.backend.config.allowed_account_ids[0]) { throw 'Phiên AWS CLI không khớp Account ID của backend shared.' }
    $arguments = @('ec2', 'describe-instance-status', '--region', $Context.Region, '--instance-ids') + $ids +
        @('--include-all-instances', '--output', 'json', '--no-cli-pager')
    $status = Invoke-SharedAws $aws $arguments | ConvertFrom-Json -AsHashtable
    $rows = @()
    $allPassed = $true
    foreach ($name in $names) {
        $matchingStatuses = @($status.InstanceStatuses | Where-Object { $_.InstanceId -ceq $nodes[$name].instance_id })
        if ($matchingStatuses.Count -ne 1) { throw "AWS chưa trả đúng một trạng thái cho $name; kiểm region/quyền rồi thử lại." }
        $item = $matchingStatuses[0]
        # Trong lúc boot, AWS có thể chưa trả đủ các nhóm status; không suy ra healthy từ dữ liệu thiếu.
        $system = if ($item.ContainsKey('SystemStatus') -and $null -ne $item.SystemStatus -and $item.SystemStatus.ContainsKey('Status')) {
            $item.SystemStatus.Status
        } else { 'not-reported' }
        $os = if ($item.ContainsKey('InstanceStatus') -and $null -ne $item.InstanceStatus -and $item.InstanceStatus.ContainsKey('Status')) {
            $item.InstanceStatus.Status
        } else { 'not-reported' }
        $ebs = if ($item.ContainsKey('AttachedEbsStatus') -and $null -ne $item.AttachedEbsStatus -and $item.AttachedEbsStatus.ContainsKey('Status')) {
            $item.AttachedEbsStatus.Status
        } else { 'not-reported' }
        if ($item.InstanceState.Name -ne 'running' -or $system -ne 'ok' -or
            $os -ne 'ok' -or $ebs -notin @('ok', 'not-reported')) { $allPassed = $false }
        $rows += [pscustomobject]@{
            Node = $name; InstanceId = $item.InstanceId; State = $item.InstanceState.Name
            System = $system; OS = $os; EBS = $ebs
        }
    }
    $rows | Format-Table -AutoSize | Out-Host
    if (-not $allPassed) { throw 'Có máy/check chưa sẵn sàng. Nếu initializing, chờ rồi chạy Status lại; không tự reboot/terminate.' }
    Write-Host '[OK] Ba EC2 running, system/instance checks ok; EBS ok nếu API có trả. Chưa kiểm SSH, ứng dụng hoặc Kubernetes.'
}
