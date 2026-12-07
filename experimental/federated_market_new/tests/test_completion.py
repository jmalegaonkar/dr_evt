"""Known completion outcomes for timing-only bids and repeated matching."""

from functools import partial
from math import log
from tempfile import TemporaryDirectory
from unittest import TestCase

from federated_market_new.completion import CompletionAuction
from federated_market_new.jobs import Job
from federated_market_new.market import Site, run
from federated_market_new.platforms import Platform


class Fast(Platform):
    name = "fast"
    hardware = frozenset({"cpu"})
    total_nodes = 1
    speed = {"cpu": 1.0}
    price_per_node_hour = 0.0


class Slow(Fast):
    name = "slow"
    speed = {"cpu": 0.25}


class CompletionTest(TestCase):
    def test_guaranteed_negative_match_places_one_best_pair_then_reuses_site(self):
        jobs = [Job(key, 1, 1, 60, {}, user="u") for key in ("low", "high")]
        auction = CompletionAuction({"low": 0.2, "high": 0.3}, {"u": 0})
        with TemporaryDirectory() as work:
            sites = [Site(p(work)) for p in (Fast, Slow)]
            for site in sites:
                site.profile.price_per_node_hour = 60
            choose = partial(auction.match, guaranteed=True)
            self.assertEqual(choose(jobs, sites, 30), {"high": sites[0]})
            rows = run(
                jobs, sites, until_s=30, dispatch="window-matching", choose=choose
            )
            self.assertEqual([r.platform for r in rows], ["fast", "fast"])
            self.assertEqual([r.admitted_s for r in rows], [30, 30])
            self.assertEqual([r.start_s for r in rows], [90, 30])

    def test_guaranteed_joint_is_complete_in_exact_and_heuristic_windows(self):
        for size, approximate in [(2, 0), (13, 1)]:
            with self.subTest(size=size), TemporaryDirectory() as work:
                jobs = [Job(str(i), 0, 1, 60, {}, user="u") for i in range(size)]
                auction = CompletionAuction({j.job_id: 0 for j in jobs}, {"u": 0})
                sites = [Site(p(work)) for p in (Slow, Fast)]
                for site in sites:
                    site.profile.price_per_node_hour = 60
                rows = run(
                    jobs,
                    sites,
                    until_s=0,
                    choose=partial(auction.joint, guaranteed=True),
                )
                self.assertEqual([r.platform for r in rows], ["fast"] * size)
                self.assertEqual(auction.approximate_clearings, approximate)

    def test_joint_can_leave_slow_site_idle_and_charge_externality(self):
        jobs = [Job(key, 0, 1, 3600, {}, user="u") for key in ("a", "b")]
        for mode, expected in [
            ("window-matching", [3600, 14400]),
            ("window-joint", [3600, 7200]),
            ("arrival", [3600, 7200]),
        ]:
            with self.subTest(mode=mode), TemporaryDirectory() as tmp:
                sites = [Site(Fast(tmp)), Site(Slow(tmp))]
                auction = CompletionAuction(
                    {"a": 8, "b": 8}, {"u": log(2)}, record_pivots=True
                )
                rows = run(
                    jobs,
                    sites,
                    until_s=0,
                    dispatch=mode,
                    choose=(
                        auction.match if mode == "window-matching" else auction.joint
                    ),
                )
                self.assertEqual(sorted(r.finish_s for r in rows), expected)
                if mode == "window-joint":
                    self.assertEqual([r.platform for r in rows], ["fast", "fast"])
                    self.assertAlmostEqual(auction.premiums["a"], 2)
                    self.assertAlmostEqual(auction.premiums["b"], 0)

    def test_multiple_matching_passes_commit_at_the_same_tick(self):
        jobs = [Job(key, 1, 1, 60, {}, user="u") for key in ("low", "high", "mid")]
        auction = CompletionAuction({"low": 1, "high": 3, "mid": 2}, {"u": 0})
        with TemporaryDirectory() as tmp:
            rows = run(
                jobs,
                [Site(Fast(tmp))],
                until_s=30,
                dispatch="window-matching",
                choose=auction.match,
            )
        self.assertEqual([r.admitted_s for r in rows], [30, 30, 30])
        self.assertEqual([r.start_s for r in rows], [150, 30, 90])

    def test_unaffordable_or_incompatible_jobs_do_not_spin_in_a_pass(self):
        jobs = [
            Job("cost", 0, 1, 300, {}, user="u"),
            Job("gpu", 0, 1, 60, {}, {"gpu"}, user="u"),
        ]
        auction = CompletionAuction({"cost": 0.01, "gpu": 10}, {"u": 0})
        with TemporaryDirectory() as tmp:
            site = Fast(tmp)
            site.price_per_node_hour = 3
            rows = run(
                jobs,
                [Site(site)],
                until_s=60,
                dispatch="window-matching",
                choose=auction.match,
            )
        self.assertTrue(all(r.platform is None for r in rows))

    def test_value_decays_during_both_federation_wait_and_execution(self):
        job = Job("j", 1, 1, 60, {}, user="u")
        auction = CompletionAuction({"j": 2.5}, {"u": 60 * log(2)})
        for mode, expected in [("arrival", 1), ("window-joint", None)]:
            with self.subTest(mode=mode), TemporaryDirectory() as tmp:
                profile = Fast(tmp)
                profile.price_per_node_hour = 60  # One credit for a one-minute run.
                rows = run(
                    [job],
                    [Site(profile)],
                    until_s=30,
                    dispatch=mode,
                    choose=auction.joint,
                )
                self.assertEqual(rows[0].admitted_s, expected)

    def test_population_router_cannot_see_user_draw(self):
        job = Job("j", 0, 1, 3600, {}, user="u")
        scores = []
        with TemporaryDirectory() as tmp:
            site = Site(Fast(tmp))
            for rate in (0, log(2)):
                auction = CompletionAuction({"j": 8}, {"u": rate}, individual=False)
                scores.append(auction._net_forecasts([job], site, 0)[0])
        self.assertEqual(scores[0], scores[1])
