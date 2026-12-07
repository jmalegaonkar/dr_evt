"""Fixed-stage Clarke pivot prices, queue handoff and compulsory service."""

from functools import partial
from math import log
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from federated_market_new.bids import Decision
from federated_market_new.completion import CompletionAuction
from federated_market_new.jobs import Job
from federated_market_new.market import Site, run
from federated_market_new.platforms import Platform


class A(Platform):
    name = "a"
    hardware = frozenset({"cpu", "only-a"})
    total_nodes = 1
    speed = {"cpu": 1}
    price_per_node_hour = 2


class B(A):
    name = "b"
    hardware = frozenset({"cpu", "only-b"})
    speed = {"cpu": 0.5}
    price_per_node_hour = 1


def job(key, hardware="cpu", duration=3600):
    return Job(key, 0, 1, duration, {}, {hardware}, user=key)


class StageVCGTest(TestCase):
    def test_others_rematch_without_new_forecasts(self):
        jobs = [job("local", "only-a"), job("flex"), job("backup", "only-b")]
        auction = CompletionAuction(
            {"local": 11, "flex": 24, "backup": 4},
            {"local": 0, "flex": log(2), "backup": 0},
        )
        with TemporaryDirectory() as tmp:
            a, b = Site(A(tmp)), Site(B(tmp))
            with (
                patch.object(a, "quote_starts", wraps=a.quote_starts) as qa,
                patch.object(b, "quote_starts", wraps=b.quote_starts) as qb,
            ):
                match = auction.match(jobs, [a, b], 0, stage_vcg=True)
                self.assertEqual((qa.call_count, qb.call_count), (2, 2))
            self.assertEqual(
                match, [Decision("local", "a", 10), Decision("flex", "b", 4)]
            )

    def test_single_site_second_price_then_refreshed_passes_bill_each_job_once(self):
        jobs = [job(key) for key in ("low", "high", "mid")]
        auction = CompletionAuction(
            {"low": 3, "high": 9, "mid": 6}, dict.fromkeys(("low", "high", "mid"), 0)
        )
        with TemporaryDirectory() as tmp:
            rows = run(
                jobs,
                [Site(A(tmp))],
                until_s=0,
                dispatch="window-matching",
                choose=partial(auction.match, stage_vcg=True),
            )
        self.assertEqual([r.charge for r in rows], [2, 6, 3])
        self.assertEqual([r.admitted_s for r in rows], [0, 0, 0])
        self.assertEqual([r.start_s for r in rows], [7200, 0, 3600])

    def test_ties_incompatible_edges_and_optional_deferral(self):
        jobs = [job("x"), job("y"), job("gpu", "gpu"), job("cheap")]
        auction = CompletionAuction(
            {"x": 5, "y": 5, "gpu": 99, "cheap": 1},
            {j.user: 0 for j in jobs},
        )
        with TemporaryDirectory() as tmp:
            site = Site(A(tmp))
            match = auction.match(jobs, [site], 0, stage_vcg=True)
            (winner,) = auction.match(jobs, [site], 0)
            self.assertIn(winner, ("x", "y"))
            self.assertEqual(match, [Decision(winner, "a", 5)])
            empty = auction.match(jobs[2:], [site], 0, stage_vcg=True)
            self.assertEqual(empty, [])

    def test_next_pass_prices_use_the_updated_native_queue(self):
        jobs = [job(key) for key in ("high", "mid", "low")]
        auction = CompletionAuction(
            {"high": 24, "mid": 16, "low": 8}, {j.user: log(2) for j in jobs}
        )
        with TemporaryDirectory() as tmp:
            rows = run(
                jobs,
                [Site(A(tmp))],
                until_s=0,
                dispatch="window-matching",
                choose=partial(auction.match, stage_vcg=True, include_tariff=False),
            )
        self.assertEqual([r.charge for r in rows], [8, 2, 0])

    def test_guaranteed_outside_option_can_generate_a_transfer_to_winner(self):
        jobs = [job("short"), job("long", duration=7200)]
        auction = CompletionAuction({"short": 1, "long": 0}, {"short": 0, "long": 0})
        with TemporaryDirectory() as tmp:
            rows = run(
                jobs,
                [Site(A(tmp))],
                until_s=0,
                dispatch="window-matching",
                choose=partial(auction.match, stage_vcg=True, guaranteed=True),
            )
        # Without short the centre must take long, whose net score is -4.
        # With no one else left to serve, long then pays its four-credit tariff.
        self.assertEqual([r.charge for r in rows], [-2, 4])

    def test_shading_can_save_money_with_identical_native_start(self):
        class TwoNodes(A):
            total_nodes = 2
            price_per_node_hour = 1

        jobs = [job("patient"), job("other")]
        for report, cost, bill in (
            (10, True, 9),
            (2, True, 1),
            (10, False, 9),
            (2, False, 0),
        ):
            with (
                self.subTest(report=report, include_tariff=cost),
                TemporaryDirectory() as tmp,
            ):
                auction = CompletionAuction(
                    {"patient": report, "other": 9}, {"patient": 0, "other": 0}
                )
                rows = run(
                    jobs,
                    [Site(TwoNodes(tmp))],
                    until_s=0,
                    dispatch="window-matching",
                    choose=partial(auction.match, stage_vcg=True, include_tariff=cost),
                )
                self.assertEqual([r.start_s for r in rows], [0, 0])
                self.assertEqual([r.finish_s for r in rows], [3600, 3600])
                self.assertEqual(rows[0].charge, bill)

    def test_gross_value_convention_can_change_both_placement_and_payment(self):
        jobs = [job("solo"), job("rival", "only-a")]
        auction = CompletionAuction(
            {"solo": 24, "rival": 5}, {"solo": log(2), "rival": 0}
        )
        with TemporaryDirectory() as tmp:
            a, b = Site(A(tmp)), Site(B(tmp))
            a.profile.price_per_node_hour = 9
            gross = auction.match(jobs, [a, b], 0, stage_vcg=True, include_tariff=False)
            net = auction.match(jobs, [a, b], 0, stage_vcg=True)
            self.assertEqual(gross, [Decision("solo", "a", 5)])
            self.assertEqual(net, [Decision("solo", "b", 2)])
            uncontested = auction.match(
                jobs[:1], [a, b], 0, stage_vcg=True, include_tariff=False
            )
            self.assertEqual(uncontested, [Decision("solo", "a", 0)])
