"""Build the offline dashboard bundle from verified Aave and Binance results."""
import argparse
from bisect import bisect_right
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from hashlib import file_digest
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from .data import SPOT_FIELDS, normalize_binance, read_csv, read_snapshot, utc_timestamp, write_json
from .history_coverage import approved_days

HORIZONS = (15, 60, 120)
LEVELS = ("off", "deep", "medium", "one_point_five", "thin")


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def number(value):
    return float(value) if value else None


def checked_offsets(offsets, expected, *, partial):
    if offsets != list(range(len(offsets))) or len(offsets) > expected or (
            not partial and len(offsets) != expected):
        raise ValueError("Unexpected minute sequence or length in timeline.")
    return offsets


def abm_case(row):
    def zone(prefix):
        return dict(band=int(row[f"{prefix}_band"]), upper=number(row[f"{prefix}_upper_usdc"]),
                    lower=number(row[f"{prefix}_lower_usdc"])) if row[f"{prefix}_band"] else None
    return dict(date=row["date_utc"], branch=utc_timestamp(row["branch_utc"]).isoformat(),
                status=row["status"], anchor=number(row["anchor_close_usdc"]),
                minutes=min(120, int(row["minutes_remaining"])),
                source=zone("source"), target=zone("target"))


def grouped(rows, field="date_utc"):
    result = defaultdict(list)
    for row in rows:
        result[row[field]].append(row)
    return result



def heat_cells(reference, positions):
    edges = [reference * (1 - Decimal(index) / 1000) for index in range(101)]
    ascending = [-edge for edge in edges]
    cells = [dict(upper=upper, lower=lower, debt=Decimal(0), positions=0)
             for upper, lower in zip(edges, edges[1:])]
    for position in positions:
        trigger = position.debt / (position.collateral * position.threshold)
        if edges[-1] <= trigger <= edges[0]:
            index = min(99, bisect_right(ascending, -trigger) - 1)
            cells[index]["debt"] += position.debt
            cells[index]["positions"] += 1
    return cells


def history_data(root):
    panels = grouped(read_csv(root / "results/history_hits/daily_bands.csv"))
    approved = [day.isoformat() for day, _ in approved_days()]
    if set(panels) != set(approved):
        raise ValueError("Historical bands must cover exactly the 180 approved days.")
    reports = load_json(root / "results/history_coverage/coverage_summary.json")["archives"]
    files = []
    for entry in reports:
        file = root / "data/history/raw" / entry["file"]
        with file.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != entry["sha256"]:
                raise ValueError(f"{file}: archive hash changed.")
        files.append(file)
    candles = defaultdict(list)
    with TemporaryDirectory() as directory:
        normalized = Path(directory) / "ohlc.csv"
        normalize_binance(sorted(files), normalized)
        for row in read_csv(normalized, SPOT_FIELDS):
            date = row[SPOT_FIELDS[0]][:10]
            if date in panels:
                stamp = utc_timestamp(row[SPOT_FIELDS[0]])
                candles[date].append((stamp.hour * 60 + stamp.minute,
                                      *(float(row[key]) for key in SPOT_FIELDS[1:])))
    result = {}
    for day in approved:
        bands = sorted(panels[day], key=lambda row: int(row["band"]))
        if [int(row["band"]) for row in bands] != list(range(10)):
            raise ValueError(f"{day}: expected ten unique history bands.")
        checked_offsets([bar[0] for bar in candles[day]], 1440, partial=False)
        zones = []
        for row in bands:
            stamp = row["first_touch_minute_utc"]
            minute = None
            if stamp:
                when = utc_timestamp(stamp)
                if when.date().isoformat() != day:
                    raise ValueError(f"{day}: history touch outside its day.")
                minute = when.hour * 60 + when.minute
            if (row["spot_touched"] == "True") != (minute is not None):
                raise ValueError(f"{day}: inconsistent historical touch status.")
            zones.append(dict(band=int(row["band"]), upper=number(row["upper_usdc"]),
                              lower=number(row["lower_usdc"]), debt=number(row["debt_usdc"]),
                              group=row["group_strict_common"], touch=minute))
        reference = Decimal(bands[0]["reference_spot_usdc"])
        block = int(bands[0]["snapshot_block"])
        file = root / "data/history/snapshots" / day / "snapshot_prospective.csv"
        positions = read_snapshot(file, expected_block=block).positions
        cells = heat_cells(reference, positions)
        for index, band in enumerate(bands):
            group = cells[index*10:(index+1)*10]
            if (sum(cell["debt"] for cell in group) != Decimal(band["debt_usdc"])
                    or sum(cell["positions"] for cell in group) != int(band["positions"])):
                raise ValueError(f"{day}: detailed heat cells do not reconcile with band {index}.")
        result[day] = dict(date=day, reference=float(reference),
                           bars=[bar[1:] for bar in candles[day]], zones=zones,
                           cells=[dict(upper=float(cell["upper"]), lower=float(cell["lower"]),
                                       debt=float(cell["debt"]), positions=cell["positions"])
                                  for cell in cells])
    return result


def minute_offset(stamp, start):
    if not stamp:
        return None
    delta = utc_timestamp(stamp) - start
    if delta < timedelta(0) or delta % timedelta(minutes=1):
        raise ValueError(f"Misaligned event timestamp {stamp}.")
    return delta // timedelta(minutes=1)


def series_data(path, times, rows, case):
    start = utc_timestamp(case["branch"])
    expected = case["minutes"]
    outcomes = {}
    for row in rows:
        horizon = int(row["window_minutes"])
        if horizon in outcomes:
            raise ValueError(f"{path}: duplicate outcome window {horizon}.")
        outcome = dict(complete=row["window_complete"] == "True",
                       target=row["target_eligible"] == "True", error=row["error"] or None,
                       touch=minute_offset(row["first_touch_utc"], start),
                       break_at=minute_offset(row["first_break_utc"], start),
                       recovery=minute_offset(row["recovery_utc"], start),
                       liquidations=number(row["liquidations"]), repaid=number(row["usdc_repaid"]))
        if outcome["complete"] != (expected >= horizon):
            raise ValueError(f"{path}: incorrect availability for {horizon}.")
        if any(outcome[key] is not None and outcome[key] >= horizon for key in ("touch", "break_at")) or (
                outcome["recovery"] is not None and outcome["recovery"] > horizon):
            raise ValueError(f"{path}: event falls outside its window.")
        outcomes[horizon] = outcome
    if sorted(outcomes) != list(HORIZONS):
        raise ValueError(f"{path}: missing outcomes.")
    offsets = [minute_offset(row["minute_utc"], start) for row in times]
    checked_offsets(offsets, expected, partial=any(row["error"] for row in outcomes.values()))
    return dict(bars=[[number(row["low_usdc"]), number(row["close_usdc"])] for row in times],
                outcomes=outcomes)


def series_groups(table, mode):
    streams = defaultdict(list)
    for row in table:
        path = row.get("path", "") if mode == "dynamic" and row["run"] != "binance" else ""
        streams[row["date_utc"], path, row["run"]].append(row)
    return streams


def primary_sample(screening, scores):
    rows = [row for row in scores if row["level"] == "medium" and row["window_minutes"] == "60"]
    eligible = [row for row in rows if row["touch_on_count"] != ""]
    return dict(screened=len(screening), branches=sum(bool(row["branch_utc"]) for row in screening),
                targets=len(eligible), pairs=sum(int(row["usable_paths"]) for row in eligible),
                recovery=sum(row["recovery_on_count"] != "" for row in rows))


def study_data(root):
    results = root / "results"
    primary = results / "history_abm_dynamic"
    extra = results / "history_abm_dynamic_1_5"
    flat = results / "history_abm_counterfactual"
    matches = read_csv(primary / "matches.csv")
    if matches != read_csv(extra / "matches.csv") or len(matches) != 240:
        raise ValueError("1.5× does not have the original 240 donor paths.")
    screening = read_csv(primary / "screening.csv")
    if screening != read_csv(extra / "screening.csv"):
        raise ValueError("1.5× screening differs from the original study.")
    flat_screening = {row["date_utc"]: row for row in read_csv(flat / "screening.csv")}
    dynamics = {}
    controls = {}
    for filename in ("timelines.csv", "outcomes.csv"):
        rows, supplement = read_csv(primary / filename), read_csv(extra / filename)
        shared = {"off", "binance"}
        if [row for row in rows if row["run"] in shared] != [
                row for row in supplement if row["run"] in shared]:
            raise ValueError(f"{filename}: baseline or observed data differs at 1.5×.")
        dynamics[filename] = series_groups(rows + [row for row in supplement
                                                    if row["run"] == "one_point_five"], "dynamic")
        controls[filename] = series_groups(read_csv(flat / filename), "flat")

    def series(tables, case, path, run):
        key = (case["date"], path, run)
        return series_data("/".join(key), tables["timelines.csv"][key],
                           tables["outcomes.csv"][key], case)

    donors = grouped(matches)
    result = {}
    for row in screening:
        if not row["branch_utc"]:
            continue
        case = abm_case(row)
        day = case["date"]
        if case != abm_case(flat_screening[day]):
            raise ValueError(f"{day}: the flat control does not share the same branch.")
        entries = sorted(donors[day], key=lambda donor: int(donor["path"]))
        if [int(donor["path"]) for donor in entries] != list(range(1, 6)):
            raise ValueError(f"{day}: expected five distinct paths.")
        case["paths"] = [dict(id=int(donor["path"]), donor=donor["donor_start_utc"],
                              distance=number(donor["distance"]),
                              series={run: series(dynamics, case, donor["path"], run)
                                      for run in LEVELS}) for donor in entries]
        case["flat"] = {run: series(controls, case, "", run) for run in LEVELS
                        if run != "one_point_five"}
        case["binance"] = series(dynamics, case, "", "binance")
        if case["binance"] != series(controls, case, "", "binance"):
            raise ValueError(f"{day}: observed outcomes differ between study and control.")
        result[day] = case
    if len(screening) != 180 or len(result) != 48:
        raise ValueError("Expected 180 screened dates and 48 simulated ABM cases.")
    summary = dict(primary=load_json(primary / "summary.json")["primary"],
                   sensitivity=load_json(extra / "matched_summary.json"),
                   rates=read_csv(results / "history_hits/hit_rates.csv"))
    scores_all = read_csv(primary / "daily_scores.csv")
    summary["sample"] = primary_sample(screening, scores_all)
    scores = [row for row in scores_all if row["level"] == "medium"
              and row["window_minutes"] == "60" and row["touch_observed"] == "True"
              and row["touch_on_count"]]
    summary["match_on_hit_days"] = dict(hits=sum(int(row["touch_on_count"]) for row in scores),
                                        paths=len(scores) * 5, days=len(scores))
    return result, summary


def build(root, out):
    history = history_data(root)
    abm, summary = study_data(root)
    for day, case in abm.items():
        case["cells"] = history[day]["cells"]
    values = sorted(cell["debt"] for day in history.values() for cell in day["cells"] if cell["debt"] > 0)
    index = dict(history=list(history), abm=list(abm), demo="2025-11-04", demo_path=5,
                 heat_knee=values[3 * len(values) // 4], max_debt=values[-1])
    for group, days in (("history", history), ("abm", abm)):
        for day, payload in days.items():
            write_json(out / "data" / group / f"{day}.json", payload)
    write_json(out / "data/index.json", index)
    write_json(out / "data/summary.json", summary)
    for name in ("index.html", "style.css", "app.js", "sepolia.js"):
        copyfile(root / "dashboard" / name, out / name)
    contracts = root / "contracts"
    for source, name in (
        (contracts / "artifact.json", "sepolia-artifact.json"),
        (contracts / "node_modules" / "ethers" / "dist" / "ethers.umd.min.js", "ethers.umd.min.js"),
    ):
        if source.is_file():
            copyfile(source, out / name)
    return dict(history_days=len(history), abm_days=len(abm),
                paths=sum(len(case["paths"]) for case in abm.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--out", type=Path, default=Path("results/dashboard"))
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.root, args.out)))
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Dashboard data: {error}\n")


if __name__ == "__main__":
    main()
