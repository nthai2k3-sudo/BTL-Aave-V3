"""Replay the approved 180 daily price windows with ABM price feedback off."""
import argparse
from datetime import date
from decimal import Decimal
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from .data import SNAPSHOT_FIELDS, read_csv, read_snapshot, utc_timestamp, write_csv, write_json
from .history_coverage import ONE_DAY
from .history_hits import load_candles, verified_days
from .model import Config, ONE, ZERO, health_factor, simulate

EVENT_FIELDS = (
    "date_utc", "period", "snapshot_block", "minute_utc", "account", "already_eligible_at_snapshot",
    "oracle_spot_usdc", "usdc_repaid", "weth_sold", "expected_profit_usdc",
    "remaining_debt_usdc", "remaining_collateral_weth",
)


def run_without_feedback(positions, bars, initial_close, config):
    if config.impact_per_weth:
        raise ValueError("The fixed oracle floor is only valid with price feedback off.")
    oracle_floor = min(initial_close, min((bar.close for bar in bars[:-1]), default=initial_close))
    # A position that stays safe at the lowest oracle cannot change state in this run.
    candidates = [position for position in positions
                  if position.debt and position.collateral and health_factor(position, oracle_floor) < ONE]
    return simulate(candidates or positions[:1], bars, initial_close, config)


def load_daily_snapshot(root, check, row):
    iso = row["date_utc"]
    block = int(row["snapshot_block"])
    pilot = row["source"] == "pilot"
    directory = root / ("pilots" if pilot else "snapshots") / iso
    snapshot = read_snapshot(directory / "snapshot.csv", expected_block=block)
    if (snapshot.timestamp != utc_timestamp(check["block_time_utc"])
            or len(snapshot.positions) != int(row["audited_positions"])):
        raise ValueError(f"{iso}: audited positions do not match the checked snapshot.")
    eligible_rows = read_csv(root / "snapshots" / iso / "snapshot_already_eligible.csv", SNAPSHOT_FIELDS)
    eligible = {item["account"].lower() for item in eligible_rows}
    if (len(eligible) != len(eligible_rows) or len(eligible) != int(row["already_eligible"])
            or not eligible <= {position.account for position in snapshot.positions}
            or any(int(item["block_number"]) != block for item in eligible_rows)):
        raise ValueError(f"{iso}: inconsistent snapshot eligibility partition.")

    return snapshot, eligible


def daily_replay(root, check, row, bars, config):
    iso, period = row["date_utc"], row["period"]
    snapshot, eligible = load_daily_snapshot(root, check, row)
    block = snapshot.block
    day = date.fromisoformat(iso)
    prior, following = bars.get(day - ONE_DAY, []), bars.get(day, [])
    if len(prior) != 1440 or len(following) != 1440:
        raise ValueError(f"{iso}: expected complete prior and following 1-minute windows.")
    initial_close = prior[-1].close
    simulation = run_without_feedback(snapshot.positions, following, initial_close, config)
    if any(price.close != bar.close or price.low != bar.low or price.impact
           for price, bar in zip(simulation.minutes, following, strict=True)):
        raise ValueError(f"{iso}: the baseline modified an observed candle.")
    execution_oracle = {minute.start: minute.oracle for minute in simulation.minutes}
    events = [
        dict(zip(EVENT_FIELDS, (
            iso, period, block, stamp.isoformat(), event.position.account,
            event.position.account in eligible, execution_oracle[stamp], event.debt_repaid,
            event.weth_received, event.expected_profit, event.position.debt, event.position.collateral,
        )))
        for stamp, event in simulation.transactions
    ]
    started_eligible = [event for event in events if event["already_eligible_at_snapshot"]]
    daily = dict(date_utc=iso, period=period, snapshot_block=block, minutes=len(following),
                 positions=len(snapshot.positions), already_eligible_at_snapshot=len(eligible),
                 reference_spot_usdc=initial_close, spot_low_usdc=min(bar.low for bar in following),
                 modeled_liquidations=len(events), first_modeled_liquidation_utc=(
                     events[0]["minute_utc"] if events else None),
                 modeled_wallets=len({event["account"] for event in events}),
                 modeled_usdc_repaid=sum((event["usdc_repaid"] for event in events), ZERO),
                 modeled_weth_sold=sum((event["weth_sold"] for event in events), ZERO),
                 liquidations_from_already_eligible=len(started_eligible),
                 liquidations_from_prospective=len(events) - len(started_eligible),
                 usdc_repaid_from_already_eligible=sum((event["usdc_repaid"]
                                                       for event in started_eligible), ZERO))
    return daily, events


def summarize(days):
    return dict(days=len(days), positions=sum(row["positions"] for row in days),
                days_with_liquidation=sum(row["modeled_liquidations"] > 0 for row in days),
                modeled_liquidations=sum(row["modeled_liquidations"] for row in days),
                median_daily_liquidations=median(row["modeled_liquidations"] for row in days),
                modeled_usdc_repaid=sum(row["modeled_usdc_repaid"] for row in days),
                modeled_weth_sold=sum(row["modeled_weth_sold"] for row in days),
                liquidations_from_already_eligible=sum(row["liquidations_from_already_eligible"]
                                                        for row in days),
                liquidations_from_prospective=sum(row["liquidations_from_prospective"] for row in days))


def run(root, coverage, progress, config_file, out):
    approved = list(verified_days(coverage, progress))
    raw = json.loads(config_file.read_text(encoding="utf-8"))
    config = Config(Decimal(raw["bonus_fraction"]), Decimal(raw["cost_usdc"]),
                    ZERO, "once_per_minute")
    with TemporaryDirectory() as scratch:
        bars = load_candles(root, coverage, Path(scratch))

    days, ledger = [], []
    for check, row in approved:
        daily, events = daily_replay(root, check, row, bars, config)
        days.append(daily)
        ledger.extend(events)
    summary = {
        "price_input": "Binance Spot ETH/USDC 1m observed candles",
        "price_feedback": "off",
        "initialization": "all audited positions reset at each independent 00:00 UTC snapshot",
        "simulated_oracle": "previous Binance minute close",
        "bonus_fraction": config.bonus,
        "cost_usdc": config.cost_usdc,
        "all": summarize(days),
        "by_period": {period: summarize([row for row in days if row["period"] == period])
                      for period in ("pre", "post")},
    }
    write_csv(out / "daily_summary.csv", tuple(days[0]), days)
    write_csv(out / "modeled_liquidations.csv", EVENT_FIELDS, ledger)
    write_json(out / "summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data/history"))
    parser.add_argument("--coverage", type=Path, default=Path("results/history_coverage"))
    parser.add_argument("--progress", type=Path, default=Path("results/history_snapshots/progress.csv"))
    parser.add_argument("--config", type=Path, default=Path("inputs/run_config.json"))
    parser.add_argument("--out", type=Path, default=Path("results/history_abm_off"))
    args = parser.parse_args()
    try:
        summary = run(args.data_dir, args.coverage, args.progress, args.config, args.out)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Error: {error}\n")
    print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()
