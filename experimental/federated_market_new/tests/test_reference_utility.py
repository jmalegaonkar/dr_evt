"""Check information hiding and signed utility accounting in the reference study."""

from math import exp
from unittest import TestCase

from federated_market_new.completion import (
    CompletionAuction,
    DECAY_RATES,
    draw_patience,
)
from federated_market_new.jobs import Job
from federated_market_new.platforms import federation
from federated_market_new.replay.recorded import DAY, TRACE_STEMS
from federated_market_new.studies.reference_utility import (
    Observation,
    OneBitAuction,
    contrast,
    observations,
    replay,
)


class ReferenceUtilityTest(TestCase):
    def test_common_bid_scale_keeps_the_true_completion_value(self):
        jobs = [Job("solo", DAY, 1, 60, {}, user="u")]
        base = {"solo": 12}
        schedule = replay(
            jobs, base, {name: [] for name in TRACE_STEMS}, "0.75x", 0, True
        )
        decay = draw_patience(["u"], 0)
        truth = CompletionAuction(base, decay)
        profiles = federation(".", names=TRACE_STEMS, share=0.5)
        (row,) = observations(jobs, schedule, truth, profiles, 0)
        self.assertEqual(base["solo"], 12)
        self.assertEqual(row.gross, 12 * exp(-decay["u"] * row.turnaround / 3600))
        self.assertEqual(row.stage_vcg, row.posted)

    def test_one_bit_uses_only_the_reported_class(self):
        jobs = [Job(str(i), 0, 1, 60, {}, user=str(i)) for i in range(4)]
        auction = OneBitAuction(
            {j.job_id: 8 for j in jobs}, {j.user: r for j, r in zip(jobs, DECAY_RATES)}
        )
        for pair in (jobs[:2], jobs[2:]):
            values = [auction.reported_value(j, 900) for j in pair]
            expected = sum(4 * exp(-auction.user_decay[j.user] / 4) for j in pair)
            self.assertEqual(values, [expected, expected])
            self.assertNotEqual(*(auction.true_value(j, 900) for j in pair))

    def test_repricing_tracks_crossings_and_equal_account_weight(self):
        rows = [
            Observation((0, user), 10, "a", 60, 3, 2, pivot)
            for user, pivot in (("a", 6), ("a", 6), ("b", -2))
        ]
        delta = contrast(
            list(zip(rows, rows)),
            ("individual", "stage_vcg"),
            ("individual", "posted"),
            0,
            "all",
        )
        self.assertEqual(
            (delta["gained"], delta["lost"], delta["became_negative"]), (1, 2, 2)
        )
        self.assertAlmostEqual(delta["utility_delta"], -4 / 3)
        self.assertEqual(delta["equal_account_delta"], 0)
        self.assertEqual(delta["gross_delta"], 0)
        self.assertEqual(delta["switched"], 0)
