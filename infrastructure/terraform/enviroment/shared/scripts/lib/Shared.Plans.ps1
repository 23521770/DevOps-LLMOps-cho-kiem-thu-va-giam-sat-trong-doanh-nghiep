# Kiểm saved plan; mặc định chặn delete, chỉ có ngoại lệ xoay đúng hai rule quản trị.
# Thư viện nội bộ, được nạp qua file Common; không chạy riêng.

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

function Assert-SharedAdminCidrRotation {
    param([array]$Changes)
    $changed = @($Changes | Where-Object { ($_.change.actions -join ',') -cne 'no-op' })
    if ($changed.Count -eq 0) { return }
    if ($changed.Count -ne 4) { throw 'Đổi CIDR chỉ được tạo hai rule mới và xóa hai rule quản trị cũ; không kèm thay đổi khác.' }
    $rules = @{}
    foreach ($change in $changed) {
        if ($change.address -cnotmatch '^module\.network\.aws_vpc_security_group_ingress_rule\.(admin_ssh|admin_kubernetes_api)\["([0-9.]+/32)"\]$') {
            throw 'Đổi CIDR chỉ nhận admin_ssh/admin_kubernetes_api của module.network; tài nguyên khác bị chặn.'
        }
        $ruleName = $Matches[1]
        $indexCidr = $Matches[2]
        $actions = @($change.change.actions)
        if ($change.mode -cne 'managed' -or $change.type -cne 'aws_vpc_security_group_ingress_rule' -or
            $change.name -cne $ruleName -or $change.index -cne $indexCidr -or
            $actions.Count -ne 1 -or $actions[0] -cnotin @('create', 'delete')) {
            throw 'Rule xoay CIDR sai danh tính/action; không cho update hoặc replacement chung.'
        }
        $values = if ($actions[0] -ceq 'delete') { $change.change.before } else { $change.change.after }
        $address = $indexCidr.Split('/')[0]
        $parsedIp = $null
        if (-not [Net.IPAddress]::TryParse($address, [ref]$parsedIp) -or
            $parsedIp.AddressFamily -ne [Net.Sockets.AddressFamily]::InterNetwork -or
            $parsedIp.ToString() -cne $address -or $parsedIp.GetAddressBytes()[0] -in @(0, 127) -or
            $parsedIp.GetAddressBytes()[0] -ge 224 -or $null -eq $values -or
            $values.cidr_ipv4 -cne $indexCidr -or $values.ip_protocol -cne 'tcp' -or
            $values.security_group_id -cnotmatch '^sg-[0-9a-f]{8}([0-9a-f]{9})?$') {
            throw 'CIDR quản trị phải là IPv4 canonical /32, TCP và SG đã xác định; không cho mở rộng dải.'
        }
        $port = if ($ruleName -ceq 'admin_ssh') { 22 } else { 6443 }
        if ($values.from_port -ne $port -or $values.to_port -ne $port) { throw 'Rule quản trị sai port 22 hoặc 6443.' }
        foreach ($field in @('cidr_ipv6', 'prefix_list_id', 'referenced_security_group_id')) {
            if ($values.ContainsKey($field) -and -not [string]::IsNullOrEmpty($values[$field])) {
                throw 'Rule xoay CIDR không được thêm nguồn IPv6/prefix-list/Security Group.'
            }
        }
        if (-not $rules.ContainsKey($ruleName)) { $rules[$ruleName] = @{} }
        if ($rules[$ruleName].ContainsKey($actions[0])) { throw 'Trùng action trong cặp rule quản trị.' }
        $rules[$ruleName][$actions[0]] = @{ cidr = $indexCidr; group = $values.security_group_id }
    }
    foreach ($name in @('admin_ssh', 'admin_kubernetes_api')) {
        if (-not $rules.ContainsKey($name) -or -not $rules[$name].ContainsKey('create') -or
            -not $rules[$name].ContainsKey('delete') -or $rules[$name].create.group -cne $rules[$name].delete.group) {
            throw 'Cần đủ cặp tạo/xóa cho SSH và API, giữ nguyên từng Security Group.'
        }
    }
    if ($rules.admin_ssh.create.cidr -cne $rules.admin_kubernetes_api.create.cidr -or
        $rules.admin_ssh.delete.cidr -cne $rules.admin_kubernetes_api.delete.cidr -or
        $rules.admin_ssh.create.cidr -ceq $rules.admin_ssh.delete.cidr -or
        $rules.admin_ssh.create.group -ceq $rules.admin_kubernetes_api.create.group) {
        throw 'SSH/API phải đổi cùng một IP cũ sang cùng một IP mới, giữ hai SG riêng.'
    }
    Write-Host ('[PLAN] Đổi IP quản trị {0} -> {1}; chỉ rule SSH 22 và Kubernetes API 6443.' -f $rules.admin_ssh.delete.cidr, $rules.admin_ssh.create.cidr)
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
    $rotating = $Context.ContainsKey('RotateAdminCidr') -and $Context.RotateAdminCidr
    if ($rotating) { Assert-SharedAdminCidrRotation $changes }
    foreach ($change in $changes) {
        $actions = @($change.change.actions)
        if ('delete' -in $actions -and -not $rotating) {
            throw 'Plan có xóa/thay thế tài nguyên. Script baseline dừng; review dữ liệu/backup và dùng runbook riêng.'
        }
        if (($actions -join ',') -ne 'no-op') { Write-Host ("[PLAN] {0}: {1}" -f $change.address, ($actions -join ',')) }
    }
    return $plan
}
