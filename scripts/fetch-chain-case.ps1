param(
    [string]$RpcUrl = 'https://eth.drpc.org',
    [string]$Destination = 'data\raw'
)
$ErrorActionPreference = 'Stop'
$targetDir = (Resolve-Path -LiteralPath $Destination).Path
$rangeCache = Join-Path $targetDir 'case-cache'
New-Item -ItemType Directory -Path $rangeCache -Force | Out-Null

$pool = '0x87870bca3f3fd6335c3f4ce8392d69350b4fa4e2'
$oracle = '0x54586be62e3c3580375ae3723c145253060ca0c2'
$weth = 'c02aaa39b223fe8d0a0e5c4f27ead9083c756cc2'.PadLeft(64,'0')
$usdc = 'a0b86991c6218b36c1d19d4a2e9eb0ce3606eb48'.PadLeft(64,'0')
$liquidation = '0xe413a321e8681d831f4dbccbca790d2952b56f977908e45be37335533e005286'
$priceCall = '0x9d23d9f2' + '20'.PadLeft(64,'0') + '2'.PadLeft(64,'0') + $weth + $usdc

function Read-Rpc([string]$Method, [array]$Parameters) {
    $body = @{id=1;jsonrpc='2.0';method=$Method;params=$Parameters} | ConvertTo-Json -Depth 8 -Compress
    for ($attempt = 0; $attempt -lt 3; $attempt++) {
        $response = Invoke-WebRequest -Uri $RpcUrl -ContentType 'application/json' -Method Post -Body $body -SkipHttpErrorCheck -TimeoutSec 20
        if ($response.StatusCode -in @(429,500,502,503,504) -and $attempt -lt 2) {
            Start-Sleep -Seconds (2 * ($attempt + 1))
            continue
        }
        if ($response.StatusCode -ne 200) { throw "$Method returned HTTP $($response.StatusCode)" }
        $decoded = $response.Content | ConvertFrom-Json
        if ($decoded.error) { throw "$Method returned RPC error $($decoded.error.code): $($decoded.error.message)" }
        return $decoded.result
    }
}
function Hex([int]$Number) { '0x' + $Number.ToString('x') }
function Read-Block([int]$Number) { Read-Rpc 'eth_getBlockByNumber' @((Hex $Number), $false) }
function First-BlockAt([DateTimeOffset]$Time) {
    $lower = 23540000
    $upper = 23560000
    $targetTime = $Time.ToUnixTimeSeconds()
    if ([Convert]::ToInt64((Read-Block $lower).timestamp,16) -ge $targetTime -or
        [Convert]::ToInt64((Read-Block $upper).timestamp,16) -lt $targetTime) {
        throw 'The timestamp is outside the expected Ethereum block bracket.'
    }
    while ($upper - $lower -gt 1) {
        $middle = [int][Math]::Floor(($lower + $upper) / 2)
        if ([Convert]::ToInt64((Read-Block $middle).timestamp,16) -lt $targetTime) { $lower = $middle }
        else { $upper = $middle }
    }
    return $upper
}
function Write-Json($File, $Object) {
    [IO.File]::WriteAllText($File, (ConvertTo-Json -InputObject $Object -Depth 10), [Text.UTF8Encoding]::new($false))
}

if ((Read-Rpc 'eth_chainId' @()) -ne '0x1') { throw 'Expected Ethereum mainnet.' }
$first = First-BlockAt '2025-10-10T00:00:00Z'
$last = (First-BlockAt '2025-10-12T00:00:00Z') - 1
Write-Output "Case blocks $first to $last"

$events = @(
    for ($start = $first; $start -le $last; $start += 100) {
        $end = [Math]::Min($start + 99, $last)
        $part = Join-Path $rangeCache "liquidations-$start-$end.json"
        if (Test-Path -LiteralPath $part) {
            Get-Content -LiteralPath $part -Raw | ConvertFrom-Json
            continue
        }
        $logs = @(Read-Rpc 'eth_getLogs' @(@{
            address=$pool;fromBlock=(Hex $start);toBlock=(Hex $end)
            topics=@($liquidation, ('0x' + $weth), ('0x' + $usdc))
        }))
        Write-Json $part $logs
        $logs
    }
)
Write-Json (Join-Path $targetDir 'case-liquidations.json') $events
Write-Output "Fetched $($events.Count) WETH/USDC liquidation events."

$samples = @{}
$pilot = Join-Path $targetDir 'pilot-oracle.json'
if (Test-Path -LiteralPath $pilot) {
    foreach ($item in (Get-Content -LiteralPath $pilot -Raw | ConvertFrom-Json)) {
        $samples[[int]$item.number] = $item
    }
}
$points = @($first, 23549569, $last)
$points += $events | ForEach-Object { [Convert]::ToInt32($_.blockNumber,16) }
foreach ($block in ($points | Sort-Object -Unique)) {
    if ($samples.ContainsKey($block)) { continue }
    $part = Join-Path $rangeCache "oracle-$block.json"
    if (Test-Path -LiteralPath $part) {
        $samples[$block] = Get-Content -LiteralPath $part -Raw | ConvertFrom-Json
        continue
    }
    $header = Read-Block $block
    $prices = Read-Rpc 'eth_call' @(@{to=$oracle;data=$priceCall}, (Hex $block))
    $samples[$block] = [pscustomobject]@{number=$block;timestamp=$header.timestamp;hash=$header.hash;prices=$prices}
    Write-Json $part $samples[$block]
}
Write-Json (Join-Path $targetDir 'case-oracle.json') @($samples.Values | Sort-Object number)
Write-Json (Join-Path $targetDir 'case-coverage.json') @{
    first_block=$first; last_block=$last; raw_liquidation_events=$events.Count;
    liquidation_coverage='all Aave V3 WETH/USDC logs in the two-day UTC window';
    oracle_coverage='end-of-block snapshots at selected blocks, including all event blocks'
}
Write-Output "Saved $($samples.Count) archival oracle readings."

