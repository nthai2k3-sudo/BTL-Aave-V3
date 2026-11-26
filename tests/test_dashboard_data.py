import unittest
from decimal import Decimal as D

from abm.dashboard_data import abm_case, checked_offsets, heat_cells, primary_sample
from abm.model import Position


class DashboardDataTest(unittest.TestCase):
    def test_timeline_rejects_gaps_and_accepts_valid_failed_prefix(self):
        self.assertEqual(checked_offsets([0, 1], 3, partial=True), [0, 1])
        with self.assertRaisesRegex(ValueError, "timeline"):
            checked_offsets([0, 2], 3, partial=True)
        with self.assertRaisesRegex(ValueError, "timeline"):
            checked_offsets([0, 1], 3, partial=False)

    def test_target_is_optional_for_recovery_only_case(self):
        case = abm_case(dict(date_utc="2025-07-15", branch_utc="2025-07-15T00:48:00+00:00",
                             anchor_close_usdc="2990", source_band="0",
                             source_upper_usdc="3014", source_lower_usdc="2984",
                             target_band="", status="no_target", minutes_remaining="1392"))
        self.assertIsNone(case["target"])
        self.assertEqual(case["source"]["band"], 0)
        self.assertEqual(case["minutes"], 120)

    def test_heat_cells_use_exact_edges_and_keep_bottom_boundary(self):
        positions = [Position(str(i), D(1), D(price), D(1))
                     for i, price in enumerate(("100", "99.9", "99", "90", "89.9", "100.1"))]
        cells = heat_cells(D(100), positions)
        self.assertEqual(len(cells), 100)
        self.assertEqual([cells[i]["debt"] for i in (0, 1, 10, 99)],
                         [D(100), D("99.9"), D(99), D(90)])
        self.assertEqual(sum(cell["positions"] for cell in cells), 4)

    def test_sample_flow_counts_zero_hits_and_recovery_only(self):
        score = dict(level="medium", window_minutes="60", touch_on_count="0",
                     recovery_on_count="1", usable_paths="5")
        result = primary_sample([dict(branch_utc=b) for b in ("a", "b", "")],
                                [score, dict(score, touch_on_count=""), dict(score, level="thin")])
        self.assertEqual(result, dict(screened=3, branches=2, targets=1, pairs=5, recovery=2))
