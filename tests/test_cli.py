import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from abm.data import POOL, SNAPSHOT_BLOCK, SNAPSHOT_FIELDS, SPOT_FIELDS, write_csv


ROOT = Path(__file__).resolve().parent.parent


class CliTests(unittest.TestCase):
    def test_compare_writes_all_levels_and_both_boundary_methods(self):
        with tempfile.TemporaryDirectory() as workspace:
            root = Path(workspace)
            data = root / "data"
            output = root / "output"
            write_csv(data / "snapshot.csv", SNAPSHOT_FIELDS, [dict(zip(SNAPSHOT_FIELDS, (
                1, POOL, SNAPSHOT_BLOCK, "2025-10-10T19:59:59Z", "0xabc", "10", "790", "0.8"
            )))])
            write_csv(data / "spot_1m.csv", SPOT_FIELDS, [dict(zip(SPOT_FIELDS, (
                "2025-10-10T19:59:00Z", "100", "100", "100", "100"
            )))])
            scenario = root / "scenario.csv"
            scenario.write_text(
                "minute_start_utc,base_low_usdc_per_eth,base_close_usdc_per_eth\n"
                "2025-10-10T20:00:00Z,98,98\n2025-10-10T20:01:00Z,98,98\n",
                encoding="utf-8",
            )
            config = root / "config.json"
            config.write_text(json.dumps({
                "bonus_fraction": ".05", "cost_usdc": "1",
                "impact_fraction_per_weth": {"deep": ".00001", "medium": ".00002", "thin": ".00003"},
                "large_zone_ids": [1],
            }), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-B", "-m", "abm", "compare", "--data-dir", str(data),
                 "--scenario", str(scenario), "--config", str(config), "--out", str(output)],
                cwd=ROOT, capture_output=True, text=True, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            summary = json.loads((output / "summary.json").read_text())
            self.assertEqual([row["run"] for row in summary["runs"]], ["off", "deep", "medium", "thin"])
            self.assertEqual(summary["runs"][0]["liquidations"], 1)
            with (output / "zones.csv").open(newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual({row["boundary_0_to_1"] for row in rows}, {"strict", "exclude"})
            self.assertTrue(all(row["zone_index"] != "0" for row in rows if row["boundary_0_to_1"] == "exclude"))

