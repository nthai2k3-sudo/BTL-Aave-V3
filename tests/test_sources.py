import unittest
from decimal import Decimal as D

from abm.sources import USDC, WETH, snapshot_position


class SourceTests(unittest.TestCase):
    def test_filter_and_index_balances(self):
        def reserve(address, collateral, debt, enabled=False):
            return {
                "reserve": {"underlyingAsset": address, "reserveLiquidationThreshold": "8300"},
                "scaledATokenBalance": str(collateral),
                "scaledVariableDebt": str(debt),
                "principalStableDebt": "0",
                "usageAsCollateralEnabledOnUser": enabled,
            }

        user = {
            "id": "0xabcd",
            "eModeCategoryId": None,
            "reserves": [reserve(WETH, 10**18, 0, True), reserve(USDC, 0, 1_000_000)],
        }
        position = snapshot_position(user, 10**27, 2 * 10**27)
        self.assertEqual((position.collateral, position.debt, position.threshold),
                         (D("1"), D("2"), D(".83")))
        user["reserves"].append(reserve("0x1234", 3, 0, True))
        self.assertIsNone(snapshot_position(user, 10**27, 2 * 10**27))

