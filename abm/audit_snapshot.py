"""Verify snapshot rows against read-only historical contract calls."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import json
from pathlib import Path

from .data import POOL, SNAPSHOT_BLOCK, SNAPSHOT_FIELDS, read_csv, read_snapshot, write_csv, write_json
from .sources import retry_source, rpc, USDC, WETH

MULTICALL = "0xca11bde05977b3631167028862be2a173976ca11"
ADDRESSES_PROVIDER = "0x2f39d218133afab8f2b819b1066c7e434ad94e9e"
BORROW_MASK = int("55" * 32, 16)


def _word(value: int) -> str:
    return f"{value:064x}"


def _address(address: str) -> str:
    return _word(int(address, 16))


def _unpack(raw: str) -> list[int]:
    return [int(raw[index:index + 64], 16) for index in range(2, len(raw), 64)]


def batch_views(endpoint: str, block: int, calls: list[tuple[str, str]]) -> list[list[int]]:
    offset = len(calls) * 32
    offsets = []
    payloads = []
    for address, data in calls:
        nbytes = len(data) // 2
        padded = data.ljust(((len(data) + 63) // 64) * 64, "0")
        entry = _address(address) + _word(0) + _word(96) + _word(nbytes) + padded
        offsets.append(_word(offset))
        payloads.append(entry)
        offset += len(entry) // 2
    payload = "0x82ad56cb" + _word(32) + _word(len(calls)) + "".join(offsets + payloads)
    result = _unpack(rpc(endpoint, "eth_call", {"to": MULTICALL, "data": payload}, hex(block)))
    if not result or result[:2] != [32, len(calls)]:
        raise ValueError("Unexpected archive multicall result.")
    entries = []
    for head in result[2:2 + len(calls)]:
        start = 2 + head // 32
        success, offset = result[start:start + 2]
        length_at = start + offset // 32
        length = result[length_at]
        words = result[length_at + 1:length_at + 1 + length // 32]
        if success != 1 or length % 32 or len(words) * 32 != length:
            raise ValueError("Historical reserve view failed or returned incomplete data.")
        entries.append(words)
    return entries


def audit(data: Path, endpoint: str, block: int = SNAPSHOT_BLOCK,
          *, batch_size: int = 24, max_workers: int = 4) -> dict:
    source = data / "snapshot_indexed.csv"
    if not source.exists():
        source = data / "snapshot.csv"
    snapshot = read_snapshot(source, expected_block=block)
    indexed = read_csv(source, SNAPSHOT_FIELDS)
    provider = "0x" + rpc(endpoint, "eth_call",
                           {"to": ADDRESSES_PROVIDER, "data": "0xe860accb"}, hex(snapshot.block))[-40:]

    def read_group(group):
        calls = []
        for row in group:
            account = _address(row["account"])
            calls.extend([
                (POOL, "4417a583" + account),
                (POOL, "bf92857c" + account),
                (provider, "28dd2d01" + _address(WETH) + account),
                (provider, "28dd2d01" + _address(USDC) + account),
            ])
        raw = retry_source(batch_views, endpoint, snapshot.block, calls)
        kept = []
        no_debt = other = corrected = 0
        for index, row in enumerate(group):
            config, account_data, weth, usdc = raw[index * 4:index * 4 + 4]
            config = config[0]
            current_debt = usdc[1] + usdc[2]
            if not current_debt:
                no_debt += 1
                continue
            if ((config & BORROW_MASK).bit_count() != 1 or
                    (config & (BORROW_MASK << 1)).bit_count() != 1 or
                    not weth[0] or not weth[-1]):
                other += 1
                continue
            collateral = Decimal(weth[0]).scaleb(-18)
            debt = Decimal(current_debt).scaleb(-6)
            threshold = Decimal(account_data[3]).scaleb(-4)
            corrected += (collateral != Decimal(row["collateral_weth"])
                          or debt != Decimal(row["debt_usdc"])
                          or threshold != Decimal(row["liquidation_threshold"]))
            kept.append(dict(row, collateral_weth=collateral, debt_usdc=debt,
                             liquidation_threshold=threshold))
        return kept, no_debt, other, corrected

    groups = [indexed[i:i + batch_size] for i in range(0, len(indexed), batch_size)]
    rows = []
    no_debt = other = changed = 0
    with ThreadPoolExecutor(max_workers=max_workers) as workers:
        for kept, removed, changed_scope, changed_values in workers.map(read_group, groups):
            rows.extend(kept)
            no_debt += removed
            other += changed_scope
            changed += changed_values
    if not rows or len(rows) + no_debt + other != len(indexed):
        raise ValueError("Historical audit did not account for every indexed row.")
    summary = {"block_number": snapshot.block, "indexed_positions": len(indexed),
               "audited_positions": len(rows), "removed_zero_usdc_debt": no_debt,
               "removed_scope_mismatch": other, "updated_balances_or_threshold": changed,
               "coverage": "verified all rows included in the subgraph snapshot"}
    write_csv(data / "snapshot_indexed.csv", SNAPSHOT_FIELDS, indexed)
    write_csv(data / "snapshot.csv", SNAPSHOT_FIELDS, rows)
    write_json(data / "snapshot_audit.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rpc-url", required=True)
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    args = parser.parse_args()
    try:
        print(json.dumps(audit(args.data_dir, args.rpc_url), indent=2))
    except (OSError, ValueError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()


