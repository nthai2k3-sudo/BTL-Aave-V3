"""Build the approved event-anchored scenario and its impact sensitivity levels."""
import argparse
from collections import deque
from decimal import Decimal
import json
from pathlib import Path

from .analysis import build_zones
from .data import read_market_bars, read_scenario, read_snapshot, write_csv, write_json
from .model import Bar, Config, DECAY_MINUTES, MINUTE, ZERO, simulate
from .sources import CUTOFF

ANCHOR_MINUTES = (50, 72, 73, 74, 75, 105)
PILOT_MINUTES = 24 * 60 + 120
SCENARIO_FIELDS = ("minute_start_utc", "base_low_usdc_per_eth", "base_close_usdc_per_eth")


def case_scenario(start, initial_close: Decimal, known: dict, deep_upper: Decimal) -> list[Bar]:
    anchors = {0: (initial_close, initial_close), **known}
    if not known or min(known) <= 0 or max(known) >= PILOT_MINUTES:
        raise ValueError("Scenario anchors must fall within the pilot window.")
    result = []
    checkpoints = sorted(anchors)
    left = 0
    for minute in range(PILOT_MINUTES):
        if minute in anchors:
            left = checkpoints.index(minute)
            low, close = anchors[minute]
        elif left + 1 == len(checkpoints):
            low = close = anchors[checkpoints[-1]][1]
        else:
            lo, hi = checkpoints[left:left + 2]
            low = close = (anchors[lo][1] + (anchors[hi][1] - anchors[lo][1])
                           * Decimal(minute - lo) / Decimal(hi - lo)).quantize(Decimal("0.01"))
        result.append(Bar(start + minute * MINUTE, low, close))
    if min(bar.low for bar in result) <= deep_upper:
        raise ValueError("Unimpacted baseline already reaches the deepest cluster.")
    return result


def impact_reference(minutes, deep_upper: Decimal) -> dict:
    pending_sales = deque()
    best = None
    for index, row in enumerate(minutes):
        if row.base_low <= deep_upper:
            raise ValueError("The baseline must stay above the deepest cluster.")
        while pending_sales and index - pending_sales[0][0] >= DECAY_MINUTES:
            pending_sales.popleft()
        if row.weth_sold:
            pending_sales.append((index, row.weth_sold))
        effective = sum((volume * (DECAY_MINUTES - (index - sold)) / DECAY_MINUTES
                         for sold, volume in pending_sales), ZERO)
        if not effective:
            continue
        ratio_needed = 1 - deep_upper / row.base_low
        coefficient = ratio_needed / effective
        if best is None or coefficient < best["reference_fraction_per_weth"]:
            best = {"minute_start_utc": row.start, "base_low_usdc": row.base_low,
                    "target_upper_usdc": deep_upper, "effective_weth": effective,
                    "required_price_fraction": ratio_needed,
                    "reference_fraction_per_weth": coefficient}
    if best is None:
        raise ValueError("No liquidation sales in the baseline from which to calculate a reference.")
    return best


def _load_context(data: Path):
    observed = {bar.start: bar for bar in read_market_bars(data / "spot_1m.csv")}
    initial = observed[CUTOFF - MINUTE].close
    snapshot = read_snapshot(data / "snapshot.csv")
    zones = build_zones(snapshot.positions, initial, {6, 8, 9})
    return observed, initial, snapshot, zones


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("build-scenario", "reference"))
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--scenario", type=Path, default=Path("inputs/scenario.csv"))
    parser.add_argument("--config", type=Path, default=Path("inputs/run_config.json"))
    parser.add_argument("--out", type=Path, default=Path("results/comparison/impact_reference.json"))
    args = parser.parse_args()
    try:
        observed, initial, snapshot, zones = _load_context(args.data_dir)
        upper = zones[9].upper
        if args.action == "build-scenario":
            known = {i: (observed[CUTOFF + i * MINUTE].low, observed[CUTOFF + i * MINUTE].close)
                     for i in ANCHOR_MINUTES}
            bars = case_scenario(CUTOFF, initial, known, upper)
            if min(bar.low for bar in bars) > zones[8].upper:
                raise ValueError("The scenario must reach the 8–9% band.")
            write_csv(args.scenario, SCENARIO_FIELDS,
                      (dict(zip(SCENARIO_FIELDS, (bar.start.isoformat(), bar.low, bar.close))) for bar in bars))
            result = {"snapshot_block": snapshot.block, "scenario": str(args.scenario),
                      "starting_spot_usdc": initial, "lowest_base_usdc": min(bar.low for bar in bars),
                      "target_upper_usdc": upper, "bar_count": len(bars),
                      "anchors_used": [{"minute_utc": observed[CUTOFF + i * MINUTE].start,
                                        "low": low, "close": close} for i, (low, close) in known.items()],
                      "construction": "linear interpolation between closes; observed lows at anchors;"
                                      " flat tail after the recovery anchor for follow-up"}
            write_json(args.scenario.with_name("scenario_manifest.json"), result)
        else:
            raw = json.loads(args.config.read_text(encoding="utf-8"))
            if raw.get("cost_usdc") is None:
                raise ValueError("cost_usdc is pending approval; the baseline sales depend on it.")
            bars = read_scenario(args.scenario)
            if bars[0].start != CUTOFF:
                raise ValueError("Expected the approved pilot start at 20:00 UTC.")
            baseline = simulate(snapshot.positions, bars, initial, Config(
                Decimal(str(raw["bonus_fraction"])), Decimal(str(raw["cost_usdc"])), ZERO, "once_per_minute"
            ))
            result = impact_reference(baseline.minutes, upper)
            reference = result["reference_fraction_per_weth"]
            result.update(impact_fraction_per_weth={
                "deep": reference * Decimal("0.5"), "medium": reference, "thin": reference * 2,
            }, snapshot_block=snapshot.block, cost_usdc=raw["cost_usdc"],
                method="minimum across minutes under fixed baseline sales with the 20-minute decay;"
                       " dynamic ABM can change those sales")
            write_json(args.out, result)
    except (OSError, ValueError, KeyError, ArithmeticError) as error:
        parser.exit(1, f"Error: {error}\n")
    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()

