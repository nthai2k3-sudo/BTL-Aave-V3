import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

from abm.model import Bar, Config, Position, liquidate, simulate


START = datetime(2025, 10, 10, 20, tzinfo=UTC)


class LiquidationTests(unittest.TestCase):
    def setUp(self):
        self.config = Config(D("0.05"), D("20"), D("0"), "once_per_minute")

    def test_health_factor_gate_and_partial_liquidation(self):
        position = Position("alice", D("10"), D("1000"), D("0.8"))
        self.assertIsNone(liquidate(position, D("125"), self.config))
        receipt = liquidate(position, D("120"), self.config)
        self.assertEqual(receipt.debt_repaid, D("500"))
        self.assertEqual(receipt.weth_received, D("4.375"))
        self.assertEqual(receipt.position.debt, D("500"))

    def test_full_factor_is_capped_by_collateral(self):
        receipt = liquidate(
            Position("alice", D("1"), D("2000"), D("0.8")), D("1000"), self.config
        )
        self.assertEqual(receipt.weth_received, D("1"))
        self.assertEqual(receipt.position.collateral, D("0"))
        self.assertGreater(receipt.position.debt, D("0"))

    def test_zero_profit_does_not_liquidate(self):
        config = Config(D("0.05"), D("25"), D("0"), "once_per_minute")
        self.assertIsNone(
            liquidate(Position("alice", D("10"), D("1000"), D("0.8")), D("120"), config)
        )


class TimelineTests(unittest.TestCase):
    def test_previous_close_drives_oracle_and_current_minute_gets_impact(self):
        position = Position("alice", D("10"), D("1000"), D("0.8"))
        bars = [Bar(START, D("119"), D("130")), Bar(START + timedelta(minutes=1), D("120"), D("120"))]
        bars.extend(
            Bar(START + timedelta(minutes=i), D("120"), D("120")) for i in range(2, 23)
        )
        enabled = Config(D("0.05"), D("20"), D("0.01"), "once_per_minute")
        result = simulate([position], bars, D("130"), enabled)
        self.assertEqual(result.minutes[0].oracle, D("130"))
        self.assertEqual(result.minutes[0].low, D("119"))
        self.assertEqual(result.minutes[1].liquidations, 0)
        self.assertEqual(result.minutes[2].oracle, D("120"))
        self.assertEqual(result.minutes[2].liquidations, 1)
        self.assertLess(result.minutes[2].close, D("120"))
        self.assertEqual(result.minutes[3].oracle, result.minutes[2].close)
        self.assertEqual(result.minutes[22].impact, D("0"))

    def test_zero_coefficient_keeps_price_but_records_liquidations(self):
        position = Position("alice", D("10"), D("1000"), D("0.8"))
        result = simulate(
            [position], [Bar(START, D("119"), D("120"))], D("120"),
            Config(D("0.05"), D("20"), D("0"), "once_per_minute")
        )
        self.assertEqual(result.minutes[0].close, D("120"))
        self.assertEqual(result.minutes[0].liquidations, 1)

