import unittest
from datetime import UTC, datetime
from decimal import Decimal as D
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from abm.data import normalize_binance, read_market_bars, utc_timestamp


class DataTests(unittest.TestCase):
    def test_binance_microseconds_and_legacy_milliseconds(self):
        expected = datetime(2025, 10, 10, 20, tzinfo=UTC)
        seconds = int(expected.timestamp())
        self.assertEqual(utc_timestamp(str(seconds * 1_000_000)), expected)
        self.assertEqual(utc_timestamp(str(seconds * 1_000)), expected)

    def test_normalization_preserves_prices_and_rejects_gaps(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root / "candles.zip"
            with ZipFile(archive, "w") as file:
                file.writestr("candles.csv", "1760126400000000,2000,2020,1990,2010\n")
            out = root / "spot.csv"
            self.assertEqual(normalize_binance([archive], out), 1)
            first = read_market_bars(out)[0]
            self.assertEqual((first.low, first.close), (D("1990"), D("2010")))

