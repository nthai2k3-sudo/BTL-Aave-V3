"""Compare price feedback after the first liquidation in a frozen historical heatmap."""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .analysis import NEXT_DISTANCE, WINDOWS, Zone, build_zones
from .data import read_csv, write_csv, write_json
from .history_abm import load_daily_snapshot
from .history_coverage import ONE_DAY
from .history_hits import load_candles, verified_days
from .model import MINUTE, ONE, ZERO, Bar, Config, Position, PriceImpactLimitError, health_factor, liquidation_batch, simulate

LEVELS = ("deep", "medium", "thin")
RUNS = ("off", *LEVELS, "binance")
CASE_FIELDS = ("date_utc", "period", "snapshot_block", "status", "branch_utc", "anchor_close_usdc",
               "source_band", "source_upper_usdc", "source_lower_usdc",
               "target_band", "target_upper_usdc", "target_lower_usdc", "minutes_remaining", "error")
OUTCOME_FIELDS = ("date_utc", "period", "window_minutes", "run", "window_complete", "target_eligible",
                  "run_status", "first_touch_utc", "first_break_utc", "recovery_utc",
                  "lowest_after_break_usdc", "liquidations", "usdc_repaid",
                  "touch_difference_vs_binance_minutes", "error")
TIMELINE_FIELDS = ("date_utc", "minute_utc", "run", "low_usdc", "close_usdc", "oracle_usdc",
                   "impact_fraction", "liquidations", "usdc_repaid")


@dataclass(frozen=True)
class Branch:
    status: str
    index: int | None = None
    source: Zone | None = None
    target: Zone | None = None
    anchor: Decimal | None = None
    positions: tuple[Position, ...] = ()


def screen_day(positions, zones, bars, initial_close, off_config):
    source_by_account = {account: zone for zone in zones for account in zone.accounts}
    book = {position.account: position for position in positions}
    if len(book) != len(positions):
        raise ValueError("Duplicate position accounts in the historical snapshot.")
    rank = {account: i for i, account in enumerate(book)}
    pending = list(positions)
    active = []
    floor = None
    reference = initial_close
    prior_low = None
    for index, bar in enumerate(bars):
        # Untouched positions can first become eligible only at a new minimum oracle.
        if floor is None or reference < floor:
            floor = reference
            still_safe = []
            for position in pending:
                hf = health_factor(position, reference)
                if position.collateral and hf is not None and hf < ONE:
                    active.append(position.account)
                else:
                    still_safe.append(position)
            pending = still_safe
            active.sort(key=rank.__getitem__)
        batch = liquidation_batch((book[account] for account in active), reference, off_config)
        source = min((source_by_account[event.position.account] for event in batch
                      if event.position.account in source_by_account),
                     key=lambda zone: zone.index, default=None)
        if source is not None:
            target = min((zone for zone in zones
                          if zone.index > source.index and zone.large
                          and source.lower - zone.upper <= source.lower * NEXT_DISTANCE),
                         key=lambda zone: zone.index, default=None)
            status = "eligible"
            if target is None:
                status = "no_target"
            elif prior_low is not None and prior_low <= target.upper:
                status = "target_touched_before_B"
            return Branch(status, index, source, target, reference, tuple(book.values()))
        for event in batch:
            book[event.position.account] = event.position
        prior_low = bar.low if prior_low is None else min(prior_low, bar.low)
        reference = bar.close
    return Branch("no_source")


def make_flat_bars(branch_start, anchor_close, available_minutes):
    return [Bar(branch_start + MINUTE * minute, anchor_close, anchor_close)
            for minute in range(min(max(WINDOWS), available_minutes))]


def simulate_runs(branch, baseline, configs, *, keep_partial=False):
    simulations = {}
    for level, config in configs.items():
        try:
            simulations[level] = simulate(branch.positions, baseline, branch.anchor, config)
        except PriceImpactLimitError as error:
            simulations[level] = error if keep_partial else str(error)
        except ValueError as error:
            simulations[level] = str(error)
    start = baseline[0].start
    first_batches = [[event for stamp, event in result.transactions if stamp == start]
                     for result in simulations.values() if not isinstance(result, (str, PriceImpactLimitError))]
    if any(batch != first_batches[0] for batch in first_batches):
        raise ValueError("The runs did not share the first liquidation batch.")
    return simulations


def daily_experiment(positions, zones, bars, initial_close, configs):
    branch = screen_day(positions, zones, bars, initial_close, configs["off"])
    if branch.index is None:
        return branch, {}, []
    flat = make_flat_bars(bars[branch.index].start, branch.anchor, len(bars) - branch.index)
    simulations = simulate_runs(branch, flat, configs)
    observed = bars[branch.index:branch.index + len(flat)]
    return branch, simulations, observed


def measure_outcome(bars, source, target, horizon_minutes):
    window = bars[:horizon_minutes]
    result = dict(window_complete=len(window) == horizon_minutes, first_touch_utc=None,
                  first_break_utc=None, recovery_utc=None, lowest_after_break_usdc=None)
    if not result["window_complete"]:
        return result
    if target is not None:
        result["first_touch_utc"] = next((bar.start for bar in window if bar.low <= target.upper), None)
        broken = next((i for i, bar in enumerate(window) if bar.low < target.lower), None)
        if broken is not None:
            result["first_break_utc"] = window[broken].start
            result["lowest_after_break_usdc"] = min(bar.low for bar in window[broken:])
    result["recovery_utc"] = next((right.start + MINUTE for left, right in zip(window, window[1:])
                                  if left.close > source.upper and right.close > source.upper), None)
    return result


def agreement(pairs):
    counts = Counter(pairs)
    return dict(both_touch=counts[True, True], neither_touches=counts[False, False],
                model_only=counts[True, False], binance_only=counts[False, True])


def compare_outcomes(cases, level):
    runs = ("off", level, "binance")
    complete = [case for case in cases if case["binance"]["window_complete"]]
    valid = [case for case in complete if all(case[run].get("run_status", "ok") == "ok" for run in runs)]
    targets = [case for case in valid if case["binance"]["target_eligible"]]
    additional = sum(bool(case[level]["first_touch_utc"]) and not case["off"]["first_touch_utc"]
                     for case in targets)

    def versus_binance(run):
        return agreement((bool(case[run]["first_touch_utc"]), bool(case["binance"]["first_touch_utc"]))
                         for case in targets)

    return dict(target_cases=len(targets), recovery_cases=len(valid), complete_cases=len(complete),
                run_error_cases=len(complete) - len(valid),
                additional_target_touches=additional,
                additional_target_touch_rate_pct=100 * additional / len(targets) if targets else None,
                vs_binance=versus_binance(level), off_vs_binance=versus_binance("off"),
                target_touches={run: sum(bool(case[run]["first_touch_utc"]) for case in targets)
                                for run in runs},
                target_breaks={run: sum(bool(case[run]["first_break_utc"]) for case in targets)
                               for run in runs},
                source_recoveries={run: sum(bool(case[run]["recovery_utc"]) for case in valid)
                                   for run in runs},
                modeled_liquidations={run: sum(case[run]["liquidations"] or 0 for case in valid)
                                      for run in ("off", level)},
                modeled_usdc_repaid={run: sum((case[run]["usdc_repaid"] or ZERO for case in valid), ZERO)
                                     for run in ("off", level)})

def zones_for_day(snapshot, eligible, reference, panel):
    if set(panel) != set(range(10)):
        raise ValueError("Expected exactly 10 unique historical heatmap bands.")
    zones = build_zones([position for position in snapshot.positions if position.account not in eligible],
                        reference, {i for i, row in panel.items() if row["group_strict_common"] == "high"})
    for zone in zones:
        row = panel[zone.index]
        if (snapshot.block != int(row["snapshot_block"])
                or reference != Decimal(row["reference_spot_usdc"])
                or (zone.upper, zone.lower, zone.debt, len(zone.accounts)) != (
                    Decimal(row["upper_usdc"]), Decimal(row["lower_usdc"]),
                    Decimal(row["debt_usdc"]), int(row["positions"]))):
            raise ValueError(f"Heatmap band {zone.index} does not match the checked snapshot.")
    return zones


def collect_rows(row, branch, simulations, observed):
    day, period = row["date_utc"], row["period"]
    case = dict(date_utc=day, period=period, snapshot_block=row["snapshot_block"], status=branch.status)
    if branch.index is None:
        return case, [], []
    case.update(branch_utc=observed[0].start, anchor_close_usdc=branch.anchor,
                source_band=branch.source.index, source_upper_usdc=branch.source.upper,
                source_lower_usdc=branch.source.lower, minutes_remaining=1440 - branch.index)
    target = branch.target
    if target is not None:
        case.update(target_band=target.index, target_upper_usdc=target.upper, target_lower_usdc=target.lower)
    if branch.status != "eligible":
        target = None

    timelines, outcomes = [], []
    for label in (*simulations, "binance"):
        simulation = simulations.get(label)
        failure = simulation if isinstance(simulation, (str, PriceImpactLimitError)) else None
        if isinstance(failure, PriceImpactLimitError):
            simulation = failure.partial
        bars = observed if label == "binance" else (simulation.minutes if not isinstance(simulation, str) else [])
        for bar in bars:
            entry = dict(date_utc=day, minute_utc=bar.start, run=label, low_usdc=bar.low,
                         close_usdc=bar.close)
            if label != "binance":
                entry.update(oracle_usdc=bar.oracle, impact_fraction=bar.impact,
                             liquidations=bar.liquidations, usdc_repaid=bar.debt_repaid)
            timelines.append(entry)
        for horizon in WINDOWS:
            outcome = measure_outcome(bars, branch.source, target, horizon)
            full_window = len(observed) >= horizon
            entry = dict(date_utc=day, period=period, window_minutes=horizon, run=label,
                         target_eligible=target is not None, **outcome)
            error = str(failure) if failure and len(bars) < min(horizon, len(observed)) else None
            entry.update(window_complete=full_window, run_status="error" if error else "ok",
                         error=error)
            if simulation is not None and not error and full_window:
                entry.update(liquidations=sum(bar.liquidations for bar in bars[:horizon]),
                             usdc_repaid=sum((bar.debt_repaid for bar in bars[:horizon]), ZERO))
            outcomes.append(entry)
    real_times = {entry["window_minutes"]: entry["first_touch_utc"] for entry in outcomes
                  if entry["run"] == "binance"}
    for entry in outcomes:
        simulated = entry["first_touch_utc"]
        observed_touch = real_times[entry["window_minutes"]]
        if entry["run"] != "binance" and simulated is not None and observed_touch is not None:
            entry["touch_difference_vs_binance_minutes"] = (simulated - observed_touch) // MINUTE
    return case, outcomes, timelines


def run(root, coverage, progress, panel_file, config_file, out, sample_day=None):
    approved = list(verified_days(coverage, progress))
    if sample_day:
        approved = [(check, row) for check, row in approved if row["date_utc"] == sample_day]
        if not approved:
            raise ValueError("The requested smoke-test date is outside the approved sample.")
    panel = defaultdict(dict)
    for row in read_csv(panel_file, ("date_utc", "band", "group_strict_common")):
        day, band = row["date_utc"], int(row["band"])
        if band in panel[day]:
            raise ValueError(f"{day}: duplicate heatmap band {band}.")
        panel[day][band] = row
    raw = json.loads(config_file.read_text(encoding="utf-8"))
    impacts = [Decimal(raw["impact_fraction_per_weth"][level]) for level in LEVELS]
    if not ZERO < impacts[0] < impacts[1] < impacts[2]:
        raise ValueError("Expected increasing deep, medium and thin coefficients.")
    configs = {label: Config(Decimal(raw["bonus_fraction"]), Decimal(raw["cost_usdc"]),
                             impact, "once_per_minute")
               for label, impact in zip(RUNS[:-1], (ZERO, *impacts), strict=True)}
    with TemporaryDirectory() as scratch:
        candles = load_candles(root, coverage, Path(scratch))

    cases, outcomes, timelines = [], [], []
    for check, row in approved:
        iso = row["date_utc"]
        try:
            day = date.fromisoformat(iso)
            prior, bars = candles.get(day - ONE_DAY, []), candles.get(day, [])
            if len(prior) != 1440 or len(bars) != 1440:
                raise ValueError("Expected full prior and current UTC days.")
            snapshot, eligible = load_daily_snapshot(root, check, row)
            initial_close = prior[-1].close
            zones = zones_for_day(snapshot, eligible, initial_close, panel[iso])
            branch, simulations, observed = daily_experiment(snapshot.positions, zones, bars,
                                                             initial_close, configs)
            case, measured, paths = collect_rows(row, branch, simulations, observed)
            cases.append(case)
            outcomes.extend(measured)
            timelines.extend(paths)
        except (OSError, ValueError, KeyError) as error:
            cases.append(dict(date_utc=iso, period=row["period"], snapshot_block=row["snapshot_block"],
                              status="error", error=str(error)))

    grouped = defaultdict(dict)
    for row in outcomes:
        grouped[row["period"], row["window_minutes"], row["date_utc"]][row["run"]] = row
    comparisons = {}
    for period in ("all", "pre", "post"):
        comparisons[period] = {}
        for horizon in WINDOWS:
            sample = [case for (group, window, _), case in grouped.items()
                      if window == horizon and (period == "all" or group == period)]
            comparisons[period][horizon] = {level: compare_outcomes(sample, level) for level in LEVELS}
    failures = [{"date_utc": row["date_utc"], "run": row["run"], "error": row["error"]}
                for row in outcomes if row["run_status"] == "error" and row["window_minutes"] == WINDOWS[0]]
    summary = dict(days=len(cases), smoke_test=bool(sample_day), screening=dict(Counter(
        case["status"] for case in cases)), baseline="previous Binance close held flat starting at B",
        configuration={run: config.impact_per_weth for run, config in configs.items()},
        primary_window_minutes=60, primary_level="medium",
        day_errors=[case for case in cases if case["status"] == "error"], run_errors=failures,
        primary=comparisons["all"][60]["medium"], comparisons=comparisons)
    write_csv(out / "screening.csv", CASE_FIELDS, cases)
    write_csv(out / "outcomes.csv", OUTCOME_FIELDS, outcomes)
    write_csv(out / "timelines.csv", TIMELINE_FIELDS, timelines)
    write_json(out / "summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data/history"))
    parser.add_argument("--coverage", type=Path, default=Path("results/history_coverage"))
    parser.add_argument("--progress", type=Path, default=Path("results/history_snapshots/progress.csv"))
    parser.add_argument("--panel", type=Path, default=Path("results/history_hits/daily_bands.csv"))
    parser.add_argument("--config", type=Path, default=Path("inputs/run_config.json"))
    parser.add_argument("--date")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    out = args.out or Path("results/history_abm_counterfactual_smoke" if args.date
                           else "results/history_abm_counterfactual")
    try:
        summary = run(args.data_dir, args.coverage, args.progress, args.panel, args.config, out, args.date)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Error: {error}\n")
    print(json.dumps({key: summary[key] for key in ("days", "screening", "primary",
                                                  "day_errors", "run_errors")}, indent=2, default=str))
    if summary["day_errors"] or summary["run_errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
