from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from .model import ZERO

PERCENT = Decimal("0.01")
NEXT_DISTANCE = Decimal("0.02")
WINDOWS = (15, 60, 120)
ZONE_FIELDS = (
    "zone_index", "upper", "lower", "debt_usdc", "large", "window_minutes",
    "first_touch_utc", "first_break_utc", "recovery_utc", "next_zone_index",
    "next_touch_utc", "next_liquidation_utc", "post_window_complete", "lowest_after_touch",
)


@dataclass(frozen=True)
class Zone:
    index: int
    upper: Decimal
    lower: Decimal
    debt: Decimal
    large: bool
    accounts: frozenset[str]


def build_zones(positions, reference: Decimal, large_zone_ids: set[int]) -> list[Zone]:
    if reference <= 0 or not large_zone_ids <= set(range(10)):
        raise ValueError("Expected positive reference and large zone IDs from 0 to 9.")
    zones = []
    for index in range(10):
        upper = reference * (1 - index * PERCENT)
        lower = reference * (1 - (index + 1) * PERCENT)
        matching = []
        for position in positions:
            trigger = position.debt / (position.collateral * position.threshold)
            if lower < trigger <= upper or (index == 9 and trigger == lower):
                matching.append(position)
        if index in large_zone_ids and not matching:
            raise ValueError(f"Zone {index} cannot be marked large without any debt.")
        zones.append(Zone(index, upper, lower, sum((p.debt for p in matching), ZERO),
                          index in large_zone_ids, frozenset(p.account for p in matching)))
    return zones


def _first_time(bars, matches):
    return next((bar.start for bar in bars if matches(bar)), None)


def first_touch_index(bars, zone):
    return next((i for i, bar in enumerate(bars[:1440])
                 if (bar.low < zone.upper if zone.index == 0 else bar.low <= zone.upper)), None)


def measure_zones(bars, zones, boundary: str, windows=WINDOWS, transactions=()) -> list[dict]:
    if boundary not in {"strict", "exclude"}:
        raise ValueError("Expected strict or exclude for boundary 0–1%.")
    if not bars:
        raise ValueError("Cannot measure zones without price bars.")
    transaction_times = defaultdict(list)
    for timestamp, account in transactions:
        transaction_times[account].append(timestamp)
    rows = []
    for zone in zones:
        if boundary == "exclude" and zone.index == 0:
            continue
        first_index = first_touch_index(bars, zone)
        next_zone = next((candidate for candidate in zones
                          if candidate.index > zone.index and candidate.large
                          and zone.lower - candidate.upper <= zone.lower * NEXT_DISTANCE), None)
        for window in windows:
            future = bars[first_index:first_index + window] if first_index is not None else []
            recovery = next((right.start + timedelta(minutes=1)
                             for left, right in zip(future, future[1:])
                             if left.close > zone.upper and right.close > zone.upper), None)
            next_touch = _first_time(future, lambda bar: bar.low <= next_zone.upper) if next_zone else None
            next_liquidation = None
            if future and next_zone:
                end = future[-1].start + timedelta(minutes=1)
                next_liquidation = min((timestamp for account in next_zone.accounts
                                        for timestamp in transaction_times[account]
                                        if future[0].start <= timestamp < end), default=None)
            rows.append(dict(zip(ZONE_FIELDS, (
                zone.index, zone.upper, zone.lower, zone.debt, zone.large, window,
                future[0].start if future else None,
                _first_time(future, lambda bar: bar.low < zone.lower),
                recovery, next_zone.index if next_zone else None, next_touch, next_liquidation,
                len(future) == window if future else None, min((bar.low for bar in future), default=None),
            ))))
    return rows

