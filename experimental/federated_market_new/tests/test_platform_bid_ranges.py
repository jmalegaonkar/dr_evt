"""Paired bid draws, conflict resolution and first-price settlement."""

from math import log
from unittest import TestCase
from unittest.mock import patch

from ..job_type_priors.distributions import platform_value_ranges, sample_platform_value
from ..jobs import Job
from ..matching import greedy_bid_matching
from ..platforms import Corona, CoreHourTariff, Dane
from ..studies.platform_bid_ranges import replay


class PlatformBidRangesTest(TestCase):
    def test_same_pair_keeps_its_percentile_under_either_support(self):
        costs = {"dane": 0.0057, "tioga": 0.1203}
        shared = platform_value_ranges(costs, shared=True)
        own = platform_value_ranges(costs, shared=False)
        self.assertEqual(shared["dane"], shared["tioga"])
        for actual, expected in zip(shared["dane"], (0.00285, 1.203), strict=True):
            self.assertAlmostEqual(actual, expected)
        for k, cost in costs.items():
            self.assertEqual(own[k], (0.5 * cost, 10 * cost))
            percentiles = []
            for lo, hi in (shared[k], own[k]):
                rate = sample_platform_value("corona/123", k, (lo, hi), seed=9)
                percentiles.append(log(rate / lo) / log(hi / lo))
            self.assertAlmostEqual(*percentiles)
        dane, tioga = (
            sample_platform_value("corona/123", k, shared[k], seed=9) for k in costs
        )
        self.assertNotEqual(dane, tioga)

    def test_greedy_keeps_highest_edge_then_fills_the_other_site(self):
        # The first job leads on both sites. The global sum optimum would put
        # it on the second site and the second job on the first.
        self.assertEqual(greedy_bid_matching([[10, 9], [8, 1]]), [(0, 0), (1, 1)])
        self.assertEqual(greedy_bid_matching([[5, 5], [5, None]]), [(0, 0)])

    def test_floor_rejections_and_repeated_passes_use_one_fifo_prefix(self):
        profiles = {
            "corona": Corona(".", execution_tariff=CoreHourTariff(0.1, 48)),
            "dane": Dane(".", execution_tariff=CoreHourTariff(0.05, 112)),
        }
        # GPU jobs can only enter Corona; the oldest job bids below its floor.
        rates = {"reject": 0.09, "first": 0.4, "second": 0.2, "later": 0.1}
        jobs = [Job(k, 0, 2, 4000, {}, {"gpu"}, runtime_s=3600) for k in rates]
        with patch(
            f"{replay.__module__}.sample_platform_value",
            side_effect=lambda job_id, *args, **kwargs: rates[job_id],
        ):
            rejected, first, second, later = replay(
                jobs, profiles, shared=True, seed=0, prefix=3
            )
        self.assertEqual(rejected["status"], "below_all_floors")
        self.assertEqual(rejected["bid_per_core_hour_corona"], 0.09)
        self.assertIsNone(rejected["bid_per_core_hour_dane"])
        self.assertEqual(rejected["payment_credits"], 0.0)
        self.assertEqual((first["admitted_s"], first["matching_pass"]), (0, 1))
        self.assertEqual((second["admitted_s"], second["matching_pass"]), (0, 2))
        self.assertEqual((later["admitted_s"], later["matching_pass"]), (30, 1))
        self.assertAlmostEqual(first["payment_credits"], 0.4 * 2 * 48)
        self.assertAlmostEqual(later["payment_credits"], later["platform_cost_credits"])
