param(
    [string]$RpcUrl = 'https://eth.drpc.org',
    [string]$DataDir = 'data'
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath $DataDir).Path
$raw = Join-Path $root 'raw'
$cache = Join-Path $raw 'case-cache'
New-Item -ItemType Directory -Path $cache -Force | Out-Null
$known = @{}
foreach ($row in (Get-Content -LiteralPath (Join-Path $raw 'pilot-receipts.json') -Raw | ConvertFrom-Json)) {
    $known[$row.transactionHash] = $row
}
$first = [DateTimeOffset]'2025-10-10T20:00:00Z'
$last = $first.AddHours(24)
$transactions = @(Import-Csv -LiteralPath (Join-Path $root 'liquidations.csv') | Where-Object {
    $time = [DateTimeOffset]$_.block_time_utc
    $time -ge $first -and $time -lt $last
} | Select-Object -ExpandProperty tx_hash -Unique)
function Save-Json($Path, $Value) {
    $next = "$Path.stage"
    [IO.File]::WriteAllText($next, (ConvertTo-Json -InputObject $Value -Depth 14), [Text.UTF8Encoding]::new($false))
    [IO.File]::Move($next, $Path, $true)
}
$receipts = @(
    foreach ($tx in $transactions) {
        if ($known.ContainsKey($tx)) { $known[$tx]; continue }
        $path = Join-Path $cache "receipt-$tx.json"
        if (Test-Path -LiteralPath $path) { Get-Content -LiteralPath $path -Raw | ConvertFrom-Json; continue }
        $body = @{id=1;jsonrpc='2.0';method='eth_getTransactionReceipt';params=@($tx)} | ConvertTo-Json -Compress
        $receipt = $null
        for ($attempt = 0; $attempt -lt 3; $attempt++) {
            $response = Invoke-WebRequest -Uri $RpcUrl -ContentType 'application/json' -Method Post -Body $body -TimeoutSec 20 -SkipHttpErrorCheck
            if ($response.StatusCode -in @(429,500,502,503,504) -and $attempt -lt 2) {
                Start-Sleep -Seconds (2 * ($attempt+1)); continue
            }
            if ($response.StatusCode -ne 200) { throw "Receipt RPC HTTP $($response.StatusCode)" }
            $decoded = $response.Content | ConvertFrom-Json
            $receipt = $decoded.result
            break
        }
        if (-not $receipt -or $receipt.transactionHash -ne $tx) { throw "Invalid receipt for $tx" }
        Save-Json $path $receipt
        $receipt
    }
)
if ($receipts.Count -ne $transactions.Count -or -not $receipts.Count) {
    throw 'Receipt count does not match selected transactions.'
}
Save-Json (Join-Path $raw 'execution-receipts.json') $receipts
"Fetched $($receipts.Count) unique receipts within 24 hours after the snapshot."

