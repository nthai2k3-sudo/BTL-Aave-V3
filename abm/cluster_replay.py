"""Overlay audited snapshot clusters on observed Binance and Aave data."""
import argparse
from datetime import timedelta
from decimal import Decimal
import json
from pathlib import Path

from .analysis import build_zones, measure_zones
from .data import read_csv, read_market_bars, read_snapshot, utc_timestamp, write_csv, write_json
from .model import Config, simulate
from .observed import EVENT_FIELDS, ORACLE_FIELDS
from .sources import CUTOFF

DAY = timedelta(hours=24)
MINUTE = timedelta(minutes=1)


def describe_cluster(zone, bars, oracle_observations, events) -> dict:
    start = bars[0].start
    matching = [
        (utc_timestamp(row["block_time_utc"]), row) for row in events
        if row["account"].lower() in zone.accounts
        and start <= utc_timestamp(row["block_time_utc"]) < start + DAY
    ]
    matching.sort(key=lambda item: item[0])
    measure = measure_zones(bars, [zone], "strict", [60])[0]
    touch = measure["first_touch_utc"]
    first_oracle = next(
        ((stamp, price) for stamp, price in oracle_observations
         if start <= stamp < start + DAY and price <= zone.upper), (None, None)
    )
    return {
        "zone_index": zone.index,
        "range_lower_usdc": zone.lower,
        "range_upper_usdc": zone.upper,
        "snapshot_debt_usdc": zone.debt,
        "snapshot_positions": len(zone.accounts),
        "spot_first_touch_minute_utc": touch,
        "spot_first_break_minute_utc": measure["first_break_utc"],
        "spot_recovered_at_utc": measure["recovery_utc"],
        "first_sampled_oracle_in_or_below_zone_utc": first_oracle[0],
        "first_sampled_oracle_in_or_below_zone_usdc": first_oracle[1],
        "first_liquidation_utc": matching[0][0] if matching else None,
        "liquidation_events_24h": len(matching),
        "liquidated_wallets_24h": len({row["account"].lower() for _, row in matching}),
        "usdc_repaid_24h": sum((Decimal(row["debt_repaid_usdc"]) for _, row in matching), Decimal(0)),
        "events_before_spot_touch_minute": sum(stamp < touch for stamp, _ in matching) if touch else None,
        "events_in_spot_touch_minute": sum(touch <= stamp < touch + MINUTE for stamp, _ in matching)
        if touch else None,
        "events_in_60min_from_touch_minute": sum(touch <= stamp < touch + 60 * MINUTE for stamp, _ in matching)
        if touch else None,
    }


def unique_logs(logs):
    seen = {}
    for row in logs:
        key = (row["tx_hash"].lower(), int(row["log_index"]))
        if key in seen and seen[key] != row:
            raise ValueError(f"Conflicting liquidation log {key}")
        seen[key] = row
    return list(seen.values())


def compare_clusters(zones, matched, sales):
    rows = []
    for zone in zones:
        logs = [r for r in matched if r["zone_index"] == zone.index]
        trades = [(t, e) for t, e in sales if e.position.account.lower() in zone.accounts]
        first = min((t for t, _ in trades), default=None)
        observed = min((utc_timestamp(r["block_time_utc"]) for r in logs), default=None)
        amount = sum((e.debt_repaid for _, e in trades), Decimal(0))
        actual = sum((Decimal(r["debt_repaid_usdc"]) for r in logs), Decimal(0))
        rows.append(dict(zone_index=zone.index, abm_first_utc=first, chain_first_utc=observed,
                         difference_minutes=(first - observed.replace(second=0, microsecond=0)) // MINUTE
                         if observed and first else None,
                         abm_wallets=len({e.position.account.lower() for _, e in trades}),
                         chain_wallets=len({r["account"].lower() for r in logs}),
                         abm_liquidations=len(trades), chain_events=len(logs),
                         chain_transactions=len({r["tx_hash"].lower() for r in logs}),
                         abm_repaid_usdc=amount, chain_repaid_usdc=actual, difference_usdc=amount-actual))
    return rows


def generate(data: Path, config: Path, output: Path) -> dict:
    snapshot = read_snapshot(data / "snapshot.csv")
    audit = json.loads((data / "snapshot_audit.json").read_text(encoding="utf-8"))
    if audit["block_number"] != snapshot.block or len(snapshot.positions) != audit["audited_positions"]:
        raise ValueError("Snapshot and archival audit disagree.")
    settings = json.loads(config.read_text(encoding="utf-8-sig"))
    large_zone_ids = settings.get("large_zone_ids")
    if not large_zone_ids or any(type(index) is not int for index in large_zone_ids):
        raise ValueError("Specify the approved large zone IDs in run_config.json.")

    spot = read_market_bars(data / "spot_1m.csv")
    initial_close = next(bar.close for bar in spot if bar.start + MINUTE == CUTOFF)
    # The extra two hours preserve 60-minute follow-up after late touches.
    bars = [bar for bar in spot if CUTOFF <= bar.start < CUTOFF + DAY + timedelta(hours=2)]
    if not bars or bars[0].start != CUTOFF or bars[-1].start + MINUTE < CUTOFF + DAY + 60 * MINUTE:
        raise ValueError("Spot candles do not cover the 24-hour window and follow-up.")
    coverage = json.loads((data / "chain_sample_manifest.json").read_text(encoding="utf-8"))
    if not coverage.get("liquidation_full_window"):
        raise ValueError("Replay needs all case-window liquidation logs.")
    if (utc_timestamp(coverage["first_block_utc"]) > CUTOFF or
            utc_timestamp(coverage["last_block_utc"]) < CUTOFF + DAY):
        raise ValueError("Manifest does not span the comparison window.")
    logs = unique_logs(read_csv(data / coverage["events_file"], EVENT_FIELDS))
    oracle_rows = read_csv(data / "oracle_sample.csv", ORACLE_FIELDS)
    oracle = [(utc_timestamp(row["block_time_utc"]), Decimal(row["usdc_per_weth"]))
              for row in oracle_rows]
    zones = [zone for zone in build_zones(snapshot.positions, initial_close, set(large_zone_ids)) if zone.large]
    memberships = {account: zone.index for zone in zones for account in zone.accounts}
    results = [describe_cluster(zone, bars, oracle, logs) for zone in zones]
    matched = [
        {"zone_index": memberships[row["account"].lower()], **row} for row in logs
        if row["account"].lower() in memberships
        and CUTOFF <= utc_timestamp(row["block_time_utc"]) < CUTOFF + DAY
    ]
    if len(matched) != sum(row["liquidation_events_24h"] for row in results):
        raise ValueError("Per-cluster wallet joins do not reconcile with the combined output.")
    config_off = Config(Decimal(settings["bonus_fraction"]), Decimal(settings["cost_usdc"]),
                        Decimal(0), "once_per_minute")
    simulated = simulate(snapshot.positions, bars[:1440], initial_close, config_off)
    comparison = compare_clusters(zones, matched, simulated.transactions)
    write_csv(output / "abm_onchain_by_zone.csv", tuple(comparison[0]), comparison)
    write_csv(output / "cluster_summary.csv", tuple(results[0]), results)
    write_csv(output / "cluster_liquidations.csv", ("zone_index", *EVENT_FIELDS), matched)
    summary = {
        "snapshot_block": snapshot.block, "reference_spot_usdc": initial_close,
        "from_utc": CUTOFF, "to_utc_exclusive": CUTOFF + DAY,
        "membership": "frozen at the audited snapshot; subsequent position changes can shift thresholds",
        "oracle": "archival samples; crossing the band is not the first eligibility time of each wallet",
        "spot_touch": "one-minute interval; ordering of events during that interval is unresolved",
        "clusters": results,
    }
    write_json(output / "cluster_summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--config", type=Path, default=Path("inputs/run_config.json"))
    parser.add_argument("--out", type=Path, default=Path("results/replay"))
    args = parser.parse_args()
    try:
        result = generate(args.data_dir, args.config, args.out)
    except (OSError, ValueError, KeyError, StopIteration) as error:
        parser.exit(1, f"Error: {error}\n")
    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()

