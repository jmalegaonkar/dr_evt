"""Regression cases for source-relative durations and site-specific window pivots."""

import csv
from math import log
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from federated_market_new.bids import job_value
from federated_market_new.completion import RateCompletionAuction
from federated_market_new.jobs import Job
from federated_market_new.market import run
from federated_market_new.platforms import Dane, Matrix, Platform, execution_seconds
from federated_market_new.queues.native import Site
from federated_market_new.replay.traces import drop_reason, read_lc


class FivePlatformTest(TestCase):
    def test_measured_seconds_and_accounting_on_a_slow_source(self):
        dane, matrix = Dane("."), Matrix(".")
        job = Job(
            "x",
            0,
            2,
            9,
            {"dane": 6, "matrix": 8},
            runtime_s=7,
            reference_speed=dane.speed["cpu"],
        )
        self.assertEqual((dane.run_time(job), execution_seconds(job, dane)), (9, 7))
        self.assertEqual(execution_seconds(job, matrix), 3)
        self.assertAlmostEqual(job_value(job, dane), 6 * 2 * 9 / 3600)
        self.assertAlmostEqual(job_value(job, matrix), 8 * 2 * 9 * 0.861 / 2.574 / 3600)

    def test_new_trace_header_and_unspecified_limit(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.csv"
            fields = "job.id user.name t_submit t_run t_inactive job.node.count time_limit".split()
            with path.open("w", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerows(
                    [fields, ("1", "u", 0, 1, 3, 1, 7), ("2", "u", 1, "-", 2, 1, "-")]
                )
            valid, invalid = read_lc("dane", path)
            self.assertEqual((valid.limit, valid.runtime), (7, 2))
            self.assertEqual(drop_reason(invalid), "no_limit")

    def test_window_pivot_reprices_the_other_jobs_finish(self):
        class OneNode(Platform):
            total_nodes = 1
            hardware = frozenset({"cpu"})
            speed = {"cpu": 1}
            price_per_node_hour = 1

        class A(OneNode):
            name = "a"

        class B(OneNode):
            name = "b"

        sites = [Site(A(".")), Site(B("."))]
        jobs = [
            Job(key, 0, 1, 3600, {"a": 8, "b": 0.01}, user="u") for key in ("1", "2")
        ]
        auction = RateCompletionAuction({"u": log(2)}, record_pivots=True)
        chosen = auction.joint(jobs, sites, 0, guaranteed=True)
        self.assertEqual([chosen[j.job_id] for j in jobs], [sites[0], sites[0]])
        # With job 1 present, job 2 earns 2 credits on A. Alone it earns 4.
        self.assertAlmostEqual(auction.premiums["1"], 2)
        self.assertAlmostEqual(auction.premiums["2"], 0)

    def test_guaranteed_placement_honors_omitted_platforms(self):
        sites = [Site(Dane(".")), Site(Matrix("."))]
        job = Job("x", 0, 1, 3600, {"matrix": 0.01}, user="u")
        auction = RateCompletionAuction({"u": 0})
        for choose in (auction.match, auction.joint):
            self.assertEqual(choose([job], sites, 0, guaranteed=True), {"x": sites[1]})

    def test_fifo_groups_share_a_tick_and_see_committed_admissions(self):
        jobs = [Job(str(i), 1, 1, 3600, {"dane": 3}) for i in range(5)]
        site = Site(Dane("."))
        calls = []

        def choose(batch, sites, now):
            calls.append((now, [j.job_id for j in batch], len(site.admissions)))
            return {j.job_id: site for j in batch}

        rows = run(jobs, [site], until_s=60, prefix=4, group_size=2, choose=choose)
        self.assertEqual(
            calls, [(30, ["0", "1"], 0), (30, ["2", "3"], 2), (60, ["4"], 4)]
        )
        self.assertEqual([r.admitted_s for r in rows], [30, 30, 30, 30, 60])
