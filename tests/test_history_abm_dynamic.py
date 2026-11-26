from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D
from unittest import TestCase

from abm.history_abm_dynamic import (build_candidates, common_days, daily_scores, ranked_matches,
                                    rebase_path)
from abm.history_abm_counterfactual import Branch, collect_rows
from abm.analysis import Zone
from abm.model import Bar, Config, Position, simulate, PriceImpactLimitError


def candles(day, count=140):
    start = datetime.combine(day, datetime.min.time(), UTC)
    return [Bar(start + timedelta(minutes=i), D(100 + i) - D("0.5"), D(100 + i))
            for i in range(count)]


class DynamicBaselineTests(TestCase):
    def test_candidates_use_only_earlier_days_and_keep_one_segment_per_day(self):
        start = date(2025, 10, 7)
        sample = {start + timedelta(days=i): candles(start + timedelta(days=i)) for i in range(12)}
        candidates = build_candidates(sample)
        matches = [row[-1] for row in ranked_matches(date(2025, 10, 16), (0.1, 0.02), candidates)]
        self.assertEqual(len(matches), 5)
        self.assertEqual(len({match.day for match in matches}), 5)
        self.assertTrue(all(match.day < date(2025, 10, 16) and match.day.day not in {10, 11}
                            for match in matches))
        self.assertTrue(all(15 <= match.index <= 20 for match in matches))
        self.assertFalse(ranked_matches(date(2025, 10, 9), (0.1, 0.02), candidates))

    def test_rebase_from_last_close_preserving_low_and_close(self):
        source = candles(date(2025, 8, 2))
        start = datetime(2025, 8, 5, tzinfo=UTC)
        rebased = rebase_path(source, 16, start, D(230), 2)
        self.assertEqual(rebased[0], Bar(start, D(231), D(232)))
        self.assertEqual(rebased[1].start, start + timedelta(minutes=1))

    def test_day_score_keeps_paired_changes_and_requires_all_five(self):
        def entry(touch=False, error=False):
            return dict(window_complete=True, run_status="error" if error else "ok",
                        target_eligible=True, first_touch_utc="hit" if touch else None,
                        first_break_utc=None, recovery_utc=None)
        paths = [{"off": entry(i == 0), "medium": entry(i in {0, 1, 2})} for i in range(5)]
        scores = daily_scores(paths, entry(True), "medium")
        self.assertEqual(scores["touch_off_count"], 1)
        self.assertEqual(scores["touch_on_count"], 3)
        self.assertEqual(scores["touch_gain_count"], 2)
        self.assertEqual(scores["touch_observed"], True)
        paths[4]["medium"] = entry(error=True)
        self.assertIsNone(daily_scores(paths, entry(True), "medium")["touch_on_count"])


    def test_overflow_keeps_earlier_completed_windows(self):
        from unittest.mock import patch
        from abm.model import Liquidation
        inputs = candles(date(2025, 8, 5), 120)
        p = Position("a", D(1), D(100), D(1))
        cfg = Config(D("0.05"), D(1), D("0.01"), "once_per_minute")
        with patch("abm.model.liquidation_batch", side_effect=[
                *([[]] * 90), [Liquidation(p, D(10), D(100), D(1))]]):
            with self.assertRaises(PriceImpactLimitError) as raised:
                simulate([p], inputs, D(100), cfg)
        success = simulate([p], inputs, D(100), cfg)
        branch = Branch("eligible", 0, Zone(0, D(105), D(100), D(100), False, frozenset({"a"})),
                        Zone(1, D(100), D(95), D(100), True, frozenset()), D(100), (p,))
        _, outcomes, _ = collect_rows(dict(date_utc="2025-08-05",period="pre",snapshot_block=1),
                                      branch, {"off": success, "deep": success, "medium": success,
                                               "thin": raised.exception}, inputs)
        self.assertEqual([x["run_status"] for x in outcomes if x["run"] == "thin"],
                         ["ok", "ok", "error"])
        self.assertEqual(len(raised.exception.partial.minutes), 90)
        self.assertFalse(raised.exception.partial.transactions)


    def test_common_sample_keeps_days_with_five_pairs_at_every_level(self):
        rows = [{"date_utc": day, "usable_paths": count}
                for day, count in [("2025-07-15", 5), ("2025-07-16", 5)]]
        thin = [{"date_utc": "2025-07-15", "usable_paths": 4},
                {"date_utc": "2025-07-16", "usable_paths": 5}]
        self.assertEqual(common_days({"deep": rows, "medium": rows, "thin": thin, "extra": rows}),
                         {"2025-07-16"})
