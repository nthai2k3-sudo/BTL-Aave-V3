import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

from abm.analysis import build_zones, measure_zones
from abm.model import Bar, Position

START = datetime(2025, 10, 10, 20, tzinfo=UTC)


class ZoneTests(unittest.TestCase):
    def test_boundary_and_recovery_and_next_cluster(self):
        zones = build_zones([Position("a", D("10"), D("780"), D(".8"))], D("100"), {2})
        lows = ("100", "99.1", "97.9", "100.1", "100.1")
        closes = ("100", "99.5", "98", "100.2", "100.2")
        bars = [Bar(START + timedelta(minutes=i), D(low), D(close))
                for i, (low, close) in enumerate(zip(lows, closes))]
        included = measure_zones(bars, zones, "strict", [4])
        row = next(row for row in included if row["zone_index"] == 0)
        self.assertEqual(row["first_touch_utc"], bars[1].start)
        self.assertEqual(row["first_break_utc"], bars[2].start)
        self.assertEqual(row["recovery_utc"], bars[4].start + timedelta(minutes=1))
        self.assertEqual(row["next_touch_utc"], bars[2].start)
        excluded = measure_zones(bars, zones, "exclude", [4])
        self.assertNotIn(0, {row["zone_index"] for row in excluded})

