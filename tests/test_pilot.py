import unittest
from datetime import UTC, datetime
from decimal import Decimal as D

from abm.model import MINUTE, Minute
from abm.pilot import case_scenario, impact_reference


class PilotTests(unittest.TestCase):
    def test_scenario_preserves_observed_wick_without_following_crash(self):
        start = datetime(2025, 10, 10, 20, tzinfo=UTC)
        anchors = {
            50: (D("3972.64"), D("3983.31")),
            72: (D("3800.00"), D("3800.01")),
            73: (D("3700.00"), D("3757.25")),
            74: (D("3644.43"), D("3743.12")),
            75: (D("3712.00"), D("3734.01")),
            105: (D("3805.03"), D("3867.44")),
        }
        bars = case_scenario(start, D("3998.13"), anchors, D("3638.2983"))
        self.assertEqual((bars[74].low, bars[74].close), anchors[74])
        self.assertGreater(min(bar.low for bar in bars), D("3638.2983"))
        self.assertEqual(bars[105].close, D("3867.44"))
        self.assertEqual(len(bars), 1560)

    def test_reference_uses_effective_sales_including_earlier_minutes(self):
        start = datetime(2025, 10, 10, 20, tzinfo=UTC)
        rows = [
            Minute(start, D("110"), D("110"), D("110"), D("110"), D("120"), 1, D("50"), D("5"), D(0)),
            Minute(start + MINUTE, D("102"), D("102"), D("102"), D("102"), D("110"), 1, D("50"), D("5"), D(0)),
        ]
        quote = impact_reference(rows, D("100"))
        self.assertEqual(quote["minute_start_utc"], rows[1].start)
        self.assertEqual(quote["effective_weth"], D("9.75"))
        self.assertAlmostEqual(quote["reference_fraction_per_weth"], (1 - D("100") / D("102")) / D("9.75"))

