"""Urgency bids and the price of delay caused to queued and later jobs."""

from math import isclose
from tempfile import TemporaryDirectory
from unittest import TestCase

from federated_market_new.delay_price import DelayCost, LaterArrivals, draw_urgency
from federated_market_new.group_vcg import GroupVcg
from federated_market_new.jobs import Job
from federated_market_new.platforms import Platform
from federated_market_new.queues.snapshot import KnownDurationSite, LimitForecastSite

HOUR = 3600


class Machine(Platform):
    hardware = frozenset({"cpu"})

    def __init__(self, tmp, name, nodes, price, speed):
        self.name, self.total_nodes = name, nodes
        self.price_per_node_hour, self.speed = price, {"cpu": speed}
        super().__init__(tmp)


class FixedQueue:
    """A forecaster with a set start time and set effects on waiting jobs."""

    def __init__(self, profile, start, waiting=(), after=None, admissions=()):
        self.profile, self.start = profile, start
        self.waiting, self.after = list(waiting), after
        self.admissions = list(admissions)

    def quote_with_pending(self, now, jobs):
        waiting = self.after if jobs and self.after is not None else self.waiting
        return [self.start] * len(jobs), list(waiting)


def job(key, nodes, seconds, submit=0, user="u", runtime=None):
    return Job(key, submit, nodes, seconds, {}, runtime_s=runtime, user=user)


class LaterArrivalsTest(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def example(self):
        """The two-machine example of docs/2026-12-24_delay_price.md, at hour 2."""
        now = 2 * HOUR
        a = Machine(self.tmp.name, "a", 100, 0.19, 3.5)
        b = Machine(self.tmp.name, "b", 100, 3.6 / 70, 1)
        head = job("head", 100, HOUR)
        arrived = [(job(f"p{i}", 10, HOUR), now - 600, i) for i in range(4)]
        busy = FixedQueue(a, now + 3 * HOUR, [(head, now + 3 * HOUR)], admissions=arrived)
        idle = FixedQueue(b, now)
        return now, busy, idle, job("j", 10, 7 * HOUR, submit=now)

    def test_worked_example_prices_twelve_node_hours(self):
        now, busy, idle, new = self.example()
        later = LaterArrivals()
        self.assertEqual(later.nodes_per_hour(busy, now), 20)
        # 20 node-hours on 100 nodes, 20 nodes an hour arriving for 3 hours.
        hours = later.node_hours(busy, [new], [now + 3 * HOUR], busy.waiting, now)
        self.assertTrue(isclose(hours, 12))
        self.assertEqual(later.node_hours(idle, [new], [now], [], now), 0)
        capped = LaterArrivals(horizon_s=HOUR)
        hours = capped.node_hours(busy, [new], [now + 3 * HOUR], busy.waiting, now)
        self.assertTrue(isclose(hours, 4))

    def test_worked_example_switches_at_seventy_cents_an_hour(self):
        for per_hour, platform, bill in ((0.69, "b", 3.6), (0.71, "a", 5.0), (50, "a", 5.0)):
            now, busy, idle, new = self.example()
            mechanism = GroupVcg(
                DelayCost({"j": per_hour / new.num_nodes}),
                delay_price=0.1,
                later=LaterArrivals(),
                clamp_delay=True,
            )
            result = mechanism.clear([new], [busy, idle], now)
            (decision,) = result.decisions
            self.assertEqual(decision.platform, platform)
            self.assertTrue(isclose(decision.charge, bill))

    def test_old_arrivals_leave_the_rate(self):
        now, busy, _, _ = self.example()
        later = LaterArrivals()
        self.assertEqual(later.nodes_per_hour(busy, now), 20)
        self.assertEqual(later.nodes_per_hour(busy, now + 2 * HOUR), 0)

    def test_speeding_a_queued_job_up_earns_no_discount(self):
        machine = Machine(self.tmp.name, "a", 10, 1, 1)
        waiting = job("w", 5, HOUR)
        for clamp, bill in ((True, 1.0), (False, -4.0)):
            queue = FixedQueue(machine, 0, [(waiting, 2 * HOUR)], [(waiting, HOUR)])
            mechanism = GroupVcg(
                DelayCost({"j": 1}), delay_price=1.0, clamp_delay=clamp, floor=False
            )
            result = mechanism.clear([job("j", 1, HOUR)], [queue], 0)
            self.assertTrue(isclose(result.decisions[0].charge, bill))

    def test_later_arrivals_need_a_price(self):
        with self.assertRaises(ValueError):
            GroupVcg(DelayCost({}), later=LaterArrivals())


class UrgencyTest(TestCase):
    def setUp(self):
        self.jobs = [job(f"j{i}", 1 + i % 7, 60, user=f"u{i % 5}") for i in range(200)]

    def test_draw_fixes_the_node_weighted_mean(self):
        nodes = sum(j.num_nodes for j in self.jobs)
        for spread in (0, 0.5, 1.5):
            draw = draw_urgency(self.jobs, 3, spread, 0.7)
            mean = sum(j.num_nodes * draw[j.job_id] for j in self.jobs) / nodes
            self.assertTrue(isclose(mean, 0.7))
            self.assertEqual(draw, draw_urgency(self.jobs, 3, spread, 0.7))
        self.assertEqual(set(draw_urgency(self.jobs, 3, 0, 0.7).values()), {0.7})
        self.assertNotEqual(draw, draw_urgency(self.jobs, 4, 1.5, 0.7))

    def test_no_report_beats_the_truth_when_a_job_clears_alone(self):
        with TemporaryDirectory() as tmp:
            busy = KnownDurationSite(
                Machine(tmp, "busy", 4, 1, 2),
                [job("r", 4, 4 * HOUR), job("q", 2, 2 * HOUR)],
            )
            slow = KnownDurationSite(Machine(tmp, "slow", 4, 0.1, 0.5))
            for site in (busy, slow):
                site.advance_to(0)
            new = job("j", 2, 2 * HOUR)

            def outcome(report):
                mechanism = GroupVcg(
                    DelayCost({"j": report}),
                    delay_price=0.4,
                    later=LaterArrivals(),
                    clamp_delay=True,
                )
                result = mechanism.clear([new], [busy, slow], 0)
                return result.decisions[0], result.finish["j"]

            reports = [0, 0.1, 0.3, 0.5, 1, 2, 5, 20]
            menu = {r: outcome(r) for r in reports}
            self.assertEqual({d.platform for d, _ in menu.values()}, {"busy", "slow"})
            for truth in reports:
                cost = {
                    r: d.charge + truth * new.num_nodes * finish / HOUR
                    for r, (d, finish) in menu.items()
                }
                self.assertLessEqual(cost[truth], min(cost.values()) + 1e-9)


class LimitForecastTest(TestCase):
    def test_limit_forecast_ignores_hidden_runtimes(self):
        background = [job("r", 4, 1000), job("q", 4, 1000, runtime=100)]
        probe = job("p", 4, 50)
        starts = {}
        for kind in (KnownDurationSite, LimitForecastSite):
            with TemporaryDirectory() as tmp:
                site = kind(Machine(tmp, "m", 4, 1, 1), background)
                site.advance_to(0)
                starts[kind] = site.quote_starts(0, [probe])
                site.admit(0, [probe])
                actual = {row.job_id: row.start_s for row in site.outcomes(0)}
                self.assertEqual(actual["p"], 1100)
        self.assertEqual(starts[KnownDurationSite], [1100])
        self.assertEqual(starts[LimitForecastSite], [2000])
