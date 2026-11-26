"""Run the historical ABM with five earlier price paths matched before B."""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from itertools import chain
import json
from math import hypot, log, sqrt
from pathlib import Path
from statistics import fmean
from tempfile import TemporaryDirectory

from .analysis import WINDOWS
from .data import read_csv, write_csv, write_json
from .history_abm import load_daily_snapshot
from .history_abm_counterfactual import (CASE_FIELDS, LEVELS, OUTCOME_FIELDS, TIMELINE_FIELDS,
                                         collect_rows, screen_day, simulate_runs, zones_for_day)
from .history_coverage import ONE_DAY
from .history_hits import load_candles, verified_days
from .model import MINUTE, ZERO, Bar, Config, PriceImpactLimitError

EXTRA_LEVEL = "one_point_five"
CONTEXT = 15
LOOKBACK = 30
PATH_COUNT = 5
EXCLUDED = {date(2025, 10, 10), date(2025, 10, 11)}
EVENTS = {"touch": "first_touch_utc", "break": "first_break_utc", "recovery": "recovery_utc"}
MATCH_FIELDS = ("date_utc", "path", "branch_utc", "donor_date_utc", "donor_start_utc",
                "donor_anchor", "return_15m", "volatility_15m", "case_return_15m",
                "case_volatility_15m", "distance")
SCORE_FIELDS = ("date_utc", "period", "window_minutes", "level", "usable_paths",
                *(f"{event}_{field}" for event in EVENTS
                  for field in ("observed", "off_count", "on_count", "gain_count", "loss_count")))


@dataclass(frozen=True)
class Match:
    day: date
    index: int
    change: float
    volatility: float

    @property
    def features(self):
        return self.change, self.volatility


def feature_windows(bars):
    prices = [float(bar.close) for bar in bars]
    squared = [0.0] * len(prices)
    for index in range(1, len(prices)):
        squared[index] = squared[index - 1] + log(prices[index] / prices[index - 1]) ** 2
    for pivot in range(CONTEXT, len(prices) + 1):
        first, last = pivot - CONTEXT, pivot - 1
        yield pivot, prices[last] / prices[first] - 1, sqrt(max(0.0, squared[last] - squared[first]))


def build_candidates(candles):
    return {day: [Match(day, index, change, volatility)
                  for index, change, volatility in feature_windows(bars)
                  if index + max(WINDOWS) <= len(bars)]
            for day, bars in candles.items() if day not in EXCLUDED}


def ranked_matches(day, features, candidates):
    available = [candidates.get(day - timedelta(days=lag), []) for lag in range(1, LOOKBACK + 1)]
    available = [items for items in available if items]
    if len(available) < PATH_COUNT:
        return []
    pooled = list(chain.from_iterable(available))
    scales = []
    for feature_index in range(len(features)):
        values = [item.features[feature_index] for item in pooled]
        center = fmean(values)
        sigma = sqrt(fmean((value - center) ** 2 for value in values))
        scales.append(sigma or 1.0)

    def score(match):
        distance = hypot(*((a - b) / scale for a, b, scale in zip(match.features, features, scales)))
        return distance, match.day, match.index, match

    return sorted(min(map(score, candidates_for_day)) for candidates_for_day in available)[:PATH_COUNT]


def rebase_path(bars, pivot, branch_start, anchor, length):
    denominator = bars[pivot - 1].close
    return [Bar(branch_start + i * MINUTE, anchor * bar.low / denominator,
                anchor * bar.close / denominator)
            for i, bar in enumerate(bars[pivot:pivot + length])]


def daily_scores(paths, observed, level):
    valid = [path for path in paths if all(path[run]["window_complete"]
             and path[run]["run_status"] == "ok" for run in ("off", level))]
    result = {"usable_paths": len(valid)}
    for event, key in EVENTS.items():
        applicable = observed["window_complete"] and (event == "recovery" or observed["target_eligible"])
        result[f"{event}_observed"] = bool(observed[key]) if applicable else None
        pairs = [(bool(path["off"][key]), bool(path[level][key])) for path in valid]
        complete = applicable and len(valid) == PATH_COUNT
        values = {
            "off_count": sum(off for off, _ in pairs),
            "on_count": sum(on for _, on in pairs),
            "gain_count": sum(on and not off for off, on in pairs),
            "loss_count": sum(off and not on for off, on in pairs),
        }
        result.update({f"{event}_{key}": value if complete else None for key, value in values.items()})
    return result


def summarize_scores(rows):
    result = {}
    for event in EVENTS:
        usable = [row for row in rows if row[f"{event}_on_count"] is not None]
        if not usable:
            result[event] = {"days": 0}
            continue
        result[event] = {
            "days": len(usable),
            "observed_days": sum(row[f"{event}_observed"] for row in usable),
            **{f"{field}_mean_pct": 100 * fmean(row[f"{event}_{field}_count"] / PATH_COUNT
                                               for row in usable)
               for field in ("off", "on", "gain", "loss")},
            **{f"{mode}_mean_absolute_error_pp": 100 * fmean(
                abs(row[f"{event}_{mode}_count"] / PATH_COUNT - row[f"{event}_observed"])
                for row in usable) for mode in ("off", "on")},
        }
    return result


def run(root, coverage, progress, panel_file, config_file, out, sample_day=None, *, extra_only=False):
    approved = list(verified_days(coverage, progress))
    if sample_day:
        approved = [(check, row) for check, row in approved if row["date_utc"] == sample_day]
        if not approved:
            raise ValueError("The requested date is outside the approved sample.")
    panel = defaultdict(dict)
    for row in read_csv(panel_file, ("date_utc", "band", "group_strict_common")):
        day, band = row["date_utc"], int(row["band"])
        if band in panel[day]:
            raise ValueError(f"{day}: duplicate heatmap band {band}.")
        panel[day][band] = row
    raw = json.loads(config_file.read_text(encoding="utf-8"))
    impacts = [Decimal(raw["impact_fraction_per_weth"][level]) for level in LEVELS]
    if not ZERO < impacts[0] < impacts[1] < impacts[2]:
        raise ValueError("Expected increasing impact coefficients.")
    levels = (EXTRA_LEVEL,) if extra_only else LEVELS
    selected_impacts = (impacts[1] * Decimal("1.5"),) if extra_only else impacts
    configs = {label: Config(Decimal(raw["bonus_fraction"]), Decimal(raw["cost_usdc"]),
                             impact, "once_per_minute")
               for label, impact in zip(("off", *levels), (ZERO, *selected_impacts), strict=True)}
    with TemporaryDirectory() as scratch:
        candles = load_candles(root, coverage, Path(scratch))
    candidates = build_candidates(candles)

    cases, matches, outcomes, timelines, scores, failures = [], [], [], [], [], []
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
            branch = screen_day(snapshot.positions, zones, bars, initial_close, configs["off"])
            if branch.index is None:
                case, _, _ = collect_rows(row, branch, {}, [])
                cases.append(dict(case, dynamic_status="no_source", path_count=0))
                continue

            start = bars[branch.index].start
            before = (prior[-CONTEXT:] + bars[:branch.index])[-CONTEXT:]
            _, change, volatility = next(feature_windows(before))
            selected = ranked_matches(day, (change, volatility), candidates)
            if not selected:
                cases.append(dict(date_utc=iso, period=row["period"], snapshot_block=row["snapshot_block"],
                                  status=branch.status, branch_utc=start, source_band=branch.source.index,
                                  dynamic_status="missing_donors", path_count=0))
                continue

            available = min(max(WINDOWS), len(bars) - branch.index)
            simulations = []
            match_rows = []
            for index, (distance, _, _, match) in enumerate(selected, start=1):
                donor = candles[match.day]
                baseline = rebase_path(donor, match.index, start, branch.anchor, available)
                result = simulate_runs(branch, baseline, configs, keep_partial=True)
                match_rows.append(dict(date_utc=iso, path=index, branch_utc=start,
                                       donor_date_utc=match.day, donor_start_utc=donor[match.index].start,
                                       donor_anchor=donor[match.index - 1].close, return_15m=match.change,
                                       volatility_15m=match.volatility, case_return_15m=change,
                                       case_volatility_15m=volatility, distance=distance))
                simulations.append(result)

            # Only after all matches and simulations are fixed do we open the observed suffix.
            observed = bars[branch.index:branch.index + available]
            day_paths = defaultdict(list)
            real_outcomes = {}
            for index, simulation in enumerate(simulations, start=1):
                case, measured, paths = collect_rows(row, branch, simulation, observed)
                by_window = defaultdict(dict)
                for entry in measured:
                    label, window = entry["run"], entry["window_minutes"]
                    if label == "binance":
                        if index == 1:
                            real_outcomes[window] = entry
                            outcomes.append(dict(entry, path=None))
                        continue
                    by_window[window][label] = entry
                    outcomes.append(dict(entry, path=index))
                for entry in paths:
                    if entry["run"] != "binance" or index == 1:
                        timelines.append(dict(entry, path=None if entry["run"] == "binance" else index))
                for window, path in by_window.items():
                    day_paths[window].append(path)
                for label, result in simulation.items():
                    if isinstance(result, (str, PriceImpactLimitError)):
                        failures.append(dict(date_utc=iso, path=index, run=label, error=str(result)))
            cases.append(dict(case, dynamic_status="simulated", path_count=len(selected)))
            matches.extend(match_rows)
            for window in WINDOWS:
                for level in levels:
                    values = daily_scores(day_paths[window], real_outcomes[window], level)
                    scores.append(dict(date_utc=iso, period=row["period"], window_minutes=window,
                                       level=level, **values))
        except (OSError, ValueError, KeyError) as error:
            cases.append(dict(date_utc=iso, period=row["period"], snapshot_block=row["snapshot_block"],
                              status="error", dynamic_status="error", path_count=0, error=str(error)))

    comparison = {
        period: {window: {
            level: summarize_scores([row for row in scores if row["level"] == level
                                     and row["window_minutes"] == window
                                     and (period == "all" or row["period"] == period)])
            for level in levels} for window in WINDOWS}
        for period in ("all", "pre", "post")
    }
    summary = {
        "days_screened": len(cases), "smoke_test": bool(sample_day),
        "screening": dict(Counter(case["status"] for case in cases)),
        "dynamic_status": dict(Counter(case["dynamic_status"] for case in cases)),
        "path_count_per_day": PATH_COUNT, "donor_days_lookback": LOOKBACK,
        "context_minutes": CONTEXT,
        "features": "net change and realized volatility between 15 closes, equally weighted after scaling",
        "configuration": {run: config.impact_per_weth for run, config in configs.items()},
        "day_errors": [case for case in cases if case["status"] == "error"],
        "run_errors": failures,
        "reported_level": EXTRA_LEVEL if extra_only else "medium",
        "primary": comparison["all"][60][EXTRA_LEVEL if extra_only else "medium"],
        "comparisons": comparison,
    }
    write_csv(out / "screening.csv", (*CASE_FIELDS, "dynamic_status", "path_count"), cases)
    write_csv(out / "matches.csv", MATCH_FIELDS, matches)
    write_csv(out / "daily_scores.csv", SCORE_FIELDS, scores)
    write_csv(out / "outcomes.csv", (*OUTCOME_FIELDS, "path"), outcomes)
    write_csv(out / "timelines.csv", (*TIMELINE_FIELDS, "path"), timelines)
    write_json(out / "summary.json", summary)
    return summary



def common_days(rows_by_level):
    return set.intersection(*({row["date_utc"] for row in rows if row["usable_paths"] == PATH_COUNT}
                              for rows in rows_by_level.values()))


def compare_levels(reference, supplement):
    for name in ("matches.csv", "screening.csv"):
        if read_csv(reference / name) != read_csv(supplement / name):
            raise ValueError(f"Supplementary runs did not match the original {name}.")
    original_rows = read_csv(reference / "outcomes.csv")
    extra_rows = read_csv(supplement / "outcomes.csv")
    if [row for row in original_rows if row["run"] in {"off", "binance"}] != [
            row for row in extra_rows if row["run"] in {"off", "binance"}]:
        raise ValueError("Baseline or Binance outcomes changed in the supplementary run.")

    scores = read_csv(reference / "daily_scores.csv") + read_csv(supplement / "daily_scores.csv")
    for row in scores:
        row["usable_paths"] = int(row["usable_paths"])
        row["window_minutes"] = int(row["window_minutes"])
        for event in EVENTS:
            observed = row[f"{event}_observed"]
            row[f"{event}_observed"] = (observed == "True") if observed else None
            for field in ("off", "on", "gain", "loss"):
                key = f"{event}_{field}_count"
                row[key] = int(row[key]) if row[key] else None
    levels = ("deep", "medium", EXTRA_LEVEL, "thin")
    original = json.loads((reference / "summary.json").read_text(encoding="utf-8"))
    extra = json.loads((supplement / "summary.json").read_text(encoding="utf-8"))
    failures = Counter(row["run"] for row in original["run_errors"] + extra["run_errors"])
    result = {
        "rule": "same dates with all five paired paths usable at all four coefficients",
        "run_errors": {level: failures[level] for level in levels},
        "windows": {},
    }
    for horizon in WINDOWS:
        by_level = {level: [row for row in scores if row["level"] == level
                            and row["window_minutes"] == horizon] for level in levels}
        include = common_days(by_level)
        result["windows"][horizon] = {
            "included_days": sorted(include),
            "levels": {level: summarize_scores([row for row in rows if row["date_utc"] in include])
                       for level, rows in by_level.items()},
        }
    write_json(supplement / "matched_summary.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data/history"))
    parser.add_argument("--coverage", type=Path, default=Path("results/history_coverage"))
    parser.add_argument("--progress", type=Path, default=Path("results/history_snapshots/progress.csv"))
    parser.add_argument("--panel", type=Path, default=Path("results/history_hits/daily_bands.csv"))
    parser.add_argument("--config", type=Path, default=Path("inputs/run_config.json"))
    parser.add_argument("--date")
    parser.add_argument("--add-1-5", action="store_true", help="Run only the supplementary 1.5x level.")
    parser.add_argument("--reference", type=Path, default=Path("results/history_abm_dynamic"))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    name = "history_abm_dynamic_1_5" if args.add_1_5 else "history_abm_dynamic"
    out = args.out or Path("results") / (name + "_smoke" if args.date else name)
    if args.add_1_5 and out.resolve() == args.reference.resolve():
        parser.error("The supplementary output must be separate from the original runs.")
    try:
        summary = run(args.data_dir, args.coverage, args.progress, args.panel, args.config, out,
                      args.date, extra_only=args.add_1_5)
        if args.add_1_5 and not args.date and not summary["day_errors"]:
            compare_levels(args.reference, out)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Error: {error}\n")
    result = {key: summary[key] for key in ("days_screened", "screening", "dynamic_status",
                                          "primary", "day_errors")}
    result["run_error_count"] = len(summary["run_errors"])
    print(json.dumps(result, indent=2, default=str))
    if summary["day_errors"] or summary["run_errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
