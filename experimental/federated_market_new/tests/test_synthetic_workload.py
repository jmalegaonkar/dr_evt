"""Paired synthetic streams use the same jobs, values and patience draws."""

from collections import Counter
from tempfile import TemporaryDirectory
from unittest import TestCase

from federated_market_new.completion import draw_patience
from federated_market_new.jobs import Job
from federated_market_new.platforms import federation
from federated_market_new.queues.native import Site
from federated_market_new.replay.synthetic import timing_workload
from federated_market_new.studies.compare import mentor_dispatch


class SyntheticWorkloadTest(TestCase):
    def test_dispatch_baseline_accounts_for_queue_wait_and_hardware(self):
        with TemporaryDirectory() as work:
            profiles = federation(work, names=("corona", "dane"))
            corona, dane = [Site(p) for p in profiles.values()]
            corona.admit(
                0, [Job("running", 0, profiles["corona"].exposed_nodes, 300, {})]
            )
            bids = {"corona": 4, "dane": 4}
            cpu = Job("cpu", 0, 1, 60, bids)
            gpu = Job("gpu", 0, 1, 60, bids, {"gpu"})
            self.assertEqual(mentor_dispatch([cpu], [corona, dane], 0), {"cpu": dane})
            self.assertEqual(mentor_dispatch([gpu], [corona, dane], 0), {"gpu": corona})

    def test_paired_user_types(self):
        jobs, values, types = timing_workload(17, "spread")
        burst, other_values, other_types = timing_workload(17, "burst")
        self.assertEqual(values, other_values)
        self.assertEqual(types, other_types)
        self.assertEqual([j.user for j in jobs], [j.user for j in burst])
        self.assertEqual(set(Counter(j.user for j in jobs).values()), {4})
        self.assertEqual(types, draw_patience(reversed(list(types)), 17))
        self.assertNotEqual(types, draw_patience(types, 18))
        with self.assertRaises(ValueError):
            draw_patience([""], 17)
