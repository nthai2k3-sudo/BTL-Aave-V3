import unittest
from datetime import UTC, date, datetime, timedelta

from abm.history_coverage import approved_days, complete_day, verify_bracket


class HistoryCoverageTests(unittest.TestCase):
    def test_approved_days_keep_event_dates_out(self):
        dates = approved_days()
        self.assertEqual([sum(group == side for _, group in dates) for side in ("pre", "post")], [90, 90])
        expected = [date(2025, 10, 10), date(2025, 10, 11)]
        self.assertFalse(any(day in expected for day, _ in dates))

    def test_complete_day_distinguishes_duplicates_and_missing_minutes(self):
        full = set(range(1440))
        self.assertTrue(complete_day(full, 1440))
        self.assertFalse(complete_day(full - {3}, 1440))
        self.assertFalse(complete_day(full, 1441))

    def test_last_block_is_strictly_before_cutoff(self):
        at = datetime(2025, 7, 12, tzinfo=UTC)
        self.assertTrue(verify_bracket(at, at - timedelta(seconds=1), at))
        self.assertFalse(verify_bracket(at, at, at + timedelta(seconds=12)))
        self.assertFalse(verify_bracket(at, at - timedelta(seconds=13), at - timedelta(seconds=1)))

