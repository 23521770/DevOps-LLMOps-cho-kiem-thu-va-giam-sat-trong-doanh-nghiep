# Test smoke guard bằng Invoke-RestMethod giả, không gọi API hoặc Bedrock.
$ErrorActionPreference = 'Stop'
$target = (Resolve-Path (Join-Path $PSScriptRoot '../scripts/Test-ClusterDemo.ps1')).Path
$stub = Join-Path ([System.IO.Path]::GetTempPath()) ("nt548-demo-test-" + [guid]::NewGuid().ToString('N') + '.ps1')
$stubSource = @'
param([string]$Target, [string]$Scenario)
function Invoke-RestMethod {
    param($Uri, $TimeoutSec, $Method, $ContentType, $Body)
    if ($Uri -like '*/health/ready') { return @{ status='ready'; snapshot_id='kb-1' } }
    if ($Uri -like '*/version') {
        $model = if ($Scenario -eq 'bedrock') { 'bedrock-model' } else { 'mock' }
        $snapshot = if ($Scenario -eq 'snapshot') { 'other' } else { 'kb-1' }
        return @{ environment='dev'; model_version=$model; snapshot_id=$snapshot }
    }
    if ($Uri -like '*/ask') {
        if ($Scenario -ne 'success') { throw 'UNEXPECTED_ASK_CALL' }
        return @{ status='DEMO_MOCK'; snapshot_id='kb-1'; retrieved_contexts=@('a'); sources=@('b') }
    }
    throw 'Unexpected URL'
}
& $Target
'@
try {
    Set-Content -LiteralPath $stub -Value $stubSource -Encoding utf8NoBOM
    foreach ($scenario in @('success', 'bedrock', 'snapshot')) {
        $out = & pwsh -NoProfile -File $stub -Target $target -Scenario $scenario 2>&1
        $code = $LASTEXITCODE
        if ($scenario -eq 'success') {
            if ($code -ne 0 -or ($out | ConvertFrom-Json).status -ne 'FRONTEND_CLUSTER_SMOKE_OK') {
                throw 'Fixture mock không đạt.'
            }
        } elseif ($code -eq 0 -or ($out -join "`n") -match 'UNEXPECTED_ASK_CALL') {
            throw "Guard không dừng trước /ask: $scenario"
        }
    }
    Write-Host '[PASS] Mock đạt; provider hoặc snapshot sai bị chặn trước /ask.'
} finally {
    Remove-Item -LiteralPath $stub -Force -ErrorAction SilentlyContinue
}
