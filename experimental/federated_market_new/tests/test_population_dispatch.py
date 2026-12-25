"""The plain dispatcher must use the saved type only in the individual arm."""

import csv
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from federated_market_new.jobs import Job
from federated_market_new.replay.population import read_population
from federated_market_new.studies.population_dispatch import dispatcher
from federated_market_new.tests.test_forecast_objective import site


class PopulationDispatchTest(TestCase):
    def test_saved_preferences_change_the_choice_at_fixed_waits_and_prices(self):
        jobs = [Job(key, 0, 1, 3600, 0.0, runtime_s=3600) for key in ("low", "high")]
        with TemporaryDirectory() as directory:
            path = Path(directory) / "population.csv"
            rows = [
                dict(
                    pairing="A",
                    seed=0,
                    job_id=job.job_id,
                    phase="warmup",
                    requires_gpu=0,
                    patience_cutoff_s=14400,
                    value_per_reference_node_hour=value,
                    instant_value_credits=value,
                    population=f"short_{job.job_id}",
                )
                for job, value in zip(jobs, (0.2, 0.8), strict=True)
            ]
            with path.open("w", newline="") as output:
                writer = csv.DictWriter(output, fieldnames=rows[0])
                writer.writeheader()
                writer.writerows(reversed(rows))
            types = read_population(path, "A", jobs)
            with self.assertRaises(ValueError):
                read_population(path, "A", jobs[:1])

        fast = site("fast", 0.60, 0, 0)
        slow = site("slow", 0.35, 7200, 7200)
        for policy, expected in (
            ("earliest_finish", [fast, fast]),
            ("public_preferences", [slow, slow]),
            ("individual_preferences", [slow, fast]),
        ):
            choose = dispatcher(policy, types)
            self.assertEqual(
                [choose([job], [fast, slow], 0)[job.job_id] for job in jobs], expected
            )
