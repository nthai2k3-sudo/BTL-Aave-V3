"""Collect and audit daily Aave positions at the approved historical blocks."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, date, datetime, time
from decimal import Decimal, localcontext
import json
from pathlib import Path

from .audit_snapshot import audit
from .data import SNAPSHOT_FIELDS, read_csv, read_snapshot, utc_timestamp, write_csv, write_json
from .history_coverage import FIELDS as COVERAGE_FIELDS, PRIMARY_ARCHIVE, approved_days
from .sources import pull_snapshot

ARCHIVES = (PRIMARY_ARCHIVE, "https://eth-mainnet.public.blastapi.io")
FIELDS = ("date_utc", "period", "snapshot_block", "status", "indexed_positions",
          "audited_positions", "already_eligible", "prospective", "source", "error")


def is_already_eligible(row, weth_usd, usdc_usd):
    with localcontext() as ctx:
        ctx.prec = 60
        collateral = Decimal(row["collateral_weth"]) * weth_usd
        threshold = Decimal(row["liquidation_threshold"])
        debt = Decimal(row["debt_usdc"]) * usdc_usd
        return collateral * threshold < debt


def indexed_manifest(directory, row, cutoff, block):
    meta = json.loads((directory / "snapshot_manifest.json").read_text(encoding="utf-8"))
    if (meta["block_number"] != block or meta["block_hash"].lower() != row["block_hash"].lower()
            or utc_timestamp(meta["cutoff_utc"]) != cutoff
            or utc_timestamp(meta["block_time_utc"]) != utc_timestamp(row["block_time_utc"])
            or utc_timestamp(meta["next_block_time_utc"]) != utc_timestamp(row["next_block_time_utc"])
            or any(int(meta[key]) != int(row[key]) for key in
                   ("weth_normalized_income", "usdc_normalized_variable_debt"))):
        raise ValueError("Snapshot manifest disagrees with approved block or reserve indices.")
    indexed = read_snapshot(directory / "snapshot_indexed.csv", expected_block=block)
    if len(indexed.positions) != meta["selected_positions"]:
        raise ValueError("Indexed positions do not reconcile with the manifest.")
    return meta


def audit_partition(directory, output, row, block, meta):
    audit_meta = json.loads((directory / "snapshot_audit.json").read_text(encoding="utf-8"))
    read_snapshot(directory / "snapshot.csv", expected_block=block)
    positions = read_csv(directory / "snapshot.csv", SNAPSHOT_FIELDS)
    count = len(positions)
    if (audit_meta["block_number"] != block or audit_meta["audited_positions"] != count
            or audit_meta["indexed_positions"] != meta["selected_positions"]
            or count + audit_meta["removed_zero_usdc_debt"] + audit_meta["removed_scope_mismatch"]
            != meta["selected_positions"]):
        raise ValueError("Audit counts do not reconcile with indexed and audited positions.")
    weth_usd, usdc_usd = Decimal(row["weth_usd"]), Decimal(row["usdc_usd"])
    if not (weth_usd > 0 and usdc_usd > 0):
        raise ValueError("Snapshot oracle prices must be positive.")
    eligible, prospective = [], []
    for position in positions:
        group = eligible if is_already_eligible(position, weth_usd, usdc_usd) else prospective
        group.append(position)
    write_csv(output / "snapshot_already_eligible.csv", SNAPSHOT_FIELDS, eligible)
    write_csv(output / "snapshot_prospective.csv", SNAPSHOT_FIELDS, prospective)
    return dict(indexed_positions=meta["selected_positions"], audited_positions=count,
                already_eligible=len(eligible), prospective=len(prospective))


def collect(row, root, key_file):
    result = {key: row[key] for key in FIELDS[:3]}
    day = row["date_utc"]
    block = int(row["snapshot_block"])
    cutoff = datetime.combine(date.fromisoformat(day), time(), UTC)
    output = root / "snapshots" / day
    pilot = root / "pilots" / day
    directory = pilot if (pilot / "snapshot_audit.json").is_file() else output
    source = "pilot" if directory == pilot else "downloaded"
    endpoints = tuple(dict.fromkeys((row["archive_rpc"], *ARCHIVES)))
    errors = []
    for endpoint in endpoints:
        try:
            if (directory / "snapshot_manifest.json").is_file():
                meta = indexed_manifest(directory, row, cutoff, block)
            else:
                pull_snapshot(directory, endpoint, key_file, block, cutoff=cutoff, page_size=1000)
                meta = indexed_manifest(directory, row, cutoff, block)
            if not (directory / "snapshot_audit.json").is_file():
                audit(directory, endpoint, block, batch_size=200, max_workers=1)
            counts = audit_partition(directory, output, row, block, meta)
            return dict(result, status="complete", source=source, **counts)
        except (OSError, ValueError, KeyError, RuntimeError) as error:
            errors.append(f"{endpoint}: {error}")
    return dict(result, status="failed", error=" | ".join(errors))


def run(coverage, root, out, key_file, workers):
    rows = read_csv(coverage, COVERAGE_FIELDS)
    expected = [(day.isoformat(), period) for day, period in approved_days()]
    actual = [(row["date_utc"], row["period"]) for row in rows]
    if actual != expected or any(row["coverage_ok"] != "True" for row in rows):
        raise ValueError("Expected complete coverage for the exact approved days, in order.")

    completed = {}

    def checkpoint():
        ordered = [completed.get(row["date_utc"], {
            "date_utc": row["date_utc"], "period": row["period"],
            "snapshot_block": row["snapshot_block"], "status": "pending",
        }) for row in rows]
        write_csv(out / "progress.csv", FIELDS, ordered)
        summary = {
            "expected": len(rows),
            "status": dict(Counter(item["status"] for item in ordered)),
            "by_period": {period: dict(Counter(item["status"] for item in ordered
                                               if item["period"] == period))
                          for period in ("pre", "post")},
            "failed_days": [item for item in ordered if item["status"] == "failed"],
        }
        write_json(out / "summary.json", summary)
        return summary

    checkpoint()
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(collect, row, root, key_file) for row in rows]
        for future in as_completed(futures):
            item = future.result()
            completed[item["date_utc"]] = item
            checkpoint()
            print(f"{len(completed)}/{len(rows)} {item['date_utc']} {item['status']} "
                  f"{item.get('audited_positions', item.get('error', ''))}", flush=True)
    return checkpoint()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coverage", type=Path, default=Path("results/history_coverage/coverage.csv"))
    parser.add_argument("--data-dir", type=Path, default=Path("data/history"))
    parser.add_argument("--out", type=Path, default=Path("results/history_snapshots"))
    parser.add_argument("--key-file", type=Path, default=Path(".graph-api-key"))
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args()
    summary = run(args.coverage, args.data_dir, args.out, args.key_file, args.workers)
    if summary["failed_days"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

