import unittest
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

from abm.analysis import Zone
from abm.cluster_replay import compare_clusters, describe_cluster, unique_logs
from abm.model import Bar

START = datetime(2025, 10, 10, 20, tzinfo=UTC)


class ClusterReplayTests(unittest.TestCase):
    def test_wallet_events_and_same_minute_timing_stay_distinct(self):
        zone = Zone(6, D("100"), D("95"), D("1200"), True, frozenset({"a"}))
        bars = [Bar(START + timedelta(minutes=i), D(low), D(close)) for i, (low, close)
                in enumerate([("105", "105"), ("98", "99"), ("94", "101"), ("101", "102")])]
        observed = [
            (START + timedelta(seconds=25), D("101")),
            (START + timedelta(minutes=1, seconds=30), D("99")),
        ]
        event = lambda time, acct: {"block_time_utc": time.isoformat(), "account": acct,
                                    "debt_repaid_usdc": "20"}
        events = [event(START + timedelta(seconds=50), "a"),
                  event(START + timedelta(minutes=1, seconds=10), "a"),
                  event(START + timedelta(minutes=2), "other"),
                  event(START + timedelta(days=1), "a")]
        report = describe_cluster(zone, bars, observed, events)
        self.assertEqual(report["spot_first_touch_minute_utc"], bars[1].start)
        self.assertEqual(report["spot_first_break_minute_utc"], bars[2].start)
        self.assertEqual(report["first_sampled_oracle_in_or_below_zone_utc"], observed[1][0])
        self.assertEqual(report["liquidation_events_24h"], 2)
        self.assertEqual(report["events_before_spot_touch_minute"], 1)
        self.assertEqual(report["events_in_spot_touch_minute"], 1)
        self.assertEqual(report["usdc_repaid_24h"], D("40"))
        self.assertEqual(report["spot_recovered_at_utc"], START + timedelta(minutes=4))


    def test_distinct_logs_same_wallet_and_empty_zone(self):
        zones = [Zone(i, D(100), D(99), D(0), True, frozenset(accounts))
                 for i, accounts in [(6, {"a"}), (8, set())]]
        row = dict(zone_index=6, tx_hash="tx", log_index="1", account="A",
                   block_time_utc=START.isoformat(), debt_repaid_usdc="10")
        logs = unique_logs([row, dict(row), dict(row, log_index="2")])
        first, empty = compare_clusters(zones, logs, [])
        self.assertEqual((first["chain_events"], first["chain_transactions"], first["chain_wallets"],
                          first["chain_repaid_usdc"]), (2, 1, 1, D(20)))
        self.assertIsNone(first["difference_minutes"])
        self.assertEqual(empty["chain_events"], 0)
        self.assertIsNone(empty["chain_first_utc"])
