from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest import TestCase

from abm.history_hits import compare, daily_bands, debt_group, tercile_cutoffs
from abm.model import Bar, Position


class HistoricalHitTest(TestCase):
    def test_equal_low_counts_as_touch_except_at_spot_boundary(self):
        day = datetime(2025, 7, 12, tzinfo=UTC)
        prior = [Bar(day - timedelta(minutes=i), Decimal(100), Decimal(100))
                 for i in range(1440, 0, -1)]
        following = [Bar(day + timedelta(minutes=i), Decimal(100), Decimal(100))
                     for i in range(1440)]
        self.assertFalse(daily_bands([], prior, following)[0]["spot_touched"])
        following[-1] = Bar(following[-1].start, Decimal(99), Decimal(100))
        positions = [Position("a", Decimal(1), Decimal(99), Decimal(1)),
                     Position("b", Decimal(1), Decimal(90), Decimal(1))]
        records = daily_bands(positions, prior, following)
        self.assertTrue(records[0]["spot_touched"])
        self.assertEqual(records[0]["debt_usdc"], 0)
        self.assertEqual(records[1]["debt_usdc"], 99)
        self.assertEqual(records[1]["first_touch_minute_utc"], following[-1].start.isoformat())
        self.assertEqual(records[9]["debt_usdc"], 90)
        self.assertFalse(records[9]["spot_touched"])

    def test_ties_get_same_label_and_small_comparisons_are_marked(self):
        values = list(map(Decimal, [1, 1, 1, 2, 3, 4]))
        cuts = tercile_cutoffs(values)
        self.assertEqual(cuts, (Decimal(1), Decimal(2)))
        self.assertEqual([debt_group(value, cuts) for value in values],
                         ["low", "low", "low", "middle", "high", "high"])
        stats = compare([{"spot_touched": hit, "group": group}
                         for hit, group in [(True, "low"), (False, "low"), (True, "high")]])
        self.assertEqual(stats["high_minus_low_pp"], 50)
        self.assertTrue(stats["small_sample"])

