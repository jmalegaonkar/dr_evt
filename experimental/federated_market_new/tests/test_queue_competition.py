"""Check unrestricted queue admission, realized timing, prices and unilateral responses."""

from math import log
from unittest import TestCase

from federated_market_new.completion import CompletionAuction
from federated_market_new.early_access import early_auction, priority_class
from federated_market_new.replay.early_finishes import QueuedWindow, TICK
from federated_market_new.studies.queue_competition import (
    Demand,
    fit_price,
    posted_responses,
)


class QueueCompetitionTest(TestCase):
    def test_all_jobs_can_enter_a_busy_site_with_local_jobs_ahead(self):
        window = QueuedWindow(4, 2)
        sites = window.sites()
        for site in sites:
            site.advance_to(TICK)
            self.assertEqual(site.sim.get_available_nodes(), 0)
            self.assertGreater(site.sim.get_active_job_count(), 0)
        execution = window.replay(("A",) * 4)
        self.assertEqual(execution.turnaround_s, (2400, 2400, 4200, 4200))
        self.assertEqual(execution.destinations, ("A",) * 4)
        self.assertEqual(window.early_count, 2)
        self.assertEqual(len(window.outcomes), 6)

    def test_uniform_price_agrees_with_full_queue_route_pivot(self):
        for count in (1, 2, 3):
            window = QueuedWindow(3, count)
            jobs = window.jobs
            base = {j.job_id: v for j, v in zip(jobs, (8, 40, 18))}
            scorer = CompletionAuction(
                base, {j.user: 2 * log(2) for j in jobs}, record_pivots=True
            )
            sites = window.sites()
            for site in sites:
                site.advance_to(TICK)
            placements = scorer.joint(jobs, sites, TICK, guaranteed=True)
            route = tuple(placements[j.job_id].profile.name for j in jobs)
            times = window.replay(route).turnaround_s
            gains = [
                scorer.true_value(j, window.early_s)
                - scorer.true_value(j, window.late_s)
                for j in jobs
            ]
            award = early_auction(gains, window.early_count)
            self.assertEqual(
                award.early, {i for i, t in enumerate(times) if t == min(times)}
            )
            for j, price in zip(jobs, award.premiums):
                self.assertAlmostEqual(scorer.premiums[j.job_id], price)

    def test_price_fit_and_expedited_request_withdrawal(self):
        training = [
            Demand((0, 0), gains) for gains in ((2, 10), (10, 2), (12, 20), (20, 12))
        ]

        def score(p):
            return sum(
                sum(
                    m.gains[i]
                    for i in priority_class([v >= p for v in m.gains], 1, p).early
                )
                for m in training
            )

        fitted = fit_price(training, 1)
        self.assertEqual(score(fitted), max(score(c / 100) for c in range(2002)))
        # First in FIFO can withdraw and still get the same early finish.
        self.assertEqual(posted_responses((True, False), (10, 2), 1, 5), (False, False))
        # The other bidder cannot secure it by paying more than their time saving.
        self.assertEqual(posted_responses((False, True), (2, 10), 1, 5), (False, True))
