# Owner: Phúc. Smoke local: không gọi Bedrock và không in nội dung trả lời.
$ErrorActionPreference = 'Stop'

try {
    $base = 'http://127.0.0.1:5173/api'
    $ready = Invoke-RestMethod -Uri "$base/health/ready" -TimeoutSec 20
    $version = Invoke-RestMethod -Uri "$base/version" -TimeoutSec 20
    if ($ready.status -ne 'ready' -or $version.environment -ne 'dev' -or
        $version.model_version -ne 'mock' -or [string]::IsNullOrWhiteSpace($ready.snapshot_id) -or
        $ready.snapshot_id -ne $version.snapshot_id) {
        throw 'API chưa ready, không phải dev/mock hoặc snapshot không khớp; chưa gửi câu hỏi.'
    }
    $body = @{ question = 'Phạm vi điều chỉnh của Luật đấu thầu là gì?' } | ConvertTo-Json -Compress
    $result = Invoke-RestMethod -Uri "$base/ask" -Method Post -ContentType 'application/json; charset=utf-8' `
        -Body ([System.Text.Encoding]::UTF8.GetBytes($body)) -TimeoutSec 90
    if ($result.status -ne 'DEMO_MOCK' -or $result.snapshot_id -ne $ready.snapshot_id -or
        @($result.retrieved_contexts).Count -lt 1 -or @($result.sources).Count -lt 1) {
        throw 'Truy xuất mock hoặc snapshot chưa đạt.'
    }
    [pscustomobject]@{
        status = 'FRONTEND_CLUSTER_SMOKE_OK'
        snapshot_id = $ready.snapshot_id
        contexts = @($result.retrieved_contexts).Count
        sources = @($result.sources).Count
        model_version = $version.model_version
        bedrock_called = $false
    } | ConvertTo-Json -Compress
} catch {
    Write-Error "Smoke chưa đạt: $($_.Exception.Message)"
    exit 1
}
