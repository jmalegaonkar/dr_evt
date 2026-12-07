"""Check the two real-stream replay paths against the original native forecast."""

from math import log
from random import Random
from tempfile import TemporaryDirectory
from unittest import TestCase

from federated_market_new.completion import CompletionAuction
from federated_market_new.jobs import Job
from federated_market_new.market import Site, run
from federated_market_new.platforms import Corona
from federated_market_new.queues.snapshot import KnownDurationSite
from federated_market_new.replay.guaranteed import replay_guaranteed
from federated_market_new.replay.optional import deadlines
from federated_market_new.replay.recorded import DAY, TRACE_STEMS
from federated_market_new.studies.performance_dispatch import dispatch_by_turnaround


class TraceReplayTest(TestCase):
    def test_dispatcher_admits_an_enrolled_job_without_per_site_bids(self):
        job = Job("target", DAY + 1, 1, 3600, {}, user="u", source="corona")
        background = {name: [] for name in TRACE_STEMS}
        schedule = replay_guaranteed(
            [job],
            {},
            background,
            "arrival",
            None,
            0.5,
            arrival_rule=dispatch_by_turnaround,
        )
        (row,) = schedule.rows
        self.assertEqual((row.platform, row.admitted_s), ("tioga", job.submit_s))
        self.assertEqual(row.start_s, job.submit_s)
        self.assertAlmostEqual(row.charge, 2.7 / 1.594)

    def test_current_queue_quotes_match_full_native_history(self):
        rng = Random(34)
        with TemporaryDirectory() as work:
            old, new = [cls(Corona(work, 8 / 121)) for cls in (Site, KnownDurationSite)]
            now = 0
            for tick in range(28):
                now += rng.choice([0, 7, 12, 55])
                batch = [
                    Job(
                        f"{tick}/{i}",
                        now,
                        rng.choice([1, 3, 6, 8]),
                        rng.randint(10, 60),
                        {},
                    )
                    for i in range(3)
                ]
                for site in (old, new):
                    site.advance_to(now)
                self.assertEqual(
                    old.quote_starts(now, batch), new.quote_starts(now, batch)
                )
                for site in (old, new):
                    site.admit(now, batch[:2])
                self.assertEqual(
                    old.quote_starts(now, batch[2:]), new.quote_starts(now, batch[2:])
                )
            self.assertEqual(old.outcomes(now), new.outcomes(now))

    def test_forecast_only_observes_background_that_has_arrived(self):
        bg = Job("background", 5, 8, 40, {})
        target = Job("target", 0, 8, 30, {})
        with TemporaryDirectory() as work:
            site = KnownDurationSite(Corona(work, 8 / 121), [bg])
            site.advance_to(0)
            self.assertEqual(site.quote_starts(0, [target]), [0])
            site.advance_to(10)
            self.assertEqual(site.quote_starts(10, [target]), [45])

    def test_expired_prefix_and_affordability_boundary(self):
        jobs = [Job(key, 0, 1, 60, {}, user="u") for key in ("never", "later")]
        with TemporaryDirectory() as work:
            profile = Corona(work)
            profile.price_per_node_hour = 60
            auction = CompletionAuction({"never": 0.1, "later": 2}, {"u": 0})
            sites = [Site(profile)]
            expiry = deadlines(jobs, sites, auction, 60)
            self.assertEqual(expiry, {"never": 0, "later": 61})
            rows = run(
                jobs,
                sites,
                until_s=60,
                prefix=1,
                choose=auction.joint,
                expires_at=expiry,
            )
            self.assertEqual([row.admitted_s for row in rows], [None, 0])
            changing = CompletionAuction({"never": 0.1, "later": 4}, {"u": log(2) * 60})
            self.assertEqual(deadlines(jobs, sites, changing, 120)["later"], 61)
