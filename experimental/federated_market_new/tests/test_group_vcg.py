"""Exact group VCG over destinations and entry orders."""

from dataclasses import replace
from itertools import product
from math import exp, isclose, log
from tempfile import TemporaryDirectory
from unittest import TestCase

from federated_market_new.bids import Decision, job_value
from federated_market_new.completion import CompletionAuction
from federated_market_new.group_vcg import GroupVcg
from federated_market_new.jobs import Job
from federated_market_new.market import Site, run
from federated_market_new.platforms import Platform
from federated_market_new.queues.snapshot import KnownDurationSite
from federated_market_new.studies.rate_window_vcg import (
    DECAY,
    PATIENT,
    URGENT,
    sites_at_clearing,
)


class Six(Platform):
    name = "six"
    total_nodes = 6
    price_per_node_hour = 0
    hardware = frozenset({"cpu"})
    speed = {"cpu": 1}


def rigid(key, nodes, seconds, submit=0):
    return Job(key, submit, nodes, seconds, {}, runtime_s=seconds, user=key)


class Curves:
    """A valuation with one public curve per job over elapsed seconds."""

    def __init__(self, curves):
        self.curves = curves

    def accepts(self, job, profile):
        return profile.fits(job)

    def value_on_site(self, job, profile, elapsed_s):
        return self.curves[job.job_id](elapsed_s)


class PilotAuction(CompletionAuction):
    """Per-site rates with a decay per job, as in the two-job pilot."""

    def __init__(self, decay):
        super().__init__({}, {}, record_pivots=True)
        self.decay = decay

    def accepts(self, job, profile):
        return profile.fits(job) and job.price(profile.name) is not None

    def value_on_site(self, job, profile, elapsed_s):
        return job_value(job, profile) * exp(-self.decay[job.job_id] * elapsed_s / 3600)


def counterexample_site(tmp):
    site = Site(Six(tmp))
    site.admit(0, [rigid("r1", 3, 1000), rigid("r2", 1, 5000)])
    return site


COUNTEREXAMPLE = [rigid("x", 6, 100), rigid("y", 4, 100), rigid("z", 2, 4000)]
COUNTEREXAMPLE_VALUES = Curves(
    {
        "x": lambda t: 20.0,
        "y": lambda t: 5.0,
        "z": lambda t: 10.0 if t <= 4500 else 0.0,
    }
)


class GroupVcgTest(TestCase):
    def test_easy_anomaly_pays_the_head_under_fifo_entry(self):
        with TemporaryDirectory() as tmp:
            mechanism = GroupVcg(
                COUNTEREXAMPLE_VALUES, orders="fifo", guaranteed=False, floor=False
            )
            result = mechanism.clear(COUNTEREXAMPLE, [counterexample_site(tmp)], 0)
        # Without X, Z alone (10) beats Y then Z (5); with X the others earn 15.
        self.assertEqual(
            result.decisions,
            [Decision("x", "six", -5.0), Decision("y", "six", 0.0), Decision("z", "six", 0.0)],
        )
        self.assertEqual(result.finish, {"x": 5100, "y": 4100, "z": 4000})
        self.assertEqual(mechanism.stats["negative_externality"], 1)

    def test_floor_raises_a_negative_bill_to_the_cost(self):
        with TemporaryDirectory() as tmp:
            mechanism = GroupVcg(COUNTEREXAMPLE_VALUES, orders="fifo", guaranteed=False)
            result = mechanism.clear(COUNTEREXAMPLE, [counterexample_site(tmp)], 0)
        self.assertEqual(result.floored, ("x",))
        self.assertEqual(result.externality["x"], -5.0)
        self.assertEqual(result.decisions[0], Decision("x", "six", 0.0))
        self.assertEqual(mechanism.stats["floored"], 1)

    def test_free_entry_order_recovers_the_others_outcome(self):
        with TemporaryDirectory() as tmp:
            mechanism = GroupVcg(COUNTEREXAMPLE_VALUES, guaranteed=False)
            result = mechanism.clear(COUNTEREXAMPLE, [counterexample_site(tmp)], 0)
        # Z then Y without X gives both the finishes they had with X.
        self.assertEqual(result.externality, {"x": 0.0, "y": 0.0, "z": 0.0})
        self.assertEqual(result.floored, ())
        self.assertEqual(mechanism.stats["negative_externality"], 0)

    def test_free_entry_order_fails_behind_queued_work(self):
        # R runs on 1 node until 1000 s. Q1 starts on another; Q2 (all 6 nodes)
        # waits at the head with its reservation at 4000 s, so the group only
        # backfills. A fills 4 nodes until 1000 s, which keeps C from
        # backfilling at 0 and lets B start at 1000 s. Without A, C backfills at
        # 0 in either order and B waits until 2000 s.
        with TemporaryDirectory() as tmp:
            site = Site(Six(tmp))
            site.admit(0, [rigid("r", 1, 1000), rigid("q1", 1, 4000), rigid("q2", 6, 50)])
            values = Curves(
                {
                    "a": lambda t: 20.0,
                    "b": lambda t: 10.0 if t <= 2000 else 0.0,
                    "c": lambda t: 1.0,
                }
            )
            group = [rigid("a", 4, 1000), rigid("b", 5, 1000), rigid("c", 2, 2000)]
            result = GroupVcg(values, guaranteed=False, floor=False).clear(
                group, [site], 0
            )
        self.assertEqual(result.finish, {"a": 1000, "b": 2000, "c": 6050})
        # Best without A admits B alone (10); with A the others earn 11.
        self.assertEqual(result.externality, {"a": -1.0, "b": 0.0, "c": 0.0})

    def test_fifo_entry_reproduces_completion_joint(self):
        spare = Job("spare", 0, 1, 1800, {"A": 5, "B": 6}, user="spare")
        batch = [PATIENT, URGENT, spare]
        decay = {**DECAY, "spare": log(2)}
        for guaranteed in (True, False):
            with self.subTest(guaranteed=guaranteed), TemporaryDirectory() as tmp:
                sites = sites_at_clearing(tmp)
                auction = PilotAuction(decay)
                expected = auction.joint(batch, sites, 0, guaranteed=guaranteed)
                result = GroupVcg(
                    auction, orders="fifo", guaranteed=guaranteed, floor=False
                ).clear(batch, sites, 0)
                self.assertEqual(
                    {d.job_id: d.platform for d in result.decisions},
                    {key: site.profile.name for key, site in expected.items()},
                )
                self.assertEqual(result.externality, auction.premiums)

    def test_pilot_bills_match_the_hand_enumerated_window(self):
        rows = {}
        for orders in ("fifo", "free"):
            with TemporaryDirectory() as tmp:
                sites = sites_at_clearing(tmp)
                mechanism = GroupVcg(PilotAuction(DECAY), orders=orders)
                rows[orders] = run(
                    [PATIENT, URGENT],
                    sites,
                    until_s=0,
                    dispatch="window-joint",
                    choose=mechanism,
                )
        summary = {
            orders: [(r.platform, r.finish_s, round(r.charge, 9)) for r in result]
            for orders, result in rows.items()
        }
        # docs/2026-12-16_vcg_vs_greedy.md, last two rows of the pilot table.
        self.assertEqual(summary["fifo"], [("B", 7200, 1.0), ("A", 3600, 7.0)])
        self.assertEqual(summary["free"], [("A", 7200, 1.0), ("A", 3600, 1.0)])

    def test_no_profitable_unilateral_report_in_the_pilot(self):
        truth = {PATIENT.job_id: PATIENT, URGENT.job_id: URGENT}

        def utility(name, reports, decay, orders):
            with TemporaryDirectory() as tmp:
                sites = sites_at_clearing(tmp)
                result = GroupVcg(PilotAuction(decay), orders=orders).clear(
                    [reports["patient"], reports["urgent"]], sites, 0
                )
                profiles = {s.profile.name: s.profile for s in sites}
            decision = next(d for d in result.decisions if d.job_id == name)
            true_value = job_value(truth[name], profiles[decision.platform]) * exp(
                -DECAY[name] * result.finish[name] / 3600
            )
            return true_value - decision.charge

        for orders in ("fifo", "free"):
            for job in (PATIENT, URGENT):
                name = job.job_id
                honest = utility(name, truth, DECAY, orders)
                for factors in product((0.5, 1, 2), repeat=len(job.bid)):
                    rates = {
                        k: v * f
                        for (k, v), f in zip(job.bid.items(), factors, strict=True)
                    }
                    for rate in (0, log(2), log(9)):
                        reports = {**truth, name: replace(job, bid=rates)}
                        gain = (
                            utility(name, reports, {**DECAY, name: rate}, orders)
                            - honest
                        )
                        with self.subTest(orders=orders, job=name, rates=rates, decay=rate):
                            self.assertLessEqual(gain, 1e-9)

    def test_delay_price_bills_a_backfill_that_delays_a_queued_job(self):
        # R1 and R2 run; H waits at the head with its reservation at 1000 s.
        # Q waits for R2's node at 100 s. N backfills now on that node, so Q
        # cannot start until H finishes at 1010 s.
        background = [
            rigid("r1", 4, 1000),
            rigid("r2", 1, 100),
            rigid("h", 6, 10),
            rigid("q", 2, 500),
        ]
        newcomer = rigid("n", 1, 900)
        values = Curves({"n": lambda t: 3.0})
        bills = {}
        for price in (0.0, 1.8):
            with TemporaryDirectory() as tmp:
                site = KnownDurationSite(Six(tmp), background)
                site.advance_to(0)
                starts, pending = site.quote_with_pending(0, [newcomer])
                self.assertEqual(starts, site.quote_starts(0, [newcomer]))
                self.assertEqual(
                    {j.job_id: s for j, s in pending}, {"h": 1000, "q": 1010}
                )
                self.assertEqual(
                    {j.job_id: s for j, s in site.quote_with_pending(0, [])[1]},
                    {"h": 1000, "q": 100},
                )
                result = GroupVcg(values, delay_price=price).clear(
                    [newcomer], [site], 0
                )
                bills[price] = result.decisions[0].charge
                site.admit(0, [newcomer])
                actual = {r.job_id: r.start_s for r in site.outcomes(0)}
                self.assertEqual((actual["n"], actual["q"]), (0, 1010))
        self.assertEqual(bills[0.0], 0.0)
        self.assertTrue(isclose(bills[1.8], 1.8 * 2 * 910 / 3600))

    def test_priced_admission_must_name_a_group_job(self):
        with TemporaryDirectory() as tmp:
            sites = [Site(Six(tmp))]
            job = rigid("a", 1, 60)
            with self.assertRaises(ValueError):
                run(
                    [job],
                    sites,
                    until_s=0,
                    dispatch="window-joint",
                    choose=lambda batch, sites, now: [Decision("ghost", "six", 0.0)],
                )
