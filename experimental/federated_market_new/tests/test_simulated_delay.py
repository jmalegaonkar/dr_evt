"""The simulated price of delay to later arrivals."""

from math import isclose
from random import Random
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from federated_market_new.delay_price import DelayCost, LaterArrivals
from federated_market_new.group_vcg import GroupVcg
from federated_market_new.platforms import execution_seconds
from federated_market_new.queues.snapshot import KnownDurationSite
from federated_market_new.simulated_delay import (
    PostedDelayPrice,
    SimulatedArrivals,
    _Forecast,
    _Machine,
)

from .test_delay_price import HOUR, Machine, job

DAY = 12 * HOUR


def random_jobs(rng, tag, count, nodes=8):
    return [
        job(
            f"{tag}{i}",
            rng.randint(1, nodes),
            limit := rng.randint(1, 4 * HOUR),
            submit=rng.randrange(DAY),
            runtime=rng.randint(1, limit),
        )
        for i in range(count)
    ]


def as_day(jobs):
    return sorted(((j, j.submit_s) for j in jobs), key=lambda entry: entry[1])


class SimulatedDelayTest(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def site(self, nodes=4, background=(), name="m", price=1, speed=1):
        return KnownDurationSite(Machine(self.tmp.name, name, nodes, price, speed), background)

    def price(self, site, new, days, now=0, until_s=DAY, **options):
        later = SimulatedArrivals({site.profile.name: days}, until_s=until_s, **options)
        starts, pending = site.quote_with_pending(now, [new])
        return later.node_hours(site, [new], starts, pending, now)

    def test_a_job_on_an_idle_machine_pays_for_the_wide_job_it_blocks(self):
        site = self.site()
        site.advance_to(0)
        new = job("new", 2, 2 * HOUR)
        wide = [(job("wide", 4, HOUR), HOUR)]
        # The 4-node job arrives at hour 1 and must wait until hour 2.
        self.assertEqual(self.price(site, new, [wide]), 4)
        self.assertEqual(self.price(site, new, [wide, []]), 2)
        self.assertEqual(self.price(site, new, [wide], until_s=HOUR // 2), 0)
        self.assertEqual(self.price(site, new, []), 0)
        self.assertEqual(LaterArrivals().node_hours(site, [new], [0], [], 0), 0)

    def test_running_jobs_end_when_past_jobs_suggest(self):
        site = self.site(background=[job("run", 4, 10 * HOUR, runtime=HOUR)])
        site.advance_to(0)
        machine = _Machine(site, [[(job("old", 1, 100, runtime=30), 0)]], False)
        running = site.admissions[0][0]
        self.assertEqual(machine._time_left(site, running, 0, 10 * HOUR, 0), 3 * HOUR)
        # A job already past every past share is planned to its limit.
        self.assertEqual(machine._time_left(site, running, 4 * HOUR, 6 * HOUR, 0), 6 * HOUR)
        machine.foresight = True
        self.assertEqual(machine._time_left(site, running, 0, 10 * HOUR, 0), HOUR)

    def test_skipped_simulations_never_change_the_price(self):
        rng, skipped, charged = Random(4), 0, 0
        for trial in range(60):
            now = rng.randrange(DAY // 2)
            site = self.site(8, sorted(random_jobs(rng, "b", 6), key=lambda j: j.submit_s))
            site.advance_to(now)
            days = [as_day(random_jobs(rng, f"d{d}-", rng.randint(0, 8))) for d in range(2)]
            new = job("new", rng.randint(1, 4), rng.randint(1, 3 * HOUR), submit=now)
            fast = self.price(site, new, days, now)
            with (
                patch.object(_Machine, "stays_quiet", lambda *_: False),
                patch.object(_Forecast, "has_room", lambda *_: False),
            ):
                self.assertEqual(self.price(site, new, days, now), fast, trial)
            skipped += fast == 0
            charged += fast > 0
        self.assertGreater(min(skipped, charged), 5)

    def test_foresight_on_the_real_future_is_the_delay_caused(self):
        rng, charged = Random(9), 0
        for _ in range(30):
            now = rng.randrange(DAY // 2)
            jobs = sorted(random_jobs(rng, "b", 14), key=lambda j: j.submit_s)
            new = job("new", rng.randint(1, 4), rng.randint(1, 3 * HOUR), submit=now)
            past = [j for j in jobs if j.submit_s <= now]
            future = [j for j in jobs if j.submit_s > now]

            def starts(extra):
                site = self.site(8, past)
                site.advance_to(now)
                site.admit(now, extra)
                for j in future:
                    site.advance_to(j.submit_s)
                    site.admit(j.submit_s, [j])
                return {r.job_id: r.start_s for r in site.outcomes(DAY)}

            with_new, without = starts([new]), starts([])
            caused = sum(j.num_nodes * (with_new[j.job_id] - without[j.job_id]) for j in future)
            site = self.site(8, past)
            site.advance_to(now)
            with patch("federated_market_new.simulated_delay.HORIZONS_S", (DAY,)):
                price = self.price(site, new, [as_day(future)], now, foresight=True)
            self.assertTrue(isclose(price, max(caused, 0) / HOUR))
            charged += caused > 0
        self.assertGreater(charged, 5)

    def test_posted_price_is_group_vcg_for_one_job(self):
        rng, sent = Random(2), set()
        for _ in range(40):
            now = rng.randrange(DAY // 2)
            sites = [
                self.site(8, sorted(random_jobs(rng, n, 8), key=lambda j: j.submit_s), n, p, v)
                for n, p, v in (("a", 1.0, 2), ("b", 0.4, 1), ("c", 0.4, 1))
            ]
            for site in sites:
                site.advance_to(now)
            days = {n: [as_day(random_jobs(rng, f"{n}{d}-", 8)) for d in range(2)] for n in "abc"}
            new = job("new", rng.randint(1, 8), rng.randint(1, 3 * HOUR), submit=now)
            auction = DelayCost({"new": rng.uniform(0, 2)})
            later = SimulatedArrivals(days, until_s=DAY)
            vcg = GroupVcg(auction, delay_price=0.5, later=later, clamp_delay=True)
            slow = vcg.clear([new], sites, now)
            fast = PostedDelayPrice(auction, delay_price=0.5, later=later).clear([new], sites, now)
            (a,), (b,) = slow.decisions, fast.decisions
            self.assertEqual((a.platform, slow.finish, slow.delay), (b.platform, fast.finish, fast.delay))
            self.assertTrue(isclose(a.charge, b.charge))
            sent.add(a.platform)
        self.assertEqual(sent, {"a", "b", "c"})

    def test_no_report_beats_the_truth(self):
        fast = self.site(4, name="fast", price=1, speed=2)
        slow = self.site(4, name="slow", price=0.1, speed=0.5)
        for site in (fast, slow):
            site.advance_to(0)
        new = job("new", 2, 2 * HOUR)
        days = {"fast": [[(job("wide", 4, 2 * HOUR), HOUR // 2)]]}

        def outcome(report):
            later = SimulatedArrivals(days, until_s=DAY)
            mechanism = PostedDelayPrice(DelayCost({"new": report}), delay_price=0.5, later=later)
            result = mechanism.clear([new], [fast, slow], 0)
            return result.decisions[0], result.finish["new"]

        reports = [0, 0.1, 0.3, 0.5, 1, 2, 5]
        menu = {r: outcome(r) for r in reports}
        self.assertEqual({d.platform for d, _ in menu.values()}, {"fast", "slow"})
        for decision, _ in menu.values():
            profile = {"fast": fast, "slow": slow}[decision.platform].profile
            self.assertGreaterEqual(decision.charge, profile.cost(new))
            self.assertEqual(execution_seconds(new, profile) * profile.speed["cpu"], 2 * HOUR)
        for truth in reports:
            cost = {r: d.charge + truth * 2 * f / HOUR for r, (d, f) in menu.items()}
            self.assertLessEqual(cost[truth], min(cost.values()) + 1e-9)
