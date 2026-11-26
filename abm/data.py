import csv
import io
import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile

from .model import Bar, Position


POOL = "0x87870bca3f3fd6335c3f4ce8392d69350b4fa4e2"
SNAPSHOT_BLOCK = 23549569
SPOT_FIELDS = (
    "minute_start_utc", "open_usdc_per_eth", "high_usdc_per_eth",
    "low_usdc_per_eth", "close_usdc_per_eth",
)
SNAPSHOT_FIELDS = (
    "chain_id", "pool_address", "block_number", "block_time_utc", "account",
    "collateral_weth", "debt_usdc", "liquidation_threshold",
)


def utc_timestamp(value: str) -> datetime:
    if value.isdecimal():
        ticks = int(value)
        if len(value) == 16:
            return datetime(1970, 1, 1, tzinfo=UTC) + timedelta(microseconds=ticks)
        if len(value) == 13:
            return datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=ticks)
        raise ValueError(f"Unsupported numeric timestamp: {value}")
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() != timedelta(0):
        raise ValueError(f"Expected explicit UTC timestamp: {value}")
    return stamp


def read_csv(path: Path, required: tuple[str, ...] = ()) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = csv.DictReader(file)
        missing = set(required) - set(rows.fieldnames or ())
        if missing:
            raise ValueError(f"{path}: missing columns {', '.join(sorted(missing))}")
        result = list(rows)
    if any(None in row or any(value is None for value in row.values()) for row in result):
        raise ValueError(f"{path}: malformed CSV row")
    return result


def _replace_text(path: Path, write) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="",
                                dir=path.parent, delete=False) as file:
            draft = Path(file.name)
            write(file)
        os.replace(draft, path)
    finally:
        if draft is not None:
            draft.unlink(missing_ok=True)


def write_csv(path: Path, fields, rows) -> None:
    def write(file):
        writer = csv.DictWriter(file, fields)
        writer.writeheader()
        writer.writerows(rows)

    _replace_text(path, write)


def write_json(path: Path, payload) -> None:
    _replace_text(path, lambda file: json.dump(payload, file, indent=2, ensure_ascii=False, default=str))


def _check_minutes(bars: list[Bar]) -> list[Bar]:
    if not bars:
        raise ValueError("No minute bars were supplied.")
    if any(right.start - left.start != timedelta(minutes=1) for left, right in zip(bars, bars[1:])):
        raise ValueError("Minute bars contain a gap, duplicate, or out-of-order timestamp.")
    return bars


def normalize_binance(archives: list[Path], destination: Path) -> int:
    rows = []
    bars = []
    for archive in archives:
        with ZipFile(archive) as source:
            candidates = [name for name in source.namelist() if name.endswith(".csv")]
            if len(candidates) != 1:
                raise ValueError(f"{archive}: expected one candle CSV.")
            with source.open(candidates[0]) as raw, io.TextIOWrapper(raw, encoding="utf-8-sig") as decoded:
                for row in csv.reader(decoded):
                    if len(row) < 5:
                        raise ValueError(f"{archive}: incomplete OHLC row.")
                    stamp = utc_timestamp(row[0])
                    opening, high, low, close = map(Decimal, row[1:5])
                    if low > min(opening, close) or high < max(opening, close):
                        raise ValueError(f"{archive}: inconsistent OHLC at {stamp}.")
                    bars.append(Bar(stamp, low, close))
                    rows.append(dict(zip(SPOT_FIELDS, (stamp.isoformat(), opening, high, low, close))))
    _check_minutes(bars)
    write_csv(destination, SPOT_FIELDS, rows)
    return len(rows)


def read_market_bars(path: Path) -> list[Bar]:
    return _check_minutes([
        Bar(utc_timestamp(row["minute_start_utc"]), Decimal(row["low_usdc_per_eth"]),
            Decimal(row["close_usdc_per_eth"]))
        for row in read_csv(path, SPOT_FIELDS)
    ])


def read_scenario(path: Path) -> list[Bar]:
    return _check_minutes([
        Bar(utc_timestamp(row["minute_start_utc"]), Decimal(row["base_low_usdc_per_eth"]),
            Decimal(row["base_close_usdc_per_eth"]))
        for row in read_csv(path, ("minute_start_utc", "base_low_usdc_per_eth", "base_close_usdc_per_eth"))
    ])


@dataclass(frozen=True)
class Snapshot:
    block: int
    timestamp: datetime
    positions: list[Position]


def read_snapshot(path: Path, expected_block: int = SNAPSHOT_BLOCK) -> Snapshot:
    positions = []
    accounts = set()
    timestamps = set()
    for row in read_csv(path, SNAPSHOT_FIELDS):
        account = row["account"].lower()
        if int(row["chain_id"]) != 1 or row["pool_address"].lower() != POOL:
            raise ValueError("Snapshot includes a different chain or Aave pool.")
        if int(row["block_number"]) != expected_block:
            raise ValueError(f"Snapshot must be pinned to block {expected_block}.")
        if account in accounts:
            raise ValueError(f"Duplicate snapshot account: {account}")
        accounts.add(account)
        timestamps.add(utc_timestamp(row["block_time_utc"]))
        position = Position(account, Decimal(row["collateral_weth"]), Decimal(row["debt_usdc"]),
                            Decimal(row["liquidation_threshold"]))
        if not position.collateral or not position.debt:
            raise ValueError("Snapshot must contain active WETH/USDC positions only.")
        positions.append(position)
    if not positions or len(timestamps) != 1:
        raise ValueError("Expected a nonempty snapshot with one block timestamp.")
    return Snapshot(expected_block, timestamps.pop(), positions)

