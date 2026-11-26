from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from unittest import TestCase

from abm.analysis import Zone
from abm.history_abm_counterfactual import (compare_outcomes, daily_experiment, measure_outcome,
                                           screen_day)
from abm.model import Bar, Config, Position

START = datetime(2025, 11, 4, tzinfo=UTC)
OFF = Config(D("0.05"), D("1"), D(0), "once_per_minute")
ON = Config(D("0.05"), D("1"), D("0.01"), "once_per_minute")


def zone(i, upper, lower, accounts=(), large=False):
    return Zone(i, D(upper), D(lower), D(100), large, frozenset(accounts))


def bars(*prices):
    return [Bar(START + timedelta(minutes=i), D(low), D(close))
            for i, (low, close) in enumerate(prices)]


class CounterfactualTest(TestCase):
    def test_branch_preserves_prefix_state_and_selects_highest_band(self):
        positions = [Position(account, D(10), D(debt), D(1))
                     for account, debt in [("lower", 970), ("higher", 990), ("outside", 1050)]]
        zones = [zone(0, 100, 98, ["higher"]), zone(1, 98, 96, ["lower"]),
                 zone(2, "96.04", 95, large=True)]
        # A drop through both liquidation triggers is known only at the start of minute 1.
        prices = bars(("96.5", "96.5"), (60, 70), (72, 73))
        branch = screen_day(positions, zones, prices, D(100), OFF)
        self.assertEqual(branch.index, 1)
        self.assertEqual(branch.source.index, 0)
        self.assertEqual(branch.target.index, 2)
        self.assertEqual(branch.status, "eligible")
        self.assertLess(branch.positions[2].debt, D(1050))
        self.assertEqual(branch.positions[0], positions[0])

    def test_future_prices_do_not_change_the_abm_and_the_first_batch_matches(self):
        positions = [Position("source", D(10), D(990), D(1))]
        zones = [zone(0, 100, 98, ["source"]), zone(1, 97, 96, large=True)]
        prefix = (98, 98)
        a = daily_experiment(positions, zones, bars(prefix, (96, 100)), D(100),
                             {"off": OFF, "medium": ON})
        b = daily_experiment(positions, zones, bars(prefix, (50, 60)), D(100),
                             {"off": OFF, "medium": ON})
        self.assertEqual(a[0], b[0])
        self.assertEqual(a[1], b[1])
        self.assertNotEqual(a[2], b[2])
        off, on = a[1]["off"], a[1]["medium"]
        self.assertEqual(off.transactions, on.transactions)
        self.assertEqual(len(off.transactions), 1)
        self.assertEqual(off.minutes[0].close, D(98))
        self.assertLess(on.minutes[0].close, D(98))

    def test_missing_target_still_allows_recovery_and_incomplete_is_unknown(self):
        source, target = zone(0, 100, 98), zone(1, 97, 96)
        prices = bars((97, 98), (96, 99), (95, 100), (96, 101), (101, 102))
        result = measure_outcome(prices, source, target, 5)
        self.assertEqual(result["first_touch_utc"], START)
        self.assertEqual(result["first_break_utc"], START + timedelta(minutes=2))
        self.assertEqual(result["recovery_utc"], START + timedelta(minutes=5))
        self.assertEqual(result["lowest_after_break_usdc"], D(95))
        self.assertIsNone(measure_outcome(prices, source, None, 5)["first_touch_utc"])
        self.assertIsNotNone(measure_outcome(prices, source, None, 5)["recovery_utc"])
        self.assertFalse(measure_outcome(prices, source, target, 6)["window_complete"])

    def test_screening_retains_recovery_only_cases_and_checks_exact_distance(self):
        positions = [Position("source", D(10), D(995), D(1))]
        # From 100 to 98 is exactly 2%.
        zones = [zone(0, 102, 100, ["source"]), zone(3, 98, 97, large=True)]
        self.assertEqual(screen_day(positions, zones, bars((98, 99), (98, 99)), D(102), OFF)
                         .status, "target_touched_before_B")
        self.assertEqual(screen_day(positions, zones, bars((99, 99), (98, 99)), D(102), OFF)
                         .status, "eligible")
        self.assertEqual(screen_day(positions, zones[:1], bars((99, 99), (98, 99)), D(102), OFF)
                         .status, "no_target")
        self.assertEqual(screen_day(positions, zones, bars((99, 99)), D(102), OFF)
                         .status, "no_source")

    def test_summary_uses_correct_denominator_and_agreement_cases(self):
        def case(touches, complete=True, target=True):
            return {run: {"first_touch_utc": START if hit else None, "first_break_utc": None,
                          "recovery_utc": None, "window_complete": complete,
                          "target_eligible": target, "liquidations": None, "usdc_repaid": None}
                    for run, hit in zip(("off", "medium", "binance"), touches)}
        result = compare_outcomes([
            case((False, True, False)), case((False, False, True)),
            case((False, False, False)), case((False, True, True)),
            case((False, True, True), complete=False), case((False, True, True), target=False),
        ], "medium")
        self.assertEqual(result["target_cases"], 4)
        self.assertEqual(result["additional_target_touches"], 2)
        self.assertEqual(result["vs_binance"]["model_only"], 1)
        self.assertEqual(result["vs_binance"]["binance_only"], 1)
