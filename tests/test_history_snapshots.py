from decimal import Decimal
from unittest import TestCase

from abm.history_snapshots import is_already_eligible


class SnapshotPartitionTest(TestCase):
    def test_uses_both_oracle_prices_and_keeps_exact_boundary_prospective(self):
        position = {
            "collateral_weth": "1",
            "debt_usdc": "1000",
            "liquidation_threshold": "0.8",
        }
        weth_usd = Decimal("1250")
        self.assertFalse(is_already_eligible(position, weth_usd, Decimal("1")))
        self.assertFalse(is_already_eligible(position, weth_usd, Decimal("0.99999999")))
        self.assertTrue(is_already_eligible(position, weth_usd, Decimal("1.00000001")))

