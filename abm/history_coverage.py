"""Check the approved 180 daily archive windows before computing any hit rates."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from hashlib import file_digest
import io
import json
from pathlib import Path
from time import sleep
from urllib.error import URLError
from urllib.request import urlopen
from zipfile import ZipFile

from .data import POOL, read_csv, utc_timestamp, write_csv, write_json
from .sources import USDC, WETH, _graph, _post, graph_token

RANGES = (("pre", date(2025, 7, 12), date(2025, 10, 9)),
          ("post", date(2025, 10, 12), date(2026, 1, 9)))
ONE_DAY = timedelta(days=1)
PROVIDER = "0x2f39d218133afab8f2b819b1066c7e434ad94e9e"
USDC_RESERVE = USDC + PROVIDER
PRIMARY_ARCHIVE = "https://eth.drpc.org"
FIELDS = (
    "date_utc", "period", "spot_prior_rows", "spot_prior_unique", "spot_following_rows",
    "spot_following_unique", "spot_ok", "snapshot_block", "block_time_utc", "block_hash",
    "next_block_time_utc", "archive_rpc", "aave_oracle", "weth_usd", "usdc_usd",
    "weth_normalized_income", "usdc_normalized_variable_debt",
    "archive_ok", "graph_probe_ok", "coverage_ok", "notes",
)


def approved_days():
    return [(first + i * ONE_DAY, group) for group, first, last in RANGES
            for i in range((last - first).days + 1)]


def complete_day(minutes: set[int], rows: int) -> bool:
    return rows == 1440 and minutes == set(range(1440))


def verify_bracket(cutoff: datetime, current: datetime, following: datetime) -> bool:
    return current < cutoff <= following


def _read_spot(archives: Path):
    unique = defaultdict(set)
    counts = Counter()
    source_files = []
    for file in sorted(archives.glob("ETHUSDC-1m-????-??.zip")):
        with file.open("rb") as src:
            digest = file_digest(src, "sha256").hexdigest()
        source_files.append({"file": file.name, "sha256": digest})
        with ZipFile(file) as archive:
            entries = [name for name in archive.namelist() if name.endswith(".csv")]
            if len(entries) != 1:
                raise ValueError(f"{file.name} must contain one CSV.")
            with archive.open(entries[0]) as raw, io.TextIOWrapper(raw, encoding="utf-8-sig") as src:
                for row in csv.reader(src):
                    if len(row) < 5:
                        raise ValueError(f"{file.name} contains an incomplete candle.")
                    stamp = utc_timestamp(row[0])
                    if stamp.second or stamp.microsecond or stamp.strftime("%Y-%m") != file.stem[-7:]:
                        raise ValueError(f"Unexpected candle timestamp {stamp} in {file.name}.")
                    open_price, high, low, close = map(Decimal, row[1:5])
                    if not 0 < low <= min(open_price, close) <= max(open_price, close) <= high:
                        raise ValueError(f"Invalid OHLC at {stamp} in {file.name}.")
                    counts[stamp.date()] += 1
                    unique[stamp.date()].add(stamp.hour * 60 + stamp.minute)
    return unique, counts, source_files


def _rpc_batch(url, calls):
    payload = [{"jsonrpc": "2.0", "id": i, "method": method, "params": params}
               for i, (method, params) in enumerate(calls)]
    response = _post(url, payload)
    if not isinstance(response, list):
        raise ValueError("Archive RPC returned a non-batch response.")
    by_id = {item["id"]: item for item in response if "id" in item}
    if len(by_id) != len(calls):
        raise ValueError("Archive RPC returned an incomplete batch.")
    result = []
    for i, (method, _) in enumerate(calls):
        item = by_id[i]
        if "error" in item or item.get("result") is None:
            code = (item.get("error") or {}).get("code")
            raise ValueError(f"{method} failed at archive RPC (code {code}).")
        result.append(item["result"])
    return result


def _words(payload):
    return [int(payload[i:i + 64], 16) for i in range(2, len(payload), 64)]


def _get_archive(cutoff, rpc_url):
    # The timestamp index supplies a candidate. Ethereum headers prove the boundary.
    with urlopen(f"https://coins.llama.fi/block/ethereum/{int(cutoff.timestamp())}", timeout=15) as source:
        number = int(json.load(source)["height"])

    def block_time(header):
        return datetime.fromtimestamp(int(header["timestamp"], 16), UTC)

    for _ in range(6):
        box, following, provider_value = _rpc_batch(rpc_url, [
            ("eth_getBlockByNumber", [hex(number), False]),
            ("eth_getBlockByNumber", [hex(number + 1), False]),
            ("eth_call", [{"to": PROVIDER, "data": "0xfca513a8"}, hex(number)]),
        ])
        current_time, next_time = block_time(box), block_time(following)
        if verify_bracket(cutoff, current_time, next_time):
            break
        number += -1 if current_time >= cutoff else 1
    else:
        raise ValueError("Timestamp index could not be bracketed by six archive header checks.")

    oracle_address = "0x" + provider_value[-40:]
    body = "0x9d23d9f2" + f"{32:064x}{2:064x}" + WETH[2:].zfill(64) + USDC[2:].zfill(64)
    result = _rpc_batch(rpc_url, [
        ("eth_call", [{"to": oracle_address, "data": body}, hex(number)]),
        ("eth_call", [{"to": POOL, "data": "0xd15e0053" + WETH[2:].zfill(64)}, hex(number)]),
        ("eth_call", [{"to": POOL, "data": "0x386497fd" + USDC[2:].zfill(64)}, hex(number)]),
    ])
    offset, length, weth, usdc = _words(result[0])
    income, debt = (int(word, 16) for word in result[1:])
    if offset != 32 or length != 2 or min(weth, usdc, income, debt) <= 0:
        raise ValueError("Unexpected historical oracle response or reserve index.")
    return {
        "snapshot_block": number, "block_time_utc": current_time, "block_hash": box["hash"],
        "next_block_time_utc": next_time, "archive_rpc": rpc_url, "aave_oracle": oracle_address,
        "weth_usd": Decimal(weth).scaleb(-8), "usdc_usd": Decimal(usdc).scaleb(-8),
        "weth_normalized_income": income, "usdc_normalized_variable_debt": debt,
    }


def _graph_batch(rows, token):
    fields = []
    for i, row in enumerate(rows):
        number = int(row["snapshot_block"])
        fields.append(f'm{i}: _meta(block: {{number: {number}}}) {{ block {{ number hash }} hasIndexingErrors }}')
        fields.append(f'r{i}: reserves(block: {{number: {number}}}, '
                      f'where: {{underlyingAsset_in: ["{WETH}", "{USDC}"]}}) '
                      '{ underlyingAsset pool { pool } reserveLiquidationThreshold }')
        fields.append(f'u{i}: userReserves(block: {{number: {number}}}, first: 1, '
                      f'where: {{reserve: "{USDC_RESERVE}", scaledVariableDebt_gt: "0"}}) '
                      '{ id scaledVariableDebt user { id reserves(first: 10) { '
                      'scaledATokenBalance scaledVariableDebt usageAsCollateralEnabledOnUser } } }')
    data = _graph("query DailyCoverage {" + "\n".join(fields) + "}", {}, token)
    verdict = []
    for i, row in enumerate(rows):
        meta = data[f"m{i}"]
        assets = {item["underlyingAsset"].lower() for item in data[f"r{i}"]
                  if (item["pool"]["pool"] or "").lower() == POOL}
        borrowers = data[f"u{i}"]
        returned = meta.get("block") if meta else None
        ok = (returned and returned["number"] == row["snapshot_block"]
              and (returned["hash"] is None or returned["hash"].lower() == row["block_hash"].lower())
              and not meta["hasIndexingErrors"] and assets == {WETH, USDC}
              and borrowers and int(borrowers[0]["scaledVariableDebt"]) > 0
              and borrowers[0]["user"]["reserves"])
        verdict.append(bool(ok))
    return verdict


def run(data_dir: Path, out: Path, rpc_url: str, key_file: Path, retry_missing=False):
    unique, counts, archives = _read_spot(data_dir / "raw")
    token = graph_token(key_file)
    previous = {}
    if retry_missing:
        previous = {row["date_utc"]: row for row in read_csv(out / "coverage.csv")}

    def make_row(day_info):
        day, group = day_info
        d_before = day - ONE_DAY
        row = {
            "date_utc": day.isoformat(), "period": group,
            "spot_prior_rows": counts[d_before], "spot_prior_unique": len(unique[d_before]),
            "spot_following_rows": counts[day], "spot_following_unique": len(unique[day]),
            "spot_ok": all(complete_day(unique[key], counts[key]) for key in (d_before, day)),
            "archive_ok": False, "graph_probe_ok": False, "notes": [],
        }
        if not row["spot_ok"]:
            row["notes"].append("Missing or duplicate Binance minute data.")
        old = previous.get(day.isoformat())
        if old and old["archive_ok"] == "True":
            archive_columns = FIELDS[7:17]
            row.update({key: old.get(key, "") for key in archive_columns})
            row["snapshot_block"] = int(row["snapshot_block"])
            row["archive_rpc"] = row["archive_rpc"] or PRIMARY_ARCHIVE
            row["archive_ok"] = True
            row["graph_probe_ok"] = old["graph_probe_ok"] == "True"
            return row
        cutoff = datetime(day.year, day.month, day.day, tzinfo=UTC)
        for attempt in range(2):
            try:
                row.update(_get_archive(cutoff, rpc_url))
                row["archive_ok"] = True
                break
            except (OSError, URLError, ValueError, KeyError) as error:
                if attempt == 0:
                    sleep(1)
                else:
                    row["notes"].append(f"Archive: {error}")
        return row

    dates = approved_days()
    rows = []
    with ThreadPoolExecutor(max_workers=2 if retry_missing else 4) as pool:
        for row in pool.map(make_row, dates):
            rows.append(row)
            if len(rows) % 30 == 0:
                print(f"Archive checks finished: {len(rows)}/{len(dates)}", flush=True)

    good = [row for row in rows if row["archive_ok"] and not row["graph_probe_ok"]]
    for i in range(0, len(good), 6):
        group = good[i:i + 6]
        try:
            verdict = _graph_batch(group, token)
        except (ValueError, OSError, KeyError):
            verdict = [False] * len(group)
        for row, ok in zip(group, verdict):
            if not ok:
                try:
                    ok = _graph_batch([row], token)[0]
                except (ValueError, OSError, KeyError) as error:
                    row["notes"].append(f"The Graph: {error}")
                else:
                    if not ok:
                        row["notes"].append("The Graph did not confirm the exact block and WETH/USDC data.")
            row["graph_probe_ok"] = ok
        if min(i + 6, len(good)) % 30 == 0:
            print(f"The Graph probes finished: {min(i + 6, len(good))}/{len(good)}", flush=True)

    for row in rows:
        row["coverage_ok"] = row["spot_ok"] and row["archive_ok"] and row["graph_probe_ok"]
        row["notes"] = " | ".join(row["notes"])
    groups = {}
    for name, _, _ in RANGES:
        window = [row for row in rows if row["period"] == name]
        groups[name] = {"scheduled": len(window),
                        **{field: sum(row[field] for row in window) for field in
                           ("spot_ok", "archive_ok", "graph_probe_ok", "coverage_ok")}}
    report = {
        "snapshot_hour_utc": "00:00", "periods": groups,
        "archives": archives,
        "missing_days": [row for row in rows if not row["coverage_ok"]],
        "scope": "minute windows and exact-block source probes; not full daily snapshots",
        "snapshot_rows_downloaded": False, "hit_rates_computed": False,
    }
    write_csv(out / "coverage.csv", FIELDS, rows)
    write_json(out / "coverage_summary.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rpc-url", default=PRIMARY_ARCHIVE)
    parser.add_argument("--key-file", type=Path, default=Path(".graph-api-key"))
    parser.add_argument("--data-dir", type=Path, default=Path("data/history"))
    parser.add_argument("--out", type=Path, default=Path("results/history_coverage"))
    parser.add_argument("--retry-missing", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(args.data_dir, args.out, args.rpc_url, args.key_file, args.retry_missing),
                     ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
