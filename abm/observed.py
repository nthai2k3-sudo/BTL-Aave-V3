from bisect import bisect_left
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal
import json
from pathlib import Path

from .data import POOL, read_csv, read_market_bars, utc_timestamp, write_csv, write_json
from .model import Config, Position, ZERO, liquidate
from .sources import CUTOFF, USDC, WETH

CASE_START = datetime(2025, 10, 10, tzinfo=UTC)
CASE_END = datetime(2025, 10, 12, tzinfo=UTC)

LIQ_TOPIC = "0xe413a321e8681d831f4dbccbca790d2952b56f977908e45be37335533e005286"
ORACLE_FIELDS = ("block_number", "block_time_utc", "block_hash", "weth_usd", "usdc_usd", "usdc_per_weth")
EVENT_FIELDS = (
    "block_number", "block_time_utc", "tx_hash", "tx_index", "log_index", "account",
    "liquidator", "debt_repaid_usdc", "collateral_reported_weth", "received_atoken",
)
REPLAY_FIELDS = (
    "minute_start_utc", "spot_low_usdc_per_eth", "spot_close_usdc_per_eth",
    "latest_sampled_oracle_utc", "sampled_oracle_usdc_per_eth", "oracle_sample_age_seconds",
    "observed_liquidations", "observed_usdc_repaid",
)
COMPARE_FIELDS = (
    "tx_hash", "log_index", "reference_block", "account", "reference_hf",
    "observed_usdc_repaid", "observed_collateral_reported_weth", "gas_usdc_equivalent",
    "simulated_usdc_repaid", "simulated_weth_received", "simulated_profit_usdc",
)


def _hex_time(timestamp):
    return datetime.fromtimestamp(int(timestamp, 16), UTC)


def _words(value: str) -> list[int]:
    if not value.startswith("0x") or (len(value) - 2) % 64:
        raise ValueError("Malformed ABI words.")
    return [int(value[i:i + 64], 16) for i in range(2, len(value), 64)]


def _oracle_prices(payload: str) -> tuple[Decimal, Decimal]:
    offset, length, weth, usdc = _words(payload)
    if offset != 32 or length != 2 or weth <= 0 or usdc <= 0:
        raise ValueError("Invalid historical getAssetsPrices response.")
    return Decimal(weth).scaleb(-8), Decimal(usdc).scaleb(-8)


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def import_chain_sample(raw_oracle: Path, raw_events: Path, destination: Path,
                        full_coverage: Path | None = None) -> dict:
    oracle = []
    for item in _load(raw_oracle):
        weth, usdc = _oracle_prices(item["prices"])
        oracle.append(dict(zip(ORACLE_FIELDS, (
            int(item["number"]), _hex_time(item["timestamp"]), item["hash"],
            weth, usdc, weth / usdc,
        ))))
    oracle.sort(key=lambda row: row["block_number"])
    if not oracle or any(left["block_time_utc"] >= right["block_time_utc"]
                         or left["block_number"] >= right["block_number"]
                         for left, right in zip(oracle, oracle[1:])):
        raise ValueError("Historical oracle samples must be unique and ordered.")
    by_block = {row["block_number"]: row for row in oracle}
    events = []
    seen = set()
    for item in _load(raw_events):
        topics = item["topics"]
        if (item["address"].lower() != POOL or len(topics) != 4 or topics[0] != LIQ_TOPIC
                or "0x" + topics[1][-40:] != WETH or "0x" + topics[2][-40:] != USDC
                or item.get("removed")):
            raise ValueError("Unexpected collateral, debt, or removed Ethereum log.")
        block = int(item["blockNumber"], 16)
        key = (item["transactionHash"], int(item["logIndex"], 16))
        if key in seen or item["blockHash"] != by_block[block]["block_hash"]:
            raise ValueError("Duplicate event or inconsistent block hash.")
        seen.add(key)
        debt, collateral, liquidator, as_atoken = _words(item["data"])
        events.append(dict(zip(EVENT_FIELDS, (
            block, by_block[block]["block_time_utc"], key[0], int(item["transactionIndex"], 16),
            key[1], "0x" + topics[3][-40:], f"0x{liquidator:040x}", Decimal(debt).scaleb(-6),
            Decimal(collateral).scaleb(-18), bool(as_atoken),
        ))))
    events.sort(key=lambda row: (row["block_number"], row["tx_index"], row["log_index"]))
    entire_event_window = full_coverage is not None
    if entire_event_window:
        coverage = _load(full_coverage)
        if (int(coverage["first_block"]) != oracle[0]["block_number"]
                or int(coverage["last_block"]) != oracle[-1]["block_number"]
                or int(coverage["raw_liquidation_events"]) != len(events)
                or not CASE_START <= oracle[0]["block_time_utc"] < CASE_START + timedelta(minutes=1)
                or not CASE_END - timedelta(minutes=1) < oracle[-1]["block_time_utc"] < CASE_END):
            raise ValueError("The full event coverage manifest does not agree with the archived data.")
    event_file = "liquidations.csv" if entire_event_window else "liquidations_sample.csv"
    metadata = {
        "scope": "pair-level public archival data; borrower universe is not a snapshot",
        "liquidation_full_window": entire_event_window,
        "events_file": event_file,
        "rpc_source": "https://eth.drpc.org",
        "oracle_resolution": "Aave oracle end-of-block readings at sampled and event blocks; not every price update",
        "first_block": oracle[0]["block_number"], "last_block": oracle[-1]["block_number"],
        "first_block_utc": oracle[0]["block_time_utc"], "last_block_utc": oracle[-1]["block_time_utc"],
        "oracle_samples": len(oracle), "pair_liquidation_events": len(events),
        "known_full_case": False,
    }
    write_csv(destination / "oracle_sample.csv", ORACLE_FIELDS, oracle)
    write_csv(destination / event_file, EVENT_FIELDS, events)
    write_json(destination / "chain_sample_manifest.json", metadata)
    return metadata


def replay(data: Path, output: Path) -> dict:
    coverage = _load(data / "chain_sample_manifest.json")
    if coverage.get("liquidation_full_window"):
        beginning, ending = CASE_START, CASE_END
    else:
        beginning = max(CUTOFF, utc_timestamp(coverage["first_block_utc"]))
        ending = utc_timestamp(coverage["last_block_utc"])
    spot = [bar for bar in read_market_bars(data / "spot_1m.csv")
            if bar.start >= beginning and bar.start + timedelta(minutes=1) <= ending]
    oracle = read_csv(data / "oracle_sample.csv", ORACLE_FIELDS)
    times = [utc_timestamp(row["block_time_utc"]) for row in oracle]
    events = read_csv(data / coverage["events_file"], EVENT_FIELDS)
    by_minute = defaultdict(list)
    for event in events:
        time = utc_timestamp(event["block_time_utc"])
        by_minute[time.replace(second=0, microsecond=0)].append(event)
    rows = []
    for bar in spot:
        # Readings at the next minute's start cannot inform this completed candle.
        index = bisect_left(times, bar.start + timedelta(minutes=1)) - 1
        current = oracle[index] if index >= 0 else None
        minute_events = by_minute[bar.start]
        debt = sum((Decimal(event["debt_repaid_usdc"]) for event in minute_events), ZERO)
        rows.append(dict(zip(REPLAY_FIELDS, (
            bar.start, bar.low, bar.close,
            current["block_time_utc"] if current else None,
            current["usdc_per_weth"] if current else None,
            int((bar.start + timedelta(minutes=1) - times[index]).total_seconds()) if current else None,
            len(minute_events), debt,
        ))))
    if not rows:
        raise ValueError("The event sample and spot candles contain no overlapping complete minutes.")
    summary = dict(coverage, minute_rows=len(rows), first_minute_utc=spot[0].start,
                   last_minute_utc=spot[-1].start, lowest_spot=min(bar.low for bar in spot),
                   usdc_repaid_total=sum((Decimal(row["debt_repaid_usdc"]) for row in events), ZERO))
    write_csv(output / "timeline.csv", REPLAY_FIELDS, rows)
    write_csv(output / "liquidations.csv", EVENT_FIELDS, events)
    write_json(output / "summary.json", summary)
    return summary


def check_archival_transactions(raw: Path, event_file: Path, out: Path,
                                config: Config | None = None) -> dict:
    events = {(row["tx_hash"], int(row["log_index"])): row for row in read_csv(event_file, EVENT_FIELDS)}
    rows = []
    for item in _load(raw):
        event = events[item["tx_hash"], int(item["log_index"], 16)]
        account_data = _words(item["account_data"])
        weth = _words(item["weth_data"])
        usdc = _words(item["usdc_data"])
        weth_price, usdc_price = _oracle_prices(item["oracle"])
        gas = Decimal(int(item["gasUsed"], 16) * int(item["gasPrice"], 16)).scaleb(-18) * weth_price / usdc_price
        user_config = int(item["account_config"], 16)
        borrow_mask = int("55" * 32, 16)
        single_pair = (user_config & borrow_mask).bit_count() == (user_config & (borrow_mask << 1)).bit_count() == 1
        amount = None
        if config is not None and single_pair and weth[0] and weth[-1] and usdc[2]:
            position = Position(item["account"], Decimal(weth[0]).scaleb(-18),
                                Decimal(usdc[2]).scaleb(-6), Decimal(account_data[3]).scaleb(-4))
            amount = liquidate(position, weth_price / usdc_price, config)
        rows.append(dict(zip(COMPARE_FIELDS, (
            item["tx_hash"], int(item["log_index"], 16), item["block"], item["account"],
            Decimal(account_data[5]).scaleb(-18), event["debt_repaid_usdc"],
            event["collateral_reported_weth"], gas,
            amount.debt_repaid if amount else None, amount.weth_received if amount else None,
            amount.expected_profit if amount else None,
        ))))
    write_csv(out, COMPARE_FIELDS, rows)
    return {"observations": len(rows), "reference_state": "end of previous block, not pre-transaction state",
            "modeled_quotes": sum(row["simulated_usdc_repaid"] is not None for row in rows)}

def check_direct_swaps(receipts: Path, event_file: Path, out: Path) -> int:
    transfer = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
    swap = "0xc42079f94a6350d7e6235f29174924f928cc2ac818eb64fed8004e115fbcca67"
    events = defaultdict(list)
    for event in read_csv(event_file, EVENT_FIELDS):
        events[event["tx_hash"]].append(event)

    def amount_between(logs, token, from_address, to_address):
        return sum(int(row["data"], 16) for row in logs
                   if row["address"] == token and len(row["topics"]) == 3
                   and row["topics"][0] == transfer
                   and "0x" + row["topics"][1][-40:] == from_address
                   and "0x" + row["topics"][2][-40:] == to_address)

    fields = ("tx_hash", "liquidation_log_index", "swap_log_index", "swap_pool",
              "weth_sold", "usdc_received", "average_execution_usdc_per_weth")
    rows = []
    for receipt in _load(receipts):
        tx_hash = receipt["transactionHash"]
        if len(events[tx_hash]) != 1:
            continue
        event = events[tx_hash][0]
        start = int(event["log_index"])
        if event["received_atoken"] == "True":
            continue
        liquidator = event["liquidator"]
        for log in receipt["logs"]:
            end = int(log["logIndex"], 16)
            if not log["topics"] or log["topics"][0] != swap or end <= start:
                continue
            pool = log["address"]
            transfers = [row for row in receipt["logs"] if start < int(row["logIndex"], 16) < end]
            weth_units = amount_between(transfers, WETH, liquidator, pool)
            usdc_units = amount_between(transfers, USDC, pool, liquidator)
            delta0, delta1, *_ = _words(log["data"])
            if not weth_units or not usdc_units or (delta0, delta1) != (2**256 - usdc_units, weth_units):
                continue
            weth = Decimal(weth_units).scaleb(-18)
            usdc = Decimal(usdc_units).scaleb(-6)
            rows.append(dict(zip(fields, (tx_hash, start, end, pool, weth, usdc, usdc / weth))))
    write_csv(out, fields, rows)
    return len(rows)

