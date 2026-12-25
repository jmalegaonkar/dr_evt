"""Check platform-relative runtime, normalized completion value, and unilateral replay."""

from math import exp
from unittest import TestCase

from ..jobs import Job
from ..job_type_priors import ResourceDemand
from ..platforms import CoreHourTariff, Corona, Dane, Matrix, execution_seconds
from ..studies.shared_range_comparison import Preferences, compare


class SharedRangeComparisonTest(TestCase):
    def test_speed_ratios_round_exact_integral_seconds_once(self):
        matrix = Matrix(".")
        # Corona CPU work at 2.574x speed on Matrix is exactly 500 seconds.
        job = Job("cpu", 0, 1, 2574, {}, {"cpu"}, runtime_s=1287)
        self.assertEqual((matrix.run_time(job), execution_seconds(job, matrix)), (1000, 500))
        gpu = Job("gpu", 0, 1, 7390, {}, {"gpu"}, runtime_s=3695)
        self.assertEqual((matrix.run_time(gpu), execution_seconds(gpu, matrix)), (2000, 1000))

    def test_exponential_uses_reference_work_and_total_elapsed_seconds(self):
        pref = Preferences(ResourceDemand(2, 10800), 64, 7200, {"corona": 0.05})
        self.assertAlmostEqual(pref.gross("corona", 10800), 19.2)
        self.assertAlmostEqual(pref.gross("corona", 18000), 19.2 / exp(1))
        self.assertAlmostEqual(pref.gross("corona", 3600), 19.2 * exp(1))

    def test_changed_queue_regret_uses_the_original_value_and_new_finish(self):
        sites = {
            "corona": Corona(".", share=1/121, execution_tariff=CoreHourTariff(0.1, 48)),
            "dane": Dane(".", share=1/1544, execution_tariff=CoreHourTariff(0.1, 112)),
        }
        jobs = [
            Job("a", 0, 1, 3600, {"corona": 1.0, "dane": 0.2}, {"cpu"}, runtime_s=3600),
            Job("b", 0, 1, 3600, {"corona": 0.8}, {"gpu"}, runtime_s=3600),
        ]
        saved = [dict(job_id=j.job_id, platform="corona", matching_pass=str(i+1),
                      admitted_s="0", finish_s=str(3600*(i+1))) for i, j in enumerate(jobs)]
        prefs = {j.job_id: Preferences(ResourceDemand(1, 3600), 48, 3600, j.bid) for j in jobs}
        a, b = compare(jobs, saved, prefs, sites, sample_size=2)
        self.assertEqual(a["menu_best_report"], "corona")
        self.assertEqual(a["menu_best_finish_s"], 7200)
        self.assertAlmostEqual(a["menu_regret_credits"], 48/exp(1) - 4.8)
        self.assertAlmostEqual(b["same_destination_and_finish_saving"], 48 * 0.7)
        self.assertAlmostEqual(b["auction_utility_own_bid"], 48 * 0.8 * (1/exp(1) - 1))
        self.assertLessEqual(a["menu_regret_credits"], a["auction_regret_upper_bound"])

    def test_rejected_job_can_offer_the_floor_and_keep_its_original_value(self):
        sites = {"corona": Corona(".", execution_tariff=CoreHourTariff(0.1, 48))}
        job = Job("rejected", 0, 1, 3600, {}, {"cpu"}, runtime_s=3600)
        saved = [dict(job_id=job.job_id, platform="")]
        prefs = {job.job_id: Preferences(ResourceDemand(1, 3600), 112, 3600, {"corona": 0.09})}
        row, = compare([job], saved, prefs, sites, sample_size=1)
        self.assertFalse(row["completed"])
        self.assertEqual(row["menu_best_report"], "corona")
        self.assertAlmostEqual(row["menu_regret_credits"], 0.09 * 112 - 0.1 * 48)
