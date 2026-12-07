"""Exercise the handoff from the federation to a busy native queue."""

from dataclasses import replace
from functools import partial
from math import log
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from federated_market_new.jobs import Job, read_jobs
from federated_market_new.market import Site, run
from federated_market_new.placement import place
from federated_market_new.platforms import federation


class QueueAdmissionTest(TestCase):
    def test_busy_site_accepts_entire_batch(self):
        jobs = read_jobs(Path(__file__).resolve().parents[1] / "example_jobs.csv")
        with TemporaryDirectory() as tmp:
            profiles = federation(tmp, share=0.1, names=["corona", "dane"])
            sites = [Site(profile) for profile in profiles.values()]
            rows = run(jobs, sites, until_s=120)
        self.assertEqual(
            [(r.job_id, r.platform, r.admitted_s, r.start_s, r.finish_s) for r in rows],
            [
                ("gpu-run", "corona", 0, 0, 120),
                ("flex", "corona", 30, 120, 180),
                ("gpu-only", "corona", 30, 120, 180),
                ("gpu-later", "corona", 30, 120, 180),
            ],
        )
        self.assertAlmostEqual(rows[2].charge, 0.025)

    def test_early_completion_releases_nodes_and_tariff_uses_requested_time(self):
        jobs = [
            Job("early", 0, 12, 120, {"corona": 2}, runtime_s=40),
            Job("capped", 30, 12, 60, {"corona": 2}, runtime_s=200),
        ]
        with TemporaryDirectory() as work:
            profile = federation(work, names=["corona"], share=0.1)["corona"]
            site = Site(profile)
            site.admit(0, jobs[:1])
            site.advance_to(30)
            self.assertEqual(site.quote_starts(30, jobs[1:]), [40])
            site.admit(30, jobs[1:])
            rows = site.outcomes(30)
        self.assertEqual([(r.start_s, r.finish_s) for r in rows], [(0, 40), (40, 100)])
        self.assertEqual([r.charge for r in rows], [profile.cost(j) for j in jobs])

    def test_incompatible_job_stays_in_prefix(self):
        gpu = Job("gpu", 0, 1, 60, {"dane": 100}, requires={"gpu"})
        cpu = Job("cpu", 0, 1, 60, {"dane": 2})
        with TemporaryDirectory() as tmp:
            site = Site(federation(tmp, names=["dane"])["dane"])
            rows = run([gpu, cpu], [site], prefix=1, until_s=60)
        self.assertEqual([row.admitted_s for row in rows], [None, None])

    def test_joint_routing_and_site_return(self):
        jobs = [
            Job("flex", 4, 12, 120, {"corona": 14, "dane": 2}),
            Job("gpu", 7, 12, 120, {"corona": 5}, {"gpu"}),
            Job("later", 35, 1, 15, {"dane": 2}),
        ]
        for mode, objective, sites_expected, times in [
            ("arrival", "turnaround", ["corona", "corona", "dane"], [4, 7, 35]),
            (
                "window-sequential",
                "turnaround",
                ["corona", "corona", "dane"],
                [30, 30, 60],
            ),
            ("window-joint", "turnaround", ["dane", "corona", "dane"], [30, 30, 60]),
            ("window-joint", "utility", ["corona", "corona", "dane"], [30, 30, 60]),
        ]:
            with self.subTest(
                mode=mode, objective=objective
            ), TemporaryDirectory() as tmp:
                sites = [
                    Site(p)
                    for p in federation(
                        tmp, share=0.1, names=["corona", "dane"]
                    ).values()
                ]
                choose = partial(
                    place, objective=objective, decay={j.job_id: 0 for j in jobs}
                )
                rows = run(jobs, sites, until_s=60, dispatch=mode, choose=choose)
                self.assertEqual([r.platform for r in rows], sites_expected)
                self.assertEqual([r.admitted_s for r in rows], times)

    def test_deferred_bid_reenters_next_windows(self):
        jobs = [
            Job("busy", 0, 12, 120, {"corona": 2}),
            Job("wait", 1, 1, 60, {"corona": 2}),
        ]
        choose = partial(
            place, objective="utility", decay={"busy": 0, "wait": log(2) * 120}
        )
        with TemporaryDirectory() as tmp:
            sites = [Site(federation(tmp, share=0.1, names=["corona"])["corona"])]
            rows = run(jobs, sites, until_s=120, choose=choose)
        self.assertEqual([r.admitted_s for r in rows], [0, 120])

    def test_only_the_flexible_jobs_bid_changes(self):
        jobs = read_jobs(Path(__file__).resolve().parents[1] / "example_jobs.csv")
        decay = {j.job_id: (log(2) * 60 if j.job_id == "flex" else 0) for j in jobs}
        for rate, expected in [(6, "dane"), (18, "corona")]:
            with self.subTest(rate=rate), TemporaryDirectory() as tmp:
                jobs[1] = replace(jobs[1], bid={"dane": 3.30, "corona": rate})
                sites = [
                    Site(p)
                    for p in federation(
                        tmp, share=0.1, names=["corona", "dane"]
                    ).values()
                ]
                rows = run(
                    jobs,
                    sites,
                    until_s=30,
                    choose=partial(place, objective="utility", decay=decay),
                )
                self.assertEqual(
                    [r.platform for r in rows], ["corona", expected, "corona", "corona"]
                )

    def test_large_window_keeps_all_compatible_jobs(self):
        jobs = [Job(str(i), 1, 1, 10, {"corona": 3, "dane": 3}) for i in range(50)]
        with TemporaryDirectory() as tmp:
            sites = [
                Site(p)
                for p in federation(tmp, share=0.1, names=["corona", "dane"]).values()
            ]
            choose = partial(
                place, objective="turnaround", decay={j.job_id: 0 for j in jobs}
            )
            rows = run(jobs, sites, prefix=50, until_s=30, choose=choose)
        self.assertTrue(all(r.admitted_s == 30 for r in rows))
        self.assertEqual({r.platform for r in rows}, {"corona", "dane"})
