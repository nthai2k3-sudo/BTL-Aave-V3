import argparse
from dataclasses import asdict
from datetime import timedelta
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path

from .analysis import ZONE_FIELDS, build_zones, measure_zones
from .data import normalize_binance, read_market_bars, read_scenario, read_snapshot, write_csv, write_json
from .model import Config, simulate
from .observed import check_archival_transactions, check_direct_swaps, import_chain_sample, replay
from .sources import CUTOFF, pull_snapshot

LEVELS = ("deep", "medium", "thin")
ZONE_INFO_FIELDS = ("zone_index", "upper", "lower", "debt_usdc")
PROJECT_DIR = Path(__file__).resolve().parent.parent


def _load_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _as_number(value, name):
    if value is None:
        raise ValueError(f"{name} is pending approval.")
    value = Decimal(str(value))
    if not value.is_finite():
        raise ValueError(f"{name} must be finite.")
    return value


def _prepare(data, out=None):
    raw = data / "raw"
    bars = normalize_binance(
        [raw / f"ETHUSDC-1m-2025-10-{day}.zip" for day in (10, 11)], data / "spot_1m.csv"
    )
    coverage = raw / "case-coverage.json"
    if coverage.is_file():
        chain = import_chain_sample(raw / "case-oracle.json", raw / "case-liquidations.json", data, coverage)
    else:
        chain = import_chain_sample(raw / "pilot-oracle.json", raw / "pilot-liquidations.json", data)
    snapshot = read_snapshot(data / "snapshot.csv") if (data / "snapshot.csv").exists() else None
    status = {
        "spot_minutes": bars,
        "sample": chain,
        "snapshot_ready": snapshot is not None,
        "snapshot_positions": len(snapshot.positions) if snapshot else None,
    }
    write_json(out or data / "data-check.json", status)
    return status


def _positions_and_open(data):
    snapshot = read_snapshot(data / "snapshot.csv")
    if snapshot.timestamp >= CUTOFF:
        raise ValueError("Expected a snapshot before the approved 20:00 UTC cutoff.")
    spot = read_market_bars(data / "spot_1m.csv")
    previous = [bar for bar in spot if bar.start + timedelta(minutes=1) == CUTOFF]
    if len(previous) != 1:
        raise ValueError("Missing the spot candle that closed at 20:00 UTC.")
    return snapshot, previous[0].close


def _preview(data, out):
    snapshot, reference = _positions_and_open(data)
    zones = build_zones(snapshot.positions, reference, set())
    write_csv(out, ZONE_INFO_FIELDS, (
        dict(zip(ZONE_INFO_FIELDS, (zone.index, zone.upper, zone.lower, zone.debt))) for zone in zones
    ))
    return {"snapshot_block": snapshot.block, "reference_close": reference, "output": str(out)}


def _compare(data, scenario, config_file, out):
    raw = _load_json(config_file)
    bonus = _as_number(raw.get("bonus_fraction"), "bonus_fraction")
    cost = _as_number(raw.get("cost_usdc"), "cost_usdc")
    impact = raw.get("impact_fraction_per_weth") or {}
    levels = [_as_number(impact.get(level), f"impact_fraction_per_weth.{level}") for level in LEVELS]
    if not 0 < levels[0] < levels[1] < levels[2]:
        raise ValueError("The three impact coefficients must increase from deep to thin.")
    labels = raw.get("large_zone_ids")
    if labels is None:
        raise ValueError("large_zone_ids needs approval. Use preview-zones to review the data first.")
    if not isinstance(labels, list) or any(type(index) is not int for index in labels):
        raise ValueError("large_zone_ids must be a list of integers.")
    snapshot, initial_close = _positions_and_open(data)
    bars = read_scenario(scenario)
    if bars[0].start != CUTOFF:
        raise ValueError("The pilot scenario must start at the approved 20:00 UTC cutoff.")
    zones = build_zones(snapshot.positions, initial_close, set(labels))

    results = [
        (label, coefficient, simulate(snapshot.positions, bars, initial_close,
                                      Config(bonus, cost, coefficient, "once_per_minute")))
        for label, coefficient in [("off", Decimal(0)), *zip(LEVELS, levels)]
    ]
    metric_rows = []
    totals = []
    for label, coefficient, simulation in results:
        timeline = [asdict(minute) for minute in simulation.minutes]
        write_csv(out / label / "timeline.csv", tuple(timeline[0]), timeline)
        transaction_fields = ("minute_utc", "account", "usdc_repaid", "weth_received",
                              "expected_profit_usdc", "remaining_usdc", "remaining_weth")
        write_csv(out / label / "liquidations.csv", transaction_fields, (
            dict(zip(transaction_fields, (
                stamp, event.position.account, event.debt_repaid, event.weth_received,
                event.expected_profit, event.position.debt, event.position.collateral,
            )))
            for stamp, event in simulation.transactions
        ))
        transaction_times = [(stamp, event.position.account) for stamp, event in simulation.transactions]
        for boundary in ("strict", "exclude"):
            measurements = measure_zones(simulation.minutes, zones, boundary, transactions=transaction_times)
            metric_rows.extend({"run": label, "boundary_0_to_1": boundary, **row} for row in measurements)
        totals.append({"run": label, "coefficient": coefficient,
                       "liquidations": len(simulation.transactions),
                       "usdc_repaid": sum(minute.debt_repaid for minute in simulation.minutes)})
    write_csv(out / "zones.csv", ("run", "boundary_0_to_1", *ZONE_FIELDS), metric_rows)
    base = totals[0]
    for row in totals:
        row["additional_liquidations_vs_off"] = row["liquidations"] - base["liquidations"]
        row["additional_usdc_repaid_vs_off"] = row["usdc_repaid"] - base["usdc_repaid"]
    summary = {
        "snapshot_block": snapshot.block, "scenario_path": str(scenario),
        "config": raw, "decay_minutes": 20, "minutes": len(bars),
        "position_count": len(snapshot.positions), "initial_close": initial_close,
        "runs": totals,
    }
    write_json(out / "summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description="Aave V3 WETH/USDC liquidation ABM")
    commands = parser.add_subparsers(dest="action", required=True)
    prepare = commands.add_parser("prepare-data", help="Normalize real archives and report data coverage")
    prepare.add_argument("--data-dir", type=Path, default=Path("data"))
    prepare.add_argument("--out", type=Path)
    fetch = commands.add_parser("fetch-snapshot", help="Fetch the approved archival snapshot with The Graph")
    fetch.add_argument("--data-dir", type=Path, default=Path("data"))
    fetch.add_argument("--rpc-url", required=True, help="Ethereum archive RPC with eth_call at block 23549569")
    fetch.add_argument("--key-file", type=Path, default=PROJECT_DIR / ".graph-api-key")
    replay_parser = commands.add_parser("replay", help="Build observed timeline from the historical sample")
    replay_parser.add_argument("--data-dir", type=Path, default=Path("data"))
    replay_parser.add_argument("--out", type=Path, default=Path("results/replay"))
    replay_parser.add_argument("--config", type=Path, help="Optional approved configuration for modeled quotes")
    preview = commands.add_parser("preview-zones", help="List starting price bands and the debt in them")
    preview.add_argument("--data-dir", type=Path, default=Path("data"))
    preview.add_argument("--out", type=Path, default=Path("results/zones_preview.csv"))
    compare = commands.add_parser("compare", help="Run the same price path with feedback off and on")
    compare.add_argument("--data-dir", type=Path, default=Path("data"))
    compare.add_argument("--scenario", type=Path, required=True)
    compare.add_argument("--config", type=Path, required=True)
    compare.add_argument("--out", type=Path, default=Path("results/comparison"))
    args = parser.parse_args()
    try:
        if args.action == "prepare-data":
            result = _prepare(args.data_dir, args.out)
        elif args.action == "fetch-snapshot":
            result = pull_snapshot(args.data_dir, args.rpc_url, args.key_file)
        elif args.action == "replay":
            config = None
            if args.config is not None:
                settings = _load_json(args.config)
                config = Config(_as_number(settings.get("bonus_fraction"), "bonus_fraction"),
                                _as_number(settings.get("cost_usdc"), "cost_usdc"),
                                Decimal(0), "once_per_minute")
            result = replay(args.data_dir, args.out)
            result["transaction_checks"] = check_archival_transactions(
                args.data_dir / "raw" / "pre-event-checks.json",
                args.data_dir / result["events_file"],
                args.out / "transaction_checks.csv", config,
            )
            receipts = args.data_dir / "raw" / "pilot-receipts.json"
            if receipts.is_file():
                result["verified_direct_swaps"] = check_direct_swaps(
                    receipts, args.data_dir / result["events_file"], args.out / "direct_swaps.csv"
                )
            write_json(args.out / "summary.json", result)
        elif args.action == "preview-zones":
            result = _preview(args.data_dir, args.out)
        else:
            result = _compare(args.data_dir, args.scenario, args.config, args.out)
    except (OSError, ValueError, InvalidOperation, KeyError) as error:
        parser.exit(1, f"Error: {error}\n")
    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
