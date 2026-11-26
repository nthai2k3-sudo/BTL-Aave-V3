import unittest
from decimal import Decimal as D

from abm.execution_cost import pool_price, previous_swap


class ExecutionCostTests(unittest.TestCase):
    def test_q96_price_inverts_and_normalizes_token_decimals(self):
        self.assertEqual(pool_price(2**96 * 1_000_000), D(1))

    def test_previous_swap_must_be_strictly_before_reference_swap(self):
        logs = [{"logIndex": hex(index)} for index in (14, 20, 12, 24)]
        self.assertEqual(previous_swap(logs, 20), {"logIndex": hex(14)})
        self.assertIsNone(previous_swap(logs, 12))

