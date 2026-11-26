"""Measure gas and direct-swap execution cost on archived WETH/USDC liquidations."""
import argparse
from collections import Counter
from datetime import datetime
from decimal import Decimal
import json
from pathlib import Path
from statistics import median

from .data import read_csv, write_csv, write_json
from .observed import EVENT_FIELDS, LIQ_TOPIC, ORACLE_FIELDS, _words, check_direct_swaps
from .sources import USDC, WETH, rpc

SWAP_TOPIC = "0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67"
FIELDS = (
    "block_time_utc", "tx_hash", "basis", "weth_sold", "usdc_received",
    "pre_swap_mid_usdc_per_weth", "average_execution_usdc_per_weth",
    "execution_cost_bps", "execution_cost_usdc", "tx_gas_usdc", "combined_cost_usdc",
    "cost_scope",
)


def pool_price(sqrt_price: int) -> Decimal:
    if sqrt_price <= 0:
        raise ValueError("Expected a positive Q64.96 price.")
    return Decimal(2**192 * 10**12) / Decimal(sqrt_price**2)


def previous_swap(logs, index: int) -> dict | None:
    return max((log for log in logs if int(log["logIndex"], 16) < index),
               key=lambda log: int(log["logIndex"], 16), default=None)


def estimate(data: Path, output: Path, url: str) -> dict:
    raw = data / "raw" / "execution-receipts.json"
    events = read_csv(data / "liquidations.csv", EVENT_FIELDS)
    lookup = {(row["tx_hash"], row["log_index"]): row for row in events}
    receipts = {row["transactionHash"]: row
                for row in json.loads(raw.read_text(encoding="utf-8"))}
    pricing_by_block = {row["block_number"]: Decimal(row["usdc_per_weth"])
                        for row in read_csv(data / "oracle_sample.csv", ORACLE_FIELDS)}
    event_time_by_hash = {row["tx_hash"]: datetime.fromisoformat(row["block_time_utc"]) for row in events}
    gas_by_hash = {
        tx: Decimal(int(receipt["gasUsed"], 16) * int(receipt["effectiveGasPrice"], 16)).scaleb(-18)
        * pricing_by_block[str(int(receipt["blockNumber"], 16))]
        for tx, receipt in receipts.items()
    }
    shock_start = datetime.fromisoformat("2025-10-10T20:50:00+00:00")
    shock_end = datetime.fromisoformat("2025-10-10T22:00:00+00:00")
    shock_gas = [gas for tx, gas in gas_by_hash.items() if shock_start <= event_time_by_hash[tx] < shock_end]

    swaps_file = output / "execution_swaps.csv"
    direct_count = check_direct_swaps(raw, data / "liquidations.csv", swaps_file)
    trades = read_csv(swaps_file)
    trades_per_tx = Counter(row["tx_hash"] for row in trades)
    rows = []
    excluded = Counter()
    for trade in trades:
        tx = trade["tx_hash"]
        event = lookup[tx, trade["liquidation_log_index"]]
        receipt = receipts[tx]
        if int(receipt["status"], 16) != 1:
            raise ValueError("Matched receipt has an invalid Ethereum status.")
        all_liqs = sum(log["topics"][:1] == [LIQ_TOPIC] for log in receipt["logs"])
        weth = Decimal(trade["weth_sold"])
        if all_liqs != 1 or trades_per_tx[tx] != 1:
            scope = "swap_only_multiple_operations"
        elif weth != Decimal(event["collateral_reported_weth"]):
            scope = "swap_only_partial_sale"
        else:
            scope = "complete_single_liquidation"
        block = int(event["block_number"])
        pool = trade["swap_pool"]
        tag = hex(block)
        pair = [
            "0x" + rpc(url, "eth_call", {"to": pool, "data": selector}, tag)[-40:]
            for selector in ("0x0dfe1681", "0xd21220a7")
        ]
        if pair != [USDC, WETH]:
            excluded["unexpected_token_order"] += 1
            continue
        logs = rpc(url, "eth_getLogs", {"address": pool, "fromBlock": tag, "toBlock": tag,
                                       "topics": [SWAP_TOPIC]})
        if not any(log["transactionHash"] == tx
                   and int(log["logIndex"], 16) == int(trade["swap_log_index"]) for log in logs):
            raise ValueError("Same-block swap logs do not contain the receipt's identified trade.")
        previous = previous_swap(logs, int(trade["swap_log_index"]))
        if previous:
            sqrt_price = _words(previous["data"])[2]
            basis = "previous_swap_in_same_block"
        else:
            slot0 = rpc(url, "eth_call", {"to": pool, "data": "0x3850c7bd"}, hex(block - 1))
            sqrt_price = _words(slot0)[0]
            basis = "slot0_at_previous_block_end"
        pre = pool_price(sqrt_price)
        received = Decimal(trade["usdc_received"])
        notional = pre * weth
        loss = notional - received
        gas = gas_by_hash[tx]
        combined = loss + gas if scope == "complete_single_liquidation" else None
        rows.append(dict(zip(FIELDS, (
            event["block_time_utc"], tx, basis, weth, received, pre,
            Decimal(trade["average_execution_usdc_per_weth"]), loss / notional * 10000, loss, gas, combined, scope,
        ))))
    if not rows:
        raise ValueError("No direct swaps with a verifiable pre-swap price.")
    rows.sort(key=lambda row: row["block_time_utc"])
    write_csv(output / "execution_costs.csv", FIELDS, rows)
    combined = [row["combined_cost_usdc"] for row in rows if row["combined_cost_usdc"] is not None]
    bps = [row["execution_cost_bps"] for row in rows]
    summary = {
        "sample_tx_receipts": len(receipts), "verified_direct_swaps": direct_count,
        "eligible_swap_cost_samples": len(rows), "eligible_combined_cost_samples": len(combined),
        "excluded_direct_swaps": dict(excluded),
        "receipt_gas_median_24h_usdc": median(gas_by_hash.values()),
        "shock_receipts": len(shock_gas),
        "shock_receipt_gas_median_usdc": median(shock_gas) if shock_gas else None,
        "execution_cost_median_bps": median(bps),
        "execution_min_bps": min(bps), "execution_max_bps": max(bps),
        "combined_median_usdc": median(combined) if combined else None,
        "combined_min_usdc": min(combined, default=None),
        "combined_max_usdc": max(combined, default=None),
        "scope": "selected direct swaps; combined costs only for single full-liquidation fills",
        "measurement": "full transaction gas plus pre-swap pool mark minus executed proceeds",
    }
    write_json(output / "execution_cost_summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rpc-url", required=True)
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--out", type=Path, default=Path("results/replay"))
    args = parser.parse_args()
    try:
        result = estimate(args.data_dir, args.out, args.rpc_url)
    except (OSError, ValueError, KeyError, ArithmeticError) as error:
        parser.exit(1, f"Error: {error}\n")
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
