"""Measure 24-hour spot touches of historical Aave liquidation bands."""
import argparse
from collections import Counter
from datetime import date
from decimal import Decimal
from hashlib import file_digest
import json
from math import log, sqrt
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from .analysis import build_zones, first_touch_index
from .data import (
    SNAPSHOT_FIELDS, normalize_binance, read_csv, read_market_bars, read_snapshot, utc_timestamp,
    write_csv, write_json,
)
from .history_coverage import ONE_DAY, approved_days

GROUPS = ("low", "middle", "high")
BAND_FIELDS = (
    "band", "upper_usdc", "lower_usdc", "debt_usdc", "positions", "spot_touched",
    "first_touch_minute_utc",
)


def daily_bands(positions, prior, following):
    if len(prior) != 1440 or len(following) != 1440:
        raise ValueError("Expected two complete 1-minute candle windows.")
    rows = []
    for zone in build_zones(positions, prior[-1].close, set()):
        touch = first_touch_index(following, zone)
        rows.append(dict(zip(BAND_FIELDS, (
            zone.index, zone.upper, zone.lower, zone.debt, len(zone.accounts),
            touch is not None, following[touch].start.isoformat() if touch is not None else None,
        ))))
    return rows


def tercile_cutoffs(values):
    ordered = sorted(values)
    if not ordered:
        return None
    n = len(ordered)
    return ordered[(n + 2) // 3 - 1], ordered[(2 * n + 2) // 3 - 1]


def debt_group(value, cutoffs):
    if value <= 0:
        return None
    low, high = cutoffs
    if value <= low:
        return "low"
    if value <= high:
        return "middle"
    return "high"


def compare(rows):
    counts = Counter(row["group"] for row in rows)
    hits = Counter(row["group"] for row in rows if row["spot_touched"])
    result = {}
    for group in GROUPS:
        n = counts[group]
        result[f"{group}_n"] = n
        result[f"{group}_hits"] = hits[group]
        result[f"{group}_rate_pct"] = 100 * Decimal(hits[group]) / n if n else None
    result["small_sample"] = min(counts["low"], counts["high"]) < 10
    result["high_minus_low_pp"] = (
        100 * (Decimal(hits["high"]) / counts["high"] - Decimal(hits["low"]) / counts["low"])
        if counts["high"] and counts["low"] else None
    )
    return result


def load_candles(root, coverage, scratch):
    archive_reports = json.loads((coverage / "coverage_summary.json").read_text(encoding="utf-8"))["archives"]
    files = []
    for record in archive_reports:
        file = root / "raw" / record["file"]
        with file.open("rb") as raw:
            if file_digest(raw, "sha256").hexdigest() != record["sha256"]:
                raise ValueError(f"{file.name}: hash differs from the checked historical coverage.")
        files.append(file)
    normalized = scratch / "spot.csv"
    normalize_binance(sorted(files), normalized)
    days = {}
    for bar in read_market_bars(normalized):
        days.setdefault(bar.start.date(), []).append(bar)
    return days


def verified_days(coverage, progress_file):
    progress = read_csv(progress_file, ("date_utc", "period", "snapshot_block", "status",
                                       "already_eligible", "prospective", "audited_positions"))
    checked = read_csv(coverage / "coverage.csv", ("date_utc", "period", "snapshot_block",
                                                   "block_time_utc", "coverage_ok"))
    approved = [(day.isoformat(), period) for day, period in approved_days()]
    for rows in (checked, progress):
        if [(row["date_utc"], row["period"]) for row in rows] != approved:
            raise ValueError("Expected the exact approved 180 dates with no missing or duplicate row.")

    for check, row in zip(checked, progress, strict=True):
        iso = row["date_utc"]
        if (check["coverage_ok"] != "True" or row["status"] != "complete"
                or check["snapshot_block"] != row["snapshot_block"]):
            raise ValueError(f"{iso}: missing verified data or inconsistent snapshot block.")
        yield check, row


def build_panel(root, coverage, progress_file, bars):
    panel = []
    for check, row in verified_days(coverage, progress_file):
        iso = row["date_utc"]
        block = int(row["snapshot_block"])
        day = date.fromisoformat(iso)
        directory = root / "snapshots" / iso
        prospective_file = directory / "snapshot_prospective.csv"
        positions = []
        if int(row["prospective"]):
            prospective = read_snapshot(prospective_file, expected_block=block)
            if prospective.timestamp != utc_timestamp(check["block_time_utc"]):
                raise ValueError(f"{iso}: prospective position timestamp disagrees with coverage.")
            positions = prospective.positions
        elif read_csv(prospective_file, SNAPSHOT_FIELDS):
            raise ValueError(f"{iso}: expected a header-only prospective snapshot.")
        if len(positions) != int(row["prospective"]):
            raise ValueError(f"{iso}: prospective position count differs from snapshot audit.")
        already_eligible = read_csv(directory / "snapshot_already_eligible.csv", SNAPSHOT_FIELDS)
        if (len(already_eligible) != int(row["already_eligible"])
                or len(already_eligible) + len(positions) != int(row["audited_positions"])
                or any(int(item["block_number"]) != block for item in already_eligible)):
            raise ValueError(f"{iso}: already-eligible positions do not reconcile with the snapshot.")
        prior = bars.get(day - ONE_DAY, [])
        following = bars.get(day, [])
        bands = daily_bands(positions, prior, following)
        vol = sqrt(sum(log(float(right.close / left.close)) ** 2
                       for left, right in zip(prior, prior[1:])))
        common = {"date_utc": iso, "period": row["period"], "snapshot_block": block,
                  "reference_spot_usdc": prior[-1].close, "prior_24h_volatility": vol,
                  "already_eligible_at_snapshot": len(already_eligible)}
        panel.extend(dict(common, **zone) for zone in bands)
    return panel


def summarize(panel):
    comparisons, thresholds = [], []
    for boundary in ("strict", "exclude"):
        positive = [row for row in panel if row["debt_usdc"] > 0
                    and (boundary == "strict" or row["band"] != 0)]
        for scope in ("common", "within_period"):
            for period in ("all", "pre", "post"):
                if scope == "within_period" and period == "all":
                    continue
                period_rows = [row for row in positive if period == "all" or row["period"] == period]
                # Keep the primary cutoffs fixed across periods and volatility groups.
                cutoffs = tercile_cutoffs([row["debt_usdc"] for row in
                                           (positive if scope == "common" else period_rows)])
                if period == "all" or scope == "within_period":
                    thresholds.append({"boundary": boundary, "tercile_scope": scope, "period": period,
                                       "q1_usdc": cutoffs[0] if cutoffs else None,
                                       "q2_usdc": cutoffs[1] if cutoffs else None})
                label = f"group_{boundary}_{scope}"
                for row in period_rows:
                    row[label] = debt_group(row["debt_usdc"], cutoffs)
                for volatility in ("all", "low", "high"):
                    subset = [row for row in period_rows
                              if volatility == "all" or row["volatility_group"] == volatility]
                    for band in ("all", *range(10)):
                        if boundary == "exclude" and band == 0:
                            continue
                        group_rows = [dict(row, group=row[label]) for row in subset
                                      if band == "all" or row["band"] == band]
                        comparisons.append(dict(boundary=boundary, tercile_scope=scope, period=period,
                                                volatility=volatility, band=band, **compare(group_rows)))
    return comparisons, thresholds


def run(root, coverage, progress_file, out):
    with TemporaryDirectory() as temporary:
        bars = load_candles(root, coverage, Path(temporary))
    panel = build_panel(root, coverage, progress_file, bars)
    day_vol = {row["date_utc"]: row["prior_24h_volatility"] for row in panel}
    volatility_cutoff = median(day_vol.values())
    label_fields = [f"group_{boundary}_{scope}" for boundary in ("strict", "exclude")
                    for scope in ("common", "within_period")]
    for row in panel:
        row["volatility_group"] = "low" if row["prior_24h_volatility"] <= volatility_cutoff else "high"
        row.update(dict.fromkeys(label_fields))
    comparisons, thresholds = summarize(panel)
    write_csv(out / "daily_bands.csv", tuple(panel[0]), panel)
    write_csv(out / "hit_rates.csv", tuple(comparisons[0]), comparisons)
    write_csv(out / "tercile_cutoffs.csv", tuple(thresholds[0]), thresholds)
    summary = {
        "days": len(day_vol),
        "cells": len(panel),
        "zero_debt_cells": sum(row["debt_usdc"] == 0 for row in panel),
        "volatility_cutoff": volatility_cutoff,
        "volatility_measure": "sqrt(sum of squared 1-minute log returns between the 1440 prior closes)",
        "volatility_days": dict(Counter("low" if vol <= volatility_cutoff else "high"
                                       for vol in day_vol.values())),
        "tercile_method": "empirical inverse CDF: low <= q1; middle > q1 and <= q2; high > q2",
        "band_boundaries": "lower < liquidation price <= upper, including the bottom of band 9",
        "boundary_sensitivity": "exclude band 0 and recalculate tercile cutoffs",
        "small_sample": "fewer than 10 low or high positive-debt cells",
    }
    write_json(out / "summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data/history"))
    parser.add_argument("--coverage", type=Path, default=Path("results/history_coverage"))
    parser.add_argument("--progress", type=Path, default=Path("results/history_snapshots/progress.csv"))
    parser.add_argument("--out", type=Path, default=Path("results/history_hits"))
    args = parser.parse_args()
    try:
        summary = run(args.data_dir, args.coverage, args.progress, args.out)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Error: {error}\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
