"""Check the reduction from bid vectors to single-site tie thresholds."""

from itertools import product
from math import inf, nextafter
from tempfile import TemporaryDirectory
from unittest import TestCase

from ..jobs import Job
from ..job_type_priors import ResourceDemand
from ..platforms import CoreHourTariff, Corona
from ..queues.native import Outcome
from ..studies.shared_range_best_response import ReportOutcome, best_response, candidate_rates
from ..studies.shared_range_comparison import Preferences
from ..studies.shared_range_regret import CounterfactualQueue, queue_orders


class SharedRangeBestResponseTest(TestCase):
    def test_single_winning_edge_and_its_price_region_reproduce_the_entire_window(self):
        # Rows on both sides of the target can tie it on either site.
        bids = [[2, 3], [None, None], [2, 2], [1, 3], [4, 1]]
        target = 1
        grid = [None, 1, 1.5, 2, nextafter(2, inf), 2.75, 3, 3.75, 4, 9]
        for vector in product(grid, repeat=2):
            if vector == (None, None):
                continue
            bids[target] = list(vector)
            all_orders = queue_orders(bids, 2)
            k = next(k for k, order in enumerate(all_orders) if target in order)
            threshold = max(r for r in candidate_rates(bids, target, k, 1) if r <= vector[k])
            singleton = [None, None]
            singleton[k] = threshold
            single_orders = queue_orders(bids[:target] + [singleton] + bids[target+1:], 2)
            self.assertEqual(single_orders, all_orders, vector)

    def test_buying_the_earlier_queue_position_beats_both_truth_and_floor(self):
        p = Corona(".", share=1/121, execution_tariff=CoreHourTariff(0.1, 48))
        for target in (0, 1):
            with self.subTest(target=target), TemporaryDirectory() as temp:
                keys = ["early", "late"]
                bids = [[0.8 if i == target else 0.3] for i in range(2)]
                group = [Job(k, 0, 1, 3600, {"corona": bids[i][0]}, runtime_s=3600)
                         for i, k in enumerate(keys)]
                outcomes = {k: Outcome(k, 0, "corona", 0, finish_s=3600 if i == target else 7200)
                            for i, k in enumerate(keys)}
                passes = {k: 1 if i == target else 2 for i, k in enumerate(keys)}
                queue = CounterfactualQueue(p, {0: group}, outcomes, passes, temp)
                pref = Preferences(ResourceDemand(1, 3600), 48, 3600, {"corona": 0.8})
                floor = ReportOutcome("corona", "corona", 0.1, 7200, 4.8,
                                      pref.gross("corona", 7200) - 4.8)
                best = best_response(group, bids, target, 0, {"corona": p},
                                     {"corona": queue}, pref, floor, outcomes[keys[target]])
                self.assertEqual(best.rate, 0.3 if target == 0 else nextafter(0.3, inf))
                self.assertEqual(best.finish, 3600)
                self.assertAlmostEqual(best.utility, 24.0)
