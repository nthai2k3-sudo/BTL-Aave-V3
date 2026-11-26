"""Review paired target touches for the primary 60-minute experiment."""
import csv
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "results"
DYNAMIC = ROOT / "history_abm_dynamic"


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def indexed(records, *fields):
    result = {}
    for row in records:
        key = tuple(row[field] for field in fields)
        if key in result:
            raise ValueError(f"Duplicate key: {key}")
        result[key] = row
    return result


def save(path, records):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)


def main():
    screening = indexed(rows(DYNAMIC / "screening.csv"), "date_utc")
    bands = indexed(rows(ROOT / "history_hits/daily_bands.csv"), "date_utc", "band")
    scores = indexed((r for r in rows(DYNAMIC / "daily_scores.csv")
                      if r["window_minutes"] == "60" and r["level"] == "medium"
                      and r["touch_on_count"] != ""), "date_utc")
    observed = indexed((r for r in rows(DYNAMIC / "outcomes.csv")
                        if r["window_minutes"] == "60" and r["run"] in ("binance", "medium", "off")),
                       "date_utc", "path", "run")
    pairs, daily, summary = [], [], []
    categories = ("both", "on_only", "off_only", "neither")
    for (day,), score in sorted(scores.items()):
        case = screening[day,]
        band = bands[day, case["source_band"]]
        group = band["group_strict_common"]
        if group not in ("high", "middle", "low") or score["usable_paths"] != "5":
            raise ValueError(f"Unexpected group or path count: {day}")
        detail = dict(date_utc=day, source_group=group, source_band=case["source_band"],
                      source_debt_usdc=band["debt_usdc"], target_band=case["target_band"])
        def hit(path, mode):
            r = observed[day, path, mode]
            if (r["window_complete"], r["target_eligible"], r["run_status"]) != ("True", "True", "ok"):
                raise ValueError(f"Incomplete outcome: {day}, {path}, {mode}")
            return bool(r["first_touch_utc"])
        counts = Counter()
        actual = hit("", "binance")
        for i in range(1, 6):
            off, on = hit(str(i), "off"), hit(str(i), "medium")
            category = {(True, True): "both", (False, True): "on_only",
                        (True, False): "off_only", (False, False): "neither"}[off, on]
            counts[category] += 1
            pairs.append(dict(**detail, path=i, off=off, on=on, category=category, binance=actual))
        off = counts["both"] + counts["off_only"]
        on = counts["both"] + counts["on_only"]
        if (off, on, counts["on_only"], counts["off_only"], str(actual)) != (
                int(score["touch_off_count"]), int(score["touch_on_count"]),
                int(score["touch_gain_count"]), int(score["touch_loss_count"]), score["touch_observed"]):
            raise ValueError(f"Daily score mismatch: {day}")
        daily.append(dict(**detail, **{key: counts[key] for key in categories},
                          off=off, on=on, binance=actual))
    for group in ("all", "high", "other"):
        sample = [d for d in daily if group == "all" or (d["source_group"] == "high") == (group == "high")]
        totals = {k: sum(d[k] for d in sample) for k in (*categories, "off", "on", "binance")}
        n = len(sample) * 5
        summary.append(dict(group=group, days=len(sample), pairs=n, **totals,
                            change_pp=100*(totals["on"]-totals["off"])/n))
    if [(s["days"], s["pairs"]) for s in summary] != [(20, 100), (11, 55), (9, 45)]:
        raise ValueError("Sample differs from approved cohort")
    out = ROOT / "history_abm_touch_probability"
    out.mkdir(exist_ok=True)
    for name, data in (("pairs", pairs), ("daily", daily), ("summary", summary)):
        save(out / f"{name}.csv", data)
    for row in summary:
        print(row)
    for p in pairs:
        if p["off"] != p["on"]:
            print(p)


if __name__ == "__main__":
    main()
