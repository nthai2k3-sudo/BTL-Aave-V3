import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

from abm.history_abm import run_without_feedback
from abm.model import Bar, Config, Position, simulate


class HistoricalBaselineTests(unittest.TestCase):
    def test_prefilter_matches_full_model_with_intraminute_wick(self):
        start = datetime(2025, 7, 12, tzinfo=UTC)
        prices = [(80, 100), (94, 95), (88, 90), (87, 91)]
        bars = [Bar(start + timedelta(minutes=i), D(low), D(close))
                for i, (low, close) in enumerate(prices)]
        positions = [Position(account, D(10), D(debt), D(1))
                     for account, debt in [("safe", 100), ("wick", 850),
                                           ("after_drop", 940), ("already_unsafe", 1100)]]
        config = Config(D("0.05"), D("21.61"), D(0), "once_per_minute")
        compact = run_without_feedback(positions, bars, D(100), config)
        full = simulate(positions, bars, D(100), config)
        self.assertEqual(compact, full)
        self.assertEqual([event.position.account for _, event in compact.transactions],
                         ["already_unsafe", "after_drop"])

    def test_prefilter_preserves_minutes_when_no_one_is_eligible(self):
        start = datetime(2025, 7, 12, tzinfo=UTC)
        bars = [Bar(start, D(90), D(100))]
        positions = [Position("safe", D(10), D(500), D(1))]
        config = Config(D("0.05"), D("21.61"), D(0), "once_per_minute")
        self.assertEqual(run_without_feedback(positions, bars, D(100), config),
                         simulate(positions, bars, D(100), config))
