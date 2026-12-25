"""Checks for the paper's cutoffs, units and conditional sampling."""

from collections import Counter
from math import exp, sqrt
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from ..matching import match_stage
from .distributions import EmpiricalDemand
from .model import CompletionCurve, JobType, ResourceDemand
from .prior import JobTypePrior, build_population
from .reference_value import ReferenceValueRate


class ReferenceValueRateTest(TestCase):
    def test_sampling_starts_at_lower_bound_and_has_geometric_median(self):
        for quantile, expected in ((0.0, 0.0008), (0.5, sqrt(0.0008 * 1.426))):
            with self.subTest(quantile=quantile), patch.object(
                Random, "random", return_value=quantile
            ):
                rate = ReferenceValueRate.sample_for_job(
                    "corona/42", reference_cores_per_node=64
                )
                self.assertAlmostEqual(rate.per_core_hour, expected)

    def test_draw_follows_the_job_across_replays_and_job_order(self):
        jobs = ("corona/42", "tioga/42")

        def draw(job_id, seed=7):
            return ReferenceValueRate.sample_for_job(
                job_id, seed=seed, reference_cores_per_node=64
            )

        forward = {job_id: draw(job_id) for job_id in jobs}
        backward = {job_id: draw(job_id) for job_id in reversed(jobs)}
        self.assertEqual(forward, backward)
        self.assertNotEqual(forward[jobs[0]], forward[jobs[1]])
        self.assertNotEqual(forward[jobs[0]], draw(jobs[0], seed=8))

    def test_zero_wait_reference_value_uses_reference_node_hours(self):
        rate = ReferenceValueRate(per_core_hour=0.05, reference_cores_per_node=64)
        demand = ResourceDemand(num_nodes=2, reference_runtime_s=3 * 3600)
        self.assertAlmostEqual(rate.a_star, 3.2)
        self.assertAlmostEqual(rate.zero_wait_reference_value(demand), 19.2)


class JobTypePriorTest(TestCase):
    def test_completion_curves_at_the_patience_threshold(self):
        linear, exponential, cutoff = CompletionCurve
        self.assertEqual(linear.retention(50, 100), 0.5)
        self.assertEqual(linear.retention(100, 100), 0.0)
        self.assertAlmostEqual(exponential.retention(100, 100), exp(-1))
        self.assertEqual(cutoff.retention(99, 100), 1.0)
        self.assertEqual(cutoff.retention(100, 100), 0.0)

    def test_market_utility_uses_local_node_hours_and_hardware(self):
        job = JobType(ResourceDemand(4, 3600), True, 8, 3600, CompletionCurve.LINEAR)
        self.assertEqual(job.completion_value(0, has_gpu=False), 0)
        terms = dict(wait_s=900, runtime_s=900, price_per_node_hour=2)
        self.assertEqual(job.utility(has_gpu=True, **terms), 2)
        with self.assertRaises(ValueError):
            job.utility(has_gpu=False, **terms)

    def test_two_jobs_compete_for_the_earlier_finish(self):
        demand = ResourceDemand(num_nodes=1, reference_runtime_s=1800)
        urgent = JobType(demand, False, 10, 3600, CompletionCurve.LINEAR)
        patient = JobType(demand, False, 10, 10 * 3600, CompletionCurve.LINEAR)

        # The two sites finish in 30 minutes and 2 hours. Both are free.
        scores = []
        for job in (urgent, patient):
            early = job.completion_value(1800, has_gpu=False)
            late = job.completion_value(7200, has_gpu=False)
            scores.append([early, late, 0, 0])  # Last two columns allow deferral.

        self.assertEqual(scores, [[5, 0, 0, 0], [9.5, 8, 0, 0]])
        winners = match_stage(scores, site_count=2, guaranteed=False)
        self.assertEqual(winners, [(0, 0), (1, 1)])

    def test_simplified_prior_resamples_whole_trace_observations(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "lc.csv"
            path.write_text(
                "job.id,t_submit,t_run,t_inactive,job.node.count,event.outcome\n"
                "1,0,10,3610,4,COMPLETED\n"
                "2,0,10,1810,10,COMPLETED\n"
                "3,0,-,0,12,CANCELLED\n"
                "4,0,10,10,8,COMPLETED\n"
                "5,0,10,20,8,TIMEOUT\n",
                encoding="utf-8",
            )
            settings = dict(rate_range=(2, 2), patience_range_s=(3600, 3600), seed=17)
            jobs = build_population(path, 20, **settings)
            self.assertEqual(jobs, build_population(path, 20, **settings))
        self.assertEqual(len(jobs), 20)
        self.assertEqual(
            {job.demand for job in jobs},
            {ResourceDemand(4, 3600), ResourceDemand(10, 1800)},
        )
        self.assertEqual({job.requires_gpu for job in jobs}, {False, True})
        self.assertEqual({job.curve for job in jobs}, {CompletionCurve.LINEAR})
        self.assertEqual({job.patience_s for job in jobs}, {3600})
        self.assertEqual({job.baseline_value for job in jobs}, {8, 10})

    def test_directory_balances_files_with_unequal_row_counts(self):
        header = "job.id,t_submit,t_run,t_inactive,job.node.count,event.outcome\n"
        row = "1,0,10,110,4,COMPLETED\n"
        files = {
            "corona_sample.csv": 10,
            "dane_sample_1.csv": 1,
            "dane_sample_2.csv": 2,
        }
        settings = dict(rate_range=(1, 1), patience_range_s=(60, 60), seed=17)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name, copies in files.items():
                (root / name).write_text(header + row * copies, encoding="utf-8")
            jobs = build_population(root, 30, **settings)
            uneven = build_population(root, 5, **settings)
            self.assertEqual(
                [j.demand.source_trace for j in uneven],
                [j.demand.source_trace for j in build_population(root, 5, **settings)],
            )
        counts = Counter(j.demand.source_trace for j in jobs)
        self.assertEqual(counts, dict.fromkeys(files, 10))
        counts = Counter(j.demand.source_trace for j in uneven)
        self.assertEqual(sorted(counts.values()), [1, 2, 2])
        for job in jobs:
            expected = 100 if job.demand.source_trace == "corona_sample.csv" else 86.1
            self.assertAlmostEqual(job.demand.reference_runtime_s, expected)

    def test_conditional_prior_can_draw_total_value_and_patience_together(self):
        demand = ResourceDemand(4, 3600)

        def cpu_probability(curve, resources):
            return float(curve is CompletionCurve.CUTOFF and resources == demand)

        def sample_value_and_patience(rng, curve, resources, requires_gpu):
            self.assertIs(curve, CompletionCurve.CUTOFF)
            self.assertEqual(resources, demand)
            self.assertFalse(requires_gpu)
            value = rng.uniform(1, 2)
            return value, 300 * value

        prior = JobTypePrior(
            EmpiricalDemand((demand,)),
            sample_value_and_patience,
            curve_probabilities=(0, 0, 1),
            cpu_probability=cpu_probability,
            value_is_rate=False,
        )
        job = prior.sample(Random(0))
        self.assertTrue(job.hardware_compatible(has_gpu=False))
        self.assertAlmostEqual(job.patience_s, 300 * job.baseline_value)
