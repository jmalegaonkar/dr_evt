"""Check reported net utility, same-tick retries, and settlement under forecast matching."""

from unittest import TestCase

from ..jobs import Job
from ..job_type_priors import ResourceDemand
from ..platforms import CoreHourTariff, Platform
from ..studies.forecast_utility_matching import Quote, replay
from ..studies.shared_range_comparison import Preferences


class OneNode(Platform):
    total_nodes = 1
    hardware = {"cpu"}
    speed = {"cpu": 1}


class A(OneNode):
    name = "a"


class B(OneNode):
    name = "b"


class ForecastUtilityMatchingTest(TestCase):
    def test_score_uses_delayed_value_and_actual_own_bid_bill(self):
        quote = Quote(turnaround_s=7200, discounted_reference_hours=40,
                      cores=64, runtime_s=3600)
        self.assertAlmostEqual(quote.bill(0.2), 12.8)
        self.assertAlmostEqual(quote.score(0.2, "utility"), -4.8)
        self.assertGreater(quote.score(0.1, "utility"), quote.score(0.2, "utility"))
        self.assertEqual(quote.score(0.2, "time"), -7200)

    def test_losing_best_site_can_retry_without_waiting_for_another_window(self):
        profiles = {p.name: p(".", execution_tariff=CoreHourTariff(0.05, 1)) for p in (A, B)}
        jobs = [Job(k, 1, 1, 3600, {"a": 1.0, "b": 0.1}, runtime_s=3600)
                for k in ("first", "second")]
        # Ranking must only see the submitted rates. These different private rates
        # are used to evaluate the realized completion utility.
        prefs = {j.job_id: Preferences(ResourceDemand(1, 3600), 5, 86400,
                                       {"a": 0.01, "b": 10.0}) for j in jobs}
        all_sites = replay(jobs, prefs, profiles, "utility", False)
        best_sites = replay(jobs, prefs, profiles, "utility", True)
        self.assertEqual([r["platform"] for r in all_sites], ["a", "b"])
        self.assertEqual([r["platform"] for r in best_sites], ["a", "a"])
        self.assertEqual([r["admitted_s"] for r in best_sites], [30, 30])
        self.assertEqual([r["payment"] for r in best_sites], [1.0, 1.0])
        self.assertGreater(all_sites[1]["utility"], best_sites[1]["utility"])
